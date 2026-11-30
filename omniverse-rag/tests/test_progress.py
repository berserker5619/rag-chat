"""Tests for the real-time ProgressTracker and SSE status endpoints."""

import json
import urllib.request

from progress_ui import ProgressTracker


def test_progress_tracker_counts_and_snapshot():
    t = ProgressTracker("scrape", "starwars", total=10, web=False)
    t.update(completed_delta=2, chunks_delta=5, continuity="canon",
             current="Luke Skywalker", log_msg="Luke Skywalker (+5 chunks)")
    t.update(completed_delta=1, chunks_delta=3, continuity="legends",
             current="Thrawn/Legends", log_msg="Thrawn/Legends (+3 chunks)")
    t.update(completed_delta=1, error=True, log_tag="error", log_msg="Batch failed")

    snap = t.snapshot()
    assert snap["completed"] == 4
    assert snap["total"] == 10
    assert snap["chunks"] == 8
    assert snap["errors"] == 1
    assert snap["continuities"] == {"canon": 5, "legends": 3}
    assert len(snap["recent"]) == 3
    assert snap["status"] == "running"

    t.finish("Done")
    assert t.snapshot()["status"] == "done"


def test_progress_tracker_web_status_endpoint():
    t = ProgressTracker("scrape", "marvel", total=4, web=True, port=0)
    try:
        # port=0 lets OS pick an ephemeral free port
        assert t._server is not None
        port = t._server.server_address[1]
        t.update(completed_delta=2, chunks_delta=6, continuity="earth-616", current="Spider-Man")

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/status", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert data["universe"] == "marvel"
        assert data["completed"] == 2
        assert data["chunks"] == 6
        assert data["continuities"] == {"earth-616": 6}
    finally:
        t.close()
