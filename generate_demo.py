"""Воспроизводимые исходные продажи. Запуск из корня проекта."""
from datetime import date, timedelta
from pathlib import Path
from random import Random

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from services.analytics import Report, analyze, growth
from services.file_parser import COLUMNS

DATA = Path(__file__).resolve().parent / "data"

# Товар, цена, закупка, штук в день, доставка, ДРР в ноябре, %
CATALOG = [
    ("Беспроводные наушники", 2490, 1340, 3.6, 125, 16),
    ("Умные часы", 3990, 2380, 2.4, 140, 14),
    ("Портативная колонка", 2190, 1340, 2.5, 180, 17),
    ("Внешний аккумулятор", 1590, 910, 3.3, 135, 11),
    ("USB-C кабель", 490, 112, 8.5, 54, 7),
    ("Зарядное устройство", 1190, 470, 4.7, 85, 8),
    ("Чехол для смартфона", 690, 145, 7.3, 60, 7),
    ("Подставка для ноутбука", 1790, 980, 2.0, 170, 15),
    ("Компьютерная мышь", 1490, 620, 3.3, 88, 8),
    ("Светодиодная лампа", 590, 295, 4.6, 101, 14),
]


def sales() -> list[tuple]:
    rng = Random(202611)
    rows = []
    for offset in range(61):
        day = date(2026, 10, 1) + timedelta(days=offset)
        nov = day.month == 11
        demand = (1.22 if nov else 1) * (1.18 if day.weekday() >= 5 else 1)
        if nov and day.day in (11, 27):
            demand *= 1.48
        for name, price, cost, rate, shipping, ads in CATALOG:
            units = max(1, round(rate * demand * rng.uniform(.56, 1.42)))
            actual = round(price * rng.uniform(.96, 1.03))
            revenue = units * actual
            logistics = round(shipping * units * (1.25 if nov else 1) * rng.uniform(.94, 1.06))
            budget = round(revenue * (ads if nov else 6) / 100 * rng.uniform(.85, 1.15))
            rows.append((day, name, units, actual, cost, round(revenue * .15),
                         logistics, budget, round(revenue * rng.uniform(.01, .02))))
    return rows


def write_book(path: Path, rows: list[tuple]) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "Продажи"
    sheet.freeze_panes = "C2"
    sheet.sheet_view.showGridLines = False
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.sheet_properties.tabColor = "8B5CF6"
    sheet.append(COLUMNS)
    for row in rows:
        sheet.append(row)
    for idx, width in enumerate((16, 34, 18, 21, 22, 18, 18, 18, 24), 1):
        sheet.column_dimensions[get_column_letter(idx)].width = width
    sheet.auto_filter.ref = sheet.dimensions
    for i, row in enumerate(sheet, 1):
        sheet.row_dimensions[i].height = 32 if i == 1 else 21
        for j, cell in enumerate(row, 1):
            head = i == 1
            color = ("5236A3" if j < 6 else "175274") if head else ("EFF4FF" if i % 2 == 0 else "FFFFFF")
            cell.fill = PatternFill("solid", fgColor=color)
            cell.font = Font(name="Calibri", size=11, bold=head, color="FFFFFF" if head else "163C78")
            cell.alignment = Alignment(vertical="center", horizontal="left" if head or j == 2 else "right", indent=1)
            if not head:
                cell.number_format = {1: "dd/mm/yyyy", 2: "@", 3: "#,##0"}.get(j, '#,##0.00" ₽"')
    book.save(path)
    book.close()


def verify(report: Report) -> None:
    now, old = report.current, report.previous
    assert old and not report.warning and len(now.products) == 10
    a, b = now.total, old.total
    assert 20 <= growth(a.revenue, b.revenue) <= 30
    assert -25 <= growth(a.profit, b.profit) <= -10
    assert a.margin < b.margin and a.drr > b.drr
    assert a.costs["Реклама"] > 2 * b.costs["Реклама"]
    assert a.costs["Логистика"] > b.costs["Логистика"]
    assert len(now.losses) >= 2 and set(now.ranking("revenue")[:3]) & set(now.low)
    assert sum(s.margin >= 20 for s in now.products.values()) >= 2


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    rows = sales()
    demo = DATA / "demo_sales.xlsx"
    write_book(demo, rows)
    write_book(DATA / "template.xlsx", rows[:4])
    result = analyze(demo.name, demo.read_bytes())
    for period in (result.previous, result.current):
        t = period.total
        print(period.label, t.units, t.revenue / 100, t.profit / 100, t.margin, t.drr, t.costs)
    print("Динамика, %", growth(result.current.total.revenue, result.previous.total.revenue),
          growth(result.current.total.profit, result.previous.total.profit))
    for product, stats in result.current.products.items():
        print(product, stats.revenue / 100, stats.profit / 100, round(stats.margin, 2))
    verify(result)
    print("Сценарий подтверждён.")
