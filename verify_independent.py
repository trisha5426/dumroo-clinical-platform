#!/usr/bin/env python3
"""Second, independent implementation of the same question. No SQLite, no shared code.

Agreement between this and pipeline.py is the cross-check reported in the design note.
"""
import csv
import sys

DATA = sys.argv[1] if len(sys.argv) > 1 else "data/coherent-clinical-data-csv"


def day(s):
    return s[:10] if s else None


def age_on(birth, on):
    return int(on[:4]) - int(birth[:4]) - (((int(on[5:7]), int(on[8:10])) < (int(birth[5:7]), int(birth[8:10]))))


def main():
    birth = {r["Id"]: day(r["BIRTHDATE"])
             for r in csv.DictReader(open(f"{DATA}/patients.csv", newline="", encoding="utf-8-sig"))}

    first_metformin = {}
    for r in csv.DictReader(open(f"{DATA}/medications.csv", newline="", encoding="utf-8-sig")):
        if "metformin" in r["DESCRIPTION"].lower():
            p, d = r["PATIENT"], day(r["START"])
            if not d:  # a metformin row with no start date cannot define a first dose
                continue
            if p not in first_metformin or d < first_metformin[p]:
                first_metformin[p] = d

    t2dm = {r["PATIENT"] for r in csv.DictReader(open(f"{DATA}/conditions.csv", newline="", encoding="utf-8-sig"))
            if r["CODE"] == "44054006"}

    qualifying = set()
    for r in csv.DictReader(open(f"{DATA}/observations.csv", newline="", encoding="utf-8-sig")):
        if r["CODE"] != "4548-4" or r["PATIENT"] not in first_metformin:
            continue
        try:
            value = float(r["VALUE"])
        except ValueError:
            continue
        observed = day(r["DATE"])
        if not observed:  # skip a row with no date rather than crash on it
            continue
        if value > 5.7 and observed > first_metformin[r["PATIENT"]]:
            qualifying.add(r["PATIENT"])

    answer = {p for p in qualifying
              if p in t2dm and p in birth and age_on(birth[p], first_metformin[p]) >= 18}
    print("patients with metformin:", len(first_metformin))
    print("with type 2 diabetes:", len(t2dm))
    print("with a qualifying HbA1c:", len(qualifying))
    print("ANSWER:", len(answer))


if __name__ == "__main__":
    main()
