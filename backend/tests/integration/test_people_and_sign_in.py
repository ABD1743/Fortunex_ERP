"""Sign-in with employee ID and password, the employee register and the import of people."""

from __future__ import annotations

import csv
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from openpyxl import Workbook
from rest_framework.test import APIClient

from fortunex.modules.hr.models import Employee
from fortunex.platform.access import seed
from fortunex.platform.access.models import BusinessTeamMember, UserRole
from fortunex.platform.identity import password_sign_in as pw
from fortunex.platform.identity.models import SignInCredential, SignInSession, User, UserCompanyAccess
from fortunex.platform.notifications.models import Notification
from tests.integration.scope_support import World, world
from tests.integration.test_documents import store, types
from tests.unit.test_people_lists import HEAD, staff

__all__ = ["store", "types", "world"]
pytestmark = pytest.mark.postgres
OWN = "green river under the bridge"
SIGN_IN, CHANGE = "/api/v1/auth/sign-in", "/api/v1/auth/change-password"


@pytest.fixture
def asha(tenant) -> User:
    user = User.objects.create_user(
        email="asha@fortunex.example", display_name="Asha Rao", group=tenant["group"], sign_in_name="200101"
    )
    UserCompanyAccess.objects.create(user=user, company=tenant["fx"], is_default=True)
    return user


def post(path: str, client: APIClient | None = None, **body):
    return (client or APIClient()).post(path, body, format="json")


def choose(user: User, password: str = OWN) -> str:
    first, _ = pw.issue_first_password(user)
    done = post(CHANGE, login=user.sign_in_name or user.email, password=first, new_password=password)
    assert done.status_code == 200, done.content
    return done.json()["access_token"]


def with_token(token: str) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


def actions(user: User) -> list[str]:
    with connection.cursor() as c:
        c.execute("SELECT action FROM audit.audit_log WHERE entity_id = %s ORDER BY id", [str(user.pk)])
        return [row[0] for row in c.fetchall()]


# --- signing in -------------------------------------------------------------------------------------------
def test_first_password_only_serves_to_choose_ones_own(asha):
    first, _ = pw.issue_first_password(asha)
    refused = post(SIGN_IN, login="200101", password=first)
    assert (refused.status_code, refused.json()["code"]) == (403, "password_change_required")

    done = post(CHANGE, login="200101", password=first, new_password=OWN)
    assert done["Cache-Control"] == "no-store"
    me = with_token(done.json()["access_token"]).get("/api/v1/me").json()
    assert (me["display_name"], len(me["companies"])) == ("Asha Rao", 1)
    assert post(SIGN_IN, login="200101", password=first).status_code == 401
    for login in ("200101", " Asha@Fortunex.example "):  # by ID or by e-mail
        assert post(SIGN_IN, login=login, password=OWN).status_code == 200
    found = actions(asha)
    assert found[found.index("FIRST_PASSWORD_ISSUED") :] == [
        "FIRST_PASSWORD_ISSUED",
        "PASSWORD_CHANGED",
        "SIGNED_IN",
        "SIGN_IN_REFUSED",
        "SIGNED_IN",
        "SIGNED_IN",
    ]


def test_nothing_secret_is_stored_readable(asha):
    token = choose(asha)
    asha.refresh_from_db()
    assert OWN not in asha.password
    assert token not in SignInSession.objects.get().token_hash
    with connection.cursor() as c:
        c.execute("SELECT string_agg(changes::text, '') FROM audit.audit_log")
        log = c.fetchone()[0]
    assert not [secret for secret in (OWN, token, asha.password) if secret in log]


def test_every_refusal_looks_the_same(asha):
    choose(asha)
    bodies = [
        post(SIGN_IN, login=login, password="wrong").json()
        for login in ("200101", "999999", "x@y.example", "%")
    ]
    for body in bodies:
        body.pop("correlation_id", None)
    assert all(b == bodies[0] for b in bodies)


def test_five_wrong_tries_lock_the_login(asha):
    choose(asha)
    for _ in range(pw.MAX_TRIES):
        assert post(SIGN_IN, login="200101", password="wrong").status_code == 401
    assert post(SIGN_IN, login="200101", password=OWN).status_code == 401
    assert post(CHANGE, login="200101", password=OWN, new_password="another long one").status_code == 401
    assert actions(asha).count("SIGN_IN_LOCKED") == 1
    SignInCredential.objects.update(locked_until=timezone.now())
    assert post(SIGN_IN, login="200101", password=OWN).status_code == 200
    assert SignInCredential.objects.get().locked_until is None


def test_weak_passwords_are_refused(asha):
    first, _ = pw.issue_first_password(asha)
    for bad in ("short", "123456789012345", "asha@fortunex.example", first):
        answer = post(CHANGE, login="200101", password=first, new_password=bad)
        assert (answer.status_code, list(answer.json()["errors"])) == (400, ["new_password"]), bad


def test_a_first_password_runs_out(asha):
    first, until = pw.issue_first_password(asha)
    assert timedelta(days=13) < until - timezone.now() <= timedelta(days=14)
    SignInCredential.objects.update(expires_at=timezone.now())
    answer = post(CHANGE, login="200101", password=first, new_password=OWN)
    assert answer.json()["code"] == "first_password_expired"


@pytest.mark.parametrize("end", ["sign_out", "idle", "old", "password", "reset", "disabled", "switched_off"])
def test_a_session_ends(asha, end):
    client = with_token(choose(asha))
    assert client.get("/api/v1/me").status_code == 200
    now, options = timezone.now(), {}
    if end == "sign_out":
        assert client.post("/api/v1/auth/sign-out").status_code == 204
    elif end == "idle":
        SignInSession.objects.update(last_used_at=now - timedelta(minutes=121))
    elif end == "old":
        SignInSession.objects.update(expires_at=now)
    elif end == "password":
        post(CHANGE, login="200101", password=OWN, new_password="a very different sentence")
    elif end == "reset":
        pw.issue_first_password(asha)
    elif end == "disabled":
        User.objects.filter(pk=asha.pk).update(is_active=False)
    else:
        from django.conf import settings

        options = {"FORTUNEX": {**settings.FORTUNEX, "PASSWORD_SIGN_IN": False}}
    with override_settings(**options):
        answer = client.get("/api/v1/me")
        assert answer.status_code == (403 if end == "disabled" else 401)
        if end == "switched_off":
            assert post(SIGN_IN, login="200101", password=OWN).status_code == 404


def test_without_a_password_nobody_signs_in_that_way(asha):
    for attempt in ("", "!", "None"):
        assert post(SIGN_IN, login="200101", password=attempt or " ").status_code == 401


def test_sign_in_with_the_restricted_database_login(asha, as_app_role):
    first, _ = pw.issue_first_password(asha)
    with as_app_role(None):
        session = pw.change_password("200101", first, OWN)
        assert pw.user_of_session(session.token) == asha
        with pytest.raises(pw.SignInRefused):
            pw.sign_in("200101", "wrong")


# --- the import --------------------------------------------------------------------------------------------
def book(path, *rows):
    made = Workbook()
    for row in rows:
        made.active.append(row)
    made.save(path)
    return path


@pytest.fixture
def lists(tenant, tmp_path):
    seed.sync_permissions()
    seed.seed_standard_access(tenant["group"].pk)
    return {
        "employees": book(
            tmp_path / "staff.xlsx",
            ["Job Segment"],
            HEAD,
            staff(200100, "Rani Head", "head@fx.example"),
            staff(200101, "Asha Rao", "asha@fx.example", 200100),
            staff(200102, "Quality One", "quality@fx.example", 200100, section=None),
            staff(200103, "Quality Two", "quality@fx.example", 200100, section=None),
            staff(200104, "A Driver", "N/A", 200100, section="Admin"),
        ),
        "users": book(
            tmp_path / "users.xlsx",
            ["Full Name *", "Email (Login ID) *", "Phone", "Role *"],
            ["Rani", "head@fx.example", None, "BUSINESS HEAD"],
            ["The Director", "director@fx.example", None, "DIRECTOR"],
            ["IT", "it@fx.example", None, "System Administrator"],
        ),
    }


def run(lists, *args, **options) -> None:
    call_command("import_people", *args, companies="FX,IG", default="FX", **{**lists, **options})


def test_the_lists_become_employees_logins_roles_and_teams(tenant, lists, capsys):
    before = User.objects.count()
    run(lists)
    assert "Nothing was saved" in capsys.readouterr().out
    assert (Employee.objects.count(), User.objects.count()) == (0, before)

    for _ in range(2):  # the second run changes nothing
        run(lists, "--apply")
        assert (Employee.objects.count(), User.objects.count()) == (5, before + 4)
        assert (UserRole.objects.count(), BusinessTeamMember.objects.count()) == (3, 1)
    out = capsys.readouterr().out
    assert "1 have no e-mail, 2 share one" in out
    assert "Employees: 0 new, 0 changed" in out

    head = User.objects.get(sign_in_name="200100")
    assert (head.email, head.employee.full_name) == ("head@fx.example", "Rani Head")
    assert BusinessTeamMember.objects.get(user=head).business_team.code == "RANI"
    assert set(UserRole.objects.values_list("role__code", "user__email")) == {
        ("BUSINESS_HEAD", "head@fx.example"),
        ("MANAGEMENT", "director@fx.example"),
        ("SYSTEM_ADMIN", "it@fx.example"),
    }
    assert Employee.objects.get(employee_no="200101").reports_to.employee_no == "200100"
    assert UserCompanyAccess.objects.filter(user=head).count() == 2
    assert not User.objects.filter(email="quality@fx.example").exists()


def test_a_known_pair_gets_one_login(tenant, lists, capsys):
    for wrong in ("head@fx.example=200101", "nobody@fx.example=200101", "it@fx.example=999999", "x"):
        with pytest.raises(CommandError):
            run(lists, "--apply", same=[wrong])
    for _ in range(2):
        run(lists, "--apply", same=["it@fx.example=200102"])
    it = User.objects.get(email="it@fx.example")
    assert (it.sign_in_name, it.employee.employee_no) == ("200102", "200102")
    assert "0 new, 4 already there" in capsys.readouterr().out


def test_a_mailbox_that_changes_hands_does_not_hand_over_the_login(tenant, lists, tmp_path, capsys):
    run(lists, "--apply")
    old = User.objects.get(sign_in_name="200100")
    changed = book(
        tmp_path / "changed.xlsx",
        HEAD,
        staff(200101, "Asha Rao", "asha.rao@fx.example"),  # a new address for the same person
        staff(200105, "Newcomer", "head@fx.example"),  # the address of who has left
    )
    run({"employees": changed}, "--apply")
    out = capsys.readouterr().out
    assert "200105: their e-mail belongs to the login of somebody else." in out
    assert "200100" in out  # missing in the new list: named, not disabled
    old.refresh_from_db()
    assert (old.sign_in_name, old.display_name, old.is_active) == ("200100", "Rani Head", True)
    assert Employee.objects.get(employee_no="200105").user is None
    assert User.objects.get(sign_in_name="200101").email == "asha.rao@fx.example"


def test_a_person_without_a_mailbox_can_get_a_login(tenant, lists):
    run(lists, "--apply", also="200104")
    driver = User.objects.get(sign_in_name="200104")
    assert driver.email is None
    assert with_token(choose(driver)).get("/api/v1/me").json()["email"] is None


def test_issued_passwords_work_and_are_in_the_file_only(tenant, lists, tmp_path, capsys):
    run(lists, "--apply")
    file = tmp_path / "first.csv"
    call_command("issue_passwords", file=file)
    with open(file, encoding="utf-8-sig") as handle:
        rows = {r["Sign in with"]: r for r in csv.DictReader(handle)}
    assert {"200100", "200101", "it@fx.example"} <= set(rows)
    password = rows["200101"]["First password"]
    assert password not in capsys.readouterr().out
    assert post(CHANGE, login="200101", password=password, new_password=OWN).status_code == 200

    with pytest.raises(CommandError, match="Cannot create"):  # never over an existing file
        call_command("issue_passwords", file=file, login=["200101"])
    call_command("issue_passwords", file=tmp_path / "again.csv")
    assert not (tmp_path / "again.csv").exists()
    call_command("issue_passwords", file=tmp_path / "one.csv", login=["200101"])
    assert post(SIGN_IN, login="200101", password=OWN).status_code == 401


def test_a_leaver_is_out_at_once(asha):
    client = with_token(choose(asha))
    call_command("set_login", "200101", "--disable")
    assert client.get("/api/v1/me").status_code == 401
    assert post(SIGN_IN, login="200101", password=OWN).status_code in (401, 403)
    call_command("set_login", "200101", "--enable")
    assert client.get("/api/v1/me").status_code == 401  # the old session does not come back
    assert post(SIGN_IN, login="200101", password=OWN).status_code == 200


# --- the register in the app -------------------------------------------------------------------------------
def test_register_shows_logins_and_gives_a_new_password(world: World, api, as_app_role):
    group = world.tenant["group"]
    rani = world.people["rani"]
    User.objects.filter(pk=rani.pk).update(sign_in_name="200201", email=rani.email)
    row = Employee.objects.create(group=group, employee_no="200201", full_name="Rani M", user=rani)
    Employee.objects.create(group=group, employee_no="200202", full_name="A Driver", department="Admin")
    admin = api(world.people["admin"])

    def listed(query=""):
        rows = admin.get(f"/api/v1/hr/employees{query}").json()["results"]
        return {r["employee_no"]: r["sign_in"] for r in rows}

    assert listed() == {"200201": "NO_PASSWORD", "200202": "NO_LOGIN"}
    assert (
        listed("?login=no")
        == listed("?department=Admin")
        == listed("?search=driver 2002")
        == {"200202": "NO_LOGIN"}
    )
    made = admin.post(f"/api/v1/hr/employees/{row.pk}/first-password")
    assert (made.status_code, made["Cache-Control"], made.json()["sign_in_name"]) == (
        200,
        "no-store",
        "200201",
    )
    assert listed()["200201"] == "FIRST_PASSWORD"
    assert Notification.objects.filter(recipient=rani, type_code="hr.first_password").count() == 1
    done = post(CHANGE, login="200201", password=made.json()["password"], new_password=OWN)
    assert done.status_code == 200
    assert listed()["200201"] == "READY"

    own = Employee.objects.create(
        group=group, employee_no="200203", full_name="Admin", user=world.people["admin"]
    )
    assert admin.post(f"/api/v1/hr/employees/{own.pk}/first-password").status_code == 403
    rows = admin.get("/api/v1/hr/employees").json()["results"]
    assert [r["employee_no"] for r in rows if r["is_me"]] == ["200203"]
    with as_app_role(None):
        assert not Employee.objects.exists()
