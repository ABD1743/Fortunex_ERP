"""Two teams and two companies with real roles, for the tests of data scope and of every endpoint."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from fortunex.modules.masters import services as masters
from fortunex.modules.masters.domain.rules import PartyStatus
from fortunex.modules.masters.models import BusinessTeamCustomer, Currency, Party
from fortunex.platform.access import seed
from fortunex.platform.access.models import BusinessTeam, BusinessTeamMember
from fortunex.platform.access.services import RoleGrant, grant_role
from fortunex.platform.ai.models import Draft
from fortunex.platform.documents.models import Document
from fortunex.platform.identity.models import User, UserCompanyAccess
from fortunex.shared_kernel.application.context import RequestContext, use_context
from tests.integration.approvals_support import ctx
from tests.integration.test_documents import only_version, process, upload

HEADER = "PARTY,BUYER PO,STYLE_NAME,COLOR,SIZE,QUANTITY,COST PRICE,ORDER DATE,DELIVERY DATE,CURRENCY\n"


def order(buyer: str, po: str, style: str = "FX-100") -> bytes:
    return f"{HEADER}{buyer},{po},{style},NAVY,S,100,4.50,2027-01-10,2027-03-01,USD\n".encode()


@dataclass
class World:
    tenant: dict[str, Any]
    people: dict[str, User] = field(default_factory=dict)
    parties: dict[str, Party] = field(default_factory=dict)

    def team(self, code: str) -> BusinessTeam:
        return BusinessTeam.objects.get(group=self.tenant["group"], code=code)

    def person(
        self, key: str, role: str | None, team: str | None = None, company: str = "fx", **grant
    ) -> User:
        user = User.objects.create_user(
            email=f"{key}@fortunex.example", display_name=key.title(), group=self.tenant["group"]
        )
        UserCompanyAccess.objects.create(user=user, company=self.tenant[company], is_default=True)
        if role:
            grant_role(self.tenant["group"].pk, RoleGrant(user.pk, role, "Integration test", **grant))
        if team:
            BusinessTeamMember.objects.create(
                group=self.tenant["group"],
                business_team=self.team(team),
                user=user,
                team_role="HEAD" if role == "BUSINESS_HEAD" else "MERCHANT",
            )
        self.people[key] = user
        return user

    def ctx(self, key: str) -> RequestContext:
        return ctx(self.tenant, self.people[key])

    def as_(self, key: str):
        return use_context(self.ctx(key))

    def buyer(self, code: str, name: str, *teams: str) -> Party:
        with use_context(ctx(self.tenant, self.tenant["user"])):
            party = masters.create_party(
                masters.PartyInput(code=code, name=name, roles=["CUSTOMER"], country_code="CL")
            )
        Party.objects.filter(pk=party.pk).update(status=PartyStatus.ACTIVE)
        for team in teams:
            self.serves(party, team)
        self.parties[code] = party
        return party

    def serves(self, party: Party, team: str) -> None:
        BusinessTeamCustomer.objects.create(
            group=self.tenant["group"], business_team=self.team(team), party=party, company=None
        )

    def read(self, by: str, name: str, content: bytes, **kwargs) -> tuple[Document, Draft]:
        """Upload as this person and let the workers read it."""
        from tests.integration.test_ai_platform import run_ai

        version = only_version(
            upload(self.tenant, (name, content), user=self.people[by], doc_type="SALES_ORDER_EXCEL", **kwargs)
        )
        process()
        run_ai()
        return Document.objects.get(pk=version.document_id), Draft.objects.get(version=version)


@pytest.fixture
def world(tenant, store, types) -> World:
    seed.sync_permissions()
    seed.seed_standard_access(tenant["group"].pk)
    Currency.objects.filter(code="USD").update(is_active=True)
    made = World(tenant)
    made.person("rani", "MERCHANT", "RANI")
    made.person("amit", "MERCHANT", "AMIT")
    made.person("rani.head", "BUSINESS_HEAD", "RANI")
    made.person("amit.head", "BUSINESS_HEAD", "AMIT")
    made.person("commercial", "COMMERCIAL_HEAD")
    made.person("admin", "SYSTEM_ADMIN")
    made.person("nobody", None)
    return made
