#!/usr/bin/env python3
"""Deterministic PEP 427 Wheel (.whl), sdist (.tar.gz) & SHA256SUMS builder for `inlux-civesg`."""
from __future__ import annotations

import base64
import hashlib
import io
import tarfile
import zipfile
from pathlib import Path

CLI_DIR = Path(__file__).resolve().parent
DIST_DIR = CLI_DIR / "dist"
PKG_NAME = "inlux_civesg"
DIST_FILE_NAME = "inlux_civesg"
DIST_NAME = "inlux-civesg"
import re as _re
_m_ver = _re.search(r'__version__\s*=\s*"([^"]+)"', (CLI_DIR / PKG_NAME / "__init__.py").read_text(encoding="utf-8"))
VERSION = _m_ver.group(1) if _m_ver else "3.13.0"


def _sha256_urlsafe(data: bytes) -> str:
    digest = hashlib.sha256(data).digest()
    return "sha256=" + base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def build_metadata() -> str:
    readme = (CLI_DIR / "README.md").read_text(encoding="utf-8")
    return (
        "Metadata-Version: 2.1\n"
        f"Name: {DIST_NAME}\n"
        f"Version: {VERSION}\n"
        "Summary: Deterministic Taiwan Public Works Carbon Accounting (PCC eid=9599: 14,841 official records), 2027/7/1 LEBR Embodied Carbon CFR Pre-Assessment & MOEA 2026-11-04 Electrical Code CLI + MCP Stdio Bridge.\n"
        "Home-page: https://civesg.sitepulsefoundry.com/\n"
        "Author: INLUX\n"
        "Author-email: support@sitepulsefoundry.com\n"
        "License: MIT\n"
        "Project-URL: Homepage, https://civesg.sitepulsefoundry.com/\n"
        "Project-URL: Repository, https://github.com/inlux-studio/inlux-civesg\n"
        "Project-URL: LEBR 2027 Calculator, https://civesg.sitepulsefoundry.com/lebr\n"
        "Project-URL: Sample Deliverables, https://civesg.sitepulsefoundry.com/sample-deliverables\n"
        "Project-URL: Electrical 2026 Code, https://civesg.sitepulsefoundry.com/electrical\n"
        "Project-URL: Documentation, https://civesg.sitepulsefoundry.com/guides\n"
        "Keywords: mcp,mcp-server,taiwan,pcces,carbon-accounting,esg,lebr,embodied-carbon,civil-engineering,electrical-engineering,public-works,ai-agent,claude,cursor\n"
        "Classifier: Development Status :: 5 - Production/Stable\n"
        "Classifier: Environment :: Console\n"
        "Classifier: Intended Audience :: Science/Research\n"
        "Classifier: Intended Audience :: Developers\n"
        "Classifier: Operating System :: OS Independent\n"
        "Classifier: Programming Language :: Python :: 3\n"
        "Classifier: Programming Language :: Python :: 3.10\n"
        "Classifier: Programming Language :: Python :: 3.11\n"
        "Classifier: Programming Language :: Python :: 3.12\n"
        "Classifier: Programming Language :: Python :: 3.13\n"
        "Classifier: Topic :: Scientific/Engineering\n"
        "Requires-Python: >=3.10\n"
        "Description-Content-Type: text/markdown\n"
        "\n"
        + readme
    )


def build_wheel() -> Path:
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    whl_path = DIST_DIR / f"{DIST_FILE_NAME}-{VERSION}-py3-none-any.whl"
    dist_info = f"{DIST_FILE_NAME}-{VERSION}.dist-info"
    records: list[str] = []

    with zipfile.ZipFile(whl_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        src_pkg = CLI_DIR / PKG_NAME
        for fp in sorted(src_pkg.rglob("*")):
            if fp.is_dir() or "__pycache__" in fp.parts or fp.suffix == ".pyc":
                continue
            arc = f"{PKG_NAME}/{fp.relative_to(src_pkg).as_posix()}"
            raw = fp.read_bytes()
            zf.writestr(arc, raw)
            records.append(f"{arc},{_sha256_urlsafe(raw)},{len(raw)}")

        meta_files = {
            f"{dist_info}/METADATA": build_metadata().encode("utf-8"),
            f"{dist_info}/WHEEL": (
                "Wheel-Version: 1.0\n"
                "Generator: inlux-civesg-pep427-builder\n"
                "Root-Is-Purelib: true\n"
                "Tag: py3-none-any\n"
            ).encode("utf-8"),
            f"{dist_info}/entry_points.txt": (
                "[console_scripts]\n"
                "civesg = inlux_civesg.cli:main\n"
                "civesg-mcp = inlux_civesg.cli:main_mcp\n"
            ).encode("utf-8"),
            f"{dist_info}/LICENSE": (CLI_DIR / "LICENSE").read_bytes(),
        }
        for arc, raw in meta_files.items():
            zf.writestr(arc, raw)
            records.append(f"{arc},{_sha256_urlsafe(raw)},{len(raw)}")

        rec_arc = f"{dist_info}/RECORD"
        records.append(f"{rec_arc},,")
        zf.writestr(rec_arc, ("\n".join(records) + "\n").encode("utf-8"))

    return whl_path


def build_sdist() -> Path:
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    sdist_path = DIST_DIR / f"{DIST_FILE_NAME}-{VERSION}.tar.gz"
    prefix = f"{DIST_FILE_NAME}-{VERSION}"
    include_top = ["pyproject.toml", "README.md", "LICENSE", "SKILL.md", "server.json", "glama.json"]

    with tarfile.open(sdist_path, "w:gz") as tf:
        def add_bytes(rel: str, data: bytes) -> None:
            ti = tarfile.TarInfo(name=f"{prefix}/{rel}")
            ti.size = len(data)
            ti.mode = 0o644
            tf.addfile(ti, io.BytesIO(data))

        add_bytes("PKG-INFO", build_metadata().encode("utf-8"))
        for fn in include_top:
            fp = CLI_DIR / fn
            if fp.is_file():
                add_bytes(fn, fp.read_bytes())
        for sub in (PKG_NAME, "tests"):
            sub_dir = CLI_DIR / sub
            if not sub_dir.is_dir():
                continue
            for fp in sorted(sub_dir.rglob("*")):
                if fp.is_dir() or "__pycache__" in fp.parts or fp.suffix == ".pyc":
                    continue
                add_bytes(fp.relative_to(CLI_DIR).as_posix(), fp.read_bytes())

    return sdist_path


def main() -> int:
    whl = build_wheel()
    sdist = build_sdist()
    sums_lines = []
    for p in (whl, sdist):
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        sums_lines.append(f"{h}  {p.name}")
    sums_path = DIST_DIR / "SHA256SUMS.txt"
    sums_path.write_text("\n".join(sums_lines) + "\n", encoding="ascii")
    print(f"BUILT wheel={whl.name} ({whl.stat().st_size}B) sdist={sdist.name} ({sdist.stat().st_size}B)")
    print(sums_path.read_text(encoding="ascii").strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
