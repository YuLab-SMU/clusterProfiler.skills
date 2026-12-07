"""Optional devel-runtime tools (clusterProfiler >= 4.21.x).

This module is mounted only when P2A_DEVEL_RUNTIME=1. It never affects the
18 tools delivered against the pinned 4.18.2 / Bioconductor 3.22 runtime.
All computation is performed by the upstream R function.
"""

from __future__ import annotations

from pathlib import Path

from fastmcp import FastMCP

from _runtime import ToolError, abs_path, read_csv, run_r

mcp = FastMCP("clusterprofiler-devel-mechanism")


@mcp.tool
def mechanism_preflight(
    pathways_path: str,
    ranked_path: str | None = None,
    min_up: int = 50,
    min_members: int = 5,
    min_cell_lines: int = 2,
    min_background: int = 10,
) -> dict:
    """Decide whether a dataset can support driver attribution at all.

    Upstream: clusterProfiler::mechanism_preflight (4.21.x). Takes a pathway
    table with a geneID column (e.g. an enrichGO result CSV) and, optionally, a
    two-column ranked gene file (identifier, log2FC). Returns a tier
    (attribution / description / none), the reasons, and the metrics behind it,
    plus a CSV artifact. It is a gate, not a verdict.

    Requires P2A_DEVEL_RUNTIME=1 and P2A_R_LIBRARY pointing at the devel
    library; on the stable 4.18.2 runtime the upstream function does not exist.
    """
    if not Path(pathways_path).expanduser().is_file():
        raise ToolError(f"pathways file not found: {pathways_path}")
    if ranked_path is not None and not Path(ranked_path).expanduser().is_file():
        raise ToolError(f"ranked file not found: {ranked_path}")
    for name, value in (("min_up", min_up), ("min_members", min_members),
                        ("min_cell_lines", min_cell_lines),
                        ("min_background", min_background)):
        if not isinstance(value, int) or value < 1:
            raise ToolError(f"{name} must be a positive integer")

    payload = run_r("devel_mechanism.R", "mechanism_preflight", {
        "pathways_path": abs_path(pathways_path),
        "ranked_path": abs_path(ranked_path) if ranked_path is not None else None,
        "min_up": min_up, "min_members": min_members,
        "min_cell_lines": min_cell_lines, "min_background": min_background,
    }, "preflight")

    table = Path(payload["_artifact_dir"]) / "preflight.csv"
    return {
        "tier": payload.get("tier"),
        "reasons": payload.get("reasons", []),
        "metrics": payload.get("metrics", {}),
        "rows": payload.get("rows", 0),
        "columns": payload.get("columns", []),
        "artifacts": [{"path": str(table), "kind": "csv",
                       "description": "Preflight tier, metrics and reasons"}],
        "preview": read_csv(table, 25) if table.exists() else [],
        "diagnostics": (payload.get("_stderr") or "")[-800:],
    }
