"""End-to-end verification of the round-4 v3-deck tools."""
from __future__ import annotations

import asyncio
import json
import math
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
    "P2A_EXTRA_PLOTS": "1", "P2A_V4": "1",
    "P2A_R_LIBRARY": str(D),
    "R_LIBS": ":".join(map(str, [D, X, E, S])),
    "P2A_R_TIMEOUT": "600",
})

RESULTS = []


def unwrap(r):
    return getattr(r, "data", None) or json.loads(r.content[0].text)


def rank_of(d):
    p = next((a["path"] for a in d.get("artifacts", []) if a["path"].endswith("design_ranked.csv")), None)
    if not p:
        return []
    return [row["gene"] for row in __import__("csv").DictReader(open(p))]


def spearman(a, b):
    common = set(a) & set(b)
    ra = {g: i for i, g in enumerate(a)}
    rb = {g: i for i, g in enumerate(b)}
    xs = [ra[g] for g in common]
    ys = [rb[g] for g in common]
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return round(num / den, 4) if den else None


async def run(c, name, tool, args, keep=()):
    t0 = time.time()
    try:
        d = unwrap(await c.call_tool(tool, args))
        rec = {"name": name, "tool": tool, "status": "ok",
               "rows": d.get("rows"),
               "seconds": round(time.time() - t0, 1),
               "artifacts": [Path(a["path"]).name for a in d.get("artifacts", [])]}
        for k in keep:
            rec[k] = d.get(k)
        RESULTS.append(rec)
        print(f"[ok]   {name:28s} rows={d.get('rows')} "
              f"{ {k: str(d.get(k))[:60] for k in keep} }", flush=True)
        return d
    except Exception as exc:
        msg = str(exc).replace("\n", " ")[:300]
        RESULTS.append({"name": name, "tool": tool, "status": "FAILED", "error": msg,
                        "seconds": round(time.time() - t0, 1)})
        print(f"[FAIL] {name:28s} {msg}", flush=True)
        return {}


async def main():
    t = StdioTransport(command=CFG["command"], args=CFG["args"], env=env)
    async with Client(t, timeout=900) as c:
        tools = sorted(x.name for x in await c.list_tools())
        print("tools:", len(tools), flush=True)
        print("v4 tools:", [x for x in tools if x in {
            "design_ranked_gsea", "list_gene_set_sources", "build_gson_object",
            "enrich_microbiome", "build_mechgraph", "semantic_modules",
            "interpret_multi_agent", "acp_agent_control", "drive_external_agent",
            "orchestrate_mission", "session_ledger"}], flush=True)

        I = R / "tmp/inputs"
        naive = await run(c, "design naive", "design_ranked_gsea", {
            "counts_path": str(I / "v4_counts.csv"), "meta_path": str(I / "v4_meta.csv"),
            "design": "~ treatment", "contrast": ["treatment", "DPN", "control"],
            "gene_sets_path": str(I / "v4_term2gene.tsv"), "n_perm": 100,
        }, ("method", "vst", "gsea_rows", "upstream_dsea_exported"))
        adj = await run(c, "design patient+treatment", "design_ranked_gsea", {
            "counts_path": str(I / "v4_counts.csv"), "meta_path": str(I / "v4_meta.csv"),
            "design": "~ patient + treatment", "contrast": ["treatment", "DPN", "control"],
            "gene_sets_path": str(I / "v4_term2gene.tsv"), "n_perm": 100,
        }, ("method", "vst", "gsea_rows", "upstream_dsea_exported"))
        a, b = rank_of(naive), rank_of(adj)
        if a and b:
            overlap = len(set(a[:20]) & set(b[:20]))
            print(f"       ranking changed: top20 overlap={overlap}/20 "
                  f"spearman={spearman(a, b)} (v3 P6 claim)", flush=True)
            RESULTS.append({"name": "design_ranking_diff", "status": "ok",
                            "top20_overlap": overlap, "spearman": spearman(a, b)})

        await run(c, "gene set sources", "list_gene_set_sources", {},
                  ("n_microbiome", "n_msigdb"))
        await run(c, "GSON from MicrobiomeProfiler", "build_gson_object",
                  {"source": "microbiome", "dataset": "ko", "name": "v4_ko"},
                  ("n_sets", "roundtrip_verified", "object_class"))
        await run(c, "GSON from MSigDB", "build_gson_object",
                  {"source": "msigdb", "collection": "H", "name": "v4_hallmark"},
                  ("n_sets", "roundtrip_verified"))
        await run(c, "microbiome ORA (KO)", "enrich_microbiome",
                  {"dataset": "ko", "genes_path": str(I / "v4_ko_genes.csv"),
                   "mode": "ora", "pvalue_cutoff": 1, "qvalue_cutoff": 1},
                  ("engine", "n_sets"))
        await run(c, "microbiome GSEA (KO)", "enrich_microbiome",
                  {"dataset": "ko", "ranked_path": str(I / "v4_ko_ranked.csv"),
                   "mode": "gsea", "n_perm": 50}, ("engine", "n_sets"))
        await run(c, "mechgraph object", "build_mechgraph",
                  {"edges_path": str(I / "tf_edges_small.csv")},
                  ("n_nodes", "n_edges", "validation"))
        await run(c, "GO semantic modules", "semantic_modules",
                  {"pathways_path": str(I / "enrichGO_symbol.csv"), "max_terms": 12,
                   "threshold": 0.7}, ("n_terms", "n_modules"))
        await run(c, "multi-agent interpret", "interpret_multi_agent",
                  {"pathways_path": str(I / "enrichGO_symbol.csv"), "mode": "agent",
                   "n_pathways": 3, "request_timeout": 60},
                  ("mode", "llm_unavailable", "schema"))
        await run(c, "ACP control surface", "acp_agent_control", {"readonly": True},
                  ("n_adapters", "n_limits", "n_bridge_tools", "cli_available"))
        await run(c, "ACP dry run (dsh)", "drive_external_agent",
                  {"agent": "dsh", "dry_run": True},
                  ("spawned", "permissions_in_r"))
        await run(c, "ACP real drive (dsh)", "drive_external_agent",
                  {"agent": "dsh", "dry_run": False,
                   "prompt": "Reply with exactly: PONG", "timeout_secs": 60},
                  ("spawned", "ready", "llm_answer", "transport_error"))
        await run(c, "orchestrate mission", "orchestrate_mission",
                  {"goal": "Interpret and adjudicate the hypoxia enrichment chain",
                   "steps": [
                       {"id": "enrich", "description": "Run GO/KEGG enrichment", "executor": "r"},
                       {"id": "evidence", "description": "Collect GPSAdb evidence", "executor": "r"},
                       {"id": "report", "description": "Write verdict-constrained report", "executor": "r"},
                   ], "max_steps_per_agent": 3, "max_depth": 2},
                  ("n_steps", "mission_class", "llm_invoked"))
        led = await run(c, "session ledger", "session_ledger",
                        {"run_json": str(R / "reports/end-to-end-run.json"),
                         "label": "v4-run-1"},
                        ("n_steps", "n_artifacts", "session_id"))
        if led.get("ledger_json"):
            await run(c, "session ledger diff", "session_ledger",
                      {"run_json": str(R / "reports/end-to-end-run.json"),
                       "compare_to": led["ledger_json"], "label": "v4-run-2"},
                      ("comparison", "n_artifacts"))

    ok = sum(r["status"] == "ok" for r in RESULTS)
    failed = [r for r in RESULTS if r["status"] != "ok"]
    summary = {"tools_available": len(tools), "checks": len(RESULTS),
               "ok": ok, "failed": len(failed), "results": RESULTS}
    (R / "reports/v4-tools-verification.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSUMMARY: {ok}/{len(RESULTS)} ok, {len(failed)} FAILED", flush=True)
    for f in failed:
        print("  FAILED:", f["name"], f.get("error", "")[:200], flush=True)


asyncio.run(main())
