"""Rebalanceamento da carteira: compara os pesos-alvo definidos pelo usuário
com a carteira atual e sugere onde alocar o aporte do mês.

IMPORTANTE: isso NÃO prevê se uma ação vai subir ou cair, e não é
recomendação de investimento. Só olha a carteira que você já tem, compara
com os pesos-alvo que você definiu, e sugere comprar mais de quem está mais
"atrasado" em relação à meta — combinado com a margem CONSERVADORA do
preço-teto projetivo (o cenário pessimista da faixa, não o central) — para
que o score não recompense uma tendência de dividendo em que o próprio
modelo tem baixa confiança. A decisão final é sempre sua.
"""

from core import config


def _margem_conservadora(a):
    """Prioriza, nessa ordem: margem pessimista da faixa projetiva (mais
    conservadora, exige que a tendência estatística seja robusta o
    suficiente pra ter erro-padrão calculado), depois a margem projetiva
    central, depois a retrospectiva pura."""
    for chave in ("margem_projetivo_pessimista", "margem_projetivo", "margem_retrospectivo"):
        if a.get(chave) is not None:
            return a[chave]
    return None


def gerar_observacao(gap, a):
    """Descreve a situação do ativo — não dá veredito de compra, só relata
    o que os números mostram."""
    if gap > 5:
        parte_peso = "bem abaixo do peso-alvo"
    elif gap > 0:
        parte_peso = "levemente abaixo do peso-alvo"
    elif gap < -5:
        parte_peso = "bem acima do peso-alvo"
    else:
        parte_peso = "próximo do peso-alvo"

    margem_projetivo = a.get("margem_projetivo")
    margem_retrospectivo = a.get("margem_retrospectivo")
    if margem_projetivo is not None:
        confianca = a.get("confianca_tendencia")
        sufixo_confianca = f", confiança {confianca} na tendência" if confianca else ""
        if margem_projetivo > 5:
            parte_teto = f"preço confortavelmente abaixo do teto projetado{sufixo_confianca}"
        elif margem_projetivo > 0:
            parte_teto = f"preço levemente abaixo do teto projetado{sufixo_confianca}"
        else:
            parte_teto = f"preço acima do teto projetado (critério Bazin){sufixo_confianca}"
    elif margem_retrospectivo is not None:
        if margem_retrospectivo > 5:
            parte_teto = "preço confortavelmente abaixo do teto (retrospectivo)"
        elif margem_retrospectivo > 0:
            parte_teto = "preço levemente abaixo do teto (retrospectivo)"
        else:
            parte_teto = "preço acima do teto (retrospectivo)"
    else:
        parte_teto = "sem dividendo suficiente pra calcular teto"

    payout = a.get("payout_calculado")
    alerta_payout = f"; payout ~{payout:.0f}% do lucro (paga mais do que lucra)" if payout is not None and payout > 100 else ""

    return f"{parte_peso}; {parte_teto}{alerta_payout}"


def calcular_prioridade(posicao, carteira_alvo, analises, fator_teto):
    """Calcula o quanto cada ativo está abaixo (ou acima) do peso-alvo e
    combina com a margem conservadora do preço-teto num score de
    priorização."""
    valor_total = sum(
        config.quantidade(posicao, t) * analises[t]["preco"] for t in carteira_alvo if t in analises
    )

    linhas = []
    for t, cfg in carteira_alvo.items():
        if t not in analises:
            continue
        a = analises[t]
        peso_alvo = cfg["peso_alvo"]
        valor_atual = config.quantidade(posicao, t) * a["preco"]
        peso_atual = (valor_atual / valor_total * 100) if valor_total > 0 else 0
        gap = peso_alvo - peso_atual  # positivo = está "devendo" nesse ativo

        margem_usada = _margem_conservadora(a)
        ajuste_teto = margem_usada * fator_teto if margem_usada is not None else 0
        score = gap + ajuste_teto

        linhas.append(
            {
                "ticker": t.replace(".SA", ""),
                "ticker_completo": t,
                "preco": a["preco"],
                "peso_alvo": peso_alvo,
                "peso_atual": round(peso_atual, 1),
                "gap": round(gap, 1),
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
                "anos_consecutivos": a.get("anos_consecutivos"),
                "score": round(score, 1),
                "observacao": gerar_observacao(gap, a),
            }
        )

    linhas.sort(key=lambda x: x["score"], reverse=True)
    return linhas


def sugerir_compra(linhas, orcamento_mes):
    """Distribui o orçamento seguindo a ordem de 'linhas' (já ordenada por
    score), sem deixar nenhum ativo consumir mais de 40% do aporte do mês.
    Cripto é alocada em valor fracionário; ações usam unidades inteiras."""
    orcamento_restante = orcamento_mes
    limite_por_ativo = orcamento_mes * 0.4
    sugestao = []

    for linha in linhas:
        preco = linha["preco"]
        if preco <= 0 or orcamento_restante <= 0:
            continue

        if linha["ticker_completo"] in config.CRIPTO_TICKERS:
            gasto = round(min(orcamento_restante, limite_por_ativo), 2)
            if gasto <= 0:
                continue
            qtd = round(gasto / preco, 8)
            sugestao.append({**linha, "qtd_sugerida": qtd, "gasto": gasto, "fracionado": True})
            orcamento_restante -= gasto
            continue

        if preco > orcamento_restante:
            continue
        qtd = 0
        gasto = 0.0
        while gasto + preco <= min(orcamento_restante, limite_por_ativo):
            qtd += 1
            gasto += preco
        if qtd > 0:
            sugestao.append({**linha, "qtd_sugerida": qtd, "gasto": round(gasto, 2), "fracionado": False})
            orcamento_restante -= gasto

    return sugestao, round(orcamento_restante, 2)
