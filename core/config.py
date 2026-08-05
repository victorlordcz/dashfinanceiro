"""Carrega e salva os arquivos de configuração editáveis (JSON) do app.

Nenhuma constante de carteira/watchlist fica hardcoded em código — tudo
mora nesses JSONs para que a interface Streamlit possa editar sem precisar
mexer em Python.
"""

import json
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ARQUIVO_CARTEIRA_ALVO = os.path.join(BASE_DIR, "carteira_alvo.json")
ARQUIVO_POSICAO = os.path.join(BASE_DIR, "minha_posicao.json")
ARQUIVO_POSICAO_ANTIGO = os.path.join(BASE_DIR, "minha_carteira.json")
ARQUIVO_WATCHLIST = os.path.join(BASE_DIR, "watchlist.json")
ARQUIVO_SETTINGS = os.path.join(BASE_DIR, "settings.json")

# Cripto entra em valor fracionário (não em unidades inteiras) nas sugestões de compra.
CRIPTO_TICKERS = {"BTC-BRL", "BTC-USD"}

SETOR_PADRAO = "Não classificado"
TIPOS_ATIVO = ["Ação B3", "BDR/Ação Internacional", "ETF", "FII", "Cripto", "Outro"]

CARTEIRA_ALVO_PADRAO = {
    "ITSA4.SA": {"peso_alvo": 15, "yield_minimo": 6.0, "setor": "Holding", "tipo": "Ação B3"},
    "BBDC4.SA": {"peso_alvo": 12, "yield_minimo": 6.0, "setor": "Bancos", "tipo": "Ação B3"},
    "CMIG3.SA": {"peso_alvo": 10, "yield_minimo": 6.0, "setor": "Elétricas", "tipo": "Ação B3"},
    "PETR4.SA": {"peso_alvo": 15, "yield_minimo": 8.0, "setor": "Petróleo e Gás", "tipo": "Ação B3"},
    "BBSE3.SA": {"peso_alvo": 13, "yield_minimo": 6.0, "setor": "Seguros", "tipo": "Ação B3"},
    "PSSA3.SA": {"peso_alvo": 13, "yield_minimo": 6.0, "setor": "Seguros", "tipo": "Ação B3"},
    "KLBN4.SA": {"peso_alvo": 7, "yield_minimo": 6.0, "setor": "Papel e Celulose", "tipo": "Ação B3"},
    "COCA34.SA": {"peso_alvo": 10, "yield_minimo": 6.0, "setor": "Internacional (USD)", "tipo": "BDR/Ação Internacional"},
    "BTC-BRL": {"peso_alvo": 5, "yield_minimo": 6.0, "setor": "Cripto", "tipo": "Cripto"},
}

# Lista curada de boas pagadoras de dividendo da B3, usada para sugerir
# compras fora da carteira atual. Editável livremente pela UI depois.
WATCHLIST_PADRAO = {
    "BBAS3.SA": "Bancos",
    "SANB11.SA": "Bancos",
    "ITUB4.SA": "Bancos",
    "BPAC11.SA": "Bancos",
    "TAEE11.SA": "Elétricas",
    "CPLE3.SA": "Elétricas",
    "EGIE3.SA": "Elétricas",
    "ENGI11.SA": "Elétricas",
    "CMIG4.SA": "Elétricas",
    "AURE3.SA": "Elétricas",
    "ISAE4.SA": "Elétricas",
    "SBSP3.SA": "Saneamento",
    "SAPR11.SA": "Saneamento",
    "CSMG3.SA": "Saneamento",
    "VIVT3.SA": "Telecom",
    "TIMS3.SA": "Telecom",
    "BBSE3.SA": "Seguros",
    "PSSA3.SA": "Seguros",
    "CXSE3.SA": "Seguros",
    "WIZC3.SA": "Seguros",
    "ITSA4.SA": "Holding",
    "BMGB4.SA": "Bancos",
    "ABCB4.SA": "Bancos",
    "BRSR6.SA": "Bancos",
    "PETR4.SA": "Petróleo e Gás",
    "PETR3.SA": "Petróleo e Gás",
    "VALE3.SA": "Mineração",
    "GGBR4.SA": "Siderurgia",
    "CSNA3.SA": "Siderurgia",
    "KLBN4.SA": "Papel e Celulose",
    "SUZB3.SA": "Papel e Celulose",
    "UNIP6.SA": "Química",
    "FESA4.SA": "Siderurgia",
    "TASA4.SA": "Siderurgia",
    "CGRA4.SA": "Vestuário",
    "GRND3.SA": "Vestuário",
    "LEVE3.SA": "Autopeças",
    "FLRY3.SA": "Saúde",
    "ALUP11.SA": "Elétricas",
    "CPFE3.SA": "Elétricas",
    "EQTL3.SA": "Elétricas",
    "TGMA3.SA": "Logística",
    "POMO4.SA": "Bens de Capital",
    "ROMI3.SA": "Bens de Capital",
    # Ações dos EUA (cotadas em USD, convertidas pra BRL automaticamente).
    "KO": "Internacional (USD)",
    "JNJ": "Internacional (USD)",
    "PG": "Internacional (USD)",
    "PEP": "Internacional (USD)",
    "MMM": "Internacional (USD)",
    "O": "Internacional (USD)",
}

SETTINGS_PADRAO = {
    "yield_minimo_padrao": 6.0,
    "fator_teto": 0.5,
    "crescimento_max_projetado": 20.0,
    "cache_ttl_horas": 12,
}


def _ler_json(caminho, padrao):
    if os.path.exists(caminho):
        with open(caminho, encoding="utf-8") as f:
            return json.load(f)
    return padrao


def _salvar_json(caminho, dados):
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(dados, f, indent=2, ensure_ascii=False)


def _inferir_tipo(ticker):
    """Chute razoável de tipo de ativo a partir do formato do ticker —
    editável depois pelo usuário, isso é só o valor inicial."""
    if ticker in CRIPTO_TICKERS:
        return "Cripto"
    if not ticker.endswith(".SA"):
        return "BDR/Ação Internacional"
    return "Ação B3"


def _inferir_setor(ticker):
    """Tenta achar o setor na watchlist curada (que já tem essa informação);
    se não achar, marca como não classificado — o usuário edita na mão."""
    return WATCHLIST_PADRAO.get(ticker) or _ler_json(ARQUIVO_WATCHLIST, {}).get(ticker, SETOR_PADRAO)


def _normalizar_carteira_alvo(carteira_bruta):
    """Garante que todo ticker tenha peso_alvo, yield_minimo, setor e tipo —
    migra automaticamente entradas antigas (de antes desses dois campos
    existirem) inferindo um valor inicial razoável."""
    normalizada = {}
    for ticker, cfg in carteira_bruta.items():
        normalizada[ticker] = {
            "peso_alvo": cfg.get("peso_alvo", 0.0),
            "yield_minimo": cfg.get("yield_minimo", SETTINGS_PADRAO["yield_minimo_padrao"]),
            "setor": cfg.get("setor") or _inferir_setor(ticker),
            "tipo": cfg.get("tipo") or _inferir_tipo(ticker),
        }
    return normalizada


def carregar_carteira_alvo():
    return _normalizar_carteira_alvo(_ler_json(ARQUIVO_CARTEIRA_ALVO, dict(CARTEIRA_ALVO_PADRAO)))


def salvar_carteira_alvo(carteira_alvo):
    _salvar_json(ARQUIVO_CARTEIRA_ALVO, carteira_alvo)


def carregar_watchlist():
    return _ler_json(ARQUIVO_WATCHLIST, dict(WATCHLIST_PADRAO))


def salvar_watchlist(watchlist):
    _salvar_json(ARQUIVO_WATCHLIST, watchlist)


def carregar_settings():
    settings = dict(SETTINGS_PADRAO)
    settings.update(_ler_json(ARQUIVO_SETTINGS, {}))
    return settings


def salvar_settings(settings):
    _salvar_json(ARQUIVO_SETTINGS, settings)


def _normalizar_posicao(posicao_bruta):
    """Cada ativo vira {"quantidade": n, "preco_medio": p}. Aceita o formato
    bem antigo (minha_carteira.json: ticker -> número puro) e o formato
    intermediário (minha_posicao.json sem preço médio), convertendo os dois
    pro formato atual sem perder a quantidade já registrada."""
    normalizada = {}
    for ticker, valor in posicao_bruta.items():
        if isinstance(valor, dict):
            normalizada[ticker] = {
                "quantidade": valor.get("quantidade", 0),
                "preco_medio": valor.get("preco_medio", 0.0),
            }
        else:
            normalizada[ticker] = {"quantidade": valor, "preco_medio": 0.0}
    return normalizada


def carregar_posicao():
    """Lê quantas unidades você já tem de cada ativo e o preço médio pago.

    Migra automaticamente o formato antigo (minha_carteira.json, ou um
    minha_posicao.json de uma versão anterior sem preço médio) na primeira
    leitura.
    """
    if not os.path.exists(ARQUIVO_POSICAO) and os.path.exists(ARQUIVO_POSICAO_ANTIGO):
        posicao_antiga = _normalizar_posicao(_ler_json(ARQUIVO_POSICAO_ANTIGO, {}))
        salvar_posicao(posicao_antiga)
        return posicao_antiga
    return _normalizar_posicao(_ler_json(ARQUIVO_POSICAO, {}))


def salvar_posicao(posicao):
    _salvar_json(ARQUIVO_POSICAO, posicao)


def quantidade(posicao, ticker):
    return posicao.get(ticker, {}).get("quantidade", 0)


def preco_medio(posicao, ticker):
    return posicao.get(ticker, {}).get("preco_medio", 0.0)
