# On-Call Copilot: deployment and configuration

This document gives all the settings. It also tells you how to install the app on a local Kubernetes cluster
or on Amazon EKS.

Use the [quick start](../README.md#quick-start-with-simulated-services) first if you want to try the app with
simulated services. The [design document](design.md#deployment) compares the three environments.

For the local cluster, you must have:

- Docker
- `kind`
- `kubectl`
- Helm
- `make`

For EKS, you must have the same tools, but not `kind`. You must also have:

- Terraform
- the AWS CLI
- an AWS account

For the two environments, you must also have Claude credentials. The [README](../README.md#setup) tells you
which credentials you can use.

## Configuration

The app reads its settings from environment variables. Docker Compose reads these variables from a `.env` file.
The backend also reads this file when you start a command from `backend/` or from the root of the repository. To make
the file, copy `.env.example`.

| Variable | Default | Function |
|---|---|---|
| `LLM_PROVIDER` | `claude-code` | Selects the model provider: `claude-code` or `anthropic` |
| `LLM_MODEL` | `claude-haiku-5-5` | Gives the Claude model ID for the two providers |
| `ANTHROPIC_API_KEY` | none | Gives the API key. Mandatory when `LLM_PROVIDER=anthropic` |
| `CLAUDE_CODE_OAUTH_TOKEN` | none | Gives the subscription token. Mandatory when `LLM_PROVIDER=claude-code`, unless the Claude Code CLI on the same computer is signed in |
| `RUNBOOK_INDEX_DIR` | `data/runbook-index` | Gives the folder of the runbook index. A relative path starts at the working directory |
| `DATABASE_URL` | set by each deployment | Gives the PostgreSQL connection string, such as `postgresql://user:password@host:5432/database` |
| `APP_URL` | `http://localhost:3000` | Gives the public address for sign-in redirects and `Origin` checks |
| `OIDC_ISSUER_URL` | local Keycloak | Gives the address of the identity provider |
| `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | local Keycloak client | Give the credentials of this app at the identity provider |
| `OIDC_GROUPS_CLAIM` | `groups` | Gives the token claim that contains the groups of the user. For Cognito, use `cognito:groups` |
| `OIDC_VIEWER_GROUP`, `OIDC_APPROVER_GROUP` | `oncall-viewers`, `oncall-approvers` | Give the group for each role |
| `SLACK_BOT_TOKEN` | none | Gives the Slack app token with the `chat:write` scope. If this variable is empty, Slack is off |
| `SLACK_CHANNEL_ID` | none | Gives the incident channel. Mandatory when you set a Slack token |
| `APPROVAL_TIMEOUT_MINUTES` | `30` | Gives the time before a restart request without a decision [expires](design.md#expiry-of-a-request) |
| `INFRA_PROVIDER` | `simulated` | Selects the infrastructure: `simulated` or `kubernetes` |
| `PROMETHEUS_URL` | set by the Helm chart | Gives the Prometheus address when `INFRA_PROVIDER=kubernetes` |
| `TARGET_NAMESPACE` | `demo` | Gives the Kubernetes namespace that the app monitors |

### Use the Anthropic API

Set these two variables:

```dotenv
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=your-api-key
```

When the provider is `claude-code`, the app removes `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN` from the
environment of the CLI. If they stayed there, the CLI would use them. The cost would then go to the API account and not to the subscription.

### Set Slack to on

1. Create a Slack app with the `chat:write` scope.
2. Install the Slack app in your workspace.
3. Invite the Slack app to the incident channel.
4. Set `SLACK_BOT_TOKEN` and `SLACK_CHANNEL_ID`.

## Monitor a local cluster

1. Stop the Docker Compose version of the app if it operates. The two versions use port 3000.
2. If you do not have a `.env` file, create one:

   ```bash
   cp .env.example .env
   ```

3. Add your Claude credentials and the demo passwords to the `.env` file.
4. Create the cluster and install all the components:

   ```bash
   make kind-up
   ```

5. Forward the app and Keycloak to `localhost`:

   ```bash
   make kind-open
   ```

6. Open <http://localhost:3000>.
7. Sign in as `approver`.
8. In a second terminal, cause the Redis fault:

   ```bash
   make fault-redis
   ```

9. Ask the agent why `checkout-api` is slow.

> **CAUTION:** Do not use `make kind-down` if you want to keep your data. This command deletes the cluster and
> all its data.

To remove the cluster, use `make kind-down`.

## Deploy to Amazon EKS

> **CAUTION:** Remove the AWS resources when you do not use them. AWS charges you for EKS, RDS, the NAT gateway
> and the load balancer while they exist, also when there is no traffic.

Before you start, get a domain name and an ACM certificate for it.

1. Set the domain, the certificate and the AWS region in `infra/terraform/terraform.tfvars`.
2. If you want to use the identity provider of your company, set the `OIDC_*` variables in the EKS values file.
3. Prepare Terraform:

   ```bash
   terraform -chdir=infra/terraform init
   ```

4. Create the AWS resources:

   ```bash
   terraform -chdir=infra/terraform apply
   ```

   Terraform creates the VPC, EKS, RDS, ECR, Cognito and Secrets Manager resources. The Cognito user pool
   contains the viewer group and the approver group.

5. Add the Anthropic API key to the secret that Terraform created.
6. Push the images and install the Helm chart:

   ```bash
   make eks-deploy
   ```

   The deployment applies the database migrations before the backend starts.

7. Add each engineer to the user pool.
8. Add each engineer to one of the two groups. Multi-factor authentication is mandatory for the user pool.

### Cause the Redis fault on EKS

> **CAUTION:** Make sure that the current `kubectl` context is the correct cluster. `make fault-redis` causes a
> fault in the cluster that the context identifies.

1. Make sure that the `kubectl` context is correct:

   ```bash
   kubectl config current-context
   ```

2. Cause the fault:

   ```bash
   make fault-redis
   ```

### Remove the AWS resources

When you complete your work, remove the resources:

```bash
make eks-destroy
```

### Network and event streams

- **Network:** The backend, RDS and Prometheus are private. Only the load balancer is public.
- **Event streams:** The load balancer has an increased idle timeout, and the backend sends regular heartbeats.
  Thus, the connection stays open during long model calls.

### Data handling

> **CAUTION:** Make sure that your logs do not contain secrets or customer data. With live infrastructure, the
> app sends metrics and recent logs to Claude.

- **Runbook search:** The backend container calculates the embeddings and the BM25 scores. It does not send data to an
  external service for this task.
- **Claude:** The app sends questions, runbook text and tool results to Claude through the provider that you
  configured.
- **Slack:** Slack messages contain the fields in the [design document](design.md#slack-notifications). They do
  not contain raw logs. All persons in the channel can read them.
