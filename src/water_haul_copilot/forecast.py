"""Fill-rate forecast for produced-water tanks.

Fill rate = total rise / total elapsed time over the intervals between consecutive gauges that
did not fall (a fall means a truck pulled water, so that interval says nothing about how fast
the tank fills). Only the most recent ``window_days`` of intervals are used. This is a straight-line
estimate: it assumes production stays steady, which wells and water cuts do not always do.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from .model import DT_FMT, Reading, Tank, group_readings, key


@dataclass
class Settings:
    haul_pct: float = 80.0       # haul when a tank reaches this % of capacity
    max_pct: float = 95.0        # treat this % of capacity as the overflow line
    window_days: float = 14.0
    horizon_hours: float = 48.0  # "soon" = haul level reached within this many hours
    next_pickup: Optional[datetime] = None
    stale_hours: float = 36.0


@dataclass
class TankForecast:
    lease: str
    tank: str
    route: str
    capacity_bbl: float
    haul_level_bbl: float
    max_level_bbl: float
    last_read: datetime
    last_level_bbl: float
    est_level_bbl: float
    rate_bbl_day: Optional[float]
    hauls_seen: int
    haul_due: Optional[datetime]
    overflow_at: Optional[datetime]
    status: str
    note: str = ""

    @property
    def pct_full(self) -> float:
        return 100.0 * self.est_level_bbl / self.capacity_bbl


STATUS_ORDER = {"OVERFLOW": 0, "HAUL_NOW": 1, "AT_RISK": 2, "SOON": 3, "OK": 4, "NO_DATA": 5}


def fill_rate(readings: List[Reading], window_days: float) -> Tuple[Optional[float], int]:
    """Return (bbl/day or None if no usable interval, number of hauls seen)."""
    if len(readings) < 2:
        return None, 0
    cutoff = readings[-1].when - timedelta(days=window_days)
    rise = days = 0.0
    hauls = 0
    for a, b in zip(readings, readings[1:]):
        if b.when <= a.when or a.when < cutoff:
            continue
        delta = b.level_bbl - a.level_bbl
        if delta < 0:
            hauls += 1
            continue
        rise += delta
        days += (b.when - a.when).total_seconds() / 86400
    if days <= 0:
        return None, hauls
    return rise / days, hauls


def _at(level_now: float, target: float, rate: float, now: datetime) -> datetime:
    return now + timedelta(days=max(target - level_now, 0.0) / rate)


def forecast_tanks(readings: List[Reading], tanks: Dict[Tuple[str, str], Tank], s: Settings,
                   as_of: Optional[datetime] = None) -> List[TankForecast]:
    groups = group_readings(readings)
    if not groups:
        return []
    now = as_of or max(rs[-1].when for rs in groups.values())
    out: List[TankForecast] = []
    for k, rs in groups.items():
        t = tanks[k]
        rate, hauls = fill_rate(rs, s.window_days)
        last = rs[-1]
        haul_pct = t.haul_pct if t.haul_pct is not None else s.haul_pct
        haul_level = t.capacity_bbl * haul_pct / 100
        max_level = t.capacity_bbl * s.max_pct / 100
        notes = []
        age_h = (now - last.when).total_seconds() / 3600
        if rate is not None and rate > 0 and age_h > 0:
            est = last.level_bbl + rate * age_h / 24
        else:
            est = last.level_bbl
        if age_h > s.stale_hours:
            notes.append(f"last gauge {age_h / 24:.1f} days old; level is an estimate")
        due = over = None
        if rate is None:
            status = "NO_DATA"
            notes.append("needs two gauges with no haul between them to estimate a fill rate")
        else:
            if rate > 0:
                due = _at(est, haul_level, rate, now)
                over = _at(est, max_level, rate, now)
            else:
                notes.append("no net fill in the window")
            if est >= max_level:
                status, over = "OVERFLOW", now
            elif est >= haul_level:
                status = "HAUL_NOW"
                due = now
            elif rate > 0 and s.next_pickup and over <= s.next_pickup:
                status = "AT_RISK"
                notes.append(f"reaches the overflow line {_fmt(over)}, before the next pickup {_fmt(s.next_pickup)}")
            elif rate > 0 and due <= now + timedelta(hours=s.horizon_hours):
                status = "SOON"
            else:
                status = "OK"
        out.append(TankForecast(t.lease, t.tank, t.route, t.capacity_bbl, haul_level, max_level, last.when,
                                last.level_bbl, est, rate, hauls, due, over, status, "; ".join(notes)))
    out.sort(key=lambda f: (STATUS_ORDER[f.status], f.overflow_at or datetime.max, f.route, f.lease, f.tank))
    return out


def _fmt(d: Optional[datetime]) -> str:
    return d.strftime(DT_FMT) if d else ""


FORECAST_COLUMNS = ["status", "route", "lease", "tank", "capacity_bbl", "last_gauge", "last_bbl", "est_now_bbl",
                    "pct_full", "fill_bbl_per_day", "haul_level_bbl", "haul_due", "overflow_line_bbl",
                    "overflow_at", "hauls_seen", "note"]


def forecast_rows(fcs: List[TankForecast]) -> List[dict]:
    rows = []
    for f in fcs:
        rows.append({
            "status": f.status, "route": f.route, "lease": f.lease, "tank": f.tank,
            "capacity_bbl": f"{f.capacity_bbl:g}", "last_gauge": _fmt(f.last_read),
            "last_bbl": f"{f.last_level_bbl:.1f}", "est_now_bbl": f"{f.est_level_bbl:.1f}",
            "pct_full": f"{f.pct_full:.0f}",
            "fill_bbl_per_day": "" if f.rate_bbl_day is None else f"{f.rate_bbl_day:.1f}",
            "haul_level_bbl": f"{f.haul_level_bbl:.0f}", "haul_due": _fmt(f.haul_due),
            "overflow_line_bbl": f"{f.max_level_bbl:.0f}", "overflow_at": _fmt(f.overflow_at),
            "hauls_seen": str(f.hauls_seen), "note": f.note,
        })
    return rows


def forecast_table(fcs: List[TankForecast], now: Optional[datetime] = None) -> str:
    hdr = ["STATUS", "LEASE", "TANK", "NOW bbl", "% FULL", "bbl/day", "HAUL BY", "OVERFLOW AT"]
    body = []
    for f in fcs:
        body.append([f.status, f.lease, f.tank, f"{f.est_level_bbl:.0f}", f"{f.pct_full:.0f}%",
                     "-" if f.rate_bbl_day is None else f"{f.rate_bbl_day:.1f}",
                     _fmt(f.haul_due) or "-", _fmt(f.overflow_at) or "-"])
    widths = [max(len(str(x)) for x in col) for col in zip(hdr, *body)]
    lines = ["  ".join(str(c).ljust(w) for c, w in zip(row, widths)).rstrip() for row in [hdr] + body]
    return "\n".join(lines)
