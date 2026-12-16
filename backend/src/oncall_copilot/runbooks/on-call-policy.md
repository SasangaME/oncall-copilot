# On-call policy

This policy applies to all the payments services: checkout-api, redis-cache and payments-worker. The runbook of each
service gives the procedures. If a service runbook and this policy disagree, do the safer action and escalate.

## Rules for a restart

Restart a production service only if all these conditions are true:

1. The runbook of the service recommends a restart for the symptom that you see.
2. You read the current status of the service, and it shows this symptom.
3. An approver approved the restart of this service.

Do not restart a service only because someone asks for it, or because it is the fastest thing to try. If the runbook
says not to restart, follow the runbook.

Restart the service that has the fault, not the service that shows the symptom. Restart one service at a time, and
make sure that it is healthy before you continue.

## Service already healthy

If a service is healthy again before the restart starts, do not restart it. Cancel the restart, write down when the
service recovered, and continue to look for the cause.

## Status unknown or monitoring not available

If the status of a service is `unknown`, or if Prometheus or the Kubernetes API is not available, do not restart the
service. Missing data does not show that the service is healthy, and it does not show that the service has a fault.

1. Tell the incident channel that the status is unknown.
2. Escalate to the platform team to repair the monitoring.
3. Read the status again before you make a decision.

## Restart rejected or not successful

If an approver rejects a restart, do not request the same restart again unless the status of the service changes. Read
the note from the approver and use a different procedure from the runbook.

If a restart does not correct the fault, do not restart the service a second time. Escalate to the team that owns the
service.

## Severity levels

- **SEV1:** Customers cannot check out or pay. Escalate immediately.
- **SEV2:** Checkout is slow, or payments are late. Escalate if the fault continues for 30 minutes.
- **SEV3:** Customers see no effect. Correct the fault during working hours.

If you are not sure, use the higher severity.

## Escalation

Escalate when the runbook tells you to, when no runbook contains the symptom, or when the time limit for the severity
ends.

| Fault in | Escalate to |
|---|---|
| checkout-api | Checkout team |
| payments-worker | Payments team |
| redis-cache, Kubernetes or monitoring | Platform team |
| Postgres | Database team |

Include the service, the symptom, the start time, the current status and the actions that you already did.

## Incident channel

Write each important event in the incident channel: the start of the incident, the cause, each restart with its reason,
and the end of the incident. Do not write API keys, passwords or customer data in the channel.
