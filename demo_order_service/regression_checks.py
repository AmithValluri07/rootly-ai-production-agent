from demo_order_service.order_service import process_order


def test_order_total_applies_percentage_discount():
    order = process_order(
        order_id="DEMO-1001",
        subtotal=1000.00,
        discount_percent=10,
    )
    assert order["total"] == 900.00


def test_order_without_discount_preserves_subtotal():
    order = process_order(
        order_id="DEMO-1002",
        subtotal=1000.00,
        discount_percent=0,
    )
    assert order["total"] == 1000.00