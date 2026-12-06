import json

import pytest

from water_haul_copilot import grok
from water_haul_copilot.cli import main

FAKE_KEY = "xai-test-not-a-real-key-123"

GROK_JSON = {"tickets": [
    {"ticket": "7006", "date": "2026-12-05", "lease": "Example Lease E", "tank": "wt", "barrels": 120,
     "swd": "Example SWD 2", "truck": "14", "note": ""},
    {"ticket": "7007", "date": "2026-12-05", "lease": "Example Lease E", "tank": "wt", "barrels": 120.5,
     "swd": None, "truck": None, "note": "second load"},
]}


class FakeResp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body
        self.text = json.dumps(body)

    def json(self):
        return self._body


def ok_body(obj):
    text = obj if isinstance(obj, str) else json.dumps(obj)
    return {"output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}]}


def test_parse_with_grok_maps_schema_to_tickets(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", FAKE_KEY)
    sent = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        sent.update(url=url, payload=json, headers=headers)
        return FakeResp(200, ok_body(GROK_JSON))

    monkeypatch.setattr(grok.requests, "post", fake_post)
    ts = grok.parse_with_grok("two loads...", year=2026, known_leases=["Example Lease E"])
    assert sent["url"].endswith("/responses")
    assert sent["payload"]["model"] == grok.DEFAULT_MODEL == "grok-4.3"
    assert sent["payload"]["text"]["format"]["type"] == "json_schema"
    assert sent["payload"]["store"] is False
    assert "Example Lease E" in sent["payload"]["input"][0]["content"]
    assert sent["headers"]["Authorization"] == f"Bearer {FAKE_KEY}"
    assert [(t.ticket, t.tank, t.bbl) for t in ts] == [("7006", "WT", "120"), ("7007", "WT", "120.5")]
    assert ts[1].swd == "" and ts[1].note == "second load"


def test_no_key_raises():
    with pytest.raises(grok.GrokError, match="XAI_API_KEY is not set"):
        grok.parse_with_grok("x")


def test_http_error_never_leaks_key(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", FAKE_KEY)
    monkeypatch.setattr(grok.requests, "post",
                        lambda *a, **k: FakeResp(401, {"error": f"bad key {FAKE_KEY}"}))
    with pytest.raises(grok.GrokError) as e:
        grok.parse_with_grok("x")
    assert FAKE_KEY not in str(e.value) and "401" in str(e.value)


def test_network_error_never_leaks_key(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", FAKE_KEY)

    def boom(*a, **k):
        raise grok.requests.ConnectionError(f"failed with {FAKE_KEY}")

    monkeypatch.setattr(grok.requests, "post", boom)
    with pytest.raises(grok.GrokError) as e:
        grok.parse_with_grok("x")
    assert FAKE_KEY not in str(e.value)


def test_bad_json_raises(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", FAKE_KEY)
    monkeypatch.setattr(grok.requests, "post", lambda *a, **k: FakeResp(200, ok_body("not json")))
    with pytest.raises(grok.GrokError, match="not valid JSON"):
        grok.parse_with_grok("x")


def test_loads_grok_flag_adds_labeled_note(monkeypatch, examples, tmp_path, capsys):
    monkeypatch.setenv("XAI_API_KEY", FAKE_KEY)
    seen = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        seen["payload"] = json
        return FakeResp(200, ok_body("- Do Lease D first"))

    monkeypatch.setattr(grok.requests, "post", fake_post)
    rc = main(["loads", str(examples / "gauge_history.csv"), "--tanks", str(examples / "tanks.csv"),
               "--out-dir", str(tmp_path), "--grok"])
    assert rc == 0
    md = (tmp_path / "dispatch.md").read_text()
    assert "Dispatch note (AI-generated)" in md and "Do Lease D first" in md
    assert "seq,priority" in seen["payload"]["input"][1]["content"]
    out = capsys.readouterr()
    assert FAKE_KEY not in out.out + out.err + md


def test_loads_grok_failure_still_writes_sheet(monkeypatch, examples, tmp_path, capsys):
    monkeypatch.setenv("XAI_API_KEY", FAKE_KEY)
    monkeypatch.setattr(grok.requests, "post", lambda *a, **k: FakeResp(500, {"error": "down"}))
    assert main(["loads", str(examples / "gauge_history.csv"), "--tanks", str(examples / "tanks.csv"),
                 "--out-dir", str(tmp_path), "--grok"]) == 0
    assert "Grok dispatch note skipped" in capsys.readouterr().err
    assert "AI-generated" not in (tmp_path / "dispatch.md").read_text()


def test_match_notes_auto_falls_back_to_regex_when_grok_fails(monkeypatch, examples, tmp_path, capsys):
    monkeypatch.setenv("XAI_API_KEY", FAKE_KEY)
    monkeypatch.setattr(grok.requests, "post", lambda *a, **k: FakeResp(500, {"error": "down"}))
    rc = main(["match", str(examples / "driver_notes.txt"), str(examples / "swd_receipts.csv"), "--notes",
               "--year", "2026", "--out-dir", str(tmp_path)])
    assert rc == 0
    assert "falling back to the offline regex parser" in capsys.readouterr().err


def test_match_notes_engine_grok_without_key_fails_cleanly(examples, capsys):
    assert main(["match", str(examples / "driver_notes.txt"), str(examples / "swd_receipts.csv"),
                 "--notes", "--engine", "grok"]) == 2
    assert "XAI_API_KEY is not set" in capsys.readouterr().err


def test_match_grok_summary_labeled(monkeypatch, examples, tmp_path):
    monkeypatch.setenv("XAI_API_KEY", FAKE_KEY)
    monkeypatch.setattr(grok.requests, "post", lambda *a, **k: FakeResp(200, ok_body("- check 7003")))
    main(["match", str(examples / "tickets.csv"), str(examples / "swd_receipts.csv"),
          "--out-dir", str(tmp_path), "--grok-summary"])
    assert "Summary (AI-generated)" in (tmp_path / "report.md").read_text()
