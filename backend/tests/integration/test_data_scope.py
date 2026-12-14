"""Data scope over documents, AI drafts and approvals: who sees and changes whose records
(docs/modules/role-and-data-scope.md §6)."""

from __future__ import annotations

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from fortunex.platform.access.models import BusinessTeam, BusinessTeamMember, DataScope, UserRole
from fortunex.platform.access.services import RoleConflictFound, RoleGrant, grant_role
from fortunex.platform.ai import review, worker
from fortunex.platform.ai.domain.rules import DraftStatus
from fortunex.platform.ai.models import Draft, ExtractionRun
from fortunex.platform.approvals.policies import PolicySpec, create_policy
from fortunex.platform.audit.models import AuditLog
from fortunex.platform.documents import services as documents
from fortunex.platform.documents import visibility
from fortunex.platform.documents.models import Document
from fortunex.platform.identity.models import UserCompanyAccess
from fortunex.shared_kernel.application.context import RequestContext, use_context
from fortunex.shared_kernel.application.permissions import declared_permissions
from fortunex.shared_kernel.domain.errors import AccessDenied, InvalidStateTransition, NotFound
from tests.integration.approvals_support import user_step
from tests.integration.scope_support import World, order, world
from tests.integration.test_ai_platform import target
from tests.integration.test_documents import store, types

__all__ = ["store", "target", "types", "world"]

pytestmark = pytest.mark.postgres


def seen(w: World, key: str) -> tuple[set, set]:
    with w.as_(key):
        docs = set(documents.documents().values_list("pk", flat=True))
        return docs, set(review.drafts().values_list("pk", flat=True))


def give(w: World, key: str, team: str, document: Document):
    document.refresh_from_db()
    with w.as_(key):
        return documents.update_document(
            document.pk,
            documents.DocumentChange(
                row_version=document.row_version,
                set_team=True,
                business_team_id=w.team(team).pk if team else None,
            ),
        )


# --- who sees what ---------------------------------------------------------------------------------
def test_a_team_sees_its_own_records_only(world):
    doc, draft = world.read("rani", "rani.csv", order("Falabella", "PO-1"))
    assert doc.business_team_id == draft.business_team_id == world.team("RANI").pk
    for key in ("rani", "rani.head", "commercial"):
        assert seen(world, key) == ({doc.pk}, {draft.pk}), key
    for key in ("amit", "amit.head", "admin", "nobody"):
        assert seen(world, key) == (set(), set()), key

    run = ExtractionRun.objects.get(version=draft.version_id)
    with world.as_("amit"):
        assert not worker.runs(doc.company_id).exists()
        for read in (
            lambda: documents.get_document(doc.pk),
            lambda: documents.get_version(draft.version_id),
            lambda: review.get_draft(draft.pk),
            lambda: review.recheck(draft.pk, draft.row_version),
            lambda: worker.request_run(draft.version_id),
        ):
            with pytest.raises(NotFound):
                read()
    with world.as_("rani"):
        assert list(worker.runs(doc.company_id)) == [run]


def test_who_sees_may_not_always_change(world):
    _, draft = world.read("rani", "rani.csv", order("Falabella", "PO-1"))
    world.person("auditor", "INTERNAL_AUDIT")
    with world.as_("auditor"):
        assert review.can_review(review.get_draft(draft.pk)) is False
        with pytest.raises(AccessDenied):
            review.recheck(draft.pk, draft.row_version)
        with pytest.raises(AccessDenied):
            worker.request_run(draft.version_id)
    with world.as_("rani"):
        assert review.can_review(review.get_draft(draft.pk)) is True


def test_roles_that_see_every_team_correct_only_their_own_uploads(world):
    """An auditor or an accountant reads the merchants' documents but cannot rename or archive them."""
    world.person("accounts", "ACCOUNTS_HEAD")
    theirs, _ = world.read("rani", "rani.csv", order("Falabella", "PO-1"))
    own, _ = world.read("accounts", "own.csv", order("Falabella", "PO-2"))
    with world.as_("accounts"):
        assert documents.get_document(theirs.pk) == theirs
        with pytest.raises(AccessDenied):
            documents.archive_document(theirs.pk, theirs.row_version)
        assert documents.archive_document(own.pk, own.row_version).status == "ARCHIVED"


def test_access_ends_with_the_role_or_the_team(world):
    doc, _ = world.read("rani.head", "rani.csv", order("Falabella", "PO-1"))
    member = BusinessTeamMember.objects.get(user=world.people["rani"])
    assert seen(world, "rani")[0] == {doc.pk}
    member.valid_from, member.valid_to = "2020-01-01", "2020-12-31"
    member.save()
    assert seen(world, "rani") == (set(), set())

    UserRole.objects.filter(user=world.people["commercial"]).update(
        valid_from="2020-01-01", valid_to="2020-12-31"
    )
    assert seen(world, "commercial") == (set(), set())


def test_an_extra_scope_to_view_does_not_allow_changes(world):
    doc, draft = world.read("rani", "rani.csv", order("Falabella", "PO-1"))
    cover = DataScope.objects.create(
        group=world.tenant["group"],
        user=world.people["amit"],
        company=world.tenant["fx"],
        scope_type="BUSINESS_TEAM",
        business_team=world.team("RANI"),
        access="VIEW",
        reason="Covers Team Rani",
    )
    assert seen(world, "amit") == ({doc.pk}, {draft.pk})
    with world.as_("amit"), pytest.raises(AccessDenied):
        review.recheck(draft.pk, draft.row_version)
    cover.access = "WORK"
    cover.save()
    with world.as_("amit"):
        assert review.recheck(draft.pk, draft.row_version).pk == draft.pk


def test_a_customer_scope_shows_the_buyers_records_of_every_team(world):
    falabella = world.buyer("FAL", "Falabella", "RANI")
    world.buyer("WMT", "Walmart")
    first, _ = world.read("rani", "a.csv", order("Falabella", "PO-1"))
    second, _ = world.read("amit", "b.csv", order("Falabella", "PO-2"))
    world.read("amit", "c.csv", order("Walmart", "PO-3"))
    world.person("portal", "RL_TEAM")
    assert seen(world, "portal")[0] == set()
    DataScope.objects.create(
        group=world.tenant["group"],
        user=world.people["portal"],
        scope_type="CUSTOMER",
        party_id=falabella.pk,
        access="WORK",
        reason="Buyer portal",
    )
    assert seen(world, "portal")[0] == {first.pk, second.pk}


def test_a_role_counts_only_in_the_company_it_was_given_for(world):
    _, draft = world.read("rani", "rani.csv", order("Falabella", "PO-1"))
    user = world.person("both", "COMMERCIAL_HEAD", company="ig", company_id=world.tenant["ig"].pk)
    UserCompanyAccess.objects.create(user=user, company=world.tenant["fx"])
    both = RequestContext(
        correlation_id="t",
        user_id=user.pk,
        group_id=user.group_id,
        company_ids=(world.tenant["ig"].pk, world.tenant["fx"].pk),
        active_company_id=world.tenant["ig"].pk,
    )
    with use_context(both):  # enters both companies, but is Commercial Head in Dubai only
        assert not documents.documents().exists()
        with pytest.raises(NotFound):
            review.get_draft(draft.pk)


def test_records_are_changed_in_their_own_company_not_the_selected_one(world):
    """A merchant in Hong Kong who may enter Dubai without a role there: with Dubai selected the
    Hong Kong records can still be changed, and Dubai's stay hidden."""
    doc, draft = world.read("rani", "rani.csv", order("Falabella", "PO-1"))
    user = world.people["rani"]
    UserCompanyAccess.objects.create(user=user, company=world.tenant["ig"])
    fx, ig = world.tenant["fx"].pk, world.tenant["ig"].pk
    UserRole.objects.filter(user=user).update(company=fx)
    selected = RequestContext(
        correlation_id="t",
        user_id=user.pk,
        group_id=user.group_id,
        company_ids=(fx, ig),
        active_company_id=ig,
    )
    with use_context(selected):
        assert review.can_review(review.get_draft(draft.pk))
    Document.objects.filter(pk=doc.pk).update(company=ig)
    Draft.objects.filter(pk=draft.pk).update(company=ig)
    with use_context(selected), pytest.raises(NotFound):
        review.recheck(draft.pk, draft.row_version)


# --- which team a document gets --------------------------------------------------------------------
def test_the_only_team_of_the_buyer_gets_the_document(world):
    buyer = world.buyer("FAL", "Falabella", "RANI")
    doc, draft = world.read("commercial", "mail.csv", order("Falabella", "PO-1"))
    assert (doc.customer_party_id, draft.customer_party_id) == (buyer.pk, buyer.pk)
    assert doc.business_team_id == draft.business_team_id == world.team("RANI").pk
    assert seen(world, "rani") == ({doc.pk}, {draft.pk})


def test_with_two_teams_the_system_does_not_guess_and_a_head_claims(world):
    world.buyer("WMT", "Walmart", "RANI", "AMIT")
    doc, draft = world.read("commercial", "mail.csv", order("Walmart", "PO-1"))
    assert doc.business_team_id is None
    assert seen(world, "rani") == (set(), set())
    assert seen(world, "rani.head")[0] == {doc.pk}  # may take it: the buyer is theirs
    give(world, "rani.head", "RANI", doc)
    assert seen(world, "rani") == ({doc.pk}, {draft.pk})  # the draft moved along
    assert seen(world, "amit.head") == (set(), set())
    moved = AuditLog.objects.filter(entity_type="documents.document", entity_id=str(doc.pk)).order_by("-id")
    assert any("business_team" in str(a.changes) for a in moved)


def test_a_similar_buyer_name_does_not_choose_a_team(world):
    world.buyer("FAL", "Falabella Retail Chile", "AMIT")
    doc, draft = world.read("commercial", "mail.csv", order("Falabella Retail", "PO-1"))
    assert (doc.business_team_id, draft.customer_party_id) == (None, None)


def test_nobody_gives_documents_to_a_team_they_do_not_work_for(world):
    doc, _ = world.read("rani", "rani.csv", order("Falabella", "PO-1"))
    with pytest.raises(AccessDenied):
        give(world, "rani", "AMIT", doc)
    with pytest.raises(NotFound):
        give(world, "amit", "AMIT", doc)
    give(world, "commercial", "AMIT", doc)
    assert seen(world, "amit")[0] == {doc.pk}


def test_the_same_file_of_another_team_is_not_described(world):
    content = order("Falabella", "PO-SECRET-1")
    first, _ = world.read("rani", "secret name.csv", content)
    from tests.integration.test_documents import upload

    batch = upload(world.tenant, ("copy.csv", content), user=world.people["amit"])
    item = batch.items.get()
    assert item.outcome == "DUPLICATE"
    assert "secret" not in item.reason.lower()
    assert str(first.pk) not in item.reason


# --- approvers -------------------------------------------------------------------------------------
def test_an_approver_may_open_what_they_decide_but_not_change_it(world, target, dhaka):
    world.buyer("FAL", "Falabella", "RANI")
    approver = world.people["amit.head"]  # chosen by the policy, in another team
    create_policy(
        world.tenant["group"].pk,
        PolicySpec(
            code="AI_TEST_ORDER",
            name="Sale order",
            doc_type="AI_TEST_ORDER",
            calendar_location_id=dhaka.pk,
            steps=[user_step(1, approver)],
        ),
    )
    doc, draft = world.read("rani", "rani.csv", order("Falabella", "PO-1"))
    assert seen(world, "amit.head") == (set(), set())
    with world.as_("rani"):
        draft = review.submit(draft.pk, draft.row_version)
    assert draft.status == DraftStatus.PENDING_APPROVAL
    assert seen(world, "amit.head") == ({doc.pk}, {draft.pk})
    with world.as_("amit.head"):
        assert review.can_review(review.get_draft(draft.pk)) is False
        with pytest.raises(AccessDenied):
            documents.archive_document(doc.pk, doc.row_version)
    with pytest.raises(InvalidStateTransition, match="waiting for approval"):
        give(world, "commercial", "AMIT", doc)
    assert Document.objects.get(pk=doc.pk).business_team_id == world.team("RANI").pk
    assert seen(world, "amit") == (set(), set())


# --- cost ------------------------------------------------------------------------------------------
def test_the_list_costs_the_same_for_one_and_many_records(world, api):
    client = api(world.people["rani"])
    world.read("rani", "a.csv", order("Falabella", "PO-1"))
    client.get("/api/v1/ai/drafts")  # binds the sign-in

    def queries(path: str) -> int:
        with CaptureQueriesContext(
            connection,
        ) as caught:
            assert client.get(path).status_code == 200
        return len(caught)

    paths = ("/api/v1/documents/", "/api/v1/ai/drafts", "/api/v1/ai/runs")
    one = [queries(p) for p in paths]
    for i in range(2, 5):
        world.read("rani", f"{i}.csv", order("Falabella", f"PO-{i}"))
    assert [queries(p) for p in paths] == one


# --- sign-in details -------------------------------------------------------------------------------
def test_me_tells_roles_permissions_and_teams(world, api):
    me = api(world.people["rani"]).get("/api/v1/me").json()
    assert [r["code"] for r in me["roles"]] == ["MERCHANT"]
    assert [t["code"] for t in me["teams"]] == ["RANI"]
    assert "ai.review_buyer_po" in me["permissions"]
    assert "ai.manage_automation" not in me["permissions"]
    assert me["needs_attention"] == []
    nobody = api(world.people["nobody"]).get("/api/v1/me").json()
    assert (nobody["permissions"], nobody["needs_attention"]) == ([], ["no_role"])
    world.person("lost", "MERCHANT")
    assert api(world.people["lost"]).get("/api/v1/me").json()["needs_attention"] == ["no_team"]


def test_team_and_buyer_are_found_with_the_restricted_database_login(world, as_app_role):
    """The API's login is bound by row-level security: roles, teams and buyers must be readable."""
    doc, draft = world.read("rani", "rani.csv", order("Falabella", "PO-1"), team=None)
    assert (doc.business_team_id, draft.customer_party_id) == (None, None)  # the buyer is unknown yet
    buyer = world.buyer("FAL", "Falabella", "RANI")
    with as_app_role(world.ctx("amit")):
        assert not review.drafts().exists()
    with as_app_role(world.ctx("rani")):
        draft = review.recheck(draft.pk, draft.row_version)
        assert documents.get_document(doc.pk).business_team_id == draft.business_team_id
    assert (draft.customer_party_id, draft.business_team_id) == (buyer.pk, world.team("RANI").pk)
    with as_app_role(world.ctx("rani.head")):
        assert list(review.drafts()) == [draft]


def test_the_teams_offered_for_an_upload_are_the_ones_the_server_accepts(world, api):
    """Offering more would let people choose a team and then refuse their upload."""
    path = "/api/v1/access/teams"
    everyone = {t["code"] for t in api(world.people["admin"]).get(path).json()}
    assert len(everyone) == 7
    for key in world.people:
        client = api(world.people[key])
        offered = client.get(f"{path}?for=documents.upload,documents.manage").json()
        with world.as_(key):
            accepted = {
                t.code
                for t in BusinessTeam.objects.filter(group=world.tenant["group"])
                if visibility.may_give_to(world.ctx(key), world.tenant["fx"].pk, t.pk)
            }
        assert {t["code"] for t in offered} == accepted, key
    assert client.get(f"{path}?for=no.such").status_code == 400
    assert api(world.people["admin"]).get(f"{path}?for=documents.upload").json() == []


def test_full_access_works_everywhere_but_approves_for_nobody(world, api):
    owner = world.person("owner", "SYSTEM_ADMIN")
    grant_role(world.tenant["group"].pk, RoleGrant(owner.pk, "FULL_ACCESS", "Owner of the ERP"))
    assert set(api(owner).get("/api/v1/me").json()["permissions"]) == set(declared_permissions())

    doc, draft = world.read("rani", "rani.csv", order("Falabella", "PO-1"))
    assert seen(world, "owner") == ({doc.pk}, {draft.pk})
    give(world, "owner", "AMIT", doc)  # any team's record, to any team
    assert seen(world, "amit")[0] == {doc.pk}

    for approver in ("MANAGEMENT", "COMMERCIAL_HEAD", "ACCOUNTS_HEAD", "BUSINESS_HEAD", "INTERNAL_AUDIT"):
        with pytest.raises(RoleConflictFound):
            grant_role(world.tenant["group"].pk, RoleGrant(owner.pk, approver, "Not together"))
