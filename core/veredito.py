"""Selo de consenso: resume, num rótulo direto + explicação em texto corrido,
os sinais que o resto do app já calcula (margem do preço-teto, confiança da
tendência de dividendo, payout, desconto da máxima, ROE, consistência de
anos pagando dividendo, e o critério de Graham P/L×P/VP).

NÃO é recomendação de compra — é um resumo transparente e baseado em regras
simples (não é IA, não é caixa-preta) dos mesmos números que já aparecem nas
tabelas. Cada frase da explicação remete a um dado que você já pode conferir
na linha do ativo. A decisão final é sempre sua.
"""

LIMITE_ATRATIVO = 2
LIMITE_CAUTELA = -2


def montar_veredito(a):
    """a: dict com as chaves que core.analise/rebalanceamento/screening já
    produzem (margem_projetivo_pessimista, margem_projetivo,
    margem_retrospectivo, confianca_tendencia, payout_calculado,
    desconto_maxima, roe, anos_consecutivos, pl, pvp, ticker). Todas
    opcionais/None, exceto ticker.

    Retorna {"rotulo": str, "cor": "green"|"yellow"|"red", "positivos": [str],
    "negativos": [str], "explicacao": str}.
    """
    positivos = []
    negativos = []

    margem = a.get("margem_projetivo_pessimista")
    origem = "está com margem pessimista de"
    if margem is None:
        margem = a.get("margem_projetivo")
        origem = "está com margem projetada de"
    if margem is None:
        margem = a.get("margem_retrospectivo")
        origem = "está com margem retrospectiva de"

    if margem is not None:
        if margem > 10:
            positivos.append(f"{origem} {margem:+.1f}% — preço bem abaixo do teto calculado")
        elif margem > 0:
            positivos.append(f"{origem} {margem:+.1f}% — preço abaixo do teto calculado")
        elif margem < -10:
            negativos.append(f"{origem} {margem:+.1f}% — preço bem acima do teto calculado")
        else:
            negativos.append(f"{origem} {margem:+.1f}% — preço acima do teto calculado")

    confianca = a.get("confianca_tendencia")
    if confianca == "baixa" and a.get("margem_projetivo") is not None:
        negativos.append("o histórico de dividendo é irregular, então a confiança nessa projeção é baixa")
    elif confianca == "alta":
        positivos.append("a tendência de dividendo é consistente (confiança alta)")

    payout = a.get("payout_calculado")
    if payout is not None:
        if payout > 100:
            negativos.append(f"o payout está em {payout:.0f}% — paga mais dividendo do que lucra")
        elif payout < 60:
            positivos.append(f"o payout está em {payout:.0f}% — folga saudável em relação ao lucro")

    desconto = a.get("desconto_maxima")
    if desconto is not None:
        if desconto > 15:
            positivos.append(f"está {desconto:.1f}% abaixo da máxima de 52 semanas")
        elif desconto < 3:
            negativos.append(f"está só {desconto:.1f}% abaixo da máxima de 52 semanas, perto do topo")

    roe = a.get("roe")
    if roe is not None:
        if roe > 0.15:
            positivos.append(f"tem ROE de {roe * 100:.1f}%, um retorno sobre patrimônio saudável")
        elif roe < 0.05:
            negativos.append(f"tem ROE de {roe * 100:.1f}%, baixo")

    anos_consecutivos = a.get("anos_consecutivos")
    if anos_consecutivos is not None:
        if anos_consecutivos >= 5:
            positivos.append(f"pagou dividendo em {anos_consecutivos} anos seguidos, sem quebrar a sequência")
        elif anos_consecutivos < 2:
            negativos.append(f"só {anos_consecutivos} ano(s) seguido(s) pagando dividendo — histórico recente ou irregular")

    pl, pvp = a.get("pl"), a.get("pvp")
    if pl is not None and pl < 0:
        negativos.append("teve prejuízo no último ano (P/L negativo)")
    elif pl is not None and pvp is not None and pl > 0:
        graham = pl * pvp
        if graham < 22.5:
            positivos.append(f"passa no critério de Graham (P/L×P/VP = {graham:.1f}, abaixo de 22,5)")
        elif graham > 40:
            negativos.append(f"P/L×P/VP de {graham:.1f} — caro nos múltiplos de lucro e patrimônio, bem acima do critério de Graham")

    pontos = len(positivos) - len(negativos)
    if pontos >= LIMITE_ATRATIVO:
        texto, cor = "Parece barato pelos critérios", "green"
    elif pontos <= LIMITE_CAUTELA:
        texto, cor = "Parece caro — cautela", "red"
    else:
        texto, cor = "Nem caro nem barato", "yellow"
    emoji = {"green": "🟢", "yellow": "🟡", "red": "🔴"}[cor]
    rotulo = f"{emoji} {texto}"

    ticker = a.get("ticker", "Esse ativo")
    if positivos and negativos:
        explicacao = (
            f"{ticker}: {'; '.join(positivos)}. Por outro lado, {'; '.join(negativos)}."
        )
    elif positivos:
        explicacao = f"{ticker}: {'; '.join(positivos)}. Nenhum sinal de alerta nos critérios avaliados."
    elif negativos:
        explicacao = f"{ticker}: {'; '.join(negativos)}. Nenhum ponto favorável de destaque nos critérios avaliados."
    else:
        explicacao = f"{ticker}: dados insuficientes (histórico de dividendo curto demais) pra avaliar com confiança."

    return {
        "rotulo": rotulo,
        "texto": texto,
        "cor": cor,
        "positivos": positivos,
        "negativos": negativos,
        "explicacao": explicacao,
    }
