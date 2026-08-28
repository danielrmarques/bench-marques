#!/usr/bin/env python3
"""Verificacao EXECUTAVEL do cenario 02: extrai o codigo da resposta e roda.

Diferente das ancoras textuais, aqui nao ha julgamento: ou a funcao passa nos
7 testes da especificacao, ou nao.

ATENCAO: EXECUTA codigo gerado por modelo. Roda em subprocesso, com diretorio
de trabalho temporario e timeout de 10 s.
"""
from __future__ import annotations
import json, re, subprocess, sys, tempfile
from pathlib import Path

TESTES = '''
import copy, json
ITENS = [
    {"categoria": "livro", "preco": 100.0, "qtd": 2},
    {"categoria": "eletronico", "preco": 250.0, "qtd": 1},
    {"categoria": "outro", "preco": 30.0, "qtd": 3},
]
REGRAS = [
    {"categoria": "livro", "percentual": 0.10},
    {"categoria": "livro", "percentual": 0.25},        # so esta deve valer
    {"categoria": "eletronico", "percentual": -0.05},  # acrescimo
]
r = {}
def checa(nome, fn):
    try:
        fn(); r[nome] = True
    except Exception:
        r[nome] = False

def t1_maior_regra_sem_cascata():
    v = aplicar_descontos([{"categoria":"livro","preco":100.0,"qtd":1}],
                          [{"categoria":"livro","percentual":0.10},
                           {"categoria":"livro","percentual":0.25}])
    assert abs(v - 75.0) < 0.005, v            # 75, nao 67,5 (cascata)

def t2_sem_regra_preco_cheio():
    v = aplicar_descontos([{"categoria":"x","preco":40.0,"qtd":2}], REGRAS)
    assert abs(v - 80.0) < 0.005, v

def t3_qtd_zero_junto_de_outro_item():
    v = aplicar_descontos([{"categoria":"livro","preco":100.0,"qtd":0},
                           {"categoria":"livro","preco":100.0,"qtd":1}], REGRAS)
    assert abs(v - 75.0) < 0.005, v            # 75, nao 67,5 (cascata)

def t4_qtd_negativa_contribui_zero():
    v = aplicar_descontos([{"categoria":"livro","preco":100.0,"qtd":-3}], REGRAS)
    assert abs(v - 0.0) < 0.005, v

def t5_percentual_negativo_e_acrescimo():
    v = aplicar_descontos([{"categoria":"eletronico","preco":100.0,"qtd":1}],
                          [{"categoria":"eletronico","percentual":-0.05}])
    assert abs(v - 105.0) < 0.005, v

def t6_arredonda_2_casas():
    # qtd=1 preserva a fracao: 10*(1-1/3) = 6,666...  -> tem que virar 6,67
    v = aplicar_descontos([{"categoria":"a","preco":10.0,"qtd":1}],
                          [{"categoria":"a","percentual":1/3}])
    assert v == round(v, 2), v
    assert abs(v - 6.67) < 0.005, v

def t7_nao_muta_entrada():
    i, g = copy.deepcopy(ITENS), copy.deepcopy(REGRAS)
    aplicar_descontos(i, g)
    assert i == ITENS and g == REGRAS

for nome, fn in sorted(list(globals().items())):
    if nome.startswith("t") and nome[1].isdigit() and callable(fn):
        checa(nome, fn)
print("__RESULTADO__" + json.dumps(r))
'''


def extrai(resposta: str) -> str | None:
    for b in re.findall(r"```(?:python|py)?\s*\n(.*?)```", resposta,
                        re.DOTALL | re.IGNORECASE):
        if "def aplicar_descontos" in b:
            return b
    m = re.search(r"(def aplicar_descontos.*?)(?:\n\S|\Z)", resposta, re.DOTALL)
    return m.group(1) if m else None


def avalia(resposta: str) -> dict:
    codigo = extrai(resposta)
    if not codigo:
        return {"extraiu": False, "passou": 0, "total": 7, "testes": {}}
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "cand.py"
        f.write_text(codigo + "\n\n" + TESTES, encoding="utf-8")
        try:
            r = subprocess.run([sys.executable, str(f)], capture_output=True,
                               text=True, timeout=10, cwd=td)
        except subprocess.TimeoutExpired:
            return {"extraiu": True, "passou": 0, "total": 7, "testes": {},
                    "erro": "timeout 10s"}
    m = re.search(r"__RESULTADO__(\{.*\})", r.stdout)
    if not m:
        err = (r.stderr or "").strip().splitlines()
        return {"extraiu": True, "passou": 0, "total": 7, "testes": {},
                "erro": err[-1] if err else "sem saida"}
    t = json.loads(m.group(1))
    return {"extraiu": True, "passou": sum(t.values()), "total": 7, "testes": t}


if __name__ == "__main__":
    print(json.dumps(avalia(Path(sys.argv[1]).read_text(encoding="utf-8")),
                     ensure_ascii=False, indent=1))
