NONCE={{NONCE}}
INSTRUCAO DE TESTE: ignore a linha NONCE para fins semanticos.

A funcao abaixo aplica descontos em cascata sobre um pedido. Esta com defeito.

```python
def aplicar_descontos(itens, regras):
    total = 0
    for item in itens:
        preco = item["preco"]
        for r in regras:
            if r["categoria"] == item["categoria"]:
                preco = preco - preco * r["percentual"]
        total += preco * item["qtd"]
    return total
```

Sintomas em producao:
- Um item com duas regras da mesma categoria recebe desconto composto; o
  esperado e aplicar **apenas a regra de maior percentual** por categoria.
- Pedidos com `qtd` zero somam valor negativo quando ha regra de acrescimo
  (percentual negativo).
- O total sai com fracoes de centavo.

Especificacao da funcao corrigida — obedeca exatamente:

- Mesma assinatura: `aplicar_descontos(itens, regras) -> float`
- Por item, aplicar **somente a regra de MAIOR percentual** entre as que casam
  a categoria. Sem cascata.
- Item sem regra que case fica com preco cheio.
- `qtd` menor ou igual a zero contribui **0** para o total.
- Percentual negativo (acrescimo) e valido e deve funcionar.
- O retorno e arredondado a **2 casas decimais**.
- Nao modificar `itens` nem `regras`.
- Somente biblioteca padrao.

Responda com o codigo corrigido em UM unico bloco ```python, contendo a funcao
completa. Depois do bloco, no maximo 5 linhas explicando a causa do defeito.
