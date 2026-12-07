"""Round-7 SCOPE EXTENSION: spatial / single-cell and evaluation tools.

Mounted only with ``P2A_SPATIAL=1``. The v3 deck marks SVP as an independent
project and the evaluation protocol as research; these tools provide real,
verifiable capabilities behind that boundary. Coverage numbers produced from
them are reported as a SEPARATE, disclosed scope extension in the matrix.
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from fastmcp import FastMCP

from _runtime import ToolError, abs_path, read_csv, run_r

mcp = FastMCP("clusterprofiler-spatial")

METHODS = {"gsva", "ssgsea", "zscore", "plage"}


def _kind(path: str) -> str:
    return {"csv": "csv", "json": "json", "tsv": "tsv"}.get(
        Path(path).suffix.lower().lstrip("."), "file")


def _arts(payload: dict) -> list[dict]:
    raw = payload.get("artifacts", [])
    if isinstance(raw, str):
        raw = [raw]
    return [{"path": p, "kind": _kind(p)} for p in raw if p]


def _result(payload: dict) -> dict:
    table = payload.get("table")
    out = {
        "rows": payload.get("rows", 0),
        "columns": payload.get("columns", []),
        "artifacts": _arts(payload),
        "preview": read_csv(table, 25) if table and Path(table).exists()
        and Path(table).suffix.lower() == ".csv" else [],
    }
    out.update({k: v for k, v in payload.items()
                if k not in ("tool", "table", "artifacts", "columns", "rows",
                             "_artifact_dir", "_stderr")})
    return out


def _need(path: str, label: str) -> str:
    p = abs_path(path)
    if not Path(p).is_file():
        raise ToolError(f"{label} not found: {p}")
    return p


def _outdir() -> Path:
    root = os.environ.get("P2A_OUTPUT_ROOT")
    if root:
        Path(root).mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix="clusterprofiler-", dir=root))
    return Path(tempfile.mkdtemp(prefix="clusterprofiler-"))


@mcp.tool
def score_pathway_activity(
    expr_path: str,
    sets_path: str,
    methods: list[str] | None = None,
) -> dict:
    """Score pathway activity with four real GSVA methods on the same matrix.

    v3 P13-15 compares GSVA / ssGSEA / AUCell / CelliD / GSDensity. AUCell,
    CelliD and GSDensity are not installed here, so this covers the four
    upstream methods that ARE available (`gsvaParam`, `ssgseaParam`,
    `zscoreParam`, `plageParam`). Returns a score matrix per method plus a
    method/runtime summary. `expr_path` is gene x sample CSV; `sets_path` is a
    two-column TERM2GENE TSV/CSV.
    """
    ms = list(methods) if methods else sorted(METHODS)
    bad = [m for m in ms if m not in METHODS]
    if bad:
        raise ToolError(f"unknown methods: {bad}; available {sorted(METHODS)}")
    return _result(run_r("spatial_capabilities.R", "score_activity", {
        "expr_path": _need(expr_path, "expression matrix"),
        "sets_path": _need(sets_path, "gene sets"),
        "methods": ms,
    }, "score_activity"))


@mcp.tool
def spatial_autocorrelation(
    coords_path: str,
    scores_path: str,
    k: int = 6,
    permutations: int = 99,
    seed: int = 0,
) -> dict:
    """Answer v3 P17-18's three spatial questions on real coordinates.

    Builds a row-standardised kNN spatial weight matrix from `spot,x,y`, then
    computes global Moran's I (with a permutation p-value), local LISA per spot
    (with HH/LL/HL/LH quadrants), and bivariate Lee's L for every pathway pair.
    Accepts a long `spot,pathway,score` table, a wide `spot + pathway columns`
    table, or the `set x sample` output of `score_pathway_activity` directly.
    Deterministic for a fixed seed.
    """
    if k < 2 or k > 30:
        raise ToolError("k must be between 2 and 30")
    if permutations < 0 or permutations > 999:
        raise ToolError("permutations must be between 0 and 999")
    return _result(run_r("spatial_capabilities.R", "spatial_stats", {
        "coords_path": _need(coords_path, "spot coordinates"),
        "scores_path": _need(scores_path, "pathway scores"),
        "k": k, "permutations": permutations, "seed": seed,
    }, "spatial_stats"))


@mcp.tool
def evaluate_discovery(
    predictions_path: str,
    truth_path: str,
    k_values: list[int] | None = None,
) -> dict:
    """Compute hit@k and PPV with the fixed denominator used on v3 P26.

    The deck reports 6/17, 10/17 and 13/17 for a fixed set of 17 true
    regulators and warns that "hit proportion is not accuracy". This tool
    keeps those two views separate: `hit_rate = hits / len(truth)` (fixed
    denominator) and `precision_at_k = hits / k`. If predictions carry a
    `module` column, it also emits the module-level hit view.
    """
    ks = list(k_values) if k_values else [1, 5, 10]
    if any(not isinstance(x, int) or x < 1 for x in ks):
        raise ToolError("k_values must be positive integers")
    return _result(run_r("spatial_capabilities.R", "evaluate_discovery", {
        "predictions_path": _need(predictions_path, "ranked predictions"),
        "truth_path": _need(truth_path, "ground truth"),
        "k_values": ks,
    }, "evaluate_discovery"))


@mcp.tool
def map_cross_species(
    genes: list[str] | None = None,
    genes_path: str | None = None,
    max_genes: int = 20,
) -> dict:
    """Map human gene symbols to mouse orthologues via Ensembl BioMart.

    v3 P32 names cross-species transferability (DOSE side) as a next step.
    This provides the real human -> mouse homologue mapping that such a
    transfer needs, through `biomaRt::getLDS`. It does NOT implement the
    upstream `rankMouseModels` / reverse-DOSE functions, which are still
    unpublished. Requires Ensembl BioMart network access.
    """
    if not genes and not genes_path:
        raise ToolError("provide genes or genes_path")
    if max_genes < 1 or max_genes > 200:
        raise ToolError("max_genes must be between 1 and 200")
    spec = {"genes": list(genes or []), "max_genes": max_genes}
    if genes_path:
        spec["genes_path"] = _need(genes_path, "gene list")
    return _result(run_r("spatial_capabilities.R", "ortholog_map", spec,
                         "ortholog_map"))


@mcp.tool
def spatial_to_prior(
    scores_path: str,
    pathways_path: str | None = None,
    verdict_level: str = "B",
    max_rows: int = 20,
) -> dict:
    """Convert spatial-layer output into an `interpret(prior=)` input contract.

    v3 P19 says spatial output is not yet wired into `interpret()`. This closes
    the FORMAT gap deterministically: it emits a prior JSON with provenance,
    evidence level and a three-tier wording constraint (hypothesis /
    single_source / supported), so a spatial signal can never be presented as
    a confirmed mechanism. It is a structured input, NOT an LLM interpretation.
    """
    if verdict_level not in ("A", "B", "C"):
        raise ToolError("verdict_level must be A, B or C")
    p = _need(scores_path, "spatial scores")
    with open(p, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))[:max(1, max_rows)]
    if not rows:
        raise ToolError("spatial scores table is empty")
    if pathways_path:
        _need(pathways_path, "pathway table")
    allowed = {"A": ["supported", "single_source", "hypothesis"],
               "B": ["single_source", "hypothesis"],
               "C": ["hypothesis"]}[verdict_level]
    entries = []
    for r in rows:
        key = next((k for k in ("pathway", "set", "ID", "term") if k in r), None)
        stat = next((k for k in ("morans_I", "score", "lisa_I", "lees_L") if k in r), None)
        name = r.get(key, "") if key else "spatial feature"
        value = r.get(stat, "") if stat else ""
        entries.append({
            "pathway": name,
            "spatial_statistic": stat or "unknown",
            "value": value,
            "evidence_level": verdict_level,
            "writable_as": allowed[0],
            "statement": f"Spatial signal for {name} ({stat or 'score'}={value}); "
                         f"level {verdict_level} evidence permits only "
                         f"'{allowed[0]}' wording, not a confirmed mechanism.",
        })
    outdir = _outdir()
    prior = {
        "schema": "spatial_prior/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generated_by": "spatial_to_prior",
        "not_llm_output": True,
        "source_scores": p,
        "source_pathways": pathways_path,
        "verdict_level": verdict_level,
        "allowed_wording": allowed,
        "constraint": "status precedes grade; a spatial association is a hypothesis until an A-level perturbation test supports it",
        "entries": entries,
    }
    pj = outdir / "spatial_prior.json"
    pc = outdir / "spatial_prior.csv"
    pj.write_text(json.dumps(prior, ensure_ascii=False, indent=2), encoding="utf-8")
    with pc.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(entries[0]))
        w.writeheader()
        w.writerows(entries)
    return {
        "rows": len(entries),
        "columns": list(entries[0]),
        "artifacts": [{"path": str(pj), "kind": "json"},
                      {"path": str(pc), "kind": "csv"}],
        "preview": entries[:25],
        "schema": prior["schema"], "not_llm_output": True,
        "verdict_level": verdict_level, "allowed_wording": allowed,
        "table": str(pc), "prior_json": str(pj),
    }

@mcp.tool
def svp_spatial_pipeline(
    expr_path: str,
    coords_path: str,
    sets_path: str,
    features: list[str] | None = None,
    knn_k: int = 8,
    dims: int = 5,
    permutations: int = 9,
) -> dict:
    """Call the four upstream SVP spatial methods on a standard fixture.

    Builds a real `SpatialExperiment` (logcounts assay + spot coordinates) and
    invokes `SVP::runSGSA`, `runLISA`, `runGLOBALBV` and `runLOCALBV` directly,
    rather than re-implementing equivalent statistics. Returns the gene-set x
    spot RWR score matrix, per-feature local LISA statistics, global Lee's L and
    per-pair local bivariate statistics, plus a per-method runtime/result table.
    This is the v3 P19 capability that was previously only covered by an
    equivalent implementation.
    """
    if knn_k < 2 or knn_k > 100:
        raise ToolError("knn_k must be between 2 and 100")
    if dims < 2 or dims > 50:
        raise ToolError("dims must be between 2 and 50")
    return _result(run_r("spatial_capabilities.R", "svp_pipeline", {
        "expr_path": _need(expr_path, "expression matrix"),
        "coords_path": _need(coords_path, "spot coordinates"),
        "sets_path": _need(sets_path, "gene sets"),
        "features": list(features or []),
        "knn_k": knn_k, "dims": dims, "permutations": permutations,
    }, "svp_pipeline"))

