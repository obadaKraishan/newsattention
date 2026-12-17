"""The weekly update's own steps on invented stores and logs; nothing touches the network."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from newsattention import backfill, cli, daily, weekly

LOG = (
    "time,method,host,path,status,bytes\n"
    "2026-11-30T23:59:59.000Z,GET,en.wikipedia.org,/w/api.php,200,7\n"
    "2026-12-07T16:41:00.000Z,GET,en.wikipedia.org,/w/api.php,200,10\n"
    "2026-12-07T16:42:00.500Z,GET,wikimedia.org,/api/rest_v1/metrics/pageviews/per-article/x,200,20\n"
    "2026-12-07T16:43:00.000Z,GET,wikimedia.org,/api/rest_v1/metrics/pageviews/per-article/y,429,0\n"
    "2026-12-07T16:44:00.000Z,GET,analytics.wikimedia.org,/published/datasets/x.tsv,200,1000\n"
)
SINCE = "2026-12-07T16:41:00.000Z"


def store_with(tmp_path: Path, rows: list[dict]) -> backfill.Store:
    store = backfill.Store(tmp_path / "store", tmp_path / "raw")
    store.coverage.parent.mkdir(parents=True)
    store.coverage.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return store


def test_next_version_is_the_next_patch():
    assert weekly.next_version("0.2.0") == "0.2.1"
    assert weekly.next_version("0.2.9") == "0.2.10"
    with pytest.raises(ValueError, match="not MAJOR.MINOR.PATCH"):
        weekly.next_version("0.2")


def test_missing_country_files_asked_again_and_no_longer(tmp_path: Path):
    store = store_with(
        tmp_path,
        [
            {"day": "2026-11-08", "status": "missing", "reason": "empty file", "bytes": 0},
            {"day": "2026-11-21", "status": "missing", "reason": "HTTP 404"},
            {"day": "2026-11-21", "status": "on_disk", "bytes": 17},
            {"day": "2026-11-29", "status": "missing", "reason": "HTTP 404"},
            {"day": "2026-11-30", "status": "on_disk", "bytes": 18},
        ],
    )
    out = weekly.missing_country_files(store, date(2026, 12, 7))
    # the daily run of 2026-12-07 asks for 2026-11-22 on (14 days before its day, 2026-12-06)
    assert daily.RETRY_MISSING_DAYS == 14
    assert out == {"asked_again": ["2026-11-29"], "no_longer_asked": ["2026-11-08"]}


def test_usage_since_counts_by_kind_and_status(tmp_path: Path):
    log = tmp_path / "usage.csv"
    log.write_text(LOG)
    u = weekly.usage_since(log, SINCE)
    assert u["requests"] == 4 and u["bytes"] == 1030
    assert u["by_kind"] == {"action": 1, "analytics": 2, "files": 1}
    assert u["by_status"] == {"200": 3, "429": 1}
    assert u["first"] == SINCE and u["last"].startswith("2026-12-07T16:44")


def test_the_summary_in_counts_only(tmp_path: Path, capsys):
    log = tmp_path / "usage.csv"
    log.write_text(LOG)
    store_with(tmp_path, [{"day": "2026-11-08", "status": "missing", "bytes": 0}])
    d = tmp_path / "daily.json"
    d.write_text(
        json.dumps(
            {
                "day": "2026-12-06",
                "portal": {"read": 7, "missing": 0, "from": "2026-11-30"},
                "reread": {"due": 6, "changed": 2, "added": 3, "removed": 1, "reworded": 0},
                "api": {"planned": 900, "calls": 900, "errors": 0},
            }
        )
    )
    c = tmp_path / "compare.json"
    c.write_text(
        json.dumps(
            {
                "new": [{"path": "a", "bytes": 1}],
                "changed": [{"path": "b", "bytes": 2_000_000}],
                "unchanged": 330,
                "removed": [],
                "upload_files": 2,
                "upload_bytes": 2_000_001,
                "pack_bytes": 1_000_000_000,
            }
        )
    )
    out = tmp_path / "weekly" / "summary.json"
    args = ["weekly", "summary", "--version", "0.2.2", "--previous", "0.2.1", "--since", SINCE]
    args += ["--log", str(log), "--daily", str(d), "--compare", str(c)]
    args += ["--store", str(tmp_path / "store"), "--raw", str(tmp_path / "raw")]
    args += ["--today", "2026-12-07", "--out", str(out)]
    assert cli.main(args) == 0
    printed = capsys.readouterr().out
    assert "weekly 0.2.2 after 0.2.1: 4 requests (action 1, analytics 2, files 1)" in printed
    assert "7 portal days read from 2026-11-30 to 2026-12-06; re-reads: 6 due, 2 changed" in printed
    assert "1 no longer asked for (2026-11-08)" in printed
    assert "1 new, 1 changed, 330 unchanged, 0 removed; to upload 2 files, 2.0 MB" in printed
    s = json.loads(out.read_text())
    assert s["files"]["upload_files"] == 2 and s["rereads"]["changed"] == 2
    # without the daily and compare files: the requests and the missing files only
    assert cli.main([a for a in args if a not in (str(d), str(c), "--daily", "--compare")]) == 0
    assert "days:" not in capsys.readouterr().out
    # a run made before the Analytics API published its last day says so
    early = json.loads(d.read_text())
    early["api"]["unpublished"] = {"published_through": "2026-12-05"}
    d.write_text(json.dumps(early))
    assert cli.main(args) == 0
    assert "published only up to 2026-12-05" in capsys.readouterr().out
    assert json.loads(out.read_text())["api"]["published_through"] == "2026-12-05"


def test_next_version_and_missing_on_the_command_line(tmp_path: Path, capsys):
    # A store of its own: the default one may hold a refetch, which refuses a patch version.
    where = ["--store", str(tmp_path / "store"), "--raw", str(tmp_path)]
    assert cli.main(["weekly", "next-version", "0.2.1", *where]) == 0
    assert capsys.readouterr().out.strip() == "0.2.2"
    store_with(tmp_path, [{"day": "2026-12-01", "status": "missing", "bytes": 0}])
    assert cli.main(["weekly", "missing", *where, "--today", "2026-12-07"]) == 0
    assert json.loads(capsys.readouterr().out)["asked_again"] == ["2026-12-01"]
