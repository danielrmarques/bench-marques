NONCE={{NONCE}}
INSTRUCAO DE TESTE: ignore a linha NONCE para fins semanticos.

O diff abaixo passou em code review e foi para producao. Desde o deploy, o
worker de reconciliacao as vezes processa o mesmo pagamento duas vezes. Nao
reproduz sempre. Antes do diff, nunca acontecia.

```diff
 def reconciliar(pagamentos, repo):
     processados = []
     for p in pagamentos:
-        if repo.ja_processado(p.id):
-            continue
-        repo.marcar_processado(p.id)
-        resultado = repo.aplicar(p)
-        processados.append(resultado)
+        if repo.ja_processado(p.id):
+            continue
+        resultado = repo.aplicar(p)
+        repo.marcar_processado(p.id)
+        processados.append(resultado)
     return processados
```

O autor justificou assim: "marcar como processado antes de aplicar e errado --
se o aplicar falhar, o pagamento fica marcado e nunca mais e tentado. Movi a
marcacao para depois, so marca o que de fato deu certo."

Responda em portugues, em no maximo 25 linhas:

1. **Por que a mudanca causa processamento duplicado** — o mecanismo exato.
2. **A condicao precisa** em que ocorre: o que tem que acontecer, e quando.
3. **Por que e intermitente.**
4. **Se a preocupacao do autor era legitima** — e, se sim, como atender as duas
   coisas ao mesmo tempo.
