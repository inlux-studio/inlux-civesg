"""Offline unit tests for inlux-civesg CLI & MCP stdio bridge."""
from __future__ import annotations

import io
import json
import re
from pathlib import Path
from unittest import mock

from inlux_civesg import __version__, cli


def _read_pyproject_version() -> str:
    raw = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    try:
        import tomllib

        return str(tomllib.loads(raw)["project"]["version"])
    except ModuleNotFoundError:
        match = re.search(r'(?ms)^\[project\].*?^version\s*=\s*"([^"]+)"', raw)
        assert match, "Could not parse [project].version from pyproject.toml"
        return match.group(1)


def test_version_format() -> None:
    expected = _read_pyproject_version()
    assert expected and __version__ == expected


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
    with mock.patch.object(cli, "_call_mcp_tool", return_value=(200, fake)) as m_call:
        rc = cli.cmd_lebr(6500, "280", "mix20", 0, 0, 5, 80, 310.0, False, cli.DEFAULT_MCP_URL)
    assert rc == 0
    assert m_call.call_args[0][1]["epd_concrete_factor"] == 310.0
    out = capsys.readouterr().out
    assert "15.56%" in out and "NT$98,000" in out


def test_cmd_ifc_offline_step_geometry_and_csv(tmp_path, capsys) -> None:
    ifc_txt = """ISO-10303-21;
HEADER;
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;
#1=IFCSIUNIT(*,.LENGTHUNIT.,.MILLI.,.METRE.);
#2=IFCSIUNIT(*,.VOLUMEUNIT.,$,.CUBIC_METRE.);
#3=IFCSIUNIT(*,.MASSUNIT.,.KILO.,.GRAM.);
#4=IFCUNITASSIGNMENT((#1,#2,#3));
#10=IFCCARTESIANPOINT((0.,0.,0.));
#11=IFCDIRECTION((0.,0.,1.));
#12=IFCDIRECTION((1.,0.,0.));
#13=IFCAXIS2PLACEMENT3D(#10,#11,#12);
#14=IFCAXIS2PLACEMENT2D(#10,$);
#20=IFCMATERIAL('Concrete 280kgf/cm2');
#21=IFCMATERIAL('SD420W Rebar');
#30=IFCRECTANGLEPROFILEDEF(.AREA.,'Wall',#14,10000.,500.);
#31=IFCEXTRUDEDAREASOLID(#30,#13,#11,4000.);
#32=IFCSHAPEREPRESENTATION($,'Body','SweptSolid',(#31));
#33=IFCPRODUCTDEFINITIONSHAPE($,$,(#32));
#34=IFCWALL('w1',$,'RC Wall',$,$,$,#33,'W1');
#35=IFCRELASSOCIATESMATERIAL('m1',$,$,$,(#34),#20);
#40=IFCREINFORCINGBAR('r1',$,'Main Rebar',$,'REBAR',$,$,'R1',$,25.,$,$,$,$);
#41=IFCRELASSOCIATESMATERIAL('m2',$,$,$,(#40),#21);
#42=IFCQUANTITYWEIGHT('NetWeight',$,$,50000.,$);
#43=IFCELEMENTQUANTITY('q1',$,'Qto',$,$,(#42));
#44=IFCRELDEFINESBYPROPERTIES('p1',$,$,$,(#40),#43);
ENDSEC;
END-ISO-10303-21;
"""
    ifc_p = tmp_path / "mini.ifc"
    csv_p = tmp_path / "out_boq.csv"
    ifc_p.write_text(ifc_txt, encoding="utf-8")
    rc = cli.cmd_ifc(str(ifc_p), str(csv_p), False)
    assert rc == 0
    out = capsys.readouterr().out
    assert "0331027003" in out and "20.000" in out and "0321060075" in out and "50.000" in out
    csv_txt = csv_p.read_text(encoding="utf-8-sig")
    assert "0331027003" in csv_txt and "0321060075" in csv_txt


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


def test_cmd_diff_demo_mocked(capsys) -> None:
    fake = {
        "ok": True,
        "result": {
            "comparison_title": "第1次變更設計測試",
            "before": {"project_name": "原核定", "net_emission_tco2e": 1000.0},
            "after": {"project_name": "變更1", "net_emission_tco2e": 920.0},
            "delta_net_tco2e": -80.0,
            "delta_net_pct": -8.0,
            "attribution": {
                "qty_effect_tco2e": 50.0,
                "factor_effect_tco2e": -110.0,
                "added_effect_tco2e": -10.0,
                "removed_effect_tco2e": 0.0,
                "haul_fuel_delta_tco2e": -10.0,
                "reconciled_total_tco2e": -80.0,
            },
        },
    }
    with mock.patch.object(cli, "_http_json", return_value=(200, fake)):
        rc = cli.cmd_diff("", "", True, "baseline", False, cli.DEFAULT_MCP_URL)
    assert rc == 0
    out = capsys.readouterr().out
    assert "-80.000" in out and "Material=-110.000t" in out


def test_cmd_portfolio_demo_mocked(capsys) -> None:
    fake = {
        "ok": True,
        "result": {
            "portfolio_name": "2027 組合示範",
            "summary": {
                "project_count": 4,
                "total_baseline_tco2e": 5200.0,
                "total_low_carbon_net_tco2e": 4300.0,
                "total_net_reduction_tco2e": 900.0,
                "weighted_reduction_pct": 17.31,
                "total_lcc_cost_delta_ntd": -850000,
            },
            "cbam_crosswalk": {
                "summary": {
                    "covered_mass_t": 3400.0,
                    "covered_share_of_portfolio_pct": 76.5,
                    "tw_carbon_fee_opt_ntd": 980000,
                    "tw_carbon_fee_saved_ntd": 180000,
                    "cbam_net_after_tw_eur_opt": 240000.0,
                    "cbam_net_after_tw_twd_opt": 8400000,
                }
            },
        },
    }
    with mock.patch.object(cli, "_http_json", return_value=(200, fake)):
        rc = cli.cmd_portfolio([], True, 85.0, 35.0, 300.0, False, cli.DEFAULT_MCP_URL)
    assert rc == 0
    out = capsys.readouterr().out
    assert "4 projects" in out and "-17.31%" in out and "NT$980,000" in out


def test_cmd_timeline_demo_mocked(capsys) -> None:
    fake = {
        "ok": True,
        "result": {
            "timeline_title": "2027 多版次示範",
            "summary": {
                "revision_count": 4,
                "v0_net_tco2e": 1000.0,
                "vn_net_tco2e": 740.0,
                "cum_delta_tco2e": -260.0,
                "cum_delta_pct": -26.0,
                "total_step_reconciled_tco2e": -260.0,
            },
            "revisions": [
                {"rev_code": "V0", "revision_tag": "V0 基本設計", "net_emission_tco2e": 1000.0, "step_delta_tco2e": 0.0, "cum_delta_from_v0_pct": 0.0},
                {"rev_code": "V1", "revision_tag": "V1 細設低碳", "net_emission_tco2e": 860.0, "step_delta_tco2e": -140.0, "cum_delta_from_v0_pct": -14.0},
                {"rev_code": "V2", "revision_tag": "V2 第1次變更", "net_emission_tco2e": 890.0, "step_delta_tco2e": 30.0, "cum_delta_from_v0_pct": -11.0},
                {"rev_code": "V3", "revision_tag": "V3 竣工結算", "net_emission_tco2e": 740.0, "step_delta_tco2e": -150.0, "cum_delta_from_v0_pct": -26.0},
            ],
        },
    }
    with mock.patch.object(cli, "_http_json", return_value=(200, fake)):
        rc = cli.cmd_timeline([], True, "baseline", False, cli.DEFAULT_MCP_URL)
    assert rc == 0
    out = capsys.readouterr().out
    assert "4 revisions: V0 -> V3" in out and "-260.00 tCO2e (-26.00%)" in out


def test_cmd_green_mocked(capsys) -> None:
    fake = {
        "ok": True,
        "project_name": "2027 循環建材檢核示範案",
        "net_reduction_pct": 19.54,
        "green_procurement": {
            "readiness_score": 84,
            "compliance_grade": "優等示範級 (A)",
            "pillars": [
                {
                    "title": "低碳膠結材／礦物摻料混凝土",
                    "applicable": True,
                    "status": "達標",
                    "baseline_adoption_pct": 0.0,
                    "optimized_adoption_pct": 100.0,
                    "green_qty_display": "2,110.0 M3",
                    "carbon_saved_tco2e": 131.7,
                },
                {
                    "title": "再生瀝青 (RAP) 與再生粒料鋪面／級配",
                    "applicable": False,
                    "status": "不適用 (N/A)",
                },
            ],
        },
    }
    with mock.patch.object(cli, "_call_mcp_tool", return_value=(200, fake)):
        rc = cli.cmd_green("hydraulic", "", "水利工程", False, cli.DEFAULT_MCP_URL)
    assert rc == 0
    out = capsys.readouterr().out
    assert "84/100" in out and "優等示範級 (A)" in out and "131.70t" in out


def test_cmd_earthwork_mocked(capsys) -> None:
    fake = {
        "ok": True,
        "project_name": "2027 區域排水防洪改善示範工程",
        "earthwork_haul_suggestions": {
            "detected": True,
            "summary_zh": "開挖 5,500.0 m³ − 回填 3,800.0 m³ = 淨餘土 1,700.0 m³ ＋ 預拌混凝土 2,110.0 m³",
            "total_potential_reduction_tco2e": 14.588,
            "suggested_haul_items": [
                {
                    "preset_id": "dump_truck_m3km",
                    "label": "開挖淨餘土清運優化",
                    "base_qty": 1700.0,
                    "base_distance_km": 20.0,
                    "opt_qty": 1700.0,
                    "opt_distance_km": 8.0,
                    "potential_reduction_tco2e": 6.875,
                },
                {
                    "preset_id": "concrete_mixer_m3km",
                    "label": "預拌混凝土就近廠區供料運距優化",
                    "base_qty": 2110.0,
                    "base_distance_km": 15.0,
                    "opt_qty": 2110.0,
                    "opt_distance_km": 8.0,
                    "potential_reduction_tco2e": 7.713,
                },
            ],
        },
    }
    with mock.patch.object(cli, "_call_mcp_tool", return_value=(200, fake)):
        rc = cli.cmd_earthwork("hydraulic", "", False, cli.DEFAULT_MCP_URL)
    assert rc == 0
    out = capsys.readouterr().out
    assert "-14.588 tCO2e" in out and "dump_truck_m3km" in out and "concrete_mixer_m3km" in out


def test_cmd_audit_mocked(capsys) -> None:
    fake = {
        "ok": True,
        "project_name": "2027 區域排水防洪改善與抽水站改建示範工程",
        "net_reduction_pct": 19.54,
        "lcc_budget_summary": {
            "boq_contract_budget_ntd": 20338500,
            "budget_impact_pct": -0.635,
            "baseline_carbon_intensity_per_m_ntd": 57.74,
            "low_carbon_intensity_per_m_ntd": 46.75,
        },
        "pcc_self_audit": {
            "score_0_100": 95,
            "design_stage_score": 65,
            "design_stage_max": 65,
            "construction_stage_score": 30,
            "construction_stage_max": 35,
            "grade_zh": "金質獎／最有利標領先級 (A+)",
            "checks": [
                {"id": "D1", "status": "達標", "points": 15, "max_points": 15, "title": "官方係數單一真源", "actual": "10/10 (100%)"},
                {"id": "D5", "status": "達標", "points": 10, "max_points": 10, "title": "減碳成本效益 (LCC)", "actual": "預算影響 -0.64%"},
            ],
        },
    }
    with mock.patch.object(cli, "_call_mcp_tool", return_value=(200, fake)):
        rc = cli.cmd_audit("hydraulic", "", "水利工程", False, cli.DEFAULT_MCP_URL)
    assert rc == 0
    out = capsys.readouterr().out
    assert "95/100" in out and "NT$20,338,500" in out and "-0.64%" in out and "57.74 -> 46.75" in out


def test_cmd_scurve_mocked(capsys) -> None:
    fake = {
        "ok": True,
        "project_name": "2027 區域排水防洪與抽水站改建工程（第1期～第6期估驗計價碳排月報）",
        "summary": {
            "latest_period_label": "第6期",
            "latest_period_date": "2027-07",
            "actual_physical_progress_pct": 91.2,
            "planned_cum_progress_pct": 88.0,
            "cpi_carbon": 1.088,
            "status_zh": "達標控管",
            "contract_baseline_tco2e": 1105.0,
            "contract_target_tco2e": 885.0,
            "actual_cum_net_tco2e": 745.0,
            "eac_net_tco2e": 825.0,
            "eac_reduction_vs_baseline_pct": 25.34,
        },
        "periods": [
            {"period_label": "第3期", "period_date": "2027-04", "actual_progress_pct": 42.0, "earned_target_cum_tco2e": 355.0, "actual_cum_net_tco2e": 376.0, "variance_vs_earned_tco2e": 21.0, "cpi_carbon": 0.944, "status_zh": "超排預警"},
            {"period_label": "第6期", "period_date": "2027-07", "actual_progress_pct": 91.2, "earned_target_cum_tco2e": 810.0, "actual_cum_net_tco2e": 745.0, "variance_vs_earned_tco2e": -65.0, "cpi_carbon": 1.088, "status_zh": "達標控管"},
        ],
    }
    with mock.patch.object(cli, "_call_mcp_tool", return_value=(200, fake)):
        rc = cli.cmd_scurve("", True, "水利工程", None, False, cli.DEFAULT_MCP_URL)
    assert rc == 0
    out = capsys.readouterr().out
    assert "CPI-C: 1.088" in out and "EAC: 825.0 t" in out and "超排預警" in out


def test_cmd_dqi_mocked(capsys) -> None:
    fake = {
        "ok": True,
        "parse_diagnostics": {"upa_exploded_parent_count": 2, "upa_exploded_child_count": 6},
        "match_rate_pct": 77.8,
        "physical_match_rate_pct": 100.0,
        "cost_weighted_coverage_pct": 100.0,
        "net_emission_tco2e": 815.42,
        "dqi": {"score_0_100": 98, "grade_zh": "審查優等級 (Tier 1 高度可溯源)", "tier1_emission_share_pct": 100.0},
    }
    with mock.patch.object(cli, "_call_mcp_tool", return_value=(200, fake)):
        rc = cli.cmd_dqi("", True, "水利工程", False, cli.DEFAULT_MCP_URL)
    assert rc == 0
    out = capsys.readouterr().out
    assert "98/100" in out and "2 composite PayItems -> 6 physical materials" in out and "Cost-Weighted 100.0%" in out
