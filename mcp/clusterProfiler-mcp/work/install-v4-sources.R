## Install the v3-deck infrastructure packages into a THIRD isolated library.
##
## Why a separate library: DOSE 4.7.4 (in r-extra2) removed `geneID`, which
## clusterProfiler 4.21.6 still imports. Putting r-extra2 on the global
## R_LIBS breaks the whole devel runtime. r-extra3 therefore never contains
## DOSE, and every dispatcher that uses it sets .libPaths() explicitly.
##
## MicrobiomeProfiler needs four CRAN packages that the project does not ship
## (config / golem / shinyWidgets / shinycustomloader). aisdk.acp only needs
## packages already present. Both are installed from pinned source tarballs.

args_all <- commandArgs(trailingOnly = FALSE)
root <- normalizePath(dirname(dirname(sub("^--file=", "", args_all[grep("^--file=", args_all)]))))
lib3 <- file.path(root, "r-extra3/library")
dir.create(lib3, showWarnings = FALSE, recursive = TRUE)

paths <- c(lib3,
           file.path(root, "r-runtime-devel/library"),
           file.path(root, "r-extras/library"),
           file.path(root, "validation/r-lib"),
           file.path(root, "r-runtime/renv/library/macos/R-4.5/aarch64-apple-darwin20"))
.libPaths(c(paths, .libPaths()))
## R CMD INSTALL runs in a child process and does NOT inherit .libPaths().
Sys.setenv(R_LIBS = paste(c(paths, .libPaths()), collapse = ":"))
options(timeout = 1800, download.file.method = "libcurl", repos = "https://cloud.r-project.org")

src <- file.path(root, "tmp/v4-src")
cran <- c("config", "golem", "shinyWidgets", "shinycustomloader")
need <- cran[!vapply(cran, requireNamespace, logical(1), quietly = TRUE)]
cat("CRAN deps missing:", paste(need, collapse = ", "), "\n")
if (length(need)) {
    for (p in need) {
        cat("== install.packages(", p, ")\n")
        try(utils::install.packages(p, lib = lib3, quiet = TRUE), silent = TRUE)
    }
}
cat("CRAN deps now present:",
    paste(vapply(cran, function(p) if (requireNamespace(p, quietly = TRUE)) "yes" else "NO",
                 character(1)), collapse = "/"), "\n")

install_dir <- function(subdir, label) {
    d <- file.path(src, subdir)
    if (!dir.exists(d)) { cat(label, "source dir missing\n"); return(invisible(FALSE)) }
    pkgs <- list.dirs(d, recursive = FALSE, full.names = TRUE)
    pkgs <- pkgs[dir.exists(file.path(pkgs, "R")) &
                 file.exists(file.path(pkgs, "DESCRIPTION"))]
    if (!length(pkgs)) { cat(label, "no package found\n"); return(invisible(FALSE)) }
    pkg <- pkgs[1]
    log <- file.path(root, "reports", paste0("install-", label, ".log"))
    rc <- system2(file.path(R.home("bin"), "R"),
                  c("CMD", "INSTALL", paste0("--library=", shQuote(lib3)),
                    shQuote(pkg)), stdout = log, stderr = log)
    cat(label, "install exit:", rc, "\n")
    cat(paste(tail(readLines(log, warn = FALSE), 5), collapse = "\n"), "\n")
    invisible(rc == 0)
}

install_dir("mp", "MicrobiomeProfiler")
install_dir("acp", "aisdk.acp")

for (p in c("MicrobiomeProfiler", "aisdk.acp")) {
    ok <- requireNamespace(p, quietly = TRUE)
    cat(p, "loadable:", ok, if (ok) as.character(packageVersion(p)) else "", "\n")
    if (ok && p == "MicrobiomeProfiler") {
        cat("  datasets:", paste(utils::head(MicrobiomeProfiler::available_datasets()$dataset, 12),
                                collapse = ", "), "\n")
    }
    if (ok && p == "aisdk.acp") {
        cat("  exports:", paste(utils::head(getNamespaceExports(p), 16), collapse = ", "), "\n")
    }
}
