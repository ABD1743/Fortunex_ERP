import pytest

from fortunex.shared_kernel.infrastructure.rls import company_rls, group_rls


def test_company_policy_sql():
    sql = company_rls("mer", "sale_order")
    assert '"mer"."sale_order"' in sql
    assert "ENABLE ROW LEVEL SECURITY" in sql
    assert "FORCE" not in sql  # owner (fx_migrator) stays exempt; see module docstring
    assert "company_id = ANY (core.fx_company_ids())" in sql


@pytest.mark.parametrize("bad", ["mer; DROP TABLE x", "Mer", "1abc", ""])
def test_rejects_unsafe_identifiers(bad):
    with pytest.raises(ValueError, match="Unsafe SQL identifier"):
        group_rls(bad, "t")
