# Evaluation

Measures how good the search and the answers are, so a change can be judged by numbers.

```powershell
cd backend
.venv\Scripts\python.exe -m app.evaluation.evaluate --provider local --check --save
```

`--check` fails if a value is clearly worse than `backend/app/evaluation/data/baseline.json`. `--save`
stores the result for the **Analytics** page and the RAG quality dashboard. After an intended change,
`--write-baseline` makes the new values the baseline.

## Golden dataset

26 fictional documents and 30 questions, each with the relevant documents and an expected answer, in
`backend/app/evaluation/data/manufacturing.json`.

## Metrics

| Metric | Question | Needs a model |
| --- | --- | --- |
| Recall@K | Which share of the relevant documents is among the first K? | |
| Precision@K | Which share of the first K places is relevant? | |
| MRR | How high is the first relevant document? | |
| Faithfulness | Which share of the sentences do the sources support? | x |
| Citation correctness | Which share of the sentences do the *cited* sources support? | x |
| Answer relevance | Does the answer fit the question? | x |
| Answer correctness | Does it agree with the expected answer? | x |

A model judges the last four. **Faithfulness** and **answer relevance** follow the definitions of RAGAS.
For relevance, the model writes the questions that the answer would answer, and their embeddings are
compared with the real question. RAGAS itself is not used: it would add over 30 packages, among them
pandas and SciPy, for about 150 lines of code. This way the judge also uses the provider of the
application, and its calls appear in the traces.

## Results

Measured on 29 December 2026, strategy `hybrid_rerank`, embeddings by
`sentence-transformers/all-MiniLM-L6-v2`:

| Recall@1 | Recall@3 | Recall@5 | Precision@3 | MRR |
| --- | --- | --- | --- | --- |
| 0.744 | 0.972 | 1.000 | 0.433 | 0.944 |

With embeddings by `BAAI/bge-m3` (`--provider deepinfra`), the search values are the same. The answers of
`google/gemma-4-26B-A4B-it` to these 30 questions:

| Answers | Faithfulness | Citation correctness | Answer relevance | Answer correctness |
| --- | --- | --- | --- | --- |
| Plain text (before) | 1.000 | 0.960 | 0.666 | 0.933 |
| With lists and tables (now) | 0.969 | 0.917 | 0.706 | 0.917 |

Only the drop in citation correctness is larger than the tolerance of 0.035. A possible reason is the sentence
that introduces a list, which often has no source of its own. This was not examined.

Read them with care: the same model wrote and judged the answers, the documents are short and clear, and each
row is one run. Answer relevance compares embeddings, so it does not reach 1 even for good answers. Use it only
to compare versions. The baseline file does not contain these four values yet.

A run makes about 5 model calls per question.

[Benchmark](benchmark.md) compares all search methods and explains the limits of this small dataset. A
judge is a model and makes mistakes too: compare its values between two versions, and read some
answers yourself.

## Regression tests

`backend/tests/test_regression.py` runs these situations through the whole application with a scripted
model. They are part of the normal tests.

| Situation | Expected behaviour |
| --- | --- |
| Missing document | "I cannot find sufficient evidence", without a model call |
| Conflicting documents | Both reach the model, with the rule to describe the difference |
| Outdated procedure | Only the newest version is used |
| Document of another tenant | Never found, not even by its ID |
| Language model timeout | A clear error with a request ID |
| Qdrant unavailable | Status 503, no answer without sources |
| MCP tool failure | The other agents continue, and the answer names the problem |
| Reviewer rejects a statement | The user does not see it |

`backend/tests/test_end_to_end.py` runs the API and the worker as real processes with real databases, and also
kills them in the middle of a document.
