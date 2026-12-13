"""Master data use cases: parties (buyers, brands, suppliers, factories …), seasons, currencies.

Every function runs in the caller's transaction (the request middleware opens one) and checks
the business rules of docs/modules/master-data.md §3. Field shapes are checked by the API
serializers; the rules that need the database live here, the pure ones in ``domain.rules``.

Masters belong to the tenant group. Row-level security restricts rows to the group of the
request; the queries below filter by group too, so the service is correct under any role.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.contrib.postgres.search import TrigramSimilarity
from django.db import IntegrityError, transaction
from django.db.models import Q, QuerySet

from fortunex.modules.masters.approval import DOC_TYPE, SUBJECT_TYPE
from fortunex.modules.masters.domain import rules
from fortunex.modules.masters.domain.rules import (
    BRAND_OWNER_ROLES,
    DUPLICATE_SIMILARITY,
    EDITABLE_STATUSES,
    MAX_CAPACITY,
    MAX_LEAD_TIME_DAYS,
    MERGEABLE_STATUSES,
    AddressType,
    CertificationType,
    FactoryCapability,
    MaterialCategory,
    PartyRole,
    PartyStatus,
    RateType,
)
from fortunex.modules.masters.models import (
    BusinessTeamCustomer,
    CompanyBankAccount,
    Country,
    Currency,
    ExchangeRate,
    FactoryCertification,
    FactoryProfile,
    Party,
    PartyAddress,
    PartyCompany,
    PartyContact,
    PartyRoleAssignment,
    Season,
    SupplierProfile,
)
from fortunex.platform.approvals import services as approvals
from fortunex.platform.audit import writer as audit
from fortunex.platform.tenancy.models import Company
from fortunex.shared_kernel.application.context import RequestContext, current_context
from fortunex.shared_kernel.domain.errors import (
    AuthenticationRequired,
    BusinessRuleViolation,
    ConcurrencyConflict,
    InvalidStateTransition,
    NotFound,
    ValidationFailed,
)

#: Statuses that take part in the duplicate check (merged and rejected parties are history).
_LIVE = [s.value for s in PartyStatus if s not in (PartyStatus.MERGED, PartyStatus.REJECTED)]
_MAX_PARENT_DEPTH = 20
_MAX_SIMILAR = 10


class PossibleDuplicate(BusinessRuleViolation):
    code = "party_possible_duplicate"
    default_message = (
        "This looks like a party that already exists. Check the list, or confirm it is a different party."
    )


class PartyNotUsable(BusinessRuleViolation):
    code = "party_not_usable"
    default_message = "This party cannot be used on new documents."


# --- context ---------------------------------------------------------------------------------------
def _ctx() -> RequestContext:
    ctx = current_context()
    if ctx is None or ctx.user_id is None:
        raise AuthenticationRequired()
    return ctx


def _group_id() -> UUID:
    group_id = _ctx().group_id
    if group_id is None:
        raise AuthenticationRequired("Your account is not linked to a company group.")
    return group_id


def _check_version(row: Any, row_version: int) -> None:
    if row.row_version != row_version:
        raise ConcurrencyConflict()


# --- inputs ----------------------------------------------------------------------------------------
@dataclass(slots=True)
class PartyInput:
    code: str
    name: str
    roles: Sequence[str]
    country_code: str
    short_name: str = ""
    business_scope: str = rules.BusinessScope.INTERNATIONAL.value
    tax_ids: Mapping[str, str] = field(default_factory=dict)
    default_currency: str | None = None
    parent_party_id: UUID | None = None
    is_related_party: bool = False
    website: str = ""
    notes: str = ""
    company_ids: Sequence[UUID] = ()


#: Fields ``update_party`` accepts. ``code`` only while the party is a draft.
PARTY_FIELDS = frozenset(
    {
        "code",
        "name",
        "roles",
        "country_code",
        "short_name",
        "business_scope",
        "tax_ids",
        "default_currency",
        "parent_party_id",
        "is_related_party",
        "website",
        "notes",
        "company_ids",
    }
)


@dataclass(slots=True)
class AddressInput:
    address_type: str
    line1: str
    city: str
    country_code: str
    label: str = ""
    line2: str = ""
    state: str = ""
    postal_code: str = ""
    is_default: bool = False


@dataclass(slots=True)
class ContactInput:
    name: str
    job_title: str = ""
    email: str = ""
    phone: str = ""
    receives_documents: bool = False
    is_primary: bool = False


@dataclass(slots=True)
class CertificationInput:
    cert_type: str
    certificate_no: str = ""
    issued_by: str = ""
    valid_from: date | None = None
    valid_until: date | None = None


@dataclass(slots=True)
class FactoryProfileInput:
    capabilities: Sequence[str] = ()
    monthly_capacity_pcs: int | None = None
    sewing_lines: int | None = None
    employee_count: int | None = None
    notes: str = ""


@dataclass(slots=True)
class SupplierProfileInput:
    material_categories: Sequence[str] = ()
    lead_time_days: int | None = None
    minimum_order: str = ""
    notes: str = ""


@dataclass(slots=True)
class SeasonInput:
    code: str
    name: str
    season_type: str
    year: int
    buyer_id: UUID | None = None
    start_date: date | None = None
    end_date: date | None = None
    sequence: int = 0
    is_active: bool = True


@dataclass(slots=True)
class RateInput:
    from_currency: str
    to_currency: str
    rate_date: date
    rate: Decimal
    rate_type: str = RateType.SPOT.value
    source: str = ""


# --- reference data --------------------------------------------------------------------------------
def countries() -> QuerySet[Country]:
    return Country.objects.order_by("name")


def _country(code: str, field_name: str = "country_code") -> Country:
    country = Country.objects.filter(code=(code or "").strip().upper()).first()
    if country is None:
        raise ValidationFailed(details={field_name: ["Choose a country from the list."]})
    return country


def currencies(*, active_only: bool = False) -> QuerySet[Currency]:
    rows = Currency.objects.order_by("code")
    return rows.filter(is_active=True) if active_only else rows


def _active_currency(code: str, field_name: str) -> Currency:
    currency = Currency.objects.filter(code=(code or "").strip().upper()).first()
    if currency is None:
        raise ValidationFailed(details={field_name: [f"'{code}' is not a currency."]})
    if not currency.is_active:
        raise ValidationFailed(
            details={field_name: [f"{currency.code} is not active. An administrator can switch it on."]}
        )
    return currency


def update_currency(
    code: str, row_version: int, *, name: str | None, symbol: str | None, is_active: bool | None
) -> Currency:
    currency = Currency.objects.select_for_update().filter(code=code.upper()).first()
    if currency is None:
        raise NotFound("Currency not found.")
    _check_version(currency, row_version)
    if name is not None:
        currency.name = rules.required_text(name, "name", 60)
    if symbol is not None:
        currency.symbol = rules.optional_text(symbol, "symbol", 8)
    if is_active is not None:
        if not is_active and Company.objects.filter(functional_currency=currency.code).exists():
            raise BusinessRuleViolation(
                f"{currency.code} is the functional currency of a company and must stay active."
            )
        currency.is_active = is_active
    currency.save()
    return currency


# --- exchange rates --------------------------------------------------------------------------------
def exchange_rates(*, currency: str = "", rate_type: str = "") -> QuerySet[ExchangeRate]:
    rows = ExchangeRate.objects.filter(group_id=_group_id())
    if currency:
        code = currency.upper()
        rows = rows.filter(Q(from_currency_id=code) | Q(to_currency_id=code))
    if rate_type:
        rows = rows.filter(rate_type=rate_type)
    return rows.order_by("-rate_date", "from_currency_id", "to_currency_id")


def add_exchange_rate(data: RateInput) -> ExchangeRate:
    group_id = _group_id()
    source = _active_currency(data.from_currency, "from_currency")
    target = _active_currency(data.to_currency, "to_currency")
    if source.code == target.code:
        raise ValidationFailed(details={"to_currency": ["Choose two different currencies."]})
    if data.rate is None or data.rate <= 0:
        raise ValidationFailed(details={"rate": ["The rate must be greater than zero."]})
    try:
        kind = RateType(data.rate_type)
    except ValueError as exc:
        raise ValidationFailed(details={"rate_type": ["Choose a rate type."]}) from exc
    if ExchangeRate.objects.filter(
        group_id=group_id,
        from_currency=source,
        to_currency=target,
        rate_date=data.rate_date,
        rate_type=kind.value,
    ).exists():
        raise BusinessRuleViolation(
            f"A {kind.value} rate {source.code}→{target.code} for {data.rate_date:%d %b %Y} already exists. "
            "Delete it first to correct it.",
            code="exchange_rate_exists",
        )
    return ExchangeRate.objects.create(
        group_id=group_id,
        from_currency=source,
        to_currency=target,
        rate_date=data.rate_date,
        rate_type=kind.value,
        rate=data.rate,
        source=rules.optional_text(data.source, "source", 60),
    )


def delete_exchange_rate(rate_id: UUID) -> None:
    rate = ExchangeRate.objects.filter(group_id=_group_id(), pk=rate_id).first()
    if rate is None:
        raise NotFound("Exchange rate not found.")
    rate.delete()


def rate_on(
    from_currency: str, to_currency: str, on: date, *, rate_type: str = RateType.SPOT.value
) -> Decimal | None:
    """Latest rate on or before ``on``; the inverse of the opposite pair when only that exists."""
    if from_currency == to_currency:
        return Decimal(1)
    rows = ExchangeRate.objects.filter(group_id=_group_id(), rate_type=rate_type, rate_date__lte=on)
    direct = (
        rows.filter(Q(from_currency_id=from_currency) & Q(to_currency_id=to_currency))
        .order_by("-rate_date")
        .first()
    )
    inverse = (
        rows.filter(Q(from_currency_id=to_currency) & Q(to_currency_id=from_currency))
        .order_by("-rate_date")
        .first()
    )
    if direct and (inverse is None or direct.rate_date >= inverse.rate_date):
        return direct.rate
    if inverse:
        return (Decimal(1) / inverse.rate).quantize(Decimal("0.00000001"))
    return None


# --- parties: queries ------------------------------------------------------------------------------
def parties(*, role: str = "", status: str = "", search: str = "") -> QuerySet[Party]:
    rows = Party.objects.filter(group_id=_group_id()).select_related("country")
    if role:
        rows = rows.filter(roles__role=role.upper())
    if status:
        rows = rows.filter(status=status.upper())
    term = " ".join(search.split())[:100]
    if term:
        rows = rows.filter(
            Q(code__icontains=term) | Q(name__icontains=term) | Q(short_name__icontains=term)
            | Q(name_key__contains=rules.name_key(term) or term.upper())
            | Q(tax_ids__icontains=term.upper())
        )  # fmt: skip
    return rows.prefetch_related("roles").distinct().order_by("code")


def get_party(party_id: UUID) -> Party:
    party = (
        Party.objects.filter(group_id=_group_id(), pk=party_id)
        .select_related("country", "default_currency", "parent_party", "merged_into", "approved_by")
        .prefetch_related("roles", "companies__company", "addresses", "contacts", "certifications")
        .first()
    )
    if party is None:
        raise NotFound("Party not found.")
    return party


def _locked_party(party_id: UUID, row_version: int | None = None) -> Party:
    party = Party.objects.select_for_update().filter(group_id=_group_id(), pk=party_id).first()
    if party is None:
        raise NotFound("Party not found.")
    if row_version is not None:
        _check_version(party, row_version)
    return party


def role_codes(party: Party) -> list[str]:
    return sorted(r.role for r in party.roles.all())


@dataclass(frozen=True, slots=True)
class SimilarParty:
    party: Party
    reason: str  # NAME, SIMILAR_NAME or TAX_ID
    score: float


def similar_parties(
    name: str, tax_ids: Mapping[str, str] | None = None, *, exclude: UUID | None = None
) -> list[SimilarParty]:
    """Live parties that may be the same company: equal name key, similar name or a shared tax id."""
    group_rows = Party.objects.filter(group_id=_group_id(), status__in=_LIVE)
    if exclude is not None:
        group_rows = group_rows.exclude(pk=exclude)
    found: dict[UUID, SimilarParty] = {}

    clean = " ".join((name or "").split())
    if len(clean) >= 2:
        key = rules.name_key(clean)
        if key:
            for party in group_rows.filter(name_key=key)[:_MAX_SIMILAR]:
                found[party.pk] = SimilarParty(party, "NAME", 1.0)
        # ``trigram_similar`` (the % operator) uses the trigram index; pg_trgm ignores case.
        scored = (
            group_rows.filter(name__trigram_similar=clean)
            .annotate(score=TrigramSimilarity("name", clean))
            .filter(score__gte=DUPLICATE_SIMILARITY)
            .order_by("-score")[:_MAX_SIMILAR]
        )
        for party in scored:
            found.setdefault(party.pk, SimilarParty(party, "SIMILAR_NAME", round(float(party.score), 2)))

    taxes = rules.clean_tax_ids(tax_ids) if tax_ids else {}
    if taxes:
        tax_q = Q()
        for kind, value in taxes.items():
            tax_q |= Q(tax_ids__contains={kind: value})
        for party in group_rows.filter(tax_q)[:_MAX_SIMILAR]:
            found[party.pk] = SimilarParty(party, "TAX_ID", 1.0)

    return sorted(found.values(), key=lambda s: (-s.score, s.party.code))[:_MAX_SIMILAR]


def _guard_duplicates(party: Party, *, confirmed: bool) -> None:
    matches = similar_parties(
        party.name, party.tax_ids, exclude=party.pk if not party._state.adding else None
    )
    if not matches:
        return
    if not confirmed:
        raise PossibleDuplicate(
            details={"duplicates": [f"{m.party.code} — {m.party.name} ({m.party.status})" for m in matches]}
        )
    audit.record(
        action="CONFIRM_NOT_DUPLICATE",
        entity_type="masters.party",
        entity_id=str(party.pk),
        changes={"name": party.name, "similar_to": [m.party.code for m in matches]},
        group_id=party.group_id,
    )


# --- parties: rules needing the database -----------------------------------------------------------
def _check_code_free(group_id: UUID, code: str, exclude: UUID | None) -> None:
    rows = Party.objects.filter(group_id=group_id, code=code)
    if exclude is not None:
        rows = rows.exclude(pk=exclude)
    if rows.exists():
        raise ValidationFailed(
            details={"code": [f"{code} is already used. Codes are never reused, even for old parties."]}
        )


def _check_parent(party: Party, parent_id: UUID | None, roles: Iterable[PartyRole]) -> Party | None:
    if parent_id is None:
        if PartyRole.BRAND in roles:
            raise ValidationFailed(
                details={"parent_party_id": ["A brand needs its owner (the buyer that owns it)."]}
            )
        return None
    if parent_id == party.pk:
        raise ValidationFailed(details={"parent_party_id": ["A party cannot be its own parent."]})
    parent = Party.objects.filter(group_id=party.group_id, pk=parent_id).first()
    if parent is None:
        raise ValidationFailed(details={"parent_party_id": ["Parent party not found."]})
    if parent.status in (PartyStatus.MERGED, PartyStatus.REJECTED):
        raise ValidationFailed(details={"parent_party_id": [f"{parent.code} is {parent.status.lower()}."]})
    if PartyRole.BRAND in roles and not set(role_codes(parent)) & {r.value for r in BRAND_OWNER_ROLES}:
        raise ValidationFailed(
            details={"parent_party_id": [f"{parent.code} is not a customer, so it cannot own a brand."]}
        )
    # Walk up to make sure the new parent is not below this party.
    seen = {party.pk}
    cursor: Party | None = parent
    for _ in range(_MAX_PARENT_DEPTH):
        if cursor is None:
            return parent
        if cursor.pk in seen:
            raise ValidationFailed(
                details={"parent_party_id": ["This would make a loop of parent companies."]}
            )
        seen.add(cursor.pk)
        cursor = cursor.parent_party
    raise ValidationFailed(details={"parent_party_id": ["The chain of parent companies is too deep."]})


def _check_companies(group_id: UUID, company_ids: Sequence[UUID]) -> list[UUID]:
    wanted = list(dict.fromkeys(company_ids))
    if not wanted:
        return []
    ctx = _ctx()
    allowed = set(Company.objects.filter(group_id=group_id, pk__in=wanted).values_list("pk", flat=True))
    unknown = [c for c in wanted if c not in allowed or not ctx.can_access_company(c)]
    if unknown:
        raise ValidationFailed(
            details={"company_ids": ["You can only link companies of your group that you have access to."]}
        )
    return wanted


def _check_role_removal(party: Party, removed: set[str]) -> None:
    owner_roles = {r.value for r in BRAND_OWNER_ROLES}
    if removed & owner_roles and not (set(role_codes(party)) - removed) & owner_roles:
        brands = party.children.filter(roles__role=PartyRole.BRAND).values_list("code", flat=True)[:5]
        if brands:
            raise BusinessRuleViolation(f"{party.code} owns brands ({', '.join(brands)}). Move them first.")
    if PartyRole.CUSTOMER in removed and party.seasons.exists():
        raise BusinessRuleViolation(f"{party.code} has its own season calendar, so it must stay a customer.")


def _apply(
    party: Party, values: Mapping[str, Any], *, creating: bool
) -> tuple[list[PartyRole] | None, list[UUID] | None]:
    """Validate and copy ``values`` onto ``party``. Returns the new roles and companies, if given."""
    if "code" in values:
        code = rules.clean_code(values["code"])
        if code != party.code:
            if not creating and party.status != PartyStatus.DRAFT:
                raise BusinessRuleViolation(
                    "The code cannot change after approval; it appears in document numbers."
                )
            _check_code_free(party.group_id, code, None if creating else party.pk)
            party.code = code
    if "name" in values:
        party.name = rules.clean_name(values["name"])
        party.name_key = rules.name_key(party.name)
    if "short_name" in values:
        party.short_name = rules.optional_text(values["short_name"], "short_name", 60)
    if "country_code" in values:
        party.country = _country(values["country_code"])
    if "business_scope" in values or "country_code" in values:
        party.business_scope = rules.check_scope(
            values.get("business_scope", party.business_scope), party.country_id
        )
    if "tax_ids" in values:
        party.tax_ids = rules.clean_tax_ids(values["tax_ids"])
    if "default_currency" in values:
        code = values["default_currency"]
        party.default_currency = _active_currency(code, "default_currency") if code else None
    if "is_related_party" in values:
        party.is_related_party = bool(values["is_related_party"])
    if "website" in values:
        party.website = rules.optional_text(values["website"], "website", 200)
    if "notes" in values:
        party.notes = (values["notes"] or "").strip()[:1000]

    roles = rules.clean_roles(values["roles"]) if "roles" in values else None
    effective_roles = (
        roles if roles is not None else [PartyRole(r) for r in ([] if creating else role_codes(party))]
    )
    if "parent_party_id" in values or roles is not None:
        parent_id = values.get("parent_party_id", party.parent_party_id)
        party.parent_party = _check_parent(party, parent_id, effective_roles)
    companies = _check_companies(party.group_id, values["company_ids"]) if "company_ids" in values else None
    return roles, companies


def _write_roles(party: Party, roles: list[PartyRole]) -> None:
    current = set(role_codes(party))
    wanted = {r.value for r in roles}
    removed = current - wanted
    if removed:
        _check_role_removal(party, removed)
        PartyRoleAssignment.objects.filter(party=party, role__in=removed).delete()
    PartyRoleAssignment.objects.bulk_create(
        [
            PartyRoleAssignment(group_id=party.group_id, party=party, role=role, created_by_id=_ctx().user_id)
            for role in sorted(wanted - current)
        ]
    )


def _write_companies(party: Party, company_ids: list[UUID]) -> None:
    current = set(PartyCompany.objects.filter(party=party).values_list("company_id", flat=True))
    wanted = set(company_ids)
    PartyCompany.objects.filter(party=party, company_id__in=current - wanted).delete()
    PartyCompany.objects.bulk_create(
        [
            PartyCompany(group_id=party.group_id, party=party, company_id=cid, created_by_id=_ctx().user_id)
            for cid in company_ids
            if cid not in current
        ]
    )


def _save(party: Party) -> None:
    try:
        with transaction.atomic():
            party.save()
    except IntegrityError as exc:
        if "party_code_uq" in str(exc):
            raise ValidationFailed(details={"code": [f"{party.code} is already used."]}) from exc
        raise


# --- parties: commands -----------------------------------------------------------------------------
def create_party(data: PartyInput, *, confirm_not_duplicate: bool = False) -> Party:
    party = Party(group_id=_group_id(), status=PartyStatus.DRAFT)
    values = {k: getattr(data, k) for k in PARTY_FIELDS}
    new_roles, companies = _apply(party, values, creating=True)
    roles = new_roles or []  # always given on create: clean_roles refuses an empty list
    _guard_duplicates(party, confirmed=confirm_not_duplicate)
    _save(party)
    _write_roles(party, roles)
    _write_companies(party, companies or [])
    if PartyRole.FACTORY in roles:
        FactoryProfile.objects.create(group_id=party.group_id, party=party)
    if PartyRole.MATERIAL_SUPPLIER in roles:
        SupplierProfile.objects.create(group_id=party.group_id, party=party)
    return get_party(party.pk)


def update_party(
    party_id: UUID, row_version: int, values: Mapping[str, Any], *, confirm_not_duplicate: bool = False
) -> Party:
    unknown = set(values) - PARTY_FIELDS
    if unknown:
        raise ValidationFailed(details={k: ["This field cannot be changed here."] for k in sorted(unknown)})
    party = _locked_party(party_id, row_version)
    if party.status not in EDITABLE_STATUSES:
        raise InvalidStateTransition(
            f"A party that is {party.status.lower().replace('_', ' ')} cannot be changed."
        )
    old_name, old_taxes = party.name_key, dict(party.tax_ids)
    roles, companies = _apply(party, values, creating=False)
    if party.name_key != old_name or party.tax_ids != old_taxes:
        _guard_duplicates(party, confirmed=confirm_not_duplicate)
    _save(party)
    if roles is not None:
        _write_roles(party, roles)
        if PartyRole.FACTORY in roles:
            FactoryProfile.objects.get_or_create(party=party, defaults={"group_id": party.group_id})
        if PartyRole.MATERIAL_SUPPLIER in roles:
            SupplierProfile.objects.get_or_create(party=party, defaults={"group_id": party.group_id})
    if companies is not None:
        _write_companies(party, companies)
    return get_party(party.pk)


def submit_party(party_id: UUID, row_version: int) -> Party:
    ctx = _ctx()
    party = _locked_party(party_id, row_version)
    if party.status != PartyStatus.DRAFT:
        raise InvalidStateTransition("Only a draft party can be sent for approval.")
    if not party.roles.exists():
        raise ValidationFailed(details={"roles": ["Choose at least one role before submitting."]})
    company_id = ctx.active_company_id or next(iter(ctx.company_ids), None)
    if company_id is None:
        raise BusinessRuleViolation("Choose the company you are working in before submitting.")
    party.status = PartyStatus.PENDING_APPROVAL
    party.status_reason = ""
    party.save()
    approvals.submit(
        approvals.SubmitApproval(
            doc_type=DOC_TYPE,
            subject_type=SUBJECT_TYPE,
            subject_id=party.pk,
            subject_ref=party.code,
            subject_title=f"{party.name} · {', '.join(role_codes(party))}",
            subject_path=f"/masters/parties/{party.pk}",
            company_id=company_id,
            attributes={"roles": ",".join(role_codes(party)), "country": party.country_id},
        )
    )
    return get_party(party.pk)


def change_status(party_id: UUID, row_version: int, target: str, reason: str) -> Party:
    party = _locked_party(party_id, row_version)
    try:
        wanted = PartyStatus(target)
    except ValueError as exc:
        raise ValidationFailed(details={"status": ["Choose ACTIVE, ON_HOLD or BLOCKED."]}) from exc
    rules.check_manual_transition(PartyStatus(party.status), wanted)
    text = rules.optional_text(reason, "reason", 300)
    if wanted is not PartyStatus.ACTIVE and not text:
        raise ValidationFailed(details={"reason": ["Say why the party is put on hold or blocked."]})
    party.status = wanted
    party.status_reason = text
    party.save()
    return get_party(party.pk)


def merge_party(party_id: UUID, row_version: int, into_id: UUID, reason: str) -> Party:
    if party_id == into_id:
        raise ValidationFailed(details={"into_party_id": ["Choose a different party to merge into."]})
    text = rules.required_text(reason, "reason", 300)
    # Lock both rows in a fixed order so two opposite merges cannot deadlock.
    first, second = sorted([party_id, into_id])
    locked = {
        p.pk: p
        for p in Party.objects.select_for_update()
        .filter(group_id=_group_id(), pk__in=[first, second])
        .order_by("pk")
    }
    party, target = locked.get(party_id), locked.get(into_id)
    if party is None:
        raise NotFound("Party not found.")
    if target is None:
        raise ValidationFailed(details={"into_party_id": ["Party to merge into not found."]})
    _check_version(party, row_version)
    if party.status not in MERGEABLE_STATUSES:
        raise InvalidStateTransition(
            "Only an approved party can be merged. Withdraw or reject a draft instead."
        )
    if target.status != PartyStatus.ACTIVE:
        raise ValidationFailed(
            details={"into_party_id": [f"{target.code} must be active to receive a merge."]}
        )
    if target.merged_into_id is not None or target.parent_party_id == party.pk:
        raise ValidationFailed(details={"into_party_id": [f"{target.code} cannot receive this merge."]})
    if Party.objects.filter(parent_party=party).exclude(status=PartyStatus.MERGED).exists():
        raise BusinessRuleViolation(
            f"Move the brands and companies under {party.code} to {target.code} first."
        )
    party.status = PartyStatus.MERGED
    party.merged_into = target
    party.status_reason = text
    party.save()
    _move_team_customers(party, target)
    for account in CompanyBankAccount.objects.filter(bank=party):
        account.bank = target
        account.save()
    return get_party(party.pk)


def _move_team_customers(party: Party, target: Party) -> None:
    """The teams that served the duplicate now serve the party it was merged into."""
    served = set(
        BusinessTeamCustomer.objects.filter(party=target).values_list("business_team_id", "company_id")
    )
    for row in BusinessTeamCustomer.objects.filter(party=party):
        if (row.business_team_id, row.company_id) in served:
            row.delete()
        else:
            row.party = target
            row.save()


# --- profiles, addresses, contacts, certificates ---------------------------------------------------
def _require_role(party: Party, role: PartyRole) -> None:
    if role.value not in role_codes(party):
        raise BusinessRuleViolation(f"{party.code} is not a {role.value.lower().replace('_', ' ')}.")


def _editable(party_id: UUID) -> Party:
    party = _locked_party(party_id)
    if party.status not in EDITABLE_STATUSES:
        raise InvalidStateTransition(
            f"A party that is {party.status.lower().replace('_', ' ')} cannot be changed."
        )
    return party


def set_factory_profile(party_id: UUID, data: FactoryProfileInput) -> FactoryProfile:
    party = _editable(party_id)
    _require_role(party, PartyRole.FACTORY)
    profile, _ = FactoryProfile.objects.select_for_update().get_or_create(
        party=party, defaults={"group_id": party.group_id}
    )
    profile.capabilities = rules.clean_choices(data.capabilities, FactoryCapability, "capabilities")
    profile.monthly_capacity_pcs = rules.check_range(
        data.monthly_capacity_pcs, "monthly_capacity_pcs", 1, MAX_CAPACITY
    )
    profile.sewing_lines = rules.check_range(data.sewing_lines, "sewing_lines", 0, 5000)
    profile.employee_count = rules.check_range(data.employee_count, "employee_count", 0, 1_000_000)
    profile.notes = (data.notes or "").strip()[:1000]
    profile.save()
    return profile


def set_supplier_profile(party_id: UUID, data: SupplierProfileInput) -> SupplierProfile:
    party = _editable(party_id)
    _require_role(party, PartyRole.MATERIAL_SUPPLIER)
    profile, _ = SupplierProfile.objects.select_for_update().get_or_create(
        party=party, defaults={"group_id": party.group_id}
    )
    profile.material_categories = rules.clean_choices(
        data.material_categories, MaterialCategory, "material_categories"
    )
    profile.lead_time_days = rules.check_range(data.lead_time_days, "lead_time_days", 0, MAX_LEAD_TIME_DAYS)
    profile.minimum_order = rules.optional_text(data.minimum_order, "minimum_order", 200)
    profile.notes = (data.notes or "").strip()[:1000]
    profile.save()
    return profile


def _fill_address(address: PartyAddress, data: AddressInput) -> None:
    try:
        address.address_type = AddressType(data.address_type).value
    except ValueError as exc:
        raise ValidationFailed(details={"address_type": ["Choose an address type."]}) from exc
    address.label = rules.optional_text(data.label, "label", 60)
    address.line1 = rules.required_text(data.line1, "line1", 200)
    address.line2 = rules.optional_text(data.line2, "line2", 200)
    address.city = rules.required_text(data.city, "city", 100)
    address.state = rules.optional_text(data.state, "state", 100)
    address.postal_code = rules.optional_text(data.postal_code, "postal_code", 20)
    address.country = _country(data.country_code)
    address.is_default = data.is_default


def _clear_default_address(party: Party, address_type: str, keep: UUID | None) -> None:
    for other in PartyAddress.objects.select_for_update().filter(
        party=party, address_type=address_type, is_default=True
    ):
        if other.pk != keep:
            other.is_default = False
            other.save()


def add_address(party_id: UUID, data: AddressInput) -> PartyAddress:
    party = _editable(party_id)
    address = PartyAddress(group_id=party.group_id, party=party)
    _fill_address(address, data)
    if address.is_default:
        _clear_default_address(party, address.address_type, None)
    elif not PartyAddress.objects.filter(party=party, address_type=address.address_type).exists():
        address.is_default = True  # the first address of a type is its default
    address.save()
    return address


def update_address(party_id: UUID, address_id: UUID, row_version: int, data: AddressInput) -> PartyAddress:
    party = _editable(party_id)
    address = PartyAddress.objects.select_for_update().filter(party=party, pk=address_id).first()
    if address is None:
        raise NotFound("Address not found.")
    _check_version(address, row_version)
    _fill_address(address, data)
    if address.is_default:
        _clear_default_address(party, address.address_type, address.pk)
    address.save()
    return address


def delete_address(party_id: UUID, address_id: UUID) -> None:
    party = _editable(party_id)
    deleted, _ = PartyAddress.objects.filter(party=party, pk=address_id).delete()
    if not deleted:
        raise NotFound("Address not found.")


def _fill_contact(contact: PartyContact, data: ContactInput) -> None:
    contact.name = rules.required_text(data.name, "name", 120)
    contact.job_title = rules.optional_text(data.job_title, "job_title", 100)
    contact.email = rules.clean_email(data.email)
    contact.phone = rules.clean_phone(data.phone)
    contact.receives_documents = data.receives_documents
    contact.is_primary = data.is_primary
    if contact.receives_documents and not contact.email:
        raise ValidationFailed(
            details={"email": ["A contact who receives documents needs an e-mail address."]}
        )


def _clear_primary(party: Party, keep: UUID | None) -> None:
    for other in PartyContact.objects.select_for_update().filter(party=party, is_primary=True):
        if other.pk != keep:
            other.is_primary = False
            other.save()


def add_contact(party_id: UUID, data: ContactInput) -> PartyContact:
    party = _editable(party_id)
    contact = PartyContact(group_id=party.group_id, party=party)
    _fill_contact(contact, data)
    if contact.is_primary:
        _clear_primary(party, None)
    contact.save()
    return contact


def update_contact(party_id: UUID, contact_id: UUID, row_version: int, data: ContactInput) -> PartyContact:
    party = _editable(party_id)
    contact = PartyContact.objects.select_for_update().filter(party=party, pk=contact_id).first()
    if contact is None:
        raise NotFound("Contact not found.")
    _check_version(contact, row_version)
    _fill_contact(contact, data)
    if contact.is_primary:
        _clear_primary(party, contact.pk)
    contact.save()
    return contact


def delete_contact(party_id: UUID, contact_id: UUID) -> None:
    party = _editable(party_id)
    deleted, _ = PartyContact.objects.filter(party=party, pk=contact_id).delete()
    if not deleted:
        raise NotFound("Contact not found.")


def _fill_certification(cert: FactoryCertification, data: CertificationInput) -> None:
    try:
        cert.cert_type = CertificationType(data.cert_type).value
    except ValueError as exc:
        raise ValidationFailed(details={"cert_type": ["Choose a certification."]}) from exc
    cert.certificate_no = rules.optional_text(data.certificate_no, "certificate_no", 60)
    cert.issued_by = rules.optional_text(data.issued_by, "issued_by", 100)
    rules.check_period(data.valid_from, data.valid_until)
    cert.valid_from, cert.valid_until = data.valid_from, data.valid_until


def _check_cert_unique(cert: FactoryCertification) -> None:
    rows = FactoryCertification.objects.filter(
        party_id=cert.party_id, cert_type=cert.cert_type, certificate_no=cert.certificate_no
    ).exclude(pk=cert.pk)
    if rows.exists():
        raise ValidationFailed(details={"certificate_no": ["This certificate is already recorded."]})


def add_certification(party_id: UUID, data: CertificationInput) -> FactoryCertification:
    party = _editable(party_id)
    _require_role(party, PartyRole.FACTORY)
    cert = FactoryCertification(group_id=party.group_id, party=party)
    _fill_certification(cert, data)
    _check_cert_unique(cert)
    cert.save()
    return cert


def update_certification(
    party_id: UUID, cert_id: UUID, row_version: int, data: CertificationInput
) -> FactoryCertification:
    party = _editable(party_id)
    cert = FactoryCertification.objects.select_for_update().filter(party=party, pk=cert_id).first()
    if cert is None:
        raise NotFound("Certificate not found.")
    _check_version(cert, row_version)
    _fill_certification(cert, data)
    _check_cert_unique(cert)
    cert.save()
    return cert


def delete_certification(party_id: UUID, cert_id: UUID) -> None:
    party = _editable(party_id)
    deleted, _ = FactoryCertification.objects.filter(party=party, pk=cert_id).delete()
    if not deleted:
        raise NotFound("Certificate not found.")


# --- seasons ---------------------------------------------------------------------------------------
def seasons(
    *, year: int | None = None, buyer_id: UUID | None = None, active: bool | None = None, search: str = ""
) -> QuerySet[Season]:
    rows = Season.objects.filter(group_id=_group_id()).select_related("buyer")
    if year is not None:
        rows = rows.filter(year=year)
    if buyer_id is not None:
        rows = rows.filter(buyer_id=buyer_id)
    if active is not None:
        rows = rows.filter(is_active=active)
    term = " ".join(search.split())[:60]
    if term:
        rows = rows.filter(Q(code__icontains=term) | Q(name__icontains=term))
    return rows.order_by("-year", "sequence", "code")


def get_season(season_id: UUID) -> Season:
    season = Season.objects.filter(group_id=_group_id(), pk=season_id).select_related("buyer").first()
    if season is None:
        raise NotFound("Season not found.")
    return season


def _fill_season(season: Season, data: SeasonInput) -> None:
    values = rules.clean_season(data.code, data.name, data.season_type, data.year)
    rows = Season.objects.filter(group_id=season.group_id, code=values.code).exclude(pk=season.pk)
    if rows.exists():
        raise ValidationFailed(details={"code": [f"Season {values.code} already exists."]})
    season.code, season.name, season.season_type, season.year = (
        values.code,
        values.name,
        values.season_type.value,
        values.year,
    )
    rules.check_period(data.start_date, data.end_date, "end_date")
    season.start_date, season.end_date = data.start_date, data.end_date
    season.sequence = rules.check_range(data.sequence, "sequence", 0, 999) or 0
    season.is_active = data.is_active
    if data.buyer_id is None:
        season.buyer = None
    else:
        buyer = Party.objects.filter(group_id=season.group_id, pk=data.buyer_id).first()
        if buyer is None or PartyRole.CUSTOMER not in role_codes(buyer):
            raise ValidationFailed(details={"buyer_id": ["Choose a buyer."]})
        if buyer.status != PartyStatus.ACTIVE and buyer.pk != season.buyer_id:
            raise ValidationFailed(details={"buyer_id": [f"{buyer.code} is not active."]})
        season.buyer = buyer


def create_season(data: SeasonInput) -> Season:
    season = Season(group_id=_group_id())
    _fill_season(season, data)
    season.save()
    return season


def update_season(season_id: UUID, row_version: int, data: SeasonInput) -> Season:
    season = Season.objects.select_for_update().filter(group_id=_group_id(), pk=season_id).first()
    if season is None:
        raise NotFound("Season not found.")
    _check_version(season, row_version)
    _fill_season(season, data)
    season.save()
    return get_season(season.pk)
