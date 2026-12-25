# Secure RAG

[![CI](https://img.shields.io/github/actions/workflow/status/jafersathikb48/secure-rag/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/jafersathikb48/secure-rag/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)](LICENSE) ![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white) ![Qdrant](https://img.shields.io/badge/Qdrant-DC244C?style=flat-square&logo=qdrant&logoColor=white)

A document Q&A app that checks what the vector database sends back before using it. Text chunks are encrypted before they're stored, every chunk is tied to a Merkle proof, and each answer goes through five checks: who is asking, whether the chunks were changed, whether the right parts of the index were searched, whether they decrypt, and whether the answer matches its sources.

Many teams hand vector storage to a cloud provider and then have to trust whatever it returns. I wanted to see how much of that trust can be replaced with cheap checks on the client side.

<img src="docs/images/answer-with-checks.png" alt="Secure RAG answering a question, with the retrieved chunks and the five checks shown under the answer">

## What it does

When a document is added, it's split into chunks and embedded. Each chunk is encrypted with AES-256-GCM and its hash goes into a two-level Merkle Mountain Range: one for each user, and one for the organization built from the user roots. Qdrant stores the ciphertext, the vector and the proof. The app keeps the root and the chunk counts of each document in its own SQLite file.

When someone asks a question, the app runs these checks:

1. **Access:** the user must exist, be approved and belong to the organization.
2. **Integrity:** each chunk's proof is recomputed and compared with the root the app saved when the document was added. The root in the response is never trusted.
3. **Coverage:** the app works out which index cells the search had to cover, and compares the number of chunks in each cell with its own record.
4. **Decryption:** AES-256-GCM rejects changed ciphertext.
5. **Grounding:** the answer is scored against the retrieved text, and a low score is flagged.

## How it works

```mermaid
flowchart TD
  subgraph Ingest
    A[Document] --> B[Chunk and embed] --> C[Encrypt] --> D[Merkle proofs] --> E[(Qdrant)]
  end
  subgraph Ask
    Q[Question] --> G1[Access] --> R[Search] --> G2[Integrity] --> G3[Coverage] --> G4[Decrypt] --> L[Answer] --> G5[Grounding]
  end
  D --> T[(Saved roots and counts)]
  E -.-> R
  T -.-> G2
  T -.-> G3
```

There's also a web UI with saved chats, sign-up with an e-mailed code, and an admin page for approving accounts. Answers can be written in English, Tamil or Thanglish when an LLM key is set. Without one, the app quotes the closest text from the documents.

Stack: Python, FastAPI, Qdrant, SQLite, sentence-transformers (`BAAI/bge-small-en-v1.5`), `cryptography`, scikit-learn, LangChain, FlashRank, and Groq, Gemini or OpenAI for written answers. The frontend is plain HTML, CSS and JavaScript.

```text
main.py            FastAPI app and endpoints
config/            settings from environment variables or .env
core/              ingestion, retrieval, reranking, answers, sign-in and chat history
crypto/            AES-256-GCM encryption and hashing
mmr/               Merkle Mountain Ranges and inclusion proofs
verification/      saved roots, index coverage and grounding checks
database/          Qdrant client, repository and schemas
static/            web UI
evaluation/        measurement and attack scripts, with saved results
documentation/     detailed notes on each module
test_*.py          pytest suite
```

The [notes on each part](documentation/README.md) explain the checks, the API and the known limits in more detail.

## Results

Measured on a small test set, so treat these as a sanity check and not as a benchmark. The raw numbers are in [`evaluation/results`](evaluation/results).

| What | Result |
|---|---|
| Integrity, coverage and decryption checks for 22 chunks | 1.71 ms median, 2.23 ms at the 95th percentile |
| Ranking with and without the checks, 81 queries on 41 chunks | identical |
| Changed, copied, forged, outdated or unencrypted chunks sent through the query endpoint | all refused |
| One chunk missing out of 364 | refused |
| Unchanged responses, 33 queries | all accepted |

## Running it

You need Python 3.13. [Docker](https://www.docker.com/) is optional: without a running Qdrant, the app keeps its data in memory and loses it on restart. The embedding model is downloaded the first time.

```bash
git clone https://github.com/jafersathikb48/secure-rag.git
cd secure-rag
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
docker run -d -p 6333:6333 qdrant/qdrant   # optional
python main.py
```

Open `http://127.0.0.1:8000` and sign in as `admin@local.rag`. The password is printed in the console on the first run, or set `ADMIN_PASSWORD` before that. To load sample documents, set `ADMIN_PASSWORD` in your terminal and run `python seed_qdrant_data.py` while the app is running.

Copy `.env.example` to `.env` to change any of these:

| Variable | Default | Purpose |
|---|---|---|
| `ADMIN_PASSWORD` | random, printed once | Password for the first admin account |
| `DEMO_PASSWORD` | random | Password for the sample accounts |
| `JWT_SECRET` | random, kept in `storage_data/` | Signs login tokens |
| `DEFAULT_ENCRYPTION_KEY` | public demo key | AES-256 key, 64 hex characters |
| `QDRANT_MODE` | `local` | `memory`, `local` or `cloud` |
| `QDRANT_URL`, `QDRANT_API_KEY` | none | Qdrant Cloud connection |
| `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY` | none | Written answers |
| `SMTP_EMAIL`, `SMTP_PASSWORD` | none | Sends sign-up codes; without them, codes are printed in the console |

The main endpoints are `POST /api/v1/ingest-document`, `POST /api/v1/ingest-text` and `POST /api/v1/query-verify`. They need the token that `POST /api/v1/auth/login` returns. The full list is at `/docs` while the app is running.

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

The tests use in-memory Qdrant and hashed embeddings, so they don't download anything. Five tests check written answers and are skipped unless `GROQ_API_KEY` is set.

## Limitations

This is a research prototype. Don't use it for real confidential documents.

The app has to keep its own record of roots and chunk counts. If that file is lost, or a document was stored by a version without it, upload the document again. The record is only as safe as the machine the app runs on.

All organizations share one encryption key, and the default key is public. Set your own before adding anything. Vectors, file names and organization IDs aren't encrypted.

With the default margin of 1.5, the coverage rule asks for every cell, so it saves no search time. A smaller margin skips cells but can miss results.

## License

[MIT](LICENSE). Made by [Jafer Sathik B](https://github.com/jafersathikb48).
