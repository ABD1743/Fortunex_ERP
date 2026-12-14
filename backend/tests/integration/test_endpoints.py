"""Every endpoint of the API, called by every standard role.

``endpoint_access.json`` is the reviewed answer to "who may do what": it lists, for each endpoint,
the roles that get through, are refused (403) or are told that the record does not exist (404). A
new endpoint, or a change of who gets through, fails here until the file is written again and its
difference has been reviewed::

    FORTUNEX_WRITE_ENDPOINT_ACCESS=1 pytest tests/integration/test_endpoints.py
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.urls import URLPattern, get_resolver
from django.utils import timezone

from fortunex.modules.hr.models import Employee
from fortunex.modules.masters import company_banks
from fortunex.modules.masters import services as masters
from fortunex.modules.masters.models import ExchangeRate, PartyAddress, Season
from fortunex.platform.access.domain.standard import ROLES
from fortunex.platform.access.models import Delegation
from fortunex.platform.approvals.models import ApprovalPolicy, ApprovalRequest
from fortunex.platform.documents import intake
from fortunex.platform.identity.models import UserCompanyAccess
from fortunex.platform.tenancy.models import BusinessHoliday
from fortunex.shared_kernel.application.context import use_context
from tests.integration.approvals_support import ctx, submit
from tests.integration.scope_support import World, order, world
from tests.integration.test_documents import store, types

__all__ = ["store", "types", "world"]
pytestmark = pytest.mark.postgres

REVIEWED = Path(__file__).with_name("endpoint_access.json")
PLACEHOLDER = re.compile(r"\(\?P<(\w+)>.*?\)(?=$|/)|<(?:\w+:)?(\w+)>")
NO_ROLE = "(NO_ROLE)"
BY_TEAM = {r.code for r in ROLES if r.default_scope == "BUSINESS_TEAM"}
OURS, THEIRS = "SECRET-RANI", "SECRET-AMIT"


def endpoints() -> list[tuple[str, str]]:
    """(method, path with {names}) of everything below /api/v1."""

    def walk(patterns: Any, prefix: str) -> Iterator[tuple[str, str]]:
        for entry in patterns:
            route = prefix + str(entry.pattern).strip("^$")
            if not isinstance(entry, URLPattern):
                yield from walk(entry.url_patterns, route)
                continue
            actions = getattr(entry.callback, "actions", None)
            view = getattr(entry.callback, "cls", None)
            if "format" in route or view is None:
                continue
            methods = actions or [m for m in ("get", "post", "put", "patch", "delete") if hasattr(view, m)]
            path = re.sub(
                r"\(\?P<(\w+)>.*?\)(?=$|/)|<(?:\w+:)?(\w+)>", lambda m: "{%s}" % (m[1] or m[2]), route
            )
            yield from ((m.upper(), path.replace("^", "").replace("$", "")) for m in methods if m != "head")

    found = walk(get_resolver().url_patterns, "")
    return sorted((m, "/" + p) for m, p in found if p.startswith("api/v1/"))


@dataclass
class Records:
    """One record of each kind. Those that belong to a team exist twice."""

    shared: dict[str, str] = field(default_factory=dict)
    teams: dict[str, dict[str, str]] = field(default_factory=dict)  # team → prefix → id


#: Bodies that pass the form checks, so that the answer tells about the permission. The row version
#: is never right: a call that gets through ends with a conflict and changes nothing.
VERSION = {"row_version": 999}
BODY: dict[str, dict[str, Any]] = {
    "POST /api/v1/ai/drafts/{pk}/reject": {**VERSION, "reason": "Not an order"},
    "PATCH /api/v1/ai/drafts/{pk}": {
        **VERSION,
        "changes": [{"op": "replace", "path": "season", "value": "X"}],
    },
    "PATCH /api/v1/documents/{pk}": {**VERSION, "title": "New title"},
    "POST /api/v1/approvals/requests/{pk}/reject": {**VERSION, "comment": "No"},
    "POST /api/v1/approvals/requests/{pk}/return": {**VERSION, "comment": "No"},
    "POST /api/v1/access/delegations/{pk}/end": {**VERSION, "reason": "Back at work"},
    "PUT /api/v1/ai/settings": {"ai_enabled": False},
    "PUT /api/v1/notifications/preferences": {
        "preferences": [{"type_code": "approvals.reminder", "email": False}]
    },
    "POST /api/v1/masters/company-banks": {"bank_name": "Second Bank", "swift_code": "SCNDHKHH"},
}


def path_for(path: str, records: Records, team: str) -> str:
    ids = {**records.shared, **records.teams[team]}
    for prefix in sorted(ids, key=len, reverse=True):
        if path.startswith(prefix) and "{" in path[len(prefix) :]:
            path = prefix + path[len(prefix) :].replace(re.findall(r"\{\w+\}", path)[0], ids[prefix], 1)
    return path.replace("{item}", records.shared["address"]).replace("{doc_type}", "BUYER_PO")


def body_for(name: str, records: Records, team: str) -> dict[str, Any]:
    body = dict(BODY.get(name, VERSION))
    if "/approvals/requests/" in name:  # judged only with the right version
        request = ApprovalRequest.objects.get(pk=records.teams[team]["/api/v1/approvals/requests/"])
        body["row_version"] = request.row_version
    if name == "POST /api/v1/auth/sign-in":
        body = {"login": "nobody", "password": "wrong"}
    if name == "POST /api/v1/auth/change-password":
        body = {"login": "nobody", "password": "wrong", "new_password": "also wrong"}
    if name == "POST /api/v1/access/delegations":
        day = str(timezone.localdate())
        body = {"delegate_id": str(uuid4()), "starts_on": day, "ends_on": day, "reason": "On leave"}
    if name == "POST /api/v1/masters/company-banks":
        body["company_id"] = records.shared["/api/v1/tenancy/companies/"]
    if name.startswith("POST /api/v1/documents/") and name.endswith(("/intake", "/versions")):
        field = "files" if name.endswith("/intake") else "file"
        body = {field: SimpleUploadedFile("new.csv", b"a,b\n1,2\n")}
    return body


def is_of_a_team(path: str, records: Records) -> bool:
    return "{" in path and any(path.startswith(p) for p in records.teams["RANI"])


@pytest.fixture
def records(world: World, costing_policy, handler, published) -> Records:
    tenant, made = world.tenant, Records()
    fx = tenant["fx"].pk
    for key, team, marker in (("rani", "RANI", OURS), ("amit", "AMIT", THEIRS)):
        doc, draft = world.read(key, f"{marker}.csv", order(f"{marker} Buyer", f"{marker}-PO", marker))
        request = submit(tenant, world.people[key], ref=marker)
        batch = intake.IntakeBatch.objects.get(items__version=draft.version_id)
        made.teams[team] = {
            "/api/v1/documents/intake/": str(batch.pk),
            "/api/v1/documents/versions/": str(draft.version_id),
            "/api/v1/documents/": str(doc.pk),
            "/api/v1/ai/versions/": str(draft.version_id),
            "/api/v1/ai/drafts/": str(draft.pk),
            "/api/v1/approvals/requests/": str(request.pk),
        }
    with use_context(ctx(tenant, tenant["user"])):
        party = masters.create_party(
            masters.PartyInput(
                code="ACME",
                name="Acme",
                roles=["CUSTOMER", "FACTORY", "MATERIAL_SUPPLIER"],
                country_code="CL",
            )
        )
        bank = company_banks.create_bank_account(
            fx, {"bank_name": "First Bank", "swift_code": "FRSTHKHH", "account_no": "012-345678-999"}
        )
        season = Season.objects.create(
            group=tenant["group"], code="FALL-2026", name="Fall 2026", season_type="FALL", year=2026
        )
        rate = ExchangeRate.objects.create(
            group=tenant["group"], from_currency_id="USD", to_currency_id="BDT", rate_date=date(2026, 12, 1),
            rate=Decimal("121.5"), source="Bank",
        )  # fmt: skip
        address = PartyAddress.objects.create(
            group=tenant["group"],
            party=party,
            address_type="BILLING",
            line1="1 Road",
            city="Santiago",
            country_id="CL",
        )
        holiday = BusinessHoliday.objects.create(
            group=tenant["group"], holiday_date=date(2026, 12, 16), name="Victory Day"
        )
    stand_in = Delegation.objects.create(
        group=tenant["group"],
        delegator=world.people["rani.head"],
        delegate=world.people["commercial"],
        starts_on=timezone.localdate(),
        ends_on=timezone.localdate(),
        reason="On leave",
    )
    employee = Employee.objects.create(
        group=tenant["group"], employee_no="200999", full_name="Other Person", user=world.people["nobody"]
    )
    made.shared = {
        "/api/v1/hr/employees/": str(employee.pk),
        "/api/v1/access/delegations/": str(stand_in.pk),
        "address": str(address.pk),
        "/api/v1/masters/parties/": str(party.pk),
        "/api/v1/masters/company-banks/": str(bank.pk),
        "/api/v1/masters/seasons/": str(season.pk),
        "/api/v1/masters/exchange-rates/": str(rate.pk),
        "/api/v1/masters/currencies/": "USD",
        "/api/v1/approvals/policies/": str(ApprovalPolicy.objects.get().pk),
        "/api/v1/notifications/": str(uuid4()),
        "/api/v1/tenancy/companies/": str(fx),
        "/api/v1/tenancy/locations/": str(tenant["loc_fx"].pk),
        "/api/v1/tenancy/holidays/": str(holiday.pk),
        "/api/v1/rules/": "BUYER_KNOWN",
        "/api/v1/documents/files/": "not-a-signed-link",
    }
    return made


def call(client: Any, method: str, path: str, body: dict[str, Any], **extra) -> Any:
    """The call without its effects."""
    with transaction.atomic():
        is_file = any(isinstance(v, SimpleUploadedFile) for v in body.values())
        sent = {} if method == "GET" else {"data": body, "format": "multipart" if is_file else "json"}
        response = getattr(client, method.lower())(path, **sent, **extra)
        transaction.set_rollback(True)
    assert response.status_code < 500, (method, path, response.content)
    return response


def answer(response: Any) -> str:
    if response.status_code in (401, 403):
        return "refused"
    if response.status_code == 404:
        return "hidden"
    if response.status_code == 200 and not response.streaming:
        data = response.json() if response.content else None
        rows = data.get("results") if isinstance(data, dict) else data
        if rows == []:
            return "nothing"
    return "through"


def test_who_gets_through_each_endpoint(world, records, api):
    clients = {NO_ROLE: api(world.people["nobody"])}
    for role in ROLES:
        team = "RANI" if role.code in BY_TEAM else None
        clients[role.code] = api(world.person(f"m.{role.code.lower()}", role.code, team))

    actual: dict[str, dict[str, str]] = {}
    for method, route in endpoints():
        name = f"{method} {route}"
        cases = {name: "RANI"}
        if is_of_a_team(route, records):
            cases[f"{name} (of another team)"] = "AMIT"
        for case, team in cases.items():
            path = path_for(route, records, team)
            assert "{" not in path, f"{route}: give it a record in this test"
            found: dict[str, list[str]] = {}
            codes = set()
            for who, client in clients.items():
                response = call(client, method, path, body_for(name, records, team))
                codes.add(response.status_code)
                found.setdefault(answer(response), []).append(who)
            assert codes != {400}, f"{name}: the body is wrong, so this says nothing about permissions"
            actual[case] = {
                k: "everyone" if len(v) == len(clients) else " ".join(sorted(v))
                for k, v in sorted(found.items())
            }
    if os.environ.get("FORTUNEX_WRITE_ENDPOINT_ACCESS"):
        REVIEWED.write_text(json.dumps(actual, indent=1) + "\n", encoding="utf-8", newline="\n")
    reviewed = json.loads(REVIEWED.read_text(encoding="utf-8"))
    changed = [k for k in sorted({*actual, *reviewed}) if actual.get(k) != reviewed.get(k)]
    assert not changed, {k: (reviewed.get(k), actual.get(k)) for k in changed}


@pytest.mark.parametrize("role", ["MERCHANT", "BUSINESS_HEAD", "MERCH_MANAGER", "DATA_ENTRY"])
def test_no_endpoint_tells_about_another_team(world, records, api, role):
    reader = api(world.person("reader", role, "AMIT"))
    secrets = [OURS, *records.teams["RANI"].values()]
    _nothing_leaks(reader, records, secrets, own=THEIRS)


def test_no_endpoint_tells_about_another_company(world, records, api):
    """Management of the Dubai company, with every right there."""
    user = world.person("dubai", "MANAGEMENT", company="ig")
    reader = api(user)
    secrets = [OURS, THEIRS, "345678", "8999", records.shared["/api/v1/masters/company-banks/"]]
    secrets += [i for team in records.teams.values() for i in team.values()]
    _nothing_leaks(reader, records, secrets)
    # Asking for the other company by name is refused outright.
    other = {"HTTP_X_COMPANY_ID": str(world.tenant["fx"].pk)}
    assert reader.get("/api/v1/documents/", **other).status_code == 403
    UserCompanyAccess.objects.create(user=user, company=world.tenant["fx"])
    assert OURS in reader.get("/api/v1/documents/", **other).content.decode()


def _nothing_leaks(reader: Any, records: Records, secrets: list[str], own: str = "") -> None:
    saw_own = False
    for method, route in endpoints():
        path = path_for(route, records, "RANI")
        # An id the caller sent themself may come back in the answer ("instance").
        sent = {s for s in secrets if s in path}
        for query in ("", f"?q={OURS}&search={OURS}") if method == "GET" else ("",):
            text = call(reader, method, path + query, body_for(f"{method} {route}", records, "RANI"))
            body = text.content.decode() if not text.streaming else ""
            saw_own = saw_own or bool(own and own in body)
            if query:
                body = body.replace(f"={OURS}", "")  # links to the next page repeat the question
            told = [s for s in secrets if s in body and s not in sent]
            assert not told, (method, path, told, body[:500])
        if sent and is_of_a_team(route, records):
            assert text.status_code in (403, 404), (method, path, text.status_code)
    assert saw_own or not own
