from dataclasses import dataclass
from datetime import date

import pandas as pd

from .file_parser import COST, DATE, FEES, NAME, PRICE, QTY, parse_file

MONTHS = "Январь Февраль Март Апрель Май Июнь Июль Август Сентябрь Октябрь Ноябрь Декабрь".split()
REVENUE, PROFIT = "Выручка", "Прибыль"
EXPENSES = [COST, *FEES]
LOW_MARGIN = 10


def percent(value: int, base: int) -> float | None:
    return 100 * value / base if base else None


def growth(value: int, base: int) -> float | None:
    return percent(value - base, base) if base > 0 else None


def difference(value: float | None, base: float | None) -> float | None:
    return value - base if value is not None and base is not None else None


@dataclass(frozen=True)
class Stats:
    units: int
    revenue: int
    costs: dict[str, int]

    @property
    def expense(self) -> int:
        return sum(self.costs.values())

    @property
    def profit(self) -> int:
        return self.revenue - self.expense

    @property
    def margin(self) -> float | None:
        return percent(self.profit, self.revenue)

    @property
    def drr(self) -> float | None:
        return percent(self.costs["Реклама"], self.revenue)

    @property
    def profit_per_unit(self) -> int | None:
        if not self.units:
            return None
        value = (abs(self.profit) + self.units // 2) // self.units
        return -value if self.profit < 0 else value

    @property
    def average(self) -> int | None:
        return (self.revenue + self.units // 2) // self.units if self.units else None


@dataclass
class Period:
    label: str
    missing_days: int
    total: Stats
    products: dict[str, Stats]
    daily: dict[int, tuple[int, int]]

    def ranking(self, by: str = "profit") -> list[str]:
        return sorted(self.products, key=lambda n: getattr(self.products[n], by), reverse=True)

    @property
    def losses(self) -> list[str]:
        return [n for n in reversed(self.ranking()) if self.products[n].profit < 0]

    @property
    def low(self) -> list[str]:
        return [n for n, s in self.products.items() if s.margin is not None and s.margin < LOW_MARGIN]


@dataclass
class Report:
    current: Period
    previous: Period | None

    @property
    def warning(self) -> str:
        gaps = [f"{p.label} — дней без записей {p.missing_days}"
                for p in (self.current, self.previous) if p and p.missing_days]
        return "⚠️ Период может быть неполным. " + ". ".join(gaps) + "." if gaps else ""

    @property
    def impact(self) -> dict[str, int]:
        if not self.previous:
            return {}
        a, b = self.current.products, self.previous.products
        return {n: (a[n].profit if n in a else 0) - (b[n].profit if n in b else 0)
                for n in sorted(a.keys() | b.keys())}

    @property
    def cost_changes(self) -> dict[str, int]:
        if not self.previous:
            return {}
        return {k: self.current.total.costs[k] - self.previous.total.costs[k] for k in EXPENSES}


def summarize(frame: pd.DataFrame, month: pd.Period) -> Period:
    def stats(row: dict) -> Stats:
        return Stats(int(row[QTY]), int(row[REVENUE]), {k: int(row[k]) for k in EXPENSES})

    totals = frame.groupby(NAME)[[QTY, REVENUE, *EXPENSES]].sum()
    products = {n: stats(r) for n, r in totals.to_dict("index").items()}
    daily = {day.day: (int(rev), int(profit)) for day, rev, profit in
             frame.groupby(DATE)[[REVENUE, PROFIT]].sum().itertuples(name=None)}
    return Period(f"{MONTHS[month.month-1]} {month.year}", month.days_in_month - len(daily),
                  stats(totals.sum().to_dict()), products, daily)


def analyze(filename: str, data: bytes) -> Report:
    frame = parse_file(filename, data)
    frame[REVENUE] = frame[QTY] * frame[PRICE]
    frame[COST] *= frame[QTY]
    frame[PROFIT] = frame[REVENUE] - frame[EXPENSES].sum(axis=1)
    months = frame[DATE].map(lambda day: day.year * 12 + day.month)
    last: date = frame[DATE].max()
    month = pd.Period(year=last.year, month=last.month, freq="M")
    current = summarize(frame[months == months.max()], month)
    prior = frame[months == months.max() - 1]
    return Report(current, None if prior.empty else summarize(prior, month - 1))
