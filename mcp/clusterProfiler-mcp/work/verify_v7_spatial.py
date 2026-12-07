"""Round-7 verification: the disclosed scope-extension tools."""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StdioTransport

R = Path.cwd()
CFG = json.loads((Path.home() / ".workbuddy/mcp.json").read_text())["mcpServers"]["clusterProfiler"]
D = R / "r-runtime-devel/library"
X = R / "r-extras/library"
E = R / "validation/r-lib"
S = R / "r-runtime/renv/library/macos/R-4.5/aarch64-apple-darwin20"
env = dict(os.environ)
env.update(CFG.get("env", {}))
env.update({
    "P2A_DEVEL_RUNTIME": "1", "P2A_KNOWLEDGE_SOURCES": "1",
    "P2A_EXTRA_PLOTS": "1", "P2A_V4": "1", "P2A_SPATIAL": "1",
    "P2A_R_LIBRARY": str(D),
    "R_LIBS": ":".join(map(str, [D, X, E, S])),
    "P2A_R_TIMEOUT": "900",
})
I = R / "tmp/inputs"
RESULTS = []


def unwrap(r):
    return getattr(r, "data", None) or json.loads(r.content[0].text)


def pick(d, suffix):
    for a in d.get("artifacts", []):
        if a["path"].endswith(suffix):
            return a["path"]
    return None


async def run(c, name, tool, args, keep=(), check=None, external=False):
    t0 = time.time()
    try:
        d = unwrap(await c.call_tool(tool, args))
        rec = {"name": name, "tool": tool, "status": "ok",
               "seconds": round(time.time() - t0, 1),
               "rows": d.get("rows"),
               "artifacts": [Path(a["path"]).name for a in d.get("artifacts", [])]}
        for k in keep:
            rec[k] = d.get(k)
        if check and not check(d):
            rec["status"] = "FAILED"
            rec["failed_assertion"] = True
        RESULTS.append(rec)
        print(f"[{'ok' if rec['status']=='ok' else 'FAIL'}] {name:28s} "
              f"{ {k: d.get(k) for k in keep} }", flush=True)
        return d
    except Exception as exc:
        msg = str(exc).replace("\n", " ")[:260]
        status = "blocked_external" if external else "FAILED"
        RESULTS.append({"name": name, "tool": tool, "status": status, "error": msg,
                        "seconds": round(time.time() - t0, 1)})
        print(f"[{'BLOCK' if external else 'FAIL'}] {name:28s} {msg[:170]}", flush=True)
        return {}


async def main():
    t = StdioTransport(command=CFG["command"], args=CFG["args"], env=env)
    async with Client(t, timeout=900) as c:
        tools = sorted(x.name for x in await c.list_tools())
        print("tools (all switches):", len(tools), flush=True)
        sc = await run(c, "GSVA four methods", "score_pathway_activity", {
            "expr_path": str(I / "v7_expr.csv"),
            "sets_path": str(I / "v7_sets.tsv"),
            "methods": ["gsva", "ssgsea", "zscore", "plage"],
        }, ("methods", "n_sets", "n_samples"),
            lambda d: len(d.get("methods") or []) == 4)
        gsva_csv = pick(sc, "activity_gsva.csv")
        sp = await run(c, "Moran/LISA/Lee", "spatial_autocorrelation", {
            "coords_path": str(I / "v7_coords.csv"),
            "scores_path": gsva_csv or str(I / "v7_expr.csv"),
            "k": 6, "permutations": 99, "seed": 0,
        }, ("statistics", "n_spots", "moran_significant", "lees_pairs"),
            lambda d: len(d.get("statistics") or []) == 3)
        moran_csv = pick(sp, "moran_global.csv")
        await run(c, "discovery hit@k / PPV", "evaluate_discovery", {
            "predictions_path": str(I / "v7_predictions.csv"),
            "truth_path": str(I / "v7_truth.csv"),
            "k_values": [1, 5, 10],
        }, ("fixed_denominator", "n_truth", "k_values"),
            lambda d: d.get("fixed_denominator") is True)
        await run(c, "cross-species orthologues", "map_cross_species", {
            "genes": ["TP53", "MYC", "HIF1A", "VEGFA", "EGFR"],
            "max_genes": 5,
        }, ("n_mapped_genes", "source"),
            lambda d: isinstance(d.get("n_mapped_genes"), int) and d["n_mapped_genes"] > 0,
            external=True)
        await run(c, "SVP four upstream methods", "svp_spatial_pipeline", {
            "expr_path": str(I / "v7_expr.csv"),
            "coords_path": str(I / "v7_coords.csv"),
            "sets_path": str(I / "v7_sets.tsv"),
            "knn_k": 8, "dims": 5, "permutations": 9,
        }, ("upstream_package", "object_class", "methods", "n_methods_called",
            "sgsa_score_matrix", "global_lees_L"),
            lambda d: d.get("n_methods_called") == 4)
        await run(c, "spatial -> prior contract", "spatial_to_prior", {
            "scores_path": moran_csv or str(I / "v7_coords.csv"),
            "verdict_level": "B", "max_rows": 10,
        }, ("schema", "not_llm_output", "allowed_wording"),
            lambda d: d.get("not_llm_output") is True)

    ok = sum(r["status"] == "ok" for r in RESULTS)
    blocked = sum(r["status"] == "blocked_external" for r in RESULTS)
    failed = sum(r["status"] == "FAILED" for r in RESULTS)
    summary = {
        "tools_available": len(tools), "checks": len(RESULTS),
        "ok": ok, "failed": failed, "blocked_external": blocked,
        "results": RESULTS,
        "scope_note": (
            "These tools cover v3 capabilities the deck marks as an independent "
            "project (SVP) or research protocol. They are reported as a disclosed "
            "scope extension, not as a change to the strict 49-item baseline."
        ),
    }
    (R / "reports/v7-spatial-verification.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSUMMARY: {ok} ok / {failed} failed / {blocked} blocked_external", flush=True)


asyncio.run(main())
