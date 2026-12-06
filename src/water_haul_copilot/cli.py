"""Command line interface: water-haul-copilot forecast | loads | match."""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import date
from pathlib import Path

from . import __version__, grok
from .forecast import FORECAST_COLUMNS, Settings, forecast_rows, forecast_table, forecast_tanks
from .loads import dispatch_markdown, loads_csv, plan_loads
from .match import Tolerances, exceptions_csv, markdown_report, match
from .model import load_readings, load_tanks, parse_clock, parse_when, read_text
from .tickets import parse_notes, read_receipts, read_tickets, write_tickets


def _err(msg: str) -> None:
    print(f"water-haul-copilot: {msg}", file=sys.stderr)


def _settings(a) -> Settings:
    s = Settings(haul_pct=a.haul_pct, max_pct=a.max_pct, window_days=a.window_days, horizon_hours=a.horizon_hours)
    if not 0 < s.haul_pct < s.max_pct <= 100:
        raise ValueError("need 0 < --haul-pct < --max-pct <= 100")
    if a.next_pickup:
        s.next_pickup = parse_when(a.next_pickup)
    return s


def _forecasts(a):
    tanks = load_tanks(a.tanks)
    readings, warnings = load_readings(a.gauges, tanks, parse_clock(a.gauge_time))
    for w in warnings:
        _err(f"warning: {w}")
    if not readings:
        raise ValueError(f"{a.gauges}: no usable water tank readings (check kind=water and tanks.csv names)")
    as_of = parse_when(a.as_of) if a.as_of else None
    fcs = forecast_tanks(readings, tanks, _settings(a), as_of)
    now = as_of or max(f.last_read for f in fcs)
    return fcs, now


def cmd_forecast(a) -> int:
    fcs, now = _forecasts(a)
    print(f"Forecast as of {now:%Y-%m-%d %H:%M}  (haul at {a.haul_pct:g}% full, overflow line {a.max_pct:g}%)")
    print(forecast_table(fcs))
    if a.output:
        with open(a.output, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=FORECAST_COLUMNS, lineterminator="\n")
            w.writeheader()
            w.writerows(forecast_rows(fcs))
        _err(f"wrote {a.output}")
    risky = [f for f in fcs if f.status in ("OVERFLOW", "AT_RISK")]
    if risky:
        _err(f"{len(risky)} tank(s) at or near overflow: " + ", ".join(f"{f.lease}/{f.tank}" for f in risky))
    return 1 if (a.fail_on_risk and risky) else 0


def cmd_loads(a) -> int:
    fcs, now = _forecasts(a)
    loads = plan_loads(fcs, now, truck_bbl=a.truck_bbl, floor_pct=a.floor_pct, horizon_hours=a.plan_hours)
    csv_text = loads_csv(loads)
    note = None
    if a.grok and loads:
        try:
            note = grok.dispatch_note_with_grok(csv_text, model=a.model)
        except grok.GrokError as exc:
            _err(f"Grok dispatch note skipped: {exc}")
    elif a.grok:
        _err("no loads to write a note about")
    md = dispatch_markdown(loads, now, a.truck_bbl, title=a.title, note=note)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "dispatch.csv").write_text(csv_text)
    (out / "dispatch.md").write_text(md)
    p1 = sum(l.priority == "P1" for l in loads)
    print(f"{len(loads)} loads ({p1} priority 1). Wrote {out / 'dispatch.md'} and {out / 'dispatch.csv'} (draft, nothing sent)")
    return 0


def cmd_match(a) -> int:
    tanks = readings = None
    if a.gauges and not a.tanks:
        _err("--gauges needs --tanks tanks.csv")
        return 2
    if a.tanks:
        tanks = load_tanks(a.tanks)
    if a.gauges:
        readings, warnings = load_readings(a.gauges, tanks, parse_clock(a.gauge_time))
        for w in warnings:
            _err(f"warning: {w}")
    receipts = read_receipts(a.swd)
    if a.notes:
        text = sys.stdin.read() if a.tickets == "-" else read_text(a.tickets)
        leases = [t.lease for t in (tanks or {}).values()]
        leases = sorted(set(leases))
        swds = sorted({r.swd for r in receipts if r.swd})
        year = a.year or date.today().year
        engine = a.engine
        if engine == "auto":
            engine = "grok" if grok.have_key() else "regex"
            if engine == "regex":
                _err("XAI_API_KEY not set; using the offline regex parser")
        tickets = None
        if engine == "grok":
            try:
                tickets = grok.parse_with_grok(text, lease=a.lease, year=year, known_leases=leases,
                                               known_swds=swds, model=a.model)
            except grok.GrokError as exc:
                if a.engine == "grok":
                    _err(str(exc))
                    return 2
                _err(f"Grok parse failed ({exc}); falling back to the offline regex parser")
                engine = "regex"
        if tickets is None:
            tickets = parse_notes(text, leases, swds, default_year=year, default_lease=a.lease)
        _err(f"parsed {len(tickets)} ticket rows from notes (engine: {engine}). Review them before relying on the result.")
        if a.save_tickets:
            write_tickets(tickets, a.save_tickets)
            _err(f"wrote {a.save_tickets}")
    else:
        tickets = read_tickets(a.tickets)
    tol = Tolerances(truck_bbl=a.truck_bbl, truck_tol_pct=a.truck_tol_pct, vol_tol_bbl=a.vol_tol, vol_tol_pct=a.vol_tol_pct,
                     drop_tol_bbl=a.drop_tol, drop_tol_pct=a.drop_tol_pct, min_drop_bbl=a.min_drop)
    res = match(tickets, receipts, tol, readings, tanks)
    csv_text = exceptions_csv(res)
    summary = None
    if a.grok_summary and res.exceptions:
        try:
            summary = grok.summarize_with_grok(csv_text, model=a.model)
        except grok.GrokError as exc:
            _err(f"Grok summary skipped: {exc}")
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "exceptions.csv").write_text(csv_text)
    (out / "report.md").write_text(markdown_report(res, title=a.title, summary=summary))
    high = sum(e.severity == "high" for e in res.exceptions)
    print(f"{len(res.exceptions)} exceptions ({high} high). Wrote {out / 'report.md'} and {out / 'exceptions.csv'}")
    return 1 if (a.fail_on_high and high) else 0


def _add_gauge_args(s) -> None:
    s.add_argument("gauges", help="gauge history CSV: a pumper-copilot gauge sheet, or date,lease,tank,level_bbl|level_in")
    s.add_argument("--tanks", required=True, help="tanks.csv: lease,tank,capacity_bbl,height_ft[,route][,haul_pct]")
    s.add_argument("--as-of", help="forecast time, YYYY-MM-DD [HH:MM] (default: the latest gauge)")
    s.add_argument("--haul-pct", type=float, default=80.0, help="haul when a tank is this %% full (default 80)")
    s.add_argument("--max-pct", type=float, default=95.0, help="overflow line, %% of capacity (default 95)")
    s.add_argument("--window-days", type=float, default=14.0, help="days of history for the fill rate (default 14)")
    s.add_argument("--horizon-hours", type=float, default=48.0, help='"soon" = haul level within this many hours (default 48)')
    s.add_argument("--next-pickup", help="next scheduled pickup, YYYY-MM-DD [HH:MM]; tanks that overflow first are AT_RISK")
    s.add_argument("--gauge-time", default="07:00", help="assumed time for gauges with a date only (default 07:00)")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="water-haul-copilot", description=__doc__)
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("forecast", help="fill rate per tank and when each reaches the haul level / overflow line")
    _add_gauge_args(s)
    s.add_argument("-o", "--output", help="also write the forecast as CSV")
    s.add_argument("--fail-on-risk", action="store_true", help="exit 1 if any tank is OVERFLOW or AT_RISK")
    s.set_defaults(func=cmd_forecast)

    s = sub.add_parser("loads", help="draft a prioritized load call list (dispatch sheet), CSV + markdown")
    _add_gauge_args(s)
    s.add_argument("--truck-bbl", type=float, default=130.0, help="truck capacity, bbl (default 130)")
    s.add_argument("--floor-pct", type=float, default=10.0, help="pull each tank down to this %% full (default 10)")
    s.add_argument("--plan-hours", type=float, default=72.0, help="plan loads due within this many hours (default 72)")
    s.add_argument("--out-dir", default="dispatch", help="folder for dispatch.md and dispatch.csv")
    s.add_argument("--title", default="Draft water haul dispatch")
    s.add_argument("--grok", action="store_true", help="add a plain-English dispatch note written by Grok (labeled AI-generated)")
    s.add_argument("--model", default=None, help=f"Grok model (default {grok.DEFAULT_MODEL})")
    s.set_defaults(func=cmd_loads)

    s = sub.add_parser("match", help="reconcile haul tickets with SWD receipts (and tank gauge drops)")
    s.add_argument("tickets", help="tickets.csv, or with --notes a messy driver notes text file (- for stdin)")
    s.add_argument("swd", help="SWD receipts CSV: ticket,date,swd,bbl")
    s.add_argument("--notes", action="store_true", help="the tickets file is free-text driver notes, not a CSV")
    s.add_argument("--engine", choices=["auto", "grok", "regex"], default="auto",
                   help="for --notes: auto = Grok if XAI_API_KEY is set, else offline regex (default)")
    s.add_argument("--save-tickets", help="for --notes: write the parsed tickets to this CSV for review")
    s.add_argument("--lease", default="", help="for --notes: lease name if the notes don't include one")
    s.add_argument("--year", type=int, default=0, help="for --notes: year for dates written without one")
    s.add_argument("--gauges", help="gauge history CSV; also checks each ticket against the tank's level drop")
    s.add_argument("--tanks", help="tanks.csv (needed with --gauges, and gives lease names to the notes parser)")
    s.add_argument("--gauge-time", default="07:00")
    s.add_argument("--truck-bbl", type=float, default=130.0, help="truck capacity, bbl (default 130)")
    s.add_argument("--truck-tol-pct", type=float, default=5.0, help="allowed overage on truck capacity, %% (default 5)")
    s.add_argument("--vol-tol", type=float, default=3.0, help="ticket vs receipt tolerance, bbl (default 3)")
    s.add_argument("--vol-tol-pct", type=float, default=3.0, help="ticket vs receipt tolerance, %% (default 3)")
    s.add_argument("--drop-tol", type=float, default=10.0, help="ticket vs tank drop tolerance, bbl (default 10)")
    s.add_argument("--drop-tol-pct", type=float, default=10.0, help="ticket vs tank drop tolerance, %% (default 10)")
    s.add_argument("--min-drop", type=float, default=15.0, help="smallest gauge fall treated as a haul, bbl (default 15)")
    s.add_argument("--out-dir", default="report", help="folder for report.md and exceptions.csv")
    s.add_argument("--title", default="Haul ticket vs SWD receipt reconciliation")
    s.add_argument("--grok-summary", action="store_true", help="add a plain-English Grok summary to report.md")
    s.add_argument("--model", default=None)
    s.add_argument("--fail-on-high", action="store_true", help="exit 1 if any high-severity exception")
    s.set_defaults(func=cmd_match)
    return p


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    try:
        return a.func(a)
    except (FileNotFoundError, ValueError) as exc:
        _err(str(exc))
        return 2


if __name__ == "__main__":
    sys.exit(main())
