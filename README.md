# Raypage Benchmark

A local benchmark for document AI. The German pilot contains 40 fictional household documents (24 text PDFs and 16 scans) and 80 questions, including eight follow-ups. It covers memberships, tax assessments, car repairs and electricity bills.

### Quick start

Install [uv](https://docs.astral.sh/uv/) and Docker with Compose. Run from the repository root.

```sh
uv sync --locked
uv run --locked python -m benchmark generate runs/pilot
uv run --locked python -m benchmark check runs/pilot
```

Generation creates a new directory. Use `--seed` to change the file IDs, import order and scan variations. The manifest binds the PDFs, questions and reference data to a run. Only files under `archive/` are uploaded.

`check` starts a disposable Raypage instance with PostgreSQL and a local inference fixture. Docker may download pinned images on first use. The check exercises import, extraction, indexing, user sessions, dialogue history and source validation. Fixture responses are excluded from quality scoring.

### Live evaluation

The live profile uses Raypage 0.2.15 with Hetzner Inference, BAAI/bge-m3 and zai-org/GLM-5.3-Flash with low reasoning effort. **Import and chat can incur charges.** Raypage sends synthetic text, questions and selected passages to Hetzner.

Check current prices for document and query embeddings plus 80 chat turns. Supply the estimated total in euros, confirm the manifest fingerprint and enter a dedicated test key when prompted. The estimate does not cap spending.

```sh
uv run --locked python -m benchmark live runs/pilot --estimate-eur AMOUNT
uv run --locked python -m benchmark score runs/pilot/live-TIMESTAMP.json
```

Replace the placeholders with your estimate and the resulting file name. Scoring runs locally. It reports expected value matches, cited page coverage, quote validity, refusals, extraction, timing and available chat token counts. Review the answers for correct attribution, completeness and meaning. A matching number or citation alone cannot establish correctness. The API does not expose all retrieved passages or total provider charges.

### License

[MIT](LICENSE) for code. The original synthetic dataset is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Attribute it to **Raypage Benchmark by raydraft**.
