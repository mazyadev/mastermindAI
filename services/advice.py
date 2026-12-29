"""Правила по фактическим продажам. Ответы здесь — обычный текст."""
from .analytics import LOW_MARGIN, Report, difference, growth, percent
from .formatting import fmt, money, pct

QUESTIONS = {
    "why": "📉 Почему падает прибыль?",
    "increase": "💰 Как увеличить прибыль?",
    "loss": "📦 Какие товары убыточны?",
    "ads": "📢 Эффективна ли реклама?",
    "growth": "🔍 Найти точки роста",
}

DEMO = ("ℹ️ Демо-режим · генеративный AI отключён.\n"
        "Расчёты выполняются локально. Для свободного диалога нужны ключ OpenAI "
        "и доступ по Telegram ID.")


def change_reason(r: Report) -> str:
    if not r.previous:
        return "Нет данных за предыдущий календарный месяц. Оценить динамику прибыли нельзя."
    a, b = r.current.total, r.previous.total
    delta = a.profit - b.profit
    lines = [f"Изменение выручки {money(a.revenue - b.revenue, True)}, "
             f"расходов {money(a.expense - b.expense, True)}, прибыли {money(delta, True)}."]
    if a.units and b.units:
        lines.append(f"Прибыль на единицу изменилась с {money(b.profit_per_unit)} "
                     f"до {money(a.profit_per_unit)}.")
    if b.profit <= 0:
        lines.append("База прибыли неположительная, поэтому процент изменения не показан.")
    if delta < 0 and a.revenue > b.revenue:
        lines.append("Рост расходов превысил прирост выручки.")
    elif delta >= 0:
        lines.append("Снижения прибыли за эти два месяца нет.")
    increases = sorted(r.cost_changes.items(), key=lambda item: -item[1])
    effects = [f"• {k}  {money(-v, True)}" for k, v in increases if v > 0]
    if effects:
        lines += ["Вклад выросших затрат в изменение прибыли", *effects]
    name, change = min(r.impact.items(), key=lambda item: item[1])
    if change < 0:
        lines.append(f"Самое большое снижение по товару «{name}» — {money(change, True)}. "
                     "Сверьте объём продаж и затраты на единицу.")
    return "\n".join(lines)


def advertising(r: Report) -> str:
    a = r.current.total
    ads = a.costs["Реклама"]
    lines = [f"Реклама за месяц — {money(ads)}. ДРР — {pct(a.drr)}."]
    if r.previous:
        b = r.previous.total
        delta = difference(a.drr, b.drr)
        lines.append(f"ДРР за прошлый месяц — {pct(b.drr)}. Изменение — {fmt(delta, ' п. п.', True)}")
        if delta is not None and delta > 0:
            if ads > b.costs["Реклама"]:
                lines.append("Затраты на рекламу росли быстрее выручки." if a.revenue >= b.revenue
                             else "Расходы на рекламу выросли при снижении выручки.")
            lines.append("Проверьте кампании с высоким расходом на заказ до расширения бюджета.")
    if ads:
        name = max(r.current.products, key=lambda n: r.current.products[n].costs["Реклама"])
        product = r.current.products[name]
        lines.append(f"Начните с «{name}» — максимальные расходы на рекламу "
                     f"{money(product.costs['Реклама'])}, прибыль {money(product.profit)}. "
                     "Для оценки окупаемости нужны заказы, связанные с рекламой.")
    else:
        lines.append("Затрат на рекламу в этом периоде нет.")
    return "\n".join(lines)


def losses(r: Report) -> str:
    p = r.current
    names = p.losses
    if not names:
        return "Убыточных товаров за месяц нет."
    lines = [f"Убыточных товаров — {len(names)}. Общий результат "
             f"{money(sum(p.products[n].profit for n in names))}."]
    lines += [f"• {n}  {money(p.products[n].profit)}" for n in names[:3]]
    if len(names) > 3:
        lines.append("Все позиции доступны в разделе «Убыточные».")
    worst = p.products[names[0]]
    if worst.units:
        gap = (-worst.profit + worst.units - 1) // worst.units
        lines.append(f"До безубыточности по «{names[0]}» не хватает {money(gap)} на единицу.")
        adjustable = {k: worst.costs[k] for k in ("Логистика", "Реклама") if worst.costs[k]}
        available = sum(adjustable.values())
        if available >= -worst.profit:
            lines.append(f"Проверьте, можно ли сэкономить {money(-worst.profit)} за месяц "
                         f"по статьям «{', '.join(adjustable)}» при тех же продажах. "
                         f"Всего на них ушло {money(available)}.")
        else:
            residual = -worst.profit - available
            lines.append(f"Даже без затрат на доставку и рекламу убыток составил бы "
                         f"{money(residual)}. Сверьте цену после скидок ({money(worst.average)} "
                         f"за штуку) и закупку ({money(worst.costs['Себестоимость'])} за месяц).")
    else:
        lines.append("По первой позиции есть расходы без продаж. Проверьте даты списаний.")
    return "\n".join(lines)


def opportunities(r: Report) -> str:
    p, a = r.current, r.current.total
    lines = []
    if p.low:
        name = max(p.low, key=lambda n: p.products[n].revenue)
        item = p.products[name]
        lines.append(f"Маржа ниже {LOW_MARGIN}% у {len(p.low)} поз. Это условный порог прототипа. "
                     f"Проверьте цену и скидки на товар «{name}» — выручка {money(item.revenue)}, "
                     f"маржа всего {pct(item.margin)}.")
    if r.previous:
        b = r.previous.total
        cost = a.costs["Себестоимость"]
        old = b.costs["Себестоимость"]
        if cost > old and b.revenue and cost * b.revenue > old * a.revenue:
            rate = pct(growth(cost, old), True) if old else "ранее затрат не было"
            lines.append(f"Себестоимость выросла на {money(cost - old)} ({rate}). "
                         f"Изменение выручки — {pct(growth(a.revenue, b.revenue), True)}. "
                         "Сверьте закупочные цены и долю дорогих товаров в ассортименте.")
        if r.cost_changes["Логистика"] > 0 and a.units and b.units:
            lines.append(f"Логистика на единицу — {money(round(a.costs['Логистика'] / a.units))} "
                         f"против {money(round(b.costs['Логистика'] / b.units))} ранее. "
                         "Сравните тарифы по складам для крупных товаров.")
    leader = p.ranking()[0]
    profit = p.products[leader].profit
    if profit > 0:
        share = percent(profit, sum(max(0, s.profit) for s in p.products.values()))
        if share >= 50:
            lines.append(f"Риск концентрации — «{leader}» даёт {pct(share)} прибыли прибыльных "
                         "позиций. Проверьте запас и сроки пополнения.")
        else:
            lines.append(f"Лидер «{leader}» принёс {money(profit)}. Проверьте остатки "
                         "и маржу при увеличении заказа.")
    else:
        lines.append(f"Прибыльных позиций нет. Проверьте цены и списания по {len(p.products)} товарам.")
    return "\n".join(lines)


def local_answer(r: Report, topic: str) -> str:
    sections = {
        "why": [change_reason, advertising, opportunities],
        "increase": [losses, opportunities, advertising],
        "loss": [losses],
        "ads": [advertising],
        "growth": [opportunities, losses],
        "tips": [losses, advertising, opportunities, change_reason],
    }
    parts = [f"📊 {r.current.label} · прибыль {money(r.current.total.profit)}", r.warning]
    if topic in ("tips", "why", "increase", "growth"):
        p = r.current
        if p.losses:
            worst = p.losses[0]
            priority = f"Проверьте «{worst}». Убыток за месяц — {money(-p.products[worst].profit)}."
        elif r.previous and (difference(p.total.drr, r.previous.total.drr) or 0) > 0:
            priority = f"Сверьте расходы на рекламу с заказами. ДРР выросла до {pct(p.total.drr)}."
        else:
            name = p.ranking("revenue")[0]
            priority = f"Сверьте маржу и остатки лидера по выручке «{name}»."
        parts.append("🎯 В первую очередь · " + priority)
    parts.extend(fn(r) for fn in sections.get(topic, sections["tips"]))
    return "\n\n".join(filter(None, parts))
