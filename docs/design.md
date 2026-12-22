# On-Call Copilot: design

This document describes the system and gives the reasons for its design. The [README](../README.md) gives an
overview and the quick start. Refer also to [Evaluation](evaluation.md) and
[Deployment and configuration](deployment.md).

**Contents:** [Architecture](#architecture) · [Data model](#data-model) · [API](#api) ·
[Model provider layer](#model-provider-layer) · [Three levels of control](#three-levels-of-control) ·
[Design decisions](#design-decisions) · [Safety model](#safety-model) · [Project layout](#project-layout)

## Architecture

![System overview: the React web UI sends messages and decisions to FastAPI and receives server-sent events. FastAPI uses the LangGraph agent. The agent keeps its state in PostgreSQL.](diagrams/system-overview.svg)

This graph shows the steps in the agent:

![Agent architecture: the agent node calls tools to search runbooks with Chroma and BM25, read the service status and restart services. The infrastructure is simulated or live. The engineer must approve each restart. A rejection goes back to the model.](diagrams/agent-architecture.svg)

| Layer | Implementation |
|---|---|
| Frontend | React and TypeScript. Vite builds the app |
| API | FastAPI. It sends the progress of the agent as server-sent events |
| Orchestration | LangGraph `StateGraph`, `ToolNode` and conditional edges |
| Model | Claude, through a provider layer: `ChatAnthropic` (API) or `ChatClaudeCLI` (Claude Code) |
| Retrieval | Hybrid search: vectors and BM25, merged with reciprocal rank fusion. Refer to [Runbook search](#runbook-search) |
| Vector search | Chroma with cosine distance. FastEmbed calculates the `BAAI/bge-small-en-v1.5` embeddings locally |
| Keyword search | BM25 from the `bm25s` library, in the memory of the backend |
| Ingestion | Divides runbooks at each Markdown heading. The maximum chunk size is 800 characters, with a 100-character overlap |
| Structured output | Pydantic models, converted to JSON Schema |
| Memory and approval | LangGraph PostgreSQL checkpointer, `interrupt` and `Command(resume=...)` |
| Access control | OpenID Connect sign-in with viewer and approver roles. Keycloak locally, and Amazon Cognito on EKS |
| Monitoring | Prometheus for metrics. The Kubernetes API for workload state, logs and restarts |
| Notifications | Slack incident channel. The messages come from an outbox table in PostgreSQL |
| Data | PostgreSQL. Alembic migrations control the schema |
| Packaging | One image for the frontend and one for the backend. Docker Compose, a Helm chart, and Terraform for AWS |

### Runbook search

The RAG chain, the corrective RAG workflow and the `search_runbooks` tool use the same search function. It does two
searches for each query and merges the results.

![Runbook search: the query goes to a vector search in Chroma and to a BM25 keyword search. Each search gives its top 10 chunks. Reciprocal rank fusion merges the two lists, and the best 5 chunks go to the model. The BM25 index gets its chunks from Chroma at startup.](diagrams/runbook-search.svg)

| | Vector search | Keyword search (BM25) |
|---|---|---|
| Finds | Text with a similar meaning | Text with the same words. Rare words have more weight |
| Example of a good query | "customers cannot pay" | "OOMKilled", "429" or `payments-worker` |
| Weakness | Can give a low rank to an exact error code or name | Cannot find a synonym |
| Index | Chroma files in the backend image | Built in memory when the backend starts |

The search does these steps:

1. Get the 10 nearest chunks from Chroma.
2. Get the 10 chunks with the highest BM25 scores. Ignore a chunk that contains no word of the query.
3. Give each chunk a score with reciprocal rank fusion: add `1 / (60 + rank)` for each list that contains the chunk.
   The first rank is 1. If two scores are equal, the chunk with the better vector rank is first.
4. Return the 5 chunks with the highest scores.

**Words for BM25.** The same function divides the chunks and the queries into words. It changes the text to lower
case and removes common English words, but it keeps words that describe a fault, such as "down". It keeps a name with
hyphens or underscores as one word and also adds its parts. Thus, `checkout-api` agrees with `checkout-api` and with
"checkout". BM25 also reads the heading path at the start of each chunk.

The values 10, 60 and 5 are initial values. Use only the payments cases to adjust them. Refer to
[Comparison of the search methods](evaluation.md#comparison-of-the-search-methods).

### Infrastructure monitoring

The tools of the agent call one interface, `InfrastructureProvider`. The `INFRA_PROVIDER` variable selects the
implementation of this interface.

![Infrastructure monitoring: the status and restart tools call InfrastructureProvider. This interface uses sample data in PostgreSQL, or it uses Prometheus and the Kubernetes API to monitor and restart the demo services.](diagrams/infrastructure-monitoring.svg)

| | `simulated` (default) | `kubernetes` |
|---|---|---|
| Metrics | Sample values in PostgreSQL | Prometheus: latency, error rate, memory and evictions |
| Workload state | Sample values in PostgreSQL | Kubernetes API: readiness, crash reason and recent logs |
| Restart | Applies the sample values for after a restart. These values can also change a different service | Does a rolling restart of the Deployment |
| After a restart | Reports the new record | Waits for the end of the rollout, then reads the metrics again |

The demo workloads are small versions of `checkout-api` and `payments-worker`. There is also a real Redis
instance with `redis_exporter`.

A fault script fills Redis until Redis evicts carts. This makes `checkout-api` slow. The agent then has a real
fault to diagnose. After the restart, the metrics show if the fault is gone.

### Access control

Sign-in is mandatory in all deployments, also in local deployments. No setting can disable it. If you do not
configure the identity provider, the backend does not start.

![Access control: a browser without a session goes to the identity provider. Users who are signed in can ask questions and see the status. Only members of the approver group can approve or reject a restart. Other users get 403 Forbidden.](diagrams/access-control.svg)

| Action | Viewer | Approver |
|---|---|---|
| See the service status | Yes | Yes |
| Ask the agent questions | Yes | Yes |
| Open conversations | Only their own | All, so that engineers can hand over an incident |
| Approve or reject a restart | No | Yes |

The groups in the identity provider give the roles. If a user is not in one of the two groups, the app refuses
access.

### Slack notifications

The on-call policy tells engineers to write the reason for each restart in the incident channel. The app does
this automatically. It also keeps its own record in PostgreSQL.

![Slack notifications: the app saves each restart event and its notification in PostgreSQL. A sender posts the notification to the Slack incident channel. If there is a failure, the sender tries again. The message has a link to the web app, where an approver makes the decision.](diagrams/slack-notifications.svg)

| Event | Slack message |
|---|---|
| Approval requested | The service, the reason, the runbook, the person who asked, the expiry time, and a [link to the request](#get-a-conversation) |
| Approved or rejected | The person who made the decision, and their note if there is one |
| Request expired | The service, and that no person made a decision |
| Restart finished | The result (succeeded, failed or cancelled) and the service status after the restart |

The first message starts a Slack thread. The app posts subsequent messages about the same restart as replies in
that thread.

Approvers make their decisions in the web app, because the web app examines their role. Slack is optional.
Without Slack, the app still saves each event.

### Deployment

All environments use the same two images. `kind` and EKS also use the same Helm chart, but each has its own
values file.

![Deployment: Docker Compose operates the app with simulated services. A local kind cluster contains the app, PostgreSQL, the demo services and Prometheus. On AWS, EKS contains the app, the demo services and Prometheus. Amazon RDS supplies PostgreSQL, and a load balancer supplies HTTPS.](diagrams/deployment.svg)

| | Quick start | Local cluster | Cloud |
|---|---|---|---|
| Platform | Docker Compose | `kind` | Amazon EKS |
| Infrastructure | Simulated | Live demo workloads | Live demo workloads |
| PostgreSQL | Container | In the cluster | Amazon RDS |
| Images | Built locally | Loaded into `kind` | Amazon ECR |
| Secrets | `.env` file | Kubernetes Secret, created from `.env` | AWS Secrets Manager |
| Network access | `127.0.0.1` only | Port forward to `127.0.0.1` | HTTPS through an Application Load Balancer |
| Sign-in | Keycloak with demo users | Keycloak with demo users | Amazon Cognito, or a different OpenID Connect provider |
| Claude access | Claude Code or the Anthropic API | Claude Code or the Anthropic API | Anthropic API |

In simulated mode, you can also use the two images on other container services. The container service must have
access to a PostgreSQL database and an OpenID Connect provider.

## Data model

| PostgreSQL tables | Contents |
|---|---|
| `services` | Service catalog: workload name, metric queries and health thresholds. It also contains the sample status for simulated mode |
| `restarts` | One row for each restart request, from the request to the outcome. Refer to [Restart requests](#restart-requests) |
| `notifications` | Outbox: approval ID, event, message, delivery status, number of attempts and Slack thread ID |
| `conversations` | Owner and creation time of each thread. Also the run lease: holder, expiry time and number of recovery attempts |
| `sessions` | Hashed session ID, user, groups and expiry time |
| LangGraph checkpoint tables | Conversation state for each thread, and the point where the graph stopped |

The runbook index is not in PostgreSQL. The Chroma index is in the backend image, and the backend builds the BM25
index from it at startup. If you change a runbook, you must build a new image.

### Restart requests

The `restarts` table is the only record of a pending approval. The API, the web app and Slack read this table. They
do not read the LangGraph checkpoint.

| Column | Contents |
|---|---|
| `approval_id` | Primary key |
| `thread_id` | The conversation that contains the request |
| `service`, `reason`, `runbook` | The request from the agent |
| `requested_by`, `requested_at` | The user who sent the message, from the session, and the time of the request |
| `expires_at` | The time when the request expires. Refer to [Expiry of a request](#expiry-of-a-request) |
| `status` | One of the values in the next table |
| `decided_by`, `decided_at`, `note` | The approver, the time and the optional note. Empty until there is a decision |
| `finished_at`, `detail` | The time of the outcome, and the reason for a failure or a cancellation. Empty until there is an outcome |

| Status | Meaning | Next status |
|---|---|---|
| `awaiting_approval` | The request waits for a decision | `pending`, `rejected` or `expired` |
| `pending` | An approver approved the restart, but there is no outcome yet | `succeeded`, `failed` or `cancelled` |
| `rejected` | An approver rejected the request | None |
| `expired` | There was no decision before `expires_at` | None |
| `cancelled` | The app did not start the restart, because the service was healthy again or the approval was too old | None |
| `succeeded`, `failed` | The restart is complete | None |

![States of a restart request: a request starts as awaiting_approval. An approval changes it to pending, a rejection changes it to rejected, and no decision changes it to expired. A pending restart changes to succeeded, failed or cancelled.](diagrams/restart-states.svg)

Two partial unique indexes set these limits:

- **One for each conversation:** only one `awaiting_approval` row for each `thread_id`.
- **One for each service:** only one `awaiting_approval` or `pending` row for each `service`. Refer to
  [Two requests for one service](#two-requests-for-one-service).

**The approval ID.** The app calculates the ID from two values: `uuid5(thread_id, tool_call_id)`. The tool call ID
is in the model message that requested the restart. The graph must use `durability="sync"`, so that LangGraph saves
this message in the checkpoint before it starts the tool. The default is `async`, and a crash could then lose the
tool call and its ID. With `sync`, the app calculates the same ID each time that the node starts. A new request has
a new tool call ID, and thus a new approval ID. `ChatClaudeCLI` must make a unique ID for each tool call, because
the CLI does not supply one.

**The restart tool.** The tool does these steps each time that the node starts:

1. Calculate the approval ID.
2. In one transaction, add the `awaiting_approval` row with `ON CONFLICT DO NOTHING`. Add the "Approval requested"
   notification only if the row is new.
3. Read the row with this approval ID. If there is no row, an index refused the request: tell the model the reason
   and stop here. If the status is `awaiting_approval`, call `interrupt()`.
4. After a resume, the node starts again from step 1 and finds the decision in the row:
   - `pending`: do the [approved restart](#recovery-after-a-crash).
   - `rejected`: give the note to the model.
   - `succeeded`, `failed` or `cancelled`: give the saved outcome to the model. Do not restart the service again.
   - `expired`: [stop the run](#expiry-of-a-request) without a call to the model.

If the graph resumes but the row is still `awaiting_approval`, the tool stops with an error and does not restart the
service.

**The decision.** One function records each decision. The API, the terminal client and the evaluation runner all
use it. In one transaction, it changes the row from `awaiting_approval` to `pending` or `rejected` and adds the
notification. It changes the row only if the approval ID and the thread ID agree, the status is still
`awaiting_approval` and the request did not expire. If no row changes, the API returns `409`. The graph resumes
only after this transaction. Thus, if two approvers send a decision at the same time, only the first decision has
an effect.

The `create_agent` version of the agent uses the same ID and the same functions in its middleware.

### Expiry of a request

A request expires 30 minutes after the agent makes it. The evidence for the restart is then old. Also, a request
without an answer blocks its conversation and all other requests for the service. The `APPROVAL_TIMEOUT_MINUTES`
variable changes this time. The app writes `expires_at` when it adds the row, so a new setting applies only to new
requests.

**At the expiry time.** PostgreSQL supplies the time for each check, so the clocks of the replicas have no effect.
The decision function refuses a decision from this moment. Each backend replica looks for expired requests when it
starts, and then every 30 seconds. In one transaction, it changes the status to `expired`, adds the Slack
notification and takes the [run lease](#recovery-after-a-crash). If a decision and the expiry occur at the same
time, only the first change has an effect. The terminal client does the same check when it starts and before it
records a decision.

**After the expiry.** The app continues the graph, and the restart tool finds the `expired` status. The graph then
adds a fixed message and stops: "The request to restart `redis-cache` expired without a decision. Ask again to
check the current status." It does not call the model. If the model received the result, it could make the same
request again and again while no person reads the conversation.

The conversation accepts messages again, and other conversations can request a restart of the service. A new request
needs a new approval. No person can open an expired request again or make its time longer.

**No withdrawal.** The person who made a request cannot withdraw it. An approver can reject it at any time, and the
expiry limits the wait if no approver is available.

There are two different time limits. `expires_at` limits the time before a decision. The 10-minute limit in
[Recovery after a crash](#recovery-after-a-crash) limits the time between an approval and the start of the restart.

### Two requests for one service

Two engineers can examine the same incident in different conversations. A service can have only one active request,
which is a request with the status `awaiting_approval` or `pending`. The first request stays active. The app refuses
the second request: it does not add a row, show an approval card or send a Slack message.

The second conversation does not stop. The tool gives this information to the model, and the model tells the
engineer:

- the service, and if its request waits for approval or its restart is in progress
- the person who made the active request, and the time of that request

The tool does not give the reason or the conversation ID of the active request, because a viewer cannot open the
conversation of a different person. An approver can open the active request from its Slack message.

| Condition | Result |
|---|---|
| Two requests at the same time | The index accepts one request and refuses the other |
| A request while a different request waits or a restart is in progress | The app refuses the new request |
| A request after a rejection, an expiry or an outcome | The app accepts the request. It needs its own approval |
| Requests for different services in different conversations | The app accepts the two requests |

The app does not keep a queue, and it does not tell the second conversation about the outcome. The engineer can ask
the agent again, and the agent then reads the current status. If the first restart corrected the fault, a second
restart is not necessary.

This rule also protects the [recovery](#recovery-after-a-crash). The pod template annotation contains only the last
approval ID. If two restarts of one service were active, the second ID would replace the first ID. The app could
then do the first restart again.

If one model message contains more than one restart request, the tool accepts only the first request and refuses the
others.

### Recovery after a crash

The backend can stop after an approval and before the outcome. The row then stays `pending`. The backend can also
stop after a rejection, and the model then does not get the answer. One procedure corrects the two conditions.

**The run lease.** Only one process can run the graph of a conversation at a time. Before a run, the process takes a
lease on the `conversations` row. The lease is for 60 seconds, and the process renews it every 20 seconds. If the
process cannot renew the lease, it stops the run.

- A message takes the lease before the graph starts.
- A decision takes the lease in the transaction that records the decision. Thus, a crash immediately after the
  decision also leaves a lease.
- The process clears the lease when the run finishes or waits for an approval. After an error, it clears the lease
  only if the conversation has no `pending` restart.

If another run has a lease that did not expire, the message and decision endpoints return `409` with the code
`run_active`. The user can try again after a short time.

**How the app finds the work.** A lease that expired shows that a run did not finish. Each backend replica looks for
these leases when it starts, and then every 30 seconds. It takes the lease in one `UPDATE` that examines the expiry
time. Thus, only one replica gets each conversation. The terminal client does the same check when it starts.

**How the app completes the work.** The app continues the graph from its last checkpoint, with no new input. The
restart tool then finds the status in the row. For a `pending` row, the tool does these steps, in the first run and
also in a recovery:

1. Ask `InfrastructureProvider` if a restart with this approval ID started. If it did, go to step 4.
2. If the approval is more than 10 minutes old, record `cancelled`. The engineer can request a new restart.
3. Read the service status again. If the service is healthy, record `cancelled`. If not, start the restart with the
   approval ID.
4. Wait for the end of the rollout. Record `succeeded`, or `failed` if the rollout exceeds its progress deadline.

Step 1 must be before step 3. Without step 1, the app finds a service that is healthy because of the restart, and
records `cancelled` for a restart that occurred.

| Implementation | How it knows that the restart started |
|---|---|
| `kubernetes` | The pod template annotation contains the approval ID |
| `simulated` | The service change and the `succeeded` status are in one transaction. Thus, a `pending` row shows that the restart did not start |

The app records the outcome and its Slack notification in one transaction, and only if the row is still `pending`.
Thus, there is only one outcome and one notification event for each restart.

**When recovery does not work.** If the Kubernetes API is not available, the tool does not guess. The row stays
`pending`, and the app tries again after 1, 2, 4, 8 and 16 minutes. After the fifth attempt, the app does these
steps:

1. Record `failed`, with the detail "The result is unknown. Examine the service."
2. Send the Slack notification for this outcome.
3. Clear the lease, so that the engineer can continue the conversation.

If a run stopped before its last step, the next message first continues the saved run. The app then adds the new
message. Thus, each tool call in the conversation has a result. If the saved run stops for an approval, the app does
not add the message. It tells the user to send the message again after the decision.

## API

| Endpoint | Function |
|---|---|
| `GET /api/auth/login`, `GET /api/auth/callback` | Sign in through the identity provider |
| `POST /api/auth/logout` | End the session |
| `GET /api/me` | Get the current user and role |
| `GET /api/services` | Get the current status of each service: `healthy`, `degraded`, `down` or `unknown` |
| `GET /api/threads/{thread_id}` | Get a conversation and its pending approval. Only the owner and approvers |
| `POST /api/threads/{thread_id}/messages` | Send a message, and get a stream of the progress of the agent |
| `POST /api/threads/{thread_id}/decisions` | Approve or reject a pending restart, and get a stream of the remaining steps. Approvers only |

You can use the sign-in endpoints without a session. All other endpoints return `401` if there is no valid session.
They return `403` if the role of the user does not permit the action.

The decision endpoint returns `409` if the approval ID is not for a pending approval in this conversation, or if
the request expired. The message endpoint returns `409` while the conversation has a pending approval, because the
graph waits for the decision. The two endpoints also return `409` with the code `run_active` while another run has
the [run lease](#recovery-after-a-crash).

Each error response has a JSON body with `code` and `message`. The codes for `409` are `not_pending` (decisions),
`approval_pending` (messages) and `run_active`. The app does these checks before it starts a stream.

### Stream events

The message and decision endpoints send server-sent events. Each event has a name and one line of JSON:

```text
event: tool_call
data: {"type":"tool_call","tool_call_id":"toolu_01","name":"get_service_status","args":{"service":"redis-cache"}}
```

| Event | Fields | When |
|---|---|---|
| `tool_call` | `tool_call_id`, `name`, `args` | The model calls a tool |
| `tool_result` | `tool_call_id`, `name`, `status` (`ok` or `error`), `result` | The tool is complete |
| `approval_required` | The same fields as `pending_approval` in [Get a conversation](#get-a-conversation) | The graph stops for an approval |
| `message` | `text` | The agent writes text for the user. This can occur more than one time in a run |
| `error` | `code`, `message` | The run stops because of an error |
| `done` | `status`: `finished`, `awaiting_approval` or `error` | The last event of each stream |

The `type` field contains the event name. Thus, an event and a saved item have the same JSON. All times are in UTC
in the ISO 8601 format. A client must ignore the events and fields that it does not know.

**Tool results.** The `result` field is an object, and its fields are different for each tool. If `status` is
`error`, the object contains only `message`.

| Tool | Fields of `result` |
|---|---|
| `search_runbooks` | `chunks`: a list with `file`, `heading` and `text`. The evidence panel shows this list |
| `get_service_status` | `service`, `status`, `checked_at`, `detail` (for example, a crash reason), `logs` (a list of recent lines), and `metrics`: a list with `name`, `value`, `unit` and `threshold`. If a metric is not available, `value` is `null` |
| `restart_service` | `approval_id`, `service`, `outcome`, `detail`, `decided_by` and `note`. The outcome is `succeeded`, `failed`, `cancelled`, `rejected`, `expired` or `refused` |

The outcome `refused` is for a request that the app [did not accept](#two-requests-for-one-service). It has no row
in the `restarts` table, so `approval_id`, `decided_by` and `note` are `null`. The `detail` field gives the reason.

Each tool returns two values: text for the model, and the `result` object for the web app. LangGraph saves the object
as the `artifact` of the tool message. Thus, it is also available after a page refresh.

**Errors.** The `message` field contains a fixed text for each code. The log contains the details of the error. The
stream never contains a stack trace, a prompt or a credential.

| Code | Meaning |
|---|---|
| `model_unavailable` | Claude did not answer, or refused the credentials |
| `step_limit` | The agent used the maximum number of steps |
| `message_not_added` | A saved run continued and stopped for an approval. The user must send the message again after the decision |
| `internal` | All other errors |

**Sequence.** A message that requests a restart gives two streams:

1. The message stream: `tool_call` and `tool_result` for each step, then the `tool_call` for `restart_service`,
   `approval_required`, and `done` with `awaiting_approval`.
2. The decision stream: the `tool_result` for `restart_service`, `message`, and `done` with `finished`. It does not
   send the `tool_call` again.

After a `tool_result` for `restart_service`, the web app gets `GET /api/services` again to update the service list.

**Full messages.** The app sends each message as one event, not as separate words. `ChatClaudeCLI` gives a full
reply, so the two providers have the same behavior.

**Heartbeats.** If there is no event for 15 seconds, the backend sends the comment line `: ping`. This keeps the
connection open. Clients ignore comment lines.

**If the browser disconnects.** The run continues, because it does not depend on the HTTP request. The app saves
each step in the checkpoint. A stream cannot start again from the middle. The web app gets `GET
/api/threads/{thread_id}` again, and replaces its list of items. If `run_active` is `true`, it repeats this
request every two seconds until the value is `false`. It does the same if a stream ends without a `done` event.

### Get a conversation

The web app calls `GET /api/threads/{thread_id}` when it opens a conversation that already exists:

- **Page refresh:** the app shows the conversation and the approval card again.
- **Slack link:** an approver opens the request from the incident channel.
- **Incident handover:** an approver opens the conversation of a different engineer.

```json
{
  "thread_id": "0b7c6f0e-5d0f-4c53-9a55-1f6f3a2f9d11",
  "owner": "sam@example.com",
  "created_at": "2026-01-15T09:12:03Z",
  "items": [
    { "type": "user_message", "user": "sam@example.com", "text": "Why is checkout-api slow?" },
    {
      "type": "tool_call",
      "tool_call_id": "toolu_01",
      "name": "search_runbooks",
      "args": { "query": "checkout-api slow" }
    },
    {
      "type": "tool_result",
      "tool_call_id": "toolu_01",
      "name": "search_runbooks",
      "status": "ok",
      "result": {
        "chunks": [{ "file": "redis-cache.md", "heading": "Evictions", "text": "If Redis evicts carts..." }]
      }
    },
    {
      "type": "tool_call",
      "tool_call_id": "toolu_02",
      "name": "restart_service",
      "args": { "service": "redis-cache", "reason": "Redis evicts carts because its memory is full", "runbook": "redis-cache.md" }
    }
  ],
  "run_active": false,
  "pending_approval": {
    "approval_id": "6a1d1c52-0c1e-4b0e-8f0b-7f3b1f0f2c77",
    "service": "redis-cache",
    "reason": "Redis evicts carts because its memory is full",
    "runbook": "redis-cache.md",
    "requested_by": "sam@example.com",
    "requested_at": "2026-01-15T09:12:41Z",
    "expires_at": "2026-01-15T09:42:41Z"
  }
}
```

| Field | Contents |
|---|---|
| `owner`, `created_at` | The values from the `conversations` table |
| `items` | The full conversation, with the oldest item first. The types are `user_message`, `tool_call`, `tool_result` and `message`. The last three have the same fields as the [stream events](#stream-events) with the same names. A `user_message` has `user` and `text` |
| `run_active` | `true` while the conversation has a [run lease](#recovery-after-a-crash), also if the lease expired and the run waits for recovery |
| `pending_approval` | The restart that waits for a decision, or `null`. A conversation has a maximum of one pending approval, so the agent must request restarts one at a time. The data comes from the `awaiting_approval` row in the [`restarts` table](#restart-requests) |

The evidence panel uses the runbook text in the `tool_result` items. Thus, the panel is also correct after a page
refresh.

| Status | Condition |
|---|---|
| `200` | The user is the owner or an approver |
| `401` | There is no valid session |
| `403` | The user is a viewer and is not the owner |
| `404` | The conversation does not exist |

The endpoint only reads data. It does not start or continue the agent. A viewer who is the owner also gets
`pending_approval`, but only an approver can send the decision.

The Slack link is `/threads/{thread_id}?approval={approval_id}` in the web app. If this ID is not the ID in
`pending_approval`, the web app shows the conversation and tells the user that the request is no longer pending.
It does not show an approval card for the old request. If there is a different pending request, the web app shows
the card for that request.

## Model provider layer

The chain, the workflow and the agents get their model from one factory, `chat_model()`. The factory reads the
configuration and returns a LangChain `BaseChatModel`. Thus, no other module knows which provider the app uses.

![Model provider layer: chat_model() reads LLM_PROVIDER and LLM_MODEL. It then returns ChatAnthropic for the Anthropic API or ChatClaudeCLI for claude -p.](diagrams/model-provider-layer.svg)

| | `claude-code` (default) | `anthropic` |
|---|---|---|
| Authentication | Claude subscription token | `ANTHROPIC_API_KEY` |
| Tool calls | Emulated with a JSON Schema | Native |
| Overhead | Starts a CLI process for each call | Sends a direct HTTP request |
| Recommended use | Local development without an API key | Deployed or shared use |

## Three levels of control

Three designs use the same runbooks and the same [search](#runbook-search). Each design gives the model more
freedom than the one before it.

| Design | What selects the next step | Recommended use |
|---|---|---|
| **RAG chain** | Nothing: there is one fixed sequence | Direct questions that need an answer with citations |
| **Corrective RAG workflow** | Code, which uses the relevance grade from the model | Vague questions that need a better search query |
| **Tool-calling agent** | The model, in limits that the code sets | Incidents that include more than one service |

The corrective RAG workflow gives a grade to the text that it retrieves. If the text is not relevant, the
workflow writes a new query and tries again. After two attempts, it tells the user that the answer is not in the
runbooks.

![Corrective RAG workflow: retrieve the text with the hybrid search, then grade its relevance. If the text is relevant, generate the answer. After the first failure, write a new query and try again. After the second failure, stop.](diagrams/corrective-rag.svg)

## Design decisions

### Models and agents

**One interface, two providers.** The callers use only `invoke`, `bind_tools` and `with_structured_output`. The
two providers support these methods. To change the provider, you change the configuration and not the code. If
the provider is unknown or the API key is missing, the program stops at startup. It does not stop during an
incident.

**A custom chat model for the Claude Code CLI.** `claude -p` accepts one prompt and cannot call Python tools in
the same process. `ChatClaudeCLI` writes the message history as a tagged transcript. It uses a JSON Schema to
make sure that each reply is a list of tool calls or a final answer. Thus, the CLI has the same interface as
`ChatAnthropic`.

**No service names in the prompts.** The service catalog gives the service names, metrics and thresholds. The
runbooks give the procedures. A different team can supply these two items and use the agent. The evaluation tests
this condition.

**Chunks from headings.** Each runbook section is a full procedure. For this reason, headings are better chunk
limits than a fixed length. Each chunk keeps the name of its source file for citations. Each chunk also starts
with the path of its headings, for example `redis-cache > Memory full`. Thus, a search for the service name finds
the section. This line does not count towards the maximum chunk size.

**Hybrid search, not only vectors.** During an incident, engineers paste exact text, such as an error code, a pod
status or a service name. They also describe symptoms in their own words. BM25 is good for the first type of query,
and vectors are good for the second type. The cost is one more small library and one more index.

**Ranks, not scores.** A cosine distance and a BM25 score have different scales, so you cannot add them. Reciprocal
rank fusion uses only the position of each chunk in the two lists. It needs no training data and no model call. Its
score does not show if a chunk is relevant, because there is always a best chunk. For this reason, the corrective RAG
workflow asks the model for a relevance grade.

**BM25 in memory, not in a search server.** The runbook collections are small, so the backend can build the BM25 index
each time that it starts. It reads the chunks from Chroma. Thus, the two indexes always contain the same chunks. A
search server such as Elasticsearch is one more service to operate.

**A manual graph and a prebuilt graph.** The project has two versions of the agent. One version is an explicit
`StateGraph`, which shows each transition. The other version uses `create_agent` from LangChain. It is shorter,
and it moves the approval from the tool to reusable middleware.

### Approvals and restarts

**Approval in code, not in the prompt.** The restart tool calls `interrupt()` before it makes a change. The graph
saves its state and stops until the engineer responds. Thus, a model that ignores its instructions cannot
restart a service without approval.

**One approval for one request.** Each pending restart has its own ID, and each decision must include this ID.
The API rejects a decision if it is too old, is a duplicate, or is for a different restart. Thus, a double click
or an old browser tab cannot approve the wrong action.

**Only a repeatable write before the interrupt.** When LangGraph resumes an interrupted node, it starts again from
the first line of the node. A change before `interrupt()` would thus occur two times. The only change before
`interrupt()` is the [request record](#restart-requests). Its ID is always the same, so a second write has no
effect. The restart itself occurs only after the approval.

**One active request for one service.** If two approvers approve the same restart in two conversations, the service
restarts two times. The second restart can interrupt a service that becomes healthy. For this reason, the database
refuses the second request. A shared approval was the alternative, but each approval is for one request in one
conversation.

**The decision comes from the database, not from the resume value.** The tool reads the decision from the
`restarts` row. Thus, a resume without a recorded approval cannot restart a service. The approval is also not lost
if the backend stops between the decision and the resume.

**A second status check before the restart.** Conditions can change while a restart waits for approval. The app
reads the status again after the approval. If the service is healthy again, the app cancels the restart.

**Safe restart attempts.** A database transaction cannot include a call to Kubernetes. For this reason, the approval
first changes the restart to `pending`. The app records the outcome after the restart. To start the rollout, the app
writes the approval ID to a pod template annotation. If the backend crashes and tries again, the annotation
already has this value. Kubernetes then does not start a second rollout. Refer to
[Recovery after a crash](#recovery-after-a-crash).

### Sign-in and sessions

**Sign-in in the app, not at the load balancer.** The access rules are then the same on a laptop, on `kind` and
on EKS. The backend also knows who makes each request. You can use any OpenID Connect provider.

**No tokens in the browser.** The backend completes the sign-in with the authorization code flow and PKCE. The
browser gets only a session cookie with the `HttpOnly`, `Secure` and `SameSite=Lax` attributes. PostgreSQL
contains the sessions, so all replicas accept them and you can revoke them. A session expires after eight hours.

**The approver comes from the session.** The backend records the user who is signed in and made the decision. It
never uses a name or a role from the request body or from the model.

### State, events and monitoring

**Save first, then notify.** The app saves a decision and its Slack notification in the same transaction. A
background sender in the backend then posts the notification. If Slack is not available, the restart continues
and the sender tries again. If the backend stops immediately after it posts a message, the message can occur two
times. A duplicate message is better than a lost message.

**Server-sent events, not WebSockets.** Progress goes only from the server to the browser. Messages and decisions
are usual `POST` requests. The frontend reads the streams with `fetch`, because `EventSource` in the browser
supports only `GET`.

**State in PostgreSQL, not in the containers.** A container can stop at any time, also while a restart waits for
approval. PostgreSQL keeps the checkpoints and the restart requests. Thus, the approval is still there when a new
container starts. Any backend replica can continue the conversation.

**Missing data is not good news.** If the app cannot connect to Prometheus or the Kubernetes API, it reports the
service as `unknown`. It never reports the service as healthy.

**The same Prometheus configuration locally and on EKS.** Prometheus operates in the cluster in the two
environments. Thus, the cloud uses the same queries and health thresholds that you tested on `kind`.

## Safety model

| Risk | Control | Enforced by |
|---|---|---|
| A restart without approval | The graph stops at `interrupt()`. The tool restarts a service only if the `restarts` row has an approval | Code |
| Approval of the wrong restart | Each decision must agree with a pending approval ID | Code |
| The same restart occurs two times | The approval ID is unique in the `restarts` table and in the pod template annotation | Database and Kubernetes |
| Two conversations restart the same service | A partial unique index permits one active request for each service | Database |
| A restart that uses old information | The app reads the status again after the approval. It does not start a restart if the approval is more than 10 minutes old | Code |
| An approval of an old request | The request expires after 30 minutes. The server then refuses the decision | Code and database |
| A restart that stays `pending` after a crash | A run lease that expired. A backend replica then continues the conversation | Code and database |
| Changes to other workloads | The service account can change only the specified demo Deployments | Kubernetes RBAC |
| Approval by a person without permission | The server examines the approver role for each decision | Code |
| A forged request from a different website | The cookie has the `SameSite` attribute, and the app examines the `Origin` header of each `POST` | Browser and code |
| A user reads the conversation of a different person | The app examines the owner of the thread for each request | Code |
| Model text that notifies all the Slack channel | The app escapes special characters, so mentions such as `@channel` have no effect | Code |
| Endless loops | The workflow has a retry limit. The agents have limits for steps or model calls | Code |
| An unknown service name | The tool returns the valid names, so the model can correct its error | Code |
| Invented procedures | The prompt tells the model to answer only from runbooks and to cite the file | Prompt |
| A restart that the runbook does not recommend | The prompt tells the model to obey the runbook exactly | Prompt |

Kubernetes does not have a separate permission for a restart. A rolling restart must have the `patch` permission
on the Deployment. This permission also lets the app make other changes. For this reason, the backend sends only
the restart annotation.

A control in a prompt can fail. For this reason, the engineer makes the final decision on each restart.

## Project layout

The repository has one folder for each main part: `backend/`, `frontend/` and `infra/`. This is the target
layout. Create each folder when a [milestone](milestones.md) uses it.

```text
backend/
├── pyproject.toml          # Python dependencies
├── Dockerfile              # backend image, including the runbook index
├── src/oncall_copilot/
│   ├── api/                # FastAPI endpoints, event streaming, sign-in, sessions and role checks
│   ├── agent/              # agent with an approval gate, the create_agent version, and the tools
│   ├── rag/                # ingestion, hybrid search, RAG chain and corrective RAG workflow
│   ├── llm/                # chat_model() factory and ChatClaudeCLI
│   ├── providers/          # InfrastructureProvider: simulated and Kubernetes versions
│   ├── notifications/      # outbox sender and Slack messages
│   ├── db/                 # service catalog and restart records
│   ├── runbooks/           # Markdown runbooks
│   └── config.py           # settings from environment variables
├── migrations/             # Alembic migrations and sample services
├── evals/
│   ├── cases/              # eval set, one folder per runbook collection
│   ├── runbooks/           # public runbooks, with their licenses and source commits
│   ├── run.py              # runner and approval responses
│   ├── scorers.py          # code checks and LLM judge
│   └── reports/            # generated, not committed
└── tests/                  # unit tests

frontend/
├── src/
│   ├── components/         # sign-in, service list, chat, approval card, evidence panel
│   ├── api.ts              # requests and event-stream parsing
│   └── App.tsx
├── Dockerfile              # builds the React app and serves it with nginx
├── nginx.conf              # serves the app and forwards /api to the backend
├── package.json
└── vite.config.ts

infra/
├── terraform/              # AWS resources
├── helm/                   # chart with values for kind and EKS, including RBAC
└── keycloak/               # local realm with demo users and groups

demo/                       # checkout-api, payments-worker, Redis and fault scripts
docs/                       # design, evaluation, deployment, milestones and diagrams
.github/workflows/          # unit tests and retrieval evaluation on each pull request
docker-compose.yml          # frontend, backend, migrations, PostgreSQL and Keycloak
Makefile                    # evaluation, cluster, deployment and fault commands
.env.example                # configuration template
```

These are the reasons for this layout:

- **Separate builds:** The backend and the frontend each have their own dependencies, Dockerfile and build
  context. Thus, an image build does not include the full repository.
- **One location for infrastructure:** `infra/` contains the Terraform, Helm and Keycloak files. The Python code
  for `InfrastructureProvider` is in `providers/`, so the two names are different.
- **Evaluation in the backend:** The runner calls the agent graph directly. For this reason, it uses the same
  Python environment as the backend.
