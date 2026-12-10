"""The shared Wikimedia lock: one request at a time, 0.35 s apart, across processes.

The fake server answers at once; no request leaves the machine.
"""

from __future__ import annotations

import itertools
import json
import subprocess
import sys
import textwrap
import time
from pathlib import Path

from newsattention import commands
from newsattention.client import (
    SHARED_GAP,
    SharedLock,
    UsageLog,
    WikimediaClient,
    default_shared_lock_file,
)
from tests.conftest import FakeResponse, FakeSession

REST = "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/x"


class Wall:
    def __init__(self, at: float = 1000.0) -> None:
        self.at = at
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.at

    def sleep(self, s: float) -> None:
        self.sleeps.append(round(s, 3))
        self.at += s


def test_the_default_file_and_the_environment(monkeypatch, tmp_path):
    assert default_shared_lock_file({"WIKIMEDIA_LOCK_FILE": str(tmp_path / "x")}) == tmp_path / "x"
    mac = default_shared_lock_file({}, "darwin")
    assert mac.parts[-4:] == ("Library", "Caches", "wikimedia-clients", "request.lock")
    assert default_shared_lock_file({"XDG_CACHE_HOME": str(tmp_path)}, "linux") == (
        tmp_path / "wikimedia-clients" / "request.lock"
    )
    assert default_shared_lock_file({}, "linux").parts[-3:] == (
        ".cache",
        "wikimedia-clients",
        "request.lock",
    )


def test_each_turn_waits_for_the_file_and_writes_start_plus_the_gap(tmp_path):
    wall = Wall()
    lock = SharedLock(tmp_path / "request.lock", sleep=wall.sleep, wall=wall)
    with lock.turn() as start:
        assert start == 1000.0  # an empty file: no wait
    assert (tmp_path / "request.lock").read_text() == f"{1000 + SHARED_GAP:.3f}"
    wall.at = 1000.1
    with lock.turn() as start:
        assert round(start, 3) == 1000.35 and wall.sleeps == [0.25]
        wall.at += 2.0  # a slow answer: the next one starts after it, not before
    assert (tmp_path / "request.lock").read_text() == "1002.350"
    (tmp_path / "request.lock").write_text("not a time")
    with lock.turn() as start:
        assert start == wall.at  # unreadable means no wait


def test_the_clients_own_pace_never_writes_a_longer_gap(tmp_path):
    wall = Wall()
    sleeps: list[float] = []
    # The pace's clock: before and after the first turn, then before (and after its own
    # wait) and after the second.
    ticks = iter([0.0, 0.0, 0.2, 1.0, 1.0])
    client = WikimediaClient(
        UsageLog(tmp_path / "log.csv"),
        session=FakeSession(lambda *a: FakeResponse(200, {"items": []})),
        sleep=sleeps.append,
        min_interval=1.0,  # 60 a minute, this client's own pace
        monotonic=lambda: next(ticks),
        shared=SharedLock(tmp_path / "request.lock", sleep=wall.sleep, wall=wall),
    )
    client.get_json(REST)
    assert (tmp_path / "request.lock").read_text() == f"{1000 + SHARED_GAP:.3f}"
    client.get_json(REST)
    assert sleeps == [0.8]  # its own pace, before the shared lock is taken
    assert wall.sleeps == [0.35]  # the shared gap only
    assert (tmp_path / "request.lock").read_text() == "1000.700"


def test_the_commands_client_takes_the_shared_lock(monkeypatch, tmp_path):
    monkeypatch.setenv("WIKIMEDIA_LOCK_FILE", str(tmp_path / "shared.lock"))
    args = commands.argparse.Namespace(
        func=commands.cmd_daily,
        wait=False,
        log=tmp_path / "usage.csv",
        since=None,
        cap_analytics=10,
        cap_mediawiki=10,
        cap_action=None,
        cap_wikidata=None,
        max_bytes=0,
        min_interval=0.8,
    )
    client = commands.make_client(args)
    assert client.shared is not None and client.shared.path == tmp_path / "shared.lock"


WORKER = textwrap.dedent(
    """
    import json, sys, time
    from pathlib import Path
    from newsattention.client import SharedLock, UsageLog, WikimediaClient

    lock_path, out, n, own, begin = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])
    spans = []

    class Session:
        def request(self, method, url, **kw):
            start = time.time()
            time.sleep(0.03)  # the answer takes a moment; no other request may run meanwhile
            spans.append((start, time.time()))
            class R:
                status_code = 200
                headers = {}
                content = b'{"items": []}'
                def json(self):
                    return {"items": []}
                def raise_for_status(self):
                    pass
            return R()

    client = WikimediaClient(UsageLog(out.with_suffix(".csv")), session=Session(), min_interval=own, shared=SharedLock(lock_path))
    while time.time() < begin:
        time.sleep(0.005)
    for _ in range(n):
        client.get_json("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/x")
    out.write_text(json.dumps(spans))
    """
)


def test_two_processes_share_one_request_at_a_time_and_the_gap(tmp_path):
    lock_path = tmp_path / "request.lock"
    begin = time.time() + 1.5  # both start together, after their interpreters are up
    runs = {"slow": (3, 1.5), "fast": (8, 0.0)}  # requests, own pace in seconds
    procs = {
        name: subprocess.Popen(
            [
                sys.executable,
                "-c",
                WORKER,
                str(lock_path),
                str(tmp_path / f"{name}.json"),
                str(n),
                str(own),
                str(begin),
            ]
        )
        for name, (n, own) in runs.items()
    }
    for p in procs.values():
        assert p.wait(timeout=60) == 0
    spans = {name: json.loads((tmp_path / f"{name}.json").read_text()) for name in runs}
    every = sorted(s for name in runs for s in spans[name])
    assert len(every) == 11
    for (a_start, a_end), (b_start, _) in itertools.pairwise(every):
        assert b_start >= a_end  # never two requests at once
        assert b_start - a_start >= SHARED_GAP - 0.01  # and 0.35 s apart, whoever sends
    slow = [s for s, _ in spans["slow"]]
    assert all(b - a >= 1.5 - 0.01 for a, b in itertools.pairwise(slow))  # its own pace
    fast = [s for s, _ in spans["fast"]]
    # The slow client's own pace is not written into the file: the fast one goes on at about
    # 0.35 s a request (8 requests in about 2.5 s), not 1.5 s after each slow request.
    assert fast[-1] - fast[0] < 4.0
    assert Path(lock_path).read_text().strip()  # the file holds the next allowed time
