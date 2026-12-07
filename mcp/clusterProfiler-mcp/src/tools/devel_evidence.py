"""Optional devel-runtime evidence collection and adjudication tools.

Mounted only when P2A_DEVEL_RUNTIME=1. Both tools forward to the upstream
clusterProfiler functions; no evidence grading is reimplemented here.

`collect_evidence` writes an evidenceBundle RDS that `adjudicate_evidence`
consumes, so the two steps can be chained through artifact paths. The
perturbagen / biotrigger sources use the public GPSAdb MCP endpoint via the
`gpsadb` package (no API key; override with `GPSADB_MCP_URL`).
"""

from __future__ import annotations

from pathlib import Path

from fastmcp import FastMCP

from _runtime import ToolError, abs_path, read_csv, run_r

mcp = FastMCP("clusterprofiler-devel-evidence")

SOURCES = {"tf", "tfunion", "mirna", "cellstate", "tissue",
           "perturbagen", "biotrigger"}


@mcp.tool
def collect_evidence(
    genes: list[str],
    upstream: list[str] | None = None,
    min_gs_size: int = 5,
    max_gs_size: int | None = None,
    print_pvalue: float = 1.0,
    print_qvalue: float = 1.0,
    treatment: str | None = None,
) -> dict:
    """Collect and grade regulator evidence for a gene list (clusterProfiler::evidence).

    `upstream` selects annotation collections: tf, tfunion, mirna, cellstate,
    tissue (default tf), plus GPSAdb-backed `perturbagen` / `biotrigger` (A-level
    measured perturbation evidence from the public GPSAdb MCP endpoint).

    Returns a regulators CSV, a coverage counts CSV, and an evidenceBundle RDS
    whose absolute path can be passed to `adjudicate_evidence`. Each regulator
    is graded A/B/C by source type. This is evidence collection, not a verdict.
    """
    if not genes:
        raise ToolError("genes must contain at least one identifier")
    sources = list(upstream) if upstream else ["tf"]
    if not sources:
        raise ToolError("upstream must name at least one collection")
    unknown = set(sources) - SOURCES
    if unknown:
        raise ToolError(f"unknown upstream collection(s): {sorted(unknown)}")
    if min_gs_size < 1:
        raise ToolError("min_gs_size must be a positive integer")

    payload = run_r("devel_evidence.R", "evidence", {
        "genes": list(genes), "upstream": sources,
        "minGSSize": min_gs_size, "maxGSSize": max_gs_size,
        "print_pvalue": print_pvalue, "print_qvalue": print_qvalue,
        "treatment": treatment,
    }, "evidence")

    bundle = Path(payload["bundle"])
    return {
        "rows": payload.get("rows", 0),
        "columns": payload.get("columns", []),
        "sources": payload.get("sources", []),
        "evidence_bundle": str(bundle),
        "artifacts": [{"path": str(bundle), "kind": "rds",
                       "description": "evidenceBundle for adjudicate_evidence"}]
        + [{"path": p, "kind": "csv",
            "description": "Evidence table"} for p in payload.get("artifacts", [])
           if p != str(bundle)],
        "preview": read_csv(Path(payload["_artifact_dir"]) / "regulators.csv", 25),
        "diagnostics": (payload.get("_stderr") or "")[-800:],
    }


@mcp.tool
def adjudicate_evidence(
    evidence_bundle_path: str,
    min_independent: int = 2,
    coverage_floor: float | None = None,
) -> dict:
    """Decide which regulator claims the evidence supports (clusterProfiler::adjudicate).

    Takes the RDS written by `collect_evidence`. Returns one of four verdicts
    per regulator: supported, single_source, absent, untested. `absent` means
    the source looked and found nothing; `untested` means it never looked —
    the two are never merged.

    A/B/C levels come from the source type, not from p-values. The response
    includes verdict counts and the provenance evidence hash.
    """
    if not Path(evidence_bundle_path).expanduser().is_file():
        raise ToolError(f"evidence bundle not found: {evidence_bundle_path}")
    if not isinstance(min_independent, int) or min_independent < 1:
        raise ToolError("min_independent must be a positive integer")

    payload = run_r("devel_evidence.R", "adjudicate", {
        "bundlePath": abs_path(evidence_bundle_path),
        "minIndependent": min_independent,
        "coverageFloor": coverage_floor,
    }, "adjudicate")

    table = Path(payload["_artifact_dir"]) / "verdicts.csv"
    return {
        "rows": payload.get("rows", 0),
        "columns": payload.get("columns", []),
        "verdict_counts": payload.get("verdict_counts", {}),
        "provenance_sha": payload.get("provenance_sha", ""),
        "artifacts": [
            {"path": str(table), "kind": "csv",
             "description": "Per-regulator verdicts with writable statements"},
            {"path": str(Path(payload["json_artifact"])), "kind": "json",
             "description": "Full adjudication object (verdicts, diagnostics, provenance)"},
        ],
        "preview": read_csv(table, 25) if table.exists() else [],
        "diagnostics": (payload.get("_stderr") or "")[-800:],
    }


@mcp.tool
def pathway_evidence(
    pathways_path: str,
    drivers: list[str] | None = None,
    signed_path: str | None = None,
    alpha: float = 0.05,
    min_support: float = 0.5,
    max_pathways: int = 20,
    max_datasets_per_driver: int = 6,
) -> dict:
    """Verify pathway-level driver claims against measured perturbations.

    Upstream: clusterProfiler::pathway_evidence (the verification gate). Takes
    an enrichment table CSV (needs a `geneID` column), optional candidate
    drivers and an optional two-column ranked gene file. Each pathway gets an
    evidence level, a `reason` when level A is unreachable, and a `statement`
    that a knockdown experiment could refute. Level A means consistency worth
    following up, not identification of the driver.

    Uses GPSAdb through the public MCP endpoint (no API key). Calls are slower
    than local evidence sources; keep `max_pathways` and
    `max_datasets_per_driver` small for exploratory runs.
    """
    if not Path(pathways_path).expanduser().is_file():
        raise ToolError(f"pathways file not found: {pathways_path}")
    if signed_path is not None and not Path(signed_path).expanduser().is_file():
        raise ToolError(f"ranked file not found: {signed_path}")
    if not 0.0 < alpha <= 1.0:
        raise ToolError("alpha must be in (0, 1]")
    if not 0.0 <= min_support <= 1.0:
        raise ToolError("min_support must be between 0 and 1")
    if max_pathways < 1 or max_datasets_per_driver < 1:
        raise ToolError("max_pathways and max_datasets_per_driver must be positive")

    payload = run_r("devel_evidence.R", "pathwayEvidence", {
        "pathwaysPath": abs_path(pathways_path),
        "drivers": list(drivers) if drivers else None,
        "signedPath": abs_path(signed_path) if signed_path else None,
        "alpha": alpha, "minSupport": min_support,
        "maxPathways": max_pathways,
        "maxDatasetsPerDriver": max_datasets_per_driver,
    }, "pathwayEvidence")

    table = Path(payload["_artifact_dir"]) / "pathway_evidence.csv"
    return {
        "rows": payload.get("rows", 0),
        "columns": payload.get("columns", []),
        "level_counts": payload.get("level_counts", {}),
        "statements": payload.get("statements", 0),
        "artifacts": [{"path": str(table), "kind": "csv",
                       "description": "Pathway evidence levels, reasons and falsifiable statements"}],
        "preview": read_csv(table, 25) if table.exists() else [],
        "diagnostics": (payload.get("_stderr") or "")[-800:],
    }
