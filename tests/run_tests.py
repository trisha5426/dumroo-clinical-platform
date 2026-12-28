#!/usr/bin/env python3
"""Runs the pipeline on a small hand-built fixture where the answer is known.

The fixture deliberately exercises every rule the real extract does not:
an under-18 patient, a patient with no diabetes code, an HbA1c on the same
day as the first metformin, an HbA1c of exactly 5.7, a patient exactly 18 on
the day metformin started, a duplicated observation row, a row with no date,
and a row for a patient who is not in patients.csv.

Expected answer: 3 (P1, P6, P7).
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIXTURE = os.path.join(HERE, "fixture")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        db = os.path.join(tmp, "t.db")
        report = os.path.join(tmp, "t.json")
        subprocess.run(
            [sys.executable, os.path.join(ROOT, "pipeline.py"),
             "--data", FIXTURE, "--db", db, "--report", report, "--sample", "10"],
            check=True, stdout=subprocess.DEVNULL,
        )
        with open(report) as fh:
            r = json.load(fh)

    failures = []
    if r["answer"] != 3:
        failures.append(f"answer: expected 3, got {r['answer']}")
    expected_rejects = {
        "exact duplicate row": 1,
        "missing or unparseable date": 1,
        "patient id not in patients.csv": 1,
    }
    if r["rows_rejected"] != expected_rejects:
        failures.append(f"rejects: expected {expected_rejects}, got {r['rows_rejected']}")
    if r["rows_loaded"]["observations"] != 8:
        failures.append(f"observations loaded: expected 8, got {r['rows_loaded']['observations']}")
    sample_ids = {p["patient_id"] for p in r["sample_qualifying_patients"]}
    if sample_ids != {"P1", "P6", "P7"}:
        failures.append(f"qualifying patients: expected P1, P6, P7, got {sorted(sample_ids)}")

    if failures:
        print("FAIL")
        for f in failures:
            print(" -", f)
        return 1
    print("PASS  answer=3 (P1, P6, P7), rejects and row counts as expected")
    return 0


if __name__ == "__main__":
    sys.exit(main())
