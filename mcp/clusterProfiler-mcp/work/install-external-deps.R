## Install the optional external dependencies into ISOLATED libraries.
## Nothing is written to r-runtime/ (the pinned 4.18.2 library) or to the
## user's default R library.

## Locate the project root from this script's own path so the same file works
## in the development checkout and in the unpacked release.
args_all <- commandArgs(trailingOnly = FALSE)
this_script <- sub("^--file=", "", args_all[grep("^--file=", args_all)][1])
root <- normalizePath(file.path(dirname(this_script), ".."), mustWork = FALSE)
devel <- file.path(root, "r-runtime-devel", "library")
extras <- file.path(root, "r-extras", "library")
extra <- file.path(root, "validation", "r-lib")
stable <- file.path(root, "r-runtime", "renv", "library", "macos",
                    "R-4.5", "aarch64-apple-darwin20")
dir.create(extras, recursive = TRUE, showWarnings = FALSE)

step <- function(label, expr) {
    cat("\n===", label, "===\n")
    tryCatch({ force(expr); cat("OK:", label, "\n") },
             error = function(e) cat("FAILED:", label, "-", conditionMessage(e), "\n"))
}

## 1. Plot-only packages go to their own library so the stable runtime never
##    sees a devel clusterProfiler/GOSemSim.
.libPaths(c(extras, devel, extra, stable, .libPaths()))
cat("plot target:", .libPaths()[1], "\n")
step("CRAN ggupset", utils::install.packages(
    "ggupset", lib = extras, repos = "https://cloud.r-project.org"))
step("CRAN ggarchery", utils::install.packages(
    "ggarchery", lib = extras, repos = "https://cloud.r-project.org"))
step("ggfun devel (exports geom_bezier)", remotes::install_github(
    "YuLab-SMU/ggfun", upgrade = "never"))

## 2. GPSAdb companion packages live next to the devel clusterProfiler.
.libPaths(c(devel, extras, extra, stable, .libPaths()))
cat("\nevidence target:", .libPaths()[1], "\n")
step("gpsadb devel", remotes::install_github(
    "YuLab-SMU/gpsadb", ref = "devel", upgrade = "never"))
step("mechgraph devel", remotes::install_github(
    "YuLab-SMU/mechgraph", ref = "devel", upgrade = "never"))

cat("\n=== installed versions ===\n")
.libPaths(c(extras, devel, extra, stable, .libPaths()))
for (p in c("ggupset", "ggarchery", "ggfun", "gpsadb", "mechgraph")) {
    cat(sprintf("  %-10s %s\n", p,
        tryCatch(as.character(utils::packageVersion(p)), error = function(e) "ABSENT")))
}
cat("DONE\n")
