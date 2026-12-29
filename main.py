import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramUnauthorizedError
from aiogram.fsm.storage.memory import SimpleEventIsolation
from aiogram.types import BotCommand, ErrorEvent
from aiogram.utils.token import TokenValidationError

from config import Settings
from handlers import router
from services.ai_service import Assistant


async def on_error(event: ErrorEvent) -> bool:
    # Не записываем исключения SDK и содержимое обновлений в журнал.
    logging.error("Не удалось обработать событие (%s)", type(event.exception).__name__)
    message = event.update.message
    if event.update.callback_query:
        message = event.update.callback_query.message
    if message and message.chat.type == "private":
        try:
            await message.answer("Не удалось выполнить действие. Повторите или откройте /start.")
        except TelegramAPIError:
            pass
    return True


async def main() -> None:
    settings = Settings.load()
    if not settings.token:
        print("BOT_TOKEN не задан. Скопируйте .env.example в .env рядом с main.py, "
              "вставьте токен от @BotFather в BOT_TOKEN и повторите запуск.")
        return
    dp = Dispatcher(events_isolation=SimpleEventIsolation())
    dp.include_router(router)
    dp.errors.register(on_error)
    try:
        async with Bot(settings.token, default=DefaultBotProperties(parse_mode=ParseMode.HTML,
                                                                   link_preview_is_disabled=True)) as bot:
            await bot.set_my_commands([
                BotCommand(command="start", description="Главное меню"),
                BotCommand(command="id", description="Мой Telegram ID"),
                BotCommand(command="clear", description="Удалить данные из памяти"),
            ])
            print("MarketMind AI запущен. Для остановки нажмите Ctrl+C.")
            await dp.start_polling(bot, assistant=Assistant(settings), close_bot_session=False)
    except (TokenValidationError, TelegramUnauthorizedError):
        print("Проверьте BOT_TOKEN в .env и перезапустите бота.")
    except (TelegramAPIError, OSError, TimeoutError):
        print("Не удалось подключиться к Telegram. Проверьте соединение и настройки бота.")


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    for library in ("openai", "httpx", "httpcore", "aiogram"):
        logging.getLogger(library).setLevel(logging.CRITICAL)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
