"""Ask the Analytics API again for days it changed after the store read them: a refetch.

Wikimedia re-ran its bot detection over 2026-06-20 to 2026-10-27 in the per-article data the
Analytics API serves. The store's first fill read those days while the new values were being
loaded, so a series read then may hold old values for some of them. A refetch asks again, once
per series and title, for the days of such a window that came from a call made before a given
time (:class:`Rule`). The new answers go into the store as follow-up calls of the usual plan, so
a later answer replaces the days it asked for and the stored answers stay as they are.

Steps (``newsattention refetch ...``):

- ``plan``: read the store alone and plan the calls; with ``--dry-run`` only count them. The
  plan is written once to ``store/api/refetch/<name>/`` (``plan.jsonl``, ``meta.json``).
- ``run``: send the planned calls in slices (:func:`run_slice`): at most ``--max-calls``, until
  ``--until``, at ``--rate`` a minute; never in the weekly jobs' windows
  (:data:`JOB_WINDOWS`) nor while another newsattention command holds the command lock. Each
  batch of at most one chunk is added to the plan just before it is sent, and a stop (the end
  time, a window, a signal, a cap) comes between two calls, with every call made so far
  written. A run starts where the last one stopped.
- ``status``: counts, and whether a patch version is refused.

Once a refetch call is stored, :func:`check_version` refuses every version under the refetch's
release (0.3.0 for the bot-detection re-run): the next version is built by hand, so that no
weekly patch version mixes days read again with days read before. ``daily`` refuses to start
while a slice left calls added to the plan and not sent (:func:`pending`).

How a call is dated: status lines carry no time, so a call takes the time its chunk file
(``raw/api/chunk-<first>.parquet``, written once, read-only) was written, just after the chunk's
last call. Raw files must keep their modification times when they are copied.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import signal
import sys
import threading
from collections import Counter
from collections.abc import Callable, Iterator
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
from pydantic import BaseModel, ConfigDict, field_validator

from newsattention import backfill
from newsattention.backfill import EN, Store
from newsattention.client import WikimediaClient

Say = Callable[[str], None]

#: Mondays 10:30 to 13:00 and Tuesdays 10:00 to 13:00, Central time: the weekly jobs that call
#: Wikimedia (this project's on Monday, another project's on Tuesday). No slice runs then.
JOB_ZONE = ZoneInfo("America/Chicago")
JOB_WINDOWS = ((0, time(10, 30), time(13, 0)), (1, time(10, 0), time(13, 0)))
#: The highest rate a slice may send at (a minute); 60 while another project also calls.
MAX_RATE = 120
KINDS = ("current", "old_title", "redirect")
_VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


class Rule(BaseModel):
    """Which stored days a refetch asks for again.

    A day from ``first`` to ``last`` is asked again when the call it comes from (the last call
    that asked for it, as the tables read the store) was made before ``before``. Once a call is
    stored, versions under ``release`` are refused.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    first: date
    last: date
    before: datetime
    release: str

    @field_validator("before")
    @classmethod
    def _aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("'before' needs a time zone (UTC), for example 2026-11-23T15:23Z")
        return v.astimezone(timezone.utc)

    @field_validator("release")
    @classmethod
    def _semver(cls, v: str) -> str:
        if _VERSION.match(v) is None:
            raise ValueError(f"'release' must be MAJOR.MINOR.PATCH, not {v!r}")
        return v


#: The bot-detection re-run of 2026: the per-article load of the re-run had reached every day
#: by 2026-11-23 15:23 UTC, so every day read before then is asked again.
BOT_RERUN_2026 = Rule(
    name="bot-rerun-2026",
    first=date(2026, 6, 20),
    last=date(2026, 10, 27),
    before=datetime(2026, 11, 23, 15, 23, tzinfo=timezone.utc),
    release="0.3.0",
)


class Refused(RuntimeError):
    """A refetch step that may not run now, with why and what to do."""


def version_tuple(version: str) -> tuple[int, int, int]:
    m = _VERSION.match(version.strip())
    if m is None:
        raise ValueError(f"the version {version!r} is not MAJOR.MINOR.PATCH")
    major, minor, patch = (int(x) for x in m.groups())
    return major, minor, patch


# --- files ------------------------------------------------------------------------------------


def folder(store: Store, name: str) -> Path:
    return store.root / "api" / "refetch" / name


def main_plan_path(store: Store) -> Path:
    return store.root / "api" / "plan.jsonl"


def progress_next(store: Store) -> int:
    path = store.root / "api" / "progress.json"
    return int(json.loads(path.read_text())["next"]) if path.exists() else 0


def read_meta(store: Store, name: str) -> dict[str, Any] | None:
    path = folder(store, name) / "meta.json"
    return json.loads(path.read_text()) if path.exists() else None


def refetch_entries(store: Store) -> list[tuple[int, str]]:
    """(plan index, refetch name) of every refetch call in the main plan, read line by line."""
    path = main_plan_path(store)
    out: list[tuple[int, str]] = []
    if not path.exists():
        return out
    with path.open(encoding="utf-8") as fh:
        for j, line in enumerate(fh):
            if '"refetch"' in line:
                name = json.loads(line).get("refetch")
                if name:
                    out.append((j, str(name)))
    return out


# --- when each call was made ------------------------------------------------------------------


def chunk_times(store: Store) -> tuple[list[int], list[datetime]]:
    """The first plan index of every raw chunk and the time it was written (UTC), in order."""
    paths = sorted(
        (int(p.stem.split("-", 1)[1]), p)
        for p in (store.raw / "api").glob("chunk-*.parquet")
        if p.stem.split("-", 1)[1].isdigit()
    )
    return [a for a, _ in paths], [
        datetime.fromtimestamp(p.stat().st_mtime, timezone.utc) for _, p in paths
    ]


def made_before(n: int, firsts: list[int], times: list[datetime], before: datetime) -> np.ndarray:
    """For plan indices 0 to ``n - 1``: was the call made before ``before`` (its chunk's time)?"""
    early = np.zeros(n, dtype=bool)
    for k, first in enumerate(firsts):
        upto = firsts[k + 1] if k + 1 < len(firsts) else n
        if times[k] < before:
            early[first : min(upto, n)] = True
    return early


# --- the plan ---------------------------------------------------------------------------------


def _asked(
    item: dict[str, Any], row: dict[str, Any], start: date, full_end: date | None
) -> tuple[date, date]:
    """The days a call asked for: its status line's, else its plan entry's span."""
    if "first" in row:
        return date.fromisoformat(row["first"]), date.fromisoformat(row["last"])
    first = date.fromisoformat(item.get("span_start") or start.isoformat())
    if item.get("span_end"):
        return first, date.fromisoformat(item["span_end"])
    if full_end is None:
        raise ValueError(
            "store/api/meta.json is missing: it names the last day of the calls made before "
            "status lines recorded their days."
        )
    return first, full_end


def plan_refetch(
    plan: list[dict[str, Any]],
    statuses: list[dict[str, Any]],
    rule: Rule,
    *,
    start: date,
    full_end: date | None,
    early: np.ndarray,
    page_series: set[int] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The refetch calls and their counts, from the plan and the status lines alone.

    The store is read as the tables read it (:meth:`newsattention.tables.SeriesBank.load`):
    calls in plan order; a call with rows sets a line (a series under its current title, or
    one of its old or redirect titles); a follow-up replaces the days it asked for; a follow-up
    answered with no views clears them. Each day of the rule's window remembers the call it
    comes from. A line whose days come, for at least one day, from a call made before
    ``rule.before`` (``early``, by plan index) gets one call, for the days from the first such
    day to the last, under the title of the latest call that supplies one of them. Left out:
    lines the tables drop (a series with no views under its current title, for its old and
    redirect titles; a page series whose article now has an item, ``page_series`` naming those
    still kept), and the current title's days before a moved page's last move (the tables take
    those days from the old titles).
    """
    w0, n_days = rule.first, (rule.last - rule.first).days + 1
    last_status: dict[int, dict[str, Any]] = {}
    for row in statuses:
        last_status[int(row["plan_index"])] = row
    current: dict[tuple[str, str], np.ndarray] = {}
    others: dict[tuple[str, tuple[str, str], str], np.ndarray] = {}
    old_last: dict[tuple[str, str], date] = {}

    def clip(first: date, last: date) -> tuple[int, int]:
        return max((first - w0).days, 0), min((last - w0).days, n_days - 1)

    for j, item in enumerate(plan):
        row = last_status.get(j)
        status = str((row or {}).get("status", ""))
        if row is None or not status.startswith(("ok", "no views")):
            continue
        rows = status.startswith("ok")
        key = (backfill.series_id(item["qid"], item.get("page_id")), item["project"])
        if item["kind"] == "current":
            a, b = clip(*_asked(item, row, start, full_end))
            follow = bool(item.get("span_start")) and key in current
            if rows and not follow:
                current[key] = np.full(n_days, -1, dtype=np.int64)
            if (rows or follow) and a <= b:
                current[key][a : b + 1] = j
            continue
        line = (item["kind"], key, item["title"])
        if not rows and line not in others:
            continue
        span_start, span_end = (date.fromisoformat(item[k]) for k in ("span_start", "span_end"))
        arr = others.setdefault(line, np.full(n_days, -1, dtype=np.int64))
        a, b = clip(span_start, span_end)
        if a <= b:
            arr[a : b + 1] = j
        if item["kind"] == "old_title":
            old_last[key] = max(old_last.get(key, span_end), span_end)

    calls: list[dict[str, Any]] = []
    skipped: Counter[str] = Counter()
    stale_calls: set[int] = set()
    titles_differ = 0
    days_old = 0

    def dropped(key: tuple[str, str]) -> bool:
        sid = key[0]
        if not sid.startswith(backfill.PAGE_SERIES) or page_series is None:
            return False
        return backfill.split_series_id(sid)[1] not in page_series

    lines: list[tuple[str, tuple[str, str], str | None, np.ndarray]] = [
        ("current", key, None, arr) for key, arr in current.items()
    ] + [(kind, key, title, arr) for (kind, key, title), arr in others.items()]
    for kind, key, title, src in lines:
        held = src >= 0
        if kind == "current" and key in old_last:
            # The tables take the days before the last move from the old titles.
            held &= np.arange(n_days) >= (old_last[key] - w0).days
        stale = held & early[np.where(src >= 0, src, 0)]
        if not stale.any():
            continue
        if kind != "current" and key not in current:
            skipped["old or redirect title of a series with no views under its current title"] += 1
            continue
        if dropped(key):
            skipped["page series the tables drop (the article now has an item)"] += 1
            continue
        pos = np.flatnonzero(stale)
        suppliers = np.unique(src[pos])
        stale_calls.update(int(s) for s in suppliers)
        days_old += len(pos)
        latest = plan[int(suppliers.max())]
        if len({plan[int(s)]["title"] for s in suppliers}) > 1:
            titles_differ += 1
        calls.append(
            {
                **{k: latest.get(k) for k in ("qid", "project", "page_id", "rank")},
                "title": latest["title"] if title is None else title,
                "kind": kind,
                "follow_up": True,
                "span_start": (w0 + timedelta(days=int(pos[0]))).isoformat(),
                "span_end": (w0 + timedelta(days=int(pos[-1]))).isoformat(),
                "refetch": rule.name,
            }
        )
    order = {k: i for i, k in enumerate(KINDS)}
    calls.sort(
        key=lambda e: (
            e["project"] != EN,
            order[e["kind"]],
            e["rank"] or 0,
            e["project"],
            backfill.series_id(e["qid"], e.get("page_id")),
            e["title"],
        )
    )
    stats = counts(calls)
    stats |= {
        "stored_days_from_an_early_call": days_old,
        "stored_calls_supplying_them": len(stale_calls),
        "lines_left_out": dict(sorted(skipped.items())),
        "lines_whose_early_days_came_under_two_titles": titles_differ,
    }
    return calls, stats


def counts(calls: list[dict[str, Any]]) -> dict[str, Any]:
    """Calls by kind and group, series, days asked and hours at 60 and 120 calls a minute."""
    by: dict[str, dict[str, int]] = {k: {"English": 0, "other editions": 0} for k in KINDS}
    for e in calls:
        by[e["kind"]]["English" if e["project"] == EN else "other editions"] += 1
    asked = sum(
        (date.fromisoformat(e["span_end"]) - date.fromisoformat(e["span_start"])).days + 1
        for e in calls
    )
    series = {(backfill.series_id(e["qid"], e.get("page_id")), e["project"]) for e in calls}
    return {
        "calls": len(calls),
        "by_kind": by,
        "series": len(series),
        "days_asked": asked,
        "hours_at_60_a_minute": round(len(calls) / 60 / 60, 1),
        "hours_at_120_a_minute": round(len(calls) / 120 / 60, 1),
    }


def plan_for_store(
    store: Store, rule: Rule, start: date
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """:func:`plan_refetch` on the store (read only), with the chunks' times around the rule."""
    plan = backfill.read_jsonl(main_plan_path(store))
    statuses = backfill.read_jsonl(store.root / "api" / "status.jsonl")
    firsts, times = chunk_times(store)
    early = made_before(len(plan), firsts, times, rule.before)
    calls, stats = plan_refetch(
        plan,
        statuses,
        rule,
        start=start,
        full_end=backfill.full_span_end(store),
        early=early,
        page_series=set(backfill.linked_without_item(store)),
    )
    before = [t for t in times if t < rule.before]
    after = [t for t in times if t >= rule.before]
    stats["chunks"] = {
        "written_before": len(before),
        "written_after": len(after),
        "last_before": backfill.iso(max(before)) if before else None,
        "first_after": backfill.iso(min(after)) if after else None,
    }
    stats["rule"] = json.loads(rule.model_dump_json())
    stats["plan_calls_read"] = len(plan)
    return calls, stats


def write_plan(
    store: Store, rule: Rule, calls: list[dict[str, Any]], stats: dict[str, Any]
) -> Path:
    """Write the refetch's plan and record once; refused when the refetch was planned before."""
    out = folder(store, rule.name)
    if (out / "plan.jsonl").exists() or (out / "meta.json").exists():
        raise Refused(
            f"The refetch '{rule.name}' was planned before ({out}); a plan is written once. "
            "Its status: `newsattention refetch status`."
        )
    backfill.append_jsonl(out / "plan.jsonl", calls)
    meta = {
        "name": rule.name,
        "rule": json.loads(rule.model_dump_json()),
        "release": rule.release,
        "planned_at": backfill.iso(backfill.utc_now()),
        **{k: v for k, v in stats.items() if k != "rule"},
    }
    backfill.write_json(out / "meta.json", meta)
    return out


# --- the guards -------------------------------------------------------------------------------


def pending(store: Store) -> dict[str, Any] | None:
    """Refetch calls added to the plan and not sent yet (a slice stopped hard), or None."""
    done = progress_next(store)
    left = [(j, name) for j, name in refetch_entries(store) if j >= done]
    if not left:
        return None
    return {"name": left[0][1], "calls": len(left), "from": left[0][0], "to": left[-1][0] + 1}


def pending_message(left: dict[str, Any]) -> str:
    return (
        f"A refetch slice stopped with {left['calls']} of its calls added to the plan and not "
        f"sent (plan indices {left['from']} to {left['to'] - 1}). Send them first with "
        f"`newsattention refetch run --name {left['name']} --max-calls {left['calls']} --until "
        "<end time>`; nothing was sent now."
    )


def status(store: Store) -> list[dict[str, Any]]:
    """Every refetch of the store: planned, added to the plan, stored, its release."""
    done = progress_next(store)
    added: Counter[str] = Counter()
    stored: Counter[str] = Counter()
    for j, name in refetch_entries(store):
        added[name] += 1
        stored[name] += j < done
    root = store.root / "api" / "refetch"
    names = {p.name for p in root.iterdir() if p.is_dir()} if root.exists() else set()
    out = []
    for name in sorted(names | set(added)):
        meta = read_meta(store, name)
        plan_path = folder(store, name) / "plan.jsonl"
        planned = None
        if plan_path.exists():
            with plan_path.open(encoding="utf-8") as fh:
                planned = sum(1 for line in fh if line.strip())
        out.append(
            {
                "name": name,
                "release": (meta or {}).get("release"),
                "planned": planned,
                "added_to_plan": added[name],
                "stored": stored[name],
                "left": None if planned is None else planned - stored[name],
            }
        )
    return out


def check_version(store: Store, version: str) -> None:
    """Refuse ``version`` while a refetch with a stored call waits for a higher release.

    Building the refetch's release (0.3.0 for the bot-detection re-run) is allowed, and so is
    every version after it: the refusal ends once that version is the dataset's.
    """
    v = version_tuple(version)
    for r in status(store):
        if not r["stored"]:
            continue
        release = r["release"]
        if release is None:
            raise Refused(
                f"A refetch ('{r['name']}') is in the store, but its record "
                f"(api/refetch/{r['name']}/meta.json) is missing, so no version can be built "
                "until it is put back."
            )
        if v < version_tuple(release):
            raise Refused(
                f"A refetch is in the store: build {release} by hand first. {r['stored']:,} of "
                f"its {r['planned'] or 0:,} calls ('{r['name']}') are stored, so {version} would "
                f"mix days read again with days read before; {version} is refused. Versions "
                f"from {release} on are built as usual."
            )


# --- the slices -------------------------------------------------------------------------------


def job_window(now: datetime) -> str | None:
    """The weekly jobs' window ``now`` falls in (a plain description), or None."""
    local = now.astimezone(JOB_ZONE)
    for weekday, begin, end in JOB_WINDOWS:
        if local.weekday() == weekday and begin <= local.time() < end:
            day = "Monday" if weekday == 0 else "Tuesday"
            return f"{day} {begin:%H:%M} to {end:%H:%M} Central"
    return None


def parse_until(text: str) -> datetime:
    """An end time: ISO 8601, with a time zone or else Central time (America/Chicago)."""
    value = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    return value if value.tzinfo is not None else value.replace(tzinfo=JOB_ZONE)


@contextlib.contextmanager
def stop_on_signals() -> Iterator[threading.Event]:
    """Turn SIGINT and SIGTERM into a request to stop before the next call (a second one stops
    at once)."""
    flag = threading.Event()

    def handler(signum: int, frame: Any) -> None:
        if flag.is_set():
            raise KeyboardInterrupt
        flag.set()

    old = {s: signal.signal(s, handler) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield flag
    finally:
        for s, h in old.items():
            signal.signal(s, h)


def run_slice(
    client: WikimediaClient,
    store: Store,
    name: str,
    *,
    max_calls: int,
    until: datetime,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    stop: threading.Event | None = None,
    chunk: int = 250,
    say: Say = print,
) -> dict[str, Any]:
    """Send at most ``max_calls`` of the refetch's planned calls, stopping before ``until``.

    The caller holds the command lock. Refused (:class:`Refused`, nothing sent) in a weekly
    job's window, after ``until``, without a written plan, or while the plan holds calls of
    another command that are not sent. Calls a stopped slice added and did not send go first.
    Each batch (at most ``chunk`` calls) is added to the plan just before it is sent; a stop
    comes between two calls and writes the calls made so far, as :func:`backfill.api_backfill`
    does at a chunk's end.
    """
    started = now()
    window = job_window(started)
    if window:
        raise Refused(f"No refetch slice runs in the weekly jobs' window ({window}).")
    if until <= started:
        raise Refused(f"The end time ({until.isoformat()}) has passed.")
    if max_calls < 1:
        raise Refused("--max-calls must be at least 1.")
    planned = backfill.read_jsonl(folder(store, name) / "plan.jsonl")
    meta = read_meta(store, name)
    if not planned or meta is None:
        raise Refused(
            f"The refetch '{name}' has no written plan; write it with `newsattention refetch "
            "plan` (without --dry-run)."
        )
    main = backfill.read_jsonl(main_plan_path(store))
    done = progress_next(store)
    others = [j for j in range(done, len(main)) if main[j].get("refetch") != name]
    if others:
        raise Refused(
            f"The plan holds {len(others)} calls of another command that are not sent yet "
            f"(from plan index {others[0]}); finish them with that command (daily or "
            "api-backfill) first."
        )
    added = [e for e in main if e.get("refetch") == name]
    if added != planned[: len(added)]:
        raise Refused(
            f"The calls of '{name}' in the plan differ from its written plan; nothing was sent."
        )

    rule = Rule.model_validate(meta["rule"])
    calls = {"calls": 0, "ok": 0, "no_views": 0, "errors": 0}
    attempts = 0

    def reason_now() -> str | None:
        if stop is not None and stop.is_set():
            return "a stop signal"
        t = now()
        if t >= until:
            return "the end time"
        window = job_window(t)
        if window:
            return f"the weekly jobs' window ({window})"
        if calls["calls"] + attempts >= max_calls:
            return "--max-calls"
        return None

    def should_stop() -> str | None:
        nonlocal attempts
        reason = reason_now()
        if reason is None:
            attempts += 1
        return reason

    stopped = None
    while True:
        attempts = 0
        if progress_next(store) >= len(main):
            if len(added) >= len(planned):
                stopped = "every planned call is stored"
                break
            stopped = reason_now()
            if stopped:
                break
            # The next batch goes into the plan just before it is sent.
            batch = planned[len(added) : len(added) + min(chunk, max_calls - calls["calls"])]
            backfill.append_jsonl(main_plan_path(store), batch)
            main.extend(batch)
            added.extend(batch)
        out = backfill.api_backfill(
            client,
            store,
            main,
            rule.first,
            rule.last,
            chunk=chunk,
            say=lambda m: None,
            should_stop=should_stop,
        )
        for k in calls:
            calls[k] += out[k]
        if out["stopped"]:
            stopped = out["stopped"]
            break
    done = progress_next(store)
    stored = sum(1 for j, n in refetch_entries(store) if n == name and j < done)
    record = {
        "started": backfill.iso(started),
        "ended": backfill.iso(now()),
        **calls,
        "stopped": stopped,
        "stored": stored,
        "planned": len(planned),
        "left": len(planned) - stored,
        "added_not_sent": len(added) - stored,
    }
    backfill.append_jsonl(folder(store, name) / "slices.jsonl", [record])
    say(
        f"refetch {name}: {calls['calls']:,} calls ({calls['errors']} errors, "
        f"{calls['no_views']} with no views); {stored:,} of {len(planned):,} stored, "
        f"{record['left']:,} left; stopped: {stopped}"
    )
    return record


# --- the command line -------------------------------------------------------------------------


def _store(args: Any) -> Store:
    return Store(args.store, args.raw)


def _print(data: Any) -> None:
    print(json.dumps(data, indent=2, default=str))


def cmd_plan(args: Any) -> int:
    from newsattention import lock
    from newsattention.commands import SPAN_START

    store = _store(args)
    rule = BOT_RERUN_2026
    if not args.dry_run:
        try:
            lock.hold("refetch-plan")
        except lock.CommandBusy as exc:
            raise SystemExit(str(exc)) from None
    calls, stats = plan_for_store(store, rule, SPAN_START)
    if args.dry_run:
        stats["written"] = None
    else:
        try:
            stats["written"] = str(write_plan(store, rule, calls, stats))
        except Refused as exc:
            print(str(exc), file=sys.stderr)
            return 2
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(stats, indent=2, default=str) + "\n")
    _print(stats)
    return 0


def cmd_run(args: Any) -> int:
    from newsattention import lock
    from newsattention.client import Budget, SharedLock, UsageLog

    if not 0 < args.rate <= MAX_RATE:
        raise SystemExit(f"--rate must be above 0 and at most {MAX_RATE} calls a minute.")
    until = parse_until(args.until)
    window = job_window(datetime.now(timezone.utc))
    if window:
        raise SystemExit(f"No refetch slice runs in the weekly jobs' window ({window}).")
    try:
        lock.hold("refetch-run")
    except lock.CommandBusy as exc:
        raise SystemExit(str(exc)) from None
    usage = UsageLog(args.log)
    since = args.since or backfill.iso(backfill.utc_now())
    # Analytics calls only: no other request is ever needed for a refetch.
    caps = {"analytics": args.cap_analytics or args.max_calls, "action": 0, "wikidata": 0}
    budget = Budget.from_log(usage.rows(), since, caps, 0)
    client = WikimediaClient(usage, budget, min_interval=60.0 / args.rate, shared=SharedLock())
    with stop_on_signals() as flag:
        try:
            record = run_slice(
                client,
                _store(args),
                args.name,
                max_calls=args.max_calls,
                until=until,
                stop=flag,
                chunk=args.chunk,
            )
        except Refused as exc:
            print(str(exc), file=sys.stderr)
            return 2
    _print(record)
    return 0


def cmd_status(args: Any) -> int:
    store = _store(args)
    out: dict[str, Any] = {"refetches": status(store), "pending": pending(store)}
    if args.version:
        try:
            check_version(store, args.version)
            out["version"] = {args.version: "allowed"}
        except Refused as exc:
            out["version"] = {args.version: str(exc)}
    _print(out)
    return 0


def register(sub: Any) -> None:
    from newsattention.commands import DEFAULT_LOG, DEFAULT_RAW, DEFAULT_STORE

    where = argparse.ArgumentParser(add_help=False)
    where.add_argument("--store", type=Path, default=DEFAULT_STORE)
    where.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    r = sub.add_parser(
        "refetch", help="ask the Analytics API again for days it changed after the store read them"
    )
    rsub = r.add_subparsers(dest="refetch_command", required=True)

    p = rsub.add_parser(
        "plan", parents=[where], help="plan the calls of the refetch (reads the store alone)"
    )
    p.add_argument("--dry-run", action="store_true", help="count the calls and write nothing")
    p.add_argument("--out", type=Path, help="also write the counts here (JSON)")
    p.set_defaults(func=cmd_plan)

    p = rsub.add_parser("run", parents=[where], help="send the planned calls in one slice")
    p.add_argument("--name", default=BOT_RERUN_2026.name, help="the refetch")
    p.add_argument("--max-calls", type=int, required=True, help="the most calls of this slice")
    p.add_argument(
        "--until",
        required=True,
        help="stop before this time (ISO 8601; without a time zone, Central time)",
    )
    p.add_argument("--rate", type=float, default=60.0, help="calls a minute (at most 120)")
    p.add_argument("--log", type=Path, default=DEFAULT_LOG, help="the request log (CSV)")
    p.add_argument("--since", help="count logged Analytics calls against the cap from this time")
    p.add_argument("--cap-analytics", type=int, help="the call cap (default: --max-calls)")
    p.add_argument("--chunk", type=int, default=250, help="calls a raw chunk file holds")
    p.set_defaults(func=cmd_run)

    p = rsub.add_parser("status", parents=[where], help="the refetches of the store, in counts")
    p.add_argument("--version", help="also say whether this version may be built")
    p.set_defaults(func=cmd_status)
