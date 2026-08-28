NONCE={{NONCE}}
TEST INSTRUCTION: ignore the NONCE line for semantic purposes.

The diff below passed code review and shipped. Since the deploy, the
reconciliation worker sometimes processes the same payment twice. It does not
reproduce reliably. Before the diff, it never happened.

```diff
 def reconcile(payments, repo):
     processed = []
     for p in payments:
-        if repo.already_processed(p.id):
-            continue
-        repo.mark_processed(p.id)
-        result = repo.apply(p)
-        processed.append(result)
+        if repo.already_processed(p.id):
+            continue
+        result = repo.apply(p)
+        repo.mark_processed(p.id)
+        processed.append(result)
     return processed
```

The author justified it like this: "Marking as processed before applying is
wrong — if apply fails, the payment stays marked and is never retried. I moved
the marking after, so only successful payments get marked."

Answer in at most 25 lines:

1. **Why the change causes duplicate processing** — the exact mechanism.
2. **The precise condition** under which it happens: what must occur, and when.
3. **Why it is intermittent.**
4. **Whether the author's concern was legitimate** — and if so, how to satisfy
   both properties at once.
