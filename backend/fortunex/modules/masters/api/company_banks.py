"""API of the companies' bank accounts. Numbers leave the server masked, except through ``numbers``."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from fortunex.modules.masters import company_banks as banks
from fortunex.modules.masters.domain.banking import BankPurpose
from fortunex.modules.masters.models import BANK_PURPOSE_CHOICES, CompanyBankAccount
from fortunex.modules.masters.permissions import (
    MANAGE_COMPANY_BANKS,
    VERIFY_COMPANY_BANKS,
    VIEW_BANK_NUMBERS,
)
from fortunex.shared_kernel.application.authorization import has_permission
from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain.errors import AccessDenied

TAGS = ["masters"]


class CompanyBankAccountSerializer(serializers.ModelSerializer):
    company_code = serializers.CharField(source="company.code", read_only=True)
    company_name = serializers.CharField(source="company.legal_name", read_only=True)
    bank_code = serializers.CharField(source="bank.code", read_only=True)
    bank_name = serializers.CharField(source="bank.name", read_only=True)
    currency = serializers.CharField(source="currency_id", read_only=True, allow_null=True)
    verified_by = serializers.CharField(source="verified_by.display_name", read_only=True, default=None)
    details_changed_by = serializers.CharField(source="details_changed_by.display_name", read_only=True)
    entered_by_me = serializers.SerializerMethodField()

    class Meta:
        model = CompanyBankAccount
        fields = (
            "id",
            "company_id",
            "company_code",
            "company_name",
            "bank_code",
            "bank_name",
            "beneficiary_name",
            "branch_name",
            "bank_address",
            "swift_code",
            "account_no_masked",
            "iban_masked",
            "numbers_differ",
            "currency",
            "purpose",
            "is_default_collection",
            "is_active",
            "details_changed_by",
            "entered_by_me",
            "verified_by",
            "verified_at",
            "row_version",
        )
        read_only_fields = fields

    def get_entered_by_me(self, row: CompanyBankAccount) -> bool:
        ctx = current_context()
        return ctx is not None and row.details_changed_by_id == ctx.user_id


class BankAccountUpdateSerializer(serializers.Serializer):
    """Fields left out stay as they are; an empty ``account_no`` or ``iban`` removes the number."""

    row_version = serializers.IntegerField(min_value=1)
    bank_name = serializers.CharField(max_length=200, required=False)
    swift_code = serializers.CharField(max_length=15, required=False)
    beneficiary_name = serializers.CharField(max_length=200, required=False)
    branch_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    bank_address = serializers.CharField(max_length=300, required=False, allow_blank=True)
    account_no = serializers.CharField(max_length=60, required=False, allow_blank=True)
    iban = serializers.CharField(max_length=60, required=False, allow_blank=True)
    currency = serializers.CharField(max_length=3, required=False, allow_null=True, allow_blank=True)
    purpose = serializers.ChoiceField(choices=BANK_PURPOSE_CHOICES, required=False)
    is_default_collection = serializers.BooleanField(required=False)
    is_active = serializers.BooleanField(required=False)


class BankAccountCreateSerializer(BankAccountUpdateSerializer):
    row_version = None  # type: ignore[assignment]
    company_id = serializers.UUIDField()
    bank_name = serializers.CharField(max_length=200)
    swift_code = serializers.CharField(max_length=15)
    purpose = serializers.ChoiceField(choices=BANK_PURPOSE_CHOICES, default=BankPurpose.BOTH.value)


class BankAccountVersionSerializer(serializers.Serializer):
    row_version = serializers.IntegerField(min_value=1)


class BankNumbersSerializer(serializers.Serializer):
    account_no = serializers.CharField(read_only=True)
    iban = serializers.CharField(read_only=True)


def _valid(serializer_class: type[serializers.Serializer], request: Request) -> dict[str, Any]:
    data = serializer_class(data=request.data)
    data.is_valid(raise_exception=True)
    return dict(data.validated_data)


def _require(allowed: bool) -> None:
    if not allowed:
        raise AccessDenied("You may not do this for the bank accounts of this company.")


def _answer(row: CompanyBankAccount, code: int = status.HTTP_200_OK) -> Response:
    return Response(CompanyBankAccountSerializer(row).data, status=code)


# The permission is checked in the company the account belongs to, not in the selected one.
class CompanyBankAccountListView(APIView):
    @extend_schema(tags=TAGS, responses=CompanyBankAccountSerializer(many=True))
    def get(self, request: Request) -> Response:
        return Response(CompanyBankAccountSerializer(banks.bank_accounts(), many=True).data)

    @extend_schema(
        tags=TAGS, request=BankAccountCreateSerializer, responses={201: CompanyBankAccountSerializer}
    )
    def post(self, request: Request) -> Response:
        values = _valid(BankAccountCreateSerializer, request)
        company_id: UUID = values.pop("company_id")
        _require(has_permission(current_context(), MANAGE_COMPANY_BANKS, company_id=company_id))
        return _answer(banks.create_bank_account(company_id, values), status.HTTP_201_CREATED)


class CompanyBankAccountDetailView(APIView):
    @extend_schema(tags=TAGS, request=BankAccountUpdateSerializer, responses=CompanyBankAccountSerializer)
    def patch(self, request: Request, pk: UUID) -> Response:
        row = banks.get_bank_account(pk)
        _require(has_permission(current_context(), MANAGE_COMPANY_BANKS, company_id=row.company_id))
        values = _valid(BankAccountUpdateSerializer, request)
        return _answer(banks.update_bank_account(pk, values.pop("row_version"), values))


class CompanyBankAccountVerifyView(APIView):
    @extend_schema(tags=TAGS, request=BankAccountVersionSerializer, responses=CompanyBankAccountSerializer)
    def post(self, request: Request, pk: UUID) -> Response:
        row = banks.get_bank_account(pk)
        _require(has_permission(current_context(), VERIFY_COMPANY_BANKS, company_id=row.company_id))
        values = _valid(BankAccountVersionSerializer, request)
        return _answer(banks.verify_bank_account(pk, values["row_version"]))


class CompanyBankAccountNumbersView(APIView):
    """POST, not GET: every look is recorded, and nothing on the way keeps a copy."""

    @extend_schema(tags=TAGS, request=None, responses=BankNumbersSerializer)
    def post(self, request: Request, pk: UUID) -> Response:
        row = banks.get_bank_account(pk)
        _require(has_permission(current_context(), VIEW_BANK_NUMBERS, company_id=row.company_id))
        answer = Response(BankNumbersSerializer(banks.reveal_numbers(pk)).data)
        answer["Cache-Control"] = "no-store"
        return answer
