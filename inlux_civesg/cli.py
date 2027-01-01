"""INLUX CivESG — Zero-Dependency Taiwan Public Works Carbon, LEBR 2027 & MOEA 2026 Electrical CLI + MCP Stdio Bridge.

Commands:
  civesg search "預拌混凝土 280"         Search 14,841 official Taiwan PCC eid=9599 carbon factors (free)
  civesg code 0331027003                Exact PCCES code lookup + official lower-carbon replacements (free)
  civesg ifc model.ifc --to-csv boq.csv Offline native .ifc 3D STEP geometry & QTO -> Taiwan PCCES BOQ (free)
  civesg epd                            List Taiwan 2027 ISO 14067 / EPD reference presets (free)
  civesg lebr --tfa 6500 --admix mix20  2027-07-01 mandatory LEBR CFR reduction rate, grade & TABC fees (free)
  civesg haul --m3 10000 --base-km 20 --opt-km 8  Earthwork haul & site diesel carbon solver (free)
  civesg elec motor_branch --params '{"hp":50,"voltage_v":380,"length_m":65}'  MOEA 2026-11-04 electrical solvers (free)
  civesg diff before.civesg.json after.civesg.json  Two-project change-order carbon variance attribution (free)
  civesg timeline --demo | v0.json v1.json v2.json  Multi-revision lifecycle trajectory V0->Vn (free)
  civesg portfolio --demo | proj1.civesg.json proj2.civesg.json  Multi-project rollup & EU CBAM cement/steel crosswalk (free)
  civesg green [--archetype hydraulic|road_ac|rc_building|sewer_culvert | --csv boq.csv]  Taiwan Circular Economy & Recycled Aggregates Green Procurement audit (free)
  civesg audit [--archetype hydraulic|road_ac|rc_building|sewer_culvert | --csv boq.csv]  PCC 2027 8-point design/construction carbon self-audit & BOQ budget LCC (free)
  civesg scurve [--demo | --csv progress.csv]  Construction monthly valuation carbon S-Curve, CPI-C & EAC-CO2e tracker (free)
  civesg mcp                            Run MCP JSON-RPC 2.0 stdio bridge for Claude Desktop / Cursor / Windsurf
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from . import __version__
from .ifc_parser import parse_ifc_step_bytes

DEFAULT_BASE_URL = "https://civesg.sitepulsefoundry.com"
DEFAULT_MCP_URL = f"{DEFAULT_BASE_URL}/mcp"
USER_AGENT = f"inlux-civesg/{__version__} (+https://civesg.sitepulsefoundry.com)"

POLAR_SINGLE_URL = "https://buy.polar.sh/polar_cl_Z5VCfsB6yt0T9XUl9SEAWoPQhrrSyP0Af8zKY11yaOG"
POLAR_ANNUAL_URL = "https://buy.polar.sh/polar_cl_hnsBXK0bHow9CabxjfnnyTT8v39pldDhq6b0u1n77s2"

ELECTRICAL_CALCS = (
    "motor_branch",
    "wire_ampacity",
    "conduit_fill",
    "voltage_drop",
    "transformer_sc",
    "apfc",
    "generator_step",
)


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout: int = 25,
) -> tuple[int, Any]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, raw
    except urllib.error.HTTPError as he:
        raw = he.read().decode("utf-8", errors="replace")
        try:
            return he.code, json.loads(raw)
        except json.JSONDecodeError:
            return he.code, {"ok": False, "error": raw[:500]}


def _call_mcp_tool(tool_name: str, arguments: dict[str, Any], mcp_url: str = DEFAULT_MCP_URL) -> tuple[int, Any]:
    rpc = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments},
    }
    status, data = _http_json(mcp_url, method="POST", payload=rpc)
    if status != 200 or not isinstance(data, dict):
        return status, data
    res = data.get("result") or {}
    if "structuredContent" in res:
        return 200, res["structuredContent"]
    content = res.get("content") or []
    if content and isinstance(content[0], dict) and content[0].get("text"):
        try:
            return 200, json.loads(content[0]["text"])
        except Exception:
            return 200, {"text": content[0]["text"]}
    return 200, data


def cmd_search(query: str, sector: str, limit: int, include_zero: bool, as_json: bool, mcp_url: str) -> int:
    st, data = _call_mcp_tool(
        "search_pcc_carbon_factors",
        {"query": query, "sector": sector, "nonzero_only": not include_zero, "limit": limit},
        mcp_url=mcp_url,
    )
    if st != 200 or as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=sys.stdout if st == 200 else sys.stderr)
        return 0 if st == 200 else 1
    items = data.get("items") or []
    print(f"INLUX CivESG — Taiwan PCC eid=9599 Carbon Search '{query}' ({len(items)} shown / {data.get('total_matches', len(items))} total)")
    print("-" * 102)
    print(f"{'PCCES Code':<16} {'Unit':<6} {'kgCO2e':>12} {'Sector':<10} {'Item Name'}")
    print("-" * 102)
    for it in items:
        fv = float(it.get("factor_value") or 0)
        print(f"{str(it.get('pcces_code','')):<16} {str(it.get('unit','')):<6} {fv:>12,.3f} {str(it.get('sector','')):<10} {it.get('item_name','')}")
    print("-" * 102)
    print(f"Full BOQ (.xlsx/.xls/.ods/.xml) -> 5-format export: {DEFAULT_BASE_URL}/")
    print(f"Sample Deliverables (SUMIF Excel + DFKai-SB Word):  {DEFAULT_BASE_URL}/sample-deliverables")
    return 0


def cmd_code(pcces_code: str, as_json: bool, mcp_url: str) -> int:
    st, data = _call_mcp_tool("get_pcc_factor_by_code", {"pcces_code": pcces_code}, mcp_url=mcp_url)
    if st != 200 or as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=sys.stdout if st == 200 else sys.stderr)
        return 0 if st == 200 else 1
    if not data.get("ok"):
        print(data.get("error") or "Code not found", file=sys.stderr)
        return 1
    print(f"PCCES Code: {pcces_code} | Page: {data.get('factor_page_url')}")
    for r in data.get("records") or []:
        print(f"  - [{r['sector']}] {r['item_name']} = {r['factor_value']} kgCO2e/{r['unit']} ({r['lifecycle_scope']}, {r['announcement_year']})")
    alts = data.get("lower_carbon_alternatives") or []
    if alts:
        print("\nOfficial Lower-Carbon Replacements:")
        for a in alts:
            print(f"  * {a['pcces_code']} | {a['item_name']} = {a['factor_value']} kgCO2e/{a['unit']} (-{a['est_reduction_pct']}%)")
    return 0


def cmd_ifc(ifc_path: str, to_csv: str, as_json: bool) -> int:
    """100% offline native ISO-10303-21 .ifc STEP 3D geometry & QTO extractor -> Taiwan PCC eid=9599 BOQ."""
    p = Path(ifc_path)
    if not p.is_file():
        print(f"File not found: {ifc_path}", file=sys.stderr)
        return 1
    try:
        items, diag = parse_ifc_step_bytes(p.read_bytes())
    except Exception as exc:
        print(f"IFC parse error: {exc}", file=sys.stderr)
        return 1

    if to_csv:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["工項編號", "工項名稱", "數量", "單位", "BIM元件數"])
        for it in items:
            w.writerow([it["pcces_code"], it["item_name"], it["quantity"], it["unit"], it.get("bim_element_count", 1)])
        Path(to_csv).write_text("\ufeff" + buf.getvalue(), encoding="utf-8")

    payload = {"ok": True, "file": str(p), "diagnostics": diag, "items": items}
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(
        f"INLUX CivESG Offline IFC Parser — {p.name} "
        f"[{diag['ifc_schema']} | {diag['ifc_length_unit']} | "
        f"{diag['bim_elements_aggregated']} elements (3D geom={diag['ifc_geometry_fallback_count']}, "
        f"QTO={diag['ifc_qto_property_count']}, voids={diag['ifc_openings_subtracted']}) -> {len(items)} PCCES items]"
    )
    print("-" * 102)
    print(f"{'PCCES Code':<16} {'Qty':>12} {'Unit':<6} {'Elems':>6}  {'Item Name'}")
    print("-" * 102)
    for it in items:
        print(
            f"{(it['pcces_code'] or '(manual)'):<16} {float(it['quantity']):>12,.3f} "
            f"{it['unit']:<6} {int(it.get('bim_element_count', 1)):>6}  {it['item_name']}"
        )
    print("-" * 102)
    if to_csv:
        print(f"Saved UTF-8 BOM PCCES BOQ CSV -> {to_csv}")
    print(f"Upload .ifc or CSV for 5-format audit deliverables + 1-page Executive Brief PDF: {DEFAULT_BASE_URL}/?tab=boq#workbench")
    return 0


def cmd_epd(as_json: bool, mcp_url: str) -> int:
    base = mcp_url[:-4] if mcp_url.endswith("/mcp") else DEFAULT_BASE_URL
    st, data = _http_json(f"{base}/api/carbon/epd-presets", method="GET")
    if st != 200 or as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=sys.stdout if st == 200 else sys.stderr)
        return 0 if st == 200 else 1
    presets = data.get("presets") or []
    print(f"INLUX CivESG — Taiwan 2027 Supplier ISO 14067 / EPD Reference Presets ({len(presets)} presets)")
    print("-" * 104)
    for ep in presets:
        print(
            f"  * [{ep['id']}] {ep['label']}: {ep['suggested_factor_kgco2e']} kgCO2e/{ep['unit']} "
            f"(vs PCC base {ep['pcc_baseline_factor']})"
        )
    print("-" * 104)
    print(f"Apply row-level EPD overrides + export SUMIF Excel / DFKai-SB Word: {DEFAULT_BASE_URL}/?tab=boq#workbench")
    return 0


def cmd_lebr(
    tfa: float,
    strength: str,
    admix: str,
    concrete_m3: float,
    rebar_ton: float,
    rebar_opt_pct: float,
    trees: int,
    epd_concrete: float,
    as_json: bool,
    mcp_url: str,
) -> int:
    args = {
        "tfa_m2": tfa,
        "concrete_strength": strength,
        "admixture_mode": admix,
        "concrete_m3": concrete_m3,
        "epd_concrete_factor": epd_concrete,
        "rebar_ton": rebar_ton,
        "rebar_low_carbon_pct": rebar_opt_pct,
        "trees_count": trees,
    }
    st, data = _call_mcp_tool("estimate_lebr_embodied_carbon", args, mcp_url=mcp_url)
    if st != 200 or as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=sys.stdout if st == 200 else sys.stderr)
        return 0 if st == 200 else 1
    s = data.get("summary") or {}
    g = s.get("grade") or {}
    fees = data.get("official_tabc_fees") or {}
    print(f"2027-07-01 LEBR Pre-Assessment (TFA = {tfa:,.1f} m2, Concrete {strength} / {admix})")
    print("-" * 82)
    print(f"  Baseline CF_base : {s.get('cf_base_tco2e')} tCO2e ({s.get('intensity_base_kg_m2')} kgCO2e/m2)")
    print(f"  Design CF_i (Net): {s.get('cf_design_net_tco2e')} tCO2e ({s.get('intensity_design_kg_m2')} kgCO2e/m2)")
    print(f"  Reduction (CFR)  : {s.get('cfr_pct')}% (-{s.get('reduction_tco2e')} tCO2e)")
    print(f"  Estimated Grade  : {g.get('grade')}")
    print(f"  TABC Statutory   : NT${fees.get('total_statutory_ntd', 0):,} (Review NT${fees.get('written_review_ntd', 0):,} + Audit NT${fees.get('site_audit_ntd', 0):,} + MOI NT${fees.get('moi_admin_ntd', 0):,})")
    print("-" * 82)
    print(f"Export Word (.docx) / ODF (.odt) / Live Excel (.xlsx): {DEFAULT_BASE_URL}/lebr")
    print(f"Single Project Pass (NT$590 tax-incl):                 {POLAR_SINGLE_URL}")
    print(f"Annual 365-Day Pass (NT$4,990 one-time):               {POLAR_ANNUAL_URL}")
    return 0


def cmd_haul(m3: float, base_km: float, opt_km: float, base_diesel: float, opt_diesel: float, as_json: bool, mcp_url: str) -> int:
    st, data = _call_mcp_tool(
        "calculate_earthwork_haul_fuel_carbon",
        {
            "earthwork_m3": m3,
            "baseline_distance_km": base_km,
            "optimized_distance_km": opt_km,
            "baseline_diesel_l": base_diesel,
            "optimized_diesel_l": opt_diesel,
        },
        mcp_url=mcp_url,
    )
    print(json.dumps(data, ensure_ascii=False, indent=2), file=sys.stdout if st == 200 else sys.stderr)
    return 0 if st == 200 else 1


def cmd_elec(calc_type: str, params_json: str, mcp_url: str) -> int:
    params = json.loads(params_json)
    st, data = _call_mcp_tool(
        "run_tw_electrical_2026_calc",
        {"calc_type": calc_type, "params": params},
        mcp_url=mcp_url,
    )
    print(json.dumps(data, ensure_ascii=False, indent=2), file=sys.stdout if st == 200 else sys.stderr)
    return 0 if st == 200 else 1


def cmd_diff(before_path: str, after_path: str, use_demo: bool, scenario: str, as_json: bool, mcp_url: str) -> int:
    """Compare two .civesg.json snapshots for deterministic change-order carbon variance attribution."""
    base = mcp_url[:-4] if mcp_url.endswith("/mcp") else DEFAULT_BASE_URL
    if use_demo:
        payload: dict[str, Any] = {"use_demo": True, "scenario": scenario}
    else:
        pb, pa = Path(before_path), Path(after_path)
        if not pb.is_file() or not pa.is_file():
            print("Provide two valid .civesg.json files (or pass --demo)", file=sys.stderr)
            return 1
        payload = {
            "use_demo": False,
            "scenario": scenario,
            "before_snapshot": json.loads(pb.read_text(encoding="utf-8-sig")),
            "after_snapshot": json.loads(pa.read_text(encoding="utf-8-sig")),
        }
    st, data = _http_json(f"{base}/api/carbon/compare-projects", method="POST", payload=payload)
    if st != 200 or as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=sys.stdout if st == 200 else sys.stderr)
        return 0 if st == 200 else 1
    res = data.get("result") or data
    bf, af, att = res["before"], res["after"], res["attribution"]
    print(f"INLUX CivESG Change-Order Carbon Variance — {res.get('comparison_title', '')}")
    print("-" * 92)
    print(f"  Before : {bf['net_emission_tco2e']:,.3f} tCO2e ({bf['project_name']})")
    print(f"  After  : {af['net_emission_tco2e']:,.3f} tCO2e ({af['project_name']})")
    print(f"  Delta  : {res['delta_net_tco2e']:+,.3f} tCO2e ({res['delta_net_pct']:+.2f}%) | Reconciled: {att['reconciled_total_tco2e']:+,.3f} t")
    print(f"  Attr   : Qty={att['qty_effect_tco2e']:+,.3f}t | Material={att['factor_effect_tco2e']:+,.3f}t | Add={att['added_effect_tco2e']:+,.3f}t | Del={att['removed_effect_tco2e']:+,.3f}t | Haul={att['haul_fuel_delta_tco2e']:+,.3f}t")
    print("-" * 92)
    print(f"Export Change-Order Diff Excel (.xlsx) / Word (.docx) / Native PDF (.pdf): {DEFAULT_BASE_URL}/?tab=boq#boq-change-order-card")
    return 0


def cmd_timeline(
    snapshot_paths: list[str],
    use_demo: bool,
    scenario: str,
    as_json: bool,
    mcp_url: str,
) -> int:
    """Analyze multi-revision contract change-order carbon trajectory (V0 -> V1 -> V2 -> ... -> Vn)."""
    base = mcp_url[:-4] if mcp_url.endswith("/mcp") else DEFAULT_BASE_URL
    if use_demo or not snapshot_paths:
        payload: dict[str, Any] = {"use_demo": True, "scenario": scenario}
    else:
        if len(snapshot_paths) < 2:
            print("Provide at least 2 .civesg.json snapshots in chronological order (or pass --demo)", file=sys.stderr)
            return 1
        snaps: list[dict[str, Any]] = []
        for sp in snapshot_paths:
            p = Path(sp)
            if not p.is_file():
                print(f"File not found: {sp}", file=sys.stderr)
                return 1
            snaps.append(json.loads(p.read_text(encoding="utf-8-sig")))
        payload = {"use_demo": False, "scenario": scenario, "snapshots": snaps}
    st, data = _http_json(f"{base}/api/carbon/compare-revisions", method="POST", payload=payload)
    if st != 200 or as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=sys.stdout if st == 200 else sys.stderr)
        return 0 if st == 200 else 1
    res = data.get("result") or data
    s = res["summary"]
    print(f"INLUX CivESG Multi-Revision Carbon Timeline ({s['revision_count']} revisions: V0 -> V{s['revision_count']-1})")
    print("-" * 96)
    for rv in res.get("revisions") or []:
        print(
            f"  {rv['rev_code']:<4} {rv['net_emission_tco2e']:>10,.2f} tCO2e  "
            f"(step {rv['step_delta_tco2e']:+8,.2f}t | vs V0 {rv['cum_delta_from_v0_pct']:+6.2f}%)  {rv['revision_tag'][:42]}"
        )
    print("-" * 96)
    print(
        f"  Cumulative V0 -> V{s['revision_count']-1}: {s['cum_delta_tco2e']:+,.2f} tCO2e ({s['cum_delta_pct']:+.2f}%) | "
        f"Step Reconciled: {s['total_step_reconciled_tco2e']:+,.2f}t"
    )
    print(f"Export Multi-Revision Live-Formula Excel & Native Trend PDF: {DEFAULT_BASE_URL}/?tab=timeline&demo=1#boq-change-order-card")
    return 0


def cmd_portfolio(
    snapshot_paths: list[str],
    use_demo: bool,
    eu_ets: float,
    fx: float,
    tw_fee: float,
    as_json: bool,
    mcp_url: str,
) -> int:
    """Aggregate multiple .civesg.json project snapshots + EU CBAM Cement/Steel exposure."""
    base = mcp_url[:-4] if mcp_url.endswith("/mcp") else DEFAULT_BASE_URL
    if use_demo or not snapshot_paths:
        payload: dict[str, Any] = {
            "use_demo": True,
            "eu_ets_eur_per_tco2e": eu_ets,
            "eur_to_twd": fx,
            "tw_carbon_fee_ntd_per_tco2e": tw_fee,
        }
    else:
        snaps: list[dict[str, Any]] = []
        for sp in snapshot_paths:
            p = Path(sp)
            if not p.is_file():
                print(f"File not found: {sp}", file=sys.stderr)
                return 1
            snaps.append(json.loads(p.read_text(encoding="utf-8-sig")))
        payload = {
            "use_demo": False,
            "snapshots": snaps,
            "eu_ets_eur_per_tco2e": eu_ets,
            "eur_to_twd": fx,
            "tw_carbon_fee_ntd_per_tco2e": tw_fee,
        }
    st, data = _http_json(f"{base}/api/carbon/portfolio/rollup", method="POST", payload=payload)
    if st != 200 or as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=sys.stdout if st == 200 else sys.stderr)
        return 0 if st == 200 else 1
    res = data.get("result") or data
    s = res["summary"]
    cs = res["cbam_crosswalk"]["summary"]
    print(f"INLUX CivESG Contractor Portfolio Rollup & EU CBAM Crosswalk ({s['project_count']} projects)")
    print("-" * 96)
    print(f"  Baseline Total : {s['total_baseline_tco2e']:,.2f} tCO2e | Low-Carbon Net : {s['total_low_carbon_net_tco2e']:,.2f} tCO2e")
    print(f"  Net Reduction  : -{s['total_net_reduction_tco2e']:,.2f} tCO2e (-{s['weighted_reduction_pct']:.2f}%) | LCC Delta: NT${s['total_lcc_cost_delta_ntd']:+,}")
    print(f"  CBAM Covered   : {cs['covered_mass_t']:,.1f} T cement/steel ({cs['covered_share_of_portfolio_pct']:.1f}% of baseline)")
    print(f"  TW Carbon Fee  : NT${cs['tw_carbon_fee_opt_ntd']:,} (saves NT${cs['tw_carbon_fee_saved_ntd']:,}/yr at NT${tw_fee:g}/t)")
    print(f"  EU CBAM Net    : EUR {cs['cbam_net_after_tw_eur_opt']:,.1f} / NT${cs['cbam_net_after_tw_twd_opt']:,} (after Art. 9 TW fee credit)")
    print("-" * 96)
    print(f"Export 3-Sheet Live-Formula Excel (.xlsx) & Executive Portfolio PDF (.pdf): {DEFAULT_BASE_URL}/?tab=boq#boq-portfolio-card")
    return 0


def cmd_green(archetype: str, csv_path: str, sector: str, as_json: bool, mcp_url: str) -> int:
    """Run Taiwan Public Works Circular Economy, Recycled Aggregates & Green Procurement compliance audit."""
    args: dict[str, Any] = {"archetype": archetype, "sector_preference": sector}
    if csv_path:
        p = Path(csv_path)
        if not p.is_file():
            print(f"File not found: {csv_path}", file=sys.stderr)
            return 1
        args["boq_csv"] = p.read_text(encoding="utf-8-sig")
    st, data = _call_mcp_tool("audit_green_procurement_circularity", args, mcp_url=mcp_url)
    if st != 200 or as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=sys.stdout if st == 200 else sys.stderr)
        return 0 if st == 200 else 1
    gp = data.get("green_procurement") or {}
    print(
        f"INLUX CivESG Green Procurement & Recycled Aggregates Audit — {data.get('project_name', '')}\n"
        f"Score: {gp.get('readiness_score', 0)}/100 ({gp.get('compliance_grade', '-')}) | Net Reduction: -{data.get('net_reduction_pct', 0)}%"
    )
    print("-" * 96)
    for pl in gp.get("pillars") or []:
        if pl.get("applicable"):
            print(
                f"  [{pl['status']:<6}] {pl['title']:<26} "
                f"base={pl['baseline_adoption_pct']:>5.1f}% -> opt={pl['optimized_adoption_pct']:>5.1f}% | "
                f"{pl['green_qty_display']} (saved {pl['carbon_saved_tco2e']:,.2f}t)"
            )
        else:
            print(f"  [N/A   ] {pl['title']:<26} (not applicable to this BOQ)")
    print("-" * 96)
    print(f"Export 1-Click 9-File PE Stamp Submission Bundle (.zip) & PE Audit Appendix (.docx): {DEFAULT_BASE_URL}/?tab=boq#workbench")
    return 0


def cmd_earthwork(archetype: str, csv_path: str, as_json: bool, mcp_url: str) -> int:
    """Auto-detect PCCES earthwork cut-fill net spoil, concrete mixer A4 haulage & equipment diesel opportunities."""
    args: dict[str, Any] = {"archetype": archetype}
    if csv_path:
        p = Path(csv_path)
        if not p.is_file():
            print(f"File not found: {csv_path}", file=sys.stderr)
            return 1
        args["boq_csv"] = p.read_text(encoding="utf-8-sig")
    st, data = _call_mcp_tool("detect_boq_earthwork_haul", args, mcp_url=mcp_url)
    if st != 200 or as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=sys.stdout if st == 200 else sys.stderr)
        return 0 if st == 200 else 1
    ew = data.get("earthwork_haul_suggestions") or {}
    print(
        f"INLUX CivESG Auto Earthwork & A4 Haul Detector — {data.get('project_name', '')}\n"
        f"Detected: {ew.get('summary_zh', '-')}\n"
        f"Total Potential A4/A5 Reduction: -{ew.get('total_potential_reduction_tco2e', 0):,.3f} tCO2e"
    )
    print("-" * 96)
    for row in ew.get("suggested_haul_items") or []:
        print(
            f"  [{row['preset_id']:<20}] {row['label']} | "
            f"base={row['base_qty']:,.1f}@{row['base_distance_km']}km -> opt={row['opt_qty']:,.1f}@{row['opt_distance_km']}km | "
            f"-{row['potential_reduction_tco2e']:,.3f} tCO2e"
        )
    print("-" * 96)
    print(f"1-Click Apply to A4 Panel & Export PE Stamp ZIP Bundles: {DEFAULT_BASE_URL}/?tab=boq#workbench")
    return 0


def cmd_audit(archetype: str, csv_path: str, sector: str, as_json: bool, mcp_url: str) -> int:
    """Run Taiwan PCC 2027 8-point Design/Construction Carbon Self-Audit + BOQ Unit-Price Budget LCC."""
    args: dict[str, Any] = {"archetype": archetype, "sector_preference": sector}
    if csv_path:
        p = Path(csv_path)
        if not p.is_file():
            print(f"File not found: {csv_path}", file=sys.stderr)
            return 1
        args["boq_csv"] = p.read_text(encoding="utf-8-sig")
    st, data = _call_mcp_tool("evaluate_pcc_carbon_self_audit", args, mcp_url=mcp_url)
    if st != 200 or as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=sys.stdout if st == 200 else sys.stderr)
        return 0 if st == 200 else 1
    sa = data.get("pcc_self_audit") or {}
    lcc = data.get("lcc_budget_summary") or {}
    print(
        f"INLUX CivESG PCC 2027 Carbon Self-Audit — {data.get('project_name', '')}\n"
        f"Score: {sa.get('score_0_100', 0)}/100 ({sa.get('grade_zh', '-')}) | "
        f"Design {sa.get('design_stage_score', 0)}/{sa.get('design_stage_max', 65)} | "
        f"Construction {sa.get('construction_stage_score', 0)}/{sa.get('construction_stage_max', 35)} | "
        f"Net Reduction: -{data.get('net_reduction_pct', 0)}%"
    )
    if int(lcc.get("boq_contract_budget_ntd") or 0) > 0:
        print(
            f"BOQ Budget: NT${int(lcc['boq_contract_budget_ntd']):,} | "
            f"Budget Impact: {float(lcc.get('budget_impact_pct') or 0.0):+.2f}% | "
            f"Carbon Intensity: {lcc.get('baseline_carbon_intensity_per_m_ntd')} -> {lcc.get('low_carbon_intensity_per_m_ntd')} t/M-NTD"
        )
    print("-" * 102)
    for ck in sa.get("checks") or []:
        print(f"  [{ck['id']} | {ck['status']:<4} | {ck['points']:>2}/{ck['max_points']:<2}] {ck['title']} -> {ck['actual']}")
    print("-" * 102)
    print(f"Export 1-Click 9-File PE Stamp Bundle (.zip) + Dual-Track LEBR: {DEFAULT_BASE_URL}/?tab=boq#workbench")
    return 0


def cmd_scurve(csv_path: str, use_demo: bool, sector: str, diesel_budget: float | None, as_json: bool, mcp_url: str) -> int:
    """Track Taiwan 2027 construction monthly valuation progress carbon S-Curve (CPI-C & EAC-CO2e)."""
    args: dict[str, Any] = {"use_demo": bool(use_demo or not csv_path), "sector_preference": sector}
    if csv_path:
        p = Path(csv_path)
        if not p.is_file():
            print(f"File not found: {csv_path}", file=sys.stderr)
            return 1
        args["progress_csv"] = p.read_text(encoding="utf-8-sig")
        args["use_demo"] = False
    if diesel_budget is not None:
        args["contract_diesel_budget_l"] = diesel_budget
    st, data = _call_mcp_tool("track_construction_carbon_scurve", args, mcp_url=mcp_url)
    if st != 200 or as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=sys.stdout if st == 200 else sys.stderr)
        return 0 if st == 200 else 1
    s = data.get("summary") or {}
    print(
        f"INLUX CivESG Construction Carbon S-Curve — {data.get('project_name', '')}\n"
        f"Latest: {s.get('latest_period_label', '-')} ({s.get('latest_period_date', '-')}) | "
        f"Progress: {s.get('actual_physical_progress_pct', 0)}% (Planned {s.get('planned_cum_progress_pct', 0)}%) | "
        f"CPI-C: {float(s.get('cpi_carbon') or 1.0):.3f} ({s.get('status_zh', '-')})\n"
        f"Contract Base/Target: {float(s.get('contract_baseline_tco2e') or 0):,.1f} / {float(s.get('contract_target_tco2e') or 0):,.1f} tCO2e "
        f"| Actual: {float(s.get('actual_cum_net_tco2e') or 0):,.1f} t | EAC: {float(s.get('eac_net_tco2e') or 0):,.1f} t (-{float(s.get('eac_reduction_vs_baseline_pct') or 0):.2f}%)"
    )
    print("-" * 102)
    for pr in data.get("periods") or []:
        print(
            f"  {pr['period_label']:<6} {pr['period_date']:<9} | Prog {pr['actual_progress_pct']:>5.1f}% | "
            f"Target {pr['earned_target_cum_tco2e']:>7.1f}t | Actual {pr['actual_cum_net_tco2e']:>7.1f}t | "
            f"Var {pr['variance_vs_earned_tco2e']:>+6.1f}t | CPI {pr['cpi_carbon']:.3f} [{pr['status_zh']}]"
        )
    print("-" * 102)
    print(f"Export Free 1-Page S-Curve Brief PDF / Live Excel / Word Monthly Report: {DEFAULT_BASE_URL}/?tab=scurve&demo=1#boq-scurve-card")
    return 0


def cmd_dqi(file_path: str, use_demo: bool, sector: str, as_json: bool, mcp_url: str) -> int:
    """Audit Taiwan e-PCCES <ETenderSheet> XML UPA explosion & EC3 2.0-grade Data Quality Indicator (DQI)."""
    args: dict[str, Any] = {"use_demo": bool(use_demo or not file_path), "sector_preference": sector}
    if file_path:
        p = Path(file_path)
        if not p.is_file():
            print(f"File not found: {file_path}", file=sys.stderr)
            return 1
        raw = p.read_text(encoding="utf-8-sig", errors="replace")
        if p.suffix.lower() == ".xml" or raw.lstrip().startswith("<"):
            args["boq_xml"] = raw
        else:
            args["boq_csv"] = raw
        args["use_demo"] = False
    st, data = _call_mcp_tool("audit_pcces_data_quality", args, mcp_url=mcp_url)
    if st != 200 or as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=sys.stdout if st == 200 else sys.stderr)
        return 0 if st == 200 else 1
    dqi = data.get("dqi") or {}
    diag = data.get("parse_diagnostics") or {}
    cc = data.get("cost_weighted_coverage_pct")
    cc_s = f"{cc:.1f}%" if cc is not None else "N/A"
    print(
        f"INLUX CivESG PCCES UPA & EC3-Grade DQI Audit\n"
        f"  DQI Score      : {dqi.get('score_0_100', 0)}/100 ({dqi.get('grade_zh', '-')})\n"
        f"  Match Coverage : Raw {data.get('match_rate_pct', 0)}% | Physical {data.get('physical_match_rate_pct', 0)}% | Cost-Weighted {cc_s}\n"
        f"  UPA Explosion  : {diag.get('upa_exploded_parent_count', 0)} composite PayItems -> {diag.get('upa_exploded_child_count', 0)} physical materials (0 double-counting)\n"
        f"  Net Emission   : {float(data.get('net_emission_tco2e') or 0):,.3f} tCO2e | Tier 1 Share: {dqi.get('tier1_emission_share_pct', 0)}%"
    )
    print(f"Full Interactive Workbench: {DEFAULT_BASE_URL}/?tab=boq#workbench")
    return 0


def forward_stdio(endpoint: str) -> None:
    """Line-delimited MCP JSON-RPC 2.0 stdio bridge -> INLUX CivESG Streamable HTTP /mcp."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        req = urllib.request.Request(
            endpoint,
            data=line.encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": USER_AGENT},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                if resp.status == 202:
                    continue
                out = resp.read().decode("utf-8", errors="replace").strip()
                if out:
                    sys.stdout.write(out + "\n")
                    sys.stdout.flush()
        except urllib.error.HTTPError as he:
            err_body = he.read().decode("utf-8", errors="replace")
            try:
                req_id = json.loads(line).get("id")
            except Exception:
                req_id = None
            err = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": f"HTTP {he.code}: {err_body[:400]}"}}
            sys.stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
            sys.stdout.flush()
        except Exception as exc:
            err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32000, "message": str(exc)}}
            sys.stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
            sys.stdout.flush()


def main_mcp(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="INLUX CivESG MCP Stdio-to-Streamable-HTTP Bridge")
    parser.add_argument("--version", action="version", version=f"inlux-civesg {__version__}")
    parser.add_argument("--endpoint", default=os.environ.get("CIVESG_MCP_URL", DEFAULT_MCP_URL))
    args = parser.parse_args(argv)
    forward_stdio(args.endpoint)


def main(argv: list[str] | None = None) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        argv = ["--help"]

    parser = argparse.ArgumentParser(
        prog="civesg",
        description="INLUX CivESG — Taiwan PCC eid=9599 Carbon Factors, 2027 LEBR & MOEA 2026 Electrical CLI + MCP Bridge",
    )
    parser.add_argument("--version", action="version", version=f"inlux-civesg {__version__}")
    parser.add_argument("--endpoint", default=os.environ.get("CIVESG_MCP_URL", DEFAULT_MCP_URL), help="Override MCP endpoint URL")
    sub = parser.add_subparsers(dest="command")

    p_s = sub.add_parser("search", help="Search 14,841 official Taiwan PCC eid=9599 carbon emission factors")
    p_s.add_argument("query", help="Keyword or code (e.g. '預拌混凝土 280', 'SD420W', '再生瀝青', '植樹')")
    p_s.add_argument("--sector", default="", help="Optional engineering sector (e.g. '水利工程', '公路工程')")
    p_s.add_argument("--limit", type=int, default=10)
    p_s.add_argument("--include-zero", action="store_true", help="Include official zero-factor rows")
    p_s.add_argument("--json", action="store_true")

    p_c = sub.add_parser("code", help="Look up an exact PCCES code and official lower-carbon replacements")
    p_c.add_argument("pcces_code", help="Exact PCCES code (e.g. 0331027003, 0321060075)")
    p_c.add_argument("--json", action="store_true")

    p_i = sub.add_parser("ifc", help="100% offline native ISO-10303-21 .ifc STEP 3D geometry & QTO -> Taiwan PCCES BOQ")
    p_i.add_argument("ifc_file", help="Path to Revit / ArchiCAD / Tekla .ifc file")
    p_i.add_argument("--to-csv", default="", help="Optional output path to save UTF-8 BOM PCCES BOQ CSV")
    p_i.add_argument("--json", action="store_true")

    p_epd = sub.add_parser("epd", help="List Taiwan 2027 supplier ISO 14067 / EPD reference presets")
    p_epd.add_argument("--json", action="store_true")

    p_l = sub.add_parser("lebr", help="Pre-assess 2027-07-01 mandatory LEBR CFR reduction rate, grade & TABC fees")
    p_l.add_argument("--tfa", type=float, default=6500.0, help="Total floor area in m2")
    p_l.add_argument("--strength", default="280", choices=["210", "280", "350", "420"])
    p_l.add_argument("--admix", default="mix20", choices=["none", "mix20", "mix50"])
    p_l.add_argument("--concrete-m3", type=float, default=0.0)
    p_l.add_argument("--epd-concrete", type=float, default=0.0, help="Optional supplier ISO 14067 / EPD concrete factor (kgCO2e/m3, e.g. 310)")
    p_l.add_argument("--rebar-ton", type=float, default=0.0)
    p_l.add_argument("--rebar-opt-pct", type=float, default=5.0)
    p_l.add_argument("--trees", type=int, default=80)
    p_l.add_argument("--json", action="store_true")

    p_h = sub.add_parser("haul", help="Calculate earthwork dump-truck haul & construction diesel carbon reduction")
    p_h.add_argument("--m3", type=float, default=10000.0)
    p_h.add_argument("--base-km", type=float, default=20.0)
    p_h.add_argument("--opt-km", type=float, default=8.0)
    p_h.add_argument("--base-diesel", type=float, default=0.0)
    p_h.add_argument("--opt-diesel", type=float, default=0.0)
    p_h.add_argument("--json", action="store_true")

    p_e = sub.add_parser("elec", help="Run any of 7 Taiwan MOEA 2026-11-04 User Electrical Installation Code solvers")
    p_e.add_argument("calc_type", choices=list(ELECTRICAL_CALCS))
    p_e.add_argument("--params", required=True, help="JSON parameter object")

    p_df = sub.add_parser("diff", help="Compare two .civesg.json snapshots for change-order carbon variance attribution")
    p_df.add_argument("before_file", nargs="?", default="", help="Before (original contract) .civesg.json")
    p_df.add_argument("after_file", nargs="?", default="", help="After (change-order) .civesg.json")
    p_df.add_argument("--demo", action="store_true", help="Run built-in Taiwan change-order demo")
    p_df.add_argument("--scenario", default="baseline", choices=["baseline", "low_carbon"])
    p_df.add_argument("--json", action="store_true")

    p_tl = sub.add_parser("timeline", help="Track multi-revision V0->V1->V2->Vn change-order carbon trajectories (2-12 snapshots)")
    p_tl.add_argument("files", nargs="*", help="Chronologically ordered .civesg.json snapshot files")
    p_tl.add_argument("--demo", action="store_true", help="Run built-in 4-stage Taiwan public works lifecycle demo (V0->V3)")
    p_tl.add_argument("--scenario", default="baseline", choices=["baseline", "low_carbon"])
    p_tl.add_argument("--json", action="store_true")

    p_pf = sub.add_parser("portfolio", help="Aggregate multiple .civesg.json projects + EU CBAM cement/steel crosswalk")
    p_pf.add_argument("files", nargs="*", help="One or more .civesg.json project snapshot files")
    p_pf.add_argument("--demo", action="store_true", help="Run built-in 4-project Taiwan contractor portfolio demo")
    p_pf.add_argument("--eu-ets", type=float, default=85.0, help="EU ETS reference price EUR/tCO2e (default 85)")
    p_pf.add_argument("--fx", type=float, default=35.0, help="EUR/TWD exchange rate (default 35)")
    p_pf.add_argument("--tw-fee", type=float, default=300.0, help="Taiwan carbon fee NT$/tCO2e (default 300)")
    p_pf.add_argument("--json", action="store_true")

    p_gr = sub.add_parser("green", help="Audit Taiwan public works circular economy, recycled aggregates (RAP/CLSM) & green procurement readiness")
    p_gr.add_argument("--archetype", default="hydraulic", choices=["hydraulic", "road_ac", "rc_building", "sewer_culvert"])
    p_gr.add_argument("--csv", dest="csv_path", default="", help="Optional local BOQ CSV file to audit")
    p_gr.add_argument("--sector", default="水利工程", help="Preferred PCC sector")
    p_gr.add_argument("--json", action="store_true")

    p_ew = sub.add_parser("earthwork", help="Auto-detect BOQ excavation/backfill net spoil, concrete mixer A4 haulage & diesel opportunities")
    p_ew.add_argument("--archetype", default="hydraulic", choices=["hydraulic", "road_ac", "rc_building", "sewer_culvert"])
    p_ew.add_argument("--csv", dest="csv_path", default="", help="Optional local BOQ CSV file to scan")
    p_ew.add_argument("--json", action="store_true")

    p_au = sub.add_parser("audit", help="Run Taiwan PCC 2027 8-point design/construction carbon self-audit & BOQ unit-price LCC")
    p_au.add_argument("--archetype", default="hydraulic", choices=["hydraulic", "road_ac", "rc_building", "sewer_culvert"])
    p_au.add_argument("--csv", dest="csv_path", default="", help="Optional local BOQ CSV file to audit")
    p_au.add_argument("--sector", default="水利工程", help="Preferred PCC sector")
    p_au.add_argument("--json", action="store_true")

    p_sc = sub.add_parser("scurve", help="Track construction monthly valuation carbon S-Curve, CPI-C & EAC-CO2e")
    p_sc.add_argument("--demo", action="store_true", help="Run built-in 6-period Taiwan pumping station monthly valuation S-Curve demo")
    p_sc.add_argument("--csv", dest="csv_path", default="", help="Optional local period valuation CSV file")
    p_sc.add_argument("--sector", default="水利工程", help="Preferred PCC sector for blank factor lookups")
    p_sc.add_argument("--diesel-budget", type=float, default=None, help="Optional contract diesel budget (L)")
    p_sc.add_argument("--json", action="store_true")

    p_dq = sub.add_parser("dqi", help="Audit Taiwan e-PCCES XML UPA explosion & EC3 2.0-grade Data Quality Indicator (DQI)")
    p_dq.add_argument("--demo", action="store_true", help="Run built-in Taiwan <ETenderSheet> XML + CostBreakdownList UPA demo")
    p_dq.add_argument("--file", dest="file_path", default="", help="Optional local .xml or .csv BOQ file")
    p_dq.add_argument("--sector", default="水利工程", help="Preferred PCC sector")
    p_dq.add_argument("--json", action="store_true")

    p_m = sub.add_parser("mcp", help="Run MCP JSON-RPC 2.0 stdio bridge for Claude Desktop / Cursor / Windsurf")
    p_m.add_argument("--endpoint", dest="mcp_endpoint", default="")

    args = parser.parse_args(argv)
    ep = args.endpoint
    if args.command == "search":
        raise SystemExit(cmd_search(args.query, args.sector, args.limit, args.include_zero, args.json, ep))
    if args.command == "code":
        raise SystemExit(cmd_code(args.pcces_code, args.json, ep))
    if args.command == "ifc":
        raise SystemExit(cmd_ifc(args.ifc_file, args.to_csv, args.json))
    if args.command == "epd":
        raise SystemExit(cmd_epd(args.json, ep))
    if args.command == "lebr":
        raise SystemExit(cmd_lebr(args.tfa, args.strength, args.admix, args.concrete_m3, args.rebar_ton, args.rebar_opt_pct, args.trees, args.epd_concrete, args.json, ep))
    if args.command == "haul":
        raise SystemExit(cmd_haul(args.m3, args.base_km, args.opt_km, args.base_diesel, args.opt_diesel, args.json, ep))
    if args.command == "elec":
        raise SystemExit(cmd_elec(args.calc_type, args.params, ep))
    if args.command == "diff":
        raise SystemExit(cmd_diff(args.before_file, args.after_file, args.demo, args.scenario, args.json, ep))
    if args.command == "timeline":
        raise SystemExit(cmd_timeline(args.files, args.demo, args.scenario, args.json, ep))
    if args.command == "portfolio":
        raise SystemExit(cmd_portfolio(args.files, args.demo, args.eu_ets, args.fx, args.tw_fee, args.json, ep))
    if args.command == "green":
        raise SystemExit(cmd_green(args.archetype, args.csv_path, args.sector, args.json, ep))
    if args.command == "earthwork":
        raise SystemExit(cmd_earthwork(args.archetype, args.csv_path, args.json, ep))
    if args.command == "audit":
        raise SystemExit(cmd_audit(args.archetype, args.csv_path, args.sector, args.json, ep))
    if args.command == "scurve":
        raise SystemExit(cmd_scurve(args.csv_path, args.demo, args.sector, args.diesel_budget, args.json, ep))
    if args.command == "dqi":
        raise SystemExit(cmd_dqi(args.file_path, args.demo, args.sector, args.json, ep))
    if args.command == "mcp":
        forward_stdio(args.mcp_endpoint or ep)
        return
    parser.print_help()


if __name__ == "__main__":
    main()
