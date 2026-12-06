from water_haul_copilot.match import Tolerances, match
from water_haul_copilot.model import load_readings, load_tanks
from water_haul_copilot.tickets import Receipt, Ticket, parse_notes, read_receipts, read_tickets


def T(ticket, bbl, date="2026-12-03", lease="Example Lease A", tank="WT", swd="Example SWD 1"):
    return Ticket(ticket=ticket, date=date, lease=lease, tank=tank, bbl=str(bbl), swd=swd)


def R(ticket, bbl, swd="Example SWD 1", date="2026-12-03"):
    return Receipt(ticket=ticket, date=date, swd=swd, bbl=str(bbl))


def checks(res):
    return sorted(e.check for e in res.exceptions)


def test_clean_match():
    res = match([T("1", 130)], [R("1", 129)], Tolerances())
    assert res.exceptions == [] and res.n_matched == 1


def test_missing_receipt_and_orphan_receipt():
    res = match([T("1", 130)], [R("9", 130)], Tolerances())
    assert checks(res) == ["missing_receipt", "orphan_receipt"]
    assert res.exceptions[0].severity == "high"


def test_volume_mismatch_direction_sets_severity():
    short = match([T("1", 130)], [R("1", 110)], Tolerances()).exceptions[0]
    over = match([T("1", 100)], [R("1", 120)], Tolerances()).exceptions[0]
    assert (short.check, short.severity) == ("volume_mismatch", "high")
    assert (over.check, over.severity) == ("volume_mismatch", "medium")
    assert match([T("1", 130)], [R("1", 126.5)], Tolerances()).exceptions == []   # inside 3.9 bbl


def test_duplicate_ticket_and_receipt():
    res = match([T("1", 130), T("1", 130)], [R("1", 130), R("1", 130)], Tolerances())
    assert checks(res) == ["duplicate_receipt", "duplicate_ticket"]


def test_possible_duplicate_different_number_same_load():
    res = match([T("1", 120), T("2", 120)], [R("1", 120), R("2", 120)], Tolerances())
    assert checks(res) == ["possible_duplicate"]


def test_over_capacity_uses_truck_size():
    assert checks(match([T("1", 165)], [R("1", 165)], Tolerances())) == ["over_capacity"]
    assert match([T("1", 165)], [R("1", 165)], Tolerances(truck_bbl=180)).exceptions == []
    assert checks(match([T("1", 130)], [R("1", 165)], Tolerances())).count("over_capacity") == 1


def test_swd_mismatch_is_case_insensitive():
    assert match([T("1", 130, swd="example swd 1")], [R("1", 130)], Tolerances()).exceptions == []
    assert checks(match([T("1", 130, swd="Example SWD 2")], [R("1", 130)], Tolerances())) == ["swd_mismatch"]


def test_incomplete_ticket():
    res = match([Ticket(ticket="", bbl="", note="could not parse: hello")], [], Tolerances())
    assert checks(res) == ["incomplete_ticket"]


def test_ticket_number_matching_ignores_case_and_hash():
    assert match([T("a-100", 130)], [R("#A-100", 130)], Tolerances()).exceptions == []


def test_drop_checks_against_gauges(examples):
    tanks = load_tanks(str(examples / "tanks.csv"))
    readings, _ = load_readings(str(examples / "gauge_history.csv"), tanks)
    tickets = read_tickets(str(examples / "tickets.csv"))
    receipts = read_receipts(str(examples / "swd_receipts.csv"))
    res = match(tickets, receipts, Tolerances(), readings, tanks)
    got = {(e.check, e.ticket) for e in res.exceptions}
    assert ("drop_mismatch", "7002") in got        # billed 130 bbl, tank fell about 100
    assert ("ticket_no_drop", "7004") in got       # tank never fell
    assert ("drop_no_ticket", "") in got           # Example Lease B WT2 fell with no ticket
    assert ("drop_mismatch", "7001") not in got and ("drop_mismatch", "7003") not in got
    assert res.drop_checked == 4 and res.drop_skipped == 3


def test_example_set_finds_every_planted_problem(examples):
    tanks = load_tanks(str(examples / "tanks.csv"))
    readings, _ = load_readings(str(examples / "gauge_history.csv"), tanks)
    res = match(read_tickets(str(examples / "tickets.csv")), read_receipts(str(examples / "swd_receipts.csv")),
                Tolerances(), readings, tanks)
    assert set(checks(res)) == {"duplicate_ticket", "duplicate_receipt", "volume_mismatch", "over_capacity",
                                "missing_receipt", "drop_mismatch", "drop_no_ticket", "ticket_no_drop",
                                "swd_mismatch", "possible_duplicate", "orphan_receipt"}
    assert len(res.exceptions) == 11


def test_regex_notes_parser_handles_common_shorthand():
    text = ("Dec 2 - Example Lease A WT - ticket 7001 - 130 bbl - Example SWD 1 - truck 12\n"
            "dec 3 ex lease c water tank 2, tkt #7002 pulled 130 barrels to example swd 2\n"
            "12/4 Example Lease B WT1 ticket 7003 118.5 bbl\n"
            "2026-12-05 call dispatcher about the road\n")
    ts = parse_notes(text, ["Example Lease A"], ["Example SWD 1"], default_year=2026)
    assert (ts[0].ticket, ts[0].date, ts[0].lease, ts[0].tank, ts[0].bbl, ts[0].swd, ts[0].truck) == \
        ("7001", "2026-12-02", "Example Lease A", "WT", "130", "Example SWD 1", "12")
    assert (ts[1].date, ts[1].lease, ts[1].tank, ts[1].ticket, ts[1].bbl) == ("2026-12-03", "ex lease c", "WT2", "7002", "130")
    assert (ts[2].date, ts[2].bbl) == ("2026-12-04", "118.5")
    assert ts[3].ticket == "" and "could not parse" in ts[3].note   # kept, never dropped


def test_regex_parser_flags_multi_ticket_line():
    ts = parse_notes("dec 5 Example Lease E WT two loads tkt 7006 and tkt 7007 120 each", default_year=2026)
    assert len(ts) == 1 and "2 tickets" in ts[0].note
