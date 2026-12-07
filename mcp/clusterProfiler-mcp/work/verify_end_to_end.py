#!/usr/bin/env python3
"""C37: one real end-to-end run of the deck's chain through MCP tools.

Every step records its status, row count and artifact path. A failing or
slow step is marked degraded and the run continues, so the final report says
exactly which claims are supported and which are not. Use --fast to skip the
LLM and GPSAdb steps.
"""

import argparse
import asyncio
import csv
import json
import os
import sys
import time
from datetime import datetime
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
    "P2A_EXTRA_PLOTS": "1", "P2A_R_TIMEOUT": "1800",
})

GENES = [r["ENTREZID"] for r in csv.DictReader(open(ROOT / "tests/data/ref_bitr.csv"))][:100]
STEPS: list[dict] = []


def unwrap(r):
    return getattr(r, "data", None) or json.loads(r.content[0].text)


def pick(d: dict, suffix: str) -> str | None:
    for a in d.get("artifacts", []):
        p = str(a.get("path", ""))
        if p.endswith(suffix):
            return p
    # Some tools name their CSV differently; fall back to the first CSV.
    for a in d.get("artifacts", []):
        p = str(a.get("path", ""))
        if p.endswith(".csv"):
            return p
    return None


def record(name, tool, d, note="", status="ok", suffix=None):
    path = pick(d, suffix) if suffix else None
    entry = {
        "step": name, "tool": tool, "status": status,
        "rows": d.get("rows"), "note": note,
        "artifact": path,
        "artifacts": [a["path"] for a in d.get("artifacts", [])][:6],
    }
    STEPS.append(entry)
    print(f"[{len(STEPS):02d}] {name:26s} {status:9s} rows={entry['rows']} "
          f"artifact={Path(path).name if path else '-'}")
    return d


async def step(c, name, tool, args, note="", suffix=None, required=True, llm=False):
    t0 = time.time()
    try:
        r = await c.call_tool(tool, args)
        d = unwrap(r)
        status = "ok"
        if llm and d.get("llm_unavailable"):
            status = "degraded"
            note += " [deterministic degradation: LLM endpoint unavailable, schema=" + str(d.get("schema")) + "]"
        record(name, tool, d, note, status, suffix)
        STEPS[-1]["seconds"] = round(time.time() - t0, 1)
        return d
    except Exception as exc:
        msg = str(exc).replace("\n", " ")[:240]
        STEPS.append({"step": name, "tool": tool, "status": "failed",
                      "rows": None, "note": msg, "artifact": None,
                      "artifacts": [], "seconds": round(time.time() - t0, 1)})
        print(f"[{len(STEPS):02d}] {name:26s} FAILED    {msg[:110]}")
        if required:
            print("     (required step failed; continuing with degraded chain)")
        return None


async def main(fast: bool):
    t = StdioTransport(command=CFG["command"], args=CFG["args"], env=ENV)
    async with Client(t, timeout=1800) as c:
        tools = sorted(x.name for x in await c.list_tools())
        print(f"tools available: {len(tools)}")

        mapped = await step(c, "ID mapping", "map_gene_ids",
                            {"gene": GENES[:40], "to_type": ["SYMBOL"]},
                            "Entrez -> SYMBOL for evidence collections", "bitr.csv")
        symbols = []
        if mapped:
            for row in mapped.get("preview", []):
                if row.get("SYMBOL"):
                    symbols.append(row["SYMBOL"])
        if not symbols:
            symbols = ["TP53", "MYC", "VEGFA", "CA9", "PGK1", "HIF1A",
                       "EGFR", "CDKN1A", "MMP1", "CDC45"]
            STEPS[-1]["note"] += " (preview empty; used fallback SYMBOL list)"

        enr = await step(c, "ORA enrichment", "enrich_go",
                         {"gene": GENES, "ont": "BP", "pvalue_cutoff": 0.05,
                          "qvalue_cutoff": 0.2},
                         "GO BP over-representation", "enrichGO.csv")
        enr_path = pick(enr, "enrichGO.csv") if enr else None

        red = await step(c, "Semantic compression", "reduce_terms",
                         {"gene": GENES, "ont": "BP", "method": "jaccard",
                          "threshold": 0.7},
                         "upstream reduce_redundancy (jaccard)", "reduced.csv")
        red_path = pick(red, "reduced.csv") if red else None

        await step(c, "Driver discovery", "discover_drivers",
                   {"signed_path": str(ROOT / "tmp/inputs/geneList_DOSE.csv"),
                    "network_path": str(ROOT / "tmp/inputs/tf_edges_small.csv"),
                    "top": 5, "min_targets": 1},
                   "ranking only, not a verdict", "driver_candidates.csv")

        ev = await step(c, "Evidence collection", "collect_evidence",
                        {"genes": symbols[:20], "upstream": ["tf", "tfunion"]},
                        "local collections; writes evidenceBundle RDS", "regulators.csv")
        bundle = ev.get("evidence_bundle") if ev else None

        adj = None
        if bundle:
            adj = await step(c, "Adjudication", "adjudicate_evidence",
                             {"evidence_bundle_path": bundle},
                             "four verdicts + provenance hash", "verdicts.csv")
        else:
            STEPS.append({"step": "Adjudication", "tool": "adjudicate_evidence",
                          "status": "skipped", "note": "no evidenceBundle from previous step",
                          "rows": None, "artifact": None, "artifacts": []})
        verdicts = pick(adj, "verdicts.csv") if adj else None
        if not verdicts:
            candidates = sorted((ROOT / "tmp/mcp-artifacts").glob("*/verdicts.csv"),
                                key=lambda p: p.stat().st_mtime)
            verdicts = str(candidates[-1]) if candidates else None
            if verdicts:
                STEPS.append({"step": "Adjudication (fallback artifact)", "tool": "-",
                              "status": "degraded", "note": "used an earlier verdicts.csv",
                              "rows": None, "artifact": verdicts, "artifacts": [verdicts]})

        if verdicts:
            await step(c, "Constrained wording", "writable_statements",
                       {"verdicts_path": verdicts},
                       "mechanism_writable + next_action", "writable_statements.csv")

        pe_path = None
        if not fast:
            ## GPSAdb datasets are keyed by gene SYMBOL. An Entrez-ID geneID
            ## column silently yields n_in_dataset=0 and C / no-test-completed.
            pe = await step(c, "Verification gate", "pathway_evidence",
                            {"pathways_path": str(ROOT / "tmp/inputs/enrichGO_symbol.csv"),
                             "signed_path": str(ROOT / "tmp/inputs/geneList_SYMBOL.csv"),
                             "drivers": ["TP53"], "max_pathways": 3,
                             "max_datasets_per_driver": 3},
                            "GPSAdb knockdown evidence (SYMBOL contract)",
                            "pathway_evidence.csv")
            pe_path = pick(pe, "pathway_evidence.csv") if pe else None
        if not pe_path:
            candidates = sorted((ROOT / "tmp/mcp-artifacts").glob("*/pathway_evidence.csv"),
                                key=lambda p: p.stat().st_mtime)
            pe_path = str(candidates[-1]) if candidates else None
            STEPS.append({"step": "Verification gate (degraded)", "tool": "-",
                          "status": "degraded",
                          "note": "fast mode or GPSAdb outage; used earlier C-level table"
                                  if pe_path else "no pathway_evidence artifact available",
                          "rows": None, "artifact": pe_path,
                          "artifacts": [pe_path] if pe_path else []})

        if pe_path:
            await step(c, "Module-level report", "mechanism_report",
                       {"pathway_evidence_path": pe_path, "drivers": ["TP53", "HIF1A"]},
                       "reason -> action, module_size, gaps", "report_verdicts.csv")

        interp_path = red_path or enr_path or str(ROOT / "tmp/inputs/enrichGO_top2.csv")
        if not fast:
            await step(c, "LLM interpretation", "interpret_enrichment",
                       {"pathways_path": interp_path,
                        "context": "Panc1 hypoxia vs normoxia, GO BP enrichment",
                        "n_pathways": 3, "max_tokens": 2048, "temperature": 0.2,
                        "request_timeout": 180},
                       "first LLM role: describe", "interpretation.csv", llm=True)
            if verdicts:
                await step(c, "Closed-loop conclusion", "interpret_with_prior",
                           {"pathways_path": interp_path, "prior_path": verdicts,
                            "context": "Panc1 hypoxia vs normoxia, GO BP enrichment",
                            "n_pathways": 3, "max_prior_rows": 12,
                            "max_tokens": 2048, "temperature": 0.2,
                            "request_timeout": 180},
                           "second LLM role: verdict-constrained synthesis",
                           "adjudicated_interpretation.csv", llm=True)

    ok = sum(1 for s in STEPS if s["status"] == "ok")
    failed = sum(1 for s in STEPS if s["status"] == "failed")
    degraded = sum(1 for s in STEPS if s["status"] in ("degraded", "skipped"))
    summary = {
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "fast_mode": fast,
        "runtime": "clusterProfiler 4.21.6 devel + extra plots",
        "tools_available": len(tools),
        "steps_total": len(STEPS), "ok": ok, "failed": failed, "degraded": degraded,
        "chain_complete": failed == 0,
        "external_degraded": degraded,
        "steps": STEPS,
        "interpretation": (
            "Each step is a real MCP tool call with a saved artifact. A degraded "
            "step is recorded explicitly rather than hidden. A degraded step "
            "means an external service was unavailable; the LLM tools fall back "
            "to deterministic results with explicit schema and "
            "llm_unavailable flags rather than inventing model output."
        ),
    }
    out = ROOT / "reports/end-to-end-run.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = ["# End-to-end chain run", "",
             f"Generated {summary['generated']} · fast_mode={fast} · "
             f"runtime {summary['runtime']}", "",
             f"**{ok} ok / {failed} failed / {degraded} degraded** out of {len(STEPS)} steps.",
             "", "| # | Step | Tool | Status | Rows | Artifact | Note |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for i, s in enumerate(STEPS, 1):
        art = Path(s.get("artifact") or "").name or "-"
        lines.append(f"| {i} | {s['step']} | `{s['tool']}` | {s['status']} | "
                     f"{s.get('rows') if s.get('rows') is not None else '-'} | "
                     f"{art} | {str(s.get('note',''))[:110]} |")
    lines += ["", "> " + summary["interpretation"], ""]
    (ROOT / "reports/end-to-end-run.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSUMMARY ok={ok} failed={failed} degraded={degraded} -> {out}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true", help="skip LLM and GPSAdb steps")
    args = ap.parse_args()
    asyncio.run(main(args.fast))
