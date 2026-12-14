"""The local demo's sign-in: works with the API's own token validator, and runs nowhere else."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.http import Http404
from django.test import RequestFactory, override_settings
from django.urls import resolve
from jwt import PyJWK

import localdemo
from fortunex.platform.access.domain.standard import ROLES, TEAMS
from fortunex.platform.identity.infrastructure.entra import EntraTokenValidator, InvalidToken
from fortunex.shared_kernel.application import authorization
from localdemo import guard, views
from localdemo.apps import LocalDemoConfig
from localdemo.issuer import LIFETIME, LocalIssuer
from localdemo.people import PEOPLE

TENANT = "00000000-0000-4000-8000-00000000de30"
AUTHORITY = "http://127.0.0.1:8000/localdemo/entra"
AUDIENCE = "api://fortunex-erp-local-demo"
BACKEND = Path(localdemo.__file__).resolve().parent.parent


def make_issuer(folder: Path) -> LocalIssuer:
    return LocalIssuer(
        folder / "key.pem",
        issuer=f"{AUTHORITY}/{TENANT}/v2.0",
        tenant_id=TENANT,
        audience=AUDIENCE,
        scope="access_as_user",
    )


def validator(issuer: LocalIssuer) -> EntraTokenValidator:
    key = PyJWK(issuer.jwks()["keys"][0]).key
    return EntraTokenValidator(
        tenant_id=TENANT,
        audiences=[AUDIENCE],
        required_scope="access_as_user",
        authority_host=AUTHORITY,
        key_resolver=lambda _token: key,
    )


# --- tokens ----------------------------------------------------------------------------------------
def test_the_apis_own_validator_accepts_the_demo_token(tmp_path):
    issuer = make_issuer(tmp_path)
    person = PEOPLE[0]
    token, _ = issuer.token(person)
    identity = validator(issuer).validate(token)
    assert (identity.object_id, identity.email, identity.name) == (
        person.object_id,
        person.email,
        person.name,
    )
    # the key stays the same after a restart, so people stay signed in
    assert make_issuer(tmp_path).key_id == issuer.key_id


def test_a_token_of_another_pc_or_an_old_one_is_refused(tmp_path):
    here, other = make_issuer(tmp_path / "here"), make_issuer(tmp_path / "other")
    with pytest.raises(InvalidToken):
        validator(here).validate(other.token(PEOPLE[0])[0])
    with pytest.raises(InvalidToken):
        validator(here).validate(here.token(PEOPLE[0], now=1_700_000_000 - LIFETIME)[0])


# --- where it may run ------------------------------------------------------------------------------
def test_the_product_does_not_contain_the_demo():
    assert "localdemo" not in settings.INSTALLED_APPS
    with pytest.raises(Http404):
        resolve("/localdemo/token")
    copied = [ln for ln in (BACKEND / "Dockerfile").read_text("utf-8").splitlines() if ln.startswith("COPY")]
    assert copied
    assert not any("localdemo" in ln or ln.split()[-2:] == [".", "."] for ln in copied)
    for module in ("base", "dev", "test", "prod"):
        assert "localdemo" not in (BACKEND / "config" / "settings" / f"{module}.py").read_text("utf-8")


@pytest.mark.parametrize(
    ("debug", "hosts", "environ", "found"),
    [
        (True, ["localhost", "127.0.0.1", "[::1]"], {}, 0),
        (False, ["localhost"], {}, 1),
        (True, ["localhost", "erp.example.com"], {}, 1),
        (True, ["*"], {}, 1),
        (False, ["erp.example.com"], {"CONTAINER_APP_NAME": "fx-api"}, 3),
    ],
)
def test_it_runs_only_on_a_development_server_of_this_pc(debug, hosts, environ, found):
    assert len(guard.problems(debug=debug, allowed_hosts=hosts, environ=environ)) == found


def test_starting_it_elsewhere_fails_and_changes_no_permission():
    before = authorization.get_permission_checker()
    with override_settings(DEBUG=False), pytest.raises(ImproperlyConfigured, match="must not run here"):
        LocalDemoConfig("localdemo", localdemo).ready()
    assert authorization.get_permission_checker() is before


# --- the sign-in endpoints -------------------------------------------------------------------------
@pytest.fixture
def local_issuer(tmp_path, monkeypatch):
    issuer = make_issuer(tmp_path)
    monkeypatch.setattr(views, "issuer", lambda: issuer)
    return issuer


def post(body: str, *, content_type: str = "application/json", address: str = "127.0.0.1"):
    request = RequestFactory().post("/localdemo/token", body, content_type=content_type, REMOTE_ADDR=address)
    return views.token(request)


def test_only_demo_people_on_this_pc_get_a_token(local_issuer):
    body = json.dumps({"email": PEOPLE[0].email})
    answer = post(body)
    assert answer.status_code == 200
    assert validator(local_issuer).validate(json.loads(answer.content)["access_token"])
    assert answer["Cache-Control"].startswith("max-age=0")
    assert post(body, address="192.168.1.20").status_code == 403
    assert post(body, content_type="text/plain").status_code == 415
    for bad in ('{"email": "someone@else.example"}', '{"email": 1}', "[]", "not json", "{}"):
        assert post(bad).status_code == 403


def test_other_computers_see_neither_people_nor_key(local_issuer):
    far = RequestFactory().get("/", REMOTE_ADDR="10.0.0.5")
    assert views.people(far).status_code == 403
    assert views.jwks(far, TENANT).status_code == 403
    key = json.loads(views.jwks(RequestFactory().get("/"), TENANT).content)["keys"][0]
    assert set(key) == {"kty", "use", "alg", "kid", "n", "e"}  # the public half only


# --- people ----------------------------------------------------------------------------------------
def test_people_hold_standard_roles_and_teams():
    assert len({p.email for p in PEOPLE}) == len(PEOPLE)
    assert {p.role for p in PEOPLE} <= {r.code for r in ROLES}
    assert {p.team for p in PEOPLE if p.team} <= {t.code for t in TEAMS}


# --- the runner ------------------------------------------------------------------------------------
def test_a_worker_is_started_again_but_a_dead_api_stops_the_demo(tmp_path):
    from django.core.management.base import CommandError

    from localdemo.management.commands import run_local_demo as runner

    class Fake(runner.Program):
        starts = 0

        def start(self, logs):
            self.starts += 1
            self.process = SimpleNamespace(poll=lambda: None)

    command = runner.Command(stderr=open(tmp_path / "err.txt", "w", encoding="utf-8"))  # noqa: SIM115
    worker = Fake("ai", [], tmp_path, restart=True)
    worker.process = SimpleNamespace(poll=lambda: 0)  # its hour is over
    command._check([worker], tmp_path)
    assert worker.starts == 1
    worker.process = SimpleNamespace(poll=lambda: 1)  # it crashed: wait a little, then start it
    command._check([worker], tmp_path)
    assert worker.starts == 1
    worker.ended_at -= runner.RESTART_AFTER_S
    command._check([worker], tmp_path)
    assert worker.starts == 2
    api = Fake("api", [], tmp_path)
    api.process = SimpleNamespace(poll=lambda: 1)
    with pytest.raises(CommandError, match="api stopped"):
        command._check([api], tmp_path)


# --- the real ERP on this PC -----------------------------------------------------------------------
def test_the_local_erp_runs_on_this_pc_only_and_never_with_debug():
    import localerp
    from localerp.apps import LocalErpConfig

    app = LocalErpConfig("localerp", localerp)
    with override_settings(DEBUG=False, ALLOWED_HOSTS=["localhost"]):
        app.ready()
    for bad in ({"DEBUG": True}, {"ALLOWED_HOSTS": ["erp.example.com"]}):
        wrong = {"DEBUG": False, "ALLOWED_HOSTS": ["localhost"], **bad}
        with override_settings(**wrong), pytest.raises(ImproperlyConfigured):
            app.ready()


def test_the_local_erp_and_the_demo_share_nothing():
    from localdemo import config as demo
    from localerp import config as real
    from localerp.management.commands.run_local_erp import Command

    names = ("DIR", "API_ROLE", "API_PASSWORD_FILE", "API_PORT", "WEB_PORT")
    assert not [name for name in names if getattr(demo, name) == getattr(real, name)]
    assert Command.settings_module == "config.settings.localerp"
    settings_text = (BACKEND / "config" / "settings" / "localerp.py").read_text("utf-8")
    assert "localdemo" not in settings_text
