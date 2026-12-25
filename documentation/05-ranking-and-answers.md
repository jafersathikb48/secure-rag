# Ranking and answers

All of this happens after the checks, on decrypted text.

1. **Two rankings.** `core/hybrid_reranker.py` ranks the chunks by vector similarity and by BM25 with stemming and bonuses for phrases and headings.
2. **Fusion.** Reciprocal rank fusion combines them with `k = 20`, weight 0.8 for vectors and 2.0 for BM25.
3. **Cross-encoder.** `cross-encoder/ms-marco-MiniLM-L-6-v2` scores each question and chunk together, if the model is already in the local cache. Otherwise a word-overlap score takes its place.
4. **FlashRank.** `core/langchain_retriever.py` makes a second pick with LangChain and FlashRank. It only runs with a Qdrant server on `localhost:6333`. It checks its candidates against the saved roots as well, and ignores any plain text the database sends.
5. **Context.** With 30 chunks or fewer, all of them go to the answer step. With more, the top 20 are used, each joined with the chunk that follows it. The strongest chunks are placed first and last.
6. **Retrieval grade.** `core/corrective_rag.py` grades the match as correct (0.55 and up), ambiguous (0.25 and up) or incorrect. The grade is shown with the answer. It doesn't change the answer.

## Writing the answer

`core/llm_service.py` tries Groq, then Gemini, then OpenAI, depending on which key is set. The Groq model is `openai/gpt-oss-120b` unless `GROQ_MODEL` says otherwise. The last 8 messages of the chat are sent along with Groq requests. Without a key, or if the call fails, the app builds the answer from sentences in the documents.

## Shown but not used for search

`core/query_transformation.py` also produces rephrased questions, sub-questions and a sample answer from fixed templates. They appear in the response under `query_enhancements`. The search itself uses only the question.
