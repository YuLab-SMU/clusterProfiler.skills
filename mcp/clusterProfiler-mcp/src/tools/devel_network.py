"""Optional devel-runtime network enrichment tools (clusterProfiler >= 4.21.x).

Mounted only when P2A_DEVEL_RUNTIME=1. All statistics come from the upstream
nseGO / nseKEGG calls (which delegate to enrichit::nsea_gson); this layer only
validates inputs and serialises the CSV the R side writes.
"""

from __future__ import annotations

from pathlib import Path

from fastmcp import FastMCP

from _runtime import (ToolError, abs_path, check_cutoffs, check_sizes,
                      read_csv, run_r)

mcp = FastMCP("clusterprofiler-devel-network")


def _validate(gene_list_path: str, network_path: str, mode: str, p: float,
              min_gs_size: int, max_gs_size: int, pvalue_cutoff: float,
              n_perm: int) -> None:
    for label, path in (("gene_list", gene_list_path), ("network", network_path)):
        if not Path(path).expanduser().is_file():
            raise ToolError(f"{label} file not found: {path}")
    if mode not in {"evidence", "signed"}:
        raise ToolError("mode must be 'evidence' or 'signed'")
    if not 0.0 < p <= 1.0:
        raise ToolError("p (restart probability) must be in (0, 1]")
    if not isinstance(n_perm, int) or n_perm < 1:
        raise ToolError("n_perm must be a positive integer")
    check_sizes(min_gs_size, max_gs_size)
    check_cutoffs(pvalue_cutoff)


def _spec(gene_list_path: str, network_path: str, key_type: str, mode: str,
          p: float, specific_weight: bool, min_gs_size: int, max_gs_size: int,
          pvalue_cutoff: float, n_perm: int, seed: int, extra: dict) -> dict:
    return {
        "geneListFile": abs_path(gene_list_path),
        "networkFile": abs_path(network_path),
        "keyType": key_type, "mode": mode, "p": p,
        "specific_weight": specific_weight,
        "minGSSize": min_gs_size, "maxGSSize": max_gs_size,
        "pvalueCutoff": pvalue_cutoff, "nPerm": n_perm, "seed": seed,
        **extra,
    }


def _result(payload: dict, tag: str) -> dict:
    table = Path(payload["_artifact_dir"]) / f"{tag}.csv"
    out = {
        "rows": payload.get("rows", 0),
        "columns": payload.get("columns", []),
        "ranked_list_size": payload.get("ranked_list_size"),
        "network_edges": payload.get("network_edges"),
        "seed": payload.get("seed"),
        "n_perm": payload.get("n_perm"),
        "mode": payload.get("mode"),
        "artifacts": [{"path": str(table), "kind": "csv",
                       "description": f"Full {tag} result table"}],
        "preview": read_csv(table, 25) if table.exists() else [],
        "diagnostics": (payload.get("_stderr") or "")[-800:],
    }
    for key in ("ont", "organism", "live_kegg_data"):
        if key in payload:
            out[key] = payload[key]
    return out


@mcp.tool
def nse_go(
    gene_list_path: str,
    network_path: str,
    ont: str = "BP",
    orgdb: str = "org.Hs.eg.db",
    key_type: str = "ENTREZID",
    mode: str = "evidence",
    p: float = 0.5,
    specific_weight: bool = False,
    min_gs_size: int = 10,
    max_gs_size: int = 500,
    pvalue_cutoff: float = 0.05,
    n_perm: int = 1000,
    seed: int = 0,
) -> dict:
    """Network-based GO enrichment of a ranked gene list (clusterProfiler::nseGO).

    gene_list_path: two-column file with header, column 1 = identifier, column 2
    = numeric statistic (log2FC); the wrapper sorts it decreasing.
    network_path: header-delimited edge list, 2 columns (from, to) with an
    optional numeric third column (weight).

    Uses enrichit's random-walk-with-restart propagation plus a permutation
    test. Permutation p-values depend on the RNG, so `seed` is always forwarded
    (default 0) and reported in the response. `mode='signed'` is recommended
    when the statistic contains negative values. Requires the devel runtime.
    """
    _validate(gene_list_path, network_path, mode, p, min_gs_size, max_gs_size,
              pvalue_cutoff, n_perm)
    if ont not in {"BP", "MF", "CC", "ALL"}:
        raise ToolError("ont must be BP, MF, CC or ALL")

    payload = run_r("devel_network.R", "nseGO", _spec(
        gene_list_path, network_path, key_type, mode, p, specific_weight,
        min_gs_size, max_gs_size, pvalue_cutoff, n_perm, seed,
        {"ont": ont, "OrgDb": orgdb}), "nseGO")
    return _result(payload, "nseGO")


@mcp.tool
def nse_kegg(
    gene_list_path: str,
    network_path: str,
    organism: str = "hsa",
    key_type: str = "kegg",
    mode: str = "evidence",
    p: float = 0.5,
    specific_weight: bool = False,
    min_gs_size: int = 10,
    max_gs_size: int = 500,
    pvalue_cutoff: float = 0.05,
    n_perm: int = 1000,
    seed: int = 0,
    use_internal_data: bool = False,
) -> dict:
    """Network-based KEGG enrichment of a ranked gene list (clusterProfiler::nseKEGG).

    Gene identifiers must be the bare numeric Entrez IDs used by the KEGG GSON
    (for example `4312`), NOT `hsa:4312`; the same applies to the edge list.
    By default the upstream call downloads live KEGG pathway data on each call,
    so results are only comparable within the same KEGG snapshot; the response
    reports `live_kegg_data`. Pass `use_internal_data=True` with a local KEGG
    snapshot to remove that variability.

    The seed fixes the permutation test, so repeated calls on an unchanged KEGG
    snapshot produce byte-identical tables. Requires the devel runtime and
    network access unless internal data is used.
    """
    _validate(gene_list_path, network_path, mode, p, min_gs_size, max_gs_size,
              pvalue_cutoff, n_perm)

    payload = run_r("devel_network.R", "nseKEGG", _spec(
        gene_list_path, network_path, key_type, mode, p, specific_weight,
        min_gs_size, max_gs_size, pvalue_cutoff, n_perm, seed,
        {"organism": organism, "use_internal_data": use_internal_data}),
        "nseKEGG")
    return _result(payload, "nseKEGG")


@mcp.tool
def nse_mkegg(
    gene_list_path: str,
    network_path: str,
    organism: str = "hsa",
    key_type: str = "kegg",
    mode: str = "evidence",
    p: float = 0.5,
    specific_weight: bool = False,
    min_gs_size: int = 10,
    max_gs_size: int = 500,
    pvalue_cutoff: float = 0.05,
    n_perm: int = 1000,
    seed: int = 0,
) -> dict:
    """Network-based KEGG module enrichment (clusterProfiler::nseMKEGG).

    Same input contract as `nse_kegg`: bare numeric Entrez IDs in both the
    ranked gene list and the edge list. KEGG modules are few and large, so a
    short result table is normal even for a long gene list. The upstream call
    always reads live KEGG module annotation; the seed fixes the permutation
    test within a given snapshot. Requires the devel runtime and network access.
    """
    _validate(gene_list_path, network_path, mode, p, min_gs_size, max_gs_size,
              pvalue_cutoff, n_perm)

    payload = run_r("devel_network.R", "nseMKEGG", _spec(
        gene_list_path, network_path, key_type, mode, p, specific_weight,
        min_gs_size, max_gs_size, pvalue_cutoff, n_perm, seed,
        {"organism": organism}), "nseMKEGG")
    return _result(payload, "nseMKEGG")
