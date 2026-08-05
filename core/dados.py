"""Camada de acesso a dados de mercado (Yahoo Finance) com cache em disco.

Escanear a watchlist inteira (~40-60 tickers) a cada rerun do Streamlit sem
cache seria lento e esbarra em rate-limit do Yahoo. Cada ticker é cacheado
em cache/<ticker>.json com timestamp; se a chamada de rede falhar, cai de
volta pro cache antigo (mesmo vencido) em vez de quebrar o app.
"""

import json
import os
import time

import pandas as pd
import yfinance as yf

from core import config

CACHE_DIR = os.path.join(config.BASE_DIR, "cache")

MOEDAS_SUPORTADAS = {"BRL", "USD"}


def _caminho_cache(ticker):
    nome_seguro = ticker.replace("/", "_")
    return os.path.join(CACHE_DIR, f"{nome_seguro}.json")


def _ler_cache(ticker):
    caminho = _caminho_cache(ticker)
    if not os.path.exists(caminho):
        return None
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def _salvar_cache(ticker, dados):
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(_caminho_cache(ticker), "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False)


def _cache_valido(entrada, ttl_horas):
    if entrada is None:
        return False
    idade_horas = (time.time() - entrada["buscado_em"]) / 3600
    return idade_horas < ttl_horas


TICKER_FX_USD_BRL = "BRL=X"


def _taxa_usd_brl(ttl_horas):
    """Cotação USD->BRL, cacheada à parte (reaproveitada por qualquer ticker
    cotado em dólar, ex: ações americanas ou BTC-USD). Cai pro cache antigo
    se a rede falhar."""
    cache_atual = _ler_cache(TICKER_FX_USD_BRL)
    if _cache_valido(cache_atual, ttl_horas):
        return cache_atual["taxa"]
    try:
        hist = yf.Ticker(TICKER_FX_USD_BRL).history(period="5d")
        taxa = float(hist["Close"].iloc[-1])
        _salvar_cache(TICKER_FX_USD_BRL, {"buscado_em": time.time(), "taxa": taxa})
        return taxa
    except Exception:
        if cache_atual is not None:
            return cache_atual["taxa"]
        raise


def _buscar_fundamentos(info):
    """Lucro por ação e indicadores de qualidade, usados pra checar se o
    dividendo pago é sustentável (payout vs lucro). Best-effort: nem todo
    ticker tem esses campos preenchidos no Yahoo Finance, então qualquer
    ausência vira None em vez de quebrar a busca do resto."""
    return {
        "trailing_eps": info.get("trailingEps"),
        "roe": info.get("returnOnEquity"),
        "divida_patrimonio": info.get("debtToEquity"),
        "pl": info.get("trailingPE"),
        "pvp": info.get("priceToBook"),
    }


def _buscar_do_yahoo(ticker):
    """Busca histórico de 6 anos + dividendos + fundamentos direto do Yahoo
    Finance, convertendo tudo pra BRL quando o ativo é cotado em dólar (ex:
    ações americanas como KO, JNJ, ou BTC-USD) — sem isso, o rebalanceamento
    e o calendário de dividendos ficariam errados ao misturar moedas na
    mesma carteira.

    6 anos de histórico de preço (não só 1) porque o preço-teto projetivo
    precisa de vários anos de dividendo pra calcular a tendência.
    """
    tk = yf.Ticker(ticker)
    hist = tk.history(period="6y")
    if hist.empty:
        return None

    # Não engolimos exceção aqui de propósito: se get_info() falhar, não temos
    # como saber a moeda do ticker, e assumir "BRL" por padrão seria perigoso
    # pra um ticker estrangeiro (guardaria o preço em dólar como se já
    # estivesse em reais, sem aviso nenhum). Deixa propagar pro try/except de
    # buscar_dados_ativo, que cai pro cache antigo ou reporta o erro — mais
    # seguro que adivinhar a moeda errado.
    info = tk.get_info()

    divs = tk.dividends
    dividendos = [
        {"data": str(data.date()), "valor": float(valor)} for data, valor in divs.items()
    ]
    # OHLC completo (não só fechamento) — a aba técnica precisa de
    # máxima/mínima/abertura pra desenhar candlestick e detectar padrões
    # (suporte/resistência, rompimentos). ~2 anos (520 pregões) é o bastante
    # pra isso sem carregar o histórico de 6 anos inteiro.
    precos_diarios = [
        {
            "data": str(idx.date()),
            "abertura": float(row["Open"]),
            "maxima": float(row["High"]),
            "minima": float(row["Low"]),
            "fechamento": float(row["Close"]),
        }
        for idx, row in hist.tail(520).iterrows()
    ]
    preco_atual = float(hist["Close"].iloc[-1])
    maxima_52s = float(hist["Close"].tail(260).max())
    fundamentos = _buscar_fundamentos(info)

    moeda = info.get("currency") or "BRL"
    if moeda == "USD":
        settings = config.carregar_settings()
        taxa = _taxa_usd_brl(settings["cache_ttl_horas"])
        preco_atual *= taxa
        maxima_52s *= taxa
        for p in precos_diarios:
            p["abertura"] *= taxa
            p["maxima"] *= taxa
            p["minima"] *= taxa
            p["fechamento"] *= taxa
        for d in dividendos:
            d["valor"] *= taxa
        if fundamentos["trailing_eps"] is not None:
            fundamentos["trailing_eps"] *= taxa

    return {
        "buscado_em": time.time(),
        "preco_atual": preco_atual,
        "maxima_52s": maxima_52s,
        "dividendos": dividendos,
        "precos_diarios": precos_diarios,
        "fundamentos": fundamentos,
        "moeda": moeda,
    }


def _aviso_moeda_nao_suportada(ticker, dados):
    moeda = dados.get("moeda")
    if moeda and moeda not in MOEDAS_SUPORTADAS:
        return f"{ticker} cotado em {moeda} — só USD é convertido automaticamente pra BRL, valores podem estar incorretos"
    return None


def buscar_dados_ativo(ticker, forcar_atualizacao=False):
    """Retorna os dados de um ativo, usando cache quando possível.

    Em caso de erro de rede, cai pro cache antigo (mesmo vencido) se existir,
    em vez de derrubar o app inteiro.
    """
    settings = config.carregar_settings()
    ttl_horas = settings["cache_ttl_horas"]

    cache_atual = _ler_cache(ticker)
    if not forcar_atualizacao and _cache_valido(cache_atual, ttl_horas):
        return cache_atual, _aviso_moeda_nao_suportada(ticker, cache_atual)

    try:
        dados = _buscar_do_yahoo(ticker)
        if dados is None:
            if cache_atual is not None:
                return cache_atual, f"sem dados novos de {ticker}, usando cache antigo"
            return None, f"não achei dados de {ticker}"
        _salvar_cache(ticker, dados)
        return dados, _aviso_moeda_nao_suportada(ticker, dados)
    except Exception as e:
        if cache_atual is not None:
            return cache_atual, f"erro ao atualizar {ticker} ({e}), usando cache antigo"
        return None, f"erro ao buscar {ticker}: {e}"


def buscar_varios(tickers, forcar_atualizacao=False):
    """Busca dados de vários tickers. Retorna (dados: dict, avisos: list[str])."""
    dados = {}
    avisos = []
    for t in tickers:
        resultado, aviso = buscar_dados_ativo(t, forcar_atualizacao=forcar_atualizacao)
        if resultado is not None:
            dados[t] = resultado
        if aviso:
            avisos.append(aviso)
    return dados, avisos
