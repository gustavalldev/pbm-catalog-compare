import csv
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def run_cli(catalog, price, *options):
    return subprocess.run(
        [sys.executable, str(ROOT / "compare.py"), str(catalog), str(price), *options],
        check=True, capture_output=True, encoding="utf-8",
    ).stdout


class CatalogComparisonTests(unittest.TestCase):
    def compare_files(self, catalog_text, price_text):
        with tempfile.TemporaryDirectory() as directory:
            catalog = Path(directory) / "current.csv"
            price = Path(directory) / "supplier.csv"
            catalog.write_text(catalog_text, encoding="utf-8-sig")
            price.write_text(price_text, encoding="utf-8-sig")
            return run_cli(catalog, price).splitlines()

    def test_example_matches_saved_report(self):
        output = run_cli(ROOT / "catalog.csv", ROOT / "price.csv")
        self.assertEqual(output, (ROOT / "result.txt").read_text(encoding="utf-8"))
        self.assertEqual(len(output.splitlines()), 8)

    def test_csv_keeps_one_row_per_sku_and_holds_unverified_updates(self):
        output = run_cli(ROOT / "catalog.csv", ROOT / "price.csv", "--csv")
        table = list(csv.DictReader(io.StringIO(output), delimiter=";"))
        rows = {row["Артикул"]: row for row in table}
        self.assertEqual(len(table), len(rows))
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows["PBM-205"]["Цена в прайсе, ₽/шт."], "240")
        self.assertEqual(rows["PBM-205"]["Остаток в прайсе, шт."], "20")
        self.assertEqual(rows["PBM-410"]["Остаток в прайсе, шт."], "0")
        self.assertEqual(rows["PBM-410"]["Доступен для публикации"], "Нет")
        self.assertEqual(rows["PBM-310"]["Цена в каталоге, ₽/шт."], "1050")
        for sku in ("PBM-310", "PBM-520", "PBM-820"):
            self.assertEqual(rows[sku]["Цена в прайсе, ₽/шт."], "")
            self.assertEqual(rows[sku]["Остаток в прайсе, шт."], "")
            self.assertEqual(rows[sku]["Статус"], "НА ПРОВЕРКУ")
        self.assertEqual(output, (ROOT / "result.csv").read_text(encoding="utf-8"))

    def test_pack_conversion_and_duplicate_after_normalization(self):
        lines = self.compare_files(
            "X;220;2\n",
            " x ;Трос;2400;10;2\nX;Трос;2400,00;10;2\n",
        )
        self.assertEqual(len(lines), 1)
        self.assertIn("ИЗМЕНЕНИЕ", lines[0])
        self.assertIn("цена 220 → 240 ₽/шт.", lines[0])
        self.assertIn("остаток 2 → 20 шт.", lines[0])
        self.assertIn("прайс 1, 2", lines[0])

    def test_conflicting_prices_require_review_in_either_order(self):
        offers = ["X;Цепь;1100;1;5", "X;Цепь;1180;1;5"]
        for ordered in (offers, offers[::-1]):
            with self.subTest(ordered=ordered):
                lines = self.compare_files("X;1050;4", "\n".join(ordered))
                self.assertEqual(len(lines), 1)
                self.assertIn("X | НА ПРОВЕРКУ", lines[0])
                self.assertIn("1100", lines[0])
                self.assertIn("1180", lines[0])
                self.assertIn("прайс 1, 2", lines[0])

    def test_errors_do_not_stop_other_products(self):
        lines = self.compare_files(
            "", "A;Звезда;;1;3\nB;Рычаг;300;0;3\nC;Грипсы;1790;1;4",
        )
        self.assertEqual(len(lines), 3)
        self.assertIn("A | НА ПРОВЕРКУ | прайс, строка 1: пустая цена", lines[0])
        self.assertIn("B | НА ПРОВЕРКУ | прайс, строка 2: штук в упаковке", lines[1])
        self.assertIn("C | НОВАЯ | Грипсы — цена 1790 ₽/шт., остаток 4 шт.", lines[2])

    def test_zero_stock_blocks_publication_for_all_statuses(self):
        lines = self.compare_files(
            "A;900;3\nB;900;0", "A;Колодки;900;1;0\nB;Рычаг;900;1;0\nC;Цепь;900;1;0",
        )
        self.assertIn("ИЗМЕНЕНИЕ | Колодки — остаток 3 → 0 шт.", lines[0])
        self.assertIn("БЕЗ ИЗМЕНЕНИЙ", lines[1])
        self.assertIn("НОВАЯ", lines[2])
        for line in lines:
            self.assertIn("недоступен для публикации", line)

    def test_round_half_kopeck_and_distinguish_missing_offer(self):
        lines = self.compare_files("A;0,13;8\nB;240;9", "A;Крепёж;1;8;1")
        self.assertIn("БЕЗ ИЗМЕНЕНИЙ | Крепёж — цена 0,13 ₽/шт., остаток 8 шт.", lines[0])
        self.assertIn("B | НЕТ В ПРАЙСЕ", lines[1])


if __name__ == "__main__":
    unittest.main()
