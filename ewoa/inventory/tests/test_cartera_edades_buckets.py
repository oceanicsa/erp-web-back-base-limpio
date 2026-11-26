from ewoa.inventory.utils.cartera_edades_buckets import (
    BUCKET_LABELS_CARTERA_EDADES,
    bucket_index,
    bucket_labels,
)


def test_bucket_labels_fijos():
    assert bucket_labels() == ["1-30", "31-60", "61-90", "91+"]
    assert BUCKET_LABELS_CARTERA_EDADES == ("1-30", "31-60", "61-90", "91+")


def test_bucket_index_cubre_todos_los_dias_vencidos():
    assert bucket_index(1) == 0
    assert bucket_index(30) == 0
    assert bucket_index(31) == 1
    assert bucket_index(45) == 1
    assert bucket_index(60) == 1
    assert bucket_index(61) == 2
    assert bucket_index(90) == 2
    assert bucket_index(91) == 3
    assert bucket_index(500) == 3
