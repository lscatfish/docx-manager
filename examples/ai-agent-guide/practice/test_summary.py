import csv
import unittest
from pathlib import Path

from summary import summarize


class SummaryTests(unittest.TestCase):
    def test_public_table(self):
        root = Path(__file__).parent
        with (root / "penguins.csv").open(encoding="utf-8") as f:
            actual = list(summarize(csv.DictReader(f)))
        with (root / "expected.csv").open(encoding="utf-8") as f:
            expected = list(csv.reader(f))[1:]
        self.assertEqual([list(map(str, row)) for row in actual], expected)
        self.assertEqual(sum(r[1] for r in actual), 344)
        self.assertEqual(sum(r[2] for r in actual), 342)

    def test_missing(self):
        rows = [{"species": "A", "body_mass_g": mass, "sex": "NA"}
                for mass in ("", "NA", "2500")]
        self.assertEqual(list(summarize(rows)), [("A", 3, 1, 2, "2500.0")])
        self.assertEqual(list(summarize(rows[:2])), [("A", 2, 0, 2, "NA")])

    def test_invalid(self):
        with self.assertRaises(ValueError):
            list(summarize([{"species": "A", "body_mass_g": "abc"}]))


if __name__ == "__main__":
    unittest.main()
