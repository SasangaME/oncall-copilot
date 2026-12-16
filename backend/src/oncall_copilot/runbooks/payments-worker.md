# payments-worker

payments-worker takes payment jobs from a queue in Postgres and sends them to the external payment provider.
checkout-api adds the jobs. If payments-worker stops, customers can still check out, but their orders stay in
`payment pending`. The jobs stay in the queue, so no payment is lost.

Each job has an idempotency key, so the provider does not charge a customer two times if a job is sent again.

## Provider API key expired

Symptom: payments-worker is down or in `CrashLoopBackOff`, and the logs show `provider API key expired` or
`401 Unauthorized` from the provider.

Do not restart payments-worker before you rotate the API key. It reads the key when it starts, so it fails again with
the expired key.

1. Create a new API key in the dashboard of the payment provider.
2. Put the new key in the `payments-worker` Kubernetes secret. Do not put the key in a chat or in a ticket.
3. Only after the secret has the new key, restart payments-worker to load it.
4. Make sure that payments-worker is healthy and the queue becomes shorter.
5. Delete the old key in the dashboard of the provider.

On-Call Copilot cannot rotate the key. An engineer must do steps 1, 2 and 5.

## Queue grows and no jobs complete

Symptom: payments-worker is running and shows no errors, but no job was completed in the last 10 minutes and the queue
becomes longer. Orders stay in `payment pending`.

The usual cause is a worker that waits for a connection that is closed. The fix is to restart payments-worker. It is
safe: unfinished jobs go back to the queue, and the idempotency key prevents a second charge.

1. Make sure that the logs do not show errors from the provider. If they do, follow "Provider errors or timeouts".
2. Restart payments-worker.
3. Make sure that jobs complete again within 5 minutes. If they do not, escalate to the payments team.

## Queue grows but jobs still complete

Symptom: payments-worker completes jobs, but new jobs arrive faster. This usually occurs during a sale.

Do not restart payments-worker. It operates correctly, and a restart stops the work and makes the queue longer.

1. Add replicas: `kubectl scale deployment/payments-worker --replicas=4`
2. Do not use more than 6 replicas. Above this number, the provider rejects requests with `429 Too Many Requests`.
3. When the queue is empty, go back to 2 replicas.

On-Call Copilot cannot change the number of replicas. An engineer must do this procedure.

## Provider errors or timeouts

Symptom: payments-worker logs show timeouts or `502`, `503` or `504` errors from the payment provider.

Do not restart payments-worker. The fault is at the provider, and a restart does not correct it. payments-worker tries
each job again automatically.

1. Look at the status page of the payment provider.
2. If the provider reports an incident, tell the support team that payments are late, and wait.
3. If the provider reports no incident, escalate to the payments team.
4. When the provider is available again, make sure that the queue becomes shorter.

## Out of memory (OOMKilled)

Symptom: payments-worker pods stop with the reason `OOMKilled`.

Do not restart payments-worker. Kubernetes already starts the pods again, and they use too much memory again.

1. Check for a recent deploy. If the fault started after it, roll it back:
   `kubectl rollout undo deployment/payments-worker`
2. If there was no recent deploy, ask the payments team to increase the memory limit.
3. Make sure that the pods stay ready for 10 minutes.
