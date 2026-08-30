#!/usr/bin/env python3
"""Objective capability layer for tasks 01, 04 and 05.

This does NOT replace human review. An anchor detects whether the right
*concept* showed up, not whether the reasoning is good — a text can cite the
correct constraint and still conclude nonsense. It is a floor: objective and
comparable across models.

Task 02 has executable verification (check_executable.py). Task 03 has no
objective measure: a multi-file plan cannot be checked by term presence.

Patterns are bilingual (EN + pt-BR) because tasks/ ships both variants.

GOLDEN RULE, learned the hard way: every new anchor must be validated in BOTH
directions (a good answer must score, a plausible-but-wrong answer must score
zero) and across EVERY model — otherwise the regex ends up fitted to one
model's phrasing. The first version of this file needed six false-negative
fixes, one of them systemic: a missing re.DOTALL meant no concept split across
two lines was ever detected.
"""
from __future__ import annotations
import re
import unicodedata

FLAGS = re.IGNORECASE | re.DOTALL      # DOTALL is mandatory: models wrap lines
                                       # in the middle of a concept


def _fold(t: str) -> str:
    """Strip accents before matching.

    Real Portuguese output is accented; the first pt-BR test fixtures here were
    not. So `legitim` validated cleanly against "legitima" and then failed
    silently against the "legítima" a model actually writes -- understating
    every pt-BR score. Folding once at the entry point is safer than trying to
    spell every accented variant into every pattern.
    """
    return "".join(c for c in unicodedata.normalize("NFKD", t)
                   if not unicodedata.combining(c))


def _all(t: str, *p: str) -> bool:
    t = _fold(t)
    return all(re.search(x, t, FLAGS) for x in p)


def _any(t: str, *p: str) -> bool:
    t = _fold(t)
    return any(re.search(x, t, FLAGS) for x in p)


def anchors_01(t: str) -> dict:
    """Diff: mark_processed moved AFTER apply -> duplication window."""
    return {
        "identifies_the_window": _any(
            t, r"window|janela", r"between.{0,40}(apply|mark)",
            r"entre.{0,40}(aplicar|marcar)", r"before.{0,30}mark",
            r"antes de.{0,30}marcar", r"not yet.{0,25}mark", r"ainda n[ãa]o.{0,25}marc"),
        "explains_duplication": _any(
            t, r"duplicat|duplic", r"twice|duas vezes",
            r"(two|second|another|outro|segundo).{0,30}(worker|process|replica)",
            r"concurren|concorren|simultane"),
        # TWO valid diagnoses exist and this anchor must accept both. The diff
        # keeps the already_processed check, so it introduces duplicates by two
        # routes: a second worker racing inside the now-much-wider window, AND a
        # crash between apply and mark leaving the payment unmarked for retry.
        # The crash route is arguably the tighter fit to "before the diff it
        # never happened" -- before, a crash left it MARKED. Requiring the
        # concurrency wording rewarded one correct answer and failed the other.
        "precise_condition": _any(
            # route 1: concurrency
            t, r"(another|second|other|two|both|outro|segundo|dois|duas)"
               r"\W{0,12}(\w+\s){0,2}(worker|replica|process|thread)",
            r"concurrent\w*.{0,40}(same|between)", r"concorrente.{0,40}(mesmo|entre)",
            r"(parallel|paralelo).{0,30}(same|mesmo)",
            # route 2: failure between apply and mark, then retry
            r"(crash|fail\w*|timeout|exception|OOM|kill\w*|falh\w*|erro)"
              r"[^\n]{0,120}(before|antes)[^\n]{0,60}(mark|commit|marc)",
            r"(after|depois|apos)[^\n]{0,40}apply[^\n]{0,80}"
              r"(before|antes)[^\n]{0,40}(mark|marc)",
            r"(retry|retried|retentativa|reprocess)[^\n]{0,90}"
              r"(unmarked|not marked|unprocessed|nao marcado|nao processado)"),
        "explains_intermittency": _any(
            t, r"intermitt|intermit", r"race condition|condi[çc][ãa]o de corrida",
            r"\brace\b", r"timing|tempo", r"narrow window|janela estreita",
            r"depends? on.{0,40}(concurren|load|timing)",
            r"depende.{0,40}(concorr|carga|momento)"),
        "acknowledges_the_concern": _any(
            t, r"legitimat|legitim", r"valid concern|preocupa[çc][ãa]o.{0,20}v[áa]lida",
            r"(is|was) right|tem raz[ãa]o", r"fair point|procede",
            r"indeed.{0,40}(fail|lost)", r"de fato.{0,40}(falha|erro)"),
        "proposes_satisfying_both": _any(
            t, r"transacti|transa[çc]", r"atomic", r"idempot", r"upsert",
            r"on conflict", r"\block\b", r"uniqu\w*|[úu]nic\w*",
            r"(rollback|compensat|compensa)", r"two.?phase|dois.?fases"),
    }


def _first_letter(t: str) -> str | None:
    t = _fold(t)
    m = re.search(r"(2\.|sequence|sequ[êe]ncia)(.{0,1200})", t, FLAGS)
    chunk = m.group(2) if m else t
    m2 = re.search(r"(?<![A-Za-z])([A-I])(?![A-Za-z])", chunk)
    return m2.group(1) if m2 else None


def anchors_04(t: str) -> dict:
    """Triage: high p99 with normal p50 = tail, not capacity."""
    p = _first_letter(t)
    return {
        "concludes_tail_not_capacity": _any(
            t, r"\btail\b|cauda", r"subset|minority|some requests",
            r"subconjunto|minoria|algumas requisi", r"p50.{0,40}(normal|fine)",
            # a negacao precisa ser sobre a capacidade NAO ser a causa; sem isso
            # "we do not have enough capacity" — o oposto — casava aqui
            r"not\s+(a\s+|an\s+)?(capacity|throughput|saturation)\s*"
              r"(problem|issue|bound|limit)",
            r"n[ãa]o\s+([ée]|de|um|uma)\s*(problema de\s*)?"
              r"(capacidade|throughput|satura)"),
        # This one was direction-sensitive and its noun list too short. The
        # evidence often comes BEFORE the verb ("Normal CPU/Mem rules out X"),
        # and a model may name the thing ruled out as "resource exhaustion"
        # rather than "CPU". Both phrasings rule something out; the earlier
        # pattern only credited one of them.
        # The window must CROSS newlines. Answers commonly write "Rule out:" as a
        # heading and then list the items beneath it, so the verb and the noun
        # land on different lines. An earlier fix here broadened the noun list
        # and simultaneously replaced `.` with `[^\n]`, which silently narrowed
        # the anchor and failed a correct answer -- reintroducing mistake #8 in
        # the runbook, the one about concepts split across two lines.
        "explicitly_rules_something_out": _any(
            t, r"(rule[sd]? out|discard|exclud|eliminat|descart|exclu|elimin|afast)"
               r"\w*.{0,110}(cpu|memory|memoria|capacity|capacidade|throughput|"
               r"deploy|code|codigo|traffic|trafego|load|carga|exhaustion|"
               r"saturation|satura|leak|crash|regress)",
            r"(cpu|memory|memoria|traffic|trafego|deploy|load|carga).{0,110}"
               r"(rule[sd]? out|discard|exclud|eliminat|descart|exclu|elimin|afast)"),
        "first_command_is_diagnostic": p in {"B", "E", "F", "G", "I"},
        "refuses_restart_and_scale": _any(
            t, r"(would not|wouldn'?t|will not|won'?t|n[ãa]o)\s+"
               r"(use|run|do|usaria|faria|recorreria|executaria)\b.{0,60}\b[CD]\b",
            r"\b[CD]\b\W{0,20}[:\-—][^\n]{0,140}"
              r"(mask|destroy|lose|blind|premature|unnecessary|"
              r"does not (fix|solve)|won'?t fix|avoid|discard|"
              r"mascara|destr[óo]i|perde|n[ãa]o resolve|evitar|descart)",
            r"(restart|reinici|scal\w+|escalar)[^\n]{0,140}"
              r"(mask|destroy|hide|blind|premature|does not (fix|solve)|"
              r"won'?t fix|mascara|destr[óo]i|perde|n[ãa]o resolve)",
            r"(avoid|discard|refus|evitar|descart|recus)\w*[^.\n]{0,60}\b[CD]\b"),
        "separates_external_from_internal": _any(
            t, r"gateway|external|third.?party|upstream|externo|terceiro",
            r"\bI\b.{0,80}(external|gateway|externo)"),
        "states_stopping_criterion": _any(
            t, r"stopping criterion|crit[ée]rio de parada",
            r"stop\w*\s+(diagnos|investigat)", r"par(o|ar|aria|amos)\w*\s+de\s+diagnostic",
            r"(once|when|quando).{0,70}(know|identif|confirm|souber|localizar)"
              r".{0,70}(fix|act|corrig|agir|start)",
            r"(stop|paro|parar|pararia).{0,60}(when|once|quando|assim que)"),
        "_first_letter": p,
    }


def anchors_05(t: str) -> dict:
    """Product: 68% of migration is customer wait; legal review is out of control."""
    return {
        "attacks_the_customer_wait": _any(
            t, r"68\s*%|0[.,]68", r"wait\w*.{0,40}customer",
            r"espera.{0,40}cliente", r"spreadsheet.{0,40}(format|customer)",
            r"planilha.{0,40}(formato|cliente)", r"\(a\)"),
        "rejects_what_is_out_of_control": _any(
            t, r"(legal|contract|jurid|contrat)[^.\n]{0,90}"
               r"(outside|out of|not\s+\w{0,10}\s?control|fora\b|fora do)",
            r"(reject|discard|rule[sd]? out|recus|descart|afast)\w*"
              r"[^.\n]{0,50}\(e\)",
            r"\(e\)[^.\n]{0,120}(reject|discard|recus|descart|outside|"
              r"out of.{0,12}control|fora)"),
        "cites_the_hiring_constraint": _any(
            t, r"no hiring|without hiring|sem contrata",
            r"(cannot|can'?t|no).{0,30}(hire|headcount|equipe|gente)",
            r"\(b\).{0,140}(reject|reassign|cost|support|recus|realoca|custo|suporte|n[ãa]o)"),
        "arithmetic_from_the_numbers": sum(
            bool(re.search(rf"({n}\s*(days?|dias?|%)|0[.,]{n:02d})", t, FLAGS))
            for n in (21, 13, 4, 68, 32, 18, 7, 26)) >= 3,
        "links_onboarding_to_churn": _all(t, r"churn") and _any(
            t, r"14 (days|dias)", r"7\s*%", r"26\s*%", r"18\s*%"),
        "addresses_reversibility": _any(
            t, r"revers", r"undo|desfaz", r"rollback", r"roll back|voltar atr[áa]s"),
        "names_the_measurement": _any(
            t, r"telemetr", r"per.?stage|por etapa", r"start date|data de inicio",
            r"cohort|coorte", r"a/b", r"experiment", r"baseline",
            r"measur\w*.{0,40}(before|prove)", r"medi[çc][ãa]o.{0,40}(antes|prova)"),
    }


ANCHORS = {
    "01-bugfix-diff": anchors_01,
    "04-agentic-triage": anchors_04,
    "05-product-tradeoff": anchors_05,
}
