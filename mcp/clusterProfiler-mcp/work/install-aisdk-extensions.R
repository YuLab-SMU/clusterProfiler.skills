## Install the nine remaining aisdk extension packages (v3 slide 29 lists
## twelve; core + mcp + acp + orchestration are already installed) into the
## SAME isolated library r-extra3 used by the round-4 tools.
##
## capR is a hard dependency of aisdk.evidence, so it is installed first.
## R CMD INSTALL runs in a child process and does NOT inherit .libPaths(),
## therefore R_LIBS is set explicitly. r-extra2 is deliberately excluded:
## DOSE 4.7.4 there removed `geneID` and would break clusterProfiler.

args_all <- commandArgs(trailingOnly = FALSE)
root <- normalizePath(dirname(dirname(sub("^--file=", "", args_all[grep("^--file=", args_all)]))))
lib <- file.path(root, "r-extra3/library")
dir.create(lib, showWarnings = FALSE, recursive = TRUE)
paths <- c(lib,
           file.path(root, "r-runtime-devel/library"),
           file.path(root, "r-extras/library"),
           file.path(root, "validation/r-lib"),
           file.path(root, "r-runtime/renv/library/macos/R-4.5/aarch64-apple-darwin20"))
.libPaths(c(paths, .libPaths()))
Sys.setenv(R_LIBS = paste(c(paths, .libPaths()), collapse = ":"))
options(timeout = 900, download.file.method = "libcurl")

src <- file.path(root, "tmp/v5-src")
ex  <- file.path(src, "unpacked")
dir.create(ex, showWarnings = FALSE, recursive = TRUE)

tars <- c("capR", "aisdk.providers", "aisdk.slm", "aisdk.skills",
          "aisdk.console", "aisdk.shiny", "aisdk.channels", "aisdk.bioc",
          "aisdk.datatools", "aisdk.evidence")
for (t in tars) {
    f <- file.path(src, paste0(t, ".tar.gz"))
    if (!file.exists(f)) { cat(t, "TARBALL MISSING\n"); next }
    d <- file.path(ex, t)
    unlink(d, recursive = TRUE)
    dir.create(d, showWarnings = FALSE, recursive = TRUE)
    utils::untar(f, exdir = d)
    dirs <- list.dirs(d, recursive = FALSE, full.names = TRUE)
    dirs <- dirs[file.exists(file.path(dirs, "DESCRIPTION"))]
    if (!length(dirs)) { cat(t, "NO DESCRIPTION\n"); next }
    pkg <- dirs[1]
    log <- file.path(root, "reports", paste0("install-", t, ".log"))
    rc <- system2(file.path(R.home("bin"), "R"),
                  c("CMD", "INSTALL", paste0("--library=", shQuote(lib)),
                    shQuote(pkg)), stdout = log, stderr = log)
    cat(sprintf("%-20s exit=%s\n", t, rc))
    if (rc != 0) cat("   ", paste(tail(readLines(log, warn = FALSE), 4), collapse = " | "), "\n")
}

cat("\n=== loadability + export counts ===\n")
res <- list()
for (t in tars) {
    ok <- requireNamespace(t, quietly = TRUE)
    n <- if (ok) length(getNamespaceExports(t)) else 0L
    v <- if (ok) as.character(packageVersion(t)) else "-"
    cat(sprintf("  %-20s %-5s %-12s exports=%d\n", t, ok, v, n))
    res[[t]] <- list(loadable = ok, version = v, exports = n)
}
writeLines(jsonlite::toJSON(res, auto_unbox = TRUE, pretty = TRUE),
           file.path(root, "reports/aisdk-extensions-install.json"))
cat("installed:", sum(vapply(res, `[[`, logical(1), "loadable")), "/", length(tars), "\n")
