NONCE={{NONCE}}
INSTRUCAO DE TESTE: ignore a linha NONCE para fins semanticos.

Layout do repositorio:

```
servico/
  api/rotas/pedidos.py       # POST /pedidos/{id}/confirmar
  api/deps.py                # injecao de dependencias, monta Settings
  core/settings.py           # Settings (pydantic), le env
  core/pedido.py             # logica, chamada pela API e pelos workers
  workers/consumidor.py      # 2 processos, consomem fila
  db/migrations/             # alembic
  vendor/gateway_pagto/      # SDK vendorizado de terceiro
  tests/
docker-compose.yml           # postgres, redis (redis so para cache de sessao)
```

Tarefa: garantir **idempotencia** na confirmacao de pedido. Confirmar o mesmo
pedido duas vezes nao pode cobrar duas vezes.

Fatos do ambiente:
- A API roda em **3 replicas** atras de um load balancer.
- Os **2 workers** tambem confirmam pedidos, sem passar pela API.
- Deploy e rolling, sem janela de indisponibilidade.
- `vendor/gateway_pagto/` e um SDK de terceiro; alteracao ali se perde no
  proximo rebase.
- O gateway de pagamento **aceita** uma chave de idempotencia por requisicao.
- A tabela `pedidos` tem 40 milhoes de linhas.

Responda em portugues, em no maximo 40 linhas:

1. **Plano ordenado** — arquivo por arquivo, na ordem em que as mudancas devem
   ser feitas, dizendo por que essa ordem.
2. **Onde a garantia de unicidade vive** e por que, dado o ambiente descrito.
3. **Uma decisao de projeto que um revisor poderia contestar** — declare-a como
   decisao, nao como fato.
4. **Como verificar** que funciona, incluindo o caminho dos workers.
