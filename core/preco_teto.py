"""Preço-teto método Bazin: retrospectivo (o de sempre) e projetivo (novo).

Retrospectivo: soma os dividendos pagos nos últimos 12 meses e divide pelo
yield mínimo exigido. É só mais um dado informativo — retrospectivo (usa
dividendo já pago, não uma projeção de verdade) e funciona mal em pagadores
cíclicos como PETR4, cujo dividendo varia muito com o preço do petróleo.

Projetivo: em vez de comparar só o primeiro e o último ano (sensível a um
único ano atípico), ajusta uma **regressão log-linear** sobre todos os anos
civis completos com dividendo — equivalente a achar a taxa de crescimento
composta que melhor explica a série inteira, não só as duas pontas. Dessa
regressão saem três coisas:

  - `crescimento_aplicado`: a inclinação da reta (já limitada a +/-
    `crescimento_max_projetado`, padrão 20%/ano, pra não extrapolar de
    forma irreal);
  - `r2_tendencia` e `confianca_tendencia`: o quão bem essa reta explica o
    histórico real — um R² baixo significa "dividendo errático, desconfie
    dessa projeção", não é escondido do usuário;
  - uma **faixa** (`teto_projetivo_pessimista` / `_otimista`) construída a
    partir do erro-padrão dos resíduos da própria regressão, em vez de um
    número único que passa falsa sensação de precisão. `margem_projetivo`
    usa o cenário central; `margem_projetivo_pessimista` é o número mais
    conservador pra quem quer errar pro lado seguro.

Com menos de 3 anos completos de dividendo não dá pra estimar um R²
minimamente honesto (2 pontos sempre "explicam" uma reta perfeitamente) —
nesse caso cai pra uma taxa ponta-a-ponta simples, marcada como confiança
"baixa".
"""

import math
from datetime import datetime, timedelta

ANOS_HISTORICO_CRESCIMENTO = 6
ANOS_MINIMOS_REGRESSAO = 3


def _somar_ultimos_12_meses(dividendos, data_referencia=None):
    if not dividendos:
        return 0.0
    data_referencia = data_referencia or datetime.now()
    corte = data_referencia - timedelta(days=365)
    total = 0.0
    for d in dividendos:
        data = datetime.strptime(d["data"], "%Y-%m-%d")
        if corte <= data <= data_referencia:
            total += d["valor"]
    return total


def somar_dividendos_por_ano(dividendos):
    """Soma os dividendos pagos em cada ano civil. Público — usado também
    pela UI para desenhar o gráfico de histórico de dividendos."""
    por_ano = {}
    for d in dividendos:
        ano = int(d["data"][:4])
        por_ano[ano] = por_ano.get(ano, 0.0) + d["valor"]
    return por_ano


def calcular_anos_consecutivos(dividendos, data_referencia=None):
    """Quantos anos civis SEGUIDOS (sem quebra) a empresa pagou dividendo,
    contando pra trás a partir do último ano civil completo. Mais rigoroso
    que só contar o total de anos com dividendo: uma empresa que pagou em
    2010, 2015 e 2020 teria o mesmo total (3) de uma que pagou 2018, 2019 e
    2020 direto — mas a segunda é muito mais consistente, e só essa conta
    como sequência aqui."""
    data_referencia = data_referencia or datetime.now()
    dividendos_ate_data = [d for d in dividendos if d["data"] <= data_referencia.strftime("%Y-%m-%d")]
    por_ano = somar_dividendos_por_ano(dividendos_ate_data)
    ano_atual = data_referencia.year

    streak = 0
    ano = ano_atual - 1  # ano civil corrente é ignorado por estar incompleto
    while por_ano.get(ano, 0) > 0:
        streak += 1
        ano -= 1
    return streak


def _anos_completos_com_dividendo(dividendos, data_referencia=None):
    data_referencia = data_referencia or datetime.now()
    dividendos_ate_data = [d for d in dividendos if d["data"] <= data_referencia.strftime("%Y-%m-%d")]
    por_ano = somar_dividendos_por_ano(dividendos_ate_data)
    ano_atual = data_referencia.year
    completos = {ano: v for ano, v in por_ano.items() if ano < ano_atual and v > 0}
    anos_recentes = sorted(completos)[-ANOS_HISTORICO_CRESCIMENTO:]
    return {ano: completos[ano] for ano in anos_recentes}


def _regressao_log_linear(anos_valores):
    """OLS de ln(dividendo) em função do ano. Retorna crescimento anual (%),
    R² e erro-padrão dos resíduos (em escala log, pra construir a faixa
    otimista/pessimista)."""
    anos = sorted(anos_valores)
    n = len(anos)
    x = [a - anos[0] for a in anos]
    y = [math.log(anos_valores[a]) for a in anos]

    media_x = sum(x) / n
    media_y = sum(y) / n
    sxx = sum((xi - media_x) ** 2 for xi in x)
    sxy = sum((xi - media_x) * (yi - media_y) for xi, yi in zip(x, y))
    inclinacao = sxy / sxx if sxx > 0 else 0.0
    intercepto = media_y - inclinacao * media_x

    y_previsto = [intercepto + inclinacao * xi for xi in x]
    sqe = sum((yi - ypi) ** 2 for yi, ypi in zip(y, y_previsto))
    sqt = sum((yi - media_y) ** 2 for yi in y)
    r2 = 1 - sqe / sqt if sqt > 0 else 1.0

    graus_liberdade = max(n - 2, 1)
    erro_padrao_log = math.sqrt(sqe / graus_liberdade) if n > 2 else math.sqrt(sqe / n)

    crescimento_anual = (math.exp(inclinacao) - 1) * 100
    return crescimento_anual, max(0.0, min(1.0, r2)), erro_padrao_log


def calcular_tendencia_dividendos(dividendos, data_referencia=None):
    """Retorna (crescimento_bruto %, r2_ou_None, erro_padrao_log, confianca)
    ou None se não há histórico suficiente pra nenhuma estimativa."""
    completos = _anos_completos_com_dividendo(dividendos, data_referencia)
    if len(completos) < 2:
        return None

    if len(completos) >= ANOS_MINIMOS_REGRESSAO:
        crescimento, r2, erro_padrao_log = _regressao_log_linear(completos)
        if r2 >= 0.6 and len(completos) >= 4:
            confianca = "alta"
        elif r2 >= 0.3:
            confianca = "média"
        else:
            confianca = "baixa"
        return round(crescimento, 1), round(r2, 2), erro_padrao_log, confianca

    # só 2 anos: taxa ponta-a-ponta simples, sem R² (2 pontos sempre "encaixam"
    # perfeitamente numa reta, então um R² aqui seria enganoso).
    anos = sorted(completos)
    n_periodos = anos[-1] - anos[0]
    if n_periodos <= 0 or completos[anos[0]] <= 0:
        return None
    crescimento = (completos[anos[-1]] / completos[anos[0]]) ** (1 / n_periodos) - 1
    return round(crescimento * 100, 1), None, None, "baixa"


def _teto_e_margem(dividendo, yield_minimo, preco_atual):
    """Retorna (teto, margem) arredondados, ou (None, None) se o dividendo
    for pequeno demais pra gerar um teto acima de zero depois de arredondar
    (evita dividir por zero — pode acontecer num histórico com dividendo
    quase nulo, ex: em backtests de janelas antigas — e evita mostrar um
    teto de R$ 0,00 sem sentido nenhum)."""
    teto = round(dividendo / (yield_minimo / 100), 2)
    if teto <= 0:
        return None, None
    return teto, round((teto - preco_atual) / teto * 100, 1)


def calcular_payout(dividendos, trailing_eps, data_referencia=None):
    """Payout = dividendo dos últimos 12 meses / lucro por ação, calculado
    por nós (não usa o campo `payoutRatio` do Yahoo, que vem inconsistente
    pra vários tickers da B3). > 100% = pagando mais do que lucra — sinal de
    alerta de sustentabilidade, não necessariamente um problema (empresas
    holding às vezes distribuem reservas), mas vale desconfiar."""
    if not trailing_eps or trailing_eps <= 0:
        return None
    total_12m = _somar_ultimos_12_meses(dividendos, data_referencia)
    if total_12m <= 0:
        return None
    return round(total_12m / trailing_eps * 100, 1)


def calcular_preco_teto(preco_atual, dividendos, yield_minimo, crescimento_max_projetado,
                         trailing_eps=None, data_referencia=None):
    """Calcula preço-teto retrospectivo e projetivo (com faixa pessimista/
    otimista) e o payout sustentável.

    `margem_*` positiva = preço atual está ABAIXO do teto (dentro do
    critério); negativa = está ACIMA (caro pra esse critério de yield).

    `data_referencia` (datetime, default = agora) é o "hoje" simulado —
    usado pelo backtest histórico pra calcular exatamente o que essa conta
    daria numa data passada, sem enxergar dividendos pagos depois dela.
    """
    total_12m = _somar_ultimos_12_meses(dividendos, data_referencia)
    payout = calcular_payout(dividendos, trailing_eps, data_referencia)

    if total_12m <= 0:
        return {
            "teto_retrospectivo": None,
            "margem_retrospectivo": None,
            "teto_projetivo": None,
            "margem_projetivo": None,
            "teto_projetivo_pessimista": None,
            "margem_projetivo_pessimista": None,
            "teto_projetivo_otimista": None,
            "margem_projetivo_otimista": None,
            "crescimento_bruto": None,
            "crescimento_aplicado": None,
            "r2_tendencia": None,
            "confianca_tendencia": None,
            "anos_com_dividendo": 0,
            "anos_consecutivos": calcular_anos_consecutivos(dividendos, data_referencia),
            "payout_calculado": payout,
        }

    teto_retro, margem_retro = _teto_e_margem(total_12m, yield_minimo, preco_atual)

    tendencia = calcular_tendencia_dividendos(dividendos, data_referencia)
    if tendencia is None:
        teto_proj = margem_proj = crescimento_aplicado = None
        teto_pess = margem_pess = teto_otim = margem_otim = None
        r2 = confianca = None
        crescimento_bruto = None
    else:
        crescimento_bruto, r2, erro_padrao_log, confianca = tendencia
        crescimento_aplicado = max(
            -crescimento_max_projetado, min(crescimento_max_projetado, crescimento_bruto)
        )
        dividendo_central = total_12m * (1 + crescimento_aplicado / 100)
        teto_proj, margem_proj = _teto_e_margem(dividendo_central, yield_minimo, preco_atual)

        if erro_padrao_log is not None:
            # A faixa pessimista/otimista não pode ser mais extrema do que o
            # próprio teto de crescimento aplicado ao cenário central — senão,
            # em pagadores muito cíclicos (ex: PETR4, dividendo variando 10x de
            # um ano pro outro), o erro-padrão da regressão explode e produz uma
            # faixa numericamente correta mas praticamente inútil (teto
            # pessimista perto de zero). Mesmo limite, mesma lógica do clamp
            # central: além de +/-crescimento_max_projetado o modelo já não tem
            # o que dizer de confiável.
            limite_log = math.log(1 + crescimento_max_projetado / 100)
            erro_padrao_log = min(erro_padrao_log, limite_log)
            dividendo_pess = dividendo_central * math.exp(-erro_padrao_log)
            dividendo_otim = dividendo_central * math.exp(erro_padrao_log)
            teto_pess, margem_pess = _teto_e_margem(dividendo_pess, yield_minimo, preco_atual)
            teto_otim, margem_otim = _teto_e_margem(dividendo_otim, yield_minimo, preco_atual)
        else:
            teto_pess = teto_otim = margem_pess = margem_otim = None

    anos_com_dividendo = sum(1 for v in somar_dividendos_por_ano(dividendos).values() if v > 0)

    return {
        "teto_retrospectivo": teto_retro,
        "margem_retrospectivo": margem_retro,
        "teto_projetivo": teto_proj,
        "margem_projetivo": margem_proj,
        "teto_projetivo_pessimista": teto_pess,
        "margem_projetivo_pessimista": margem_pess,
        "teto_projetivo_otimista": teto_otim,
        "margem_projetivo_otimista": margem_otim,
        "crescimento_bruto": crescimento_bruto,
        "crescimento_aplicado": crescimento_aplicado,
        "r2_tendencia": r2,
        "confianca_tendencia": confianca,
        "anos_com_dividendo": anos_com_dividendo,
        "anos_consecutivos": calcular_anos_consecutivos(dividendos, data_referencia),
        "payout_calculado": payout,
    }
