"""PNG в пиксельных координатах. Один рендер за раз во всех потоках."""
from io import BytesIO
from threading import Lock

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import FuncFormatter, MaxNLocator

from .analytics import Report, Stats, percent
from .formatting import changes, fmt, money, pct

BG, CARD, VIOLET, SKY = "#0B1120", "#151E32", "#8B5CF6", "#38BDF8"
GREEN, RED, WHITE, MUTED = "#34D399", "#FB7185", "#F8FAFC", "#94A3B8"
PALETTE = [VIOLET, SKY, "#FBBF63", "#F382B4", "#5EEAD4"]
WIDTH, DPI = 1440, 144
LOCK = Lock()


class Canvas:
    def __init__(self, height: int):
        self.h = height
        self.fig = Figure(figsize=(WIDTH / DPI, height / DPI), dpi=DPI, facecolor=BG)
        self.renderer = FigureCanvasAgg(self.fig).get_renderer()

    def axes(self, x, y, w, h):
        return self.fig.add_axes([x / WIDTH, 1 - (y + h) / self.h, w / WIDTH, h / self.h],
                                 facecolor="none")

    def box(self, x, y, w, h, color=CARD, radius=30):
        patch = FancyBboxPatch((x, self.h - y - h), w, h,
                               boxstyle=f"round,pad=0,rounding_size={radius}",
                               facecolor=color, linewidth=0, transform=None, zorder=-1)
        self.fig.add_artist(patch)

    def label(self, x, y, text, size=32, color=WHITE, bold=False, right=False, limit=None):
        artist = self.fig.text(x / WIDTH, 1 - y / self.h, str(text), color=color,
                               fontsize=size / 2, family="DejaVu Sans", parse_math=False,
                               weight="bold" if bold else "normal", va="center",
                               ha="right" if right else "left")
        if limit:
            width = artist.get_window_extent(self.renderer).width
            if width > limit:
                artist.set_fontsize(size / 2 * limit / width)

    def header(self, report: Report, title: str):
        self.box(54, 46, 90, 90, VIOLET, 25)
        for i, h in enumerate((28, 48, 36)):
            self.box(74 + i * 19, 115 - h, 12, h, WHITE, 5)
        self.label(168, 70, "MarketMind AI", 51, bold=True)
        if report.warning:
            self.label(170, 125, "Есть дни без данных", 30, "#FBBF63")
        else:
            self.label(170, 125, title, 30, MUTED)
        self.label(1384, 72, report.current.label, 39, bold=True, right=True)
        prior = report.previous
        subtitle = "Сравнение  ·  " + prior.label.lower() if prior else "Нет базы сравнения"
        self.label(1384, 125, subtitle, 29, MUTED, right=True)


def kpis(c: Canvas, r: Report) -> None:
    a = r.current.total
    values = [money(a.revenue), money(a.profit), pct(a.margin), fmt(a.units, " шт.")]
    titles = ["ВЫРУЧКА", "ПРИБЫЛЬ", "МАРЖИНАЛЬНОСТЬ", "ПРОДАНО"]
    for i, (delta, sign) in enumerate(changes(r)):
        x, y = 52 + i % 2 * 680, 184 + i // 2 * 222
        color = GREEN if sign > 0 else RED if sign < 0 else MUTED
        c.box(x, y, 656, 200)
        c.box(x + 32, y + 33, 10, 28, [SKY, GREEN if a.profit >= 0 else RED, VIOLET, SKY][i], 5)
        c.label(x + 59, y + 47, titles[i], 27, MUTED, True)
        c.label(x + 30, y + 111, values[i], 57, RED if i == 1 and a.profit < 0 else WHITE,
                True, limit=591)
        c.label(x + 34, y + 166, delta, 32, color, True, limit=575)


def trend(c: Canvas, r: Report) -> None:
    c.box(52, 630, 1336, 426)
    c.label(90, 690, "Динамика по дням", 40, bold=True)
    daily = r.current.daily
    days = list(range(min(daily), max(daily) + 1))
    ax = c.axes(244, 755, 1080, 225)
    for i, (name, color, x) in enumerate([("Выручка", SKY, 912), ("Прибыль", GREEN, 1146)]):
        c.box(x, 680, 23, 23, color, 11)
        c.label(x + 36, 691, name, 30)
        series = [daily[d][i] / 100 if d in daily else float("nan") for d in days]
        ax.plot(days, series, color=color, lw=2.7, marker="o", ms=4, solid_capstyle="round")
        ax.fill_between(days, 0, series, color=color, alpha=.075)
        if i and any(v < 0 for v in series):
            ax.fill_between(days, 0, series, where=[v < 0 for v in series],
                            color=RED, alpha=.25, interpolate=True)
            ax.scatter([d for d, v in zip(days, series) if v < 0],
                       [v for v in series if v < 0], color=RED, s=35, zorder=5)
    ax.spines[:].set_visible(False)
    ax.grid(axis="y", color="#304058", linewidth=.7, linestyle="--")
    ax.tick_params(colors=MUTED, labelsize=13, length=0, pad=8)
    span = days[-1] - days[0]
    ticks = [days[0] + round(i * span / 5) for i in range(6)] if span > 5 else days
    ax.set_xticks(ticks)
    ax.yaxis.set_major_locator(MaxNLocator(4, min_n_ticks=3))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: short_rubles(v)))
    ax.margins(x=.016, y=.12)
    if not any(rev or profit for rev, profit in daily.values()):
        ax.set_yticks([0])


def short_rubles(value: float) -> str:
    for size, unit in [(1e12, " трлн"), (1e9, " млрд"), (1e6, " млн"), (1e3, " тыс.")]:
        if abs(value) >= size:
            return fmt(value / size, unit, digits=1)
    return fmt(value, " ₽", digits=2)


def bars(c: Canvas, r: Report) -> None:
    p = r.current
    names = p.ranking()
    c.box(52, 1080, 1336, 433)
    c.label(90, 1137, "Прибыль по товарам", 40, bold=True)
    c.label(1346, 1137, "Лидеры и аутсайдеры" if len(names) > 6 else "Все товары",
            28, MUTED, right=True)
    if len(names) > 6:
        names = names[:4] + names[-2:]
    values = [p.products[n].profit for n in names]
    lo, hi = min(0, min(values)), max(0, max(values))
    scale = 492 / (hi - lo or 1)
    zero = 560 - lo * scale
    c.box(zero - 1, 1190, 2, 282, "#45546C", 1)
    for i, (name, v) in enumerate(zip(names, values)):
        y = 1190 + 282 * (i + .5) / len(names)
        color = RED if v < 0 else GREEN if v > 0 else MUTED
        c.label(90, y, name if len(name) <= 23 else name[:15].rstrip() + "…" + name[-7:], 31, limit=433)
        width = abs(v * scale)
        if width:
            c.box(zero - width if v < 0 else zero, y - 11, width, 22, color, min(9, width / 2))
        c.label(1346, y, money(v), 32, color, True, True, 274)


def donut(c: Canvas, t: Stats, y: int, detailed: bool = False) -> None:
    c.box(52, y, 1336, 437 if not detailed else 477)
    c.label(90, y + 58, "Структура расходов", 40, bold=True)
    c.label(1346, y + 58, money(t.expense), 39, right=True, bold=True, limit=720)
    costs = sorted(t.costs.items(), key=lambda item: -item[1])
    ax = c.axes(65, y + 84, 384, 340)
    ax.pie([v for _, v in costs] if t.expense else [1], startangle=90,
           colors=PALETTE if t.expense else ["#324059"], counterclock=False,
           radius=1.13, wedgeprops=dict(width=.31, edgecolor=CARD, linewidth=1.6))
    ax.text(0, .14, "ДРР", ha="center", color=MUTED, fontsize=14, weight="bold")
    rate = pct(t.drr) if t.drr is None or t.drr < 10000 else "> 9 999%"
    ax.text(0, -.17, rate, ha="center", color=WHITE, fontsize=18 if len(rate) <= 6 else 13,
            weight="bold" if t.drr is not None else "normal")
    for i, (key, value) in enumerate(costs):
        pos = y + 132 + i * (68 if detailed else 60)
        c.box(484, pos - 11, 22, 22, PALETTE[i], 7)
        c.label(527, pos, key, 31)
        c.label(1155, pos, money(value), 31, bold=True, right=True, limit=318)
        c.label(1346, pos, pct(percent(value, t.expense)), 30, MUTED, right=True, limit=171)


def expenses(c: Canvas, r: Report) -> None:
    donut(c, r.current.total, 190, True)
    c.box(52, 692, 1336, 478)
    c.label(90, 752, "Изменение затрат", 40, bold=True)
    if not r.previous:
        c.label(90, 852, "Нет данных за предыдущий календарный месяц.", 35, MUTED)
        return
    c.label(920, 752, r.previous.label, 29, MUTED, right=True)
    c.label(1345, 752, "Разница", 29, MUTED, right=True)
    for i, (name, delta) in enumerate(sorted(r.cost_changes.items(), key=lambda x: -x[1])):
        y = 844 + i * 67
        c.label(90, y, name, 34)
        c.label(920, y, money(r.previous.total.costs[name]), 34, right=True, limit=420)
        c.label(1345, y, money(delta, True), 34, RED if delta > 0 else GREEN if delta < 0 else MUTED,
                True, True, 400)


def render(report: Report, costs_only: bool = False) -> bytes:
    with LOCK:
        c = Canvas(1220 if costs_only else 2000)
        try:
            c.header(report, "Анализ расходов" if costs_only else "Аналитика маркетплейса")
            if costs_only:
                expenses(c, report)
            else:
                kpis(c, report)
                trend(c, report)
                bars(c, report)
                donut(c, report.current.total, 1537)
            output = BytesIO()
            c.fig.savefig(output, format="png", facecolor=BG)
            return output.getvalue()
        finally:
            c.fig.clear()
