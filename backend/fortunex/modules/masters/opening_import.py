"""Enter the opening master data when a company starts using the ERP (guide §9).

Everything goes through the normal services, so every rule of §3 counts here too. What is already in
the ERP is left exactly as it is. Two things differ from entering a party by hand:

* A party marked ``ACTIVE`` in the workbook is usable at once. It was approved in the system it comes
  from; ``approved_by`` stays empty and the audit trail says ``OPENING_DATA`` with the reason.
* A possible duplicate inside the workbook is reported for the operator instead of stopping the import.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from uuid import UUID

from django.db import transaction

from fortunex.modules.masters import services
from fortunex.modules.masters.domain import rules
from fortunex.modules.masters.domain.opening import PARTY_STATUSES, Row, WorkbookUnreadable
from fortunex.modules.masters.domain.rules import PartyRole, PartyStatus
from fortunex.modules.masters.models import BusinessTeamCustomer, Party, Season
from fortunex.platform.access.public import team_by_code
from fortunex.platform.audit import writer as audit
from fortunex.platform.tenancy.models import Company
from fortunex.shared_kernel.domain.errors import DomainError, ValidationFailed


@dataclass(slots=True)
class OpeningReport:
    added: dict[str, int] = field(default_factory=dict)
    kept: dict[str, int] = field(default_factory=dict)
    check: list[str] = field(default_factory=list)  # entered, but worth a look
    problems: list[str] = field(default_factory=list)  # not possible: nothing may be saved


class OpeningImport:
    """One workbook for one group. Runs inside the caller's transaction and request context."""

    def __init__(self, group_id: UUID, reason: str) -> None:
        self.group_id = group_id
        self.reason = rules.required_text(reason, "reason", 250)
        self.report = OpeningReport()
        self.companies = dict(Company.objects.filter(group_id=group_id).values_list("code", "pk"))
        self.new: set[str] = set()  # parties this run created; only those get addresses and contacts

    def run(self, sheets: Mapping[str, Sequence[Row]]) -> OpeningReport:
        parties = sheets.get("Parties", ())
        # Owners first: a brand needs its buyer.
        self._each([r for r in parties if not r["owner"]], self._party)
        self._each([r for r in parties if r["owner"]], self._party)
        self._each(sheets.get("Addresses", ()), self._address)
        self._each(sheets.get("Contacts", ()), self._contact)
        self._each(sheets.get("Seasons", ()), self._season)
        self._each(sheets.get("Teams", ()), self._team)
        return self.report

    def _each(self, rows: Sequence[Row], enter: Callable[[Row], bool]) -> None:
        for row in rows:
            try:
                with transaction.atomic():  # a refused row leaves nothing behind
                    count = self.report.added if enter(row) else self.report.kept
            except DomainError as exc:
                text = " ".join(line for lines in exc.details.values() for line in lines) or exc.message
                self.report.problems.append(f"{row.where}: {text}")
            except WorkbookUnreadable as exc:
                self.report.problems.append(str(exc))
            else:
                count[row.sheet] = count.get(row.sheet, 0) + 1

    def _find(self, code: str) -> Party:
        party = Party.objects.filter(group_id=self.group_id, code=code.upper()).first()
        if party is None:
            raise ValidationFailed(details={"party": [f"There is no party {code}."]})
        return party

    # --- one row each: True = added, False = it was there already ----------------------------------
    def _party(self, row: Row) -> bool:
        status = row["status"].upper()
        if status not in PARTY_STATUSES:
            raise ValidationFailed(details={"status": ["Write ACTIVE or DRAFT."]})
        code, name = rules.clean_code(row["code"]), rules.clean_name(row["name"])
        known = Party.objects.filter(group_id=self.group_id, code=code).first()
        if known is not None:
            if known.name_key != rules.name_key(name):
                raise ValidationFailed(details={"code": [f"{code} is already {known.name}."]})
            return False
        unknown = [c for c in row.many("companies") if c not in self.companies]
        if unknown:
            raise ValidationFailed(details={"companies": [f"Unknown company {', '.join(unknown)}."]})
        for other in services.similar_parties(name):
            self.report.check.append(f"{code} {name} looks like {other.party.code} {other.party.name}")
        party = services.create_party(
            services.PartyInput(
                code=code,
                name=name,
                roles=row.many("roles"),
                country_code=row["country"],
                business_scope=row["scope"].upper() or rules.BusinessScope.INTERNATIONAL.value,
                default_currency=row["currency"] or None,
                parent_party_id=self._find(row["owner"]).pk if row["owner"] else None,
                is_related_party=row.yes("related"),
                notes=row["note"],
                company_ids=[self.companies[c] for c in row.many("companies")],
            ),
            confirm_not_duplicate=True,
        )
        if status == PartyStatus.ACTIVE:
            self._open(party)
        self.new.add(code)
        return True

    def _open(self, party: Party) -> None:
        if party.parent_party is not None and party.parent_party.status != PartyStatus.ACTIVE:
            raise ValidationFailed(
                details={"owner": [f"{party.parent_party.code} is not active, so this stays a DRAFT."]}
            )
        party.status = PartyStatus.ACTIVE
        party.status_reason = f"Opening data: {self.reason}"
        party.save()
        audit.record(
            action="OPENING_DATA",
            entity_type="masters.party",
            entity_id=str(party.pk),
            changes={"code": party.code, "reason": self.reason},
            group_id=self.group_id,
        )

    def _address(self, row: Row) -> bool:
        party = self._find(row["party"])
        if party.code not in self.new:
            return False  # people keep the address book once the party is in the ERP
        services.add_address(
            party.pk,
            services.AddressInput(
                address_type=row["type"].upper(),
                label=row["label"],
                line1=row["line 1"],
                line2=row["line 2"],
                city=row["city"],
                state=row["state"],
                postal_code=row["postal code"],
                country_code=row["country"],
            ),
        )
        return True

    def _contact(self, row: Row) -> bool:
        party = self._find(row["party"])
        if party.code not in self.new:
            return False
        services.add_contact(
            party.pk,
            services.ContactInput(
                name=row["name"], email=row["email"], phone=row["phone"], is_primary=row.yes("primary")
            ),
        )
        return True

    def _season(self, row: Row) -> bool:
        code = rules.clean_season_code(row["code"])
        if Season.objects.filter(group_id=self.group_id, code=code).exists():
            return False
        services.create_season(
            services.SeasonInput(
                code=code,
                name=row["name"],
                season_type=row["type"].upper(),
                year=row.whole("year"),
                buyer_id=self._find(row["buyer"]).pk if row["buyer"] else None,
            )
        )
        return True

    def _team(self, row: Row) -> bool:
        team = team_by_code(self.group_id, row["team"].upper())
        if team is None:
            raise ValidationFailed(details={"team": [f"There is no team {row['team']}."]})
        party = self._find(row["buyer"])
        if not party.roles.filter(role=PartyRole.CUSTOMER).exists():
            raise ValidationFailed(details={"buyer": [f"{party.code} is not a buyer."]})
        _, added = BusinessTeamCustomer.objects.get_or_create(
            group_id=self.group_id, business_team_id=team, party=party, company=None,
            defaults={"note": rules.optional_text(row["note"], "note", 200)},
        )  # fmt: skip
        return added
