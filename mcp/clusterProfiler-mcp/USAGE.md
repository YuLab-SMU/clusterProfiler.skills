# clusterProfiler MCP server

Turns the [YuLab-SMU/clusterProfiler](https://github.com/YuLab-SMU/clusterProfiler) R package
into MCP tools, so an agent can run enrichment analysis through the package's own public API.

- Source revision: `YuLab-SMU/clusterProfiler` @ `RELEASE_3_22`
  (`1e8b585586a9319bbd366cf27955f565eac380ea`), package version **4.18.2**
- Bioconductor **3.22**, R **4.5.2** (tested on macOS arm64)

Every scientific computation is executed by the pinned R package. The Python layer only
validates inputs, calls `Rscript`, and serialises the CSV artifacts the R side writes.

## Delivered tools

| Tool | Upstream call | What it does |
| --- | --- | --- |
| `enrich_go` | `clusterProfiler::enrichGO` | GO over-representation analysis of a gene list |
| `enrich_kegg` | `clusterProfiler::enrichKEGG` | KEGG pathway over-representation analysis (online KEGG data) |
| `enrich_kegg_module` | `clusterProfiler::enrichMKEGG` | KEGG module over-representation analysis |
| `enrich_wikipathways` | `clusterProfiler::enrichWP` | WikiPathways over-representation analysis (live library) |
| `classify_go_levels` | `clusterProfiler::groupGO` | direct GO classification at a chosen level (no test) |
| `enrich_custom_sets` | `clusterProfiler::enricher` | ORA against user-supplied TERM2GENE/TERM2NAME files |
| `gsea_go` | `clusterProfiler::gseGO` | GO gene set enrichment of a ranked list |
| `gsea_kegg` | `clusterProfiler::gseKEGG` | KEGG pathway gene set enrichment |
| `gsea_kegg_module` | `clusterProfiler::gseMKEGG` | KEGG module gene set enrichment |
| `gsea_wikipathways` | `clusterProfiler::gseWP` | WikiPathways gene set enrichment |
| `compare_clusters` | `clusterProfiler::compareCluster` | per-cluster enrichment across gene clusters |
| `simplify_go` | `clusterProfiler::simplify` | reduce redundant GO terms after ORA (returns before/after counts, `measure` = Wang/Resnik/Rel/Jiang/Lin) |
| `plot_ora` | `enrichplot::dotplot` / `barplot` | dot or bar plot of an ORA result, saved as PNG |
| `map_gene_ids` | `clusterProfiler::bitr` | identifier mapping between key types |
| `list_key_types` | `clusterProfiler::idType` | key types an OrgDb supports |
| `load_gmt` | `clusterProfiler::read.gmt` | load a GMT library as a reusable TERM2GENE table |
| `build_go_sets` | `clusterProfiler::gson_GO` | build the GO gene set library for an OrgDb |
| `build_kegg_sets` | `clusterProfiler::gson_KEGG` | build the KEGG pathway gene set library |

Every result carries `rows` (or `sets` for the library tools), `columns`, a `preview` (first 25
rows), and `artifacts` (absolute paths to the complete CSV/TSV, plus a PNG for `plot_ora`).
`plot_ora` is the only tool that returns an image; the plotting is done by enrichplot itself,
not by the wrapper.

## Requirements

- R 4.2+ with the package set recorded in `r-runtime/renv.lock` (built and tested on 4.5.2).
  The lockfile pins `clusterProfiler` 4.18.2, `org.Hs.eg.db` 3.22.0, `GO.db` 3.22.0,
  `enrichplot` 1.30.5, `DOSE` 4.4.0, `GOSemSim` 2.36.0, `fgsea` 1.36.2 and their closure.
- Python 3.11+ with `fastmcp` (see `src/requirements.txt`).
- Network access for `enrich_kegg` / `gsea_kegg` unless you pass `use_internal_data=True`
  and have an offline KEGG snapshot.

## Install

```bash
# 1. Python runtime
python3 -m venv .venv
.venv/bin/pip install -r src/requirements.txt

# 2. R runtime (independent library restored from the lockfile)
Rscript -e 'install.packages("renv", repos = "https://cloud.r-project.org")'
Rscript -e 'renv::restore(project = "r-runtime", library = "r-runtime/renv/library",
                          prompt = FALSE, clean = TRUE)'
```

`renv::restore()` needs write access to `r-runtime/`. On a shared cluster, restore into
your own `renv` library path and point `P2A_R_LIBRARY` at it instead.

## Start the server

```bash
# Default: stdio + pinned renv (18 tools)
.venv/bin/python src/project_mcp.py

# Bring-Your-Own-R: reuse user's existing R environment and auto-mount available tiers
P2A_EXECUTOR=user P2A_AUTO_DISCOVER=1 .venv/bin/python src/project_mcp.py

# Conda / Docker / SSH remote user compute
P2A_EXECUTOR=conda P2A_CONDA_ENV=bioinfo P2A_AUTO_DISCOVER=1 .venv/bin/python src/project_mcp.py
P2A_EXECUTOR=docker P2A_DOCKER_IMAGE=bioconductor/clusterprofiler:latest .venv/bin/python src/project_mcp.py
P2A_EXECUTOR=ssh P2A_SSH_HOST=user@hpc-node .venv/bin/python src/project_mcp.py

# Stateless Streamable HTTP (live execution + inline PNG/CSV + zero temp dir leaks)
P2A_TRANSPORT=streamable-http P2A_STATELESS_HTTP=1 P2A_STATELESS_ARTIFACTS=1 \
  P2A_EXECUTOR=user P2A_AUTO_DISCOVER=1 .venv/bin/python src/project_mcp.py

# Zero-compute stateless HTTP control plane (no R installed on server; validates + emits runnable plans)
P2A_TRANSPORT=streamable-http P2A_STATELESS_HTTP=1 P2A_EXECUTOR=plan P2A_ALL_TOOLS=1 \
  .venv/bin/python src/project_mcp.py
```

Environment variables (all optional):

| Variable | Meaning |
| --- | --- |
| `P2A_EXECUTOR` | Execution backend: `renv` (default pinned library), `user` (Bring-Your-Own-R, skips renv), `conda` (`P2A_CONDA_ENV`), `docker` (`P2A_DOCKER_IMAGE`), `ssh` (`P2A_SSH_HOST`), or `plan` (zero-compute stateless plan) |
| `P2A_AUTO_DISCOVER` | `1` probes the configured R environment at startup and automatically mounts available optional tiers |
| `P2A_ALL_TOOLS` | `1` mounts all 62 tools without probing (useful with `P2A_EXECUTOR=plan`) |
| `P2A_TRANSPORT` | `stdio` (default) or `streamable-http` (ASGI factory also exposed at `project_mcp:create_http_app`) |
| `P2A_STATELESS_HTTP` | `1` (default for HTTP) enables FastMCP `stateless_http=True` with JSON responses (`P2A_HOST`, `P2A_PORT`, `P2A_HTTP_PATH`) |
| `P2A_STATELESS_ARTIFACTS` | `1` inlines generated PNGs (base64) and text tables (up to `P2A_INLINE_MAX_BYTES`, default 512 KB) and deletes per-call temp directories immediately |
| `P2A_RSCRIPT` | `Rscript` executable to use (default: first on `PATH`) |
| `P2A_R_LIBRARY` | absolute R library to put first on `.libPaths()` (clean/relocated runtimes) |
| `P2A_R_PROJECT` | renv project root; defaults to the package's own `r-runtime/` |
| `P2A_OUTPUT_ROOT` | directory for per-call artifact folders (default: system temp) |
| `P2A_R_TIMEOUT` | per-call timeout in seconds (default 900) |
| `P2A_DEVEL_RUNTIME` | `1` mounts the devel-runtime tools (needs `r-runtime-devel/library` and `R_LIBS`) |
| `P2A_EXTRA_PLOTS` | `1` mounts `plot_ora_view` and `plot_gsea_view`; independent of the devel runtime |
| `P2A_KNOWLEDGE_SOURCES` | `1` mounts the DOSE / meshes / reactome.db tools; needs the isolated `r-extra2/library` |
| `P2A_V4` | `1` mounts the 13 round-4/5 v3-deck tools; needs the isolated `r-extra3/library` |
| `P2A_SPATIAL` | `1` mounts the six round-7/8 spatial/evaluation tools (disclosed scope extension) |
| `P2A_EXTRAS_LIB` / `P2A_DEVEL_LIB` / `P2A_EXTRA2_LIB` / `P2A_EXTRA3_LIB` / `P2A_MESH_DB` | optional path overrides for relocated isolated libraries and MeSH SQLite |
| `P2A_LLM_API_KEY` / `P2A_LLM_BASE_URL` / `P2A_LLM_CONFIG` | LLM credentials; see the caveats section |

Run `clusterProfiler-env/bin/python work/doctor.py` to audit all six tiers, isolated libraries, host R packages (`work/runtime-manifest.json`), MeSH SQLite integrity, skills, and live MCP tool counts.

## Client configuration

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

## Input formats

- **Gene list**: JSON array of identifier strings in the key type you name (`enrich_go`,
  `enrich_kegg`, `classify_go_levels`, `map_gene_ids`, `enrich_custom_sets`).
- **Ranked list** (`gsea_go`, `gsea_kegg`): a two-column CSV/TSV with header,
  column 1 = identifier, column 2 = numeric statistic (e.g. log2 fold change). Unsorted input
  is sorted decreasing by the wrapper, matching the upstream contract.
- **TERM2GENE** (`enrich_custom_sets`): header-delimited file with columns `term`, `gene`;
  **TERM2NAME** optional, columns `term`, `name`.
- **Clusters** (`compare_clusters`): header-delimited file with columns `cluster`, `gene`.
  Group labels come from this file; the wrapper never invents them.

## Reproducibility notes

- `gsea_go` / `gsea_kegg` apply `set.seed(seed)` (default `0`) before the upstream call, because
  fgsea's multilevel p-values depend on the RNG. Identical inputs and seed reproduce the table;
  without a seed, repeated upstream runs legitimately differ in a few gene sets near the cutoff.
- `enrich_kegg` / `gsea_kegg` read live KEGG data unless `use_internal_data=True`; KEGG content
  changes over time, so results are only comparable within the same snapshot.

## Validation performed

- All 18 tools called through the MCP stdio client in three independent setups: the project
  environment, a clean environment with a separately restored R library, and the unzipped
  release inside a directory whose path contains a space.
- ORA tables compared row-by-row and ID-by-ID against direct `Rscript` runs of the same
  upstream functions, including p-value, adjusted p-value and q-value equality.
- Seeded GSEA tables reproduced exactly across repeated tool calls.
- Changed inputs (`ont`, `pvalue_cutoff`, `min_gs_size`) verified to change results, and invalid
  inputs (empty gene list, missing file, unknown `fun`) verified to return tool errors.

## Limits (default 18-tool baseline)

- By default (no optional flags), only the 18 stable operations above are exposed. The LLM
  interpretation & four-gate mechanism layer (`P2A_DEVEL_RUNTIME=1`), additional ORA/GSEA
  enrichplot views (`P2A_EXTRA_PLOTS=1`), DO/MeSH/Reactome (`P2A_KNOWLEDGE_SOURCES=1`),
  microbiome/GSON/ACP/provenance (`P2A_V4=1`), and spatial SVP tools (`P2A_SPATIAL=1`) are
  opt-in via the flags documented below; the DAVID wrapper is not included.
- In the default stable library, `enrichDO`/`gseDO` are absent because DOSE 4.4.0 no longer
  ships Disease Ontology annotations; enable `P2A_KNOWLEDGE_SOURCES=1` to run DOSE 4.7.4 in
  the isolated `r-extra2` subprocess.
- OrgDb packages other than `org.Hs.eg.db` must be installed in an accessible R library before
  use (mouse `org.Mm.eg.db` is verified via `list_key_types`, `map_gene_ids`, `enrich_go`, and
  `simplify_go`).
- `compare_clusters` supports `enrichGO`, `enrichKEGG`, `enricher`, `groupGO`, `gseGO`, `gseKEGG`
  and forwards only the arguments each of those functions accepts.
- `enrich_wikipathways`, `gsea_wikipathways`, `enrich_kegg_module`, `gsea_kegg_module` and
  `build_kegg_sets` read live KEGG/WikiPathways data, so their results follow the current library
  rather than a pinned snapshot. Two runs weeks apart are not comparable.
- KEGG **modules** are few and large (about 130 for `hsa`), so `enrich_kegg_module` legitimately
  returns only a handful of rows even for a 1 200-gene list (4 at p < 0.05, 7 at p = 1). A short
  table is not a sign of failed mapping.
- `simplify_go` builds its semantic data from the OrgDb that produced the result and passes it to
  `simplify()` explicitly. Left to itself, `simplify()` calls `GOSemSim::godata(ont = ...)` with no
  OrgDb and therefore always uses the **human** GO structure, whichever organism was analysed. The
  response reports `sem_data_orgdb` so the provenance is visible.
- `load_gmt` reports `rows_read` and `dropped_empty_fields`: a GMT line with no genes produces no
  TERM2GENE row, and the count of such drops is returned rather than silently absorbed.

## Optional devel runtime (clusterProfiler >= 4.21.x)

The 18 tools above run against the pinned 4.18.2 / Bioconductor 3.22 library. A
second, **isolated** R library can enable experimental tools from the upstream
devel branch; the stable library, the lockfile and the default MCP configuration
are never modified. This is a development-checkout feature: the devel library is
not shipped inside this package and must be built separately.

### Current devel build: 4.21.6

`work/upgrade-devel-runtime.sh` upgrades the isolated library from 4.21.4.050 to
upstream devel **4.21.6**, backing up the installed package and rolling back
automatically if the new build fails to load. Compared with the previous
checkout, 4.21.6 adds exactly two exports (`mechanism_discover`,
`mechanism_reproduction`); a re-audit also showed that `mnseGO`,
`reduce_redundancy`, `mechanism_report`, `mechanism_writable` and the
multi-agent `interpret_*` functions were already available. `dsea` is still
not implemented upstream. After any upgrade, re-run the four-switch regression
(18 / 19 / 33 / 34 tools).

Build it once with network access (from the project root):

```bash
Rscript work/build-devel-runtime.R
```

Start the server against it:

```bash
P2A_DEVEL_RUNTIME=1 \
P2A_R_LIBRARY=/absolute/path/to/r-runtime-devel/library \
R_LIBS=/absolute/path/to/r-runtime-devel/library:/absolute/path/to/validation/r-lib:/absolute/path/to/r-runtime/renv/library/macos/R-4.5/aarch64-apple-darwin20 \
.venv/bin/python src/project_mcp.py
```

Extra tools, mounted **only** when `P2A_DEVEL_RUNTIME=1` (otherwise the server
still exposes exactly the 18 stable tools):

| Tool | Upstream call | What it does |
| --- | --- | --- |
| `mechanism_preflight` | `clusterProfiler::mechanism_preflight` | Gate before driver attribution: takes a pathway table (needs a `geneID` column) plus an optional two-column ranked gene file; returns tier, reasons and metrics |
| `nse_go` | `clusterProfiler::nseGO` | Network-based GO enrichment of a ranked gene list with a 2-3 column edge list; returns the full table plus seed metadata |
| `nse_kegg` | `clusterProfiler::nseKEGG` | Network-based KEGG enrichment; gene IDs must be bare numeric Entrez IDs (`4312`, not `hsa:4312`); reads live KEGG data unless `use_internal_data=True` |
| `nse_mkegg` | `clusterProfiler::nseMKEGG` | Network-based KEGG module enrichment; same bare Entrez ID contract, reads live KEGG module data |
| `interpret_enrichment` | `clusterProfiler::interpret` | LLM interpretation of an enrichment CSV; structured overview plus a full JSON object and a flattened CSV |
| `collect_evidence` | `clusterProfiler::evidence` | Grade regulator evidence from local collections; writes a regulators CSV, counts CSV and an `evidenceBundle` RDS |
| `adjudicate_evidence` | `clusterProfiler::adjudicate` | Four verdicts per regulator from the bundle RDS, with provenance hash and writable statements |
| `pathway_evidence` | `clusterProfiler::pathway_evidence` | Verification gate: grades pathways against GPSAdb knockdowns, with a falsifiable `statement` and a `reason` when level A is unreachable |
| `reduce_terms` | `clusterProfiler::reduce_redundancy` | Deterministic redundancy reduction (`jaccard` / `Wang` / `auto`) on an ORA result or a saved enrichResult RDS |
| `writable_statements` | `clusterProfiler::mechanism_writable` | Verdict x level wording; adds documented `next_action` and C-level `constraint` columns |
| `discover_drivers` | `clusterProfiler::mechanism_discover` | Cheap ulm ranking of candidate TFs from a signed expression profile (a shortlist, not a verdict) |
| `mechanism_report` | `clusterProfiler::mechanism_report` | Module-level report: `reason -> action`, `module_size`, `global_effect_reason`, gaps and next steps |
| `mnse_go` | `clusterProfiler::mnseGO` + `enrichit::get_mnsea_contribution` | Multi-layer network enrichment with per-layer contribution; seeded and reproducible |
| `aggregate_omics` | `enrichit::aggregate_omics` | Feature-level multi-omics aggregation, keeping each layer's value visible |
| `interpret_with_prior` | `clusterProfiler::interpret(prior=)` | Closed loop: verdicts CSV/JSON -> evidence-bounded prior -> `Confirmed`/`Refined`/`Corrected`/`Not assessable` conclusion |
| `aggregate_pathway_results` | `enrichit::aggregate_enrichment` + `classify_omics_pattern` | Run ORA per omics layer, merge pathway scores, label each pathway's omics pattern |
| `check_reproduction` | `clusterProfiler::mechanism_reproduction` | Independent perturbation datasets agreeing in sign; returns `k`, `concordance`, `majority_sign`, `grade` |
| `fetch_string_network` | `clusterProfiler::get_ppi_network` | Real STRING PPI edge list (`from,to,combined_score`) for `nse_go` / `mnse_go` |

`nse_go` and `nse_kegg` forward `n_perm` and `seed` to the upstream permutation
test, so two calls with identical inputs and seed produce byte-identical CSVs;
the seed is reported in every response. For `nse_kegg`, byte-level
reproducibility holds only within the same KEGG snapshot, because the default
path downloads live KEGG annotations on each call; the response reports
`live_kegg_data`. All three deterministic devel tools were checked against
direct `Rscript` calls of the same upstream functions. Dependencies:
`aisdk` (in `validation/r-lib` in this checkout), `enrichit >= 0.1.6`, and a
GOSemSim build that exports `get_organism` (Bioconductor 3.22's 2.36.0 does
not).

### LLM interpretation caveats

`interpret_enrichment` is the only non-deterministic tool. Every response is
marked `reproducible: false` and records model, provider, base URL, input row
count, generation time, `fallback` and `schema`. It is a narrative layer, not an
enrichment statistic.

Credentials are **never stored in this project**. The R dispatcher resolves them
from `P2A_LLM_API_KEY` / `P2A_LLM_BASE_URL`, or from a provider config pointed
to by `P2A_LLM_CONFIG` (default `~/.config/magpie/providers.json`). The default
setup uses `westlakehpc:glm-5.3-flash` over an OpenAI-compatible
`chat_completions` endpoint; `insecure=True` disables TLS verification for that
internal self-signed endpoint. Timeouts are mode-specific (300 s minimal,
900 s upstream) so a flaky proxy fails fast instead of hanging the dispatcher.

**Two modes, both verified.** The default is a **minimal JSON schema over a
plain chat completion** (`fallback: true, schema: "minimal"`) with `overview`,
`key_mechanisms`, `hypothesis` and `caveats`; reasoning models can exhaust the
token budget mid-JSON, so the dispatcher recovers complete fields and labels
truncation in `caveats`. Set `use_upstream_interpret=True` for the full
`clusterProfiler::interpret` schema via `aisdk::generate_object()`
(overview, regulatory_drivers, key_mechanisms, crosstalk, hypothesis,
narrative, refined_network, network_evidence, ...). The earlier `blocked`
failures were token/time budget exhaustion, not an endpoint incompatibility;
the tool now selects 4096 tokens / 900 s automatically in upstream mode.

Verified on a two-term table with `glm-5.3-flash`: minimal mode ~21 s with all
four fields; upstream mode ~6.5 min with all ten fields and
`fallback: false`. Both write `interpretation.json` + `interpretation.csv`.
Larger tables and other models are the caller's choice via `n_pathways` and
`model`.

### Closed-loop interpretation and its degradation

`interpret_with_prior` is the second LLM role in the deck: it turns a
`verdicts.csv` (from `adjudicate_evidence`) or a `pathway_evidence` CSV into an
evidence-bounded prior, then asks for `conclusion`, `prior_verdict`,
`rationale` and `caveats`. `prior_verdict` is one of `Confirmed`, `Refined`,
`Corrected`, `Not assessable`. Wording is constrained: only `supported` with
level A/B may be written as a mechanism, `single_source` stays a hypothesis,
`absent` differs from `untested`, and level C may never be written as a
regulatory conclusion. `use_upstream_interpret=True` switches to the full
`interpret(prior=)` schema.

The WestlakeHPC endpoint was unavailable for part of 2026-11-12 (all models
HTTP 500 / timeout) and recovered later that evening. The end-to-end run now
uses **real model output**: `interpretation.json` with `schema: "minimal"` and
`adjudicated_interpretation.json` with `schema: "adjudicated"` and a
`prior_verdict` of `Not assessable`. Both LLM tools keep a deterministic
degradation path as engineering fault tolerance: when the endpoint is down
they report `schema: "deterministic_*"`, `llm_unavailable: true`,
`reproducible: true` and the endpoint error in `caveats`. They never invent a
model answer. Note that `fallback: true` on a successful call means "plain
chat completion instead of `aisdk::generate_object()`", **not** an outage.

## Optional extra plots (`P2A_EXTRA_PLOTS=1`)

Mounts two visualization tools while keeping the default server at exactly 18 tools:

- `plot_ora_view` runs `enrichGO` and draws one of `dotplot`, `barplot`, `heatplot`,
  `treeplot`, `emapplot`, `cnetplot`, `upsetplot`, `goplot`, returning a PNG plus the plotted
  CSV. All eight views are verified (267 terms, 8 shown each, PNGs 60–285 KB). Optional
  dependencies (`ggupset`, `ggarchery`, `ggfun`) live in `r-extras/library` (overridable via
  `P2A_EXTRAS_LIB`).
- `plot_gsea_view` runs seeded `gseGO` and draws one of `gseaplot2`, `ridgeplot`, `gsearank`,
  `dotplot`, returning a PNG plus the seeded GSEA CSV (`ggridges`, `aplot`, `cowplot` required
  for ridge/multi-panel views). When a dependency is missing, the upstream error is returned
  verbatim instead of a broken image.

## Evidence layer (devel runtime)

`collect_evidence` accepts a gene list and one or more of `tf`, `tfunion`,
`mirna`, `cellstate`, `tissue` (local collections) plus `perturbagen` /
`biotrigger` (GPSAdb A-level measured perturbations). It grades each regulator
A/B/C by source type and writes an `evidenceBundle` RDS;
`adjudicate_evidence` consumes that RDS and returns `supported`,
`single_source`, `absent` or `untested` per regulator, with `absent` (looked,
found nothing) kept distinct from `untested` (never looked). Pass
`treatment="knockdown"` when using GPSAdb sources so the A grade matches the
study design.

Verified with 10 genes and `upstream=["tf","tfunion"]`: 1,686 regulators, 645
verdicts — 411 absent, 229 single_source, **5 supported** (HIF1A among them) —
and a stable provenance hash. Single-source runs legitimately produce no
`supported`; mutual corroboration requires two different sources naming the
same entity.

GPSAdb is now wired up: `gpsadb` 0.1.4, `aisdk.mcp` 0.1.3.1 and `mechgraph`
0.0.1 are installed in the isolated devel library by
`work/install-external-deps.R` and `work/fix-gpsadb.R`. Its public MCP endpoint
`https://gpsadb.gzdlab.com/mcp` needs no API key and can be overridden with
`GPSADB_MCP_URL`. `perturbagen`, `biotrigger` and the `pathway_evidence`
verification gate therefore work; they are slower than local collections
(roughly 1-2 minutes for a small gene list) because each candidate is checked
against real perturbation datasets. Since the 4.21.6 upgrade, all mechanism gates are wrapped: `mechanism_preflight`
(preflight), `discover_drivers` (discovery), `pathway_evidence` (verification),
`check_reproduction` (multi-dataset sign concordance), `mechanism_report`
(module-level report with `reason -> action`), and `writable_statements`
(`mechanism_writable`). After the service recovered and the SYMBOL
contract was fixed, `pathway_evidence` produced **level-A** rows with real
effect sizes, adjusted p-values, two independent cell lines and falsifiable
statements (see the GPSAdb section above). When the endpoint is down it still
returns C / `no-test-completed` with a statement that says this may be an
outage rather than absence of evidence — that behaviour is intentional.

## Not included in strict baseline: roadmap items

Spatial/SVP capabilities were originally excluded from the strict baseline and are now
exposed behind the disclosed scope-extension flag `P2A_SPATIAL=1` (see below). Upstream
research items — cross-species transfer (`rankMouseModels` / DOSE reversal) and
`geneSetEmbedding` — remain unpublished prototypes and stay `OUT_OF_SCOPE`.

## Alternative knowledge sources (`P2A_KNOWLEDGE_SOURCES=1`)

The deck's slide 10 swaps GO/KEGG for Disease Ontology, Reactome and MeSH.
Those live in a **third isolated library** `r-extra2/library`, built by:

```bash
Rscript work/install-bioc-annotation-deps.R   # reactome.db / graphite / MeSHDbi
Rscript work/install-knowledge-sources.R      # DOSE 4.7.4, meshes 1.39.3
```

MeSH now resolves through `work/install-meshdb.R` (Bioc 3.10 annotation
package). Both `enrich_mesh` and `gse_mesh` use it by default; no
AnnotationHub download is needed at call time.

**Why isolated:** DOSE 4.7.4 removed the `geneID` export that
`clusterProfiler` 4.21.6 / `enrichplot` 1.30.5 import. Putting `r-extra2`
first on the global `.libPaths()` breaks the main server. Its dispatcher
(`r_scripts/knowledge_sources.R`) therefore runs in its own R process,
sets its own library path and **never loads clusterProfiler**. Do not add
`r-extra2` to `R_LIBS` for the other tools.

| Tool | Upstream | Verified |
| --- | --- | --- |
| `enrich_do` | `DOSE::enrichDO` | 12 DO terms from 100 Entrez IDs |
| `gse_do` | `DOSE::gseDO` | 77 terms, seeded |
| `enrich_mesh` / `gse_mesh` | `meshes` | 131 MeSH ORA rows / 253 GSEA rows via Bioc 3.10 `MeSH.Hsa.eg.db` sqlite (`P2A_MESH_DB` override) |
| `build_reactome_sets` | `reactome.db` | 269,787 term-gene rows / 3,000 pathways as TSV |

`ReactomePA` 1.99.2 and 1.54.0 both fail against DOSE 4.7.4 (removed
`geneID` / `EXTID2NAME` exports), so Reactome is covered without it: feed
`reactome_TERM2GENE.tsv` from `build_reactome_sets` to `enrich_custom_sets`
(verified: 9 Reactome pathways). The TSV format matters —
`enrich_custom_sets` reads with `read.delim`, not `read.csv`.

## GPSAdb verification gate: the SYMBOL contract

`pathway_evidence` sends pathway members straight to GPSAdb, whose datasets
are keyed by **gene symbols**. An Entrez-ID `geneID` column silently yields
`n_in_dataset = 0`, NA p-values and a C / `no-test-completed` row. Generate
symbol-keyed inputs with `Rscript work/prepare-symbol-inputs.R`, then pass
`enrichGO_symbol.csv` + `geneList_SYMBOL.csv`. With those, the live endpoint
returned **3 level-A rows** (es ≈ −0.87, padj ≈ 1.3e-10, two independent cell
lines, each with a falsifiable `statement`). The earlier all-C result was a
combination of a temporary GPSAdb outage and this ID mismatch — not a claim
about the biology.

## Round-4 v3-deck strengthening (`P2A_V4=1`)

`work/install-v4-sources.R` installs `MicrobiomeProfiler` 1.19.2 and
`aisdk.acp` 0.1.0.3 into a **fourth isolated library** `r-extra3/library`.
Do not put `r-extra3` on the global `R_LIBS`: it must coexist with the devel
`clusterProfiler` 4.21.6, which `r-extra2` (DOSE 4.7.4, missing `geneID`)
would break. The dispatcher sets `.libPaths()` itself and never loads DOSE.

| Tool | What it does |
| --- | --- |
| `design_ranked_gsea` | v3 P6: counts + design -> `DESeq2::vst(blind=TRUE)` -> limma contrast -> moderated-t ranking -> optional GSEA in one step. `~treatment` and `~patient+treatment` produce different pathway sets (3 vs 5). Upstream still has no `dsea()`; this is an explicitly labelled equivalent. |
| `list_gene_set_sources` | Enumerates the 10 MicrobiomeProfiler GSONs and 25 local MSigDB collections with edge/set counts. |
| `build_gson_object` | Produces a real reusable `GSON` (`.gson` + `.rds`) from microbiome / MSigDB / GMT / TERM2GENE sources, verified by `read.gson()` round-trip. |
| `enrich_microbiome` | ORA / GSEA on KO, EC, COG, Module, HMDB, SMPDB, CPD and Disbiome sets through the same `enrichit::ora_gson` / `gsea_gson` engine as GO/KEGG. |
| `build_mechgraph` | Builds a validated mechgraph object and returns its node/edge views. |
| `semantic_modules` | v3 P10's second use of the similarity matrix: cluster terms into modules and treat each as one conclusion, instead of only compressing. |
| `interpret_multi_agent` | Wraps `interpret_agent` / `interpret_dialogue` / `interpret_hierarchical`; a failed structured-object call degrades to a labelled input contract, never fabricated model text. |
| `acp_agent_control` | R-side ACP adapter registry (Claude Code / Codex / dsh), launch commands, 13 limits and bridge tools. |
| `drive_external_agent` | Actually spawns an external ACP agent from R with permissions, limits and resume controlled on the R side. |
| `orchestrate_mission` | Builds a bounded multi-agent mission plan with `aisdk.orchestration` (no LLM call). |
| `session_ledger` | Session-level provenance: SHA-256 for every artifact, a clickable HTML trace with a replay command per step, and old-vs-new run comparison. A self-built equivalent layer, not the Rho product. |
| `aisdk_extension_inventory` | Enumerates the v3 P29 family (1 core + 12 extensions + capR) with versions and export counts, and exercises nine deterministic entry points. |
| `benchmark_enrichment_engine` | Times `enrichit::ora_gson` against the pinned stable 4.18.2 native `enricher` on the same 12,285 GO BP sets; reports median seconds, speedup and term-set agreement. |

`tmp/verify_v4_tools.py` exercises the original eleven; the latest run is
**17/17 checks passed** (`reports/v4-tools-verification.json` / `.log`).
The last two tools were added in the round-5 pass and are checked by
`tmp/verify_v5_tools.py` (**2/2**, `reports/v5-tools-verification.json`).
Rebuild the isolated library with `Rscript work/install-v4-sources.R` and
`Rscript work/install-aisdk-extensions.R` before enabling `P2A_V4=1` on a
fresh machine.

## Disclosed scope extension (`P2A_SPATIAL=1`)

On repeated requests to keep strengthening coverage after the strict baseline
reached 100% core, the v3 items the deck marks as an independent SVP project
or a research protocol were given real, measured tools. This is an **evaluation
scope change** and is disclosed as such: the old 81.6% / 100.0% / 100.0%
reading is preserved in `coverage.baseline_strict`.

| Tool | What it does |
| --- | --- |
| `score_pathway_activity` | Four real GSVA methods (`gsvaParam` / `ssgseaParam` / `zscoreParam` / `plageParam`) on the same gene x spot matrix; returns one score matrix per method plus a runtime summary. AUCell / CelliD / GSDensity are not installed and are not claimed. |
| `spatial_autocorrelation` | Row-standardised kNN spatial weights, global Moran's I with permutation p, local LISA with HH/LL/HL/LH quadrants, and bivariate Lee's L for every pathway pair. Deterministic for a fixed seed. |
| `evaluate_discovery` | Fixed-denominator hit@1/5/10 (`hits / len(truth)`, the v3 P26 6/17 / 10/17 / 13/17 convention) kept separate from `precision_at_k`; optional module-level hit view. |
| `spatial_to_prior` | Converts spatial-layer output into a `spatial_prior/v1` JSON/CSV for `interpret(prior=)`, with provenance, evidence level and a three-tier wording constraint. `not_llm_output: true` — it is structured input, not a model interpretation. |
| `map_cross_species` | Human -> mouse orthologues via `biomaRt::getLDS`. **Blocked here**: the local proxy returns HTTP 405 to Ensembl BioMart; the tool reports the error instead of fabricating a mapping. |
| `svp_spatial_pipeline` | Builds a standard `SpatialExperiment` (logcounts + 36 spot coordinates) and calls `SVP::runSGSA` / `runLISA` / `runGLOBALBV` / `runLOCALBV` **directly**; emits the 4x36 RWR score matrix, per-spot LISA and LOCALBV tables, and global Lee's L. |

`tmp/verify_v7_spatial.py` records **5 ok / 0 failed / 1 blocked_external**
(`reports/v7-spatial-verification.json`). Reclassified: C19, C20, C33, C47 ->
`COVERED`. The ninth round then cleared the last PARTIAL by calling SVP's four
S4 methods directly, without any further scope change. C17, C39, C40, C41,
C42 remain `OUT_OF_SCOPE`.

## Coverage matrix against the deck (v3 baseline)

`reports/ppt-coverage-matrix.json` audits the **v3** deck
(`tmp/from-enrichment-to-adjudication-v3.pptx`, 33 slides) against this server.
The other two views are `reports/ppt-coverage-matrix.md` (tables) and
`reports/ppt-coverage-matrix.html` (filterable; click a row for evidence).
`reports/ppt-v2-v3-diff.md` records the slide-by-slide changes from the
37-slide v2. Regenerate with `python3 work/build-coverage-matrix.py`; verify
with `clusterProfiler-env/bin/python work/verify-coverage-matrix.py`.

v3 restructures the story: the four evidence gates become the spine, SVP grows
from 5 to 8 slides, two new infrastructure blocks appear (P29 aisdk agents,
P30 Rho workbench), and three v2 requirements disappear (`import_*`
converters, `direct_coverage`, PESTO evaluation). All 43 original items were
re-mapped to v3 slide numbers; the three retired requirements are marked
`OUT_OF_SCOPE` with an explicit reason; six v3-specific items were added.
The matrix now has **49 capabilities in 10 blocks** (`COVERED=1`,
`PARTIAL=0.5`, everything else `0`): **89.8%** full scope, **100.0%** of the
core toolifiable chain, **100.0%** of what this version can implement.
Status: **44 covered, 0 partial, 0 gaps, 5 out of scope**. All **62** tools of
the fully enabled server (including `P2A_EXTRA_PLOTS=1`, `P2A_V4=1` and
`P2A_SPATIAL=1`) exist and are cited by at least one capability; none is idle.

**This is a disclosed scope extension, not a gain under the old baseline.**
The strict v3 baseline finished at **81.6% / 100.0% / 100.0%** with 40 covered
and 9 out of scope; that snapshot is preserved in
`coverage.baseline_strict` in the JSON. Four of those nine items now have real
measured tools behind them and were reclassified, while the other five remain
out of scope. The denominator is still 49 and no `scope` field was changed.
`addressable_pct` is back to 100.0%: C19 now calls the four real SVP methods
directly, so the extension has no partial items left.

**The percentages are not comparable with the v2 baseline** (73.3% / 87.5%):
the denominator changed because the deck changed, not because capability was
lost. The generator keeps nine audit layers (`REVISION`, `REVISION_ROUND3`,
`V3_CHANGES`, `NEW_ITEMS_V3`, `REVISION_V4`, `REVISION_V5`, `REVISION_V6`,
`REVISION_V7`, `REVISION_V8`) so every judgement is traceable.

All three gaps newly exposed by v3 are now closed: design-aware `dsea`-style
ranking (an explicitly labelled DESeq2-VST + limma-contrast equivalent), the
`MicrobiomeProfiler` KO / COG / Module / HMDB / SMPDB sets, and `aisdk.acp`
external-agent driving. The enrichit C++ performance comparison and the full
twelve-package aisdk family are now covered too: `benchmark_enrichment_engine`
measures an **8.27x** speedup over the pinned stable 4.18.2 native engine on
12,285 GO BP sets with identical results, and `aisdk_extension_inventory`
verifies all 12 extensions load with 9/9 deterministic probes succeeding.

**MeSH is now live too.** The AnnotationHub copies (`AH121907`, `AH121659`)
and the GenDOO tables really are unusable here (see `mesh_blocker` in
`reports/v5-tools-verification.json`), but a sixth path worked: Bioconductor
3.10 still publishes `MeSH.Hsa.eg.db` 1.13.0 as a tarball whose SQLite member
is complete (2.83 GB, 24,182,390 DATA rows). `Rscript work/install-meshdb.R`
places it under `r-extra2/library/MeSH.Hsa.eg.db/inst/extdata/`; the dispatcher
loads it with `MeSHDbi::MeSHDb()` automatically (override with `P2A_MESH_DB`).
`enrich_mesh` returns 131 MeSH ORA rows and `gse_mesh` 253 GSEA rows
(`reports/v6-mesh-verification.json`, 2/2).

**Core coverage is 40/40 = 100% with zero gaps.** The five items still marked
`OUT_OF_SCOPE` are the three retired v2 requirements (`import_*`,
`direct_coverage`, PESTO) and two upstream research prototypes (cross-species
transfer and `geneSetEmbedding`).

The end-to-end regression `tmp/verify_end_to_end.py` walks the whole chain and
writes `reports/end-to-end-run.json` / `.md`. Its latest run is **11 steps:
11 ok, 0 failed, 0 degraded** — 267 enriched terms -> 179 after compression ->
1,483 evidence rows -> 514 verdicts -> 3 level-A verification rows -> real LLM
interpretation -> real LLM closed-loop conclusion.
