# Plano de execucao

Uma rodada completa, do zero, com a maquina sadia. Estimativa: **~3h30**.
Nada aqui deve ser rodado em paralelo -- ver "erros ja cometidos".

---

## Pre-condicoes (bloqueantes)

| checagem | como | por que |
|---|---|---|
| **Na tomada** | `./status.sh` | em bateria suspende apos 3 min de ociosidade |
| **Reboot recente, 0 standby** | `./status.sh` | standby longo custa ~30% de velocidade e SO reboot restaura |
| **Nada mais consumindo** | derrubar dsh e Open WebUI | disputam os mesmos slots e a mesma banda |
| **Sonda no piso** | `./health.sh` | veredito final; se reprovar, reiniciar |

Evidencia de que isso importa: em 28/08 a maquina dormiu 8,7h em bateria e o
mesmo modelo, mesma config, caiu de 21,90 para 14,99 tok/s. Uma varredura
inteira foi descartada.

---

## Fase 1 — Velocidade (~60 min)

Para **cada** modelo (Qwen3.8-27B Q4, Qwen3.8-Flash-Next IQ4_XS):

1. `serve.sh <modelo>` e `health.sh`
2. **Decode base** — 3 sondas de 200 tokens
3. **Prefill x contexto** — 1k / 8k / 18k, prompt unico a cada vez (sem cache)
4. **Decode x contexto** — `decode-vs-ctx.sh` (0,2k / 2k / 10k / 30k)
5. Memoria e tempo de carga

**O item 4 e o controle que falta.** Sabemos que o Flash-Next cai 52% a 30k,
mas nao sabemos se o Qwen cai igual. Sem isso nao da para dizer se e do modelo
ou do backend Vulkan.

---

## Fase 2 — Varredura de flags no Flash-Next (~25 min)

Pendente de rodada limpa. Baseline + uma variavel por vez:

| variante | hipotese |
|---|---|
| `-ot per_layer_token_embd=CPU` | tira a tabela PLE do caminho da GPU. **A mais promissora** -- medimos 9,5 GB/token contra os ~6 dos ativos, e a diferenca e a PLE |
| `-b 512 -ub 64` | micro-batch pequeno, do perfil DGX Spark |
| `--spec-type ngram-mod` | unico drafter possivel (o GGUF nao tem MTP) |
| combinacao das que ganharem | |

Ja **refutados** em rodada limpa (nao repetir): `--cache-type q4_0` (neutro),
`--spec-type draft-mtp` (nao sobe), `-np 1 -c 32768` (neutro), `--jinja`
(saida identica), `-fa on` (neutro).

---

## Fase 3 — Capacidade (~90 min)

O arnês anterior foi perdido com `Downloads/bench-modelos-v1`. **Reconstruir**
5 cenarios do uso real (bugfix, agentico, produto), com:

- **1 cenario com verificacao EXECUTAVEL** (extrai o codigo da resposta e roda
  contra testes de especificacao) -- capacidade sem julgamento
- 3 com ancoras textuais, validadas nos dois sentidos (resposta boa tem que
  subir, resposta plausivel-mas-errada tem que ficar em zero) e em TODOS os
  modelos, para nao ajustar a regex ao fraseado de um so
- 1 sem medida objetiva, so para avaliacao cega

Rodar **os dois modelos nas mesmas tarefas, na mesma build, na mesma sessao**.
Nao comparar contra numero historico.

---

## Fase 4 — Persistencia de KV (~15 min)

`slot-cache.sh`: restaurar KV do disco bate reprocessar o prompt? O turno 1
custa 60-220s e e o unico custo que o cache de prefixo nao cobre.

---

## Fase 5 — Registro

Tudo em `results/<data>/`, com: hardware, build, flags completas, saida bruta,
e as sondas de saude antes e depois de cada modelo.

---

## Erros ja cometidos (nao repetir)

1. **Rodar dois testes em paralelo.** Em 28/08 a segunda varredura derrubou o
   servidor no meio da primeira e perdeu o ponto de 60k.
2. **Reusar o mesmo arquivo de log entre variantes.** A mensagem de erro da
   variante que falhou foi sobrescrita pela seguinte.
3. **Medir sem checar standby antes E depois.** Uma varredura inteira foi
   descartada por isso.
4. **Comparar benchmarks diferentes.** SWE-bench Verified nao e Pro.
5. **Confiar em config publicada sem hardware declarado.** Das 5 diferencas de
   uma config "recomendada", 5 nao serviram aqui.
6. **Assumir que metadado = capacidade.** O GGUF do Ornith diz que tem MTP;
   medido, ele PIORA 28%.
7. **Deixar o arnês fora de controle de versao.** Perdido inteiro quando
   `Downloads` foi limpo. E a razao deste repositorio existir.
