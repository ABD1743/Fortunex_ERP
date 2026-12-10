import uuid

from fortunex.shared_kernel.domain.ids import id_timestamp_ms, new_id


def test_new_id_is_uuid7_with_rfc_variant():
    value = new_id()
    assert value.version == 7
    assert value.variant == uuid.RFC_4122


def test_ids_are_strictly_increasing_within_process():
    ids = [new_id() for _ in range(20_000)]
    assert ids == sorted(ids)
    assert len(set(ids)) == len(ids)


def test_timestamp_round_trip():
    import time

    before = time.time_ns() // 1_000_000
    value = new_id()
    after = time.time_ns() // 1_000_000
    assert before <= id_timestamp_ms(value) <= after + 1
