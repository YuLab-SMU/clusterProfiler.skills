#!/usr/bin/env python3
"""clusterProfiler MCP server.

Mounts the tool modules generated from the YuLab-SMU/clusterProfiler repository.
All scientific computation runs in the pinned R package; this process only
validates inputs, invokes the R dispatchers and serialises their results.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from fastmcp import FastMCP

SRC = Path(__file__).resolve().parent
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

TOOLS = SRC / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from tools import (compare_clusters, enrichment_ora, extra_backends,  # noqa: E402
                   gene_sets, gsea, id_mapping, postprocess)

mcp = FastMCP("clusterProfiler")

mcp.mount(enrichment_ora.mcp)
mcp.mount(gsea.mcp)
mcp.mount(compare_clusters.mcp)
mcp.mount(id_mapping.mcp)
mcp.mount(extra_backends.mcp)
mcp.mount(postprocess.mcp)
mcp.mount(gene_sets.mcp)

## Optional devel-runtime capabilities (clusterProfiler >= 4.21.x). Guarded by
## an explicit flag so a missing/partial devel runtime can never break the
## 18 tools delivered against the pinned 4.18.2 / Bioc 3.22 library.
if os.environ.get("P2A_DEVEL_RUNTIME") == "1":
    from tools import (devel_evidence, devel_extra,  # noqa: E402
                       devel_interpret, devel_mechanism, devel_network)
    mcp.mount(devel_mechanism.mcp)
    mcp.mount(devel_network.mcp)
    mcp.mount(devel_interpret.mcp)
    mcp.mount(devel_evidence.mcp)
    mcp.mount(devel_extra.mcp)

## Alternative knowledge sources (DOSE 4.7.4 / meshes / reactome.db). These
## live in a separate r-extra2 library and run in an isolated R process that
## never loads clusterProfiler, because DOSE 4.7.4 removed the geneID export
## that clusterProfiler imports. Guarded by its own flag.
if os.environ.get("P2A_KNOWLEDGE_SOURCES") == "1":
    from tools import devel_knowledge  # noqa: E402
    mcp.mount(devel_knowledge.mcp)

## Round-4 v3-deck capabilities (design-aware ranking, GSON objects,
## microbiome/metabolome sets, mechgraph, multi-agent interpretation, ACP
## external agents, orchestration and session provenance). Uses r-extra3 but
## never r-extra2, so DOSE 4.7.4 cannot break clusterProfiler 4.21.6.
if os.environ.get("P2A_V4") == "1":
    from tools import v4_capabilities  # noqa: E402
    mcp.mount(v4_capabilities.mcp)

## Round-7 SCOPE EXTENSION: spatial / single-cell and evaluation capabilities
## that the v3 deck marks as an independent project or research protocol.
## Kept behind its own flag because it uses a different input contract
## (expression matrix + spot coordinates) and is reported as a separately
## disclosed coverage extension, not part of the strict 49-item baseline.
if os.environ.get("P2A_SPATIAL") == "1":
    from tools import spatial_capabilities  # noqa: E402
    mcp.mount(spatial_capabilities.mcp)

## Optional extra enrichplot views. Independent of the devel runtime: these
## only need the stable enrichplot package, but stay behind an explicit flag so
## the default server keeps exactly the 18 verified tools.
if os.environ.get("P2A_EXTRA_PLOTS") == "1":
    from tools import extra_plots  # noqa: E402
    mcp.mount(extra_plots.mcp)


if __name__ == "__main__":
    mcp.run()
