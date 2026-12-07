# Shape: name list

One row per name in a comma-separated list of one parent row: features, access lists, QOS
lists, preempt lists. `ALL` is never a row: it becomes an `is_<kind>_all` `BOOLEAN` on the
parent. A leading `-` (reservation access lists) sets `negated`.

## Columns

After the leading columns (`README.md` here):

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `kind` | `VARCHAR` | no | which source field the list came from; present only when the parent has several lists of this shape. The parent's §14 lists the values |
| `ord` | `BIGINT` | no | 0-based position in the printed list |
| *value column* | `VARCHAR` | no | the name. **Named for what it holds:** `qos` where every row is a QOS (`sacctmgr_assoc_qos`, `sacctmgr_qos_preempt`), `feature` for features, and `name` where one table mixes kinds (`scontrol_partition_access`, `scontrol_reservation_access`). A shared column name is used whenever one applies (`../README.md` §4) |
| `negated` | `BOOLEAN` | no | true for a `-name` entry. Always false where the source has no negation; the parent's §14 says which |

**Key within a file:** the parent's key + (`kind`, `ord`). Also unique: the parent's key +
(`kind`, value).

## Rules

- The parser is `name_list(all_word, negation)` (`../README.md` §11). It returns the names with
  their `negated` flag and whether the list was `ALL`.
- `ALL` gives no rows and sets the parent's `is_<kind>_all`. A list that is not `ALL` sets it
  false. An unset list (sentinel or empty) leaves it NULL and gives no rows. A source whose lists
  have no `ALL` word (reservations, the JSON QOS lists) has no `is_<kind>_all` columns; its §14
  row says so.
- Names are stored as printed, after the `-` is removed. No case folding.

## Example

A partition whose `AllowAccounts` is `acct_a,acct_b` and whose `AllowGroups` is `ALL`:

| `kind` | `ord` | `name` | `negated` |
|---|---|---|---|
| `allow_account` | 0 | `acct_a` | false |
| `allow_account` | 1 | `acct_b` | false |

and on the parent: `is_allow_groups_all = true`, `is_allow_accounts_all = false`. A reservation
whose `Users` is `alice,-bob` gives rows `alice` (false) and `bob` (true) under `kind = 'user'`;
reservation lists have no `ALL` word (`core.scontrol_reservation.md` §14).

## Invariants

- The key is unique per file.
- For each (parent, `kind`): rows exist exactly when the parent's `is_<kind>_all` is false and
  the printed list is not empty.
- A `qos` value exists in the same bundle's `core.sacctmgr_qos` *(example: to be measured
  in Stage 2 for the assoc and preempt tables)*.

## In code

```python
scontrol_reservation_access = name_list_table(
    parent=scontrol_reservation,
    value_column="name",
    lists={"user": "Users", "account": "Accounts", "group": "Groups"},
    negation="-",
)
sacctmgr_assoc_qos = name_list_table(
    parent=sacctmgr_assoc, value_column="qos", lists={None: "qos[]"}
)
```

## In the parent file

A name-list child is one row of its parent's §14: the value column's name; the `kind` → source
field map; whether negation applies; the count on the example bundle. Nothing else.
