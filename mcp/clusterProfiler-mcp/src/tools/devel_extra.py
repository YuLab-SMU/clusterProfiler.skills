"""Optional devel-runtime tools for the middle of the deck's chain.

Mounted only with P2A_DEVEL_RUNTIME=1 and clusterProfiler >= 4.21.6. Every
tool forwards to an upstream R function through ``devel_extra.R``; the Python
layer validates arguments and serialises artifacts only.

Covers: deterministic redundancy reduction (C11), verdict-constrained
wording (C32/C34), driver discovery (C26), module-level report (C31),
multi-layer network enrichment (C05) and feature-level multi-omics
aggregation (C06).
"""

from __future__ import annotations

from pathlib import Path

from fastmcp import FastMCP

from _runtime import ToolError, abs_path, read_csv, run_r

mcp = FastMCP("clusterprofiler-devel-extra")

REDUCE_METHODS = {"auto", "Wang", "jaccard"}
RANK_BY = {"score", "abs"}
AGG_METHODS = {"fisher", "stouffer", "brown", "mean", "weighted_mean", "max_abs"}
SIGNED_METHODS = {"mean", "weighted_mean", "max_abs"}


def _artifacts(payload: dict) -> list[dict]:
    raw = payload.get("artifacts", [])
    # jsonlite's auto_unbox can turn a single-element array into a scalar.
    if isinstance(raw, str):
        raw = [raw]
    return [{"path": p, "kind": "csv"} for p in raw if p]


def _result(payload: dict, extra: dict | None = None) -> dict:
    table = payload.get("table")
    out = {
        "rows": payload.get("rows", 0),
        "columns": payload.get("columns", []),
        "artifacts": _artifacts(payload),
        "preview": read_csv(table, 25) if table and Path(table).exists() else [],
    }
    out.update({k: v for k, v in payload.items()
                if k not in ("tool", "table", "artifacts", "columns", "rows",
                             "_artifact_dir", "_stderr")})
    if extra:
        out.update(extra)
    return out


def _need_file(path: str, label: str) -> str:
    p = abs_path(path)
    if not Path(p).is_file():
        raise ToolError(f"{label} not found: {p}")
    return p


@mcp.tool
def reduce_terms(
    gene: list[str],
    source: str = "go",
    ont: str = "BP",
    org_db: str = "org.Hs.eg.db",
    key_type: str = "ENTREZID",
    method: str = "jaccard",
    threshold: float = 0.7,
    pvalue_cutoff: float = 0.05,
    qvalue_cutoff: float = 0.2,
    organism: str = "hsa",
    enrichment_rds: str | None = None,
) -> dict:
    """Reduce redundant enrichment terms with clusterProfiler::reduce_redundancy.

    By default runs the matching upstream ORA (enrichGO / enrichKEGG) on `gene`
    and reduces that enrichResult; pass `enrichment_rds` (a saved enrichResult)
    to reduce an existing result instead. `method="jaccard"` uses member
    overlap and works for non-GO gene sets; `"Wang"`/`"auto"` use GOSemSim
    semantic similarity. Deterministic, no LLM. Returns before/after tables.
    """
    if source not in {"go", "kegg"}:
        raise ToolError("source must be 'go' or 'kegg'")
    if method not in REDUCE_METHODS:
        raise ToolError(f"method must be one of {sorted(REDUCE_METHODS)}")
    if not 0 < threshold <= 1:
        raise ToolError("threshold must be in (0, 1]")
    if enrichment_rds is None and not gene:
        raise ToolError("gene must contain at least one identifier (or supply enrichment_rds)")

    payload = run_r("devel_extra.R", "reduce_terms", {
        "gene": list(gene), "source": source, "ont": ont, "OrgDb": org_db,
        "keyType": key_type, "method": method, "threshold": threshold,
        "pvalueCutoff": pvalue_cutoff, "qvalueCutoff": qvalue_cutoff,
        "organism": organism,
        "enrichment_rds": abs_path(enrichment_rds) if enrichment_rds else None,
    }, "reduce_terms")
    # The dispatcher reports before/after counts rather than a single rows value.
    return _result(payload, {"rows": payload.get("rows_after", 0)})


@mcp.tool
def writable_statements(
    verdicts_path: str | None = None,
    rows: list[dict] | None = None,
) -> dict:
    """Turn adjudication verdicts into constraint-aware wording.

    Forwards (verdict, level, regulator, sources, family) to
    clusterProfiler::mechanism_writable. Accept either the `verdicts.csv`
    written by `adjudicate_evidence` / `pathway_evidence`, or an inline list of
    rows. Adds two explicitly non-upstream columns: `next_action` (what to do
    next for each verdict) and `constraint` (C-level evidence may not be
    written as a regulatory conclusion). Pure computation, no LLM.
    """
    if not verdicts_path and not rows:
        raise ToolError("supply either verdicts_path or rows")
    if verdicts_path and rows:
        raise ToolError("supply only one of verdicts_path and rows")
    payload = run_r("devel_extra.R", "writable", {
        "verdicts_path": abs_path(verdicts_path) if verdicts_path else None,
        "rows": rows,
    }, "writable")
    return _result(payload)


@mcp.tool
def discover_drivers(
    signed_path: str,
    network_path: str | None = None,
    id_type: str = "ENTREZID",
    org_db: str = "org.Hs.eg.db",
    top: int = 10,
    min_targets: int = 5,
    rank_by: str = "score",
    keep_self_targets: bool = False,
) -> dict:
    """Rank candidate drivers from a signed expression profile (discovery gate).

    Forwards to clusterProfiler::mechanism_discover (ulm association over a
    TF-target network). `signed_path` is a two-column CSV: gene, log2FC. With
    `id_type="ENTREZID"` the dispatcher maps IDs to SYMBOL first. Without
    `network_path` it uses the built-in `mechanism_tfunion()` GSON; otherwise
    the edge file must have source,target[,weight] columns.

    This produces a shortlist, NOT a verdict: pass the top candidates to
    `pathway_evidence` for measured perturbation checks.
    """
    if id_type not in {"ENTREZID", "SYMBOL"}:
        raise ToolError("id_type must be 'ENTREZID' or 'SYMBOL'")
    if rank_by not in RANK_BY:
        raise ToolError(f"rank_by must be one of {sorted(RANK_BY)}")
    if top < 1 or min_targets < 1:
        raise ToolError("top and min_targets must be positive integers")
    _need_file(signed_path, "signed file")
    if network_path:
        _need_file(network_path, "network file")

    payload = run_r("devel_extra.R", "discover", {
        "signed_path": abs_path(signed_path),
        "network_path": abs_path(network_path) if network_path else None,
        "id_type": id_type, "OrgDb": org_db, "top": top,
        "min_targets": min_targets, "rank_by": rank_by,
        "keep_self_targets": keep_self_targets,
    }, "discover")
    return _result(payload)


@mcp.tool
def mechanism_report(
    pathway_evidence_path: str,
    drivers: list[str] | None = None,
    network_path: str | None = None,
    min_overlap: float = 0.1,
    global_effect_de: int = 3000,
) -> dict:
    """Module-level mechanism report from a verification-gate table.

    Forwards a `pathway_evidence` CSV (needs `level` and `pathway` columns) to
    clusterProfiler::mechanism_report. The upstream result contains several
    tables (verdicts, gaps, ...) with `reason -> action`, `module` /
    `module_size` and `global_effect_reason`; each is written as its own CSV.
    Candidates that cannot be separated by expression are reported as a module
    rather than a single gene.
    """
    _need_file(pathway_evidence_path, "pathway_evidence file")
    if network_path:
        _need_file(network_path, "network file")
    if not 0 <= min_overlap <= 1:
        raise ToolError("min_overlap must be between 0 and 1")

    payload = run_r("devel_extra.R", "report", {
        "pathway_evidence_path": abs_path(pathway_evidence_path),
        "drivers": list(drivers) if drivers else [],
        "network_path": abs_path(network_path) if network_path else None,
        "min_overlap": min_overlap, "global_effect_de": global_effect_de,
    }, "report")
    table = payload.get("main_table")
    row_count = 0
    if table and Path(table).exists():
        with open(table, newline="", encoding="utf-8") as fh:
            row_count = max(0, sum(1 for _ in fh) - 1)
    return _result(payload, {
        "table": table,
        "rows": row_count,
        "preview": read_csv(table, 25) if table and Path(table).exists() else [],
    })


@mcp.tool
def mnse_go(
    ranked_path: str,
    network_paths: list[str],
    layer_names: list[str] | None = None,
    coupling_path: str | None = None,
    ont: str = "BP",
    org_db: str = "org.Hs.eg.db",
    key_type: str = "ENTREZID",
    mode: str = "signed",
    p: float = 0.5,
    min_gs_size: int = 10,
    max_gs_size: int = 500,
    pvalue_cutoff: float = 1.0,
    n_perm: int = 20,
    seed: int = 0,
) -> dict:
    """Multi-layer network GO enrichment (clusterProfiler::mnseGO).

    `ranked_path` is a two-column CSV (gene, statistic). `network_paths` are
    two or more edge files (from,to[,weight]), one per layer; `layer_names`
    labels them. Without `coupling_path` the dispatcher connects matching gene
    IDs across the first two layers; a custom coupling file needs columns
    from_layer, from_id, to_layer, to_id[,weight].

    Returns the full enrichment table plus `layer_contribution.csv` from
    enrichit::get_mnsea_contribution when available. `seed` / `n_perm` are
    forwarded so two identical calls produce byte-identical CSVs.
    """
    if len(network_paths) < 2:
        raise ToolError("mnse_go needs at least two network layer files")
    if layer_names and len(layer_names) != len(network_paths):
        raise ToolError("layer_names must match network_paths in length")
    if mode not in {"evidence", "signed"}:
        raise ToolError("mode must be 'evidence' or 'signed'")
    _need_file(ranked_path, "ranked file")
    for pth in network_paths:
        _need_file(pth, "network layer")
    if coupling_path:
        _need_file(coupling_path, "coupling file")

    payload = run_r("devel_extra.R", "mnse_go", {
        "ranked_path": abs_path(ranked_path),
        "network_paths": [abs_path(x) for x in network_paths],
        "layer_names": list(layer_names) if layer_names else [],
        "coupling_path": abs_path(coupling_path) if coupling_path else None,
        "ont": ont, "OrgDb": org_db, "keyType": key_type, "mode": mode,
        "p": p, "minGSSize": min_gs_size, "maxGSSize": max_gs_size,
        "pvalueCutoff": pvalue_cutoff, "nPerm": n_perm, "seed": seed,
    }, "mnse_go")
    return _result(payload)


@mcp.tool
def aggregate_omics(
    matrix_path: str,
    method: str = "mean",
    input_type: str = "signed_score",
    feature_type: str = "gene",
    conflict_policy: str = "keep_all",
) -> dict:
    """Feature-level multi-omics aggregation (enrichit::aggregate_omics).

    `matrix_path` is a CSV whose first column holds feature IDs and whose
    remaining columns are one numeric value per omics layer. Returns the
    aggregated score plus the per-layer values used, so the contribution of
    each layer stays visible. For signed scores use mean / weighted_mean /
    max_abs; p-value columns also accept fisher / stouffer / brown.
    """
    if method not in AGG_METHODS:
        raise ToolError(f"method must be one of {sorted(AGG_METHODS)}")
    if input_type not in {"signed_score", "pvalue"}:
        raise ToolError("input_type must be 'signed_score' or 'pvalue'")
    if input_type == "signed_score" and method not in SIGNED_METHODS:
        raise ToolError("signed_score aggregation requires mean, weighted_mean or max_abs")
    _need_file(matrix_path, "omics matrix")

    payload = run_r("devel_extra.R", "aggregate_omics", {
        "matrix_path": abs_path(matrix_path), "method": method,
        "input": input_type, "feature_type": feature_type,
        "conflict_policy": conflict_policy,
    }, "aggregate_omics")
    return _result(payload)


@mcp.tool
def aggregate_pathway_results(
    gene_lists: list[list[str]],
    layer_names: list[str] | None = None,
    method: str = "brown",
    ont: str = "BP",
    org_db: str = "org.Hs.eg.db",
    key_type: str = "ENTREZID",
    pvalue_cutoff: float = 0.05,
) -> dict:
    """Pathway-level multi-omics fusion (enrichit::aggregate_enrichment).

    Give two or more gene lists (one per omics layer). The dispatcher runs
    `enrichGO` on each, merges pathway scores with
    `enrichit::aggregate_enrichment`, then labels each pathway with
    `enrichit::classify_omics_pattern` (unique to one layer vs consistent
    across layers). Returns the merged table plus the pattern table.
    """
    if len(gene_lists) < 2:
        raise ToolError("gene_lists needs at least two gene lists")
    if any(not g for g in gene_lists):
        raise ToolError("each gene list must contain at least one identifier")
    if layer_names and len(layer_names) != len(gene_lists):
        raise ToolError("layer_names must match gene_lists in length")
    if method not in {"brown", "fisher", "stouffer"}:
        raise ToolError("method must be brown, fisher or stouffer")

    payload = run_r("devel_extra.R", "aggregate_enrichment", {
        "gene_lists": [list(g) for g in gene_lists],
        "layer_names": list(layer_names) if layer_names else [],
        "method": method, "ont": ont, "OrgDb": org_db, "keyType": key_type,
        "pvalueCutoff": pvalue_cutoff,
    }, "aggregate_enrichment")
    return _result(payload)


@mcp.tool
def check_reproduction(
    profiles_path: str,
    meta_path: str,
    pathways_path: str,
    drivers: list[str] | None = None,
    min_datasets: int = 2,
    min_biosamples: int = 2,
    min_genes: int = 3,
    max_log2fc: float | None = None,
) -> dict:
    """Reproduction gate (clusterProfiler::mechanism_reproduction).

    `profiles_path`: CSV whose first column is a gene symbol and whose other
    columns are one log2FC column per perturbation dataset.
    `meta_path`: CSV with at least `dataset` and `driver` columns (optional
    `biosample`, `logFC`).
    `pathways_path`: two-column CSV `pathway,gene` (expand a pathway table's
    `geneID` column with `/` separators first).

    Reports per driver/pathway how many independent datasets agree in sign,
    plus concordance and a grade. A single dataset can never be `reproduces`.
    """
    for label, path in (("profiles", profiles_path), ("meta", meta_path),
                        ("pathways", pathways_path)):
        _need_file(path, f"{label} file")
    if min_datasets < 1 or min_biosamples < 1 or min_genes < 1:
        raise ToolError("min_datasets / min_biosamples / min_genes must be positive")

    payload = run_r("devel_extra.R", "reproduction", {
        "profiles_path": abs_path(profiles_path),
        "meta_path": abs_path(meta_path),
        "pathways_path": abs_path(pathways_path),
        "drivers": list(drivers) if drivers else [],
        "min_datasets": min_datasets, "min_biosamples": min_biosamples,
        "min_genes": min_genes, "max_log2fc": max_log2fc,
    }, "reproduction")
    return _result(payload)


@mcp.tool
def fetch_string_network(
    tax_id: int = 9606,
    version: str = "12.0",
    score_threshold: int = 700,
    max_edges: int | None = 50000,
) -> dict:
    """Fetch a real STRING PPI edge list (clusterProfiler::get_ppi_network).

    The upstream function downloads and caches the full STRING protein links
    file for the given taxon/version, filters by `combined_score` and returns
    `from,to,combined_score`. The CSV can be fed directly to `nse_go` or
    `mnse_go`. First call may take several minutes while the download runs.
    """
    if not 0 <= score_threshold <= 1000:
        raise ToolError("score_threshold must be between 0 and 1000")
    if max_edges is not None and max_edges < 1:
        raise ToolError("max_edges must be a positive integer")

    payload = run_r("devel_extra.R", "ppi_network", {
        "taxID": tax_id, "version": version,
        "score_threshold": score_threshold, "max_edges": max_edges,
    }, "ppi_network")
    return _result(payload)
