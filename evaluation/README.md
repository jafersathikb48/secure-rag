# Evaluation scripts

These scripts call the project's own modules. Run them on a copy of the project with
`QDRANT_MODE=memory` and no LLM API keys.

Extra packages: `faiss-cpu`, `psutil`.

| Command | What it measures | Saved run |
|---|---|---|
| `run_measurements.py <project> <docs.zip> <out> t7` | retrieval quality with and without verification | `results/retrieval_quality.json` |
| `run_measurements.py <project> <docs.zip> <out> t8t10` | answer grounding and latency, 200 distinct queries | `results/answers_and_latency.json` |
| `run_measurements.py <project> <docs.zip> <out> t9` | cost of each check | `results/verification_cost.json` |
| `run_measurements.py <project> <docs.zip> <out> t11bge` | boundary margin sweep, BGE encoder | `results/boundary_margin_bge.json` |
| `run_measurements.py <project> <docs.zip> <out> t11hashed` | boundary margin sweep, hashed encoder | `results/boundary_margin_hashed.json` |
| `run_check_cost.py <project> <out>` | client-side cost of the complete live check | `results/live_check_cost.json` |
| `run_live_attacks.py <project> <out>` | attacks and misused tokens over HTTP | `results/live_attacks.json` |
| `run_live_omissions.py <project> <out>` | dropped chunks, a dropped document and an empty response | `results/live_omissions.json` |
| `benchmark_privacy_rag_suite.py` (project root) | full benchmark suite | `results/benchmark_suite.json` |

`<docs.zip>`: https://docs.python.org/3.13/archives/python-3.13-docs-text.zip

The saved runs are from December 2026.

## How the live query path checks a response

1. At ingestion, the client records one trusted root, the chunk count and the cell counts per document (`verification/trusted_store.py`).
2. Proofs are checked against that root, never against the root in the response.
3. Missing chunks or cells stop the answer. Damaged, copied, duplicated, outdated or unencrypted chunks also stop it.
4. Members read their own organization only. Platform administrators can read every organization.
5. Every API route except sign-in and registration needs a session token that matches the user and organization in the request.

Documents need this record, so anything stored by a version without it has to be uploaded again.
