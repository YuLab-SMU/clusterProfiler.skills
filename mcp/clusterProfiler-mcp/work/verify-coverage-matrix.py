#!/usr/bin/env python3
"""Verify the PPT coverage matrix is internally consistent and truthful.

Checks:
  1. every MCP tool named in the matrix really exists in the live devel+plots server
  2. status/scope/block references are valid, ids unique
  3. every headline percentage is reproducible from the item table
  4. JSON / Markdown / HTML were generated from the same item set
  5. every referenced repository evidence file exists

Run:  clusterProfiler-env/bin/python work/verify-coverage-matrix.py
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

FAILURES: list[str] = []


def check(ok: bool, label: str, detail: str = ""):
    print(("  PASS  " if ok else "  FAIL  ") + label + (f"  {detail}" if detail else ""))
    if not ok:
        FAILURES.append(label)


def live_tool_names() -> list[str]:
    from fastmcp import Client
    from fastmcp.client.transports import StdioTransport

    cfg_path = Path.home() / ".workbuddy/mcp.json"
    if cfg_path.exists():
        cfg = json.loads(cfg_path.read_text())["mcpServers"]["clusterProfiler"]
        cmd = cfg["command"]
        args = cfg["args"]
        cfg_env = cfg.get("env", {})
    else:
        cmd = str(ROOT / "clusterProfiler-env/bin/python")
        args = [str(ROOT / "src/project_mcp.py")]
        cfg_env = {}
    devel = ROOT / "r-runtime-devel/library"
    extras = ROOT / "r-extras/library"
    stable = ROOT / "r-runtime/renv/library/macos/R-4.5/aarch64-apple-darwin20"
    env = dict(os.environ)
    env.update(cfg_env)
    env.update({
        "P2A_DEVEL_RUNTIME": "1",
        "P2A_R_LIBRARY": str(devel),
        "R_LIBS": ":".join(map(str, [devel, extras, stable])),
        "P2A_EXTRA_PLOTS": "1",
        "P2A_KNOWLEDGE_SOURCES": "1",
        "P2A_V4": "1",
        "P2A_SPATIAL": "1",
    })

    async def run():
        transport = StdioTransport(command=cmd, args=args, env=env)
        async with Client(transport, timeout=180) as client:
            return sorted(t.name for t in await client.list_tools())

    return asyncio.run(run())


def main():
    data = json.loads((ROOT / "reports/ppt-coverage-matrix.json").read_text(encoding="utf-8"))
    md = (ROOT / "reports/ppt-coverage-matrix.md").read_text(encoding="utf-8")
    html = (ROOT / "reports/ppt-coverage-matrix.html").read_text(encoding="utf-8")
    items = data["items"]
    legend = data["status_legend"]
    cov = data["coverage"]

    print("== structure ==")
    check(len(items) == cov["total_items"] == 49, "49 capability items (v3 baseline)",
          f"items={len(items)} json={cov['total_items']}")
    check(len({i["id"] for i in items}) == len(items), "item ids unique")
    blocks = {b["id"] for b in data["blocks"]}
    check(all(i["block"] in blocks for i in items), "all block references valid")
    check(all(i["status"] in legend for i in items), "all status values valid")
    check(all(i["scope"] in data["scope_legend"] for i in items), "all scope values valid")
    check(all(i["capability"] and i["evidence"] and i["gap"] and i["action"] for i in items),
          "every item has capability / evidence / gap / action")

    print("== reproducibility of the headline numbers ==")
    score = {k: v["score"] for k, v in legend.items()}
    total = sum(score[i["status"]] for i in items)
    core = [i for i in items if i["scope"] == "core"]
    core_score = sum(score[i["status"]] for i in core)
    addr = [i for i in items if i["status"] not in ("UPSTREAM_UNAVAILABLE", "OUT_OF_SCOPE")]
    addr_score = sum(score[i["status"]] for i in addr)
    check(cov["full_pct"] == round(100 * total / len(items), 1), "full_pct recomputes",
          f"{cov['full_pct']}%")
    check(cov["core_pct"] == round(100 * core_score / len(core), 1), "core_pct recomputes",
          f"{cov['core_pct']}%")
    check(cov["addressable_pct"] == round(100 * addr_score / len(addr), 1),
          "addressable_pct recomputes", f"{cov['addressable_pct']}%")
    from collections import Counter
    check(cov["status_counts"] == dict(Counter(i["status"] for i in items)),
          "status_counts match", str(cov["status_counts"]))
    check(cov["scope_counts"] == dict(Counter(i["scope"] for i in items)),
          "scope_counts match", str(cov["scope_counts"]))
    by_block_ok = all(
        b["pct"] == round(100 * sum(score[i["status"]] for i in items
                                    if i["block"] == b["id"]) / b["items"], 1)
        for b in cov["by_block"])
    check(by_block_ok, "per-block percentages recompute")

    print("== tools exist in the live server ==")
    try:
        live = live_tool_names()
        expected = data["tool_inventory"]["all_with_spatial"]
        check(len(live) == expected == 62,
              f"fully-enabled server (incl. P2A_SPATIAL) exposes {expected} tools",
              f"live={len(live)}")
        named = sorted({t for i in items for t in i["tools"]})
        unknown = sorted(set(named) - set(live))
        check(not unknown, "every named tool exists in the live server",
              f"named={len(named)} unknown={unknown}")
        unused = sorted(set(live) - set(named))
        check(not unused, "every live tool is cited by at least one capability",
              f"unused={len(unused)}: {', '.join(unused)}")
        new_tools = (data["tool_inventory"]["new_tools_2026_11_14"] +
                     data["tool_inventory"]["new_tools_2026_11_16"] +
                     data["tool_inventory"]["new_tools_2026_11_16_spatial"])
        check(all(t in live for t in new_tools),
              "all 19 round-4/5/7/8 tools are live", f"n={len(new_tools)}")
    except Exception as exc:  # pragma: no cover - environment-dependent
        check(False, "live MCP server reachable", f"{type(exc).__name__}: {exc}")

    print("== artifacts agree with each other ==")
    check("__DATA__" not in html and "const DATA = {" in html, "HTML data injected")
    check(html.count("<script>") == 1 and "</html>" in html, "HTML structure intact")
    check(all(i["id"] in md for i in items), "Markdown lists every item id")
    check(all(b["name"] in md for b in data["blocks"]), "Markdown lists every block")
    check(all(f"{b['pct']}%" in md for b in cov["by_block"]), "Markdown block percentages match")
    check(f"{cov['full_pct']}%" in md and f"{cov['core_pct']}%" in md,
          "Markdown headline percentages match")
    check(len(data["remaining_actions"]) == sum(
        1 for i in items if i["scope"] == "core"
        and i["status"] in ("GAP", "PARTIAL", "UPSTREAM_UNAVAILABLE")),
        "remaining action list is complete")

    print("== evidence files ==")
    refs = set()
    for i in items:
        refs.update(re.findall(r"(?:reports|tmp|src|work|tests)/[A-Za-z0-9_./-]+", i["evidence"]))
    missing = sorted(r for r in refs if not (ROOT / r.rstrip(".,")).exists())
    check(not missing, "all referenced repository files exist",
          f"checked={len(refs)} missing={missing[:5]}")
    source = data["source"]
    check((ROOT / source["pptx"]).exists(), "v3 PPTX working copy present")
    check((ROOT / source["slide_digest"]).exists(), "v3 slide digest present")
    check(source["slides"] == 33, "v3 has 33 slides", f"slides={source['slides']}")
    check((ROOT / source["previous_version"]["diff_report"]).exists(),
          "v2->v3 diff report present")
    check((ROOT / source["previous_version"]["pptx"]).exists(),
          "v2 PPTX retained for comparison")
    check((ROOT / "tmp/ppt_pages_digest.txt").exists(), "v2 slide digest retained")
    print("== round-4 strengthening ==")
    check((ROOT / "reports/v4-tools-verification.json").exists(),
          "v4 verification report present")
    check((ROOT / "reports/v4-tools-verification.log").exists(),
          "v4 verification log present")
    check((ROOT / "src/r_scripts/v4_capabilities.R").exists() and
          (ROOT / "src/tools/v4_capabilities.py").exists() and
          (ROOT / "work/install-v4-sources.R").exists(),
          "v4 dispatcher / Python module / installer present")
    check((ROOT / "r-extra3/library/MicrobiomeProfiler").exists() and
          (ROOT / "r-extra3/library/aisdk.acp").exists(),
          "r-extra3 isolated packages installed")
    check(cov["revision_round4_note"] and "第五轮强化" in md and
          "第五轮强化" in html, "round-4 note rendered in MD and HTML")
    check(str(data["tool_inventory"]["all_with_spatial"]) in html,
          "HTML subtitle shows the 62-tool full inventory")
    v4 = json.loads((ROOT / "reports/v4-tools-verification.json").read_text(encoding="utf-8"))
    check(v4.get("failed") == 0 and v4.get("ok") == 17,
          "v4 tool verification 17/17 passed",
          f"ok={v4.get('ok')} failed={v4.get('failed')}")
    print("== round-5 finishing ==")
    check((ROOT / "reports/v5-tools-verification.json").exists() and
          (ROOT / "reports/v5-tools-verification.log").exists(),
          "v5 verification report and log present")
    check((ROOT / "reports/aisdk-extensions-install.json").exists() and
          (ROOT / "work/install-aisdk-extensions.R").exists() and
          (ROOT / "tmp/verify_v5_tools.py").exists(),
          "aisdk installer / install manifest / v5 verification script present")
    check((ROOT / "tmp/inputs/go_bp_term2gene.tsv").exists(),
          "GO BP benchmark gene-set library present")
    check(cov.get("revision_round5_note") and "第六轮" in md and
          "第六轮" in html, "round-5 note rendered in MD and HTML")
    v5 = json.loads((ROOT / "reports/v5-tools-verification.json").read_text(encoding="utf-8"))
    check(v5.get("failed") == 0 and v5.get("ok") == 2,
          "v5 tool verification 2/2 passed",
          f"ok={v5.get('ok')} failed={v5.get('failed')}")
    check(v5.get("mesh_blocker", {}).get("status") == "documented_blocker" and
          len(v5.get("mesh_blocker", {}).get("paths_tried", [])) >= 4,
          "MeSH blocker documented with >=4 tried paths")
    print("== round-6 MeSH resolution ==")
    check((ROOT / "reports/v6-mesh-verification.json").exists() and
          (ROOT / "reports/v6-mesh-verification.log").exists() and
          (ROOT / "reports/meshdb-install.log").exists(),
          "v6 MeSH verification report / log / install log present")
    check((ROOT / "work/install-meshdb.R").exists() and
          (ROOT / "tmp/verify_v6_mesh.py").exists() and
          (ROOT / "r-extra2/library/MeSH.Hsa.eg.db/inst/extdata/MeSH.Hsa.eg.db.sqlite").exists(),
          "MeSH installer / verifier / complete sqlite present")
    check(cov.get("revision_round6_note") and "第七轮" in md and
          "第七轮" in html, "round-6 note rendered in MD and HTML")
    v6 = json.loads((ROOT / "reports/v6-mesh-verification.json").read_text(encoding="utf-8"))
    check(v6.get("failed") == 0 and v6.get("ok") == 2 and v6.get("sqlite_complete"),
          "v6 MeSH verification 2/2 with a complete sqlite",
          f"ok={v6.get('ok')} complete={v6.get('sqlite_complete')}")
    check(v6.get("mesh_source", {}).get("status") == "resolved" and
          len(v6.get("mesh_source", {}).get("rejected_sources", [])) >= 5,
          "MeSH source resolution documents >=5 rejected paths")
    gaps = [i["id"] for i in items if i["status"] == "GAP"]
    partials = [i["id"] for i in items if i["status"] == "PARTIAL"]
    check(not gaps, "zero GAP remains", f"gaps={gaps}")
    check(not partials, "zero PARTIAL remains", f"partials={partials}")
    check(cov["core_pct"] == 100.0, "core toolifiable chain is 100%",
          f"{cov['core_pct']}%")
    print("== round-7 disclosed scope extension ==")
    base = cov.get("baseline_strict", {})
    ext = cov.get("scope_extension", {})
    check(base.get("full_pct") == 81.6 and base.get("core_pct") == 100.0 and
          base.get("addressable_pct") == 100.0,
          "strict baseline snapshot preserved", f"{base.get('full_pct')}%")
    check(ext.get("active") is True and
          sorted(ext.get("reclassified", [])) == ["C19", "C20", "C33", "C47"] and
          len(ext.get("still_out_of_scope", [])) == 5,
          "scope extension explicitly discloses reclassified and retained items")
    check("第八轮" in md and "第八轮" in html and "口径披露" in md,
          "round-7 note and disclosure rendered in MD and HTML")
    check((ROOT / "reports/v7-spatial-verification.json").exists() and
          (ROOT / "reports/v7-spatial-verification.log").exists() and
          (ROOT / "src/r_scripts/spatial_capabilities.R").exists() and
          (ROOT / "src/tools/spatial_capabilities.py").exists() and
          (ROOT / "tmp/verify_v7_spatial.py").exists(),
          "spatial dispatcher / module / verification artifacts present")
    v7 = json.loads((ROOT / "reports/v7-spatial-verification.json").read_text(encoding="utf-8"))
    check(v7.get("failed") == 0 and v7.get("ok") == 5 and
          v7.get("blocked_external") == 1,
          "v7 verification: 5 ok / 0 failed / 1 external blocker",
          f"ok={v7.get('ok')} blocked={v7.get('blocked_external')}")
    reclassified = {i["id"]: i for i in items}
    check(all(reclassified[x]["status"] == "COVERED"
              for x in ("C19", "C20", "C33", "C47")),
          "all four reclassified items are COVERED")
    check("svp_spatial_pipeline" in reclassified["C19"]["tools"],
          "C19 cites the direct SVP upstream tool")
    check(cov.get("revision_round8_note") and "第九轮" in md and "第九轮" in html,
          "round-8 note rendered in MD and HTML")
    check((ROOT / "src/r_scripts/spatial_capabilities.R").exists() and
          (ROOT / "src/tools/spatial_capabilities.py").exists(),
          "spatial dispatcher/module still present")
    check(all(reclassified[x]["status"] == "OUT_OF_SCOPE"
              for x in ("C17", "C39", "C40", "C41", "C42")),
          "five items deliberately remain out of scope")

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} check(s): {FAILURES}")
        sys.exit(1)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
