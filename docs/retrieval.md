# Retrieval

Retrieval decides which text the language model reads. If the right text is missing here, no model
can answer correctly.

```
question
  -> plan          classify the question, then rewrite it or split it   query_planning.py
  -> search        dense and sparse, at the same time                   dense.py, sparse.py
  -> fuse          Reciprocal Rank Fusion                               fusion.py
  -> rerank        a cross-encoder judges each candidate                reranker.py
  -> graph         add sections that are connected to the results      ../graph/retriever.py
  -> expand        replace small chunks with their parent section       parent_context.py
  -> final context
```

`pipeline.py` connects the steps, and `select_techniques` shows which strategy uses which step. All
settings are in `config/retrieval.py`.

| Strategy | Plan | Dense | Sparse | Fuse | Rerank | Graph | Expand |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `dense` | | x | | | | | |
| `sparse` | | | x | | | | |
| `hybrid` | | x | x | x | | | |
| `hybrid_rerank` | | x | x | x | x | | |
| `graph` | | x | x | x | x | x | x |
| `advanced` | x | x | x | x | x | x | x |

[Knowledge graph](graph.md) explains the graph step.

## Example

*Compare EL-8 and EL-9 overheating incidents and identify the common cause.*

**1. Plan.** The language model classifies the question as complex and splits it, for example into
"EL-8 overheating incidents", "EL-9 overheating incidents" and "cooling system problems". One search
for everything tends to find only one of the machines. The original question is always searched too,
so a poor split cannot lose what was asked.

A simple question such as *Why did EL-8 overheat?* gets alternative wordings instead. A wording that
drops or changes the code EL-8 is thrown away, because it would ask about something else.

**2. Search.** Every query runs in both indexes at the same time.

- *Dense* turns text into a vector that represents its meaning. It connects "overheat" with "high
  temperature", but confuses similar codes such as EL-8 and EL-9.
- *Sparse* (BM25) scores shared words. Rare words count more, repeated words count less each time,
  and long texts get no advantage. It finds EL-8 exactly, but knows no synonyms.

**3. Fuse.** A similarity of 0.68 and a BM25 score of 6.5 cannot be added. Reciprocal Rank Fusion uses
only the positions: `1 / (60 + rank)`, summed over all lists. A chunk at rank 1 in both lists gets
`1/61 + 1/61 = 0.0328`.

**4. Rerank.** The cross-encoder reads question and chunk together, which is more precise but slow, so
it only sees the best 20 candidates. Each part of a split question is judged separately.

**5. Expand.** The parts take turns: the best chunk of each part, then the second best of each. This
way one machine cannot fill all places. Then each chunk is replaced by its parent section, and a
section that was found twice is used once.

## Real output

`POST /api/v1/search` with the sample documents, the local embedding model and the question *Compare
EL-8 and EL-9: which one had a clogged coolant filter?* First two results of `hybrid_rerank`:

| Chunk | dense | sparse | fusion | rerank |
| --- | --- | --- | --- | --- |
| EL-8 maintenance report.pdf, page 1 | 0.6807 | 6.4841 | 0.0328 | 4.0449 |
| EL-9 maintenance report.docx, Work carried out | 0.5762 | 4.4009 | 0.0315 | 2.4063 |

Only scores in the same column can be compared.

## Parents, chunks and context

A small chunk matches a question precisely, but may leave out the sentence that explains it. Documents
are therefore cut twice: into parents, saved in the table `document_sections`, and into chunks, saved
in Qdrant with the `parent_id`.

Each chunk stores its original `text` and a separate `context`, such as "EL-8 maintenance report.pdf |
Page 1". Both are searched together, but answers and citations only use the original text. With
`PLANTOPS_CHUNK_CONTEXT=model` the language model adds a sentence to the context.

## When something fails

| Problem | Result |
| --- | --- |
| The question cannot be planned | Only the original question is searched |
| One of the two searches fails | The other one is used |
| The reranker is unavailable | The fused order is used. Loading is tried again after a restart |
| A chunk has no stored parent | The chunk itself is used |

Each case adds a warning to the diagnostics and to the log. If all searches fail, the user gets an
error.

## Using the pipeline in code

```python
result = await resources.retrieval.retrieve(
    "Why did EL-8 overheat?",
    filters=SearchFilter(tenant_id="default", file_types=["pdf"]),
    strategy=RetrievalStrategy.HYBRID,
)
for chunk in result.chunks:
    print(chunk.record.file_name, chunk.scores)
print(result.diagnostics)
```

A new search method needs a class with the `Retriever` methods from `types.py`; a new reranker needs
the `Reranker` method. Both are connected in `core/resources.py`.
