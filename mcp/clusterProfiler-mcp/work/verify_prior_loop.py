#!/usr/bin/env python3
"""Verify C35/C36: adjudication verdicts -> interpret(prior=) closed loop."""

import asyncio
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
    "P2A_DEVEL_RUNTIME": "1", "P2A_R_LIBRARY": str(D),
    "R_LIBS": ":".join(map(str, [D, X, E, S])),
    "P2A_R_TIMEOUT": "1200",
})

prior_files = sorted((ROOT / "tmp/mcp-artifacts").glob("*/verdicts.csv"),
                     key=lambda p: p.stat().st_mtime)
PRIOR = str(prior_files[-1]) if prior_files else None
PATHWAYS = str(ROOT / "tmp/inputs/enrichGO_top2.csv")


def unwrap(r):
    return getattr(r, "data", None) or json.loads(r.content[0].text)


async def main():
    print("prior:", PRIOR)
    print("pathways:", PATHWAYS)
    if not PRIOR:
        raise SystemExit("no verdicts.csv artifact found; run verify_evidence.py first")
    t = StdioTransport(command=CFG["command"], args=CFG["args"], env=ENV)
    async with Client(t, timeout=1200) as c:
        names = [x.name for x in await c.list_tools()]
        print("interpret_with_prior mounted:", "interpret_with_prior" in names)
        r = await c.call_tool("interpret_with_prior", {
            "pathways_path": PATHWAYS,
            "prior_path": PRIOR,
            "context": "Panc1 hypoxia vs normoxia; GO BP enrichment of 403 differential genes",
            "n_pathways": 2,
            "max_prior_rows": 12,
            "max_tokens": 2048,
            "temperature": 0.2,
            "request_timeout": 300,
        })
        d = unwrap(r)
        print("prior_verdict:", d.get("prior_verdict"))
        print("schema:", d.get("schema"), "fallback:", d.get("fallback"),
              "reproducible:", d.get("reproducible"),
              "llm_unavailable:", d.get("llm_unavailable"))
        if d.get("llm_error"):
            print("llm_error:", str(d["llm_error"])[:180])
        print("prior_rows:", d.get("prior_rows"), "input_rows:", d.get("input_rows"),
              "prior_classes:", d.get("prior_classes"))
        print("fields:", d.get("fields"))
        print("conclusion:", str(d.get("conclusion", ""))[:260])
        for row in d.get("preview", []):
            print(f"  {row.get('field')}: {str(row.get('value'))[:150]}")
        print("artifacts:", [a["path"] for a in d.get("artifacts", [])])
        json_files = [a["path"] for a in d.get("artifacts", []) if a["kind"] == "json"]
        if json_files:
            obj = json.loads(Path(json_files[0]).read_text())
            print("JSON keys:", list(obj))
            assert "prior_verdict" in obj, "prior_verdict missing from JSON artifact"
            print("prior_verdict from JSON:", obj["prior_verdict"])


asyncio.run(main())
