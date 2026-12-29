import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import openai
import pytest
from aiogram import Bot, Dispatcher
from aiogram.types import Message, Update

import main
from config import DATA, Settings
from handlers import router, sessions
from services.ai_service import Assistant
from services.analytics import analyze


@pytest.fixture(scope="module")
def demo():
    return analyze("demo.xlsx", (DATA / "demo_sales.xlsx").read_bytes())


def test_config(tmp_path):
    path = tmp_path / ".env"
    path.write_text("AI_ALLOWED_USER_IDS=22, 33\nOPENAI_API_KEY=dummy", encoding="utf8")
    config = Settings.load(path)
    assert config.can_use_gpt(22) and not config.can_use_gpt(42) and config.can_use_gpt(33)
    assert "dummy" not in repr(config)
    assert not Settings(key="dummy").can_use_gpt(22)
    assert not Settings(allowed=frozenset({22})).can_use_gpt(22)


def test_no_external_request(demo):
    with patch("services.ai_service.AsyncOpenAI") as client:
        for key, user, consent in [("", 7, True), ("dummy", 3, True), ("dummy", 7, False)]:
            ai = Assistant(Settings(key=key, allowed=frozenset({7})))
            result = asyncio.run(ai.answer(user, demo, "Вопрос", "loss", consent))
            assert "Портативная колонка" in result
        client.assert_not_called()


def test_mocked_gpt_and_rate_limit(demo):
    ai = Assistant(Settings(key="dummy", allowed=frozenset({7})))
    with patch("services.ai_service.AsyncOpenAI") as sdk:
        create = AsyncMock(return_value=SimpleNamespace(output_text="Ответ", status="completed"))
        sdk.return_value.__aenter__.return_value.responses.create = create
        assert asyncio.run(ai.answer(7, demo, "Мой вопрос", "custom", True)) == "🤖 Ответ GPT\n\nОтвет"
        assert "20 секунд" in asyncio.run(ai.answer(7, demo, "Вопрос", "custom", True))
        create.assert_awaited_once()
        data = create.await_args.kwargs
        assert "Мой вопрос" in data["input"] and data["store"] is False
        assert data["model"] == "gpt-6-luna"


@pytest.mark.parametrize("error,expected", [(401, "авторизации"), (429, "баланс"), (0, "ожидания")])
def test_sdk_errors(demo, error, expected):
    ai = Assistant(Settings(key="dummy", allowed=frozenset({7})))
    exc = TimeoutError()
    if error:
        response = httpx.Response(error, request=httpx.Request("POST", "https://example.org"))
        cls = openai.AuthenticationError if error == 401 else openai.RateLimitError
        exc = cls("hidden", response=response, body={"code": "insufficient_quota"})
    with patch("services.ai_service.AsyncOpenAI") as sdk:
        sdk.return_value.__aenter__.return_value.responses.create = AsyncMock(side_effect=exc)
        result = asyncio.run(ai.answer(7, demo, "Вопрос", "loss", True))
        assert expected in result and "hidden" not in result and "Портативная колонка" in result


def test_start_without_token(capsys):
    with patch.object(Settings, "load", return_value=Settings()):
        asyncio.run(main.main())
    assert "BOT_TOKEN" in capsys.readouterr().out


def test_polling_without_openai():
    with patch.object(Settings, "load", return_value=Settings(token="1:dummy")), \
         patch.object(Bot, "set_my_commands", new_callable=AsyncMock), \
         patch.object(Dispatcher, "include_router"), \
         patch.object(Dispatcher, "start_polling", new_callable=AsyncMock) as polling:
        asyncio.run(main.main())
        polling.assert_awaited_once()
        assert not polling.await_args.kwargs["assistant"].settings.key


def test_telegram_flow():
    asyncio.run(simulate_chat())


async def simulate_chat():
    """Подменяем транспорт. Фильтры, FSM, клавиатуры и обработчики настоящие."""
    bot = Bot("1:dummy")
    dp = Dispatcher()
    dp.include_router(router)
    ai = Assistant(Settings(key="dummy", allowed=frozenset({8})))
    calls = []

    def buttons():
        return {button.callback_data for row in calls[-1].reply_markup.inline_keyboard for button in row}

    async def transport(bot, method, **kwargs):
        calls.append(method)
        if method.__api_method__ == "sendPhoto":
            return Message.model_validate(dict(
                message_id=99, date=1, chat=dict(id=method.chat_id, type="private"),
                photo=[dict(file_id=f"image-{len(calls)}", file_unique_id="photo", width=720, height=1000)]
            )).as_(bot)
        if method.__api_method__ in ("sendMessage", "sendDocument", "editMessageText"):
            return Message.model_validate(dict(message_id=100, date=1, text=getattr(method, "text", None),
                                               chat=dict(id=method.chat_id, type="private"))).as_(bot)
        return True

    async def send(user, action):
        person = dict(id=user, first_name="Тест", is_bot=False)
        msg = {"chat": {"id": user, "type": "private"}, "from": person, "date": 1, "message_id": 100}
        if action.startswith("/") or " " in action:
            body = {"message": {**msg, "text": action}}
        elif action == "file":
            body = {"message": {**msg, "document": dict(file_id="1", file_unique_id="1",
                                                       file_name="test.xlsx", file_size=500)}}
        else:
            body = {"callback_query": {"from": person, "id": "123", "data": action,
                                       "message": msg, "chat_instance": "abc"}}
        await dp.feed_update(bot, Update.model_validate(dict(update_id=len(calls), **body)), assistant=ai)
        last = calls[-2] if calls[-1].__api_method__ == "deleteMessage" else calls[-1]
        return getattr(last, "text", "") or ""

    async def download(doc, destination):
        destination.write((DATA / "template.xlsx").read_bytes())

    try:
        with patch.object(bot.session, "make_request", side_effect=transport), \
             patch.object(bot, "download", side_effect=download), \
             patch("services.ai_service.AsyncOpenAI") as client:
            assert "MarketMind" in await send(7, "/start")
            assert "7" in await send(7, "/id")
            assert "Загрузка" in await send(7, "upload")
            await send(7, "template")
            assert calls[-1].__api_method__ == "sendDocument"
            assert "Финансовый" in await send(7, "demo")
            dashboard_id = sessions[7].photo_ids[False]
            for action in ("dashboard", "dashboard", "expenses", "dashboard"):
                await send(7, action)
                assert [m.__api_method__ for m in calls[-2:]] == ["sendPhoto", "sendMessage"]
                if action == "dashboard":
                    assert calls[-2].photo == dashboard_id
                    assert "Финансовый" in calls[-1].text
                else:
                    assert sessions[7].photo_ids[True] != dashboard_id
            assert "Страница 2" in await send(7, "items:1")
            for cmd in ("top", "sales", "losses", "impact", "low", "expenses", "dashboard",
                        "tips", "help", "home", "ask", "custom"):
                assert await send(7, cmd)
            assert "Демо-режим" in await send(7, "ask")
            assert "custom" not in buttons()
            assert "Демо-режим" in await send(7, "Мой вопрос")
            assert "Демо-режим" in await send(7, "q:why")
            assert "Сначала" in await send(8, "dashboard")
            await send(8, "file")
            assert sessions[7].report.current.label != sessions[8].report.current.label
            assert "заменит" in await send(8, "demo")
            assert not sessions[8].is_demo
            await send(8, "ask")
            assert "custom" in buttons()
            assert "Разрешить" in await send(8, "Мой вопрос")
            assert "не отправлен" in await send(8, "local")
            client.assert_not_called()
            create = AsyncMock(return_value=SimpleNamespace(output_text="<test>", status="completed"))
            client.return_value.__aenter__.return_value.responses.create = create
            await send(8, "q:ads")
            assert "&lt;test&gt;" in await send(8, "yes")
            create.assert_awaited_once()
            current = sessions[8]
            current.first_panel_id = 101
            assert "устарела" in await send(8, "q:why")
            create.assert_awaited_once()
            await send(8, "/clear")
            assert 7 in sessions and 8 not in sessions
            await send(7, "/clear")
    finally:
        sessions.clear()
        await bot.session.close()
