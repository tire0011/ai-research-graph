# AI Research Graph

A read-only prototype that links open European AI research: tasks on [GitHub](https://github.com/OpenEuroLLM), models and datasets on [Hugging Face](https://huggingface.co/openeurollm) and publications in [OpenAIRE](https://graph.openaire.eu/).

## Goal

Help people see where open research work already exists, where it overlaps and where a small contribution could help. Every link keeps its source, so it can be checked. The repository is one possible building block for open, shared AI research in Europe, not a finished service.

## Quick start

Needs Python 3.12. No other dependencies for the core scripts.

```bash
python -m unittest discover -s tests -v
python research_graph.py --output results
```

The second command builds a fresh snapshot in `results/` (`REPORT.md` and `snapshot.json`). The same probe runs weekly in [GitHub Actions](.github/workflows/research-graph.yml).

## Good first tasks

- **Review candidates:** independently label suggested task pairs, no code needed ([#64](https://github.com/tire0011/ai-research-graph/issues/64)).
- **Small upstream contribution:** OpusParcus benchmark proof of concept for OpenEuroLLM ([#76](https://github.com/tire0011/ai-research-graph/issues/76)).
- **Source check:** verify FLORES release provenance in a Helsinki-NLP leaderboard ([#69](https://github.com/tire0011/ai-research-graph/issues/69)).
- Or pick any [open issue](https://github.com/tire0011/ai-research-graph/issues) and comment before you start.

## Learn more

- [docs/DETAILS.md](docs/DETAILS.md): all pilots, studies, results and limits.
- [RESEARCH_DECISION_GATES.md](RESEARCH_DECISION_GATES.md): how candidates are reviewed before any action.
- [results/REPORT.md](results/REPORT.md): latest coverage report.

## License and contributing

Licensed under the [Apache License 2.0](LICENSE). See [CONTRIBUTING.md](CONTRIBUTING.md) for how to contribute.
