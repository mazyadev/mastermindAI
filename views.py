"""Текстовые экраны. Строки из отчёта экранируются перед отправкой."""
from html import escape

from services.analytics import LOW_MARGIN, Report, difference
from services.formatting import changes, fmt, money, pct

WELCOME = """🟣 <b>MarketMind AI</b>

Ваш персональный AI-аналитик продаж на маркетплейсах.

Помогу разобраться в финансовых показателях, найти убыточные товары и определить точки роста прибыли.

📊 Анализ продаж
💰 Расчёт прибыли и маржинальности
📈 Визуализация показателей
🤖 Персональные AI-рекомендации

Загрузите таблицу с продажами или попробуйте демонстрационные данные."""

UPLOAD = """📂 <b>Загрузка продаж</b>

Отправьте сюда документ XLSX или CSV до 5 МБ и 10 000 строк. В Excel используется первый лист. Для CSV подходят UTF-8 и Windows-1251, запятая и точка с запятой.

В первой строке оставьте названия из шаблона. Замените примеры своими продажами. Цена и себестоимость указываются за единицу, остальные расходы — за строку. Если расходов нет, поставьте 0.

Новая таблица заменит текущий отчёт только после успешной обработки."""

HELP = """ℹ️ <b>Как пользоваться</b>

1. Скачайте шаблон, замените примеры своими строками и отправьте файл. Для знакомства нажмите «Демо-анализ».
2. Бот покажет последний месяц и сравнит его с предыдущим календарным, если есть данные.
3. Откройте «Товары» для детализации или «Расходы» для анализа затрат.
4. В «Спросить AI» выберите вопрос. Без доступа к GPT работают локальные расчёты.

Работаю только в личном чате. Отчёт хранится в памяти до замены, /clear или перезапуска. Удаление отчёта не очищает историю Telegram.

/id — ваш Telegram ID
/start — главное меню"""


def summary(r: Report) -> str:
    p, prev = r.current, r.previous
    a = p.total
    lines = ["📊 <b>Финансовый отчёт</b>", "", f"📅 {p.label}"]
    lines.append(f"База сравнения — {prev.label.lower()}" if prev else
                 "Нет данных за предыдущий календарный месяц.")
    lines.append("")
    labels = ["💰 Выручка", "💵 Прибыль", "📈 Маржинальность", "📦 Продано"]
    values = [money(a.revenue), money(a.profit), pct(a.margin), fmt(a.units, " шт.")]
    for i, (delta, sign) in enumerate(changes(r)):
        dot = "🟢" if sign > 0 else "🔴" if sign < 0 else "⚪"
        lines.append(f"{labels[i]}  <b>{values[i]}</b>" + (f"  {dot} {delta}" if prev else ""))
    if prev:
        b = prev.total
        lines += ["", f"Δ выручки {money(a.revenue - b.revenue, True)} · "
                  f"Δ прибыли {money(a.profit - b.profit, True)}",
                  f"Δ продаж {fmt(a.units - b.units, ' шт.', True)}"]
        if b.profit <= 0:
            lines.append("Предыдущая прибыль ≤ 0, поэтому показано изменение в рублях.")
    best = p.ranking()[0]
    lines += ["", f"Средняя цена  {money(a.average)}",
              f"Прибыль на единицу  {money(a.profit_per_unit)}"
              + (f"  (было {money(prev.total.profit_per_unit)})" if prev else ""),
              f"Расходы  {money(a.expense)}",
              f"ДРР  {pct(a.drr)}", "",
              (f"🏆 Лидер по прибыли — {escape(best)} · {money(p.products[best].profit)}"
               if p.products[best].profit > 0 else "Прибыльных товаров нет."),
              f"🔴 Убыточных товаров — {len(p.losses)}", r.warning]
    return "\n".join(lines).strip()


TITLES = {"items": "📦 Товары", "top": "🏆 Топ-5 по прибыли", "sales": "Топ-5 по выручке",
          "low": "Низкая маржинальность", "losses": "🔴 Убыточные товары",
          "impact": "Вклад в изменение прибыли"}


def products(r: Report, mode: str, page: int) -> tuple[str, int, int]:
    p = r.current
    impact = r.impact
    names = p.ranking()
    if mode == "sales":
        names = p.ranking("revenue")[:5]
    elif mode == "top":
        names = [name for name in names if p.products[name].profit > 0][:5]
    elif mode == "low":
        names = sorted(p.low, key=lambda n: p.products[n].margin)
    elif mode == "losses":
        names = p.losses
    elif mode == "impact":
        names = sorted(impact, key=lambda n: abs(impact[n]), reverse=True)
    count = max(1, (len(names) + 4) // 5)
    page = min(page, count - 1)
    lines = [f"<b>{TITLES[mode]}</b> · {p.label}", f"Страница {page + 1} из {count}"]
    if mode == "low":
        lines.append(f"{LOW_MARGIN}% — условный порог прототипа.")
    if not names:
        lines.append("Нужен предыдущий календарный месяц." if mode == "impact"
                     else "Подходящих товаров нет.")
    for i, name in enumerate(names[page*5:page*5+5], page * 5 + 1):
        lines += ["", f"<b>{i}. {escape(name)}</b>"]
        if name in p.products:
            s = p.products[name]
            lines += [f"{fmt(s.units)} шт. · Выручка {money(s.revenue)}",
                      f"{'🔴' if s.profit < 0 else '🟢' if s.profit else '⚪'} Прибыль "
                      f"{money(s.profit)} · Маржа {pct(s.margin)}",
                      f"На единицу {money(s.profit_per_unit)} · ДРР {pct(s.drr)}",
                      f"Расходы {money(s.expense)}"]
        else:
            lines.append("В этом месяце нет записей.")
        if impact:
            lines.append(f"Δ прибыли {money(impact[name], True)}")
    if r.warning:
        lines.extend(["", r.warning])
    return "\n".join(lines), page, count


def expenses(r: Report) -> str:
    a = r.current.total
    lines = [f"📉 <b>Расходы · {r.current.label}</b>", "", f"Всего {money(a.expense)}",
             f"Доля рекламных расходов в выручке (ДРР) — {pct(a.drr)}."]
    if r.previous:
        b = r.previous.total
        lines += [f"Δ расходов {money(a.expense - b.expense, True)}",
                  f"Δ ДРР {fmt(difference(a.drr, b.drr), ' п. п.', True)}"]
    lines += ["", "На диаграмме доля каждой статьи рассчитана от суммы всех расходов.", r.warning]
    return "\n".join(lines).strip()
