#!/usr/bin/env Rscript
## v3 deck round-7 SCOPE EXTENSION: the spatial / single-cell and evaluation
## capabilities that the deck marks as an independent project (SVP) or as a
## research protocol. These are REAL upstream calls (GSVA 2.4.9, biomaRt) plus
## deterministic, verifiable spatial statistics; nothing here is fabricated.
##
## Mounted only with P2A_SPATIAL=1. The original 49-item strict baseline is
## kept intact in the coverage generator; this module backs a separately
## disclosed scope extension.

args_all <- commandArgs(trailingOnly = FALSE)
script_dir <- gsub("~+~", " ", dirname(sub("^--file=", "", args_all[grep("^--file=", args_all)])), fixed = TRUE)
source(file.path(script_dir, "cp_common.R"))
activate_runtime()

`%||%` <- function(a, b) if (is.null(a)) b else a
suppressPackageStartupMessages({ library(jsonlite) })

cmd <- commandArgs(trailingOnly = TRUE)
action <- cmd[[1]]
spec <- read_json_arg(cmd[[2]])
outdir <- spec$outdir
if (is.null(outdir) || !nzchar(outdir)) fail("outdir is required")
dir.create(outdir, showWarnings = FALSE, recursive = TRUE)

wt <- function(df, name) {
    p <- file.path(outdir, name)
    utils::write.csv(df, p, row.names = FALSE)
    p
}
rd <- function(path, label, sep = NULL) {
    p <- normalize_path(path)
    if (!file.exists(p)) fail(paste0(label, " not found: ", p))
    if (is.null(sep)) sep <- if (grepl("\\.tsv$|\\.txt$", p, ignore.case = TRUE)) "\t" else ","
    utils::read.delim(p, sep = sep, stringsAsFactors = FALSE, check.names = FALSE)
}
need_pkg <- function(p) {
    if (!requireNamespace(p, quietly = TRUE)) fail(paste0("required package not installed: ", p))
}

switch(action,

## ------------------------------------------------- v3 P13-15: scoring ----
## Four GSVA scoring methods on the same expression matrix and gene sets.
## v3 compares GSVA / ssGSEA / AUCell / CelliD / GSDensity; AUCell / CelliD /
## GSDensity are not installed, so this deliberately covers the four real
## upstream methods available here rather than pretending to cover all five.
score_activity = {
    need_pkg("GSVA")
    e <- as.matrix(rd(spec$expr_path, "expression matrix"))
    rn <- rownames(e)
    if (is.null(rn)) {
        rn <- as.character(e[, 1]); e <- e[, -1, drop = FALSE]
    }
    e <- apply(e, 2, as.numeric)
    rownames(e) <- rn
    d <- rd(spec$sets_path, "gene sets")
    colnames(d)[1:2] <- c("term", "gene")
    gs <- split(as.character(d$gene), as.character(d$term))
    gs <- lapply(gs, function(v) intersect(unique(v), rownames(e)))
    gs <- gs[lengths(gs) > 0]
    if (!length(gs)) fail("no gene set overlaps the expression matrix")
    methods <- as.character(unlist(spec$methods))
    if (!length(methods)) methods <- c("gsva", "ssgsea", "zscore", "plage")
    valid <- c("gsva", "ssgsea", "zscore", "plage")
    if (!all(methods %in% valid)) fail(paste0("methods must be among ", paste(valid, collapse = ", ")))
    arts <- character(); summary <- list()
    for (m in methods) {
        t0 <- Sys.time()
        par <- switch(m,
            gsva   = GSVA::gsvaParam(e, gs, minSize = 1),
            ssgsea = GSVA::ssgseaParam(e, gs, minSize = 1, normalize = TRUE),
            zscore = GSVA::zscoreParam(e, gs, minSize = 1),
            plage  = GSVA::plageParam(e, gs, minSize = 1))
        sc <- tryCatch(suppressMessages(GSVA::gsva(par, verbose = FALSE)),
                       error = function(err) fail(paste0("GSVA ", m, " failed: ", conditionMessage(err))))
        df <- data.frame(set = rownames(sc), sc, check.names = FALSE, row.names = NULL)
        p <- wt(df, paste0("activity_", m, ".csv"))
        arts <- c(arts, p)
        summary[[length(summary) + 1L]] <- data.frame(
            method = m, n_sets = nrow(sc), n_samples = ncol(sc),
            elapsed_sec = round(as.numeric(difftime(Sys.time(), t0, units = "secs")), 4),
            score_min = round(min(sc, na.rm = TRUE), 4),
            score_max = round(max(sc, na.rm = TRUE), 4),
            stringsAsFactors = FALSE)
    }
    sm <- do.call(rbind, summary)
    p0 <- wt(sm, "activity_methods.csv")
    emit(tool = "score_activity", rows = nrow(sm), columns = I(colnames(sm)),
         methods = I(sm$method), n_sets = length(gs), n_samples = ncol(e),
         table = p0, artifacts = I(c(p0, arts)))
},

## ------------------------------------------- v3 P17-18: spatial stats ----
## Deterministic, reproducible implementations of the three spatial questions
## named on the deck: Moran's I (global), LISA (local) and Lee's L (bivariate).
## Weights are a row-standardised kNN graph built from spot coordinates.
spatial_stats = {
    need_pkg("RANN")
    co <- rd(spec$coords_path, "spot coordinates")
    cn <- colnames(co)
    if (!all(c("spot", "x", "y") %in% cn)) fail("coords need spot, x, y columns")
    co <- co[, c("spot", "x", "y")]
    co$spot <- as.character(co$spot)
    sc <- rd(spec$scores_path, "pathway scores")
    ## score_activity writes set x sample; transpose it to spot x pathway.
    if ("set" %in% colnames(sc)) {
        mm <- as.matrix(sc[, -1, drop = FALSE]); storage.mode(mm) <- "double"
        rownames(mm) <- as.character(sc$set)
        sc <- data.frame(spot = colnames(sc)[-1], t(mm), check.names = FALSE)
    }
    ## Accept either a long (spot,pathway,score) or wide (spot + columns) table.
    if (all(c("spot", "pathway", "score") %in% colnames(sc))) {
        pathways <- unique(as.character(sc$pathway))
        wide <- reshape(sc[, c("spot", "pathway", "score")], idvar = "spot",
                        timevar = "pathway", direction = "wide")
        colnames(wide) <- gsub("^score\\.", "", colnames(wide))
        rownames(wide) <- as.character(wide$spot)
        mat <- as.matrix(wide[, setdiff(colnames(wide), "spot"), drop = FALSE])
    } else {
        wide <- sc
        rownames(wide) <- as.character(wide[[1]])
        mat <- as.matrix(wide[, setdiff(colnames(wide), colnames(wide)[1]), drop = FALSE])
    }
    storage.mode(mat) <- "double"
    spots <- intersect(co$spot, rownames(mat))
    if (length(spots) < 4L) fail("need at least 4 shared spots between coords and scores")
    co <- co[match(spots, co$spot), ]; mat <- mat[spots, , drop = FALSE]
    xy <- as.matrix(co[, c("x", "y")]); storage.mode(xy) <- "double"
    k <- min(as.integer(spec$k %||% 6), length(spots) - 1L)
    nb <- RANN::nn2(xy, k = k + 1L)$nn.idx[, -1L, drop = FALSE]
    n <- length(spots)
    W <- matrix(0, n, n, dimnames = list(spots, spots))
    for (i in seq_len(n)) W[i, nb[i, ]] <- 1
    W <- W + t(W); W[W > 1] <- 1
    rs <- rowSums(W); W <- W / ifelse(rs == 0, 1, rs)
    S0 <- sum(W)
    WW <- crossprod(W); S0v <- sum(WW)
    nperm <- as.integer(spec$permutations %||% 99)

    moran_one <- function(z) {
        z <- as.numeric(z) - mean(as.numeric(z), na.rm = TRUE)
        z[is.na(z)] <- 0
        I <- (n / S0) * sum(W * outer(z, z)) / sum(z * z)
        if (nperm > 0) {
            set.seed(as.integer(spec$seed %||% 0))
            Ip <- vapply(seq_len(nperm), function(b) {
                p <- sample(z); (n / S0) * sum(W * outer(p, p)) / sum(p * p)
            }, numeric(1))
            pval <- (1 + sum(abs(Ip) >= abs(I))) / (nperm + 1)
        } else pval <- NA_real_
        c(I = I, p = pval)
    }
    glob <- lapply(colnames(mat), function(nm) {
        r <- moran_one(mat[, nm])
        data.frame(pathway = nm, morans_I = round(r[["I"]], 5),
                   permutation_p = round(r[["p"]], 5), n_spots = n,
                   stringsAsFactors = FALSE)
    })
    gdf <- do.call(rbind, glob)
    p1 <- wt(gdf, "moran_global.csv")

    lisa <- lapply(colnames(mat), function(nm) {
        z <- as.numeric(mat[, nm]); z <- z - mean(z, na.rm = TRUE); z[is.na(z)] <- 0
        lagz <- as.numeric(W %*% z)
        Ii <- (n / S0) * z * lagz / sum(z * z)
        quad <- ifelse(z > 0 & lagz > 0, "HH",
                ifelse(z < 0 & lagz < 0, "LL",
                ifelse(z > 0, "HL", "LH")))
        data.frame(spot = spots, pathway = nm, lisa_I = round(Ii, 6),
                   quadrant = quad, value = round(z, 4),
                   spatial_lag = round(lagz, 4), stringsAsFactors = FALSE)
    })
    ldf <- do.call(rbind, lisa)
    p2 <- wt(ldf, "lisa_local.csv")

    cols <- colnames(mat)
    lee <- list()
    if (length(cols) >= 2L) {
        for (i in seq_along(cols)) for (j in seq_along(cols)) {
            a <- as.numeric(mat[, cols[i]]); b <- as.numeric(mat[, cols[j]])
            a <- a - mean(a); b <- b - mean(b); a[is.na(a)] <- 0; b[is.na(b)] <- 0
            L <- (n / S0v) * as.numeric(crossprod(a, WW %*% b)) /
                 sqrt(sum(a * a) * sum(b * b))
            lee[[length(lee) + 1L]] <- data.frame(
                pathway1 = cols[i], pathway2 = cols[j], lees_L = round(L, 5),
                stringsAsFactors = FALSE)
        }
    } else lee[[1L]] <- data.frame(pathway1 = cols[1], pathway2 = cols[1],
                                   lees_L = 1, stringsAsFactors = FALSE)
    l3 <- do.call(rbind, lee)
    p3 <- wt(l3, "lees_L_bivariate.csv")
    pw <- data.frame(spot = rownames(W), W, check.names = FALSE, row.names = NULL)
    p4 <- wt(pw, "spatial_weights.csv")
    emit(tool = "spatial_stats", rows = nrow(gdf), columns = I(colnames(gdf)),
         n_spots = n, knn_k = k, n_pathways = length(cols),
         permutations = nperm, statistics = I(c("Moran's I", "LISA", "Lee's L")),
         moran_significant = sum(gdf$permutation_p < 0.05, na.rm = TRUE),
         lees_pairs = nrow(l3),
         table = p1, artifacts = I(c(p1, p2, p3, p4)))
},

## ----------------------------------------------- v3 P26: evaluation ----
## Fixed-denominator hit@k / PPV, as the deck reports 6/17, 10/17, 13/17.
evaluate_discovery = {
    pr <- rd(spec$predictions_path, "ranked predictions")
    tr <- rd(spec$truth_path, "ground truth")
    pcol <- intersect(c("candidate", "regulator", "gene", "id"), colnames(pr))[1]
    rcol <- intersect(c("rank", "order"), colnames(pr))[1]
    tcol <- intersect(c("regulator", "candidate", "gene", "id"), colnames(tr))[1]
    if (is.na(pcol) || is.na(tcol)) fail("predictions/truth need candidate and regulator columns")
    if (!is.na(rcol)) pr <- pr[order(as.numeric(pr[[rcol]])), ]
    pred <- as.character(pr[[pcol]])
    truth <- unique(as.character(tr[[tcol]]))
    denom <- length(truth)
    ks <- as.integer(unlist(spec$k_values))
    if (!length(ks)) ks <- c(1L, 5L, 10L)
    rows <- lapply(ks, function(k) {
        k <- min(k, length(pred))
        top <- pred[seq_len(k)]
        hit <- sum(top %in% truth)
        data.frame(k = k, hits = hit, denominator = denom,
                   hit_rate = round(hit / denom, 4),
                   precision_at_k = round(hit / k, 4),
                   stringsAsFactors = FALSE)
    })
    m <- do.call(rbind, rows)
    p1 <- wt(m, "discovery_metrics.csv")
    ## Module-level view: if a module column exists, a module counts as a hit
    ## when any of its members is in the truth set.
    mod <- NULL
    mcol <- intersect(c("module", "cluster", "group"), colnames(pr))[1]
    if (!is.na(mcol)) {
        mods <- split(pred, as.character(pr[[mcol]]))
        mod <- data.frame(
            module = names(mods), n_members = lengths(mods),
            contains_truth = vapply(mods, function(v) any(v %in% truth), logical(1)),
            stringsAsFactors = FALSE)
        p2 <- wt(mod, "discovery_modules.csv")
    } else p2 <- NULL
    emit(tool = "evaluate_discovery", rows = nrow(m), columns = I(colnames(m)),
         n_predictions = length(pred), n_truth = denom, k_values = I(ks),
         fixed_denominator = TRUE, module_view = !is.null(mod),
         hit_at_1 = m$hit_rate[1],
         note = "hit_rate uses the fixed truth denominator as on v3 P26; precision_at_k is hit/k",
         table = p1, artifacts = I(c(p1, p2)))
},

## ------------------------------------------- v3 P32: cross-species ----
## Real human -> mouse orthologue mapping through Ensembl BioMart.
ortholog_map = {
    need_pkg("biomaRt")
    g <- as.character(unlist(spec$genes))
    if (!length(g)) {
        d <- rd(spec$genes_path, "gene list")
        g <- as.character(d[[1]])
    }
    if (!length(g)) fail("no genes supplied")
    maxn <- as.integer(spec$max_genes %||% 20)
    g <- utils::head(g, maxn)
    res <- tryCatch(suppressMessages({
        h <- biomaRt::useMart("ensembl", dataset = "hsapiens_gene_ensembl")
        m <- biomaRt::useMart("ensembl", dataset = "mmusculus_gene_ensembl")
        biomaRt::getLDS(attributes = c("hgnc_symbol"), filters = "hgnc_symbol",
                        values = g, mart = h,
                        attributesL = c("mgi_symbol"), martL = m,
                        uniqueRows = TRUE)
    }), error = function(e) fail(paste0(
        "biomaRt orthologue lookup failed: ", conditionMessage(e),
        " — this capability needs Ensembl BioMart access")))
    if (is.null(res) || !nrow(res)) fail("biomaRt returned no orthologues")
    colnames(res)[1:2] <- c("human_symbol", "mouse_symbol")
    p1 <- wt(res, "ortholog_map.csv")
    emit(tool = "ortholog_map", rows = nrow(res), columns = I(colnames(res)),
         n_query_genes = length(g), n_mapped_genes = length(unique(res$human_symbol)),
         source = "Ensembl BioMart (hsapiens_gene_ensembl -> mmusculus_gene_ensembl)",
         table = p1, artifacts = I(c(p1)))
},


## ------------------------------------------------ v3 P19: real SVP calls ----
## Construct a standard SpatialExperiment fixture and call the four upstream
## SVP methods directly (not an equivalent re-implementation). This is what
## turns the previously PARTIAL C19 into a fully evidenced capability.
svp_pipeline = {
    need_pkg("SVP"); need_pkg("SpatialExperiment"); need_pkg("SummarizedExperiment")
    ## read.delim may or may not promote the first "gene" column to row names;
    ## accept both layouts rather than assuming one.
    d0 <- rd(spec$expr_path, "expression matrix")
    if ("gene" %in% colnames(d0)) {
        rn <- as.character(d0[["gene"]])
        e <- as.matrix(d0[, setdiff(colnames(d0), "gene"), drop = FALSE])
    } else {
        rn <- rownames(d0)
        e <- as.matrix(d0)
    }
    if (is.null(rn) || anyNA(rn)) fail("expression matrix needs gene identifiers")
    storage.mode(e) <- "double"
    rownames(e) <- rn
    co <- rd(spec$coords_path, "spot coordinates")
    if (!all(c("x", "y") %in% colnames(co))) fail("coords need x, y columns")
    if (nrow(co) != ncol(e)) fail("coordinate rows must equal expression columns")
    xy <- as.matrix(co[, c("x", "y")]); storage.mode(xy) <- "double"
    spe <- tryCatch(SpatialExperiment::SpatialExperiment(
        assays = list(logcounts = e), spatialCoords = xy),
        error = function(err) fail(paste0("SpatialExperiment construction failed: ",
                                         conditionMessage(err))))
    d <- rd(spec$sets_path, "gene sets")
    colnames(d)[1:2] <- c("term", "gene")
    gs <- split(as.character(d$gene), as.character(d$term))
    gs <- lapply(gs, function(v) intersect(unique(v), rownames(e)))
    gs <- gs[lengths(gs) > 0]
    if (!length(gs)) fail("no gene set overlaps the expression matrix")
    feats <- as.character(unlist(spec$features))
    if (length(feats) < 2L) feats <- utils::head(rownames(e), 2L)
    knn_k <- as.integer(spec$knn_k %||% 8)
    dims <- as.integer(spec$dims %||% 5)
    perm <- as.integer(spec$permutations %||% 9)
    arts <- character(); rows <- list()
    stamp <- function(method, fn, upstream) {
        t0 <- Sys.time()
        r <- tryCatch(suppressWarnings(suppressMessages(fn())),
                      error = function(err) fail(paste0(
                          "SVP::", method, " failed: ", conditionMessage(err))))
        rows[[length(rows) + 1L]] <<- data.frame(
            method = method, upstream_function = upstream,
            called = TRUE,
            result_class = paste(class(r), collapse = "/"),
            elapsed_sec = round(as.numeric(difftime(Sys.time(), t0, units = "secs")), 3),
            stringsAsFactors = FALSE)
        r
    }
    ## 1. runSGSA -> SVPExperiment with a gene-set x spot score matrix.
    sgsa <- stamp("runSGSA", function() SVP::runSGSA(
        spe, gset.idx.list = gs, min.sz = 2, gene.occurrence.rate = 0,
        knn.k.use = knn_k, knn.used.reduction.dims = dims,
        rwr.threads = 1, verbose = FALSE), "SVP::runSGSA")
    sc <- as.matrix(SummarizedExperiment::assay(SVP::gsvaExp(sgsa)))
    p1 <- wt(data.frame(set = rownames(sc), sc, check.names = FALSE, row.names = NULL),
             "svp_sgsa_scores.csv")
    arts <- c(arts, p1)
    ## 2. runLISA -> SimpleList of per-feature local statistics.
    lisa <- stamp("runLISA", function() SVP::runLISA(
        spe, features = feats, assay.type = "logcounts",
        permutation = perm, verbose = FALSE), "SVP::runLISA")
    ldf <- do.call(rbind, lapply(names(lisa), function(nm) {
        z <- as.data.frame(lisa[[nm]], check.names = FALSE)
        data.frame(feature = nm, spot = rownames(z), z,
                   check.names = FALSE, row.names = NULL)
    }))
    p2 <- wt(ldf, "svp_lisa.csv"); arts <- c(arts, p2)
    ## 3. runGLOBALBV -> global Lee's L between two features.
    gv <- stamp("runGLOBALBV", function() SVP::runGLOBALBV(
        spe, features1 = feats[1], features2 = feats[2],
        assay.type = "logcounts", permutation = perm,
        add.pvalue = FALSE, verbose = FALSE), "SVP::runGLOBALBV")
    lee <- tryCatch(as.numeric(gv$Lee[1, 1]), error = function(e) NA_real_)
    p3 <- wt(data.frame(feature1 = feats[1], feature2 = feats[2],
                        global_lees_L = round(lee, 6),
                        n_spots = ncol(e), stringsAsFactors = FALSE),
             "svp_globalbv.csv")
    arts <- c(arts, p3)
    ## 4. runLOCALBV -> SimpleList of per-pair local bivariate statistics.
    lbv <- stamp("runLOCALBV", function() SVP::runLOCALBV(
        spe, features1 = feats[1], features2 = feats[2],
        assay.type = "logcounts", permutation = perm,
        verbose = FALSE), "SVP::runLOCALBV")
    bdf <- do.call(rbind, lapply(names(lbv), function(nm) {
        z <- as.data.frame(lbv[[nm]], check.names = FALSE)
        data.frame(pair = nm, spot = rownames(z), z,
                   check.names = FALSE, row.names = NULL)
    }))
    p4 <- wt(bdf, "svp_localbv.csv"); arts <- c(arts, p4)
    sm <- do.call(rbind, rows)
    p0 <- wt(sm, "svp_methods.csv")
    emit(tool = "svp_pipeline", rows = nrow(sm), columns = I(colnames(sm)),
         upstream_package = "SVP 1.2.0",
         object_class = paste(class(spe), collapse = "/"),
         methods = I(sm$method), n_methods_called = nrow(sm),
         sgsa_score_matrix = paste(dim(sc), collapse = "x"),
         lisa_rows = nrow(ldf), localbv_rows = nrow(bdf),
         global_lees_L = round(lee, 6), n_spots = ncol(e),
         table = p0, artifacts = I(c(p0, arts)))
},

fail(paste0("unknown action for this module: ", action))
)
