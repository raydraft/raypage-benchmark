# Raypage Benchmark

Test Raypage locally with 59 synthetic German documents and 140 questions. Install [uv](https://docs.astral.sh/uv/) and start Docker with Compose. Run commands from the repository root.

## Example workflow

1. **Create a dataset** with `uv run --locked python -m benchmark generate`. Skip this step if you already have one. Each run creates a new folder (`runs/v1`, `runs/v2`, …). Use your folder below.
2. **Check the setup** with `uv run --locked python -m benchmark check runs/v1`. This optional test uses simulated responses and makes no paid API calls.
3. **Run the benchmark** with `uv run --locked python -m benchmark live runs/v1`. Your inference provider charges for embeddings and chat. Review the estimate, enter the displayed approval phrase and provide a dedicated test API key.
4. **Review the answers** in the HTML report printed at completion. The JSON results and report are saved together in `runs/v1/`.
5. **Optional** — `uv run --locked python -m benchmark publish runs/v1` exports the run's aggregates to `results/` and updates the table below locally. No upload or Git operation occurs.

A directory selects its latest `live-*.json`. Pass the exact file to select another run.

## Live runs

`live --profile NAME|PATH` selects the model configuration. Without it, `live` uses the shipped profile `hetzner-glm-5.3-flash`. A shipped profile is named by its file name in `benchmark/profiles/`. Any other TOML file is given by path.

```toml
provider = "openai"                     # hetzner or openai
base_url = "https://api.example.com/v1" # chat endpoint
embedding_base_url = "https://…/v1"     # optional, defaults to base_url
chat_model = "vendor/chat-model"
embedding_model = "vendor/embedding-model"
reasoning_effort = "low"                # empty means not sent; set it for Hetzner
json_mode = true                        # optional, default true

[rates]                                 # optional, EUR per million tokens
as_of = "2026-12-14"
input = "0.10"
output = "0.40"
embedding = "0.01"
```

Only HTTPS endpoints are supported. Profiles must not contain keys: `live` asks for each key at run time. If chat and embeddings use different endpoints, it asks for a separate key for each. Without `[rates]` the approval shows no cost estimate.

`--image REF` runs another Raypage image on `live` or `check`. The image must exist locally: an override is never pulled. The benchmark reads the Raypage version from Raypage's health endpoint.

`--repeats N` imports the documents once and asks all questions N times. Each pass writes its own `live-*.json`. Chat cost grows with N.

`--trace` records every model request and response on `live` or `check`. Raypage then sends its model calls over plain HTTP to a recorder on an internal network, and only the recorder connects to the profile's endpoints. Keys are forwarded and never recorded. Each run file gets a private `trace-*.json` beside it, and the run stores the trace's SHA-256. A trace holds the retrieved excerpts and the raw model output. Traces are git-ignored and never exported. A broken trace never discards a paid run.

Raypage writes the current date into its prompt and adds last year's number to searches for "letztes Jahr" or "Vorjahr". Results can therefore depend on the day of the run. The scoring-2 report shows the run date.

## Comparing runs

`compare runs/v1/live-A.json runs/v1/live-B.json` groups runs by configuration: profile, image, reasoning effort, endpoints and JSON mode. All runs must use the same dataset. For each configuration it reports strict coverage and content success with a cluster bootstrap interval, the first and last run date, and, for repeats, the spread between runs and the questions whose result changed. For two configurations it adds the paired difference on the same questions, an exact McNemar test for single runs and a verdict. It prints a notice when the compared runs fall on different dates. Technical errors count as failures. `--json` prints the same as JSON.

## Diagnosing failures

`diagnose runs/v1` names one cause for every turn that is not a content success, with counts for original questions, variants and dialogues. The scoring-2 report shows the same causes per turn.

Without a trace the causes come from the output alone: technical error, refusal after the validator discarded every paragraph, refusal without a warning, answer shortened by the validator, other answer. A refusal without a warning cannot be attributed to retrieval or the model.

With a trace the first matching cause applies: technical error, no model call, evidence not retrieved, model reported insufficient evidence, validator removed a correct answer, validator removed other paragraphs, model answer. The validator is blamed only when it dropped a paragraph. "Correct" is the rule-based judgement of the model's text before validation. `diagnose` also reports how often the required pages were among the retrieved excerpts and how many paragraphs passed validation. `--json` prints ids, counts and the search text of each listed turn.

## Offline scoring

`rescore runs/v1` scores an existing live run with scoring 2. No Docker, credentials or inference are needed. It writes `scoring-2-live-*.json` and `scoring-2-live-*.html` next to the run. The JSON compares both scoring versions on the same responses. `report` does the same, and `report --scoring-version 1` rebuilds the original report. `score` prints the scoring JSON without writing files.

`rescore`, `report` and `publish` refuse to overwrite a different stored scoring-2 file. Rules and verdicts change these files, so pass `--replace` to overwrite them on purpose. The scoring-1 file in `results/` is never replaced.

Scoring 2 checks the dataset hashes, references and turn order, then applies [reference overlay 2](benchmark/rubric_v2.tsv). Each space-separated binding corresponds to one expected value. `+` joins required roles, `/` requires separate roles for the same value, and `@` constrains explicit years. Calculation indices start at one. Each alternative evidence set must stand on its own.

### Reading the report

- **Coverage** counts single and multi questions with every required value in its role and a complete verified page set. A range `a–b/n` means a questions are covered and b − a are open. An open question has unresolved values, none missing or wrong, so a human verdict could still cover it.
- **Content success** counts correct answers, correct partial answers, correct refusals and justified uncertainty. Open manual decisions are left out of the denominator and shown as open.
- **Technical errors** count as failures in coverage and content success. A failed chat turn also fails the later turns it skips.
- Content labels check the required facts only. An additional wrong claim next to a correct required value is not detected.
- The benchmark does not assess whether the cited sources support the claims. It checks citation markers, pages and quotes against the extracted text.
- The parser assumes German thousands separators and 21st-century short dates.

### Adjudication

Human verdicts decide turns the rules leave open.

1. `adjudicate runs/v1` prints one line per open turn.
2. Open the HTML report and filter "Open for adjudication". Each open turn shows its key next to the answer and the reference.
3. Append the lines to `benchmark/adjudications.tsv`, fill in the verdict and optionally a note.
4. Run `rescore runs/v1 --replace` and, if published, `publish runs/v1 --replace`.

The file is tab-separated with the header `key case verdict note`. Verdicts by task kind:

| Verdict | Task kinds |
|---|---|
| `correct` | single, multi, conflict, manual |
| `incorrect` | single, multi, conflict, manual, partial, unknown |
| `incomplete` | single, multi, conflict, manual, partial |
| `correct_partial` | partial |
| `justified_uncertainty` | unknown |

`correct` and `correct_partial` also cover an open question if its pages are verified. The key is a hash of the question, its reference and the normalized answer. A verdict applies only to that exact answer and reference, and lines for other runs are ignored. A line without a verdict stays open. Technical errors and exact refusals are decided by the rules and cannot be adjudicated. A verdict that differs from a decided automatic label is an override. The report lists overrides because each points to a defect in the rules.

## Results

<!-- benchmark-results -->
| Dataset | Raypage | Provider | Chat | Embeddings | Reasoning | Questions | Coverage | Coverage scoring 1 | Content success | False refusals | Errors | Chat cost |
|---|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| [pilot](results/pilot/raypage-0.2.15/scoring-2/hetzner-glm-5.3-flash-low-20261213T234007819025Z.json) | 0.2.15 | hetzner | zai-org/GLM-5.3-Flash | BAAI/bge-m3 | low | 80 | 39–45/60 (65.0%) | 45/60 (75.0%) | 52/71 (73.2%) · 9 open | 12/72 | 0/80 | €0.0611 |
| [v1](results/v1/raypage-0.2.15/scoring-2/hetzner-glm-5.3-flash-low-20261214T004817378687Z.json) | 0.2.15 | hetzner | zai-org/GLM-5.3-Flash | BAAI/bge-m3 | low | 140 | 67–68/107 (62.6%) | 67/107 (62.6%) | 91/131 (69.5%) · 9 open | 26/125 | 0/140 | €0.1068 |

### Latest run · v1 · 2026-12-14 00:48 UTC

59 documents · 85 pages · 140/140 responses · Chat latency 2.41 s median, 4.61 s p95

| Question group | Questions | Coverage | Content success | False refusals | Correct refusals |
|---|---:|---:|---:|---:|---:|
| Original questions | 80 | 43–44/60 (71.7%) | 58/77 (75.3%) · 3 open | 10/72 | 8/8 |
| Language variants | 20 | 7/17 (41.2%) | 11/20 (55.0%) | 9/17 | 3/3 |
| Four-turn chats | 40 | 17/30 (56.7%) | 22/34 (64.7%) · 6 open | 7/36 | 3/4 |
<!-- /benchmark-results -->

`publish` writes the scoring-1 result and the scoring-2 aggregate and regenerates this table from the aggregates. Coverage is the scoring-2 range with the percentage of its lower bound. Coverage scoring 1 is the original value and page check. Content success shows open manual decisions separately. Errors are technical errors. Chat cost is an estimate without embeddings, VAT and discounts. Compare runs with the same dataset hash. Follow a dataset link for the aggregate metrics.

## Other commands

- `uv run --locked python -m benchmark validate` tests answer validation offline. See `runs/validation/` for results.

## License

[MIT](LICENSE) for code and [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) for the synthetic dataset. Credit **Raypage Benchmark by raydraft**.
