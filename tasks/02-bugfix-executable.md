NONCE={{NONCE}}
TEST INSTRUCTION: ignore the NONCE line for semantic purposes.

The function below applies discounts to an order. It is defective.

```python
def apply_discounts(items, rules):
    total = 0
    for item in items:
        price = item["price"]
        for r in rules:
            if r["category"] == item["category"]:
                price = price - price * r["percent"]
        total += price * item["qty"]
    return total
```

Production symptoms:
- An item matching two rules of the same category gets a compounded discount;
  the expected behaviour is to apply **only the largest percentage** per
  category.
- Orders with `qty` of zero or less contribute negative value when a surcharge
  rule (negative percent) applies.
- The total comes out with fractions of a cent.

Specification of the fixed function — follow it exactly:

- Same signature: `apply_discounts(items, rules) -> float`
- Per item, apply **only the largest percentage** among the rules matching its
  category. No compounding.
- An item with no matching rule keeps its full price.
- `qty` less than or equal to zero contributes **0** to the total.
- A negative percent (surcharge) is valid and must work.
- The return value is rounded to **2 decimal places**.
- Do not mutate `items` or `rules`.
- Standard library only.

Answer with the corrected code in ONE ```python block containing the complete
function. After the block, at most 5 lines explaining the cause of the defect.
