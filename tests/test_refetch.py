"""The refetch: its plan, the tables' rules it relies on, the version guard and the slices.

Invented series, titles and counts; the slices run against a fake server only.
"""

from __future__ import annotations

import json
import os
import signal
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from newsattention import backfill, cli, daily, lock, refetch, tables
from newsattention.backfill import Store
from tests.conftest import FakeResponse

D = date.fromisoformat
UTC = timezone.utc
START, FULL_END = D("2025-01-01"), D("2025-01-20")
RULE = refetch.Rule(
    name="test-rerun",
    first=D("2025-01-05"),
    last=D("2025-01-10"),
    before=datetime(2025, 2, 1, tzinfo=UTC),
    release="0.3.0",
)


def entry(qid, kind="current", title=None, start=None, end=None, project="en.wikipedia", **kw):
    e = {"qid": qid, "project": project, "title": title or f"T{qid}", "page_id": 1, "rank": 0}
    e["kind"] = kind
    if start:
        e |= {"span_start": start, "span_end": end}
    return e | kw


# Calls 0 to 13 and whether each was made before the rule's time (its chunk's time).
PLAN = [
    entry("Q1"),  # 0: early, whole span
    entry("Q2"),  # 1: early
    entry("Q2", start="2025-01-08", end="2025-01-20", follow_up=True),  # 2: late follow-up
    entry("Q3"),  # 3: late
    entry("Q4", project="de.wikipedia", rank=1),  # 4: early, another edition
    entry("Q5"),  # 5: early; the page moved on the 7th
    entry("Q5", "old_title", "Old five", "2025-01-01", "2025-01-07"),  # 6: early
    entry("Q5", "redirect", "Old five", "2025-01-08", "2025-01-20"),  # 7: early
    entry("Q6"),  # 8: early
    entry("Q6", start="2025-01-01", end="2025-01-20", follow_up=True),  # 9: late, no views
    entry(None, page_id=77, title="No item"),  # 10: early; the article now has an item
    entry("Q7", "old_title", "Gone", "2025-01-01", "2025-01-09"),  # 11: no current series
    entry("Q8"),  # 12: early, no views (a first call: no series)
    entry("Q9", start="2025-01-11", end="2025-01-20"),  # 13: early, outside the window
]
EARLY = np.array([j not in (2, 3, 9) for j in range(len(PLAN))])
NO_VIEWS = {9, 12}


def statuses(plan=PLAN, no_views=NO_VIEWS):
    return [
        {"plan_index": j, "status": "no views" if j in no_views else "ok"} for j in range(len(plan))
    ]


def plan_calls(plan=PLAN, early=EARLY, no_views=NO_VIEWS, page_series=frozenset()):
    return refetch.plan_refetch(
        plan,
        statuses(plan, no_views),
        RULE,
        start=START,
        full_end=FULL_END,
        early=early,
        page_series=set(page_series),
    )


def test_the_plan_asks_once_per_line_for_its_days_read_before_the_time():
    calls, stats = plan_calls()
    got = [
        (c["qid"], c["project"], c["kind"], c["title"], c["span_start"], c["span_end"])
        for c in calls
    ]
    assert got == [
        ("Q1", "en.wikipedia", "current", "TQ1", "2025-01-05", "2025-01-10"),
        # Its follow-up of the 8th was made after the time: only the days before it.
        ("Q2", "en.wikipedia", "current", "TQ2", "2025-01-05", "2025-01-07"),
        # A moved page: under its current title from the day of the move on.
        ("Q5", "en.wikipedia", "current", "TQ5", "2025-01-07", "2025-01-10"),
        ("Q5", "en.wikipedia", "old_title", "Old five", "2025-01-05", "2025-01-07"),
        ("Q5", "en.wikipedia", "redirect", "Old five", "2025-01-08", "2025-01-10"),
        ("Q4", "de.wikipedia", "current", "TQ4", "2025-01-05", "2025-01-10"),
    ]
    assert all(c["follow_up"] and c["refetch"] == "test-rerun" for c in calls)
    assert stats["calls"] == 6 and stats["series"] == 4
    assert stats["by_kind"] == {
        "current": {"English": 3, "other editions": 1},
        "old_title": {"English": 1, "other editions": 0},
        "redirect": {"English": 1, "other editions": 0},
    }
    assert stats["days_asked"] == 6 + 3 + 4 + 3 + 3 + 6
    assert stats["stored_days_from_an_early_call"] == 25  # Q1 6, Q2 3, Q5 4+3+3, Q4 6
    assert stats["stored_calls_supplying_them"] == 6  # calls 0, 1, 4, 5, 6, 7
    assert stats["lines_left_out"] == {
        "old or redirect title of a series with no views under its current title": 1,
        "page series the tables drop (the article now has an item)": 1,
    }
    assert (stats["hours_at_60_a_minute"], stats["hours_at_120_a_minute"]) == (0.0, 0.0)


def test_a_page_series_the_tables_keep_is_asked_and_titles_follow_the_latest_call():
    plan = [*PLAN, entry("Q1", title="Renamed", start="2025-01-09", end="2025-01-20")]
    early = np.append(EARLY, True)
    calls, stats = plan_calls(plan, early, page_series={77})
    q1 = next(c for c in calls if c["qid"] == "Q1")
    assert (q1["title"], q1["span_start"], q1["span_end"]) == (
        "Renamed",
        "2025-01-05",
        "2025-01-10",
    )
    assert stats["lines_whose_early_days_came_under_two_titles"] == 1
    assert any(c["qid"] is None and c["page_id"] == 77 for c in calls)


def test_once_the_calls_are_answered_nothing_is_left_to_ask():
    calls, _ = plan_calls()
    plan = PLAN + calls
    early = np.append(EARLY, [False] * len(calls))
    again, stats = plan_calls(plan, early)
    assert again == [] and stats["calls"] == 0
    # An answer with no views counts as an answer: it clears the days it asked for.
    again, _ = plan_calls(plan, early, no_views=NO_VIEWS | {len(PLAN)})
    assert again == []


def test_made_before_reads_each_chunk_time():
    t = [datetime(2025, 1, d, tzinfo=UTC) for d in (1, 2, 3)]
    early = refetch.made_before(7, [0, 2, 5], t, datetime(2025, 1, 2, 12, tzinfo=UTC))
    assert early.tolist() == [True, True, True, True, True, False, False]


# --- the tables: a later old-title call replaces; an answer with no views clears -------------


def write_chunk(folder, first, rows):
    """rows: (plan index, plan entry, day, views)."""
    folder.mkdir(parents=True, exist_ok=True)
    cols = {name: [] for name in backfill.API_SCHEMA.names}
    for j, e, d, v in rows:
        for name, value in zip(
            cols, (j, e["qid"], e["project"], e["title"], e["kind"], d, v), strict=True
        ):
            cols[name].append(value)
    pq.write_table(
        pa.table(cols, schema=backfill.API_SCHEMA), folder / f"chunk-{first:07d}.parquet"
    )


def days(a, b):
    return [D(a) + timedelta(days=k) for k in range((D(b) - D(a)).days + 1)]


def test_refetched_days_replace_the_stored_ones_in_the_tables(tmp_path):
    calls, _ = plan_calls()
    plan = PLAN + calls
    rows = [(0, PLAN[0], d, 9) for d in days("2025-01-01", "2025-01-20")]
    rows += [(len(PLAN) + k, c, d, 4) for k, c in enumerate(calls) for d in days(c["span_start"], c["span_end"])]  # fmt: skip
    write_chunk(tmp_path, 0, [r for r in rows if r[0] == 0])
    write_chunk(tmp_path, len(PLAN), [r for r in rows if r[0] >= len(PLAN)])
    bank = tables.SeriesBank(START, FULL_END)
    bank.load(sorted(tmp_path.glob("chunk-*.parquet")), plan)
    assert bank.series[("Q1", "en.wikipedia")].tolist() == [9] * 4 + [4] * 6 + [9] * 10


# --- a store with a written refetch, the version guard ---------------------------------------


def store_with_refetch(tmp_path, n=7, sent=0):
    """Two earlier calls, then a written refetch of ``n`` calls, ``sent`` of them stored."""
    store = Store(tmp_path / "store", tmp_path / "raw")
    earlier = [entry("Q0"), entry("Q00")]
    backfill.append_jsonl(refetch.main_plan_path(store), earlier)
    backfill.append_jsonl(
        store.root / "api" / "status.jsonl",
        [{"plan_index": j, "status": "ok", "days": 1} for j in range(2)],
    )
    write_chunk(store.raw / "api", 0, [(j, e, D("2025-01-01"), 1) for j, e in enumerate(earlier)])
    backfill.write_json(store.root / "api" / "progress.json", {"next": 2})
    calls = [
        entry(f"Q{10 + k}", start="2025-01-05", end="2025-01-10", follow_up=True)
        | {"refetch": RULE.name}
        for k in range(n)
    ]
    refetch.write_plan(store, RULE, calls, refetch.counts(calls))
    if sent:
        backfill.append_jsonl(refetch.main_plan_path(store), calls[:sent])
        backfill.append_jsonl(
            store.root / "api" / "status.jsonl",
            [{"plan_index": 2 + k, "status": "no views", "days": 0} for k in range(sent)],
        )
        backfill.write_json(store.root / "api" / "progress.json", {"next": 2 + sent})
    return store


def test_a_plan_is_written_once(tmp_path):
    store = store_with_refetch(tmp_path)
    meta = refetch.read_meta(store, RULE.name)
    assert meta["release"] == "0.3.0" and meta["calls"] == 7
    with pytest.raises(refetch.Refused, match="was planned before"):
        refetch.write_plan(store, RULE, [], {})


def test_patch_versions_are_refused_once_a_refetch_call_is_stored(tmp_path):
    store = store_with_refetch(tmp_path)
    refetch.check_version(store, "0.2.3")  # planned, nothing sent: the weekly runs go on
    store = store_with_refetch(tmp_path / "b", sent=1)
    with pytest.raises(refetch.Refused) as refused:
        refetch.check_version(store, "0.2.3")
    message = str(refused.value)
    assert message.startswith("A refetch is in the store: build 0.3.0 by hand first.")
    assert "1 of its 7 calls" in message and "0.2.3 is refused" in message
    refetch.check_version(store, "0.3.0")  # building 0.3.0 ends the refusal
    refetch.check_version(store, "0.3.1")
    assert refetch.status(store) == [
        {"name": RULE.name, "release": "0.3.0", "planned": 7, "added_to_plan": 1, "stored": 1, "left": 6}
    ]  # fmt: skip
    (refetch.folder(store, RULE.name) / "meta.json").unlink()
    with pytest.raises(refetch.Refused, match="its record"):
        refetch.check_version(store, "0.3.0")


def test_the_version_step_and_the_build_refuse_on_the_command_line(tmp_path, capsys):
    store = store_with_refetch(tmp_path, sent=2)
    where = ["--store", str(store.root), "--raw", str(store.raw)]
    assert cli.main(["weekly", "next-version", "0.2.2", *where]) == 1
    out = capsys.readouterr()
    assert out.out == "" and "build 0.3.0 by hand first" in out.err
    assert cli.main(["weekly", "next-version", "0.3.0", *where]) == 0
    assert capsys.readouterr().out.strip() == "0.3.1"
    argv = ["release", "build", "--version", "0.2.3", "--store", str(store.root)]
    assert cli.main([*argv, "--tables", str(tmp_path / "t"), "--out", str(tmp_path / "p")]) == 2
    assert "build 0.3.0 by hand first" in capsys.readouterr().err
    assert not (tmp_path / "p").exists()
    assert cli.main(["refetch", "status", *where, "--version", "0.2.3"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["refetches"][0]["stored"] == 2 and "refused" in status["version"]["0.2.3"]


# --- the slices -------------------------------------------------------------------------------


class Clock:
    """A clock that moves ``step`` seconds with every request the fake server answers."""

    def __init__(self, at: datetime, step: float = 60.0) -> None:
        self.at, self.step = at, step

    def __call__(self) -> datetime:
        return self.at


def server(clock=None, after=None):
    def handler(method, url, params, headers):
        assert url.startswith("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/")
        if clock is not None:
            clock.at += timedelta(seconds=clock.step)
        if after is not None:
            after()
        return FakeResponse(200, {"items": [{"timestamp": "2025010600", "views": 3}]})

    return handler


NIGHT = datetime(2025, 1, 8, 4, 0, tzinfo=UTC)  # Tuesday 22:00 Central, after the windows
LATER = NIGHT + timedelta(days=1)


def slice_(make_client, store, clock=None, after=None, **kw):
    client, session = make_client(server(clock, after))
    args = {"max_calls": 100, "until": LATER, "chunk": 2, "say": lambda m: None}
    args["now"] = clock or (lambda: NIGHT)
    return refetch.run_slice(client, store, RULE.name, **(args | kw)), session


def test_slices_send_the_plan_in_order_and_resume(make_client, tmp_path):
    store = store_with_refetch(tmp_path)
    first, session = slice_(make_client, store, max_calls=3)
    assert (first["calls"], first["stopped"], first["stored"], first["left"]) == (
        3,
        "--max-calls",
        3,
        4,
    )
    assert first["added_not_sent"] == 0 and len(session.calls) == 3
    second, _ = slice_(make_client, store, max_calls=100)
    assert (second["calls"], second["stopped"], second["left"]) == (
        4,
        "every planned call is stored",
        0,
    )
    plan = backfill.read_jsonl(refetch.main_plan_path(store))
    planned = backfill.read_jsonl(refetch.folder(store, RULE.name) / "plan.jsonl")
    assert plan[2:] == planned  # in the written order, after the earlier calls
    assert backfill.check_api(store, plan, START, FULL_END)["problems"] == []
    slices = backfill.read_jsonl(refetch.folder(store, RULE.name) / "slices.jsonl")
    assert [s["calls"] for s in slices] == [3, 4]
    third, _ = slice_(make_client, store)
    assert (third["calls"], third["stopped"]) == (0, "every planned call is stored")


def test_a_slice_stops_between_calls_at_its_end_time_and_daily_waits(make_client, tmp_path):
    store = store_with_refetch(tmp_path)
    clock = Clock(NIGHT)
    out, _ = slice_(make_client, store, clock, until=NIGHT + timedelta(seconds=150))
    # Calls at 0, 60 and 120 s; the fourth would start at 180 s.
    assert (out["calls"], out["stopped"], out["stored"]) == (3, "the end time", 3)
    assert out["added_not_sent"] == 1  # the second batch of two was cut after one call
    plan = backfill.read_jsonl(refetch.main_plan_path(store))
    assert backfill.check_api(store, plan, START, FULL_END)["problems"] == []
    assert refetch.pending(store) == {"name": RULE.name, "calls": 1, "from": 5, "to": 6}
    with pytest.raises(daily.NeedsAHand, match="added to the plan and not sent"):
        daily.run_daily(None, store, D("2025-03-20"), START)  # type: ignore[arg-type]
    again, session = slice_(make_client, store, max_calls=1)
    assert (again["calls"], again["added_not_sent"]) == (1, 0)  # the left call goes first
    assert refetch.pending(store) is None and len(session.calls) == 1


def test_a_slice_stops_where_a_job_window_starts(make_client, tmp_path):
    store = store_with_refetch(tmp_path)
    monday = datetime(2025, 1, 6, 16, 28, tzinfo=UTC)  # 10:28 Central
    out, _ = slice_(make_client, store, Clock(monday))
    assert out["calls"] == 2
    assert out["stopped"] == "the weekly jobs' window (Monday 10:30 to 13:00 Central)"


@pytest.mark.parametrize(
    "at, window",
    [
        (datetime(2025, 1, 6, 17, 0, tzinfo=UTC), "Monday 10:30 to 13:00 Central"),
        (datetime(2025, 1, 7, 16, 15, tzinfo=UTC), "Tuesday 10:00 to 13:00 Central"),
        (datetime(2025, 7, 7, 15, 45, tzinfo=UTC), "Monday 10:30 to 13:00 Central"),  # CDT
        (datetime(2025, 1, 6, 19, 0, tzinfo=UTC), None),  # Monday 13:00
        (datetime(2025, 1, 8, 17, 0, tzinfo=UTC), None),  # a Wednesday
    ],
)
def test_job_windows(at, window):
    assert refetch.job_window(at) == window


def test_a_slice_refuses(make_client, tmp_path):
    store = store_with_refetch(tmp_path)
    monday = datetime(2025, 1, 6, 17, 0, tzinfo=UTC)
    with pytest.raises(refetch.Refused, match="weekly jobs' window"):
        slice_(make_client, store, lambda: monday)
    with pytest.raises(refetch.Refused, match="has passed"):
        slice_(make_client, store, until=NIGHT)
    with pytest.raises(refetch.Refused, match="no written plan"):
        refetch.run_slice(None, store, "other", max_calls=1, until=LATER, now=lambda: NIGHT)  # type: ignore[arg-type]
    # A call of another command not sent yet: that command finishes it first.
    backfill.append_jsonl(refetch.main_plan_path(store), [entry("Q99", start="2025-01-19", end="2025-01-20")])  # fmt: skip
    with pytest.raises(refetch.Refused, match="1 calls of another command"):
        slice_(make_client, store)


def test_a_stop_signal_ends_the_slice_after_the_call_under_way(make_client, tmp_path):
    store = store_with_refetch(tmp_path)
    sent = {"n": 0}

    def after():
        sent["n"] += 1
        if sent["n"] == 2:
            os.kill(os.getpid(), signal.SIGINT)

    with refetch.stop_on_signals() as flag:
        out, _ = slice_(make_client, store, after=after, stop=flag)
    assert (out["calls"], out["stopped"], out["stored"]) == (2, "a stop signal", 2)
    plan = backfill.read_jsonl(refetch.main_plan_path(store))
    assert backfill.check_api(store, plan, START, FULL_END)["problems"] == []


def test_the_run_command_refuses_while_another_command_holds_the_lock(
    private_lock, tmp_path, monkeypatch, capsys
):
    store = store_with_refetch(tmp_path)
    monkeypatch.setattr(refetch, "job_window", lambda now: None)
    argv = ["refetch", "run", "--store", str(store.root), "--raw", str(store.raw)]
    argv += [
        "--log",
        str(tmp_path / "usage.csv"),
        "--max-calls",
        "5",
        "--until",
        "2099-01-01T00:00",
    ]
    holder = lock.CommandLock(private_lock).acquire("daily", say=lambda m: None)
    try:
        with pytest.raises(SystemExit, match="'daily' .* is using Wikimedia"):
            cli.main(argv)
    finally:
        holder.release()
    with pytest.raises(SystemExit, match="at most 120"):
        cli.main([*argv, "--rate", "200"])


def test_the_plan_command_counts_without_writing(tmp_path, capsys):
    store = Store(tmp_path / "store", tmp_path / "raw")
    backfill.append_jsonl(refetch.main_plan_path(store), PLAN)
    backfill.append_jsonl(store.root / "api" / "status.jsonl", statuses())
    backfill.write_full_span_end(store, FULL_END)
    write_chunk(store.raw / "api", 0, [])
    write_chunk(store.raw / "api", 2, [])
    early, late = datetime(2026, 11, 14, tzinfo=UTC), datetime(2026, 11, 30, tzinfo=UTC)
    for name, t in (("chunk-0000000.parquet", early), ("chunk-0000002.parquet", late)):
        os.utime(store.raw / "api" / name, (t.timestamp(), t.timestamp()))
    files = sorted(p for p in tmp_path.rglob("*") if p.is_file())
    out = tmp_path / "counts.json"
    where = ["--store", str(store.root), "--raw", str(store.raw)]
    assert cli.main(["refetch", "plan", "--dry-run", *where, "--out", str(out)]) == 0
    stats = json.loads(capsys.readouterr().out)
    assert stats["written"] is None and json.loads(out.read_text()) == stats
    assert stats["chunks"] == {
        "written_before": 1,
        "written_after": 1,
        "last_before": "2026-11-14T00:00:00Z",
        "first_after": "2026-11-30T00:00:00Z",
    }
    # The invented days are in 2025, outside the rule's window: nothing is asked again.
    assert stats["calls"] == 0 and stats["rule"]["release"] == "0.3.0"
    assert {p for p in tmp_path.rglob("*") if p.is_file()} == {*files, out}  # nothing else
    assert cli.main(["refetch", "plan", *where]) == 0  # written once
    capsys.readouterr()
    assert cli.main(["refetch", "plan", *where]) == 2
    assert "was planned before" in capsys.readouterr().err


def test_the_run_command_paces_and_caps_its_client(private_lock, tmp_path, monkeypatch, capsys):
    from tests.conftest import FakeSession

    store = store_with_refetch(tmp_path, n=3)
    monkeypatch.setattr(refetch, "job_window", lambda now: None)
    made = {}
    real = refetch.WikimediaClient

    def client(log, budget, **kw):
        made.update(kw, caps=budget.caps, max_bytes=budget.max_bytes)
        return real(log, budget, session=FakeSession(server()), **kw)

    monkeypatch.setattr(refetch, "WikimediaClient", client)
    argv = ["refetch", "run", "--store", str(store.root), "--raw", str(store.raw)]
    argv += ["--log", str(tmp_path / "usage.csv"), "--max-calls", "2", "--rate", "120"]
    argv += ["--name", RULE.name]
    assert cli.main([*argv, "--until", "2099-01-01T00:00Z"]) == 0
    out = capsys.readouterr().out
    assert out.startswith(f"refetch {RULE.name}: 2 calls (0 errors, 0 with no views); 2 of 3")
    record = json.loads(out[out.index("{") :])
    assert (record["calls"], record["stored"], record["stopped"]) == (2, 2, "--max-calls")
    assert made["min_interval"] == 0.5 and made["shared"] is not None
    assert made["caps"] == {"analytics": 2, "action": 0, "wikidata": 0} and made["max_bytes"] == 0
    assert cli.main([*argv, "--until", "2000-01-01T00:00"]) == 2
    assert "has passed" in capsys.readouterr().err
