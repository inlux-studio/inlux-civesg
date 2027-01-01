"""
胤光 CivESG (INLUX CivESG) — 純 Python 零相依原生 .ifc (ISO-10303-21 STEP) 3D BIM 工程量與幾何體積解析引擎（v3.10）

100% 離線確定性解析、無需笨重 C++ ifcopenshell，適用 Revit / ArchiCAD / Tekla / Allplan 匯出之 IFC2X3 / IFC4 / IFC4X3 模型：
1. 自動偵測 IFCUNITASSIGNMENT（支援 mm 毫米 / cm / m / ft / in 專案單位精準換算至 m³ / m² / T）。
2. 完整解碼 IFC 繁體中文 Unicode 跳脫字元（\\X2\\...\\X0\\ UTF-16BE、\\X4\\、\\S\\）。
3. 雙軌工程量擷取：
   - Track A：優先讀取顯式 IfcElementQuantity (BaseQuantities: NetVolume / GrossVolume / NetArea / NetWeight) 與 IfcPropertySet；
   - Track B：當匯出模型缺少 BaseQuantities 時，自動啟動純 Python 3D STEP 幾何體積計算
     （IfcExtrudedAreaSolid 支援矩形/中空矩形/圓形/中空圓/H 型鋼 IShape/L/T/U 型鋼/多邊形 Shoelace 含孔洞、
     IfcSweptDiskSolid、IfcMappedItem、IfcBooleanClippingResult、IfcBoundingBox，並自動扣除 IfcRelVoidsElement 門窗開孔體積）。
4. 確定性橋接至行政院公共工程委員會 eid=9599 官方編碼（全強度 140~420 混凝土、SD420W/SD280W 鋼筋、H 型鋼 7.85 T/m³、普通模板、瀝青舖面），
   並產出完整可稽核之解析診斷（QTO 筆數、3D 幾何補算筆數、門窗開孔扣除數與元件類別統計）。
"""
from __future__ import annotations

import math
import re
from typing import Any, Callable

STEEL_DENSITY_TON_PER_M3 = 7.850

SUPPORTED_BUILDING_CLASSES: dict[str, str] = {
    "IFCWALL": "IfcWall",
    "IFCWALLSTANDARDCASE": "IfcWallStandardCase",
    "IFCWALLELEMENTEDCASE": "IfcWallElementedCase",
    "IFCSLAB": "IfcSlab",
    "IFCSLABSTANDARDCASE": "IfcSlabStandardCase",
    "IFCSLABELEMENTEDCASE": "IfcSlabElementedCase",
    "IFCCOLUMN": "IfcColumn",
    "IFCCOLUMNSTANDARDCASE": "IfcColumnStandardCase",
    "IFCBEAM": "IfcBeam",
    "IFCBEAMSTANDARDCASE": "IfcBeamStandardCase",
    "IFCFOOTING": "IfcFooting",
    "IFCPILE": "IfcPile",
    "IFCSTAIR": "IfcStair",
    "IFCSTAIRFLIGHT": "IfcStairFlight",
    "IFCROOF": "IfcRoof",
    "IFCRAMP": "IfcRamp",
    "IFCRAMPFLIGHT": "IfcRampFlight",
    "IFCREINFORCINGBAR": "IfcReinforcingBar",
    "IFCREINFORCINGMESH": "IfcReinforcingMesh",
    "IFCMEMBER": "IfcMember",
    "IFCMEMBERSTANDARDCASE": "IfcMemberStandardCase",
    "IFCPLATE": "IfcPlate",
    "IFCPLATESTANDARDCASE": "IfcPlateStandardCase",
    "IFCCOVERING": "IfcCovering",
    "IFCPAVEMENT": "IfcPavement",
    "IFCCIVILELEMENT": "IfcCivilElement",
    "IFCBUILDINGELEMENTPROXY": "IfcBuildingElementProxy",
}

_ENTITY_LINE_RE = re.compile(r"^#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*)\)$", re.DOTALL)
_SCHEMA_RE = re.compile(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", re.IGNORECASE)
_X2_RE = re.compile(r"\\X2\\([0-9A-Fa-f]+)\\X0\\")
_X4_RE = re.compile(r"\\X4\\([0-9A-Fa-f]+)\\X0\\")
_X1_RE = re.compile(r"\\X\\([0-9A-Fa-f]{2})")
_S_RE = re.compile(r"\\S\\(.)")
_REF_RE = re.compile(r"^#(\d+)$")
_CARTESIAN_PT_RE = re.compile(r"\(\s*([^()]+)\s*\)")

_SI_PREFIX_SCALE: dict[str, float] = {
    "EXA": 1e18,
    "PETA": 1e15,
    "TERA": 1e12,
    "GIGA": 1e9,
    "MEGA": 1e6,
    "KILO": 1e3,
    "HECTO": 1e2,
    "DECA": 1e1,
    "DECI": 1e-1,
    "CENTI": 1e-2,
    "MILLI": 1e-3,
    "MICRO": 1e-6,
    "NANO": 1e-9,
}


def decode_ifc_string(raw: str) -> str:
    """解碼 STEP 字串跳脫碼（含 Revit/ArchiCAD 繁體中文 \\X2\\...\\X0\\ UTF-16BE）。"""
    if not raw:
        return ""
    s = raw.replace("''", "'")
    if "\\" not in s:
        return s

    def _dec_x2(m: re.Match[str]) -> str:
        hx = m.group(1)
        try:
            return bytes.fromhex(hx).decode("utf-16-be", errors="replace")
        except Exception:
            return m.group(0)

    def _dec_x4(m: re.Match[str]) -> str:
        hx = m.group(1)
        try:
            return bytes.fromhex(hx).decode("utf-32-be", errors="replace")
        except Exception:
            return m.group(0)

    def _dec_x1(m: re.Match[str]) -> str:
        try:
            return bytes.fromhex(m.group(1)).decode("latin-1")
        except Exception:
            return m.group(0)

    def _dec_s(m: re.Match[str]) -> str:
        return chr(ord(m.group(1)) + 128)

    s = _X2_RE.sub(_dec_x2, s)
    s = _X4_RE.sub(_dec_x4, s)
    s = _X1_RE.sub(_dec_x1, s)
    s = _S_RE.sub(_dec_s, s)
    return s


def _strip_step_comments(text: str) -> str:
    """安全移除 STEP /* ... */ 註解（忽略單引號字串內部）。"""
    if "/*" not in text:
        return text
    out: list[str] = []
    i = 0
    n = len(text)
    in_str = False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if ch == "'":
                if i + 1 < n and text[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                in_str = False
            i += 1
        else:
            if ch == "'":
                in_str = True
                out.append(ch)
                i += 1
            elif ch == "/" and i + 1 < n and text[i + 1] == "*":
                end = text.find("*/", i + 2)
                if end < 0:
                    break
                i = end + 2
            else:
                out.append(ch)
                i += 1
    return "".join(out)


def _split_top_level(args_str: str) -> list[str]:
    """依頂層逗號切分 STEP 參數（保留括號巢狀與引號字串）。"""
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    in_str = False
    i = 0
    n = len(args_str)
    while i < n:
        ch = args_str[i]
        if in_str:
            cur.append(ch)
            if ch == "'":
                if i + 1 < n and args_str[i + 1] == "'":
                    cur.append("'")
                    i += 2
                    continue
                in_str = False
        else:
            if ch == "'":
                in_str = True
                cur.append(ch)
            elif ch == "(":
                depth += 1
                cur.append(ch)
            elif ch == ")":
                depth = max(0, depth - 1)
                cur.append(ch)
            elif ch == "," and depth == 0:
                parts.append("".join(cur).strip())
                cur = []
                i += 1
                continue
            else:
                cur.append(ch)
        i += 1
    tail = "".join(cur).strip()
    if tail or parts:
        parts.append(tail)
    return parts


def _parse_str(tok: str) -> str:
    t = (tok or "").strip()
    if len(t) >= 2 and t[0] == "'" and t[-1] == "'":
        return decode_ifc_string(t[1:-1]).strip()
    return ""


def _parse_enum(tok: str) -> str:
    t = (tok or "").strip()
    if len(t) >= 2 and t[0] == "." and t[-1] == ".":
        return t[1:-1].strip().upper()
    return ""


def _parse_ref(tok: str) -> int | None:
    m = _REF_RE.match((tok or "").strip())
    return int(m.group(1)) if m else None


def _parse_ref_list(tok: str) -> list[int]:
    t = (tok or "").strip()
    if not (t.startswith("(") and t.endswith(")")):
        r = _parse_ref(t)
        return [r] if r is not None else []
    inner = t[1:-1].strip()
    if not inner:
        return []
    out: list[int] = []
    for item in _split_top_level(inner):
        r = _parse_ref(item)
        if r is not None:
            out.append(r)
    return out


def _parse_float(tok: str) -> float | None:
    t = (tok or "").strip()
    if not t or t in ("$", "*"):
        return None
    # Unwrap typed STEP values like IFCREAL(280.0) or IFCVOLUMEMEASURE(12.5)
    if "(" in t and t.endswith(")"):
        inner = t[t.find("(") + 1 : -1].strip()
        return _parse_float(inner)
    try:
        v = float(t)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def _parse_typed_value(tok: str) -> tuple[str, Any]:
    """解析 IFCPROPERTYSINGLEVALUE 內的 NominalValue（如 IFCLABEL('C28') / IFCREAL(12.5)）。"""
    t = (tok or "").strip()
    if not t or t in ("$", "*"):
        return "", None
    if "(" in t and t.endswith(")"):
        tname = t[: t.find("(")].strip().upper()
        inner = t[t.find("(") + 1 : -1].strip()
        if inner.startswith("'") and inner.endswith("'"):
            return tname, _parse_str(inner)
        fv = _parse_float(inner)
        if fv is not None:
            return tname, fv
        return tname, inner
    if t.startswith("'") and t.endswith("'"):
        return "STRING", _parse_str(t)
    fv = _parse_float(t)
    if fv is not None:
        return "REAL", fv
    return "", t


def default_map_ifc_material_to_pcc(material_text: str, unit_norm: str) -> tuple[str, str]:
    """
    獨立確定性 BIM/IFC 材質至台灣工程會 eid=9599 編碼橋接器（零資料庫相依，CLI 與 Web 通用）。
    """
    raw = (material_text or "").strip()
    low = raw.lower()

    # 1. Concrete (M3) — 支援台灣 kgf/cm²、歐規 C20/25~C40/50、fc'210~420
    if unit_norm == "M3" and any(
        k in low for k in ("concrete", "混凝土", "rc", "c14", "c18", "c20", "c21", "c25", "c28", "c30", "c35", "c40", "c42", "fc", "pc")
    ):
        if any(k in low for k in ("420", "c42", "c40/50", "c35/45", "42mpa", "40mpa")):
            return "033102C003", "結構用混凝土，預拌，420kgf/cm2"
        if any(k in low for k in ("350", "c35", "c30/37", "35mpa", "34mpa")):
            return "0331029003", "結構用混凝土，預拌，350kgf/cm2"
        if any(k in low for k in ("280", "c28", "c25/30", "28mpa", "27mpa")):
            return "0331027003", "結構用混凝土，預拌，280kgf/cm2"
        if any(k in low for k in ("245", "c24", "c25", "24mpa")):
            return "0331006003", "結構用混凝土，預拌，245kgf/cm2"
        if any(k in low for k in ("210", "c21", "c20/25", "21mpa", "20mpa")):
            return "0331025003", "結構用混凝土，預拌，210kgf/cm2"
        if any(k in low for k in ("175", "c18", "17mpa")):
            return "0331024003", "結構用混凝土，預拌，175kgf/cm2"
        if any(k in low for k in ("140", "c14", "打底", "blinding", "lean concrete")):
            return "0331023003", "結構用混凝土，預拌，140kgf/cm2"
        # Concrete without explicit strength -> leave code blank for honest engineer confirmation
        return "", raw

    # 2. Rebar (T or KG)
    if unit_norm in ("T", "KG") and any(k in low for k in ("rebar", "reinforcing", "鋼筋", "sd420", "sd280", "sd490", "s420w")):
        if "sd280" in low or "280w" in low:
            return "0321040005", "鋼筋，SD280W"
        return "0321060075", "鋼筋，SD420W，連工帶料"

    # 3. Structural Steel / H-Beam (T or KG)
    if unit_norm in ("T", "KG") and any(
        k in low for k in ("h-beam", "h型鋼", "structural steel", "steel", "鋼構", "鋼樑", "型鋼", "steel truss", "sm490", "sn490", "ss400", "a36", "a992")
    ):
        return "0225500005-62", "H型鋼／結構用鋼材"

    # 4. Formwork (M2)
    if unit_norm == "M2" and any(k in low for k in ("formwork", "模板", "shuttering")):
        return "0311011002", "場鑄結構混凝土用模板，普通模板，一般工程用"

    # 5. Asphalt (T or M3)
    if any(k in low for k in ("asphalt", "瀝青")):
        if unit_norm == "T":
            return "02742000A5", "瀝青混凝土舖面，舖築及滾壓"
        if unit_norm == "M3":
            return "02742ZA221", "瀝青混凝土舖面"

    return "", raw


class _IfcStepDocument:
    """輕量級 ISO-10303-21 STEP 解析容器（惰性參數展開，低記憶體占用）。"""

    def __init__(self, text: str) -> None:
        clean = _strip_step_comments(text)
        m_sch = _SCHEMA_RE.search(clean[:4096])
        self.schema: str = m_sch.group(1).upper() if m_sch else "IFC"
        self.entities: dict[int, tuple[str, str]] = {}
        self._args_cache: dict[int, list[str]] = {}
        self._parse_data_section(clean)

        # Unit scales to SI (m, m², m³, kg)
        self.length_to_m: float = 1.0
        self.length_unit_label: str = "m (METRE)"
        self.area_to_m2: float = 1.0
        self.volume_to_m3: float = 1.0
        self.mass_to_kg: float = 1.0
        self._resolve_units()

        # Relationship maps
        self.elem_to_props: dict[int, list[int]] = {}
        self.elem_to_type: dict[int, int] = {}
        self.obj_to_material: dict[int, int] = {}
        self.host_to_openings: dict[int, list[int]] = {}
        self._index_relationships()

    def _parse_data_section(self, clean: str) -> None:
        idx_data = clean.upper().find("DATA;")
        body = clean[idx_data + 5 :] if idx_data >= 0 else clean
        idx_end = body.upper().find("ENDSEC;")
        if idx_end >= 0:
            body = body[:idx_end]

        # Statement splitter honoring single-quoted strings
        cur: list[str] = []
        in_str = False
        i = 0
        n = len(body)
        while i < n:
            ch = body[i]
            if in_str:
                cur.append(ch)
                if ch == "'":
                    if i + 1 < n and body[i + 1] == "'":
                        cur.append("'")
                        i += 2
                        continue
                    in_str = False
            else:
                if ch == "'":
                    in_str = True
                    cur.append(ch)
                elif ch == ";":
                    stmt = "".join(cur).strip()
                    cur = []
                    if stmt.startswith("#"):
                        m = _ENTITY_LINE_RE.match(stmt)
                        if m:
                            self.entities[int(m.group(1))] = (m.group(2).upper(), m.group(3))
                else:
                    cur.append(ch)
            i += 1

    def get_entity(self, eid: int | None) -> tuple[str, list[str]] | None:
        if eid is None or eid not in self.entities:
            return None
        etype, raw = self.entities[eid]
        args = self._args_cache.get(eid)
        if args is None:
            args = _split_top_level(raw)
            self._args_cache[eid] = args
        return etype, args

    def _resolve_units(self) -> None:
        unit_refs: list[int] = []
        for eid, (etype, _) in self.entities.items():
            if etype == "IFCUNITASSIGNMENT":
                ent = self.get_entity(eid)
                if ent and ent[1]:
                    unit_refs.extend(_parse_ref_list(ent[1][0]))

        if not unit_refs:
            # Fallback: scan standalone IFCSIUNIT definitions
            unit_refs = [eid for eid, (et, _) in self.entities.items() if et in ("IFCSIUNIT", "IFCCONVERSIONBASEDUNIT")]

        for uid in unit_refs:
            ent = self.get_entity(uid)
            if not ent:
                continue
            utype, uargs = ent
            if utype == "IFCSIUNIT" and len(uargs) >= 4:
                dim = _parse_enum(uargs[1])
                prefix = _parse_enum(uargs[2])
                name = _parse_enum(uargs[3])
                scale = _SI_PREFIX_SCALE.get(prefix, 1.0)
                if dim == "LENGTHUNIT" and name == "METRE":
                    self.length_to_m = scale
                    self.length_unit_label = f"{prefix} METRE".strip() if prefix else "m (METRE)"
                    if prefix == "MILLI":
                        self.length_unit_label = "mm (MILLI METRE)"
                    elif prefix == "CENTI":
                        self.length_unit_label = "cm (CENTI METRE)"
                elif dim == "AREAUNIT" and name == "SQUARE_METRE":
                    self.area_to_m2 = scale * scale if prefix else 1.0
                elif dim == "VOLUMEUNIT" and name == "CUBIC_METRE":
                    self.volume_to_m3 = (scale ** 3) if prefix else 1.0
                elif dim == "MASSUNIT" and name == "GRAM":
                    # IFC standard mass unit is KILO GRAM -> 1.0 kg; bare GRAM -> 0.001 kg
                    self.mass_to_kg = scale / 1000.0
            elif utype == "IFCCONVERSIONBASEDUNIT" and len(uargs) >= 4:
                dim = _parse_enum(uargs[1])
                uname = _parse_str(uargs[2]).upper()
                if dim == "LENGTHUNIT":
                    if "FOOT" in uname or "FEET" in uname:
                        self.length_to_m = 0.3048
                        self.length_unit_label = "ft (FOOT)"
                    elif "INCH" in uname:
                        self.length_to_m = 0.0254
                        self.length_unit_label = "in (INCH)"
                    elif "MILLI" in uname:
                        self.length_to_m = 0.001
                        self.length_unit_label = "mm (MILLIMETRE)"
                elif dim == "AREAUNIT":
                    if "FOOT" in uname or "FEET" in uname:
                        self.area_to_m2 = 0.09290304
                elif dim == "VOLUMEUNIT":
                    if "FOOT" in uname or "FEET" in uname:
                        self.volume_to_m3 = 0.0283168466
                elif dim == "MASSUNIT":
                    if "TONNE" in uname or "METRIC TON" in uname:
                        self.mass_to_kg = 1000.0
                    elif "POUND" in uname or "LB" in uname:
                        self.mass_to_kg = 0.45359237

    def _index_relationships(self) -> None:
        for eid, (etype, _) in self.entities.items():
            if etype == "IFCRELDEFINESBYPROPERTIES":
                ent = self.get_entity(eid)
                if not ent or len(ent[1]) < 6:
                    continue
                objs = _parse_ref_list(ent[1][4])
                prop_ref = _parse_ref(ent[1][5])
                if prop_ref is not None:
                    for oid in objs:
                        self.elem_to_props.setdefault(oid, []).append(prop_ref)
            elif etype == "IFCRELDEFINESBYTYPE":
                ent = self.get_entity(eid)
                if not ent or len(ent[1]) < 6:
                    continue
                objs = _parse_ref_list(ent[1][4])
                tref = _parse_ref(ent[1][5])
                if tref is not None:
                    for oid in objs:
                        self.elem_to_type[oid] = tref
            elif etype == "IFCRELASSOCIATESMATERIAL":
                ent = self.get_entity(eid)
                if not ent or len(ent[1]) < 6:
                    continue
                objs = _parse_ref_list(ent[1][4])
                mref = _parse_ref(ent[1][5])
                if mref is not None:
                    for oid in objs:
                        self.obj_to_material[oid] = mref
            elif etype == "IFCRELVOIDSELEMENT":
                ent = self.get_entity(eid)
                if not ent or len(ent[1]) < 6:
                    continue
                host = _parse_ref(ent[1][4])
                opening = _parse_ref(ent[1][5])
                if host is not None and opening is not None:
                    self.host_to_openings.setdefault(host, []).append(opening)

    def _resolve_material_names(self, mref: int | None, depth: int = 0) -> list[str]:
        if mref is None or depth > 6:
            return []
        ent = self.get_entity(mref)
        if not ent:
            return []
        mtype, margs = ent
        if mtype == "IFCMATERIAL":
            nm = _parse_str(margs[0]) if margs else ""
            return [nm] if nm else []
        if mtype == "IFCMATERIALLAYERSETUSAGE" and margs:
            return self._resolve_material_names(_parse_ref(margs[0]), depth + 1)
        if mtype == "IFCMATERIALLAYERSET" and margs:
            layer_refs = _parse_ref_list(margs[0])
            set_name = _parse_str(margs[1]) if len(margs) > 1 else ""
            weighted: list[tuple[float, str]] = []
            for lr in layer_refs:
                lent = self.get_entity(lr)
                if not lent or lent[0] != "IFCMATERIALLAYER" or not lent[1]:
                    continue
                thk = _parse_float(lent[1][1]) if len(lent[1]) > 1 else 0.0
                lnames = self._resolve_material_names(_parse_ref(lent[1][0]), depth + 1)
                for ln in lnames:
                    weighted.append((thk or 0.0, ln))
            weighted.sort(key=lambda x: x[0], reverse=True)
            names = [w[1] for w in weighted if w[1]]
            if set_name and set_name not in names:
                names.append(set_name)
            return names
        if mtype == "IFCMATERIALCONSTITUENTSET" and len(margs) >= 3:
            out: list[str] = []
            for cr in _parse_ref_list(margs[2]):
                cent = self.get_entity(cr)
                if cent and cent[0] == "IFCMATERIALCONSTITUENT" and len(cent[1]) >= 3:
                    out.extend(self._resolve_material_names(_parse_ref(cent[1][2]), depth + 1))
            if not out and _parse_str(margs[0]):
                out.append(_parse_str(margs[0]))
            return out
        if mtype == "IFCMATERIALPROFILESETUSAGE" and margs:
            return self._resolve_material_names(_parse_ref(margs[0]), depth + 1)
        if mtype == "IFCMATERIALPROFILESET" and len(margs) >= 3:
            out = []
            for pr in _parse_ref_list(margs[2]):
                pent = self.get_entity(pr)
                if pent and pent[0] == "IFCMATERIALPROFILE" and len(pent[1]) >= 3:
                    out.extend(self._resolve_material_names(_parse_ref(pent[1][2]), depth + 1))
            return out
        if mtype == "IFCMATERIALLIST" and margs:
            out = []
            for mr in _parse_ref_list(margs[0]):
                out.extend(self._resolve_material_names(mr, depth + 1))
            return out
        return []

    def _extract_qto_and_props(self, eid: int) -> dict[str, Any]:
        """擷取元件（與其 TypeObject）之顯式 BaseQuantities 與 PropertySet 參數。"""
        q: dict[str, Any] = {
            "volume_m3": None,
            "gross_volume_m3": None,
            "area_m2": None,
            "gross_area_m2": None,
            "weight_kg": None,
            "length_m": None,
            "count": 1.0,
            "material_hints": [],
        }
        prop_ids = list(self.elem_to_props.get(eid, []))
        tref = self.elem_to_type.get(eid)
        if tref is not None:
            prop_ids.extend(self.elem_to_props.get(tref, []))

        for pid in prop_ids:
            pent = self.get_entity(pid)
            if not pent:
                continue
            ptype, pargs = pent
            if ptype == "IFCELEMENTQUANTITY" and len(pargs) >= 6:
                for qref in _parse_ref_list(pargs[5]):
                    qent = self.get_entity(qref)
                    if not qent or len(qent[1]) < 4:
                        continue
                    qtype, qargs = qent
                    qname = _parse_str(qargs[0]).lower()
                    val = _parse_float(qargs[3])
                    if val is None or val <= 0:
                        continue
                    if qtype == "IFCQUANTITYVOLUME":
                        v_m3 = val * self.volume_to_m3
                        if "net" in qname or q["volume_m3"] is None:
                            q["volume_m3"] = v_m3
                        if "gross" in qname:
                            q["gross_volume_m3"] = v_m3
                    elif qtype == "IFCQUANTITYAREA":
                        a_m2 = val * self.area_to_m2
                        if any(k in qname for k in ("net", "side", "footprint")) or q["area_m2"] is None:
                            q["area_m2"] = a_m2
                        if "gross" in qname:
                            q["gross_area_m2"] = a_m2
                    elif qtype == "IFCQUANTITYWEIGHT":
                        w_kg = val * self.mass_to_kg
                        if "net" in qname or q["weight_kg"] is None:
                            q["weight_kg"] = w_kg
                    elif qtype == "IFCQUANTITYLENGTH":
                        if "length" in qname or q["length_m"] is None:
                            q["length_m"] = val * self.length_to_m
                    elif qtype == "IFCQUANTITYCOUNT":
                        q["count"] = max(1.0, val)
            elif ptype == "IFCPROPERTYSET" and len(pargs) >= 5:
                for pref in _parse_ref_list(pargs[4]):
                    sent = self.get_entity(pref)
                    if not sent or sent[0] != "IFCPROPERTYSINGLEVALUE" or len(sent[1]) < 3:
                        continue
                    pname = _parse_str(sent[1][0]).lower()
                    _, pval = _parse_typed_value(sent[1][2])
                    if pval is None or pval == "":
                        continue
                    if isinstance(pval, str):
                        if any(k in pname for k in ("strength", "grade", "concrete", "material", "steel", "rebar", "強度", "材質", "規格")):
                            q["material_hints"].append(pval)
                    elif isinstance(pval, (int, float)) and pval > 0:
                        if pname in ("netvolume", "volume", "體積") and q["volume_m3"] is None:
                            q["volume_m3"] = float(pval) * self.volume_to_m3
                        elif pname in ("netarea", "area", "面積") and q["area_m2"] is None:
                            q["area_m2"] = float(pval) * self.area_to_m2
                        elif pname in ("netweight", "weight", "mass", "重量") and q["weight_kg"] is None:
                            q["weight_kg"] = float(pval) * self.mass_to_kg
                        elif pname in ("count", "barcount", "quantity", "支數") and q["count"] == 1.0:
                            q["count"] = max(1.0, float(pval))
        return q

    def _get_point_coords(self, pt_ref: int | None) -> tuple[float, ...] | None:
        if pt_ref is None or pt_ref not in self.entities:
            return None
        etype, raw = self.entities[pt_ref]
        if etype != "IFCCARTESIANPOINT":
            return None
        m = _CARTESIAN_PT_RE.search(raw)
        if not m:
            return None
        coords: list[float] = []
        for s in m.group(1).split(","):
            try:
                coords.append(float(s.strip()))
            except ValueError:
                return None
        return tuple(coords) if len(coords) >= 2 else None

    def _curve_points(self, curve_ref: int | None) -> list[tuple[float, ...]]:
        ent = self.get_entity(curve_ref)
        if not ent:
            return []
        ctype, cargs = ent
        if ctype == "IFCPOLYLINE" and cargs:
            pts: list[tuple[float, ...]] = []
            for pr in _parse_ref_list(cargs[0]):
                c = self._get_point_coords(pr)
                if c is not None:
                    pts.append(c)
            return pts
        if ctype == "IFCINDEXEDPOLYCURVE" and cargs:
            plist_ent = self.get_entity(_parse_ref(cargs[0]))
            if plist_ent and plist_ent[0] in ("IFCCARTESIANPOINTLIST2D", "IFCCARTESIANPOINTLIST3D") and plist_ent[1]:
                pts = []
                for m in _CARTESIAN_PT_RE.finditer(plist_ent[1][0]):
                    vals = []
                    for s in m.group(1).split(","):
                        try:
                            vals.append(float(s.strip()))
                        except ValueError:
                            vals = []
                            break
                    if len(vals) >= 2:
                        pts.append(tuple(vals))
                return pts
        return []

    @staticmethod
    def _polygon_area_2d(pts: list[tuple[float, ...]]) -> float:
        if len(pts) < 3:
            return 0.0
        acc = 0.0
        n = len(pts)
        for i in range(n):
            x1, y1 = pts[i][0], pts[i][1]
            x2, y2 = pts[(i + 1) % n][0], pts[(i + 1) % n][1]
            acc += x1 * y2 - x2 * y1
        return abs(acc) * 0.5

    @staticmethod
    def _polyline_length(pts: list[tuple[float, ...]]) -> float:
        if len(pts) < 2:
            return 0.0
        total = 0.0
        for i in range(len(pts) - 1):
            p1, p2 = pts[i], pts[i + 1]
            d = min(len(p1), len(p2))
            total += math.sqrt(sum((p2[k] - p1[k]) ** 2 for k in range(d)))
        return total

    def _profile_area_raw(self, prof_ref: int | None) -> float:
        """計算 IFC 斷面輪廓面積（專案長度單位²）。"""
        ent = self.get_entity(prof_ref)
        if not ent:
            return 0.0
        ptype, pargs = ent
        if ptype == "IFCRECTANGLEPROFILEDEF" and len(pargs) >= 5:
            x = _parse_float(pargs[3]) or 0.0
            y = _parse_float(pargs[4]) or 0.0
            return abs(x * y)
        if ptype == "IFCRECTANGLEHOLLOWPROFILEDEF" and len(pargs) >= 6:
            x = _parse_float(pargs[3]) or 0.0
            y = _parse_float(pargs[4]) or 0.0
            t = _parse_float(pargs[5]) or 0.0
            inner = max(0.0, x - 2 * t) * max(0.0, y - 2 * t)
            return max(0.0, abs(x * y) - inner)
        if ptype == "IFCCIRCLEPROFILEDEF" and len(pargs) >= 4:
            r = _parse_float(pargs[3]) or 0.0
            return math.pi * r * r
        if ptype == "IFCCIRCLEHOLLOWPROFILEDEF" and len(pargs) >= 5:
            r = _parse_float(pargs[3]) or 0.0
            t = _parse_float(pargs[4]) or 0.0
            rin = max(0.0, r - t)
            return math.pi * max(0.0, r * r - rin * rin)
        if ptype == "IFCISHAPEPROFILEDEF" and len(pargs) >= 7:
            w = _parse_float(pargs[3]) or 0.0
            d = _parse_float(pargs[4]) or 0.0
            tw = _parse_float(pargs[5]) or 0.0
            tf = _parse_float(pargs[6]) or 0.0
            return max(0.0, 2.0 * w * tf + max(0.0, d - 2.0 * tf) * tw)
        if ptype == "IFCLSHAPEPROFILEDEF" and len(pargs) >= 6:
            d = _parse_float(pargs[3]) or 0.0
            w = _parse_float(pargs[4]) or d
            t = _parse_float(pargs[5]) or 0.0
            return max(0.0, (d + w - t) * t)
        if ptype == "IFCTSHAPEPROFILEDEF" and len(pargs) >= 7:
            d = _parse_float(pargs[3]) or 0.0
            fw = _parse_float(pargs[4]) or 0.0
            tw = _parse_float(pargs[5]) or 0.0
            tf = _parse_float(pargs[6]) or 0.0
            return max(0.0, fw * tf + max(0.0, d - tf) * tw)
        if ptype == "IFCUSHAPEPROFILEDEF" and len(pargs) >= 7:
            d = _parse_float(pargs[3]) or 0.0
            fw = _parse_float(pargs[4]) or 0.0
            tw = _parse_float(pargs[5]) or 0.0
            tf = _parse_float(pargs[6]) or 0.0
            return max(0.0, 2.0 * fw * tf + max(0.0, d - 2.0 * tf) * tw)
        if ptype == "IFCARBITRARYCLOSEDPROFILEDEF" and len(pargs) >= 3:
            return self._polygon_area_2d(self._curve_points(_parse_ref(pargs[2])))
        if ptype == "IFCARBITRARYPROFILEDEFWITHVOIDS" and len(pargs) >= 4:
            outer = self._polygon_area_2d(self._curve_points(_parse_ref(pargs[2])))
            voids = sum(self._polygon_area_2d(self._curve_points(vr)) for vr in _parse_ref_list(pargs[3]))
            return max(0.0, outer - voids)
        return 0.0

    @staticmethod
    def _signed_tetra_vol_tri(
        p0: tuple[float, ...], p1: tuple[float, ...], p2: tuple[float, ...]
    ) -> float:
        """封閉 3D 網格單一三角形之有號四面體體積 (p0 · (p1 × p2)) / 6。"""
        if len(p0) < 3 or len(p1) < 3 or len(p2) < 3:
            return 0.0
        cx = p1[1] * p2[2] - p1[2] * p2[1]
        cy = p1[2] * p2[0] - p1[0] * p2[2]
        cz = p1[0] * p2[1] - p1[1] * p2[0]
        return (p0[0] * cx + p0[1] * cy + p0[2] * cz) / 6.0

    def _point_list_3d(self, plist_ref: int | None) -> list[tuple[float, float, float]]:
        ent = self.get_entity(plist_ref)
        if not ent or ent[0] != "IFCCARTESIANPOINTLIST3D" or not ent[1]:
            return []
        pts: list[tuple[float, float, float]] = []
        for m in _CARTESIAN_PT_RE.finditer(ent[1][0]):
            parts = m.group(1).split(",")
            if len(parts) >= 3:
                try:
                    pts.append((float(parts[0]), float(parts[1]), float(parts[2])))
                except ValueError:
                    pass
        return pts

    def _closed_shell_volume_raw(self, shell_ref: int | None) -> float:
        """計算 IFCCLOSEDSHELL / IFCOPENSHELL 封閉多面體（B-Rep）體積（專案長度單位³）。"""
        ent = self.get_entity(shell_ref)
        if not ent or ent[0] not in ("IFCCLOSEDSHELL", "IFCOPENSHELL") or not ent[1]:
            return 0.0
        vol6 = 0.0
        for fref in _parse_ref_list(ent[1][0]):
            fent = self.get_entity(fref)
            if not fent or fent[0] != "IFCFACE" or not fent[1]:
                continue
            for bref in _parse_ref_list(fent[1][0]):
                bent = self.get_entity(bref)
                if not bent or bent[0] not in ("IFCFACEOUTERBOUND", "IFCFACEBOUND") or len(bent[1]) < 1:
                    continue
                orient = True if (len(bent[1]) < 2 or _parse_enum(bent[1][1]) != "F") else False
                loop_ent = self.get_entity(_parse_ref(bent[1][0]))
                if not loop_ent or loop_ent[0] != "IFCPOLYLOOP" or not loop_ent[1]:
                    continue
                pts: list[tuple[float, ...]] = []
                for pr in _parse_ref_list(loop_ent[1][0]):
                    c = self._get_point_coords(pr)
                    if c is not None and len(c) >= 3:
                        pts.append(c)
                if len(pts) < 3:
                    continue
                if not orient:
                    pts.reverse()
                p0 = pts[0]
                for i in range(1, len(pts) - 1):
                    vol6 += self._signed_tetra_vol_tri(p0, pts[i], pts[i + 1])
        return abs(vol6)

    def _triangulated_faceset_volume_raw(self, gargs: list[str]) -> float:
        """計算 IFC4 IFCTRIANGULATEDFACESET 封閉三角網格體積（Revit/ArchiCAD 複雜構件常用）。"""
        if len(gargs) < 4:
            return 0.0
        pts = self._point_list_3d(_parse_ref(gargs[0]))
        if len(pts) < 4:
            return 0.0
        vol = 0.0
        for m in _CARTESIAN_PT_RE.finditer(gargs[3]):
            parts = m.group(1).split(",")
            if len(parts) >= 3:
                try:
                    i0, i1, i2 = int(parts[0]) - 1, int(parts[1]) - 1, int(parts[2]) - 1
                    if 0 <= i0 < len(pts) and 0 <= i1 < len(pts) and 0 <= i2 < len(pts):
                        vol += self._signed_tetra_vol_tri(pts[i0], pts[i1], pts[i2])
                except ValueError:
                    continue
        return abs(vol)

    def _polygonal_faceset_volume_raw(self, gargs: list[str]) -> float:
        """計算 IFC4 IFCPOLYGONALFACESET 多邊形封閉網格體積。"""
        if len(gargs) < 3:
            return 0.0
        pts = self._point_list_3d(_parse_ref(gargs[0]))
        if len(pts) < 4:
            return 0.0
        vol = 0.0
        for fref in _parse_ref_list(gargs[2]):
            fent = self.get_entity(fref)
            if not fent or fent[0] not in ("IFCINDEXEDPOLYGONALFACE", "IFCINDEXEDPOLYGONALFACEWITHVOIDS") or not fent[1]:
                continue
            m = _CARTESIAN_PT_RE.search(fent[1][0])
            if not m:
                continue
            idxs: list[int] = []
            for s in m.group(1).split(","):
                try:
                    ix = int(s.strip()) - 1
                    if 0 <= ix < len(pts):
                        idxs.append(ix)
                except ValueError:
                    pass
            if len(idxs) >= 3:
                p0 = pts[idxs[0]]
                for k in range(1, len(idxs) - 1):
                    vol += self._signed_tetra_vol_tri(p0, pts[idxs[k]], pts[idxs[k + 1]])
        return abs(vol)

    def _geom_item_volume_area(self, item_ref: int | None, depth: int = 0) -> tuple[float, float]:
        """從單一 STEP 幾何實體計算 (volume_m3, footprint_area_m2)，支援擠出體、掃掠管、B-Rep 與三角/多邊形網格。"""
        if item_ref is None or depth > 6:
            return 0.0, 0.0
        ent = self.get_entity(item_ref)
        if not ent:
            return 0.0, 0.0
        gtype, gargs = ent
        s = self.length_to_m
        s2 = s * s
        s3 = s2 * s

        if gtype == "IFCEXTRUDEDAREASOLID" and len(gargs) >= 4:
            area_raw = self._profile_area_raw(_parse_ref(gargs[0]))
            ext_depth = abs(_parse_float(gargs[3]) or 0.0)
            return area_raw * ext_depth * s3, area_raw * s2
        if gtype == "IFCFACETEDBREP" and gargs:
            return self._closed_shell_volume_raw(_parse_ref(gargs[0])) * s3, 0.0
        if gtype == "IFCFACETEDBREPWITHVOIDS" and len(gargs) >= 2:
            outer_v = self._closed_shell_volume_raw(_parse_ref(gargs[0]))
            void_v = sum(self._closed_shell_volume_raw(vr) for vr in _parse_ref_list(gargs[1]))
            return max(0.0, outer_v - void_v) * s3, 0.0
        if gtype == "IFCTRIANGULATEDFACESET":
            return self._triangulated_faceset_volume_raw(gargs) * s3, 0.0
        if gtype == "IFCPOLYGONALFACESET":
            return self._polygonal_faceset_volume_raw(gargs) * s3, 0.0
        if gtype == "IFCSHELLBASEDSURFACEMODEL" and gargs:
            v_sum = sum(self._closed_shell_volume_raw(sr) for sr in _parse_ref_list(gargs[0]))
            return v_sum * s3, 0.0
        if gtype == "IFCSWEPTDISKSOLID" and len(gargs) >= 2:
            curve_pts = self._curve_points(_parse_ref(gargs[0]))
            r = _parse_float(gargs[1]) or 0.0
            rin = _parse_float(gargs[2]) if len(gargs) > 2 else 0.0
            rin = rin or 0.0
            c_area = math.pi * max(0.0, r * r - rin * rin)
            c_len = self._polyline_length(curve_pts)
            return c_area * c_len * s3, 0.0
        if gtype == "IFCBOUNDINGBOX" and len(gargs) >= 4:
            x = abs(_parse_float(gargs[1]) or 0.0)
            y = abs(_parse_float(gargs[2]) or 0.0)
            z = abs(_parse_float(gargs[3]) or 0.0)
            return x * y * z * s3, x * y * s2
        if gtype in ("IFCBOOLEANCLIPPINGRESULT", "IFCBOOLEANRESULT") and len(gargs) >= 3:
            op = _parse_enum(gargs[0])
            v1, a1 = self._geom_item_volume_area(_parse_ref(gargs[1]), depth + 1)
            v2, _ = self._geom_item_volume_area(_parse_ref(gargs[2]), depth + 1)
            if op == "DIFFERENCE" and v2 > 0:
                return max(0.0, v1 - v2), a1
            if op == "UNION":
                return v1 + v2, a1
            return v1, a1
        if gtype == "IFCMAPPEDITEM" and gargs:
            rmap = self.get_entity(_parse_ref(gargs[0]))
            if rmap and rmap[0] == "IFCREPRESENTATIONMAP" and len(rmap[1]) >= 2:
                return self._shape_rep_volume_area(_parse_ref(rmap[1][1]), depth + 1)
        return 0.0, 0.0

    def _shape_rep_volume_area(self, rep_ref: int | None, depth: int = 0) -> tuple[float, float]:
        ent = self.get_entity(rep_ref)
        if not ent or ent[0] != "IFCSHAPEREPRESENTATION" or len(ent[1]) < 4:
            return 0.0, 0.0
        vol = 0.0
        area = 0.0
        for iref in _parse_ref_list(ent[1][3]):
            v, a = self._geom_item_volume_area(iref, depth + 1)
            vol += v
            area += a
        return vol, area

    def _element_geometry_volume_area(self, rep_ref: int | None) -> tuple[float, float]:
        """優先解析 Body / SweptSolid / Clipping 幾何體積，若無則退回 BoundingBox。"""
        ent = self.get_entity(rep_ref)
        if not ent or ent[0] != "IFCPRODUCTDEFINITIONSHAPE" or len(ent[1]) < 3:
            return 0.0, 0.0
        body_vol = 0.0
        body_area = 0.0
        bbox_vol = 0.0
        bbox_area = 0.0
        for sref in _parse_ref_list(ent[1][2]):
            sent = self.get_entity(sref)
            if not sent or sent[0] != "IFCSHAPEREPRESENTATION" or len(sent[1]) < 4:
                continue
            rep_id = _parse_str(sent[1][1]).lower()
            rep_type = _parse_str(sent[1][2]).lower()
            if rep_id == "axis" or rep_type in ("curve2d", "geometriccurve"):
                continue
            v, a = self._shape_rep_volume_area(sref, 0)
            if rep_id == "box" or rep_type == "boundingbox":
                bbox_vol += v
                bbox_area += a
            elif v > 0 or a > 0:
                body_vol += v
                body_area += a
        if body_vol > 0 or body_area > 0:
            return body_vol, body_area
        return bbox_vol, bbox_area


def parse_ifc_step_bytes(
    raw_bytes: bytes,
    *,
    material_mapper: Callable[[str, str], tuple[str, str]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    解析原生 ISO-10303-21 `.ifc` 檔案並產出可直接送入 CivESG 精算引擎之 PCCES 聚合工項清單與診斷資訊。
    """
    mapper = material_mapper or default_map_ifc_material_to_pcc
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            text = ""
    if not text or ("ISO-10303-21" not in text[:1024] and "IFC" not in text[:2048].upper()):
        raise ValueError("檔案標頭非標準 ISO-10303-21 IFC STEP 格式，請確認副檔名為 .ifc 並以文字 STEP 格式匯出。")

    doc = _IfcStepDocument(text)

    aggregated: dict[tuple[str, str, str], dict[str, Any]] = {}
    class_counts: dict[str, int] = {}
    qto_prop_cnt = 0
    geom_fallback_cnt = 0
    openings_subtracted = 0
    parsed_elements = 0
    unparsed_elements: list[str] = []

    for eid, (etype, _) in doc.entities.items():
        if etype not in SUPPORTED_BUILDING_CLASSES:
            continue
        ent = doc.get_entity(eid)
        if not ent:
            continue
        _, eargs = ent
        cls_label = SUPPORTED_BUILDING_CLASSES[etype]

        e_name = _parse_str(eargs[2]) if len(eargs) > 2 else ""
        e_desc = _parse_str(eargs[3]) if len(eargs) > 3 else ""
        e_otype = _parse_str(eargs[4]) if len(eargs) > 4 else ""
        rep_ref = _parse_ref(eargs[6]) if len(eargs) > 6 else None

        tref = doc.elem_to_type.get(eid)
        type_name = ""
        if tref is not None:
            tent = doc.get_entity(tref)
            if tent and len(tent[1]) > 2:
                type_name = _parse_str(tent[1][2])

        # Resolve material from element or its TypeObject
        mref = doc.obj_to_material.get(eid) or (doc.obj_to_material.get(tref) if tref is not None else None)
        mat_names = doc._resolve_material_names(mref)

        qinfo = doc._extract_qto_and_props(eid)
        mat_hints = qinfo["material_hints"]
        combined_text = " ".join(
            x for x in [*mat_names, *mat_hints, e_name, e_otype, type_name, e_desc] if x
        ).strip()
        if not combined_text:
            combined_text = cls_label
        low_text = f"{cls_label} {combined_text}".lower()

        is_rebar = etype in ("IFCREINFORCINGBAR", "IFCREINFORCINGMESH") or any(
            k in low_text for k in ("rebar", "reinforcing", "鋼筋", "sd420", "sd280")
        )
        is_steel = is_rebar or any(
            k in low_text for k in ("h-beam", "h型鋼", "structural steel", "steel", "鋼構", "型鋼", "sm490", "sn490", "ss400", "a36", "a992")
        )
        is_area_item = (etype == "IFCCOVERING") or any(
            k in low_text for k in ("formwork", "模板", "shuttering", "防水", "塗裝")
        )

        qty: float | None = None
        unit = ""
        used_geom = False

        # Track A: Explicit QTO / Pset quantities
        if is_steel:
            if qinfo["weight_kg"] is not None and qinfo["weight_kg"] > 0:
                qty = qinfo["weight_kg"] / 1000.0
                unit = "T"
            elif qinfo["volume_m3"] is not None and qinfo["volume_m3"] > 0:
                qty = qinfo["volume_m3"] * STEEL_DENSITY_TON_PER_M3
                unit = "T"
            elif etype == "IFCREINFORCINGBAR":
                # Direct IFC attributes: NominalDiameter (idx 8), CrossSectionArea (idx 9), BarLength (idx 10)
                nom_d = _parse_float(eargs[8]) if len(eargs) > 8 else None
                cs_area = _parse_float(eargs[9]) if len(eargs) > 9 else None
                bar_len = _parse_float(eargs[10]) if len(eargs) > 10 else None
                length_m = (bar_len * doc.length_to_m) if bar_len else qinfo["length_m"]
                area_m2 = None
                if cs_area and cs_area > 0:
                    # CrossSectionArea in IFC is in area units (usually mm² or m²); heuristic guard if > 1.0 -> mm²
                    area_m2 = cs_area * (1e-6 if cs_area > 1.0 else doc.area_to_m2)
                elif nom_d and nom_d > 0:
                    d_m = nom_d * doc.length_to_m
                    area_m2 = math.pi * (d_m * 0.5) ** 2
                if area_m2 and length_m and length_m > 0:
                    qty = area_m2 * length_m * qinfo["count"] * STEEL_DENSITY_TON_PER_M3
                    unit = "T"
        elif is_area_item:
            if qinfo["area_m2"] is not None and qinfo["area_m2"] > 0:
                qty = qinfo["area_m2"]
                unit = "M2"
            elif qinfo["gross_area_m2"] is not None and qinfo["gross_area_m2"] > 0:
                qty = qinfo["gross_area_m2"]
                unit = "M2"
        else:
            if qinfo["volume_m3"] is not None and qinfo["volume_m3"] > 0:
                qty = qinfo["volume_m3"]
                unit = "M3"
            elif qinfo["gross_volume_m3"] is not None and qinfo["gross_volume_m3"] > 0:
                qty = qinfo["gross_volume_m3"]
                unit = "M3"
            elif qinfo["weight_kg"] is not None and qinfo["weight_kg"] > 0:
                qty = qinfo["weight_kg"] / 1000.0
                unit = "T"
            elif qinfo["area_m2"] is not None and qinfo["area_m2"] > 0:
                qty = qinfo["area_m2"]
                unit = "M2"

        if qty is not None and qty > 0:
            qto_prop_cnt += 1
        else:
            # Track B: Pure-Python 3D STEP Geometry Fallback
            g_vol, g_area = doc._element_geometry_volume_area(rep_ref)
            if g_vol > 0 and eid in doc.host_to_openings:
                op_vol = 0.0
                for op_id in doc.host_to_openings[eid]:
                    op_ent = doc.get_entity(op_id)
                    if op_ent and len(op_ent[1]) > 6:
                        ov, _ = doc._element_geometry_volume_area(_parse_ref(op_ent[1][6]))
                        if ov > 0:
                            op_vol += ov
                            openings_subtracted += 1
                if op_vol > 0:
                    g_vol = max(g_vol * 0.05, g_vol - op_vol)

            if is_steel and g_vol > 0:
                qty = g_vol * STEEL_DENSITY_TON_PER_M3
                unit = "T"
                used_geom = True
            elif is_area_item and g_area > 0:
                qty = g_area
                unit = "M2"
                used_geom = True
            elif g_vol > 0:
                qty = g_vol
                unit = "M3"
                used_geom = True
            elif g_area > 0:
                qty = g_area
                unit = "M2"
                used_geom = True

            if used_geom:
                geom_fallback_cnt += 1

        if qty is None or qty <= 0:
            unparsed_elements.append(f"{cls_label}:{e_name or type_name or ('#' + str(eid))}")
            continue

        pcc_code, disp_name = mapper(combined_text, unit)
        if not pcc_code:
            primary = mat_names[0] if mat_names else (e_name or cls_label)
            disp_name = f"{primary} ({cls_label})" if cls_label not in primary else primary

        key = (pcc_code, disp_name, unit)
        if key not in aggregated:
            aggregated[key] = {
                "pcces_code": pcc_code,
                "item_name": disp_name,
                "quantity": 0.0,
                "unit": unit,
                "custom_factor": None,
                "source_citation": "",
                "is_epd": False,
                "bim_element_count": 0,
            }
        aggregated[key]["quantity"] = round(float(aggregated[key]["quantity"]) + qty, 3)
        aggregated[key]["bim_element_count"] += 1
        class_counts[cls_label] = class_counts.get(cls_label, 0) + 1
        parsed_elements += 1

    if not aggregated:
        raise ValueError(
            f"已成功讀取 {doc.schema} 檔案（共 {len(doc.entities)} 個 STEP 實體），但未偵測到可計量之結構/營建元件體積或重量。"
            "請確認模型包含 IfcWall/IfcSlab/IfcColumn/IfcBeam/IfcFooting/IfcReinforcingBar 之幾何或 BaseQuantities。"
        )

    items = list(aggregated.values())
    diag: dict[str, Any] = {
        "detected_format": "ifc_step",
        "is_bim_qto": True,
        "is_ifc_step": True,
        "ifc_schema": doc.schema,
        "ifc_length_unit": doc.length_unit_label,
        "ifc_entities_total": len(doc.entities),
        "bim_elements_aggregated": parsed_elements,
        "bim_grouped_items": len(items),
        "ifc_qto_property_count": qto_prop_cnt,
        "ifc_geometry_fallback_count": geom_fallback_cnt,
        "ifc_openings_subtracted": openings_subtracted,
        "ifc_unparsed_elements_count": len(unparsed_elements),
        "ifc_unparsed_sample": unparsed_elements[:10],
        "ifc_class_breakdown": class_counts,
        "skipped_summary_rows": 0,
        "skipped_invalid_qty_rows": 0,
    }
    return items, diag
