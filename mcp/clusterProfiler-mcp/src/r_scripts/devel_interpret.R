#!/usr/bin/env Rscript
## Devel-runtime LLM interpretation dispatcher (clusterProfiler >= 4.21.x).
## Only reachable with P2A_DEVEL_RUNTIME=1 and a devel R library.
## Credentials are NEVER stored in this project: they come from P2A_LLM_API_KEY
## or from a provider config file (default ~/.config/magpie/providers.json).

args_all <- commandArgs(trailingOnly = FALSE)
script_dir <- gsub("~+~", " ", dirname(sub("^--file=", "", args_all[grep("^--file=", args_all)])), fixed = TRUE)
source(file.path(script_dir, "cp_common.R"))
activate_runtime()

suppressPackageStartupMessages({
    library(clusterProfiler)
    library(aisdk)
    library(jsonlite)
    library(httr)
})

cmd <- commandArgs(trailingOnly = TRUE)
action <- cmd[[1]]
spec <- read_json_arg(cmd[[2]])
outdir <- spec$outdir
if (is.null(outdir) || !nzchar(outdir)) fail("outdir is required")
dir.create(outdir, showWarnings = FALSE, recursive = TRUE)

if (!exists("interpret", where = asNamespace("clusterProfiler"), inherits = FALSE)) {
    fail("interpret is unavailable in the active runtime; clusterProfiler >= 4.21.x is required")
}

resolve_llm <- function(spec) {
    pid <- as.character(spec$provider_id %||% "westlakehpc")
    key <- Sys.getenv("P2A_LLM_API_KEY", unset = "")
    base <- Sys.getenv("P2A_LLM_BASE_URL", unset = "")
    if (!nzchar(key) || !nzchar(base)) {
        cfg_path <- normalize_path(path.expand(
            Sys.getenv("P2A_LLM_CONFIG", unset = "~/.config/magpie/providers.json")))
        if (!file.exists(cfg_path)) fail(paste0("LLM provider config not found: ", cfg_path))
        cfg <- jsonlite::fromJSON(cfg_path, simplifyVector = FALSE)
        row <- NULL
        for (p in cfg$providers) if (identical(p$id, pid)) { row <- p; break }
        if (is.null(row)) fail(paste0("provider '", pid, "' not found in ", cfg_path))
        if (!nzchar(key)) key <- as.character(row$key %||% "")
        if (!nzchar(base)) base <- as.character(row$responses %||% row$chat %||% row$base_url %||% "")
    }
    if (!nzchar(key) || !nzchar(base)) fail("LLM API key or base URL is missing")
    list(id = pid, key = key, base = base)
}

switch(action,
    interpret = {
        llm_unavailable <- FALSE
        llm_error <- NULL
        p <- normalize_path(spec$pathways_path)
        if (!file.exists(p)) fail(paste0("pathways file not found: ", p))
        df <- utils::read.csv(p, stringsAsFactors = FALSE, check.names = FALSE)
        if (!nrow(df)) fail("pathways table has no rows")

        llm <- resolve_llm(spec)
        ## The WestlakeHPC endpoint uses an IP with a self-signed certificate.
        if (isTRUE(spec$insecure)) {
            httr::set_config(httr::config(ssl_verifypeer = 0, ssl_verifyhost = 0))
        }
        ## A flaky proxy must fail fast, never hang the R dispatcher for 15 min.
        httr::set_config(httr::timeout(as.numeric(spec$request_timeout %||% 300)))
        pr <- aisdk::create_custom_provider(
            llm$id, llm$base, api_key = llm$key,
            api_format = as.character(spec$api_format %||% "chat_completions"))
        aisdk::register_provider(llm$id, function() pr)
        model <- as.character(spec$model %||% paste0(llm$id, ":glm-5.3-flash"))
        aisdk::set_model(model)

        ## Two paths:
        ##  - default: plain chat completion with a minimal JSON schema. The
        ##    WestlakeHPC endpoint rejects aisdk's structured-object request
        ##    (finish_reason=blocked / 500), but ordinary chat completions work.
        ##  - use_upstream_interpret=TRUE: the full clusterProfiler::interpret
        ##    schema, for endpoints that support aisdk's generate_object().
        ## The fallback is always labelled in the response, never disguised as
        ## an upstream interpretation.
        fallback <- FALSE
        if (isTRUE(spec$use_upstream_interpret)) {
            res <- interpret(
                df,
                context = spec$context,
                n_pathways = as.integer(spec$n_pathways),
                model = model,
                max_tokens = as.integer(spec$max_tokens),
                temperature = as.numeric(spec$temperature),
                prior = spec$prior,
                reduce = FALSE
            )
            out <- unclass(res)
            overview <- as.character(out$overview %||% "")
            if (grepl("LLM call failed|could not complete the task|no usable tool observations|could not be parsed as valid JSON",
                      overview, ignore.case = TRUE)) {
                fail(paste0("LLM interpretation did not produce a structured result: ",
                            substr(overview, 1, 300)))
            }
            schema <- "upstream"
        } else {
            fallback <- TRUE
            top <- utils::head(df, as.integer(spec$n_pathways))
            cols <- intersect(c("ID", "Description", "p.adjust", "pvalue",
                                "geneID", "Count"), colnames(top))
            lines <- vapply(seq_len(nrow(top)), function(i) {
                paste(vapply(cols, function(cc) {
                    v <- as.character(top[[cc]][i])
                    if (!length(v) || is.na(v[1])) v <- ""
                    if (nchar(v) > 120) v <- substr(v, 1, 120)
                    paste0(cc, "=", v)
                }, character(1)), collapse = " | ")
            }, character(1))
            ctx <- as.character(spec$context %||% "")
            sys <- paste0(
                "You are a bioinformatics assistant interpreting functional enrichment results. ",
                "Return ONLY a single JSON object with exactly these string fields: ",
                "overview, key_mechanisms, hypothesis, caveats. ",
                "No markdown, no code fences, no extra text. ",
                "Keep each field to 1-2 sentences (under 60 words). ",
                "Base every claim only on the table provided; state uncertainty explicitly.")
            usr <- paste0("Experiment context: ",
                          if (nzchar(ctx)) ctx else "(not provided)",
                          "\n\nEnrichment table (", nrow(top), " terms):\n",
                          paste(lines, collapse = "\n"))
            mdl <- pr$language_model(sub("^[^:]+:", "", model))
            raw <- tryCatch(mdl$generate(
                messages = list(list(role = "system", content = sys),
                                list(role = "user", content = usr)),
                max_tokens = max(2048L, as.integer(spec$max_tokens)),
                temperature = as.numeric(spec$temperature)),
                error = function(e) { llm_error <<- conditionMessage(e); NULL })
            txt <- if (is.null(raw)) "" else trimws(as.character(raw$text %||% "")[1])
            if (nzchar(txt)) {
                clean <- gsub("^```(json)?\\s*|\\s*```$", "", txt)
                parsed <- tryCatch(jsonlite::fromJSON(clean, simplifyVector = FALSE),
                                   error = function(e) NULL)
                ## Reasoning models can exhaust the token budget mid-JSON. Recover
                ## the complete fields that did arrive instead of dumping the raw
                ## (broken) JSON into `overview`.
                grab <- function(key) {
                    pat <- paste0('"', key, '"\\s*:\\s*"((?:[^"\\\\]|\\\\.)*)"')
                    hit <- regmatches(clean, regexec(pat, clean, perl = TRUE))[[1]]
                    if (length(hit) < 2L) return("")
                    v <- gsub('\\\\n', "\n", hit[[2]])
                    gsub('\\\\"', '"', v)
                }
                out <- if (is.list(parsed) && !is.null(parsed$overview)) {
                    parsed
                } else {
                    vals <- vapply(c("overview", "key_mechanisms", "hypothesis", "caveats"),
                                   grab, character(1))
                    if (nzchar(vals[["overview"]])) {
                        recovered <- as.list(vals)
                        recovered$caveats <- if (nzchar(vals[["caveats"]])) vals[["caveats"]] else
                            "Model output was truncated; only complete JSON fields were recovered."
                        recovered
                    } else {
                        list(overview = txt, key_mechanisms = "", hypothesis = "",
                             caveats = "Model returned plain text instead of JSON; raw text kept in overview.")
                    }
                }
                out$schema <- "minimal"
                out$fallback <- TRUE
                overview <- as.character(out$overview %||% "")
                schema <- "minimal"
            } else {
                ## Deterministic degradation when the endpoint is down. Never
                ## present a table summary as if a model had interpreted it.
                if (is.null(llm_error)) llm_error <- "LLM returned empty text"
                terms <- if ("Description" %in% colnames(top))
                    paste(utils::head(as.character(top[["Description"]]), 5),
                          collapse = "; ") else "(no Description column)"
                out <- list(
                    overview = sprintf(
                        paste0("Deterministic summary of %d enrichment terms ",
                               "(%d shown); leading terms: %s. No model interpretation was produced."),
                        nrow(df), nrow(top), substr(terms, 1, 280)),
                    key_mechanisms = "", hypothesis = "",
                    caveats = paste0("LLM endpoint unavailable (",
                                     substr(llm_error, 1, 160),
                                     "). This is a DETERMINISTIC table summary, not a model interpretation."),
                    schema = "deterministic_summary_only", fallback = TRUE)
                overview <- out$overview
                schema <- "deterministic_summary_only"
                llm_unavailable <- TRUE
            }
        }
        json_path <- file.path(outdir, "interpretation.json")
        writeLines(jsonlite::toJSON(out, auto_unbox = TRUE, null = "null",
                                   pretty = TRUE, force = TRUE), json_path)
        flatten <- function(z) {
            if (is.null(z)) return("")
            if (is.atomic(z) && length(z) <= 1L) return(as.character(z))
            "<structured>"
        }
        rows <- data.frame(
            field = names(out),
            value = vapply(out, flatten, character(1)),
            stringsAsFactors = FALSE
        )
        csv_path <- file.path(outdir, "interpretation.csv")
        utils::write.csv(rows, csv_path, row.names = FALSE)

        emit(tool = "interpret", model = model, provider = llm$id,
             base_url = llm$base,
             ## A deterministic degraded summary IS reproducible; LLM text is not.
             reproducible = llm_unavailable,
             llm_unavailable = llm_unavailable,
             llm_error = if (!is.null(llm_error))
                 substr(as.character(llm_error), 1, 300) else NULL,
             fallback = fallback, schema = schema,
             generated_at = as.character(Sys.time()),
             input_rows = nrow(df), fields = I(names(out)),
             overview = overview,
             rows = nrow(rows), columns = I(colnames(rows)),
             artifact = json_path, csv_artifact = csv_path)
    },
    ## ------------------------------------------------------------ C35/C36 ----
    ## Closed loop: adjudication/verification output -> prior -> LLM conclusion.
    ## The verdict table is turned into a compact, evidence-bounded prior and
    ## the LLM is told which wording each verdict permits. Two schemas:
    ##  - default: minimal chat completion with an explicit prior_verdict
    ##  - use_upstream_interpret: clusterProfiler::interpret(prior=)
    interpret_prior = {
        llm_unavailable <- FALSE
        llm_error <- NULL
        pp <- normalize_path(spec$pathways_path)
        if (!file.exists(pp)) fail(paste0("pathways file not found: ", pp))
        df <- utils::read.csv(pp, stringsAsFactors = FALSE, check.names = FALSE)
        if (!nrow(df)) fail("pathways table has no rows")

        ## Build the prior from a verdicts CSV, a pathway_evidence CSV or a
        ## JSON adjudication object; never invent evidence that is not there.
        prior_lines <- character(0)
        prior_meta <- character(0)
        if (!is.null(spec$prior_path)) {
            fp <- normalize_path(spec$prior_path)
            if (!file.exists(fp)) fail(paste0("prior file not found: ", fp))
            pv <- if (grepl("\\.json$", fp, ignore.case = TRUE)) {
                ## simplifyVector=TRUE turns a JSON array of verdict objects
                ## into a data.frame with one row per verdict.
                j <- jsonlite::fromJSON(fp, simplifyVector = TRUE)
                v <- if (!is.null(j$verdicts)) j$verdicts else j
                as.data.frame(v, stringsAsFactors = FALSE)
            } else {
                utils::read.csv(fp, stringsAsFactors = FALSE, check.names = FALSE)
            }
            if (!nrow(pv)) fail("prior file contains no verdicts")
            keycol <- if ("regulator" %in% colnames(pv)) "regulator" else
                      if ("pathway" %in% colnames(pv)) "pathway" else colnames(pv)[[1]]
            vcol <- if ("verdict" %in% colnames(pv)) "verdict" else NULL
            lcol <- if ("level" %in% colnames(pv)) "level" else
                    if ("max_level" %in% colnames(pv)) "max_level" else NULL
            rcols <- intersect(c(keycol, vcol, lcol, "sources", "reason"), colnames(pv))
            pv <- utils::head(pv, as.integer(spec$max_prior_rows %||% 30))
            prior_lines <- vapply(seq_len(nrow(pv)), function(i) {
                paste(vapply(rcols, function(cc) {
                    val <- as.character(pv[[cc]][i])
                    if (!length(val) || is.na(val[1])) val <- "NA"
                    paste0(cc, "=", substr(val, 1, 100))
                }, character(1)), collapse = "; ")
            }, character(1))
            if (!is.null(vcol)) prior_meta <- names(table(as.character(pv[[vcol]])))
        }
        free_prior <- as.character(spec$prior %||% "")
        prior_text <- paste(c(
            if (nzchar(free_prior)) paste0("Free-text prior: ", free_prior) else character(0),
            if (length(prior_lines)) c("Structured verdicts (evidence-bounded):", prior_lines) else character(0)
        ), collapse = "\n")
        if (!nzchar(prior_text)) fail("no prior supplied (give prior_path or prior)")

        llm <- resolve_llm(spec)
        if (isTRUE(spec$insecure)) {
            httr::set_config(httr::config(ssl_verifypeer = 0, ssl_verifyhost = 0))
        }
        httr::set_config(httr::timeout(as.numeric(spec$request_timeout %||% 300)))
        pr <- aisdk::create_custom_provider(
            llm$id, llm$base, api_key = llm$key,
            api_format = as.character(spec$api_format %||% "chat_completions"))
        aisdk::register_provider(llm$id, function() pr)
        model <- as.character(spec$model %||% paste0(llm$id, ":glm-5.3-flash"))
        aisdk::set_model(model)

        fallback <- FALSE
        if (isTRUE(spec$use_upstream_interpret)) {
            res <- interpret(df, context = spec$context, prior = prior_text,
                             n_pathways = as.integer(spec$n_pathways), model = model,
                             max_tokens = as.integer(spec$max_tokens),
                             temperature = as.numeric(spec$temperature), reduce = FALSE)
            out <- unclass(res)
            overview <- as.character(out$overview %||% "")
            if (grepl("LLM call failed|could not complete the task|no usable tool observations|could not be parsed as valid JSON",
                      overview, ignore.case = TRUE)) {
                fail(paste0("upstream interpret(prior=) did not produce a structured result: ",
                            substr(overview, 1, 300)))
            }
            schema <- "upstream_prior"
        } else {
            fallback <- TRUE
            top <- utils::head(df, as.integer(spec$n_pathways))
            cols <- intersect(c("ID", "Description", "p.adjust", "pvalue", "geneID", "Count"),
                              colnames(top))
            lines <- vapply(seq_len(nrow(top)), function(i) {
                paste(vapply(cols, function(cc) {
                    v <- as.character(top[[cc]][i])
                    if (!length(v) || is.na(v[1])) v <- ""
                    paste0(cc, "=", substr(v, 1, 120))
                }, character(1)), collapse = " | ")
            }, character(1))
            ctx <- as.character(spec$context %||% "")
            sys <- paste0(
                "You are adjudicating a prior conclusion against functional enrichment results. ",
                "Return ONLY a single JSON object with exactly these string fields: ",
                "conclusion, prior_verdict, rationale, caveats. ",
                "prior_verdict MUST be one of: Confirmed, Refined, Corrected, Not assessable. ",
                "Wording constraints: only a 'supported' verdict with level A or B may be written ",
                "as a mechanism; 'single_source' is a hypothesis only; 'absent' means looked and ",
                "not found; 'untested' means never examined and must not be written as absent; ",
                "level C may never be written as a regulatory conclusion. ",
                "Use Corrected when the enrichment evidence contradicts the prior, ",
                "Refined when it narrows it, Confirmed when it agrees, and Not assessable ",
                "when the evidence cannot decide. No markdown, no code fences, no extra text. ",
                "Keep each field to 1-2 sentences (under 60 words).")
            usr <- paste0("Experiment context: ",
                          if (nzchar(ctx)) ctx else "(not provided)",
                          "\n\nPRIOR (do not overrule without evidence):\n", prior_text,
                          "\n\nEnrichment table (", nrow(top), " terms):\n",
                          paste(lines, collapse = "\n"))
            mdl <- pr$language_model(sub("^[^:]+:", "", model))
            raw <- tryCatch(mdl$generate(
                messages = list(list(role = "system", content = sys),
                                list(role = "user", content = usr)),
                max_tokens = max(2048L, as.integer(spec$max_tokens)),
                temperature = as.numeric(spec$temperature)),
                error = function(e) { llm_error <<- conditionMessage(e); NULL })
            txt <- if (is.null(raw)) "" else trimws(as.character(raw$text %||% "")[1])
            if (nzchar(txt)) {
                clean <- gsub("^```(json)?\\s*|\\s*```$", "", txt)
                parsed <- tryCatch(jsonlite::fromJSON(clean, simplifyVector = FALSE),
                                   error = function(e) NULL)
                grab <- function(key) {
                    pat <- paste0('"', key, '"\\s*:\\s*"((?:[^"\\\\]|\\\\.)*)"')
                    hit <- regmatches(clean, regexec(pat, clean, perl = TRUE))[[1]]
                    if (length(hit) < 2L) return("")
                    gsub('\\\\"', '"', gsub('\\\\n', "\n", hit[[2]]))
                }
                vals <- vapply(c("conclusion", "prior_verdict", "rationale", "caveats"),
                               grab, character(1))
                out <- if (is.list(parsed) && !is.null(parsed$conclusion)) {
                    as.list(parsed)
                } else if (nzchar(vals[["conclusion"]])) {
                    as.list(vals)
                } else {
                    list(conclusion = txt, prior_verdict = "Not assessable",
                         rationale = "", caveats = "Model returned plain text; raw text kept in conclusion.")
                }
                schema <- "adjudicated"
            } else {
                ## Deterministic degradation when the LLM endpoint is down.
                ## NEVER present rule-based text as a model interpretation:
                ## schema, reproducible flag and caveats all say what happened.
                if (is.null(llm_error)) llm_error <- "LLM returned empty text"
                vv <- if (exists("pv", inherits = FALSE)) pv else NULL
                counts <- if (!is.null(vv) && "verdict" %in% colnames(vv))
                    table(as.character(vv[["verdict"]])) else NULL
                n_of <- function(k) if (!is.null(counts) && k %in% names(counts))
                    as.integer(counts[[k]]) else 0L
                n_sup <- n_of("supported"); n_single <- n_of("single_source")
                n_abs <- n_of("absent"); n_unt <- n_of("untested")
                total <- if (!is.null(vv)) nrow(vv) else 0L
                strong <- if (!is.null(vv) && all(c("verdict", "level") %in% colnames(vv)))
                    sum(as.character(vv$verdict) == "supported" &
                        as.character(vv$level) %in% c("A", "B")) else 0L
                pv_rule <- if (strong > 0L) "Confirmed" else
                           if (n_single > 0L) "Refined" else "Not assessable"
                out <- list(
                    conclusion = sprintf(
                        paste0("Verdict table: %d rows (%d supported, %d single_source, ",
                               "%d absent, %d untested). %d supported claim(s) carry A/B ",
                               "evidence and may be written as mechanisms; single_source stays a ",
                               "hypothesis and C-level evidence may not be written as a regulatory conclusion."),
                        total, n_sup, n_single, n_abs, n_unt, strong),
                    prior_verdict = pv_rule,
                    rationale = if (strong > 0L)
                        "At least one supported verdict has A/B evidence, so the prior is confirmed within that scope."
                        else "No supported A/B verdict is present; the prior cannot be confirmed from this evidence.",
                    caveats = paste0(
                        "LLM endpoint unavailable (", substr(llm_error, 1, 160),
                        "). This conclusion was produced by DETERMINISTIC verdict rules, not by a model. ",
                        "Re-run when the endpoint recovers for a true interpret(prior=) result."))
                schema <- "deterministic_prior_only"
                llm_unavailable <- TRUE
            }
        }
        pv_out <- as.character(out$prior_verdict %||% "Not assessable")
        allowed <- c("Confirmed", "Refined", "Corrected", "Not assessable")
        if (!pv_out %in% allowed) {
            out$caveats <- paste0(as.character(out$caveats %||% ""),
                                  " [prior_verdict normalised from '", pv_out, "']")
            out$prior_verdict <- "Not assessable"
            pv_out <- "Not assessable"
        }
        out$schema <- schema
        out$fallback <- fallback
        json_path <- file.path(outdir, "adjudicated_interpretation.json")
        writeLines(jsonlite::toJSON(out, auto_unbox = TRUE, null = "null",
                                   pretty = TRUE, force = TRUE), json_path)
        flatten <- function(z) {
            if (is.null(z)) return("")
            if (is.atomic(z) && length(z) <= 1L) return(as.character(z))
            "<structured>"
        }
        rows <- data.frame(field = names(out),
                           value = vapply(out, flatten, character(1)),
                           stringsAsFactors = FALSE)
        csv_path <- file.path(outdir, "adjudicated_interpretation.csv")
        utils::write.csv(rows, csv_path, row.names = FALSE)

        emit(tool = "interpret_prior", model = model, provider = llm$id,
             base_url = llm$base,
             ## A rule-based degraded result IS reproducible; an LLM result is not.
             reproducible = llm_unavailable,
             llm_unavailable = llm_unavailable,
             llm_error = if (!is.null(llm_error))
                 substr(as.character(llm_error), 1, 300) else NULL,
             fallback = fallback, schema = schema,
             generated_at = as.character(Sys.time()),
             input_rows = nrow(df), prior_rows = length(prior_lines),
             prior_classes = I(prior_meta), prior_verdict = pv_out,
             fields = I(names(out)), conclusion = as.character(out$conclusion %||% ""),
             rows = nrow(rows), columns = I(colnames(rows)),
             artifact = json_path, csv_artifact = csv_path)
    },
    fail(paste0("unknown action for this module: ", action))
)
