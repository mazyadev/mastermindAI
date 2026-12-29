import asyncio
import logging
from contextlib import suppress
from dataclasses import dataclass, field
from html import escape
from io import BytesIO

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (BufferedInputFile, CallbackQuery, FSInputFile,
                           InlineKeyboardMarkup, Message)

import keyboards as kb
import views
from config import DATA
from services.advice import DEMO, QUESTIONS, local_answer
from services.ai_service import Assistant
from services.analytics import Report, analyze
from services.charts import render
from services.file_parser import TableError, check_file

router = Router()
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.message.chat.type == "private")


class Dialog(StatesGroup):
    question = State()
    consent = State()


@dataclass
class Session:
    report: Report
    source: str = "Демо"
    first_panel_id: int = 0
    is_demo: bool = False
    consent: bool = False
    photo_ids: dict[bool, str] = field(default_factory=dict)

    @property
    def label(self) -> str:
        return f"📎 {escape(self.source)} · отчёт №{self.first_panel_id}"

    async def picture(self, bot: Bot, uid: int, costs: bool = False) -> None:
        # Показываем график в конце чата, даже если его уже открывали.
        if file_id := self.photo_ids.get(costs):
            try:
                await bot.send_photo(uid, file_id)
                return
            except TelegramBadRequest:
                self.photo_ids.pop(costs, None)
        data = await asyncio.to_thread(render, self.report, costs)
        file = BufferedInputFile(data, filename="expenses.png" if costs else "dashboard.png")
        photo = await bot.send_photo(uid, file)
        if photo.photo:
            self.photo_ids[costs] = photo.photo[-1].file_id


sessions: dict[int, Session] = {}


async def show(msg: Message, text: str, markup: InlineKeyboardMarkup) -> None:
    try:
        await msg.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as exc:
        if "message is not modified" not in exc.message.lower():
            await msg.answer(text, reply_markup=markup)


def welcome(assistant: Assistant, uid: int) -> str:
    mode = ("GPT доступен по согласию" if assistant.settings.can_use_gpt(uid)
            else "Демо-режим · пять вопросов с локальными расчётами")
    return views.WELCOME + "\n\n<i>" + mode + "</i>"


@router.message(CommandStart())
async def start(message: Message, state: FSMContext, assistant: Assistant) -> None:
    await state.clear()
    await message.answer(welcome(assistant, message.chat.id), reply_markup=kb.home(message.chat.id in sessions))


@router.message(Command("id"))
async def user_id(message: Message) -> None:
    await message.answer(f"Ваш Telegram ID — <code>{message.chat.id}</code>")


@router.message(Command("clear"))
async def clear(message: Message, state: FSMContext) -> None:
    sessions.pop(message.chat.id, None)
    await state.clear()
    await message.answer("Отчёт и согласие удалены из памяти. История чата остаётся в Telegram.",
                         reply_markup=kb.home())


async def load(message: Message, demo: bool = False) -> None:
    uid = message.chat.id
    status = await message.answer("⏳ Обрабатываю таблицу…")
    stage = "загрузка"
    try:
        if demo:
            name = "demo_sales.xlsx"
            data = await asyncio.to_thread((DATA / name).read_bytes)
        else:
            doc = message.document
            name = doc.file_name or ""
            check_file(name, doc.file_size or 0)
            stream = BytesIO()
            await message.bot.download(doc, destination=stream)
            data = stream.getvalue()
        stage = "анализ"
        report = await asyncio.to_thread(analyze, name, data)
        source = "Демо" if demo else " ".join(name.split())[:80]
        session = Session(report, source=source, first_panel_id=status.message_id, is_demo=demo)
        summary = await asyncio.to_thread(views.summary, report)
        stage = "построение и отправка графика"
        await session.picture(message.bot, uid)
        stage = "отправка сводки"
        await message.answer(summary + "\n" + session.label, reply_markup=kb.PANEL)
        sessions[uid] = session
        with suppress(TelegramAPIError, TimeoutError):
            await status.delete()
        return
    except TableError as exc:
        reason = str(exc)
    except Exception as exc:
        logging.warning("Этап %s, ошибка %s", stage, type(exc).__name__)
        if stage == "отправка сводки":
            reason = "График отправлен, но сводку доставить не удалось. Повторите загрузку."
        else:
            reason = f"Не удалось завершить этап «{stage}». Попробуйте ещё раз."
    if uid in sessions:
        reason += "\nПредыдущий отчёт остаётся активным."
    await show(status, "⚠️ " + reason, kb.home(uid in sessions))


@router.message(F.document)
async def document(message: Message, state: FSMContext) -> None:
    await state.clear()
    await load(message)


async def ask(msg: Message, state: FSMContext, assistant: Assistant, session: Session,
              question: str, topic: str, local: bool = False) -> None:
    uid = msg.chat.id
    if not local and assistant.settings.can_use_gpt(uid) and not session.consent:
        await state.set_state(Dialog.consent)
        await state.set_data({"question": question, "topic": topic, "prompt_id": msg.message_id})
        await show(msg, "🔐 <b>Разрешить анализ в OpenAI?</b>\n\nБудут переданы ваш вопрос, "
                   "агрегированные показатели и названия выбранных товаров. Исходная таблица "
                   "и Telegram ID не отправляются. Запрос может быть платным для владельца бота.\n\n"
                   "Согласие действует до смены отчёта, /clear или перезапуска.", kb.CONSENT)
        return
    await state.clear()
    await show(msg, "🤖 Анализирую ваши показатели…", kb.keyboard())
    answer = await assistant.answer(uid, session.report, question, topic, session.consent and not local)
    if len(answer) > 3700:
        answer = answer[:3650] + "\n… Подробнее в разделах отчёта."
    await show(msg, escape(answer), kb.ANSWER)


@router.callback_query()
async def navigate(callback: CallbackQuery, state: FSMContext, assistant: Assistant) -> None:
    await callback.answer()
    msg, uid = callback.message, callback.from_user.id
    if not isinstance(msg, Message) or msg.chat.id != uid:
        return
    action, _, arg = (callback.data or "").partition(":")
    session = sessions.get(uid)
    gpt = assistant.settings.can_use_gpt(uid)
    if (session and msg.message_id < session.first_panel_id
            and action not in {"home", "help", "upload", "template", "demo"}):
        await msg.answer("Эта панель устарела. Текущий отчёт\n" + session.label,
                         reply_markup=kb.PANEL)
        return
    if action in ("yes", "local"):
        pending = await state.get_data()
        if session and await state.get_state() == Dialog.consent.state and pending.get("prompt_id") == msg.message_id:
            session.consent = action == "yes"
            await ask(msg, state, assistant, session, pending["question"], pending["topic"], action == "local")
        else:
            await show(msg, "Подтверждение устарело. Задайте вопрос ещё раз.", kb.home(bool(session)))
        return

    await state.clear()
    if action == "home":
        await show(msg, welcome(assistant, uid), kb.home(bool(session)))
    elif action in ("upload", "help"):
        await show(msg, views.UPLOAD if action == "upload" else views.HELP,
                   kb.keyboard([("📥 Скачать шаблон", "template")], [kb.MENU]))
    elif action == "template":
        await msg.answer_document(FSInputFile(DATA / "template.xlsx"),
                                  caption="Замените примеры своими продажами и отправьте файл сюда.")
    elif action == "demo" and session and not session.is_demo:
        await msg.answer("Демо-анализ заменит ваш отчёт. Продолжить?",
                         reply_markup=kb.keyboard([("Открыть демо", "replace_demo")], [kb.BACK]))
    elif action in ("demo", "replace_demo"):
        await load(msg, True)
    elif not session:
        await show(msg, "Сначала загрузите таблицу или выберите демо-анализ.", kb.home())
    elif action in ("dashboard", "expenses"):
        costs = action == "expenses"
        await session.picture(callback.bot, uid, costs)
        text = await asyncio.to_thread(views.expenses if costs else views.summary, session.report)
        await msg.answer(text + "\n" + session.label, reply_markup=kb.PANEL)
    elif action in views.TITLES:
        page = int(arg) if arg.isdecimal() else 0
        text, page, count = await asyncio.to_thread(views.products, session.report, action, page)
        await show(msg, text, kb.pages(action, page, count))
    elif action == "tips":
        text = await asyncio.to_thread(local_answer, session.report, "tips")
        title = "💡 <b>Рекомендации по расчётам</b>"
        if not assistant.settings.can_use_gpt(uid):
            title += " · Демо-режим"
        await show(msg, title + "\n\n" + escape(text[:3650]), kb.ANSWER)
    elif action in ("ask", "custom"):
        if gpt:
            await state.set_state(Dialog.question)
            prompt = ("🤖 <b>MarketMind AI · GPT</b>\n\nНапишите вопрос до 1000 символов "
                      "или выберите готовый. Укажите точное название товара. "
                      "Доступны два последних смежных месяца при наличии данных. "
                      "Не указывайте личные данные и ключи.")
        else:
            prompt = DEMO + "\n\nВыберите один из пяти вопросов."
        await show(msg, prompt + "\n\n" + session.label, kb.questions(gpt))
    elif action == "q" and arg in QUESTIONS:
        await ask(msg, state, assistant, session, QUESTIONS[arg], arg)


@router.message(Dialog.question, F.text)
async def question(message: Message, state: FSMContext, assistant: Assistant) -> None:
    session = sessions.get(message.chat.id)
    if not session:
        await start(message, state, assistant)
        return
    text = message.text.strip()
    if not text or len(text) > 1000:
        await message.answer("Введите вопрос до 1000 символов.")
        return
    prompt = await message.answer("🤖 MarketMind AI")
    await ask(prompt, state, assistant, session, text, "custom")


@router.message()
async def hint(message: Message, assistant: Assistant) -> None:
    if message.chat.id in sessions and not assistant.settings.can_use_gpt(message.chat.id):
        await message.answer(DEMO + "\n\nВыберите вопрос.", reply_markup=kb.questions(False))
        return
    await message.answer("Отправьте документ XLSX или CSV. Для вопросов откройте «Спросить AI».",
                         reply_markup=kb.PANEL if message.chat.id in sessions else kb.home())
