"""Calendário mensal de dividendos esperados, com base no histórico de
pagamento de cada ativo.

NÃO é previsão de datas exatas — datas de pagamento variam ano a ano (ex:
PETR4 já pagou em meses diferentes em anos diferentes). O que isso mostra é
um padrão histórico: "nos últimos N anos, esse ativo pagou dividendo em
março com que frequência, e quanto isso renderia hoje com a quantidade que
você tem". Ano corrente é excluído por estar incompleto.
"""

from collections import defaultdict
from datetime import datetime

from core import config

MESES_NOMES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
ANOS_HISTORICO_CALENDARIO = 5


def _somas_por_ano_mes(dividendos, anos_historico):
    ano_atual = datetime.now().year
    ano_corte = ano_atual - anos_historico
    somas = defaultdict(float)
    for d in dividendos:
        data = datetime.strptime(d["data"], "%Y-%m-%d")
        if ano_corte <= data.year < ano_atual:
            somas[(data.year, data.month)] += d["valor"]
    return somas, ano_corte, ano_atual


def calcular_calendario_ticker(dividendos, quantidade, anos_historico=ANOS_HISTORICO_CALENDARIO):
    """Retorna {mes (1-12): {media_por_acao, anos_com_pagamento, anos_observados,
    valor_esperado}} só para os meses em que o ativo pagou ao menos uma vez
    na janela observada."""
    somas, ano_corte, ano_atual = _somas_por_ano_mes(dividendos, anos_historico)
    anos_observados = ano_atual - ano_corte
    if anos_observados <= 0:
        return {}

    por_mes = defaultdict(list)
    for (ano, mes), valor in somas.items():
        por_mes[mes].append(valor)

    resultado = {}
    for mes, valores in por_mes.items():
        media_por_acao = sum(valores) / anos_observados
        resultado[mes] = {
            "media_por_acao": round(media_por_acao, 4),
            "anos_com_pagamento": len(valores),
            "anos_observados": anos_observados,
            "valor_esperado": round(media_por_acao * quantidade, 2),
        }
    return resultado


def calcular_calendario_carteira(posicao, dividendos_por_ticker, anos_historico=ANOS_HISTORICO_CALENDARIO):
    """dividendos_por_ticker: {ticker: [{"data":..., "valor":...}, ...]}.

    Retorna (por_ticker, totais_por_mes) considerando só ativos com
    quantidade > 0 na posição."""
    por_ticker = {}
    totais_por_mes = {m: 0.0 for m in range(1, 13)}

    for ticker, dividendos in dividendos_por_ticker.items():
        qtd = config.quantidade(posicao, ticker)
        if qtd <= 0:
            continue
        cal = calcular_calendario_ticker(dividendos, qtd, anos_historico)
        if not cal:
            continue
        por_ticker[ticker] = cal
        for mes, info in cal.items():
            totais_por_mes[mes] += info["valor_esperado"]

    totais_por_mes = {m: round(v, 2) for m, v in totais_por_mes.items()}
    return por_ticker, totais_por_mes
