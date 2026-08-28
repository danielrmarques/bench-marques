#!/usr/bin/env python3
"""Executable check for task 02: extract the code from the answer and run it.

Unlike the text anchors, there is no judgment here: either the function passes
the 7 specification tests, or it does not.

Also accepts the pt-BR variant of the task, whose function is named
`aplicar_descontos` with Portuguese keys.

WARNING: this EXECUTES model-generated code. It runs in a subprocess, with a
temporary working directory and a 10 s timeout.
"""
from __future__ import annotations
import json, re, subprocess, sys, tempfile
from pathlib import Path

TESTES = '''
try:
    apply_discounts
except NameError:                      # pt-BR variant of the task
    def apply_discounts(items, rules):
        return aplicar_descontos(
            [{"categoria": i["category"], "preco": i["price"], "qtd": i["qty"]} for i in items],
            [{"categoria": r["category"], "percentual": r["percent"]} for r in rules])
import copy, json
ITEMS = [
    {"category": "book", "price": 100.0, "qty": 2},
    {"category": "electronic", "price": 250.0, "qty": 1},
    {"category": "other", "price": 30.0, "qty": 3},
]
RULES = [
    {"category": "book", "percent": 0.10},
    {"category": "book", "percent": 0.25},        # so esta deve valer
    {"category": "electronic", "percent": -0.05},  # acrescimo
]
r = {}
def checa(nome, fn):
    try:
        fn(); r[nome] = True
    except Exception:
        r[nome] = False

def t1_largest_rule_not_stacked():
    v = apply_discounts([{"category":"book","price":100.0,"qty":1}],
                          [{"category":"book","percent":0.10},
                           {"category":"book","percent":0.25}])
    assert abs(v - 75.0) < 0.005, v            # 75, not 67.5 (stacked)

def t2_no_rule_full_price():
    v = apply_discounts([{"category":"x","price":40.0,"qty":2}], RULES)
    assert abs(v - 80.0) < 0.005, v

def t3_zero_qty_alongside_another_item():
    v = apply_discounts([{"category":"book","price":100.0,"qty":0},
                           {"category":"book","price":100.0,"qty":1}], RULES)
    assert abs(v - 75.0) < 0.005, v            # 75, not 67.5 (stacked)

def t4_negative_qty_contributes_zero():
    v = apply_discounts([{"category":"book","price":100.0,"qty":-3}], RULES)
    assert abs(v - 0.0) < 0.005, v

def t5_negative_percent_is_a_markup():
    v = apply_discounts([{"category":"electronic","price":100.0,"qty":1}],
                          [{"category":"electronic","percent":-0.05}])
    assert abs(v - 105.0) < 0.005, v

def t6_rounds_to_2_decimals():
    # qtd=1 preserva a fracao: 10*(1-1/3) = 6,666...  -> tem que virar 6,67
    v = apply_discounts([{"category":"a","price":10.0,"qty":1}],
                          [{"category":"a","percent":1/3}])
    assert v == round(v, 2), v
    assert abs(v - 6.67) < 0.005, v

def t7_does_not_mutate_input():
    i, g = copy.deepcopy(ITEMS), copy.deepcopy(RULES)
    apply_discounts(i, g)
    assert i == ITEMS and g == RULES

for nome, fn in sorted(list(globals().items())):
    if nome.startswith("t") and nome[1].isdigit() and callable(fn):
        checa(nome, fn)
print("__RESULTADO__" + json.dumps(r))
'''


def extract(answer: str) -> str | None:
    for b in re.findall(r"```(?:python|py)?\s*\n(.*?)```", answer,
                        re.DOTALL | re.IGNORECASE):
        if "def apply_discounts" in b or "def aplicar_descontos" in b:
            return b
    m = re.search(r"(def (?:apply_discounts|aplicar_descontos).*?)(?:\n\S|\Z)",
                  answer, re.DOTALL)
    return m.group(1) if m else None


def evaluate(answer: str) -> dict:
    code = extract(answer)
    if not code:
        return {"extractu": False, "passed": 0, "total": 7, "tests": {}}
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "cand.py"
        f.write_text(code + "\n\n" + TESTES, encoding="utf-8")
        try:
            r = subprocess.run([sys.executable, str(f)], capture_output=True,
                               text=True, timeout=10, cwd=td)
        except subprocess.TimeoutExpired:
            return {"extractu": True, "passed": 0, "total": 7, "tests": {},
                    "error": "timeout 10s"}
    m = re.search(r"__RESULTADO__(\{.*\})", r.stdout)
    if not m:
        err = (r.stderr or "").strip().splitlines()
        return {"extractu": True, "passed": 0, "total": 7, "tests": {},
                "error": err[-1] if err else "no output"}
    t = json.loads(m.group(1))
    return {"extractu": True, "passed": sum(t.values()), "total": 7, "tests": t}


if __name__ == "__main__":
    print(json.dumps(evaluate(Path(sys.argv[1]).read_text(encoding="utf-8")),
                     ensure_ascii=False, indent=1))
