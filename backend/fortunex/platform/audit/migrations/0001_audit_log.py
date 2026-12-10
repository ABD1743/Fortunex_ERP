"""audit.audit_log: append-only, monthly-partitioned, hash-chained audit trail.

Write path (any API transaction):   INSERT only. hash/prev_hash/chain_no are NULL.
Seal path (``seal_audit_log`` job):   audit.seal() assigns each row a position in the chain of
                                      its company and computes
                                      hash = sha256(prev_hash | row fields).
Integrity:                            UPDATE is refused except the one-time seal of an unsealed
                                      row, DELETE and TRUNCATE are always refused, and the API
                                      role has no UPDATE/DELETE policy at all.
                                      audit.verify_chain(chain_key) recomputes a chain and
                                      returns the first broken position (NULL = intact).

Sealing after commit (instead of hashing inside the writing transaction) avoids serialising
every business transaction of a company on one lock, which matters at 1,000+ users.
"""

from django.db import migrations

FORWARD = r"""
CREATE SEQUENCE audit.audit_log_seq AS bigint;

CREATE TABLE audit.audit_log (
    id              uuid         NOT NULL,
    seq             bigint       NOT NULL DEFAULT nextval('audit.audit_log_seq'),
    occurred_at     timestamptz  NOT NULL DEFAULT clock_timestamp(),
    chain_key       varchar(60)  NOT NULL,
    group_id        uuid,
    company_id      uuid,
    actor_user_id   uuid,
    channel         varchar(20)  NOT NULL,
    action          varchar(30)  NOT NULL,
    entity_type     varchar(120) NOT NULL,
    entity_id       varchar(64)  NOT NULL,
    changes         jsonb        NOT NULL DEFAULT '{}'::jsonb,
    correlation_id  varchar(100),
    ip_address      inet,
    user_agent      varchar(300),
    chain_no        bigint,
    prev_hash       char(64),
    hash            char(64),
    PRIMARY KEY (id, occurred_at)
) PARTITION BY RANGE (occurred_at);

ALTER SEQUENCE audit.audit_log_seq OWNED BY audit.audit_log.seq;

CREATE TABLE audit.audit_log_default PARTITION OF audit.audit_log DEFAULT;

CREATE INDEX audit_log_entity_ix  ON audit.audit_log (entity_type, entity_id, occurred_at DESC);
CREATE INDEX audit_log_company_ix ON audit.audit_log (company_id, occurred_at DESC);
CREATE INDEX audit_log_actor_ix   ON audit.audit_log (actor_user_id, occurred_at DESC);
CREATE INDEX audit_log_unsealed_ix ON audit.audit_log (seq) WHERE hash IS NULL;
CREATE INDEX audit_log_chain_ix   ON audit.audit_log (chain_key, chain_no) WHERE chain_no IS NOT NULL;

CREATE TABLE audit.chain_head (
    chain_key  varchar(60) PRIMARY KEY,
    chain_no   bigint      NOT NULL,
    hash       char(64)    NOT NULL,
    sealed_at  timestamptz NOT NULL
);

-- Canonical digest of one row. Any change to any listed field changes the hash.
CREATE FUNCTION audit.fx_digest(
    p_prev char(64), p_chain_no bigint, p_id uuid, p_occurred_at timestamptz, p_chain_key text,
    p_group_id uuid, p_company_id uuid, p_actor uuid, p_channel text, p_action text,
    p_entity_type text, p_entity_id text, p_changes jsonb, p_correlation_id text
) RETURNS char(64) LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
    SELECT encode(sha256(convert_to(concat_ws('|',
        coalesce(p_prev, ''), p_chain_no::text, p_id::text,
        to_char(p_occurred_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US'),
        p_chain_key, coalesce(p_group_id::text, ''), coalesce(p_company_id::text, ''),
        coalesce(p_actor::text, ''), p_channel, p_action, p_entity_type, p_entity_id,
        p_changes::text, coalesce(p_correlation_id, '')
    ), 'UTF8')), 'hex')
$$;

-- Immutability guard.
CREATE FUNCTION audit.fx_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF OLD.hash IS NULL AND NEW.hash IS NOT NULL
           AND (to_jsonb(NEW) - 'hash' - 'prev_hash' - 'chain_no')
               = (to_jsonb(OLD) - 'hash' - 'prev_hash' - 'chain_no') THEN
            RETURN NEW;  -- one-time seal
        END IF;
    END IF;
    RAISE EXCEPTION 'audit.audit_log is append-only (% refused)', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END $$;

CREATE TRIGGER audit_log_guard_row BEFORE UPDATE OR DELETE ON audit.audit_log
    FOR EACH ROW EXECUTE FUNCTION audit.fx_guard();
CREATE TRIGGER audit_log_guard_truncate BEFORE TRUNCATE ON audit.audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION audit.fx_guard();

-- Seal committed rows in insertion order. Single sealer at a time (advisory lock).
CREATE FUNCTION audit.seal(p_limit integer DEFAULT 5000) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, audit AS $$
DECLARE
    r        record;
    v_prev   char(64);
    v_no     bigint;
    v_hash   char(64);
    v_count  integer := 0;
BEGIN
    IF NOT pg_try_advisory_xact_lock(hashtextextended('fortunex.audit.seal', 0)) THEN
        RETURN 0;
    END IF;
    FOR r IN
        SELECT * FROM audit.audit_log WHERE hash IS NULL ORDER BY seq LIMIT p_limit
    LOOP
        SELECT h.hash, h.chain_no INTO v_prev, v_no FROM audit.chain_head h WHERE h.chain_key = r.chain_key;
        v_no := coalesce(v_no, 0) + 1;
        v_hash := audit.fx_digest(v_prev, v_no, r.id, r.occurred_at, r.chain_key, r.group_id,
                                  r.company_id, r.actor_user_id, r.channel, r.action,
                                  r.entity_type, r.entity_id, r.changes, r.correlation_id);
        UPDATE audit.audit_log SET chain_no = v_no, prev_hash = v_prev, hash = v_hash
         WHERE id = r.id AND occurred_at = r.occurred_at;
        INSERT INTO audit.chain_head (chain_key, chain_no, hash, sealed_at)
             VALUES (r.chain_key, v_no, v_hash, now())
        ON CONFLICT (chain_key) DO UPDATE
             SET chain_no = EXCLUDED.chain_no, hash = EXCLUDED.hash, sealed_at = EXCLUDED.sealed_at;
        v_count := v_count + 1;
    END LOOP;
    RETURN v_count;
END $$;

-- Recompute a chain. Returns the first chain_no whose hash or link is wrong, NULL if intact.
CREATE FUNCTION audit.verify_chain(p_chain_key text) RETURNS bigint
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, audit AS $$
DECLARE
    r        record;
    v_prev   char(64) := NULL;
    v_expect bigint := 1;
BEGIN
    FOR r IN
        SELECT * FROM audit.audit_log
         WHERE chain_key = p_chain_key AND chain_no IS NOT NULL
         ORDER BY chain_no
    LOOP
        IF r.chain_no <> v_expect
           OR r.prev_hash IS DISTINCT FROM v_prev
           OR r.hash <> audit.fx_digest(r.prev_hash, r.chain_no, r.id, r.occurred_at, r.chain_key,
                                        r.group_id, r.company_id, r.actor_user_id, r.channel,
                                        r.action, r.entity_type, r.entity_id, r.changes,
                                        r.correlation_id) THEN
            RETURN v_expect;
        END IF;
        v_prev := r.hash;
        v_expect := v_expect + 1;
    END LOOP;
    -- A chain whose head was removed is detected through chain_head.
    IF EXISTS (SELECT 1 FROM audit.chain_head h
                WHERE h.chain_key = p_chain_key AND (h.chain_no <> v_expect - 1 OR h.hash IS DISTINCT FROM v_prev)) THEN
        RETURN v_expect;
    END IF;
    RETURN NULL;
END $$;

-- Monthly partitions from last month to p_months_ahead months ahead.
CREATE FUNCTION audit.ensure_partitions(p_months_ahead integer DEFAULT 3) RETURNS integer
LANGUAGE plpgsql AS $$
DECLARE
    v_start date := date_trunc('month', now() - interval '1 month')::date;
    v_from  date;
    v_to    date;
    v_name  text;
    v_made  integer := 0;
BEGIN
    FOR i IN 0..(p_months_ahead + 1) LOOP
        v_from := (v_start + make_interval(months => i))::date;
        v_to   := (v_from + interval '1 month')::date;
        v_name := 'audit_log_' || to_char(v_from, 'YYYYMM');
        IF to_regclass('audit.' || v_name) IS NULL THEN
            EXECUTE format('CREATE TABLE audit.%I PARTITION OF audit.audit_log FOR VALUES FROM (%L) TO (%L)',
                           v_name, v_from, v_to);
            v_made := v_made + 1;
        END IF;
    END LOOP;
    RETURN v_made;
END $$;

SELECT audit.ensure_partitions(3);

-- Row-level security: read your companies' rows (and group-level rows); insert only within scope.
ALTER TABLE audit.audit_log ENABLE ROW LEVEL SECURITY;
CREATE POLICY audit_read ON audit.audit_log FOR SELECT
    USING (company_id = ANY (core.fx_company_ids())
           OR (company_id IS NULL AND group_id = core.fx_group_id()));
CREATE POLICY audit_insert ON audit.audit_log FOR INSERT
    WITH CHECK (company_id IS NULL OR company_id = ANY (core.fx_company_ids()));
"""

REVERSE = r"""
DROP FUNCTION IF EXISTS audit.ensure_partitions(integer);
DROP FUNCTION IF EXISTS audit.verify_chain(text);
DROP FUNCTION IF EXISTS audit.seal(integer);
DROP TABLE IF EXISTS audit.audit_log;
DROP FUNCTION IF EXISTS audit.fx_guard();
DROP FUNCTION IF EXISTS audit.fx_digest(char, bigint, uuid, timestamptz, text, uuid, uuid, uuid, text, text, text, text, jsonb, text);
DROP TABLE IF EXISTS audit.chain_head;
"""


class Migration(migrations.Migration):
    initial = True
    dependencies = [("tenancy", "0001_schemas_and_rls_functions")]
    operations = [
        migrations.RunSQL(FORWARD, reverse_sql=REVERSE),
    ]
