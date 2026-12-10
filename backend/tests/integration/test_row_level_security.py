import pytest
from django.db import DatabaseError, transaction

from fortunex.platform.tenancy.models import Company, Location
from fortunex.shared_kernel.application.context import RequestContext

pytestmark = pytest.mark.postgres


def ctx_for(tenant, *companies):
    return RequestContext(
        correlation_id="t", group_id=tenant["group"].id, company_ids=tuple(c.id for c in companies)
    )


def test_only_granted_company_rows_are_visible(tenant, as_app_role):
    with as_app_role(ctx_for(tenant, tenant["fx"])):
        assert list(Location.objects.values_list("code", flat=True)) == ["HKG"]


def test_no_context_sees_nothing(tenant, as_app_role):
    with as_app_role(None):
        assert Location.objects.count() == 0
        assert Company.objects.count() == 0


def test_cannot_write_into_other_company(tenant, as_app_role):
    with as_app_role(ctx_for(tenant, tenant["fx"])), pytest.raises(DatabaseError), transaction.atomic():
        Location.objects.create(
            company=tenant["ig"],
            code="X1",
            name="x",
            location_type="OFFICE",
            country_code="AE",
            timezone="Asia/Dubai",
        )


def test_company_table_is_group_scoped(tenant, as_app_role):
    other_group_ctx = RequestContext(correlation_id="t", group_id=tenant["fx"].id)  # any foreign uuid
    with as_app_role(other_group_ctx):
        assert Company.objects.count() == 0
    with as_app_role(ctx_for(tenant, tenant["fx"])):
        assert Company.objects.count() == 2  # whole group; API narrows to granted companies
