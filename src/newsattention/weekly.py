"""The weekly update's own steps, for the job that runs it: ``newsattention weekly``.

Once a week the job brings the store up to yesterday (``daily``), rebuilds the tables, builds
the next version's pack with the previous version's pack (so files whose rows did not change are
carried over), checks it, and opens a pull request on the dataset. These commands give it what
it needs between those steps, in counts only:

- ``next-version``: the next weekly version after the dataset's current one (a patch version:
  0.2.0, then 0.2.1, 0.2.2 and on); refused while a refetch with a stored call waits for its
  release (:func:`newsattention.refetch.check_version`), so the job stops at its version step;
- ``missing``: the country files still missing, both those the daily update asks for again (the
  last :data:`daily.RETRY_MISSING_DAYS` days) and those it no longer asks for;
- ``summary``: the run's requests and bytes by kind (from the request log since the run
  started), the days read and the re-reads (from ``daily --summary``), the missing country
  files, and the files new, changed and removed against the previous version (from
  ``release compare``).

Nothing here sends a request.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from newsattention import backfill, daily
from newsattention.client import UsageLog, family_of

_VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def next_version(current: str) -> str:
    """The next weekly version: the patch number one more (``0.2.0`` gives ``0.2.1``)."""
    m = _VERSION.match(current.strip())
    if m is None:
        raise ValueError(
            f"the dataset's version {current!r} is not MAJOR.MINOR.PATCH; read it from the "
            "manifest.json on the dataset's main branch."
        )
    major, minor, patch = (int(x) for x in m.groups())
    return f"{major}.{minor}.{patch + 1}"


def missing_country_files(
    store: backfill.Store, today: date, retry_days: int = daily.RETRY_MISSING_DAYS
) -> dict[str, list[str]]:
    """The country-file days with no file on disk: those the daily update of ``today`` asked
    for (from ``today`` minus one minus ``retry_days`` on) and those it no longer asks for."""
    seen: dict[str, set[str]] = defaultdict(set)
    for row in backfill.read_jsonl(store.coverage):
        seen[row["day"]].add(row["status"])
    missing = sorted(d for d, s in seen.items() if s == {"missing"})
    first_asked = (today - timedelta(days=1 + retry_days)).isoformat()
    return {
        "asked_again": [d for d in missing if d >= first_asked],
        "no_longer_asked": [d for d in missing if d < first_asked],
    }


def usage_since(log: Path, since: str) -> dict[str, Any]:
    """Requests and bytes in the request log from ``since`` (an ISO time in UTC, compared as
    the log writes it), by kind of request and by HTTP status."""
    by_kind: Counter[str] = Counter()
    by_status: Counter[str] = Counter()
    total_bytes = 0
    first = last = None
    for row in UsageLog(log).rows():
        if row["time"] < since:
            continue
        by_kind[family_of(row["host"], row["path"])] += 1
        by_status[row["status"]] += 1
        total_bytes += int(row["bytes"] or 0)
        first = first or row["time"]
        last = row["time"]
    return {
        "requests": sum(by_kind.values()),
        "by_kind": dict(sorted(by_kind.items())),
        "by_status": dict(sorted(by_status.items())),
        "bytes": total_bytes,
        "first": first,
        "last": last,
    }


def summary(
    *,
    version: str,
    previous: str,
    started: str,
    usage: dict[str, Any],
    daily_out: dict[str, Any] | None,
    missing: dict[str, list[str]],
    compare: dict[str, Any] | None,
) -> dict[str, Any]:
    """The run's summary, in counts only."""
    out: dict[str, Any] = {
        "version": version,
        "previous": previous,
        "started": started,
        "finished": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "requests": usage,
        "missing_country_files": missing,
    }
    if daily_out is not None:
        portal = daily_out.get("portal") or {}
        reread = daily_out.get("reread") or {}
        out["days"] = {
            "through": daily_out.get("day"),
            "from": portal.get("from"),
            "portal_days_read": portal.get("read"),
            "portal_days_missing": portal.get("missing"),
        }
        out["rereads"] = {k: reread.get(k) for k in ("due", "changed", "added", "removed")}
        api = daily_out.get("api") or {}
        out["api"] = {k: api.get(k) for k in ("planned", "calls", "errors")}
        # The last day the Analytics API had published, when the run came before it (else None).
        out["api"]["published_through"] = (api.get("unpublished") or {}).get("published_through")
    if compare is not None:
        out["files"] = {
            "new": len(compare["new"]),
            "changed": len(compare["changed"]),
            "unchanged": compare["unchanged"],
            "removed": len(compare["removed"]),
            "upload_files": compare["upload_files"],
            "upload_bytes": compare["upload_bytes"],
            "pack_bytes": compare["pack_bytes"],
        }
    return out


def summary_lines(s: dict[str, Any]) -> list[str]:
    """The summary as a few lines for the job's log (counts and dates only)."""
    u = s["requests"]
    kinds = ", ".join(f"{k} {n:,}" for k, n in u["by_kind"].items()) or "none"
    lines = [
        f"weekly {s['version']} after {s['previous']}: {u['requests']:,} requests ({kinds}), "
        f"{u['bytes'] / 1e6:,.1f} MB"
    ]
    if "days" in s:
        d, r = s["days"], s["rereads"]
        lines.append(
            f"days: {d['portal_days_read']} portal days read from {d['from']} to {d['through']}; "
            f"re-reads: {r['due']} due, {r['changed']} changed"
        )
        early = (s.get("api") or {}).get("published_through")
        if early:
            lines.append(
                f"views: the Analytics API had published only up to {early}; "
                "the later days are asked again by the next follow-ups"
            )
    m = s["missing_country_files"]
    lines.append(
        f"country files missing: {len(m['asked_again'])} still asked for "
        f"({', '.join(m['asked_again']) or 'none'}); {len(m['no_longer_asked'])} no longer asked "
        f"for ({', '.join(m['no_longer_asked']) or 'none'})"
    )
    if "files" in s:
        f = s["files"]
        lines.append(
            f"files against {s['previous']}: {f['new']} new, {f['changed']} changed, "
            f"{f['unchanged']} unchanged, {f['removed']} removed; to upload {f['upload_files']} "
            f"files, {f['upload_bytes'] / 1e6:,.1f} MB of {f['pack_bytes'] / 1e6:,.1f} MB"
        )
    return lines


# --- the command line ---------------------------------------------------------------------


def _read_json(path: Path | None) -> dict[str, Any] | None:
    return json.loads(path.read_text()) if path is not None else None


def cmd_next_version(args: argparse.Namespace) -> int:
    from newsattention import refetch

    version = next_version(args.current)
    try:
        refetch.check_version(backfill.Store(args.store, args.raw), version)
    except refetch.Refused as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(version)
    return 0


def cmd_missing(args: argparse.Namespace) -> int:
    out = missing_country_files(backfill.Store(args.store, args.raw), args.today)
    print(json.dumps(out))
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    s = summary(
        version=args.version,
        previous=args.previous,
        started=args.since,
        usage=usage_since(args.log, args.since),
        daily_out=_read_json(args.daily),
        missing=missing_country_files(backfill.Store(args.store, args.raw), args.today),
        compare=_read_json(args.compare),
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(s, indent=1) + "\n")
    for line in summary_lines(s):
        print(line)
    return 0


def register(sub: Any) -> None:
    from newsattention.commands import DEFAULT_LOG, DEFAULT_RAW, DEFAULT_STORE

    w = sub.add_parser("weekly", help="the weekly update's own steps (no requests)")
    wsub = w.add_subparsers(dest="weekly_command", required=True)
    today = datetime.now(timezone.utc).date()

    nv = wsub.add_parser("next-version", help="the next weekly version after CURRENT")
    nv.add_argument("current")
    nv.add_argument("--store", type=Path, default=DEFAULT_STORE)
    nv.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    nv.set_defaults(func=cmd_next_version)

    ms = wsub.add_parser("missing", help="the country files still missing (JSON)")
    ms.add_argument("--store", type=Path, default=DEFAULT_STORE)
    ms.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    ms.add_argument("--today", type=date.fromisoformat, default=today)
    ms.set_defaults(func=cmd_missing)

    sm = wsub.add_parser("summary", help="the run's summary in counts only")
    sm.add_argument("--version", required=True)
    sm.add_argument("--previous", required=True)
    sm.add_argument("--since", required=True, help="when the run started (UTC, as the log)")
    sm.add_argument("--log", type=Path, default=DEFAULT_LOG)
    sm.add_argument("--daily", type=Path, help="the summary written by daily --summary")
    sm.add_argument("--compare", type=Path, help="the JSON written by release compare --out")
    sm.add_argument("--store", type=Path, default=DEFAULT_STORE)
    sm.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    sm.add_argument("--today", type=date.fromisoformat, default=today)
    sm.add_argument("--out", type=Path, required=True)
    sm.set_defaults(func=cmd_summary)
