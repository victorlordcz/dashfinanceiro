"""Varre a watchlist (lista curada de boas pagadoras de dividendo da B3) e
ranqueia oportunidades FORA da carteira atual do usuário.

Diferente do rebalanceamento, aqui não existe gap de peso-alvo (o ativo não
está na carteira) — o ranking usa a margem CONSERVADORA do preço-teto
projetivo (o cenário pessimista da faixa estatística, não o central), pra
não colocar no topo um ativo cuja tendência de dividendo tem baixa
confiança. É descritivo, não é recomendação de compra.
"""

from core import analise

ANOS_MINIMOS_DIVIDENDO = 2  # filtra quem pagou dividendo só uma vez (pouco histórico)


def _margem_conservadora(a):
    for chave in ("margem_projetivo_pessimista", "margem_projetivo", "margem_retrospectivo"):
        if a.get(chave) is not None:
            return a[chave]
    return None


def buscar_oportunidades(watchlist, carteira_alvo, yield_minimo_padrao, crescimento_max_projetado,
                          forcar_atualizacao=False):
    """Retorna (linhas ordenadas pela margem conservadora do teto, avisos)."""
    candidatos = {t: yield_minimo_padrao for t in watchlist if t not in carteira_alvo}
    if not candidatos:
        return [], []

    analises, avisos = analise.analisar_ativos(
        candidatos, forcar_atualizacao=forcar_atualizacao,
        crescimento_max_projetado=crescimento_max_projetado,
    )

    linhas = []
    for t, a in analises.items():
        if a["anos_com_dividendo"] < ANOS_MINIMOS_DIVIDENDO:
            continue
        margem_usada = _margem_conservadora(a)
        linhas.append(
            {
                "ticker": t.replace(".SA", ""),
                "ticker_completo": t,
                "setor": watchlist.get(t, "-"),
                "preco": a["preco"],
                "desconto_maxima": a["desconto_maxima"],
                "teto_retrospectivo": a["teto_retrospectivo"],
                "margem_retrospectivo": a["margem_retrospectivo"],
                "teto_projetivo": a["teto_projetivo"],
                "margem_projetivo": a["margem_projetivo"],
                "teto_projetivo_pessimista": a["teto_projetivo_pessimista"],
                "margem_projetivo_pessimista": a["margem_projetivo_pessimista"],
                "margem_projetivo_otimista": a["margem_projetivo_otimista"],
                "crescimento_aplicado": a["crescimento_aplicado"],
                "r2_tendencia": a["r2_tendencia"],
                "confianca_tendencia": a["confianca_tendencia"],
                "payout_calculado": a["payout_calculado"],
                "roe": a.get("roe"),
                "pl": a.get("pl"),
                "pvp": a.get("pvp"),
                "anos_com_dividendo": a["anos_com_dividendo"],
                "anos_consecutivos": a.get("anos_consecutivos"),
                "margem_usada": margem_usada,
            }
        )

    linhas.sort(key=lambda x: (x["margem_usada"] is not None, x["margem_usada"]), reverse=True)
    return linhas, avisos
