## gpsadb@devel needs an aisdk.mcp that exports mcp_intent. The pinned
## installation is older, so refresh that companion package first, then retry
## gpsadb. Both go into the isolated devel library.

## Locate the project root from this script's own path.
args_all <- commandArgs(trailingOnly = FALSE)
this_script <- sub("^--file=", "", args_all[grep("^--file=", args_all)][1])
root <- normalizePath(file.path(dirname(this_script), ".."), mustWork = FALSE)
devel <- file.path(root, "r-runtime-devel", "library")
extras <- file.path(root, "r-extras", "library")
extra <- file.path(root, "validation", "r-lib")
stable <- file.path(root, "r-runtime", "renv", "library", "macos",
                    "R-4.5", "aarch64-apple-darwin20")
.libPaths(c(devel, extras, extra, stable, .libPaths()))

step <- function(label, expr) {
    cat("\n===", label, "===\n")
    tryCatch({ force(expr); cat("OK:", label, "\n") },
             error = function(e) cat("FAILED:", label, "-", conditionMessage(e), "\n"))
}

step("aisdk.mcp devel", remotes::install_github(
    "YuLab-SMU/aisdk.mcp", ref = "main", upgrade = "never"))
cat("aisdk.mcp exports mcp_intent:",
    "mcp_intent" %in% getNamespaceExports("aisdk.mcp"), "\n")
step("gpsadb devel retry", remotes::install_github(
    "YuLab-SMU/gpsadb", ref = "devel", upgrade = "never"))

cat("\n=== versions ===\n")
for (p in c("aisdk.mcp", "gpsadb", "mechgraph")) {
    cat(sprintf("  %-12s %s\n", p,
        tryCatch(as.character(utils::packageVersion(p)), error = function(e) "ABSENT")))
}
cat("DONE\n")
