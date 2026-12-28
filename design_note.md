# Design note — Mini Clinical Data Platform

**Answer: 66 patients.**

## The design

One pass per file into SQLite, a rejects table for anything dropped, and one SQL
statement for the question. The pipeline takes the data folder as an argument and holds
no patient IDs, row counts or answer in the code, so it can be pointed at another folder
with the same layout.

The question breaks into four conditions that each have to be true for the same patient:
an adult at the first metformin date, a type 2 diabetes diagnosis, an HbA1c above 5.7,
and that HbA1c measured on a later day than the first metformin. Doing it as one query
with joins, rather than four passes with sets in memory, keeps the logic visible and lets
the database do the work: 1.9 million rows in about 14 seconds on a laptop.

## The judgement calls, and why

**Dates as written.** `conditions` stores `YYYY-MM-DD`, while `medications` and
`observations` store `YYYY-MM-DDTHH:MM:SSZ`. I take the first ten characters and never
convert a timezone, which is what "use the calendar dates as written" asks for. A UTC
timestamp converted to IST would move roughly a third of the evening rows onto the next
day and quietly change the answer.

**Duplicates.** There are 1,249 exact duplicate rows in `observations`. I drop the later
copy and record it in `rejects` rather than deduplicating silently. It does not change
the answer here because the question counts patients, but a silent drop is the kind of
thing that makes a number untrustworthy later.

**Nothing dropped silently.** Every rejected row keeps its file, line number, patient and
reason. In this extract that is 1,249 duplicates and nothing else: no orphans, no blank
dates, no blank patient ids.

**Metformin by description.** Every metformin row in this data has the same description,
which begins "24 HR Metformin hydrochloride...". A prefix match would have returned zero
rows; the match is therefore `%metformin%`.

**Strictly later, strictly above.** "After their first metformin date" means a later
calendar day, so a same-day HbA1c does not count; that excludes 4 patients who would
otherwise qualify. "Above 5.7%" excludes exactly 5.7.

**Age on the day, not today.** Age is computed at the first metformin date. Patients
exactly 18 that day are included, which the fixture tests.

## What I left out, and why

* No web UI or dashboard. The brief asks for a pipeline, an answer and a design note;
  a UI would have cost hours that went into verification instead.
* No warehouse or container setup. SQLite is enough for 1.9 million rows and it means
  the reviewer can run it with nothing installed.
* No attempt to interpret clinical intent beyond the codes in the brief. Where the brief
  gives a code I use it; where it gives words ("any metformin row") I follow the words.
* No de-identification layer. The brief states the data is synthetic and asks for a
  private dataset, not a re-identification pipeline.

## How the number was checked

Two independent implementations agree on 66: the SQL pipeline, and
`verify_independent.py`, a plain-Python pass with no database that recomputes the same
question from the CSVs. A hand-built fixture with a known answer of 3 covers the rules
the real extract never triggers (under-18, no diabetes code, same-day HbA1c, exactly
5.7, exactly 18, duplicate row, missing date, orphan patient).

Sensitivity, for transparency: counting a same-day HbA1c would give 70; a threshold of
5.6 would give 68, 6.0 would give 36, and 6.5 would give 6. The headline number is
sensitive to the threshold, so the threshold is a parameter in the code, not a literal
buried in the query.

## AI log

See `ai_log.md`.
