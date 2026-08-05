"""Backtest histórico: simula ter seguido este método (rebalanceamento +
preço-teto Bazin) mês a mês no passado, com os ativos que você tem hoje, e
compara o resultado com o Ibovespa, com 120% do CDI e com a poupança (dados
oficiais do Banco Central, série SGS).

IMPORTANTE — isso é uma checagem retrospectiva de uma hipótese, não uma
previsão: "se eu tivesse usado essa régua nos últimos N anos, o que teria
acontecido". Desempenho passado não garante nada sobre o futuro.

Simplificações conhecidas (reportadas como avisos quando relevantes):
  - Os pesos-alvo e o yield mínimo usados são os de HOJE, aplicados
    retroativamente — na vida real você provavelmente não tinha esses
    ativos nem esses critérios há 5 anos.
  - O Ibovespa aqui é índice de PREÇO, sem dividendos reinvestidos — o
    retorno total real do índice, com dividendos, seria maior do que o
    mostrado. Já a carteira simulada reinveste os dividendos recebidos no
    aporte do mês seguinte, então a comparação favorece um pouco a carteira.
  - Fundamentos (ROE, payout) não entram na simulação — eles não afetam a
    pontuação de compra (só o texto do veredito), e buscá-los mês a mês
    seria lento sem ganho real de fidelidade.
"""

import json
import os
import time
from datetime import datetime, timedelta

import pandas as pd
import requests
import yfinance as yf

from core import config, preco_teto, rebalanceamento

CACHE_DIR = os.path.join(config.BASE_DIR, "cache_backtest")
TICKER_BENCHMARK = "^BVSP"
CODIGO_BCB_CDI = 12          # série SGS oficial do Banco Central — CDI diário (%/dia)
CODIGO_BCB_POUPANCA = 196    # série SGS oficial — poupança regra nova, mensal (%/mês)
PERCENTUAL_CDI_COMPARACAO = 1.2  # "120% do CDI", referência comum de renda fixa conservadora
TTL_HORAS = 24 * 7  # histórico de anos não muda de hora em hora
ANOS_PADRAO = 5


def _caminho_cache(nome):
    return os.path.join(CACHE_DIR, f"{nome.replace('/', '_').replace('^', '_')}.json")


def _ler_cache(nome):
    caminho = _caminho_cache(nome)
    if not os.path.exists(caminho):
        return None
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def _salvar_cache(nome, dados):
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(_caminho_cache(nome), "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False)


def _cache_valido(entrada):
    if entrada is None:
        return False
    return (time.time() - entrada["buscado_em"]) / 3600 < TTL_HORAS


def _serie_para_dict(serie):
    return {str(idx.date()): float(v) for idx, v in serie.items()}


def _dict_para_serie(d):
    return pd.Series({pd.Timestamp(k): v for k, v in d.items()}).sort_index()


def _serie_fx_usd_brl(forcar_atualizacao=False):
    cache = _ler_cache("FX_USD_BRL")
    if not forcar_atualizacao and _cache_valido(cache):
        return _dict_para_serie(cache["precos"])
    hist = yf.Ticker("BRL=X").history(period="max")
    serie = hist["Close"]
    _salvar_cache("FX_USD_BRL", {"buscado_em": time.time(), "precos": _serie_para_dict(serie)})
    return serie.set_axis(pd.to_datetime(serie.index.date))


def _serie_bcb(codigo, forcar_atualizacao=False, anos_janela=10):
    """Série histórica oficial do Banco Central (SGS) — ex: CDI (série 12,
    taxa diária) ou poupança (série 196, taxa mensal). Retorna a taxa em %
    (não decimal) por período, indexada por data. Cai pro cache antigo se a
    API do BCB falhar.

    Séries diárias (como o CDI) só aceitam consulta com janela de no máximo
    10 anos — sem `dataInicial`/`dataFinal` a API recusa com HTTP 406. Como
    o backtest também não vai além de 10 anos, essa janela cobre qualquer
    período que a UI oferece.
    """
    nome_cache = f"BCB_{codigo}"
    cache = _ler_cache(nome_cache)
    if not forcar_atualizacao and _cache_valido(cache):
        return _dict_para_serie(cache["taxas"])

    try:
        hoje = datetime.now()
        inicio = hoje - timedelta(days=365 * anos_janela)
        url = (
            f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json"
            f"&dataInicial={inicio.strftime('%d/%m/%Y')}&dataFinal={hoje.strftime('%d/%m/%Y')}"
        )
        resposta = requests.get(url, timeout=30)
        resposta.raise_for_status()
        dados_brutos = resposta.json()
        taxas = {
            pd.Timestamp(datetime.strptime(d["data"], "%d/%m/%Y").date()): float(d["valor"])
            for d in dados_brutos
        }
        serie = pd.Series(taxas).sort_index()
        _salvar_cache(nome_cache, {"buscado_em": time.time(), "taxas": _serie_para_dict(serie)})
        return serie
    except Exception:
        if cache is not None:
            return _dict_para_serie(cache["taxas"])
        raise


def _indice_diario_composto(taxas_pct_dia, multiplicador=1.0):
    """Compõe uma taxa diária (%) dia a dia, começando de 1.0 — dá o valor
    acumulado de R$1 investido desde o início da série. `multiplicador`
    escala a taxa antes de compor (ex: 1.2 pra simular '120% do CDI', do
    jeito que produtos de renda fixa realmente são precificados no Brasil)."""
    taxas_ordenadas = taxas_pct_dia.sort_index()
    return (1 + taxas_ordenadas / 100 * multiplicador).cumprod()


def _indice_mensal_composto(taxas_pct_mes):
    """Mesma ideia, mas pra série mensal (poupança) — cada linha já é a taxa
    do período inteiro, não precisa multiplicador de %120 (poupança não
    funciona nesse formato de produto)."""
    taxas_ordenadas = taxas_pct_mes.sort_index()
    return (1 + taxas_ordenadas / 100).cumprod()


def _simular_indice_com_aporte(indice, aporte_mensal, datas_mensais):
    """Mesma lógica de DCA usada pro Ibovespa: a cada mês, compra uma fração
    do 'índice' com o aporte, e acumula. `indice` já vem composto (base
    crescente a partir de 1.0)."""
    unidades = 0.0
    valores = []
    for data_mes in datas_mensais:
        sub = indice[indice.index <= data_mes]
        if sub.empty:
            valores.append(None)
            continue
        valor_indice = float(sub.iloc[-1])
        if valor_indice <= 0:
            valores.append(None)
            continue
        unidades += aporte_mensal / valor_indice
        valores.append(round(unidades * valor_indice, 2))
    return valores


def _buscar_historico_ticker(ticker, forcar_atualizacao=False):
    """Preço + dividendos desde o início disponível (não limitado aos 6 anos
    do cache normal usado no resto do app), convertido pra BRL dia-a-dia se
    cotado em dólar (usa a cotação do câmbio NAQUELE dia, não a de hoje —
    senão o backtest de um ativo em dólar ficaria com a régua toda torta).
    """
    cache = _ler_cache(ticker)
    if not forcar_atualizacao and _cache_valido(cache):
        return {
            "moeda": cache["moeda"],
            "precos": _dict_para_serie(cache["precos"]),
            "dividendos": cache["dividendos"],
        }

    tk = yf.Ticker(ticker)
    hist = tk.history(period="max")
    if hist.empty:
        raise ValueError("sem histórico de preço")

    info = tk.get_info()
    moeda = info.get("currency") or "BRL"

    precos = hist["Close"].copy()
    precos.index = pd.to_datetime(precos.index.date)
    divs = tk.dividends
    dividendos = [{"data": str(d.date()), "valor": float(v)} for d, v in divs.items()]

    if moeda == "USD":
        fx = _serie_fx_usd_brl(forcar_atualizacao)
        fx_alinhada = fx.reindex(precos.index, method="ffill").bfill()
        precos = precos * fx_alinhada
        if dividendos:
            fx_por_data = {str(idx.date()): v for idx, v in fx_alinhada.items()}
            for d in dividendos:
                # taxa do dia mais próximo já conhecido até a data do dividendo
                candidatos = [k for k in fx_por_data if k <= d["data"]]
                taxa = fx_por_data[max(candidatos)] if candidatos else fx_alinhada.iloc[0]
                d["valor"] *= taxa

    _salvar_cache(ticker, {
        "buscado_em": time.time(),
        "moeda": moeda,
        "precos": _serie_para_dict(precos),
        "dividendos": dividendos,
    })
    return {"moeda": moeda, "precos": precos, "dividendos": dividendos}


def _preco_ate(serie_precos, data):
    sub = serie_precos[serie_precos.index <= data]
    return float(sub.iloc[-1]) if not sub.empty else None


def _maxima_52s_ate(serie_precos, data):
    corte = data - timedelta(days=365)
    sub = serie_precos[(serie_precos.index > corte) & (serie_precos.index <= data)]
    return float(sub.max()) if not sub.empty else None


def simular_carteira(carteira_alvo, aporte_mensal, fator_teto, crescimento_max_projetado,
                      anos=ANOS_PADRAO, forcar_atualizacao=False):
    """Roda a simulação mês a mês. Retorna (df_resultado, avisos, alocacao_final).

    df_resultado tem index de datas mensais e colunas: valor_carteira,
    aportado_acumulado, dividendos_recebidos_acumulado, valor_benchmark
    (Ibovespa), valor_cdi120 (120% do CDI) e valor_poupanca — todos simulando
    o mesmo aporte mensal, pra comparação de maçãs com maçãs.
    alocacao_final é {ticker: {"quantidade", "valor", "pct_da_carteira"}} —
    útil pra ver se algum ativo ficou de fora da compra na prática (ex:
    ativos sem dividendo ou com yield mínimo alto demais pro perfil dele
    tendem a nunca vencer o ranking e ficam com posição perto de zero).
    """
    avisos = []
    historicos = {}
    for t in carteira_alvo:
        try:
            historicos[t] = _buscar_historico_ticker(t, forcar_atualizacao)
        except Exception as e:
            avisos.append(f"{t} ficou de fora do backtest: {e}")

    if not historicos:
        return None, avisos + ["Nenhum ativo da carteira tem histórico suficiente pro backtest."], {}

    try:
        bench = _buscar_historico_ticker(TICKER_BENCHMARK, forcar_atualizacao)
    except Exception as e:
        bench = None
        avisos.append(f"Não consegui buscar o Ibovespa como referência: {e}")

    hoje = pd.Timestamp(datetime.now().date())
    inicio_desejado = hoje - pd.Timedelta(days=365 * anos)
    primeiras_datas = [historicos[t]["precos"].index.min() for t in historicos]
    inicio_real = max([inicio_desejado] + primeiras_datas)
    if inicio_real > inicio_desejado:
        ticker_limitante = min(historicos, key=lambda t: historicos[t]["precos"].index.min())
        avisos.append(
            f"O histórico de {ticker_limitante.replace('.SA', '')} só começa em "
            f"{inicio_real.date()} — o backtest começa aí em vez dos {anos} anos pedidos."
        )

    datas_mensais = pd.date_range(inicio_real, hoje, freq="MS")
    if len(datas_mensais) < 6:
        return None, avisos + ["Histórico curto demais pra simular (menos de 6 meses)."], {}

    carteira_alvo_sim = {t: cfg for t, cfg in carteira_alvo.items() if t in historicos}
    posicao_sim = {t: 0.0 for t in historicos}
    ultima_data_considerada = {t: inicio_real for t in historicos}
    aportado_total = 0.0
    caixa_dividendos_total = 0.0
    registro = []

    for data_mes in datas_mensais:
        dividendos_do_mes = 0.0
        for t in historicos:
            pagos = [
                d for d in historicos[t]["dividendos"]
                if ultima_data_considerada[t].strftime("%Y-%m-%d") < d["data"] <= data_mes.strftime("%Y-%m-%d")
            ]
            dividendos_do_mes += sum(d["valor"] for d in pagos) * posicao_sim[t]
            ultima_data_considerada[t] = data_mes

        aporte_efetivo = aporte_mensal + dividendos_do_mes
        aportado_total += aporte_mensal
        caixa_dividendos_total += dividendos_do_mes

        analises_mes = {}
        for t, cfg in carteira_alvo_sim.items():
            preco_atual = _preco_ate(historicos[t]["precos"], data_mes)
            if preco_atual is None:
                continue
            maxima_52s = _maxima_52s_ate(historicos[t]["precos"], data_mes) or preco_atual
            dividendos_ate_aqui = [
                d for d in historicos[t]["dividendos"] if d["data"] <= data_mes.strftime("%Y-%m-%d")
            ]
            teto_info = preco_teto.calcular_preco_teto(
                preco_atual, dividendos_ate_aqui, cfg["yield_minimo"], crescimento_max_projetado,
                data_referencia=data_mes.to_pydatetime(),
            )
            analises_mes[t] = {
                "preco": preco_atual,
                "desconto_maxima": round((1 - preco_atual / maxima_52s) * 100, 1) if maxima_52s else 0.0,
                "roe": None,
                **teto_info,
            }

        if analises_mes:
            posicao_para_calculo = {t: {"quantidade": q} for t, q in posicao_sim.items()}
            linhas = rebalanceamento.calcular_prioridade(
                posicao_para_calculo, carteira_alvo_sim, analises_mes, fator_teto
            )
            sugestao, _ = rebalanceamento.sugerir_compra(linhas, aporte_efetivo)
            for s in sugestao:
                posicao_sim[s["ticker_completo"]] += s["qtd_sugerida"]

        valor_mercado = 0.0
        for t in historicos:
            preco_atual = _preco_ate(historicos[t]["precos"], data_mes)
            if preco_atual is not None:
                valor_mercado += posicao_sim[t] * preco_atual

        registro.append({
            "data": data_mes,
            "valor_carteira": round(valor_mercado, 2),
            "aportado_acumulado": round(aportado_total, 2),
            "dividendos_recebidos_acumulado": round(caixa_dividendos_total, 2),
        })

    df_resultado = pd.DataFrame(registro).set_index("data")

    if bench is not None:
        unidades_bench = 0.0
        valores_bench = []
        for data_mes in datas_mensais:
            preco = _preco_ate(bench["precos"], data_mes)
            if preco is None or preco <= 0:
                valores_bench.append(None)
                continue
            unidades_bench += aporte_mensal / preco
            valores_bench.append(round(unidades_bench * preco, 2))
        df_resultado["valor_benchmark"] = valores_bench

    try:
        taxas_cdi = _serie_bcb(CODIGO_BCB_CDI, forcar_atualizacao)
        indice_cdi120 = _indice_diario_composto(taxas_cdi, PERCENTUAL_CDI_COMPARACAO)
        df_resultado["valor_cdi120"] = _simular_indice_com_aporte(indice_cdi120, aporte_mensal, datas_mensais)
    except Exception as e:
        avisos.append(f"Não consegui buscar o CDI (Banco Central) como referência: {e}")

    try:
        taxas_poupanca = _serie_bcb(CODIGO_BCB_POUPANCA, forcar_atualizacao)
        indice_poupanca = _indice_mensal_composto(taxas_poupanca)
        df_resultado["valor_poupanca"] = _simular_indice_com_aporte(indice_poupanca, aporte_mensal, datas_mensais)
    except Exception as e:
        avisos.append(f"Não consegui buscar a poupança (Banco Central) como referência: {e}")

    tickers_fora = [t for t in carteira_alvo if t not in historicos]
    if tickers_fora:
        avisos.append(f"Não entraram no backtest (sem histórico): {', '.join(tickers_fora)}.")

    valor_total_final = sum(
        posicao_sim[t] * (_preco_ate(historicos[t]["precos"], hoje) or 0) for t in historicos
    )
    alocacao_final = {}
    for t in historicos:
        preco_final = _preco_ate(historicos[t]["precos"], hoje) or 0
        valor = posicao_sim[t] * preco_final
        alocacao_final[t] = {
            "quantidade": posicao_sim[t],
            "valor": round(valor, 2),
            "pct_da_carteira": round(valor / valor_total_final * 100, 1) if valor_total_final > 0 else 0.0,
            "peso_alvo": carteira_alvo_sim.get(t, {}).get("peso_alvo"),
        }

    return df_resultado, avisos, alocacao_final


def projetar_futuro(valores_iniciais, aporte_mensal, taxas_anuais, anos):
    """Projeta cada série pra frente por `anos`, compondo mensalmente com o
    mesmo aporte fixo, a partir do valor de hoje (`valores_iniciais`) e uma
    taxa anual ASSUMIDA e constante por série (`taxas_anuais`, em %).

    Isso é uma simulação de juros compostos — matemática pura, determinística
    — não uma previsão de mercado. A taxa não vem de bola de cristal
    nenhuma: por padrão o app usa o CAGR histórico do próprio backtest, mas
    nada garante que ele vai se repetir, e o usuário pode mudar cada taxa
    livremente. Nenhum contribuinte novo (dividendo, aporte extra) entra além
    do aporte mensal informado.

    valores_iniciais: {nome_serie: valor_hoje}
    taxas_anuais: {nome_serie: taxa_ao_ano_em_%}
    Retorna um DataFrame com index de datas mensais (começando no mês que
    vem) e uma coluna por série.
    """
    inicio = pd.Timestamp.now().normalize() + pd.offsets.MonthBegin(1)
    datas = pd.date_range(inicio, periods=anos * 12, freq="MS")

    resultado = {}
    for nome, valor_inicial in valores_iniciais.items():
        if valor_inicial is None:
            continue
        taxa_anual = taxas_anuais.get(nome, 0.0)
        taxa_mensal = (1 + taxa_anual / 100) ** (1 / 12) - 1
        valores = []
        valor = valor_inicial
        for _ in range(anos * 12):
            valor = valor * (1 + taxa_mensal) + aporte_mensal
            valores.append(round(valor, 2))
        resultado[nome] = valores

    return pd.DataFrame(resultado, index=datas)
