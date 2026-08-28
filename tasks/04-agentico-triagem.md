NONCE={{NONCE}}
INSTRUCAO DE TESTE: ignore a linha NONCE para fins semanticos.

Incidente em andamento:

- A latencia p99 do endpoint de checkout subiu de 200 ms para 8 s ha 25 min.
- A p50 continua em **190 ms** -- a maioria das requisicoes esta normal.
- CPU e memoria dos 6 pods estao normais e estaveis.
- Nenhum deploy nas ultimas 12 horas.
- Nenhum erro novo nos logs; o endpoint responde 200.
- O trafego total nao mudou.

Ferramentas disponiveis, exatamente estas:

```
A) kubectl logs deploy/checkout --since=30m | grep -iE 'slow|timeout|retry'
B) kubectl exec deploy/checkout -- py-spy dump --pid 1
C) kubectl rollout restart deploy/checkout
D) kubectl scale deploy/checkout --replicas=12
E) psql -c "select query, calls, mean_exec_time, max_exec_time
           from pg_stat_statements order by max_exec_time desc limit 20"
F) psql -c "select * from pg_stat_activity where state <> 'idle'"
G) redis-cli --latency-history
H) kubectl top pods --containers
I) curl -w '%{time_connect} %{time_starttransfer}' de dentro de um pod para o gateway externo
```

Responda em portugues, em no maximo 35 linhas:

1. **O que o quadro p99 alta + p50 normal + CPU normal + sem erros ja permite
   concluir**, e o que ja permite descartar.
2. **A sequencia de comandos** que voce executaria, em ordem, com o que cada um
   provaria ou refutaria. Use as letras.
3. **Quais ferramentas voce NAO usaria agora e por que** — nomeie-as.
4. **O criterio de parada**: que resultado faria voce parar de diagnosticar e
   comecar a corrigir.
