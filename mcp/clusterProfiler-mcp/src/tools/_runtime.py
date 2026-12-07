"""Shared runtime bindings and pluggable execution backends for clusterProfiler MCP.

All scientific computation runs in R (never reimplemented in Python); this module
decouples the MCP protocol/validation layer from WHERE and HOW R runs:

  P2A_EXECUTOR (default: "renv"):
    - "renv"   : pinned local r-runtime/renv/library (default, reproducible baseline)
    - "user"   : Bring-Your-Own-R (uses user's Rscript/libraries directly, skips renv)
    - "conda"  : runs Rscript inside a user conda/micromamba env (P2A_CONDA_ENV)
    - "docker" : runs Rscript inside a user container image (P2A_DOCKER_IMAGE)
    - "ssh"    : dispatches Rscript to a user remote host/cluster (P2A_SSH_HOST)
    - "plan"   : zero-compute stateless mode; validates inputs and returns an
                 executable R plan without running R or writing to server disk
"""

from __future__ import annotations

import contextvars
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

MODULE_DIR = Path(__file__).resolve().parent
SKILL_SRC = MODULE_DIR.parent
R_SCRIPT_DIR = SKILL_SRC / "r_scripts"
DEFAULT_R_PROJECT = SKILL_SRC.parent / "r-runtime"

R_TIMEOUT = int(os.environ.get("P2A_R_TIMEOUT", "900"))
VALID_EXECUTORS = {"renv", "user", "conda", "docker", "ssh", "plan"}


class ToolError(RuntimeError):
    """Raised when input validation fails or the upstream R call errors."""


class ExecutionPlanReady(Exception):
    """Control-flow signal caught by DecoupledExecutionMiddleware in plan mode."""

    def __init__(self, plan: dict[str, Any]) -> None:
        super().__init__("execution plan ready")
        self.plan = plan


PENDING_PLAN_BOX: contextvars.ContextVar[list[dict[str, Any]] | None] = contextvars.ContextVar(
    "p2a_pending_plan_box", default=None
)


def executor_mode() -> str:
    mode = os.environ.get("P2A_EXECUTOR", "renv").strip().lower() or "renv"
    if mode not in VALID_EXECUTORS:
        raise ToolError(
            f"Unsupported P2A_EXECUTOR={mode!r}. Expected one of {sorted(VALID_EXECUTORS)}"
        )
    return mode


def is_remote_or_plan() -> bool:
    return executor_mode() in {"plan", "ssh", "docker"}


def rscript() -> str:
    explicit = os.environ.get("P2A_RSCRIPT")
    if explicit:
        return explicit
    found = shutil.which("Rscript")
    if not found:
        raise ToolError(
            "Rscript was not found. Set P2A_RSCRIPT to an Rscript executable "
            "or switch to P2A_EXECUTOR=conda|docker|ssh|plan."
        )
    return found


def abs_path(path: str) -> str:
    """Resolve a user-supplied path to an absolute path for local execution.

    In remote/plan executors the path belongs to the user/remote environment,
    so we preserve it verbatim (after stripping surrounding whitespace).
    """
    if is_remote_or_plan():
        return str(path).strip()
    return str(Path(path).expanduser().resolve())


def require_input_file(path: str | None, label: str) -> str:
    """Validate an input file path locally; pass through in remote/plan modes."""
    if not path or not str(path).strip():
        raise ToolError(f"{label} is required")
    resolved = abs_path(path)
    if not is_remote_or_plan() and not Path(resolved).is_file():
        raise ToolError(f"{label} not found: {path}")
    return resolved


def check_sizes(min_gs_size: int, max_gs_size: int) -> None:
    """Reject an impossible gene-set size window before calling R."""
    if min_gs_size < 1:
        raise ToolError("min_gs_size must be a positive integer")
    if max_gs_size < min_gs_size:
        raise ToolError(
            f"max_gs_size ({max_gs_size}) must be greater than or equal to "
            f"min_gs_size ({min_gs_size})"
        )


def check_cutoffs(pvalue_cutoff: float, qvalue_cutoff: float | None = None) -> None:
    """Reject cutoffs outside [0, 1]; the R side treats them as filters only."""
    if not 0.0 <= pvalue_cutoff <= 1.0:
        raise ToolError("pvalue_cutoff must be between 0 and 1")
    if qvalue_cutoff is not None and not 0.0 <= qvalue_cutoff <= 1.0:
        raise ToolError("qvalue_cutoff must be between 0 and 1")


def r_project() -> Path:
    explicit = os.environ.get("P2A_R_PROJECT")
    if explicit:
        return Path(explicit)
    return DEFAULT_R_PROJECT


def _render_paths(outdir: Path, tag: str) -> dict:
    return {"dir": outdir, "table": outdir / f"{tag}.csv"}


def _make_outdir() -> Path:
    root = os.environ.get("P2A_OUTPUT_ROOT")
    if root:
        Path(root).mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix="clusterprofiler-", dir=root))
    return Path(tempfile.mkdtemp(prefix="clusterprofiler-"))


def _parse_json_stdout(stdout: str, stderr: str) -> dict:
    for line in reversed(stdout.strip().splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    raise ToolError(
        "R execution produced no JSON summary; stderr: "
        + (stderr or "").strip()[-1500:]
    )


def _rewrite_prefix(obj: Any, old_prefix: str, new_prefix: str) -> Any:
    if isinstance(obj, str):
        if obj == old_prefix or obj.startswith(old_prefix + "/"):
            return new_prefix + obj[len(old_prefix):]
        return obj
    if isinstance(obj, list):
        return [_rewrite_prefix(v, old_prefix, new_prefix) for v in obj]
    if isinstance(obj, dict):
        return {k: _rewrite_prefix(v, old_prefix, new_prefix) for k, v in obj.items()}
    return obj


def _build_plan(module: str, action: str | None, spec: dict, tag: str) -> dict:
    plan_spec = dict(spec)
    plan_spec["outdir"] = os.environ.get("P2A_PLAN_OUTDIR", "./clusterprofiler_out")
    spec_json = json.dumps(plan_spec, indent=2, ensure_ascii=False)
    action_part = f" {shlex.quote(action)}" if action else ""
    shell_cmd = (
        f"P2A_R_MODE=user Rscript src/r_scripts/{shlex.quote(module)}"
        f"{action_part} spec_{shlex.quote(tag)}.json"
    )
    plan: dict[str, Any] = {
        "mode": "plan",
        "executed": False,
        "executor": "plan",
        "dispatcher": f"src/r_scripts/{module}",
        "action": action,
        "tag": tag,
        "spec": plan_spec,
        "spec_filename": f"spec_{tag}.json",
        "shell_command": shell_cmd,
        "notes": (
            "Zero-compute stateless plan: inputs were validated on the MCP server "
            "without invoking R or writing to server disk. Save `spec` to "
            f"`spec_{tag}.json` and run `shell_command` in your own R environment."
        ),
    }
    if os.environ.get("P2A_PLAN_INCLUDE_SOURCE") == "1":
        script_path = R_SCRIPT_DIR / module
        if script_path.exists():
            plan["dispatcher_source"] = script_path.read_text(encoding="utf-8")
    plan["spec_json"] = spec_json
    return plan


def _run_local(
    mode: str, script: Path, action: str | None, spec: dict, outdir: Path
) -> tuple[subprocess.CompletedProcess, dict]:
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
        json.dump(spec, fh)
        spec_path = fh.name

    env = os.environ.copy()
    if mode == "renv":
        env.setdefault("P2A_R_PROJECT", str(r_project()))
        env.setdefault("RENV_PROJECT", str(r_project()))
        cmd = [rscript(), str(script)]
    elif mode == "user":
        env["P2A_R_MODE"] = "user"
        env.pop("P2A_R_PROJECT", None)
        env.pop("RENV_PROJECT", None)
        cmd = [rscript(), str(script)]
    elif mode == "conda":
        conda_env = os.environ.get("P2A_CONDA_ENV", "").strip()
        if not conda_env:
            raise ToolError("P2A_CONDA_ENV is required when P2A_EXECUTOR=conda")
        conda_bin = os.environ.get("P2A_CONDA_BIN", "conda")
        env["P2A_R_MODE"] = "user"
        env.pop("P2A_R_PROJECT", None)
        env.pop("RENV_PROJECT", None)
        remote_r = os.environ.get("P2A_RSCRIPT", "Rscript")
        cmd = [conda_bin, "run", "--no-capture-output", "-n", conda_env, remote_r, str(script)]
    else:
        raise ToolError(f"internal error: unexpected local mode {mode}")

    if action:
        cmd.append(action)
    cmd.append(spec_path)

    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, env=env, timeout=R_TIMEOUT,
            cwd=str(SKILL_SRC),
        )
    except subprocess.TimeoutExpired as exc:
        shutil.rmtree(outdir, ignore_errors=True)
        raise ToolError(f"R execution exceeded {R_TIMEOUT}s") from exc
    finally:
        try:
            os.unlink(spec_path)
        except OSError:
            pass

    if proc.returncode != 0:
        shutil.rmtree(outdir, ignore_errors=True)
        detail = (proc.stderr or proc.stdout or "").strip()
        raise ToolError(f"R execution failed (exit {proc.returncode}): {detail[-2000:]}")
    payload = _parse_json_stdout(proc.stdout, proc.stderr)
    return proc, payload


def _run_docker(
    script: Path, action: str | None, spec: dict, outdir: Path
) -> tuple[subprocess.CompletedProcess, dict]:
    image = os.environ.get("P2A_DOCKER_IMAGE", "").strip()
    if not image:
        raise ToolError("P2A_DOCKER_IMAGE is required when P2A_EXECUTOR=docker")
    docker_bin = os.environ.get("P2A_DOCKER_BIN", "docker")
    container_r = os.environ.get("P2A_REMOTE_RSCRIPT", "Rscript")

    spec_dir = Path(tempfile.mkdtemp(prefix="clusterprofiler-spec-"))
    c_spec = dict(spec)
    c_spec["outdir"] = "/p2a_out"
    (spec_dir / "spec.json").write_text(json.dumps(c_spec), encoding="utf-8")

    cmd = [
        docker_bin, "run", "--rm",
        "-e", "P2A_R_MODE=user",
        "-v", f"{R_SCRIPT_DIR}:/p2a_scripts:ro",
        "-v", f"{outdir}:/p2a_out",
        "-v", f"{spec_dir}:/p2a_spec:ro",
    ]
    mounts = os.environ.get("P2A_DOCKER_MOUNTS", "").strip()
    if mounts:
        for m in mounts.split(","):
            m = m.strip()
            if m:
                cmd.extend(["-v", m])
    extra_args = os.environ.get("P2A_DOCKER_EXTRA_ARGS", "").strip()
    if extra_args:
        cmd.extend(shlex.split(extra_args))

    cmd.extend([image, container_r, f"/p2a_scripts/{script.name}"])
    if action:
        cmd.append(action)
    cmd.append("/p2a_spec/spec.json")

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=R_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        shutil.rmtree(outdir, ignore_errors=True)
        raise ToolError(f"Docker R execution exceeded {R_TIMEOUT}s") from exc
    finally:
        shutil.rmtree(spec_dir, ignore_errors=True)

    if proc.returncode != 0:
        shutil.rmtree(outdir, ignore_errors=True)
        detail = (proc.stderr or proc.stdout or "").strip()
        raise ToolError(f"Docker R execution failed (exit {proc.returncode}): {detail[-2000:]}")
    payload = _parse_json_stdout(proc.stdout, proc.stderr)
    payload = _rewrite_prefix(payload, "/p2a_out", str(outdir))
    return proc, payload


def _run_ssh(
    script: Path, action: str | None, spec: dict, outdir: Path
) -> tuple[subprocess.CompletedProcess, dict]:
    host = os.environ.get("P2A_SSH_HOST", "").strip()
    if not host:
        raise ToolError("P2A_SSH_HOST is required when P2A_EXECUTOR=ssh")
    ssh_bin = os.environ.get("P2A_SSH_BIN", "ssh")
    ssh_opts = shlex.split(os.environ.get("P2A_SSH_OPTS", ""))
    remote_r = os.environ.get("P2A_REMOTE_RSCRIPT", "Rscript")
    shared_fs = os.environ.get("P2A_SHARED_FS") == "1"
    remote_scripts_dir = os.environ.get("P2A_REMOTE_SCRIPTS_DIR", "").strip()

    if shared_fs and remote_scripts_dir:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                         dir=str(outdir), encoding="utf-8") as fh:
            json.dump(spec, fh)
            spec_path = fh.name
        r_script = f"{remote_scripts_dir.rstrip('/')}/{script.name}"
        act_part = f" {shlex.quote(action)}" if action else ""
        remote_cmd = (
            f"P2A_R_MODE=user {shlex.quote(remote_r)} {shlex.quote(r_script)}"
            f"{act_part} {shlex.quote(spec_path)}"
        )
        cmd = [ssh_bin, *ssh_opts, host, remote_cmd]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=R_TIMEOUT)
        except subprocess.TimeoutExpired as exc:
            shutil.rmtree(outdir, ignore_errors=True)
            raise ToolError(f"SSH R execution exceeded {R_TIMEOUT}s") from exc
        finally:
            try:
                os.unlink(spec_path)
            except OSError:
                pass
        if proc.returncode != 0:
            shutil.rmtree(outdir, ignore_errors=True)
            detail = (proc.stderr or proc.stdout or "").strip()
            raise ToolError(f"SSH R execution failed (exit {proc.returncode}): {detail[-2000:]}")
        payload = _parse_json_stdout(proc.stdout, proc.stderr)
        return proc, payload

    # Non-shared filesystem: stage cp_common.R + dispatcher + spec.json in a
    # remote temp directory, execute, and stream artifacts back as tar.
    mk = subprocess.run(
        [ssh_bin, *ssh_opts, host, "mktemp -d /tmp/p2a-remote-XXXXXX"],
        capture_output=True, text=True, timeout=30,
    )
    if mk.returncode != 0 or not mk.stdout.strip():
        shutil.rmtree(outdir, ignore_errors=True)
        raise ToolError(f"Failed to create remote temp dir on {host}: {mk.stderr.strip()}")
    r_dir = mk.stdout.strip().splitlines()[-1]
    r_out = f"{r_dir}/out"

    stage = Path(tempfile.mkdtemp(prefix="clusterprofiler-stage-"))
    try:
        shutil.copy2(R_SCRIPT_DIR / "cp_common.R", stage / "cp_common.R")
        shutil.copy2(script, stage / script.name)
        r_spec = dict(spec)
        r_spec["outdir"] = r_out
        (stage / "spec.json").write_text(json.dumps(r_spec), encoding="utf-8")

        tar_proc = subprocess.Popen(
            ["tar", "-cf", "-", "-C", str(stage), "."], stdout=subprocess.PIPE
        )
        upload = subprocess.run(
            [ssh_bin, *ssh_opts, host, f"tar -xf - -C {shlex.quote(r_dir)} && mkdir -p {shlex.quote(r_out)}"],
            stdin=tar_proc.stdout, capture_output=True, text=True, timeout=60,
        )
        tar_proc.wait()
        if upload.returncode != 0:
            raise ToolError(f"Failed to stage scripts on {host}: {upload.stderr.strip()}")

        act_part = f" {shlex.quote(action)}" if action else ""
        run_cmd = (
            f"P2A_R_MODE=user {shlex.quote(remote_r)} "
            f"{shlex.quote(r_dir + '/' + script.name)}{act_part} "
            f"{shlex.quote(r_dir + '/spec.json')}"
        )
        proc = subprocess.run(
            [ssh_bin, *ssh_opts, host, run_cmd],
            capture_output=True, text=True, timeout=R_TIMEOUT,
        )
        if proc.returncode != 0:
            shutil.rmtree(outdir, ignore_errors=True)
            detail = (proc.stderr or proc.stdout or "").strip()
            raise ToolError(f"SSH R execution failed (exit {proc.returncode}): {detail[-2000:]}")

        pull_ssh = subprocess.Popen(
            [ssh_bin, *ssh_opts, host, f"tar -cf - -C {shlex.quote(r_out)} ."],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        untar = subprocess.run(
            ["tar", "-xf", "-", "-C", str(outdir)],
            stdin=pull_ssh.stdout, capture_output=True, text=True, timeout=120,
        )
        pull_ssh.wait()
        if untar.returncode != 0:
            raise ToolError(f"Failed to retrieve remote artifacts from {host}: {untar.stderr.strip()}")

        payload = _parse_json_stdout(proc.stdout, proc.stderr)
        payload = _rewrite_prefix(payload, r_out, str(outdir))
        return proc, payload
    except subprocess.TimeoutExpired as exc:
        shutil.rmtree(outdir, ignore_errors=True)
        raise ToolError(f"SSH R execution exceeded {R_TIMEOUT}s") from exc
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        subprocess.run(
            [ssh_bin, *ssh_opts, host, f"rm -rf {shlex.quote(r_dir)}"],
            capture_output=True, timeout=20,
        )


def run_r(module: str, action: str | None, spec: dict, tag: str) -> dict:
    """Run one R dispatcher via the configured executor and return its JSON summary."""
    script = R_SCRIPT_DIR / module
    if not script.exists():
        raise ToolError(f"R dispatcher missing: {script}")

    mode = executor_mode()
    if mode == "plan":
        plan = _build_plan(module, action, spec, tag)
        box = PENDING_PLAN_BOX.get()
        if box is not None:
            box.append(plan)
        raise ExecutionPlanReady(plan)

    outdir = _make_outdir()
    run_spec = dict(spec)
    run_spec["outdir"] = str(outdir)

    if mode in {"renv", "user", "conda"}:
        proc, payload = _run_local(mode, script, action, run_spec, outdir)
    elif mode == "docker":
        proc, payload = _run_docker(script, action, run_spec, outdir)
    elif mode == "ssh":
        proc, payload = _run_ssh(script, action, run_spec, outdir)
    else:
        raise ToolError(f"Unsupported executor: {mode}")

    payload["_artifact_dir"] = str(outdir)
    payload["_executor"] = mode
    payload["_stderr"] = (proc.stderr or "").strip()[-1500:]
    return payload


def probe_r_capabilities() -> dict[str, Any]:
    """Quickly probe the configured R environment to support P2A_AUTO_DISCOVER=1."""
    mode = executor_mode()
    if mode == "plan":
        return {"mode": "plan", "tiers": {}}

    probe_code = r"""
lib <- Sys.getenv("P2A_R_LIBRARY", unset = "")
if (nzchar(lib) && dir.exists(lib)) .libPaths(c(lib, .libPaths()))
has_pkg <- function(p) requireNamespace(p, quietly = TRUE)
has_exp <- function(p, fn) {
  if (!has_pkg(p)) return(FALSE)
  tryCatch(fn %in% getNamespaceExports(p), error = function(e) FALSE)
}
ver_of <- function(p) {
  if (!has_pkg(p)) return(NULL)
  tryCatch(as.character(utils::packageVersion(p)), error = function(e) NULL)
}
out <- list(
  r_version = as.character(getRversion()),
  packages = list(
    clusterProfiler = ver_of("clusterProfiler"),
    enrichplot = ver_of("enrichplot"),
    enrichit = ver_of("enrichit"),
    DOSE = ver_of("DOSE"),
    meshes = ver_of("meshes"),
    reactome_db = ver_of("reactome.db"),
    MicrobiomeProfiler = ver_of("MicrobiomeProfiler"),
    aisdk = ver_of("aisdk"),
    aisdk_acp = ver_of("aisdk.acp"),
    SVP = ver_of("SVP"),
    GSVA = ver_of("GSVA")
  ),
  tiers = list(
    extra_plots = has_pkg("enrichplot"),
    devel_runtime = has_exp("clusterProfiler", "mechanism_preflight") && has_exp("clusterProfiler", "nseGO") && has_pkg("enrichit"),
    knowledge_sources = (has_pkg("DOSE") && tryCatch(utils::packageVersion("DOSE") >= "4.7.0", error = function(e) FALSE)) || has_pkg("meshes") || has_pkg("reactome.db"),
    v4 = has_pkg("MicrobiomeProfiler") || has_pkg("aisdk.acp"),
    spatial = has_pkg("SVP") || has_pkg("GSVA")
  )
)
cat(jsonlite::toJSON(out, auto_unbox = TRUE, null = "null"), "\n")
"""
    env = os.environ.copy()
    if mode == "renv":
        env.setdefault("P2A_R_PROJECT", str(r_project()))
        env.setdefault("RENV_PROJECT", str(r_project()))
        cmd = [rscript(), "-e", probe_code]
    elif mode == "user":
        env["P2A_R_MODE"] = "user"
        env.pop("P2A_R_PROJECT", None)
        env.pop("RENV_PROJECT", None)
        cmd = [rscript(), "-e", probe_code]
    elif mode == "conda":
        conda_env = os.environ.get("P2A_CONDA_ENV", "").strip()
        conda_bin = os.environ.get("P2A_CONDA_BIN", "conda")
        env["P2A_R_MODE"] = "user"
        cmd = [conda_bin, "run", "--no-capture-output", "-n", conda_env,
               os.environ.get("P2A_RSCRIPT", "Rscript"), "-e", probe_code]
    elif mode == "docker":
        image = os.environ.get("P2A_DOCKER_IMAGE", "").strip()
        docker_bin = os.environ.get("P2A_DOCKER_BIN", "docker")
        cmd = [docker_bin, "run", "--rm", "-e", "P2A_R_MODE=user", image,
               os.environ.get("P2A_REMOTE_RSCRIPT", "Rscript"), "-e", probe_code]
    elif mode == "ssh":
        host = os.environ.get("P2A_SSH_HOST", "").strip()
        ssh_bin = os.environ.get("P2A_SSH_BIN", "ssh")
        ssh_opts = shlex.split(os.environ.get("P2A_SSH_OPTS", ""))
        remote_r = os.environ.get("P2A_REMOTE_RSCRIPT", "Rscript")
        cmd = [ssh_bin, *ssh_opts, host, f"P2A_R_MODE=user {shlex.quote(remote_r)} -e {shlex.quote(probe_code)}"]
    else:
        return {"mode": mode, "tiers": {}}

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=30)
        if proc.returncode != 0:
            return {"mode": mode, "error": (proc.stderr or proc.stdout).strip()[-500:], "tiers": {}}
        return _parse_json_stdout(proc.stdout, proc.stderr)
    except Exception as exc:
        return {"mode": mode, "error": str(exc), "tiers": {}}


def cleanup(payload: dict) -> None:
    directory = payload.get("_artifact_dir")
    if directory:
        shutil.rmtree(directory, ignore_errors=True)


def read_csv(path: str | Path, limit: int | None = None) -> list[dict]:
    import csv

    rows: list[dict] = []
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for i, row in enumerate(reader):
            if limit is not None and i >= limit:
                break
            rows.append(dict(row))
    return rows


def die(message: str) -> None:
    print(json.dumps({"error": message}), file=sys.stderr)
    raise SystemExit(1)
