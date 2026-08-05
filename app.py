"""Interface web (Streamlit) da ferramenta de apoio a aportes mensais.

IMPORTANTE: isso NÃO prevê se uma ação vai subir ou cair, e não é
recomendação de investimento. É uma calculadora de rebalanceamento e de
preço-teto (Bazin retrospectivo e projetivo) — a decisão final é sempre sua.

Rodar com: streamlit run app.py
"""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from core import analise, backtest, calendario, config, dados, preco_teto, rebalanceamento, screening, tecnica, veredito

# Paleta (ver skill dataviz): diverging blue/red para margem (polaridade),
# categórico fixo para identidade de ativos, azul sequencial para magnitude.
COR_POSITIVA = "#2a78d6"   # série 1 (azul) — margem favorável / histórico
COR_NEGATIVA = "#e34948"   # série 8 (vermelho) — margem desfavorável
COR_NEUTRA = "#c3c2b7"
COR_PROJECAO = "#eb6834"   # série 2 (laranja) — projeção, distinta do histórico
CATEGORICO = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948"]
ESCALA_SEQUENCIAL = [
    [0.0, "#cde2fb"], [0.25, "#86b6ef"], [0.5, "#3987e5"], [0.75, "#1c5cab"], [1.0, "#0d366b"],
]

st.set_page_config(page_title="Aportes B3", page_icon="📊", layout="wide")

st.title("📊 Apoio para aportes mensais em ações")
st.caption(
    "Isso **não prevê** se uma ação vai subir ou cair, e não é recomendação de "
    "investimento. É uma calculadora de rebalanceamento + preço-teto (Bazin "
    "retrospectivo e projetivo). A decisão final é sempre sua."
)

if "forcar_atualizacao" not in st.session_state:
    st.session_state.forcar_atualizacao = False

carteira_alvo = config.carregar_carteira_alvo()
posicao = config.carregar_posicao()
watchlist = config.carregar_watchlist()
settings = config.carregar_settings()

with st.sidebar:
    st.header("Aporte do mês")
    orcamento = st.number_input("Quanto você quer investir (R$)", min_value=0.0, value=550.0, step=50.0)

    st.divider()
    st.header("Configurações")
    settings["yield_minimo_padrao"] = st.number_input(
        "Yield mínimo padrão (%)", min_value=1.0, max_value=20.0,
        value=float(settings["yield_minimo_padrao"]), step=0.5,
        help="Yield mínimo exigido pro preço-teto Bazin, quando o ativo não tem um valor específico.",
    )
    settings["fator_teto"] = st.slider(
        "Peso do preço-teto no score", 0.0, 1.0, float(settings["fator_teto"]), 0.1,
        help="0 = ignora o teto, só rebalanceamento. 1 = pesa igual ao gap de rebalanceamento.",
    )
    settings["crescimento_max_projetado"] = st.slider(
        "Crescimento máximo projetado (%/ano)", 5.0, 40.0,
        float(settings["crescimento_max_projetado"]), 1.0,
        help="Limita o quanto o preço-teto projetivo pode extrapolar a tendência de dividendos.",
    )
    config.salvar_settings(settings)

    st.divider()
    if st.button("🔄 Atualizar preços agora", width='stretch'):
        st.session_state.forcar_atualizacao = True
    else:
        st.session_state.forcar_atualizacao = False
    st.caption(f"Preços em cache por até {settings['cache_ttl_horas']}h.")


def cor_diverging(valor):
    if valor is None:
        return COR_NEUTRA
    return COR_POSITIVA if valor >= 0 else COR_NEGATIVA


def agrupar_top_n(serie_valores, n=8):
    """Pra gráfico de pizza: mantém as `n` maiores fatias e soma o resto em
    'Outros' — evita estourar a paleta categórica (8 cores) e evita um
    gráfico com fatias minúsculas demais pra ler."""
    if len(serie_valores) <= n:
        return serie_valores
    topo = serie_valores.iloc[:n]
    resto = serie_valores.iloc[n:].sum()
    return pd.concat([topo, pd.Series({"Outros": resto})])


def margem_conservadora(l):
    """Mesma prioridade usada em core.rebalanceamento/screening: pessimista
    > projetiva central > retrospectiva > None."""
    for chave in ("margem_projetivo_pessimista", "margem_projetivo", "margem_retrospectivo"):
        if l.get(chave) is not None:
            return l[chave]
    return None


def renderizar_motivos_card(v, max_cada_lado=2):
    """Mostra os motivos do veredito como bullets curtos (mais rápido de
    escanear que um parágrafo corrido) — até `max_cada_lado` prós e
    `max_cada_lado` contras."""
    if not v["positivos"] and not v["negativos"]:
        st.caption(v["explicacao"])
        return
    for p in v["positivos"][:max_cada_lado]:
        st.caption(f"🟢 {p}")
    for n in v["negativos"][:max_cada_lado]:
        st.caption(f"🔴 {n}")


# Busca as análises uma única vez aqui em cima — Streamlit roda o script
# inteiro a cada interação, e várias abas (Carteira, Sugestão) precisam do
# mesmo preço atual, então evita buscar duas vezes (o cache em disco já
# evitaria a chamada de rede duplicada, mas assim evita até o retrabalho).
tickers_com_yield = {t: cfg["yield_minimo"] for t, cfg in carteira_alvo.items()}
with st.spinner("Buscando preços..."):
    analises, avisos = analise.analisar_ativos(
        tickers_com_yield,
        forcar_atualizacao=st.session_state.forcar_atualizacao,
        crescimento_max_projetado=settings["crescimento_max_projetado"],
    )
linhas = (
    rebalanceamento.calcular_prioridade(posicao, carteira_alvo, analises, settings["fator_teto"])
    if analises else []
)

aba_guia, aba_carteira, aba_sugestao, aba_oportunidades, aba_teto, aba_calendario, aba_backtest, aba_tecnica = st.tabs(
    ["📖 Como Usar", "📊 Minha Carteira", "💰 Sugestão do Mês", "🔍 Oportunidades",
     "📈 Preço-teto Projetivo", "📅 Calendário", "🧪 Backtest", "📐 Técnico (ICT)"]
)

# -------------------------------------------------------------------- Guia
with aba_guia:
    st.subheader("Como usar isso, mês a mês")
    st.caption(
        "Um passo a passo simples pra quem está começando. Se você já manja, "
        "pule direto pras outras abas."
    )

    with st.container(border=True):
        st.markdown("#### 1️⃣ Configure sua carteira (só na primeira vez)")
        st.markdown(
            "Vá na aba **📊 Minha Carteira** e defina quais ativos você quer ter e "
            "o **peso-alvo** de cada um (ex: 10% em ITSA4, 8% em CMIG3...). A soma "
            "de todos os pesos precisa dar 100%. Isso é a sua meta — não precisa "
            "mexer aqui de novo até você decidir mudar de estratégia."
        )

    with st.container(border=True):
        st.markdown("#### 2️⃣ Todo mês, quando for investir")
        st.markdown(
            "Digite quanto você vai aportar esse mês na **barra lateral esquerda** "
            "(campo 'Quanto você quer investir'). Depois vá na aba "
            "**💰 Sugestão do Mês**."
        )

    with st.container(border=True):
        st.markdown("#### 3️⃣ Olhe os cards de Veredito")
        st.markdown(
            "Cada ativo aparece com um selo: 🟢 parece barato, 🟡 nem caro nem "
            "barato, 🔴 sinais de cautela — junto com os motivos (margem do "
            "preço-teto, P/L, consistência de dividendo, etc). Isso é um "
            "**resumo dos números**, não uma ordem de compra."
        )

    with st.container(border=True):
        st.markdown("#### 4️⃣ Veja a sugestão de distribuição")
        st.markdown(
            "Mais abaixo na mesma aba, o app sugere como dividir o valor que você "
            "vai investir entre os ativos, priorizando quem está mais **atrasado** "
            "em relação à meta **e** mais **barato** ao mesmo tempo (isso é o "
            "'Score'). É o ponto de partida, não uma ordem cega."
        )

    with st.container(border=True):
        st.markdown("#### 5️⃣ Antes de comprar de verdade (2 minutos)")
        st.markdown(
            "- Dá uma olhada na aba **🔍 Oportunidades**: será que tem algo fora da "
            "sua carteira bem mais atrativo que valeria a pena considerar?\n"
            "- Se quiser, dá uma olhada na aba **📐 Técnico**: o preço não está "
            "esticado, colado numa resistência? (Opcional — essa aba é só uma "
            "lente extra, não é obrigatória.)\n"
            "- Leia rapidamente se saiu alguma notícia recente sobre a empresa "
            "que o app não teria como saber (troca de diretoria, escândalo, "
            "mudança de regra do setor)."
        )

    with st.container(border=True):
        st.markdown("#### 6️⃣ Compre na sua corretora")
        st.markdown("Esse app não compra nada por você — a ordem de compra é sempre na sua corretora de verdade.")

    with st.container(border=True):
        st.markdown("#### 7️⃣ Registre a compra aqui")
        st.markdown(
            "De volta na aba **💰 Sugestão do Mês**, clique em **'Registrar essas "
            "compras na posição salva'** — isso atualiza a quantidade. Depois vá "
            "em **📊 Minha Carteira** e ajuste o **preço médio pago** na mão (o "
            "app não faz isso sozinho)."
        )

    with st.container(border=True):
        st.markdown("#### 🔁 Repita todo mês")
        st.markdown(
            "É basicamente isso. De vez em quando (a cada uns 3-6 meses), vale "
            "dar uma olhada na aba **📅 Calendário** (pra saber em que mês esperar "
            "mais dividendo) e no **🧪 Backtest** (pra sentir como esse método "
            "teria ido no passado com os ativos que você tem hoje)."
        )

    st.divider()
    st.markdown("### Perguntas diretas")

    with st.expander("É só comprar o que está sugerido, sem pensar em mais nada?"):
        st.markdown(
            "A ordenação (Score) é aritmética — essa parte pode confiar de olhos "
            "fechados. Mas o Veredito e as sugestões só enxergam preço, "
            "dividendo e alguns múltiplos; não sabem se a empresa está sendo "
            "investigada, trocando de CEO ou perdendo uma concessão. Trate como "
            "um **filtro de prioridade**, não como a palavra final — principalmente "
            "pra aportes grandes."
        )

    with st.expander("A tela sugere comprar algo que não está 'barato' pelo Veredito — isso faz sentido?"):
        st.markdown(
            "Faz, e é de propósito: **Score e Veredito respondem perguntas "
            "diferentes.** O Score (que ordena a sugestão de compra) mistura "
            "duas coisas — o quanto o ativo está atrasado em relação ao "
            "peso-alvo (Gap) e a margem do preço-teto, ponderada pelo peso "
            "que você ajusta na barra lateral. Já o Veredito só olha se o "
            "ativo está 'barato', sem levar o Gap em conta.\n\n"
            "Então um ativo pode ser a maior sugestão do mês só porque está "
            "**muito atrasado** na sua meta, mesmo com Veredito neutro ou de "
            "cautela — o app está priorizando o rebalanceamento, não dizendo "
            "que o preço está ótimo. Isso já aparece junto na lista de "
            "sugestão (Gap, Margem e Score lado a lado com o selo) "
            "justamente pra você ver o motivo na hora. Se quiser que o "
            "preço pese mais que o atraso, aumente 'Peso do preço-teto no "
            "score' na barra lateral (0 = ignora preço, só rebalanceamento; "
            "1 = preço pesa igual ao atraso)."
        )

    with st.expander("Não confio em um ativo específico que apareceu bem avaliado — o que eu faço?"):
        st.markdown(
            "Sua opinião sempre pode sobrepor o app. Vá em **Minha Carteira** e "
            "mude o peso-alvo dele pra 0 (ou apague a linha) — ele deixa de "
            "entrar nas sugestões de compra."
        )

    with st.expander("Comprei cripto — como registro sem ficar calculando fração de unidade?"):
        st.markdown(
            "Vá na aba **📊 Minha Carteira**: se você tem algum ativo cripto na "
            "carteira, aparece uma calculadora **'🧮 Registrar compra de "
            "cripto'** logo abaixo da tabela. Digite quanto você investiu em "
            "R$ (ex: 100) — o app calcula a fração de unidade sozinho e já "
            "registra a posição com o preço médio atualizado. Não precisa "
            "digitar número quebrado na mão."
        )

    with st.expander("O que significam os termos técnicos (Score, Payout, P/L, P/VP, Confiança...)?"):
        st.markdown(
            "- **Gap**: o quanto falta pro peso-alvo que você definiu (positivo = está devendo nesse ativo).\n"
            "- **Margem**: o quanto o preço atual está abaixo (positivo) ou acima (negativo) do preço-teto calculado.\n"
            "- **Score**: combina o Gap com a Margem pra ordenar a prioridade de compra do mês — **não é o mesmo que o Veredito** (veja a pergunta acima).\n"
            "- **Payout**: quanto do lucro a empresa distribui como dividendo. Acima de 100% = paga mais do que lucra (alerta).\n"
            "- **P/L**: preço da ação dividido pelo lucro por ação — quanto menor, mais 'barata' a ação parece pelo lucro.\n"
            "- **P/VP**: preço da ação dividido pelo valor patrimonial por ação — abaixo de 1 significa que a ação vale menos que o patrimônio contábil da empresa.\n"
            "- **Confiança**: o quão bem a tendência de crescimento do dividendo se encaixa numa reta (estatística, não chute).\n"
            "- **Anos seguidos**: quantos anos civis em sequência, sem quebrar, a empresa pagou dividendo.\n"
            "- **Veredito**: um resumo de tudo isso num selo — não é uma nova informação, é a mesma informação num resumo."
        )

    with st.expander("Isso garante que eu vou ganhar dinheiro?"):
        st.markdown(
            "Não. Nada aqui prevê o futuro. É uma calculadora de rebalanceamento "
            "e de preço-teto que organiza dados públicos de um jeito disciplinado "
            "— a decisão e o risco são sempre seus. Veja a aba **🧪 Backtest** pra "
            "uma checagem retrospectiva honesta (com os avisos de viés que "
            "aparecem lá)."
        )

# ---------------------------------------------------------------- Carteira
with aba_carteira:
    st.subheader("Sua carteira, pesos-alvo e preço médio pago")
    st.caption(
        "A soma dos pesos-alvo deveria dar 100. Tickers da B3 levam o sufixo "
        "'.SA'; ações americanas não levam sufixo (ex: KO, JNJ) e são "
        "convertidas de USD pra BRL automaticamente."
    )
    for aviso in avisos:
        st.warning(aviso)

    linhas_editor = [
        {
            "ticker": t,
            "peso_alvo (%)": cfg["peso_alvo"],
            "yield_minimo (%)": cfg["yield_minimo"],
            "setor": cfg.get("setor", config.SETOR_PADRAO),
            "tipo": cfg.get("tipo", "Ação B3"),
            "quantidade": config.quantidade(posicao, t),
            "preço médio pago (R$)": config.preco_medio(posicao, t),
        }
        for t, cfg in carteira_alvo.items()
    ]
    df_carteira = pd.DataFrame(linhas_editor)

    tem_cripto = any(t in config.CRIPTO_TICKERS for t in carteira_alvo)
    if tem_cripto:
        coluna_quantidade = st.column_config.NumberColumn(
            min_value=0.0, width="small", step=0.00000001, format="%.8f",
            help=(
                "Cripto usa fração de unidade (ex: 0,00002900 BTC). Pra casas "
                "decimais, use PONTO (.), não vírgula — o campo é em formato "
                "americano. Ex: digite 0.00002900, não 0,00002900."
            ),
        )
    else:
        coluna_quantidade = st.column_config.NumberColumn(min_value=0.0, width="small")

    df_editado = st.data_editor(
        df_carteira,
        num_rows="dynamic",
        width='stretch',
        key="editor_carteira",
        column_config={
            "ticker": st.column_config.TextColumn(required=True),
            "peso_alvo (%)": st.column_config.NumberColumn(min_value=0.0, max_value=100.0, width="small"),
            "yield_minimo (%)": st.column_config.NumberColumn(min_value=1.0, max_value=20.0, width="small"),
            "setor": st.column_config.TextColumn(
                width="medium", help="Livre — usado no gráfico de pizza por setor. Edite como quiser.",
            ),
            "tipo": st.column_config.SelectboxColumn(
                options=config.TIPOS_ATIVO, width="medium",
                help="Usado no gráfico de pizza por tipo de ativo.",
            ),
            "quantidade": coluna_quantidade,
            "preço médio pago (R$)": st.column_config.NumberColumn(
                min_value=0.0, width="small",
                help="Quanto você pagou, em média, por unidade — edite na mão. Use ponto (.) pra casas decimais.",
            ),
        },
    )
    if tem_cripto:
        st.markdown("**🧮 Registrar compra de cripto (sem precisar digitar a quantidade)**")
        st.caption(
            "Pra cripto, ninguém pensa em fração de unidade — pensa em quanto "
            "gastou. Digite o valor em R$ que você investiu, confirme o preço "
            "pago, e o app calcula a quantidade e registra sozinho."
        )
        for t_cripto in [t for t in carteira_alvo if t in config.CRIPTO_TICKERS]:
            preco_atual_cripto = analises.get(t_cripto, {}).get("preco")
            with st.container(border=True):
                titulo = f"**{t_cripto}**"
                if preco_atual_cripto is not None:
                    titulo += f" · preço atual: R$ {preco_atual_cripto:,.2f}"
                st.markdown(titulo)

                col_valor, col_preco, col_botao = st.columns([1, 1, 1])
                valor_investido = col_valor.number_input(
                    "Quanto você investiu agora (R$)", min_value=0.0, value=0.0, step=10.0,
                    key=f"valor_cripto_{t_cripto}",
                )
                preco_pago_cripto = col_preco.number_input(
                    "Preço pago por unidade (R$)", min_value=0.01,
                    value=float(preco_atual_cripto) if preco_atual_cripto else 100.0,
                    step=0.01, key=f"preco_cripto_{t_cripto}",
                    help="Já vem com o preço atual — troque só se você sabe o preço exato que pagou.",
                )
                qtd_calculada = valor_investido / preco_pago_cripto if preco_pago_cripto > 0 else 0.0

                col_botao.write("")
                col_botao.write("")
                registrar = col_botao.button("➕ Registrar essa compra", key=f"add_cripto_{t_cripto}")

                st.caption(f"Isso equivale a **{qtd_calculada:.8f} unidades** de {t_cripto.replace('.SA', '')}.")

                if registrar:
                    if valor_investido <= 0:
                        st.warning("Digite um valor investido maior que zero.")
                    else:
                        qtd_atual = config.quantidade(posicao, t_cripto)
                        preco_medio_atual = config.preco_medio(posicao, t_cripto)
                        nova_qtd = qtd_atual + qtd_calculada
                        novo_preco_medio = (
                            (qtd_atual * preco_medio_atual + valor_investido) / nova_qtd
                            if nova_qtd > 0 else preco_pago_cripto
                        )
                        posicao[t_cripto] = {"quantidade": nova_qtd, "preco_medio": round(novo_preco_medio, 2)}
                        config.salvar_posicao(posicao)
                        st.success(
                            f"Registrado: {qtd_calculada:.8f} unidades de {t_cripto.replace('.SA', '')} "
                            f"(R$ {valor_investido:.2f}). Preço médio atualizado pra R$ {novo_preco_medio:.2f}."
                        )
                        st.rerun()

        st.caption(
            "Prefere editar a quantidade direto na tabela acima? O campo aceita 8 "
            "casas decimais, mas usa **ponto (.) como separador decimal, não "
            "vírgula (,)** — padrão do navegador. Ex: `0.000029`, não `0,000029`."
        )

    soma_pesos = df_editado["peso_alvo (%)"].sum() if not df_editado.empty else 0
    if abs(soma_pesos - 100) > 0.5:
        st.warning(f"Soma dos pesos-alvo = {soma_pesos:.1f}% (o ideal é 100%).")
    else:
        st.success(f"Soma dos pesos-alvo = {soma_pesos:.1f}%")

    st.markdown("**Resultado (calculado, não editável)**")
    linhas_resultado = []
    for _, row in df_editado.iterrows():
        t = str(row["ticker"]).strip() if pd.notna(row["ticker"]) else ""
        if not t:
            continue
        qtd = row["quantidade"] if pd.notna(row["quantidade"]) else 0
        preco_pago = row["preço médio pago (R$)"] if pd.notna(row["preço médio pago (R$)"]) else 0
        preco_atual = analises.get(t, {}).get("preco")
        valor_investido = qtd * preco_pago
        valor_atual = qtd * preco_atual if preco_atual is not None else None
        lucro_reais = (valor_atual - valor_investido) if valor_atual is not None else None
        lucro_pct = (
            (valor_atual / valor_investido - 1) * 100
            if valor_atual is not None and valor_investido > 0 else None
        )
        linhas_resultado.append(
            {
                "Ativo": t.replace(".SA", ""),
                "Setor": row["setor"] if pd.notna(row["setor"]) else config.SETOR_PADRAO,
                "Tipo": row["tipo"] if pd.notna(row["tipo"]) else "Ação B3",
                "Preço atual (R$)": preco_atual,
                "Valor investido (R$)": round(valor_investido, 2),
                "Valor atual (R$)": round(valor_atual, 2) if valor_atual is not None else None,
                "Lucro/prejuízo (R$)": round(lucro_reais, 2) if lucro_reais is not None else None,
                "Lucro/prejuízo (%)": round(lucro_pct, 1) if lucro_pct is not None else None,
                "_qtd": qtd,
                "_valor_para_grafico": valor_atual if valor_atual is not None else valor_investido,
            }
        )
    df_resultado_completo = pd.DataFrame(linhas_resultado)
    df_resultado = df_resultado_completo.drop(columns=["_qtd", "_valor_para_grafico"])
    st.dataframe(df_resultado, width='stretch', hide_index=True)

    valor_investido_total = df_resultado["Valor investido (R$)"].sum() if not df_resultado.empty else 0
    valor_atual_total = df_resultado["Valor atual (R$)"].sum() if not df_resultado.empty else 0
    if valor_investido_total > 0:
        st.metric(
            "Resultado da carteira",
            f"R$ {valor_atual_total:.2f}",
            f"{valor_atual_total - valor_investido_total:+.2f} ({(valor_atual_total/valor_investido_total-1)*100:+.1f}%)",
        )

    df_com_posicao = df_resultado_completo[
        (df_resultado_completo["_qtd"] > 0) & (df_resultado_completo["_valor_para_grafico"] > 0)
    ]
    if not df_com_posicao.empty:
        st.markdown("**Como está distribuído hoje (só ativos com posição > 0)**")
        col_pizza_setor, col_pizza_tipo = st.columns(2)
        with col_pizza_setor:
            por_setor = agrupar_top_n(
                df_com_posicao.groupby("Setor")["_valor_para_grafico"].sum().sort_values(ascending=False)
            )
            fig_setor = go.Figure(go.Pie(
                labels=por_setor.index, values=por_setor.values, hole=0.4,
                marker=dict(colors=CATEGORICO[:len(por_setor)]),
                textinfo="label+percent",
            ))
            fig_setor.update_layout(title="Por setor", height=380, showlegend=False)
            st.plotly_chart(fig_setor, width='stretch', theme="streamlit")
        with col_pizza_tipo:
            por_tipo = agrupar_top_n(
                df_com_posicao.groupby("Tipo")["_valor_para_grafico"].sum().sort_values(ascending=False)
            )
            fig_tipo = go.Figure(go.Pie(
                labels=por_tipo.index, values=por_tipo.values, hole=0.4,
                marker=dict(colors=CATEGORICO[:len(por_tipo)]),
                textinfo="label+percent",
            ))
            fig_tipo.update_layout(title="Por tipo de ativo", height=380, showlegend=False)
            st.plotly_chart(fig_tipo, width='stretch', theme="streamlit")
        st.caption(
            "Baseado no valor atual (preço de hoje × quantidade que você tem). Se "
            "o preço não estiver disponível, usa o valor investido no lugar. "
            "Ativos com 0 unidades não entram no gráfico."
        )

    if st.button("💾 Salvar carteira"):
        nova_carteira_alvo = {}
        nova_posicao = {}
        linhas_ignoradas = []
        tickers_vistos = set()
        campos_obrigatorios = ["peso_alvo (%)", "yield_minimo (%)", "quantidade"]
        for _, row in df_editado.iterrows():
            ticker = str(row["ticker"]).strip() if pd.notna(row["ticker"]) else ""
            if not ticker:
                continue
            if any(pd.isna(row[campo]) for campo in campos_obrigatorios):
                linhas_ignoradas.append(ticker)
                continue
            if ticker in tickers_vistos:
                linhas_ignoradas.append(f"{ticker} (duplicado — mantida só a primeira ocorrência)")
                continue
            tickers_vistos.add(ticker)
            nova_carteira_alvo[ticker] = {
                "peso_alvo": float(row["peso_alvo (%)"]),
                "yield_minimo": float(row["yield_minimo (%)"]),
                "setor": str(row["setor"]).strip() if pd.notna(row["setor"]) else config.SETOR_PADRAO,
                "tipo": str(row["tipo"]).strip() if pd.notna(row["tipo"]) else "Ação B3",
            }
            preco_medio_row = row["preço médio pago (R$)"]
            nova_posicao[ticker] = {
                "quantidade": float(row["quantidade"]),
                "preco_medio": float(preco_medio_row) if pd.notna(preco_medio_row) else 0.0,
            }
        if linhas_ignoradas:
            st.warning(f"Linhas ignoradas (preencha ticker, peso-alvo, yield e quantidade): {', '.join(linhas_ignoradas)}")
        config.salvar_carteira_alvo(nova_carteira_alvo)
        config.salvar_posicao(nova_posicao)
        st.success("Carteira salva.")
        st.rerun()

# ---------------------------------------------------------------- Sugestão
with aba_sugestao:
    st.subheader("Situação atual e sugestão de compra")

    for aviso in avisos:
        st.warning(aviso)

    if not analises:
        st.error("Não consegui buscar nenhum preço. Verifique sua conexão.")
    else:
        st.markdown("**Veredito por ativo**")
        CARDS_POR_LINHA = 3
        for i in range(0, len(linhas), CARDS_POR_LINHA):
            cols = st.columns(CARDS_POR_LINHA)
            for col, l in zip(cols, linhas[i:i + CARDS_POR_LINHA]):
                v = veredito.montar_veredito(l)
                with col:
                    with st.container(border=True):
                        st.markdown(f"**{l['ticker']}** · R$ {l['preco']:.2f}")
                        st.badge(v["texto"], color=v["cor"])
                        renderizar_motivos_card(v)

        st.markdown("**Resumo**")
        df_situacao_compacta = pd.DataFrame(
            [
                {
                    "Ativo": l["ticker"],
                    "Preço": l["preco"],
                    "Gap p/ alvo (%)": l["gap"],
                    "Margem conservadora (%)": margem_conservadora(l),
                    "Score": l["score"],
                    "Veredito": veredito.montar_veredito(l)["rotulo"],
                }
                for l in linhas
            ]
        )
        st.dataframe(df_situacao_compacta, width='stretch', hide_index=True)
        st.caption(
            "Gap = o quanto falta pro peso-alvo que você definiu. Margem conservadora "
            "= cenário mais pessimista do preço-teto (veja a aba 'Preço-teto Projetivo' "
            "pra entender de onde vem). Score combina os dois pra ordenar a sugestão abaixo."
        )

        with st.expander("Ver tabela técnica completa (todas as métricas)"):
            df_situacao = pd.DataFrame(
                [
                    {
                        "Ativo": l["ticker"],
                        "Preço": l["preco"],
                        "Alvo (%)": l["peso_alvo"],
                        "Atual (%)": l["peso_atual"],
                        "Gap (%)": l["gap"],
                        "Teto retro.": l["teto_retrospectivo"],
                        "Margem retro. (%)": l["margem_retrospectivo"],
                        "Teto projetivo": l["teto_projetivo"],
                        "Margem proj. (%)": l["margem_projetivo"],
                        "Margem pessimista (%)": l["margem_projetivo_pessimista"],
                        "Cresc. aplicado (%)": l["crescimento_aplicado"],
                        "R² tendência": l["r2_tendencia"],
                        "Confiança": l["confianca_tendencia"],
                        "Payout (%)": l["payout_calculado"],
                        "P/L": l.get("pl"),
                        "P/VP": l.get("pvp"),
                        "ROE (%)": round(l["roe"] * 100, 1) if l.get("roe") is not None else None,
                        "Anos seguidos": l.get("anos_consecutivos"),
                        "Score": l["score"],
                        "Observação": l["observacao"],
                    }
                    for l in linhas
                ]
            )
            st.dataframe(df_situacao, width='stretch', hide_index=True)
            st.caption(
                "Margem pessimista = cenário conservador da faixa de projeção (usa o "
                "erro-padrão da regressão de dividendos). R²/Confiança medem o quão bem "
                "a reta de tendência explica o histórico real — confiança baixa = "
                "desconfie mais da projeção. Payout > 100% = o ativo está pagando mais "
                "dividendo do que lucra. P/L×P/VP < 22,5 é o critério clássico de Graham "
                "pra 'barato' pelos múltiplos de lucro e patrimônio. Anos seguidos = "
                "sequência de anos civis sem quebrar pagando dividendo."
            )

        fig = go.Figure()
        for l in linhas:
            central = l["margem_projetivo"] if l["margem_projetivo"] is not None else l["margem_retrospectivo"]
            pess, otim = l["margem_projetivo_pessimista"], l["margem_projetivo_otimista"]
            if pess is not None and otim is not None:
                fig.add_trace(
                    go.Scatter(
                        x=[l["ticker"], l["ticker"]], y=[pess, otim],
                        mode="lines", line=dict(color=COR_NEUTRA, width=6),
                        showlegend=False, hoverinfo="skip",
                    )
                )
        fig.add_trace(
            go.Bar(
                x=[l["ticker"] for l in linhas],
                y=[l["margem_projetivo"] if l["margem_projetivo"] is not None else l["margem_retrospectivo"] for l in linhas],
                marker_color=[
                    cor_diverging(l["margem_projetivo"] if l["margem_projetivo"] is not None else l["margem_retrospectivo"])
                    for l in linhas
                ],
                text=[
                    f"{(l['margem_projetivo'] if l['margem_projetivo'] is not None else l['margem_retrospectivo']):+.1f}%"
                    if (l["margem_projetivo"] if l["margem_projetivo"] is not None else l["margem_retrospectivo"]) is not None
                    else "-"
                    for l in linhas
                ],
                textposition="outside",
                showlegend=False,
                name="Margem central",
            )
        )
        fig.update_layout(
            title="Margem em relação ao preço-teto (barra = cenário central; linha cinza = faixa pessimista↔otimista)",
            yaxis_title="Margem (%)", height=420, showlegend=False,
        )
        fig.add_hline(y=0, line_color=COR_NEUTRA, line_width=1)
        st.plotly_chart(fig, width='stretch', theme="streamlit")

        st.divider()
        st.subheader(f"Sugestão de distribuição para R$ {orcamento:.2f}")
        st.caption(
            "**O Score que ordena essa lista NÃO é o mesmo que o Veredito.** Score = "
            "Gap de rebalanceamento (o quanto o ativo está atrasado em relação ao "
            "peso-alvo) + Margem do preço-teto × o peso que você define na barra "
            "lateral ('Peso do preço-teto no score'). Por isso um ativo pode ser "
            "sugerido aqui mesmo com Veredito 🟡 ou 🔴 — ele está sendo priorizado "
            "por estar atrasado na meta, não porque está 'barato'. Cada item abaixo "
            "mostra os dois números lado a lado pra você ver o motivo. Se quiser que "
            "o preço pese mais que o atraso, aumente aquele peso na barra lateral."
        )
        sugestao, sobra = rebalanceamento.sugerir_compra(linhas, orcamento)

        if sugestao:
            fig2 = go.Figure(
                go.Bar(
                    x=[s["ticker"] for s in sugestao],
                    y=[s["gasto"] for s in sugestao],
                    marker_color=CATEGORICO[: len(sugestao)],
                    text=[f"R$ {s['gasto']:.2f}" for s in sugestao],
                    textposition="outside",
                )
            )
            fig2.update_layout(title="Valor sugerido por ativo", yaxis_title="R$", height=340, showlegend=False)
            st.plotly_chart(fig2, width='stretch', theme="streamlit")

            for s in sugestao:
                v = veredito.montar_veredito(s)
                with st.container(border=True):
                    col_desc, col_badge = st.columns([3, 1])
                    with col_desc:
                        if s.get("fracionado"):
                            st.write(f"**{s['ticker']}**: R$ {s['gasto']:.2f} (~{s['qtd_sugerida']:.8f} unidades)")
                        else:
                            st.write(f"**{s['ticker']}**: {s['qtd_sugerida']}x a R$ {s['preco']:.2f} = R$ {s['gasto']:.2f}")
                        margem_s = margem_conservadora(s)
                        st.caption(
                            f"Gap de rebalanceamento: {s['gap']:+.1f}% · "
                            f"Margem conservadora: {f'{margem_s:+.1f}%' if margem_s is not None else 'n/d'} · "
                            f"Score: {s['score']:.1f}"
                        )
                    with col_badge:
                        st.badge(v["texto"], color=v["cor"])

            st.caption(f"Sobra não alocada: R$ {sobra:.2f} (some ao próximo mês ou ajuste na mão)")

            if st.button("✅ Registrar essas compras na posição salva"):
                for s in sugestao:
                    t = s["ticker_completo"]
                    posicao[t] = {
                        "quantidade": config.quantidade(posicao, t) + s["qtd_sugerida"],
                        "preco_medio": config.preco_medio(posicao, t),
                    }
                config.salvar_posicao(posicao)
                st.success(
                    "Posição atualizada (quantidade). O preço médio pago não mudou "
                    "sozinho — ajuste na aba 'Minha Carteira' se quiser refletir essa compra."
                )
                st.rerun()
        else:
            st.info("Orçamento insuficiente para sugerir alguma compra.")

# ------------------------------------------------------------ Oportunidades
with aba_oportunidades:
    st.subheader("Oportunidades fora da sua carteira")
    st.caption(
        "Varre uma lista curada de boas pagadoras de dividendo da B3 que você "
        "ainda não tem, e ranqueia por margem do preço-teto. A coluna "
        "'Veredito' é um resumo transparente dos critérios já calculados "
        "(margem, confiança, payout, desconto) — não é recomendação de compra."
    )

    with st.expander("Editar lista de ativos observados (watchlist)"):
        df_watchlist = pd.DataFrame(
            [{"ticker": t, "setor": s} for t, s in watchlist.items()]
        )
        df_watchlist_editado = st.data_editor(
            df_watchlist, num_rows="dynamic", width='stretch', key="editor_watchlist"
        )
        if st.button("💾 Salvar watchlist"):
            nova_watchlist = {}
            for _, row in df_watchlist_editado.iterrows():
                ticker = str(row["ticker"]).strip() if pd.notna(row["ticker"]) else ""
                if not ticker:
                    continue
                setor = str(row["setor"]).strip() if pd.notna(row["setor"]) else "-"
                nova_watchlist[ticker] = setor
            config.salvar_watchlist(nova_watchlist)
            st.success("Watchlist salva.")
            st.rerun()

    if st.button("🔍 Buscar oportunidades"):
        st.session_state.buscar_oportunidades = True

    if st.session_state.get("buscar_oportunidades"):
        with st.spinner(f"Analisando {len(watchlist)} ativos da watchlist..."):
            oportunidades, avisos_op = screening.buscar_oportunidades(
                watchlist, carteira_alvo, settings["yield_minimo_padrao"],
                settings["crescimento_max_projetado"],
                forcar_atualizacao=st.session_state.forcar_atualizacao,
            )
        for aviso in avisos_op:
            st.warning(aviso)

        if not oportunidades:
            st.info("Nenhuma oportunidade encontrada (ou todos os ativos da watchlist já estão na sua carteira).")
        else:
            st.markdown("**Top 6 pela margem conservadora**")
            top6 = oportunidades[:6]
            CARDS_POR_LINHA = 3
            for i in range(0, len(top6), CARDS_POR_LINHA):
                cols = st.columns(CARDS_POR_LINHA)
                for col, o in zip(cols, top6[i:i + CARDS_POR_LINHA]):
                    v = veredito.montar_veredito(o)
                    with col:
                        with st.container(border=True):
                            st.markdown(f"**{o['ticker']}** ({o['setor']}) · R$ {o['preco']:.2f}")
                            st.badge(v["texto"], color=v["cor"])
                            renderizar_motivos_card(v)

            st.markdown("**Ranking completo**")
            df_op_compacta = pd.DataFrame(
                [
                    {
                        "Ativo": o["ticker"],
                        "Setor": o["setor"],
                        "Preço": o["preco"],
                        "Margem conservadora (%)": o["margem_usada"],
                        "Veredito": veredito.montar_veredito(o)["rotulo"],
                    }
                    for o in oportunidades
                ]
            )
            st.dataframe(df_op_compacta, width='stretch', hide_index=True)
            st.caption(
                "Ranqueado pela margem pessimista quando disponível (cenário "
                "conservador da projeção). Payout > 100% = paga mais do que lucra."
            )

            with st.expander("Ver tabela técnica completa (todas as métricas)"):
                df_op = pd.DataFrame(
                    [
                        {
                            "Ativo": o["ticker"],
                            "Setor": o["setor"],
                            "Preço": o["preco"],
                            "Desconto máx. 52s (%)": o["desconto_maxima"],
                            "Teto retro.": o["teto_retrospectivo"],
                            "Margem retro. (%)": o["margem_retrospectivo"],
                            "Teto projetivo": o["teto_projetivo"],
                            "Margem proj. (%)": o["margem_projetivo"],
                            "Margem pessimista (%)": o["margem_projetivo_pessimista"],
                            "Cresc. aplicado (%)": o["crescimento_aplicado"],
                            "R² tendência": o["r2_tendencia"],
                            "Confiança": o["confianca_tendencia"],
                            "Payout (%)": o["payout_calculado"],
                            "P/L": o.get("pl"),
                            "P/VP": o.get("pvp"),
                            "ROE (%)": round(o["roe"] * 100, 1) if o.get("roe") is not None else None,
                            "Anos c/ dividendo": o["anos_com_dividendo"],
                            "Anos seguidos": o.get("anos_consecutivos"),
                        }
                        for o in oportunidades
                    ]
                )
                st.dataframe(df_op, width='stretch', hide_index=True)

            top15 = oportunidades[:15]
            fig3 = go.Figure(
                go.Bar(
                    x=[o["ticker"] for o in top15],
                    y=[o["margem_usada"] for o in top15],
                    marker_color=[cor_diverging(o["margem_usada"]) for o in top15],
                    text=[f"{o['margem_usada']:+.1f}%" if o["margem_usada"] is not None else "-" for o in top15],
                    textposition="outside",
                )
            )
            fig3.update_layout(
                title="Top 15 por margem do preço-teto", yaxis_title="Margem (%)", height=380, showlegend=False
            )
            fig3.add_hline(y=0, line_color=COR_NEUTRA, line_width=1)
            st.plotly_chart(fig3, width='stretch', theme="streamlit")
    else:
        st.info("Clique em 'Buscar oportunidades' — varrer a watchlist inteira demora alguns segundos.")

# --------------------------------------------------------------- Preço-teto
with aba_teto:
    st.subheader("Detalhe do preço-teto projetivo")
    todos_tickers = sorted(set(carteira_alvo.keys()) | set(watchlist.keys()))
    ticker_escolhido = st.selectbox("Ativo", todos_tickers)

    if ticker_escolhido:
        yield_minimo = carteira_alvo.get(ticker_escolhido, {}).get(
            "yield_minimo", settings["yield_minimo_padrao"]
        )
        with st.spinner(f"Buscando {ticker_escolhido}..."):
            bruto, aviso = dados.buscar_dados_ativo(
                ticker_escolhido, forcar_atualizacao=st.session_state.forcar_atualizacao
            )
        if aviso:
            st.warning(aviso)

        if bruto is None:
            st.error(f"Sem dados para {ticker_escolhido}.")
        else:
            fundamentos = bruto.get("fundamentos") or {}
            teto_info = preco_teto.calcular_preco_teto(
                bruto["preco_atual"], bruto["dividendos"], yield_minimo,
                settings["crescimento_max_projetado"],
                trailing_eps=fundamentos.get("trailing_eps"),
            )
            v_teto = veredito.montar_veredito({
                "ticker": ticker_escolhido.replace(".SA", ""),
                "roe": fundamentos.get("roe"),
                "desconto_maxima": round((1 - bruto["preco_atual"] / bruto["maxima_52s"]) * 100, 1),
                **teto_info,
            })
            st.badge(v_teto["texto"], color=v_teto["cor"])
            st.caption(v_teto["explicacao"])

            col1, col2, col3, col4 = st.columns(4)
            col1.metric("Preço atual", f"R$ {bruto['preco_atual']:.2f}")
            col2.metric(
                "Teto retrospectivo",
                f"R$ {teto_info['teto_retrospectivo']:.2f}" if teto_info["teto_retrospectivo"] else "-",
                f"{teto_info['margem_retrospectivo']:+.1f}%" if teto_info["margem_retrospectivo"] is not None else None,
            )
            col3.metric(
                "Teto projetivo (central)",
                f"R$ {teto_info['teto_projetivo']:.2f}" if teto_info["teto_projetivo"] else "-",
                f"{teto_info['margem_projetivo']:+.1f}%" if teto_info["margem_projetivo"] is not None else None,
            )
            col4.metric(
                "Crescimento aplicado",
                f"{teto_info['crescimento_aplicado']:+.1f}%" if teto_info["crescimento_aplicado"] is not None else "-",
                f"bruto: {teto_info['crescimento_bruto']:+.1f}%" if teto_info["crescimento_bruto"] is not None else None,
            )

            col5, col6, col7, col8 = st.columns(4)
            col5.metric(
                "Teto pessimista",
                f"R$ {teto_info['teto_projetivo_pessimista']:.2f}" if teto_info["teto_projetivo_pessimista"] else "-",
            )
            col6.metric(
                "Teto otimista",
                f"R$ {teto_info['teto_projetivo_otimista']:.2f}" if teto_info["teto_projetivo_otimista"] else "-",
            )
            col7.metric(
                "Confiança da tendência",
                teto_info["confianca_tendencia"] or "-",
                f"R² = {teto_info['r2_tendencia']}" if teto_info["r2_tendencia"] is not None else None,
            )
            payout = teto_info["payout_calculado"]
            col8.metric(
                "Payout (dividendo / lucro)",
                f"{payout:.0f}%" if payout is not None else "-",
                "⚠ acima do lucro" if payout is not None and payout > 100 else None,
                delta_color="inverse",
            )
            st.caption(
                "Teto pessimista/otimista: faixa construída a partir do erro-padrão "
                "da regressão de dividendos, não é garantia — só mostra o quão "
                "sensível a projeção central é ao ruído do histórico."
            )

            por_ano = preco_teto.somar_dividendos_por_ano(bruto["dividendos"])
            anos = sorted(por_ano)
            if anos:
                from datetime import datetime

                ano_atual = datetime.now().year
                cores = [COR_PROJECAO if a == ano_atual else COR_POSITIVA for a in anos]
                fig4 = go.Figure(
                    go.Bar(
                        x=[str(a) for a in anos],
                        y=[por_ano[a] for a in anos],
                        marker_color=cores,
                        text=[f"{por_ano[a]:.2f}" for a in anos],
                        textposition="outside",
                    )
                )
                fig4.update_layout(
                    title="Dividendos pagos por ano civil (laranja = ano em andamento)",
                    yaxis_title="R$ por unidade", height=380, showlegend=False,
                )
                st.plotly_chart(fig4, width='stretch', theme="streamlit")
            else:
                st.info("Sem histórico de dividendos suficiente pra esse ativo.")

# ------------------------------------------------------------- Calendário
with aba_calendario:
    st.subheader("Calendário mensal de dividendos esperados")
    st.caption(
        "NÃO é previsão de data exata — datas de pagamento variam ano a ano. "
        "Mostra em que meses cada ativo da sua carteira pagou dividendo nos "
        "últimos anos, e quanto isso renderia hoje com a quantidade que você "
        "tem. Ano corrente é excluído por estar incompleto."
    )

    tickers_com_posicao = [t for t in carteira_alvo if config.quantidade(posicao, t) > 0]
    if not tickers_com_posicao:
        st.info("Registre alguma posição na aba 'Minha Carteira' pra ver o calendário.")
    else:
        with st.spinner("Buscando histórico de dividendos..."):
            brutos_cal, avisos_cal = dados.buscar_varios(
                tickers_com_posicao, forcar_atualizacao=st.session_state.forcar_atualizacao
            )
        for aviso in avisos_cal:
            st.warning(aviso)

        dividendos_por_ticker = {t: b["dividendos"] for t, b in brutos_cal.items()}
        por_ticker, totais_por_mes = calendario.calcular_calendario_carteira(posicao, dividendos_por_ticker)

        if not por_ticker:
            st.info("Nenhum ativo da carteira tem histórico de dividendo suficiente.")
        else:
            tickers_com_cal = sorted(por_ticker, key=lambda t: t.replace(".SA", ""))
            z = [
                [por_ticker[t].get(m, {}).get("valor_esperado") for m in range(1, 13)]
                for t in tickers_com_cal
            ]
            texto_hover = [
                [
                    (
                        f"{t.replace('.SA','')} / {calendario.MESES_NOMES[m-1]}<br>"
                        f"Esperado: R$ {info['valor_esperado']:.2f}<br>"
                        f"Pagou em {info['anos_com_pagamento']} de {info['anos_observados']} anos"
                    ) if (info := por_ticker[t].get(m)) else ""
                    for m in range(1, 13)
                ]
                for t in tickers_com_cal
            ]
            fig5 = go.Figure(
                go.Heatmap(
                    x=calendario.MESES_NOMES,
                    y=[t.replace(".SA", "") for t in tickers_com_cal],
                    z=z,
                    text=texto_hover,
                    hoverinfo="text",
                    colorscale=ESCALA_SEQUENCIAL,
                    showscale=True,
                    colorbar=dict(title="R$ esperado"),
                    xgap=2, ygap=2,
                )
            )
            fig5.update_layout(title="Valor esperado por ativo e mês (R$)", height=120 + 32 * len(tickers_com_cal))
            st.plotly_chart(fig5, width='stretch', theme="streamlit")

            fig6 = go.Figure(
                go.Bar(
                    x=calendario.MESES_NOMES,
                    y=[totais_por_mes[m] for m in range(1, 13)],
                    marker_color=CATEGORICO[0],
                    text=[f"R$ {totais_por_mes[m]:.0f}" for m in range(1, 13)],
                    textposition="outside",
                )
            )
            fig6.update_layout(
                title="Total esperado por mês (soma de todos os ativos)",
                yaxis_title="R$", height=340, showlegend=False,
            )
            st.plotly_chart(fig6, width='stretch', theme="streamlit")

            st.caption(f"Total esperado no ano (últimos {calendario.ANOS_HISTORICO_CALENDARIO} anos, média): "
                       f"R$ {sum(totais_por_mes.values()):.2f}")

            linhas_tabela = []
            for t in tickers_com_cal:
                for m in sorted(por_ticker[t]):
                    info = por_ticker[t][m]
                    linhas_tabela.append(
                        {
                            "Mês": calendario.MESES_NOMES[m - 1],
                            "Ativo": t.replace(".SA", ""),
                            "Valor esperado (R$)": info["valor_esperado"],
                            "Média por ação (R$)": info["media_por_acao"],
                            "Consistência": f"{info['anos_com_pagamento']}/{info['anos_observados']} anos",
                        }
                    )
            ordem_mes = {nome: i for i, nome in enumerate(calendario.MESES_NOMES)}
            linhas_tabela.sort(key=lambda r: ordem_mes[r["Mês"]])
            st.dataframe(pd.DataFrame(linhas_tabela), width='stretch', hide_index=True)

# --------------------------------------------------------------- Backtest
with aba_backtest:
    st.subheader("Backtest: e se você tivesse seguido esse método no passado?")
    st.warning(
        "Isso é uma checagem retrospectiva de uma hipótese, **não é previsão**. "
        "Usa os ativos, pesos-alvo e yield mínimo de HOJE aplicados retroativamente "
        "— você provavelmente não tinha essa carteira nem esses critérios há 5 anos. "
        "E como você escolheu esses ativos agora (já sabendo, ainda que meio "
        "inconscientemente, quais deram certo), o resultado tende a parecer melhor "
        "do que a régua teria sido de forma cega no passado. Trate como uma "
        "checagem de sanidade, não como prova de que o método funciona.",
        icon="⚠️",
    )

    col_a, col_b, col_c = st.columns(3)
    anos_backtest = col_a.selectbox("Período", [3, 5, 10], index=1, format_func=lambda a: f"{a} anos")
    aporte_backtest = col_b.number_input(
        "Aporte mensal simulado (R$)", min_value=50.0, value=float(orcamento), step=50.0, key="aporte_backtest"
    )
    col_c.write("")
    col_c.write("")
    rodar = col_c.button("▶️ Rodar backtest")

    if rodar:
        st.session_state.backtest_resultado = None
        with st.spinner("Buscando histórico completo e simulando mês a mês (pode levar ~30s)..."):
            df_bt, avisos_bt, alocacao_bt = backtest.simular_carteira(
                carteira_alvo, aporte_backtest, settings["fator_teto"], settings["crescimento_max_projetado"],
                anos=anos_backtest, forcar_atualizacao=st.session_state.forcar_atualizacao,
            )
        st.session_state.backtest_resultado = (df_bt, avisos_bt, alocacao_bt, anos_backtest)

    if st.session_state.get("backtest_resultado"):
        df_bt, avisos_bt, alocacao_bt, anos_rodado = st.session_state.backtest_resultado
        for aviso in avisos_bt:
            st.warning(aviso)

        if df_bt is None or df_bt.empty:
            st.info("Não deu pra simular — veja os avisos acima.")
        else:
            valor_final = df_bt["valor_carteira"].iloc[-1]
            aportado_final = df_bt["aportado_acumulado"].iloc[-1]
            anos_reais = max(len(df_bt) / 12, 0.1)

            def _resumo_serie(coluna):
                """(valor_final, retorno %, CAGR aproximado %) ou (None, None, None)
                se a coluna não existir ou estiver toda vazia (ex: BCB fora do ar)."""
                if coluna not in df_bt.columns or not df_bt[coluna].notna().any() or aportado_final <= 0:
                    return None, None, None
                valor = df_bt[coluna].dropna().iloc[-1]
                retorno = (valor / aportado_final - 1) * 100
                cagr = ((valor / aportado_final) ** (1 / anos_reais) - 1) * 100
                return valor, retorno, cagr

            valor_metodo, retorno_metodo, cagr_metodo = _resumo_serie("valor_carteira")
            valor_bench, retorno_bench, cagr_bench = _resumo_serie("valor_benchmark")
            valor_cdi, retorno_cdi, cagr_cdi = _resumo_serie("valor_cdi120")
            valor_poup, retorno_poup, cagr_poup = _resumo_serie("valor_poupanca")

            with st.container(horizontal=True):
                st.metric("Sua carteira (método)", f"R$ {valor_metodo:,.2f}", f"{retorno_metodo:+.1f}%", border=True)
                if valor_bench is not None:
                    st.metric("Ibovespa", f"R$ {valor_bench:,.2f}", f"{retorno_bench:+.1f}%", border=True)
                if valor_cdi is not None:
                    st.metric("120% do CDI", f"R$ {valor_cdi:,.2f}", f"{retorno_cdi:+.1f}%", border=True)
                if valor_poup is not None:
                    st.metric("Poupança", f"R$ {valor_poup:,.2f}", f"{retorno_poup:+.1f}%", border=True)
                st.metric("Total aportado", f"R$ {aportado_final:,.2f}", border=True)

            partes_cagr = [f"método {cagr_metodo:+.1f}%/ano"]
            if cagr_bench is not None:
                partes_cagr.append(f"Ibovespa {cagr_bench:+.1f}%/ano")
            if cagr_cdi is not None:
                partes_cagr.append(f"120% do CDI {cagr_cdi:+.1f}%/ano")
            if cagr_poup is not None:
                partes_cagr.append(f"poupança {cagr_poup:+.1f}%/ano")
            st.caption(
                "Retorno anualizado aproximado: " + ", ".join(partes_cagr) + ". Aproximado porque os "
                "aportes são mensais (não um único aporte no início) — não é uma TIR/XIRR de verdade, "
                "só uma referência. CDI e poupança vêm de dados oficiais do Banco Central (séries SGS "
                "12 e 196)."
            )

            fig_bt = go.Figure()
            fig_bt.add_trace(go.Scatter(
                x=df_bt.index, y=df_bt["aportado_acumulado"], name="Total aportado",
                line=dict(color=COR_NEUTRA, width=2, dash="dot"),
            ))
            if valor_poup is not None:
                fig_bt.add_trace(go.Scatter(
                    x=df_bt.index, y=df_bt["valor_poupanca"], name="Poupança (mesmo aporte)",
                    line=dict(color=CATEGORICO[3], width=2),
                ))
            if valor_cdi is not None:
                fig_bt.add_trace(go.Scatter(
                    x=df_bt.index, y=df_bt["valor_cdi120"], name="120% do CDI (mesmo aporte)",
                    line=dict(color=CATEGORICO[2], width=2),
                ))
            if valor_bench is not None:
                fig_bt.add_trace(go.Scatter(
                    x=df_bt.index, y=df_bt["valor_benchmark"], name="Ibovespa (mesmo aporte)",
                    line=dict(color=CATEGORICO[1], width=2),
                ))
            fig_bt.add_trace(go.Scatter(
                x=df_bt.index, y=df_bt["valor_carteira"], name="Sua carteira (método)",
                line=dict(color=CATEGORICO[0], width=3),
            ))
            fig_bt.update_layout(
                title=f"Histórico: últimos {anos_rodado} anos, aportando R$ {aporte_backtest:.2f}/mês",
                yaxis_title="R$", height=440,
            )
            st.plotly_chart(fig_bt, width='stretch', theme="streamlit")

            st.divider()
            st.markdown("### 🔮 Projeção pra frente (hipotética — não é previsão)")
            st.warning(
                "Isso é juros compostos com uma taxa **assumida e constante** por "
                "série, não uma bola de cristal. Por padrão usa o CAGR histórico "
                "calculado acima pra cada linha, mas nada garante que esse retorno "
                "vai se repetir — mercado não anda em linha reta. Ajuste as taxas "
                "abaixo pra testar cenários diferentes (inclusive mais pessimistas).",
                icon="🔮",
            )

            valor_carteira_real_hoje = sum(
                config.quantidade(posicao, t) * analises[t]["preco"]
                for t in carteira_alvo if t in analises and config.quantidade(posicao, t) > 0
            )

            anos_projecao = st.selectbox(
                "Projetar por quantos anos?", [5, 10, 15, 20, 30], index=1, key="anos_projecao"
            )
            with st.container(horizontal=True):
                taxa_metodo_proj = st.number_input(
                    "Taxa — método simulado (%/ano)", value=round(cagr_metodo, 1), step=0.5,
                    key="taxa_metodo_proj",
                )
                taxa_real_proj = st.number_input(
                    "Taxa — minha carteira real (%/ano)", value=round(cagr_metodo, 1), step=0.5,
                    key="taxa_real_proj", help="Por padrão usa a mesma taxa do método simulado.",
                )
                taxa_bench_proj = st.number_input(
                    "Taxa — Ibovespa (%/ano)",
                    value=round(cagr_bench, 1) if cagr_bench is not None else 8.0,
                    step=0.5, key="taxa_bench_proj",
                )
                taxa_cdi_proj = st.number_input(
                    "Taxa — 120% do CDI (%/ano)",
                    value=round(cagr_cdi, 1) if cagr_cdi is not None else 10.0,
                    step=0.5, key="taxa_cdi_proj",
                )
                taxa_poup_proj = st.number_input(
                    "Taxa — poupança (%/ano)",
                    value=round(cagr_poup, 1) if cagr_poup is not None else 6.0,
                    step=0.5, key="taxa_poup_proj",
                )

            valores_iniciais_proj = {
                "metodo": valor_metodo, "real": valor_carteira_real_hoje if valor_carteira_real_hoje > 0 else None,
                "bench": valor_bench, "cdi": valor_cdi, "poup": valor_poup,
            }
            taxas_proj = {
                "metodo": taxa_metodo_proj, "real": taxa_real_proj,
                "bench": taxa_bench_proj, "cdi": taxa_cdi_proj, "poup": taxa_poup_proj,
            }
            df_proj = backtest.projetar_futuro(valores_iniciais_proj, aporte_backtest, taxas_proj, anos_projecao)

            fig_proj = go.Figure()
            nomes_series = [
                ("poup", "Poupança", CATEGORICO[3], 2),
                ("bench", "Ibovespa", CATEGORICO[1], 2),
                ("cdi", "120% do CDI", CATEGORICO[2], 2),
                ("metodo", "Sua carteira (método simulado)", CATEGORICO[0], 3),
                ("real", "Minha carteira real (a partir de hoje)", CATEGORICO[6], 3),
            ]
            for chave, nome, cor, largura in nomes_series:
                if chave in df_proj.columns:
                    fig_proj.add_trace(go.Scatter(
                        x=df_proj.index, y=df_proj[chave], name=nome, line=dict(color=cor, width=largura),
                    ))
            fig_proj.update_layout(
                title=f"Projeção: próximos {anos_projecao} anos, aportando R$ {aporte_backtest:.2f}/mês",
                yaxis_title="R$", height=460,
            )
            st.plotly_chart(fig_proj, width='stretch', theme="streamlit")

            if valor_carteira_real_hoje > 0:
                st.caption(
                    f"'Minha carteira real' começa do seu valor atual de verdade "
                    f"(R$ {valor_carteira_real_hoje:,.2f}, mesmo cálculo da aba 'Minha Carteira'), não "
                    f"do resultado simulado do backtest (R$ {valor_metodo:,.2f}) — são pontos de "
                    "partida diferentes, por isso aparecem como duas linhas separadas. Se a taxa "
                    f"assumida ({taxa_real_proj:+.1f}%/ano) se mantiver, em {anos_projecao} anos sua "
                    f"carteira real projetada seria **R$ {df_proj['real'].iloc[-1]:,.2f}**."
                )
            else:
                st.caption(
                    "'Minha carteira real' não aparece no gráfico porque você ainda não tem nenhuma "
                    "posição registrada com quantidade > 0 — registre em 'Minha Carteira' pra essa "
                    "linha entrar."
                )

            st.markdown("**Como a compra realmente se dividiu (vs. o peso-alvo que você definiu)**")
            df_alocacao = pd.DataFrame(
                [
                    {
                        "Ativo": t.replace(".SA", ""),
                        "Peso-alvo (%)": info["peso_alvo"],
                        "Ficou com (%)": info["pct_da_carteira"],
                        "Valor final (R$)": info["valor"],
                    }
                    for t, info in sorted(alocacao_bt.items(), key=lambda kv: -kv[1]["pct_da_carteira"])
                ]
            )
            st.dataframe(df_alocacao, width='stretch', hide_index=True)
            st.caption(
                "Se algum ativo ficou bem abaixo do peso-alvo (ou em 0%), é porque ele quase nunca "
                "venceu o ranking de prioridade nesse período — comum em ativos sem dividendo "
                "(cripto) ou com yield mínimo exigido alto demais pro perfil real do ativo (ex: "
                "BDRs de empresas americanas maduras, que pagam yield baixo). Isso não é um erro "
                "do backtest: é o próprio método mostrando que, com esses critérios, ele nunca "
                "teria comprado esse ativo de verdade — vale revisar o yield mínimo dele na aba "
                "'Minha Carteira' se você quer que ele participe mais."
            )
            st.caption(
                "Limitações: Ibovespa aqui é índice de preço puro (sem dividendos reinvestidos); "
                "sua carteira simulada reinveste os dividendos recebidos no aporte do mês seguinte "
                "— isso favorece um pouco a carteira na comparação. CDI e poupança aqui são "
                "**brutos, sem Imposto de Renda** — poupança é isenta de IR por lei, mas um "
                "investimento de verdade em 120% do CDI (CDB, Tesouro etc.) desconta IR regressivo "
                "(15% a 22,5% sobre o rendimento), então o valor líquido real seria menor que o "
                "mostrado aqui. Fundamentos (ROE, payout) não entram na simulação mês a mês."
            )
    else:
        st.info("Escolha o período e clique em 'Rodar backtest' — a primeira vez demora ~30s pra buscar o histórico completo.")

# ----------------------------------------------------------- Técnico (ICT)
with aba_tecnica:
    st.subheader("Leitura técnica: candles, médias, RSI e Power of Three (ICT)")
    st.warning(
        "**Isso é separado de tudo o mais no app e NÃO entra no Veredito nem no "
        "Score de rebalanceamento.** É uma lente de curto/médio prazo, não uma "
        "segunda recomendação. Em especial sobre o **Power of Three (PO3 / "
        "Acumulação-Manipulação-Distribuição)**: é um conceito do ICT (Inner "
        "Circle Trader), popular mas sem validação estatística acadêmica e sem "
        "definição mecânica única — a implementação abaixo é UMA "
        "operacionalização objetiva de uma ideia que, na comunidade que a usa, "
        "é lida com discricionariedade. Foi pensado originalmente pra gráficos "
        "intraday (minutos); aqui está adaptado pro diário, o que já é uma "
        "adaptação por conta própria. Trate como contexto de leitura de "
        "gráfico, não como sinal de compra.",
        icon="⚠️",
    )

    todos_tickers_tec = sorted(set(carteira_alvo.keys()) | set(watchlist.keys()))
    ticker_tec = st.selectbox("Ativo", todos_tickers_tec, key="ticker_tecnico")

    with st.expander("Ajustar parâmetros do PO3 (avançado)"):
        col_p1, col_p2, col_p3 = st.columns(3)
        janela_consolidacao = col_p1.slider("Candles na acumulação", 5, 30, 12)
        limiar_range_pct = col_p2.slider("Amplitude máx. da faixa (%)", 2.0, 20.0, 8.0, 0.5)
        janela_confirmacao = col_p3.slider("Candles p/ confirmar (manip./distrib.)", 5, 30, 15)

    if ticker_tec:
        with st.spinner(f"Buscando {ticker_tec}..."):
            bruto_tec, aviso_tec = dados.buscar_dados_ativo(
                ticker_tec, forcar_atualizacao=st.session_state.forcar_atualizacao
            )
        if aviso_tec:
            st.warning(aviso_tec)

        if bruto_tec is None or not bruto_tec.get("precos_diarios"):
            st.error(f"Sem dados de preço diário suficientes pra {ticker_tec}.")
        else:
            df_tec = tecnica.calcular_indicadores(bruto_tec["precos_diarios"])
            suportes, resistencias = tecnica.identificar_suporte_resistencia(df_tec)
            ciclos_po3 = tecnica.identificar_fases_po3(
                df_tec, janela_consolidacao, limiar_range_pct, janela_confirmacao
            )

            fig_tec = make_subplots(
                rows=2, cols=1, shared_xaxes=True, row_heights=[0.75, 0.25],
                vertical_spacing=0.04,
            )

            fig_tec.add_trace(
                go.Candlestick(
                    x=df_tec.index, open=df_tec["Open"], high=df_tec["High"],
                    low=df_tec["Low"], close=df_tec["Close"], name=ticker_tec,
                    increasing_line_color=COR_POSITIVA, decreasing_line_color=COR_NEGATIVA,
                ),
                row=1, col=1,
            )
            fig_tec.add_trace(
                go.Scatter(x=df_tec.index, y=df_tec["MA50"], name="Média 50", line=dict(color=CATEGORICO[1], width=1.5)),
                row=1, col=1,
            )
            fig_tec.add_trace(
                go.Scatter(x=df_tec.index, y=df_tec["MA200"], name="Média 200", line=dict(color=CATEGORICO[6], width=1.5)),
                row=1, col=1,
            )

            for s in suportes:
                fig_tec.add_hline(y=s["preco"], line_dash="dot", line_color=COR_POSITIVA, opacity=0.5, row=1, col=1)
            for r in resistencias:
                fig_tec.add_hline(y=r["preco"], line_dash="dot", line_color=COR_NEGATIVA, opacity=0.5, row=1, col=1)

            for ciclo in ciclos_po3[:8]:
                cor_zona = COR_POSITIVA if ciclo["distribuicao_direcao"] == "alta" else (
                    COR_NEGATIVA if ciclo["distribuicao_direcao"] == "baixa" else COR_NEUTRA
                )
                fig_tec.add_shape(
                    type="rect", xref="x", yref="y",
                    x0=ciclo["acumulacao_inicio"], x1=ciclo["manipulacao_data"],
                    y0=ciclo["faixa_baixa"], y1=ciclo["faixa_alta"],
                    fillcolor=cor_zona, opacity=0.12, line=dict(color=cor_zona, width=1),
                    row=1, col=1,
                )
                if ciclo["distribuicao_confirmada"]:
                    fig_tec.add_annotation(
                        x=ciclo["distribuicao_data"], y=ciclo["faixa_alta"] if ciclo["distribuicao_direcao"] == "alta" else ciclo["faixa_baixa"],
                        text="D", showarrow=True, arrowhead=2, arrowcolor=cor_zona,
                        font=dict(color=cor_zona, size=11), row=1, col=1,
                    )

            fig_tec.add_trace(
                go.Scatter(x=df_tec.index, y=df_tec["RSI14"], name="RSI (14)", line=dict(color=CATEGORICO[0], width=1.5)),
                row=2, col=1,
            )
            fig_tec.add_hline(y=70, line_dash="dot", line_color=COR_NEGATIVA, opacity=0.6, row=2, col=1)
            fig_tec.add_hline(y=30, line_dash="dot", line_color=COR_POSITIVA, opacity=0.6, row=2, col=1)

            fig_tec.update_layout(
                height=650, showlegend=True,
                title=f"{ticker_tec.replace('.SA', '')} — candles, médias móveis, suporte/resistência e PO3",
                xaxis_rangeslider_visible=False,
            )
            fig_tec.update_yaxes(title_text="R$", row=1, col=1)
            fig_tec.update_yaxes(title_text="RSI", range=[0, 100], row=2, col=1)
            st.plotly_chart(fig_tec, width='stretch', theme="streamlit")

            st.caption(
                "Linhas pontilhadas azuis/vermelhas no preço = suporte/resistência (topos e fundos "
                "locais). Caixas sombreadas = faixa de acumulação de um ciclo PO3; a cor indica a "
                "direção da distribuição (azul = alta, vermelho = baixa, cinza = manipulação sem "
                "distribuição confirmada ainda); 'D' marca onde a distribuição foi confirmada. "
                "RSI acima de 70 = tradicionalmente lido como sobrecomprado; abaixo de 30 = "
                "sobrevendido — isso também é descritivo, não veredito."
            )

            st.markdown("**Ciclos PO3 detectados (mais recente primeiro)**")
            if ciclos_po3:
                df_ciclos = pd.DataFrame(
                    [
                        {
                            "Acumulação": f"{c['acumulacao_inicio']} → {c['acumulacao_fim']}",
                            "Faixa": f"R$ {c['faixa_baixa']:.2f} – R$ {c['faixa_alta']:.2f}",
                            "Manipulação": f"{c['manipulacao_data']} ({c['manipulacao_tipo']})",
                            "Distribuição": (
                                f"{c['distribuicao_data']} ({c['distribuicao_direcao']})"
                                if c["distribuicao_confirmada"] else "não confirmada"
                            ),
                        }
                        for c in ciclos_po3
                    ]
                )
                st.dataframe(df_ciclos, width='stretch', hide_index=True)
            else:
                st.info("Nenhum ciclo PO3 detectado nesse histórico com os parâmetros atuais — tente afrouxar a amplitude máxima da faixa.")
