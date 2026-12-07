#!/usr/bin/env python3
"""End-to-end verification of the six devel_extra tools (>= 4.21.6)."""

import asyncio
import csv
import hashlib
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
    "P2A_DEVEL_RUNTIME": "1",
    "P2A_R_LIBRARY": str(D),
    "R_LIBS": ":".join(map(str, [D, X, E, S])),
    "P2A_EXTRA_PLOTS": "1",
    "P2A_R_TIMEOUT": "1200",
})

GENES = [r["ENTREZID"] for r in csv.DictReader(open(ROOT / "tests/data/ref_bitr.csv"))][:100]
PE = str(ROOT / "tmp/mcp-artifacts/clusterprofiler-hoy3nbli/pathway_evidence.csv")


def unwrap(r):
    return getattr(r, "data", None) or json.loads(r.content[0].text)


async def call(c, name, args, show=()):
    r = await c.call_tool(name, args)
    d = unwrap(r)
    bits = " ".join(f"{k}={d.get(k)}" for k in show)
    print(f"[{name}] rows={d.get('rows')} {bits}")
    print(f"   artifacts: {[Path(a['path']).name for a in d.get('artifacts', [])]}")
    if d.get("preview"):
        print(f"   first: {str(d['preview'][0])[:170]}")
    return d


async def main():
    t = StdioTransport(command=CFG["command"], args=CFG["args"], env=ENV)
    async with Client(t, timeout=1200) as c:
        names = sorted(x.name for x in await c.list_tools())
        print(f"tools: {len(names)} (expected 27 + 6 = 33)")
        for n in ("reduce_terms", "writable_statements", "discover_drivers",
                  "mechanism_report", "mnse_go", "aggregate_omics"):
            print(f"  mounted {n}: {n in names}")

        await call(c, "reduce_terms", {
            "gene": GENES, "method": "jaccard", "threshold": 0.7, "ont": "BP",
        }, ("rows_before", "rows_after", "removed"))

        await call(c, "writable_statements", {"rows": [
            {"regulator": "HIF1A", "verdict": "supported", "level": "A", "sources": "tf,perturbagen", "family": False},
            {"regulator": "ATF4", "verdict": "single_source", "level": "B", "sources": "tf", "family": False},
            {"regulator": "EPAS1", "verdict": "supported", "level": "C", "sources": "tf,coexpr", "family": True},
            {"regulator": "XYZ", "verdict": "untested", "level": "C", "sources": "", "family": False},
        ]}, ("verdict_counts",))

        await call(c, "discover_drivers", {
            "signed_path": str(ROOT / "tmp/inputs/geneList_DOSE.csv"),
            "network_path": str(ROOT / "tmp/inputs/tf_edges_small.csv"),
            "id_type": "ENTREZID", "top": 5, "min_targets": 1,
        }, ("signed_genes", "network_edges", "network_source", "ranking_is_verdict"))

        await call(c, "mechanism_report", {
            "pathway_evidence_path": PE, "drivers": ["HIF1A"],
        }, ("parts",))

        p1 = await call(c, "mnse_go", {
            "ranked_path": str(ROOT / "tmp/inputs/geneList_DOSE.csv"),
            "network_paths": [str(ROOT / "tmp/inputs/chain_edges.csv"),
                              str(ROOT / "tmp/inputs/chain_edges_layer2.csv")],
            "layer_names": ["ppi", "coexpr"], "mode": "signed",
            "pvalue_cutoff": 1.0, "n_perm": 20, "seed": 0,
        }, ("layers", "network_edges", "couplings", "layer_contribution_rows", "seed"))
        p2 = await call(c, "mnse_go", {
            "ranked_path": str(ROOT / "tmp/inputs/geneList_DOSE.csv"),
            "network_paths": [str(ROOT / "tmp/inputs/chain_edges.csv"),
                              str(ROOT / "tmp/inputs/chain_edges_layer2.csv")],
            "layer_names": ["ppi", "coexpr"], "mode": "signed",
            "pvalue_cutoff": 1.0, "n_perm": 20, "seed": 0,
        })
        a = [x["path"] for x in p1["artifacts"] if x["path"].endswith("mnseGO.csv")][0]
        b = [x["path"] for x in p2["artifacts"] if x["path"].endswith("mnseGO.csv")][0]
        h = [hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in (a, b)]
        print(f"[mnse_go reproducibility] {h[0] == h[1]} sha256={h[0][:16]}")

        await call(c, "aggregate_omics", {
            "matrix_path": str(ROOT / "tmp/inputs/omics_matrix.csv"),
            "method": "mean", "input_type": "signed_score",
        }, ("layers", "method", "input"))

        try:
            await c.call_tool("aggregate_omics", {
                "matrix_path": str(ROOT / "tmp/inputs/omics_matrix.csv"),
                "method": "fisher", "input_type": "signed_score",
            })
            print("[validation] unexpectedly accepted fisher+signed_score")
        except Exception as exc:
            print("[validation] rejected incompatible aggregation:", str(exc)[:110].replace("\n", " "))


asyncio.run(main())
