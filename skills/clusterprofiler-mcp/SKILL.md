---
name: clusterprofiler-mcp
description: "Operate and orchestrate the clusterProfiler MCP server (18 stable tools + 44 optional tools across 6 activation tiers): choose the right enrichment, network, multi-omics, knowledge-source, visualization, four-gate mechanism adjudication, LLM interpretation, and spatial SVP tools while enforcing strict ID, file-format, isolation, and reproducibility contracts."
---

# clusterProfiler MCP Orchestration Skill

Use this skill whenever running enrichment analysis, visualization, mechanism adjudication, or spatial pathway analysis through the `clusterProfiler` MCP server. For theory, paper citations, and original protocol text (2012–2024), pair with the companion `clusterprofiler-papers` skill.

## 1. Activation Tiers (Check Before Calling)

The default server exposes **18 stable tools** (`clusterProfiler 4.18.2`). Higher tiers are opt-in via environment variables so optional dependencies never break the baseline:

| Tier | Env Flag | Tools | Core Scope |
| --- | --- | --- | --- |
| **L0** | *(default)* | 18 | GO/KEGG/MKEGG/WikiPathways/custom ORA & GSEA, `compare_clusters`, `simplify_go`, `plot_ora`, ID mapping, GMT/GSON builders |
| **L1** | `P2A_EXTRA_PLOTS=1` | +2 | `plot_ora_view` (8 ORA views) + `plot_gsea_view` (`gseaplot2`, `ridgeplot`, `gsearank`, `dotplot`) |
| **L2** | `P2A_DEVEL_RUNTIME=1` | +18 | `clusterProfiler 4.21.6`: `nse_*`/`mnse_go`, STRING network, multi-omics fusion, 4-gate mechanism evidence/adjudication/reproduction, LLM `interpret_*` |
| **L3** | `P2A_KNOWLEDGE_SOURCES=1` | +5 | Isolated `r-extra2` (`DOSE 4.7.4`, `meshes`, `reactome.db`): `enrich_do`, `gse_do`, `enrich_mesh`, `gse_mesh`, `build_reactome_sets` |
| **L4** | `P2A_V4=1` | +13 | Isolated `r-extra3`: `design_ranked_gsea`, GSON/MSigDB, `enrich_microbiome`, `build_mechgraph`, `semantic_modules`, `interpret_multi_agent`, ACP external agents, `session_ledger`, `aisdk` inventory, `benchmark_enrichment_engine` |
| **L5** | `P2A_SPATIAL=1` | +6 | Scope extension: `score_pathway_activity` (GSVA x4), `spatial_autocorrelation`, `svp_spatial_pipeline` (SVP S4), `evaluate_discovery`, `spatial_to_prior`, `map_cross_species` |

Full tool signatures and upstream calls: read [references/tool-map.md](references/tool-map.md).
Exact file formats, ID rules, and adjudication gates: read [references/contracts-and-workflows.md](references/contracts-and-workflows.md).

## 2. Task-to-Tool Routing

- **Standard gene-list ORA**: `enrich_go` / `enrich_kegg` / `enrich_kegg_module` / `enrich_wikipathways` / `enrich_custom_sets`. Reduce redundancy with `simplify_go` (GO) or `reduce_terms` (non-GO, L2) or cluster into modules with `semantic_modules` (L4).
- **Ranked-list GSEA**: `gsea_go` / `gsea_kegg` / `gsea_kegg_module` / `gsea_wikipathways`. If starting from a raw count matrix + experimental design, use `design_ranked_gsea` (L4).
- **Alternative ontologies / microbiome**: DO/MeSH → `enrich_do` / `gse_do` / `enrich_mesh` / `gse_mesh` (L3). Reactome → `build_reactome_sets` (L3) → feed TSV into `enrich_custom_sets` (L0). Microbiome/metabolome (KO/EC/COG/HMDB/SMPDB) → `enrich_microbiome` (L4).
- **Visualization**: ORA dot/bar → `plot_ora` (L0); heat/tree/emap/cnet/upset/go → `plot_ora_view` (L1); GSEA running-score/ridge/rank/dot → `plot_gsea_view` (L1).
- **Network & multi-omics**: Fetch PPI with `fetch_string_network` (L2) or validate graph with `build_mechgraph` (L4); run `nse_go` / `nse_kegg` / `nse_mkegg` / `mnse_go` (L2); fuse layers via `aggregate_omics` (feature-level) or `aggregate_pathway_results` (pathway-level) (L2).
- **Spatial / single-cell pathways (L5)**: `score_pathway_activity` → `spatial_autocorrelation` or direct `svp_spatial_pipeline` → bridge into mechanism layer via `spatial_to_prior` → `interpret_with_prior`.
- **Provenance & replay**: Record run artifacts and SHA-256 digests with `session_ledger` (L4).

## 3. Standard "From Enrichment to Adjudication" Workflow (L0 + L2)

Never jump directly from an enrichment table to causal claims. Follow the four gates in order:

1. **Enrich & compress**: `enrich_go` (or `gsea_go`) → `simplify_go` / `reduce_terms`.
2. **Gate 1 — Preflight**: `mechanism_preflight` on the enrichment CSV (`geneID` column required) + ranked gene file → check `tier` before attempting driver attribution.
3. **Gate 2 — Discovery**: `discover_drivers` (returns ranked shortlist only; `ranking_is_verdict: false`).
4. **Gate 3 — Evidence & Verification**:
   - Multi-source local + perturbation evidence: `collect_evidence` → `adjudicate_evidence` (separates `supported`, `single_source`, `absent`, `untested`).
   - Perturbation knockdown verification: `pathway_evidence` (requires **SYMBOL** IDs; grades A/B/C with falsifiable statements).
   - Multi-dataset concordance (when available): `check_reproduction`.
5. **Gate 4 — Bounded Reporting & Closed Loop**:
   - `mechanism_report` + `writable_statements` (enforces verdict × level wording; **never write level C as regulatory conclusion**).
   - `interpret_enrichment` (narrative) → `interpret_with_prior` (feeds adjudication verdicts back into LLM to yield `Confirmed` / `Refined` / `Corrected` / `Not assessable`).

## 4. Non-Negotiable Contracts & Gotchas

- **GPSAdb / `pathway_evidence` requires gene SYMBOLs**: Passing Entrez IDs silently yields `n_in_dataset = 0` and level C (`no-test-completed`). Convert IDs with `map_gene_ids` first.
- **`nse_kegg` / `nse_mkegg` require bare numeric Entrez IDs**: Pass `"4312"`, never `"hsa:4312"`.
- **`enrich_custom_sets` reads TSV (`read.delim`)**: `TERM2GENE` and `TERM2NAME` files (including `build_reactome_sets` output) must be tab-separated with headers `term\tgene` / `term\tname`, not comma-separated CSV.
- **Reproducibility**: Always pass an explicit `seed` to GSEA and NSE tools; record whether live online databases (`enrich_kegg`, `enrich_wikipathways`, `pathway_evidence`) were used.
- **Non-human species**: Default `orgdb` is `org.Hs.eg.db`. For mouse (`org.Mm.eg.db`) or other species, confirm the OrgDb is installed (`list_key_types(orgdb=...)`) before running; `simplify_go` explicitly reports `sem_data_orgdb` for provenance.
- **Library isolation**: Never add `r-extra2` (DOSE 4.7.4) to global `R_LIBS` — it breaks `clusterProfiler` 4.21.6. `knowledge_sources.R` runs in an isolated R subprocess automatically.
- **LLM degradation honesty**: When an LLM endpoint is unreachable, `interpret_*` returns `llm_unavailable: true` and `schema: "deterministic_*"`. Report the outage verbatim; never fabricate biological narrative.
- **Preflight health check**: Run `python3 work/doctor.py` when setting up a new machine or diagnosing missing R libraries.
- **Compute-decoupled / Stateless modes**:
  - `P2A_EXECUTOR=user` (+ `P2A_AUTO_DISCOVER=1`): reuse the user's existing R installation without restoring the 680 MB `renv` library, auto-mounting whichever tiers are installed.
  - `P2A_EXECUTOR=conda|docker|ssh`: offload R execution to a user conda env (`P2A_CONDA_ENV`), container (`P2A_DOCKER_IMAGE`), or SSH cluster (`P2A_SSH_HOST`).
  - `P2A_EXECUTOR=plan` (+ `P2A_TRANSPORT=streamable-http` + `P2A_STATELESS_HTTP=1`): zero-compute stateless control plane; validates parameters and returns a runnable R execution plan (`mode: "plan"`, `executed: false`) for the user's agent to execute locally.
  - `P2A_STATELESS_ARTIFACTS=1`: inlines generated PNGs (base64) and text artifacts into the tool response and deletes per-call temp directories immediately.
