"""Tenancy: tenant group → companies (legal / selling entities) → locations (offices).

Database design §7.3. Country and currency are stored as ISO codes with format checks; they
become foreign keys to core.country / core.currency when the reference-data tables land (W2).
"""

from __future__ import annotations

from uuid import UUID

from django.db import models
from django.db.models import Q, Value
from django.db.models.functions import Coalesce, Upper

from fortunex.shared_kernel.infrastructure.models import (
    BaseModel,
    CompanyScopedModel,
    GroupScopedModel,
    schema_table,
)

CODE_PATTERN = r"^[A-Z0-9][A-Z0-9_-]{0,29}$"
NIL_UUID = UUID(int=0)


class TenantGroup(BaseModel):
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    reporting_currency = models.CharField(max_length=3, default="USD")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = schema_table("core", "tenant_group")
        constraints = [
            models.UniqueConstraint(Upper("code"), name="tenant_group_code_uq"),
            models.CheckConstraint(condition=Q(code__regex=CODE_PATTERN), name="tenant_group_code_fmt"),
            models.CheckConstraint(
                condition=Q(reporting_currency__regex=r"^[A-Z]{3}$"), name="tenant_group_ccy_fmt"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} — {self.name}"


class Company(GroupScopedModel):
    """A legal entity that buys and sells: Fortunex Limited (HK), Innovative Global (UAE), …"""

    code = models.CharField(max_length=30)
    legal_name = models.CharField(max_length=200)
    short_name = models.CharField(max_length=60, blank=True, default="")
    doc_prefix = models.CharField(
        max_length=4, help_text="Prefix used in document numbers, e.g. FL in FL-WAL-SSL-26110"
    )
    country_code = models.CharField(max_length=2)
    functional_currency = models.CharField(max_length=3, default="USD")
    fiscal_year_start_month = models.PositiveSmallIntegerField(default=4)
    timezone = models.CharField(max_length=64, default="UTC")
    tax_registration = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = schema_table("core", "company")
        constraints = [
            models.UniqueConstraint("group", "code", name="company_group_code_uq"),
            models.UniqueConstraint("group", "doc_prefix", name="company_group_doc_prefix_uq"),
            models.CheckConstraint(condition=Q(code__regex=CODE_PATTERN), name="company_code_fmt"),
            models.CheckConstraint(condition=Q(doc_prefix__regex=r"^[A-Z]{1,4}$"), name="company_prefix_fmt"),
            models.CheckConstraint(
                condition=Q(country_code__regex=r"^[A-Z]{2}$"), name="company_country_fmt"
            ),
            models.CheckConstraint(
                condition=Q(functional_currency__regex=r"^[A-Z]{3}$"), name="company_ccy_fmt"
            ),
            models.CheckConstraint(
                condition=Q(fiscal_year_start_month__gte=1, fiscal_year_start_month__lte=12),
                name="company_fy_month_range",
            ),
        ]
        ordering = ["code"]

    def __str__(self) -> str:
        return f"{self.code} — {self.legal_name}"


class LocationType(models.TextChoices):
    HEAD_OFFICE = "HEAD_OFFICE", "Head office"
    OFFICE = "OFFICE", "Office"
    LIAISON_OFFICE = "LIAISON_OFFICE", "Liaison office"
    SAMPLING_UNIT = "SAMPLING_UNIT", "Sampling unit"


class Location(CompanyScopedModel):
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    location_type = models.CharField(max_length=20, choices=LocationType.choices)
    country_code = models.CharField(max_length=2)
    timezone = models.CharField(max_length=64)
    address = models.JSONField(default=dict, blank=True)
    weekend_days = models.JSONField(
        default=list, blank=True, help_text="ISO weekday numbers that are off, e.g. [5, 6] for Fri–Sat"
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = schema_table("core", "location")
        constraints = [
            models.UniqueConstraint("company", "code", name="location_company_code_uq"),
            models.CheckConstraint(condition=Q(code__regex=CODE_PATTERN), name="location_code_fmt"),
            models.CheckConstraint(
                condition=Q(country_code__regex=r"^[A-Z]{2}$"), name="location_country_fmt"
            ),
        ]
        ordering = ["code"]

    def __str__(self) -> str:
        return f"{self.code} — {self.name}"


class BusinessHoliday(GroupScopedModel):
    """A non-working day for the whole group (``location`` NULL) or for one office.

    Weekly off-days are not stored here: they come from ``Location.weekend_days``. Together they
    form the business calendar used for SOP deadlines (database design §7.3).
    """

    location = models.ForeignKey(
        Location,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="holidays",
        db_column="location_id",
    )
    holiday_date = models.DateField()
    name = models.CharField(max_length=200)

    class Meta:
        db_table = schema_table("core", "business_holiday")
        constraints = [
            models.UniqueConstraint(
                "group",
                Coalesce("location", Value(NIL_UUID, output_field=models.UUIDField())),
                "holiday_date",
                name="business_holiday_scope_date_uq",
            ),
            models.CheckConstraint(condition=~Q(name=""), name="business_holiday_name_not_blank"),
        ]
        indexes = [models.Index(fields=["group", "holiday_date"], name="business_holiday_date_ix")]
        ordering = ["holiday_date"]

    def __str__(self) -> str:
        return f"{self.holiday_date} {self.name}"
