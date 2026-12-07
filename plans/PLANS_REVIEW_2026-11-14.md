# Review of the plans, 2026-11-14

A review of everything in `plans/`, `docs/decisions.md`, `AGENTS.md` and `README.md`, before any
code is written. The brief: the code must be easy for a person to read and maintain, correct,
and free of the usual machine-generated clutter: the same thing stated in five places,
settings scattered through the code, invented vocabulary. This review judges the plans by
that standard. It was written by the same author as the plans, deliberately reading them cold.

> **Applied on 2026-11-14.** This review is kept as the record of why the plans look as they do.
> The rules it argued for are now standing rules in `../docs/engineering-standards.md` (D-022),
> binding on every later change, not only on the edits that answered this review. Where each
> finding landed:
>
> | # | Landed in |
> |---|---|
> | 1 | `tables/shapes/` (five shape files). The user took the one-file-per-parent alternative (D-023, superseding D-019's stubs): each parent file's §14 holds its children, `meta`, `raw` and the views get one file each, 65 files become 21 |
> | 2 | D-017; `implementation-plan.md` §4.3 and §12.5–§12.6; `README.md`, "How plans/ relates to docs/" |
> | 3 | D-015 (supersedes D-011); `implementation-plan.md` §5.1; `tables/README.md` §7 and §11; both example tables |
> | 4 | D-018; `implementation-plan.md` §12.3; `tables/README.md` §14.3; `tests/make_snapshot.py` |
> | 5 | `engineering-standards.md` §1.1, the table of owners; the `multiline` flag on `Column` replaces the newline list; `sources/sacctmgr_limits.py`; `TYPED_KEYS` in the config module |
> | 6 | `implementation-plan.md` §4: `Column`, `Table`, `RawOnly`, five shape functions, no verbs |
> | 7 | `implementation-plan.md` §2.2 and §8.6: one input type, `store/rebuild.py` |
> | 8 | Deferred, tracked in `README.md`, "Still to do". `AGENTS.md` got the vocabulary and `TIMESTAMP` fixes so that it does not contradict the plan |
> | 9 | `implementation-plan.md` §8.4, §8.7, §8.8: requirements kept, numbers and SQL struck, "measured in M1" |
> | 10 | D-016; `TIMESTAMP` everywhere; the ICU check dropped from M0 |
> | 11 | `tools/profile_bundle.py`; the evidence file keeps the command and the input's SHA-256 |
> | 12 | `implementation-plan.md` §14, M3-zero on `scontrol_reservation` |
> | 13 | D-021 and `engineering-standards.md` §3.3; applied across every document |
> | 14 | D-020: the collapsed record's `job_ref` is its `job_id`; the join rule in `tables/README.md` §5 |
> | 15 | one status line (`README.md`); "verbatim" dropped from the NULL phrases; the stub form; the markdown-shape test dropped |

**How to read it.** Findings are sorted into three tiers:

- **Tier 1: fix before Stage 2.** These shape how the code will be organised. Fixing them later
  means rewriting documents and code.
- **Tier 2: fix during Stage 2 or the first milestone.** Real improvements, but they can be
  made while writing the remaining files or the first code.
- **Tier 3: pedantic.** Noted so nobody wonders whether they were considered. Do them if a
  file is open anyway. Skip them otherwise.

The summary first; the detail and the evidence follow.

## Summary

| # | Finding | Tier |
|---|---|---|
| 1 | 65 table files, most of them copies of three shapes. Document the shapes once | 1 |
| 2 | The schema is specified twice (markdown, then code), kept in sync by a test, forever | 1 |
| 3 | Sentinel words repeated per column: `text(null={"(null)"})` appears 23 times in one file | 1 |
| 4 | Test data hidden inside markdown. Put it in `tests/reference_data/` | 1 |
| 5 | Facts with no single home: free-text keys, magic numbers, the "never a newline" list | 1 |
| 6 | The field-map mini-language (`one`, `split`, `zip`, `explode`, `P.`) is too clever | 2 |
| 7 | Rebuilding `core` from `raw` must not become a second code path through every reader | 2 |
| 8 | The same rules are written out in AGENTS.md and in the plan. One of them should be a pointer | 2 |
| 9 | Over-specified mechanics (batch sizes, SQL syntax, a 30-second wait) that will be wrong by the time they're coded | 2 |
| 10 | `TIMESTAMPTZ` drags in the ICU extension for no gain | 2 |
| 11 | The measurement script lives inside a markdown file | 2 |
| 12 | Start the `core` work with a small source, not squeue's 119 columns | 2 |
| 13 | Vocabulary: a few words to replace, and a few that are fine | 2 |
| 14 | `job_ref` for a collapsed array is a moving target; say so where downstream will look | 2 |
| 15 | Heading-count rigidity, dated status lines, phrase lists | 3 |

Overall: the **substance** of the plans is sound. The input is understood, the evidence is
measured rather than guessed, the key choices (`JobID` as the sacct key, one TRES table per
parent, scalar limits on the parent, no magic numbers) are right and justified. What needs
work is **shape**: the documents and the planned code repeat themselves, and a few mechanisms
are more elaborate than the problem needs. Nearly every Tier 1 item is a case of "say it once".

## Tier 1: fix before Stage 2

### 1. Sixty-five table files, most of them the same three shapes

**What's wrong.** The index in `tables/README.md` §15 lists 65 files. Of the 43 `core` tables,
21 are TRES tables, 13 are node lists, and most of the rest are name lists or partition lists.
Each would get the full 13-section treatment: purpose, sources, grain, relationships, a column
table, companions, raw-only fields, issues, an example, invariants, checked-on, TO VERIFY,
changes. For `core.scontrol_reservation_node` (four meaningful columns) that is a page of
boilerplate around one line of information: "the `Nodes` hostlist, expanded".

The user asked for one file per table, and this review doesn't override that. But if the
instruction stands, the files for shape-sharing children must be **stubs**, not copies: the
shape file says how a TRES table works; the stub says which parent, which source field, which
`kind` values, and anything unusual. Ten lines, not two hundred.

**What to do.**
- Write three shape files once: `tables/shapes/tres_table.md`, `shapes/node_list_table.md`,
  `shapes/name_list_table.md`. Each holds the full column table, the unit rule, the example and
  the invariants, written once.
- Each child-table file becomes a stub with: parent, source field(s), `kind` values, any
  deviation, and the count on the example bundle. The template in §14 gets a short form for
  stubs.
- In code, the same shapes are three functions that build a `TableSpec` from a parent name and
  a kind list. That's the DRY version of the same idea, and the two should line up.
- **Alternatively,** drop to one file per *parent* table, with its children listed in a table
  inside it. That cuts 65 files to about 25. This review recommends it, but it changes an
  instruction the user gave, so it needs the user's yes.

**Why it matters.** 21 copies of a column table will drift. Someone fixing the TRES unit rule
will fix it in 14 files and miss 7. The code will then be written from whichever file the
implementer opened.

### 2. The schema is specified twice, and kept in sync by a test

**What's wrong.** The column tables in `plans/tables/*.md` are hand-written. The plan (§4.1)
then has them transcribed into `TableSpec`s in code, and (§12.6, check 5) has a test that
compares the two. `docs/schema.md` is then generated from the code, making a third copy. The
plan does say the markdown becomes "history" at milestone 4, but check 5 and the words
"transcribe" mean the two copies are maintained in parallel for the whole build.

**What to do.** Pick one owner per phase, and make the hand-off explicit:
- **Now, while planning:** the markdown is the design. Fine.
- **From the milestone where a source's adapter is written:** the code is the owner of that
  source's column list. The matching markdown column table is **deleted** and replaced with a
  pointer to the generated `docs/schema.md`. The rest of the table file (purpose, grain, keys,
  quirks, TO VERIFY) stays, because that's the part that explains *why*, which code can't.
- Drop check 5. A test that compares two hand-maintained copies of the same list is a test that
  says "you forgot to edit the other file". Having one file is the fix, not a test.
- Keep `docs/schema.md` generated, and have CI fail if it's stale (`generate && git diff
  --exit-code`). That's the one sync check worth having.

### 3. Sentinel words are declared per column, 119 times over

**What's wrong.** `core.squeue_job.md` contains `text(null={"(null)"})` 23 times,
`text(null={"N/A"})` 8 times, `integer(null={"N/A"})` 7 times, `epoch(null={"N/A"})` 7 times,
`text(null={"NA"})` 6 times, and so on. D-011 ("sentinels are mapped per column, never
globally") was justified by one fact: a QOS is named `unlimited`. That fact says *name
columns* must not treat words as sentinels. It doesn't follow that every one of ~600 columns
should spell out its own list. In code this becomes 600 FieldSpec lines, each carrying a copy
of a small set, and the day squeue prints `(null)` somewhere new, someone edits 40 of them.

**What to do.** Replace per-column sentinel sets with a small number of **named value
profiles**, declared once in `slurmsnap_common/values/sentinels.py`:

| Profile | NULL words | Used by |
|---|---|---|
| `TEXT` | `(null)`, `N/A`, `n/a`, `NA`, `None`, `NONE`, empty | free-text and optional-name columns |
| `NAME` | empty only | names that are keys or joins: `account`, `qos`, `user_name`, `partition` |
| `NUMBER` | `N/A`, `*`, empty | counts |
| `TIME` | `N/A`, `None`, `Unknown`, `0` where stated | epoch columns |
| `DURATION` | `INVALID`, `N/A` + unlimited: `UNLIMITED`, `INFINITE` | durations |

A column names its profile. A column that differs says so explicitly (`null=NUMBER - {"*"}`),
and that is rare enough to be informative. D-011 stays true in spirit, "no word is a sentinel
in every column", but the mechanism is five lists, not six hundred.

**Also:** squeue's `exit_code` and `DerivedEC` have the note "looks like `M:SS` when the signal
has two digits; never parse it as a duration". Good catch, but it's a note. The profile system
handles it by giving those columns the `exit_code()` parser and nothing else; the note belongs
in the parser's docstring, once.

### 4. Reference test data is hidden inside markdown

**What's wrong.** §12.3 of the plan makes every table file's §9 JSON block a test: the test
suite scans `plans/tables/**/*.md` for fenced `json` blocks, parses them, and runs them. It's
neat and it's wrong for maintainers. When a test fails, the failure points at a JSON object
inside a 27 KB markdown file. Editing a test means editing documentation. Documentation
formatting (a stray backtick) breaks the test suite. And nobody looking in `tests/` finds the
data.

**What to do.**
- Put the data where test data goes: `tests/reference_data/<source>/<case>.json`, one file per
  case, with the same `{"input": …, "expect": …}` shape already designed. Call the directory
  `reference_data`. Not "fixtures", not "golden files", not "oracles".
- Each table file's §9 shows one case inline for the reader and **links** to the directory for
  the rest. The inline copy is illustrative, and the test suite ignores markdown entirely.
- `tests/fixtures.py` (the file that builds a gzipped snapshot from a dict) is fine as a
  helper, but rename it to `make_snapshot.py` so its name says what it does.

### 5. Facts with no single home

**What's wrong.** Several small facts are stated in two or more places, and nothing says which
one the code will read:

| Fact | Currently in |
|---|---|
| The free-text keys of scontrol text (`OS`, `Reason`, `Comment`, `Extra`; `Comment`) | AGENTS.md §4.4, plan §6.4, the evidence script, the upstream doc |
| Magic numbers (`4294967294`, `65534`, `32766`, …) | plan §5, `tables/README.md` §7, `core.squeue_job.md` |
| The fields that can never hold a newline (`never_newline`) | plan §6.3, as a hand-written list |
| The `kind` values per child table | `tables/README.md` §9, each table file, plan §7 |
| The JSON-path → limit-name map | `core.sacctmgr_qos_tres_limit.md`; about to be repeated in the assoc file |
| The config keys that get typed columns | plan §7.8 |

Each of these is a **setting**, and settings scattered through documents become settings
scattered through code: the problem the user named.

**What to do.** Decide, now, the one module that owns each fact, and have every document refer
to it by name instead of restating it:

| Fact | Owner |
|---|---|
| free-text keys per text source | `sources/scontrol_text.py`, one dict |
| magic numbers | `values/sentinels.py`, next to the profiles (finding 3) |
| never-newline fields | **not a list at all.** Derive it: a records field may hold a newline if and only if its column's parser is `text()` with a free-text profile. The reader asks the adapter's TableSpec |
| kind values | the three shape functions (finding 1); `tables/README.md` §9 becomes a generated listing |
| path → limit name | one dict in `sources/sacctmgr_limits.py`, shared by qos and assoc |
| typed config keys | `sources/scontrol_config.py`, one dict |

Then the markdown says "see `values/sentinels.py`" rather than copying the numbers. Until the
code exists, `tables/README.md` can hold each list once, marked "moves to `<module>`".

## Tier 2: fix during Stage 2 or the first milestones

### 6. The field-map mini-language is too clever

**What's wrong.** §4.2 proposes `one(…)`, `split(…)`, `zip(…)`, `explode(…)`, `derive(…)`,
`path(…)`, `raw_only(…)`, and parser calls written as `P.size_bytes(bare="MiB")`. That's a
small domain-specific language. `zip` shadows a Python builtin. `P` is a one-letter namespace.
`explode` is pandas vocabulary. A reader has to learn seven verbs before they can read a
field map, and the verbs hide ordinary Python behind cute names.

**What to do.** Keep the *idea*, one declaration per column, driving DDL, loader and catalog,
but make the declarations plain dataclasses with full names and no verbs:

```python
Column("submit_at", TIMESTAMPTZ, source="SubmitTime", parse=epoch, profile=TIME)
Column("reason", VARCHAR, source="Reason", parse=reason_code, profile=TEXT)
ChildTable(
    "squeue_job_tres", shape=TRES, sources={"alloc": "tres-alloc", "per_task": "tres-per-task"}
)
```

Three nouns (`Column`, `ChildTable`, `RawOnly`) and real function references instead of a
string-y call syntax. The N→1 case (sacct's 16 `TRESUsage*` fields into one usage table) is
unusual enough to be a short, named function in the sacct adapter, with a comment, rather
than a generic `zip` combinator nobody else uses.

### 7. Rebuilding `core` from `raw` must not fork the readers

**What's wrong.** §2.2 says adapters "accept input from two places: a body reader, or the
`raw` tables". Read literally, that's two input types per adapter, and two code paths to keep
correct. The plan's intent is right (D-002 needs a rebuild path), but the wording invites the
wrong implementation.

**What to do.** State it as one rule: adapters take exactly one input type (the reader's
output). Rebuild works by **one** small function per format that turns `raw` rows back into
that type: `raw.squeue` rows → `Record`s; `raw.text_kv` → `TextObject`s; `raw.json_item` →
a `JsonDoc`. Three functions, in `store/rebuild.py`, and nothing else changes.

### 8. AGENTS.md and the plan state the same rules in full

**What's wrong.** AGENTS.md is 5,600 words; the plan is 7,000. The header rule, the re-split
algorithm, the text parse rule, the `raw` layout, the views and the issue handling appear in
both, in different words. Two full statements of a rule drift, and the reader doesn't know
which is binding.

**What to do.** AGENTS.md should become the short document: scope, coupling rules, the working
rules, and pointers. Its §4 ("Reading the input") and §5 ("The store") should shrink to a
paragraph each plus "see `plans/implementation-plan.md` §6" and "see `plans/tables/README.md`".
The counts measured on the example bundle belong in `evidence/`, not in AGENTS.md §6.3. Aim
for AGENTS.md at a third of its current length.

### 9. Mechanics specified before they can be known

Some of §8 and §10 fixes details that only running code can settle: batches of "up to 100,000
rows"; `INSERT INTO <table> BY NAME SELECT * FROM batch` after `con.register`; `wait_s=30`;
`CHECKPOINT` and compaction as items 2 and 3 of a list. These read as precise but are guesses,
and precise-looking guesses get implemented as written.

**What to do.** Keep the *requirements* (bulk loading, no row-at-a-time inserts, one
transaction per file, a defined behaviour when the store is locked) and strike the numbers and
the SQL. Write "batch size: measured in M1" where a number was.

### 10. `TIMESTAMPTZ` costs an extension and buys nothing

Every time in the input is epoch seconds, i.e. already UTC. The plan chooses `TIMESTAMPTZ`,
which in DuckDB needs the ICU extension, then adds an M0 check that ICU loads offline, and
`SET TimeZone = 'UTC'` on every connection. Three moving parts to represent "UTC".

**What to do.** Consider plain `TIMESTAMP`, documented once as "always UTC", with the `_at`
suffix carrying the meaning. No extension, no session setting, nothing to check. If downstream
wants local time, that's a display concern, and theirs. This is a judgement call, so it's
Tier 2, but the simpler option should be the default unless someone has a concrete need.

### 11. The measurement script lives inside a markdown file

`evidence/field-profiles.md` embeds its own 810-line generator as a fenced block, to be copied
out and run. Code that can only be run by copy-paste out of a document is a chore to maintain
and impossible to lint or test.

**What to do.** Put the script in the repo as `tools/profile_bundle.py` (AGENTS.md's rule that
*package* code never refers to the example bundle still holds; a tool that takes a path on the
command line is not package code). The markdown keeps the output, the SHA-256 of the input, and
the one-line command that regenerates it. The script could also use a tidy-up: its value
classifier is a 60-line chain of regexes that would read better as a table of (name, pattern)
pairs.

### 12. Start `core` with a small source

Milestone 3a begins with squeue (119 columns), scontrol-job (167 paths) and sacct (123
fields). Those are the three hardest sources. The first adapter is where the `Column`
declarations, the shape functions, the writer and the catalog generation all meet for the
first time. Doing that on 119 columns means debugging the framework and the mapping at once.

**What to do.** Add an M3-zero: `scontrol_reservation` (20 keys, three child shapes, 21
objects in the example). It touches text parsing, hostlists, name lists with negation, TRES,
durations and epochs, all in a file you can read in full. Then squeue.

### 13. Vocabulary

A count of the words the brief warned about, across the documents:

| Word | Uses | Verdict |
|---|---|---|
| adapter | 51 | Replace. "Source module" or just "the squeue reader" says what it is. `sources/squeue.py` is already the name on disk |
| companion (column) | 28 | Replace with "paired column". Same meaning, no connotation |
| provenance | 21 | Keep. It's the ordinary word for "where this row came from" |
| quarantine | 12 | Replace. `raw.unsplittable_record` says exactly what it holds; "quarantine" implies something contagious |
| grain | 11 | Keep, but define it once ("what one row is") where it's first used |
| envelope | 4 | Replace with "the document without its item list" |
| idempotent | 2 | Replace with "safe to run twice" |
| canonical | 2 | Replace with "shared" (`shared column names`) |
| FieldSpec / TableSpec | 24 | Replace with `Column` / `Table` (finding 6) |
| vendoring, leverage, robust, orchestrate, source of truth | 0 | Not present. Keep it that way |
| regularize | 5 | Keep. The user's own word for the project's purpose |

None of this is urgent. All of it is cheap to do while files are open in Stage 2, and it's
the kind of thing that compounds: the first implementer copies the documents' words into
class names.

### 14. `job_ref` for a collapsed array moves

A pending array that hasn't split off any tasks appears in `scontrol-job` as one record with
`job_ref = "1002_[1-100]"`. Five minutes later, after task 1 starts, it's `"1002_[2-100]"`. So
across captures the same logical thing has a different `job_ref`, and a join from squeue's
`1002_7` to scontrol-job's record never matches. This is inherent in how Slurm reports arrays,
not a design error, but downstream will trip on it.

**What to do.** Say it plainly in `core.scontrol_job.md` and in the shared-column table: "to
find a pending task's array record, join on `array_job_id`, not `job_ref`". Consider whether
`job_ref` for the collapsed record should simply be `"1002"` with the range in
`array_task_range`; then the join on `array_job_id` and the equality `job_ref = job_id` both
hold, and nothing moves.

## Tier 3: pedantic

Listed so they're on record. None of them changes the code.

- **"All 13 sections, in order, write 'none' rather than omit."** For a 4-column node-list stub
  this is make-work. Allow the short form (finding 1).
- **Status lines with dates in six files** ("Status (2026-11-14): Stage 1 …"). They'll all be
  stale within a week. Keep one, in `plans/README.md`.
- **The "NULL means" phrase list** in `tables/README.md` §7 (`not set`, `unlimited`, `not
  applicable`, `unknown`, `no estimate`, `not in this file`, `placeholder`). Useful as a
  vocabulary, over-strict as a rule ("use verbatim"). Keep the list, drop the "verbatim".
- **Decision records that are never edited, only superseded.** Correct practice for a large
  team; ceremony for one person and an agent. Harmless.
- **The markdown-table-shape test** (§12.6 check 4: every table has consistent column counts).
  A markdown linter does this. Don't write a test for it.
- **Two spellings of the same thing** in the plan: `data_parser` vs `data-parser`, `TRES` vs
  `tres` in prose. A find-and-replace.
- **`tests/docs/`** as a test directory for checking documentation: fine during Stage 2,
  delete it when the code becomes the owner (finding 2).
- **Exit code table** (0–4). Reasonable, but "3 = schema version mismatch, 4 = locked" are
  details that can wait for the CLI to exist. Not wrong, just early.

## What is right and should stay

So the fixes above aren't read as "start over":

- **The evidence-first method.** Every claim about the input has a measured count behind it.
  The sacct key decision (D-006) came from the data and overturned an upstream statement. Keep
  working this way.
- **The three-layer store** (`meta` / `raw` / `core`), with `raw` lossless and `core` typed.
  It's the right separation and the reason a rebuild is possible at all.
- **One TRES table per parent** (D-008) over a generic polymorphic table; **scalar limits as
  columns** (D-009); **no magic numbers** (D-013). All correct and well argued.
- **The parser table** in plan §5 with its input → output cases. That *is* the test
  specification for the shared library, and it's the most reusable thing in the plan.
- **The issue codes**, as a concept: every oddity in the input lands in a table with a code,
  never in a log line. 28 codes is probably a few too many, but the mechanism is right.
- **The job-identity rules** (`tables/README.md` §5). This is the hardest part of the domain
  and the write-up is clear.
- **Not copying real data.** The scan found none in any document.

## Recommended order of work

1. Settle finding 1 with the user: stubs, or one file per parent.
2. Fix findings 2–5 in `tables/README.md`, `implementation-plan.md` and `docs/decisions.md`
   (D-011 gets a superseding entry for the profile approach). Half a day of editing.
3. Run Stage 2 with the corrected template and conventions. The Stage-2 workers get finding 13's
   word list as part of their brief.
4. Apply findings 6–12 to `implementation-plan.md` during the consistency pass.
5. Shorten AGENTS.md (finding 8) last, once the plan is stable enough to point at.
