"""The data paper's figures, from an invented release (and invented logs)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from newsattention import cli, paperfacts
from tests.test_access import build
from tests.test_release import TEXT1, TEXT2


@pytest.fixture
def pack(tmp_path: Path) -> Path:
    return build(tmp_path)


def test_figures_from_the_release_only(pack: Path):
    f = paperfacts.compute(pack)
    assert f["release"]["version"] == "0.2.0" and len(f["release"]["manifest_sha256"]) == 64
    assert f["1_coverage"]["events"] == 2 and f["1_tables"]["all"]["rows"] > 0
    assert f["1_layer"]["files"]["00_start_here_events.csv"]["rows"] == 2
    ev = f["2_events"]
    assert ev["by_month"] == {"2026-10": 2} and ev["headings"] == 2
    assert ev["by_year_and_heading"]["2026"] == {
        "Disasters and accidents": 1,
        "Politics and elections": 1,
    }
    links = f["3_links"]
    assert links["links_in_text"]["median"] == 1.0 and links["story_links"]["median"] == 0.5
    assert links["events_with_no_linked_item"] == 0 and links["link_rows"] == 3
    lang = f["4_languages"]
    assert lang["editions_per_event"]["median"] == 1.5
    assert lang["top10_editions_by_events"][0] == {"project": "en.wikipedia", "events": 2}
    a = f["5_attention_english"]
    assert a["english_event_pages"] == 3
    assert a["lift_day0"]["median"] == 3.0 and a["lift_day0"]["share_2_or_more"] == 1.0
    assert a["lift_day1"]["share_5_or_more"] == 0.0
    assert a["peak_day"] == {"with_a_peak": 3, "day0": 2, "day1": 1, "later": 0}
    assert a["half_life"]["censored"] == 1 and a["half_life"]["observed"]["median"] == 1.5
    assert a["event_highest_lift"]["median"] == 4.0
    assert a["event_highest_lift"]["events_reaching_2_or_more"] == 1
    assert a["median_lift_day0_by_year"] == {"2026": 3.0}
    c = f["6_countries"]
    assert c["from_2024_02_15"]["n"] == 2 and c["before_2024_02_15"]["n"] == 0
    assert c["events_with_a_published_country_row_on_day0"] == 1
    assert c["country_status_by_year"]["2026"]["appeared"] == {"rows": 1, "share": 0.5}
    assert "not_computed" in f["7_late_edits"] and "not_computed" in f["8_cost"]
    text = json.dumps(f)
    for words in (TEXT1, TEXT2, "Fakeland", "Nowhere", "Invented storm"):
        assert words not in text


def test_late_edits_and_cost_come_only_from_the_logs_given(pack: Path, tmp_path: Path):
    log = tmp_path / "revisions.jsonl"
    entries = [
        {"day": "2026-10-01", "kind": "first", "changed": False, "added": 9},
        {"day": "2026-10-01", "kind": "reread7", "changed": True, "added": 2, "removed": 1,
         "reworded": 3},
        {"day": "2026-10-02", "kind": "reread7", "changed": False},
        {"day": "2026-10-01", "kind": "reread30", "changed": True, "added": 0, "removed": 1,
         "reworded": 0},
    ]  # fmt: skip
    log.write_text("\n".join(json.dumps(e) for e in entries) + "\n\n")
    usage = tmp_path / "usage.csv"
    usage.write_text(
        "time,method,host,path,status,bytes\n"
        "2026-11-30T10:00:00Z,GET,wikimedia.org,/api/rest_v1/metrics/pageviews/x,200,100\n"
        "2026-11-30T14:00:00Z,GET,wikimedia.org,/api/rest_v1/metrics/pageviews/x,200,100\n"
        "2026-11-30T14:30:00Z,GET,analytics.wikimedia.org,/published/x.tsv,200,5000\n"
        "2026-11-30T14:40:00Z,GET,en.wikipedia.org,/w/api.php,429,0\n"
        "2026-11-30T14:45:00Z,GET,www.wikidata.org,/w/api.php,200,10\n"
        "2026-11-30T16:00:00Z,GET,wikimedia.org,/api/rest_v1/metrics/pageviews/x,200,100\n"
    )
    f = paperfacts.compute(pack, log, usage, "2026-11-30T14:00:00Z", "2026-11-30T15:00:00Z")
    edits = f["7_late_edits"]["by_kind"]
    assert edits["reread7"] == {
        "reads": 2, "days_with_a_new_revision": 1, "added": 2, "removed": 1, "reworded": 3,
    }  # fmt: skip
    assert edits["reread30"]["removed"] == 1 and "first" not in edits
    assert f["7_late_edits"]["id_changes_upper_bound"] == {"reread30": 0, "reread7": 1}
    assert "not in the release" in f["7_late_edits"]["source"]
    cost = f["8_cost"]
    assert cost["calls"] == Counter(analytics=1, country_files=1, action_api=1, wikidata=1)
    assert cost["bytes_all"] == 5110 and cost["minutes_first_to_last_request"] == 45.0
    assert cost["not_200"] == {"action_api 429": 1}


def test_the_command_writes_the_figures(pack: Path, tmp_path: Path, capsys):
    out = tmp_path / "facts" / "paper-facts.json"
    assert cli.main(["paper-facts", "--pack", str(pack), "--out", str(out)]) == 0
    assert json.loads(out.read_text())["1_coverage"]["events"] == 2
    assert "release 0.2.0: 2 events" in capsys.readouterr().out


def test_spread_fold_and_share():
    assert paperfacts.spread([]) == {"n": 0, "p10": None, "median": None, "p90": None, "mean": None}
    s = paperfacts.spread([1, 2, 3, 4, None])
    assert s["n"] == 4 and s["median"] == 2.5 and s["p10"] == 1.3
    counts = Counter({f"h{i:02d}": 100 - i for i in range(20)})
    kept = paperfacts.fold(counts)
    assert len(kept) == paperfacts.MAX_HEADINGS and kept[0] == "h00"
    assert paperfacts.fold(Counter(a=1, b=2)) == ["a", "b"]
    assert paperfacts.share(1, 0) is None and paperfacts.share(1, 4) == 0.25
    assert paperfacts.family("example.org", "/x") == "other"
