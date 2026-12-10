"""The series bank reads calls in plan order: a later call through an old title replaces the
days it asked for, and an answer with no views clears the days of a follow-up. Invented data."""

from __future__ import annotations

from datetime import date, timedelta

import pyarrow as pa
import pyarrow.parquet as pq

from newsattention import backfill, tables

D = date.fromisoformat


def entry(qid, kind="current", title=None, start=None, end=None, **kw):
    e = {"qid": qid, "project": "en.wikipedia", "title": title or f"T{qid}", "page_id": 1}
    e |= {"rank": 0, "kind": kind}
    if start:
        e |= {"span_start": start, "span_end": end}
    return e | kw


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


def test_two_old_title_calls_over_the_same_days_count_once(tmp_path):
    plan = [
        entry("Q1", title="New"),
        entry("Q1", "old_title", "Old", "2025-01-01", "2025-01-04"),
        entry("Q1", "old_title", "Old", "2025-01-02", "2025-01-04"),  # planned twice, overlapping
        entry("Q1", "old_title", "Old", "2025-01-07", "2025-01-08"),  # back to Old later: kept
    ]
    rows = [(0, plan[0], d, 10) for d in days("2025-01-01", "2025-01-10")]
    rows += [(1, plan[1], d, 100) for d in days("2025-01-01", "2025-01-04")]
    rows += [(2, plan[2], d, 70) for d in days("2025-01-02", "2025-01-04")]
    rows += [(3, plan[3], d, 5) for d in days("2025-01-07", "2025-01-08")]
    write_chunk(tmp_path, 0, rows)
    bank = tables.SeriesBank(D("2025-01-01"), D("2025-01-10"))
    bank.load([tmp_path / "chunk-0000000.parquet"], plan)
    # Day 1 from the first call, 2 to 4 from the later one (once, not 170); 7 and 8 from the
    # third. The last old-title day is the 8th: the current title counts from that day on.
    assert bank.series[("Q1", "en.wikipedia")].tolist() == [100, 70, 70, 70, 0, 0, 5, 15, 10, 10]
    assert bank.joined == {("Q1", "en.wikipedia")}


def test_an_answer_with_no_views_clears_the_days_of_a_follow_up(tmp_path):
    plan = [
        entry("Q1"),
        entry("Q1", "redirect", "Via", "2025-01-01", "2025-01-10"),
        entry("Q1", "old_title", "Was", "2025-01-01", "2025-01-03"),
        entry("Q1", start="2025-01-05", end="2025-01-06", follow_up=True),  # no views
        entry("Q1", "redirect", "Via", "2025-01-02", "2025-01-03"),  # no views
        entry("Q1", "old_title", "Was", "2025-01-02", "2025-01-02"),  # no views
        entry("Q2", start="2025-01-01", end="2025-01-10"),  # a first call with no views
        entry("Q1", "redirect", "Never", "2025-01-01", "2025-01-10"),  # first, no views
    ]
    rows = [(0, plan[0], d, 10) for d in days("2025-01-01", "2025-01-10")]
    rows += [(1, plan[1], d, 1) for d in days("2025-01-01", "2025-01-10")]
    rows += [(2, plan[2], d, 50) for d in days("2025-01-01", "2025-01-03")]
    write_chunk(tmp_path, 0, rows)
    write_chunk(tmp_path, 3, [])
    status = [{"plan_index": j, "status": "no views" if j >= 3 else "ok"} for j in range(len(plan))]
    status[1] = {"plan_index": 1, "status": "no views"}  # ignored: call 1 has rows
    status.append({"plan_index": 0, "status": "no views"})
    status.append({"plan_index": 0, "status": "ok"})  # the last line of an index counts
    bank = tables.SeriesBank(D("2025-01-01"), D("2025-01-10"))
    bank.load(sorted(tmp_path.glob("chunk-*.parquet")), plan, statuses=status)
    got = bank.series[("Q1", "en.wikipedia")].tolist()
    # Old title "Was" up to the 3rd (the 2nd cleared), current title from the 3rd, its 5th and
    # 6th cleared; "Via" on every day but the 2nd and 3rd.
    assert got == [51, 0, 50 + 10, 11, 0 + 1, 0 + 1, 11, 11, 11, 11]
    assert ("Q2", "en.wikipedia") not in bank.series  # a first call with no views adds nothing
    # Without the status lines the answers with no views are not seen (the earlier behavior).
    before = tables.SeriesBank(D("2025-01-01"), D("2025-01-10"))
    before.load(sorted(tmp_path.glob("chunk-*.parquet")), plan)
    assert before.series[("Q1", "en.wikipedia")].tolist() == [51, 51, 61, 11] + [11] * 6
