"""Combina dados de mercado (core.dados) com o cálculo de preço-teto
(core.preco_teto) num único resultado por ativo. Usado tanto pelo
rebalanceamento (ativos da carteira) quanto pelo screening (watchlist).
"""

from core import dados as dados_mod
from core import preco_teto as teto_mod


def analisar_ativos(tickers_com_yield, forcar_atualizacao=False, crescimento_max_projetado=20.0):
    """tickers_com_yield: dict {ticker: yield_minimo}.

    Retorna (analises: dict, avisos: list[str]). `analises[ticker]` traz
    preço atual, desconto da máxima de 52 semanas e as duas variantes do
    preço-teto (retrospectivo e projetivo).
    """
    brutos, avisos = dados_mod.buscar_varios(list(tickers_com_yield.keys()), forcar_atualizacao)

    analises = {}
    for ticker, bruto in brutos.items():
        preco_atual = bruto["preco_atual"]
        maxima_52s = bruto["maxima_52s"]
        yield_minimo = tickers_com_yield[ticker]
        fundamentos = bruto.get("fundamentos") or {}

        teto_info = teto_mod.calcular_preco_teto(
            preco_atual, bruto["dividendos"], yield_minimo, crescimento_max_projetado,
            trailing_eps=fundamentos.get("trailing_eps"),
        )

        analises[ticker] = {
            "preco": round(preco_atual, 2),
            "desconto_maxima": round((1 - preco_atual / maxima_52s) * 100, 1),
            "yield_minimo": yield_minimo,
            "roe": fundamentos.get("roe"),
            "pl": fundamentos.get("pl"),
            "pvp": fundamentos.get("pvp"),
            **teto_info,
        }

    return analises, avisos
