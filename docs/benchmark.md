# Retrieval benchmark

Measured on 24 December 2026 with `python -m app.evaluation.benchmark` on a Windows 11 laptop (CPU
only, in-memory Qdrant).

- Dataset: 26 short fictional documents and 30 questions with their relevant documents, in
  `backend/app/evaluation/data/manufacturing.json`.
- Embeddings: `sentence-transformers/all-MiniLM-L6-v2`, running locally.
- Reranker: `cross-encoder/ms-marco-MiniLM-L-6-v2`.
- All other settings are the defaults, except that no minimum similarity was used.

## Results

| Strategy | Recall@1 | Recall@3 | Recall@5 | Precision@1 | Precision@3 | Precision@5 | MRR | Median ms | Slowest ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dense | 0.644 | 0.806 | 0.900 | 0.800 | 0.367 | 0.247 | 0.843 | 14 | 18 |
| sparse | 0.594 | 0.822 | 0.867 | 0.767 | 0.389 | 0.247 | 0.808 | 3 | 38 |
| hybrid | 0.628 | 0.872 | 0.900 | 0.800 | 0.400 | 0.253 | 0.854 | 17 | 22 |
| hybrid_rerank | 0.744 | 0.972 | 1.000 | 0.900 | 0.433 | 0.273 | 0.944 | 837 | 894 |

Recall@3 for the three types of question, 10 each:

| Strategy | Exact code | Other wording | Several documents |
| --- | --- | --- | --- |
| dense | 0.700 | 0.900 | 0.817 |
| sparse | 1.000 | 0.500 | 0.967 |
| hybrid | 0.900 | 0.800 | 0.917 |
| hybrid_rerank | 1.000 | 1.000 | 0.917 |

## What this shows

- Dense and sparse search fail at opposite things: dense misses codes, sparse misses synonyms.
- Hybrid is more balanced, but not better at everything. It has a slightly lower Recall@1 than dense,
  and each single method beats it on its own strength.
- Reranking brings the largest improvement, and also takes almost all of the time.

## What this does not show

- **`advanced` was not measured.** It needs a language model to plan the queries, and no API key was
  available. Set `DEEPINFRA_API_KEY` and `DEEPINFRA_MODEL` and run the benchmark again.
- The dataset is small and was written for this project by the author of the search code. With 30
  questions, one question changes a value by about 0.03. Small differences mean nothing, and results on
  your own documents will differ.
- `BAAI/bge-m3` from DeepInfra will give other values: use `--provider deepinfra`.
- The times do not include a Qdrant server or the network.

## How to read the metrics

| Metric | Question it answers |
| --- | --- |
| Recall@K | Which share of the relevant documents is among the first K? |
| Precision@K | Which share of the first K places is relevant? Most questions have one relevant document, so 0.2 is the best possible Precision@5 for them |
| MRR | How high is the first relevant document? 1 means always first, 0.5 means second |

Several chunks of one document count as one result. `--details results.json` saves the found documents
for every question.
