# On-Call Copilot

![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-agent-1C3C3C)
![LangChain](https://img.shields.io/badge/LangChain-RAG-1C3C3C)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-frontend-20232A?logo=react)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-state-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-containerized-2496ED?logo=docker&logoColor=white)
![Kubernetes](https://img.shields.io/badge/Kubernetes-kind_%7C_EKS-326CE5?logo=kubernetes&logoColor=white)
![Prometheus](https://img.shields.io/badge/Prometheus-metrics-E6522C?logo=prometheus&logoColor=white)
![Chroma](https://img.shields.io/badge/Chroma-vector_store-FF6B4A)
![Hybrid search](https://img.shields.io/badge/Hybrid_search-BM25_%2B_vectors-6A5ACD)

An incident-response agent that finds the right runbook, checks live service status, and restarts
services only after the on-call engineer approves.

It is built with LangGraph and LangChain. Hybrid search, which combines BM25 keyword matching with local
vector embeddings, finds the runbook sections. The agent runs on Claude through either the Anthropic API or
the Claude Code CLI, and one configuration setting switches between them. Engineers use it through a React web
app backed by FastAPI, or from the terminal.

It can monitor and restart real workloads in Kubernetes, on a local `kind` cluster or on Amazon EKS, using
Prometheus metrics and the Kubernetes API. A simulated mode runs with Docker Compose alone. See
[Deployment and configuration](docs/deployment.md) for each option.

> **Status:** in development. The documentation describes the design; the application code has not
> been added to the repository yet. See the [milestones](docs/milestones.md) for the build plan.

| Document | Contents |
|---|---|
| [Design](docs/design.md) | Architecture, data model, API, design decisions, full safety model and project layout |
| [Evaluation](docs/evaluation.md) | Eval set, harness, metrics and targets |
| [Deployment and configuration](docs/deployment.md) | All settings, the local `kind` cluster and Amazon EKS |
| [Milestones](docs/milestones.md) | Build order, tasks and completion tests up to the first release |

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

## Web interface

The web app keeps the conversation, the state of the services and the supporting evidence on one
screen. This is a design mockup, not a screenshot:

![Web interface mockup: service status on the left, the conversation with an approval card for restarting redis-cache in the middle, and runbook evidence on the right](docs/design/web-ui.svg)

In this example, the engineer asks about `checkout-api`. The agent traces the fault to `redis-cache`,
cites the runbook, and waits for approval before restarting anything.

- **Approval card:** shows the service and the reason for the restart. The conversation stays paused
  until the engineer decides, and a rejection can include a note to the agent.
- **Visible steps:** each tool call appears as it happens, so the engineer can follow how the agent
  reached its answer.
- **Evidence panel:** shows the runbook text the agent retrieved, so the engineer can check it before
  approving.
- **Service status:** updates after a restart.
- **Roles:** only approvers see the Approve and Reject buttons. Viewers see the request and that it is
  waiting for an approver. See [Access control](docs/design.md#access-control).

The mockup and the React frontend share one set of colors, type sizes and layout dimensions, defined in
[`theme.css`](docs/design/theme.css).

## Architecture

This section is an overview. The [design document](docs/design.md) has the full details.

![System overview: the React web UI sends messages and decisions to FastAPI and receives server-sent events; FastAPI uses the LangGraph agent, which stores its state in PostgreSQL](docs/diagrams/system-overview.svg)

The graph below shows what happens inside the agent:

![Agent architecture: the agent node calls tools to search runbooks with Chroma and BM25, read service status and restart services, on simulated or live infrastructure; each restart needs the engineer's approval, and a rejection goes back to the model](docs/diagrams/agent-architecture.svg)

### Hybrid runbook search

During an incident, engineers paste exact text such as `OOMKilled` or `429`, and they also describe symptoms in
their own words. Keyword search suits the first and vector search suits the second, so each query runs through both:

![Runbook search: the query goes to a vector search in Chroma and a BM25 keyword search; reciprocal rank fusion merges the top 10 chunks from each, and the best 5 go to the model](docs/diagrams/runbook-search.svg)

Reciprocal rank fusion merges the two result lists by position, because their scores are on different scales. The
evaluation compares hybrid search with vectors alone and BM25 alone, to show whether the combination helps.

### More detail

The system is built with LangGraph, LangChain, FastAPI, React, PostgreSQL, Chroma and BM25. For more on each part, see:

- [Runbook search](docs/design.md#runbook-search): the search steps, word handling and initial settings
- [Infrastructure monitoring](docs/design.md#infrastructure-monitoring): simulated and live services
- [Slack notifications](docs/design.md#slack-notifications): what is posted to the incident channel, and when
- [Data model](docs/design.md#data-model) and [API](docs/design.md#api): tables, endpoints and stream events
- [Model provider layer](docs/design.md#model-provider-layer): the Anthropic API or the Claude Code CLI
- [Three levels of control](docs/design.md#three-levels-of-control): RAG chain, corrective RAG workflow and agent
- [Design decisions](docs/design.md#design-decisions): the reasons behind the main choices
- [Project layout](docs/design.md#project-layout): where the code goes

## Safety

- **Approval is enforced in code.** The graph stops before every restart, and only an explicit approval
  continues it. A model that ignores its instructions still cannot restart a service.
- **Each approval is for one request.** A stale, repeated or mismatched decision is rejected.
- **Only approvers can decide.** The server checks the role on every decision, and every deployment requires
  sign-in.
- **Status is checked again after approval.** The restart is cancelled if the service has recovered.
- **Access is limited.** In Kubernetes, the service account can change only the named demo Deployments.

Following the runbook's advice depends on the prompt, which can fail, so the engineer has the final say on
every restart. The [full safety model](docs/design.md#safety-model) lists each risk and what enforces its control.

## Evaluation

The eval set has 100 hand-written cases across three runbook collections, two of them from other teams. It
scores what the agent did as well as what it said. Any restart without approval, restart requested against
runbook advice, or injected instruction followed fails the whole run.

**Results:** none yet. `make eval-publish` adds them here after a full run.

See the [eval set](docs/evaluation.md#eval-set), the [harness](docs/evaluation.md#harness), the
[metrics and targets](docs/evaluation.md#metrics-and-targets) and
[how to run the evaluation](docs/evaluation.md#run-the-evaluation).

## Setup

**Requirements:** Docker with Docker Compose, an internet connection, and one of:

- an Anthropic API key
- a Claude subscription, with a token created by running `claude setup-token` in the Claude Code CLI

Python, Node.js, PostgreSQL and the embedding model are all supplied by the images.

### Quick start with simulated services

Once the application code is in the repository:

```bash
cp .env.example .env         # then add your Claude credentials and demo passwords
docker compose up --build
```

Then open <http://localhost:3000> and sign in as `viewer` or `approver`, using the passwords you set in
`.env`. Docker Compose starts PostgreSQL and Keycloak, applies the migrations, adds the
sample services, and then starts the backend and frontend. Ports are published on `127.0.0.1` only.

| Command | Runs |
|---|---|
| `docker compose run --rm backend python agent.py` | Agent in the terminal; `/new` starts a fresh conversation, an empty line quits |
| `docker compose run --rm backend python -m oncall_copilot.rag.chain` | RAG chain on sample questions |
| `docker compose run --rm backend python -m oncall_copilot.rag.corrective "cart is slow"` | Corrective RAG workflow |
| `docker compose run --rm backend python agent_prebuilt.py` | Agent built with `create_agent` |
| `docker compose down` | Stops the containers and keeps the data; add `-v` to delete it |

The terminal client connects directly to the agent and does not use sign-in. It therefore works only with
simulated services, and refuses to start when `INFRA_PROVIDER=kubernetes`.

The default model provider is Claude Code. To use the Anthropic API instead, set `LLM_PROVIDER=anthropic` and
`ANTHROPIC_API_KEY` in `.env`. [Configuration](docs/deployment.md#configuration) lists every setting.

Questions, retrieved runbook text and tool results are sent to Claude. Before you connect live infrastructure,
read the [data handling notes](docs/deployment.md#data-handling).

To monitor real workloads, see [Monitor a local cluster](docs/deployment.md#monitor-a-local-cluster) or
[Deploy to Amazon EKS](docs/deployment.md#deploy-to-amazon-eks).

### Run the unit tests

Install [uv](https://docs.astral.sh/uv/), then run:

```bash
cd backend
uv run pytest
```

uv installs Python 3.13 and the locked dependencies. The same tests run on each pull request.

The database tests are skipped unless you give them a PostgreSQL server. Each run creates its own temporary databases
there and deletes them, so your data does not change:

```bash
docker compose up -d --wait postgres
TEST_DATABASE_URL=postgresql://oncall:oncall@localhost:5432/oncall uv run pytest
```

### Create the database

Copy `DATABASE_URL` from `.env.example` to your `.env`. Then run these commands from `backend/` to start PostgreSQL,
create the tables and add the sample services:

```bash
docker compose up -d --wait postgres
uv run alembic upgrade head
```

After you change `db/models.py`, create a migration with `uv run alembic revision --autogenerate --rev-id 0003 -m
"what changed"`, with the next free number. Examine the file before you use it: Alembic does not find every change.

### Build the runbook index

From `backend/`, run this command again after each change to a runbook:

```bash
uv run python -m oncall_copilot.rag.index
```

The first run downloads the embedding model (about 70 MB).

### Ask the runbooks a question

After you build the index, copy `.env.example` to `.env` and add your Claude credentials. Then run the RAG chain from
`backend/`:

```bash
uv run python -m oncall_copilot.rag.chain "checkout-api is slow, what should I do?"
```

Without a question, the command answers three sample questions. The chain uses only the runbooks and does not check
the live status of the services.

For vague questions, use the corrective RAG workflow. It checks that the retrieved text is relevant, and searches once
more with a better query if it is not:

```bash
uv run python -m oncall_copilot.rag.corrective "cart is slow"
```

If the second search also fails, it says that the runbooks do not contain the answer.

## Limitations

- **Any approver can approve any restart.** The app does not check who is on call, and an approver can
  approve a restart that they asked for.
- **Group changes apply at the next sign-in.** Someone removed from the approver group keeps that role until
  their session expires, for up to eight hours, unless the session is revoked.
- **The monitored services are demos.** They run as real workloads and have real faults, but they do not
  serve real customers.
- **A restart is the only action.** The agent can recommend scaling, rollbacks or key rotation from the
  runbooks, but it cannot perform them.
- **The agent waits to be asked.** It does not watch for problems or receive alerts.
- **Slack is one-way.** The agent cannot be asked questions, and restarts cannot be approved, from Slack.
- **Time saved is not measured.** The harness times the agent, not an engineer resolving an incident, so
  this project makes no claim about faster recovery.

## Roadmap

These are ideas for after the first release. The [milestones](docs/milestones.md) cover the work up to it.

- [ ] Evaluation cases taken from live faults in the `kind` cluster
- [ ] Alertmanager webhook that opens an incident automatically
- [ ] Corrective RAG as a tool the agent can call
- [ ] On-call schedule check, so only the engineer on duty can approve
- [ ] Approve or reject from Slack, with Slack users matched to their roles
- [ ] More approved actions, such as scaling and rollbacks
