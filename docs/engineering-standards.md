# Engineering standards

These standards apply to **every change** in this project: plans, documents, code, tests,
generated files and the store itself. They were adopted after the Stage-1 review
(`plans/PLANS_REVIEW_2026-11-14.md`, decision D-022), but they are not a checklist for that
review. Every later edit, by a person or an agent, is held to them. A change that breaks one
of them is not finished, however small it is, and a reviewer sends it back.

They are written for a reader who knows Python and SQL and has never seen this project. If a
rule needs the project's history to make sense, the rule is wrong, not the reader.

## 1. Say it once

Every fact has exactly one home. Everything else points to that home.

A *fact* is anything that could be wrong in two places at once: a list of words, a number, a
column name, a rule, a mapping, a file layout, a command line. Copying a fact is a defect, even
when both copies are right today, because they will not both be right tomorrow and nothing
will say which one the code believed.

- **Code reads a fact from its home.** Prose, docs and plans *refer* to the home by name. They
  never restate the content. "The sentinel words are in `values/sentinels.py`", not a second
  copy of the list.
- **A derived fact is derived, not listed.** If a set can be computed from declarations that
  already exist, compute it. The fields that may hold a newline follow from the column
  declarations; there is no hand-written list of them.
- **Generated documents are generated.** `docs/schema.md`, `docs/issues.md` and
  `docs/STORE_CONTENTS.md` come from the code (the last one also from hand-written parts, each
  placed once). Nobody edits them, and the checks fail when they are stale.
- **One declaration drives everything.** A `Table` declaration produces the DDL, the loader,
  `meta.column_catalog` and the schema document. There is no second list to keep in step.
- **Shared shapes are written once.** A child table that has the same shape as twenty others
  is produced by one function and documented by one shape file. Each use says only what
  differs: the parent, the source fields, the `kind` values.
- **Tests do not duplicate.** A test that compares two hand-maintained copies of the same
  list only reports that someone forgot to edit the other copy. Delete the copy instead.

### 1.1 Who owns what

This table is the home of "where does this fact live". When a new fact appears, add a row here
before writing it anywhere else. Until the code exists, the plan documents hold each fact once,
in the section this table names.

| Fact | Home in the code | Until the code exists |
|---|---|---|
| sentinel words, the value profiles, the wildcard | `slurmsnap_common/values/sentinels.py` | `plans/implementation-plan.md` §5.1 |
| NO_VAL-style placeholder numbers | the same file | the same section |
| the shared column names and types | `SHARED_COLUMNS` in `slurmsnap_ingest/columns.py` | `plans/tables/README.md` §4 |
| the NULL phrases, and the column suffixes with their types | `NULL_PHRASES` and `SUFFIX_TYPES` in `slurmsnap_ingest/columns.py` | `plans/tables/README.md` §7 and §3 |
| the handover document for downstream | `store/store_contents_doc.py` assembles it from the hand-written parts in `docs/store_contents/` and the code; the result is `docs/STORE_CONTENTS.md` | the same |
| the worked SQL queries of the handover document | `store/recipes.py` | the same |
| what the example store holds | `docs/store_contents/example_store.json`, written by `slurmsnap-ingest describe --json` | the same |
| the meanings of the `meta` and `raw` columns | the `COMMENT ON` statements in the migrations, read back from `duckdb_columns()` | `plans/tables/meta.md` and `raw.md` §5 |
| a table's columns, types, units, NULL meanings | its source module's `Table` declarations, then the generated `docs/schema.md` | its file in `plans/tables/` |
| which `core` columns are `NOT NULL` | `Table.__post_init__` in `columns.py` (D-029) | `plans/tables/README.md` §14 |
| the shared child-table shapes and their `kind` values | the shape functions in `columns.py`, and each call site | `plans/tables/shapes/`, and the parent file's §14 (`plans/tables/README.md` §9 during Stage 2) |
| the free-text keys of a text source | that source's module, one constant | `plans/implementation-plan.md` §6.4 |
| the fields that may hold a newline | derived from the `Column` declarations (`multiline=True`); never listed | the same rule, in §6.3 |
| JSON path → Slurm limit name | `sources/sacctmgr_limits.py`, one dictionary | `plans/tables/core.sacctmgr_qos.md` §14.1 |
| the config keys that get typed columns | `sources/scontrol_config.py`, one dictionary | `plans/implementation-plan.md` §7.8 |
| the issue codes, severities and actions | `slurmsnap_ingest/issues.py`, then `docs/issues.md` | `plans/implementation-plan.md` §11 |
| the schema version and the schema, table and view names | `slurmsnap_common/store.py` | `plans/tables/README.md` §15 |
| the snapshot file-name pattern | `slurmsnap_ingest/bundle.py` | `AGENTS.md` §4.1 |
| the header keys and their order | `slurmsnap_ingest/header.py` | `AGENTS.md` §4.2 |
| the measured facts about the example bundle | `plans/evidence/field-profiles.md`, generated by `tools/profile_bundle.py` | the same |
| the synthetic names used in examples and tests | `tests/reference_data/README.md` | `plans/tables/README.md` §13 |
| what was decided, and why | `docs/decisions.md` | the same |
| the project's vocabulary | §3.3 of this document | the same |

## 2. Organisation

- **One module owns one thing, and its docstring says what.** The first lines of every module
  say what it owns, what it deliberately does not do, and where the neighbouring concerns
  live. A reader who opens the wrong file learns where the right one is.
- **Files are named for what they hold.** `make_snapshot.py` builds snapshot files.
  `sentinels.py` holds the sentinel words. There are no `utils`, `helpers`, `common` or `misc`
  modules; a function that has no obvious home has not been understood yet.
- **Dependencies run one way:** bundle → header → body reader → source module → writer. A body
  reader never knows a source. A source module never imports DuckDB. The shared library never
  imports the ingest package. A change that needs an exception to this is a design change and
  gets a decision entry first.
- **Settings live in declarations, not in prose and not in control flow.** A sentinel word, a
  unit, a placeholder number, a free-text key, a limit name: each is a named constant or a
  field of a declaration, in the module that §1.1 names. Code never carries a literal that
  means something ("`32766`") without a name that says what it means.
- **Keep the tree small.** A new file or directory is added when a reader would look for it,
  not because a concept could in principle be separate.

## 3. Names

Names are read far more often than they are written. Spend the characters.

### 3.1 Rules

- **Full words.** `record_number`, not `rec_no`; `captured_at`, not `cap_ts`. The exceptions
  are the domain's own abbreviations, which every Slurm user knows: `TRES`, `GRES`, `QOS`,
  `CPU`, `uid`, `gid`, `id`, `JSON`, `DDL`, `SQL`, `CLI`, `SHA-256`; and the store's own
  short column names fixed in `plans/tables/README.md` (`ord`, `kind`), because they appear in
  every child table and downstream types them often.
- **Functions are verbs** (`read_records`, `expand_hostlist`); **data are nouns**
  (`records`, `node_names`); **booleans read as questions** (`is_batch`, `has_step`,
  `may_hold_newline`). Collections are plural.
- **No one-letter names** except a loop index over a short, obvious range. **No one-letter
  namespaces** (`P.size_bytes`). **No shadowing of builtins** (`zip`, `type`, `id`, `format`
  as variable names).
- **The same thing has the same name everywhere:** in Python, in SQL, in the catalog, in the
  docs. The store's shared column names (`job_id`, `node_name`, `captured_at`) are also the
  Python names for those values. If the code calls it `jid` and the table `job_id`, one of them
  is wrong, and it is the code.
- **No invented vocabulary.** A reader should not need a glossary. When an ordinary word
  exists, use it. §3.3 lists the words this project uses and the words it does not.
- **Names in the schema are permanent.** Renaming a column is a major schema change
  (`AGENTS.md` §3.2). Choose names as if they can never be changed, because in practice they
  can't.

### 3.2 The code's main nouns

| Noun | What it is |
|---|---|
| **bundle** | a directory or tarball of snapshot files |
| **snapshot file** | one `<source>-<stamp>.txt.gz` |
| **header** | the leading `# key: value` block of a snapshot file |
| **body** | everything after the header |
| **body reader** | the code for one body format: records, text or JSON |
| **record**, **object**, **item** | one unit of a records, text or JSON body |
| **source** | what produced the file: `squeue`, `scontrol-node`, … |
| **source module** | `sources/<source>.py`: that source's `Table` declarations and logic |
| **parser** | a pure function in `slurmsnap_common.values` that turns one printed form into a typed value |
| **value profile** | a named set of words that mean NULL or unlimited for a class of columns |
| **Column**, **Table**, **RawOnly** | the declarations a source module is made of; the shape functions build child `Table`s |
| **shape** | a child-table layout shared by many parents: TRES, node list, name list, partition list, dependency |
| **paired column** | a `_unlimited` or `_printed` column that belongs to another column |
| **issue** | one recorded oddity in the input: a code, a position, what was done |
| **writer** | the one module that puts rows into DuckDB |
| **store** | the DuckDB file with its `meta`, `raw` and `core` schemas |

### 3.3 Words

| Use | Not | Why |
|---|---|---|
| source module, or just "the squeue module" | adapter | says what it is; matches the file name |
| test data, reference data, a synthetic snapshot | fixture, golden file, oracle | ordinary words; "fixture" means nothing to most developers |
| copy in, build, depend on | vendor, vendoring | jargon with three meanings |
| paired column | companion column | same meaning, no connotation |
| `raw.unsplittable_record` | quarantine | says exactly what the table holds |
| the document without its items | envelope | plain description |
| safe to run twice | idempotent | plain description |
| shared (column names) | canonical | plain description |
| `Column`, `Table`, `RawOnly` | `FieldSpec`, `TableSpec`, "spec" | they are declarations, and the nouns say so |
| one home | single source of truth | §1 |
| use | leverage | |
| correct; handles X | robust | say what it handles |
| run, drive, call | orchestrate | |
| the plan, the design | architecture (as a buzzword) | fine as a section heading, not as praise |

Words that are fine, with their one definition: **provenance** (which file a row came from),
**grain** (what one row is), **regularize** (the project's own word for turning printed forms
into typed values), **sentinel** (a printed word that stands for "no value"),
**placeholder** (a NO_VAL-style number that stands for "no value").

## 4. Code

- **Plain Python.** Dataclasses, functions, dictionaries and tuples. No metaclasses, no
  decorator-based registration, no `__getattr__` tricks, no code generated at import time, no
  domain-specific mini-language. A declaration is a dataclass instance; a parser is a function;
  a registry is a dictionary that a reader can print.
- **Explicit over clever.** If a construct needs a comment to explain *what it does*, replace
  the construct. Comments are for *why*.
- **Small functions, flat control flow.** A function fits on one screen and does one thing its
  name says. Early returns over nested conditions.
- **Typed throughout.** Every public signature has type hints, and `pyright` passes with no
  suppressions. A suppression needs a comment with the reason, and is reviewed as a defect
  until removed.
- **Formatted and linted:** `ruff format` and `ruff check` with the workspace settings, line
  length 100. Nobody argues about layout.
- **Nothing is silent.** Anything odd in the input becomes an issue with a code
  (`issues.py`). Anything wrong in the program raises. There is no `except: pass`, and no log
  line that stands in for a recorded issue.
- **No magic numbers, in code or in the store.** A number with a meaning has a name, in the
  module §1.1 points to. NULL in the store means "no value"; a large integer never does.
- **Untrusted input stays data.** Nothing from a bundle is executed, evaluated, used as a path
  or passed to a shell. Tarballs are streamed, never extracted.
- **Dependencies are a decision.** The runtime depends on `duckdb` and `pyarrow`; the shared
  value parsers depend on the standard library only. Adding anything else needs an entry in
  `docs/decisions.md` that says what it buys.

## 5. Comments and docstrings

- **A module docstring** says what the module owns, what it does not do, and where the
  neighbouring concern lives. Three to ten lines.
- **Every function and method has a docstring in one form,** public or private, in the
  packages and in `tools/`. No judgement is involved, so a reader never has to guess whether a
  section was left out on purpose:
  1. a one-line summary saying what the function does or returns;
  2. a paragraph of explanation only when the summary needs one;
  3. `Args:` with every parameter, whenever there are any;
  4. `Returns:` whenever the function returns a value;
  5. `Raises:` with every exception the function raises on purpose;
  6. an `Examples:` section when the function parses a printed form. One example per line,
     as a call and its result: ``duration_s("5:00", DURATION)`` → 300. Never a list of examples
     joined by semicolons in one sentence.
  The linter requires that a docstring exists and is well formed; `tools/check_docstrings.py`
  requires the sections, by reading each function's signature and body, and runs with the
  tests, so a lazy docstring fails `uv run pytest`. Item 6 is checked in review. Tests are
  exempt: a test's name says the behaviour, and its helpers are read next to the tests that
  use them.
- **A comment explains why,** and cites its evidence: the decision (`D-006`), the measured
  fact (`plans/evidence/field-profiles.md`, "sacct `JobID`"), or the upstream quirk
  (`AGENTS.md` §9). A comment that restates the code is noise and is removed.
- **Slurm's quirks are documented where they are handled.** The note "`exit_code` looks like
  `M:SS` when the signal has two digits; never parse it as a duration" lives once, in the
  `exit_code` parser's docstring, not on every column that uses it.
- **No commented-out code.** No `TODO` without a matching item in a TO VERIFY section or
  `docs/decisions.md`. Dates are absolute (`2026-11-13`), never "last week".
- **Write in plain English** (§5.1). The reader is intelligent, but is not inside your head.

### 5.1 Plain English

Write every docstring, comment and document for an intelligent reader who does not know this
project. The rules are those of Simplified Technical English:

- Short sentences. One idea per sentence. About twenty words at most.
- Active voice. Say who does what: "The parser turns the word into NULL", not "the word is
  turned into NULL by the parser".
- The simplest word that is correct. Do not vary words for style; use the same word for the
  same thing every time.
- No invented terms, and no term that only an insider knows, unless the text explains it first.
- Say why before how. A reader who knows why can check the how.
- Do not pack three facts into one sentence with colons, semicolons and parentheses. Give each
  fact its own sentence.

An example from `slurmsnap_common/values/sentinels.py`. The first version was correct and hard
to read:

> The value profiles and the placeholder numbers: the one home of every word that means "no
> value". A profile names the words that mean NULL, and the words that mean "unlimited", for a
> class of columns (D-015). Every column declares its profile; a column whose words differ says
> so in its own declaration with `with_nulls` or `with_unlimited`, which is rare and informative.
> There is no global sentinel list: a QOS on the example cluster is named `unlimited`, and under
> the `NAME` profile no word is ever a sentinel.

The second version says the same things, one at a time, and says why:

> Slurm prints a word when a field has no value. The word is not the same in every field. One
> field prints `(null)`. Another prints `N/A`. A third prints nothing at all.
>
> A profile is a named set of these words. Each column says which profile it uses. The parser
> then knows which words to turn into NULL, and which words to turn into "unlimited".
>
> One list for all columns would be wrong. On the example cluster, a QOS has the name
> `unlimited`. If every column treated that word as "no value", the QOS would lose its name. So
> name columns use the `NAME` profile. In that profile, only the empty string means "no value".

The test for a text: read it aloud to a colleague who has not seen the code. If you have to
explain a sentence, rewrite the sentence.

## 6. Documentation

- **Every document has one job and one owner.** `AGENTS.md`: the rules and the coupling.
  `README.md`: the overview. `plans/`: the design, until the code exists. `docs/decisions.md`:
  what was decided and why. `docs/schema.md`, `docs/issues.md` and `docs/STORE_CONTENTS.md`:
  generated from the code; the parts of the last one are in `docs/store_contents/`.
  This file: how work is done.
- **Hand-written documents point; generated documents list.** A hand-written document never
  contains a list that the code or a generated document also contains.
- **The hand-off is explicit (D-017).** A table's column list is owned by its markdown file
  until its source module exists, and by the module from then on. At that point the column
  table in the markdown is replaced by a pointer to `docs/schema.md`. The rest of the markdown
  (purpose, grain, keys, quirks, open questions) stays, because it explains *why*, which code
  cannot.
- **Docs change in the same change as the code.** A new table, column, unit, issue code or
  CLI option is not finished until the generated docs are regenerated and the hand-written
  ones that point at it are correct.
- **One status line,** in `plans/README.md`. No other document carries a dated "status" line
  that will go stale.
- **Tests are synthetic, documents may be real.** Test data uses the synthetic vocabulary,
  fixed in one place (§1.1), so that no test depends on one capture. A document may show a
  real value from an approved bundle when it helps the reader (`AGENTS.md` §7). Do not strip
  an id that the reader needs.
- **Cross-reference by section, never by copy.** "`AGENTS.md` §4.3" is right. A paraphrase of
  §4.3 is wrong, even a good one.

## 7. Tests

- **Tests check behaviour against the contract,** not one list against another. A test that
  fails should point at a wrong value in the input or the output, never at a document.
- **Reference data lives in `tests/reference_data/<source>/<case>.json`** (D-018), one case per
  file, in the `{"input": …, "expect": …}` form. It is never embedded in markdown. A table file
  shows one case inline for the reader and links to the directory.
- **`tests/make_snapshot.py`** builds a valid snapshot file or bundle from a dictionary. It is
  the one way tests make input.
- **Property tests where a printer exists:** hostlists, durations, sizes. Generate, print,
  parse, compare.
- **Integration tests assert invariants, not values:** counts, key uniqueness, the `raw` round
  trip, no unexpected issues. They read the example bundle from an environment variable and
  are skipped without it.
- **A test's name says the behaviour:** `test_blank_line_inside_value_keeps_record_whole`, not
  `test_case_7`.
- **No test needs Slurm, Docker or a network.**

## 8. Decisions and schema changes

- **A change to a convention, a contract, a dependency or a unit gets an entry in
  `docs/decisions.md`** before it is made: what, why, what it changes. Entries are never edited
  once confirmed; a new entry supersedes the old one and says so.
- **Schema changes follow `AGENTS.md` §3.2:** adding is minor; renaming, removing, retyping or
  changing a meaning is major, needs a decision entry, and needs the rebuild path.
- **Plans are updated, not patched around.** When a review or a milestone changes the design,
  the plan documents are rewritten to say the new design plainly. A plan that says one thing
  and a note at the bottom that says "except actually…" is two homes for one fact (§1).

## 9. Before a change is finished

Go through this list. It is short on purpose; every line is a thing that has gone wrong before.

1. Does every fact I touched have exactly one home, and do the other places point to it?
2. Did I copy anything: a list, a number, a column table, a rule? If so, which copy is the
   home, and did I delete the other?
3. Are the names full words, the project's own, and the same in code, SQL and docs?
4. Is there a literal with a meaning and no name?
5. Does every new module and public function have a docstring that says what it owns or does?
6. Do the comments say *why*, with a citation, and nothing else?
7. Are the generated docs regenerated, and the hand-written ones still correct?
8. Did a convention, unit, contract or dependency change? Then is there a decision entry?
9. Is there a test for the behaviour, in `tests/`, with data in `tests/reference_data/`?
10. Is there any real data, anywhere?
11. Does `uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest` pass?
12. Would a seasoned engineer who has never seen this project understand the change from the
    diff and the docs alone?

## 10. Changing these standards

By a decision entry in `docs/decisions.md`, then an edit here. The standards are the home of
the standards; nothing else restates them.
