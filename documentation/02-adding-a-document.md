# Adding a document

`DocumentIngestionEngine.process_and_ingest()` in `core/document_ingestion.py` does all of this.

1. **Text.** `pypdf` reads PDF files. Anything else is read as UTF-8 text. Images are skipped and there is no OCR.
2. **Chunks.** The text is split at headings, numbered sections and lists, then into pieces of at most 500 characters with an overlap of 50. Short pieces are joined to the one before.
3. **Vectors.** Each chunk gets a normalized 384-dimension vector.
4. **Cell.** The chunk goes to the nearest of the index cells by cosine distance.
5. **Encryption.** The text is encrypted with AES-256-GCM and a new 12-byte nonce. The SHA-256 hash of the text is kept next to it.
6. **Proofs.** The chunk hashes build a Merkle Mountain Range for the user, and the user roots build one for the organization. Every chunk gets a proof up to the organization root.
7. **Storage.** Older points of the same document are deleted, then the new ones are written to Qdrant.
8. **Record.** The root, the chunk count and the count per cell go into the app's own `trusted_roots.db`.

A new pair of ranges is built for each document, so every document has its own root. Uploading a document again replaces its root, which is why an old copy of a chunk is refused later.

If the same text is uploaded again under the same ID, and the record still exists, the steps are skipped.

## The index cells

The cells come from k-means centroids saved in `ivf_centroids.npy` and `ivf_radii.npy`. If those files are missing, the app builds six cells from random vectors at startup. That is enough for the counts to work, but the cells then say nothing about topics.
