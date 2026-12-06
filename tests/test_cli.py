from water_haul_copilot.cli import main


def test_forecast_prints_table_and_writes_csv(examples, tmp_path, capsys):
    out = tmp_path / "f.csv"
    rc = main(["forecast", str(examples / "gauge_history.csv"), "--tanks", str(examples / "tanks.csv"),
               "-o", str(out)])
    text = capsys.readouterr()
    assert rc == 0
    assert "OVERFLOW" in text.out and "Example Lease D" in text.out
    assert out.read_text().splitlines()[0].startswith("status,route,lease,tank")


def test_forecast_fail_on_risk(examples, capsys):
    args = ["forecast", str(examples / "gauge_history.csv"), "--tanks", str(examples / "tanks.csv")]
    assert main(args + ["--fail-on-risk"]) == 1
    assert "at or near overflow" in capsys.readouterr().err


def test_forecast_as_of_in_future_pushes_tanks_over(examples, capsys):
    main(["forecast", str(examples / "gauge_history.csv"), "--tanks", str(examples / "tanks.csv"),
          "--as-of", "2026-12-12 07:00"])
    out = capsys.readouterr().out
    assert "Forecast as of 2026-12-12 07:00" in out
    wt1 = [l for l in out.splitlines() if "WT1" in l][0]
    assert wt1.startswith("OVERFLOW")


def test_forecast_next_pickup_flags_at_risk(examples, capsys):
    main(["forecast", str(examples / "gauge_history.csv"), "--tanks", str(examples / "tanks.csv"),
          "--next-pickup", "2026-12-08 07:00"])
    line = [l for l in capsys.readouterr().out.splitlines() if "Example Lease A" in l][0]
    assert line.startswith("AT_RISK")


def test_forecast_accepts_pumper_copilot_sheet(examples, capsys):
    assert main(["forecast", str(examples / "pumper_gauge_sheet.csv"), "--tanks", str(examples / "tanks.csv")]) == 0
    assert "Example Lease A" in capsys.readouterr().out


def test_loads_writes_draft_files(examples, tmp_path, capsys):
    rc = main(["loads", str(examples / "gauge_history.csv"), "--tanks", str(examples / "tanks.csv"),
               "--out-dir", str(tmp_path), "--next-pickup", "2026-12-08 07:00"])
    assert rc == 0
    assert "9 loads (6 priority 1)" in capsys.readouterr().out
    assert (tmp_path / "dispatch.csv").exists()
    assert (tmp_path / "dispatch.md").read_text() == (examples / "sample_output" / "dispatch.md").read_text()


def test_match_reports_match_the_committed_sample(examples, tmp_path, capsys):
    rc = main(["match", str(examples / "tickets.csv"), str(examples / "swd_receipts.csv"),
               "--gauges", str(examples / "gauge_history.csv"), "--tanks", str(examples / "tanks.csv"),
               "--out-dir", str(tmp_path), "--fail-on-high"])
    assert rc == 1
    assert "11 exceptions (5 high)" in capsys.readouterr().out
    assert (tmp_path / "exceptions.csv").read_text() == (examples / "sample_output" / "exceptions.csv").read_text()


def test_match_notes_offline_saves_tickets(examples, tmp_path, capsys):
    saved = tmp_path / "t.csv"
    rc = main(["match", str(examples / "driver_notes.txt"), str(examples / "swd_receipts.csv"), "--notes",
               "--year", "2026", "--tanks", str(examples / "tanks.csv"), "--save-tickets", str(saved),
               "--out-dir", str(tmp_path / "r")])
    assert rc == 0
    err = capsys.readouterr().err
    assert "offline regex" in err
    assert "7005,2026-12-04,Example Lease E,WT,165" in saved.read_text()


def test_match_gauges_needs_tanks(examples, capsys):
    assert main(["match", str(examples / "tickets.csv"), str(examples / "swd_receipts.csv"),
                 "--gauges", str(examples / "gauge_history.csv")]) == 2


def test_bad_inputs_are_friendly(examples, capsys):
    assert main(["forecast", "nope.csv", "--tanks", str(examples / "tanks.csv")]) == 2
    assert main(["forecast", str(examples / "gauge_history.csv"), "--tanks", str(examples / "tanks.csv"),
                 "--haul-pct", "99", "--max-pct", "90"]) == 2
    assert main(["match", "nope.csv", "nope2.csv"]) == 2
