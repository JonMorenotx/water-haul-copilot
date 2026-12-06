from datetime import datetime

import pytest

from water_haul_copilot.forecast import Settings, fill_rate, forecast_tanks
from water_haul_copilot.model import Reading, Tank, key, load_readings, load_tanks, parse_when


def tank(cap=300, route="R1", pct=None):
    return Tank("Example Lease A", "WT", cap, 180, route, pct)


def rd(day, level):
    return Reading("Example Lease A", "WT", parse_when(f"2026-12-{day:02d}"), level)


def test_fill_rate_skips_haul_intervals():
    # +40/day, then a 130 bbl haul, then +40/day again
    rs = [rd(1, 50), rd(2, 90), rd(3, 130), rd(4, 40), rd(5, 80)]
    rate, hauls = fill_rate(rs, 14)
    assert rate == pytest.approx(40)
    assert hauls == 1


def test_fill_rate_needs_two_readings():
    assert fill_rate([rd(1, 50)], 14) == (None, 0)


def test_fill_rate_window_ignores_old_history():
    rs = [rd(1, 0), rd(2, 100), rd(20, 118), rd(21, 136)]
    rate, _ = fill_rate(rs, 3)
    assert rate == pytest.approx(18)


def test_forecast_times():
    rs = [rd(1, 60), rd(2, 100), rd(3, 140)]
    f = forecast_tanks(rs, {key("Example Lease A", "WT"): tank()}, Settings())[0]
    assert f.rate_bbl_day == pytest.approx(40)
    assert f.status == "OK"                                 # haul level is more than 48 h away
    assert f.haul_due == datetime(2026, 12, 5, 19, 0)       # 240 bbl (80% of 300) from 140 bbl at 40/day
    assert f.overflow_at == datetime(2026, 12, 6, 22, 0)    # 285 bbl (95%)
    soon = forecast_tanks(rs, {key("Example Lease A", "WT"): tank()}, Settings(horizon_hours=72))[0]
    assert soon.status == "SOON"


def test_status_haul_now_and_overflow():
    tanks = {key("Example Lease A", "WT"): tank()}
    now = forecast_tanks([rd(1, 200), rd(2, 250)], tanks, Settings())[0]
    assert now.status == "HAUL_NOW"
    over = forecast_tanks([rd(1, 250), rd(2, 290)], tanks, Settings())[0]
    assert over.status == "OVERFLOW" and over.overflow_at == over.last_read


def test_at_risk_before_next_pickup():
    tanks = {key("Example Lease A", "WT"): tank()}
    rs = [rd(1, 60), rd(2, 100), rd(3, 140)]
    s = Settings(next_pickup=datetime(2026, 12, 8, 7, 0))
    assert forecast_tanks(rs, tanks, s)[0].status == "AT_RISK"
    s = Settings(next_pickup=datetime(2026, 12, 5, 7, 0), horizon_hours=72)
    assert forecast_tanks(rs, tanks, s)[0].status == "SOON"


def test_ok_when_fill_is_slow_and_no_data_when_one_gauge():
    tanks = {key("Example Lease A", "WT"): tank()}
    assert forecast_tanks([rd(1, 50), rd(2, 52)], tanks, Settings())[0].status == "OK"
    assert forecast_tanks([rd(1, 50)], tanks, Settings())[0].status == "NO_DATA"


def test_per_tank_haul_pct_and_as_of_estimate():
    tanks = {key("Example Lease A", "WT"): tank(pct=50)}
    f = forecast_tanks([rd(1, 100), rd(2, 120)], tanks, Settings(), as_of=datetime(2026, 12, 3, 7, 0))[0]
    assert f.haul_level_bbl == 150
    assert f.est_level_bbl == pytest.approx(140)
    assert "estimate" not in f.note  # one day old is not stale


def test_load_pumper_sheet_converts_water_gauges(examples):
    tanks = load_tanks(str(examples / "tanks.csv"))
    readings, warnings = load_readings(str(examples / "pumper_gauge_sheet.csv"), tanks)
    assert warnings == []
    assert len(readings) == 5                                  # water rows only, oil tanks ignored
    assert readings[0].level_bbl == pytest.approx(48 * 300 / 180)   # 4 ft 0 in on a 300 bbl / 15 ft tank


def test_load_generic_level_in(tmp_path, examples):
    tanks = load_tanks(str(examples / "tanks.csv"))
    p = tmp_path / "g.csv"
    p.write_text("date,lease,tank,level_in\n2026-12-01 06:30,Example Lease A,WT,90\n")
    readings, _ = load_readings(str(p), tanks)
    assert readings[0].level_bbl == pytest.approx(150)
    assert readings[0].when == datetime(2026, 12, 1, 6, 30)


def test_unknown_tank_warns(tmp_path, examples):
    tanks = load_tanks(str(examples / "tanks.csv"))
    p = tmp_path / "g.csv"
    p.write_text("date,lease,tank,level_bbl\n2026-12-01,Nowhere,WT,90\n")
    readings, warnings = load_readings(str(p), tanks)
    assert readings == [] and "no tank config" in warnings[0]


def test_bad_inputs_raise(tmp_path, examples):
    p = tmp_path / "x.csv"
    p.write_text("foo,bar\n1,2\n")
    with pytest.raises(ValueError):
        load_readings(str(p), load_tanks(str(examples / "tanks.csv")))
    p.write_text("lease,tank\nA,WT\n")
    with pytest.raises(ValueError):
        load_tanks(str(p))
