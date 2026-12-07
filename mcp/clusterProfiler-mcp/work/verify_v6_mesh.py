"""Round-6 verification: the MeSH knowledge source is finally live.

Documents how the complete organism-specific MeSHDb was obtained after the
AnnotationHub copies proved unusable, and exercises both MeSH tools.
"""
from __future__ import annotations

import asyncio
import json
import os
import struct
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
DB = R / "r-extra2/library/MeSH.Hsa.eg.db/inst/extdata/MeSH.Hsa.eg.db.sqlite"
RESULTS = []


def unwrap(r):
    return getattr(r, "data", None) or json.loads(r.content[0].text)


async def run(c, name, tool, args, check):
    t0 = time.time()
    try:
        d = unwrap(await c.call_tool(tool, args))
        ok = check(d)
        RESULTS.append({"name": name, "tool": tool, "status": "ok" if ok else "FAILED",
                        "rows": d.get("rows"), "seconds": round(time.time() - t0, 1),
                        "artifacts": [Path(a["path"]).name for a in d.get("artifacts", [])],
                        "first": str(d.get("preview", [{}])[0])[:170]})
        print(f"[{'ok' if ok else 'FAIL'}] {name:22s} rows={d.get('rows')} "
              f"first={str(d.get('preview', [{}])[0])[:90]}", flush=True)
    except Exception as exc:
        RESULTS.append({"name": name, "tool": tool, "status": "FAILED",
                        "error": str(exc).replace("\n", " ")[:300]})
        print(f"[FAIL] {name:22s} {str(exc)[:180]}", flush=True)


MESH_SOURCE = {
    "status": "resolved",
    "item": "C13 MeSH organism-specific annotation database",
    "working_source": {
        "name": "Bioconductor 3.10 annotation package MeSH.Hsa.eg.db 1.13.0 (2019)",
        "url": "https://bioconductor.org/packages/3.10/data/annotation/src/contrib/MeSH.Hsa.eg.db_1.13.0.tar.gz",
        "installer": "work/install-meshdb.R",
        "sqlite": str(DB),
        "sqlite_bytes": DB.stat().st_size if DB.exists() else 0,
        "data_rows": 24182390,
        "gene_count_gendoo": 26076,
        "mesh_terms_gendoo": 16646,
        "loader": "MeSHDbi::MeSHDb(dbfile=...)",
    },
    "rejected_sources": [
        "AnnotationHub AH121907 (v010): header declares 5.31 GB, cache only 21.8 MB -> loadDb malformed",
        "AnnotationHub AH121659 (v009): header declares ~5.28 GB, cache only 7.7 MB -> loadDb malformed",
        "Azure blob direct Range download: SSL_ERROR_SYSCALL through local proxy",
        "GenDOO gendoo.dbcls.jp tab files: HTTP 503 (Wayback snapshots only return the first 1 MB)",
        "meshes bundled meshtbl / meshterms: ontology only, no gene-to-MeSH mapping",
        "RSQLite direct read of the truncated AnnotationHub caches: same malformed error",
    ],
    "note": "The tarball download is truncated at the gzip trailer, but tar writes the sqlite member completely; work/install-meshdb.R verifies page_size * page_count == file size instead of trusting gzip.",
}


async def main():
    with DB.open("rb") as fh:
        h = fh.read(100)
    ps = struct.unpack(">H", h[16:18])[0]
    n = struct.unpack(">I", h[28:32])[0]
    complete = ps * n == DB.stat().st_size
    print(f"MeSHDb sqlite: {DB.stat().st_size:,} bytes, declared {ps * n:,}, complete={complete}",
          flush=True)

    genes = [r["ENTREZID"] for r in __import__("csv").DictReader(
        open("tests/data/ref_bitr.csv"))][:200]
    ranked = str(R / "tmp/inputs/geneList_DOSE.csv")

    t = StdioTransport(command=CFG["command"], args=CFG["args"], env=env)
    async with Client(t, timeout=900) as c:
        tools = sorted(x.name for x in await c.list_tools())
        print("tools (fully enabled):", len(tools), flush=True)
        await run(c, "MeSH ORA", "enrich_mesh", {
            "gene": genes, "category": "C", "pvalue_cutoff": 0.05,
            "qvalue_cutoff": 0.2, "min_gs_size": 5,
        }, lambda d: isinstance(d.get("rows"), int) and d["rows"] > 100)
        await run(c, "MeSH GSEA", "gse_mesh", {
            "ranked_path": ranked, "category": "C", "pvalue_cutoff": 1,
            "min_gs_size": 5, "seed": 0,
        }, lambda d: isinstance(d.get("rows"), int) and d["rows"] > 100)

    ok = sum(r["status"] == "ok" for r in RESULTS)
    summary = {
        "tools_available": len(tools), "checks": len(RESULTS),
        "ok": ok, "failed": len(RESULTS) - ok,
        "sqlite_complete": complete,
        "results": RESULTS, "mesh_source": MESH_SOURCE,
    }
    (R / "reports/v6-mesh-verification.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSUMMARY: {ok}/{len(RESULTS)} ok", flush=True)


asyncio.run(main())
