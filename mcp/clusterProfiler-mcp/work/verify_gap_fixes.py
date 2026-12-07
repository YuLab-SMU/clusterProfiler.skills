#!/usr/bin/env python3
"""Verify the post-audit gap fixes through the live MCP stdio server:
  1. plot_gsea_view: gseaplot2, ridgeplot, gsearank, dotplot (P2A_EXTRA_PLOTS=1)
  2. Multi-species mouse org.Mm.eg.db: list_key_types, map_gene_ids, enrich_go, simplify_go
  3. Decoupled knowledge_sources.R (no validation/r-lib): enrich_do, enrich_mesh, build_reactome_sets
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StdioTransport

ROOT = Path(__file__).resolve().parents[1]
PY = str(ROOT / "clusterProfiler-env/bin/python")
SERVER = str(ROOT / "src/project_mcp.py")
OUT_JSON = ROOT / "reports/gap-fixes-verification.json"


def parse_result(res) -> dict:
    if hasattr(res, "data") and isinstance(res.data, dict):
        return res.data
    text = res.content[0].text
    return json.loads(text)


async def run_all() -> dict:
    env = dict(os.environ)
    env.update({
        "P2A_EXTRA_PLOTS": "1",
        "P2A_KNOWLEDGE_SOURCES": "1",
        "P2A_OUTPUT_ROOT": str(ROOT / "tmp/mcp-artifacts"),
    })
    transport = StdioTransport(command=PY, args=[SERVER], env=env)
    checks: list[dict] = []

    async with Client(transport, timeout=300) as client:
        # 1. GSEA plots (4 kinds)
        gl_file = str(ROOT / "tmp/inputs/geneList_DOSE.csv")
        for kind in ("gseaplot2", "ridgeplot", "gsearank", "dotplot"):
            try:
                res = parse_result(await client.call_tool("plot_gsea_view", {
                    "gene_list_file": gl_file,
                    "kind": kind,
                    "ont": "BP",
                    "show_n": 3 if kind == "gseaplot2" else 6,
                    "seed": 42,
                }))
                png = Path(res["artifacts"][0]["path"])
                csv = Path(res["artifacts"][1]["path"])
                ok = png.exists() and png.stat().st_size > 1000 and csv.exists() and res["rows"] > 0
                checks.append({
                    "name": f"plot_gsea_view:{kind}",
                    "ok": ok,
                    "rows": res["rows"],
                    "terms_plotted": res["terms_plotted"],
                    "png_bytes": png.stat().st_size if png.exists() else 0,
                    "png_path": str(png),
                })
            except Exception as exc:
                checks.append({"name": f"plot_gsea_view:{kind}", "ok": False, "error": str(exc)})

        # 2. Mouse org.Mm.eg.db (list_key_types, map_gene_ids, enrich_go, simplify_go)
        try:
            kt = parse_result(await client.call_tool("list_key_types", {"orgdb": "org.Mm.eg.db"}))
            checks.append({
                "name": "mouse:list_key_types",
                "ok": "SYMBOL" in kt.get("key_types", []) and "ENTREZID" in kt.get("key_types", []),
                "count": len(kt.get("key_types", [])),
            })
        except Exception as exc:
            checks.append({"name": "mouse:list_key_types", "ok": False, "error": str(exc)})

        mouse_genes = [
            "Trp53", "Cdkn1a", "Mdm2", "Bax", "Bbc3", "Gadd45a", "Atm", "Chek2",
            "Ccnb1", "Cdk1", "Cdk2", "Ccna2", "Pcna", "Mcm2", "Mcm3", "Mcm4",
            "Mcm5", "Mcm6", "Mcm7", "Top2a", "Brca1", "Rad51", "Aurka", "Plk1",
        ]
        try:
            mp = parse_result(await client.call_tool("map_gene_ids", {
                "gene": mouse_genes[:6],
                "from_type": "SYMBOL",
                "to_type": ["ENTREZID"],
                "orgdb": "org.Mm.eg.db",
            }))
            checks.append({
                "name": "mouse:map_gene_ids",
                "ok": (mp.get("mapped_count") or 0) >= 5 and (mp.get("mapping_rows") or 0) >= 5,
                "mapped_count": mp.get("mapped_count"),
                "mapping_rows": mp.get("mapping_rows"),
            })
        except Exception as exc:
            checks.append({"name": "mouse:map_gene_ids", "ok": False, "error": str(exc)})

        try:
            ego = parse_result(await client.call_tool("enrich_go", {
                "gene": mouse_genes,
                "orgdb": "org.Mm.eg.db",
                "key_type": "SYMBOL",
                "ont": "BP",
            }))
            checks.append({
                "name": "mouse:enrich_go",
                "ok": ego.get("rows", 0) > 10,
                "rows": ego.get("rows", 0),
            })
        except Exception as exc:
            checks.append({"name": "mouse:enrich_go", "ok": False, "error": str(exc)})

        try:
            simp = parse_result(await client.call_tool("simplify_go", {
                "gene": mouse_genes,
                "orgdb": "org.Mm.eg.db",
                "key_type": "SYMBOL",
                "ont": "BP",
                "cutoff": 0.7,
            }))
            checks.append({
                "name": "mouse:simplify_go",
                "ok": (simp.get("rows") or 0) > 0 and simp.get("rows") < simp.get("rows_before", 0) and simp.get("sem_data_orgdb") == "org.Mm.eg.db",
                "rows_before": simp.get("rows_before"),
                "rows_after": simp.get("rows"),
                "sem_data_orgdb": simp.get("sem_data_orgdb"),
            })
        except Exception as exc:
            checks.append({"name": "mouse:simplify_go", "ok": False, "error": str(exc)})

        # 3. Decoupled knowledge_sources.R (DO + MeSH + Reactome without validation/r-lib)
        de_genes = (ROOT / "tmp/inputs/de_entrez.txt").read_text().split()
        for tool_name, tool_args in [
            ("enrich_do", {"gene": de_genes, "pvalue_cutoff": 0.05}),
            ("enrich_mesh", {"gene": de_genes, "category": "C", "pvalue_cutoff": 0.05}),
            ("build_reactome_sets", {}),
        ]:
            try:
                res = parse_result(await client.call_tool(tool_name, tool_args))
                n = res.get("rows", res.get("sets", 0))
                checks.append({
                    "name": f"decoupled:{tool_name}",
                    "ok": n > 0,
                    "count": n,
                })
            except Exception as exc:
                checks.append({"name": f"decoupled:{tool_name}", "ok": False, "error": str(exc)})

    ok_n = sum(1 for c in checks if c["ok"])
    fail_n = len(checks) - ok_n
    summary = {"ok": ok_n, "failed": fail_n, "total": len(checks), "checks": checks}
    OUT_JSON.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


if __name__ == "__main__":
    res = asyncio.run(run_all())
    for c in res["checks"]:
        tag = "PASS" if c["ok"] else "FAIL"
        print(f"  {tag}  {c['name']}  { {k: v for k, v in c.items() if k not in ('name', 'ok')} }")
    print(f"\nSUMMARY: {res['ok']}/{res['total']} passed, {res['failed']} failed")
    sys.exit(0 if res["failed"] == 0 else 1)
