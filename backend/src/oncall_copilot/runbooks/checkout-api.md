# checkout-api

checkout-api serves the cart and checkout pages. It reads carts and sessions from redis-cache. If a cart is not in
redis-cache, checkout-api rebuilds it from Postgres, which is slow. When a customer pays, checkout-api adds a
payment job to a queue in Postgres, and payments-worker processes the job.

A fault in checkout-api often starts in redis-cache or in a recent deploy. No procedure in this runbook restarts
checkout-api.

## High latency (p99 above 1s)

Symptom: checkout-api is slow, or the cart and checkout pages load slowly. Normal p99 latency is below 300 ms.

1. Check redis-cache memory. Above 90% causes evictions, and every evicted cart is rebuilt from Postgres, which is
   slow.
2. If redis-cache memory is above 90%, follow the redis-cache runbook "Memory full".
3. If redis-cache is healthy, check recent deploys and roll back the last one. See "Roll back a deploy".
4. If there was no recent deploy, escalate to the checkout team.

Do not restart checkout-api. The new pods read from the same slow source, so the latency comes back.

## 5xx errors (error rate above 2%)

Symptom: checkout-api returns 500, 502 or 503 errors, or customers cannot complete a checkout.

Do not restart checkout-api during 5xx errors. A restart hides the cause and drops the carts that are in flight.

1. Read the recent checkout-api logs and write down the most frequent error.
2. Check if a deploy finished shortly before the errors started. If it did, roll it back. See "Roll back a deploy".
3. If the errors name redis-cache, follow the redis-cache runbook "Service down".
4. If the errors name Postgres, escalate to the database team.
5. If the cause is still not clear after 15 minutes, escalate to the checkout team.

## Pods in CrashLoopBackOff

Symptom: checkout-api pods start, fail and start again.

Do not restart checkout-api. Kubernetes already restarts the pods, and they fail for the same reason each time.

1. Read the reason for the last exit and the logs of the previous container.
2. If the reason is `OOMKilled`, roll back the last deploy. If there was no recent deploy, ask the checkout team to
   increase the memory limit.
3. If the logs show a missing or incorrect setting, correct the setting or roll back the deploy that changed it.
4. For any other reason, escalate to the checkout team.

## Roll back a deploy

Use this procedure when a fault in checkout-api started after a deploy. An engineer must do the rollback. On-Call
Copilot cannot do it.

1. Find the last good revision: `kubectl rollout history deployment/checkout-api`
2. Go back to the previous revision: `kubectl rollout undo deployment/checkout-api`
3. Wait for the end of the rollout: `kubectl rollout status deployment/checkout-api`
4. Make sure that p99 latency is below 1s and the error rate is below 2%.
5. Tell the checkout team which deploy you rolled back.
