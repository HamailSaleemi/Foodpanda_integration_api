from decimal import Decimal, ROUND_CEILING, InvalidOperation
from typing import Any, Tuple

from config import ROUND_PRICE_UP_TO_FULL_RUPEE


def to_decimal(value: Any, default: str = "0") -> Decimal:
    try:
        if value is None or value == "":
            return Decimal(default)
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal(default)


def calculate_margin_percent(purprice: Decimal, saleprice: Decimal) -> Decimal:
    if saleprice <= 0:
        return Decimal("0")
    return ((saleprice - purprice) / saleprice) * Decimal("100")


def calculate_saleprice_for_target_margin(purprice: Decimal, target_margin_percent: Decimal) -> Decimal:
    """
    Margin formula:
        margin = (saleprice - purprice) / saleprice * 100

    Target saleprice:
        saleprice = purprice / (1 - target_margin_percent / 100)
    """
    divisor = Decimal("1") - (target_margin_percent / Decimal("100"))
    if divisor <= 0:
        raise ValueError("Invalid target margin percent.")

    price = purprice / divisor

    if ROUND_PRICE_UP_TO_FULL_RUPEE:
        return price.quantize(Decimal("1"), rounding=ROUND_CEILING)

    return price.quantize(Decimal("0.01"), rounding=ROUND_CEILING)


def normalize_barcode(raw_barcode: Any) -> Tuple[str, bool]:
    """
    Converts customicode/barcode to 14 digits using zero prefix.
    Example: 8966000010222 -> 08966000010222
    """
    barcode = "" if raw_barcode is None else str(raw_barcode).strip()

    if barcode == "":
        raise ValueError("Barcode/customicode is empty.")

    if not barcode.isdigit():
        raise ValueError(f"Barcode has non-digit characters: {barcode}")

    if len(barcode) < 14:
        return barcode.zfill(14), True

    return barcode, False


def safe_text(value: Any) -> str:
    return "" if value is None else str(value).strip()
