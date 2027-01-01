"""Offline unit tests for inlux-civesg CLI & MCP stdio bridge."""
from __future__ import annotations

import io
import json
from unittest import mock

from inlux_civesg import __version__, cli


def test_version_format() -> None:
    assert __version__ == "3.7.1"


def test_cmd_lebr_mocked(capsys) -> None:
    fake = {
        "ok": True,
        "summary": {
            "cf_base_tco2e": 2250.0,
            "cf_design_net_tco2e": 1900.0,
            "reduction_tco2e": 350.0,
            "cfr_pct": 15.56,
            "intensity_base_kg_m2": 346.2,
            "intensity_design_kg_m2": 292.3,
            "grade": {"grade": "1 級（預估）"},
        },
        "official_tabc_fees": {
            "written_review_ntd": 67000,
            "site_audit_ntd": 30000,
            "moi_admin_ntd": 1000,
            "total_statutory_ntd": 98000,
        },
    }
    with mock.patch.object(cli, "_call_mcp_tool", return_value=(200, fake)):
        rc = cli.cmd_lebr(6500, "280", "mix20", 0, 0, 5, 80, False, cli.DEFAULT_MCP_URL)
    assert rc == 0
    out = capsys.readouterr().out
    assert "15.56%" in out and "NT$98,000" in out


def test_forward_stdio_mocked(monkeypatch) -> None:
    req_line = json.dumps({"jsonrpc": "2.0", "id": 7, "method": "ping"}) + "\n"
    resp_bytes = json.dumps({"jsonrpc": "2.0", "id": 7, "result": {}}).encode("utf-8")

    class _FakeResp:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return resp_bytes

    monkeypatch.setattr("sys.stdin", io.StringIO(req_line))
    buf = io.StringIO()
    monkeypatch.setattr("sys.stdout", buf)
    with mock.patch("urllib.request.urlopen", return_value=_FakeResp()):
        cli.forward_stdio(cli.DEFAULT_MCP_URL)
    parsed = json.loads(buf.getvalue().strip())
    assert parsed["id"] == 7 and parsed["result"] == {}
