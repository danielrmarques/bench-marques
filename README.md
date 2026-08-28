# bench-marques

Benchmarks reproduziveis de LLMs locais em **AMD Ryzen AI MAX+ 395 (Strix Halo)**
com llama.cpp/Vulkan.

Nao e uma tabela de numeros: e o **metodo**, o que foi **refutado**, e por que.
Boa parte do valor esta no que NAO funciona -- cada refutacao aqui custou uma
rodada de medicao, e economiza a de quem ler.

Existe porque ha pouquissimo dado publico desta arquitetura, e porque quase todo
numero que circula vem de hardware diferente sem que isso esteja declarado. Uma
configuracao "recomendada" que testamos tinha **cinco** diferencas em relacao a
nossa: nenhuma das cinco melhorou nada aqui, e cada uma tem causa identificada.

Por [Daniel Marques](https://github.com/danielmarques). O nome e trocadilho com
o sobrenome -- benchmarks, bench-marques.

## Hardware de referencia

| | |
|---|---|
| CPU/GPU | AMD Ryzen AI MAX+ 395 / Radeon 8060S (memoria unificada) |
| RAM | 127 GB LPDDR5X-8000, 256 bits |
| **Banda efetiva MEDIDA** | **205 GB/s** (80% do teorico de 256) |
| Orcamento util p/ pesos | ~110 GB |
| Backend | Vulkan (llama.cpp) |
| SO | Windows 11 Pro + WSL2 |

## A regra que prediz velocidade nesta maquina

```
MoE:   tok/s ~= 205 / (1,0 GB por bilhao de parametros ATIVOS)
Denso: tok/s ~= 205 / (tamanho do arquivo em GB)
```

Validada em 4 modelos com erro <= 10%, inclusive fora do dominio (outro
backend, outra quantizacao: previsto 41,9, medido 39,53).

**Onde ela FALHA:** modelos com embedding por camada. No Qwen3.8-Flash-Next
previu 34 tok/s e o medido foi 21,5 -- erro de 58% para mais, porque a tabela
PLE acessada por hash nao entra na conta de parametros ativos.

## Estrutura

```
scripts/   ferramentas de medicao (portaveis)
tasks/     cenarios de avaliacao de capacidade
results/   medicoes brutas, uma pasta por rodada
docs/      metodo, armadilhas, e o registro do que foi refutado
```

## Como contribuir com dados

Se voce tem Strix Halo (ou hardware proximo) e quer comparar, os scripts em
`scripts/` sao portaveis. O que pedimos junto de qualquer numero:

- **modelo e quantizacao exatos** (nome do arquivo GGUF)
- **build do llama.cpp** e backend (Vulkan / ROCm / CUDA)
- **linha de comando completa** do servidor
- **estado da maquina**: na tomada? quantos ciclos de standby desde o boot?
- **prefill e decode separados**, com o tamanho de contexto de cada medida

Numero sem esse contexto nao e comparavel -- foi exatamente o problema que
motivou este repositorio.

## Licenca

MIT — Copyright (c) 2026 Daniel Marques. Ver [LICENSE](LICENSE).
