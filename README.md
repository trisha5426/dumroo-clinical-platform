# Mini Clinical Data Platform

Dumroo Hackathon 2026, Problem 3.

Turns the four raw CSV files into one clean, auditable SQLite store and answers the
question the brief asks:

> How many patients aged 18 or over when they started metformin, with type 2
> diabetes, had at least one HbA1c above 5.7% after their first metformin date?

**Answer on the supplied data set: 66.**

## Run it

```bash
python3 pipeline.py --data <folder with the four CSVs> --db clinical.db --report report.json
```

Python 3.9+ and the standard library only. No packages, no network, no API keys.

The folder is an argument and nothing about patient IDs, row counts or the answer is
written into the code, so the same command runs unchanged on another folder with the
same four files.

Optional flags: `--sample N` (how many of the counted patients to list, default 5),
`--verbose`.

## Output

* `report.json` — the answer, the parameters used, rows loaded per file, every
  rejection reason with counts, supporting audit counts, and a sample of counted
  patients with their first metformin date and first qualifying HbA1c.
* the SQLite file — `patients`, `conditions`, `medications`, `observations` (normalised)
  and `rejects`, where every dropped row is stored with its file, line number, patient
  and the reason it was dropped.

## Tests

```bash
python3 tests/run_tests.py      # pipeline on a hand-built fixture, answer known to be 3
python3 verify_independent.py   # second implementation, no SQLite, same question
```

The fixture covers the rules the real extract never exercises: an under-18 patient, a
patient with no diabetes code, an HbA1c on the same day as the first metformin, an
HbA1c of exactly 5.7, a patient exactly 18 on the day metformin started, a duplicated
observation row, a row with no date, and a row for a patient missing from
`patients.csv`.

## What the pipeline does

1. **Ingest** the four files in a single streaming pass, 5,000 rows per batch.
2. **Normalise** every date to the calendar date written in the file: `conditions`
   stores dates, `medications` and `observations` store full UTC timestamps, and only
   the date part is taken, with no timezone conversion.
3. **Audit** every row it drops into `rejects` with a reason: exact duplicate row,
   missing or unparseable date, missing patient id, or a patient id not present in
   `patients.csv`. Nothing is dropped silently.
4. **Answer** the question in one SQL statement, joining first-metformin-date,
   type 2 diabetes (SNOMED `44054006`), qualifying HbA1c (LOINC `4548-4`, value > 5.7,
   measured on a later day than the first metformin) and age at metformin start.

## Data findings

| File | Rows | Notes |
|---|---|---|
| patients.csv | 3,539 | no duplicate ids, no blank birthdates |
| conditions.csv | 35,874 | dates only, no blank starts, no orphan patients |
| medications.csv | 371,210 | full UTC timestamps, no duplicates, no orphans |
| observations.csv | 1,480,409 | full UTC timestamps, **1,249 exact duplicate rows**, 108,308 text values |

* Every metformin row in this extract uses one description,
  `24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet` (28,065 rows), so
  the match is `description LIKE '%metformin%'`. A `LIKE 'metformin%'` prefix would have
  matched nothing here, because the string starts with "24 HR".
* All 215 patients with a metformin row are adults at their first dose and all have the
  diabetes code, so on this extract the age and diabetes conditions do not change the
  count. They are implemented and tested on the fixture, and they would matter on a
  different folder.
* Removing the 1,249 duplicate observations does not change the answer, because the
  question counts patients, not rows.

## Limits

* SQLite and a single process: correct and fast enough for 1.9 million rows, not a
  production warehouse.
* No de-identification step beyond not exporting identifying columns; the brief says the
  data is synthetic.
* The pipeline does not decide clinical meaning beyond the codes given in the brief.
  Metformin is matched by description, not RxNorm code, because the brief describes the
  rule in words ("any metformin row") and only one description exists here.
* A numeric-typed observation whose value is not a number (for example `120/80`) is
  kept with a NULL numeric value and counted in the report rather than dropped. There
  are none of those in this extract, but a different folder may have them.
