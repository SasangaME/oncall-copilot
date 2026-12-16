# On-Call Copilot

![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-agent-1C3C3C)
![LangChain](https://img.shields.io/badge/LangChain-RAG-1C3C3C)
![Chroma](https://img.shields.io/badge/Chroma-vector_store-FF6B4A)

An incident-response agent that finds the right runbook, checks live service status, and restarts
services only after the on-call engineer approves.

It is built with LangGraph and LangChain, uses local embeddings, and runs on Claude through a custom
LangChain chat model that wraps the Claude Code CLI.

> **Status:** in development. This README describes the design; the application code has not been
> added to the repository yet.

**Contents:** [Problem](#the-problem) · [Example](#example-session) · [Architecture](#architecture) ·
[Design decisions](#design-decisions) · [Safety](#safety-model) · [Setup](#setup) ·
[Limitations](#limitations) · [Roadmap](#roadmap)

## The problem

When a payment service degrades, one engineer has to find the cause under time pressure. Three things
make that hard:

- **The symptom and the cause are often in different services.** `checkout-api` looks slow, but the
  fault is `redis-cache` running out of memory.
- **The obvious fix can make things worse.** Restarting `checkout-api` during 5xx errors hides the
  cause and drops in-flight carts.
- **Production changes need human approval.** A tool that restarts services on its own breaks the
  on-call policy.

A general-purpose chatbot knows neither the team's runbooks nor the current state of its services.
On-Call Copilot grounds its answers in both, and leaves the decision to act with the engineer.

## Example session

```text
you> checkout-api is slow, what should I do?
   [search_runbooks] {'query': 'checkout-api slow latency troubleshooting'}
   [get_service_status] {'service': 'checkout-api'}
   [get_service_status] {'service': 'redis-cache'}
bot> checkout-api p99 is 2.4s; redis-cache is at 97% memory with 1,200 evictions/s.
     Per redis-cache.md "Memory full", the fix is to restart redis-cache. Say go ahead.
you> go ahead
   APPROVE restart_service 'redis-cache' (memory at 97% ... per redis-cache.md)? [y/N] y
bot> redis-cache restarted. checkout-api latency should recover within about 2 minutes.
```

The question is about `checkout-api`. The agent traces the fault to `redis-cache`, cites the runbook,
and waits for approval before acting.

## Architecture

```mermaid
flowchart LR
    user(["On-call engineer"]) <--> agent["Agent node<br/>(Claude)"]
    agent -->|tool calls| tools["Tool node"]
    tools -->|results| agent
    tools --> search["search_runbooks"]
    tools --> status["get_service_status"]
    tools --> restart["restart_service"]
    search --> chroma[("Chroma<br/>runbook chunks")]
    status --> services[("Service state<br/>(simulated)")]
    restart --> gate{"Engineer<br/>approves?"}
    gate -->|yes| services
    gate -->|no| rejected["Rejection returned<br/>to the model"]
    agent -.-> memory[("Checkpointer<br/>state per thread")]
```

| Layer | Implementation |
|---|---|
| Orchestration | LangGraph `StateGraph`, `ToolNode`, conditional edges |
| Model | Claude, through `ChatClaudeCLI`, a custom `BaseChatModel` |
| Retrieval | Chroma with cosine distance; `BAAI/bge-small-en-v1.5` embeddings run locally with FastEmbed |
| Ingestion | Split by Markdown heading, then capped at 800 characters with a 100-character overlap |
| Structured output | Pydantic models converted to JSON Schema |
| Memory and approval | LangGraph checkpointer, `interrupt` and `Command(resume=...)` |

### Three levels of control

The same runbooks are served by three designs, each giving the model more freedom than the last:

| Design | Who chooses the next step | Best suited to |
|---|---|---|
| **RAG chain** | Nobody: one fixed pass | Direct questions with a cited answer |
| **Corrective RAG workflow** | Code, using the model's relevance grade | Vague questions that need a better search query |
| **Tool-calling agent** | The model, within code-enforced limits | Incidents that span several services |

The corrective RAG workflow grades what it retrieved and rewrites the query if the results are not
relevant. After two attempts, it says the answer is not in the runbooks.

```mermaid
flowchart LR
    start([Start]) --> retrieve
    retrieve --> grade{"Relevant?"}
    grade -->|yes| generate --> done([End])
    grade -->|"no, first attempt"| rewrite --> retrieve
    grade -->|"no, second attempt"| give_up["give up"] --> done
```

## Design decisions

**A custom chat model over the Claude Code CLI.** `claude -p` takes one prompt and cannot call
in-process Python tools. `ChatClaudeCLI` renders the message history as a tagged transcript and uses a
JSON Schema to constrain each reply to either a list of tool calls or a final answer. It implements
`bind_tools` and `with_structured_output`, so the rest of the code treats it like any LangChain chat
model. Changing provider means editing one function in `config.py`.

**Approval in code, not in the prompt.** The restart tool calls `interrupt()` before it changes
anything. The graph saves its state and stops until the engineer responds, so a model that ignores its
instructions still cannot restart a service unapproved.

**Side effects only after the interrupt.** LangGraph reruns an interrupted node from its first line
when it resumes. Any change made before `interrupt()` would therefore run twice.

**Splitting on headings.** Each runbook section is a self-contained procedure, so headings make better
chunk boundaries than a fixed length. Every chunk keeps its source file name for citations.

**A hand-built graph and a prebuilt one.** The agent is implemented both as an explicit `StateGraph`
and with LangChain's `create_agent`. The first exposes every transition; the second is shorter and
moves approval out of the tool and into reusable middleware.

## Safety model

| Risk | Control | Enforced by |
|---|---|---|
| Restart without approval | The graph stops at `interrupt()`; anything other than `y` is a rejection | Code |
| Endless loops | Retry cap in the workflow; step or model-call limits in the agents | Code |
| Unknown service name | The tool returns the valid names so the model can correct itself | Code |
| Invented procedures | Instructions to answer only from runbooks and cite the file | Prompt |
| A restart the runbook advises against | Instructions to follow the runbook exactly | Prompt |

Prompt-based controls can fail, which is why the engineer has the final say on every restart.

## Setup

**Requirements:** [`uv`](https://docs.astral.sh/uv/), the Claude Code CLI logged in to a Claude
subscription, and an internet connection. No API key is needed. The embedding model downloads on first
use.

Once the application code is in the repository:

```bash
cd src/oncall_copilot
uv sync
uv run python ingest.py    # index the runbooks
uv run python agent.py     # start the assistant
```

Enter `/new` to start a fresh conversation, or an empty line to quit.

| Command | Runs |
|---|---|
| `uv run python rag_chain.py` | RAG chain on sample questions |
| `uv run python crag_graph.py "cart is slow"` | Corrective RAG workflow |
| `uv run python agent_prebuilt.py` | Agent built with `create_agent` |

**Data handling:** embeddings are computed locally. Questions, retrieved runbook text and tool results
are sent to Claude.

### Project layout

```text
src/oncall_copilot/
├── llm.py              # ChatClaudeCLI: the Claude Code CLI as a LangChain chat model
├── config.py           # model, embeddings and vector store
├── runbooks/           # Markdown runbooks
├── ingest.py           # runbooks → chunks → Chroma
├── rag_chain.py        # RAG chain with cited, validated answers
├── crag_graph.py       # corrective RAG workflow
├── tools.py            # runbook search, service status, restart
├── agent.py            # agent with memory and an approval gate
└── agent_prebuilt.py   # the same agent built with create_agent
```

## Limitations

- **Services are simulated.** Status lives in a Python dictionary, and a restart only changes that
  dictionary.
- **Conversations are held in memory.** They are lost when the program exits.
- **Restart reasons are shown, not sent.** There is no incident-channel integration.
- **Quality is not yet measured.** There is no evaluation suite, and no claim about time saved.

## Roadmap

- [ ] Evaluation suite covering tool choice, cited sources and refusal of unsafe restarts
- [ ] Hybrid retrieval that combines BM25 with vector search
- [ ] Persistent checkpoints in SQLite, so a pending approval survives a restart of the program
- [ ] Corrective RAG as a tool the agent can call
- [ ] Streaming tool calls to the terminal as they happen
