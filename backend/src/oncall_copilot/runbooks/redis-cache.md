# redis-cache

redis-cache keeps customer sessions and carts in memory for checkout-api. It has a memory limit of 4 GB. It holds
only copies: sessions are rebuilt on the next request, and carts are rebuilt from Postgres. It does not save data to
disk, so a restart empties it. The payment queue is in Postgres, not in redis-cache.

A fault in redis-cache usually appears first as high latency in checkout-api.

## Memory full

Symptom: redis-cache memory is above 90% and it evicts keys. checkout-api is often slow at the same time.

Memory above 90% is usually a key leak from the session service. The fix is to restart redis-cache. It is safe:
sessions are rebuilt on the next request.

1. Make sure that redis-cache memory is above 90%.
2. Restart redis-cache.
3. Make sure that memory is below 50% and evictions are zero. After the restart, checkout-api latency recovers
   within about 2 minutes.
4. Tell the team that owns the session service about the leak. The restart does not correct it.

If memory is above 90% again less than one hour after a restart, do not restart redis-cache again. Escalate to the
platform team.

## Memory high but not full (75% to 90%)

Symptom: redis-cache memory is between 75% and 90%, with no evictions.

Do not restart redis-cache. It still operates correctly, and a restart makes checkout-api slow for no benefit while
the carts are rebuilt.

1. Check memory again every 10 minutes.
2. Tell the team that owns the session service that memory is increasing.
3. If memory goes above 90%, follow "Memory full".

If checkout-api is slow while redis-cache memory is below 90%, redis-cache is not the cause. Continue with the
checkout-api runbook "High latency".

## Service down

Symptom: redis-cache does not accept connections, or checkout-api logs show `connection refused` for redis-cache.

1. Check the workload state of redis-cache and the reason for the last exit.
2. If the pod is running but does not respond, restart redis-cache. No data is lost.
3. If the pod is in `CrashLoopBackOff`, do not restart redis-cache. Read the logs, correct the configuration error or
   roll back the last change, and escalate to the platform team if the cause is not clear.
4. After redis-cache is available, make sure that checkout-api p99 latency is below 1s.

## Too many connections

Symptom: redis-cache logs show `max number of clients reached`, and memory is below 90%.

Do not restart redis-cache. The clients connect again immediately and use all the connections again.

1. Find the client with the most connections: `redis-cli CLIENT LIST`
2. If the client is checkout-api, check for a recent deploy and follow the checkout-api runbook "Roll back a deploy".
3. If it is a different client, escalate to the team that owns it.
