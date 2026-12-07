#!/usr/bin/env Rscript
## Devel-runtime dispatcher (clusterProfiler >= 4.21.x).
## Only reachable when the server is started with P2A_DEVEL_RUNTIME=1 and
## P2A_R_LIBRARY pointing at r-runtime-devel/library. The stable 4.18.2
## runtime never mounts this module.

args_all <- commandArgs(trailingOnly = FALSE)
## Rscript encodes spaces in --file as "~+~"; decode before sourcing siblings.
script_dir <- gsub("~+~", " ", dirname(sub("^--file=", "", args_all[grep("^--file=", args_all)])), fixed = TRUE)
source(file.path(script_dir, "cp_common.R"))
activate_runtime()

suppressPackageStartupMessages({
    library(clusterProfiler)
    library(jsonlite)
})

cmd <- commandArgs(trailingOnly = TRUE)
action <- cmd[[1]]
spec <- read_json_arg(cmd[[2]])
outdir <- spec$outdir
if (is.null(outdir) || !nzchar(outdir)) fail("outdir is required")
dir.create(outdir, showWarnings = FALSE, recursive = TRUE)

if (!exists("mechanism_preflight", where = asNamespace("clusterProfiler"), inherits = FALSE)) {
    fail("mechanism_preflight is unavailable in the active runtime; clusterProfiler >= 4.21.x is required")
}

switch(action,
    mechanism_preflight = {
        p <- normalize_path(spec$pathways_path)
        if (!file.exists(p)) fail(paste0("pathways file not found: ", p))
        pathways <- utils::read.csv(p, stringsAsFactors = FALSE, check.names = FALSE)
        if (!nrow(pathways)) fail("pathways table has no rows")
        if (is.null(pathways$geneID)) fail("pathways table must contain a geneID column")

        signed <- NULL
        rp <- spec$ranked_path
        if (!is.null(rp) && nzchar(as.character(rp))) {
            rp <- normalize_path(as.character(rp))
            if (!file.exists(rp)) fail(paste0("ranked file not found: ", rp))
            ranked <- utils::read.csv(rp, stringsAsFactors = FALSE, check.names = FALSE)
            if (ncol(ranked) < 2L) fail("ranked file must have two columns: identifier, statistic")
            val <- suppressWarnings(as.numeric(ranked[[2]]))
            if (any(is.na(val))) fail("ranked file contains non-numeric statistics")
            signed <- stats::setNames(val, as.character(ranked[[1]]))
        }

        ## Pure upstream call: no statistics are reimplemented here.
        res <- mechanism_preflight(
            x = pathways, signed = signed,
            min_up = as.integer(spec$min_up),
            min_members = as.integer(spec$min_members),
            min_cell_lines = as.integer(spec$min_cell_lines),
            min_background = as.integer(spec$min_background)
        )

        m <- res$metrics
        metric_values <- vapply(m, function(z) {
            if (!length(z) || is.na(z[1])) "NA" else paste(as.character(z), collapse = ",")
        }, character(1))
        rows <- data.frame(
            field = c("tier", colnames(m), rep("reason", length(res$reasons))),
            value = c(as.character(res$tier), unname(metric_values),
                      as.character(res$reasons)),
            stringsAsFactors = FALSE
        )
        path <- file.path(outdir, "preflight.csv")
        utils::write.csv(rows, path, row.names = FALSE)

        emit(tool = "mechanism_preflight", tier = res$tier,
             reasons = I(as.character(res$reasons)),
             metrics = I(as.list(metric_values)),
             rows = nrow(rows), columns = I(colnames(rows)),
             artifact = path)
    },
    fail(paste0("unknown action for this module: ", action))
)
