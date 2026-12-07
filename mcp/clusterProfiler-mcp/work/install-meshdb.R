## Install a COMPLETE organism-specific MeSHDb for meshes::enrichMeSH / gseMeSH.
##
## Why this source: Bioc 3.22 no longer ships MeSH.Hsa.eg.db, and the two
## AnnotationHub copies (AH121659 / AH121907) are ~5 GB SQLite files that the
## local proxy truncates to <1% -- loadDb then reports "database disk image is
## malformed". Bioc 3.10 still publishes the original annotation package
## (MeSH.Hsa.eg.db 1.13.0, 2019) as a 550 MB tarball whose sqlite is ~2.7 GB
## and internally COMPLETE. GenDOO's original tab files are HTTP 503.
##
## The tarball download itself may also be truncated at the gzip trailer, but
## `untar` writes the sqlite before that point, so we verify the sqlite header
## (page_size * page_count == file size) instead of trusting the gzip status.
##
## Resulting path (also the dispatcher default):
##   r-extra2/library/MeSH.Hsa.eg.db/inst/extdata/MeSH.Hsa.eg.db.sqlite
## Override at runtime with P2A_MESH_DB.

args_all <- commandArgs(trailingOnly = FALSE)
root <- normalizePath(dirname(dirname(sub("^--file=", "", args_all[grep("^--file=", args_all)]))))
lib <- file.path(root, "r-extra2/library")
dbdir <- file.path(lib, "MeSH.Hsa.eg.db", "inst", "extdata")
dir.create(dbdir, showWarnings = FALSE, recursive = TRUE)
dest <- file.path(dbdir, "MeSH.Hsa.eg.db.sqlite")
url <- paste0("https://bioconductor.org/packages/3.10/data/annotation/",
              "src/contrib/MeSH.Hsa.eg.db_1.13.0.tar.gz")
tar <- file.path(root, "tmp/v6-src/MeSH.Hsa.eg.db_1.13.0.tar.gz")
dir.create(dirname(tar), showWarnings = FALSE, recursive = TRUE)

.libPaths(c(lib,
            file.path(root, "r-runtime-devel/library"),
            file.path(root, "r-extras/library"),
            file.path(root, "validation/r-lib"),
            file.path(root, "r-runtime/renv/library/macos/R-4.5/aarch64-apple-darwin20"),
            .libPaths()))
options(timeout = 1800, download.file.method = "libcurl")

sqlite_complete <- function(p) {
    if (!file.exists(p)) return(FALSE)
    h <- readBin(p, "raw", 100)
    if (!identical(rawToChar(h[1:16]), "SQLite format 3")) return(FALSE)
    ps <- readBin(h[17:18], "integer", size = 2, endian = "big", signed = FALSE)
    n  <- readBin(h[29:32], "integer", size = 4, endian = "big", signed = FALSE)
    as.double(ps) * as.double(n) == file.size(p)
}

if (!sqlite_complete(dest)) {
    cat("downloading", url, "\n")
    try(utils::download.file(url, tar, mode = "wb", quiet = TRUE), silent = TRUE)
    if (!file.exists(tar)) stop("tarball download failed")
    cat("tarball bytes:", file.size(tar), "\n")
    ## A truncated gzip trailer still yields a complete sqlite member.
    try(utils::untar(tar, files = "MeSH.Hsa.eg.db/inst/extdata/MeSH.Hsa.eg.db.sqlite",
                     exdir = file.path(root, "tmp/v6-src/meshdb")), silent = TRUE)
    cand <- file.path(root, "tmp/v6-src/meshdb/MeSH.Hsa.eg.db/inst/extdata",
                      "MeSH.Hsa.eg.db.sqlite")
    if (!sqlite_complete(cand)) stop("extracted sqlite is incomplete")
    file.copy(cand, dest, overwrite = TRUE)
}
if (!sqlite_complete(dest)) stop(paste0("MeSHDb sqlite incomplete: ", dest))
cat("MeSHDb sqlite:", dest, "bytes:", file.size(dest), "\n")

if (!requireNamespace("MeSHDbi", quietly = TRUE)) stop("MeSHDbi not installed")
db <- MeSHDbi::MeSHDb(dbfile = dest)
cat("class:", paste(class(db), collapse = "/"), "\n")
cat("keytypes:", paste(AnnotationDbi::keytypes(db), collapse = ", "), "\n")
if (!requireNamespace("RSQLite", quietly = TRUE)) stop("RSQLite not installed")
con <- RSQLite::dbConnect(RSQLite::SQLite(), dbname = dest, flags = RSQLite::SQLITE_RO)
n <- RSQLite::dbGetQuery(con, "SELECT count(*) n FROM DATA")$n[1]
cat("DATA rows:", format(n, big.mark = ","), "\n")
RSQLite::dbDisconnect(con)
cat("OK: MeSH enrichment is ready\n")
