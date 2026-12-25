# Measurements

The scripts and the saved runs are in [`evaluation/`](../evaluation). The corpus has 41 chunks in 8 organizations and 81 questions, except where a larger one is named.

## Cost of the checks

From `live_check_cost.json`, for the integrity, coverage and decryption checks together:

| Chunks | Median | 95th percentile |
|---|---|---|
| 5 | 0.64 ms | 0.86 ms |
| 22 | 1.71 ms | 2.23 ms |
| 50 | 3.48 ms | 4.55 ms |

`verification_cost.json` times the functions one by one, without reading the saved record, so its numbers are lower.

## Ranking and answers

From `retrieval_quality.json` and `answers_and_latency.json`:

- Ranking was identical with and without the checks for all 81 questions. Recall@5 was 1.0 and MRR 0.988 both times.
- The app's built-in answer step gave the same answer with and without the checks for 200 of 200 questions.

The checks protect the data. They don't make the answers better.

## Attacks

From `live_attacks.json` and `live_omissions.json`, sent through the running app:

| Change to the response | Result |
|---|---|
| Flipped bit, changed proof hash or sibling | Refused |
| Swapped ciphertext, copied record, exact duplicate | Refused |
| New text with its own valid proof | Refused |
| Plain text in place of ciphertext | Refused |
| Old version after the document was uploaded again | Refused |
| One cell, one document, or one chunk of 364 left out | Refused |
| Unchanged response, 33 questions | Accepted |
| User of another organization, or an account that isn't approved | Refused |

Those runs used in-memory Qdrant, where the FlashRank step doesn't run. `test_live_checks.py` covers that step.

## About the benchmark suite

`benchmark_privacy_rag_suite.py` is a quick check of the parts. Its answer-quality section has four questions, and one of them is a request that the secure version blocks and the plain version doesn't. That one question makes the difference in the scores, so don't read it as better answers. Its latency section measures decryption only and leaves out the proof and coverage checks.
