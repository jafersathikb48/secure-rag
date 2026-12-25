# Architecture

One FastAPI process serves the web UI and the API. It talks to Qdrant for vectors and ciphertext, and keeps everything it needs to trust in its own SQLite files.

| Folder | What it does |
|---|---|
| `main.py` | Routes, the token checks, and the query pipeline |
| `core/document_ingestion.py` | Text extraction, chunking, and the steps that add a document |
| `core/embedding_service.py` | `BAAI/bge-small-en-v1.5` vectors (384 dimensions), with a hashed fallback |
| `core/retrieval_router.py` | Works out the language, format, length and document a question asks for |
| `core/hybrid_reranker.py`, `core/cross_encoder_reranker.py`, `core/langchain_retriever.py` | Ranking |
| `core/context_optimizer.py`, `core/corrective_rag.py`, `core/llm_service.py` | Context order, retrieval grade and answer writing |
| `core/masking.py` | Removes e-mail addresses, phone, card and similar numbers from a question before it is embedded |
| `core/auth_service.py`, `core/conversation_service.py`, `core/email_service.py` | Accounts, chat history, sign-up codes |
| `crypto/` | AES-256-GCM and SHA-256 with a separate prefix for each kind of hash |
| `mmr/` | Merkle Mountain Ranges and inclusion proofs |
| `verification/trusted_store.py` | The app's own record of roots, chunk counts and cell counts |
| `verification/boundary_validation.py` | Which index cells a question has to cover |
| `verification/hallucination.py` | The grounding score |
| `database/` | Qdrant client, collections and payload format |
| `static/` | The web UI in plain HTML, CSS and JavaScript |

## Where data lives

| Place | Contents |
|---|---|
| Qdrant, one collection per organization (`org_1_collection`, `org_psg_collection`) | Vector, ciphertext, nonce, hash of the text, proof, cell number, document and user IDs, file name |
| `storage_data/trusted_roots.db` | For each document: the root, the number of chunks, and the number of chunks in each cell |
| `storage_data/auth.db` | Users, conversations and messages |
| `storage_data/jwt_secret` | The token secret, when `JWT_SECRET` isn't set |

## What is trusted

The app and the machine it runs on are trusted. Qdrant isn't: the app assumes it may change, copy, replace or leave out chunks. Everything Qdrant returns is compared with the app's own record before it is decrypted and used.
