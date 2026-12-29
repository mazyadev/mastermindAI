from .analytics import Report, difference, growth

NA = "нет данных"


def fmt(value: float | None, suffix: str = "", signed: bool = False, digits: int = 1) -> str:
    if value is None:
        return NA
    rounded = round(value, digits) or 0
    text = f"{abs(rounded):,.{digits}f}".rstrip("0").rstrip(".") if digits else f"{abs(rounded):,.0f}"
    sign = "−" if rounded < 0 else "+" if signed and rounded > 0 else ""
    return sign + text.replace(",", " ").replace(".", ",") + suffix


def money(value: int | None, signed: bool = False) -> str:
    if value is None:
        return NA
    rubles, cents = divmod(abs(value), 100)
    sign = "−" if value < 0 else "+" if signed and value > 0 else ""
    fraction = f",{cents:02d}" if cents else ""
    return sign + f"{rubles:,}".replace(",", " ") + fraction + " ₽"


def pct(value: float | None, signed: bool = False) -> str:
    return fmt(value, "%", signed)


def changes(report: Report) -> list[tuple[str, int | float]]:
    if not report.previous:
        return [("Без сравнения", 0)] * 4
    a, b = report.current.total, report.previous.total
    margin = difference(a.margin, b.margin)
    result = []
    for field in ("revenue", "profit", "margin", "units"):
        if field == "margin":
            result.append((fmt(margin, " п. п.", True), margin or 0))
            continue
        now, old = getattr(a, field), getattr(b, field)
        delta = now - old
        label = pct(growth(now, old), True) if old > 0 else (
            fmt(delta, " шт.", True) if field == "units" else money(delta, True))
        result.append((label, delta))
    return result
