# Reference data

One case per file: `<source>/<case>.json`, in the form of `plans/tables/README.md` §14.3:

```json
{"input": {"source": "...", "format": "...", "header": {...}, "lines" | "records" | "items": ...},
 "expect": {"core.<table>": [{"column": value, ...}], "issues": ["code", ...]}}
```

`tests/sources/test_reference_data.py` builds each input with `tests/make_snapshot.py`, writes it
into a store in memory, and compares the listed columns of every expected row. Columns a row
does not list are not checked. Times are ISO strings with `Z`. A list is a JSON array. NULL is
`null`. The optional `issues` list names the issue codes the file must raise, each once; a case
without it must raise no issue. D-018 is the decision.

Nothing here comes from a real bundle, so that no test depends on one capture (AGENTS.md §7).
The synthetic vocabulary, the one home of these names:

- cluster `demo`; nodes `n001`–`n004` (`n[001-004]`); partitions `cpu`, `gpu`;
- users `alice` (uid 1001) and `bob` (uid 1002); group `staff` (gid 100);
- accounts `acct_a`, `acct_b`; QOS `normal`, `high`; reservation `maint`;
- job ids 1000–1999; times near epoch 1800000000.
