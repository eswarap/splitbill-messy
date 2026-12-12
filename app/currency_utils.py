import re
from decimal import Decimal, InvalidOperation


AMOUNT_PATTERN = re.compile(r"^(0|[1-9]\d*)\.(\d{2})$")


def parse_amount(value):
    if not isinstance(value, str):
        raise ValueError("amount")
    match = AMOUNT_PATTERN.fullmatch(value.strip())
    if match is None:
        raise ValueError("amount")
    try:
        amount = Decimal(value.strip())
    except InvalidOperation as exc:
        raise ValueError("amount") from exc
    if amount <= 0:
        raise ValueError("amount")
    return amount


def to_float(value):
    return float(parse_amount(value))


def round_rupees(value):
    amount = parse_amount(value) if isinstance(value, str) else Decimal(str(value))
    return float(amount)


def as_money(value):
    if isinstance(value, str):
        amount = parse_amount(value)
    else:
        amount = Decimal(str(value))
    return f"{amount:.2f}"
