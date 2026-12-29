"""Новая синтетическая выгрузка с известным seed для независимой проверки."""
import argparse
from datetime import date, timedelta
from random import Random
from secrets import randbelow

from generate_demo import DATA, write_book

# Название, цена в рублях, доля закупки, продажи в день, доставка, ДРР в сентябре
PRODUCTS = [
    ("Термокружка", 1390, .36, 7, 85, .09),
    ("Походный рюкзак", 3990, .51, 4, 195, .23),
    ("Складной стул", 2250, .57, 4, 268, .18),
    ("Кемпинговый фонарь", 1290, .43, 6, 90, .10),
    ("Туристический коврик", 1690, .47, 5, 120, .12),
    ("Дождевик", 790, .28, 8, 63, .07),
    ("Питьевая система", 990, .52, 5, 98, .22),
    ("Складная лопата", 1490, .48, 3, 140, .15),
    ("Карманный компас", 640, .33, 5, 60, .06),
    ("Гермомешок", 850, .34, 6, 70, .07),
    ("Налобный фонарь", 1590, .49, 5, 85, .19),
    ("Треккинговые палки", 3190, .49, 4, 153, .16),
]


def random_sales(seed: int) -> list[tuple]:
    rng = Random(seed)
    rows = []
    for day_index in range(61):
        day = date(2026, 8, 1) + timedelta(days=day_index)
        promo = day.month == 9
        demand = (1.34 if promo else 1) * (1.2 if day.weekday() > 4 else 1)
        for name, price, ratio, base, shipping, ad_share in PRODUCTS:
            units = max(1, round(base * demand * rng.uniform(.45, 1.65)))
            cents = round(100 * price * rng.uniform(.93, 1.05))
            procurement = round(price * ratio * rng.uniform(.97, 1.03), 2)
            sales = units * cents / 100
            delivery = shipping * units * rng.uniform(.91, 1.08) * (1.22 if promo else 1)
            ads = sales * rng.uniform(.83, 1.17) * (ad_share if promo else .065)
            rows.append((day, name, units, cents / 100, procurement, round(.15 * sales, 2),
                         round(delivery, 2), round(ads, 2), round(sales * rng.uniform(.01, .02), 2)))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=randbelow(10**8))
    seed = parser.parse_args().seed
    path = DATA / f"check_sales_{seed}.xlsx"
    if path.exists():
        parser.error("Этот файл уже существует. Выберите другой seed.")
    write_book(path, random_sales(seed))
    print(path.name)
