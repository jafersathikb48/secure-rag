# Known limits

- **The machine is trusted.** Anyone who controls the app's machine can read the key, the saved roots and the decrypted text.
- **One key for everyone.** All organizations share one encryption key, and the default one is public. A key per organization, kept in a key service, would be the next step.
- **Metadata is readable.** Vectors, file names, IDs and chunk counts aren't encrypted. Vectors can reveal the topic of a chunk.
- **The record can be lost.** Without `trusted_roots.db`, documents have to be uploaded again.
- **Whole collections are read.** Every question reads all chunks of the organization, so the time grows with the collection. The coverage rule doesn't reduce this yet, because the default margin of 1.5 asks for every cell. With 1,869 chunks in 6 cells, a margin of 0.25 still asked for 5.15 of them on average.
- **Prompt injection isn't solved.** The checks prove that text wasn't changed after upload. They can't tell whether the uploaded document itself holds harmful instructions.
- **Grounding is a weak signal.** With the embedding model, the score is a cosine similarity moved to a 0 to 1 scale, so most answers pass 0.35.
- **The document reader skips the proof check.** `GET /api/v1/documents/{org_id}/{doc_id}` decrypts a document without comparing it with the saved root.
- **Text only.** There is no OCR, and tables and images aren't understood.
