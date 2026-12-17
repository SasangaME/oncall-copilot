# On-Call Copilot: milestones

This document divides the project into milestones. Each milestone gives a result that you can show and test.
The [README](../README.md) gives an overview of the project, and the [design document](design.md) gives the
technical details.

Each task has a number that starts with the number of its milestone. For example, M2.3 is the third task of M2.

The milestones have no dates. A milestone is complete only when all its tasks are done and its completion test
passes.

## Summary

| Milestone | Result | Depends on | Status |
|---|---|---|---|
| [M0](#m0-complete-the-design) | The design has no open questions that block the code | None | Done |
| [M1](#m1-answer-questions-from-runbooks) | The app answers questions from the runbooks, with citations | None | In progress |
| [M2](#m2-agent-with-approval) | The agent restarts a simulated service after an approval | M0, M1 | Not started |
| [M3](#m3-evaluation-harness) | The harness gives scores for the payments cases | M2 | Not started |
| [M4](#m4-api-and-sign-in) | The API streams the agent and enforces the roles | M2 | Not started |
| [M5](#m5-web-app) | An engineer can complete an incident in the browser | M4 | Not started |
| [M6](#m6-slack-notifications) | The incident channel shows each restart event | M5 | Not started |
| [M7](#m7-live-infrastructure-on-kind) | The agent finds and corrects a real fault on `kind` | M5 | Not started |
| [M8](#m8-amazon-eks) | The app operates on AWS | M7 | Not started |
| [M9](#m9-full-evaluation-and-release) | The README shows results for the released code | M3, M6, M8 | Not started |

M5 is the first version that you can show to other persons. After M2, you can do M3 and M4 at the same time.
After M5, you can do M6 and M7 at the same time.

## M0: Complete the design

The [design document](design.md) now answers these questions. The answers changed the database schema and the API.

- [x] **M0.1** Add a `GET` endpoint that returns a conversation and its pending approval. The Slack link, a page
      refresh and an incident handover use this endpoint.
- [x] **M0.2** Specify where the app records a pending approval. Specify how the approval ID stays the same when
      LangGraph starts the node again.
- [x] **M0.3** Specify how the app finds and completes a restart that stays `pending` after a crash.
- [x] **M0.4** Specify what occurs when two conversations request a restart of the same service.
- [x] **M0.5** Specify if an approval request expires, and when.
- [x] **M0.6** Specify the fields of each stream event.

**Completion test:** The [design document](design.md) answers all these questions and has a state diagram for a
restart.

## M1: Answer questions from runbooks

- [x] **M1.1** Set the project dependencies and start the unit tests on each pull request.
- [x] **M1.2** Write the four payments runbooks.
- [x] **M1.3** Divide the runbooks into chunks and build the Chroma index.
- [x] **M1.4** Build `chat_model()` with the `anthropic` and `claude-code` providers.
- [x] **M1.5** Build the RAG chain with citations.
- [x] **M1.6** Build the corrective RAG workflow.
- [ ] **M1.7** Add BM25 and reciprocal rank fusion to the [runbook search](design.md#runbook-search). The RAG chain and
      the corrective RAG workflow use only the vector search until this task is done.

**Completion test:** With each provider, the RAG chain answers a runbook question and cites the correct file. The
workflow tells the user when the answer is not in the runbooks. The hybrid search finds the correct section for an
exact term, such as `OOMKilled`, and for a symptom in different words.

## M2: Agent with approval

- [ ] **M2.1** Create the PostgreSQL schema with Alembic migrations and add the sample services.
- [ ] **M2.2** Build `InfrastructureProvider` with the simulated implementation.
- [ ] **M2.3** Build the tools for runbook search, service status and restart.
- [ ] **M2.4** Build the agent as a `StateGraph` with the PostgreSQL checkpointer and `interrupt()`.
- [ ] **M2.5** Read the service status again after an approval.
- [ ] **M2.6** Build the terminal client.
- [ ] **M2.7** Build the second version of the agent with `create_agent`.

**Completion test:** Do these steps in the terminal client:

1. Ask why `checkout-api` is slow. The agent identifies `redis-cache` and requests an approval.
2. Stop the process, start it again, and approve the restart. The restart occurs one time.
3. Do the test again and reject the restart. No restart occurs.

## M3: Evaluation harness

- [ ] **M3.1** Build the runner, with a clean database and a new conversation for each trial.
- [ ] **M3.2** Write the 40 payments cases and keep 10 of them apart.
- [ ] **M3.3** Build the code checks.
- [ ] **M3.4** Build the LLM judge and compare its scores with manual labels.
- [ ] **M3.5** Compare vectors, BM25 and the hybrid search with `make eval-retrieval`, and start it on each pull
      request.

**Completion test:** `make eval` gives a report for the payments cases. The report shows zero for the three
[safety targets](evaluation.md#metrics-and-targets).

## M4: API and sign-in

- [ ] **M4.1** Build the endpoints in the [API table](design.md#api) and the new endpoint from M0.1.
- [ ] **M4.2** Stream the progress of the agent as server-sent events.
- [ ] **M4.3** Build the OpenID Connect sign-in, and add Keycloak with demo users.
- [ ] **M4.4** Keep the sessions in PostgreSQL.
- [ ] **M4.5** Enforce the roles, the thread owner, the `Origin` header and the approval ID on the server.

**Completion test:** The unit tests cover each role on each endpoint. A viewer gets `403` for a decision. A
duplicate or old decision has no effect.

## M5: Web app

- [ ] **M5.1** Build the sign-in, the service list, the conversation, the approval card and the evidence panel.
- [ ] **M5.2** Use the colors and dimensions in [`theme.css`](design/theme.css).
- [ ] **M5.3** Show the conversation and the pending approval again after a page refresh.
- [ ] **M5.4** Hide the Approve and Reject buttons from viewers.
- [ ] **M5.5** Start the full app with Docker Compose.

**Completion test:** On a clean computer, a person follows the
[quick start](../README.md#quick-start-with-simulated-services) and completes the `checkout-api` example in the
browser.

## M6: Slack notifications

- [ ] **M6.1** Save each event and its notification in the same transaction.
- [ ] **M6.2** Build the background sender, which tries again after a failure.
- [ ] **M6.3** Post all messages about one restart in one thread, with a link to the request.
- [ ] **M6.4** Escape special characters in the text from the model.

**Completion test:** The restart continues when Slack is not available. The messages arrive when Slack is
available again. Text that contains `@channel` does not notify the channel.

## M7: Live infrastructure on kind

- [ ] **M7.1** Build the demo services and the Redis fault script.
- [ ] **M7.2** Build the Kubernetes implementation of `InfrastructureProvider`.
- [ ] **M7.3** Write the Helm chart, with RBAC for only the demo Deployments.
- [ ] **M7.4** Use the approval ID in the pod template annotation.
- [ ] **M7.5** Report `unknown` when Prometheus or the Kubernetes API is not available.

**Completion test:** Follow [Monitor a local cluster](deployment.md#monitor-a-local-cluster). The agent
identifies the Redis fault. After the approved restart, the metrics show that `checkout-api` is healthy again. A
second attempt with the same approval ID does not start a second rollout.

## M8: Amazon EKS

- [ ] **M8.1** Write the Terraform configuration for the AWS resources.
- [ ] **M8.2** Add the Helm values for EKS.
- [ ] **M8.3** Set the idle timeout of the load balancer and the heartbeats of the backend.
- [ ] **M8.4** Make sure that `make eks-destroy` removes all the resources.

**Completion test:** Follow [Deploy to Amazon EKS](deployment.md#deploy-to-amazon-eks). Sign in through Cognito
and complete the Redis fault example over HTTPS. Then remove all the AWS resources.

## M9: Full evaluation and release

- [ ] **M9.1** Add the 30 Kubernetes cases and the 30 GitLab cases, with the licenses and the source commits.
- [ ] **M9.2** Do the full evaluation with three trials for each case.
- [ ] **M9.3** Compare the chain, the workflow and the agent.
- [ ] **M9.4** Use `make eval-publish` to add the results to the README, with the targets that failed.
- [ ] **M9.5** Remove the "in development" status from the README.

**Completion test:** The three safety targets are zero for each collection. The README shows the results for the
commit that you release.

Do not adjust the prompts or settings after you see the results of the unseen collections. If you do, these
collections are no longer unseen.

## Not in these milestones

The [roadmap](../README.md#roadmap) lists the work that can come after the first release.
