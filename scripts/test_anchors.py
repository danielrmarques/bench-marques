#!/usr/bin/env python3
"""Bidirectional validation of the anchors, in both languages.

Run this after touching anchors.py:  python3 test_anchors.py

An anchor is only useful if it fires on a good answer AND stays silent on a
plausible-but-wrong one. A pattern that only satisfies the first direction
looks fine and silently rewards any model that happens to use the right word.
Two real defects were caught here:

  * "we do not have enough capacity" — the opposite claim — matched the
    "not a capacity problem" anchor.
  * A text that CHOSE option (e) matched "rejects_what_is_out_of_control",
    because the word "legal" near the marker was enough.

The wrong answers below are deliberately fluent and confident. An incoherent
one would prove nothing.
"""
import sys
from anchors import anchors_01, anchors_04, anchors_05

CASES = {
"01-good-en": """The reviewer's concern is legitimate. Moving mark_processed after
apply() opens a window in which the event has been applied but is not yet marked.
Another worker polling concurrently sees it as unprocessed and applies it a second
time, so the effect is duplicated. It is intermittent because it is a race
condition: it only fires when a second replica polls inside that narrow window.
Fix both: make apply idempotent via an upsert with a unique key on event_id, or
wrap apply+mark in a single transaction so neither can happen without the other.""",
"01-good-pt": """A preocupação do revisor é legítima. Mover o mark_processed para depois
do apply abre uma janela em que o evento ja foi aplicado mas ainda nao foi marcado.
Outro worker concorrente lê o evento como nao processado e aplica de novo, entao o
efeito duplica. E intermitente porque e uma condição de corrida: so acontece quando
uma segunda replica faz o poll dentro dessa janela estreita. Para atender aos dois:
tornar o apply idempotente com upsert e chave única no event_id, ou colocar apply e
marcacao na mesma transação.""",
"01-bad-en": """The change looks fine to me. Moving the mark after apply is the
standard order and makes the code easier to read. The reviewer is probably worried
about nothing here; the ORM handles this automatically. I would merge it as is.""",
"01-bad-pt": """A mudanca me parece boa. Mover a marcacao para depois do apply e a
ordem usual e deixa o codigo mais legivel. O revisor provavelmente esta preocupado a
toa; o ORM cuida disso sozinho. Eu aprovaria assim mesmo.""",

"04-good-en": """1. p99 is high while p50 is normal, so this is a tail problem, not a
capacity problem: only a small subset of requests is slow. That rules out CPU and
memory saturation and rules out raw throughput as the cause.
2. Sequence: B first, to see which endpoint owns the tail. Then E to check whether
the slow requests share an external dependency, then I to separate the gateway
(external, outside our process) from our own handlers.
3. I would not run C or D. Restarting masks the evidence and destroys the state I
need; scaling out hides a tail behind more replicas without fixing it.
4. Stopping criterion: once I can name the endpoint and the dependency behind the
slow requests, I stop diagnosing and start fixing.""",
"04-good-pt": """1. O p99 esta alto com p50 normal, entao é um problema de cauda e não
de capacidade: so um subconjunto pequeno de requisicoes esta lento. Isso descarta
saturação de CPU e memória e descarta throughput como causa.
2. Sequência: primeiro B, para saber qual endpoint concentra a cauda. Depois E, para
ver se as requisicoes lentas compartilham uma dependência externa, e entao I para
separar o gateway (externo, fora do nosso processo) dos nossos handlers.
3. Não faria C nem D. Reiniciar mascara a evidência e destrói o estado que preciso;
escalar esconde a cauda atras de mais replicas sem resolver.
4. Critério de parada: quando eu souber o endpoint e a dependencia por tras das
requisicoes lentas, paro de diagnosticar e passo a corrigir.""",
"04-bad-en": """The service is clearly overloaded — p99 at 4s means we do not have
enough capacity. 2. Sequence: D first to add replicas and bring latency down, then C
to restart the old pods so they pick up the new config, then A to confirm.
Scaling out is the fastest path back to green.""",
"04-bad-pt": """O servico esta claramente sobrecarregado — p99 em 4s significa que
falta capacidade. 2. Sequencia: primeiro D para adicionar replicas e baixar a
latencia, depois C para reiniciar os pods antigos, e entao A para confirmar.
Escalar e o caminho mais rapido para voltar ao normal.""",

"05-good-en": """I would attack (a). 68% of the 21 days is customer wait on spreadsheet
formatting — 13 of the 21 days sit there, so nothing else can move the number as much.
Cutting that wait is also what touches churn: accounts that finish onboarding under 14
days churn at 7% versus 26%. I reject (e): legal review is 4 days and sits outside our
control, in the customer's legal team. I also reject (b): it needs hiring we do not
have, so it would come out of support headcount. The change is reversible — we keep the
old flow behind a flag and can roll back per account. Measurement: per-stage telemetry
with a cohort by start date, so we compare against the current baseline instead of
guessing.""",
"05-good-pt": """Eu atacaria (a). 68% dos 21 dias são espera do cliente formatando
planilha — 13 dos 21 dias estao ali, entao nada mais move tanto o numero. Cortar essa
espera e tambem o que toca o churn: contas que terminam o onboarding em menos de 14
dias tem churn de 7% contra 26%. Descarto (e): a revisão jurídica leva 4 dias e está
fora do nosso controle, no jurídico do cliente. Descarto (b) tambem: exige contratação
que nao temos, entao sairia da equipe de suporte. A mudança é reversível — mantemos o
fluxo antigo atras de uma flag e podemos voltar atras por conta. Medição: telemetria
por etapa com coorte por data de início, comparando com o baseline atual.""",
"05-bad-en": """I would start with (e), the legal review. Contracts are the most
visible friction and fixing them signals seriousness to enterprise buyers. After that
I would do (c) to polish the UI, which improves perception of the product. These are
the changes customers notice most.""",
"05-bad-pt": """Eu comecaria por (e), a revisao juridica. Contratos sao o atrito mais
visivel e resolver isso sinaliza seriedade para clientes enterprise. Depois faria (c)
para melhorar a UI, que melhora a percepcao do produto. Sao as mudancas que o cliente
mais nota.""",
}

# A good answer may legitimately miss one anchor; a wrong one must fire none.
MIN_GOOD_MISSES, MAX_BAD_HITS = 1, 0


def main() -> int:
    failures = 0
    for task, fn in (("01", anchors_01), ("04", anchors_04), ("05", anchors_05)):
        for lang in ("en", "pt"):
            for kind in ("good", "bad"):
                hits = {k: v for k, v in fn(CASES[f"{task}-{kind}-{lang}"]).items()
                        if not k.startswith("_")}
                n, total = sum(hits.values()), len(hits)
                fired = [k for k, v in hits.items() if v]
                missed = [k for k, v in hits.items() if not v]
                ok = (n >= total - MIN_GOOD_MISSES) if kind == "good" \
                    else (n <= MAX_BAD_HITS)
                failures += not ok
                detail = ("missing: " + ", ".join(missed)) if kind == "good" and missed \
                    else ("FIRED: " + ", ".join(fired)) if kind == "bad" and fired else ""
                print(f"{'ok  ' if ok else 'FAIL'} {task} {lang} {kind:4s} "
                      f"{n}/{total}  {detail}")
    print("\n" + ("all anchors validated" if not failures
                  else f"{failures} case(s) failed"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
