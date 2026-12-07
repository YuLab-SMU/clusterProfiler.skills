#!/usr/bin/env python3
"""clusterProfiler MCP server.

Mounts the tool modules generated from the YuLab-SMU/clusterProfiler ecosystem.
All scientific computation runs in R (never reimplemented in Python); the server
can run against:
  - the pinned renv library (default, P2A_EXECUTOR=renv)
  - the user's own R environment (P2A_EXECUTOR=user, conda, docker, ssh)
  - a zero-compute stateless execution-plan mode (P2A_EXECUTOR=plan)

Transports:
  - stdio (default, P2A_TRANSPORT=stdio)
  - stateless Streamable HTTP (P2A_TRANSPORT=streamable-http, stateless_http=True)
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from fastmcp import FastMCP
from fastmcp.server.middleware import Middleware
from fastmcp.tools.base import ToolResult
from mcp import types as mt

SRC = Path(__file__).resolve().parent
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

TOOLS = SRC / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from _runtime import (PENDING_PLAN_BOX, executor_mode,  # noqa: E402
                      probe_r_capabilities)
from tools import (compare_clusters, enrichment_ora, extra_backends,  # noqa: E402
                   gene_sets, gsea, id_mapping, postprocess)

INLINE_TEXT_MAX_BYTES = int(os.environ.get("P2A_INLINE_MAX_BYTES", str(512 * 1024)))


def _inline_and_cleanup(data: dict[str, Any]) -> dict[str, Any]:
    """Inline generated artifacts and immediately delete per-call temp dirs."""
    artifacts = data.get("artifacts")
    if not isinstance(artifacts, list):
        return data

    out = dict(data)
    inline_list: list[dict[str, Any]] = []
    temp_dirs: set[Path] = set()

    for item in artifacts:
        if not isinstance(item, dict) or not item.get("path"):
            continue
        p = Path(item["path"])
        if p.parent.name.startswith("clusterprofiler-"):
            temp_dirs.add(p.parent)
        entry: dict[str, Any] = {
            "filename": p.name,
            "kind": item.get("kind", "file"),
            "description": item.get("description", ""),
        }
        if not p.is_file():
            entry["missing"] = True
            inline_list.append(entry)
            continue
        size = p.stat().st_size
        entry["bytes"] = size
        if item.get("kind") == "image" or p.suffix.lower() in {".png", ".jpg", ".jpeg"}:
            entry["mime_type"] = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
            entry["encoding"] = "base64"
            entry["data_base64"] = base64.b64encode(p.read_bytes()).decode("ascii")
        elif size <= INLINE_TEXT_MAX_BYTES and p.suffix.lower() in {".csv", ".tsv", ".json", ".txt", ".html", ".gson", ".jsonl"}:
            entry["encoding"] = "utf-8"
            entry["text"] = p.read_text(encoding="utf-8", errors="replace")
        else:
            entry["truncated"] = True
            entry["note"] = f"Artifact exceeds P2A_INLINE_MAX_BYTES ({INLINE_TEXT_MAX_BYTES}) or is binary"
        inline_list.append(entry)

    out["inline_artifacts"] = inline_list
    out["stateless_artifacts"] = True
    out["artifacts"] = [
        {k: v for k, v in a.items() if k != "path"} | {"cleaned_up": True}
        for a in artifacts if isinstance(a, dict)
    ]

    for d in temp_dirs:
        shutil.rmtree(d, ignore_errors=True)
    return out


class DecoupledExecutionMiddleware(Middleware):
    """Handles P2A_EXECUTOR=plan interception and P2A_STATELESS_ARTIFACTS=1 cleanup."""

    async def on_call_tool(self, context, call_next):
        box: list[dict[str, Any]] = []
        token = PENDING_PLAN_BOX.set(box)
        try:
            try:
                result = await call_next(context)
            except Exception:
                if box:
                    plan = box[-1]
                    text = json.dumps(plan, indent=2, ensure_ascii=False)
                    return ToolResult(
                        content=[mt.TextContent(type="text", text=text)],
                        structured_content=plan,
                    )
                raise

            if box:
                plan = box[-1]
                text = json.dumps(plan, indent=2, ensure_ascii=False)
                return ToolResult(
                    content=[mt.TextContent(type="text", text=text)],
                    structured_content=plan,
                )

            if os.environ.get("P2A_STATELESS_ARTIFACTS") == "1":
                sc = getattr(result, "structured_content", None)
                if isinstance(sc, dict) and "artifacts" in sc:
                    cleaned = _inline_and_cleanup(sc)
                    return ToolResult(
                        content=[mt.TextContent(type="text", text=json.dumps(cleaned, ensure_ascii=False))],
                        structured_content=cleaned,
                        meta=getattr(result, "meta", None),
                    )
            return result
        finally:
            PENDING_PLAN_BOX.reset(token)


def _tier_enabled(env_key: str, auto_key: str, discovered: dict[str, bool]) -> bool:
    explicit = os.environ.get(env_key)
    if explicit is not None:
        return explicit == "1"
    if os.environ.get("P2A_ALL_TOOLS") == "1":
        return True
    if os.environ.get("P2A_AUTO_DISCOVER") == "1":
        return bool(discovered.get(auto_key, False))
    return False


_DISCOVERED: dict[str, bool] = {}
if os.environ.get("P2A_AUTO_DISCOVER") == "1" and executor_mode() != "plan":
    _probe = probe_r_capabilities()
    _DISCOVERED = dict(_probe.get("tiers") or {})

mcp = FastMCP("clusterProfiler", middleware=[DecoupledExecutionMiddleware()])

mcp.mount(enrichment_ora.mcp)
mcp.mount(gsea.mcp)
mcp.mount(compare_clusters.mcp)
mcp.mount(id_mapping.mcp)
mcp.mount(extra_backends.mcp)
mcp.mount(postprocess.mcp)
mcp.mount(gene_sets.mcp)

## Optional devel-runtime capabilities (clusterProfiler >= 4.21.x). Guarded by
## an explicit flag (or P2A_AUTO_DISCOVER=1) so a missing/partial devel runtime
## can never break the 18 tools delivered against the pinned 4.18.2 library.
if _tier_enabled("P2A_DEVEL_RUNTIME", "devel_runtime", _DISCOVERED):
    from tools import (devel_evidence, devel_extra,  # noqa: E402
                       devel_interpret, devel_mechanism, devel_network)
    mcp.mount(devel_mechanism.mcp)
    mcp.mount(devel_network.mcp)
    mcp.mount(devel_interpret.mcp)
    mcp.mount(devel_evidence.mcp)
    mcp.mount(devel_extra.mcp)

## Alternative knowledge sources (DOSE 4.7.4 / meshes / reactome.db). In renv
## mode these run in an isolated r-extra2 subprocess; in P2A_EXECUTOR=user mode
## they use the user's own R library directly.
if _tier_enabled("P2A_KNOWLEDGE_SOURCES", "knowledge_sources", _DISCOVERED):
    from tools import devel_knowledge  # noqa: E402
    mcp.mount(devel_knowledge.mcp)

## Round-4/5 v3-deck capabilities (design-aware ranking, GSON objects,
## microbiome/metabolome sets, mechgraph, multi-agent interpretation, ACP
## external agents, orchestration and session provenance).
if _tier_enabled("P2A_V4", "v4", _DISCOVERED):
    from tools import v4_capabilities  # noqa: E402
    mcp.mount(v4_capabilities.mcp)

## Round-7/8 SCOPE EXTENSION: spatial / single-cell and evaluation capabilities.
if _tier_enabled("P2A_SPATIAL", "spatial", _DISCOVERED):
    from tools import spatial_capabilities  # noqa: E402
    mcp.mount(spatial_capabilities.mcp)

## Optional extra enrichplot views (ORA + GSEA).
if _tier_enabled("P2A_EXTRA_PLOTS", "extra_plots", _DISCOVERED):
    from tools import extra_plots  # noqa: E402
    mcp.mount(extra_plots.mcp)


def create_http_app():
    """ASGI app factory for uvicorn/gunicorn stateless Streamable HTTP hosting."""
    stateless = os.environ.get("P2A_STATELESS_HTTP", "1") != "0"
    path = os.environ.get("P2A_HTTP_PATH", "/mcp")
    return mcp.http_app(
        path=path,
        transport="streamable-http",
        stateless_http=stateless,
        json_response=True,
    )


def main() -> None:
    transport = os.environ.get("P2A_TRANSPORT", "stdio").strip().lower() or "stdio"
    if transport in {"http", "streamable-http"}:
        host = os.environ.get("P2A_HOST", "127.0.0.1")
        port = int(os.environ.get("P2A_PORT", "8000"))
        path = os.environ.get("P2A_HTTP_PATH", "/mcp")
        stateless = os.environ.get("P2A_STATELESS_HTTP", "1") != "0"
        mcp.run(
            transport="streamable-http",
            host=host,
            port=port,
            path=path,
            stateless_http=stateless,
            json_response=True,
        )
    else:
        mcp.run()


if __name__ == "__main__":
    main()
