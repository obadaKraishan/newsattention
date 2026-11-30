"""The data paper's figures, computed from a built release (``newsattention paper-facts``).

Everything in sections 1 to 6 is read from the release's own files (its ``manifest.json`` and
Parquet tables), so anyone can compute it again from the published dataset. Two sections come
from files that are not in the release, and only when they are given: the late edits (the
store's re-read log) and the cost of the catch-up (the request log); each says so. Aggregates
only: no event text and no title.

Percentiles are numpy's default (linear interpolation between the closest ranks).
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

EN = "en.wikipedia"
#: Medium and higher-risk countries are published from this day on (Wikimedia's files).
DP_WIDER_FROM = date(2024, 2, 15)
#: More category headings than this are folded: the most frequent stay, the rest are "other".
MAX_HEADINGS = 12
LIFT_LEVELS = (2, 5, 10)
LIFT_FLOOR = 10


def _r(x: float | None, digits: int = 4) -> float | None:
    return None if x is None else round(float(x), digits)


def spread(values: Sequence[float]) -> dict[str, Any]:
    """n, the 10th, 50th and 90th percentiles, and the mean (empty values left out)."""
    arr = np.asarray([v for v in values if v is not None], dtype=float)
    if not len(arr):
        return {"n": 0, "p10": None, "median": None, "p90": None, "mean": None}
    p10, p50, p90 = np.percentile(arr, [10, 50, 90])
    return {
        "n": len(arr),
        "p10": _r(p10),
        "median": _r(p50),
        "p90": _r(p90),
        "mean": _r(arr.mean()),
    }


def share(k: int, n: int) -> float | None:
    return _r(k / n) if n else None


def _read(pack: Path, manifest: Mapping[str, Any], table: str, columns: list[str]) -> pa.Table:
    parts = [
        pq.read_table(pack / f["path"], columns=columns)
        for f in manifest["files"]
        if f["table"] == table
    ]
    return pa.concat_tables(parts)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- 1 and 2: coverage, tables, events -------------------------------------------------------


def coverage(manifest: Mapping[str, Any]) -> dict[str, Any]:
    f = manifest["facts"]
    return {
        "event_days": f["event_days"],
        "first_event_day": f["first_event_day"],
        "last_event_day": f["last_event_day"],
        "views_from": f["views_from"],
        "views_to": f["views_to"],
        "events": f["events"],
        "items": f["items"],
        "articles_without_item": f["articles_without_item"],
        "moved_pages": f["moved_pages"],
        "languages": f["languages"],
        "countries": f["countries"],
        "sources_read": manifest.get("sources"),
    }


def tables_figures(manifest: Mapping[str, Any]) -> dict[str, Any]:
    out = {
        name: {"files": t["files"], "rows": t["rows"], "bytes": t["bytes"], "license": t["license"]}
        for name, t in manifest["tables"].items()
    }
    out["all"] = {
        "files": len(manifest["files"]),
        "rows": manifest["rows"],
        "bytes": manifest["bytes"],
    }
    return out


def layer_figures(manifest: Mapping[str, Any]) -> dict[str, Any] | None:
    files = manifest.get("access_files")
    if not files:
        return None
    return {
        "files": {e["path"]: {"rows": e["rows"], "bytes": e["bytes"]} for e in files},
        "csv_left_out": (manifest.get("access") or {}).get("csv_left_out"),
        "bytes": sum(e["bytes"] for e in files),
    }


def fold(counts: Counter[str], keep: int = MAX_HEADINGS) -> list[str]:
    """The headings kept by name: all when they are few, else the most frequent ``keep``."""
    if len(counts) <= keep + 1:
        return sorted(counts)
    return [h for h, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:keep]]


def events_figures(events: pa.Table) -> tuple[dict[str, Any], dict[str, str]]:
    """Events by month, and by category heading per year; also each event's folded heading."""
    days = events["date"].to_pylist()
    cats = events["category"].to_pylist()
    ids = events["event_id"].to_pylist()
    by_month = Counter(d.strftime("%Y-%m") for d in days)
    totals = Counter(cats)
    kept = fold(totals)
    folded = {e: (c if c in kept else "other") for e, c in zip(ids, cats, strict=True)}
    by_year: dict[str, Counter[str]] = defaultdict(Counter)
    for d, e in zip(days, ids, strict=True):
        by_year[str(d.year)][folded[e]] += 1
    by_heading = {h: totals[h] for h in kept}
    other = sum(n for h, n in totals.items() if h not in kept)
    if other:
        by_heading["other"] = other
    return {
        "by_month": dict(sorted(by_month.items())),
        "headings": len(totals),
        "headings_kept": kept,
        "headings_folded_into_other": len(totals) - len(kept),
        "by_heading": by_heading,
        "by_year_and_heading": {y: dict(sorted(c.items())) for y, c in sorted(by_year.items())},
    }, folded


# --- 3 and 4: links and languages ------------------------------------------------------------


def links_figures(ids: Sequence[str], ep: pa.Table) -> dict[str, Any]:
    text: Counter[str] = Counter()
    story: Counter[str] = Counter()
    items: dict[str, set[str]] = defaultdict(set)
    cols = [ep[c].to_pylist() for c in ("event_id", "in_text", "qid")]
    for eid, in_text, qid in zip(*cols, strict=True):
        (text if in_text else story)[eid] += 1
        if qid:
            items[eid].add(qid)
    no_item = sum(1 for e in ids if not items.get(e))
    return {
        "links_all": spread([text[e] + story[e] for e in ids]),
        "links_in_text": spread([text[e] for e in ids]),
        "story_links": spread([story[e] for e in ids]),
        "linked_items": spread([len(items.get(e, ())) for e in ids]),
        "events_with_no_linked_item": no_item,
        "events_with_no_linked_item_share": share(no_item, len(ids)),
        "events_with_no_link": sum(1 for e in ids if not text[e] + story[e]),
        "link_rows": ep.num_rows,
        "link_rows_in_text": sum(text.values()),
        "link_rows_story": sum(story.values()),
    }


def languages_figures(ids: Sequence[str], su: pa.Table) -> dict[str, Any]:
    editions: dict[str, set[str]] = defaultdict(set)
    for eid, project in zip(su["event_id"].to_pylist(), su["project"].to_pylist(), strict=True):
        editions[eid].add(project)
    covering: Counter[str] = Counter()
    for projects in editions.values():
        covering.update(projects)
    return {
        "definition": "language editions with an attention_summary row (views fetched) for any "
        "of the event's linked items",
        "editions_per_event": spread([len(editions.get(e, ())) for e in ids]),
        "events_with_english_views": covering.get(EN, 0),
        "top10_editions_by_events": [
            {"project": p, "events": n}
            for p, n in sorted(covering.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
        ],
        "editions_seen": len(covering),
    }


# --- 5 and 6: attention and countries ---------------------------------------------------------


def attention_figures(
    ids: Sequence[str], en: pa.Table, years: Mapping[str, str], folded: Mapping[str, str]
) -> dict[str, Any]:
    c = {name: en[name].to_pylist() for name in en.column_names}
    n = en.num_rows

    def lift_block(values: list[float | None]) -> dict[str, Any]:
        have = [v for v in values if v is not None]
        block = spread(have)
        for level in LIFT_LEVELS:
            k = sum(1 for v in have if v >= level)
            block[f"share_{level}_or_more"] = share(k, len(have))
        return block

    peaks = [p for p in c["peak_day"] if p is not None]
    observed = [
        h
        for h, cen in zip(c["half_life_days"], c["half_life_censored"], strict=True)
        if not cen and h is not None
    ]
    censored = sum(
        1
        for p, cen in zip(c["peak_day"], c["half_life_censored"], strict=True)
        if p is not None and cen
    )
    best: dict[str, float] = {}
    for eid, l0, l1 in zip(c["event_id"], c["lift_day0"], c["lift_day1"], strict=True):
        top = max((v for v in (l0, l1) if v is not None), default=None)
        if top is not None:
            best[eid] = max(best.get(eid, top), top)
    by_year: dict[str, list[float]] = defaultdict(list)
    by_heading: dict[str, list[float]] = defaultdict(list)
    for eid, l0 in zip(c["event_id"], c["lift_day0"], strict=True):
        if l0 is not None:
            by_year[years[eid]].append(l0)
            by_heading[folded.get(eid, "other")].append(l0)
    low = sum(1 for b in c["baseline"] if b is None or b < LIFT_FLOOR)
    return {
        "english_event_pages": n,
        "baseline_under_floor_or_missing": low,
        "baseline_under_floor_or_missing_share": share(low, n),
        "lift_day0": lift_block(c["lift_day0"]),
        "lift_day1": lift_block(c["lift_day1"]),
        "peak_day": {
            "with_a_peak": len(peaks),
            "day0": sum(1 for p in peaks if p == 0),
            "day1": sum(1 for p in peaks if p == 1),
            "later": sum(1 for p in peaks if p >= 2),
        },
        "half_life": {
            "observed": spread(observed),
            "censored": censored,
            "censored_share_of_pages_with_a_peak": share(censored, len(peaks)),
        },
        "event_highest_lift": {
            "definition": "per event, the highest lift_day0 or lift_day1 over its English links",
            **spread([best[e] for e in ids if e in best]),
            "events_with_a_lift": len(best),
            "events_reaching_2_or_more": sum(1 for v in best.values() if v >= 2),
            "events": len(ids),
        },
        "median_lift_day0_by_year": {y: spread(v)["median"] for y, v in sorted(by_year.items())},
        "median_lift_day0_by_heading": {
            h: spread(v)["median"] for h, v in sorted(by_heading.items())
        },
    }


def countries_figures(
    ids: Sequence[str], en: pa.Table, days: Mapping[str, date], status: pa.Table
) -> dict[str, Any]:
    widest: dict[str, int] = {}
    for eid, n in zip(en["event_id"].to_pylist(), en["countries_day0"].to_pylist(), strict=True):
        if n is not None:
            widest[eid] = max(widest.get(eid, 0), n)
    before = [widest[e] for e in ids if e in widest and days[e] < DP_WIDER_FROM]
    after = [widest[e] for e in ids if e in widest and days[e] >= DP_WIDER_FROM]
    by_year: dict[str, Counter[str]] = defaultdict(Counter)
    for d, s in zip(
        status["event_date"].to_pylist(), status["country_status"].to_pylist(), strict=True
    ):
        by_year[str(d.year)][s] += 1
    shares = {
        y: {s: {"rows": n, "share": share(n, sum(cnt.values()))} for s, n in sorted(cnt.items())}
        for y, cnt in sorted(by_year.items())
    }
    published = sum(1 for e in ids if widest.get(e, 0) >= 1)
    return {
        "definition": "an event's widest link: the most countries_day0 over its English links",
        "widest_link_countries_day0": spread(list(widest.values())),
        "before_2024_02_15": spread(before),
        "from_2024_02_15": spread(after),
        "country_status_by_year": shares,
        "events_with_a_published_country_row_on_day0": published,
        "events": len(ids),
    }


# --- 7 and 8: from files outside the release ---------------------------------------------------


def late_edits(reread_log: Path) -> dict[str, Any]:
    """Re-reads by kind: reads, days changed, events added, removed and reworded."""
    by: dict[str, Counter[str]] = defaultdict(Counter)
    bound = Counter()
    for line in reread_log.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        e = json.loads(line)
        kind = e.get("kind", "")
        if not kind.startswith("reread"):
            continue
        c = by[kind]
        c["reads"] += 1
        c["days_with_a_new_revision"] += bool(e.get("changed"))
        for k in ("added", "removed", "reworded"):
            c[k] += int(e.get(k) or 0)
        bound[kind] += min(int(e.get("added") or 0), int(e.get("removed") or 0))
    return {
        "source": f"{reread_log.name} (the store's re-read log; not in the release)",
        "by_kind": {k: dict(sorted(v.items())) for k, v in sorted(by.items())},
        "id_changes": "not logged apart: the log counts event ids, so an id that changed shows "
        "as one event removed and one added. At most min(added, removed) per re-read: "
        + ", ".join(f"{k} {v}" for k, v in sorted(bound.items())),
        "id_changes_upper_bound": dict(sorted(bound.items())),
    }


FAMILIES = (
    ("analytics", lambda h, p: h == "wikimedia.org" and "/metrics/pageviews/" in p),
    ("country_files", lambda h, p: h == "analytics.wikimedia.org"),
    ("wikidata", lambda h, p: h == "www.wikidata.org"),
    ("action_api", lambda h, p: p == "/w/api.php"),
)


def family(host: str, path: str) -> str:
    return next((name for name, hit in FAMILIES if hit(host, path)), "other")


def cost(usage_log: Path, since: str, until: str | None) -> dict[str, Any]:
    """The requests logged from ``since`` to ``until`` (ISO times, UTC): calls and bytes by
    source, minutes from the first to the last request, and answers other than 200."""
    calls: Counter[str] = Counter()
    nbytes: Counter[str] = Counter()
    statuses: Counter[str] = Counter()
    times: list[str] = []
    with usage_log.open(newline="") as fh:
        for row in csv.DictReader(fh):
            t = row["time"]
            if t < since or (until is not None and t > until):
                continue
            fam = family(row["host"], row["path"])
            calls[fam] += 1
            nbytes[fam] += int(row["bytes"] or 0)
            if row["status"] != "200":
                statuses[f"{fam} {row['status']}"] += 1
            times.append(t)
    minutes = None
    if times:
        first = datetime.fromisoformat(min(times).replace("Z", "+00:00"))
        last = datetime.fromisoformat(max(times).replace("Z", "+00:00"))
        minutes = _r((last - first).total_seconds() / 60, 1)
    return {
        "source": f"{usage_log.name} (the request log; not in the release), {since} to {until}",
        "calls": dict(sorted(calls.items())),
        "bytes": dict(sorted(nbytes.items())),
        "bytes_all": sum(nbytes.values()),
        "minutes_first_to_last_request": minutes,
        "not_200": dict(sorted(statuses.items())),
    }


# --- all of it ----------------------------------------------------------------------------------


def compute(
    pack: Path,
    reread_log: Path | None = None,
    usage_log: Path | None = None,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    manifest = json.loads((pack / "manifest.json").read_text())
    events = _read(pack, manifest, "events", ["event_id", "date", "category"])
    ids = events["event_id"].to_pylist()
    days = dict(zip(ids, events["date"].to_pylist(), strict=True))
    years = {e: str(d.year) for e, d in days.items()}
    ev, folded = events_figures(events)
    ep = _read(pack, manifest, "event_pages", ["event_id", "in_text", "qid"])
    su = _read(
        pack,
        manifest,
        "attention_summary",
        [
            "event_id",
            "project",
            "baseline",
            "lift_day0",
            "lift_day1",
            "peak_day",
            "half_life_days",
            "half_life_censored",
            "countries_day0",
        ],
    )
    en = su.filter(pc.equal(su["project"], EN))
    status = _read(pack, manifest, "country_status", ["event_date", "country_status"])
    out: dict[str, Any] = {
        "release": {
            "version": manifest["version"],
            "built_at": manifest["built_at"],
            "manifest_sha256": sha256(pack / "manifest.json"),
            "code": manifest.get("code"),
        },
        "computed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "percentiles": "numpy default: linear interpolation between the closest ranks",
        "1_coverage": coverage(manifest),
        "1_tables": tables_figures(manifest),
        "1_layer": layer_figures(manifest),
        "2_events": ev,
        "3_links": links_figures(ids, ep),
        "4_languages": languages_figures(ids, su),
        "5_attention_english": attention_figures(ids, en, years, folded),
        "6_countries": countries_figures(ids, en, days, status),
    }
    out["7_late_edits"] = (
        late_edits(reread_log)
        if reread_log is not None
        else {"not_computed": "the re-read log is not in the release; give --reread-log"}
    )
    out["8_cost"] = (
        cost(usage_log, since or "", until)
        if usage_log is not None
        else {"not_computed": "the request log is not in the release; give --usage-log"}
    )
    return out


def cmd_paper_facts(args: Any) -> int:
    out = compute(args.pack, args.reread_log, args.usage_log, args.since, args.until)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    c = out["1_coverage"]
    a = out["5_attention_english"]
    print(
        f"release {out['release']['version']}: {c['events']:,} events on {c['event_days']:,} days "
        f"({c['first_event_day']} to {c['last_event_day']}); English event pages "
        f"{a['english_event_pages']:,}, day-0 lift median {a['lift_day0']['median']}"
    )
    print(f"figures written to {args.out}")
    return 0


def register(sub: Any) -> None:
    p = sub.add_parser("paper-facts", help="the data paper's figures, from a built release")
    p.add_argument("--pack", type=Path, required=True, help="the release folder")
    p.add_argument("--out", type=Path, required=True, help="where to write the figures (JSON)")
    p.add_argument("--reread-log", type=Path, help="the store's re-read log (not in the release)")
    p.add_argument("--usage-log", type=Path, help="the request log (not in the release)")
    p.add_argument("--since", help="the first request time to count (UTC, ISO)")
    p.add_argument("--until", help="the last request time to count (UTC, ISO)")
    p.set_defaults(func=cmd_paper_facts)
