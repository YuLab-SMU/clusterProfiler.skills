"""Round-5 verification: aisdk full family, enrichit engine benchmark,
plus the documented MeSH blocker evidence."""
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
    "P2A_EXTRA_PLOTS": "1", "P2A_V4": "1",
    "P2A_R_LIBRARY": str(D),
    "R_LIBS": ":".join(map(str, [D, X, E, S])),
    "P2A_R_TIMEOUT": "900",
})

RESULTS = []


def unwrap(r):
    return getattr(r, "data", None) or json.loads(r.content[0].text)


async def run(c, name, tool, args, checks):
    t0 = time.time()
    try:
        d = unwrap(await c.call_tool(tool, args))
        rec = {"name": name, "tool": tool, "status": "ok",
               "seconds": round(time.time() - t0, 1),
               "artifacts": [Path(a["path"]).name for a in d.get("artifacts", [])]}
        for k in checks:
            rec[k] = d.get(k)
        failed = [k for k, pred in checks.items() if not pred(d.get(k))]
        if failed:
            rec["status"] = "FAILED"
            rec["failed_assertions"] = failed
        RESULTS.append(rec)
        print(f"[{'ok' if rec['status'] == 'ok' else 'FAIL'}] {name:26s} "
              f"{ {k: d.get(k) for k in checks} }", flush=True)
    except Exception as exc:
        RESULTS.append({"name": name, "tool": tool, "status": "FAILED",
                        "error": str(exc).replace("\n", " ")[:300]})
        print(f"[FAIL] {name:26s} {str(exc)[:180]}", flush=True)


MESH_BLOCKER = {
    "status": "documented_blocker",
    "item": "C13 MeSH organism-specific annotation database",
    "paths_tried": [
        {"path": "AnnotationHub AH121907 (v010) cached sqlite",
         "evidence": "SQLite header page_count=1,296,248 x 4096 => 5.31 GB expected; cached file only 21,852,160 bytes (0.41%). AnnotationDbi::loadDb reports 'database disk image is malformed'.",
         "result": "unusable"},
        {"path": "AnnotationHub AH121659 (v009) cached sqlite",
         "evidence": "header page_count=1,289,982 x 4096 => ~5.28 GB expected; cached file only 7,700,480 bytes. loadDb reports 'database disk image is malformed'.",
         "result": "unusable"},
        {"path": "AnnotationHub azure blob direct download (Range request)",
         "evidence": "curl -k --http1.1 -r 0-1023 fails with SSL_ERROR_SYSCALL through the local proxy; HEAD only returns 'HTTP/1.1 200 Connection Established' with no content-length.",
         "result": "unreachable"},
        {"path": "GenDOO source tables (rikenbit/mesh-workflow/src/download_gendoo.sh)",
         "evidence": "http/https gendoo.dbcls.jp/data/score.gene.human.coding.A.tab both return HTTP 503 Service Unavailable.",
         "result": "unreachable"},
        {"path": "meshes bundled data",
         "evidence": "meshtbl (164,135 rows: meshID/parent/Ontology) and meshterms (31,110 rows: MESHID/MESHTERM) contain only MeSH ontology, no gene-to-MeSH mapping, so no enrichment set can be built from them.",
         "result": "insufficient"},
    ],
    "conclusion": "No complete organism-specific MeSHDb can be obtained under the local network conditions. C13 remains PARTIAL rather than being marked covered with fabricated data.",
}


async def main():
    t = StdioTransport(command=CFG["command"], args=CFG["args"], env=env)
    async with Client(t, timeout=900) as c:
        tools = sorted(x.name for x in await c.list_tools())
        print("tools (fully enabled):", len(tools), flush=True)
        await run(c, "aisdk full family", "aisdk_extension_inventory", {}, {
            "n_extensions": lambda v: v == 12,
            "n_loadable": lambda v: v == 14,
            "n_live_calls_ok": lambda v: v >= 9,
        })
        await run(c, "enrichit engine benchmark", "benchmark_enrichment_engine",
                  {"repeats": 3}, {
                      "n_sets": lambda v: isinstance(v, int) and v > 10000,
                      "speedup_vs_stable": lambda v: isinstance(v, (int, float)) and v > 1,
                      "term_agreement_jaccard": lambda v: v == 1,
                      "median_stable_sec": lambda v: isinstance(v, (int, float)) and v > 0,
                  })
    ok = sum(r["status"] == "ok" for r in RESULTS)
    failed = [r for r in RESULTS if r["status"] != "ok"]
    summary = {
        "tools_available": len(tools), "checks": len(RESULTS),
        "ok": ok, "failed": len(failed),
        "results": RESULTS, "mesh_blocker": MESH_BLOCKER,
    }
    (R / "reports/v5-tools-verification.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSUMMARY: {ok}/{len(RESULTS)} ok, {len(failed)} FAILED", flush=True)


asyncio.run(main())
