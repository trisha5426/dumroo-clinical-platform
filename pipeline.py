#!/usr/bin/env python3
"""
Mini Clinical Data Platform - Dumroo Hackathon 2026, Problem 3.

Turns the four raw CSV files into one clean, auditable store and answers:

    How many patients aged 18 or over when they started metformin, with type 2
    diabetes, had at least one HbA1c above 5.7% after their first metformin date?

Design rules this follows:
  * The data folder is an argument. Nothing about patient IDs, counts or the
    answer is written into the code, so it runs unchanged on another folder
    with the same layout.
  * Every row that is dropped is written to `rejects` with a reason. Nothing is
    silently discarded.
  * Calendar dates are taken exactly as written in the files. Timestamps are
    truncated to their date part with no timezone conversion.

Usage:
    python3 pipeline.py --data <folder> [--db clinical.db] [--report report.json]
                        [--sample 5] [--verbose]
"""

import argparse
import csv
import json
import os
import sqlite3
import sys
import hashlib
from collections import Counter, defaultdict
from datetime import date

# ---------------------------------------------------------------- configuration
# Clinical codes come from the brief. They are parameters, not hidden assumptions.
T2DM_CODE = "44054006"      # SNOMED CT, "Diabetes" in this data set
HBA1C_CODE = "4548-4"       # LOINC, HbA1c in %
HBA1C_THRESHOLD = 5.7       # strictly above this counts
METFORMIN_PATTERN = "%metformin%"   # matches any medication row naming metformin
MIN_AGE = 18

FILES = {
    "patients":     ("patients.csv",     ["Id", "BIRTHDATE"]),
    "conditions":   ("conditions.csv",   ["PATIENT", "START", "CODE"]),
    "medications":  ("medications.csv",  ["PATIENT", "START", "CODE", "DESCRIPTION"]),
    "observations": ("observations.csv", ["PATIENT", "DATE", "CODE"]),
}

SCHEMA = """
DROP TABLE IF EXISTS patients;
DROP TABLE IF EXISTS conditions;
DROP TABLE IF EXISTS medications;
DROP TABLE IF EXISTS observations;
DROP TABLE IF EXISTS rejects;

CREATE TABLE patients (
    id TEXT PRIMARY KEY,
    birthdate TEXT,
    deathdate TEXT,
    gender TEXT
);
CREATE TABLE conditions (
    patient TEXT, start_date TEXT, stop_date TEXT, code TEXT, description TEXT
);
CREATE TABLE medications (
    patient TEXT, start_date TEXT, stop_date TEXT, code TEXT, description TEXT
);
CREATE TABLE observations (
    patient TEXT, date TEXT, code TEXT, description TEXT,
    value_raw TEXT, value_num REAL, units TEXT, type TEXT
);
-- Every dropped row lands here with the reason it was dropped.
CREATE TABLE rejects (
    source_file TEXT, line_no INTEGER, patient TEXT, reason TEXT, detail TEXT
);
"""


def parse_date(raw):
    """Return the calendar date exactly as written, or None if unusable.

    Accepts 'YYYY-MM-DD' and 'YYYY-MM-DDTHH:MM:SSZ'. The date part is kept
    as written; no timezone shifting, which is what the brief asks for.
    """
    if raw is None:
        return None
    s = raw.strip()
    if not s:
        return None
    head = s[:10]
    try:
        date.fromisoformat(head)
    except ValueError:
        return None
    return head


def to_float(raw):
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        return None


class Ingest:
    """Streams each CSV into SQLite in batches.

    Memory stays flat: duplicate detection uses a set of 64-bit row hashes
    rather than holding whole rows, which matters at 1.9 million rows.
    """

    BATCH = 5000

    def __init__(self, conn, verbose=False):
        self.conn = conn
        self.verbose = verbose
        self.rejects = Counter()
        self.loaded = Counter()
        self.skipped_non_numeric = 0
        self._reject_buf = []

    def reject(self, source, line_no, patient, reason, detail=""):
        self.rejects[reason] += 1
        self._reject_buf.append((source, line_no, patient or "", reason, str(detail)[:200]))
        if len(self._reject_buf) >= self.BATCH:
            self.flush_rejects()

    def flush_rejects(self):
        if self._reject_buf:
            self.conn.executemany("INSERT INTO rejects VALUES (?,?,?,?,?)", self._reject_buf)
            self._reject_buf.clear()

    @staticmethod
    def row_hash(row):
        joined = "\x1f".join(f"{k}={row.get(k)}" for k in row.keys())
        return int.from_bytes(hashlib.blake2b(joined.encode("utf-8", "replace"), digest_size=8).digest(), "big")

    def rows(self, folder, name):
        filename, required = FILES[name]
        path = os.path.join(folder, filename)
        if not os.path.exists(path):
            raise SystemExit(f"missing required file: {path}")
        with open(path, newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            missing = [c for c in required if c not in (reader.fieldnames or [])]
            if missing:
                raise SystemExit(f"{filename} is missing columns: {missing}")
            for line_no, row in enumerate(reader, start=2):
                yield line_no, row

    def run(self, folder):
        self.conn.executescript(SCHEMA)
        self.load_patients(folder)
        known = {r[0] for r in self.conn.execute("SELECT id FROM patients")}
        self.load_conditions(folder, known)
        self.load_medications(folder, known)
        self.load_observations(folder, known)
        self.flush_rejects()
        self.conn.commit()

    def load_patients(self, folder):
        seen = set(); buf = []
        for line_no, row in self.rows(folder, "patients"):
            pid = (row.get("Id") or "").strip()
            if not pid:
                self.reject("patients.csv", line_no, "", "missing patient id"); continue
            if pid in seen:
                self.reject("patients.csv", line_no, pid, "duplicate patient id"); continue
            birth = parse_date(row.get("BIRTHDATE"))
            if not birth:
                self.reject("patients.csv", line_no, pid, "missing or unparseable birthdate", row.get("BIRTHDATE")); continue
            seen.add(pid)
            buf.append((pid, birth, parse_date(row.get("DEATHDATE")), (row.get("GENDER") or "").strip()))
            self.loaded["patients"] += 1
            if len(buf) >= self.BATCH:
                self.conn.executemany("INSERT INTO patients VALUES (?,?,?,?)", buf); buf.clear()
        if buf:
            self.conn.executemany("INSERT INTO patients VALUES (?,?,?,?)", buf)

    def _load_dated(self, folder, name, table, known, date_col, build):
        seen = set(); buf = []
        filename = FILES[name][0]
        for line_no, row in self.rows(folder, name):
            pid = (row.get("PATIENT") or "").strip()
            if not pid:
                self.reject(filename, line_no, "", "missing patient id"); continue
            if pid not in known:
                self.reject(filename, line_no, pid, "patient id not in patients.csv"); continue
            when = parse_date(row.get(date_col))
            if not when:
                self.reject(filename, line_no, pid, "missing or unparseable date", row.get(date_col)); continue
            h = self.row_hash(row)
            if h in seen:
                self.reject(filename, line_no, pid, "exact duplicate row"); continue
            seen.add(h)
            buf.append(build(pid, when, row))
            self.loaded[name] += 1
            if len(buf) >= self.BATCH:
                self.conn.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(buf[0]))})", buf); buf.clear()
        if buf:
            self.conn.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(buf[0]))})", buf)

    def load_conditions(self, folder, known):
        self._load_dated(folder, "conditions", "conditions", known, "START",
                         lambda pid, when, row: (pid, when, parse_date(row.get("STOP")), row.get("CODE"), row.get("DESCRIPTION")))

    def load_medications(self, folder, known):
        self._load_dated(folder, "medications", "medications", known, "START",
                         lambda pid, when, row: (pid, when, parse_date(row.get("STOP")), row.get("CODE"), row.get("DESCRIPTION")))

    def load_observations(self, folder, known):
        def build(pid, when, row):
            raw_value = row.get("VALUE")
            num = to_float(raw_value)
            if num is None and (row.get("TYPE") or "").strip() == "numeric":
                self.skipped_non_numeric += 1
            return (pid, when, row.get("CODE"), row.get("DESCRIPTION"), raw_value, num, row.get("UNITS"), row.get("TYPE"))
        self._load_dated(folder, "observations", "observations", known, "DATE", build)


# ------------------------------------------------------------------- the answer
ANSWER_SQL = """
WITH metformin AS (
    SELECT patient, MIN(start_date) AS first_metformin
    FROM medications
    WHERE lower(description) LIKE :pattern
    GROUP BY patient
),
t2dm AS (
    SELECT DISTINCT patient FROM conditions WHERE code = :t2dm
),
qualifying_hba1c AS (
    SELECT DISTINCT o.patient
    FROM observations o
    JOIN metformin m ON m.patient = o.patient
    WHERE o.code = :hba1c
      AND o.value_num IS NOT NULL
      AND o.value_num > :threshold
      AND o.date > m.first_metformin          -- a later day than the first metformin date
)
SELECT COUNT(*) FROM metformin m
JOIN patients p            ON p.id = m.patient
JOIN t2dm t                ON t.patient = m.patient
JOIN qualifying_hba1c h    ON h.patient = m.patient
WHERE p.birthdate <= date(m.first_metformin, :minus_years)   -- aged 18 or over on that day
"""


def answer(conn):
    params = {
        "pattern": METFORMIN_PATTERN,
        "t2dm": T2DM_CODE,
        "hba1c": HBA1C_CODE,
        "threshold": HBA1C_THRESHOLD,
        "minus_years": f"-{MIN_AGE} years",
    }
    return conn.execute(ANSWER_SQL, params).fetchone()[0]


def audit(conn):
    """Supporting counts, so the headline number can be checked step by step."""
    q = lambda sql, p=(): conn.execute(sql, p).fetchone()[0]
    return {
        "patients_loaded": q("SELECT COUNT(*) FROM patients"),
        "patients_with_any_metformin": q(
            "SELECT COUNT(DISTINCT patient) FROM medications WHERE lower(description) LIKE ?",
            (METFORMIN_PATTERN,)),
        "patients_with_t2dm_code": q(
            "SELECT COUNT(DISTINCT patient) FROM conditions WHERE code = ?", (T2DM_CODE,)),
        "patients_with_hba1c": q(
            "SELECT COUNT(DISTINCT patient) FROM observations WHERE code = ?", (HBA1C_CODE,)),
        "patients_with_qualifying_hba1c": q(
            """SELECT COUNT(DISTINCT o.patient) FROM observations o
               JOIN (SELECT patient, MIN(start_date) f FROM medications
                     WHERE lower(description) LIKE ? GROUP BY patient) m
                 ON m.patient = o.patient
               WHERE o.code = ? AND o.value_num > ? AND o.date > m.f""",
            (METFORMIN_PATTERN, HBA1C_CODE, HBA1C_THRESHOLD)),
        "deceased_before_first_metformin": q(
            """SELECT COUNT(*) FROM patients p
               JOIN (SELECT patient, MIN(start_date) f FROM medications
                     WHERE lower(description) LIKE ? GROUP BY patient) m ON m.patient = p.id
               WHERE p.deathdate IS NOT NULL AND p.deathdate < m.f""",
            (METFORMIN_PATTERN,)),
    }


def sample(conn, n):
    """The counted patients themselves, so the headline number can be spot-checked."""
    rows = conn.execute(
        """SELECT p.id, p.birthdate, m.first_metformin,
                  (SELECT MIN(o.date) FROM observations o
                    WHERE o.patient = p.id AND o.code = :hba1c
                      AND o.value_num > :thr AND o.date > m.first_metformin) AS first_qualifying_hba1c
           FROM (SELECT patient, MIN(start_date) first_metformin FROM medications
                 WHERE lower(description) LIKE :pattern GROUP BY patient) m
           JOIN patients p ON p.id = m.patient
           JOIN (SELECT DISTINCT patient FROM conditions WHERE code = :t2dm) t ON t.patient = p.id
           JOIN (SELECT DISTINCT o2.patient FROM observations o2
                 JOIN (SELECT patient, MIN(start_date) f FROM medications
                       WHERE lower(description) LIKE :pattern GROUP BY patient) m2
                   ON m2.patient = o2.patient
                 WHERE o2.code = :hba1c AND o2.value_num IS NOT NULL
                   AND o2.value_num > :thr AND o2.date > m2.f) q ON q.patient = p.id
           WHERE p.birthdate <= date(m.first_metformin, '-18 years')
           ORDER BY p.id
           LIMIT :n""",
        {"pattern": METFORMIN_PATTERN, "t2dm": T2DM_CODE, "hba1c": HBA1C_CODE,
         "thr": HBA1C_THRESHOLD, "n": n},
    ).fetchall()
    return [dict(zip(["patient_id", "birthdate", "first_metformin", "first_qualifying_hba1c"], r)) for r in rows]


def main():
    ap = argparse.ArgumentParser(description="Mini clinical data platform: ingest, audit, answer.")
    ap.add_argument("--data", required=True, help="folder containing the four CSV files")
    ap.add_argument("--db", default="clinical.db", help="SQLite file to build")
    ap.add_argument("--report", default="report.json", help="where to write the JSON report")
    ap.add_argument("--sample", type=int, default=5, help="how many qualifying patients to show")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    if not os.path.isdir(args.data):
        raise SystemExit(f"not a folder: {args.data}")

    if os.path.exists(args.db):
        os.remove(args.db)
    conn = sqlite3.connect(args.db)
    conn.execute("PRAGMA journal_mode=OFF")
    conn.execute("PRAGMA synchronous=OFF")

    ing = Ingest(conn, args.verbose)
    ing.run(args.data)

    conn.executescript("""
        CREATE INDEX IF NOT EXISTS ix_med_patient ON medications(patient);
        CREATE INDEX IF NOT EXISTS ix_med_desc ON medications(description);
        CREATE INDEX IF NOT EXISTS ix_cond_code ON conditions(code, patient);
        CREATE INDEX IF NOT EXISTS ix_obs_code ON observations(code, patient, date);
    """)
    conn.commit()

    count = answer(conn)
    report = {
        "question": ("How many patients aged 18 or over when they started metformin, "
                     "with type 2 diabetes, had at least one HbA1c above 5.7% after "
                     "their first metformin date?"),
        "answer": count,
        "parameters": {
            "t2dm_code": T2DM_CODE, "hba1c_code": HBA1C_CODE,
            "hba1c_threshold": HBA1C_THRESHOLD, "min_age": MIN_AGE,
            "metformin_match": METFORMIN_PATTERN,
        },
        "rows_loaded": dict(ing.loaded),
        "rows_rejected": dict(ing.rejects),
        "rejected_total": sum(ing.rejects.values()),
        "numeric_rows_kept_with_non_numeric_value": ing.skipped_non_numeric,
        "audit": audit(conn),
        "sample_qualifying_patients": sample(conn, args.sample),
        "data_folder": os.path.abspath(args.data),
    }
    with open(args.report, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)

    print("=" * 66)
    print("ANSWER:", count)
    print("=" * 66)
    print("rows loaded   :", dict(ing.loaded))
    print("rows rejected :", dict(ing.rejects) or "none")
    print("numeric rows kept with a non-numeric value:", ing.skipped_non_numeric)
    print("audit         :", json.dumps(report["audit"], indent=2))
    print("report written:", args.report)
    conn.close()


if __name__ == "__main__":
    main()
