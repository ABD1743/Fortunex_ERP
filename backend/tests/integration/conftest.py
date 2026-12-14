from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager

import pytest
from django.db import connection

from fortunex.platform.identity import services
from fortunex.platform.identity.infrastructure.entra import EntraTokenValidator
from fortunex.platform.identity.models import User, UserCompanyAccess
from fortunex.platform.tenancy.db import apply_rls_context
from fortunex.platform.tenancy.models import Company, Location, TenantGroup
from fortunex.shared_kernel.application.context import RequestContext, use_context
from tests.conftest import AUDIENCE, TENANT_ID
from tests.integration.approvals_support import (  # noqa: F401  (shared fixtures)
    api,
    costing_policy,
    dhaka,
    handler,
    people,
    published,
)

pytestmark = pytest.mark.postgres

APP_ROLE = "fx_app_test"


@pytest.fixture(scope="session")
def django_db_setup(django_db_setup, django_db_blocker):
    """Create a role equivalent to production fx_app (no BYPASSRLS) after migrations."""
    with django_db_blocker.unblock(), connection.cursor() as c:
        c.execute(
            f"DO $$ BEGIN CREATE ROLE {APP_ROLE} NOLOGIN NOBYPASSRLS;"
            " EXCEPTION WHEN duplicate_object THEN NULL; END $$;"
        )
        c.execute(f"GRANT USAGE ON SCHEMA core, adm, audit, ai, hr TO {APP_ROLE}")
        c.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA core, adm, ai, hr TO {APP_ROLE}"
        )
        c.execute(f"GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA audit TO {APP_ROLE}")
        c.execute(f"GRANT USAGE ON ALL SEQUENCES IN SCHEMA audit TO {APP_ROLE}")
        c.execute(f"GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA core TO {APP_ROLE}")


@pytest.fixture
def tenant(db):
    group = TenantGroup.objects.create(code="FORTUNEX", name="Fortunex Group")
    fx = Company.objects.create(
        group=group,
        code="FX",
        legal_name="Fortunex Limited",
        doc_prefix="FL",
        country_code="HK",
        timezone="Asia/Hong_Kong",
    )
    ig = Company.objects.create(
        group=group,
        code="IG",
        legal_name="Innovative Global",
        doc_prefix="IG",
        country_code="AE",
        timezone="Asia/Dubai",
    )
    loc_fx = Location.objects.create(
        company=fx,
        code="HKG",
        name="HK office",
        location_type="OFFICE",
        country_code="HK",
        timezone="Asia/Hong_Kong",
    )
    loc_ig = Location.objects.create(
        company=ig,
        code="DXB",
        name="Dubai office",
        location_type="OFFICE",
        country_code="AE",
        timezone="Asia/Dubai",
    )
    user = User.objects.create_user(
        email="merchant@fortunex.example", display_name="Test Merchant", group=group
    )
    UserCompanyAccess.objects.create(user=user, company=fx, is_default=True)
    return {"group": group, "fx": fx, "ig": ig, "loc_fx": loc_fx, "loc_ig": loc_ig, "user": user}


@pytest.fixture
def as_app_role() -> Callable[[RequestContext | None], object]:
    """Switch the session to the RLS-bound application role with a given context."""

    @contextmanager
    def _switch(ctx: RequestContext | None) -> Iterator[None]:
        with connection.cursor() as c:
            c.execute(f"SET LOCAL ROLE {APP_ROLE}")
        apply_rls_context(ctx)
        try:
            with use_context(ctx or RequestContext(correlation_id="t")):
                yield
        finally:
            with connection.cursor() as c:
                c.execute("RESET ROLE")

    return _switch


@pytest.fixture
def token_validator(rsa_key, monkeypatch):
    validator = EntraTokenValidator(
        tenant_id=TENANT_ID,
        audiences=[AUDIENCE],
        required_scope="access_as_user",
        key_resolver=lambda token: rsa_key.public_key(),
    )
    monkeypatch.setattr(services, "get_token_validator", lambda: validator)
    return validator
