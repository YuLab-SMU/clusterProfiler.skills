#!/usr/bin/env Rscript
## Devel-runtime (clusterProfiler >= 4.21.6) dispatcher for the capabilities
## that the PPT deck places between enrichment and adjudication.
##
## Every branch calls an upstream function: nothing here reimplements a
## statistical method. Only file parsing, column renaming and the two explicitly
## documented project-layer additions (next_action / constraint) live here.
## Reachable only with P2A_DEVEL_RUNTIME=1.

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

need <- function(f, pkg = "clusterProfiler") {
    if (!exists(f, where = asNamespace(pkg), inherits = FALSE)) {
        fail(paste0(f, " is not exported by the active ", pkg,
                    "; clusterProfiler >= 4.21.6 is required"))
    }
}

## Two-column CSV/TSV reader; column names are positional, not assumed.
read_table <- function(path, label) {
    p <- normalize_path(path)
    if (!file.exists(p)) fail(paste0(label, " not found: ", p))
    d <- utils::read.csv(p, stringsAsFactors = FALSE, check.names = FALSE)
    if (ncol(d) < 2L) fail(paste0(label, " must have at least two columns"))
    d
}

read_edges <- function(path, label, names_out = c("from", "to")) {
    d <- read_table(path, label)
    d <- d[, seq_len(min(3L, ncol(d))), drop = FALSE]
    colnames(d)[1:2] <- names_out
    d[[1]] <- as.character(d[[1]])
    d[[2]] <- as.character(d[[2]])
    if (ncol(d) == 3L) {
        colnames(d)[3] <- "weight"
        d[[3]] <- suppressWarnings(as.numeric(d[[3]]))
        if (anyNA(d[[3]])) fail(paste0(label, " weight column has non-numeric values"))
    }
    d
}

ranked_vector <- function(path) {
    d <- read_table(path, "ranked file")
    v <- suppressWarnings(as.numeric(d[[2]]))
    if (anyNA(v)) fail("ranked file contains non-numeric statistics")
    gl <- sort(stats::setNames(v, as.character(d[[1]])), decreasing = TRUE)
    if (!length(gl)) fail("ranked file has no genes")
    gl
}

write_table <- function(df, name) {
    p <- file.path(outdir, name)
    utils::write.csv(df, p, row.names = FALSE)
    p
}

switch(action,

## ---------------------------------------------------------------- C11 ----
## Deterministic redundancy reduction. An RDS holding an enrichResult is
## accepted when supplied; otherwise the dispatcher runs the matching upstream
## ORA first and reduces that object (both steps are upstream functions).
reduce_terms = {
    need("reduce_redundancy")
    x <- NULL
    if (!is.null(spec$enrichment_rds)) {
        rp <- normalize_path(spec$enrichment_rds)
        if (!file.exists(rp)) fail(paste0("enrichment RDS not found: ", rp))
        x <- readRDS(rp)
    } else {
        genes <- as_chr(spec$gene)
        if (!length(genes)) fail("gene must contain at least one identifier")
        src <- as.character(spec$source %||% "go")
        x <- if (identical(src, "kegg")) {
            enrichKEGG(gene = genes, organism = as.character(spec$organism %||% "hsa"),
                       keyType = as.character(spec$keyType %||% "kegg"),
                       pvalueCutoff = as.numeric(spec$pvalueCutoff),
                       qvalueCutoff = as.numeric(spec$qvalueCutoff))
        } else {
            enrichGO(gene = genes, OrgDb = as.character(spec$OrgDb),
                     keyType = as.character(spec$keyType %||% "ENTREZID"),
                     ont = as.character(spec$ont),
                     pvalueCutoff = as.numeric(spec$pvalueCutoff),
                     qvalueCutoff = as.numeric(spec$qvalueCutoff))
        }
    }
    if (is.null(x)) fail("upstream ORA returned NULL (no enriched terms)")
    before <- res_to_df(x)
    red <- suppressMessages(reduce_redundancy(
        x, threshold = as.numeric(spec$threshold), method = as.character(spec$method)))
    after <- res_to_df(red)
    p1 <- write_table(before, "before.csv")
    p2 <- write_table(after, "reduced.csv")
    emit(tool = "reduce_terms", rows_before = nrow(before), rows_after = nrow(after),
         removed = nrow(before) - nrow(after),
         method = as.character(spec$method), threshold = as.numeric(spec$threshold),
         source = as.character(spec$source %||% "go"),
         columns = I(colnames(after)), table = p2,
         artifacts = I(c(p1, p2)))
},

## ------------------------------------------------------------ C32/C34 ----
## verdict x level -> upstream wording plus a documented project-layer action.
writable = {
    need("mechanism_writable")
    d <- NULL
    if (!is.null(spec$verdicts_path)) {
        p <- normalize_path(spec$verdicts_path)
        if (!file.exists(p)) fail(paste0("verdicts file not found: ", p))
        d <- utils::read.csv(p, stringsAsFactors = FALSE, check.names = FALSE)
    } else if (!is.null(spec$rows)) {
        ## read_json_arg() uses simplifyVector=FALSE, so a JSON array of objects
        ## arrives as a list of lists. Round-trip it with simplifyVector=TRUE to
        ## get one row per object (as.data.frame(list) would give one wide row).
        d <- jsonlite::fromJSON(jsonlite::toJSON(spec$rows), simplifyVector = TRUE)
        d <- as.data.frame(d, stringsAsFactors = FALSE)
    }
    if (is.null(d) || !nrow(d)) fail("no verdict rows supplied")
    for (cl in c("verdict", "regulator")) {
        if (!cl %in% colnames(d)) fail(paste0("verdicts table is missing column: ", cl))
    }
    lv <- if ("level" %in% colnames(d)) "level" else "max_level"
    if (!lv %in% colnames(d)) fail("verdicts table needs a level or max_level column")
    v <- as.character(d[["verdict"]])
    level <- as.character(d[[lv]])
    reg <- as.character(d[["regulator"]])
    src <- if ("sources" %in% colnames(d)) as.character(d[["sources"]]) else rep("", nrow(d))
    fam <- if ("family" %in% colnames(d)) as.logical(d[["family"]]) else NULL

    st <- as.character(mechanism_writable(verdict = v, level = level,
                                          regulator = reg, sources = src, family = fam))
    ## Project-layer, deterministic mapping. NOT produced by the upstream
    ## function; documented in USAGE.md so nobody mistakes it for a statistic.
    nxt <- vapply(seq_len(nrow(d)), function(i) {
        switch(v[[i]],
            supported = "Write as a mechanism claim; keep source, level and direction attached.",
            single_source = "State as a hypothesis; obtain a second independent source before claiming a mechanism.",
            absent = "Evidence was looked for and not found; do not report as untested.",
            untested = "Not examined; run an additional collection, do not report as absent.",
            "Inspect the verdict value before using this statement.")
    }, character(1))
    constraint <- ifelse(level == "C" & v == "supported",
                         "C-level evidence must not be written as a regulatory conclusion",
                         "")
    out <- data.frame(regulator = reg, verdict = v, level = level,
                      statement = st, next_action = nxt,
                      constraint = constraint, stringsAsFactors = FALSE)
    p <- write_table(out, "writable_statements.csv")
    emit(tool = "writable", rows = nrow(out),
         verdict_counts = I(as.list(table(v))), table = p, artifacts = I(c(p)))
},

## ---------------------------------------------------------------- C26 ----
## Cheap candidate-ranking gate (ulm association), not a verdict.
discover = {
    need("mechanism_discover")
    d <- read_table(spec$signed_path, "signed file")
    id_type <- as.character(spec$id_type %||% "SYMBOL")
    ids <- as.character(d[[1]])
    vals <- suppressWarnings(as.numeric(d[[2]]))
    if (anyNA(vals)) fail("signed file contains non-numeric statistics")
    if (identical(id_type, "ENTREZID")) {
        map <- suppressWarnings(bitr(ids, fromType = "ENTREZID", toType = "SYMBOL",
                                     OrgDb = as.character(spec$OrgDb)))
        m <- merge(data.frame(ENTREZID = ids, value = vals), map, by = "ENTREZID")
        ids <- as.character(m$SYMBOL)
        vals <- m$value
    }
    signed <- stats::setNames(vals, ids)
    signed <- signed[!is.na(names(signed)) & nzchar(names(signed))]
    signed <- signed[!duplicated(names(signed))]
    if (!length(signed)) fail("no usable gene symbols after ID mapping")

    if (!is.null(spec$network_path)) {
        net <- read_edges(spec$network_path, "network file", c("source", "target"))
        net_source <- "user-supplied edge list"
    } else {
        g <- suppressMessages(mechanism_tfunion(species = "Homo sapiens"))
        gg <- methods::slot(g, "gsid2gene")
        net <- data.frame(source = as.character(gg[[1]]), target = as.character(gg[[2]]),
                          stringsAsFactors = FALSE)
        net_source <- "mechanism_tfunion() built-in GSON"
    }
    if (ncol(net) == 3L) colnames(net)[3] <- "weight"
    res <- suppressMessages(mechanism_discover(
        signed = signed, network = net,
        top = as.integer(spec$top), min_targets = as.integer(spec$min_targets),
        rank_by = as.character(spec$rank_by),
        keep_self_targets = isTRUE(spec$keep_self_targets)))
    df <- as.data.frame(res)
    p <- write_table(df, "driver_candidates.csv")
    emit(tool = "discover", rows = nrow(df), columns = I(colnames(df)),
         signed_genes = length(signed), network_edges = nrow(net),
         network_source = net_source, ranking_is_verdict = FALSE,
         table = p, artifacts = I(c(p)))
},

## ------------------------------------------------------------ C31/C34 ----
## Module-level report: reason -> action, module_size, global_effect_reason.
report = {
    need("mechanism_report")
    p <- normalize_path(spec$pathway_evidence_path)
    if (!file.exists(p)) fail(paste0("pathway_evidence file not found: ", p))
    d <- utils::read.csv(p, stringsAsFactors = FALSE, check.names = FALSE)
    for (cl in c("level", "pathway")) {
        if (!cl %in% colnames(d)) fail(paste0("pathway_evidence table is missing column: ", cl))
    }
    net <- if (!is.null(spec$network_path)) {
        read_edges(spec$network_path, "network file", c("source", "target"))
    } else NULL
    rep <- suppressMessages(mechanism_report(
        d, drivers = if (length(as_chr(spec$drivers))) as_chr(spec$drivers) else NULL,
        network = net, min_overlap = as.numeric(spec$min_overlap),
        global_effect_de = as.numeric(spec$global_effect_de)))
    if (!is.list(rep)) rep <- list(report = as.data.frame(rep))
    paths <- character(0)
    sizes <- list()
    for (nm in names(rep)) {
        part <- rep[[nm]]
        if (is.data.frame(part)) {
            fp <- write_table(part, paste0("report_", nm, ".csv"))
            paths <- c(paths, fp)
            sizes[[nm]] <- nrow(part)
        }
    }
    main <- if ("verdicts" %in% names(rep)) "report_verdicts.csv" else if (length(paths)) basename(paths[[1]]) else ""
    emit(tool = "report", parts = I(sizes), columns_per_part = I(names(rep)),
         main_table = if (nzchar(main)) file.path(outdir, main) else NULL,
         artifacts = I(paths))
},

## ---------------------------------------------------------------- C05 ----
## Multi-layer network enrichment (RWR across layers + layer contribution).
mnse_go = {
    need("mnseGO")
    gl <- ranked_vector(spec$ranked_path)
    layer_paths <- as_chr(spec$network_paths)
    if (length(layer_paths) < 2L) fail("mnse_go needs at least two network layer files")
    layer_names <- as_chr(spec$layer_names)
    if (!length(layer_names)) layer_names <- paste0("layer", seq_along(layer_paths))
    if (length(layer_names) != length(layer_paths)) fail("layer_names must match network_paths")
    networks <- lapply(layer_paths, function(p) read_edges(p, "network layer"))
    names(networks) <- layer_names
    seed_list <- lapply(layer_names, function(n) gl)
    names(seed_list) <- layer_names
    if (!is.null(spec$coupling_path)) {
        cp <- read_table(spec$coupling_path, "coupling file")
        for (cl in c("from_layer", "from_id", "to_layer", "to_id")) {
            if (!cl %in% colnames(cp)) fail(paste0("coupling file is missing column: ", cl))
        }
    } else {
        common <- head(names(gl), min(200L, length(gl)))
        cp <- data.frame(from_layer = layer_names[[1]], from_id = as.character(common),
                         to_layer = layer_names[[2]], to_id = as.character(common),
                         weight = 1, stringsAsFactors = FALSE)
    }
    res <- suppressWarnings(suppressMessages(mnseGO(
        seed_list = seed_list, networks = networks, couplings = cp,
        ont = as.character(spec$ont), OrgDb = as.character(spec$OrgDb),
        keyType = as.character(spec$keyType %||% "ENTREZID"),
        mode = as.character(spec$mode), p = as.numeric(spec$p),
        minGSSize = as.integer(spec$minGSSize), maxGSSize = as.integer(spec$maxGSSize),
        verbose = FALSE, pvalueCutoff = as.numeric(spec$pvalueCutoff),
        nPerm = as.integer(spec$nPerm), seed = as.integer(spec$seed))))
    df <- if (is.null(res)) data.frame(ID = character(), Description = character()) else as.data.frame(res)
    p <- write_table(df, "mnseGO.csv")
    con <- tryCatch(enrichit::get_mnsea_contribution(res, level = "pathway"),
                    error = function(e) NULL)
    artifacts <- c(p)
    if (is.data.frame(con)) artifacts <- c(artifacts, write_table(con, "layer_contribution.csv"))
    emit(tool = "mnse_go", rows = nrow(df), columns = I(colnames(df)),
         layers = I(layer_names), network_edges = sum(vapply(networks, nrow, integer(1))),
         couplings = nrow(cp), seed = as.integer(spec$seed), n_perm = as.integer(spec$nPerm),
         layer_contribution_rows = if (is.data.frame(con)) nrow(con) else 0L,
         table = p, artifacts = I(artifacts))
},

## ---------------------------------------------------------------- C06 ----
## Feature-level multi-omics aggregation (enrichit), with per-layer values kept.
aggregate_omics = {
    p <- normalize_path(spec$matrix_path)
    if (!file.exists(p)) fail(paste0("omics matrix not found: ", p))
    d <- utils::read.csv(p, stringsAsFactors = FALSE, check.names = FALSE)
    if (ncol(d) < 3L) fail("omics matrix needs a feature column plus at least two omics columns")
    vals <- d[, -1, drop = FALSE]
    num <- suppressWarnings(vapply(vals, function(cc) all(!is.na(as.numeric(cc))), logical(1)))
    if (!all(num)) fail("omics matrix has non-numeric values in an omics column")
    m <- as.matrix(vapply(vals, as.numeric, numeric(nrow(d))))
    rownames(m) <- as.character(d[[1]])
    colnames(m) <- colnames(vals)
    agg <- enrichit::aggregate_omics(m, method = as.character(spec$method),
                                     input = as.character(spec$input),
                                     feature_type = as.character(spec$feature_type),
                                     conflict_policy = as.character(spec$conflict_policy))
    out <- data.frame(feature = agg$feature_id, aggregated_score = as.numeric(agg$score),
                      stringsAsFactors = FALSE)
    for (cl in colnames(m)) out[[paste0("layer_", cl)]] <- m[, cl]
    fp <- write_table(out, "omics_aggregated.csv")
    emit(tool = "aggregate_omics", rows = nrow(out), layers = I(colnames(m)),
         method = as.character(spec$method), input = as.character(spec$input),
         conflict_policy = as.character(spec$conflict_policy),
         table = fp, artifacts = I(c(fp)))
},

## ---------------------------------------------------------------- C06 ----
## Pathway-level multi-omics fusion: run ORA per layer, merge pathway scores
## with enrichit::aggregate_enrichment, then classify which omics drove each
## pathway with enrichit::classify_omics_pattern.
aggregate_enrichment = {
    gl <- spec$gene_lists
    if (!is.list(gl) || length(gl) < 2L) fail("gene_lists needs at least two gene lists")
    layer_names <- as_chr(spec$layer_names)
    if (!length(layer_names)) layer_names <- paste0("Omics_", seq_along(gl))
    if (length(layer_names) != length(gl))
        fail("layer_names must match gene_lists in length")
    res_list <- lapply(gl, function(v) {
        gg <- as_chr(v)
        if (!length(gg)) fail("each gene list must contain at least one identifier")
        suppressMessages(enrichGO(gene = gg, OrgDb = as.character(spec$OrgDb),
                                  keyType = as.character(spec$keyType),
                                  ont = as.character(spec$ont),
                                  pvalueCutoff = 1, qvalueCutoff = 1))
    })
    names(res_list) <- layer_names
    merged <- enrichit::aggregate_enrichment(res_list, method = as.character(spec$method))
    mdf <- as.data.frame(merged)
    p1 <- write_table(mdf, "enrichment_merged.csv")
    ## classify_omics_pattern returns an enrichResult S4 object, NOT a
    ## data.frame; coerce explicitly or the pattern table is silently dropped.
    cls <- tryCatch(as.data.frame(enrichit::classify_omics_pattern(
        merged, res_list, p_cutoff = as.numeric(spec$pvalueCutoff))),
        error = function(e) NULL)
    artifacts <- c(p1)
    if (!is.null(cls)) artifacts <- c(artifacts, write_table(cls, "omics_pattern.csv"))
    emit(tool = "aggregate_enrichment", rows = nrow(mdf), columns = I(colnames(mdf)),
         layers = I(layer_names), method = as.character(spec$method),
         pattern_rows = if (!is.null(cls)) nrow(cls) else 0L,
         table = p1, artifacts = I(artifacts))
},

## ---------------------------------------------------------------- C30 ----
## Reproduction gate: does an independent perturbation dataset agree in sign?
reproduction = {
    need("mechanism_reproduction")
    p <- read_table(spec$profiles_path, "profiles file")
    vals <- p[, -1, drop = FALSE]
    num <- suppressWarnings(vapply(vals, as.numeric, numeric(nrow(p))))
    if (anyNA(num)) fail("profiles file has non-numeric values")
    m <- as.matrix(num)
    rownames(m) <- as.character(p[[1]])
    colnames(m) <- colnames(vals)
    mp <- normalize_path(spec$meta_path)
    if (!file.exists(mp)) fail(paste0("meta file not found: ", mp))
    meta <- utils::read.csv(mp, stringsAsFactors = FALSE, check.names = FALSE)
    for (cl in c("dataset", "driver"))
        if (!cl %in% colnames(meta)) fail(paste0("meta is missing column: ", cl))
    pw <- read_table(spec$pathways_path, "pathways file")
    pathways <- split(as.character(pw[[2]]), as.character(pw[[1]]))
    drivers <- as_chr(spec$drivers)
    res <- suppressMessages(mechanism_reproduction(
        profiles = m, meta = meta, pathways = pathways,
        drivers = if (length(drivers)) drivers else NULL,
        min_datasets = as.integer(spec$min_datasets),
        min_biosamples = as.integer(spec$min_biosamples),
        min_genes = as.integer(spec$min_genes),
        max_log2fc = if (is.null(spec$max_log2fc)) NULL else as.numeric(spec$max_log2fc)))
    df <- as.data.frame(res)
    fp <- write_table(df, "reproduction.csv")
    emit(tool = "reproduction", rows = nrow(df), columns = I(colnames(df)),
         datasets = I(colnames(m)), pathways = I(names(pathways)),
         table = fp, artifacts = I(c(fp)))
},

## ---------------------------------------------------------------- C08 ----
## Pull a real STRING PPI network instead of requiring caller-supplied edges.
## Upstream caches the full download in yulab.utils::user_dir().
ppi_network = {
    need("get_ppi_network")
    net <- suppressMessages(get_ppi_network(
        taxID = as.integer(spec$taxID), version = as.character(spec$version),
        score_threshold = as.numeric(spec$score_threshold),
        output = "data.frame"))
    d <- as.data.frame(net)
    if (!ncol(d) || !nrow(d)) fail("STRING returned an empty network")
    colnames(d)[1:2] <- c("from", "to")
    if (!is.null(spec$max_edges)) d <- utils::head(d, as.integer(spec$max_edges))
    fp <- write_table(d, "string_ppi.csv")
    emit(tool = "ppi_network", rows = nrow(d), columns = I(colnames(d)),
         taxID = as.integer(spec$taxID), version = as.character(spec$version),
         score_threshold = as.numeric(spec$score_threshold),
         table = fp, artifacts = I(c(fp)))
},

fail(paste0("unknown action for this module: ", action))
)
