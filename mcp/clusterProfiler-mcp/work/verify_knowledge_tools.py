#!/usr/bin/env python3
"""Verify P2A_KNOWLEDGE_SOURCES tools (DOSE / meshes / reactome.db)."""

import asyncio
import csv
import json
import os
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StdioTransport

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((Path.home() / ".workbuddy/mcp.json").read_text())["mcpServers"]["clusterProfiler"]
D = ROOT / "r-runtime-devel/library"
X = ROOT / "r-extras/library"
E = ROOT / "validation/r-lib"
S = ROOT / "r-runtime/renv/library/macos/R-4.5/aarch64-apple-darwin20"
K = ROOT / "r-extra2/library"

ENV = dict(os.environ)
ENV.update(CFG.get("env", {}))
ENV.update({
    "P2A_DEVEL_RUNTIME": "1", "P2A_KNOWLEDGE_SOURCES": "1",
    "P2A_R_LIBRARY": str(D),
    "R_LIBS": ":".join(map(str, [D, X, E, S])),  # deliberately NOT r-extra2
    "P2A_R_TIMEOUT": "900",
})

GENES = [r["ENTREZID"] for r in csv.DictReader(open(ROOT / "tests/data/ref_bitr.csv"))][:100]


def unwrap(r):
    return getattr(r, "data", None) or json.loads(r.content[0].text)


async def main():
    t = StdioTransport(command=CFG["command"], args=CFG["args"], env=ENV)
    async with Client(t, timeout=900) as c:
        names = sorted(x.name for x in await c.list_tools())
        print("tools:", len(names))
        for n in ("enrich_do", "gse_do", "enrich_mesh", "gse_mesh", "build_reactome_sets"):
            print(f"  mounted {n}: {n in names}")

        d = unwrap(await c.call_tool("enrich_do", {
            "gene": GENES, "pvalue_cutoff": 0.05, "qvalue_cutoff": 0.2}))
        print("[enrich_do] rows:", d.get("rows"), "meta:", d.get("extra"))
        print("   first:", str(d.get("preview", [{}])[0])[:150])

        d2 = unwrap(await c.call_tool("gse_do", {
            "ranked_path": str(ROOT / "tmp/inputs/geneList_DOSE.csv"),
            "pvalue_cutoff": 0.05, "seed": 0}))
        print("[gse_do] rows:", d2.get("rows"), "meta:", d2.get("extra"))

        d3 = unwrap(await c.call_tool("build_reactome_sets", {"max_terms": 3000}))
        print("[build_reactome_sets] rows:", d3.get("rows"), "terms:", d3.get("terms"),
              "artifacts:", [Path(a["path"]).name for a in d3.get("artifacts", [])])
        t2g = None
        t2n = None
        for a in d3.get("artifacts", []):
            if "TERM2GENE" in a["path"]:
                t2g = a["path"]
            elif "TERM2NAME" in a["path"]:
                t2n = a["path"]

        if t2g:
            d4 = unwrap(await c.call_tool("enrich_custom_sets", {
                "gene": GENES, "term2gene_path": t2g, "term2name_path": t2n,
                "pvalue_cutoff": 0.05, "qvalue_cutoff": 0.2,
                "min_gs_size": 5, "max_gs_size": 500}))
            print("[Reactome ORA via enrich_custom_sets] rows:", d4.get("rows"))
            print("   first:", str(d4.get("preview", [{}])[0])[:170])

        try:
            await c.call_tool("enrich_mesh", {"gene": GENES})
            print("[enrich_mesh] unexpectedly succeeded")
        except Exception as exc:
            msg = str(exc).replace("\n", " ")
            print("[enrich_mesh] clear upstream error:", "MeSHDb" in msg, "|", msg[:190])


asyncio.run(main())
