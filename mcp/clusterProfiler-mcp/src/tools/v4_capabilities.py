"""Round-4 tools implementing the v3 deck's remaining addressable items.

Mounted only with ``P2A_V4=1``. The R-side branches live in
``v4_capabilities.R`` and use the devel runtime plus the third isolated
library ``r-extra3`` (MicrobiomeProfiler / aisdk.acp). ``session_ledger`` is a
pure-Python provenance layer and does not invoke R.

Covers C03 (design-aware ranking), C07 (real GSON objects + MSigDB),
C43 (microbiome/metabolome sources), C00 (mechgraph), v3 P10 semantic
modules, C24 (multi-agent interpretation), C44 (ACP external agents),
C45 (orchestration) and C46 (session-level provenance / replay / diff).
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from fastmcp import FastMCP

from _runtime import ToolError, abs_path, read_csv, run_r

mcp = FastMCP("clusterprofiler-v4")

MP_DATASETS = {
    "ko", "ec", "cog_category", "cog_pathway", "module_ko", "module_ec",
    "hmdb", "smpdb", "cpd", "disbiome",
}
GSON_SOURCES = {"microbiome", "gmt", "term2gene", "msigdb"}
RANK_METHODS = {"limma", "deseq2"}
SCORE_BY = {"t", "logFC"}
AGENT_MODES = {"agent", "dialogue", "hierarchical"}


def _kind(path: str) -> str:
    ext = Path(path).suffix.lower().lstrip(".")
    return {"csv": "csv", "tsv": "tsv", "txt": "tsv", "gson": "gson",
            "rds": "rds", "json": "json", "jsonl": "jsonl",
            "html": "html", "png": "png"}.get(ext, "file")


def _arts(payload: dict) -> list[dict]:
    raw = payload.get("artifacts", [])
    if isinstance(raw, str):
        raw = [raw]
    return [{"path": p, "kind": _kind(p)} for p in raw if p]


def _result(payload: dict, extra: dict | None = None) -> dict:
    table = payload.get("table")
    out = {
        "rows": payload.get("rows", 0),
        "columns": payload.get("columns", []),
        "artifacts": _arts(payload),
        "preview": read_csv(table, 25) if table and Path(table).exists()
        and Path(table).suffix.lower() in (".csv", ".tsv") else [],
    }
    out.update({k: v for k, v in payload.items()
                if k not in ("tool", "table", "artifacts", "columns", "rows",
                             "_artifact_dir", "_stderr")})
    if extra:
        out.update(extra)
    return out


def _need_file(path: str, label: str) -> str:
    p = abs_path(path)
    if not Path(p).is_file():
        raise ToolError(f"{label} not found: {p}")
    return p


def _outdir() -> Path:
    root = os.environ.get("P2A_OUTPUT_ROOT")
    if root:
        Path(root).mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix="clusterprofiler-", dir=root))
    return Path(tempfile.mkdtemp(prefix="clusterprofiler-"))


@mcp.tool
def design_ranked_gsea(
    counts_path: str,
    meta_path: str,
    design: str = "~ treatment",
    contrast: list[str] | None = None,
    method: str = "limma",
    score_by: str = "t",
    gene_sets_path: str | None = None,
    n_perm: int = 100,
) -> dict:
    """Design-aware ranking: counts + design -> VST -> contrast -> GSEA.

    v3 slide 6 asks for ``dsea(dds, gene_sets, design=~patient+treatment,
    contrast=c("treatment","DPN","control"))``. Upstream 4.21.6 still has no
    ``dsea`` export, so this is an EXPLICIT equivalent: DESeq2::vst (blind,
    identical across designs) -> limma::lmFit/contrasts.fit/eBayes -> ranked
    moderated-t scores. ``method="deseq2"`` instead uses DESeq2::results().
    Pass ``gene_sets_path`` (TERM2GENE TSV/CSV) to run GSEA in the same step;
    otherwise feed ``design_ranked.csv`` to gse_go / gse_kegg.

    The returned ``design``, ``contrast``, ``vst`` and ``top_up/top_down`` make
    the v3 claim testable: rerunning with ``~patient+treatment`` must change
    the ranking itself, not just the downstream gene list.
    """
    _need_file(counts_path, "counts matrix")
    _need_file(meta_path, "sample metadata")
    if method not in RANK_METHODS:
        raise ToolError(f"method must be one of {sorted(RANK_METHODS)}")
    if score_by not in SCORE_BY:
        raise ToolError(f"score_by must be one of {sorted(SCORE_BY)}")
    if not design.strip().startswith("~"):
        raise ToolError("design must be an R formula starting with '~'")
    ctr = list(contrast) if contrast else ["treatment", "DPN", "control"]
    if len(ctr) not in (1, 3):
        raise ToolError("contrast must be [variable, numerator, denominator] or [coefficient]")
    spec = {
        "counts_path": abs_path(counts_path), "meta_path": abs_path(meta_path),
        "design": design, "contrast": ctr, "method": method,
        "score_by": score_by, "n_perm": n_perm,
    }
    if gene_sets_path:
        spec["gene_sets_path"] = _need_file(gene_sets_path, "TERM2GENE")
    return _result(run_r("v4_capabilities.R", "design_ranked", spec, "design_ranked"))


@mcp.tool
def list_gene_set_sources() -> dict:
    """List every interchangeable gene-set source installed locally.

    Includes the ten standard GSON objects shipped by MicrobiomeProfiler
    (KO / EC / COG / Module / HMDB / SMPDB / CPD / Disbiome) and the local
    MSigDB 2026.1.Hs collections, with edge and set counts. This is the
    concrete form of v3 slide 9's "swap the set, swap the question".
    """
    return _result(run_r("v4_capabilities.R", "gson_sources", {}, "gson_sources"))


@mcp.tool
def build_gson_object(
    source: str = "microbiome",
    dataset: str = "ko",
    path: str | None = None,
    name: str | None = None,
    collection: str = "H",
    subcollection: str | None = None,
    species: str = "Homo sapiens",
    gsname: str | None = None,
    keytype: str = "UNKNOWN",
) -> dict:
    """Build a real, serialised GSON object instead of a two-column table.

    ``source`` is one of ``microbiome`` (a MicrobiomeProfiler built-in set),
    ``msigdb`` (local msigdbr collection), ``gmt`` or ``term2gene`` (a file).
    Produces ``.gson`` (gson::write.gson) and ``.rds`` (saveRDS) plus the
    TERM2GENE / TERM2NAME TSVs. The object is read back with
    gson::read.gson() and the edge count is checked before returning, so the
    artifact is genuinely reusable by enricher()/GSEA(gson=...).
    """
    if source not in GSON_SOURCES:
        raise ToolError(f"source must be one of {sorted(GSON_SOURCES)}")
    if source in ("gmt", "term2gene") and not path:
        raise ToolError(f"{source} source needs 'path'")
    if source == "microbiome" and dataset not in MP_DATASETS:
        raise ToolError(f"dataset must be one of {sorted(MP_DATASETS)}")
    spec = {
        "source": source, "dataset": dataset,
        "name": name or f"sets_{source}_{dataset}",
        "collection": collection, "subcollection": subcollection,
        "species": species, "gsname": gsname or "", "keytype": keytype,
    }
    if path:
        spec["path"] = _need_file(path, "gene-set file")
    return _result(run_r("v4_capabilities.R", "gson_build", spec, "gson_build"))


@mcp.tool
def enrich_microbiome(
    dataset: str = "ko",
    genes: list[str] | None = None,
    genes_path: str | None = None,
    ranked_path: str | None = None,
    mode: str = "ora",
    pvalue_cutoff: float = 1.0,
    qvalue_cutoff: float = 1.0,
    min_gssize: int = 1,
    max_gssize: int = 500,
    n_perm: int = 100,
) -> dict:
    """ORA / GSEA on microbiome & metabolome sets with the SAME engine.

    v3 slide 9 names KO / COG / eggNOG / Module / MDA and BugSigDB / HMDB /
    SMPDB. The ten installed GSON objects are consumed through
    ``enrichit::ora_gson`` / ``gsea_gson`` -- exactly the "gson + enrichit"
    engine used for GO/KEGG, so switching knowledge sources needs no new
    statistical code. ``mode="gsea"`` needs a ranked gene,score CSV.
    """
    if dataset not in MP_DATASETS:
        raise ToolError(f"dataset must be one of {sorted(MP_DATASETS)}")
    if mode not in ("ora", "gsea"):
        raise ToolError("mode must be 'ora' or 'gsea'")
    if mode == "ora" and not genes and not genes_path:
        raise ToolError("ORA needs 'genes' or 'genes_path'")
    if mode == "gsea" and not ranked_path:
        raise ToolError("GSEA needs 'ranked_path'")
    spec = {
        "dataset": dataset, "mode": mode, "genes": list(genes or []),
        "pvalue_cutoff": pvalue_cutoff, "qvalue_cutoff": qvalue_cutoff,
        "min_gssize": min_gssize, "max_gssize": max_gssize, "n_perm": n_perm,
    }
    if genes_path:
        spec["genes_path"] = _need_file(genes_path, "gene list")
    if ranked_path:
        spec["ranked_path"] = _need_file(ranked_path, "ranked list")
    return _result(run_r("v4_capabilities.R", "enrich_microbiome", spec,
                         "enrich_microbiome"))


@mcp.tool
def build_mechgraph(edges_path: str) -> dict:
    """Build a validated mechgraph object from a from,to[,weight] edge list.

    mechgraph is the tenth package in v3 slide 1's ecosystem. The tool returns
    its node / edge views and validation status as CSVs, so a mechanism graph
    can be inspected, reused and fed into downstream network tools.
    """
    return _result(run_r("v4_capabilities.R", "mechgraph_build", {
        "edges_path": _need_file(edges_path, "edge list")}, "mechgraph_build"))


@mcp.tool
def semantic_modules(
    pathways_path: str,
    measure: str = "Wang",
    threshold: float = 0.7,
    ont: str = "BP",
    max_terms: int = 15,
) -> dict:
    """Use the GO similarity matrix to make MODULES, not just compression.

    v3 slide 10 explicitly separates two uses of the same matrix: compression
    (keep one representative) and modules (each cluster becomes ONE
    conclusion). This implements the second: hierarchical clustering of
    1-similarity, a representative per module, member list and shared-gene
    count. Deterministic, no model involved.
    """
    if not 0 < threshold <= 1:
        raise ToolError("threshold must be in (0, 1]")
    if max_terms < 2 or max_terms > 80:
        raise ToolError("max_terms must be between 2 and 80")
    return _result(run_r("v4_capabilities.R", "semantic_modules", {
        "pathways_path": _need_file(pathways_path, "enrichment table"),
        "measure": measure, "threshold": threshold, "ont": ont,
        "max_terms": max_terms}, "semantic_modules"))


@mcp.tool
def interpret_multi_agent(
    pathways_path: str,
    mode: str = "agent",
    context: str = "",
    assertions: list[str] | None = None,
    max_turns: int = 2,
    n_pathways: int = 3,
    request_timeout: int = 180,
) -> dict:
    """Interpret enrichment with the three upstream multi-agent forms.

    clusterProfiler 4.21.6 exports ``interpret_agent`` (review/plan),
    ``interpret_dialogue`` (assertion-driven turns) and
    ``interpret_hierarchical`` (minor -> major mapping). The tool registers
    the configured LLM provider exactly as the existing interpret tools do.
    If the endpoint rejects the structured-object call, it does NOT fabricate
    model text: it returns the per-agent input contract with
    ``llm_unavailable=true`` and the endpoint error in ``caveats``.
    """
    if mode not in AGENT_MODES:
        raise ToolError(f"mode must be one of {sorted(AGENT_MODES)}")
    spec = {
        "pathways_path": _need_file(pathways_path, "enrichment table"),
        "mode": mode, "context": context,
        "assertions": list(assertions or []), "max_turns": max_turns,
        "n_pathways": n_pathways, "request_timeout": request_timeout,
    }
    return _result(run_r("v4_capabilities.R", "interpret_multi_agent", spec,
                         "interpret_multi_agent"))


@mcp.tool
def acp_agent_control(readonly: bool = True) -> dict:
    """R-side control surface for external coding agents (v3 slide 29).

    Uses aisdk.acp to enumerate the Claude Code / Codex / dsh adapters, their
    launch commands, compatibility notes, bridge tools and the R-side limits
    (max turns, bytes, timeouts, permission requests). Also reports which
    agent CLIs are actually on PATH. This is the R-as-controller direction,
    the inverse of exposing R functions as MCP tools.
    """
    return _result(run_r("v4_capabilities.R", "acp_capabilities", {
        "readonly": readonly}, "acp_capabilities"))


@mcp.tool
def drive_external_agent(
    agent: str = "dsh",
    prompt: str = "Reply with exactly: PONG",
    cwd: str | None = None,
    timeout_secs: int = 90,
    dry_run: bool = False,
) -> dict:
    """Actually drive an external ACP agent from R (v3 slide 29).

    ``dry_run=True`` only constructs the AcpAgent and reports its permissions,
    limits and launch command. With ``dry_run=False`` it spawns the adapter,
    sends one prompt and closes the session; any spawn/transport failure is
    reported explicitly rather than being presented as a model answer.
    """
    if agent not in ("claude", "codex", "dsh"):
        raise ToolError("agent must be one of claude / codex / dsh")
    if timeout_secs < 5 or timeout_secs > 300:
        raise ToolError("timeout_secs must be between 5 and 300")
    return _result(run_r("v4_capabilities.R", "drive_external_agent", {
        "agent": agent, "prompt": prompt,
        "cwd": abs_path(cwd) if cwd else str(Path.cwd()),
        "timeout_secs": timeout_secs, "dry_run": bool(dry_run),
    }, "drive_external_agent"))


@mcp.tool
def orchestrate_mission(
    goal: str,
    steps: list[dict] | None = None,
    max_steps_per_agent: int = 3,
    max_depth: int = 2,
) -> dict:
    """Build a bounded multi-agent mission plan with aisdk.orchestration.

    v3 slide 29 requires multi-agent orchestration with permission and step
    limits enforced on the R side. This tool constructs real
    ``create_step`` / ``create_mission`` objects and writes the plan (step id,
    description, executor, dependencies, retries, timeout) so it can be
    reviewed before any model is invoked. No LLM call is made here.
    """
    if not goal.strip():
        raise ToolError("goal must not be empty")
    st = list(steps or [
        {"id": "enrich", "description": "Run functional enrichment", "executor": "r"},
        {"id": "evidence", "description": "Collect perturbation evidence", "executor": "r"},
        {"id": "adjudicate", "description": "Adjudicate the evidence ledger", "executor": "r"},
    ])
    return _result(run_r("v4_capabilities.R", "orchestrate_mission", {
        "goal": goal, "steps": st,
        "max_steps_per_agent": max_steps_per_agent, "max_depth": max_depth,
    }, "orchestrate_mission"))


# ------------------------------------------------------------------ C46 ----
def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _fingerprint(path: Path) -> dict:
    d = {"path": str(path), "sha256": _sha(path), "bytes": path.stat().st_size,
         "modified": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()}
    if path.suffix.lower() in (".csv", ".tsv"):
        try:
            with path.open(encoding="utf-8", errors="replace") as fh:
                d["rows"] = max(0, sum(1 for _ in fh) - 1)
        except OSError:
            pass
    return d


def _html(session: dict) -> str:
    rows = []
    for i, s in enumerate(session["steps"], 1):
        outs = "".join(
            f"<li><code>{a['path']}</code> <span class='fp'>{a['sha256'][:12]}…</span> "
            f"· {a.get('bytes', 0):,} B · {a.get('rows', '—')} rows</li>"
            for a in s["outputs"])
        rows.append(
            f"<details><summary><b>{i:02d}. {s['name']}</b> "
            f"<span class='tag'>{s['status']}</span> · {s['tool']}</summary>"
            f"<div class='body'><p>{s['note'] or '—'}</p>"
            f"<p><b>Replay:</b> <code>{s['replay']}</code></p>"
            f"<ul>{outs or '<li>(no artifacts)</li>'}</ul></div></details>")
    diff = session.get("comparison") or {}
    return f"""<!doctype html><meta charset="utf-8"><title>session ledger {session['session_id']}</title>
<style>
:root{{color-scheme:light dark}}
body{{font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;max-width:880px;margin:40px auto;padding:0 20px}}
h1{{font-size:20px}} .meta{{opacity:.7;font-size:12px;margin-bottom:24px}}
details{{border:1px solid #8884;border-radius:8px;margin:8px 0;padding:8px 12px}}
summary{{cursor:pointer}} .tag{{font-size:11px;padding:1px 7px;border:1px solid #8886;border-radius:10px;margin-left:8px}}
.body{{padding:8px 4px}} code{{font-size:12px;word-break:break-all}} .fp{{opacity:.6;font-size:11px}}
li{{margin:3px 0}} .diff{{background:#8882;border-radius:8px;padding:10px 14px;margin-bottom:20px}}
</style><h1>Session ledger · {session['session_id']}</h1>
<div class="meta">{session['created_at']} · {session['n_steps']} steps ·
{session['n_artifacts']} artifacts · click a step to inspect what happened</div>
<div class="diff"><b>Record / Trace / Audit</b><br>
{len(diff.get('changed', []))} changed · {len(diff.get('added', []))} added ·
{len(diff.get('removed', []))} removed vs the previous session
{diff.get('note', '')}</div>{''.join(rows)}"""


@mcp.tool
def session_ledger(
    run_json: str | None = None,
    artifact_dirs: list[str] | None = None,
    compare_to: str | None = None,
    label: str | None = None,
) -> dict:
    """Session-level provenance: record, trace back, replay and diff runs.

    v3 slide 30 asks for a Rho-style workbench where data, code, results and
    notes live in one session, every value can be expanded to the line that
    produced it, and a re-run is stored alongside the old one. This is a
    self-contained equivalent layer: it ingests an end-to-end run report (or a
    list of artifact directories), fingerprints every output with SHA-256,
    writes a JSONL ledger plus a clickable HTML trace with a replay command
    per step, and diffs against a previous ledger. It is NOT the Rho product
    itself (no live R/Python cell UI or variable-level watcher).
    """
    outdir = _outdir()
    steps: list[dict] = []
    seen: set[str] = set()

    def add_step(name, tool, status, note, paths, replay):
        outs = []
        for raw in paths:
            p = Path(raw)
            if not p.is_file() or str(p) in seen:
                continue
            seen.add(str(p))
            outs.append(_fingerprint(p))
        steps.append({"name": name, "tool": tool, "status": status,
                      "note": note, "outputs": outs, "replay": replay})

    if run_json:
        rp = _need_file(run_json, "run report")
        report = json.loads(Path(rp).read_text(encoding="utf-8"))
        for s in report.get("steps", []):
            art = s.get("artifact")
            paths = [art] if art and Path(art).is_file() else []
            add_step(s.get("step", "step"), s.get("tool", ""),
                     s.get("status", "unknown"), s.get("note", ""), paths,
                     f"clusterProfiler-env/bin/python tmp/verify_end_to_end.py  # step: {s.get('step')}")
    for d in artifact_dirs or []:
        p = Path(abs_path(d))
        if not p.is_dir():
            raise ToolError(f"artifact directory not found: {p}")
        files = sorted(x for x in p.iterdir() if x.is_file()
                       and x.suffix.lower() in (".csv", ".tsv", ".json", ".gson", ".rds"))
        add_step(p.name, "artifact scan", "ok",
                 f"{len(files)} files from {p}", [str(x) for x in files],
                 f"# inspect {p}")
    if not steps:
        raise ToolError("provide run_json or at least one artifact_dirs entry")

    prev = None
    comparison = {}
    if compare_to:
        cp = _need_file(compare_to, "previous ledger")
        prev = json.loads(Path(cp).read_text(encoding="utf-8"))
        old = {a["path"]: a["sha256"] for s in prev.get("steps", []) for a in s["outputs"]}
        new = {a["path"]: a["sha256"] for s in steps for a in s["outputs"]}
        # Artifact paths live in per-run temp dirs; compare by basename.
        old_b = {Path(k).name: v for k, v in old.items()}
        new_b = {Path(k).name: v for k, v in new.items()}
        comparison = {
            "changed": sorted(k for k in new_b.keys() & old_b.keys() if new_b[k] != old_b[k]),
            "added": sorted(new_b.keys() - old_b.keys()),
            "removed": sorted(old_b.keys() - new_b.keys()),
            "note": "compared by artifact basename (per-run directories differ)",
        }

    session = {
        "session_id": label or f"session-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "n_steps": len(steps),
        "n_artifacts": sum(len(s["outputs"]) for s in steps),
        "steps": steps, "comparison": comparison,
    }
    pj = outdir / "session_ledger.json"
    pl = outdir / "session_ledger.jsonl"
    ph = outdir / "session_ledger.html"
    pj.write_text(json.dumps(session, ensure_ascii=False, indent=2), encoding="utf-8")
    pl.write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in steps) + "\n",
                  encoding="utf-8")
    ph.write_text(_html(session), encoding="utf-8")
    pc = outdir / "ledger_comparison.csv"
    if compare_to:
        with pc.open("w", encoding="utf-8") as fh:
            fh.write("change,kind,artifact\n")
            for kind in ("changed", "added", "removed"):
                for a in comparison[kind]:
                    fh.write(f"{kind},{kind},{a}\n")
    arts = [{"path": str(p), "kind": _kind(str(p))}
            for p in (pj, pl, ph, pc) if p.exists()]
    return {
        "rows": session["n_artifacts"],
        "columns": ["step", "tool", "status", "artifact", "sha256", "bytes", "rows"],
        "artifacts": arts,
        "preview": [{"step": s["name"], "tool": s["tool"], "status": s["status"],
                     "n_outputs": len(s["outputs"])} for s in steps[:25]],
        "session_id": session["session_id"], "n_steps": session["n_steps"],
        "n_artifacts": session["n_artifacts"], "comparison": comparison,
        "ledger_json": str(pj), "ledger_html": str(ph),
        "table": str(pj),
    }

# ------------------------------------------------------------- C45 / C09 ----
@mcp.tool
def aisdk_extension_inventory() -> dict:
    """Enumerate the full aisdk family named on v3 slide 29 and probe it.

    v3 P29 lists `aisdk` 1.5.0 (core) plus twelve extension packages. All
    twelve are installed here; this tool reports version / export count per
    package and exercises nine deterministic entry points (skill store, local
    model registry, evidence adapter, provider factory, console tools,
    channel runtime, Shiny UI, chart schema, capR registry snapshot). No
    network call or LLM invocation is made.
    """
    return _result(run_r("v4_capabilities.R", "aisdk_inventory", {},
                         "aisdk_inventory"))


@mcp.tool
def benchmark_enrichment_engine(
    sets_path: str | None = None,
    genes_path: str | None = None,
    repeats: int = 3,
    pvalue_cutoff: float = 1.0,
) -> dict:
    """Time the enrichit engine against the native ORA engine on identical input.

    v3/P4 cites 14,209 sets in 14s -> 0.9s on the C++ engine. This uses the
    local GO BP library (12,285 sets / 161,835 edges) and the same 200 genes
    for both `clusterProfiler::enricher` and `enrichit::ora_gson`, warms up
    once, times `repeats` runs each, and reports median seconds, the speedup
    and the Jaccard agreement of the returned term sets. If this build routes
    both calls through one implementation, the measured ratio is reported as
   -is rather than claimed as an acceleration.
    """
    root = Path(__file__).resolve().parents[2]
    sp = _need_file(sets_path or str(root / "tmp/inputs/go_bp_term2gene.tsv"),
                    "TERM2GENE")
    gp = _need_file(genes_path or str(root / "tmp/inputs/v5_bench_genes.csv"),
                    "gene list")
    if repeats < 1 or repeats > 10:
        raise ToolError("repeats must be between 1 and 10")
    return _result(run_r("v4_capabilities.R", "enrichit_benchmark", {
        "sets_path": sp, "genes_path": gp, "repeats": repeats,
        "pvalue_cutoff": pvalue_cutoff,
    }, "enrichit_benchmark"))

