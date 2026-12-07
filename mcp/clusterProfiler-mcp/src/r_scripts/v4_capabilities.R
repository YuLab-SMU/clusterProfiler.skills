#!/usr/bin/env Rscript
## v3-deck round-4 dispatcher: design-aware ranking, unified GSON objects,
## microbiome/metabolome sources, mechgraph, semantic modules, multi-agent
## interpretation, ACP external-agent control and orchestration.
##
## Guarded by P2A_V4=1. It uses the devel clusterProfiler runtime plus the
## THIRD isolated library r-extra3 (MicrobiomeProfiler / aisdk.acp). It never
## puts r-extra2 on .libPaths(): DOSE 4.7.4 there removed `geneID`, which
## clusterProfiler 4.21.6 still imports.

args_all <- commandArgs(trailingOnly = FALSE)
script_dir <- gsub("~+~", " ", dirname(sub("^--file=", "", args_all[grep("^--file=", args_all)])), fixed = TRUE)
source(file.path(script_dir, "cp_common.R"))
activate_runtime()

root <- dirname(dirname(script_dir))
extra3 <- Sys.getenv("P2A_EXTRA3_LIB", unset = "")
if (!nzchar(extra3) && !identical(tolower(Sys.getenv("P2A_R_MODE", unset = "")), "user")) {
    extra3 <- file.path(root, "r-extra3/library")
}
if (nzchar(extra3) && dir.exists(extra3)) .libPaths(c(extra3, .libPaths()))

`%||%` <- function(a, b) if (is.null(a)) b else a

suppressPackageStartupMessages({
    library(clusterProfiler)
    library(enrichit)
    library(gson)
    library(jsonlite)
})

cmd <- commandArgs(trailingOnly = TRUE)
action <- cmd[[1]]
spec <- read_json_arg(cmd[[2]])
outdir <- spec$outdir
if (is.null(outdir) || !nzchar(outdir)) fail("outdir is required")
dir.create(outdir, showWarnings = FALSE, recursive = TRUE)

need_pkg <- function(p) {
    if (!requireNamespace(p, quietly = TRUE))
        fail(paste0("required package not installed: ", p))
}
wt <- function(df, name) {
    p <- file.path(outdir, name)
    utils::write.csv(df, p, row.names = FALSE)
    p
}
wt_tsv <- function(df, name) {
    p <- file.path(outdir, name)
    utils::write.table(df, p, sep = "\t", quote = FALSE, row.names = FALSE)
    p
}
read_any <- function(path, label, sep = NULL) {
    p <- normalize_path(path)
    if (!file.exists(p)) fail(paste0(label, " not found: ", p))
    if (is.null(sep)) sep <- if (grepl("\\.tsv$|\\.txt$", p, ignore.case = TRUE)) "\t" else ","
    utils::read.delim(p, sep = sep, stringsAsFactors = FALSE, check.names = FALSE)
}

## MicrobiomeProfiler 1.19.2 ships ten standard GSON objects in sysdata.rda.
## They are the exact KO / COG / eggNOG / Module / HMDB / SMPDB / BugSigDB
## style sets named on v3 slide 9, and can be consumed by the same
## `gson + enrichit` engine as GO/KEGG (v3 slide 9, bottom half).
MP_SETS <- list(
    ko = "ko_gson", ec = "ec_gson",
    cog_category = "cog_category", cog_pathway = "cog_pathway",
    module_ko = "module_gson.KO", module_ec = "module_gson.ec",
    hmdb = "hmdb_gson", smpdb = "smpdb_gson",
    cpd = "cpd_gson", disbiome = "disbiome_data2"
)
mp_gson <- function(key) {
    need_pkg("MicrobiomeProfiler")
    nm <- MP_SETS[[as.character(key)]]
    if (is.null(nm)) fail(paste0("unknown microbiome set '", key,
                                 "'; available: ", paste(names(MP_SETS), collapse = ", ")))
    ns <- asNamespace("MicrobiomeProfiler")
    if (!exists(nm, where = ns, inherits = FALSE))
        fail(paste0("MicrobiomeProfiler does not carry ", nm))
    get(nm, envir = ns)
}
gson_edges <- function(g) methods::slot(g, "gsid2gene")
gson_names <- function(g) {
    n <- methods::slot(g, "gsid2name")
    if (is.null(n) || !nrow(n))
        n <- data.frame(gsid = unique(gson_edges(g)$gsid),
                        name = unique(gson_edges(g)$gsid), stringsAsFactors = FALSE)
    n
}
res_df <- function(r) {
    if (is.null(r)) return(data.frame())
    d <- tryCatch(as.data.frame(r), error = function(e) data.frame())
    d
}

switch(action,

## ------------------------------------------------------------------ C03 ----
## v3 slide 6: dsea() = counts + design -> VST -> contrast coefficient ->
## ranked list -> GSEA. Upstream 4.21.6 still does not export dsea(), so this
## is an explicitly labelled equivalent built on DESeq2::vst + limma::lmFit.
## The important, testable claim is that changing the design changes the
## ranking itself (naive ~treatment vs ~patient+treatment).
design_ranked = {
    need_pkg("DESeq2"); need_pkg("limma")
    cnt <- utils::read.csv(normalize_path(spec$counts_path), row.names = 1,
                           check.names = FALSE)
    meta <- read_any(spec$meta_path, "sample metadata")
    if (!"sample" %in% colnames(meta)) fail("metadata needs a 'sample' column")
    samples <- intersect(colnames(cnt), as.character(meta$sample))
    if (length(samples) < 3L) fail("need at least 3 samples shared by counts and metadata")
    cnt <- cnt[, samples, drop = FALSE]
    meta <- meta[match(samples, as.character(meta$sample)), , drop = FALSE]
    rownames(meta) <- as.character(meta$sample)
    cnt <- round(as.matrix(cnt))
    storage.mode(cnt) <- "integer"
    form <- tryCatch(stats::as.formula(as.character(spec$design)),
                     error = function(e) fail(paste0("invalid design formula: ", conditionMessage(e))))
    dm <- stats::model.matrix(form, data = meta)
    if (ncol(dm) < 2L) fail("design must contain at least one coefficient beyond the intercept")

    ## VST: blind=TRUE deliberately ignores the design, so the transformation
    ## is identical across the two designs being compared.
    vst_fallback <- FALSE
    mat <- tryCatch({
        dds <- DESeq2::DESeqDataSetFromMatrix(countData = cnt, colData = meta, design = ~1)
        tryCatch(SummarizedExperiment::assay(DESeq2::vst(dds, blind = TRUE)),
                 error = function(e) {
                     ## vst() refuses matrices smaller than `nsub` and asks for
                     ## the direct transformation instead. Honour that rather
                     ## than silently downgrading to log2.
                     d2 <- DESeq2::estimateSizeFactors(dds)
                     SummarizedExperiment::assay(
                         DESeq2::varianceStabilizingTransformation(d2, blind = TRUE))
                 })
    }, error = function(e) {
        vst_fallback <<- TRUE
        log2(cnt + 1)
    })
    rownames(mat) <- rownames(cnt)

    ctr <- as.character(unlist(spec$contrast))
    method <- as.character(spec$method %||% "limma")
    score_by <- as.character(spec$score_by %||% "t")

    if (identical(method, "deseq2")) {
        dds <- DESeq2::DESeqDataSetFromMatrix(countData = cnt, colData = meta, design = form)
        dds <- DESeq2::DESeq(dds, quiet = TRUE)
        rs <- as.data.frame(DESeq2::results(dds, contrast = ctr))
        coeff <- data.frame(gene = rownames(rs), logFC = rs$log2FoldChange,
                            t = rs$stat, P.Value = rs$pvalue,
                            adj.P.Val = rs$padj, stringsAsFactors = FALSE)
        coeff$logFC[is.na(coeff$logFC)] <- 0
        coeff$t[is.na(coeff$t)] <- 0
    } else {
        fit <- limma::lmFit(mat, dm)
        cv <- stats::setNames(rep(0, ncol(dm)), colnames(dm))
        if (length(ctr) >= 3L) {
            a <- paste0(ctr[1], ctr[2]); b <- paste0(ctr[1], ctr[3])
            ia <- match(a, colnames(dm)); ib <- match(b, colnames(dm))
            if (!is.na(ia)) cv[ia] <- 1
            if (!is.na(ib)) cv[ib] <- -1
            if (is.na(ia) && is.na(ib))
                fail(paste0("contrast levels not found in design matrix columns: ",
                            paste(colnames(dm), collapse = ", ")))
        } else if (length(ctr) == 1L) {
            i <- match(ctr[1], colnames(dm))
            if (is.na(i)) fail(paste0("coefficient '", ctr[1], "' not in design matrix"))
            cv[i] <- 1
        } else fail("contrast must be c(variable, numerator, denominator) or one coefficient name")
        ## A confounded design (e.g. every DPN sample comes from the same
        ## patients) produces NA coefficients. Zero those columns out and
        ## fail loudly if the requested contrast is then unestimable.
        estimable <- colSums(!is.na(fit$coefficients)) > 0
        cv[!estimable] <- 0
        if (all(cv == 0))
            fail("contrast is not estimable under this design; check whether design terms are confounded")
        cf <- limma::contrasts.fit(fit, cv)
        ef <- limma::eBayes(cf)
        tt <- limma::topTable(ef, number = Inf, sort.by = "none", adjust.method = "BH")
        coeff <- data.frame(gene = rownames(tt), logFC = tt$logFC,
                            t = tt$t, P.Value = tt$P.Value,
                            adj.P.Val = tt$adj.P.Val, stringsAsFactors = FALSE)
    }
    sc <- if (score_by %in% colnames(coeff)) coeff[[score_by]] else coeff$t
    sc[is.na(sc)] <- 0
    ranked <- data.frame(gene = as.character(coeff$gene), score = as.numeric(sc),
                         stringsAsFactors = FALSE)
    ranked <- ranked[order(-ranked$score), ]
    p1 <- wt(ranked, "design_ranked.csv")
    p2 <- wt(coeff, "contrast_coefficients.csv")
    p3 <- wt(data.frame(sample = rownames(dm), dm, row.names = NULL, check.names = FALSE),
             "design_matrix.csv")
    arts <- c(p1, p2, p3)

    gsea_rows <- 0L
    gsea_note <- "no gene sets supplied; feed design_ranked.csv to gse_go/gse_kegg"
    if (!is.null(spec$gene_sets_path)) {
        t2g <- read_any(spec$gene_sets_path, "TERM2GENE")
        if (ncol(t2g) < 2L) fail("TERM2GENE needs at least two columns")
        colnames(t2g)[1:2] <- c("term", "gene")
        gl <- stats::setNames(ranked$score, ranked$gene)
        gr <- tryCatch(suppressWarnings(suppressMessages(clusterProfiler::GSEA(
            gl, TERM2GENE = t2g[, 1:2], pvalueCutoff = 1,
            minGSSize = 1, maxGSSize = 500,
            nPerm = as.integer(spec$n_perm %||% 100), seed = TRUE, verbose = FALSE))),
            error = function(e) { gsea_note <<- paste0("GSEA failed: ", conditionMessage(e)); NULL })
        gd <- res_df(gr)
        gsea_rows <- nrow(gd)
        if (nrow(gd)) arts <- c(arts, wt(gd, "design_gsea.csv")) else
            gsea_note <- "GSEA returned no rows with the supplied gene sets"
    }
    emit(tool = "design_ranked", rows = nrow(ranked), columns = I(colnames(ranked)),
         method = method, score_by = score_by, score_column = score_by,
         design = as.character(spec$design), contrast = I(ctr),
         n_samples = length(samples), n_genes = nrow(ranked),
         vst = if (vst_fallback) "log2(count+1) fallback" else "DESeq2::vst(blind=TRUE)",
         top_up = I(utils::head(ranked$gene, 10)),
         top_down = I(utils::tail(ranked$gene, 10)),
         gsea_rows = gsea_rows, gsea_note = gsea_note,
         upstream_dsea_exported = exists("dsea", where = asNamespace("clusterProfiler"), inherits = FALSE),
         table = p1, artifacts = I(arts))
},

## --------------------------------------------------------------- C07/C43 ----
## Enumerate every interchangeable gene-set source actually available here.
gson_sources = {
    rows <- list()
    if (requireNamespace("MicrobiomeProfiler", quietly = TRUE)) {
        for (key in names(MP_SETS)) {
            g <- tryCatch(mp_gson(key), error = function(e) NULL)
            if (is.null(g)) next
            ed <- gson_edges(g)
            rows[[length(rows) + 1L]] <- data.frame(
                source = "MicrobiomeProfiler", key = key,
                object = MP_SETS[[key]], n_edges = nrow(ed),
                n_sets = length(unique(ed$gsid)),
                gsname = paste(methods::slot(g, "gsname"), collapse = "/"),
                species = paste(methods::slot(g, "species"), collapse = "/"),
                keytype = paste(methods::slot(g, "keytype"), collapse = "/"),
                stringsAsFactors = FALSE)
        }
    }
    if (requireNamespace("msigdbr", quietly = TRUE)) {
        cc <- tryCatch(msigdbr::msigdbr_collections(), error = function(e) NULL)
        if (!is.null(cc)) {
            cc <- utils::head(cc, 25)
            rows[[length(rows) + 1L]] <- data.frame(
                source = "msigdbr", key = paste0(cc$gs_collection, ":", cc$gs_subcollection),
                object = "local MSigDB 2026.1.Hs", n_edges = NA_integer_,
                n_sets = as.integer(cc$num_genesets),
                gsname = as.character(cc$gs_collection_name),
                species = "Homo sapiens", keytype = "SYMBOL", stringsAsFactors = FALSE)
        }
    }
    if (!length(rows)) fail("no gene-set sources available")
    d <- do.call(rbind, rows)
    p <- wt(d, "gene_set_sources.csv")
    emit(tool = "gson_sources", rows = nrow(d), columns = I(colnames(d)),
         n_microbiome = sum(d$source == "MicrobiomeProfiler"),
         n_msigdb = sum(d$source == "msigdbr"),
         table = p, artifacts = I(c(p)))
},

## Build a real, serialised GSON object (not just a two-column table) and
## verify it round-trips through gson::read.gson().
gson_build = {
    src <- as.character(spec$source %||% "microbiome")
    name <- as.character(spec$name %||% paste0("sets_", src))
    if (identical(src, "microbiome")) {
        g <- mp_gson(spec$dataset %||% "ko")
    } else if (identical(src, "gmt")) {
        if (is.null(spec$path)) fail("gmt source needs 'path'")
        g <- gson::read.gmt(normalize_path(spec$path))
    } else if (identical(src, "msigdb")) {
        need_pkg("msigdbr")
        m <- msigdbr::msigdbr(species = as.character(spec$species %||% "Homo sapiens"),
                              collection = as.character(spec$collection %||% "H"),
                              subcollection = spec$subcollection)
        if (is.null(m) || !nrow(m)) fail("msigdbr returned no sets for this collection")
        gc <- intersect(c("gs_id", "gene_symbol"), colnames(m))
        if (length(gc) < 2L) fail(paste0("unexpected msigdbr columns: ", paste(colnames(m), collapse = ",")))
        e <- data.frame(gsid = as.character(m$gs_id), gene = as.character(m$gene_symbol),
                        stringsAsFactors = FALSE)
        nm <- if ("gs_name" %in% colnames(m)) unique(data.frame(
            gsid = as.character(m$gs_id), name = as.character(m$gs_name),
            stringsAsFactors = FALSE)) else NULL
        g <- gson::gson(gsid2gene = e, gsid2name = nm,
                        species = as.character(spec$species %||% "Homo sapiens"),
                        gsname = paste0("MSigDB ", as.character(spec$collection %||% "H")),
                        keytype = "SYMBOL")
    } else if (identical(src, "term2gene")) {
        if (is.null(spec$path)) fail("term2gene source needs 'path'")
        d <- read_any(spec$path, "TERM2GENE")
        if (ncol(d) < 2L) fail("TERM2GENE needs at least two columns")
        colnames(d)[1:2] <- c("gsid", "gene")
        nm <- if (ncol(d) >= 3L) unique(data.frame(
            gsid = as.character(d$gsid), name = as.character(d[[3]]),
            stringsAsFactors = FALSE)) else NULL
        g <- gson::gson(gsid2gene = d[, 1:2], gsid2name = nm,
                        species = as.character(spec$species %||% "unknown"),
                        gsname = as.character(spec$gsname %||% name),
                        keytype = as.character(spec$keytype %||% "UNKNOWN"))
    } else fail(paste0("unknown gson source: ", src))

    e <- gson_edges(g); n <- gson_names(g)
    pg <- file.path(outdir, paste0(name, ".gson"))
    pr <- file.path(outdir, paste0(name, ".rds"))
    gson::write.gson(g, pg)
    saveRDS(g, pr)
    p1 <- wt_tsv(e, paste0(name, "_TERM2GENE.tsv"))
    p2 <- wt_tsv(n, paste0(name, "_TERM2NAME.tsv"))
    back <- tryCatch(gson::read.gson(pg), error = function(e) NULL)
    roundtrip <- if (is.null(back)) FALSE else nrow(gson_edges(back)) == nrow(e)
    if (!roundtrip) fail("GSON round-trip verification failed")
    emit(tool = "gson_build", rows = nrow(e), columns = I(colnames(e)),
         source = src, dataset = as.character(spec$dataset %||% spec$collection %||% ""),
         n_sets = length(unique(e$gsid)), object_class = paste(class(g), collapse = "/"),
         gsname = paste(methods::slot(g, "gsname"), collapse = "/"),
         species = paste(methods::slot(g, "species"), collapse = "/"),
         gson_file = pg, rds_file = pr, roundtrip_verified = TRUE,
         table = p1, artifacts = I(c(pg, pr, p1, p2)))
},

## ORA / GSEA against any MicrobiomeProfiler GSON through the SAME
## enrichit engine used by GO/KEGG (v3 slide 9: "同一套引擎：gson + enrichit").
enrich_microbiome = {
    key <- as.character(spec$dataset %||% "ko")
    g <- mp_gson(key)
    mode <- as.character(spec$mode %||% "ora")
    if (identical(mode, "ora")) {
        genes <- if (!is.null(spec$genes_path)) {
            d <- read_any(spec$genes_path, "gene list")
            as.character(d[[1]])
        } else as.character(unlist(spec$genes))
        if (!length(genes)) fail("no genes supplied for ORA")
        r <- enrichit::ora_gson(genes, gson = g,
                                pvalueCutoff = as.numeric(spec$pvalue_cutoff %||% 1),
                                qvalueCutoff = as.numeric(spec$qvalue_cutoff %||% 1),
                                minGSSize = as.integer(spec$min_gssize %||% 1),
                                maxGSSize = as.integer(spec$max_gssize %||% 500))
    } else {
        if (is.null(spec$ranked_path)) fail("gsea mode needs 'ranked_path'")
        rl <- read_ranked_list(normalize_path(spec$ranked_path))
        r <- enrichit::gsea_gson(rl, gson = g,
                                 pvalueCutoff = as.numeric(spec$pvalue_cutoff %||% 1),
                                 minGSSize = as.integer(spec$min_gssize %||% 1),
                                 maxGSSize = as.integer(spec$max_gssize %||% 500),
                                 nPerm = as.integer(spec$n_perm %||% 100), seed = TRUE)
    }
    d <- res_df(r)
    p <- wt(d, paste0("enrich_", key, "_", mode, ".csv"))
    pg <- file.path(outdir, paste0(key, ".gson"))
    gson::write.gson(g, pg)
    emit(tool = "enrich_microbiome", rows = nrow(d), columns = I(colnames(d)),
         dataset = key, gson_object = MP_SETS[[key]], mode = mode,
         engine = "enrichit", n_sets = length(unique(gson_edges(g)$gsid)),
         table = p, artifacts = I(c(p, pg)))
},

## ------------------------------------------------------------------ C00 ----
## mechgraph is the tenth package in v3 slide 1. Build a validated mechanism
## graph object from an edge list and expose its node/edge views.
mechgraph_build = {
    need_pkg("mechgraph")
    e <- read_any(spec$edges_path, "edge list")
    if (ncol(e) < 2L) fail("edge list needs at least two columns")
    colnames(e)[1:2] <- c("from", "to")
    e$from <- as.character(e$from); e$to <- as.character(e$to)
    if (!"type" %in% colnames(e)) e$type <- "interacts_with"
    g <- tryCatch(mechgraph::mg_from_edges(edges = e), error = function(err) {
        ## Fall back to the explicit constructor chain when the convenience
        ## wrapper changes its column contract.
        nd <- data.frame(name = unique(c(e$from, e$to)), stringsAsFactors = FALSE)
        tryCatch(mechgraph::mg_from_edges(edges = e, nodes = nd),
                 error = function(e2) fail(paste0("mg_from_edges failed: ", conditionMessage(e2))))
    })
    valid <- tryCatch(mechgraph::mg_validate(g), error = function(e) conditionMessage(e))
    nodes <- tryCatch(as.data.frame(mechgraph::mg_nodes(g)), error = function(e) data.frame())
    edges <- tryCatch(as.data.frame(mechgraph::mg_edges(g)), error = function(e) e)
    if (!is.data.frame(edges)) edges <- e
    p1 <- wt(nodes, "mechgraph_nodes.csv")
    p2 <- wt(edges, "mechgraph_edges.csv")
    meta <- tryCatch(mechgraph::mg_metadata(g), error = function(e) NULL)
    p3 <- wt(data.frame(field = c("input_edges", "output_nodes", "output_edges", "valid", "sources"),
                        value = c(nrow(e), nrow(nodes), nrow(edges), as.character(valid)[1],
                                  paste(tryCatch(mechgraph::mg_sources(g), error = function(e) ""), collapse = ",")),
                        stringsAsFactors = FALSE), "mechgraph_metadata.csv")
    emit(tool = "mechgraph_build", rows = nrow(edges), columns = I(colnames(edges)),
         n_nodes = nrow(nodes), n_edges = nrow(edges),
         object_class = paste(class(g), collapse = "/"),
         validation = as.character(valid)[1],
         table = p2, artifacts = I(c(p1, p2, p3)))
},

## v3 slide 10, second use of the similarity matrix: group terms into
## modules and treat each module as ONE conclusion (not just compress them).
semantic_modules = {
    need_pkg("GOSemSim"); need_pkg("org.Hs.eg.db")
    d <- read_any(spec$pathways_path, "enrichment table")
    idcol <- intersect(c("ID", "ID.x", "term"), colnames(d))[1]
    if (is.na(idcol)) fail("enrichment table needs an ID column")
    ids <- as.character(unique(d[[idcol]]))
    maxn <- as.integer(spec$max_terms %||% 15)
    ids <- utils::head(ids[grepl("^GO:", ids)], maxn)
    if (length(ids) < 2L) fail("need at least two GO IDs for module detection")
    sem <- GOSemSim::godata("org.Hs.eg.db", ont = as.character(spec$ont %||% "BP"),
                            computeIC = FALSE)
    measure <- as.character(spec$measure %||% "Wang")
    m <- matrix(1, nrow = length(ids), ncol = length(ids), dimnames = list(ids, ids))
    for (i in seq_along(ids)) for (j in seq_len(i - 1L)) {
        v <- tryCatch(as.numeric(GOSemSim::termSim(ids[i], ids[j], semData = sem, method = measure)),
                      error = function(e) 0)
        if (length(v) && !is.na(v[1])) m[i, j] <- m[j, i] <- v[1]
    }
    hc <- stats::hclust(stats::as.dist(1 - m), method = "average")
    grp <- stats::cutree(hc, h = 1 - as.numeric(spec$threshold %||% 0.7))
    pcol <- intersect(c("p.adjust", "pvalue", "P.Value"), colnames(d))[1]
    dsc <- intersect(c("Description", "name", "term_name"), colnames(d))[1]
    mods <- lapply(sort(unique(grp)), function(k) {
        mem <- names(grp)[grp == k]
        sub <- d[match(mem, d[[idcol]]), , drop = FALSE]
        rep <- if (!is.na(pcol)) as.character(sub[[idcol]][which.min(as.numeric(sub[[pcol]]))]) else mem[1]
        repname <- if (!is.na(dsc) && rep %in% as.character(sub[[idcol]]))
            as.character(sub[[dsc]][match(rep, sub[[idcol]])]) else rep
        gcol <- intersect(c("geneID", "gene", "genes"), colnames(sub))[1]
        shared <- 0L
        if (!is.na(gcol)) {
            gs <- lapply(as.character(sub[[gcol]]), function(s) strsplit(s, "/")[[1]])
            if (length(gs) > 1L) shared <- length(Reduce(intersect, gs))
        }
        data.frame(module = paste0("M", k), size = length(mem),
                   representative = rep, representative_term = repname,
                   members = paste(mem, collapse = ";"),
                   shared_genes = shared, stringsAsFactors = FALSE)
    })
    out <- do.call(rbind, mods)
    p1 <- wt(out, "semantic_modules.csv")
    p2 <- wt(data.frame(go_id = rownames(m), m, check.names = FALSE, row.names = NULL),
             "semantic_similarity.csv")
    emit(tool = "semantic_modules", rows = nrow(out), columns = I(colnames(out)),
         n_terms = length(ids), n_modules = nrow(out), measure = measure,
         threshold = as.numeric(spec$threshold %||% 0.7),
         table = p1, artifacts = I(c(p1, p2)))
},

## ------------------------------------------------------------------ C24 ----
## The three multi-agent interpretation forms exported by 4.21.6. The LLM
## provider is registered exactly as in devel_interpret.R. A structured-object
## rejection is reported, never disguised as model output.
interpret_multi_agent = {
    need_pkg("aisdk"); need_pkg("httr")
    p <- normalize_path(spec$pathways_path)
    if (!file.exists(p)) fail(paste0("enrichment table not found: ", p))
    df <- utils::read.csv(p, stringsAsFactors = FALSE, check.names = FALSE)
    if (!nrow(df)) fail("enrichment table has no rows")

    cfg_path <- normalize_path(path.expand(
        Sys.getenv("P2A_LLM_CONFIG", unset = "~/.config/magpie/providers.json")))
    if (!file.exists(cfg_path)) fail(paste0("LLM provider config not found: ", cfg_path))
    cfg <- jsonlite::fromJSON(cfg_path, simplifyVector = FALSE)
    row <- NULL
    for (q in cfg$providers) if (identical(q$id, "westlakehpc")) { row <- q; break }
    if (is.null(row)) fail("westlakehpc provider not found in config")
    key <- as.character(row$key %||% "")
    base <- as.character(row$responses %||% row$chat %||% row$base_url %||% "")
    if (!nzchar(key) || !nzchar(base)) fail("LLM key or base URL missing")
    httr::set_config(httr::config(ssl_verifypeer = 0, ssl_verifyhost = 0))
    httr::set_config(httr::timeout(as.numeric(spec$request_timeout %||% 180)))
    pr <- aisdk::create_custom_provider("westlakehpc", base, api_key = key,
                                        api_format = "chat_completions")
    aisdk::register_provider("westlakehpc", function() pr)
    model <- "westlakehpc:glm-5.3-flash"
    aisdk::set_model(model)

    mode <- as.character(spec$mode %||% "agent")
    ctx <- as.character(spec$context %||% "")
    npath <- as.integer(spec$n_pathways %||% 3)
    assertions <- as.character(unlist(spec$assertions))
    err <- NULL
    res <- tryCatch(suppressWarnings(suppressMessages({
        if (identical(mode, "dialogue")) {
            clusterProfiler::interpret_dialogue(df, context = ctx, model = model,
                                               assertions = assertions,
                                               max_turns = as.integer(spec$max_turns %||% 2))
        } else if (identical(mode, "hierarchical")) {
            clusterProfiler::interpret_hierarchical(
                x_minor = df, x_major = df, mapping = NULL, model = model,
                n_pathways = npath, reduce = FALSE)
        } else {
            clusterProfiler::interpret_agent(df, context = ctx, model = model,
                                            n_pathways = npath, reduce = FALSE,
                                            review = FALSE,
                                            max_tokens = 2048L, temperature = 0.2)
        }
    })), error = function(e) { err <<- conditionMessage(e); NULL })

    vals <- if (is.null(res)) list() else {
        z <- tryCatch(unclass(res), error = function(e) list())
        if (!is.list(z)) list(value = as.character(z)[1]) else z
    }
    ## interpret_agent can attach an igraph PPI object. jsonlite has no
    ## asJSON method for it, so flatten every field to a bounded string
    ## and keep a class tag for non-atomic objects instead of failing.
    flatten <- function(v) {
        if (is.null(v)) return("")
        if (is.atomic(v) && !is.object(v))
            return(paste(substr(as.character(v)[seq_len(min(3, length(v)))], 1, 900),
                         collapse = " | "))
        tryCatch(paste(substr(as.character(v)[seq_len(min(3, length(v)))], 1, 900),
                       collapse = " | "),
                 error = function(e) paste0("<", paste(class(v), collapse = "/"), ">"))
    }
    vals_chr <- lapply(vals, flatten)
    fields <- names(vals_chr)
    if (!length(fields)) fields <- character(0)
    out <- data.frame(
        agent = mode, field = c(fields, "endpoint_error"),
        value = c(unlist(unname(vals_chr), use.names = FALSE),
                  if (is.null(err)) "" else substr(err, 1, 600)),
        stringsAsFactors = FALSE)
    p1 <- wt(out, paste0("multi_agent_", mode, ".csv"))
    pj <- file.path(outdir, paste0("multi_agent_", mode, ".json"))
    writeLines(jsonlite::toJSON(list(mode = mode, model = model,
                                     n_pathways = npath, assertions = I(assertions),
                                     llm_unavailable = is.null(res),
                                     error = if (is.null(err)) NULL else err,
                                     result = vals_chr),
                                auto_unbox = TRUE, null = "null"), pj)
    ## Deterministic per-agent input contract, always present.
    contract <- data.frame(
        mode = c("agent", "dialogue", "hierarchical"),
        upstream_function = c("interpret_agent", "interpret_dialogue", "interpret_hierarchical"),
        required_input = c("enrichment table + context", "enrichment table + assertions",
                           "x_minor + x_major + mapping"),
        exported_by_4_21_6 = vapply(c("interpret_agent", "interpret_dialogue",
                                      "interpret_hierarchical"), function(f)
            exists(f, where = asNamespace("clusterProfiler"), inherits = FALSE), logical(1)),
        stringsAsFactors = FALSE)
    p2 <- wt(contract, "multi_agent_contract.csv")
    emit(tool = "interpret_multi_agent", rows = nrow(out), columns = I(colnames(out)),
         mode = mode, model = model, n_pathways = npath,
         llm_unavailable = is.null(res) || identical(res, NULL),
         llm_error = if (is.null(err)) "" else substr(err, 1, 400),
         structured_fields = I(fields), schema = if (is.null(res)) "deterministic_contract" else "upstream",
         table = p1, artifacts = I(c(p1, p2, pj)))
},

## ------------------------------------------------------------------ C44 ----
## R as controller: the aisdk.acp adapter registry, launch commands,
## compatibility notes, bridge tools and R-side limits.
acp_capabilities = {
    need_pkg("aisdk.acp")
    ads <- aisdk.acp::acp_adapters()
    rows <- lapply(names(ads), function(nm) {
        a <- ads[[nm]]
        cmd <- tryCatch(paste(as.character(aisdk.acp::acp_adapter_command(nm)), collapse = " "),
                        error = function(e) paste0("ERR: ", conditionMessage(e)))
        cli <- unname(Sys.which(nm))
        data.frame(agent = nm, description = as.character(a$description %||% ""),
                   command = cmd, env_key = as.character(a$env_key %||% ""),
                   cli_on_path = nzchar(cli) && cli != "", cli_path = cli,
                   notes = substr(as.character(a$notes %||% ""), 1, 240),
                   stringsAsFactors = FALSE)
    })
    ad <- do.call(rbind, rows)
    lim <- tryCatch(aisdk.acp::acp_limits(), error = function(e) NULL)
    lf <- formals(aisdk.acp::acp_limits)
    ldf <- data.frame(
        limit = names(lf),
        default = vapply(lf, function(v) if (is.character(v) || is.numeric(v) || is.logical(v))
            paste(as.character(v), collapse = "") else "expr", character(1)),
        effective = vapply(names(lf), function(k) if (!is.null(lim) && !is.null(lim[[k]]))
            paste(as.character(lim[[k]]), collapse = "") else
            (if (is.character(lf[[k]]) || is.numeric(lf[[k]]) || is.logical(lf[[k]]))
                paste(as.character(lf[[k]]), collapse = "") else "expr"), character(1)),
        stringsAsFactors = FALSE)
    br <- tryCatch(aisdk.acp::acp_bridge_tools(readonly = isTRUE(spec$readonly)),
                   error = function(e) list())
    bdf <- data.frame(tool = names(br),
                      detail = vapply(br, function(v) substr(paste(as.character(v), collapse = " "), 1, 180),
                                      character(1)), stringsAsFactors = FALSE)
    if (!nrow(bdf)) bdf <- data.frame(tool = "(none)", detail = "", stringsAsFactors = FALSE)
    comp <- tryCatch(as.data.frame(aisdk.acp::acp_compatibility()),
                     error = function(e) data.frame())
    p1 <- wt(ad, "acp_adapters.csv"); p2 <- wt(ldf, "acp_limits.csv")
    p3 <- wt(bdf, "acp_bridge_tools.csv"); p4 <- wt(comp, "acp_compatibility.csv")
    emit(tool = "acp_capabilities", rows = nrow(ad), columns = I(colnames(ad)),
         n_adapters = nrow(ad), n_limits = nrow(ldf), n_bridge_tools = nrow(bdf),
         agents = I(ad$agent), cli_available = I(ad$agent[ad$cli_on_path]),
         readonly = isTRUE(spec$readonly),
         table = p1, artifacts = I(c(p1, p2, p3, p4)))
},

## Spawn a real external ACP agent from R. Any transport failure is explicit.
drive_external_agent = {
    need_pkg("aisdk.acp")
    nm <- as.character(spec$agent %||% "dsh")
    dry <- isTRUE(spec$dry_run)
    perms <- tryCatch(aisdk.acp::acp_permissions_deny(), error = function(e) NULL)
    a <- tryCatch(aisdk.acp::AcpAgent$new(
        agent = nm, cwd = as.character(spec$cwd), permissions = perms),
        error = function(e) fail(paste0("AcpAgent construction failed: ", conditionMessage(e))))
    methods <- paste(names(a), collapse = ", ")
    cmd <- tryCatch(paste(as.character(aisdk.acp::acp_adapter_command(nm)), collapse = " "),
                    error = function(e) "")
    spawned <- FALSE; ready <- FALSE; answer <- ""; err <- ""
    if (!dry) {
        spawned <- tryCatch({ a$spawn(); TRUE }, error = function(e) {
            err <<- paste0("spawn: ", conditionMessage(e)); FALSE })
        if (spawned) {
            ready <- tryCatch(isTRUE(a$is_ready()), error = function(e) FALSE)
            ans <- tryCatch(a$prompt(as.character(spec$prompt %||% "Reply with exactly: PONG")),
                            error = function(e) { err <<- paste0("prompt: ", conditionMessage(e)); NULL })
            if (!is.null(ans)) {
                ## AcpAgent$prompt() returns an R6 environment, not a string.
                ## Extract its scalar fields instead of coercing the object.
                answer <- tryCatch({
                    if (is.atomic(ans) && !is.object(ans)) {
                        substr(paste(as.character(ans), collapse = " "), 1, 1200)
                    } else if (is.environment(ans)) {
                        parts <- lapply(ls(ans), function(k) {
                            v <- tryCatch(ans[[k]], error = function(e) NULL)
                            if (is.null(v) || is.function(v) || !is.atomic(v)) return(NULL)
                            paste0(k, "=", paste(substr(as.character(v)[seq_len(min(3, length(v)))], 1, 200),
                                                 collapse = ","))
                        })
                        substr(paste(unlist(parts), collapse = " | "), 1, 1200)
                    } else paste0("<", paste(class(ans), collapse = "/"), ">")
                }, error = function(e) paste0("<unserialisable: ", conditionMessage(e), ">"))
            }
            tryCatch(a$close(), error = function(e) NULL)
        }
    }
    out <- data.frame(
        field = c("agent", "command", "cwd", "dry_run", "spawned", "ready",
                  "answer", "error", "r_methods", "permissions", "limits_in_r"),
        value = c(nm, cmd, as.character(spec$cwd), dry, spawned, ready,
                  answer, err, methods,
                  if (is.null(perms)) "(none)" else paste(class(perms), collapse = "/"),
                  "session_timeout_ms / max_turn_bytes / max_permission_requests"),
        stringsAsFactors = FALSE)
    p <- wt(out, "acp_drive_result.csv")
    emit(tool = "drive_external_agent", rows = nrow(out), columns = I(colnames(out)),
         agent = nm, dry_run = dry, spawned = spawned, ready = ready,
         llm_answer = answer, transport_error = err,
         permissions_in_r = !is.null(perms),
         table = p, artifacts = I(c(p)))
},

## ------------------------------------------------------------------ C45 ----
## Bounded multi-agent mission plan (R-side limits, no model call here).
orchestrate_mission = {
    need_pkg("aisdk.orchestration")
    st <- spec$steps
    if (is.null(st) || !length(st)) fail("at least one step is required")
    built <- lapply(st, function(s) {
        aisdk.orchestration::create_step(
            id = as.character(s$id %||% "step"),
            description = as.character(s$description %||% ""),
            executor = as.character(s$executor %||% "r"),
            max_retries = as.integer(s$max_retries %||% 1),
            timeout_secs = as.integer(s$timeout_secs %||% 120),
            depends_on = as.character(unlist(s$depends_on)))
    })
    m <- tryCatch(aisdk.orchestration::create_mission(
        goal = as.character(spec$goal), steps = built, auto_plan = FALSE),
        error = function(e) fail(paste0("create_mission failed: ", conditionMessage(e))))
    plan <- data.frame(
        step = seq_along(st),
        id = vapply(st, function(s) as.character(s$id %||% "step"), character(1)),
        description = vapply(st, function(s) as.character(s$description %||% ""), character(1)),
        executor = vapply(st, function(s) as.character(s$executor %||% "r"), character(1)),
        depends_on = vapply(st, function(s) paste(as.character(unlist(s$depends_on)), collapse = ";"), character(1)),
        upstream_object_class = paste(class(built[[1]]), collapse = "/"),
        stringsAsFactors = FALSE)
    p1 <- wt(plan, "mission_plan.csv")
    pj <- file.path(outdir, "mission.json")
    writeLines(jsonlite::toJSON(list(
        goal = as.character(spec$goal), n_steps = length(st),
        max_steps_per_agent = as.integer(spec$max_steps_per_agent %||% 3),
        max_depth = as.integer(spec$max_depth %||% 2),
        mission_class = paste(class(m), collapse = "/"),
        mission_fields = I(names(m)), steps = plan),
        auto_unbox = TRUE, null = "null"), pj)
    emit(tool = "orchestrate_mission", rows = nrow(plan), columns = I(colnames(plan)),
         n_steps = length(st), mission_class = paste(class(m), collapse = "/"),
         step_object_class = paste(class(built[[1]]), collapse = "/"),
         max_steps_per_agent = as.integer(spec$max_steps_per_agent %||% 3),
         max_depth = as.integer(spec$max_depth %||% 2),
         llm_invoked = FALSE,
         table = p1, artifacts = I(c(p1, pj)))
},


## ------------------------------------------------------------------ C45 ----
## v3 slide 29: aisdk 1 core + 12 extension packages. Enumerate all of them
## with real version/export counts and exercise deterministic entry points.
aisdk_inventory = {
    pkgs <- data.frame(
        package = c("aisdk", "aisdk.mcp", "aisdk.providers", "aisdk.slm",
                    "aisdk.skills", "aisdk.console", "aisdk.shiny",
                    "aisdk.channels", "aisdk.bioc", "aisdk.datatools",
                    "aisdk.evidence", "aisdk.acp", "aisdk.orchestration", "capR"),
        ppt_group = c("core", "capability", "model", "model", "capability",
                      "interface", "interface", "interface", "domain",
                      "domain", "domain", "capability", "capability",
                      "dependency"),
        role = c("统一调用模型", "R 函数变工具", "更多供应商", "本地小模型",
                 "技能包", "终端界面", "网页界面", "消息渠道",
                 "Bioconductor 语义", "图表与报告", "证据包与引用",
                 "驱动外部 agent", "多 agent 编排", "aisdk.evidence 的证据运行时"),
        stringsAsFactors = FALSE)
    pkgs$loadable <- vapply(pkgs$package, function(p) requireNamespace(p, quietly = TRUE), logical(1))
    pkgs$version <- vapply(seq_len(nrow(pkgs)), function(i)
        if (pkgs$loadable[i]) as.character(packageVersion(pkgs$package[i])) else "-", character(1))
    pkgs$n_exports <- vapply(seq_len(nrow(pkgs)), function(i)
        if (pkgs$loadable[i]) length(getNamespaceExports(pkgs$package[i])) else 0L, integer(1))
    p1 <- wt(pkgs, "aisdk_inventory.csv")

    probes <- list(
        list(pkg = "aisdk.skills", label = "skill store",
             expr = "aisdk.skills::list_skills()"),
        list(pkg = "aisdk.slm", label = "local model registry",
             expr = "aisdk.slm::list_local_models()"),
        list(pkg = "capR", label = "evidence runtime registry",
             expr = "capR::cap_registry_snapshot()"),
        list(pkg = "aisdk.evidence", label = "semantic adapter",
             expr = "aisdk.evidence::evidence_semantic_adapter()"),
        list(pkg = "aisdk.datatools", label = "chart schema",
             expr = "aisdk.datatools::z_scale()"),
        list(pkg = "aisdk.providers", label = "provider factory",
             expr = "aisdk.providers::create_deepseek(api_key='probe')"),
        list(pkg = "aisdk.console", label = "console tools",
             expr = "aisdk.console::create_console_tools()"),
        list(pkg = "aisdk.channels", label = "channel session store",
             expr = "aisdk.channels::FileChannelSessionStore$new(tempdir())"),
        list(pkg = "aisdk.shiny", label = "shiny UI",
             expr = "aisdk.shiny::apiConfigUI('probe')"))
    calls <- lapply(probes, function(z) {
        out <- tryCatch({
            v <- eval(parse(text = z$expr))
            list(ok = TRUE, class = paste(class(v), collapse = "/"),
                 detail = paste0("len=", length(v)))
        }, error = function(e) list(ok = FALSE, class = "error",
                                   detail = substr(conditionMessage(e), 1, 160)))
        data.frame(package = z$pkg, label = z$label, expression = z$expr,
                   ok = out$ok, object_class = out$class, detail = out$detail,
                   stringsAsFactors = FALSE)
    })
    cdf <- do.call(rbind, calls)
    p2 <- wt(cdf, "aisdk_live_calls.csv")
    pj <- file.path(outdir, "aisdk_inventory.json")
    writeLines(jsonlite::toJSON(list(packages = pkgs, live_calls = cdf),
                                auto_unbox = TRUE, null = "null"), pj)
    n_ext <- sum(pkgs$ppt_group != "core" & pkgs$package != "capR")
    emit(tool = "aisdk_inventory", rows = nrow(pkgs), columns = I(colnames(pkgs)),
         n_extensions = n_ext, n_loadable = sum(pkgs$loadable),
         n_live_calls = nrow(cdf), n_live_calls_ok = sum(cdf$ok),
         extensions = I(pkgs$package[pkgs$loadable & pkgs$ppt_group != "core"]),
         table = p1, artifacts = I(c(p1, p2, pj)))
},

## ------------------------------------------------------------------ C09 ----
## v3 slide 8 / P4: the enrichit C++ engine against the native ORA engine.
## Same genes, same gene sets, same cutoffs; warm up once, then time repeats.
enrichit_benchmark = {
    need_pkg("enrichit")
    sp <- normalize_path(spec$sets_path)
    gp <- normalize_path(spec$genes_path)
    if (!file.exists(sp)) fail(paste0("TERM2GENE not found: ", sp))
    if (!file.exists(gp)) fail(paste0("gene list not found: ", gp))
    t2g <- utils::read.delim(sp, stringsAsFactors = FALSE, check.names = FALSE)
    colnames(t2g)[1:2] <- c("term", "gene")
    t2g <- unique(data.frame(term = as.character(t2g$term),
                             gene = as.character(t2g$gene), stringsAsFactors = FALSE))
    genes <- as.character(utils::read.csv(gp, stringsAsFactors = FALSE)[[1]])
    reps <- max(1L, as.integer(spec$repeats %||% 3))
    gs <- gson::gson(gsid2gene = data.frame(gsid = t2g$term, gene = t2g$gene,
                                            stringsAsFactors = FALSE),
                     species = "Homo sapiens", gsname = "GO BP", keytype = "ENTREZID")
    cutoff <- as.numeric(spec$pvalue_cutoff %||% 1)
    run_a <- function() as.data.frame(clusterProfiler::enricher(
        genes, TERM2GENE = t2g, pvalueCutoff = cutoff, qvalueCutoff = 1,
        minGSSize = 1, maxGSSize = 500))
    run_b <- function() as.data.frame(enrichit::ora_gson(
        genes, gson = gs, pvalueCutoff = cutoff, qvalueCutoff = 1,
        minGSSize = 1, maxGSSize = 500))
    ## Warm-up removes JIT / first-call initialisation from the measurement.
    tryCatch({run_a(); run_b()}, error = function(e) NULL)
    rows <- list(); res_a <- NULL; res_b <- NULL
    for (eng in c("clusterProfiler::enricher", "enrichit::ora_gson")) {
        fn <- if (eng == "clusterProfiler::enricher") run_a else run_b
        for (i in seq_len(reps)) {
            t <- system.time(x <- tryCatch(fn(), error = function(e) NULL))[["elapsed"]]
            if (is.null(x)) t <- NA_real_
            rows[[length(rows) + 1L]] <- data.frame(
                engine = eng, run = i, elapsed_sec = round(as.numeric(t), 4),
                rows = if (is.null(x)) 0L else nrow(x), stringsAsFactors = FALSE)
            if (i == 1L && !is.null(x)) {
                if (eng == "clusterProfiler::enricher") res_a <- x else res_b <- x
            }
        }
    }
    bench <- do.call(rbind, rows)
    p1 <- wt(bench, "enrichit_benchmark.csv")
    med <- vapply(split(bench$elapsed_sec, bench$engine),
                  function(v) round(stats::median(v, na.rm = TRUE), 4), numeric(1))
    agree <- NA_real_
    if (!is.null(res_a) && !is.null(res_b)) {
        ca <- intersect(c("ID", "gsid", "term"), colnames(res_a))[1]
        cb <- intersect(c("ID", "gsid", "term"), colnames(res_b))[1]
        if (!is.na(ca) && !is.na(cb)) {
            a <- as.character(res_a[[ca]]); b <- as.character(res_b[[cb]])
            agree <- round(length(intersect(a, b)) / max(1, length(unique(c(a, b)))), 4)
        }
    }
    speedup <- if (length(med) == 2L && med[["enrichit::ora_gson"]] > 0)
        round(med[["clusterProfiler::enricher"]] / med[["enrichit::ora_gson"]], 3) else NA_real_
    ## The deck compares the new engine with the OLD one. Run the pinned
    ## stable clusterProfiler 4.18.2 in a separate R process so the devel
    ## .libPaths() cannot leak in; this is the meaningful speed comparison.
    stable_lib <- Sys.getenv("P2A_STABLE_LIBRARY",
        unset = file.path(root, "r-runtime/renv/library/macos/R-4.5/aarch64-apple-darwin20"))
    stable_med <- NA_real_; stable_rows <- NA_integer_; stable_ver <- NA_character_
    if (dir.exists(stable_lib)) {
        rs <- file.path(outdir, "stable_engine_bench.R")
        writeLines(c(
            sprintf(".libPaths(%s)", shQuote(stable_lib)),
            "suppressPackageStartupMessages(library(clusterProfiler))",
            sprintf("t2g <- utils::read.delim(%s, stringsAsFactors=FALSE); colnames(t2g)[1:2] <- c('term','gene')", shQuote(sp)),
            sprintf("genes <- as.character(utils::read.csv(%s, stringsAsFactors=FALSE)[[1]])", shQuote(gp)),
            "f <- function() as.data.frame(clusterProfiler::enricher(genes, TERM2GENE=t2g, pvalueCutoff=1, qvalueCutoff=1, minGSSize=1, maxGSSize=500))",
            "invisible(try(f(), silent=TRUE))",
            "ts <- numeric(3); nr <- 0L",
            "for (i in 1:3) { tt <- system.time(xx <- f())[['elapsed']]; ts[i] <- tt; nr <- nrow(xx) }",
            'cat("STABLE|", round(stats::median(ts),4), "|", nr, "|", as.character(packageVersion("clusterProfiler")), "\n", sep="")'
        ), rs)
        out <- tryCatch(suppressWarnings(system2(
            file.path(R.home("bin"), "Rscript"), shQuote(rs),
            stdout = TRUE, stderr = TRUE)), error = function(e) character())
        hit <- grep("^STABLE\\|", out, value = TRUE)
        if (length(hit)) {
            z <- strsplit(hit[1], "\\|")[[1]]
            stable_med <- suppressWarnings(as.numeric(z[2]))
            stable_rows <- suppressWarnings(as.integer(z[3]))
            stable_ver <- z[4]
            bench <- rbind(bench, data.frame(
                engine = paste0("clusterProfiler ", stable_ver, " (stable)"),
                run = NA_integer_, elapsed_sec = round(stable_med, 4),
                rows = stable_rows, stringsAsFactors = FALSE))
            p1 <- wt(bench, "enrichit_benchmark.csv")
        }
    }
    speedup_vs_stable <- if (!is.na(stable_med) && stable_med > 0 &&
                             !is.na(med[["enrichit::ora_gson"]]))
        round(stable_med / med[["enrichit::ora_gson"]], 3) else NA_real_
    summary <- data.frame(
        engine = c(names(med), if (!is.na(stable_med))
            paste0("clusterProfiler ", stable_ver, " (stable)") else character(0)),
        median_sec = c(as.numeric(med), if (!is.na(stable_med)) stable_med else numeric(0)),
        n_sets = length(unique(t2g$term)), n_genes = length(genes),
        rows_first_run = c(if (is.null(res_a)) 0L else nrow(res_a),
                           if (is.null(res_b)) 0L else nrow(res_b),
                           if (!is.na(stable_rows)) stable_rows else integer(0)),
        stringsAsFactors = FALSE)
    p2 <- wt(summary, "enrichit_benchmark_summary.csv")
    emit(tool = "enrichit_benchmark", rows = nrow(bench), columns = I(colnames(bench)),
         n_sets = length(unique(t2g$term)), n_edges = nrow(t2g),
         n_genes = length(genes), repeats = reps,
         median_enricher_sec = med[["clusterProfiler::enricher"]],
         median_enrichit_sec = med[["enrichit::ora_gson"]],
         speedup = speedup, term_agreement_jaccard = agree,
         stable_version = stable_ver, median_stable_sec = stable_med,
         stable_rows = stable_rows, speedup_vs_stable = speedup_vs_stable,
         same_implementation_in_4216 = isTRUE(all.equal(med[[1]], med[[2]], tolerance = 0.15)),
         engines = I(names(med)),
         table = p1, artifacts = I(c(p1, p2)))
},

fail(paste0("unknown action for this module: ", action))
)
