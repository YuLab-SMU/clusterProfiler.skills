#!/usr/bin/env Rscript
## Devel-runtime network enrichment dispatcher (clusterProfiler >= 4.21.x).
## Only reachable with P2A_DEVEL_RUNTIME=1 and a devel R library.

args_all <- commandArgs(trailingOnly = FALSE)
script_dir <- gsub("~+~", " ", dirname(sub("^--file=", "", args_all[grep("^--file=", args_all)])), fixed = TRUE)
source(file.path(script_dir, "cp_common.R"))
activate_runtime()

suppressPackageStartupMessages({
    library(clusterProfiler)
    library(enrichit)
    library(jsonlite)
})

cmd <- commandArgs(trailingOnly = TRUE)
action <- cmd[[1]]
spec <- read_json_arg(cmd[[2]])
outdir <- spec$outdir
if (is.null(outdir) || !nzchar(outdir)) fail("outdir is required")
dir.create(outdir, showWarnings = FALSE, recursive = TRUE)

if (!exists("nseGO", where = asNamespace("clusterProfiler"), inherits = FALSE)) {
    fail("nseGO is unavailable in the active runtime; clusterProfiler >= 4.21.x with enrichit >= 0.1.6 is required")
}

## Common input parsing for every network action.
gl_path <- normalize_path(spec$geneListFile)
if (!file.exists(gl_path)) fail(paste0("ranked file not found: ", gl_path))
ranked <- utils::read.csv(gl_path, stringsAsFactors = FALSE, check.names = FALSE)
if (ncol(ranked) < 2L) fail("ranked file must have two columns: identifier, statistic")
val <- suppressWarnings(as.numeric(ranked[[2]]))
if (any(is.na(val))) fail("ranked file contains non-numeric statistics")
## The upstream contract requires a decreasing named numeric vector.
geneList <- sort(stats::setNames(val, as.character(ranked[[1]])), decreasing = TRUE)
if (!length(geneList)) fail("ranked file has no genes")

net_path <- normalize_path(spec$networkFile)
if (!file.exists(net_path)) fail(paste0("network file not found: ", net_path))
net <- utils::read.csv(net_path, stringsAsFactors = FALSE, check.names = FALSE)
if (ncol(net) < 2L) fail("network file must have at least two columns: from, to[, weight]")
net <- net[, seq_len(min(3L, ncol(net))), drop = FALSE]
colnames(net)[1:2] <- c("from", "to")
if (ncol(net) == 3L) {
    colnames(net)[3] <- "weight"
    net[[3]] <- suppressWarnings(as.numeric(net[[3]]))
    if (any(is.na(net[[3]]))) fail("network weight column contains non-numeric values")
}
if (!nrow(net)) fail("network file has no edges")

## Pure upstream calls; permutation p-values depend on the RNG, so the seed is
## always forwarded and reported back for reproducibility.
common <- list(geneList = geneList, network = net,
               mode = spec$mode, p = as.numeric(spec$p),
               specific_weight = isTRUE(spec$specific_weight),
               minGSSize = as.integer(spec$minGSSize),
               maxGSSize = as.integer(spec$maxGSSize),
               pvalueCutoff = as.numeric(spec$pvalueCutoff),
               nPerm = as.integer(spec$nPerm), seed = as.integer(spec$seed),
               verbose = FALSE)

finish <- function(res, tag, extra) {
    df <- if (is.null(res)) {
        data.frame(ID = character(), Description = character(), stringsAsFactors = FALSE)
    } else {
        as.data.frame(res)
    }
    path <- file.path(outdir, paste0(tag, ".csv"))
    utils::write.csv(df, path, row.names = FALSE)
    args <- c(list(tool = tag, rows = nrow(df), columns = I(colnames(df)),
                   ranked_list_size = length(geneList), network_edges = nrow(net),
                   seed = as.integer(spec$seed), n_perm = as.integer(spec$nPerm),
                   mode = spec$mode, artifact = path), extra)
    do.call(emit, args)
}

switch(action,
    nseGO = {
        res <- suppressWarnings(do.call(nseGO, c(common, list(
            ont = spec$ont, OrgDb = spec$OrgDb, keyType = spec$keyType))))
        finish(res, "nseGO", list(ont = spec$ont))
    },
    nseKEGG = {
        res <- suppressWarnings(do.call(nseKEGG, c(common, list(
            organism = spec$organism, keyType = spec$keyType,
            use_internal_data = isTRUE(spec$use_internal_data)))))
        finish(res, "nseKEGG", list(
            organism = spec$organism,
            live_kegg_data = !isTRUE(spec$use_internal_data)))
    },
    nseMKEGG = {
        ## KEGG modules use the same numeric Entrez IDs as KEGG pathways;
        ## nseMKEGG always reads the live module annotation.
        res <- suppressWarnings(do.call(nseMKEGG, c(common, list(
            organism = spec$organism, keyType = spec$keyType))))
        finish(res, "nseMKEGG", list(
            organism = spec$organism, live_kegg_data = TRUE))
    },
    fail(paste0("unknown action for this module: ", action))
)
