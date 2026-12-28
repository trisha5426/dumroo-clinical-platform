# AI log

What AI was used for, what it got wrong, and what changed as a result.

## Used for

* Drafting the pipeline structure (ingest, normalise, rejects, one answer query) and
  the SQL.
* Profiling the four files before writing anything: row counts against the brief,
  duplicate rows, date formats, blank fields, orphan patient ids, and the actual
  metformin description strings.
* Writing the fixture and the independent second implementation used to check the
  answer.

## What it got wrong, and the fix

1. **The metformin match.** The first version used `description LIKE 'metformin%'`. The
   data's only metformin description begins "24 HR Metformin hydrochloride...", so that
   pattern matches zero rows and the answer would have been 0. Caught by printing the
   distinct descriptions containing "metformin" before trusting the query; the match is
   now `%metformin%`.
2. **Memory.** The first ingest kept whole rows in a set to find duplicates, which was
   killed on the 1.48 million-row file. Replaced with 64-bit row hashes and batched
   inserts; runtime is now about 14 seconds and memory stays flat.
3. **A sample list that did not match the answer.** The patient sample initially listed
   candidates (adult with metformin and a diabetes code) rather than the patients who
   actually satisfy the HbA1c condition, so it showed patients the answer excluded. The
   fixture test caught it; the sample now joins the same conditions as the count.
4. **Fixture expectations.** The first test expected 7 loaded observation rows when 8
   is correct (11 rows, 3 rejected). The test was wrong, not the pipeline; corrected and
   now asserted against explicit reject counts.

## What was checked by hand rather than trusted

* Every row count against the brief's table (3,539 / 35,874 / 371,210 / 1,480,409).
* The date formats in each file, per file, before writing the parser.
* The five sample patients in `report.json`, reading their birthdate, first metformin
  date and first qualifying HbA1c to confirm the arithmetic makes sense.
* The answer itself, by a second implementation with no shared code.
