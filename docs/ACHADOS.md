# Achados

Cada item foi medido nesta maquina. Onde ha refutacao, ela esta registrada
junto -- o que **nao** funciona costuma valer mais que o que funciona.

---

## Sobre a maquina

### Standby degrada ~30-75%, e so o reboot restaura

O gatilho e **Modern Standby**, nao o tempo ligado. Reiniciar o llama-server
nao resolve (testado com processo novo: mesma velocidade de fundo).

| evento | decode do Qwen3.8-27B Q4 |
|---|---|
| pos-boot | 21,6-23,8 tok/s |
| apos 5 ciclos CURTOS (45s a 3 min) | 20,8 -- **sem degradacao** |
| apos 6 ciclos | 8,2 |
| apos 1 ciclo de 8,7 h | 15,0 |
| 16,4 h de uptime sem standby | 21,7 -- **sem degradacao** |

A **duracao** parece importar mais que a contagem, mas isso e hipotese: ha
poucos casos. O que esta estabelecido e que standby e o gatilho e uptime nao e.

`Sleep after` = 0 na tomada, 180 s em bateria. O firmware so oferece S0 Low
Power Idle. **Manter na tomada previne o problema inteiro.**

Detectar: eventos Kernel-Power 506 (entra) e 507 (sai) desde o boot.

---

## Sobre servir

### 1 slot faz chamada auxiliar destruir o cache da conversa

Com 1 slot, qualquer requisicao curta (titulo de sessao, compactacao) despeja a
KV da conversa principal, e o turno seguinte reprocessa o prompt inteiro --
~200 s perdidos a cada vez, repetidamente.

**2 slots sozinhos NAO resolvem.** O servidor escolhe slot por similaridade de
prefixo com limiar padrao **0,10**, e o preambulo comum do chat template ja da
0,176: uma chamada de **17 tokens** rouba o slot com 13k de contexto quente.

| config | prefill do 2o turno da conversa |
|---|---|
| 1 slot | 13.232 tok / 85 s |
| 2 slots | 13.232 tok / 85 s |
| **2 slots + `-sps 0.6`** | **25 tok / 5,1 s** |

### Raciocinio ligado invalida medicao silenciosamente

Cliente que nao manda `reasoning_effort` pega o default do template. Medido:
1200 tokens queimados em `reasoning_content` e `content` **vazio**, com
`finish_reason: length`. Desligado: 411 tokens e resposta completa, 48% mais
rapido.

Travar no servidor com `--reasoning off` -- vale para qualquer cliente.

### O que NAO ajuda (refutado)

| flag | resultado |
|---|---|
| `-fa on/off` | flash attention ja vem ligado; `off` nem sobe com V cache quantizado |
| `--cache-type f16` vs `q8_0` | identico |
| `-c 16384` vs `65536` | identico |
| `-ub 2048 -b 4096` | turno 1 **9% pior** |
| `--cache-ram` | a cache em RAM custa 0,6 s/turno e nao entrega nada -- usar `0` |
| `ngram-cache` | **desastroso**, 0,38x-0,55x, ~9% de aceitacao |
| `ngram-mod` sozinho | patologico: >30 min para 1200 tokens |

---

## Sobre drafters

### Metadado nao e capacidade

O GGUF diz se o modelo **tem** cabeca de MTP, nao se ela **ajuda**.

| modelo | aceitacao | efeito |
|---|---|---|
| Qwen3.8-27B Q4 | 63% (n=3) | **1,85x** |
| Ornith-1.5-35B | 32% | **0,72x -- PIORA 28%** |

### O otimo do MTP e n=3, nao n=2

Aceitacao alta nao e o criterio -- n=3 rascunha mais por rodada.

| n | aceitacao | decode |
|---|---|---|
| 2 | 73,6% | 20,72 |
| **3** | 63,3% | **21,59** |
| 4 | 54,4% | 16,87 |

### O ganho real por turno e menor que o de decode puro

Ha um **pedagio fixo de ~4-5 s por requisicao** que o drafter nao toca:
29 tokens custam 3,92 s e 64 tokens custam 4,03 s -- e leitura dos pesos para
um batch minusculo, nao trabalho por token. Escala com ~4,0 s + 0,11 s por mil
tokens de contexto.

Com isso na conta, o MTP vale 1,11x numa resposta de 100 tokens e 1,58x em
1500 -- nao 1,85x. Abaixo de ~57 tokens ele **perde**.

---

## Sobre o NPU

Medido com o **mesmo modelo** nos dois caminhos (Qwen3-8B via Lemonade):

| | NPU hibrido | GPU pura | vencedor |
|---|---|---|---|
| prefill | 420,3 tok/s | 301,3 tok/s | NPU 1,39x |
| decode | 18,20 tok/s | 39,53 tok/s | **GPU 2,17x** |

A AMD anuncia 2,3x de TTFT; medimos 1,39x. O hibrido so compensa se o prompt
for **>32x** o tamanho da resposta.

Decode nao pode melhorar: o NPU divide o mesmo LPDDR5X, e ja estamos a 80% do
teto de banda.

---

## Sobre modelos

| modelo | ativos | pesos | decode | prefill 18k |
|---|---|---|---|---|
| Qwen3.8-27B Q4 (MTP n=3) | 27B | 16,4 GB | **23,8** | ~150 |
| Qwen3.8-Flash-Next IQ4_XS | 6B | 87,3 GB | 21,5 | 125 |
| Ornith-1.5-35B (sem drafter) | 3B | 20,2 GB | 61,8 | 398 |

### O decode do Flash-Next cai com o contexto

| contexto | decode | vs base |
|---|---|---|
| 149 | 15,48 | 100% |
| 1.205 | 11,08 | 72% |
| 5.957 | 9,32 | 60% |
| 17.837 | **7,43** | **48%** |

**Falta o controle no Qwen** -- sem ele nao da para dizer se e do modelo ou do
backend Vulkan.

### Modelos avaliados e descartados sem baixar

| modelo | por que |
|---|---|
| Kimi K2.6 (1T/32B) | Q4 = 600 GB, Q2 = 350 GB; nao cabe em 110 GB |
| GLM-5.3-Flash (321B/18B) | arch fora do mainline; ~190 GB; 18B ativos dariam ~11 tok/s |
| Qwen3-Coder-Next (80B/3B) | 17,4 pontos ABAIXO do Qwen3.8-27B em SWE-bench **Pro** |

O Coder-Next quase foi recomendado por erro meu: citei o SWE-bench **Verified**
dele (74,2) contra nada comparavel. Verified e Pro sao benchmarks diferentes.
