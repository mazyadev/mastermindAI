"""Чтение в памяти. Внутренние суммы и цены — в целых копейках."""
import csv
import re
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import Path
from typing import Iterable
from zipfile import ZipFile

import pandas as pd
from openpyxl import load_workbook

DATE, NAME, QTY, PRICE, COST = "Дата", "Товар", "Количество", "Цена продажи", "Себестоимость"
FEES = ["Комиссия", "Логистика", "Реклама", "Прочие расходы"]
COLUMNS = [DATE, NAME, QTY, PRICE, COST, *FEES]
MAX_SIZE = 5 * 1024**2
MAX_ROWS = 10_000


class TableError(ValueError):
    """Сообщение без содержимого ячеек, безопасное для Telegram."""


def check_file(filename: str, size: int) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in (".xlsx", ".csv"):
        raise TableError("Отправьте документ Excel (.xlsx) или CSV (.csv).")
    if size > MAX_SIZE:
        raise TableError("Файл больше 5 МБ. Уменьшите таблицу и повторите загрузку.")
    return ext


def clean(value: object) -> str:
    return "" if value is None else " ".join(str(value).strip("\ufeff").split())


def parse_date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(clean(value), fmt).date()
        except ValueError:
            pass
    raise ValueError


def number(value: object, quantity: bool) -> int:
    text = clean(value).replace(",", ".")
    if len(text) > 26 or not re.fullmatch(r"(?:\d{1,3}(?: \d{3})+|\d+)(?:\.\d+)?", text):
        raise ValueError
    amount = Decimal(text.replace(" ", ""))
    scaled = amount if quantity else amount * 100
    if scaled > 10**12 or scaled != scaled.to_integral_value():
        raise ValueError
    return int(scaled)


def read_rows(rows: Iterable, *, csv_mode: bool = False) -> pd.DataFrame:
    positions = {}
    width = 0
    records = []
    for line, row in enumerate(rows, 1):
        if line > 100_000:
            raise TableError("Слишком много пустых строк. Удалите их или сохраните таблицу как CSV.")
        if not any(clean(cell) for cell in row):
            continue
        if not positions:
            width = len(row)
            header = [clean(cell).casefold() for cell in row]
            missing = [c for c in COLUMNS if c.casefold() not in header]
            if missing:
                raise TableError("Добавьте столбцы — " + ", ".join(missing) + ".")
            for col in COLUMNS:
                if header.count(col.casefold()) != 1:
                    raise TableError(f"Столбец «{col}» повторяется.")
                positions[col] = header.index(col.casefold())
            continue
        if csv_mode and len(row) != width:
            raise TableError(
                f"Запись CSV №{line} содержит {len(row)} полей, в заголовке их {width}. "
                'Проверьте разделители. Цену с запятой запишите в кавычках, например "100,55", '
                'или используйте точку с запятой между полями.'
            )
        if len(records) >= MAX_ROWS:
            raise TableError("В таблице больше 10 000 строк с данными.")
        record = {}
        for col, index in positions.items():
            value = row[index] if index < len(row) else None
            try:
                if col == DATE:
                    record[col] = parse_date(value)
                elif col == NAME:
                    name = clean(value)
                    if not name or len(name) > 200 or any(ord(c) < 32 for c in name):
                        raise ValueError
                    record[col] = name
                else:
                    record[col] = number(value, col == QTY)
            except ValueError:
                hint = {DATE: "укажите дату в формате ДД.ММ.ГГГГ",
                        NAME: "укажите название до 200 символов",
                        QTY: "нужно целое число от нуля"}.get(
                            col, "нужна сумма от нуля с точностью до копейки")
                raise TableError(f"Строка {line}, столбец «{col}» — {hint}.") from None
        if max(record[PRICE], record[COST]) * record[QTY] > 10**14:
            raise TableError(f"Строка {line} — слишком большая сумма. Проверьте цену и количество.")
        records.append(record)
    if not records:
        raise TableError("Нет строк с продажами. Проверьте первый лист и заголовки.")
    return pd.DataFrame(records)


def parse_file(filename: str, data: bytes) -> pd.DataFrame:
    ext = check_file(filename, len(data))
    try:
        if ext == ".csv":
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = data.decode("cp1251")
            header = next((s for s in text.splitlines() if s.strip()), "")
            delimiter = ";" if header.count(";") > header.count(",") else ","
            return read_rows(csv.reader(StringIO(text), delimiter=delimiter, strict=True), csv_mode=True)

        stream = BytesIO(data)
        with ZipFile(stream) as archive:
            if sum(z.file_size for z in archive.infolist()) > 40 * 1024**2:
                raise TableError("Слишком большой объём распакованных данных. Сохраните лист как CSV.")
        book = load_workbook(stream, read_only=True, data_only=True, keep_links=False)
        try:
            sheet = book.worksheets[0]
            sheet.reset_dimensions()
            return read_rows(sheet.iter_rows(values_only=True))
        finally:
            book.close()
    except TableError:
        raise
    except Exception:
        raise TableError("Не удалось прочитать файл. Пересохраните его как XLSX без пароля "
                         "или CSV в UTF-8 / Windows-1251.") from None
