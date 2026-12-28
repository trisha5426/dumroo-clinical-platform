# Mini Clinical Data Platform

Dumroo Hackathon 2026, Problem 3.

**The question.** How many patients aged 18 or over when they started metformin, with type 2 diabetes, had at least one HbA1c above 5.7% after their first metformin date?

**The answer on the supplied data set is 66 patients.**

Reproduce it with the four CSV files from the problem statement:

```
python3 pipeline.py --data <folder with the four CSVs> --db clinical.db --report report.json
```

Python 3.9+ and the standard library only. No packages, no network, no API keys. The data folder is an argument, and nothing about patient ids, row counts or the answer is written into the code, so the same command runs on another folder with the same layout.

## What is in the repository

- `pipeline.py` - the pipeline: streaming ingest, the rejects table, and the one SQL statement that answers the question.
- `report.json` - the output for the supplied data: the answer, the parameters used, rows loaded per file, every rejection reason with counts, the audit counts, and a sample of counted patients.
- `verify_independent.py` - a second implementation of the same question in plain Python, with no SQLite and no shared code, used as the cross-check.
- `tests/run_tests.py` - runs the pipeline on the fixture and checks the known answer.
- `tests/fixture/` - the hand-built fixture: four small CSVs covering the rules the real extract never triggers.
- `design_note.md` - the design decisions, the limits, and what was left out and why.
- `ai_log.md` - what AI was used for, and what was changed or rejected.
- `docs/index.html` - a page with the walkthrough video.
- `docs/dumroo-demo.mp4` - the 54-second walkthrough.

## Demo

- Video: https://trisha5426.github.io/dumroo-clinical-platform/dumroo-demo.mp4
- Page: https://trisha5426.github.io/dumroo-clinical-platform/

## How the answer was verified

Two independent implementations agree on 66: the SQL pipeline, and `verify_independent.py`, which recomputes the question from the CSVs with no database.

```
python3 verify_independent.py <folder with the four CSVs>
```

A hand-built fixture with a known answer of 3 covers the rules the real extract never triggers: an under-18 patient, a patient with no diabetes code, an HbA1c on the same day as the first metformin, an HbA1c of exactly 5.7, a patient exactly 18 on the day metformin started, a duplicated observation row, a row with no date, and a row for a patient missing from `patients.csv`.

```
python3 tests/run_tests.py
```

The report also records the sensitivity: counting a same-day HbA1c gives 70, a threshold of 5.6 gives 68, 6.0 gives 36 and 6.5 gives 6. The threshold is a parameter in the code, not a literal buried in the query.

## What the pipeline drops, and why

Every row the pipeline will not load goes into a `rejects` table with its file, line number, patient id and the reason. Nothing is dropped silently.

On the supplied data that is 1,249 rows, all of them exact duplicates in `observations.csv` (1,480,409 rows in, 1,479,160 loaded). The later copy is dropped and recorded. It does not change the answer, because the question counts patients rather than rows.

The pipeline also rejects a missing or unparseable date, a missing patient id, and a patient id that is not in `patients.csv`. None of those occur in this extract; all three are exercised by the fixture.

## Data findings

- 1,889,783 rows loaded in total: patients 3,539, conditions 35,874, medications 371,210, observations 1,479,160.
- 215 patients have a metformin row, 382 carry the type 2 diabetes code (SNOMED 44054006), 1,786 have an HbA1c (LOINC 4548-4), and 66 meet every condition.
- Every metformin row in this extract uses one description, `24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet`, so the match is `description LIKE '%metformin%'`. A prefix match would have returned nothing.
- Dates are taken as the calendar date written in the file, the first ten characters, with no timezone conversion. Converting a UTC timestamp to IST would move a large share of the evening rows onto the next day and change the answer.

## Limits

- SQLite in one process: correct and fast enough for 1.9 million rows (about 14 seconds on a laptop), not a production warehouse.
- No de-identification layer beyond not exporting identifying columns. The brief states the data is synthetic.
- No web UI or dashboard. The brief asks for a pipeline, an answer and a design note, and the hours went into verification instead.
