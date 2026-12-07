#!/usr/bin/env Rscript
## Build SYMBOL-keyed inputs for the GPSAdb verification gate.
## pathway_evidence() sends pathway members straight to GPSAdb, whose datasets
## are keyed by gene symbols; an Entrez-ID geneID column silently yields
## n_in_dataset=0 and NA p-values. These two files fix that contract.

args_all <- commandArgs(trailingOnly = FALSE)
root <- normalizePath(dirname(dirname(sub("^--file=", "", args_all[grep("^--file=", args_all)]))))
.libPaths(c(file.path(root, "r-runtime-devel/library"),
            file.path(root, "r-extras/library"),
            file.path(root, "validation/r-lib"),
            file.path(root, "r-runtime/renv/library/macos/R-4.5/aarch64-apple-darwin20"),
            .libPaths()))
suppressPackageStartupMessages({library(clusterProfiler); library(org.Hs.eg.db)})
set.seed(0)

entrez <- as.character(read.csv(file.path(root, "tests/data/ref_bitr.csv"))[[1]])[1:100]
sym <- suppressWarnings(bitr(entrez, "ENTREZID", "SYMBOL", "org.Hs.eg.db"))$SYMBOL
sym <- unique(sym[!is.na(sym)])
ego <- enrichGO(sym, OrgDb = "org.Hs.eg.db", keyType = "SYMBOL", ont = "BP",
                pvalueCutoff = 0.05, qvalueCutoff = 0.2)
d <- as.data.frame(ego)
cat("enrichGO(SYMBOL) terms:", nrow(d), "\n")
p <- file.path(root, "tmp/inputs/enrichGO_symbol.csv")
utils::write.csv(utils::head(d, 5), p, row.names = FALSE)
cat("wrote", p, "with", min(5, nrow(d)), "pathways\n")
cat("geneID sample:", substr(as.character(d$geneID[1]), 1, 120), "\n")

r <- utils::read.csv(file.path(root, "tmp/inputs/geneList_DOSE.csv"),
                     stringsAsFactors = FALSE, check.names = FALSE)
map <- suppressWarnings(bitr(as.character(r[[1]]), "ENTREZID", "SYMBOL", "org.Hs.eg.db"))
m <- merge(data.frame(ENTREZID = as.character(r[[1]]), logFC = as.numeric(r[[2]])),
           map, by = "ENTREZID")
m <- m[!duplicated(m$SYMBOL), ]
out <- data.frame(gene = m$SYMBOL, logFC = m$logFC)
p2 <- file.path(root, "tmp/inputs/geneList_SYMBOL.csv")
utils::write.csv(out, p2, row.names = FALSE)
cat("wrote", p2, "with", nrow(out), "symbols\n")
