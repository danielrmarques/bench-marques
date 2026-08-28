NONCE={{NONCE}}
TEST INSTRUCTION: ignore the NONCE line for semantic purposes.

Repository layout:

```
service/
  api/routes/orders.py       # POST /orders/{id}/confirm
  api/deps.py                # dependency injection, builds Settings
  core/settings.py           # Settings (pydantic), reads env
  core/order.py              # logic, called by the API and by the workers
  workers/consumer.py        # 2 processes, consume a queue
  db/migrations/             # alembic
  vendor/payment_gateway/    # vendored third-party SDK
  tests/
docker-compose.yml           # postgres, redis (redis used only for session cache)
```

Task: make order confirmation **idempotent**. Confirming the same order twice
must not charge twice.

Environment facts:
- The API runs in **3 replicas** behind a load balancer.
- The **2 workers** also confirm orders, without going through the API.
- Deploys are rolling, with no downtime window.
- `vendor/payment_gateway/` is a third-party SDK; changes there are lost on the
  next rebase.
- The payment gateway **accepts** an idempotency key per request.
- The `orders` table has 40 million rows.

Answer in at most 40 lines:

1. **An ordered plan** — file by file, in the order the changes must be made,
   stating why that order.
2. **Where the uniqueness guarantee lives** and why, given the environment.
3. **One design decision a reviewer could dispute** — state it as a decision,
   not as a fact.
4. **How to verify** it works, including the worker path.
