# 📊 Dashboard Financeiro Pessoal

Ferramenta de apoio a aportes mensais em ações da B3 (e algumas ações
americanas), com rebalanceamento de carteira, preço-teto (método Bazin
retrospectivo e projetivo), screening de oportunidades, backtest histórico
contra Ibovespa/CDI/poupança e uma camada de leitura técnica — tudo rodando
localmente como um app web (Streamlit), sem depender de nenhum serviço pago.

> ⚠️ **Isso não prevê se uma ação vai subir ou cair, e não é recomendação de
> investimento.** É uma calculadora de rebalanceamento e de indicadores
> financeiros — organiza dados públicos de um jeito disciplinado. A decisão
> de compra e o risco são sempre do usuário.

## Por que esse projeto

Investir com regularidade (aportes mensais) levanta a mesma pergunta todo
mês: "de tudo que eu acompanho, o que faz mais sentido comprar agora?".
Esse projeto nasceu como uma calculadora simples de rebalanceamento e foi
crescendo pra responder essa pergunta com mais de uma lente — fundamentos
(dividendo, lucro, patrimônio), histórico (backtest vs. referências de
mercado) e leitura de gráfico — sempre deixando claro o que é dado
verificável e o que é hipótese.

## ✨ Funcionalidades

- **Rebalanceamento por peso-alvo**: você define os ativos e o peso (%) de
  cada um; o app compara com o que você já tem e prioriza o aporte do mês.
- **Preço-teto (método Bazin)**, em duas versões:
  - *Retrospectivo*: dividendos dos últimos 12 meses ÷ yield mínimo exigido.
  - *Projetivo*: regressão log-linear sobre o histórico de dividendos (não
    só ponta-a-ponta), com R² e nível de confiança expostos, faixa
    pessimista/otimista baseada no erro-padrão da própria regressão, e um
    teto de crescimento aplicado pra não extrapolar tendências irreais.
- **Critérios de valuation adicionais**: P/L, P/VP, critério de Graham
  (P/L × P/VP), ROE e sequência de anos consecutivos pagando dividendo.
- **Veredito transparente**: um selo (🟢/🟡/🔴) por ativo que resume os
  critérios acima em regras simples e visíveis — nunca uma caixa-preta, e
  nunca usado como recomendação de compra.
- **Screening de oportunidades**: varre uma lista curada de boas pagadoras
  de dividendo da B3 (e algumas ações americanas, com conversão de câmbio
  automática) que você ainda não tem, ranqueando pela mesma régua.
- **Calendário de dividendos**: em que meses cada ativo da carteira costuma
  pagar, e quanto isso renderia hoje com a posição atual.
- **Backtest histórico**: simula ter seguido o método mês a mês nos últimos
  3/5/10 anos, comparando com Ibovespa, 120% do CDI e poupança — CDI e
  poupança vêm de dados **oficiais do Banco Central** (API SGS, séries 12 e
  196), não de aproximação.
- **Projeção pra frente**: juros compostos com taxa assumida (editável) a
  partir de hoje, incluindo o valor real da carteira do usuário separado do
  resultado simulado do backtest.
- **Leitura técnica**: candlestick, médias móveis, RSI, suporte/resistência
  e uma implementação objetiva do conceito "Power of Three" (ICT) —
  **totalmente isolada da lógica de rebalanceamento**, claramente marcada
  como especulativa.
- **Gráficos de composição** por setor e por tipo de ativo.
- Interface 100% em português, local, sem enviar dados a nenhum servidor
  além das APIs públicas de mercado (Yahoo Finance e Banco Central).

## 🖼️ Screenshots

<img width="1914" height="951" alt="image" src="https://github.com/user-attachments/assets/b29adf23-4f8c-429a-ba63-e0e0de09ed42" />

<img width="1674" height="949" alt="image" src="https://github.com/user-attachments/assets/eb25163c-5043-46dc-bf66-99d7cdc3d5c3" />



## 🛠️ Stack

- **Python 3.10+**
- **[Streamlit](https://streamlit.io/)** — interface web
- **[yfinance](https://github.com/ranaroussi/yfinance)** — dados de mercado (Yahoo Finance)
- **API SGS do Banco Central** — séries oficiais de CDI e poupança
- **Plotly** — gráficos interativos
- **pandas** — manipulação de dados

## 🏗️ Arquitetura

```
app.py                      # interface Streamlit (única UI)
core/
  config.py                  # lê/salva os JSONs de configuração
  dados.py                    # busca no Yahoo Finance + cache em disco
  preco_teto.py                # preço-teto Bazin: retrospectivo e projetivo
  analise.py                   # combina dados + preço-teto por ativo
  rebalanceamento.py            # gap de peso-alvo, score, sugestão de compra
  screening.py                  # ranking de oportunidades fora da carteira
  calendario.py                 # calendário mensal de dividendos esperados
  veredito.py                    # selo transparente Atrativo/Neutro/Cautela
  backtest.py                    # simulação histórica + projeção futura
  tecnica.py                     # candles, médias, RSI, suporte/resistência, PO3
```

A lógica de negócio (`core/`) é totalmente desacoplada da interface — cada
módulo pode ser testado isoladamente sem depender do Streamlit.

## 🚀 Como rodar

Pré-requisito: [Python 3.10+](https://www.python.org/downloads/) instalado
(marque "Add python.exe to PATH" na instalação, no Windows).

1. Clone o repositório.
2. Dê duplo-clique em **`instalar.bat`** (Windows) — cria o ambiente
   virtual e instala as dependências. Em Linux/Mac, use:
   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. Dê duplo-clique em **`iniciar.bat`** (ou rode
   `streamlit run app.py`) — o app abre automaticamente no navegador.

Na primeira execução, o app já mostra uma carteira de exemplo (definida em
`core/config.py`) mesmo sem nenhum arquivo de configuração ainda existir.
Edite os ativos, pesos e posição pela própria interface, na aba "Minha
Carteira", e clique em "Salvar carteira" — só a partir daí os arquivos
`carteira_alvo.json` e `minha_posicao.json` são criados de verdade, sempre
locais e nunca versionados (veja `.gitignore`).

## ⚠️ Limitações conhecidas

- Dados vêm do Yahoo Finance (`yfinance`) — cobertura e qualidade variam
  para tickers menores da B3.
- O preço-teto não se aplica bem a ativos sem dividendo ou pagadores muito
  cíclicos — por isso a margem projetiva aparece ao lado da retrospectiva.
- O payout (dividendo ÷ lucro) não funciona bem para FIIs/REITs, que usam
  métricas de fluxo de caixa (FFO/AFFO) em vez de lucro contábil.
- O backtest usa os pesos-alvo e critérios de HOJE aplicados
  retroativamente — é uma checagem de sanidade, não uma prova de que o
  método funciona no futuro.
- CDI e poupança no backtest são valores **brutos, sem Imposto de Renda**.

## 📄 Licença

Distribuído sob a licença MIT — veja [LICENSE](LICENSE).
