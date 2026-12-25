# Asking a question

`query_and_verify_endpoint()` in `main.py` handles `POST /api/v1/query-verify`.

1. **Access.** The token must belong to the user in the request. The user must be approved and belong to the organization. If not, nothing is read from that organization's collection and the status is `ACL_VIOLATION`.
2. **Question.** The app works out the language, format and target document, resolves follow-ups such as "explain that again" from the chat history, and removes personal numbers and e-mail addresses before embedding the question.
3. **Search.** The app reads the whole collection of the organization and scores every chunk by cosine similarity. Reading everything is what lets it notice a single missing chunk.
4. **Integrity.** `TrustedStore.audit()` recomputes the proof of every returned chunk and compares it with the saved root of its document. It also refuses a chunk without a proof, a chunk of an unknown document, a chunk returned twice, and a chunk whose IDs or hash differ from its proof. The status is `MMR_TAMPERED`.
5. **Coverage.** The number of chunks per document and per cell must match the record. The status is `IVF_BOUNDARY_INCOMPLETENESS`.
6. **Decryption.** AES-256-GCM must accept the ciphertext, and the hash of the decrypted text must match. A chunk without ciphertext is refused. The status is `MMR_TAMPERED`.
7. **Ranking and answer.** See [Ranking and answers](05-ranking-and-answers.md).
8. **Grounding.** The answer is compared with the text it came from. A score under 0.35 is flagged, but the answer is still shown.

If checks 1, 4, 5 or 6 fail, the response has no document text and no answer is written.

## The coverage rule

A cell is required when its distance to the question is within a margin of the nearest cell. The margin is 1.5 times the radius of the nearest cell. In the measurements this asked for every cell, so today the rule adds no saving. See [Known limits](08-known-limits.md).

## Trying a failure

Set `simulate_integrity_failure` or `simulate_missing_cluster` to `true` in the request to see how the UI shows a failed check. The scripts in [`evaluation/`](../evaluation) change the real responses instead.
