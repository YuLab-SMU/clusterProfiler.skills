#!/bin/bash
# Upgrade the isolated devel clusterProfiler 4.21.4.050 -> 4.21.6 (upstream devel).
# Re-runnable and reversible: the installed package is backed up before install,
# and restored automatically if the new build fails to load or loses exports.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LIB="$ROOT/r-runtime-devel/library"
SRC="$ROOT/tmp/devel-src/clusterProfiler-devel"
BACKUP="$ROOT/tmp/devel-src/clusterProfiler-installed-backup"
ARCHIVE="$ROOT/work/clusterProfiler-4.21.4.050"
RSCRIPT="${RSCRIPT:-/usr/local/bin/Rscript}"
RBIN="${RBIN:-/usr/local/bin/R}"

echo "== source =="
if [ ! -f "$SRC/DESCRIPTION" ]; then
  mkdir -p "$ROOT/tmp/devel-src"
  curl -L -sS -m 180 \
    https://github.com/YuLab-SMU/clusterProfiler/archive/refs/heads/devel.tar.gz \
    -o "$ROOT/tmp/devel-src/clusterProfiler-devel.tar.gz"
  tar -xzf "$ROOT/tmp/devel-src/clusterProfiler-devel.tar.gz" -C "$ROOT/tmp/devel-src"
fi
grep -E "^(Package|Version):" "$SRC/DESCRIPTION"
NEW_VERSION="$(grep -E '^Version:' "$SRC/DESCRIPTION" | sed 's/^Version: *//')"

echo "== backup installed 4.21.4.050 =="
if [ -d "$LIB/clusterProfiler" ] && [ ! -d "$BACKUP" ]; then
  cp -R "$LIB/clusterProfiler" "$BACKUP"
  echo "backed up to $BACKUP"
else
  echo "backup already exists or no installed package; keeping current state"
fi

echo "== install $NEW_VERSION into $LIB =="
"$RSCRIPT" -e 'q(status=0)' >/dev/null
"$RBIN" CMD INSTALL --library="$LIB" "$SRC" > "$ROOT/reports/devel-upgrade-install.log" 2>&1 || {
  echo "INSTALL FAILED; restoring backup"
  rm -rf "$LIB/clusterProfiler"
  cp -R "$BACKUP" "$LIB/clusterProfiler"
  tail -20 "$ROOT/reports/devel-upgrade-install.log"
  exit 1
}
tail -4 "$ROOT/reports/devel-upgrade-install.log"

echo "== verify load + new exports =="
EXTRA="$ROOT/r-extras/library"
VALID="$ROOT/validation/r-lib"
STABLE="$ROOT/r-runtime/renv/library/macos/R-4.5/aarch64-apple-darwin20"
if ! RSCRIPT_LIBS="$LIB:$EXTRA:$VALID:$STABLE" "$RSCRIPT" - "$LIB" "$EXTRA" "$VALID" "$STABLE" <<'RS'
args <- commandArgs(trailingOnly = TRUE)
.libPaths(c(args[1], args[2], args[3], args[4], .libPaths()))
suppressPackageStartupMessages(library(clusterProfiler))
cat("loaded version:", as.character(packageVersion("clusterProfiler")), "\n")
ns <- asNamespace("clusterProfiler")
required <- c("interpret", "adjudicate", "evidence", "pathway_evidence",
              "mechanism_preflight", "mechanism_report", "mechanism_writable",
              "mechanism_discover", "mechanism_reproduction",
              "nseGO", "nseKEGG", "nseMKEGG", "mnseGO", "reduce_redundancy",
              "enrichGO", "gseGO", "simplify", "compareCluster")
ok <- vapply(required, function(f) exists(f, where = ns, inherits = FALSE), logical(1))
for (f in required) cat(sprintf("  %-24s %s\n", f, ok[[f]]))
if (!all(ok)) quit(status = 1)
cat("all required functions present\n")
RS
then
  echo "VERIFY FAILED; restoring backup"
  rm -rf "$LIB/clusterProfiler"
  cp -R "$BACKUP" "$LIB/clusterProfiler"
  exit 1
fi

echo "== archive old source snapshot =="
if [ -d "$ROOT/work/clusterProfiler" ] && [ ! -d "$ARCHIVE" ]; then
  mv "$ROOT/work/clusterProfiler" "$ARCHIVE"
fi
if [ ! -d "$ROOT/work/clusterProfiler" ]; then
  cp -R "$SRC" "$ROOT/work/clusterProfiler"
fi
grep -E "^Version:" "$ROOT/work/clusterProfiler/DESCRIPTION"

echo "UPGRADE OK ($NEW_VERSION); backup kept at $BACKUP"
