"""Compare repeated lm-eval HF/vLLM runs: speed, accuracy, variation (stdlib only).

Reads existing lm-eval result JSON files (one run per file); starts no evaluation.
Field names checked against lm-evaluation-harness **0.4.12**; the checked field
list, rules and limits are in docs/BACKEND_REPEAT_REPORT.md. Runs are averaged
only within identical settings; different settings are "not comparable". Missing
times or metrics are reported as missing, never guessed or counted as 0.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

LM_EVAL_VERSION_CHECKED = "0.4.12"
BACKENDS, MIN_REPEATS = ("hf", "vllm"), 3
SKIP_METRIC_KEYS = {"name", "alias", "sample_len", "sample_count"}
SETTING_NAMES = ("limit", "batch_size", "max_gen_toks", "n_samples_effective", "n_samples_original")


def _dict(value):
    return value if isinstance(value, dict) else {}


def _num(value):
    """float(value) for real numbers, else None (missing is never 0)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _norm(value):
    """Hashable settings value: numbers as float, others as str, None as None."""
    number = _num(value)
    return number if number is not None else (None if value is None else str(value))


def _fmt(value):
    return "missing" if value is None else (f"{value:.4g}" if isinstance(value, float) else str(value))


def parse_run(path):
    """Parse one lm-eval result JSON file into a run dict; None if not one."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("results"), dict):
        return None
    config = _dict(data.get("config"))
    backend = data.get("model_source")
    if not isinstance(backend, str) or not backend:
        backend = config.get("model") if config.get("model") in BACKENDS else None
    try:
        time_seconds = float(data.get("total_evaluation_time_seconds"))
    except (TypeError, ValueError):
        time_seconds = None
    configs, nsamples = _dict(data.get("configs")), _dict(data.get("n-samples"))
    group_names = set(_dict(data.get("groups"))) | set(_dict(data.get("group_subtasks")))
    tasks = {}
    for task, metrics in data["results"].items():
        if not isinstance(metrics, dict) or task in group_names:
            continue  # 0.4.12 also lists group aggregates under "results"
        values = {}
        for key, value in metrics.items():
            metric, _, filt = str(key).partition(",")
            number = _num(value)
            if number is not None and metric not in SKIP_METRIC_KEYS \
                    and not metric.endswith("_stderr"):
                # lm-eval writes one key per filter ("<metric>,<filter>"); keep
                # them apart so e.g. gsm8k strict-match and flexible-extract
                # do not overwrite each other
                name = metric if filt in ("", "none") else f"{metric} ({filt})"
                values[name] = number
        gen = _dict(_dict(configs.get(task)).get("generation_kwargs"))
        count = _dict(nsamples.get(task))
        tasks[task] = {"metrics": values, "max_gen_toks": _norm(gen.get("max_gen_toks")),
                       "n_samples_effective": _norm(count.get("effective")),
                       "n_samples_original": _norm(count.get("original"))}
    model = data.get("model_name")
    return {"file": str(path), "backend": backend, "time_seconds": time_seconds,
            "model": model if isinstance(model, str) and model else None,
            "limit": _norm(config.get("limit")), "batch_size": _norm(config.get("batch_size")),
            "tasks": tasks}


def _stats(values):
    """Mean, sample stdev, min, max; empty input stays missing (None)."""
    if not values:
        return {"n": 0, "mean": None, "stdev": None, "min": None, "max": None}
    return {"n": len(values), "mean": statistics.fmean(values), "min": min(values),
            "max": max(values), "stdev": statistics.stdev(values) if len(values) > 1 else None}


def compare_cell(model, task, settings, metric, records):
    """Compare backends within one (model, task, settings, metric) cell."""
    per_backend = {}
    for record in records:
        per_backend.setdefault(record["backend"] or "missing", []).append(record)
    backends = {}
    for backend, items in sorted(per_backend.items()):
        times = [r["time"] for r in items if r["time"] is not None]
        values = [r["metrics"][metric] for r in items if metric in r["metrics"]]
        multi = sum(1 for r in items if r["multi_task"])
        backends[backend] = {"repeats": len(items), "time": _stats(times),
                             "time_missing": len(items) - len(times) - multi,
                             "time_not_attributable": multi, "metric": _stats(values),
                             "metric_missing": len(items) - len(values)}
    hf, vllm = backends.get("hf"), backends.get("vllm")
    speedup = acc_diff = acc_unit = None
    verdict, reason = "not comparable", "no hf/vllm pair of runs in this cell"
    if hf and vllm:
        if hf["time"]["mean"] is not None and vllm["time"]["mean"]:
            speedup = hf["time"]["mean"] / vllm["time"]["mean"]
        if hf["metric"]["mean"] is not None and vllm["metric"]["mean"] is not None:
            diff = vllm["metric"]["mean"] - hf["metric"]["mean"]
            # percentage points are only meaningful for fraction-scale metrics
            if 0.0 <= hf["metric"]["mean"] <= 1.0 and 0.0 <= vllm["metric"]["mean"] <= 1.0:
                acc_diff, acc_unit = 100.0 * diff, "pp"
            else:
                acc_diff, acc_unit = diff, "metric units"
        if min(hf["repeats"], vllm["repeats"]) < MIN_REPEATS:
            verdict, reason = "too few repeats", f"fewer than {MIN_REPEATS} repeats per backend"
        elif min(hf["time"]["n"], vllm["time"]["n"]) < MIN_REPEATS:
            verdict, reason = "not comparable", "total evaluation time missing for too many runs"
        elif hf["time"]["min"] <= vllm["time"]["max"] and vllm["time"]["min"] <= hf["time"]["max"]:
            verdict, reason = "no clear difference", "time ranges overlap"
        elif vllm["time"]["mean"] < hf["time"]["mean"]:
            verdict, reason = "vLLM faster", "time ranges do not overlap"
        else:
            verdict, reason = "HF faster", "time ranges do not overlap"
    return {"model": model, "task": task, "metric": metric, "settings": settings,
            "backends": backends, "speedup_hf_over_vllm": speedup,
            "accuracy_diff_vllm_minus_hf": acc_diff, "accuracy_diff_unit": acc_unit,
            "verdict": verdict, "verdict_reason": reason}


def build_report(paths):
    """Build the comparison report for result JSON files or directories."""
    files = []
    for raw in paths:
        path = Path(raw)
        files.extend(sorted(p for p in path.rglob("*.json") if p.is_file()) if path.is_dir()
                     else [path])
    runs, skipped = [], []
    for path in files:
        run = parse_run(path)
        (skipped if run is None else runs).append(str(path) if run is None else run)
    groups = {}
    for run in runs:  # flatten to per-(file, task) records carrying their settings
        single = len(run["tasks"]) == 1
        for task, info in run["tasks"].items():
            record = {"file": run["file"], "backend": run["backend"], "model": run["model"],
                      "task": task, "metrics": info["metrics"], "multi_task": not single,
                      # the run time covers the whole file: attribute it to a task
                      # only when the file holds exactly one task
                      "time": run["time_seconds"] if single else None,
                      "settings": {"limit": run["limit"], "batch_size": run["batch_size"],
                                   "max_gen_toks": info["max_gen_toks"],
                                   "n_samples_effective": info["n_samples_effective"],
                                   "n_samples_original": info["n_samples_original"]}}
            key = (record["model"], task, tuple(record["settings"][n] for n in SETTING_NAMES))
            groups.setdefault(key, []).append(record)
    cells = []
    for (model, task, _), records in sorted(groups.items(), key=lambda item: str(item[0])):
        for metric in sorted({m for r in records for m in r["metrics"]}):
            cells.append(compare_cell(model, task, records[0]["settings"], metric, records))
    variants = {}
    for cell in cells:
        key = (cell["model"], cell["task"], cell["metric"])
        variants.setdefault(key, set()).add(tuple(cell["settings"][n] for n in SETTING_NAMES))
    for cell in cells:
        options = variants[(cell["model"], cell["task"], cell["metric"])]
        if len(options) > 1:
            cell["not_comparable_across_settings"] = [
                dict(zip(SETTING_NAMES, option)) for option in sorted(options, key=str)]
    return {
        "lm_eval_version_checked": LM_EVAL_VERSION_CHECKED,
        "runs": [{"file": r["file"], "backend": r["backend"], "model": r["model"],
                  "tasks": sorted(r["tasks"]), "total_time_seconds": r["time_seconds"],
                  "limit": r["limit"], "batch_size": r["batch_size"]} for r in runs],
        "skipped_files": skipped, "comparisons": cells,
    }


def render_markdown(report):
    """Render the report as Markdown text (per-run times are in the JSON output)."""
    lines = [
        "# Backend repeat report: HF vs vLLM across repeated lm-eval runs", "",
        f"Field names checked against lm-evaluation-harness {report['lm_eval_version_checked']}. "
        "Reads existing result files only; starts no evaluation. Missing times or metrics are "
        f"reported as missing, never as 0. Runs parsed: {len(report['runs'])}; files skipped: "
        f"{len(report['skipped_files'])}. A run's total time covers the whole file, so it is "
        "attributed to a task only for single-task files; per-run times are under `runs` in "
        "the JSON output.", "", "## Per-task comparison", "",
    ]
    for cell in report["comparisons"]:
        settings = ", ".join(f"{k}={_fmt(v)}" for k, v in cell["settings"].items())
        lines.extend([
            f"### model `{cell['model']}` - task `{cell['task']}` - metric `{cell['metric']}`", "",
            f"Settings: {settings}. Runs with different settings are never averaged together.", "",
            "| backend | repeats | time mean +/- sd (s) [min - max] | metric mean +/- sd "
            "[min - max] | missing time / metric |", "| --- | --- | --- | --- | --- |",
        ])
        for backend, stats in cell["backends"].items():
            t, m = stats["time"], stats["metric"]
            lines.append(f"| {backend} | {stats['repeats']} | {_fmt(t['mean'])} +/- "
                         f"{_fmt(t['stdev'])} [{_fmt(t['min'])} - {_fmt(t['max'])}] | "
                         f"{_fmt(m['mean'])} +/- {_fmt(m['stdev'])} "
                         f"[{_fmt(m['min'])} - {_fmt(m['max'])}] | "
                         f"{stats['time_missing']} / {stats['metric_missing']} |")
        notes = []
        if cell["speedup_hf_over_vllm"] is not None:
            notes.append(f"speedup (HF time / vLLM time) = {_fmt(cell['speedup_hf_over_vllm'])}")
        if cell["accuracy_diff_vllm_minus_hf"] is not None:
            unit = " pp" if cell["accuracy_diff_unit"] == "pp" else ""
            notes.append(f"accuracy difference (vLLM - HF) = "
                         f"{_fmt(cell['accuracy_diff_vllm_minus_hf'])}{unit}")
        multi = sum(b["time_not_attributable"] for b in cell["backends"].values())
        if multi:
            notes.append(f"{multi} multi-task run(s): total time per run in the JSON output")
        notes.append(f"verdict: **{cell['verdict']}** ({cell['verdict_reason']})")
        lines.extend(["", "; ".join(notes) + ".", ""])
        if cell.get("not_comparable_across_settings"):
            variants = "; ".join(", ".join(f"{k}={_fmt(v)}" for k, v in s.items())
                                for s in cell["not_comparable_across_settings"])
            lines.append(f"Not comparable across settings (never averaged together): {variants}.")
            lines.append("")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Compare repeated lm-eval HF/vLLM runs: speed, accuracy, variation.")
    parser.add_argument("paths", nargs="+",
                        help="lm-eval result JSON files or directories (searched recursively)")
    parser.add_argument("--markdown", help="write the Markdown report here (default: stdout)")
    parser.add_argument("--json", help="write the JSON report here")
    args = parser.parse_args(argv)
    report = build_report(args.paths)
    text = render_markdown(report)
    if args.markdown:
        Path(args.markdown).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
