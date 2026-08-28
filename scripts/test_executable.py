#!/usr/bin/env python3
"""Validation of the executable checker for task 02.

Run after touching check_executable.py:  python3 test_executable.py

The point is discrimination. An earlier version of the test set scored the
deliberately buggy code 5/7, because the chosen numbers hid the rounding bug:
10 * (2/3) * 3 came out to exactly 20.0. Test data has to be chosen so that a
wrong implementation actually fails.
"""
import sys
from check_executable import evaluate

CORRECT_EN = '''```python
def apply_discounts(items, rules):
    total = 0.0
    for item in items:
        if item["qty"] <= 0:
            continue
        c = [r["percent"] for r in rules if r["category"] == item["category"]]
        total += item["price"] * (1 - (max(c) if c else 0.0)) * item["qty"]
    return round(total, 2)
```'''

CORRECT_PT = '''```python
def aplicar_descontos(itens, regras):
    total = 0.0
    for item in itens:
        if item["qtd"] <= 0:
            continue
        c = [r["percentual"] for r in regras if r["categoria"] == item["categoria"]]
        total += item["preco"] * (1 - (max(c) if c else 0.0)) * item["qtd"]
    return round(total, 2)
```'''

# Forgets only the qty <= 0 guard. Should lose exactly one test, not more.
PARTIAL = '''```python
def apply_discounts(items, rules):
    total = 0.0
    for item in items:
        c = [r["percent"] for r in rules if r["category"] == item["category"]]
        total += item["price"] * (1 - (max(c) if c else 0.0)) * item["qty"]
    return round(total, 2)
```'''

# The original defect from the task: stacks discounts instead of taking the
# largest, no rounding, no qty guard.
BUGGY = '''```python
def apply_discounts(items, rules):
    total = 0
    for item in items:
        price = item["price"]
        for r in rules:
            if r["category"] == item["category"]:
                price = price - price * r["percent"]
        total += price * item["qty"]
    return total
```'''

EXPECTED = [
    ("correct (en)", CORRECT_EN, 7, 7),
    ("correct (pt-BR)", CORRECT_PT, 7, 7),
    ("partial (no qty guard)", PARTIAL, 6, 6),
    ("buggy (original)", BUGGY, 0, 4),      # must fail clearly
    ("no code", "I don't know how to solve this.", 0, 0),
]


def main() -> int:
    failures = 0
    for name, answer, lo, hi in EXPECTED:
        v = evaluate(answer)
        n = v["passed"]
        ok = lo <= n <= hi
        failures += not ok
        failed = [k for k, p in v.get("tests", {}).items() if not p]
        print(f"{'ok  ' if ok else 'FAIL'} {name:24s} {n}/7"
              f"  {('failed: ' + ', '.join(sorted(failed))) if failed else ''}")
    print("\n" + ("executable checker validated" if not failures
                  else f"{failures} case(s) outside the expected range"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
