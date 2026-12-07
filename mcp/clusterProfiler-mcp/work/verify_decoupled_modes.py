#!/usr/bin/env python3
"""Verify compute-decoupled and stateless MCP server modes end-to-end:
  1. Default renv + stdio backwards compatibility (18 tools)
  2. P2A_EXECUTOR=user + P2A_AUTO_DISCOVER=1 (Bring-Your-Own-R)
  3. P2A_EXECUTOR=plan + P2A_ALL_TOOLS=1 (zero-compute, 62 tools, validation + remote path pass-through)
  4. Stateless Streamable HTTP + P2A_STATELESS_ARTIFACTS=1 (real HTTP call, inline base64 PNG + CSV, zero temp dir leaks)
  5. Stateless Streamable HTTP + P2A_EXECUTOR=plan (zero-R remote control plane)
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StdioTransport, StreamableHttpTransport

ROOT = Path(__file__).resolve().parents[1]
PY = str(ROOT / "clusterProfiler-env/bin/python")
SERVER = str(ROOT / "src/project_mcp.py")
OUT_JSON = ROOT / "reports/decoupled-modes-verification.json"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def parse_res(res) -> dict:
    if hasattr(res, "structured_content") and isinstance(res.structured_content, dict):
        return res.structured_content
    if hasattr(res, "data") and isinstance(res.data, dict):
        return res.data
    return json.loads(res.content[0].text)


def clean_env(overrides: dict[str, str]) -> dict[str, str]:
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("P2A_") or k == "R_LIBS":
            env.pop(k, None)
    env.update(overrides)
    return env


async def wait_http_ready(url: str, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    last_err = None
    while time.time() < deadline:
        try:
            async with Client(StreamableHttpTransport(url=url), timeout=15) as c:
                await c.list_tools()
                return
        except Exception as exc:
            last_err = exc
            await asyncio.sleep(0.4)
    raise RuntimeError(f"HTTP MCP server not ready at {url}: {last_err}")


async def main() -> dict:
    checks: list[dict] = []

    # 1. Default renv + stdio (18 tools)
    try:
        async with Client(StdioTransport(PY, [SERVER], env=clean_env({})), timeout=60) as c:
            tools = await c.list_tools()
            r = parse_res(await c.call_tool("list_key_types", {"orgdb": "org.Hs.eg.db"}))
            ok = len(tools) == 18 and "SYMBOL" in r.get("key_types", [])
            checks.append({"name": "default:renv_stdio", "ok": ok, "tools": len(tools)})
    except Exception as exc:
        checks.append({"name": "default:renv_stdio", "ok": False, "error": str(exc)})

    # 2. BYOR (P2A_EXECUTOR=user) + P2A_AUTO_DISCOVER=1 (simulating a user's own R library without renv)
    try:
        env = clean_env({
            "P2A_EXECUTOR": "user",
            "P2A_AUTO_DISCOVER": "1",
            "P2A_R_LIBRARY": str(ROOT / "r-runtime-devel/library"),
        })
        async with Client(StdioTransport(PY, [SERVER], env=env), timeout=90) as c:
            tools = sorted(t.name for t in await c.list_tools())
            kt = parse_res(await c.call_tool("list_key_types", {"orgdb": "org.Mm.eg.db"}))
            ok = (
                len(tools) > 18
                and "mechanism_preflight" in tools
                and "svp_spatial_pipeline" in tools
                and "SYMBOL" in kt.get("key_types", [])
            )
            checks.append({
                "name": "byor:user_auto_discover",
                "ok": ok,
                "discovered_tool_count": len(tools),
                "has_mechanism_preflight": "mechanism_preflight" in tools,
                "has_plot_gsea_view": "plot_gsea_view" in tools,
                "has_svp_spatial_pipeline": "svp_spatial_pipeline" in tools,
                "mouse_key_types": len(kt.get("key_types", [])),
            })
    except Exception as exc:
        checks.append({"name": "byor:user_auto_discover", "ok": False, "error": str(exc)})

    # 3. Zero-compute plan mode (stdio, 62 tools)
    try:
        env = clean_env({"P2A_EXECUTOR": "plan", "P2A_ALL_TOOLS": "1"})
        async with Client(StdioTransport(PY, [SERVER], env=env), timeout=60) as c:
            tools = await c.list_tools()
            p1 = parse_res(await c.call_tool("enrich_go", {"gene": ["4312", "8318", "10874"]}))
            p2 = parse_res(await c.call_tool("gsea_go", {"gene_list_path": "/remote/hpc/ranked.csv", "seed": 7}))
            # Invalid parameter must STILL be rejected in plan mode
            rejected = False
            try:
                await c.call_tool("enrich_go", {"gene": ["4312"], "pvalue_cutoff": 2.5})
            except Exception:
                rejected = True
            ok = (
                len(tools) == 62
                and p1.get("mode") == "plan" and p1.get("executed") is False
                and p2.get("mode") == "plan" and p2.get("spec", {}).get("geneListFile") == "/remote/hpc/ranked.csv"
                and rejected
            )
            checks.append({
                "name": "plan:zero_compute_62_tools",
                "ok": ok,
                "tools": len(tools),
                "enrich_go_cmd": p1.get("shell_command"),
                "remote_path_preserved": p2.get("spec", {}).get("geneListFile"),
                "invalid_cutoff_rejected": rejected,
            })
    except Exception as exc:
        checks.append({"name": "plan:zero_compute_62_tools", "ok": False, "error": str(exc)})

    # 4. Stateless Streamable HTTP + P2A_STATELESS_ARTIFACTS=1 (live execution + inline PNG/CSV + zero temp leak)
    tmp_out = Path(tempfile.mkdtemp(prefix="p2a-stateless-test-"))
    port = free_port()
    url = f"http://127.0.0.1:{port}/mcp"
    proc = subprocess.Popen(
        [PY, SERVER],
        env=clean_env({
            "P2A_TRANSPORT": "streamable-http",
            "P2A_HOST": "127.0.0.1",
            "P2A_PORT": str(port),
            "P2A_STATELESS_HTTP": "1",
            "P2A_STATELESS_ARTIFACTS": "1",
            "P2A_EXECUTOR": "renv",
            "P2A_OUTPUT_ROOT": str(tmp_out),
        }),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        await wait_http_ready(url)
        de_genes = (ROOT / "tmp/inputs/de_entrez.txt").read_text().split()
        async with Client(StreamableHttpTransport(url=url), timeout=120) as c:
            res = parse_res(await c.call_tool("plot_ora", {
                "gene": de_genes,
                "kind": "dotplot",
                "ont": "BP",
                "show_n": 5,
            }))
        inlines = res.get("inline_artifacts", [])
        png_entries = [a for a in inlines if a.get("encoding") == "base64"]
        csv_entries = [a for a in inlines if a.get("encoding") == "utf-8"]
        png_bytes = base64.b64decode(png_entries[0]["data_base64"]) if png_entries else b""
        leftovers = list(tmp_out.iterdir())
        ok = (
            res.get("stateless_artifacts") is True
            and png_bytes.startswith(b"\x89PNG")
            and len(csv_entries) >= 1 and len(csv_entries[0].get("text", "")) > 100
            and len(leftovers) == 0
        )
        checks.append({
            "name": "http:stateless_live_inline_and_cleanup",
            "ok": ok,
            "png_bytes": len(png_bytes),
            "png_magic_ok": png_bytes.startswith(b"\x89PNG"),
            "csv_chars": len(csv_entries[0].get("text", "")) if csv_entries else 0,
            "temp_leftovers": len(leftovers),
        })
    except Exception as exc:
        checks.append({"name": "http:stateless_live_inline_and_cleanup", "ok": False, "error": str(exc)})
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(tmp_out, ignore_errors=True)

    # 5. Stateless Streamable HTTP + zero-compute Plan mode (62 tools)
    port2 = free_port()
    url2 = f"http://127.0.0.1:{port2}/mcp"
    proc2 = subprocess.Popen(
        [PY, SERVER],
        env=clean_env({
            "P2A_TRANSPORT": "streamable-http",
            "P2A_HOST": "127.0.0.1",
            "P2A_PORT": str(port2),
            "P2A_STATELESS_HTTP": "1",
            "P2A_EXECUTOR": "plan",
            "P2A_ALL_TOOLS": "1",
        }),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        await wait_http_ready(url2)
        async with Client(StreamableHttpTransport(url=url2), timeout=60) as c:
            tools = await c.list_tools()
            plan = parse_res(await c.call_tool("pathway_evidence", {
                "pathways_path": "/user/work/enrichGO_symbol.csv",
                "signed_path": "/user/work/geneList_SYMBOL.csv",
            }))
        ok = (
            len(tools) == 62
            and plan.get("mode") == "plan"
            and plan.get("executed") is False
            and plan.get("dispatcher") == "src/r_scripts/devel_evidence.R"
        )
        checks.append({
            "name": "http:stateless_plan_control_plane",
            "ok": ok,
            "tools": len(tools),
            "dispatcher": plan.get("dispatcher"),
            "action": plan.get("action"),
        })
    except Exception as exc:
        checks.append({"name": "http:stateless_plan_control_plane", "ok": False, "error": str(exc)})
    finally:
        proc2.terminate()
        try:
            proc2.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc2.kill()

    ok_n = sum(1 for x in checks if x["ok"])
    summary = {"ok": ok_n, "failed": len(checks) - ok_n, "total": len(checks), "checks": checks}
    OUT_JSON.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


if __name__ == "__main__":
    summary = asyncio.run(main())
    for c in summary["checks"]:
        print(f"  {'PASS' if c['ok'] else 'FAIL'}  {c['name']}  { {k: v for k, v in c.items() if k not in ('name', 'ok')} }")
    print(f"\nSUMMARY: {summary['ok']}/{summary['total']} passed, {summary['failed']} failed")
    sys.exit(0 if summary["failed"] == 0 else 1)
