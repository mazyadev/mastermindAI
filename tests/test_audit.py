"""Регрессии по результатам проверки на независимых данных."""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import openai
import pytest

from config import DATA, Settings
from handlers import Session, load, sessions
from services.advice import local_answer
from services.ai_service import Assistant, context
from services.analytics import analyze
from services.charts import render
from services.file_parser import COLUMNS, TableError


def table(rows, sep=";"):
    return analyze("sales.csv", (sep.join(COLUMNS) + "\n" + "\n".join(rows)).encode())


@pytest.mark.parametrize("row", [
    "01.01.2026,Модель,2,100,55,40,10,5,4,1",
    "01.01.2026,Модель,2,100,40,10,5,4",
    "01.01.2026,Модель,2,100,40,10,5,4,1,",
])
def test_bad_csv_width(row):
    with pytest.raises(TableError, match="CSV №2"):
        table([row], ",")


def test_decimal_comma_and_extra_column():
    correct = '01.01.2026,"Модель, синий",2,"100,55",40,10,5,4,1'
    assert table([correct], ",").current.total.profit == 10110
    extra = ",".join(COLUMNS) + ",Код\n" + correct + ",X5"
    assert analyze("x.csv", extra.encode()).current.total.profit == 10110


def test_recommendations_have_economic_basis():
    r = table(["01.11.2026;Блок;1;50;100;0;0;0;0"])
    answer = local_answer(r, "loss")
    assert "50 ₽" in answer and "закупку" in answer and "сэкономить" not in answer
    assert r.current.total.profit_per_unit == -5000
    assert table(["01.11.2026;A;0;0;0;0;0;0;0"]).current.total.profit_per_unit is None


def test_rates_and_unit_profit():
    r = table(["01.11.2026;А;1;100;50;0;0;0;0", "01.12.2026;А;2;90;60;0;0;0;0"])
    answer = local_answer(r, "why")
    assert "+140%" in answer and "+80%" in answer and "с 50 ₽ до 30 ₽" in answer


def test_inflected_product_and_daily_sales():
    rows = [f"11.12.2026;Аксессуар {n};1;100;50;0;0;5;0" for n in range(60)]
    r = table(rows + ["11.12.2026;Беспроводные наушники;1;90;50;0;0;3;0"])
    data = json.loads(context(r, "Какие затраты у беспроводных наушников?"))
    item = data["выборка товаров"][0]
    assert item["товар"] == "Беспроводные наушники"
    assert item["сейчас"]["прибыль на единицу"] == 37
    days = json.loads(context(r, "Какая выручка 11 декабря?"))
    assert days["дни по всем товарам (выручка, прибыль)"]["Декабрь 2026"]["11"] == [6090, 2737]


def test_random_workbook_control_totals():
    path = DATA / "check_sales_73567642.xlsx"
    r = analyze(path.name, path.read_bytes())
    assert r.previous.total.profit == 80509874
    assert r.current.total.profit == 57229687
    assert sum(r.impact.values()) == -23280187
    assert r.current.losses == ["Складной стул", "Питьевая система"]
    assert r.impact["Походный рюкзак"] == min(r.impact.values()) == -8049953
    assert r.current.daily[15] == (14676904, 2345383)
    assert r.current.total.profit_per_unit == 21009
    assert r.previous.total.profit_per_unit == 36546


def test_disjoint_dates():
    rows = [f"{d}.11.2026;Товар;1;10;20;0;0;0;0" for d in ("01", "30")]
    assert render(table(rows)).startswith(b"\x89PNG")


@pytest.fixture(scope="module")
def demo():
    return analyze("demo.xlsx", (DATA / "demo_sales.xlsx").read_bytes())


def test_failed_delivery_preserves_last_report(demo):
    uid = 702
    old = sessions[uid] = Session(demo, consent=True)
    status = AsyncMock(message_id=7)
    msg = SimpleNamespace(chat=SimpleNamespace(id=uid), bot=None,
                          answer=AsyncMock(side_effect=[status, TimeoutError()]))
    try:
        with patch.object(Session, "picture", new_callable=AsyncMock):
            asyncio.run(load(msg, True))
        assert sessions[uid] is old and sessions[uid].consent
        status.delete.assert_not_called()
        assert "Предыдущий отчёт" in status.edit_text.await_args.args[0]
    finally:
        sessions.pop(uid, None)


@pytest.mark.parametrize("status,text,expected", [
    ("incomplete", "", "Локальный расчёт"),
    ("completed", "а" * 4000, "Ответ сокращён"),
    ("completed", "Итог из тестового транспорта", "Ответ GPT"),
])
def test_real_sdk_offline(demo, status, text, expected):
    def transport(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/responses"
        body = json.loads(request.content)
        assert not body["store"] and "прибыль на единицу" in body["input"]
        assert body["model"] == "gpt-6-luna" and body["reasoning"]["effort"] == "none"
        return httpx.Response(200, json={
            "id": "resp_mock", "object": "response", "created_at": 1, "model": body["model"],
            "status": status, "output": [{"type": "message", "id": "m", "role": "assistant",
                "status": status, "content": [{"type": "output_text", "text": text, "annotations": []}]}],
        })

    def client(**kwargs):
        return openai.AsyncOpenAI(**kwargs, base_url="https://example.invalid/v1",
                                  http_client=httpx.AsyncClient(transport=httpx.MockTransport(transport)))

    ai = Assistant(Settings(key="dummy", allowed=frozenset({7})))
    with patch("services.ai_service.AsyncOpenAI", side_effect=client):
        result = asyncio.run(ai.answer(7, demo, "Почему падает прибыль?", "why", True))
    assert expected in result and len(result) < 4000
