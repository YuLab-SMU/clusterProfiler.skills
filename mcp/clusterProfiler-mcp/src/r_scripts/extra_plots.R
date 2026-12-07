#!/usr/bin/env Rscript
## Additional enrichplot views for an ORA result. The upstream enrichGO() call
## produces the S4 result object; the upstream enrichplot function draws it.
## Mounted only when P2A_EXTRA_PLOTS=1 (does not change the 18 stable tools).

args_all <- commandArgs(trailingOnly = FALSE)
script_dir <- gsub("~+~", " ", dirname(sub("^--file=", "", args_all[grep("^--file=", args_all)])), fixed = TRUE)
source(file.path(script_dir, "cp_common.R"))
activate_runtime()

## Plot-only dependencies (ggupset / ggarchery / newer ggfun) are installed by
## work/install-external-deps.R into an isolated library. Put it first so the
## stable runtime can use it without ever seeing the devel clusterProfiler.
root <- dirname(dirname(script_dir))
extras <- Sys.getenv("P2A_EXTRAS_LIB", unset = "")
if (!nzchar(extras) && !identical(tolower(Sys.getenv("P2A_R_MODE", unset = "")), "user")) {
    extras <- file.path(root, "r-extras", "library")
}
if (nzchar(extras) && dir.exists(extras)) .libPaths(c(extras, .libPaths()))

suppressPackageStartupMessages({
    library(clusterProfiler)
    library(enrichplot)
    library(jsonlite)
    library(ggplot2)
})

cmd <- commandArgs(trailingOnly = TRUE)
action <- cmd[[1]]
spec <- read_json_arg(cmd[[2]])
outdir <- spec$outdir
if (is.null(outdir) || !nzchar(outdir)) fail("outdir is required")
dir.create(outdir, showWarnings = FALSE, recursive = TRUE)

width <- if (is.null(spec$width)) 8 else as.numeric(spec$width)
height <- if (is.null(spec$height)) 6 else as.numeric(spec$height)
dpi <- if (is.null(spec$dpi)) 150 else as.numeric(spec$dpi)

if (grepl("^gsea_", action)) {
    gsea_kind <- sub("^gsea_", "", action)
    gl_path <- normalize_path(spec$geneListFile)
    if (!file.exists(gl_path)) fail(paste0("geneListFile not found: ", gl_path))
    sep <- if (grepl("\\.tsv$|\\.txt$", gl_path, ignore.case = TRUE)) "\t" else ","
    tbl <- utils::read.delim(gl_path, sep = sep, stringsAsFactors = FALSE, check.names = FALSE)
    if (ncol(tbl) < 2L) fail("ranked list file must have two columns: identifier and statistic")
    ids <- as.character(tbl[[1]])
    stats <- suppressWarnings(as.numeric(tbl[[2]]))
    if (anyNA(stats)) fail("ranked list statistic column must be numeric")
    if (anyDuplicated(ids)) fail("ranked list identifiers must be unique")
    ord <- order(stats, decreasing = TRUE)
    gl <- stats[ord]
    names(gl) <- ids[ord]

    seed <- if (is.null(spec$seed)) 0L else as.integer(spec$seed)
    suppressWarnings(RNGkind(kind = "Mersenne-Twister", normal.kind = "Inversion",
                             sample.kind = "Rejection"))
    set.seed(seed)

    res <- gseGO(
        geneList = gl,
        ont = if (is.null(spec$ont)) "BP" else spec$ont,
        OrgDb = if (is.null(spec$OrgDb)) "org.Hs.eg.db" else spec$OrgDb,
        keyType = if (is.null(spec$keyType)) "ENTREZID" else spec$keyType,
        minGSSize = if (is.null(spec$minGSSize)) 10L else as.integer(spec$minGSSize),
        maxGSSize = if (is.null(spec$maxGSSize)) 500L else as.integer(spec$maxGSSize),
        pvalueCutoff = if (is.null(spec$pvalueCutoff)) 0.05 else as.numeric(spec$pvalueCutoff),
        pAdjustMethod = if (is.null(spec$pAdjustMethod)) "BH" else spec$pAdjustMethod,
        verbose = FALSE,
        by = "fgsea",
        seed = FALSE
    )
    df <- res_to_df(res)
    if (is.null(df) || nrow(df) == 0L) fail("the upstream gseGO call returned no terms to plot")
    csv_path <- write_result_table(df, outdir, "gsea_plot_data.csv")

    show_n <- if (is.null(spec$show_n)) 5L else as.integer(spec$show_n)
    req_ids <- as_chr(spec$geneSetIDs)
    if (!is.null(req_ids) && length(req_ids) > 0L) {
        missing_ids <- setdiff(req_ids, df$ID)
        if (length(missing_ids) > 0L) {
            fail(paste0("requested gene_set_ids not found in GSEA result: ",
                        paste(missing_ids, collapse = ", ")))
        }
        chosen_ids <- req_ids
    } else {
        k <- if (identical(gsea_kind, "gseaplot2")) min(show_n, 3L, nrow(df))
             else if (identical(gsea_kind, "gsearank")) 1L
             else min(show_n, nrow(df))
        chosen_ids <- as.character(df$ID[seq_len(k)])
    }

    p <- switch(gsea_kind,
        gseaplot2 = enrichplot::gseaplot2(res, geneSetID = chosen_ids, pvalue_table = FALSE),
        ridgeplot = enrichplot::ridgeplot(
            res,
            showCategory = if (!is.null(req_ids) && length(req_ids) > 0L) chosen_ids else as.numeric(min(show_n, nrow(df)))
        ),
        gsearank  = enrichplot::gsearank(res, geneSetID = chosen_ids[[1]],
                                         title = df$Description[match(chosen_ids[[1]], df$ID)]),
        dotplot   = enrichplot::dotplot(res, showCategory = as.numeric(min(show_n, nrow(df)))),
        fail(paste0("unknown GSEA plot view: ", gsea_kind))
    )

    png_path <- file.path(outdir, paste0("gsea_", gsea_kind, ".png"))
    grDevices::png(filename = png_path, width = width, height = height,
                   units = "in", res = dpi, bg = "white")
    tryCatch({
        print(p)
    }, finally = {
        grDevices::dev.off()
    })
    if (!file.exists(png_path) || file.info(png_path)$size == 0L) {
        fail("GSEA plot file was not created")
    }

    emit(tool = action, kind = gsea_kind, seed = seed, rows = nrow(df),
         terms_plotted = length(chosen_ids), plotted_ids = I(chosen_ids),
         artifact = png_path, data_artifact = csv_path,
         width = width, height = height, dpi = dpi)
    quit(save = "no", status = 0L)
}

genes <- as_chr(spec$gene)
if (length(genes) < 1L) fail("gene must contain at least one identifier")

res <- enrichGO(
    gene = genes,
    OrgDb = if (is.null(spec$OrgDb)) "org.Hs.eg.db" else spec$OrgDb,
    keyType = if (is.null(spec$keyType)) "ENTREZID" else spec$keyType,
    ont = if (is.null(spec$ont)) "BP" else spec$ont,
    pvalueCutoff = if (is.null(spec$pvalueCutoff)) 0.05 else as.numeric(spec$pvalueCutoff),
    pAdjustMethod = if (is.null(spec$pAdjustMethod)) "BH" else spec$pAdjustMethod,
    qvalueCutoff = if (is.null(spec$qvalueCutoff)) 0.2 else as.numeric(spec$qvalueCutoff),
    minGSSize = if (is.null(spec$minGSSize)) 10L else as.integer(spec$minGSSize),
    maxGSSize = if (is.null(spec$maxGSSize)) 500L else as.integer(spec$maxGSSize)
)
df <- res_to_df(res)
if (is.null(df) || nrow(df) == 0L) fail("the upstream analysis returned no terms to plot")
csv_path <- write_result_table(df, outdir, "plot_data.csv")

show_n <- if (is.null(spec$show_n)) 20L else as.integer(spec$show_n)

## Semantic-similarity based views need a precomputed term-similarity matrix.
needs_sim <- action %in% c("emapplot", "treeplot", "cnetplot")
res_plot <- if (needs_sim) enrichplot::pairwise_termsim(res) else res

## Missing optional packages (ggupset / ggarchery / a newer ggfun) surface as
## an upstream error with a clear message; we never fake a plot.
p <- switch(action,
    dotplot   = enrichplot::dotplot(res_plot, showCategory = show_n),
    barplot   = barplot(res_plot, showCategory = show_n),
    heatplot  = enrichplot::heatplot(res_plot, showCategory = show_n),
    treeplot  = enrichplot::treeplot(res_plot, showCategory = show_n),
    emapplot  = enrichplot::emapplot(res_plot, showCategory = show_n),
    cnetplot  = enrichplot::cnetplot(res_plot, showCategory = show_n),
    upsetplot = enrichplot::upsetplot(res_plot, n = show_n),
    goplot    = enrichplot::goplot(res_plot),
    fail(paste0("unknown plot view: ", action))
)

png_path <- file.path(outdir, paste0(action, ".png"))
ggplot2::ggsave(png_path, plot = p, width = width, height = height,
                dpi = dpi, bg = "white")
if (!file.exists(png_path)) fail("plot file was not created")

emit(tool = action, kind = action, rows = nrow(df),
     terms_plotted = min(show_n, nrow(df)),
     artifact = png_path, data_artifact = csv_path,
     width = width, height = height, dpi = dpi)
