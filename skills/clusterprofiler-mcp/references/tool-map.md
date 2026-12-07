# clusterProfiler MCP Tool Map (62 Tools Across 6 Tiers)

## L0 — Default Stable Baseline (18 tools, no env flag required)

Runtime: `r-runtime/` (`clusterProfiler 4.18.2`, Bioc 3.22, `renv.lock`).

| Tool | Module | Upstream R Call | Purpose |
| --- | --- | --- | --- |
| `enrich_go` | `enrichment_ora` | `clusterProfiler::enrichGO` | GO over-representation analysis |
| `enrich_kegg` | `enrichment_ora` | `clusterProfiler::enrichKEGG` | KEGG pathway ORA (online by default) |
| `classify_go_levels` | `enrichment_ora` | `clusterProfiler::groupGO` | Direct GO level classification (no test) |
| `enrich_custom_sets` | `enrichment_ora` | `clusterProfiler::enricher` | ORA on custom TSV `TERM2GENE`/`TERM2NAME` |
| `gsea_go` | `gsea` | `clusterProfiler::gseGO` | Seeded GO GSEA on ranked gene list |
| `gsea_kegg` | `gsea` | `clusterProfiler::gseKEGG` | Seeded KEGG pathway GSEA |
| `compare_clusters` | `compare_clusters` | `clusterProfiler::compareCluster` | Multi-cluster enrichment comparison |
| `map_gene_ids` | `id_mapping` | `clusterProfiler::bitr` | Gene identifier mapping via OrgDb |
| `list_key_types` | `id_mapping` | `clusterProfiler::idType` | Supported key types for an OrgDb |
| `enrich_kegg_module` | `extra_backends` | `clusterProfiler::enrichMKEGG` | KEGG module ORA |
| `enrich_wikipathways` | `extra_backends` | `clusterProfiler::enrichWP` | WikiPathways ORA (organism validated) |
| `gsea_kegg_module` | `extra_backends` | `clusterProfiler::gseMKEGG` | Seeded KEGG module GSEA |
| `gsea_wikipathways` | `extra_backends` | `clusterProfiler::gseWP` | Seeded WikiPathways GSEA |
| `simplify_go` | `postprocess` | `clusterProfiler::simplify` | Semantic GO redundancy reduction |
| `plot_ora` | `postprocess` | `enrichplot::dotplot` / `barplot` | ORA dotplot or barplot PNG |
| `load_gmt` | `gene_sets` | `clusterProfiler::read.gmt` | Parse GMT into reusable `TERM2GENE` TSV |
| `build_go_sets` | `gene_sets` | `clusterProfiler::gson_GO` | Export GO gene sets from OrgDb |
| `build_kegg_sets` | `gene_sets` | `clusterProfiler::gson_KEGG` | Export KEGG pathway gene sets |

## L1 — Extended Plots (`P2A_EXTRA_PLOTS=1`, +2 tools)

Runtime: stable or devel + `r-extras/library` (`ggupset`, `ggarchery`, `ggfun`) + `ggridges`/`aplot`/`cowplot` for GSEA views.

| Tool | Module | Upstream R Call | Purpose |
| --- | --- | --- | --- |
| `plot_ora_view` | `extra_plots` | `enrichplot::{dot,bar,heat,tree,emap,cnet,upset,go}plot` | 8 ORA visualization views (PNG + CSV) |
| `plot_gsea_view` | `extra_plots` | `enrichplot::{gseaplot2,ridgeplot,gsearank,dotplot}` | 4 GSEA visualization views (PNG + CSV, seeded) |

## L2 — Devel Mechanism, Network, Evidence & LLM (`P2A_DEVEL_RUNTIME=1`, +18 tools)

Runtime: `r-runtime-devel/library` (`clusterProfiler 4.21.6`, `enrichit 0.2.7`, `GOSemSim 2.39.4`, `gpsadb`, `aisdk.mcp`, `mechgraph`) + `aisdk` core.

| Tool | Module | Upstream R Call | Purpose |
| --- | --- | --- | --- |
| `mechanism_preflight` | `devel_mechanism` | `clusterProfiler::mechanism_preflight` | Gate 1 preflight tier/metrics check |
| `nse_go` | `devel_network` | `clusterProfiler::nseGO` | Network-propagated GO enrichment (RWR + perm) |
| `nse_kegg` | `devel_network` | `clusterProfiler::nseKEGG` | Network KEGG enrichment (bare Entrez IDs) |
| `nse_mkegg` | `devel_network` | `clusterProfiler::nseMKEGG` | Network KEGG module enrichment |
| `mnse_go` | `devel_extra` | `clusterProfiler::mnseGO` + `get_mnsea_contribution` | Multi-layer network enrichment + layer shares |
| `fetch_string_network` | `devel_extra` | `clusterProfiler::get_ppi_network` | Fetch STRING PPI edge list |
| `aggregate_omics` | `devel_extra` | `enrichit::aggregate_omics` | Feature-level multi-omics aggregation |
| `aggregate_pathway_results` | `devel_extra` | `enrichit::aggregate_enrichment` + `classify_omics_pattern` | Pathway-level multi-omics fusion & patterns |
| `reduce_terms` | `devel_extra` | `clusterProfiler::reduce_redundancy` | Deterministic Jaccard/Wang redundancy reduction |
| `discover_drivers` | `devel_extra` | `clusterProfiler::mechanism_discover` | Gate 2 ulm candidate driver shortlist |
| `collect_evidence` | `devel_evidence` | `clusterProfiler::evidence` | Gather A/B/C regulator evidence + bundle RDS |
| `adjudicate_evidence` | `devel_evidence` | `clusterProfiler::adjudicate` | 4-state verdicts + provenance hash |
| `pathway_evidence` | `devel_evidence` | `clusterProfiler::pathway_evidence` | Gate 3 GPSAdb knockdown verification (SYMBOL) |
| `check_reproduction` | `devel_extra` | `clusterProfiler::mechanism_reproduction` | Multi-dataset sign-concordance gate |
| `mechanism_report` | `devel_extra` | `clusterProfiler::mechanism_report` | Module report (`reason -> action`, gaps) |
| `writable_statements` | `devel_extra` | `clusterProfiler::mechanism_writable` | Verdict × level wording guardrails |
| `interpret_enrichment` | `devel_interpret` | `clusterProfiler::interpret` | Structured LLM narrative (`reproducible: false`) |
| `interpret_with_prior` | `devel_interpret` | `clusterProfiler::interpret(prior=)` | Closed-loop adjudication-bounded LLM conclusion |

## L3 — Alternative Knowledge Sources (`P2A_KNOWLEDGE_SOURCES=1`, +5 tools)

Runtime: isolated subprocess using `r-extra2/library` (`DOSE 4.7.4`, `meshes 1.39.3`, `reactome.db`, `MeSHDbi`, `MeSH.Hsa.eg.db` sqlite). Never loads `clusterProfiler`.

| Tool | Module | Upstream R Call | Purpose |
| --- | --- | --- | --- |
| `enrich_do` | `devel_knowledge` | `DOSE::enrichDO` | Disease Ontology ORA |
| `gse_do` | `devel_knowledge` | `DOSE::gseDO` | Seeded Disease Ontology GSEA |
| `enrich_mesh` | `devel_knowledge` | `meshes::enrichMeSH` | MeSH ORA (uses bundled Bioc 3.10 sqlite) |
| `gse_mesh` | `devel_knowledge` | `meshes::gseMeSH` | Seeded MeSH GSEA |
| `build_reactome_sets` | `devel_knowledge` | `reactome.db` | Export Reactome `TERM2GENE`/`TERM2NAME` TSVs |

## L4 — v3 Deck Strengthening (`P2A_V4=1`, +13 tools)

Runtime: `r-extra3/library` (`MicrobiomeProfiler 1.19.2`, `aisdk.acp`, 12 `aisdk.*` extensions, `capR`) + `DESeq2`/`limma`/`aisdk.orchestration`. Never loads `r-extra2`.

| Tool | Module | Purpose |
| --- | --- | --- |
| `design_ranked_gsea` | `v4_capabilities` | Counts + design → `DESeq2::vst` → `limma` contrast → moderated-t GSEA (`dsea` equivalent) |
| `list_gene_set_sources` | `v4_capabilities` | Enumerate 10 MicrobiomeProfiler GSONs & local MSigDB sets |
| `build_gson_object` | `v4_capabilities` | Build & round-trip verify `.gson` + `.rds` GSON objects |
| `enrich_microbiome` | `v4_capabilities` | KO/EC/COG/Module/HMDB/SMPDB/CPD/Disbiome ORA & GSEA via `enrichit` |
| `build_mechgraph` | `v4_capabilities` | Construct & validate `mechgraph` node/edge tables |
| `semantic_modules` | `v4_capabilities` | Cluster GO terms into semantic modules |
| `interpret_multi_agent` | `v4_capabilities` | Wrap `interpret_agent` / `interpret_dialogue` / `interpret_hierarchical` |
| `acp_agent_control` | `v4_capabilities` | Inspect R-side ACP adapters (`claude`/`codex`/`dsh`) & limits |
| `drive_external_agent` | `v4_capabilities` | Spawn external ACP agent with R-side permissions/limits |
| `orchestrate_mission` | `v4_capabilities` | Build bounded multi-agent mission plan (`aisdk.orchestration`) |
| `session_ledger` | `v4_capabilities` | SHA-256 JSONL ledger + clickable HTML trace + run diff |
| `aisdk_extension_inventory` | `v4_capabilities` | Probe all 12 `aisdk` extensions + core + `capR` |
| `benchmark_enrichment_engine` | `v4_capabilities` | Time `enrichit::ora_gson` vs stable 4.18.2 native `enricher` |

## L5 — Spatial / Single-Cell & Evaluation Extension (`P2A_SPATIAL=1`, +6 tools)

Runtime: host/devel R with `GSVA`, `SVP 1.2.0`, `SpatialExperiment`, `biomaRt`.

| Tool | Module | Purpose |
| --- | --- | --- |
| `score_pathway_activity` | `spatial_capabilities` | 4 GSVA methods (`gsva`/`ssgsea`/`zscore`/`plage`) on gene × spot matrix |
| `spatial_autocorrelation` | `spatial_capabilities` | Global Moran's I, local LISA (HH/LL/HL/LH), bivariate Lee's L |
| `svp_spatial_pipeline` | `spatial_capabilities` | Direct `SVP` S4 pipeline (`runSGSA` / `runLISA` / `runGLOBALBV` / `runLOCALBV`) |
| `evaluate_discovery` | `spatial_capabilities` | Fixed-denominator `hit@k` separated from `precision@k` |
| `spatial_to_prior` | `spatial_capabilities` | Convert spatial outputs into `spatial_prior/v1` contract for `interpret_with_prior` |
| `map_cross_species` | `spatial_capabilities` | Human → mouse orthologues via `biomaRt::getLDS` (requires Ensembl access) |
