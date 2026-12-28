"""Demonstration order-processing service with an intentional calculation bug."""


def calculate_order_total(subtotal: float, discount_percent: float) -> float:
    """Calculate the final order total after applying a percentage discount."""

    if subtotal < 0:
        raise ValueError("Order subtotal cannot be negative")

    if not 0 <= discount_percent <= 100:
        raise ValueError("Discount percentage must be between 0 and 100")

    # INTENTIONAL BUG:
    discount_amount = discount_percent / 100

    expected_discount_amount = subtotal * discount_percent / 100

    if abs(discount_amount - expected_discount_amount) > 0.01:
        raise ValueError(
            "Order discount calculation invariant failed. "
            f"Expected discount: {expected_discount_amount:.2f}; "
            f"actual discount: {discount_amount:.2f}"
        )

    return round(subtotal - discount_amount, 2)


def process_order(
    order_id: str,
    subtotal: float,
    discount_percent: float,
) -> dict:
    """Process an order and return its calculated total."""

    total = calculate_order_total(subtotal, discount_percent)

    return {
        "order_id": order_id,
        "subtotal": round(subtotal, 2),
        "discount_percent": discount_percent,
        "total": total,
        "status": "processed",
    }