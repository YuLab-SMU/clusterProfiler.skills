#!/usr/bin/env Rscript
## Install the Bioconductor annotation dependencies that ReactomePA / meshes
## need, into the SAME isolated r-extra2 library. Kept separate so the source
## install step can be retried without re-downloading annotation packages.

args_all <- commandArgs(trailingOnly = FALSE)
root <- normalizePath(dirname(dirname(sub("^--file=", "", args_all[grep("^--file=", args_all)]))))
lib <- file.path(root, "r-extra2/library")
dir.create(lib, recursive = TRUE, showWarnings = FALSE)
paths <- c(lib, file.path(root, "r-runtime-devel/library"),
           file.path(root, "r-extras/library"),
           file.path(root, "validation/r-lib"),
           file.path(root, "r-runtime/renv/library/macos/R-4.5/aarch64-apple-darwin20"))
.libPaths(c(paths, .libPaths()))
Sys.setenv(R_LIBS = paste(paths, collapse = ":"))
options(timeout = 1800, download.file.method = "libcurl")

need <- c("reactome.db", "graphite", "MeSHDbi")
cat("already available:\n")
for (p in need) cat(" ", p, requireNamespace(p, quietly = TRUE), "\n")
missing <- need[!vapply(need, function(p) requireNamespace(p, quietly = TRUE), logical(1))]
cat("missing:", paste(missing, collapse = ", "), "\n")
if (length(missing)) {
  if (!requireNamespace("BiocManager", quietly = TRUE))
    install.packages("BiocManager", lib = lib, repos = "https://cloud.r-project.org")
  res <- tryCatch({
    BiocManager::install(missing, lib = lib, update = FALSE, ask = FALSE,
                         version = "3.22", force = TRUE)
    "OK"
  }, error = function(e) paste("ERROR:", conditionMessage(e)))
  cat("BiocManager:", substr(res, 1, 300), "\n")
}
cat("\nafter:\n")
for (p in need) cat(" ", p, requireNamespace(p, quietly = TRUE),
                    if (requireNamespace(p, quietly = TRUE)) as.character(packageVersion(p)) else "", "\n")
cat("library contents:", paste(list.files(lib), collapse = ", "), "\n")
