# conv-to-duckdb-and-meta/

Python tools that convert Slurm **snapshot bundles** into a **DuckDB store**: typed, regularized
tables plus the metadata that describes them. Downstream analysis and exploration tools (not
written yet) query the store. They never touch the snapshot text.

> **Status:** see [plans/README.md](plans/README.md), the one place that carries one. This README
> and [AGENTS.md](AGENTS.md) set out the intent and the rules. The detailed design is in [plans/](plans/README.md), the decisions are in
> [docs/decisions.md](docs/decisions.md), and the way work is done is in
> [docs/engineering-standards.md](docs/engineering-standards.md). Read AGENTS.md and the
> standards before changing anything.

## Where this sits

```
 snapshot producers              this project                          downstream (later)
 ../scripts/*-snapshot.sh   ─►   bundle  ─►  ingest  ─►  store.duckdb  ─►  analysis, exploration,
 (bash, on a login node)         (dir or .tgz)           meta/raw/core       TUIs, reports, …
```

- **Upstream:** `../scripts/` writes the bundles; `../example-output-bundles/` holds a sample.
  Together they define this project's input, and nothing more. This project is **one consumer**
  of them; there may be others. It depends on the file contract, never on the scripts.
- **This project:** reads bundles, checks them against the file contract, and writes the store.
  It knows how Slurm *prints* values. It does not interpret what they *mean*.
- **Downstream:** reads the store. It should never need to split a field, match a pattern, or
  know one of Slurm's print formats.

## Input

A bundle is a directory, or a tarball of one, holding gzipped snapshot files named
`<source>-<UTC stamp>.txt.gz`, e.g. `scontrol-node-20261114T021834Z.txt.gz`. Each file
describes itself:
- first, a block of `# key: value` lines saying when, where and what ran, and the body format.
  The block ends with the `# exit:` line, which gives the exit status. Body lines can also start
  with `#`, so the block is never found by filtering on `#`;
- then a body in one of three formats:

| Format | Sources today | Body |
|---|---|---|
| `records` | squeue, sprio, sshare, sacct | a header row of field names, then records. Fields are split by TAB+0x1f; each record ends with 0x1e+newline; values may contain newlines |
| `text` | scontrol node, partition, reservation, config | scontrol's multi-line `Key=Value` output, unchanged |
| `json` | scontrol job, sacctmgr assoc, sacctmgr qos | one compact JSON document |

The authoritative contract lives upstream, in `../scripts/AGENTS.md` §4 and in
`../scripts/snapshot-plans/README.md` ("File layout", "Text parse rule"). AGENTS.md §4 here
lists what a reader has to get right.

## Output: the DuckDB store

One DuckDB file holds one snapshot bundle (D-028); to compare two snapshots, open two stores.
It has three schemas:

| Schema | Holds | For |
|---|---|---|
| `meta` | bundles, files, every header line, ingest runs, parse issues, the column catalog, the schema version | provenance and self-description |
| `raw` | every value as Slurm printed it, as text | audits, re-derivation, and anything `core` doesn't cover yet |
| `core` | typed, regularized tables, one per source and entity, with child tables for lists (TRES, nodes, features, limits) | downstream tools |

[`docs/STORE_CONTENTS.md`](docs/STORE_CONTENTS.md) is the document for the people and tools that
read the store: what a row is, how the sources join, what the numbers and NULLs mean, the views,
and worked queries. It travels with every store ("Handing the store to downstream", below).

In `core`:
- times are `TIMESTAMP` columns holding UTC, durations are seconds, and memory is bytes;
- sentinels such as `(null)`, `N/A` and `UNLIMITED` become NULL, with an explicit flag column
  where "unlimited" matters;
- the same thing has the same column name in every table (`user_name`, `account`, `partition`,
  `job_id`, …);
- `meta.column_catalog` gives, for every `core` column, its source field, its unit and what
  NULL means in it.

## Layout

```
pyproject.toml                 uv workspace root; the ruff, pyright and pytest settings
packages/
  slurmsnap-common/            shared with downstream: value parsers, and the store contract
                               (names, version, read-only open)
  slurmsnap-ingest/            this project's tool: bundle reader, body readers, source
                               modules, store (migrations, views, writer, rebuild), CLI
tests/                         tests, make_snapshot.py, reference_data/
tools/                         profile_bundle.py: measures a bundle and writes the evidence file;
                               check_docstrings.py: the docstring check
docs/                          engineering-standards.md (how work is done here; binding);
                               decisions.md; schema.md and issues.md (generated from the code)
plans/                         the design: implementation-plan.md, evidence/, and tables/ with
                               one file per parent table, its children inside
```

The package names were settled in `docs/decisions.md` (D-001).

## Set up

You need Python 3.11 or newer and [uv](https://docs.astral.sh/uv/). Nothing else: the tool runs
on a laptop and never calls Slurm, Docker or the network. This directory is not a Python package
itself; it is a uv workspace with two packages under `packages/`, `slurmsnap-common` (the value
parsers and the store contract) and `slurmsnap-ingest` (the tool). Pick the way that fits what
you want to do.

**To work on the code**, in this checkout:

```bash
uv sync --all-groups          # creates .venv with both packages and the development tools
uv run slurmsnap-ingest --help
```

`uv run` uses `.venv` without activating it. `source .venv/bin/activate` works too.

**To use the tool on a machine that reads bundles**, without a checkout to work in:

```bash
uv tool install --with ./packages/slurmsnap-common ./packages/slurmsnap-ingest
slurmsnap-ingest --help       # on your PATH, in its own environment
```

**To use the packages from a project of your own**, such as a downstream tool that opens the
store, install them into that project's environment:

```bash
uv pip install ./packages/slurmsnap-common ./packages/slurmsnap-ingest
uv pip install ./packages/slurmsnap-common    # the parsers and open_store() alone
```

Only `slurmsnap-common` is meant to be imported by other code (AGENTS.md §3.3). Both packages
depend on `duckdb`, and the tool also on `pyarrow`; uv installs them.

**A first run**, with the example bundle next to this directory:

```bash
uv run slurmsnap-ingest check ../example-output-bundles/sq-20261113-test002.tgz
uv run slurmsnap-ingest ingest --store example.duckdb ../example-output-bundles/sq-20261113-test002.tgz
uv run slurmsnap-ingest describe --store example.duckdb
```

`check` prints one line per file and writes nothing; it parses everything, so it takes about as
long as an ingest. `ingest` writes the store, about 180 MB for the example, in about 20 s. Then open the store with any DuckDB client, for example
`duckdb -readonly example.duckdb`, or from Python with `slurmsnap_common.store.open_store()`,
which opens it read-only and checks the schema version. `docs/schema.md` describes every table.

## Usage

```bash
uv run slurmsnap-ingest check BUNDLE...                    # check only; write nothing
uv run slurmsnap-ingest ingest --store store.duckdb BUNDLE # one bundle per store
uv run slurmsnap-ingest describe --store store.duckdb      # version, bundle, files, issues, rows
uv run slurmsnap-ingest rebuild --store store.duckdb       # write core again from raw and meta
```

`BUNDLE` is a directory, a `.tgz`/`.tar.gz`, or a single `*.txt.gz` file. Running `ingest` again
on the same bundle and store writes nothing; a store that holds another bundle is refused.
`rebuild` drops `core` and writes it again at this code's schema version, from the `raw` and
`meta` rows the store already holds; it is the way forward when a store's major version is
behind the code's. Every `core` table has a `core.latest_<table>` view with the rows of each
cluster's newest usable file, and `core.sacct_job_dedup` and `core.sacct_step_dedup` keep one row
per job or step across overlapping sacct windows (`docs/schema.md`, "Views").

## Handing the store to downstream

Downstream tools are built in another project, which gets a store and one document. Build both
from this directory:

```bash
uv run slurmsnap-ingest ingest --store example.duckdb ../example-output-bundles/sq-20261113-test002.tgz
uv run slurmsnap-ingest describe --store example.duckdb --json > docs/store_contents/example_store.json
uv run python -m slurmsnap_ingest.store.ddl --schema-doc docs/schema.md --issues-doc docs/issues.md --store-contents docs/STORE_CONTENTS.md
uv build packages/slurmsnap-common          # optional: the wheel that provides open_store()
```

The handover set is `example.duckdb`, `docs/STORE_CONTENTS.md` and, optionally, the
`slurmsnap-common` wheel. The document is assembled from the hand-written parts in
`docs/store_contents/` and from the code, so it never drifts from the store; the committed
`example_store.json` is what `describe --json` reported, and the integration tests check that a
fresh ingest still says the same. One value is changed by hand: the committed file gives the
cluster as `demo`, not by its real name, so after `describe --json` set `"clusters"` to
`["demo"]` again before the document is assembled. The document then says `demo` where the
store itself holds the real cluster name. A store built from a real bundle holds real user names, uids,
paths, job names and command lines: it is for use inside the project, and it stays out of version
control. Name stores `*.duckdb` so that the ignore rule applies.

## Development

- Set up the checkout as "Set up" says. The development tools (`pytest`, `hypothesis`, `ruff`,
  `pyright`) come with `--all-groups`.
- Run the checks: `uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest`.
  The tool settings live in the root `pyproject.toml`, once.
- Tests build their input with `tests/make_snapshot.py`, never from a real bundle.
- The integration tests read the example bundle from `$SLURMSNAP_EXAMPLE_BUNDLE` (default
  `../example-output-bundles/sq-20261113-test002.tgz`). They are skipped when it is absent.
  Nothing needs Slurm, Docker or a network.
- `tools/profile_bundle.py` measures a bundle and writes `plans/evidence/field-profiles.md`;
  `tools/check_docstrings.py` checks that every function's docstring has the sections its
  signature calls for (it also runs as a test). Both are standard-library scripts run with
  `python3 -I`.
- `docs/schema.md`, `docs/issues.md` and `docs/STORE_CONTENTS.md` are generated:
  `uv run python -m slurmsnap_ingest.store.ddl --schema-doc docs/schema.md --issues-doc docs/issues.md --store-contents docs/STORE_CONTENTS.md`.
  A test fails when any of them is stale.

Real bundles contain user names, paths and command lines from a production cluster. Keep them,
and any store built from them, out of version control (AGENTS.md §7).
