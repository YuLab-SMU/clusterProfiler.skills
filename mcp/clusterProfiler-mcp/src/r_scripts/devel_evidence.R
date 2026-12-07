#!/usr/bin/env Rscript
## Devel-runtime evidence collection / adjudication dispatcher.
## Only reachable with P2A_DEVEL_RUNTIME=1 and a devel R library.
## GPSAdb-backed sources (perturbagen / biotrigger) are NOT exposed here:
## they require an external MCP endpoint that this machine does not have.

args_all <- commandArgs(trailingOnly = FALSE)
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

if (!exists("evidence", where = asNamespace("clusterProfiler"), inherits = FALSE)) {
    fail("evidence is unavailable in the active runtime; clusterProfiler >= 4.21.x is required")
}

## Local collections plus GPSAdb-backed sources. gpsadb 0.1.4 talks to the
## public MCP endpoint https://gpsadb.gzdlab.com/mcp (no API key); override it
## with the GPSADB_MCP_URL environment variable.
GPSADB_SOURCES <- c("perturbagen", "biotrigger")
ALLOWED <- c("tf", "tfunion", "mirna", "cellstate", "tissue", GPSADB_SOURCES)

switch(action,
    evidence = {
        genes <- as_chr(spec$genes)
        if (length(genes) < 1L) fail("genes must contain at least one identifier")
        upstream <- as_chr(spec$upstream)
        if (!length(upstream)) upstream <- "tf"
        if (length(intersect(upstream, GPSADB_SOURCES)) &&
            !requireNamespace("gpsadb", quietly = TRUE)) {
            fail("GPSAdb sources require the 'gpsadb' R package")
        }
        unknown <- setdiff(upstream, ALLOWED)
        if (length(unknown)) fail(paste0("unknown upstream collection(s): ",
                                         paste(unknown, collapse = ", ")))

        ev <- evidence(
            genes = genes,
            upstream = unique(upstream),
            design = if (nzchar(as.character(spec$treatment %||% "")))
                list(treatment = as.character(spec$treatment)) else list(),
            minGSSize = as.integer(spec$minGSSize),
            maxGSSize = if (is.null(spec$maxGSSize)) Inf else as.numeric(spec$maxGSSize),
            print_pvalue = as.numeric(spec$print_pvalue),
            print_qvalue = as.numeric(spec$print_qvalue)
        )

        reg <- ev$regulators
        counts <- ev$diagnostics$counts
        reg_path <- file.path(outdir, "regulators.csv")
        counts_path <- file.path(outdir, "counts.csv")
        bundle_path <- file.path(outdir, "evidence_bundle.rds")
        utils::write.csv(reg, reg_path, row.names = FALSE)
        utils::write.csv(counts, counts_path, row.names = FALSE)
        saveRDS(ev, bundle_path)

        sources <- if (!is.null(counts$source)) as.character(counts$source) else character(0)
        emit(tool = "evidence", rows = nrow(reg), columns = I(colnames(reg)),
             sources = I(sources), bundle = bundle_path,
             artifacts = I(c(reg_path, counts_path, bundle_path)))
    },
    adjudicate = {
        bp <- normalize_path(spec$bundlePath)
        if (!file.exists(bp)) fail(paste0("evidence bundle not found: ", bp))
        x <- readRDS(bp)
        if (!inherits(x, "evidenceBundle")) fail("the RDS file is not an evidenceBundle")
        adj <- adjudicate(
            x,
            min_independent = as.integer(spec$minIndependent),
            coverage_floor = if (is.null(spec$coverageFloor)) NULL else as.numeric(spec$coverageFloor)
        )

        v <- adj$verdicts
        v_path <- file.path(outdir, "verdicts.csv")
        utils::write.csv(v, v_path, row.names = FALSE)
        json_path <- file.path(outdir, "adjudication.json")
        writeLines(jsonlite::toJSON(
            list(verdicts = v, diagnostics = adj$diagnostics,
                 parameters = adj$parameters, provenance = adj$provenance),
            auto_unbox = TRUE, null = "null", pretty = TRUE, force = TRUE), json_path)

        tab <- table(as.character(v$verdict))
        emit(tool = "adjudicate", rows = nrow(v), columns = I(colnames(v)),
             verdict_counts = I(as.list(tab)),
             provenance_sha = as.character(adj$provenance$evidence_sha %||% ""),
             artifact = v_path, json_artifact = json_path)
    },
    pathwayEvidence = {
        pp <- normalize_path(spec$pathwaysPath)
        if (!file.exists(pp)) fail(paste0("pathways file not found: ", pp))
        df <- utils::read.csv(pp, stringsAsFactors = FALSE, check.names = FALSE)
        if (!nrow(df)) fail("pathways table has no rows")
        drivers <- if (is.null(spec$drivers)) NULL else as_chr(spec$drivers)
        signed <- NULL
        if (!is.null(spec$signedPath) && nzchar(as.character(spec$signedPath))) {
            sp <- normalize_path(as.character(spec$signedPath))
            if (!file.exists(sp)) fail(paste0("ranked file not found: ", sp))
            rk <- utils::read.csv(sp, stringsAsFactors = FALSE, check.names = FALSE)
            if (ncol(rk) < 2L) fail("ranked file must have two columns")
            v <- suppressWarnings(as.numeric(rk[[2]]))
            if (any(is.na(v))) fail("ranked file contains non-numeric statistics")
            signed <- stats::setNames(v, as.character(rk[[1]]))
        }
        ## Upstream verification gate: grades each pathway against measured
        ## GPSAdb knockdowns and writes a falsifiable `statement` per row.
        res <- pathway_evidence(
            df, drivers = drivers, signed = signed,
            alpha = as.numeric(spec$alpha),
            min_support = as.numeric(spec$minSupport),
            max_pathways = as.integer(spec$maxPathways),
            max_datasets_per_driver = as.integer(spec$maxDatasetsPerDriver)
        )
        out <- as.data.frame(res)
        path <- file.path(outdir, "pathway_evidence.csv")
        utils::write.csv(out, path, row.names = FALSE)
        lv <- if ("level" %in% colnames(out)) as.list(table(as.character(out$level))) else list()
        stmt <- if ("statement" %in% colnames(out))
            sum(nzchar(as.character(out$statement))) else 0L
        emit(tool = "pathway_evidence", rows = nrow(out), columns = I(colnames(out)),
             level_counts = I(lv), statements = stmt, artifact = path)
    },
    fail(paste0("unknown action for this module: ", action))
)
