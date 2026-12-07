"""Optional knowledge-source tools (DOSE / meshes / reactome.db).

Mounted only with P2A_KNOWLEDGE_SOURCES=1. These tools run in an isolated R
process whose library path starts with r-extra2/: DOSE 4.7.4 removed the
`geneID` export that clusterProfiler 4.21.6 imports, so the two must never be
loaded in the same R session. The dispatcher `knowledge_sources.R` therefore
does not load clusterProfiler at all.

Install the isolated library first:
  Rscript work/install-bioc-annotation-deps.R
  Rscript work/install-knowledge-sources.R
"""

from __future__ import annotations

from pathlib import Path

from fastmcp import FastMCP

from _runtime import ToolError, abs_path, read_csv, run_r

mcp = FastMCP("clusterprofiler-devel-knowledge")


def _result(payload: dict, extra: dict | None = None) -> dict:
    raw = payload.get("artifacts", [])
    if isinstance(raw, str):
        raw = [raw]
    table = payload.get("table")
    out = {
        "rows": payload.get("rows", 0),
        "terms": payload.get("terms"),
        "columns": payload.get("columns", []),
        "artifacts": [{"path": p,
                       "kind": "tsv" if p.endswith(".tsv") else "csv"}
                      for p in raw if p],
        "preview": read_csv(table, 25) if table and Path(table).exists() else [],
    }
    out.update({k: v for k, v in payload.items()
                if k not in ("tool", "table", "name_table", "artifacts",
                             "columns", "rows", "terms", "_artifact_dir", "_stderr")})
    if payload.get("name_table"):
        out["name_table"] = payload["name_table"]
    if extra:
        out.update(extra)
    return out


def _base(spec: dict) -> dict:
    spec.update({
        "pvalueCutoff": 0.05, "pAdjustMethod": "BH", "qvalueCutoff": 0.2,
        "minGSSize": 10, "maxGSSize": 500,
    })
    return spec


@mcp.tool
def enrich_do(
    gene: list[str],
    pvalue_cutoff: float = 0.05,
    qvalue_cutoff: float = 0.2,
    p_adjust_method: str = "BH",
    min_gs_size: int = 10,
    max_gs_size: int = 500,
) -> dict:
    """Disease Ontology over-representation (DOSE::enrichDO).

    Requires the isolated DOSE 4.7.4 in r-extra2; the pinned 4.4.0 has no
    Disease Ontology annotation. Returns the full enrichResult table as CSV.
    """
    if not gene:
        raise ToolError("gene must contain at least one identifier")
    spec = _base({
        "gene": list(gene), "pvalueCutoff": pvalue_cutoff,
        "qvalueCutoff": qvalue_cutoff, "pAdjustMethod": p_adjust_method,
        "minGSSize": min_gs_size, "maxGSSize": max_gs_size,
    })
    return _result(run_r("knowledge_sources.R", "enrich_do", spec, "enrich_do"))


@mcp.tool
def gse_do(
    ranked_path: str,
    pvalue_cutoff: float = 0.05,
    p_adjust_method: str = "BH",
    min_gs_size: int = 10,
    max_gs_size: int = 500,
    seed: int = 0,
) -> dict:
    """Disease Ontology GSEA (DOSE::gseDO) on a two-column ranked CSV.

    `seed` is forwarded to the upstream permutation test and reported back.
    """
    if not Path(ranked_path).expanduser().is_file():
        raise ToolError(f"ranked file not found: {ranked_path}")
    spec = _base({
        "ranked_path": abs_path(ranked_path), "pvalueCutoff": pvalue_cutoff,
        "pAdjustMethod": p_adjust_method, "seed": seed,
        "minGSSize": min_gs_size, "maxGSSize": max_gs_size,
    })
    return _result(run_r("knowledge_sources.R", "gse_do", spec, "gse_do"))


@mcp.tool
def enrich_mesh(
    gene: list[str],
    mesh_db: str | None = None,
    database: str = "gendoo",
    category: str = "ALL",
    pvalue_cutoff: float = 0.05,
    qvalue_cutoff: float = 0.2,
    p_adjust_method: str = "BH",
    min_gs_size: int = 10,
    max_gs_size: int = 500,
) -> dict:
    """MeSH term over-representation (meshes::enrichMeSH).

    Bioc 3.22 dropped MeSH.Hsa.eg.db, and the AnnotationHub copies are ~5 GB
    files that proxies may truncate. The complete Bioc 3.10 annotation package
    is installed by `work/install-meshdb.R`; the dispatcher loads its sqlite
    through MeSHDbi::MeSHDb() automatically (override with `P2A_MESH_DB` or
    pass `mesh_db` explicitly). `database="gendoo"` selects the curated
    gene-to-MeSH table; `category="ALL"` expands to the 16 MeSH categories.
    """
    if not gene:
        raise ToolError("gene must contain at least one identifier")
    spec = _base({
        "gene": list(gene), "mesh_db": mesh_db, "database": database,
        "category": category, "pvalueCutoff": pvalue_cutoff,
        "qvalueCutoff": qvalue_cutoff, "pAdjustMethod": p_adjust_method,
        "minGSSize": min_gs_size, "maxGSSize": max_gs_size,
    })
    return _result(run_r("knowledge_sources.R", "enrich_mesh", spec, "enrich_mesh"))


@mcp.tool
def gse_mesh(
    ranked_path: str,
    mesh_db: str | None = None,
    database: str = "gendoo",
    category: str = "ALL",
    pvalue_cutoff: float = 0.05,
    min_gs_size: int = 10,
    max_gs_size: int = 500,
    seed: int = 0,
) -> dict:
    """MeSH GSEA (meshes::gseMeSH) on a two-column ranked CSV.

    See `enrich_mesh` for how the MeSHDb sqlite is located. `database` defaults
    to `gendoo`; `category="ALL"` expands to all 16 MeSH categories.
    """
    if not Path(ranked_path).expanduser().is_file():
        raise ToolError(f"ranked file not found: {ranked_path}")
    spec = _base({
        "ranked_path": abs_path(ranked_path), "mesh_db": mesh_db,
        "database": database, "category": category,
        "pvalueCutoff": pvalue_cutoff, "seed": seed,
        "minGSSize": min_gs_size, "maxGSSize": max_gs_size,
    })
    return _result(run_r("knowledge_sources.R", "gse_mesh", spec, "gse_mesh"))


@mcp.tool
def build_reactome_sets(max_terms: int | None = None) -> dict:
    """Export Reactome pathway gene sets as TERM2GENE / TERM2NAME CSVs.

    ReactomePA 1.99.2 and 1.54.0 both fail against DOSE 4.7.4 (removed
    `geneID` / `EXTID2NAME` exports), so we read the same Reactome pathway ->
    Entrez mapping directly from reactome.db (installed in r-extra2). Feed
    the TERM2GENE path to `enrich_custom_sets` for ORA; genes are bare Entrez
    IDs matching the project's existing inputs.
    """
    if max_terms is not None and max_terms < 1:
        raise ToolError("max_terms must be a positive integer")
    spec = {"max_terms": max_terms}
    return _result(run_r("knowledge_sources.R", "build_reactome_sets",
                         spec, "build_reactome_sets"))
