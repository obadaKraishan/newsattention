"""The day check on invented runs: did the asked day come back for every call, none or some?"""

from __future__ import annotations

import hashlib
from datetime import date, timedelta

import pyarrow as pa
import pyarrow.parquet as pq

from newsattention import backfill
from newsattention.backfill import Store

DAY = date(2025, 3, 19)
ALL = (0, 1, 2)  # rows for the day, the day before and two days before
NO_DAY = (1, 2)  # read the two days before, not the day


def make_run(tmp_path, calls, first=0, span_end=DAY, chunk=7):
    """A store whose calls ``first``, ``first + 1``, ... each hold rows ``calls[k]`` days back.

    Returns the store and the plan (calls before ``first`` are an earlier run's).
    """
    store = Store(tmp_path / "store", tmp_path / "raw")
    folder = store.raw / "api"
    folder.mkdir(parents=True, exist_ok=True)
    plan = [{"qid": "Q0", "project": "en.wikipedia", "kind": "current"} for _ in range(first)]
    for k in range(0, len(calls), chunk):
        cols = {name: [] for name in backfill.API_SCHEMA.names}
        for offset, days_back in enumerate(calls[k : k + chunk]):
            j = first + k + offset
            for back in days_back:
                row = (j, f"Q{j}", "en.wikipedia", f"T{j}", "current", DAY - timedelta(back), 5)
                for name, value in zip(cols, row, strict=True):
                    cols[name].append(value)
        pq.write_table(
            pa.table(cols, schema=backfill.API_SCHEMA), folder / f"chunk-{first + k:07d}.parquet"
        )
    for j in range(first, first + len(calls)):
        plan.append({"qid": f"Q{j}", "project": "en.wikipedia", "kind": "current"})
        if span_end is not None:
            plan[-1]["span_end"] = span_end.isoformat()
    return store, plan


def check(store, plan, first=0):
    return backfill.day_check(store, plan, first, len(plan), DAY)


def test_every_call_returned_the_day(tmp_path):
    store, plan = make_run(tmp_path, [ALL] * 40, first=3)
    got = check(store, plan, first=3)
    assert got["verdict"] == "every" and got["failed"] == []
    assert (got["calls"], got["calls_with_the_day"], got["first_call_with_the_day"]) == (40, 40, 3)
    assert (got["calls_with_views_the_day_before"], got["of_them_with_the_day"]) == (40, 40)
    assert (got["share"], got["share_a_day_back"]) == (1.0, 1.0)
    assert got["longest_streak_without_the_day"] == 0
    assert (got["day"], got["plan_from"], got["plan_to"]) == ("2025-03-19", 3, 43)


def test_no_call_returned_the_day(tmp_path):
    store, plan = make_run(tmp_path, [NO_DAY] * 40)
    got = check(store, plan)
    assert got["verdict"] == "none" and got["failed"] == []
    assert (got["calls_with_the_day"], got["first_call_with_the_day"]) == (0, None)
    assert (got["share"], got["longest_streak_without_the_day"]) == (0.0, 40)


def test_a_run_that_started_before_the_day_was_published(tmp_path):
    store, plan = make_run(tmp_path, [NO_DAY] * 15 + [ALL] * 25)
    got = check(store, plan)
    assert got["verdict"] == "some"
    assert "calls in a row without the day" in got["failed"]
    assert "the whole run" in got["failed"] and "tenth 1" not in got["failed"]  # 4 calls a tenth
    assert (got["first_call_with_the_day"], got["longest_streak_without_the_day"]) == (15, 15)
    assert (got["of_them_with_the_day"], got["share"]) == (25, 0.625)


def test_eleven_calls_in_a_row_are_caught_and_ten_are_not(tmp_path):
    # Tenths of 150 calls: ten or eleven calls without the day are under a tenth's margin.
    store, plan = make_run(tmp_path / "a", [NO_DAY] * 10 + [ALL] * 1490, chunk=250)
    assert check(store, plan)["verdict"] == "every"
    store, plan = make_run(tmp_path / "b", [NO_DAY] * 11 + [ALL] * 1489, chunk=250)
    got = check(store, plan)
    assert (got["verdict"], got["failed"]) == ("some", ["calls in a row without the day"])
    # In a short run the same ten calls are a quarter of the first tenth.
    store, plan = make_run(tmp_path / "c", [NO_DAY] * 10 + [ALL] * 390, chunk=250)
    assert check(store, plan)["failed"] == ["tenth 1"]


def test_a_tenth_that_returned_the_day_too_rarely(tmp_path):
    # The first tenth (20 calls) lacks the day every third call: no long streak, a low share.
    first_tenth = [NO_DAY if k % 3 == 0 else ALL for k in range(20)]
    store, plan = make_run(tmp_path, first_tenth + [ALL] * 180)
    got = check(store, plan)
    assert (got["verdict"], got["failed"]) == ("some", ["tenth 1"])
    assert got["longest_streak_without_the_day"] == 1
    low = got["lowest_tenth"]
    assert (low["tenth"], low["share"], low["share_a_day_back"], low["under"]) == (
        1,
        0.65,
        1.0,
        0.35,
    )


def test_a_sparse_last_tenth_passes(tmp_path):
    # Pages with little traffic skip days: the last tenth misses the day as often as the day
    # before, so it is judged against its own share one day back.
    tail = [ALL] * 36 + [NO_DAY, (0, 2), ALL, NO_DAY]
    store, plan = make_run(tmp_path, [ALL] * 360 + tail, chunk=250)
    got = check(store, plan)
    assert got["verdict"] == "every"
    low = got["lowest_tenth"]
    assert (low["tenth"], low["calls_with_views_the_day_before"]) == (10, 39)
    assert (low["of_them_with_the_day"], low["share_a_day_back"]) == (37, 0.975)
    assert got["longest_streak_without_the_day"] == 1
    # A tenth with fewer than 20 calls with views the day before is not judged by its share.
    store, plan = make_run(tmp_path / "b", [ALL] * 181 + [NO_DAY, ALL] * 9 + [(0, 2)], chunk=250)
    got = check(store, plan)
    assert (got["verdict"], got["lowest_tenth"]["tenth"]) == ("every", 1)


def test_a_small_run_is_judged_by_the_streak_alone(tmp_path):
    store, plan = make_run(tmp_path / "a", [ALL, NO_DAY, ALL, ALL, NO_DAY])
    got = check(store, plan)
    assert (got["verdict"], got["share"], got["lowest_tenth"]) == ("every", 0.6, None)
    store, plan = make_run(tmp_path / "b", [NO_DAY] * 11 + [ALL])
    assert check(store, plan)["failed"] == ["calls in a row without the day"]


def test_calls_that_asked_through_another_day_are_left_out(tmp_path):
    earlier = DAY - timedelta(days=5)
    store, plan = make_run(tmp_path, [NO_DAY] * 12 + [ALL] * 30)
    for entry in plan[:12]:
        entry["span_end"] = earlier.isoformat()  # leftovers of a run that asked through then
    got = check(store, plan)
    assert (got["verdict"], got["calls"], got["first_call_with_the_day"]) == ("every", 30, 12)
    # A call with no span of its own asked through the run's day.
    store, plan = make_run(tmp_path / "b", [ALL] * 3, span_end=None)
    assert check(store, plan)["calls"] == 3


def test_no_call_asked_through_the_day(tmp_path):
    store, plan = make_run(tmp_path, [ALL] * 3)
    assert backfill.day_check(store, plan, 3, 3, DAY)["verdict"] == "no calls"
    # No raw folder at all (a store with no call yet).
    empty = Store(tmp_path / "empty", tmp_path / "empty-raw")
    assert backfill.day_check(empty, [], 0, 0, DAY)["verdict"] == "no calls"


def test_a_call_without_any_row_counts_for_nothing(tmp_path):
    # A page with no views in the days asked answers 404: no row, so nothing to compare.
    store, plan = make_run(tmp_path, [(), ALL, (), ALL])
    got = check(store, plan)
    assert (got["verdict"], got["calls"], got["calls_with_views_the_day_before"]) == ("every", 4, 2)


def test_the_check_writes_nothing(tmp_path):
    store, plan = make_run(tmp_path, [NO_DAY] * 15 + [ALL] * 25)

    def fingerprint():
        files = sorted(p for p in tmp_path.rglob("*") if p.is_file())
        return [(str(p), hashlib.sha256(p.read_bytes()).hexdigest()) for p in files]

    before = fingerprint()
    assert check(store, plan)["verdict"] == "some"
    assert fingerprint() == before
    assert not backfill.unpublished_path(store).exists()
