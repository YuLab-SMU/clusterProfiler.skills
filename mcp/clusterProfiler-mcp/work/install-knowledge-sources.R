#!/usr/bin/env Rscript
## Install PPT knowledge-source packages into a NEW isolated library.
## remotes::install_github fails here because already-installed Bioc packages
## carry RemoteType='bioconductor', so we download the devel tarball and run
## R CMD INSTALL directly (dependency check only, no resolver). Failures are
## logged with their exact reason and never touch the stable/devel libraries.

args_all <- commandArgs(trailingOnly = FALSE)
root <- normalizePath(dirname(dirname(sub("^--file=", "", args_all[grep("^--file=", args_all)]))))
lib <- file.path(root, "r-extra2/library")
dir.create(lib, recursive = TRUE, showWarnings = FALSE)
src <- file.path(root, "tmp/knowledge-src")
dir.create(src, recursive = TRUE, showWarnings = FALSE)

paths <- c(lib, file.path(root, "r-runtime-devel/library"),
           file.path(root, "r-extras/library"),
           file.path(root, "validation/r-lib"),
           file.path(root, "r-runtime/renv/library/macos/R-4.5/aarch64-apple-darwin20"))
.libPaths(c(paths, .libPaths()))
## R CMD INSTALL runs in a fresh process and does NOT inherit this session's
## .libPaths(); without R_LIBS it loaded the user library's GOSemSim 2.37.2
## instead of the devel 2.39.4 and DOSE 4.7.4 refused to lazy-load.
Sys.setenv(R_LIBS = paste(paths, collapse = ":"))
options(timeout = 900, download.file.method = "libcurl")
Rbin <- file.path(R.home("bin"), "R")

cat("target library:", lib, "\n\n")
repos <- c("YuLab-SMU/DOSE", "YuLab-SMU/ReactomePA", "YuLab-SMU/meshes")
status <- list()
for (repo in repos) {
  nm <- basename(repo)
  cat("=== installing", nm, "===\n")
  tar <- file.path(src, paste0(nm, "-devel.tar.gz"))
  dl <- tryCatch({
    utils::download.file(
      sprintf("https://github.com/%s/archive/refs/heads/devel.tar.gz", repo),
      tar, mode = "wb", quiet = TRUE)
    "OK"
  }, error = function(e) paste("DOWNLOAD ERROR:", conditionMessage(e)))
  if (!identical(dl, "OK")) { status[[nm]] <- dl; cat(dl, "\n"); next }
  ex <- file.path(src, nm)
  unlink(ex, recursive = TRUE)
  dir.create(ex, showWarnings = FALSE)
  utils::untar(tar, exdir = ex)
  pkgdir <- list.dirs(ex, recursive = FALSE, full.names = TRUE)[1]
  if (is.na(pkgdir) || !file.exists(file.path(pkgdir, "DESCRIPTION"))) {
    status[[nm]] <- "ERROR: no DESCRIPTION after untar"; cat(status[[nm]], "\n"); next
  }
  ver <- read.dcf(file.path(pkgdir, "DESCRIPTION"), fields = "Version")[1, 1]
  cat("  source version:", ver, "\n")
  log <- file.path(root, "reports", paste0("install-", nm, ".log"))
  t0 <- Sys.time()
  rc <- tryCatch(system2(Rbin, c("CMD", "INSTALL",
                                 paste0("--library=", shQuote(lib)),
                                 shQuote(pkgdir)),
                         stdout = log, stderr = log), error = function(e) 99L)
  res <- if (identical(as.integer(rc), 0L)) "OK" else
    paste0("INSTALL FAILED (exit ", rc, "): ",
           paste(tail(readLines(log, warn = FALSE), 4), collapse = " | "))
  cat(" ", nm, substr(res, 1, 260),
      round(as.numeric(difftime(Sys.time(), t0, units = "secs")), 1), "s\n")
  status[[nm]] <- res
  cat("  loadable:", requireNamespace(nm, quietly = TRUE), "\n")
  if (requireNamespace(nm, quietly = TRUE)) cat("  version:", as.character(packageVersion(nm)), "\n")
}

cat("\n=== summary ===\n")
for (nm in names(status)) cat(sprintf("%-12s %s\n", nm, substr(status[[nm]], 1, 300)))
cat("\ninstalled into", lib, ":\n", paste(list.files(lib), collapse = ", "), "\n")
