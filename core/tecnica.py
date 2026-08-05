"""Indicadores técnicos e leitura de padrões de curto/médio prazo.

Camada TOTALMENTE SEPARADA do resto do app: nada aqui entra no Veredito ou
no Score que decide rebalanceamento e sugestão de compra — isso é contexto
visual pra quem quer aplicar sua própria leitura técnica em cima do gráfico
(médias móveis, RSI, suporte/resistência e uma leitura do "Power of Three"
do ICT), não uma segunda fonte de recomendação.

Sobre o "Power of Three" (PO3 / Acumulação-Manipulação-Distribuição): é um
conceito de análise técnica de curto prazo (ICT — Inner Circle Trader),
popular em comunidades de trading mas sem validação estatística acadêmica,
e sem uma definição 100% mecânica única mesmo entre quem o usa — cada
trader lê o gráfico com um grau de discricionariedade. A implementação
abaixo é UMA operacionalização objetiva e documentada da ideia central
(faixa de consolidação → varredura de liquidez de um lado → expansão para
o lado oposto), não "a" definição oficial, porque uma definição oficial
única não existe. Trate como uma lente de leitura, não como sinal de compra
— principalmente porque isso foi desenhado pra gráfico diário/semanal, e o
ICT original é pensado pra intraday (minutos a poucas horas).
"""

import pandas as pd

MA_CURTA = 50
MA_LONGA = 200
RSI_PERIODO = 14


def _para_dataframe(precos_diarios):
    df = pd.DataFrame(precos_diarios)
    df["data"] = pd.to_datetime(df["data"])
    df = df.set_index("data").sort_index()
    return df.rename(
        columns={"abertura": "Open", "maxima": "High", "minima": "Low", "fechamento": "Close"}
    )


def calcular_indicadores(precos_diarios):
    """OHLC + médias móveis (50/200) + RSI(14)."""
    df = _para_dataframe(precos_diarios)
    df["MA50"] = df["Close"].rolling(MA_CURTA, min_periods=1).mean()
    df["MA200"] = df["Close"].rolling(MA_LONGA, min_periods=1).mean()

    delta = df["Close"].diff()
    ganho = delta.clip(lower=0)
    perda = -delta.clip(upper=0)
    media_ganho = ganho.rolling(RSI_PERIODO).mean()
    media_perda = perda.rolling(RSI_PERIODO).mean()
    rs = media_ganho / media_perda.replace(0, float("nan"))
    df["RSI14"] = 100 - (100 / (1 + rs))
    return df


def identificar_suporte_resistencia(df, janela=10, n_niveis=4):
    """Topos/fundos locais (maior/menor que os `janela` candles de cada
    lado). Retorna (suportes, resistencias), mais recentes primeiro."""
    maximas_locais = df["High"][df["High"] == df["High"].rolling(janela * 2 + 1, center=True).max()].dropna()
    minimas_locais = df["Low"][df["Low"] == df["Low"].rolling(janela * 2 + 1, center=True).min()].dropna()

    resistencias = [
        {"data": str(idx.date()), "preco": round(float(v), 2)}
        for idx, v in maximas_locais.sort_index(ascending=False).items()
    ][:n_niveis]
    suportes = [
        {"data": str(idx.date()), "preco": round(float(v), 2)}
        for idx, v in minimas_locais.sort_index(ascending=False).items()
    ][:n_niveis]
    return suportes, resistencias


def identificar_fases_po3(df, janela_consolidacao=12, limiar_range_pct=8.0, janela_confirmacao=15):
    """Varre o histórico procurando o padrão Acumulação → Manipulação →
    Distribuição:

    1. ACUMULAÇÃO: `janela_consolidacao` candles seguidos com amplitude
       (máxima−mínima) menor que `limiar_range_pct`% do preço médio do
       período — o preço "andou de lado".
    2. MANIPULAÇÃO: nos candles seguintes, o preço rompe um lado dessa
       faixa (mínima abaixo da faixa, ou máxima acima) e FECHA de volta
       dentro dela em seguida — uma varredura que não se sustenta.
    3. DISTRIBUIÇÃO: dentro da janela de confirmação após a manipulação, o
       preço fecha além do lado OPOSTO da faixa — confirma expansão na
       direção contrária à varredura.

    Retorna uma lista de ciclos (mais recente primeiro); cada um traz se a
    distribuição foi ou não confirmada.
    """
    if len(df) < janela_consolidacao + 2:
        return []

    highs = df["High"].to_numpy()
    lows = df["Low"].to_numpy()
    closes = df["Close"].to_numpy()
    datas = df.index
    n = len(df)

    ciclos = []
    i = 0
    while i + janela_consolidacao < n:
        janela_high = highs[i:i + janela_consolidacao]
        janela_low = lows[i:i + janela_consolidacao]
        faixa_alta = janela_high.max()
        faixa_baixa = janela_low.min()
        preco_medio = (faixa_alta + faixa_baixa) / 2
        amplitude_pct = (faixa_alta - faixa_baixa) / preco_medio * 100 if preco_medio > 0 else 999

        if amplitude_pct > limiar_range_pct:
            i += 1
            continue

        fim_acumulacao = i + janela_consolidacao
        manipulacao = None
        for j in range(fim_acumulacao, min(fim_acumulacao + janela_confirmacao, n)):
            if lows[j] < faixa_baixa and closes[j] >= faixa_baixa:
                manipulacao = {"tipo": "baixa", "indice": j}
                break
            if highs[j] > faixa_alta and closes[j] <= faixa_alta:
                manipulacao = {"tipo": "alta", "indice": j}
                break

        if manipulacao is None:
            i = fim_acumulacao
            continue

        distribuicao = None
        inicio_busca = manipulacao["indice"] + 1
        for k in range(inicio_busca, min(inicio_busca + janela_confirmacao, n)):
            if manipulacao["tipo"] == "baixa" and closes[k] > faixa_alta:
                distribuicao = {"indice": k, "direcao": "alta"}
                break
            if manipulacao["tipo"] == "alta" and closes[k] < faixa_baixa:
                distribuicao = {"indice": k, "direcao": "baixa"}
                break

        ciclos.append({
            "acumulacao_inicio": str(datas[i].date()),
            "acumulacao_fim": str(datas[fim_acumulacao - 1].date()),
            "faixa_alta": round(float(faixa_alta), 2),
            "faixa_baixa": round(float(faixa_baixa), 2),
            "manipulacao_data": str(datas[manipulacao["indice"]].date()),
            "manipulacao_tipo": manipulacao["tipo"],
            "distribuicao_confirmada": distribuicao is not None,
            "distribuicao_data": str(datas[distribuicao["indice"]].date()) if distribuicao else None,
            "distribuicao_direcao": distribuicao["direcao"] if distribuicao else None,
        })

        i = (distribuicao["indice"] if distribuicao else manipulacao["indice"]) + 1

    return list(reversed(ciclos))
