"""Command line entry point.

  presale-tracker discover  --theaters config/theaters.csv
  presale-tracker snapshot  [--chain amc]
  presale-tracker report    --out reports/2026-12-01
"""
from __future__ import annotations

import argparse
import csv
import dataclasses
import logging
import re
import sys
from datetime import date, timedelta
from pathlib import Path

from . import analysis, db, report
from .chains import get_adapter
from .fetch import PoliteClient
from .models import Theater

log = logging.getLogger("presale_tracker")

OPENING_WEEKEND = [date(2026, 12, 17) + timedelta(days=i) for i in range(4)]  # Thu 17 - Sun 20 Dec


def read_theaters(path: str | Path) -> list[Theater]:
    with open(path, newline="") as f:
        return [Theater(r["chain"], r["theater_id"], r["name"], r["city"], r["country"])
                for r in csv.DictReader(f) if not r["chain"].startswith("#")]


def cmd_discover(args) -> int:
    conn = db.connect(args.db)
    theaters = read_theaters(args.theaters)
    if args.chain:
        theaters = [t for t in theaters if t.chain == args.chain]
    db.upsert_theaters(conn, theaters)
    total = 0
    with PoliteClient(min_interval=args.interval) as client:
        adapters = {}
        for t in theaters:
            ad = adapters.setdefault(t.chain, get_adapter(t.chain, client))
            try:
                shows = ad.list_showings(t, OPENING_WEEKEND)
            except NotImplementedError as e:
                log.warning("%s", e)
                continue
            except Exception as e:  # keep going; one theater failing shouldn't stop the run
                log.error("%s/%s: %s", t.chain, t.theater_id, e)
                continue
            total += db.upsert_showings(conn, shows)
            log.info("%s %s: %d showings", t.chain, t.name, len(shows))
    log.info("discovered %d showings", total)
    return 0


def cmd_snapshot(args) -> int:
    conn = db.connect(args.db)
    shows = db.load_showings(conn, args.chain)
    if args.limit:
        shows = shows[: args.limit]
    ok = fail = sold_out = no_capacity = 0
    with PoliteClient(min_interval=args.interval) as client:
        adapters = {}
        for s in shows:
            ad = adapters.setdefault(s.chain, get_adapter(s.chain, client))
            try:
                snap = fill_sold_out_capacity(conn, ad.seat_snapshot(s))
                db.insert_snapshot(conn, snap)
                ok += 1
                if snap.sold_out:
                    sold_out += 1
                    if snap.seats_total is None:
                        no_capacity += 1
                        log.warning("%s/%s: sold out, capacity unknown (no earlier snapshot)",
                                    s.chain, s.showing_id)
            except Exception as e:
                fail += 1
                log.error("%s/%s: %s", s.chain, s.showing_id, e)
    log.info("snapshots: %d ok (%d sold out, %d of those with unknown capacity), %d failed",
             ok, sold_out, no_capacity, fail)
    return 0 if ok or not shows else 1


def fill_sold_out_capacity(conn, snap):
    """A sold-out page usually has no seat map. Use the showing's capacity from
    its last snapshot so it counts as 100% sold rather than dropping out."""
    if not snap.sold_out or snap.seats_total is not None:
        return snap
    cap = db.last_capacity(conn, snap.showing.chain, snap.showing.showing_id)
    if cap is None:
        return snap
    return dataclasses.replace(snap, seats_total=cap, seats_sold=cap,
                               extra={**snap.extra, "capacity_source": "last_snapshot"})


def cmd_plan(args) -> int:
    """Estimate one daily snapshot run from the showings already discovered."""
    from collections import Counter
    conn = db.connect(args.db)
    shows = db.load_showings(conn, args.chain)
    if not shows:
        print("no showings yet: run `discover` first")
        return 1
    by_chain = Counter(s.chain for s in shows)
    by_film = Counter((s.chain, s.film) for s in shows)
    theaters = len({(s.chain, s.theater_id) for s in shows})
    total = len(shows)
    print(f"theaters with showings: {theaters}")
    for (chain, film), n in sorted(by_film.items()):
        print(f"  {chain:10s} {film:20s} {n:6d} showings")
    print(f"seat-map requests per snapshot run: {total}")
    for chain, n in by_chain.items():
        print(f"  {chain}: ~{n * args.interval * 1.25 / 3600:.1f} h at {args.interval:.0f}s/request")
    print(f"days 1 Dec -> 17 Dec: {17 * total:,} requests in total (plus discover runs)")
    return 0


def cmd_report(args) -> int:
    conn = db.connect(args.db)
    df = analysis.load_frame(conn)
    if df.empty:
        log.error("no snapshots in %s yet", args.db)
        return 1
    for p in report.build(df, args.out):
        print(p)
    return 0


def load_dotenv(path: str = ".env") -> None:
    """Minimal .env loader: KEY=VALUE lines, existing env vars win."""
    import os
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    ap = argparse.ArgumentParser(prog="presale-tracker")
    ap.add_argument("--db", default="data/presales.sqlite")
    ap.add_argument("--interval", type=float, default=3.0, help="min seconds between requests per host")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("discover", help="find opening-weekend showings at each theater")
    d.add_argument("--theaters", default="config/theaters.csv")
    d.add_argument("--chain")
    d.set_defaults(func=cmd_discover)

    s = sub.add_parser("snapshot", help="read the seat map of every known showing once")
    s.add_argument("--chain")
    s.add_argument("--limit", type=int)
    s.set_defaults(func=cmd_snapshot)

    p = sub.add_parser("plan", help="estimate requests and run time for one snapshot")
    p.add_argument("--chain")
    p.set_defaults(func=cmd_plan)

    r = sub.add_parser("report", help="write aggregate CSVs and charts")
    r.add_argument("--out", default="reports/latest")
    r.set_defaults(func=cmd_report)

    args = ap.parse_args(argv)
    setup_logging(args.verbose)
    return args.func(args)


_SECRET_RE = re.compile(r"(api_key=)[^&\s'\"]+")


class RedactSecrets(logging.Filter):
    """Mask `api_key=...` in log lines. Proxy-API URLs carry the key as a query
    parameter, and both httpx request logs and error messages include URLs."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        clean = _SECRET_RE.sub(r"\1***", msg)
        if clean != msg:
            record.msg, record.args = clean, None
        return True


def setup_logging(verbose: bool = False) -> None:
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    # httpx logs every request URL at INFO; only show those with -v.
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.DEBUG if verbose else logging.WARNING)
    redact = RedactSecrets()
    for h in logging.getLogger().handlers:
        if not any(isinstance(f, RedactSecrets) for f in h.filters):
            h.addFilter(redact)


if __name__ == "__main__":
    sys.exit(main())
