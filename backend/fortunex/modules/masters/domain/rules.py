"""Master data rules (framework-free): codes, names, roles, statuses, profiles (guide §2–§3)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from fortunex.shared_kernel.domain.errors import InvalidStateTransition, ValidationFailed


class PartyRole(StrEnum):
    CUSTOMER = "CUSTOMER"
    BRAND = "BRAND"
    END_CUSTOMER = "END_CUSTOMER"
    FACTORY = "FACTORY"
    MATERIAL_SUPPLIER = "MATERIAL_SUPPLIER"
    FORWARDER = "FORWARDER"
    CARRIER = "CARRIER"
    CUSTOMS_BROKER = "CUSTOMS_BROKER"
    TRUCKER = "TRUCKER"
    CFS = "CFS"
    BANK = "BANK"
    TEST_LAB = "TEST_LAB"
    INSPECTION_AGENCY = "INSPECTION_AGENCY"
    COURIER = "COURIER"


#: Roles that may own a brand (``parent_party`` of a BRAND).
BRAND_OWNER_ROLES = frozenset({PartyRole.CUSTOMER, PartyRole.END_CUSTOMER})


class PartyStatus(StrEnum):
    DRAFT = "DRAFT"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    ACTIVE = "ACTIVE"
    ON_HOLD = "ON_HOLD"
    BLOCKED = "BLOCKED"
    REJECTED = "REJECTED"
    MERGED = "MERGED"


#: Status changes people make directly (approval and merge have their own commands).
MANUAL_TRANSITIONS: dict[PartyStatus, frozenset[PartyStatus]] = {
    PartyStatus.ACTIVE: frozenset({PartyStatus.ON_HOLD, PartyStatus.BLOCKED}),
    PartyStatus.ON_HOLD: frozenset({PartyStatus.ACTIVE, PartyStatus.BLOCKED}),
    PartyStatus.BLOCKED: frozenset({PartyStatus.ACTIVE, PartyStatus.ON_HOLD}),
}
EDITABLE_STATUSES = frozenset(
    {PartyStatus.DRAFT, PartyStatus.ACTIVE, PartyStatus.ON_HOLD, PartyStatus.BLOCKED}
)
MERGEABLE_STATUSES = frozenset({PartyStatus.ACTIVE, PartyStatus.ON_HOLD, PartyStatus.BLOCKED})


class BusinessScope(StrEnum):
    INTERNATIONAL = "INTERNATIONAL"
    DOMESTIC = "DOMESTIC"  # Bangladesh


DOMESTIC_COUNTRY = "BD"


class AddressType(StrEnum):
    BILLING = "BILLING"
    SHIPPING = "SHIPPING"
    FACTORY = "FACTORY"
    OFFICE = "OFFICE"
    NOTIFY = "NOTIFY"
    WAREHOUSE_DC = "WAREHOUSE_DC"


class FactoryCapability(StrEnum):
    WOVEN = "WOVEN"
    KNIT = "KNIT"
    SWEATER = "SWEATER"
    DENIM = "DENIM"
    OUTERWEAR = "OUTERWEAR"
    SWIMWEAR = "SWIMWEAR"
    INTIMATES = "INTIMATES"
    SPORTSWEAR = "SPORTSWEAR"
    WORKWEAR = "WORKWEAR"
    KIDSWEAR = "KIDSWEAR"
    HOME_TEXTILE = "HOME_TEXTILE"
    ACCESSORIES = "ACCESSORIES"
    PRINTING = "PRINTING"
    EMBROIDERY = "EMBROIDERY"
    WASHING = "WASHING"
    DYEING = "DYEING"


class CertificationType(StrEnum):
    AMFORI_BSCI = "AMFORI_BSCI"
    SEDEX_SMETA = "SEDEX_SMETA"
    WRAP = "WRAP"
    FCCA = "FCCA"
    BETTER_WORK = "BETTER_WORK"
    HIGG_FEM = "HIGG_FEM"
    HIGG_FSLM = "HIGG_FSLM"
    OEKO_TEX = "OEKO_TEX"
    GOTS = "GOTS"
    OCS = "OCS"
    GRS = "GRS"
    BCI = "BCI"
    ISO_9001 = "ISO_9001"
    ISO_14001 = "ISO_14001"
    RSC = "RSC"  # RMG Sustainability Council (former Accord)
    NIRAPON = "NIRAPON"
    OTHER = "OTHER"


class MaterialCategory(StrEnum):
    FABRIC = "FABRIC"
    YARN = "YARN"
    TRIMS = "TRIMS"
    ZIPPER = "ZIPPER"
    LABEL = "LABEL"
    THREAD = "THREAD"
    PACKING = "PACKING"
    ACCESSORIES = "ACCESSORIES"
    CHEMICAL = "CHEMICAL"


class SeasonType(StrEnum):
    SPRING = "SPRING"
    SUMMER = "SUMMER"
    FALL = "FALL"
    WINTER = "WINTER"
    HOLIDAY = "HOLIDAY"
    BUYER_CYCLE = "BUYER_CYCLE"
    YEAR = "YEAR"


class RateType(StrEnum):
    SPOT = "SPOT"
    BANK_BUY = "BANK_BUY"
    BANK_SELL = "BANK_SELL"
    BUDGET = "BUDGET"


TAX_ID_KINDS = frozenset({"BIN", "TIN", "VAT", "EIN", "TRN", "GST", "IEC"})

# --- limits ----------------------------------------------------------------------------------------
CODE_SQL = r"^[A-Z0-9]{2,8}$"
SEASON_CODE_SQL = r"^[A-Z0-9][A-Z0-9-]{1,19}$"
CURRENCY_SQL = r"^[A-Z]{3}$"
COUNTRY_SQL = r"^[A-Z]{2}$"
MAX_NAME = 200
MAX_CAPACITY = 10_000_000
MAX_LEAD_TIME_DAYS = 365
MIN_YEAR, MAX_YEAR = 2000, 2100
DUPLICATE_SIMILARITY = 0.55

_CODE = re.compile(CODE_SQL)
_SEASON_CODE = re.compile(SEASON_CODE_SQL)
_TAX_VALUE = re.compile(r"^[A-Z0-9][A-Z0-9 /\-]{2,39}$")
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[A-Za-z]{2,}$")
_PHONE = re.compile(r"^\+?[0-9 ()\-]{6,30}$")
# A house number first and a street word: "702 SW 8th St, Bentonville", "12/A, Road 5, Gulshan".
# "7 For All Mankind, LLC" and "21st Century Apparel" stay names.
_ADDRESS_LIKE = re.compile(r"^\s*\d+[\w/-]*[\s,]")
_STREET_WORD = re.compile(
    r"\b(ROAD|RD|STREET|ST|AVENUE|AVE|LANE|LN|HOUSE|HOLDING|FLOOR|FLR|SECTOR|BLOCK|SUITE|STE|PLOT|"
    r"BLVD|BOULEVARD|DRIVE|DR|HWY|HIGHWAY|WAY|PO BOX)\b",
    re.IGNORECASE,
)
_HAS_LETTER = re.compile(r"[^\W\d_]")
_LEGAL_SUFFIXES = re.compile(
    r"\b(LIMITED|LTD|INC|INCORPORATED|LLC|LLP|CORP|CORPORATION|CO|COMPANY|PVT|PRIVATE|PLC|GMBH|SA|SAS|"
    r"SPA|BV|AG|FZE|FZCO|FZ LLC|PTE|PTY|S DE RL DE CV|SA DE CV|THE)\b"
)


def _fail(field: str, message: str) -> ValidationFailed:
    return ValidationFailed(details={field: [message]})


# --- codes and names -------------------------------------------------------------------------------
def clean_code(value: str, field: str = "code") -> str:
    code = (value or "").strip().upper()
    if not _CODE.match(code):
        raise _fail(field, "Use 2–8 capital letters or digits, e.g. WAL or SSL.")
    return code


def clean_season_code(value: str) -> str:
    code = (value or "").strip().upper().replace(" ", "-")
    if not _SEASON_CODE.match(code):
        raise _fail("code", "Use 2–20 capital letters, digits or '-', e.g. S1-26 or FALL-2026.")
    return code


def clean_name(value: str, field: str = "name") -> str:
    name = " ".join(unicodedata.normalize("NFC", value or "").split())
    if len(name) < 2:
        raise _fail(field, "Enter the name.")
    if len(name) > MAX_NAME:
        raise _fail(field, f"Use at most {MAX_NAME} characters.")
    if not _HAS_LETTER.search(name):
        raise _fail(field, "A name needs letters.")
    if _ADDRESS_LIKE.match(name) and _STREET_WORD.search(name):
        raise _fail(
            field, "This looks like an address. Enter the company name; addresses go in the address book."
        )
    return name


def name_key(name: str) -> str:
    """Comparable form of a company name: case, accents, punctuation and legal suffixes removed.

    "Catalyst Creative Group, Inc." and "CATALYST CREATIVE GROUP" give the same key.
    """
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().upper()
    text = re.sub(r"(?<=\b[A-Z])\.(?=[A-Z]\b)", "", text)  # S.A. -> SA., L.L.C. -> LLC.
    text = text.replace("&", " AND ")
    text = re.sub(r"[^A-Z0-9 ]+", " ", text)
    text = _LEGAL_SUFFIXES.sub(" ", text)
    return " ".join(text.split())[:MAX_NAME]


# --- roles, scope, tax ids -------------------------------------------------------------------------
def clean_roles(values: Iterable[str]) -> list[PartyRole]:
    roles: list[PartyRole] = []
    for value in values:
        try:
            role = PartyRole(str(value).upper())
        except ValueError as exc:
            raise _fail("roles", f"'{value}' is not a party role.") from exc
        if role not in roles:
            roles.append(role)
    if not roles:
        raise _fail("roles", "Choose at least one role.")
    return roles


def check_scope(scope: str, country_code: str) -> BusinessScope:
    try:
        value = BusinessScope(scope)
    except ValueError as exc:
        raise _fail("business_scope", "Choose INTERNATIONAL or DOMESTIC.") from exc
    if value is BusinessScope.DOMESTIC and country_code != DOMESTIC_COUNTRY:
        raise _fail("business_scope", "Only parties in Bangladesh are domestic.")
    return value


def clean_tax_ids(values: Mapping[str, str] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for kind, raw in (values or {}).items():
        key = str(kind).strip().upper()
        if key not in TAX_ID_KINDS:
            raise _fail("tax_ids", f"'{kind}' is not a tax id kind ({', '.join(sorted(TAX_ID_KINDS))}).")
        value = " ".join(str(raw or "").upper().split())
        if not value:
            continue
        if not _TAX_VALUE.match(value):
            raise _fail("tax_ids", f"{key} must be 3–40 letters, digits, spaces, '-' or '/'.")
        out[key] = value
    return out


# --- status ----------------------------------------------------------------------------------------
def check_manual_transition(current: PartyStatus, target: PartyStatus) -> None:
    if target not in MANUAL_TRANSITIONS.get(current, frozenset()):
        raise InvalidStateTransition(
            f"A {current.value.lower().replace('_', ' ')} party cannot become {target.value}."
        )


# --- contacts and addresses ------------------------------------------------------------------------
def clean_email(value: str) -> str:
    email = (value or "").strip()
    if email and not _EMAIL.match(email):
        raise _fail("email", "Enter a valid e-mail address.")
    return email.lower()


def clean_phone(value: str) -> str:
    phone = " ".join((value or "").split())
    if phone and not _PHONE.match(phone):
        raise _fail("phone", "Use digits, spaces, '+', '-' and brackets only.")
    return phone


def required_text(value: str, field: str, max_length: int) -> str:
    text = " ".join((value or "").split())
    if not text:
        raise _fail(field, "This field is required.")
    if len(text) > max_length:
        raise _fail(field, f"Use at most {max_length} characters.")
    return text


def optional_text(value: str | None, field: str, max_length: int) -> str:
    text = " ".join((value or "").split())
    if len(text) > max_length:
        raise _fail(field, f"Use at most {max_length} characters.")
    return text


# --- profiles --------------------------------------------------------------------------------------
def clean_choices[E: StrEnum](values: Iterable[str], enum: type[E], field: str) -> list[str]:
    out: list[str] = []
    for value in values:
        try:
            item = enum(str(value).upper())
        except ValueError as exc:
            raise _fail(field, f"'{value}' is not allowed.") from exc
        if item.value not in out:
            out.append(item.value)
    return out


def check_range(value: int | None, field: str, low: int, high: int) -> int | None:
    if value is not None and not low <= value <= high:
        raise _fail(field, f"Must be between {low:,} and {high:,}.")
    return value


def check_period(start: date | None, end: date | None, field: str = "valid_until") -> None:
    if start and end and end < start:
        raise _fail(field, "The end date is before the start date.")


@dataclass(frozen=True, slots=True)
class SeasonValues:
    code: str
    name: str
    season_type: SeasonType
    year: int


def clean_season(code: str, name: str, season_type: str, year: int) -> SeasonValues:
    try:
        kind = SeasonType(season_type)
    except ValueError as exc:
        raise _fail("season_type", "Choose a season type.") from exc
    check_range(year, "year", MIN_YEAR, MAX_YEAR)
    return SeasonValues(clean_season_code(code), required_text(name, "name", 100), kind, year)
