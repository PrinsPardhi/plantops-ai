# Performance

```powershell
cd backend
.venv\Scripts\python.exe -m app.evaluation.performance --copies 2 --requests 40
```

This uses your PostgreSQL and Qdrant with data of its own, which it removes at the end. Close other
programs first. If you stop it halfway, its data stays behind under the name `performance-<number>`.

## Results

Measured on 29 December 2026 on a laptop (Intel i7-8665U, 4 cores), with databases in Docker Desktop,
local embeddings and 52 short documents. 40 requests per line.

| Work | Users at once | Median ms | P95 ms | Per second |
| --- | --- | --- | --- | --- |
| List documents | 1 | 14 | 20 | 66.4 |
| List documents | 5 | 30 | 97 | 126.1 |
| List documents | 20 | 149 | 379 | 79.2 |
| Search: sparse | 1 | 15 | 19 | 65.0 |
| Search: sparse | 5 | 67 | 76 | 73.7 |
| Search: sparse | 20 | 240 | 274 | 81.1 |
| Search: hybrid | 1 | 37 | 44 | 26.5 |
| Search: hybrid | 5 | 172 | 210 | 28.1 |
| Search: hybrid | 20 | 576 | 860 | 30.8 |
| Search: hybrid_rerank | 1 | 615 | 851 | 1.7 |
| Search: hybrid_rerank | 5 | 1974 | 3307 | 2.3 |
| Search: hybrid_rerank | 20 | 7683 | 9911 | 2.4 |

One worker processed 5.2 short documents per second. Real manuals are much longer, and building the
knowledge graph adds model calls.

## The bottleneck

**The reranker.** It needs about 0.6 seconds of processor time per search, so one process manages about 2.4
searches per second, no matter how many users wait. PostgreSQL and Qdrant are far from their limits.

The number of candidates decides how long it takes. The quality is from `app.evaluation.evaluate`:

| `PLANTOPS_RETRIEVAL__CANDIDATE_COUNT` | Median ms | Per second, 20 users | Recall@3 | MRR |
| --- | --- | --- | --- | --- |
| 20 (default) | 615 | 2.4 | 0.972 | 0.944 |
| 10 | 273 | 5.1 | 0.972 | 0.944 |

The line for 10 comes from a shorter run with 20 requests and 26 documents.

**The default stays at 20.** With only 26 documents in the test set, 10 candidates are already a large share of
everything. With thousands of documents, a good one is more likely to be on place 15. If searches are too
slow for you:

1. Set the value to 10, and check the quality with your own documents.
2. Use `hybrid` where speed matters more. It is over 10 times faster.
3. Start more `api` containers. Each one brings its own reranker, so this only helps with more cores.

## Changed after measuring

`localhost` became `127.0.0.1` in the default addresses. Windows tries IPv6 first, which cost about 2 seconds
for every new connection.

## Not measured

- **The language model.** In a few live questions, a chat answer took 3 to 16 seconds and an agent run 3 to 17.
  The dashboard **AI performance** shows it for real use.
- **Large amounts of data.** 52 documents say nothing about 50,000.
- **A real server.** Compare the numbers with each other, not with your requirements.
