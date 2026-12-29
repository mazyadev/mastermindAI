import json
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import pytest
from PIL import Image

import views
from config import DATA
from generate_demo import verify
from services.advice import QUESTIONS, local_answer
from services.ai_service import context
from services.analytics import analyze, growth
from services.charts import render
from services.file_parser import COLUMNS, MAX_SIZE, TableError, parse_file
from services.formatting import money

HEAD = ";".join(COLUMNS)
ROW = "01.11.2026;Часы;2;100;40;10;5;4;1"


def report(*rows):
    return analyze("test.csv", "\n".join([HEAD, *rows]).encode())


def test_calculations():
    r = report(ROW)
    t = r.current.total
    assert t.revenue == 20000 and t.expense == 10000 and t.profit == 10000
    assert t.units == 2 and t.average == 10000
    assert t.margin == 50 and t.drr == 2 and t.costs["Себестоимость"] == 8000
    assert not r.previous and r.warning and not r.impact


def test_group_and_weighted_margin():
    p = report(ROW, ROW, "02.11.2026;ТВ;1;1000;900;0;0;0;0").current
    assert p.products["Часы"].revenue == 40000
    assert p.total.margin == pytest.approx(300 / 1400 * 100)
    assert p.total.average == 28000
    assert p.ranking("revenue") == ["ТВ", "Часы"]
    assert p.ranking() == ["Часы", "ТВ"]


def test_zero_and_negative():
    r = report("2026-01-01;А;0;0;50;5;5;5;0")
    t = r.current.total
    assert t.profit == -1500 and t.margin is t.average is t.drr is None
    assert r.current.losses == ["А"]
    assert "нет данных" in views.summary(r)
    assert "−15 ₽" in local_answer(r, "loss")
    assert render(r).startswith(b"\x89PNG")


@pytest.mark.parametrize("price", [0, 20])
def test_nonpositive_base(price):
    r = report(f"01.10.2026;Часы;1;{price};20;0;0;0;0", ROW)
    assert growth(r.current.total.profit, r.previous.total.profit) is None
    assert "≤ 0" in views.summary(r)


def test_comparison_and_disappearing_sku():
    r = report("01.12.2025;ТВ;1;10;0;0;0;0;0", ROW.replace("11.2026", "01.2026"))
    assert r.impact == {"ТВ": -1000, "Часы": 10000}
    assert r.cost_changes["Реклама"] == 400 and r.previous.label == "Декабрь 2025"
    assert growth(r.current.total.revenue, r.previous.total.revenue) == 1900
    assert not report(ROW, ROW.replace("11.2026", "09.2026")).previous


@pytest.mark.parametrize("encoding,sep", [("cp1251", ";"), ("utf-8-sig", ","), ("utf8", ";")])
def test_csv(encoding, sep):
    content = "\n" + HEAD.lower().replace("цена продажи", "  Цена   продажи ") + "\n\n" + ROW
    assert analyze("X.CSV", content.replace(";", sep).encode(encoding)).current.total.units == 2


def test_fractions_and_escape():
    r = report(ROW.replace("100", "1 000,55").replace("Часы", "<A&B>"))
    assert money(r.current.total.revenue) == "2 001,10 ₽"
    assert "&lt;A&amp;B&gt;" in views.summary(r)


@pytest.mark.parametrize("value", ["nan", "inf", "-10", "x", "", "2.555", "1e90", "5 2"])
def test_invalid_numbers(value):
    with pytest.raises(TableError, match="Цена продажи"):
        report(ROW.replace("100", value))


@pytest.mark.parametrize("row", [ROW.replace("01.11", "31.11"), ROW.replace("Часы", ""),
                                  ROW.replace(";2;", ";2.5;"), "", ";;;;"])
def test_invalid_rows(row):
    with pytest.raises(TableError):
        report(row)


def test_limits_and_columns():
    for name, raw in [("a.xlsx", b"bad"), ("a.csv", b"x" * (MAX_SIZE + 1)), ("a.xls", b"x"),
                      ("a.csv", HEAD.replace("Товар", "Код").encode()),
                      ("a.csv", (HEAD + ";Товар").encode())]:
        with pytest.raises(TableError):
            parse_file(name, raw)
    with pytest.raises(TableError, match="10 000"):
        report(*([ROW] * 10001))


def test_demo():
    r = analyze("demo.xlsx", (DATA / "demo_sales.xlsx").read_bytes())
    verify(r)
    assert sum(r.impact.values()) == r.current.total.profit - r.previous.total.profit
    assert len(views.products(r, "items", 1)[0]) < 4096
    assert "быстрее выручки" in local_answer(r, "ads")
    for topic in QUESTIONS:
        assert r.current.label in local_answer(r, topic)
    with ThreadPoolExecutor(2) as pool:
        images = pool.map(lambda flag: render(r, flag), [False, True])
        for png, height in zip(images, (2000, 1220)):
            with Image.open(BytesIO(png)) as image:
                assert image.size == (1440, height)
                image.verify()


def test_large_context():
    r = report(*(ROW.replace("Часы", f"Модель-{i}") for i in range(500)))
    raw = context(r, "Сколько приносит Модель-482?")
    items = json.loads(raw)["выборка товаров"]
    assert items[0]["товар"] == "Модель-482"
    assert len(raw) <= 18000 and len(items) <= 24 and "01.11.2026" not in raw
