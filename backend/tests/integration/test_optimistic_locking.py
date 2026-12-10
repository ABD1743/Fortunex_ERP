import pytest

from fortunex.platform.tenancy.models import Location
from fortunex.shared_kernel.domain.errors import ConcurrencyConflict

pytestmark = pytest.mark.postgres


def test_stale_write_is_rejected(tenant):
    first = Location.objects.get(pk=tenant["loc_fx"].pk)
    second = Location.objects.get(pk=tenant["loc_fx"].pk)
    first.name = "A"
    first.save()
    assert first.row_version == 2
    second.name = "B"
    with pytest.raises(ConcurrencyConflict):
        second.save()
