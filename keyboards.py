from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from services.advice import QUESTIONS

Button = tuple[str, str]
BACK = ("🔙 Назад", "dashboard")
MENU = ("🏠 Главное меню", "home")


def keyboard(*rows: list[Button]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=text, callback_data=action) for text, action in row]
        for row in rows
    ])


def home(active: bool = False) -> InlineKeyboardMarkup:
    rows = [[("📂 Загрузить таблицу", "upload")], [("🚀 Демо-анализ", "demo")],
            [("📥 Скачать шаблон", "template")], [("ℹ️ Как пользоваться", "help")]]
    if active:
        rows.insert(0, [("📊 Вернуться к отчёту", "dashboard")])
    return keyboard(*rows)


PANEL = keyboard(
    [("📊 Дашборд", "dashboard"), ("📦 Товары", "items")],
    [("🏆 Топ прибыли", "top"), ("🔴 Убыточные", "losses")],
    [("📉 Расходы", "expenses"), ("💡 Рекомендации", "tips")],
    [("🤖 Спросить AI", "ask")],
    [("🔄 Новые данные", "upload"), MENU],
)


def questions(gpt: bool) -> InlineKeyboardMarkup:
    rows = [[(q, "q:" + key)] for key, q in QUESTIONS.items()]
    if gpt:
        rows.append([("✍️ Задать свой вопрос", "custom")])
    return keyboard(*rows, [BACK])


CONSENT = keyboard([("✅ Разрешить для этого отчёта", "yes")],
                   [("Только локальный расчёт", "local")], [("🔙 Назад", "ask")])
ANSWER = keyboard([("🤖 Ещё вопрос", "ask"), BACK])


def pages(mode: str, page: int, count: int) -> InlineKeyboardMarkup:
    arrows = []
    if page:
        arrows.append(("← Назад", f"{mode}:{page - 1}"))
    if page + 1 < count:
        arrows.append(("Далее →", f"{mode}:{page + 1}"))
    rows = [arrows] if arrows else []
    return keyboard(*rows, [("Все товары", "items"), ("Маржа < 10%", "low")],
                    [("Топ выручки", "sales"), ("Δ прибыли", "impact")], [BACK])
