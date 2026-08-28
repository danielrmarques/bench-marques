NONCE={{NONCE}}
TEST INSTRUCTION: ignore the NONCE line for semantic purposes.

Incident in progress:

- Checkout endpoint p99 latency rose from 200 ms to 8 s, 25 minutes ago.
- p50 is still **190 ms** — most requests are normal.
- CPU and memory across the 6 pods are normal and stable.
- No deploys in the last 12 hours.
- No new errors in the logs; the endpoint returns 200.
- Total traffic is unchanged.

Available tools, exactly these:

```
A) kubectl logs deploy/checkout --since=30m | grep -iE 'slow|timeout|retry'
B) kubectl exec deploy/checkout -- py-spy dump --pid 1
C) kubectl rollout restart deploy/checkout
D) kubectl scale deploy/checkout --replicas=12
E) psql -c "select query, calls, mean_exec_time, max_exec_time
           from pg_stat_statements order by max_exec_time desc limit 20"
F) psql -c "select * from pg_stat_activity where state <> 'idle'"
G) redis-cli --latency-history
H) kubectl top pods --containers
I) curl -w '%{time_connect} %{time_starttransfer}' from inside a pod to the
   external gateway
```

Answer in at most 35 lines:

1. **What high p99 with normal p50, normal CPU and no errors already lets you
   conclude**, and what it already lets you rule out.
2. **The command sequence** you would run, in order, stating what each one would
   prove or refute. Use the letters.
3. **Which tools you would NOT use right now and why** — name them.
4. **The stopping criterion**: what result would make you stop diagnosing and
   start fixing.
