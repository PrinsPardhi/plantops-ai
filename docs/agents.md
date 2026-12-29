# Agents

The chat answers a question with one search. Some questions need more: numbers from tables, relations
between machines and text from reports. On the **Agents** page, several agents share this work.

## Workflow

`backend/app/agents/workflow.py` connects the agents with LangGraph:

```
START -> supervisor -> research, sql, graph     in parallel, only those needed
                            |
                            v
                        analysis  <------------ research, sql, graph
                            |                          ^
                            v                          | evidence is missing (limited rounds)
                        reviewer  ---------------------+
                            |
                            v
                         answer -> END

supervisor -> draft_task -> wait_for_approval -> save_task -> END
```

| Agent | File | Task | Uses a language model |
| --- | --- | --- | --- |
| Supervisor | `supervisor.py` | Understands the question and chooses the agents | Yes |
| Research | `research.py` | Finds document sections with the `advanced` search | For planning the search |
| SQL ("Data agent") | `sql.py` | Chooses prepared queries for the manufacturing tables | To choose the query |
| Graph | `graph.py` | Reads relations and shared failures from Neo4j | No |
| Analysis | `analysis.py` | Compares all evidence and writes findings | Yes |
| Reviewer | `reviewer.py` | Removes unsupported findings or asks for more evidence | Yes |
| Task planner | `task_planner.py` | Drafts a maintenance task for approval | Yes |

The first three evidence agents (research, SQL and graph) can also use a tool of an MCP server instead of
their own search. The supervisor decides that for each task. See [MCP](mcp.md).

`answer.py` puts the confirmed findings together without a language model. Rewriting them could add
claims that nobody has reviewed.

## LangGraph concepts

| Concept | Where | Meaning |
| --- | --- | --- |
| Typed state | `AgentState` in `state.py` | What all steps share. Each step returns only its changes |
| Nodes, edges | `workflow.py` | The steps and their order |
| Conditional edges | `_start_work`, `_after_review` | The next step depends on the state |
| Parallel execution | `Send` in `_send_tasks` | One branch per task. Each agent only receives its own task |
| Reducers | `Annotated` fields, `merge_evidence` | Combine the results of parallel agents |
| Checkpointing | `checkpoints.py` | The state is saved in PostgreSQL after every step |
| Interrupt | `wait_for_approval` | Saves the run and stops until a person has decided |
| Runtime context | `AgentContext` | Tools and permissions of the request. Never saved |
| Streaming | `events.py` | The page shows each step while it happens |

## Example

*Compare EL-8 and EL-9 maintenance incidents and identify the common failure pattern.* These are the
changes that each step makes to the state. The texts are illustrations.

```python
# supervisor
{"intent": "investigation", "round": 1, "tasks": [
    {"agent": "research", "instruction": "Find causes of the incidents of EL-8 and EL-9"},
    {"agent": "sql", "instruction": "List the incidents of EL-8 and EL-9"},
    {"agent": "graph", "instruction": "Find common failures of EL-8 and EL-9"}]}

# research, sql and graph run at the same time. merge_evidence combines their lists.
{"evidence": [
    {"id": "document:4f1c…", "kind": "document", "title": "Machine overheating incident report.pdf"},
    {"id": "data:{…}", "kind": "data", "title": "Table: incidents", "text": "number | machine | …"},
    {"id": "graph:shared:…", "kind": "graph", "title": "Failures on several machines"}]}

# analysis
{"findings": [
    {"statement": "EL-8 and EL-9 both overheated because of a clogged coolant filter.",
     "evidence": [2, 3]},
    {"statement": "Both machines are ten years old.", "evidence": [1]}]}

# reviewer: the evidence says nothing about the age, so that finding is removed.
{"findings": [{"statement": "EL-8 and EL-9 both overheated …", "evidence": [2, 3]}],
 "review_status": "partial"}

# answer
{"answer": "EL-8 and EL-9 both overheated because of a clogged coolant filter. [2][3]",
 "citations": [2, 3]}
```

Three typical patterns:

| Question | Intent | Agents |
| --- | --- | --- |
| Why did machine EL-8 overheat? | `document_question` | Research |
| Which machine had the most downtime? | `data_question` | SQL |
| Compare EL-8 and EL-9 … | `investigation` | Research, SQL and graph |

## Approval

*Create a task to check the coolant flow of EL-8 every week.* The task planner only writes a draft. The
run is saved and stops. After **Approve and save**, the run continues and writes one row to
`maintenance_tasks`. This is the only thing agents can change, and it needs the role engineer or admin.
The ID of the run is the ID of the task, so repeating a step cannot save it twice.

## Errors and limits

| Problem | What happens |
| --- | --- |
| An evidence agent fails | It tries again if the cause is temporary, and learns what was wrong. After that, the others continue, and the answer names the gap |
| A model call of another agent fails | One automatic retry. After that, the run stops, and **Try again** continues at the failed step |
| The supervisor returns nonsense | The documents are searched for the original question |
| The reviewer is never satisfied | It stops after `PLANTOPS_AGENTS__MAX_ROUNDS` |
| No evidence | The answer says so, without asking a model |

`.env.example` lists all limits, such as the number of tasks and the time limits.

## Safety

- **No SQL from the model.** It chooses a query from `manufacturing/queries.py` and fills in machines
  and dates, which are passed as parameters. PostgreSQL runs these queries in a read-only transaction.
- **Tenants.** The tools are created for the signed-in user. Neither the question nor a model can
  change the tenant.
- **Evidence is data.** It is escaped and marked as evidence, and prompts tell the model to ignore
  commands in it. This does not stop every attack, but no evidence can trigger a change: only a direct
  request leads to the task planner, and saving needs a person.
- **Saved runs.** They contain text from documents. A run is deleted when it is finished, and only its
  owner can continue it.

## Known limits

- **Only a few questions were tried with a real model** (`google/gemma-4-26B-A4B-it`, 29 December 2026): a
  ranking, a comparison and a task with approval, each correct in two runs. The automatic tests use prepared
  replies. Other models may need changes to the prompts.
- The reviewer is a language model too and can be wrong. Only the check that a finding names existing
  sources is certain.
- Runs that are stopped or never decided stay in the database.
- Each question stands on its own. The agents do not remember earlier ones.
