#!/usr/bin/env Rscript
## Independent dispatcher for the PPT's alternative knowledge sources.
##
## IMPORTANT: DOSE 4.7.4 (r-extra2) removed the `geneID` export that
## clusterProfiler 4.21.6 / enrichplot 1.30.5 import. Loading both in one
## process fails. This dispatcher therefore NEVER loads clusterProfiler and
## sets its own .libPaths() with r-extra2 first; it runs in its own R process
## via run_r(), so the main server's runtime is untouched.
##
## Only mounted with P2A_KNOWLEDGE_SOURCES=1.

args_all <- commandArgs(trailingOnly = FALSE)
script_dir <- dirname(sub("^--file=", "", args_all[grep("^--file=", args_all)]))
root <- normalizePath(file.path(script_dir, "..", ".."))

## Minimal copies of cp_common.R helpers (deliberately not sourced: sourcing it
## is harmless, but this dispatcher must stay fully self-contained).
emit <- function(...) cat(jsonlite::toJSON(list(...), auto_unbox = TRUE,
                                          null = "null", digits = NA), "\n")
fail <- function(message) {
    cond <- structure(class = c("P2AToolError", "error", "condition"),
                      list(message = message, call = NULL))
    stop(cond)
}
as_chr <- function(x) { v <- unlist(x, use.names = FALSE); as.character(v) }
abs_path <- function(p) normalizePath(as.character(p), mustWork = FALSE)

user_mode <- identical(tolower(Sys.getenv("P2A_R_MODE", unset = "")), "user")
extra2 <- Sys.getenv("P2A_EXTRA2_LIB", unset = "")
if (!user_mode && !nzchar(extra2)) extra2 <- file.path(root, "r-extra2/library")
if (!user_mode && !dir.exists(extra2)) fail(paste0(
    "isolated knowledge-source library not found: ", extra2,
    " — run work/install-knowledge-sources.R and work/install-bioc-annotation-deps.R first (or set P2A_EXTRA2_LIB)"))

find_renv_lib <- function(proj_root) {
    base <- file.path(proj_root, "r-runtime", "renv", "library")
    if (!dir.exists(base)) return(character(0))
    dirs <- c(base, list.dirs(base, recursive = TRUE))
    hits <- dirs[file.exists(file.path(dirs, "AnnotationDbi", "DESCRIPTION"))]
    if (length(hits)) hits[[1]] else character(0)
}

if (user_mode) {
    explicit_lib <- Sys.getenv("P2A_R_LIBRARY", unset = "")
    cand_libs <- c(extra2, explicit_lib)
    cand_libs <- unique(cand_libs[nzchar(cand_libs) & dir.exists(cand_libs)])
    if (length(cand_libs)) .libPaths(c(cand_libs, .libPaths()))
} else {
    devel_lib <- Sys.getenv("P2A_DEVEL_LIB", unset = file.path(root, "r-runtime-devel/library"))
    extras_lib <- Sys.getenv("P2A_EXTRAS_LIB", unset = file.path(root, "r-extras/library"))
    explicit_lib <- Sys.getenv("P2A_R_LIBRARY", unset = "")
    renv_lib <- find_renv_lib(root)
    cand_libs <- c(extra2, devel_lib, extras_lib, explicit_lib, renv_lib)
    cand_libs <- unique(cand_libs[nzchar(cand_libs) & dir.exists(cand_libs)])
    .libPaths(c(cand_libs, .libPaths()))
}

suppressPackageStartupMessages(library(jsonlite))
cmd <- commandArgs(trailingOnly = TRUE)
action <- cmd[[1]]
spec <- jsonlite::fromJSON(cmd[[2]], simplifyVector = FALSE)
outdir <- spec$outdir
if (is.null(outdir) || !nzchar(outdir)) fail("outdir is required")
dir.create(outdir, showWarnings = FALSE, recursive = TRUE)

write_table <- function(df, name) {
    p <- file.path(outdir, name)
    utils::write.csv(df, p, row.names = FALSE)
    p
}

## enrich_custom_sets reads TERM2GENE with utils::read.delim (tab-separated),
## so these two deliverables must be TSV, not write.csv output.
write_tsv <- function(df, name) {
    p <- file.path(outdir, name)
    utils::write.table(df, p, sep = "\t", quote = FALSE, row.names = FALSE)
    p
}

## Bioc 3.22 no longer ships MeSH.Hsa.eg.db and the AnnotationHub copies
## (AH121659 / AH121907) are ~5 GB SQLite files that the local proxy truncates.
## Bioc 3.10 still publishes the complete annotation package as a tarball;
## work/install-meshdb.R places its sqlite here. MeSHDbi::MeSHDb() constructs
## the S4 object that meshes::enrichMeSH / gseMeSH actually need.
resolve_meshdb <- function(x) {
    default_db <- file.path(extra2, "MeSH.Hsa.eg.db",
                            "inst/extdata/MeSH.Hsa.eg.db.sqlite")
    s <- if (is.null(x)) "" else as.character(x)[1]
    if (!nzchar(s)) s <- Sys.getenv("P2A_MESH_DB", unset = default_db)
    if (grepl("^AH[0-9]+$", s)) {
        if (!requireNamespace("AnnotationHub", quietly = TRUE))
            fail("AnnotationHub is required to resolve an AH id")
        ah <- suppressMessages(AnnotationHub::AnnotationHub(localHub = FALSE))
        s <- tryCatch(as.character(ah[[s]])[1], error = function(e) fail(paste0(
            "could not load AnnotationHub resource: ", conditionMessage(e))))
    }
    if (!file.exists(s)) fail(paste0(
        "MeSHDb sqlite not found: ", s,
        " — run work/install-meshdb.R (or set P2A_MESH_DB)"))
    if (!requireNamespace("MeSHDbi", quietly = TRUE))
        fail("MeSHDbi is required to load an organism-specific MeSHDb")
    tryCatch(MeSHDbi::MeSHDb(dbfile = s), error = function(e) fail(paste0(
        "MeSHDbi::MeSHDb failed (is the sqlite complete?): ", conditionMessage(e))))
}

mesh_category <- function(x) {
    v <- if (is.null(x)) "ALL" else toupper(as.character(x)[1])
    if (identical(v, "ALL"))
        return(c("A", "B", "C", "D", "E", "F", "G", "H", "I", "J",
                 "K", "L", "M", "N", "V", "Z"))
    trimws(strsplit(v, ",")[[1]])
}
mesh_database <- function(x) {
    v <- if (is.null(x)) "gendoo" else as.character(x)[1]
    if (toupper(v) %in% c("GENE", "ALL", "AUTO")) "gendoo" else v
}

read_ranked <- function(path) {
    p <- abs_path(path)
    if (!file.exists(p)) fail(paste0("ranked file not found: ", p))
    d <- utils::read.csv(p, stringsAsFactors = FALSE, check.names = FALSE)
    v <- suppressWarnings(as.numeric(d[[2]]))
    if (anyNA(v)) fail("ranked file contains non-numeric statistics")
    gl <- sort(stats::setNames(v, as.character(d[[1]])), decreasing = TRUE)
    if (!length(gl)) fail("ranked file has no genes")
    gl
}

finish <- function(res, name, extra = list()) {
    df <- if (is.null(res)) {
        data.frame(ID = character(), Description = character(), stringsAsFactors = FALSE)
    } else as.data.frame(res)
    p <- write_table(df, name)
    emit(tool = action, rows = nrow(df), columns = I(colnames(df)),
         table = p, artifacts = I(c(p)), extra = extra)
}

switch(action,

## ------------------------------------------------------------- DO (DOSE) ----
enrich_do = {
    if (!requireNamespace("DOSE", quietly = TRUE)) fail("DOSE is unavailable in r-extra2")
    genes <- as_chr(spec$gene)
    if (!length(genes)) fail("gene must contain at least one identifier")
    res <- suppressWarnings(suppressMessages(DOSE::enrichDO(
        gene = genes,
        pvalueCutoff = as.numeric(spec$pvalueCutoff),
        pAdjustMethod = as.character(spec$pAdjustMethod),
        qvalueCutoff = as.numeric(spec$qvalueCutoff),
        minGSSize = as.integer(spec$minGSSize),
        maxGSSize = as.integer(spec$maxGSSize))))
    finish(res, "enrichDO.csv", list(knowledge_source = "Disease Ontology",
                                     dose_version = as.character(utils::packageVersion("DOSE"))))
},

gse_do = {
    if (!requireNamespace("DOSE", quietly = TRUE)) fail("DOSE is unavailable in r-extra2")
    gl <- read_ranked(spec$ranked_path)
    res <- suppressWarnings(suppressMessages(DOSE::gseDO(
        geneList = gl,
        pvalueCutoff = as.numeric(spec$pvalueCutoff),
        pAdjustMethod = as.character(spec$pAdjustMethod),
        minGSSize = as.integer(spec$minGSSize),
        maxGSSize = as.integer(spec$maxGSSize),
        seed = as.integer(spec$seed), verbose = FALSE)))
    finish(res, "gseDO.csv", list(knowledge_source = "Disease Ontology",
                                  seed = as.integer(spec$seed),
                                  dose_version = as.character(utils::packageVersion("DOSE"))))
},

## --------------------------------------------------------- MeSH (meshes) ----
enrich_mesh = {
    if (!requireNamespace("meshes", quietly = TRUE)) fail("meshes is unavailable in r-extra2")
    genes <- as_chr(spec$gene)
    if (!length(genes)) fail("gene must contain at least one identifier")
    args <- list(gene = genes, database = as.character(spec$database),
                 category = mesh_category(spec$category),
                 pvalueCutoff = as.numeric(spec$pvalueCutoff),
                 pAdjustMethod = as.character(spec$pAdjustMethod),
                 qvalueCutoff = as.numeric(spec$qvalueCutoff),
                 minGSSize = as.integer(spec$minGSSize),
                 maxGSSize = as.integer(spec$maxGSSize))
    args$MeSHDb <- resolve_meshdb(spec$mesh_db)
    res <- tryCatch(suppressWarnings(suppressMessages(do.call(meshes::enrichMeSH, args))),
                    error = function(e) fail(paste0(
                        "enrichMeSH failed: ", conditionMessage(e),
                        " — run work/install-meshdb.R to install the Bioc 3.10 MeSHDb")))
    finish(res, "enrichMeSH.csv", list(knowledge_source = "MeSH"))
},

gse_mesh = {
    if (!requireNamespace("meshes", quietly = TRUE)) fail("meshes is unavailable in r-extra2")
    gl <- read_ranked(spec$ranked_path)
    args <- list(geneList = gl, database = as.character(spec$database),
                 category = mesh_category(spec$category),
                 pvalueCutoff = as.numeric(spec$pvalueCutoff),
                 minGSSize = as.integer(spec$minGSSize),
                 maxGSSize = as.integer(spec$maxGSSize),
                 seed = as.integer(spec$seed), verbose = FALSE)
    args$MeSHDb <- resolve_meshdb(spec$mesh_db)
    res <- tryCatch(suppressWarnings(suppressMessages(do.call(meshes::gseMeSH, args))),
                    error = function(e) fail(paste0(
                        "gseMeSH failed: ", conditionMessage(e),
                        " — run work/install-meshdb.R to install the Bioc 3.10 MeSHDb")))
    finish(res, "gseMeSH.csv", list(knowledge_source = "MeSH", seed = as.integer(spec$seed)))
},

## ------------------------------------------- Reactome (reactome.db -> GMT) ----
## ReactomePA 1.99.2 / 1.54.0 both fail against DOSE 4.7.4 (removed geneID /
## EXTID2NAME exports). reactome.db is installed and carries the same
## pathway -> Entrez mapping, so we emit TERM2GENE / TERM2NAME tables that the
## existing `enrich_custom_sets` / generic GSEA tools can consume.
build_reactome_sets = {
    if (!requireNamespace("reactome.db", quietly = TRUE)) fail("reactome.db is unavailable")
    m <- as.list(reactome.db::reactomePATHID2EXTID)
    n <- as.list(reactome.db::reactomePATHID2NAME)
    max_terms <- if (is.null(spec$max_terms)) length(m) else as.integer(spec$max_terms)
    ids <- head(names(m), max_terms)
    t2g <- do.call(rbind, lapply(ids, function(id) {
        g <- unique(as.character(m[[id]]))
        if (!length(g)) return(NULL)
        data.frame(term = as.character(id), gene = g, stringsAsFactors = FALSE)
    }))
    t2n <- data.frame(term = as.character(names(n)),
                      name = vapply(n, function(z) as.character(z[1]), character(1)),
                      stringsAsFactors = FALSE)
    p1 <- write_tsv(t2g, "reactome_TERM2GENE.tsv")
    p2 <- write_tsv(t2n, "reactome_TERM2NAME.tsv")
    emit(tool = "build_reactome_sets", rows = nrow(t2g), terms = length(ids),
         columns = I(colnames(t2g)), table = p1, name_table = p2,
         artifacts = I(c(p1, p2)),
         note = "Feed TERM2GENE to enrich_custom_sets; genes are bare Entrez IDs.")
},

fail(paste0("unknown action for this module: ", action))
)
