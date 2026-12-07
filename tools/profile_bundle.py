"""Measures the value shapes of one snapshot bundle. Prints plans/evidence/field-profiles.md.

Usage, from the project root:
    python3 -I tools/profile_bundle.py BUNDLE.tgz > plans/evidence/field-profiles.md

This is a development tool, not package code. It takes the bundle path on the command line. It
never refers to ../example-output-bundles (AGENTS.md §3.1). Its output is the one home of the
measured facts about a bundle (docs/engineering-standards.md §1.1).

The tool reads the tarball as a stream and never extracts it. It prints value classes and
counts only. It prints distinct values only for the allowlisted enum-like fields below, and it
masks every run of digits to N. It prints no names, ids, paths, hosts or free text.
"""

import collections
import gzip
import hashlib
import json
import re
import sys
import tarfile
from collections.abc import Callable

BUNDLE = sys.argv[1]

# ---------------------------------------------------------------- value classes
SENTINELS = {
    "(null)",
    "N/A",
    "n/a",
    "NA",
    "None",
    "NONE",
    "none",
    "Unknown",
    "UNKNOWN",
    "NotSet",
    "UNLIMITED",
    "Unlimited",
    "unlimited",
    "INFINITE",
    "Infinite",
    "infinite",
    "*",
    "*:*:*",
    "(none)",
}
BOOL_WORDS = {"YES", "NO", "Yes", "No", "yes", "no", "true", "false", "True", "False"}
TRES_KEY = (
    r"(?:cpu|mem|energy|node|billing|vmem|pages"
    r"|fs/[^=,\s]+|gres/[^=,\s]+|license/[^=,\s]+|bb/[^=,\s]+|ic/[^=,\s]+)"
)
RX_TRES = re.compile(rf"{TRES_KEY}=[^=,\s]*(?:,{TRES_KEY}=[^=,\s]*)*")
RX_KV = re.compile(r"[^=,\s]+=[^=,\s]*(?:,[^=,\s]+=[^=,\s]*)*")
HOST = r"[A-Za-z0-9_.-]*(?:\[[0-9,\-]+\])?[A-Za-z0-9_.-]*"
RX_HOSTLIST = re.compile(rf"{HOST}(?:,{HOST})*")
RX_DUR = re.compile(r"(\d+-)?(\d+):(\d\d)(:\d\d)?(\.\d+)?")
EPOCH_LO, EPOCH_HI = 946684800, 7258118400  # 2000-01-01 .. 2200-01-01


def _integer_class(m: re.Match[str]) -> str:
    """Name the class of an integer match.

    Args:
        m: a whole-string match of the integer pattern, an optional minus sign and digits.

    Returns:
        ``int<0``, ``int:epoch-range`` (between 2000-01-01 and 2200-01-01 as epoch seconds) or
        ``int``.
    """
    n = int(m.group())
    if n < 0:
        return "int<0"
    return "int:epoch-range" if EPOCH_LO <= n <= EPOCH_HI else "int"


def _duration_class(m: re.Match[str]) -> str:
    """Name the class of a duration match.

    Args:
        m: a whole-string match of ``RX_DUR``.

    Returns:
        ``dur:`` plus the form: ``M:SS`` or ``H:MM:SS``, with ``D-`` and ``.fff`` where present.
    """
    form = ("D-" if m.group(1) else "") + ("H:MM:SS" if m.group(4) else "M:SS")
    return "dur:" + form + (".fff" if m.group(5) else "")


# The value classes, tried in order; the first whole-string match wins. A row's second element is
# the class name, or a function of the match when the name depends on what matched. The table in
# the generated "## Value classes" section describes the same rows in words.
VALUE_CLASSES: list[tuple[re.Pattern[str], str | Callable[[re.Match[str]], str]]] = [
    (re.compile(r"-?\d+"), _integer_class),
    (re.compile(r"-?\d+\.\d+"), lambda m: "dec<0" if m.group().startswith("-") else "dec"),
    (re.compile(r"-?\d+(\.\d+)?[eE][-+]?\d+"), "dec:exp"),
    (
        re.compile(r"\d+(\.\d+)?([KMGTPE])"),
        lambda m: "size:" + m.group(2) + (".frac" if m.group(1) else ""),
    ),
    (RX_DUR, _duration_class),
    (re.compile(r"\d+:\d+"), "n:n"),
    (re.compile(r"-?\d+(?:\.\d+)? ([A-Za-z%]+)"), lambda m: "num+unit:" + m.group(1)),
    (RX_TRES, "tres-list"),
    (re.compile(rf"(?s:(?=.*\[)){HOST}(?:,{HOST})*"), "hostlist"),  # a hostlist has a bracket
    (RX_KV, "kv-list"),
    (
        re.compile(r"[^\s,]+"),
        lambda m: "token:UPPER" if re.fullmatch(r"[A-Z][A-Z0-9_+]*", m.group()) else "token",
    ),
    (re.compile(r"[^\s,]+(?:,[^\s,]+)+"), "comma-list"),
]


def classify(v: str) -> str:
    """Name the value class of one printed value.

    Args:
        v: the value as printed.

    Returns:
        ``empty``, ``s:<word>`` for a sentinel, ``bool:<word>``, the class of the first row of
        ``VALUE_CLASSES`` that matches the whole string, or ``text`` when none does.
    """
    if v == "":
        return "empty"
    if v in SENTINELS:
        return "s:" + v
    if v in BOOL_WORDS:
        return "bool:" + v
    for pattern, label in VALUE_CLASSES:
        m = pattern.fullmatch(v)
        if m:
            return label if isinstance(label, str) else label(m)
    return "text"


def flags(v: str) -> list[str]:
    """List the shape flags of a value.

    Args:
        v: the value as printed.

    Returns:
        Any of ``newline``, ``comma``, ``eq``, ``space``, ``lead-space``, ``trail-space``.
    """
    out = []
    if "\n" in v:
        out.append("newline")
    if "," in v:
        out.append("comma")
    if "=" in v:
        out.append("eq")
    if " " in v:
        out.append("space")
    if v[:1] == " ":
        out.append("lead-space")
    if v[-1:] == " ":
        out.append("trail-space")
    return out


def items(v: str) -> int:
    """Count the top-level comma-separated items of a value, ignoring commas inside ``[...]``.

    Args:
        v: the value as printed.

    Returns:
        The item count. 0 for the empty string.
    """
    if not v:
        return 0
    depth, n = 0, 1
    for ch in v:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        elif ch == "," and depth == 0:
            n += 1
    return n


LISTY = {"tres-list", "kv-list", "hostlist", "comma-list"}


def mask(s: str) -> str:
    """Replace every run of digits with ``N``, so that an enum word can be shown without its ids.

    Args:
        s: a value.

    Returns:
        The masked value.
    """
    return re.sub(r"\d+", "N", s)


def reason_word(s: str) -> str:
    """Reduce a reason to its first word, since reasons can carry names.

    Args:
        s: a reason value, e.g. a pending reason that names a deleted reservation.

    Returns:
        The first word, plus `` (+ text)`` when more followed. The masked value when there is no
        leading word.
    """
    m = re.match(r"[A-Za-z_]+", s)
    if not m:
        return mask(s)
    return m.group(0) + (" (+ text)" if len(s) > m.end() else "")


class Profile:
    """The value classes, flags and list sizes seen for one field, key or JSON path."""

    def __init__(self):
        """Start an empty profile."""
        self.n = 0
        self.cls = collections.Counter()
        self.flg = collections.Counter()
        self.max_items = 0

    def add(self, v: str, cls: str | None = None):
        """Count one value.

        Args:
            v: the value as printed.
            cls: its class, when the caller knows it (JSON wrappers and leaves). Otherwise the value
                is classified.
        """
        self.n += 1
        c = cls or classify(v)
        self.cls[c] += 1
        for f in flags(v):
            self.flg[f] += 1
        if c in LISTY:
            self.max_items = max(self.max_items, items(v))


# ---------------------------------------------------------------- allowlists (enum-like only)
ENUM_RECORDS = {
    "squeue": [
        "State",
        "StateCompact",
        "Reason",
        "OverSubscribe",
        "Profile",
        "Requeue",
        "Reboot",
        "Contiguous",
        "BatchFlag",
    ],
    "sacct": ["State", "Flags", "Reason", "OverSubscribe", "Layout", "ReqCPUFreqGov"],
}
ENUM_TEXT = {
    "scontrol-node": ["State", "NextState"],
    "scontrol-partition": [
        "State",
        "PreemptMode",
        "OverSubscribe",
        "SelectTypeParameters",
        "Default",
        "Hidden",
        "LLN",
        "Exclusive",
        "DisableRootJobs",
        "RootOnly",
        "ReqResv",
    ],
    "scontrol-reservation": ["State", "Flags"],
}
ENUM_JSON = {
    "scontrol-job": [
        "job_state",
        "flags",
        "state_reason",
        "shared",
        "profile",
        "mail_type",
        "exit_code.status",
        "derived_exit_code.status",
        "job_resources.select_type",
        "job_resources.nodes.select_type",
        "job_resources.nodes.allocation[].sockets[].cores[].status",
    ],
    "sacctmgr-assoc": ["flags"],
    "sacctmgr-qos": ["flags", "preempt.mode"],
}
FREE_TEXT_KEYS = {
    "scontrol-node": {"OS", "Reason", "Comment", "Extra"},
    "scontrol-reservation": {"Comment"},
    "scontrol-partition": set(),
}
OBJECT_START = {
    "scontrol-node": "NodeName=",
    "scontrol-partition": "PartitionName=",
    "scontrol-reservation": "ReservationName=",
}

# ---------------------------------------------------------------- read the bundle
files = {}  # source -> dict(name, raw, header, body)
with open(BUNDLE, "rb") as fh:
    bundle_sha = hashlib.sha256(fh.read()).hexdigest()
with tarfile.open(BUNDLE, "r:gz") as t:
    for m in t:
        base = m.name.rsplit("/", 1)[-1]
        mm = re.fullmatch(r"([a-z][a-z0-9-]*)-(\d{8}T\d{6}Z)\.txt\.gz", base)
        if not (m.isfile() and mm):
            continue
        stream = t.extractfile(m)
        if stream is None:
            continue
        raw = gzip.decompress(stream.read())
        lines = raw.split(b"\n")
        i = 0
        while not lines[i].startswith(b"# exit:"):
            i += 1
        header = [ln.decode() for ln in lines[: i + 1]]
        files[mm.group(1)] = dict(
            name=base, stamp=mm.group(2), header=header, body=b"\n".join(lines[i + 1 :])
        )


def hval(src, key):
    """Read a header line of a source's file.

    Args:
        src: the source name.
        key: the header key, e.g. ``format``.

    Returns:
        The value after ``# key:``, stripped, or the empty string when the line is absent.
    """
    for ln in files[src]["header"]:
        if ln.startswith(f"# {key}:"):
            return ln.split(":", 1)[1].strip()
    return ""


# ---------------------------------------------------------------- records
records = {}  # source -> (header, rows as list[list[str]])
rec_profiles = {}
rec_bad = {}
for src in ("squeue", "sprio", "sshare", "sacct"):
    parts = files[src]["body"].split(b"\x1e\n")
    hdr = [x.decode() for x in parts[0].split(b"\t\x1f")]
    data = parts[1:-1] if parts[-1] == b"" else parts[1:]
    rows, bad = [], 0
    for r in data:
        f = [x.decode(errors="replace") for x in r.split(b"\t\x1f")]
        if len(f) != len(hdr):
            bad += 1
            continue
        rows.append(f)
    records[src] = (hdr, rows)
    rec_bad[src] = bad
    profs = {h: Profile() for h in hdr}
    for f in rows:
        for h, v in zip(hdr, f, strict=False):
            profs[h].add(v)
    rec_profiles[src] = profs


def col(src, name):
    """Read one field of a records source.

    Args:
        src: the source name.
        name: the field name from the header row.

    Returns:
        The field's values, in record order.
    """
    hdr, rows = records[src]
    i = hdr.index(name)
    return [r[i] for r in rows]


# ---------------------------------------------------------------- text
def parse_objects(src):
    """Split a text body into objects by the upstream text parse rule.

    Args:
        src: the source name. It decides the object-start key and the free-text keys.

    Returns:
        The objects, each an ordered mapping of key → value, and the count of stray lines or
        tokens that continued a previous value.
    """
    text = files[src]["body"].decode()
    objs, cur, last = [], None, None
    stray = 0
    for line in text.split("\n"):
        if not line.strip():
            continue
        if line.startswith(OBJECT_START[src]):
            cur = collections.OrderedDict()
            objs.append(cur)
            body = line
        elif line.startswith("   ") and cur is not None:
            body = line[3:]
        else:
            if cur is not None and last is not None:
                cur[last] += "\n" + line
            else:
                stray += 1
            continue
        k0 = body.split("=", 1)[0]
        if k0 in FREE_TEXT_KEYS[src] and "=" in body:
            cur[k0] = body.split("=", 1)[1]
            last = k0
            continue
        for tok in body.split():
            if "=" in tok:
                k, v = tok.split("=", 1)
                cur[k] = v
                last = k
            elif last is not None:
                cur[last] += " " + tok
                stray += 1
    return objs, stray


text_objs, text_stray, text_profiles = {}, {}, {}
for src in ("scontrol-node", "scontrol-partition", "scontrol-reservation"):
    objs, stray = parse_objects(src)
    text_objs[src], text_stray[src] = objs, stray
    profs = collections.OrderedDict()
    for o in objs:
        for k, v in o.items():
            profs.setdefault(k, Profile()).add(v)
    text_profiles[src] = profs

# config
cfg_lines = files["scontrol-config"]["body"].decode().split("\n")
cfg = collections.OrderedDict()  # section -> OrderedDict(key -> value)
cfg_status, cfg_asof, section = [], 0, "main"
for ln in cfg_lines:
    if not ln.strip():
        continue
    if ln.startswith("Configuration data as of"):
        cfg_asof += 1
        continue
    m = re.match(r"^(\S+)\s*=\s?(.*)$", ln)
    if m:
        cfg.setdefault(section, collections.OrderedDict())[m.group(1)] = m.group(2)
    elif ln.endswith(":"):
        section = ln[:-1]
    else:
        cfg_status.append(ln)


# ---------------------------------------------------------------- json
def is_wrapper(o):
    """Tell whether a JSON value is a ``{set, infinite, number}`` wrapper.

    Args:
        o: a parsed JSON value.

    Returns:
        True for a dict with exactly those three keys.
    """
    return isinstance(o, dict) and set(o) == {"set", "infinite", "number"}


def walk(o, path, profs, enum_paths, enums):
    """Profile every leaf under a JSON value.

    Args:
        o: the parsed JSON value.
        path: its ``a.b[].c`` path. Empty at the top of an item.
        profs: path → ``Profile``, filled in place.
        enum_paths: the paths whose string values are counted as enum words.
        enums: path → counter of masked enum words, filled in place.
    """
    if is_wrapper(o):
        p = profs.setdefault(path, Profile())
        if o["infinite"]:
            p.add("", "w:infinite")
        elif not o["set"]:
            p.add("", "w:unset")
        else:
            n = o["number"]
            p.add("", "w:" + ("float" if isinstance(n, float) else classify(str(n))))
        return
    if isinstance(o, dict):
        if not o:
            profs.setdefault(path, Profile()).add("", "j:{}")
        for k, v in o.items():
            walk(v, f"{path}.{k}" if path else k, profs, enum_paths, enums)
        return
    if isinstance(o, list):
        p = profs.setdefault(path, Profile())
        if not o:
            p.add("", "j:list(empty)")
            return
        if all(isinstance(x, str) for x in o):
            p.add("", "j:list[str]")
            p.max_items = max(p.max_items, len(o))
            if path in enum_paths:
                for x in o:
                    enums[path][mask(x)] += 1
            return
        if all(isinstance(x, dict) for x in o):
            p.add("", "j:list[obj]")
            p.max_items = max(p.max_items, len(o))
            for x in o:
                walk(x, path + "[]", profs, enum_paths, enums)
            return
        p.add("", "j:list(mixed)")
        return
    p = profs.setdefault(path, Profile())
    if isinstance(o, bool):
        p.add("", "j:bool")
    elif isinstance(o, int):
        p.add("", "j:" + classify(str(o)))
    elif isinstance(o, float):
        p.add("", "j:float")
    elif o is None:
        p.add("", "j:null")
    else:
        p.add(o, "j:str/" + classify(o))
        if path in enum_paths:
            enums[path][reason_word(o) if "reason" in path else mask(o)] += 1


json_docs, json_profiles, json_enums, json_coll = {}, {}, {}, {}
for src, coll in (
    ("scontrol-job", "jobs"),
    ("sacctmgr-assoc", "associations"),
    ("sacctmgr-qos", "qos"),
):
    d = json.loads(files[src]["body"])
    json_docs[src], json_coll[src] = d, coll
    profs = collections.OrderedDict()
    enums = collections.defaultdict(collections.Counter)
    for it in d[coll]:
        walk(it, "", profs, set(ENUM_JSON.get(src, [])), enums)
    json_profiles[src], json_enums[src] = profs, enums


# ---------------------------------------------------------------- derived checks
def uniq(name, keys):
    """Measure a candidate key.

    Args:
        name: a label for the output table.
        keys: one key value per row.

    Returns:
        ``(name, rows, distinct values, values that repeat)``.
    """
    c = collections.Counter(keys)
    return (name, len(keys), len(c), sum(1 for v in c.values() if v > 1))


def strip_acct(a):
    """Strip the indentation that encodes an sshare account's depth.

    Args:
        a: the ``Account`` value as printed.

    Returns:
        The account name.
    """
    return a.lstrip(" ")


uniqueness = []
uniqueness.append(uniq("squeue JobArrayId", col("squeue", "JobArrayId")))
uniqueness.append(uniq("squeue JobId", col("squeue", "JobId")))
uniqueness.append(
    uniq(
        "squeue (JobId, ArrayTaskId)",
        list(zip(col("squeue", "JobId"), col("squeue", "ArrayTaskId"), strict=True)),
    )
)
uniqueness.append(
    uniq("sprio (%i, %r)", list(zip(col("sprio", "%i"), col("sprio", "%r"), strict=True)))
)
uniqueness.append(uniq("sprio %i", col("sprio", "%i")))
uniqueness.append(uniq("sshare ID", col("sshare", "ID")))
uniqueness.append(
    uniq(
        "sshare (Account stripped, User, Partition)",
        list(
            zip(
                map(strip_acct, col("sshare", "Account")),
                col("sshare", "User"),
                col("sshare", "Partition"),
                strict=True,
            )
        ),
    )
)
uniqueness.append(uniq("sacct JobID", col("sacct", "JobID")))
uniqueness.append(uniq("sacct JobIDRaw", col("sacct", "JobIDRaw")))
uniqueness.append(
    uniq(
        "sacct (JobID, Submit)",
        list(zip(col("sacct", "JobID"), col("sacct", "Submit"), strict=True)),
    )
)
uniqueness.append(uniq("sacct DBIndex", col("sacct", "DBIndex")))
for src, k in (
    ("scontrol-node", "NodeName"),
    ("scontrol-partition", "PartitionName"),
    ("scontrol-reservation", "ReservationName"),
):
    uniqueness.append(uniq(f"{src} {k}", [o.get(k) for o in text_objs[src]]))
uniqueness.append(
    uniq("scontrol-config (section, key)", [(s, k) for s, kv in cfg.items() for k in kv])
)
jobs = json_docs["scontrol-job"]["jobs"]
uniqueness.append(uniq("scontrol-job job_id", [j["job_id"] for j in jobs]))
assocs = json_docs["sacctmgr-assoc"]["associations"]
uniqueness.append(uniq("sacctmgr-assoc id", [a["id"] for a in assocs]))
uniqueness.append(
    uniq(
        "sacctmgr-assoc (account, user, partition)",
        [(a["account"], a["user"], a["partition"]) for a in assocs],
    )
)
qos = json_docs["sacctmgr-qos"]["qos"]
uniqueness.append(uniq("sacctmgr-qos id", [q["id"] for q in qos]))
uniqueness.append(uniq("sacctmgr-qos name", [q["name"] for q in qos]))


def dur_s(v):
    """Convert a printed duration to seconds.

    Args:
        v: ``[D-]H:MM:SS`` or ``M:SS``, each optionally with ``.fff``.

    Returns:
        The seconds, or None when the value is not a duration.
    """
    m = RX_DUR.fullmatch(v)
    if not m:
        return None
    d = int(m.group(1)[:-1]) if m.group(1) else 0
    if m.group(4):
        h, mi, s = int(m.group(2)), int(m.group(3)), int(m.group(4)[1:])
    else:
        h, mi, s = 0, int(m.group(2)), int(m.group(3))
    return d * 86400 + h * 3600 + mi * 60 + s + (float(m.group(5)) if m.group(5) else 0)


pairs = []
for a, b in (
    ("cpus-per-task", "CPUsPerTask"),
    ("SiblingsActive", "SiblingsActiveRaw"),
    ("SiblingsViable", "SiblingsViableRaw"),
    ("Origin", "OriginRaw"),
    ("Priority", "PriorityLong"),
    ("Reason", "ReasonList"),
):
    eq = sum(1 for x, y in zip(col("squeue", a), col("squeue", b), strict=True) if x == y)
    pairs.append((f"squeue {a} = {b}", len(col("squeue", a)), eq))
for a, b in (("ConsumedEnergy", "ConsumedEnergyRaw"), ("JobID", "JobIDRaw"), ("QOS", "QOSREQ")):
    eq = sum(1 for x, y in zip(col("sacct", a), col("sacct", b), strict=True) if x == y)
    pairs.append((f"sacct {a} = {b}", len(col("sacct", a)), eq))

dur_raw = []
for a, b in (
    ("CPUTime", "CPUTimeRAW"),
    ("Elapsed", "ElapsedRaw"),
    ("PlannedCPU", "PlannedCPURAW"),
    ("Timelimit", "TimelimitRaw"),
):
    c = collections.Counter()
    for x, y in zip(col("sacct", a), col("sacct", b), strict=True):
        s = dur_s(x)
        if s is None or not re.fullmatch(r"\d+", y):
            c["not both numeric"] += 1
        elif s == int(y):
            c["= raw seconds"] += 1
        elif s == int(y) * 60:
            c["= raw minutes"] += 1
        else:
            c["other"] += 1
    dur_raw.append((f"sacct {a} vs {b}", dict(c)))

# JSON vs squeue units, on plain (non-array) jobs present in both
sq_by_job = {}
for f in records["squeue"][1]:
    hdr = records["squeue"][0]
    r = dict(zip(hdr, f, strict=False))
    if r["ArrayTaskId"] == "N/A":
        sq_by_job[r["JobId"]] = r


def size_bytes(v):
    """Convert a printed size to bytes.

    Args:
        v: a number with an optional K/M/G/T/P suffix. A bare number is MiB.

    Returns:
        The bytes, or None when the value is not a size.
    """
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([KMGTP]?)", v)
    if not m:
        return None
    return (
        float(m.group(1)) * 1024 ** "KMGTP".index(m.group(2)) * 1024
        if m.group(2)
        else float(m.group(1)) * 1024**2
    )


unit_checks = collections.Counter()
for j in jobs:
    r = sq_by_job.get(str(j["job_id"]))
    if not r:
        continue
    tl = j["time_limit"]
    s = dur_s(r["TimeLimit"])
    if tl["set"] and not tl["infinite"] and s is not None:
        unit_checks[
            "time_limit: minutes*60 = squeue TimeLimit"
            if tl["number"] * 60 == s
            else "time_limit: other"
        ] += 1
    mpn = j["memory_per_node"]
    b = size_bytes(r["MinMemory"])
    if mpn["set"] and not mpn["infinite"] and b is not None:
        unit_checks[
            "memory_per_node: MiB = squeue MinMemory"
            if mpn["number"] * 1024**2 == b
            else "memory_per_node: other"
        ] += 1

assoc_by_id = {str(a["id"]): a for a in assocs}
cross = []
sh_ids = col("sshare", "ID")
found = [i for i in sh_ids if i in assoc_by_id]
match = 0
for f in records["sshare"][1]:
    r = dict(zip(records["sshare"][0], f, strict=False))
    a = assoc_by_id.get(r["ID"])
    if a and a["account"] == strip_acct(r["Account"]) and a["user"] == r["User"]:
        match += 1
cross.append(("sshare ID found in sacctmgr-assoc id", f"{len(found):,} of {len(sh_ids):,}"))
cross.append(("… and account and user match too", f"{match:,} of {len(sh_ids):,}"))
sq_assoc = col("squeue", "AssocId")
cross.append(
    (
        "squeue AssocId found in sacctmgr-assoc id",
        f"{sum(1 for x in sq_assoc if x in assoc_by_id):,} of {len(sq_assoc):,}",
    )
)
sq_jobids = set(col("squeue", "JobId"))
sp_ids = col("sprio", "%i")
cross.append(
    (
        "sprio %i found in squeue JobId",
        f"{sum(1 for x in sp_ids if x in sq_jobids):,} of {len(sp_ids):,}",
    )
)
js_ids = {str(j["job_id"]) for j in jobs}
cross.append(
    (
        "squeue distinct JobId found in scontrol-job job_id",
        f"{len(sq_jobids & js_ids):,} of {len(sq_jobids):,}",
    )
)
cross.append(
    (
        "scontrol-job records with a non-empty array_task_string (collapsed placeholders)",
        f"{sum(1 for j in jobs if j['array_task_string']):,} of {len(jobs):,}",
    )
)
pbp = [len(j["priority_by_partition"]) for j in jobs]
cross.append(
    (
        "scontrol-job records with a non-empty priority_by_partition",
        f"{sum(1 for n in pbp if n):,} of {len(jobs):,} (max {max(pbp)} entries)",
    )
)
cross.append(
    (
        "squeue Partition values holding a comma list",
        f"{sum(1 for x in col('squeue', 'Partition') if ',' in x):,}",
    )
)
cross.append(
    (
        "sacct Partition values holding a comma list",
        f"{sum(1 for x in col('sacct', 'Partition') if ',' in x):,}",
    )
)
cross.append(
    (
        "scontrol-job partition values holding a comma list",
        f"{sum(1 for j in jobs if ',' in j['partition']):,}",
    )
)
cross.append(
    (
        "sprio %t / %T non-empty",
        f"{sum(1 for x in col('sprio', '%t') if x):,}"
        f" / {sum(1 for x in col('sprio', '%T') if x):,}",
    )
)
depths = collections.Counter(len(a) - len(a.lstrip(" ")) for a in col("sshare", "Account"))
cross.append(
    (
        "sshare Account depth (leading spaces): rows",
        ", ".join(f"{d}: {n:,}" for d, n in sorted(depths.items())),
    )
)

# enums
enum_vals = collections.OrderedDict()
for src, fields in ENUM_RECORDS.items():
    for fname in fields:
        c = collections.Counter()
        for v in col(src, fname):
            if fname == "Reason":
                c[reason_word(v)] += 1
                continue
            for x in v.split(",") if fname == "Flags" else [v]:
                c[mask(x)] += 1
        enum_vals[f"{src} {fname}"] = c
for src, keys in ENUM_TEXT.items():
    for k in keys:
        c = collections.Counter()
        for o in text_objs[src]:
            if k in o:
                for x in o[k].split(",") if k == "Flags" else [o[k]]:
                    c[mask(x)] += 1
        if c:
            enum_vals[f"{src} {k}"] = c
st = collections.Counter()
for o in text_objs["scontrol-node"]:
    for x in o.get("State", "").split("+"):
        st[x] += 1
enum_vals["scontrol-node State, split on +"] = st
for src, paths in ENUM_JSON.items():
    for p in paths:
        if json_enums[src].get(p):
            enum_vals[f"{src} {p}"] = json_enums[src][p]
enum_vals["scontrol-config sections"] = collections.Counter({s: len(kv) for s, kv in cfg.items()})

# TRES types: keys of every tres-list value, records + text + JSON strings + JSON TRES lists
tres_types = collections.Counter()
tres_where = collections.defaultdict(set)


def note_tres(v, where):
    """Count the TRES types of a printed ``type=value,…`` list.

    Args:
        v: the list as printed.
        where: the source and field it was seen in, for the "where" column.
    """
    for part in v.split(","):
        k = part.split("=", 1)[0]
        tres_types[k] += 1
        tres_where[k].add(where)


for src in ("squeue", "sprio", "sshare", "sacct"):
    hdr, rows = records[src]
    for h in hdr:
        if rec_profiles[src][h].cls.get("tres-list"):
            i = hdr.index(h)
            for f in rows:
                if RX_TRES.fullmatch(f[i]):
                    note_tres(f[i], f"{src}.{h}")
for src in ("scontrol-node", "scontrol-partition", "scontrol-reservation"):
    for o in text_objs[src]:
        for k, v in o.items():
            if RX_TRES.fullmatch(v):
                note_tres(v, f"{src}.{k}")


def walk_tres(o, path, src):
    """Count the TRES types in JSON ``{type, name, count}`` items under a value.

    Args:
        o: the parsed JSON value.
        path: its ``a.b[].c`` path.
        src: the source name, for the "where" column.
    """
    if isinstance(o, dict):
        if {"type", "name", "count"} <= set(o):
            k = o["type"] + ("/" + o["name"] if o["name"] else "")
            tres_types[k] += 1
            tres_where[k].add(f"{src}.{path}")
            return
        for k, v in o.items():
            walk_tres(v, f"{path}.{k}" if path else k, src)
    elif isinstance(o, list):
        for x in o:
            walk_tres(x, path + "[]" if not path.endswith("[]") else path, src)
    elif isinstance(o, str) and o and RX_TRES.fullmatch(o):
        note_tres(o, f"{src}.{path}")


for src in json_docs:
    for it in json_docs[src][json_coll[src]]:
        walk_tres(it, "", src)

# ---------------------------------------------------------------- output
out = []
w = out.append


def cls_str(p: Profile, top=8):
    """Format a profile's class counts.

    Args:
        p: the profile.
        top: how many classes to show before summarizing the rest.

    Returns:
        ``class n; …``, the most common first, then ``+k more`` when truncated.
    """
    parts = [f"{c} {n:,}" for c, n in p.cls.most_common()]
    s = "; ".join(parts[:top])
    return s + (f"; +{len(parts) - top} more" if len(parts) > top else "")


def flg_str(p: Profile):
    """Format a profile's flag counts.

    Args:
        p: the profile.

    Returns:
        ``flag n, …`` plus ``max items k`` when the profile saw lists.
    """
    s = ", ".join(f"{f} {n:,}" for f, n in p.flg.most_common())
    if p.max_items:
        s = (s + "; " if s else "") + f"max items {p.max_items}"
    return s


def esc(s):
    """Escape ``|`` for a markdown table cell.

    Args:
        s: the cell text.

    Returns:
        The text with every ``|`` escaped.
    """
    return s.replace("|", "\\|")


w("# Field profiles: the example bundle")
w("")
w("Generated by `tools/profile_bundle.py`. **Don't edit it by hand.** When the example bundle")
w("changes, re-run it from the project root:")
w("")
w("```bash")
w(
    "python3 -I tools/profile_bundle.py ../example-output-bundles/sq-20261113-test002.tgz"
    " > plans/evidence/field-profiles.md"
)
w("```")
w("")
w("**What this shows:** for every records field, text key and JSON leaf path, how many values fall")
w("in each value class, plus a few flags. **What it never shows:** values. The bundle is real data")
w("from a production cluster, so names, ids, paths, hosts and free text are never printed")
w("(AGENTS.md §7). Distinct values appear only for an allowlist of enum-like fields, with every")
w("run of digits masked to `N`.")
w("")
w("## Bundle")
w("")
w(f"- File: `{BUNDLE.rsplit('/', 1)[-1]}`, SHA-256 `{bundle_sha}`")
w(
    f"- Slurm: `{hval('squeue', 'slurm')}`; "
    f"data_parser: `{json_docs['scontrol-job']['meta']['plugin']['data_parser']}`"
)
caps = sorted(hval(s, "captured") for s in files)
w(f"- Captured: {caps[0]} .. {caps[-1]}")
w("")
w("| Source | File | Format | `# exit:` | Body bytes | Records, objects or items |")
w("|---|---|---|---|---|---|")
for src in sorted(files):
    f = files[src]
    if src in records:
        cnt = (
            f"{len(records[src][1]):,} records, {len(records[src][0])} fields, "
            f"{rec_bad[src]} with the wrong field count"
        )
    elif src in text_objs:
        cnt = f"{len(text_objs[src]):,} objects, {len(text_profiles[src])} keys"
    elif src == "scontrol-config":
        cnt = (
            f"1 object; {sum(len(v) for v in cfg.values())} keys in {len(cfg)} sections; "
            f"{len(cfg_status)} status line(s)"
        )
    else:
        cnt = (
            f"{len(json_docs[src][json_coll[src]]):,} `{json_coll[src]}`; "
            f"{len(json_profiles[src])} leaf paths"
        )
    w(
        f"| {src} | `{f['name']}` | {hval(src, 'format')} | {hval(src, 'exit')} | "
        f"{len(f['body']):,} | {cnt} |"
    )
w("")
w("## Value classes")
w("")
w("A value gets the first class that matches:")
w("")
w("| Class | Matches |")
w("|---|---|")
for c, d in (
    ("`empty`", "the empty string"),
    ("`s:<word>`", "a sentinel word: " + ", ".join(f"`{x}`" for x in sorted(SENTINELS))),
    ("`bool:<word>`", "a boolean word: " + ", ".join(f"`{x}`" for x in sorted(BOOL_WORDS))),
    (
        "`int`, `int<0`, `int:epoch-range`",
        "an integer; negative; or between 2000-01-01 and 2200-01-01 as epoch seconds",
    ),
    ("`dec`, `dec<0`, `dec:exp`", "a decimal; negative; or with an exponent"),
    (
        "`size:<S>`, `size:<S>.frac`",
        "a number with a unit suffix K, M, G, T, P or E; with a fraction",
    ),
    ("`dur:<form>`", "a duration: `M:SS`, `H:MM:SS`, `D-H:MM:SS`, each optionally with `.fff`"),
    ("`n:n`", "two integers joined by `:` that are not a duration (e.g. exit codes `0:0`)"),
    ("`num+unit:<u>`", "a number, a space, and a unit word (config `0 sec`)"),
    ("`tres-list`", "`type[/name]=value` items joined by commas, where every type is a TRES type"),
    ("`hostlist`", "names with `[…]` ranges, joined by commas"),
    ("`kv-list`", "other `key=value` items joined by commas"),
    ("`token`, `token:UPPER`", "one word without spaces or commas; all upper case (enum-like)"),
    ("`comma-list`", "words joined by commas"),
    ("`text`", "anything else"),
    (
        "`w:…`",
        "JSON `{set, infinite, number}` wrapper: `w:unset`, `w:infinite`, "
        "or `w:` + the number's class",
    ),
    (
        "`j:…`",
        "other JSON leaves: `j:bool`, `j:float`, `j:null`, `j:{}`, `j:list[str]`, `j:list[obj]`, "
        "`j:list(empty)`, `j:<int class>`, `j:str/<string class>`",
    ),
):
    w(f"| {c} | {d} |")
w("")
w("Flags count values that contain a newline, a comma, `=`, a space, or a leading or trailing")
w("space. `max items` is the longest list seen (top-level commas, or JSON list length).")
w("")
w("## Keys: uniqueness within the file")
w("")
w("| Proposed key | Rows | Distinct | Keys that repeat |")
w("|---|---|---|---|")
for name, rows, d, dup in uniqueness:
    w(f"| {name} | {rows:,} | {d:,} | {dup:,} |")
w("")
w("## Paired fields")
w("")
w("| Pair | Rows | Equal as strings |")
w("|---|---|---|")
for name, n, eq in pairs:
    w(f"| {name} | {n:,} | {eq:,} |")
w("")
w("Durations against their raw counterparts (the duration parsed to seconds):")
w("")
w("| Pair | Outcome counts |")
w("|---|---|")
for name, c in dur_raw:
    w(f"| {name} | {', '.join(f'{k} {v:,}' for k, v in sorted(c.items()))} |")
w("")
w("JSON units against squeue, on plain (non-array) jobs present in both:")
w("")
w("| Check | Jobs |")
w("|---|---|")
for k, v in sorted(unit_checks.items()):
    w(f"| {k} | {v:,} |")
w("")
w("## Cross-source checks")
w("")
w("| Check | Result |")
w("|---|---|")
for k, v in cross:
    w(f"| {esc(k)} | {esc(v)} |")
w("")
w("## Enum values (allowlisted fields, digits masked)")
w("")
for name, c in enum_vals.items():
    vals = ", ".join(f"`{esc(v) if v else '(empty)'}` {n:,}" for v, n in c.most_common(60))
    more = f", +{len(c) - 60} more" if len(c) > 60 else ""
    w(f"- **{name}:** {vals}{more}")
w("")
w("## TRES types")
w("")
w("Every TRES type seen, in TRES strings and in JSON `{type, name, count}` lists, with where it")
w("appears. These are the types the per-TRES unit rule must cover.")
w("")
w("| TRES type | Occurrences | Seen in |")
w("|---|---|---|")
for k, n in sorted(tres_types.items(), key=lambda x: (-x[1], x[0])):
    where = ", ".join(sorted(tres_where[k]))
    w(f"| `{esc(k)}` | {n:,} | {esc(where)} |")
w("")
for src in ("squeue", "sprio", "sshare", "sacct"):
    hdr, rows = records[src]
    w(f"## {src} (records: {len(rows):,} records, {len(hdr)} fields)")
    w("")
    if src == "sprio":
        w("Titles from `# names:`: " + hval("sprio", "names"))
        w("")
    w("| Field | Values | Classes | Flags |")
    w("|---|---|---|---|")
    for h in hdr:
        p = rec_profiles[src][h]
        w(f"| `{esc(h)}` | {p.n:,} | {esc(cls_str(p))} | {esc(flg_str(p))} |")
    w("")
for src in ("scontrol-node", "scontrol-partition", "scontrol-reservation"):
    n = len(text_objs[src])
    w(f"## {src} (text: {n:,} objects, {len(text_profiles[src])} keys)")
    w("")
    w(
        f"Free-text keys: {', '.join(f'`{k}`' for k in sorted(FREE_TEXT_KEYS[src])) or 'none'}. "
        f"Tokens or lines that continued a previous value: {text_stray[src]:,}."
    )
    w("")
    w("| Key | Objects with the key | Classes | Flags |")
    w("|---|---|---|---|")
    for k, p in text_profiles[src].items():
        w(f"| `{esc(k)}` | {p.n:,} | {esc(cls_str(p))} | {esc(flg_str(p))} |")
    w("")
w(f"## scontrol-config (text: 1 object, {sum(len(v) for v in cfg.values())} keys)")
w("")
status_shapes = sorted({re.sub(r" at \S+ ", " at <host> ", x) for x in cfg_status})
w(
    f"`Configuration data as of` lines: {cfg_asof}. Status lines: {len(cfg_status)} "
    f"(shapes: {', '.join(status_shapes)})."
)
w("")
for s, kv in cfg.items():
    w(f"### Section `{s}` ({len(kv)} keys)")
    w("")
    w("| Key | Class | Flags |")
    w("|---|---|---|")
    for k, v in kv.items():
        p = Profile()
        p.add(v)
        w(f"| `{esc(k)}` | {esc(cls_str(p))} | {esc(flg_str(p))} |")
    w("")
for src in ("scontrol-job", "sacctmgr-assoc", "sacctmgr-qos"):
    d = json_docs[src]
    w(
        f"## {src} (json: {len(d[json_coll[src]]):,} `{json_coll[src]}`, "
        f"{len(json_profiles[src])} leaf paths)"
    )
    w("")
    w(
        f"Top-level keys of the document: {', '.join(f'`{k}`' for k in d)}. "
        f"`errors`: {len(d['errors'])}, `warnings`: {len(d['warnings'])}."
    )
    w("")
    w("| Path | Values | Classes | Flags |")
    w("|---|---|---|---|")
    for k, p in json_profiles[src].items():
        w(f"| `{esc(k)}` | {p.n:,} | {esc(cls_str(p))} | {esc(flg_str(p))} |")
    w("")

inventory = collections.OrderedDict()
for src in ("squeue", "sprio", "sshare", "sacct"):
    inventory[src] = {"format": "records", "fields": records[src][0]}
for src in ("scontrol-node", "scontrol-partition", "scontrol-reservation"):
    inventory[src] = {
        "format": "text",
        "keys": list(text_profiles[src]),
        "free_text_keys": sorted(FREE_TEXT_KEYS[src]),
    }
inventory["scontrol-config"] = {
    "format": "text",
    "sections": {s: list(kv) for s, kv in cfg.items()},
}
for src in ("scontrol-job", "sacctmgr-assoc", "sacctmgr-qos"):
    inventory[src] = {
        "format": "json",
        "collection": json_coll[src],
        "document_keys": [k for k in json_docs[src] if k != json_coll[src]],
        "paths": list(json_profiles[src]),
    }
w("## Machine-readable inventory")
w("")
w("Every records field, text key and JSON path above, for the coverage checks. JSON paths use")
w("`a.b[].c`; a path classed `j:list[obj]` is a list that a child table explodes.")
w("")
w("```json")
w(json.dumps(inventory, indent=1))
w("```")
print("\n".join(out))
