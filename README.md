# clusterProfiler.skills

Agent-readable material and MCP tooling for [clusterProfiler](https://github.com/YuLab-SMU/clusterProfiler),
built from the package's publications, its pinned Bioconductor release, and its upstream devel ecosystem
(*From Enrichment to Adjudication*).

| Component | Path | Contents |
| --- | --- | --- |
| Paper skill | [`skills/clusterprofiler-papers/`](skills/clusterprofiler-papers/) | 22 files — reading guide, reviewed full texts, figures and tables of four papers |
| MCP orchestration skill | [`skills/clusterprofiler-mcp/`](skills/clusterprofiler-mcp/) | 3 files — 6-tier tool routing, ID/file contracts, four-gate adjudication workflow |
| MCP server | [`mcp/clusterProfiler-mcp/`](mcp/clusterProfiler-mcp/) | Python/R MCP server exposing **18** stable tools by default and **62** tools with all 5 optional flags |
| Coverage matrix | [`reports/`](reports/) | v3 capability coverage audit (`ppt-coverage-matrix.{md,json,html}`, `ppt-v2-v3-diff.md`) |

Every MCP tool is a thin wrapper over real upstream R packages rather than a reimplementation of
their statistics.

## Papers

- Yu G (2024). Thirteen years of clusterProfiler. *The Innovation* 5(6):100722.
  doi:[10.1016/j.xinn.2024.100722](https://doi.org/10.1016/j.xinn.2024.100722)
- Xu S, Hu E, Cai Y, et al. (2024). Using clusterProfiler to characterize multiomics data.
  *Nature Protocols* 19(11):3292–3320. doi:[10.1038/s41596-024-01020-z](https://doi.org/10.1038/s41596-024-01020-z)
- Wu T, Hu E, Xu S, et al. (2021). clusterProfiler 4.0: a universal enrichment tool for
  interpreting omics data. *The Innovation* 2(3):100141.
  doi:[10.1016/j.xinn.2021.100141](https://doi.org/10.1016/j.xinn.2021.100141)
- Yu G, Wang L-G, Han Y, He Q-Y (2012). clusterProfiler: an R package for comparing biological
  themes among gene clusters. *OMICS* 16(5):284–287.
  doi:[10.1089/omi.2011.0118](https://doi.org/10.1089/omi.2011.0118)

## Use the skills

Copy or symlink `skills/clusterprofiler-papers/` and `skills/clusterprofiler-mcp/` into your
agent's skills directory (for example `~/.agents/skills/`). Neither skill has runtime dependencies:
markdown, JPEG, and CSV only.

- `clusterprofiler-papers` routes an agent via `references/index.md` to bounded passages in
  `references/paper.md` and `references/supplement.md`, plus publisher artwork and tables in `assets/`.
- `clusterprofiler-mcp` guides tool selection across all six activation tiers, enforces strict ID
  and delimiter contracts (e.g. `SYMBOL` for GPSAdb, bare Entrez for `nse_kegg`, TSV for
  `enrich_custom_sets`), and encodes the four-gate mechanism adjudication workflow.

## Use the MCP server

```bash
cd mcp/clusterProfiler-mcp
python3 -m venv .venv && .venv/bin/pip install -r src/requirements.txt

# Option A — Pinned renv baseline (default, 18 stable tools)
Rscript -e 'renv::restore(project = "r-runtime", library = "r-runtime/renv/library", prompt = FALSE)'
.venv/bin/python src/project_mcp.py

# Option B — Bring-Your-Own-R (skip renv, auto-mount tools matching your existing R environment)
P2A_EXECUTOR=user P2A_AUTO_DISCOVER=1 .venv/bin/python src/project_mcp.py

# Option C — Offload R compute to user conda / Docker / SSH cluster
P2A_EXECUTOR=conda P2A_CONDA_ENV=bioinfo P2A_AUTO_DISCOVER=1 .venv/bin/python src/project_mcp.py
P2A_EXECUTOR=docker P2A_DOCKER_IMAGE=bioconductor/clusterprofiler:latest .venv/bin/python src/project_mcp.py
P2A_EXECUTOR=ssh P2A_SSH_HOST=user@hpc-node .venv/bin/python src/project_mcp.py

# Option D — Stateless Streamable HTTP (live R + inline PNG/CSV + zero temp dir leaks)
P2A_TRANSPORT=streamable-http P2A_STATELESS_HTTP=1 P2A_STATELESS_ARTIFACTS=1 \
  P2A_EXECUTOR=user P2A_AUTO_DISCOVER=1 .venv/bin/python src/project_mcp.py

# Option E — Zero-compute stateless HTTP control plane (no R on server; validates + emits runnable plans)
P2A_TRANSPORT=streamable-http P2A_STATELESS_HTTP=1 P2A_EXECUTOR=plan P2A_ALL_TOOLS=1 \
  .venv/bin/python src/project_mcp.py
```

The default server exposes **18 stable tools** backed by `r-runtime/renv.lock` (26 packages,
`clusterProfiler 4.18.2` / Bioconductor 3.22). Five opt-in environment flags mount additional tiers
in isolated R libraries without touching the stable baseline:

| Flag | Added tools | Scope |
| --- | --- | --- |
| *(default)* | 18 | Core GO/KEGG/MKEGG/WikiPathways/custom ORA & GSEA, `compareCluster`, `simplify`, `plot_ora`, ID mapping, GMT/GSON |
| `P2A_EXTRA_PLOTS=1` | +2 | `plot_ora_view` (8 ORA views) + `plot_gsea_view` (`gseaplot2`, `ridgeplot`, `gsearank`, `dotplot`) |
| `P2A_DEVEL_RUNTIME=1` | +18 | `clusterProfiler 4.21.6`: `nse*`/`mnse_go`, STRING PPI, multi-omics fusion, four-gate mechanism adjudication, GPSAdb verification, LLM `interpret_*` |
| `P2A_KNOWLEDGE_SOURCES=1` | +5 | Isolated `r-extra2` subprocess: `DOSE 4.7.4` (`enrich_do`/`gse_do`), `meshes` (`enrich_mesh`/`gse_mesh`), `reactome.db` (`build_reactome_sets`) |
| `P2A_V4=1` | +13 | Isolated `r-extra3`: `design_ranked_gsea`, GSON/MSigDB, `MicrobiomeProfiler` (10 sets), `mechgraph`, semantic modules, multi-agent interpret, `aisdk.acp` + 12 extensions, SHA-256 `session_ledger`, `enrichit` benchmark |
| `P2A_SPATIAL=1` | +6 | Disclosed scope extension: GSVA x4 scoring, Moran's I / LISA / Lee's L, direct `SVP` S4 pipeline, `evaluate_discovery`, `spatial_to_prior`, `map_cross_species` |

See [`mcp/clusterProfiler-mcp/USAGE.md`](mcp/clusterProfiler-mcp/USAGE.md) for full documentation,
[`mcp/clusterProfiler-mcp/work/runtime-manifest.json`](mcp/clusterProfiler-mcp/work/runtime-manifest.json)
for exact isolated and host R package versions, and run
`python3 mcp/clusterProfiler-mcp/work/doctor.py` to verify your local environment.

Client configuration (default 18-tool server):

```json
{
  "mcpServers": {
    "clusterProfiler": {
      "command": "/absolute/path/to/.venv/bin/python",
      "args": ["/absolute/path/to/clusterProfiler-mcp/src/project_mcp.py"]
    }
  }
}
```

## What was verified

- **Paper skill.** `paper_bundle.py verify --strict` exits 0 with status `reviewed_with_limitations`.
  Every page of the four sources carries a page-specific review note, and all figures come from
  publisher artwork.
- **Stable baseline (18 tools).** 22 acceptance cases passing in three independent setups (project,
  clean R library, and space-containing path), verified row-by-row against direct `Rscript` calls in
  two independent rounds (R 4.5.2 / Bioc 3.22 / `clusterProfiler 4.18.2`).
- **Full 62-tool expansion.** Audited against the 33-slide v3 *From Enrichment to Adjudication* deck
  in [`reports/ppt-coverage-matrix.md`](reports/ppt-coverage-matrix.md): **40/40 = 100.0%** core
  toolifiable chain and **44/49 = 89.8%** under the disclosed spatial scope extension (strict v3
  baseline snapshot preserved at 81.6% / 100.0%). End-to-end 11-step chain passed 11/11 (including
  3 level-A GPSAdb verifications and genuine LLM closed-loop interpretation); v4 (17/17), v5 (2/2),
  v6 MeSH (2/2), v7 spatial (5 ok / 1 external BioMart blocker), and post-audit gap fixes (11/11:
  4 GSEA views + mouse `org.Mm.eg.db` + decoupled DO/MeSH/Reactome) all verified live over MCP stdio.
- **Compute-decoupled & stateless modes.** Verified 5/5 in `verify_decoupled_modes.py`: default
  `renv` stdio (18 tools), Bring-Your-Own-R `P2A_EXECUTOR=user` + `P2A_AUTO_DISCOVER=1` (auto-mounts
  available tiers without `renv`), zero-compute `P2A_EXECUTOR=plan` (62 tools with parameter
  validation and remote path pass-through), stateless Streamable HTTP with inline base64 PNG/CSV
  and immediate temp-dir cleanup (`temp_leftovers = 0`), and stateless HTTP plan control plane.

## Limitations

- The full texts of three papers come from PMC HTML printings (publisher PDFs return 403); their
  artwork nevertheless comes from publisher files. The Nature Protocols 2024 PDF is author-supplied.
- Validated on macOS arm64 (R 4.5.2 / Bioconductor 3.22). Optional tiers (`L1`–`L5`) require
  building the isolated libraries with the installers in `mcp/clusterProfiler-mcp/work/` plus the
  host Bioconductor/CRAN packages listed in `runtime-manifest.json`.
- `enrich_kegg`, `gsea_kegg`, WikiPathways, GPSAdb, STRING, and BioMart rely on live online services
  (and `map_cross_species` / full human STRING downloads can be blocked by restrictive proxies).
- `ReactomePA` is incompatible with `DOSE 4.7.4`; Reactome is served via `build_reactome_sets`
  (`reactome.db`) piped into `enrich_custom_sets`. `dsea()` and `Rho` are explicitly labelled
  equivalents (`design_ranked_gsea`, `session_ledger`).

## Licence and provenance

clusterProfiler is Artistic-2.0; annotation data carries its own Bioconductor and KEGG terms. See
`mcp/clusterProfiler-mcp/THIRD_PARTY.md`. The paper texts and figures remain under their
publishers' copyright and are reproduced here for reference alongside the corresponding citations;
the code in `mcp/` is distributed under the terms of the upstream package.
