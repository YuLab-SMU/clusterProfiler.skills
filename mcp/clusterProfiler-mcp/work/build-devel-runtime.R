## Build an ISOLATED devel runtime for the PPT-era clusterProfiler (4.21.x).
## This script NEVER writes to r-runtime/ (the pinned 4.18.2 library); the
## existing 18 MCP tools keep working unchanged. Switch runtimes with
## P2A_R_LIBRARY / P2A_R_PROJECT, which src/tools/_runtime.py already honours.

## Locate the project root from this script's own path.
args_all <- commandArgs(trailingOnly = FALSE)
this_script <- sub("^--file=", "", args_all[grep("^--file=", args_all)][1])
root <- normalizePath(file.path(dirname(this_script), ".."), mustWork = FALSE)
devel_lib <- file.path(root, "r-runtime-devel", "library")
stable_lib <- file.path(root, "r-runtime", "renv", "library", "macos",
                        "R-4.5", "aarch64-apple-darwin20")
extra_lib <- file.path(root, "validation", "r-lib")
dir.create(devel_lib, recursive = TRUE, showWarnings = FALSE)
.libPaths(c(devel_lib, extra_lib, stable_lib, .libPaths()))
cat("target library:", .libPaths()[1], "\n")

step <- function(label, expr) {
    cat("\n===", label, "===\n")
    tryCatch({ force(expr); cat("OK:", label, "\n") },
             error = function(e) cat("FAILED:", label, "-", conditionMessage(e), "\n"))
}

## 1. GOSemSim devel: Bioc 3.22's 2.36.0 does not export get_organism, which
##    the 4.21.x clusterProfiler needs.
step("GOSemSim devel from GitHub", {
    remotes::install_github("YuLab-SMU/GOSemSim", upgrade = "never")
})

## 2. enrichit >= 0.1.6 (DESCRIPTION Imports). The validation library only has 0.1.3.
step("enrichit >= 0.1.6 from GitHub", {
    remotes::install_github("YuLab-SMU/enrichit", upgrade = "never")
})

## 3. Install the local devel checkout without building quarto vignettes.
step("clusterProfiler devel from local checkout", {
    rbin <- file.path(R.home("bin"), "R")
    status <- system2(rbin, c("CMD", "INSTALL",
                              "--no-build-vignettes",
                              paste0("--library=", shQuote(devel_lib)),
                              shQuote(file.path(root, "work", "clusterProfiler"))))
    if (status != 0L) stop(paste("R CMD INSTALL exit status", status))
})

## 4. Verify the devel API is really loadable.
cat("\n=== verification ===\n")
v <- tryCatch(as.character(packageVersion("clusterProfiler", lib.loc = devel_lib)),
              error = function(e) paste("NOT INSTALLED:", conditionMessage(e)))
cat("clusterProfiler version:", v, "\n")
cat("GOSemSim exports get_organism:",
    tryCatch("get_organism" %in% getNamespaceExports("GOSemSim"),
             error = function(e) FALSE), "\n")
cat("enrichit version:",
    tryCatch(as.character(packageVersion("enrichit")), error = function(e) "MISSING"), "\n")
ns <- tryCatch(asNamespace("clusterProfiler"), error = function(e) NULL)
if (!is.null(ns)) {
    for (f in c("interpret", "adjudicate", "evidence", "mechanism_preflight",
                "mechanism_discover", "mechanism_report", "pathway_evidence",
                "nseGO", "nseKEGG", "dsea", "enrichGO", "gseGO")) {
        cat(sprintf("  %-22s %s\n", f, exists(f, where = ns, inherits = FALSE)))
    }
}
cat("\nDONE\n")
