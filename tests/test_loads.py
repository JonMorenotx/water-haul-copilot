from datetime import datetime

from water_haul_copilot.forecast import Settings, forecast_tanks
from water_haul_copilot.loads import dispatch_markdown, loads_csv, plan_loads
from water_haul_copilot.model import load_readings, load_tanks

NOW = datetime(2026, 12, 6, 7, 0)


def plan(examples, **kw):
    tanks = load_tanks(str(examples / "tanks.csv"))
    readings, _ = load_readings(str(examples / "gauge_history.csv"), tanks)
    fcs = forecast_tanks(readings, tanks, Settings(next_pickup=datetime(2026, 12, 8, 7, 0)))
    return plan_loads(fcs, NOW, **kw)


def test_priority_order_and_counts(examples):
    loads = plan(examples)
    assert [l.seq for l in loads] == list(range(1, len(loads) + 1))
    assert loads[0].lease == "Example Lease D" and loads[0].status == "OVERFLOW"
    pri = [l.priority for l in loads]
    assert pri == sorted(pri)
    by_tank = {}
    for l in loads:
        by_tank.setdefault((l.lease, l.tank), []).append(l)
    assert len(by_tank[("Example Lease A", "WT")]) == 2           # 210 bbl over a 130 bbl truck
    assert sum(l.est_bbl for l in by_tank[("Example Lease A", "WT")]) == 210
    assert all(l.est_bbl <= 130 for l in loads)


def test_no_loads_for_ok_or_no_data_tanks(examples):
    tanks = {l.tank for l in plan(examples) if l.lease == "Example Lease E"}
    assert tanks == set()
    assert not [l for l in plan(examples) if l.lease == "Example Lease B" and l.tank == "WT2"]


def test_bigger_truck_means_fewer_loads(examples):
    assert len(plan(examples, truck_bbl=260)) < len(plan(examples, truck_bbl=130))


def test_plan_hours_limits_horizon(examples):
    assert all(l.lease != "Example Lease B" for l in plan(examples, horizon_hours=24))


def test_csv_and_markdown(examples):
    loads = plan(examples)
    text = loads_csv(loads)
    assert text.splitlines()[0].startswith("seq,priority,due_by")
    md = dispatch_markdown(loads, NOW, 130, note="- do the thing")
    assert "Nothing has been sent to anyone" in md
    assert "Dispatch note (AI-generated)" in md
    assert "### Route South" in md and "### Route North" in md
    assert "AI-generated" not in dispatch_markdown(loads, NOW, 130)


def test_empty_plan_markdown():
    assert "No loads needed" in dispatch_markdown([], NOW, 130)
