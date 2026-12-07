#!/usr/bin/env python3
"""Verify the last batch of tools: pathway fusion, reproduction gate,
MeSH via AnnotationHub, and a real STRING PPI download."""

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

ENV = dict(os.environ)
ENV.update(CFG.get("env", {}))
ENV.update({
    "P2A_DEVEL_RUNTIME": "1", "P2A_KNOWLEDGE_SOURCES": "1",
    "P2A_EXTRA_PLOTS": "1", "P2A_R_LIBRARY": str(D),
    "R_LIBS": ":".join(map(str, [D, X, E, S])),
    "P2A_R_TIMEOUT": "1800",
})
GENES = [r["ENTREZID"] for r in csv.DictReader(open(ROOT / "tests/data/ref_bitr.csv"))][:100]


def unwrap(r):
    return getattr(r, "data", None) or json.loads(r.content[0].text)


async def call(c, name, args, show=()):
    d = unwrap(await c.call_tool(name, args))
    print(f"[{name}] rows={d.get('rows')} " + " ".join(f"{k}={d.get(k)}" for k in show))
    print("   artifacts:", [Path(a["path"]).name for a in d.get("artifacts", [])])
    if d.get("preview"):
        print("   first:", str(d["preview"][0])[:170])
    return d


async def main():
    t = StdioTransport(command=CFG["command"], args=CFG["args"], env=ENV)
    async with Client(t, timeout=1800) as c:
        names = sorted(x.name for x in await c.list_tools())
        print("tools:", len(names))
        for n in ("aggregate_pathway_results", "check_reproduction",
                  "fetch_string_network", "enrich_mesh"):
            print(f"  mounted {n}: {n in names}")

        await call(c, "aggregate_pathway_results", {
            "gene_lists": [GENES[:80], GENES[20:]],
            "layer_names": ["rna", "protein"],
            "method": "brown", "ont": "BP", "pvalue_cutoff": 0.05,
        }, ("layers", "method", "pattern_rows"))

        await call(c, "check_reproduction", {
            "profiles_path": str(ROOT / "tmp/inputs/repro_profiles.csv"),
            "meta_path": str(ROOT / "tmp/inputs/repro_meta.csv"),
            "pathways_path": str(ROOT / "tmp/inputs/repro_pathways.csv"),
            "drivers": ["TP53"], "min_datasets": 2, "min_genes": 3,
        }, ("datasets", "pathways"))

        try:
            await call(c, "enrich_mesh", {
                "gene": GENES, "mesh_db": "AH121907", "pvalue_cutoff": 0.05,
                "qvalue_cutoff": 0.2,
            })
        except Exception as exc:
            print("[enrich_mesh] failed:", str(exc).replace("\n", " ")[:200])

        try:
            await call(c, "fetch_string_network", {
                "tax_id": 9606, "version": "12.0",
                "score_threshold": 900, "max_edges": 5000,
            }, ("taxID", "version", "score_threshold"))
        except Exception as exc:
            print("[fetch_string_network] failed:", str(exc).replace("\n", " ")[:200])


asyncio.run(main())
