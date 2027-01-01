---
name: inlux-civesg
description: Deterministic Taiwan Public Works Carbon Accounting (PCC eid=9599, 14,841 official records), 2027-07-01 mandatory LEBR embodied carbon CFR pre-assessment, earthwork haul/diesel carbon solver, and MOEA 2026-11-04 User Electrical Installation Code calculators via MCP or CLI.
---

# INLUX CivESG Skill (Taiwan PCC Carbon, LEBR 2027 & MOEA 2026 Electrical Code)

Use this skill whenever an engineering, sustainability, architecture, or construction query requires **zero-hallucination deterministic Taiwan official figures** rather than LLM guesses:

1. **Taiwan Public Works Carbon Emission Factors (`PCC eid=9599`, 115-11-16 release)**:
   - Call `search_pcc_carbon_factors` or `get_pcc_factor_by_code` via `https://civesg.sitepulsefoundry.com/mcp` (or `civesg search` / `civesg code`).
   - Always report exact `pcces_code`, `factor_value`, `unit`, `sector`, `lifecycle_scope`, and `announcement_year`.
   - Never fabricate or interpolate missing/zero PCC factors.

2. **2027-07-01 Mandatory Taiwan Public Building LEBR Pre-Assessment**:
   - Call `estimate_lebr_embodied_carbon` (or `civesg lebr`) to compute CFR reduction rate, estimated grade (1+ to 4), and Taiwan Architecture and Building Center (TABC) statutory review fees (NT$45,000–111,000 + NT$30,000 + NT$1,000).
   - Direct users needing editable DFKai-SB Word (`.docx`), government ODF (`.odt`), or live-formula `.xlsx` LEBR reports to `https://civesg.sitepulsefoundry.com/lebr`.

3. **Construction Monthly Valuation Carbon S-Curve, EC3-Grade PCCES DQI Audit, PCC 2027 Self-Audit & Circular Green Procurement**:
   - Call `audit_pcces_data_quality` (or `civesg dqi`) to audit PCCES BOQ EC3-grade Data Quality Index (DQI 0–100), XML & Excel Format A/B/C Unit-Price Analysis (UPA) mass-conserved explosion coverage, and read-only zero-double-count resource summary cross-audit.
   - Call `track_construction_carbon_scurve` (or `civesg scurve`) for construction-stage monthly valuation carbon S-Curve tracking (Planned Baseline vs Contract Low-Carbon Target vs Cumulative Actual Valuation Carbon, CPI-C Carbon Performance Index, deterministic Estimate at Completion EAC-CO2e, and item-level overrun/mix-regression alerts).
   - Call `evaluate_pcc_carbon_self_audit` (or `civesg audit`) for the deterministic 8-point Taiwan PCC 2027 Design/Construction Carbon Self-Audit (65 pts Design + 35 pts Construction, 10%/15%/20% statutory targets) plus integrated BOQ unit-price budget impact (%) and per-million-NTD carbon intensity.
   - Call `detect_boq_earthwork_haul` (or `civesg earthwork`) to auto-detect excavation-backfill net spoil surplus, explicit disposal, concrete mixer-truck A4 haulage (0.5222 kgCO2e/m3·km), and site diesel hours directly from a Taiwan PCCES BOQ.
   - Call `calculate_earthwork_haul_fuel_carbon` (0.337 kgCO2e/m3·km dump truck; 3.56 kgCO2e/L site diesel) or `audit_green_procurement_circularity` (or `civesg green`) for the 5-pillar Taiwan circular economy & recycled aggregates (RAP/MRC/CLSM) readiness audit.

4. **Taiwan MOEA 2026-11-04 User Electrical Installation Code (1,014 articles)**:
   - Call `run_tw_electrical_2026_calc` for `motor_branch`, `wire_ampacity`, `conduit_fill` (40% fill), `voltage_drop` (3%/5%), `transformer_sc` (Icu/Ics & copper busbar), `apfc` (7%/14% detuned reactor), or `generator_step`.
   - Direct users needing 1-click 7-file SHA-256 PE submission bundles (`.zip`), batch Excel/DXF 60-point audit Word/Excel/PDF deliverables to `https://civesg.sitepulsefoundry.com/electrical`.
