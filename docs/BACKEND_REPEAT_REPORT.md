# Backend repeat report: HF vs vLLM across repeated lm-eval runs

`tools/backend_repeat_report.py` (Python standard library only) turns repeated
lm-eval result files into one comparison table per model, task, metric and
settings: repeats per backend, mean, sample standard deviation, min and max of
the total evaluation time and of the metric, the speedup (HF time / vLLM time),
the accuracy difference (`accuracy_diff_vllm_minus_hf`, vLLM minus HF) and a
cautious verdict. The accuracy difference is in percentage points
(`accuracy_diff_unit` = `pp`) only when both backend means are between 0 and 1;
for metrics on another scale (e.g. BLEU) it is the plain difference in metric
units (`accuracy_diff_unit` = `metric units`), shown without "pp". Written as a
possible contribution to `OpenEuroLLM/oellm-eval` for Taskboard issue 450; the
owner reviews it before anything is offered there.

## Usage

```bash
python tools/backend_repeat_report.py RESULTS_DIR [MORE_DIRS_OR_FILES ...]
    [--markdown report.md] [--json report.json]
python -m unittest tests.test_backend_repeat_report -v   # synthetic fixtures, offline
```

Inputs are lm-eval result JSON files or directories (searched recursively for
`*.json`); without `--markdown` the report goes to stdout. Field names were
checked against **lm-evaluation-harness 0.4.12** (`lm_eval/loggers/
evaluation_tracker.py`, `evaluator.py`, `evaluator_utils.py`, `result_schema.py`,
`api/task.py`; oellm-eval pins `lm_eval[hf,vllm]>=0.4.12`): backend = top-level
`model_source` (the `--model` value, `hf`/`vllm`), model = `model_name`, time =
`total_evaluation_time_seconds` (a string), metrics =
`results[task]["<metric>,<filter>"]` (numeric; one key per filter, kept apart
as `metric (filter)` in the report — e.g. gsm8k `exact_match (strict-match)`
and `exact_match (flexible-extract)` are separate rows; the filter is left out
when it is `none`, so other tasks look as before; `_stderr`/`name`/`alias`/
`sample_len`/group aggregates skipped, also with a filter), sample counts =
`n-samples[task]`,
limit/batch size = `config.limit`/`config.batch_size`, generation length =
`configs[task].generation_kwargs.max_gen_toks`.

## Limits

- Reads existing results only; starts no evaluation, no network, no GPU. Files
  that are not lm-eval result JSON are listed as skipped.
- The total time covers the whole run (one file): it is attributed to a task
  only for single-task files; multi-task run times are reported per run under
  `runs` in the JSON output, never copied onto each task.
- Runs are averaged only within identical settings (limit, batch size,
  generation length, sample counts); different settings are listed as separate
  blocks marked "not comparable", never averaged together.
- Missing times or metrics are reported as missing, never guessed or counted
  as 0; the sample standard deviation needs at least 2 values.
- Verdict: "too few repeats" below 3 repeats per backend (or below 3 runs with
  a recorded time); else "no clear difference" when time ranges overlap, else
  "vLLM faster"/"HF faster". No statistical claim beyond that; speedup and
  accuracy difference are descriptive ratios of means. The pp difference
  assumes fraction-scale metrics (0..1); above that scale the plain difference
  in metric units is shown instead. Group aggregates are skipped; only
  leaf tasks are compared, and only `hf` vs `vllm`.
