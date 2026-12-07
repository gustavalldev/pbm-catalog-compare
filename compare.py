import argparse
import csv
import sys
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


def read_rows(path):
    by_sku = defaultdict(list)
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, delimiter=";")
        for row in reader:
            if not row or (len(row) == 1 and not row[0].strip()):
                continue
            sku, *fields = (cell.strip() for cell in row)
            by_sku[sku.upper()].append((reader.line_num, fields))
    return by_sku


def price(text):
    if not text:
        raise ValueError("пустая цена")
    try:
        value = Decimal(text.replace(",", "."))
    except InvalidOperation:
        raise ValueError(f"некорректная цена «{text}»") from None
    if not value.is_finite() or value < 0:
        raise ValueError(f"некорректная цена «{text}»")
    return value


def count(text, field, minimum=0):
    if not text.isdecimal() or int(text) < minimum:
        raise ValueError(f"{field}: ожидается целое число от {minimum}, получено «{text}»")
    return int(text)


def unique_record(rows, source):
    records = set()
    for line, fields in rows:
        try:
            if source == "прайс" and len(fields) == 4:
                name, total, size, packs = fields
                record = (name, price(total), count(size, "штук в упаковке", 1),
                          count(packs, "остаток упаковок"))
            elif source == "каталог" and len(fields) == 2:
                record = (price(fields[0]), count(fields[1], "остаток в штуках"))
            else:
                raise ValueError("неверное число полей")
        except ValueError as error:
            raise ValueError(f"{source}, строка {line}: {error}") from None
        records.add(record)
    if len(records) > 1:
        details = " / ".join(f"стр. {n}: {';'.join(cells)}" for n, cells in rows)
        raise ValueError(f"{source}, конфликт дублей ({details})")
    return next(iter(records), None)


def kopecks(value):
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def rub(value):
    return format(value, "f").removesuffix(".00").replace(".", ",")


def compare(old, new):
    if new is None:
        return "НЕТ В ПРАЙСЕ", "актуальный остаток неизвестен"
    name, unit, stock = new
    if old is None:
        status = "НОВАЯ"
        details = [f"цена {rub(unit)} ₽/шт.", f"остаток {stock} шт."]
    else:
        old_unit, old_stock = old
        old_unit = kopecks(old_unit)
        details = []
        if unit != old_unit:
            details.append(f"цена {rub(old_unit)} → {rub(unit)} ₽/шт.")
        if stock != old_stock:
            details.append(f"остаток {old_stock} → {stock} шт.")
        status = "ИЗМЕНЕНИЕ" if details else "БЕЗ ИЗМЕНЕНИЙ"
        if not details:
            details = [f"цена {rub(unit)} ₽/шт.", f"остаток {stock} шт."]
    if stock == 0:
        details.append("недоступен для публикации")
    return status, f"{name} — " + ", ".join(details)


def report(catalog_path, price_path, as_csv=False):
    catalog, supplier = read_rows(catalog_path), read_rows(price_path)
    if as_csv:
        writer = csv.writer(sys.stdout, delimiter=";", lineterminator="\n")
        writer.writerow(["Артикул", "Название", "Цена в каталоге, ₽/шт.", "Цена в прайсе, ₽/шт.",
                         "Остаток в каталоге, шт.", "Остаток в прайсе, шт.", "Статус",
                         "Доступен для публикации", "Подробности", "Исходные строки"])
    for sku in sorted(catalog.keys() | supplier.keys()):
        catalog_rows, price_rows = catalog.get(sku, []), supplier.get(sku, [])
        sources = [("каталог", catalog_rows), ("прайс", price_rows)]
        refs = [source + " " + ", ".join(str(n) for n, _ in rows)
                for source, rows in sources if rows]
        old = new = None
        available = "Неизвестно"
        try:
            if not sku:
                raise ValueError("пустой артикул")
            old = unique_record(catalog_rows, "каталог")
            offer = unique_record(price_rows, "прайс")
            if offer:
                name, total, size, packs = offer
                new = (name, kopecks(total / size), size * packs)
                available = "Да" if packs else "Нет"
            status, detail = compare(old, new)
            for source, rows in sources:
                if len(rows) > 1:
                    detail += f" (одинаковые строки: {source}, учтены один раз)"
        except ValueError as error:
            status, detail = "НА ПРОВЕРКУ", str(error)
            available = "На проверку"
        source_lines = " / ".join(refs)
        if as_csv:
            names = dict.fromkeys(fields[0] for _, fields in price_rows if fields and fields[0])
            writer.writerow([sku, " / ".join(names), rub(kopecks(old[0])) if old else "",
                             rub(new[1]) if new else "", old[1] if old else "",
                             new[2] if new else "", status, available, detail, source_lines])
        else:
            print(f"{sku or '—'} | {status} | {detail} | {source_lines}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Сверка каталога и прайса по артикулам")
    parser.add_argument("catalog", help="CSV текущего каталога")
    parser.add_argument("price", help="CSV прайса поставщика")
    parser.add_argument("--csv", action="store_true", help="вывести сверку таблицей CSV")
    args = parser.parse_args()
    report(args.catalog, args.price, args.csv)
