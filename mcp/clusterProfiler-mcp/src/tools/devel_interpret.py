"""Optional devel-runtime LLM interpretation tools (clusterProfiler >= 4.21.x).

Mounted only when P2A_DEVEL_RUNTIME=1. The prompt construction, model call and
structured parsing are performed by the upstream clusterProfiler::interpret;
this layer only validates inputs, resolves credentials and serialises outputs.

LLM output is explicitly marked non-reproducible: model, provider, endpoint,
input row count and generation time are returned with every result.
"""

from __future__ import annotations

from pathlib import Path

from fastmcp import FastMCP

from _runtime import ToolError, abs_path, read_csv, run_r

mcp = FastMCP("clusterprofiler-devel-interpret")


@mcp.tool
def interpret_enrichment(
    pathways_path: str,
    context: str | None = None,
    model: str | None = None,
    provider_id: str = "westlakehpc",
    n_pathways: int = 20,
    max_tokens: int | None = None,
    temperature: float = 0.3,
    prior: str | None = None,
    insecure: bool = True,
    request_timeout: int | None = None,
    use_upstream_interpret: bool = False,
) -> dict:
    """LLM interpretation of an enrichment table (clusterProfiler::interpret).

    pathways_path: a CSV enrichment result with columns such as ID, Description,
    p.adjust and geneID. `context` describes the experiment. `prior` optionally
    carries another tool's conclusion to be adjudicated (Confirmed / Refined /
    Corrected / Not assessable).

    Default model: westlakehpc:glm-5.3-flash via the local magpie provider
    config. Credentials come from P2A_LLM_API_KEY / P2A_LLM_BASE_URL or from
    P2A_LLM_CONFIG (default ~/.config/magpie/providers.json); they are never
    stored in this project. `insecure` disables TLS verification for the
    self-signed internal endpoint.

    By default this uses a **minimal JSON schema over a plain chat completion**
    and reports `fallback=True`, because the WestlakeHPC endpoint rejects
    aisdk's structured-object request (`finish_reason=blocked` / HTTP 500).
    Set `use_upstream_interpret=True` on a compatible endpoint to get the full
    clusterProfiler::interpret schema (overview, regulatory_drivers,
    key_mechanisms, crosstalk, hypothesis, narrative, ...).

    This is an LLM-backed call: output is NOT reproducible and must not be
    treated as an enrichment statistic. Mode-specific defaults: the minimal
    fallback uses 2048 tokens / 300 s, while the full upstream schema uses
    4096 tokens / 900 s (verified at roughly 6-7 minutes for a two-term table).
    A parse failure raises a tool error instead of returning prose as if it
    were an interpretation. The response records model, provider, endpoint,
    input size and generation time.
    """
    if not Path(pathways_path).expanduser().is_file():
        raise ToolError(f"pathways file not found: {pathways_path}")
    ## The upstream schema is much larger and reasoning models need a longer
    ## budget; pick mode-appropriate defaults unless the caller overrode them.
    if max_tokens is None:
        max_tokens = 4096 if use_upstream_interpret else 2048
    if request_timeout is None:
        request_timeout = 900 if use_upstream_interpret else 300
    if not isinstance(n_pathways, int) or n_pathways < 1:
        raise ToolError("n_pathways must be a positive integer")
    if not isinstance(max_tokens, int) or max_tokens < 64:
        raise ToolError("max_tokens must be an integer >= 64")
    if not 0.0 <= temperature <= 2.0:
        raise ToolError("temperature must be between 0 and 2")

    payload = run_r("devel_interpret.R", "interpret", {
        "pathways_path": abs_path(pathways_path),
        "context": context, "model": model, "provider_id": provider_id,
        "n_pathways": n_pathways, "max_tokens": max_tokens,
        "temperature": temperature, "prior": prior,
        "api_format": "chat_completions", "insecure": insecure,
        "request_timeout": request_timeout,
        "use_upstream_interpret": use_upstream_interpret,
    }, "interpret")

    json_path = Path(payload.get("artifact", ""))
    csv_path = Path(payload.get("csv_artifact", ""))
    artifacts = []
    if json_path:
        artifacts.append({"path": str(json_path), "kind": "json",
                          "description": "Full structured interpretation object"})
    if csv_path:
        artifacts.append({"path": str(csv_path), "kind": "csv",
                          "description": "Flattened interpretation fields"})
    return {
        "overview": payload.get("overview", ""),
        "fields": payload.get("fields", []),
        "model": payload.get("model"),
        "provider": payload.get("provider"),
        "base_url": payload.get("base_url"),
        "reproducible": payload.get("reproducible", False),
        "llm_unavailable": payload.get("llm_unavailable", False),
        "llm_error": payload.get("llm_error"),
        "fallback": payload.get("fallback", False),
        "schema": payload.get("schema", "upstream"),
        "generated_at": payload.get("generated_at"),
        "input_rows": payload.get("input_rows"),
        "artifacts": artifacts,
        "preview": read_csv(csv_path, 25) if csv_path and csv_path.exists() else [],
        "diagnostics": (payload.get("_stderr") or "")[-800:],
    }


@mcp.tool
def interpret_with_prior(
    pathways_path: str,
    prior_path: str | None = None,
    context: str | None = None,
    prior: str | None = None,
    model: str | None = None,
    provider_id: str = "westlakehpc",
    n_pathways: int = 20,
    max_prior_rows: int = 30,
    max_tokens: int | None = None,
    temperature: float = 0.3,
    insecure: bool = True,
    request_timeout: int | None = None,
    use_upstream_interpret: bool = False,
) -> dict:
    """Close the loop: adjudication/verification evidence -> LLM conclusion.

    `pathways_path` is the enrichment CSV; `prior_path` is a verdicts CSV
    (from `adjudicate_evidence`), a `pathway_evidence` CSV, or a JSON
    adjudication object. `prior` adds free text. The dispatcher converts the
    verdict rows into an evidence-bounded prior, then asks the model for a
    structured conclusion with `prior_verdict` = Confirmed / Refined /
    Corrected / Not assessable.

    Wording is constrained: only `supported` with level A/B may be written as
    a mechanism, `single_source` stays a hypothesis, `absent` differs from
    `untested`, and level C may never be written as a regulatory conclusion.

    Default uses a minimal chat-completion schema (fast, `fallback=True`);
    `use_upstream_interpret=True` calls clusterProfiler::interpret(prior=)
    with its full schema. Like all LLM tools this is non-reproducible; the
    response records model, provider, endpoint, input/prior row counts and
    generation time.
    """
    if not Path(pathways_path).expanduser().is_file():
        raise ToolError(f"pathways file not found: {pathways_path}")
    if prior_path and not Path(prior_path).expanduser().is_file():
        raise ToolError(f"prior file not found: {prior_path}")
    if not prior_path and not (prior and prior.strip()):
        raise ToolError("supply prior_path or prior text")
    if max_tokens is None:
        max_tokens = 4096 if use_upstream_interpret else 2048
    if request_timeout is None:
        request_timeout = 900 if use_upstream_interpret else 300
    if n_pathways < 1 or max_prior_rows < 1:
        raise ToolError("n_pathways and max_prior_rows must be positive integers")

    payload = run_r("devel_interpret.R", "interpret_prior", {
        "pathways_path": abs_path(pathways_path),
        "prior_path": abs_path(prior_path) if prior_path else None,
        "context": context, "prior": prior, "model": model,
        "provider_id": provider_id, "n_pathways": n_pathways,
        "max_prior_rows": max_prior_rows, "max_tokens": max_tokens,
        "temperature": temperature, "api_format": "chat_completions",
        "insecure": insecure, "request_timeout": request_timeout,
        "use_upstream_interpret": use_upstream_interpret,
    }, "interpret_prior")

    json_path = Path(payload.get("artifact", ""))
    csv_path = Path(payload.get("csv_artifact", ""))
    artifacts = []
    if json_path:
        artifacts.append({"path": str(json_path), "kind": "json",
                          "description": "Adjudicated structured conclusion"})
    if csv_path:
        artifacts.append({"path": str(csv_path), "kind": "csv",
                          "description": "Flattened conclusion fields"})
    return {
        "conclusion": payload.get("conclusion", ""),
        "prior_verdict": payload.get("prior_verdict"),
        "fields": payload.get("fields", []),
        "model": payload.get("model"),
        "provider": payload.get("provider"),
        "base_url": payload.get("base_url"),
        "reproducible": payload.get("reproducible", False),
        "llm_unavailable": payload.get("llm_unavailable", False),
        "llm_error": payload.get("llm_error"),
        "fallback": payload.get("fallback", False),
        "schema": payload.get("schema"),
        "generated_at": payload.get("generated_at"),
        "input_rows": payload.get("input_rows"),
        "prior_rows": payload.get("prior_rows"),
        "prior_classes": payload.get("prior_classes", []),
        "artifacts": artifacts,
        "preview": read_csv(csv_path, 25) if csv_path and csv_path.exists() else [],
        "diagnostics": (payload.get("_stderr") or "")[-800:],
    }
