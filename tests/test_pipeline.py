import json
from pathlib import Path

import pytest

from presale_tracker import analysis as A
from presale_tracker import cli, db
from presale_tracker.fetch import PoliteClient, WriteAttempted
from presale_tracker.models import SeatSnapshot, Showing

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture()
def run(tmp_path, monkeypatch):
    monkeypatch.setenv("FIXTURE_DIR", str(FIX))
    dbp = tmp_path / "t.sqlite"
    base = ["--db", str(dbp), "--interval", "0"]
    assert cli.main(base + ["discover", "--theaters", str(FIX / "theaters.csv")]) == 0
    assert cli.main(base + ["snapshot"]) == 0
    return dbp, base, tmp_path


def test_discover_keeps_only_opening_weekend(run):
    dbp, _, _ = run
    ids = {s.showing_id for s in db.load_showings(db.connect(dbp))}
    assert ids == {"T1-AD-1", "T1-AD-2", "T1-DU-1", "T2-AD-1"}  # 25 Dec show dropped


def test_matched_theaters_excludes_single_film_sites(run):
    dbp, _, _ = run
    df = A.latest(A.load_frame(db.connect(dbp)))
    m = A.matched_theaters(df)
    assert set(m["theater_id"]) == {"T1"}


def test_head_to_head_numbers(run):
    dbp, _, _ = run
    m = A.matched_theaters(A.latest(A.load_frame(db.connect(dbp))))
    h = A.head_to_head(m).iloc[0]
    assert h["seats_sold__avengers-doomsday"] == 340
    assert h["seats_sold__dune-part-three"] == 200
    assert h["seats_sold_ratio"] == 1.7
    assert h["sell_through_pct__avengers-doomsday"] == 68.0
    assert h["sell_through_pct__dune-part-three"] == 50.0
    assert h["sell_through_gap_pts"] == 18.0


def test_report_writes_files(run):
    _, base, tmp = run
    out = tmp / "rep"
    assert cli.main(base + ["report", "--out", str(out)]) == 0
    assert (out / "daily_gap.csv").exists()
    assert (out / "sell_through_by_day.png").exists()
    assert json.loads((out / "summary.json").read_text())["matched_theaters"] == 1


def test_client_refuses_writes_and_hold_urls():
    c = PoliteClient(proxy_url="", min_interval=0)
    with pytest.raises(WriteAttempted):
        c.request("POST", "https://example.com/seats")
    with pytest.raises(WriteAttempted):
        c.get("https://example.com/api/seat-hold/123")
    with pytest.raises(WriteAttempted):
        c.get("https://example.com/checkout/seats")


def test_snapshot_validation():
    s = Showing("x", "t", "dune-part-three", "1", "2026-12-18T19:00", "imax")
    with pytest.raises(ValueError):
        SeatSnapshot(s, "2026-12-01T00:00:00+00:00", seats_total=10, seats_sold=11)


def test_plan_runs(run, capsys):
    _, base, _ = run
    assert cli.main(base + ["plan"]) == 0
    assert "seat-map requests per snapshot run: 4" in capsys.readouterr().out
