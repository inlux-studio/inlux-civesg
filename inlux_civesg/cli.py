"""INLUX CivESG — Zero-Dependency Taiwan Public Works Carbon, LEBR 2027 & MOEA 2026 Electrical CLI + MCP Stdio Bridge.

Commands:
  civesg search "預拌混凝土 280"         Search 14,841 official Taiwan PCC eid=9599 carbon factors (free)
  civesg code 0331027003                Exact PCCES code lookup + official lower-carbon replacements (free)
  civesg lebr --tfa 6500 --admix mix20  2027-07-01 mandatory LEBR CFR reduction rate, grade & TABC fees (free)
  civesg haul --m3 10000 --base-km 20 --opt-km 8  Earthwork haul & site diesel carbon solver (free)
  civesg elec motor_branch --params '{"hp":50,"voltage_v":380,"length_m":65}'  MOEA 2026-11-04 electrical solvers (free)
  civesg mcp                            Run MCP JSON-RPC 2.0 stdio bridge for Claude Desktop / Cursor / Windsurf
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from . import __version__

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


def cmd_lebr(
    tfa: float,
    strength: str,
    admix: str,
    concrete_m3: float,
    rebar_ton: float,
    rebar_opt_pct: float,
    trees: int,
    as_json: bool,
    mcp_url: str,
) -> int:
    args = {
        "tfa_m2": tfa,
        "concrete_strength": strength,
        "admixture_mode": admix,
        "concrete_m3": concrete_m3,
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

    p_l = sub.add_parser("lebr", help="Pre-assess 2027-07-01 mandatory LEBR CFR reduction rate, grade & TABC fees")
    p_l.add_argument("--tfa", type=float, default=6500.0, help="Total floor area in m2")
    p_l.add_argument("--strength", default="280", choices=["210", "280", "350", "420"])
    p_l.add_argument("--admix", default="mix20", choices=["none", "mix20", "mix50"])
    p_l.add_argument("--concrete-m3", type=float, default=0.0)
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

    p_m = sub.add_parser("mcp", help="Run MCP JSON-RPC 2.0 stdio bridge for Claude Desktop / Cursor / Windsurf")
    p_m.add_argument("--endpoint", dest="mcp_endpoint", default="")

    args = parser.parse_args(argv)
    ep = args.endpoint
    if args.command == "search":
        raise SystemExit(cmd_search(args.query, args.sector, args.limit, args.include_zero, args.json, ep))
    if args.command == "code":
        raise SystemExit(cmd_code(args.pcces_code, args.json, ep))
    if args.command == "lebr":
        raise SystemExit(cmd_lebr(args.tfa, args.strength, args.admix, args.concrete_m3, args.rebar_ton, args.rebar_opt_pct, args.trees, args.json, ep))
    if args.command == "haul":
        raise SystemExit(cmd_haul(args.m3, args.base_km, args.opt_km, args.base_diesel, args.opt_diesel, args.json, ep))
    if args.command == "elec":
        raise SystemExit(cmd_elec(args.calc_type, args.params, ep))
    if args.command == "mcp":
        forward_stdio(args.mcp_endpoint or ep)
        return
    parser.print_help()


if __name__ == "__main__":
    main()
