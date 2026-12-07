#!/usr/bin/env python3
"""Preflight health check for clusterProfiler-agent (skills, runtimes, MCP tiers).

Usage:
  clusterProfiler-env/bin/python work/doctor.py
  clusterProfiler-env/bin/python work/doctor.py --json
  clusterProfiler-env/bin/python work/doctor.py --skip-mcp
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "work" / "runtime-manifest.json"


def find_renv_lib() -> Path | None:
    base = ROOT / "r-runtime" / "renv" / "library"
    if not base.exists():
        return None
    for desc in base.rglob("clusterProfiler/DESCRIPTION"):
        return desc.parent.parent
    return None


def probe_r_packages(rscript: str, pkg_names: list[str], extra_libs: list[str]) -> dict[str, dict]:
    code = r"""
args <- commandArgs(trailingOnly = TRUE)
pkgs <- strsplit(args[[1]], ",", fixed = TRUE)[[1]]
libs <- if (nzchar(args[[2]])) strsplit(args[[2]], ":", fixed = TRUE)[[1]] else character(0)
libs <- unique(c(libs[dir.exists(libs)], .libPaths()))
out <- list()
for (p in pkgs) {
  hit <- NULL
  for (l in libs) {
    if (file.exists(file.path(l, p, "DESCRIPTION"))) {
      v <- tryCatch(as.character(packageVersion(p, lib.loc = l)), error = function(e) "?")
      hit <- list(installed = TRUE, version = v, lib = l)
      break
    }
  }
  if (is.null(hit)) hit <- list(installed = FALSE, version = NULL, lib = NULL)
  out[[p]] <- hit
}
cat(jsonlite::toJSON(out, auto_unbox = TRUE, null = "null"), "\n")
"""
    env = dict(os.environ)
    renv_lib = find_renv_lib()
    all_libs = [l for l in extra_libs if l and Path(l).exists()]
    if renv_lib:
        all_libs.append(str(renv_lib))
    proc = subprocess.run(
        [rscript, "-e", code, ",".join(pkg_names), ":".join(all_libs)],
        capture_output=True, text=True, timeout=60, env=env,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip())
    return json.loads(proc.stdout.strip().splitlines()[-1])


def check_mesh_sqlite(mesh_path: Path) -> dict:
    if not mesh_path.exists():
        return {"ok": False, "path": str(mesh_path), "reason": "file not found"}
    size = mesh_path.stat().st_size
    try:
        con = sqlite3.connect(f"file:{mesh_path}?mode=ro", uri=True)
        cur = con.cursor()
        page_size = cur.execute("PRAGMA page_size").fetchone()[0]
        page_count = cur.execute("PRAGMA page_count").fetchone()[0]
        con.close()
        complete = (page_size * page_count) == size
        return {
            "ok": complete,
            "path": str(mesh_path),
            "bytes": size,
            "page_size": page_size,
            "page_count": page_count,
            "complete": complete,
        }
    except Exception as exc:
        return {"ok": False, "path": str(mesh_path), "bytes": size, "reason": str(exc)}


async def _list_tools(py_exe: str, extra_env: dict[str, str]) -> list[str]:
    from fastmcp import Client
    from fastmcp.client.transports import StdioTransport

    env = dict(os.environ)
    for k in ("P2A_EXTRA_PLOTS", "P2A_DEVEL_RUNTIME", "P2A_KNOWLEDGE_SOURCES", "P2A_V4", "P2A_SPATIAL"):
        env.pop(k, None)
    env.update(extra_env)
    transport = StdioTransport(command=py_exe, args=[str(ROOT / "src" / "project_mcp.py")], env=env)
    async with Client(transport, timeout=90) as client:
        return sorted(t.name for t in await client.list_tools())


def main() -> int:
    ap = argparse.ArgumentParser(description="Preflight doctor for clusterProfiler-agent")
    ap.add_argument("--json", action="store_true", help="Emit JSON report")
    ap.add_argument("--skip-mcp", action="store_true", help="Skip live MCP stdio tool-count checks")
    args = ap.parse_args()

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    report: dict = {"root": str(ROOT), "checks": {}, "warnings": [], "errors": []}

    # 1. Python & fastmcp
    try:
        import fastmcp  # noqa: F401
        report["checks"]["python"] = {"ok": True, "executable": sys.executable, "fastmcp": True}
    except Exception as exc:
        report["checks"]["python"] = {"ok": False, "executable": sys.executable, "error": str(exc)}
        report["errors"].append(f"fastmcp unavailable in {sys.executable}")

    # 2. Rscript
    rscript = os.environ.get("P2A_RSCRIPT") or shutil.which("Rscript")
    if not rscript:
        report["checks"]["rscript"] = {"ok": False, "error": "Rscript not found"}
        report["errors"].append("Rscript not found on PATH")
    else:
        rv = subprocess.run([rscript, "--version"], capture_output=True, text=True)
        report["checks"]["rscript"] = {"ok": True, "path": rscript, "version": (rv.stderr or rv.stdout).strip()}

    # 3. Skills
    skills_dir = ROOT / "dist" / "clusterProfiler-agent" / "skill"
    skill_status = {}
    for sk in ("clusterprofiler-papers", "clusterprofiler-mcp"):
        sk_md = skills_dir / sk / "SKILL.md"
        skill_status[sk] = {"ok": sk_md.exists(), "path": str(sk_md)}
        if not sk_md.exists():
            report["errors"].append(f"missing skill: {sk_md}")
    report["checks"]["skills"] = skill_status

    # 4. R libraries & packages per tier
    renv_lib = find_renv_lib()
    lib_map = {
        "L0_stable": [str(renv_lib)] if renv_lib else [],
        "L1_extra_plots": [os.environ.get("P2A_EXTRAS_LIB") or str(ROOT / "r-extras/library")],
        "L2_devel_runtime": [os.environ.get("P2A_DEVEL_LIB") or str(ROOT / "r-runtime-devel/library")],
        "L3_knowledge_sources": [os.environ.get("P2A_EXTRA2_LIB") or str(ROOT / "r-extra2/library")],
        "L4_v4_capabilities": [os.environ.get("P2A_EXTRA3_LIB") or str(ROOT / "r-extra3/library"),
                               os.environ.get("P2A_DEVEL_LIB") or str(ROOT / "r-runtime-devel/library")],
        "L5_spatial_extension": [os.environ.get("P2A_DEVEL_LIB") or str(ROOT / "r-runtime-devel/library")],
    }
    tier_checks = {}
    if rscript:
        for tier_name, spec in manifest["tiers"].items():
            req = list(spec.get("required_packages", {}).keys())
            host = list(spec.get("host_packages", {}).keys()) + list(spec.get("host_packages_for_gsea_plots", {}).keys())
            opt = list(spec.get("optional_species_packages", {}).keys())
            all_pkgs = sorted(set(req + host + opt))
            probed = probe_r_packages(rscript, all_pkgs, lib_map.get(tier_name, []))
            missing_req = [p for p in req if not probed[p]["installed"]]
            missing_host = [p for p in host if not probed[p]["installed"]]
            missing_opt = [p for p in opt if not probed[p]["installed"]]
            ok = not missing_req and not missing_host
            tier_checks[tier_name] = {
                "ok": ok,
                "flag": spec["flag"],
                "expected_tools": spec["tools"],
                "missing_required": missing_req,
                "missing_host": missing_host,
                "missing_optional": missing_opt,
                "packages": probed,
            }
            if not ok:
                msg = f"{tier_name}: missing required={missing_req} host={missing_host}"
                if tier_name == "L0_stable":
                    report["errors"].append(msg)
                else:
                    report["warnings"].append(msg)
    report["checks"]["r_tiers"] = tier_checks

    # 5. MeSH sqlite
    mesh_env = os.environ.get("P2A_MESH_DB")
    extra2_base = Path(os.environ.get("P2A_EXTRA2_LIB") or (ROOT / "r-extra2/library"))
    mesh_path = Path(mesh_env) if mesh_env else extra2_base / "MeSH.Hsa.eg.db/inst/extdata/MeSH.Hsa.eg.db.sqlite"
    mesh_res = check_mesh_sqlite(mesh_path)
    report["checks"]["mesh_sqlite"] = mesh_res
    if not mesh_res["ok"]:
        report["warnings"].append(f"MeSH sqlite unavailable/incomplete: {mesh_res.get('reason', 'size mismatch')}")

    # 6. LLM credential presence (never prints keys)
    cfg_path = Path(os.environ.get("P2A_LLM_CONFIG", str(Path.home() / ".config/magpie/providers.json")))
    has_env_llm = bool(os.environ.get("P2A_LLM_API_KEY") and os.environ.get("P2A_LLM_BASE_URL"))
    has_cfg_llm = cfg_path.exists()
    report["checks"]["llm_config"] = {
        "ok": has_env_llm or has_cfg_llm,
        "env_vars_set": has_env_llm,
        "config_file_exists": has_cfg_llm,
        "config_path": str(cfg_path),
    }
    if not (has_env_llm or has_cfg_llm):
        report["warnings"].append("No LLM credentials detected (interpret_* will use deterministic degradation)")

    # 7. Live MCP stdio tool counts
    if not args.skip_mcp and report["checks"]["python"]["ok"]:
        mcp_checks = {}
        combos = [
            ("L0_default", {}, 18),
            ("L0_plus_L1", {"P2A_EXTRA_PLOTS": "1"}, 20),
            ("all_tiers", {
                "P2A_EXTRA_PLOTS": "1",
                "P2A_DEVEL_RUNTIME": "1",
                "P2A_KNOWLEDGE_SOURCES": "1",
                "P2A_V4": "1",
                "P2A_SPATIAL": "1",
            }, 62),
        ]
        for label, extra_env, expected in combos:
            try:
                tools = asyncio.run(_list_tools(sys.executable, extra_env))
                ok = len(tools) == expected
                mcp_checks[label] = {"ok": ok, "count": len(tools), "expected": expected}
                if not ok:
                    report["errors"].append(f"MCP {label}: got {len(tools)} tools, expected {expected}")
            except Exception as exc:
                mcp_checks[label] = {"ok": False, "error": str(exc)}
                report["errors"].append(f"MCP {label} failed: {exc}")
        report["checks"]["mcp_live"] = mcp_checks

    report["ok"] = len(report["errors"]) == 0

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"clusterProfiler-agent doctor  ({ROOT})")
        print("=" * 68)
        print(f"Python / fastmcp : {'OK' if report['checks']['python']['ok'] else 'FAIL'}  ({sys.executable})")
        print(f"Rscript          : {'OK' if report['checks']['rscript']['ok'] else 'FAIL'}  ({report['checks']['rscript'].get('path', 'missing')})")
        for sk, st in report["checks"]["skills"].items():
            print(f"Skill {sk:<22}: {'OK' if st['ok'] else 'FAIL'}")
        print("\nR Runtime Tiers:")
        for t, st in report["checks"]["r_tiers"].items():
            tag = "OK  " if st["ok"] else "WARN"
            extra = ""
            if st["missing_required"] or st["missing_host"]:
                extra = f" missing req={st['missing_required']} host={st['missing_host']}"
            elif st["missing_optional"]:
                extra = f" optional missing={st['missing_optional']}"
            print(f"  [{tag}] {t:<22} ({st['flag']:<24}) tools={st['expected_tools']}{extra}")
        m = report["checks"]["mesh_sqlite"]
        print(f"\nMeSH SQLite      : {'OK' if m['ok'] else 'WARN'}  ({m.get('bytes', 0):,} bytes)")
        l = report["checks"]["llm_config"]
        print(f"LLM credentials  : {'OK' if l['ok'] else 'WARN'}  (config={l['config_file_exists']}, env={l['env_vars_set']})")
        if "mcp_live" in report["checks"]:
            print("\nLive MCP Stdio:")
            for label, st in report["checks"]["mcp_live"].items():
                if "count" in st:
                    print(f"  [{'OK  ' if st['ok'] else 'FAIL'}] {label:<16} {st['count']}/{st['expected']} tools")
                else:
                    print(f"  [FAIL] {label:<16} {st.get('error')}")
        if report["warnings"]:
            print("\nWarnings:")
            for w in report["warnings"]:
                print(f"  - {w}")
        if report["errors"]:
            print("\nErrors:")
            for e in report["errors"]:
                print(f"  - {e}")
        print("\nOVERALL:", "PASS" if report["ok"] else "FAIL")

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
