# Input Contracts, ID Rules, and Adjudication Guardrails

## 1. File Format Contracts

| Input Type | Used By | Required Format |
| --- | --- | --- |
| **Gene list** | `enrich_*`, `classify_go_levels`, `map_gene_ids`, `plot_ora*` | JSON string array in the declared `key_type` |
| **Ranked gene list** | `gsea_*`, `plot_gsea_view`, `nse_*`, `mnse_go`, `mechanism_preflight`, `discover_drivers` | 2-column CSV/TSV with header: col 1 = gene ID, col 2 = numeric statistic (auto-sorted decreasing) |
| **Custom gene sets (`TERM2GENE`)** | `enrich_custom_sets` | **Tab-separated (TSV)** with headers `term\tgene`; optional `TERM2NAME` TSV with `term\tname`. Do NOT pass comma-separated CSV. |
| **Clusters** | `compare_clusters` | Delimited file with headers `cluster`, `gene` |
| **Network edges** | `nse_*`, `mnse_go`, `build_mechgraph` | 2–3 column CSV/TSV (`from`, `to`, optional `weight`/`combined_score`) |
| **Counts + design** | `design_ranked_gsea` | Raw integer counts CSV (genes × samples) + sample metadata CSV matching design formula |
| **Spatial matrix + coords** | `score_pathway_activity`, `spatial_autocorrelation`, `svp_spatial_pipeline` | Expression matrix CSV (genes × spots) + coordinates CSV (`spot`, `x`, `y`) |

## 2. Gene Identifier Contracts (Common Failure Points)

1. **`pathway_evidence` (GPSAdb) → MUST use `SYMBOL`**.
   - GPSAdb datasets are indexed by human HGNC gene symbols.
   - Passing Entrez IDs in the `geneID` column succeeds syntactically but yields `n_in_dataset = 0`, `NA` p-values, and level C (`no-test-completed`).
   - Fix: run `map_gene_ids(..., from_type="ENTREZID", to_type="SYMBOL")` or generate symbol-keyed enrichment tables before calling `pathway_evidence`.
2. **`nse_kegg` / `nse_mkegg` → bare numeric Entrez IDs**.
   - Use `"4312"`, never `"hsa:4312"`.
3. **Multi-species OrgDb**:
   - Check availability first via `list_key_types(orgdb="org.Mm.eg.db")` (mouse) or another Bioconductor OrgDb.
   - `simplify_go` builds `GOSemSim::godata` explicitly from the specified `orgdb` and reports `sem_data_orgdb` so non-human analyses never silently fall back to human GO structure.
4. **Reactome without `ReactomePA`**:
   - `ReactomePA` fails to load against `DOSE 4.7.4`. Call `build_reactome_sets` (L3) to emit `reactome_TERM2GENE.tsv` + `reactome_TERM2NAME.tsv`, then pass both to `enrich_custom_sets` (L0).

## 3. Four-Gate Evidence & Wording Guardrails

- **Discovery is never a verdict**: `discover_drivers` outputs `ranking_is_verdict: false`.
- **`absent` vs `untested`**: `adjudicate_evidence` strictly distinguishes regulators checked with no support (`absent`) from regulators never queried (`untested`). Never conflate them.
- **State precedes grade**: Check ledger/availability status (`no-test-completed`, `mixed`, `noncomputable`) before citing A/B/C grade.
- **Wording tiers (`writable_statements` / `interpret_with_prior`)**:
  - `supported` + level A/B → may be written as evidence-backed mechanism.
  - `single_source` → must remain a hypothesis.
  - Level C or `no-test-completed` → **never** write as a regulatory conclusion; report explicit falsification condition and next step.
- **Prior verdict states**: `Confirmed`, `Refined`, `Corrected`, `Not assessable`.

## 4. Environment & Troubleshooting

Run the preflight diagnostic before debugging runtime errors:

```bash
clusterProfiler-env/bin/python work/doctor.py
```

Key environment variables:
- `P2A_R_LIBRARY`, `P2A_R_PROJECT`, `P2A_RSCRIPT`, `P2A_OUTPUT_ROOT`, `P2A_R_TIMEOUT`
- Isolated library overrides (for relocated deployments): `P2A_DEVEL_LIB`, `P2A_EXTRAS_LIB`, `P2A_EXTRA2_LIB`, `P2A_EXTRA3_LIB`, `P2A_MESH_DB`
- LLM credentials: `P2A_LLM_API_KEY`, `P2A_LLM_BASE_URL`, `P2A_LLM_CONFIG` (default `~/.config/magpie/providers.json`)
