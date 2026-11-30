"""AMC parser tests. Fixtures are synthetic but follow the structure of the
real pages checked on 27 Nov 2026 (Next.js flight chunks, HTML-escaped body)."""
from datetime import date
from pathlib import Path

import pytest

from presale_tracker.chains.amc import (
    AMC, AMCPageError, film_for_slug, normalise_format, parse_seat_page, parse_theater_page,
)
from presale_tracker.fetch import PoliteClient
from presale_tracker.models import Showing, Theater

FIX = Path(__file__).parent / "fixtures" / "amc"
TH = Theater("amc", "new-york-city/amc-example-16", "AMC Example 16", "New York", "US")


def test_theater_page_keeps_only_tracked_films():
    shows = parse_theater_page((FIX / "theater_page.html").read_text(), TH, date(2026, 12, 18))
    got = {(s.showing_id, s.film, s.fmt, s.starts_at) for s in shows}
    assert got == {
        ("1001", "dune-part-three", "imax-70mm", "2026-12-18T19:30"),
        ("1002", "dune-part-three", "standard", "2026-12-18T20:00"),
        ("2001", "avengers-doomsday", "standard", "2026-12-18T20:15"),
        ("2002", "avengers-doomsday", "dolbycinemaatamcprime", "2026-12-18T02:00"),
    }  # fan event and other films dropped; 2am show stays on the page's business date


def test_seat_page_counts():
    s = Showing("amc", TH.theater_id, "avengers-doomsday", "2001", "2026-12-18T20:15", "standard")
    snap = parse_seat_page((FIX / "seat_page.html").read_text(), s, captured_at="2026-12-01T06:00:00+00:00")
    assert snap.seats_total == 10          # NotASeat excluded
    assert snap.seats_sold == 7            # 6 standard + 1 companion taken
    assert snap.price_min == snap.price_max == 25.49   # adult price
    assert snap.extra["by_type"]["Wheelchair"] == [1, 0]


def test_queue_or_block_page_raises():
    s = Showing("amc", TH.theater_id, "avengers-doomsday", "2001", "2026-12-18T20:15", "standard")
    with pytest.raises(AMCPageError):
        parse_seat_page((FIX / "queue_page.html").read_text(), s)


@pytest.mark.parametrize("code,expected", [
    ("laseratamc", "standard"), ("imax70mm", "imax-70mm"), ("imaxwithlaseratamc", "imax"),
    ("dolbycinemaatamcprime", "dolbycinemaatamcprime"),
])
def test_formats(code, expected):
    assert normalise_format(code) == expected


def test_film_slugs():
    assert film_for_slug("avengers-doomsday-70533") == "avengers-doomsday"
    assert film_for_slug("dune-part-three-77032") == "dune-part-three"
    assert film_for_slug("dune-part-three-insider-screening-80000") is None
    assert film_for_slug("the-debut-84449") is None


def test_urls_are_read_only_safe():
    ad = AMC(PoliteClient(proxy_url="", scrapeops_api_key="", min_interval=0))
    url = ad.theater_url(TH, date(2026, 12, 18))
    assert url == ("https://www.amctheatres.com/movie-theatres/new-york-city/amc-example-16"
                   "/showtimes/all/2026-12-18/amc-example-16/all")


def test_scrapeops_wrapping():
    c = PoliteClient(scrapeops_api_key="KEY", scrapeops_params={"residential": "true"}, min_interval=0)
    target, params = c._build("https://www.amctheatres.com/showtimes/1/seats", "us")
    assert target == "https://proxy.scrapeops.io/v1/"
    assert params == {"api_key": "KEY", "url": "https://www.amctheatres.com/showtimes/1/seats",
                      "residential": "true", "country": "us"}


class _Resp:
    def __init__(self, text):
        self.text, self.status_code = text, 200

    def raise_for_status(self):
        pass


def test_cli_end_to_end_with_amc(tmp_path, monkeypatch):
    from presale_tracker import cli
    theater_page = (FIX / "theater_page.html").read_text()
    seat_page = (FIX / "seat_page.html").read_text()
    calls = []

    def fake_get(self, url, country=None, **kw):
        calls.append((url, country))
        return _Resp(seat_page if url.endswith("/seats") else theater_page)

    monkeypatch.setattr(PoliteClient, "get", fake_get)
    csv = tmp_path / "t.csv"
    csv.write_text("chain,theater_id,name,city,country\namc,new-york-city/amc-example-16,AMC Example 16,New York,US\n")
    base = ["--db", str(tmp_path / "db.sqlite"), "--interval", "0"]
    assert cli.main(base + ["discover", "--theaters", str(csv)]) == 0
    assert cli.main(base + ["snapshot"]) == 0
    assert cli.main(base + ["report", "--out", str(tmp_path / "rep")]) == 0
    assert all(c == "us" for _, c in calls)
    assert sum(u.endswith("/seats") for u, _ in calls) == 4   # 4 tracked showings, 1 seat map each
    assert (tmp_path / "rep" / "overall_matched.csv").exists()
