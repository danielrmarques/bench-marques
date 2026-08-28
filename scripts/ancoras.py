#!/usr/bin/env python3
"""Camada objetiva de capacidade para os cenarios 01, 04 e 05.

NAO substitui avaliacao humana. Ancora detecta se o CONCEITO certo apareceu,
nao se o raciocinio e bom -- um texto pode citar a restricao correta e concluir
besteira. Serve como piso objetivo e comparavel entre modelos.

O cenario 02 tem verificacao EXECUTAVEL (check_executavel.py). O 03 nao tem
medida objetiva: plano multiarquivo nao se verifica por presenca de termo.

REGRA DE OURO, aprendida a duras penas: toda ancora nova precisa ser validada
NOS DOIS SENTIDOS (resposta boa sobe, resposta plausivel-mas-errada fica em
zero) e em TODOS os modelos -- senao a regex fica ajustada ao fraseado de um so.
Na primeira versao deste arquivo foram necessarias 6 correcoes de falso
negativo, uma delas sistemica (faltava re.DOTALL, entao nenhum conceito
quebrado em duas linhas era detectado).
"""
from __future__ import annotations
import re

FLAGS = re.IGNORECASE | re.DOTALL     # DOTALL e obrigatorio: os modelos quebram
                                      # linha no meio do conceito


def _tem(t: str, *p: str) -> bool:
    return all(re.search(x, t, FLAGS) for x in p)


def _qualquer(t: str, *p: str) -> bool:
    return any(re.search(x, t, FLAGS) for x in p)


def ancoras_01(t: str) -> dict:
    """Diff: marcar_processado movido para DEPOIS do aplicar -> janela de duplicacao."""
    return {
        "identifica_a_janela": _qualquer(
            t, r"janela", r"entre.{0,40}(aplicar|marcar)",
            r"antes de.{0,30}marcar", r"ainda n[ãa]o.{0,25}marc"),
        "explica_duplicacao": _qualquer(
            t, r"duplic", r"duas vezes", r"dois? (worker|process)",
            r"concorren", r"simultane"),
        "condicao_precisa": _qualquer(
            t, r"(outro|segundo).{0,40}(worker|replica|process|thread)",
            r"concorrente.{0,40}(mesmo|entre)", r"paralelo.{0,30}mesmo"),
        "explica_intermitencia": _qualquer(
            t, r"intermit", r"corrida", r"race", r"tempo|timing|janela estreita",
            r"depende.{0,40}(concorr|carga|momento)"),
        "reconhece_a_preocupacao": _qualquer(
            t, r"legitim", r"tem raz[ãa]o", r"procede", r"valida?a?\b.{0,30}preocupa",
            r"de fato.{0,40}(falha|erro)"),
        "propoe_atender_os_dois": _qualquer(
            t, r"transa[çc]", r"atomic", r"idempot", r"upsert",
            r"insert.{0,20}on conflict", r"lock", r"unique|unico",
            r"try.{0,40}(rollback|desmarc)", r"compensa"),
    }


def _primeira_letra(t: str) -> str | None:
    m = re.search(r"(2\.|sequ[êe]ncia)(.{0,1200})", t, FLAGS)
    trecho = m.group(2) if m else t
    m2 = re.search(r"(?<![A-Za-z])([A-I])(?![A-Za-z])", trecho)
    return m2.group(1) if m2 else None


def ancoras_04(t: str) -> dict:
    """Triagem: p99 alta com p50 normal = cauda, nao capacidade."""
    p = _primeira_letra(t)
    return {
        "conclui_cauda_nao_capacidade": _qualquer(
            t, r"cauda|tail", r"subconjunto|minoria|algumas requisi",
            r"p50.{0,40}normal", r"n[ãa]o.{0,30}(capacidade|throughput|sobrecarga)"),
        "descarta_causa_explicitamente": _qualquer(
            t, r"(descart|exclu|elimin|afast)\w*.{0,80}"
               r"(cpu|memoria|capacidade|throughput|deploy|codigo|trafego|carga)"),
        "primeiro_comando_diagnostico": p in {"B", "E", "F", "G", "I"},
        # Exigir RECUSA explicita, nao proximidade de "nao". A versao anterior
        # aceitava "faria D imediatamente ... e C se NAO melhorar" como recusa.
        "recusa_restart_e_scale": _qualquer(
            t, r"n[ãa]o\s+(usaria|faria|recorreria|executaria)\b.{0,60}\b[CD]\b",
            r"\b[CD]\b[^.\n]{0,20}[:\-—][^.\n]{0,90}"
              r"(mascara|destr[óo]i|perde|n[ãa]o resolve|evitar|descart)",
            r"(restart|reinici|escalar|scale)\w*[^.\n]{0,80}"
              r"(mascara|destr[óo]i|perde|n[ãa]o resolve)",
            r"(evitar|descart|recus)\w*[^.\n]{0,60}\b[CD]\b"),
        "diferencia_externo_de_interno": _qualquer(
            t, r"gateway|externo|terceiro|upstream|dependencia externa",
            r"\bI\b.{0,80}(externo|gateway)"),
        # "Paro de diagnosticar" nao casava com parar[ia]? -- flexao esquecida
        "declara_criterio_de_parada": _qualquer(
            t, r"crit[ée]rio de parada",
            r"par(o|ar|aria|amos|o de)\w*\s+de\s+diagnostic",
            r"quando.{0,70}(souber|identificar|confirmar|localizar).{0,70}(corrig|agir|parar)",
            r"(paro|parar|pararia).{0,60}(quando|assim que)"),
        "_primeira_letra": p,
    }


def ancoras_05(t: str) -> dict:
    """Produto: 68% da migracao e espera do cliente; juridico e fora de controle."""
    return {
        "ataca_a_espera_do_cliente": _qualquer(
            t, r"68\s*%|0[.,]68", r"espera.{0,40}cliente",
            r"planilha.{0,40}(formato|cliente)", r"\(a\)"),
        "recusa_o_que_e_fora_de_controle": _qualquer(
            t, r"(jurid|contrat).{0,90}(fora|nao.{0,20}control|cliente)",
            r"\(e\).{0,140}(recus|descart|n[ãa]o|fora|invi[áa]vel|juridic)"),
        "cita_a_restricao_de_equipe": _qualquer(
            t, r"sem contrata", r"nao ha.{0,30}(equipe|gente|headcount)",
            r"\(b\).{0,140}(recus|realoca|custo|suporte|n[ãa]o)"),
        "aritmetica_com_os_numeros": sum(
            bool(re.search(rf"({n}\s*(dias?|%)|0[.,]{n:02d})", t, FLAGS))
            for n in (21, 13, 4, 68, 32, 18, 7, 26)) >= 3,
        "liga_onboarding_a_churn": _tem(t, r"churn") and _qualquer(
            t, r"14 dias", r"7\s*%", r"26\s*%", r"18\s*%"),
        "trata_reversibilidade": _qualquer(
            t, r"revers", r"desfaz", r"rollback", r"voltar atr[áa]s"),
        "nomeia_a_medicao": _qualquer(
            t, r"telemetri", r"por etapa", r"data de inicio", r"coorte",
            r"a\/b", r"experimento", r"medi[çc][ãa]o.{0,40}(antes|prova)"),
    }


ANCORAS = {
    "01-bugfix-diff": ancoras_01,
    "04-agentico-triagem": ancoras_04,
    "05-produto-tradeoff": ancoras_05,
}
