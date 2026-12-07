"""Optional additional enrichplot views for ORA results.

Mounted only when P2A_EXTRA_PLOTS=1; the default server still exposes exactly
the 18 verified tools. This module does not need the devel runtime: it uses the
stable enrichplot already present in the pinned library. The upstream enrichGO
call builds the result object and the upstream enrichplot function draws it.
"""

from __future__ import annotations

from pathlib import Path

from fastmcp import FastMCP

from _runtime import ToolError, abs_path, check_cutoffs, check_sizes, run_r

mcp = FastMCP("clusterprofiler-extra-plots")

VIEWS = {"dotplot", "barplot", "heatplot", "treeplot", "emapplot",
         "cnetplot", "upsetplot", "goplot"}
GSEA_VIEWS = {"gseaplot2", "ridgeplot", "gsearank", "dotplot"}


@mcp.tool
def plot_ora_view(
    gene: list[str],
    kind: str = "heatplot",
    ont: str = "BP",
    orgdb: str = "org.Hs.eg.db",
    key_type: str = "ENTREZID",
    pvalue_cutoff: float = 0.05,
    p_adjust_method: str = "BH",
    qvalue_cutoff: float = 0.2,
    min_gs_size: int = 10,
    max_gs_size: int = 500,
    show_n: int = 20,
    width: float = 8.0,
    height: float = 6.0,
    dpi: int = 150,
) -> dict:
    """Draw an additional view of a GO ORA result (enrichplot).

    `kind` is one of dotplot, barplot, heatplot, treeplot, emapplot, cnetplot,
    upsetplot, goplot. Semantic views (emapplot/treeplot/cnetplot) run
    enrichplot::pairwise_termsim first. Returns the PNG plus the plotted table.

    Verified with enrichplot 1.30.5: heatplot and treeplot. The other views need
    optional packages that are not installed in the pinned library (ggupset for
    upsetplot, ggarchery for goplot, a newer ggfun exporting geom_bezier for
    cnetplot/emapplot); when missing, the upstream error is returned verbatim
    instead of a silently broken image.
    """
    if not gene:
        raise ToolError("gene must contain at least one identifier")
    if kind not in VIEWS:
        raise ToolError(f"kind must be one of {sorted(VIEWS)}")
    if ont not in {"BP", "MF", "CC", "ALL"}:
        raise ToolError("ont must be BP, MF, CC or ALL")
    if show_n < 1:
        raise ToolError("show_n must be at least 1")
    check_sizes(min_gs_size, max_gs_size)
    check_cutoffs(pvalue_cutoff, qvalue_cutoff)

    payload = run_r("extra_plots.R", kind, {
        "gene": list(gene), "ont": ont, "OrgDb": orgdb,
        "keyType": key_type,
        "pvalueCutoff": pvalue_cutoff, "pAdjustMethod": p_adjust_method,
        "qvalueCutoff": qvalue_cutoff,
        "minGSSize": min_gs_size, "maxGSSize": max_gs_size,
        "show_n": show_n, "width": width, "height": height, "dpi": dpi,
    }, kind)

    png = Path(payload["artifact"])
    csv = Path(payload.get("data_artifact", ""))
    return {
        "kind": payload.get("kind", kind),
        "rows": payload.get("rows", 0),
        "terms_plotted": payload.get("terms_plotted", 0),
        "artifacts": [
            {"path": str(png), "kind": "image",
             "description": f"enrichplot {kind} of the ORA result"},
            {"path": str(csv), "kind": "csv",
             "description": "The enrichment table that was plotted"},
        ],
        "diagnostics": (payload.get("_stderr") or "")[-800:],
    }


@mcp.tool
def plot_gsea_view(
    gene_list_file: str,
    kind: str = "gseaplot2",
    ont: str = "BP",
    orgdb: str = "org.Hs.eg.db",
    key_type: str = "ENTREZID",
    pvalue_cutoff: float = 0.05,
    p_adjust_method: str = "BH",
    min_gs_size: int = 10,
    max_gs_size: int = 500,
    gene_set_ids: list[str] | None = None,
    show_n: int = 5,
    seed: int = 0,
    width: float = 9.0,
    height: float = 6.5,
    dpi: int = 150,
) -> dict:
    """Draw a GSEA-specific view of a GO GSEA result via enrichplot.

    `kind` is one of gseaplot2, ridgeplot, gsearank, dotplot.
    - `gseaplot2`: running-score + preranked-list + rank subplot for `gene_set_ids`
      (defaults to the top `min(show_n, 3)` enriched terms).
    - `ridgeplot`: joyplot/ridge distribution of core-enriched gene statistics
      for the top `show_n` terms (requires `ggridges`).
    - `gsearank`: ranked-list running enrichment plot for the first term in
      `gene_set_ids` (or the top enriched term).
    - `dotplot`: GSEA dotplot for the top `show_n` terms.

    Runs `clusterProfiler::gseGO` with pinned RNG (`seed`) so repeated calls
    reproduce both the underlying CSV and the plotted terms.
    """
    if not gene_list_file:
        raise ToolError("gene_list_file is required")
    gl_path = abs_path(gene_list_file)
    if not Path(gl_path).exists():
        raise ToolError(f"gene_list_file not found: {gl_path}")
    if kind not in GSEA_VIEWS:
        raise ToolError(f"kind must be one of {sorted(GSEA_VIEWS)}")
    if ont not in {"BP", "MF", "CC", "ALL"}:
        raise ToolError("ont must be BP, MF, CC or ALL")
    if show_n < 1:
        raise ToolError("show_n must be at least 1")
    check_sizes(min_gs_size, max_gs_size)
    check_cutoffs(pvalue_cutoff)

    payload = run_r("extra_plots.R", f"gsea_{kind}", {
        "geneListFile": gl_path,
        "ont": ont, "OrgDb": orgdb, "keyType": key_type,
        "pvalueCutoff": pvalue_cutoff, "pAdjustMethod": p_adjust_method,
        "minGSSize": min_gs_size, "maxGSSize": max_gs_size,
        "geneSetIDs": list(gene_set_ids) if gene_set_ids else None,
        "show_n": show_n, "seed": seed,
        "width": width, "height": height, "dpi": dpi,
    }, f"gsea_{kind}")

    png = Path(payload["artifact"])
    csv = Path(payload.get("data_artifact", ""))
    return {
        "kind": payload.get("kind", kind),
        "seed": payload.get("seed", seed),
        "rows": payload.get("rows", 0),
        "terms_plotted": payload.get("terms_plotted", 0),
        "plotted_ids": payload.get("plotted_ids", []),
        "artifacts": [
            {"path": str(png), "kind": "image",
             "description": f"enrichplot GSEA {kind}"},
            {"path": str(csv), "kind": "csv",
             "description": "The seeded GSEA table that was plotted"},
        ],
        "diagnostics": (payload.get("_stderr") or "")[-800:],
    }
