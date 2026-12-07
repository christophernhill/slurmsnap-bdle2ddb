# Issue codes

Generated from `slurmsnap_ingest/issues.py` by
`python -m slurmsnap_ingest.store.ddl --issues-doc docs/issues.md`. Do not edit by hand.

Everything odd that the tool meets becomes one row of `meta.parse_issue`, with one of
these codes, the file and position concerned, what was seen, and what the tool did
(AGENTS.md §3.1). An `error` makes the file `partial`; a `warning` or `info` does not.
The views skip a file whose command exited non-zero (`nonzero_exit`) and a file whose
transaction failed (`ingest_failed`).

| Code | Severity | Raised by | When | Action |
|---|---|---|---|---|
| `ignored_file` | info | bundle | a file name doesn't match the pattern | skipped |
| `tmp_file` | info | bundle | a *.tmp file (a write in progress) | skipped |
| `duplicate_file` | info | writer | the file's SHA-256 is already in the store | linked to the bundle only |
| `ingest_failed` | error | writer | an exception while writing the file | rolled back; the file is failed and is retried next time |
| `stamp_mismatch` | warning | header | the file-name stamp differs from # captured: | # captured: is used |
| `malformed_header` | error | header | a line that doesn't start with # comes before any # exit: line | header cut there |
| `unknown_header_key` | info | header | a header key not in the contract | kept in meta.header_line |
| `missing_cluster` | warning | writer | no cluster from any fallback | cluster NULL |
| `nonzero_exit` | warning | header | # exit: is not 0 | ingested; the views skip the file |
| `header_warning` | warning | header | a # warning: line | ingested |
| `unsupported_format` | error | reader | an unknown # format:, or a JSON body without exactly one collection | meta only |
| `unknown_source` | info | writer | no source module for the source | meta and raw only |
| `record_resplit` | warning | records | the terminators disagree with the separator count | record re-split |
| `malformed_record` | error | records | a stretch can't be split into whole records | kept whole in raw.unsplittable_record |
| `suspect_record` | warning | records | a newline in a field that may not hold one | values kept |
| `stray_line` | warning | text | a token or line that continues the previous value | appended to that value |
| `duplicate_key` | warning | text | a key repeats in one object | last value in core; both in raw |
| `json_errors` | warning | json | errors or warnings is not empty | kept in raw.json_doc |
| `data_parser_unknown` | info | source module | a data_parser version the module wasn't checked on | newest mapping used |
| `empty_collection` | warning | source module | no items where the source expects some: an idle cluster, or an upstream failure | no core rows |
| `unmapped_field` | info | source module | a field, key or JSON path no table maps and no raw-only line lists | kept in raw |
| `missing_field` | warning | source module | a mapped field, key or path is missing from the file or item | column NULL (not in this file) |
| `blanked_field` | warning | source module | sprio # blanked: lists the specifier | column NULL |
| `unparsed_value` | warning | source module | a value doesn't match its column's parser | column NULL; raw keeps it |
| `unknown_tres_type` | info | source module | a TRES type not covered by the unit rule | unit = 'unknown' |
| `duplicate_mismatch` | warning | source module | a duplicate field differs from its partner | the mapped field wins |
| `derivation_mismatch` | warning | source module | a derivable field disagrees with its derivation | kept in raw |
| `provenance_mismatch` | warning | source module | a source's Cluster field differs from the file's cluster | the provenance cluster wins |
| `key_conflict` | error | source module | a table key repeats within one file | later row kept in raw only |
| `missing_key` | error | source module | a key column of a core row is NULL: its field is missing or did not parse | row kept in raw only |
| `tree_gap` | warning | source module | sshare: a row's depth grows by more than one, or an account row has no parent row | parent_account NULL |
| `paired_list_mismatch` | warning | source module | sacct TRESUsage*: a Node/Task item has no value item for its TRES, or the reverse | the unmatched item is skipped |
