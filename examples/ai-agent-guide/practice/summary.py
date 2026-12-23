"""按物种汇总帕尔默群岛企鹅体重，输入表保持只读。"""
import csv
from pathlib import Path
from statistics import mean


def summarize(rows):
    groups = {}
    for row in rows:
        key = row["species"]
        values = groups.setdefault(key, [])
        value = row["body_mass_g"].strip()
        values.append(None if value in ("", "NA") else int(value))
    for species, values in sorted(groups.items()):
        mass = [v for v in values if v is not None]
        yield (species, len(values), len(mass), len(values) - len(mass),
               f"{mean(mass):.1f}" if mass else "NA")


if __name__ == "__main__":
    with Path(__file__).with_name("penguins.csv").open(encoding="utf-8") as source:
        print("species,rows,valid,missing,mean_g")
        for record in summarize(csv.DictReader(source)):
            print(*record, sep=",")
