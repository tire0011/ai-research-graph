"""Offline tests for tools/backend_repeat_report.py (no network, no GPU).

All result files below are SYNTHETIC fixtures, hand-written for these tests.
They imitate the lm-evaluation-harness 0.4.12 result JSON format (the version
the script's field names were checked against) but are not real lm-eval outputs.
"""

import json
import statistics
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import backend_repeat_report as brr


def synthetic_run(backend, time_s, task_metrics, **overrides):
    """One SYNTHETIC lm-eval 0.4.12-style result dict (hand-written, not real).

    task_metrics: {task: {metric: value}}; a metric key may carry a filter
    ("exact_match,strict-match"); a None value omits that metric
    (missing, not 0); time_s None omits total_evaluation_time_seconds.
    """
    opt = {"model": "org/model", "limit": 100, "batch_size": 8, "max_gen_toks": 256,
           "n_effective": 100, "n_original": 200, **overrides}
    results, configs, nsamples = {}, {}, {}
    for task, metrics in task_metrics.items():
        entry = {"name": task, "alias": task, "sample_len": opt["n_effective"]}
        for metric, value in metrics.items():
            if value is not None:
                base, _, filt = metric.partition(",")
                filt = filt or "none"
                entry[f"{base},{filt}"], entry[f"{base}_stderr,{filt}"] = value, 0.01
        results[task] = entry
        configs[task] = {"task": task, "output_type": "generate_until",
                         "generation_kwargs": {"max_gen_toks": opt["max_gen_toks"]}}
        nsamples[task] = {"original": opt["n_original"], "effective": opt["n_effective"]}
    data = {"results": results, "configs": configs, "n-samples": nsamples,
            "model_source": backend, "model_name": opt["model"],
            "config": {"model": backend, "limit": opt["limit"],
                       "batch_size": opt["batch_size"]}}
    if time_s is not None:
        data["total_evaluation_time_seconds"] = str(time_s)
    return data


def repeats(backend, times, accs, **overrides):
    """SYNTHETIC repeated single-task runs of task_a / metric acc."""
    return [synthetic_run(backend, t, {"task_a": {"acc": a}}, **overrides)
            for t, a in zip(times, accs)]


class ReportTests(unittest.TestCase):
    def build(self, runs, extra=None):
        with tempfile.TemporaryDirectory() as tmp:
            for i, run in enumerate(runs):
                Path(tmp, f"run_{i}.json").write_text(json.dumps(run), encoding="utf-8")
            for name, data in (extra or {}).items():
                Path(tmp, name).write_text(json.dumps(data), encoding="utf-8")
            return brr.build_report([tmp])

    def cell(self, report):
        self.assertEqual(len(report["comparisons"]), 1)
        return report["comparisons"][0]

    def pair(self, hf_times, vllm_times, hf_accs=None, vllm_accs=None, **overrides):
        """SYNTHETIC hf+vllm repeat pairs of one task/metric; returns the cell."""
        runs = repeats("hf", hf_times, hf_accs or [.70] * len(hf_times), **overrides)
        runs += repeats("vllm", vllm_times, vllm_accs or [.71] * len(vllm_times), **overrides)
        return self.cell(self.build(runs))

    def test_four_plus_four_repeats(self):
        c = self.pair([100, 110, 105, 115], [80, 85, 82, 88],
                      [.70, .72, .71, .73], [.71, .70, .72, .71])
        hf, vllm = c["backends"]["hf"], c["backends"]["vllm"]
        self.assertEqual((hf["repeats"], vllm["repeats"]), (4, 4))
        self.assertAlmostEqual(hf["time"]["mean"], 107.5)
        self.assertAlmostEqual(hf["time"]["stdev"], statistics.stdev([100, 110, 105, 115]))
        self.assertEqual((hf["time"]["min"], hf["time"]["max"]), (100.0, 115.0))
        self.assertAlmostEqual(vllm["time"]["mean"], 83.75)
        self.assertAlmostEqual(c["speedup_hf_over_vllm"], 107.5 / 83.75)
        self.assertAlmostEqual(c["accuracy_diff_vllm_minus_hf"], -0.5)
        self.assertEqual(c["accuracy_diff_unit"], "pp")
        self.assertEqual(c["verdict"], "vLLM faster")

    def test_overlapping_times(self):
        c = self.pair([100, 120, 110, 115], [105, 95, 118, 100])
        self.assertEqual((c["verdict"], c["verdict_reason"]),
                         ("no clear difference", "time ranges overlap"))
        self.assertIsNotNone(c["speedup_hf_over_vllm"])

    def test_one_repeat_only(self):
        c = self.pair([100], [80])
        self.assertEqual(c["verdict"], "too few repeats")
        self.assertIsNone(c["backends"]["hf"]["time"]["stdev"])  # missing, not 0
        self.assertAlmostEqual(c["speedup_hf_over_vllm"], 1.25)

    def test_mixed_generation_lengths(self):
        runs = repeats("hf", [100, 110, 105, 115], [.70] * 4, max_gen_toks=256)
        runs += repeats("vllm", [80, 85, 82, 88], [.71] * 4, max_gen_toks=128)
        report = self.build(runs)
        self.assertEqual(len(report["comparisons"]), 2)
        for c in report["comparisons"]:
            self.assertEqual(c["verdict"], "not comparable")
            self.assertEqual(len(c["backends"]), 1)  # never averaged across settings
            self.assertIn("not_comparable_across_settings", c)
        by_gen = {c["settings"]["max_gen_toks"]: c for c in report["comparisons"]}
        self.assertEqual(set(by_gen), {256.0, 128.0})
        self.assertIn("hf", by_gen[256.0]["backends"])
        self.assertIn("vllm", by_gen[128.0]["backends"])

    def test_missing_time(self):
        report = self.build(repeats("hf", [100, None, 105, 115], [.70] * 4)
                            + repeats("vllm", [80, 85, 82, 88], [.71] * 4))
        c = self.cell(report)
        hf = c["backends"]["hf"]
        self.assertEqual((hf["time"]["n"], hf["time_missing"]), (3, 1))
        self.assertAlmostEqual(hf["time"]["mean"], (100 + 105 + 115) / 3)  # not counted as 0
        self.assertEqual(sum(1 for r in report["runs"] if r["total_time_seconds"] is None), 1)
        self.assertEqual(c["verdict"], "vLLM faster")

    def test_several_metrics_per_task(self):
        hf_metrics = [{"acc": .70, "acc_norm": .71}, {"acc": .72, "acc_norm": .73},
                      {"acc": .71, "acc_norm": .74}, {"acc": .73}]  # last run lacks acc_norm
        runs = [synthetic_run("hf", t, {"task_a": m})
                for t, m in zip([100, 110, 105, 115], hf_metrics)]
        runs += [synthetic_run("vllm", t, {"task_a": {"acc": .71, "acc_norm": .72}})
                 for t in [80, 85, 82, 88]]
        cells = {c["metric"]: c for c in self.build(runs)["comparisons"]}
        self.assertEqual(set(cells), {"acc", "acc_norm"})  # _stderr keys skipped
        hf = cells["acc_norm"]["backends"]["hf"]
        self.assertEqual((hf["repeats"], hf["metric"]["n"], hf["metric_missing"]), (4, 3, 1))
        self.assertAlmostEqual(hf["metric"]["mean"], (.71 + .73 + .74) / 3)

    def test_gsm8k_keeps_both_filters(self):
        """SYNTHETIC gsm8k runs: strict-match and flexible-extract stay apart."""
        def gsm8k_runs(backend, times, strict, flexible):
            return [synthetic_run(backend, t, {"gsm8k": {
                "exact_match,strict-match": s, "exact_match,flexible-extract": f}})
                    for t, s, f in zip(times, strict, flexible)]
        runs = gsm8k_runs("hf", [100, 110, 105, 115], [.30] * 4, [.55] * 4)
        runs += gsm8k_runs("vllm", [80, 85, 82, 88], [.32] * 4, [.57] * 4)
        report = self.build(runs)
        cells = {c["metric"]: c for c in report["comparisons"]}
        # both filters kept as separate rows; filtered _stderr keys still skipped
        self.assertEqual(set(cells),
                         {"exact_match (strict-match)", "exact_match (flexible-extract)"})
        strict = cells["exact_match (strict-match)"]["backends"]
        flexible = cells["exact_match (flexible-extract)"]["backends"]
        self.assertAlmostEqual(strict["hf"]["metric"]["mean"], 0.30)
        self.assertAlmostEqual(strict["vllm"]["metric"]["mean"], 0.32)
        self.assertAlmostEqual(flexible["hf"]["metric"]["mean"], 0.55)
        self.assertAlmostEqual(flexible["vllm"]["metric"]["mean"], 0.57)
        md = brr.render_markdown(report)
        self.assertIn("metric `exact_match (strict-match)`", md)
        self.assertIn("metric `exact_match (flexible-extract)`", md)
        note = next(s for s in md.replace("\n", " ").split("; ")
                    if s.startswith("accuracy difference"))
        self.assertTrue(note.endswith("pp"))  # fraction-scale metrics keep pp

    def test_none_filter_keeps_plain_metric_name(self):
        report = self.build([synthetic_run("hf", 100, {"task_a": {"acc": .70}})])
        self.assertEqual([c["metric"] for c in report["comparisons"]], ["acc"])

    def test_metric_above_one_shows_plain_difference(self):
        """SYNTHETIC BLEU-scale metric: means above 1 get no 'pp'."""
        runs = [synthetic_run("hf", t, {"task_a": {"bleu": b}})
                for t, b in zip([100, 110, 105, 115], [20.0, 22.0, 21.0, 23.0])]
        runs += [synthetic_run("vllm", t, {"task_a": {"bleu": b}})
                 for t, b in zip([80, 85, 82, 88], [25.0, 26.0, 24.0, 27.0])]
        report = self.build(runs)
        c = self.cell(report)
        self.assertEqual(c["metric"], "bleu")
        self.assertEqual(c["accuracy_diff_unit"], "metric units")
        self.assertAlmostEqual(c["accuracy_diff_vllm_minus_hf"], 25.5 - 21.5)
        md = brr.render_markdown(report)
        note = next(s for s in md.replace("\n", " ").split("; ")
                    if s.startswith("accuracy difference"))
        self.assertNotIn("pp", note)

    def test_multi_task_run_time_stays_per_run(self):
        run = synthetic_run("hf", 500, {"task_a": {"acc": .70}, "task_b": {"acc": .60}})
        report = self.build([run])
        self.assertEqual(len(report["comparisons"]), 2)
        for c in report["comparisons"]:
            b = c["backends"]["hf"]
            self.assertEqual((b["time"]["n"], b["time_not_attributable"]), (0, 1))
        self.assertEqual(report["runs"][0]["total_time_seconds"], 500.0)
        self.assertEqual(report["runs"][0]["tasks"], ["task_a", "task_b"])

    def test_cli_markdown_json_and_skipped_files(self):
        runs = repeats("hf", [100, 110, 105, 115], [.70] * 4)
        runs += repeats("vllm", [80, 85, 82, 88], [.71] * 4)
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp, "in")
            inbox.mkdir()
            for i, run in enumerate(runs):
                Path(inbox, f"run_{i}.json").write_text(json.dumps(run), encoding="utf-8")
            Path(inbox, "jobs.json").write_text(json.dumps({"jobs": []}), encoding="utf-8")
            md, js = Path(tmp, "report.md"), Path(tmp, "report.json")
            self.assertEqual(brr.main([str(inbox), "--markdown", str(md), "--json", str(js)]), 0)
            self.assertIn("vLLM faster", md.read_text(encoding="utf-8"))
            report = json.loads(js.read_text(encoding="utf-8"))
            self.assertEqual(report["comparisons"][0]["verdict"], "vLLM faster")
            self.assertEqual(report["lm_eval_version_checked"], "0.4.12")
            self.assertEqual(len(report["skipped_files"]), 1)
            single = brr.build_report([Path(inbox, "run_0.json")])
            self.assertEqual((len(single["runs"]), single["skipped_files"]), (1, []))


if __name__ == "__main__":
    unittest.main()
