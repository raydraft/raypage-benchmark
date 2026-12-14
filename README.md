# Raypage Benchmark

Test Raypage locally with 59 synthetic German documents and 140 questions. Install [uv](https://docs.astral.sh/uv/) and start Docker with Compose. Run commands from the repository root.

## Example workflow

1. **Create a dataset** with `uv run --locked python -m benchmark generate`. Skip this step if you already have one. Each run creates a new folder (`runs/v1`, `runs/v2`, …). Use your folder below.
2. **Check the setup** with `uv run --locked python -m benchmark check runs/v1`. This optional test uses simulated responses and makes no paid API calls.
3. **Run the benchmark** with `uv run --locked python -m benchmark live runs/v1`. Hetzner charges for embeddings and chat. Review the estimate, enter the displayed approval phrase and provide a dedicated test API key.
4. **Review the answers** in the HTML report printed at completion. The JSON results and report are saved together in `runs/v1/`.
5. **Optional** — `uv run --locked python -m benchmark publish runs/v1` exports the latest live run to `results/` and updates this table locally. Pass a live JSON file to select a specific run. No upload or Git operation occurs.

## Results

<!-- benchmark-results -->
| Dataset | Raypage | Provider | Chat | Embeddings | Reasoning | Questions | Coverage | Chat cost |
|---|---|---|---|---|---|---:|---:|---:|
| [pilot](results/pilot/raypage-0.2.15/hetzner-glm-5.3-flash-low-20261213T234007819025Z.json) | 0.2.15 | hetzner | zai-org/GLM-5.3-Flash | BAAI/bge-m3 | low | 80 | 45/60 (75.0%) | €0.0611 |
| [v1](results/v1/raypage-0.2.15/hetzner-glm-5.3-flash-low-20261214T004817378687Z.json) | 0.2.15 | hetzner | zai-org/GLM-5.3-Flash | BAAI/bge-m3 | low | 140 | 67/107 (62.6%) | €0.1068 |

### Latest run · v1 · 2026-12-14 00:48 UTC

59 documents · 85 pages · 140/140 responses · Chat latency 2.41 s median, 4.61 s p95

| Question group | Questions | Coverage | False refusals | Correct refusals |
|---|---:|---:|---:|---:|
| Original questions | 80 | 43/60 (71.7%) | 7/60 | 8/8 |
| Language variants | 20 | 7/17 (41.2%) | 9/17 | 3/3 |
| Four-turn chats | 40 | 17/30 (56.7%) | 6/30 | 3/4 |
<!-- /benchmark-results -->

Coverage counts answerable questions with all expected values and cited pages. Check meaning manually. Compare runs with the same dataset hash and scoring version. Chat estimates exclude embeddings, VAT and discounts. Follow a dataset link for aggregate metrics.

## Other commands

- `uv run --locked python -m benchmark report runs/v1` rebuilds the latest live report offline.
- `uv run --locked python -m benchmark validate` tests answer validation offline. See `runs/validation/` for results.

## License

[MIT](LICENSE) for code and [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) for the synthetic dataset. Credit **Raypage Benchmark by raydraft**.
