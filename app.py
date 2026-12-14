
import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from analises import calcular_desempenho_vendedores, calcular_margem_anual_categoria
from chatbot import renderizar_chatbot
from etl import (
    carregar_dimensoes,
    carregar_linhas,
    carregar_inadimplencia,
    carregar_historico_completo_chat,
)
from datetime import date, timedelta
import time
import json
import os
import smtplib
import ssl
import html
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from dotenv import load_dotenv
from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable

load_dotenv()

# ============================================================
# 1. CONFIGURAÇÃO
# ============================================================

st.set_page_config(
    page_title="InsightsAI",
    page_icon="📡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ============================================================
# 2. IDENTIDADE VISUAL
# ============================================================

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

:root {
    --bg: #030507;
    --panel: #090e14;
    --panel2: #0d141d;
    --border: #172b38;
    --cyan: #00d9ff;
    --blue: #168bff;
    --purple: #a78bfa;
    --green: #00e6a8;
    --text: #e8f7ff;
    --muted: #8196a6;
}

html, body, [class*="css"] {
    font-family: 'Inter', sans-serif;
}

.stApp {
    background-color: var(--bg);
    background-image:
        linear-gradient(rgba(0, 217, 255, .035) 1px, transparent 1px),
        linear-gradient(90deg, rgba(0, 217, 255, .035) 1px, transparent 1px),
        radial-gradient(ellipse at 18% 0%, rgba(0, 180, 220, .13), transparent 38%),
        radial-gradient(ellipse at 88% 12%, rgba(35, 70, 160, .12), transparent 36%),
        linear-gradient(145deg, #030507 0%, #070b11 55%, #030609 100%);
    background-size: 34px 34px, 34px 34px, auto, auto, auto;
    color: var(--text);
}

.block-container {
    max-width: 1750px;
    padding-top: 1.5rem;
    padding-bottom: 8rem;
}

/* Evita que o campo fixo do chatbot cubra o final do dashboard. */
[data-testid="stChatInput"] {
    z-index: 1000;
}

/* Permite que nomes extensos de clientes sejam exibidos por inteiro. */
.customer-name-wrap {
    white-space: normal;
    overflow-wrap: anywhere;
    word-break: break-word;
    line-height: 1.35;
    font-size: 1.35rem;
    font-weight: 700;
    color: var(--text);
}

[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #070b10 0%, #05080c 100%);
    border-right: 1px solid #12303d;
    box-shadow: 8px 0 35px rgba(0,0,0,.35);
}

[data-testid="stSidebar"] > div:first-child {
    padding-top: 1.5rem;
}

.brand {
    font-size: 1.75rem;
    font-weight: 800;
    letter-spacing: -1.3px;
    color: white;
}

.brand span {
    color: var(--cyan);
}

.eyebrow {
    font-size: .68rem;
    color: var(--muted);
    letter-spacing: 2.5px;
    text-transform: uppercase;
    margin-top: 5px;
}

.hero {
    background: linear-gradient(115deg, rgba(8,18,27,.98), rgba(7,13,22,.98) 62%, rgba(9,20,35,.98));
    border: 1px solid #174052;
    border-radius: 18px;
    padding: 23px 26px;
    position: relative;
    overflow: hidden;
    animation: fadeUp .65s ease both;
    box-shadow: 0 12px 40px rgba(0,0,0,.42), inset 0 1px 0 rgba(0,217,255,.06);
}

.hero:after {
    content: "";
    position: absolute;
    width: 260px;
    height: 260px;
    right: -80px;
    top: -150px;
    border-radius: 50%;
    background: rgba(56,189,248,.12);
    filter: blur(35px);
}

.hero-title {
    font-size: 1.8rem;
    font-weight: 800;
    color: white;
    letter-spacing: -.8px;
}

.hero-sub {
    color: #a6b9d0;
    font-size: .82rem;
    margin-top: 7px;
}

.online {
    display: inline-block;
    background: rgba(52,211,153,.12);
    border: 1px solid rgba(52,211,153,.35);
    color: #6ee7b7;
    border-radius: 20px;
    padding: 7px 12px;
    font-size: .68rem;
    font-weight: 700;
    letter-spacing: 1px;
}

.section {
    font-size: 1rem;
    font-weight: 700;
    color: #eaf2ff;
    margin: 18px 0 12px;
}

.kpi {
    background: linear-gradient(145deg, #0c141c, #080d13);
    border: 1px solid #183442;
    border-radius: 14px;
    padding: 17px 18px;
    min-height: 122px;
    animation: fadeUp .6s ease both;
    transition: transform .22s ease, border-color .22s ease,
                box-shadow .22s ease;
    box-shadow: 0 8px 26px rgba(0,0,0,.38), inset 0 1px 0 rgba(0,217,255,.035);
}

.kpi:hover {
    transform: translateY(-4px);
    border-color: var(--cyan);
    box-shadow: 0 9px 30px rgba(0,217,255,.12), 0 0 18px rgba(0,217,255,.05);
}

.kpi-label {
    color: #9db1ca;
    font-size: .72rem;
    font-weight: 600;
    letter-spacing: 1px;
}

.kpi-value {
    color: white;
    font-size: 1.55rem;
    font-weight: 800;
    margin-top: 12px;
    letter-spacing: -.6px;
}

.kpi-note {
    color: #8297b2;
    font-size: .69rem;
    margin-top: 5px;
}

.kpi-dot {
    width: 7px;
    height: 7px;
    display: inline-block;
    border-radius: 50%;
    margin-right: 6px;
}

.panel {
    background: linear-gradient(145deg, #0a1118, #070b10);
    border: 1px solid #162d39;
    border-radius: 15px;
    padding: 13px;
    transition: border-color .2s ease;
}

.panel:hover {
    border-color: #365d80;
}

.panel-title {
    font-size: .88rem;
    font-weight: 700;
    color: #e6efff;
    padding: 5px 7px 0;
}

.panel-sub {
    color: #8499b5;
    font-size: .69rem;
    padding: 4px 7px 0;
}

.status {
    color: #6ee7b7;
    font-size: .68rem;
    letter-spacing: 1px;
}

div[data-testid="stPlotlyChart"] {
    background: transparent;
}

.stButton button {
    border-radius: 9px;
    background: #0a202b;
    color: #eaf6ff;
    border: 1px solid #285b7e;
    font-weight: 600;
    transition: all .2s ease;
}

.stButton button:hover {
    background: #0b3546;
    border-color: var(--cyan);
    color: white;
    transform: translateY(-2px);
}

[data-testid="stMetric"] {
    background: #0a131c;
    border: 1px solid #183442;
    border-radius: 12px;
    padding: 14px;
}

[data-testid="stMetricLabel"] {
    color: #a8bbd2 !important;
}

[data-testid="stMetricValue"] {
    color: white !important;
}

.stTabs [data-baseweb="tab-list"] {
    gap: 12px;
    border-bottom: 1px solid #263d58;
}

.stTabs [data-baseweb="tab"] {
    color: #9db1ca;
}

.stTabs [aria-selected="true"] {
    color: #38bdf8 !important;
}

[data-testid="stDataFrame"] {
    border: 1px solid #162d39;
    border-radius: 10px;
}

div[data-testid="stExpander"] {
    border: 1px solid #162d39;
    border-radius: 10px;
    background: #080e14;
}

hr {
    border-color: #17313c;
}

input, textarea, [data-baseweb="select"] > div {
    background-color: #080e14 !important;
    border-color: #1b3946 !important;
}

[data-testid="stDataFrame"] {
    box-shadow: 0 8px 28px rgba(0,0,0,.28);
}

@keyframes fadeUp {
    from { opacity: 0; transform: translateY(12px); }
    to { opacity: 1; transform: translateY(0); }
}

@keyframes pulse {
    0%, 100% { opacity: .65; }
    50% { opacity: 1; }
}

.live-dot {
    animation: pulse 1.8s infinite;
}

footer {visibility: hidden;}
</style>
""", unsafe_allow_html=True)


# ============================================================
# 3. FUNÇÕES AUXILIARES
# ============================================================

def brl(valor):
    valor = float(valor or 0)
    return (
        f"R$ {valor:,.2f}"
        .replace(",", "X")
        .replace(".", ",")
        .replace("X", ".")
    )


def compactar_moeda(valor):
    valor = float(valor or 0)

    if abs(valor) >= 1_000_000:
        return f"R$ {valor / 1_000_000:.2f} mi".replace(".", ",")

    if abs(valor) >= 1_000:
        return f"R$ {valor / 1_000:.1f} mil".replace(".", ",")

    return brl(valor)


def inteiro(valor):
    return f"{int(valor):,}".replace(",", ".")


def percentual(valor):
    return f"{float(valor or 0):.2f}%".replace(".", ",")


def grafico_layout(fig, altura=340):
    fig.update_layout(
        template="plotly_dark",
        height=altura,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(
            family="Inter",
            color="#b8c9df",
            size=11
        ),
        margin=dict(l=12, r=15, t=25, b=12),
        hoverlabel=dict(
            bgcolor="#172b43",
            bordercolor="#38bdf8",
            font_color="white",
            font_family="Inter"
        ),
        transition=dict(
            duration=450,
            easing="cubic-in-out"
        )
    )
    return fig


def exibir_kpi(coluna, rotulo, valor, nota, cor):
    coluna.markdown(f"""
    <div class="kpi">
        <div class="kpi-label">
            <span class="kpi-dot" style="background:{cor}"></span>
            {rotulo}
        </div>
        <div class="kpi-value">{valor}</div>
        <div class="kpi-note">{nota}</div>
    </div>
    """, unsafe_allow_html=True)


# ============================================================
# 5. CARREGAR DIMENSÕES E FILTROS
# ============================================================

try:
    (
        dim_categorias,
        dim_vendedores,
        dim_pagamentos,
        datas_banco
    ) = carregar_dimensoes()

    data_min = pd.to_datetime(
        datas_banco.loc[0, "primeira_data"]
    ).date()

    data_max = pd.to_datetime(
        datas_banco.loc[0, "ultima_data"]
    ).date()

except Exception as erro:
    st.error(f"Erro ao carregar informações do banco: {erro}")
    st.stop()


# ============================================================
# 6. MENU LATERAL
# ============================================================

with st.sidebar:

    st.markdown(
        '<div class="brand">Insights<span>AI</span></div>',
        unsafe_allow_html=True
    )

    st.markdown(
        '<div class="eyebrow">INTELLIGENCE CENTER</div>',
        unsafe_allow_html=True
    )

    st.divider()

    st.markdown("### ◈ Central de filtros")

    st.caption("PERÍODO DE ANÁLISE")

    periodo = st.selectbox(
        "Selecione o intervalo",
        [
            "Todo o histórico",
            "Este ano",
            "Últimos 12 meses",
            "Últimos 90 dias",
            "Personalizado"
        ],
        index=1
    )

    hoje = data_max

    if periodo == "Todo o histórico":
        inicio = data_min
        fim = data_max

    elif periodo == "Este ano":
        inicio = date(hoje.year, 1, 1)
        fim = hoje

    elif periodo == "Últimos 12 meses":
        inicio = max(
            data_min,
            hoje - timedelta(days=365)
        )
        fim = hoje

    elif periodo == "Últimos 90 dias":
        inicio = max(
            data_min,
            hoje - timedelta(days=90)
        )
        fim = hoje

    else:
        inicio, fim = st.date_input(
            "Intervalo personalizado",
            value=(date(2026, 1, 1), data_max),
            min_value=data_min,
            max_value=data_max,
            format="DD/MM/YYYY"
        ) if False else (None, None)

        datas_personalizadas = st.date_input(
            "Defina as datas",
            value=(max(data_min, date(2026, 1, 1)), data_max),
            min_value=data_min,
            max_value=data_max,
            format="DD/MM/YYYY"
        )

        if isinstance(datas_personalizadas, tuple) and len(datas_personalizadas) == 2:
            inicio, fim = datas_personalizadas
        else:
            st.warning("Selecione as duas datas.")
            st.stop()

    st.divider()

    st.caption("SEGMENTAÇÃO COMERCIAL")

    opcoes_categoria = dim_categorias["descricao"].dropna().tolist()

    categorias_selecionadas = st.multiselect(
        "Categorias",
        options=opcoes_categoria,
        placeholder="Todas as categorias"
    )

    opcoes_vendedor = [
        (int(row.id), row.nome)
        for row in dim_vendedores.itertuples()
    ]

    vendedores_selecionados = st.multiselect(
        "Vendedores",
        options=opcoes_vendedor,
        format_func=lambda x: f"{x[1]} (ID {x[0]})",
        placeholder="Todos os vendedores"
    )

    st.caption("Forma de pagamento: não disponível na estrutura atual do DW.")

    st.divider()

    st.caption("CONTROLES")

    if st.button("⟳ Atualizar dados", use_container_width=True):
        carregar_linhas.clear()
        carregar_dimensoes.clear()
        st.rerun()

    animar = st.toggle("Animações visuais", value=True)

    st.markdown("---")
    st.markdown("**INSIGHTSAI**")
    st.caption("PostgreSQL DW • Python • Pandas • Plotly")
    st.caption("Cache de dados: 5 minutos")


# ============================================================
# 7. CABEÇALHO
# ============================================================

st.markdown("""
<div class="hero">
    <div class="hero-title">INSIGHTS<span style="color:#38bdf8">AI</span></div>
    <div class="hero-sub">
        CENTRAL DE INTELIGÊNCIA COMERCIAL &nbsp; / &nbsp;
        PERFORMANCE ANALYTICS
    </div>
    <div style="margin-top:17px">
        <span class="online">
            <span class="live-dot">●</span> DATA CONNECTION ACTIVE
        </span>
    </div>
</div>
""", unsafe_allow_html=True)

st.markdown("")


# ============================================================
# 8. CARREGAMENTO E APLICAÇÃO DOS FILTROS
# ============================================================

if inicio is None or fim is None or inicio > fim:
    st.error("Verifique o intervalo de datas selecionado.")
    st.stop()

try:
    with st.spinner("Processando inteligência comercial..."):
        df = carregar_linhas(inicio, fim)

except Exception as erro:
    st.error(f"Erro ao consultar o PostgreSQL: {erro}")
    st.stop()

if df.empty:
    st.warning("Não existem registros no período selecionado.")
    st.stop()

# Aplicação dos filtros de dimensão
if categorias_selecionadas:
    df = df[df["categoria"].isin(categorias_selecionadas)]

if vendedores_selecionados:
    ids = [item[0] for item in vendedores_selecionados]
    df = df[df["id_vendedor"].isin(ids)]

if df.empty:
    st.warning("Nenhum resultado encontrado com essa combinação de filtros.")
    st.stop()

try:
    with st.spinner("Carregando indicadores financeiros..."):
        df_inadimplencia = carregar_inadimplencia()
except Exception as erro:
    st.error(f"Erro ao carregar os indicadores financeiros: {erro}")
    st.stop()

total_inadimplente = float(
    df_inadimplencia["valor_atualmente_inadimplente"].sum()
)
total_em_aberto = float(df_inadimplencia["valor_em_aberto"].sum())
total_liquidadas = int(df_inadimplencia["parcelas_liquidadas"].sum())
total_pagas_atraso = int(
    df_inadimplencia["parcelas_pagas_em_atraso"].sum()
)
taxa_atraso_historica = (
    total_pagas_atraso / total_liquidadas * 100
    if total_liquidadas else 0
)


# ============================================================
# 9. CÁLCULOS DOS INDICADORES
# ============================================================

faturamento = df["valor_venda_real"].sum()
custo_estimado = df["custo_estimado"].sum()
margem_estimada = faturamento - custo_estimado

margem_percentual = (
    margem_estimada / faturamento * 100
    if faturamento else 0
)

notas = df["id_nota"].nunique()
unidades = df["quantidade"].sum()
produtos = df["id_produto"].nunique()
vendedores_ativos = df["id_vendedor"].nunique()

ticket_medio = faturamento / notas if notas else 0
faturamento_por_dia = (
    faturamento / max((fim - inicio).days + 1, 1)
)

# Comparação com o período anterior de igual duração
dias_periodo = max((fim - inicio).days + 1, 1)
periodo_anterior_fim = inicio - timedelta(days=1)
periodo_anterior_inicio = max(
    data_min,
    inicio - timedelta(days=dias_periodo)
)

df_anterior = carregar_linhas(
    periodo_anterior_inicio,
    periodo_anterior_fim
)

if not df_anterior.empty:

    if categorias_selecionadas:
        df_anterior = df_anterior[
            df_anterior["categoria"].isin(categorias_selecionadas)
        ]

    if vendedores_selecionados:
        df_anterior = df_anterior[
            df_anterior["id_vendedor"].isin(
                [item[0] for item in vendedores_selecionados]
            )
        ]

    faturamento_anterior = df_anterior["valor_venda_real"].sum()

else:
    faturamento_anterior = 0

variacao = (
    ((faturamento / faturamento_anterior) - 1) * 100
    if faturamento_anterior > 0 else None
)


# ============================================================
# 10. KPIs
# ============================================================

st.markdown(
    '<div class="section">◈ VISÃO EXECUTIVA / INDICADORES</div>',
    unsafe_allow_html=True
)

cores = [
    "#38bdf8", "#a78bfa", "#34d399", "#fbbf24",
    "#60a5fa", "#f472b6", "#22d3ee", "#fb923c"
]

linha1 = st.columns(4)

exibir_kpi(
    linha1[0], "FATURAMENTO",
    compactar_moeda(faturamento),
    "Receita dos itens filtrados", cores[0]
)

exibir_kpi(
    linha1[1], "MARGEM ESTIMADA",
    percentual(margem_percentual),
    compactar_moeda(margem_estimada) + " estimados", cores[2]
)

exibir_kpi(
    linha1[2], "TICKET MÉDIO",
    compactar_moeda(ticket_medio),
    "Receita / notas fiscais", cores[1]
)

exibir_kpi(
    linha1[3], "NOTAS FISCAIS",
    inteiro(notas),
    "Documentos distintos", cores[3]
)

st.markdown("")

linha2 = st.columns(4)

exibir_kpi(
    linha2[0], "UNIDADES VENDIDAS",
    inteiro(unidades),
    "Quantidade total de itens", cores[4]
)

exibir_kpi(
    linha2[1], "PRODUTOS ATIVOS",
    inteiro(produtos),
    "Produtos comercializados", cores[5]
)

exibir_kpi(
    linha2[2], "VENDEDORES ATIVOS",
    inteiro(vendedores_ativos),
    "IDs distintos com vendas", cores[6]
)

exibir_kpi(
    linha2[3], "FATURAMENTO / DIA",
    compactar_moeda(faturamento_por_dia),
    "Média no período selecionado", cores[7]
)

linha3 = st.columns(4)

exibir_kpi(
    linha3[0], "TOTAL INADIMPLENTE",
    compactar_moeda(total_inadimplente),
    "Títulos atualmente classificados como atrasados", cores[3]
)

exibir_kpi(
    linha3[1], "VALOR EM ABERTO",
    compactar_moeda(total_em_aberto),
    "Títulos ainda não liquidados", cores[1]
)

exibir_kpi(
    linha3[2], "ATRASO HISTÓRICO",
    percentual(taxa_atraso_historica),
    f"{inteiro(total_pagas_atraso)} de {inteiro(total_liquidadas)} parcelas liquidadas",
    cores[2]
)

exibir_kpi(
    linha3[3], "TÍTULOS ATRASADOS",
    inteiro(int(df_inadimplencia["parcelas_atualmente_atrasadas"].sum())),
    "Quantidade atualmente em atraso", cores[4]
)

st.markdown("")


if variacao is not None:
    if variacao >= 0:
        st.success(
            f"▲ Faturamento {variacao:.2f}% acima do período anterior equivalente."
        )
    else:
        st.warning(
            f"▼ Faturamento {abs(variacao):.2f}% abaixo do período anterior equivalente."
        )

st.caption(
    f"Período analisado: {inicio.strftime('%d/%m/%Y')} até "
    f"{fim.strftime('%d/%m/%Y')}."
)


# ============================================================
# 11. SÉRIE TEMPORAL
# ============================================================

st.markdown("---")
st.markdown(
    '<div class="section">◈ REVENUE MONITOR / EVOLUÇÃO TEMPORAL</div>',
    unsafe_allow_html=True
)

serie = (
    df.groupby(pd.Grouper(key="data_venda", freq="MS"))
    .agg(
        faturamento=("valor_venda_real", "sum"),
        notas=("id_nota", "nunique")
    )
    .reset_index()
)

col_grafico, col_resumo = st.columns([2.1, 1])

with col_grafico:

    fig = go.Figure()

    fig.add_trace(go.Scatter(
        x=serie["data_venda"],
        y=serie["faturamento"],
        mode="lines+markers",
        name="Faturamento",
        line=dict(color="#38bdf8", width=3, shape="spline"),
        marker=dict(size=6, color="#7dd3fc"),
        fill="tozeroy",
        fillcolor="rgba(56,189,248,0.10)",
        hovertemplate="<b>%{x|%m/%Y}</b><br>R$ %{y:,.2f}<extra></extra>"
    ))

    fig.update_layout(
        template="plotly_dark",
        height=360,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=10, r=10, t=15, b=10),
        font=dict(color="#b8c9df"),
        hovermode="x unified",
        transition=dict(duration=500),
        xaxis=dict(
            title="",
            showgrid=False
        ),
        yaxis=dict(
            title="Faturamento",
            gridcolor="rgba(148,163,184,.12)",
            tickformat="~s"
        )
    )

    st.plotly_chart(
        fig,
        use_container_width=True,
        config={"displayModeBar": True}
    )

with col_resumo:

    st.markdown('<div class="panel">', unsafe_allow_html=True)

    st.markdown("**RESUMO DO PERÍODO**")

    st.metric("Faturamento", compactar_moeda(faturamento))
    st.metric("Notas fiscais", inteiro(notas))
    st.metric("Unidades", inteiro(unidades))

    if not serie.empty:
        melhor_mes = serie.loc[serie["faturamento"].idxmax()]

        st.markdown("---")
        st.caption("MELHOR MÊS DO PERÍODO")
        st.markdown(
            f"**{melhor_mes['data_venda'].strftime('%m/%Y')}**"
        )
        st.markdown(
            f"### {compactar_moeda(melhor_mes['faturamento'])}"
        )

    st.markdown('</div>', unsafe_allow_html=True)


# ============================================================
# 12. DISTRIBUIÇÃO POR CATEGORIA E PAGAMENTO
# ============================================================

st.markdown("---")
st.markdown(
    '<div class="section">◈ SALES MIX / DISTRIBUIÇÃO COMERCIAL</div>',
    unsafe_allow_html=True
)

col_categoria, col_pagamento = st.columns([1.5, 1])

vendas_categoria = (
    df.groupby("categoria", as_index=False)
    .agg(faturamento=("valor_venda_real", "sum"))
    .sort_values("faturamento", ascending=False)
)

with col_categoria:

    fig_cat = px.bar(
        vendas_categoria.sort_values("faturamento"),
        x="faturamento",
        y="categoria",
        orientation="h",
        color="faturamento",
        color_continuous_scale=["#164e63", "#0e7490", "#38bdf8", "#bae6fd"],
        labels={"faturamento": "Receita", "categoria": "Categoria"}
    )

    fig_cat.update_traces(
        hovertemplate="<b>%{y}</b><br>R$ %{x:,.2f}<extra></extra>"
    )

    fig_cat.update_layout(
        coloraxis_showscale=False,
        xaxis_title="Faturamento",
        yaxis_title=""
    )

    grafico_layout(fig_cat, 370)

    st.markdown('<div class="panel-title">FATURAMENTO POR CATEGORIA</div>',
                unsafe_allow_html=True)

    st.plotly_chart(
        fig_cat,
        use_container_width=True,
        config={"displayModeBar": False}
    )

with col_pagamento:
    st.markdown('<div class="panel">', unsafe_allow_html=True)
    st.markdown('<div class="panel-title">COBERTURA DO DATA WAREHOUSE</div>',
                unsafe_allow_html=True)
    st.markdown(
        "A estrutura atual do DW contém fatos de vendas e dimensões de "
        "tempo, produto, cliente e vendedor. Não há dimensão de forma de "
        "pagamento disponível para uma análise confiável.",
        unsafe_allow_html=True
    )
    st.markdown('</div>', unsafe_allow_html=True)


# ============================================================
# 13. PRODUTOS E VENDEDORES
# ============================================================

st.markdown("---")
st.markdown(
    '<div class="section">◈ PERFORMANCE / RANKING E PRODUTOS</div>',
    unsafe_allow_html=True
)

col_produtos, col_vendedores = st.columns(2)

top_produtos = (
    df.groupby("produto", as_index=False)
    .agg(
        faturamento=("valor_venda_real", "sum"),
        unidades=("quantidade", "sum")
    )
    .sort_values("faturamento", ascending=False)
    .head(10)
)

with col_produtos:

    fig_prod = px.bar(
        top_produtos.sort_values("faturamento"),
        x="faturamento",
        y="produto",
        orientation="h",
        color="faturamento",
        color_continuous_scale=["#164e63", "#0e7490", "#38bdf8"],
        hover_data=["unidades"]
    )

    fig_prod.update_layout(
        coloraxis_showscale=False,
        xaxis_title="Faturamento",
        yaxis_title=""
    )

    grafico_layout(fig_prod, 400)

    st.markdown('<div class="panel-title">TOP 10 PRODUTOS</div>',
                unsafe_allow_html=True)

    st.plotly_chart(
        fig_prod,
        use_container_width=True,
        config={"displayModeBar": False}
    )

ranking = (
    df.groupby(["id_vendedor", "vendedor"], dropna=False)
    .agg(
        faturamento=("valor_venda_real", "sum"),
        notas=("id_nota", "nunique")
    )
    .reset_index()
    .sort_values("faturamento", ascending=False)
    .head(10)
)

# ============================================================
# 13.1 INSIGHTS AUTOMÁTICOS DO PERÍODO
# ============================================================

st.markdown("---")
st.markdown(
    '<div class="section">◈ INTELLIGENCE BRIEF / INSIGHTS AUTOMÁTICOS</div>',
    unsafe_allow_html=True
)
st.caption(
    "Leitura automática dos dados do período e dos filtros selecionados. "
    "Os apontamentos são descritivos e não atribuem causas sem evidências."
)

insights = []

if variacao is not None:
    if variacao > 0.5:
        insights.append(("positive", f"Faturamento em alta: {variacao:.2f}% acima do período anterior equivalente."))
    elif variacao < -0.5:
        insights.append(("warning", f"Faturamento em queda: {abs(variacao):.2f}% abaixo do período anterior equivalente. Vale investigar categorias, produtos e vendedores que mais contribuíram para a redução."))
    else:
        insights.append(("neutral", f"Faturamento estável: variação de {variacao:.2f}% frente ao período anterior equivalente."))
else:
    insights.append(("neutral", "Não há faturamento anterior comparável suficiente para calcular a variação."))

if not vendas_categoria.empty:
    cat_lider = vendas_categoria.iloc[0]
    participacao = (float(cat_lider["faturamento"]) / faturamento * 100) if faturamento else 0
    insights.append(("positive", f"Categoria líder: {cat_lider['categoria']} concentra {participacao:.1f}% do faturamento ({compactar_moeda(cat_lider['faturamento'])})."))

if not top_produtos.empty:
    prod_lider = top_produtos.iloc[0]
    insights.append(("neutral", f"Produto de maior receita: {prod_lider['produto']}, com {compactar_moeda(prod_lider['faturamento'])} e {inteiro(prod_lider['unidades'])} unidades."))

if not ranking.empty:
    vend_lider = ranking.iloc[0]
    id_lider = (
        f" (ID {int(vend_lider['id_vendedor'])})"
        if pd.notna(vend_lider["id_vendedor"]) else ""
    )
    insights.append(("positive", f"Destaque comercial: {vend_lider['vendedor']}{id_lider} lidera o ranking com {compactar_moeda(vend_lider['faturamento'])}."))

if margem_percentual < 15:
    insights.append(("warning", f"Atenção à rentabilidade: a margem estimada do recorte é {percentual(margem_percentual)}. Avalie o mix de produtos e os custos cadastrados."))
elif margem_percentual >= 30:
    insights.append(("positive", f"Margem estimada favorável: {percentual(margem_percentual)} no recorte analisado."))
else:
    insights.append(("neutral", f"Margem estimada do período: {percentual(margem_percentual)}."))

if faturamento_anterior > 0 and faturamento > 0 and variacao is not None and variacao < -5:
    if not vendas_categoria.empty:
        insights.append(("warning", "Como houve retração relevante, compare a participação das categorias com o período anterior antes de definir ações comerciais."))

for tipo, mensagem in insights:
    if tipo == "positive":
        st.success("✓ " + mensagem)
    elif tipo == "warning":
        st.warning("! " + mensagem)
    else:
        st.info("◈ " + mensagem)


with col_vendedores:

    fig_vend = px.bar(
        ranking.sort_values("faturamento"),
        x="faturamento",
        y="vendedor",
        orientation="h",
        color="faturamento",
        color_continuous_scale=["#312e81", "#4f46e5", "#818cf8"],
        hover_data=["id_vendedor", "notas"]
    )

    fig_vend.update_layout(
        coloraxis_showscale=False,
        xaxis_title="Faturamento",
        yaxis_title=""
    )

    grafico_layout(fig_vend, 400)

    st.markdown('<div class="panel-title">TOP 10 VENDEDORES</div>',
                unsafe_allow_html=True)

    st.plotly_chart(
        fig_vend,
        use_container_width=True,
        config={"displayModeBar": False}
    )


# ============================================================
# 14. ANÁLISE POR DIA DA SEMANA
# ============================================================

st.markdown("---")

st.markdown(
    '<div class="section">◈ TEMPORAL INTELLIGENCE / PADRÕES DE VENDA</div>',
    unsafe_allow_html=True
)

dias = {
    0: "Segunda",
    1: "Terça",
    2: "Quarta",
    3: "Quinta",
    4: "Sexta",
    5: "Sábado",
    6: "Domingo"
}

df["dia_semana"] = df["data_venda"].dt.dayofweek.map(dias)

ordem_dias = [
    "Segunda", "Terça", "Quarta", "Quinta",
    "Sexta", "Sábado", "Domingo"
]

vendas_dia = (
    df.groupby("dia_semana")
    .agg(
        faturamento=("valor_venda_real", "sum"),
        notas=("id_nota", "nunique")
    )
    .reindex(ordem_dias)
    .reset_index()
)

fig_dia = px.bar(
    vendas_dia,
    x="dia_semana",
    y="faturamento",
    color="faturamento",
    color_continuous_scale=["#164e63", "#38bdf8", "#a78bfa"],
    labels={
        "dia_semana": "Dia da semana",
        "faturamento": "Faturamento"
    }
)

fig_dia.update_layout(
    coloraxis_showscale=False,
    xaxis_title="",
    yaxis_title="Faturamento"
)

grafico_layout(fig_dia, 300)

st.plotly_chart(
    fig_dia,
    use_container_width=True,
    config={"displayModeBar": False}
)


# ============================================================
# 15. RISCO FINANCEIRO / INADIMPLÊNCIA POR UF
# ============================================================

st.markdown("---")
st.markdown(
    '<div class="section">◈ FINANCIAL RISK / ATRASOS POR ESTADO</div>',
    unsafe_allow_html=True
)

st.caption(
    "A taxa histórica considera parcelas liquidadas cujo recebimento ocorreu "
    "após o vencimento. O total inadimplente considera somente títulos "
    "atualmente classificados como ATRASADA no financeiro."
)

uf_exibicao = df_inadimplencia.copy()
uf_exibicao = uf_exibicao[uf_exibicao["parcelas_liquidadas"] > 0]
uf_exibicao = uf_exibicao.sort_values(
    "taxa_atraso_historica", ascending=True
)

if not uf_exibicao.empty:
    fig_uf = px.bar(
        uf_exibicao,
        x="taxa_atraso_historica",
        y="uf",
        orientation="h",
        color="taxa_atraso_historica",
        color_continuous_scale=["#164e63", "#0e7490", "#38bdf8", "#f59e0b"],
        text=uf_exibicao["taxa_atraso_historica"].map(lambda valor: f"{valor:.2f}%"),
        hover_data={
            "parcelas_liquidadas": True,
            "parcelas_pagas_em_atraso": True,
            "taxa_atraso_historica": ":.2f"
        },
        labels={
            "uf": "UF",
            "taxa_atraso_historica": "Taxa histórica de atraso (%)",
            "parcelas_liquidadas": "Parcelas liquidadas",
            "parcelas_pagas_em_atraso": "Pagas em atraso"
        }
    )
    fig_uf.update_traces(
        textposition="outside",
        cliponaxis=False,
        textfont=dict(color="#eaf2ff", size=11)
    )
    fig_uf.update_layout(coloraxis_showscale=False)
    fig_uf.update_xaxes(
        ticksuffix="%",
        title="Taxa histórica de atraso",
        range=[0, max(uf_exibicao["taxa_atraso_historica"].max() * 1.18, 1)]
    )
    fig_uf.update_yaxes(title="")
    grafico_layout(fig_uf, max(360, len(uf_exibicao) * 25))
    st.plotly_chart(
        fig_uf,
        use_container_width=True,
        config={"displayModeBar": False}
    )
else:
    st.info("Não há parcelas liquidadas suficientes para calcular a taxa por UF.")

st.markdown("**DETALHAMENTO POR ESTADO**")
tabela_uf = df_inadimplencia.copy().rename(columns={
    "uf": "UF",
    "parcelas_liquidadas": "Parcelas liquidadas",
    "parcelas_pagas_em_atraso": "Pagas em atraso",
    "taxa_atraso_historica": "Taxa histórica (%)",
    "parcelas_atualmente_atrasadas": "Atrasadas atualmente",
    "valor_atualmente_inadimplente": "Inadimplente atual (R$)"
})
tabela_uf = tabela_uf[[
    "UF", "Parcelas liquidadas", "Pagas em atraso",
    "Taxa histórica (%)", "Atrasadas atualmente",
    "Inadimplente atual (R$)"
]].sort_values("Taxa histórica (%)", ascending=False)
st.dataframe(
    tabela_uf.style.format({
        "Taxa histórica (%)": "{:.2f}%",
        "Inadimplente atual (R$)": "R$ {:,.2f}"
    }),
    use_container_width=True,
    hide_index=True,
    height=420
)


# ============================================================
# 16. DESEMPENHO DOS VENDEDORES / ACIMA E ABAIXO DA MÉDIA
# ============================================================

st.markdown("---")
st.markdown(
    '<div class="section">◈ SALES PERFORMANCE / DESEMPENHO DOS VENDEDORES</div>',
    unsafe_allow_html=True
)
st.caption(
    "A média é calculada pelo faturamento médio entre os vendedores com vendas "
    "no período e nos filtros comerciais selecionados. A comparação não ajusta "
    "diferenças de carteira, território ou tempo de atuação."
)

desempenho_vendedores, media_faturamento_vendedor, acima_media, abaixo_media = (
    calcular_desempenho_vendedores(df)
)

if not desempenho_vendedores.empty:
    kpi_v1, kpi_v2, kpi_v3 = st.columns(3)
    kpi_v1.metric("Faturamento médio por vendedor", compactar_moeda(media_faturamento_vendedor))
    kpi_v2.metric("Acima ou na média", inteiro(acima_media))
    kpi_v3.metric("Abaixo da média", inteiro(abaixo_media))

    grafico_vendedores = desempenho_vendedores.sort_values(
        "faturamento", ascending=True
    ).copy()
    grafico_vendedores["vendedor_label"] = grafico_vendedores.apply(
        lambda linha: f"{linha['vendedor']} (ID {int(linha['id_vendedor'])})",
        axis=1
    )
    grafico_vendedores["cor_desempenho"] = grafico_vendedores["classificacao"]

    fig_desempenho = px.bar(
        grafico_vendedores,
        x="faturamento",
        y="vendedor_label",
        orientation="h",
        color="cor_desempenho",
        color_discrete_map={
            "Acima da média": "#34d399",
            "Abaixo da média": "#f59e0b"
        },
        hover_data={
            "notas": True,
            "diferenca_media_percentual": ":.2f",
            "faturamento": ":,.2f",
            "vendedor_label": False,
            "cor_desempenho": False
        },
        labels={
            "faturamento": "Faturamento",
            "vendedor_label": "Vendedor",
            "cor_desempenho": "Desempenho",
            "notas": "Notas fiscais",
            "diferenca_media_percentual": "Diferença da média (%)"
        }
    )
    fig_desempenho.add_vline(
        x=media_faturamento_vendedor,
        line_dash="dash",
        line_color="#eaf2ff",
        annotation_text=f"Média: {compactar_moeda(media_faturamento_vendedor)}",
        annotation_position="top"
    )
    fig_desempenho.update_layout(
        legend_title_text="",
        margin=dict(l=10, r=25, t=45, b=10)
    )
    grafico_layout(
        fig_desempenho,
        max(420, len(grafico_vendedores) * 27)
    )
    st.plotly_chart(
        fig_desempenho,
        use_container_width=True,
        config={"displayModeBar": False}
    )

    with st.expander("Ver análise completa de desempenho dos vendedores"):
        tabela_desempenho = desempenho_vendedores[[
            "id_vendedor", "vendedor", "faturamento", "notas", "unidades",
            "diferenca_media", "diferenca_media_percentual", "classificacao"
        ]].rename(columns={
            "id_vendedor": "ID",
            "vendedor": "Vendedor",
            "faturamento": "Faturamento (R$)",
            "notas": "Notas fiscais",
            "unidades": "Unidades",
            "diferenca_media": "Diferença da média (R$)",
            "diferenca_media_percentual": "Diferença da média (%)",
            "classificacao": "Classificação"
        })
        st.dataframe(
            tabela_desempenho.style.format({
                "Faturamento (R$)": "R$ {:,.2f}",
                "Unidades": "{:,.0f}",
                "Diferença da média (R$)": "R$ {:,.2f}",
                "Diferença da média (%)": "{:+.2f}%"
            }),
            use_container_width=True,
            hide_index=True,
            height=420
        )
else:
    media_faturamento_vendedor = 0.0
    acima_media = 0
    abaixo_media = 0
    st.info("Não há vendedores identificados no período e nos filtros selecionados.")


# ============================================================
# 17. MELHORES CLIENTES
# ============================================================

st.markdown("---")
st.markdown(
    '<div class="section">◈ CUSTOMER INTELLIGENCE / MELHORES CLIENTES</div>',
    unsafe_allow_html=True
)
st.caption(
    "Ranking calculado com as vendas do período e dos filtros comerciais selecionados. "
    "A posição considera o faturamento acumulado por cliente."
)

ranking_clientes = (
    df.groupby(["id_cliente", "cliente"], dropna=False)
    .agg(
        faturamento=("valor_venda_real", "sum"),
        compras=("id_nota", "nunique"),
        unidades=("quantidade", "sum")
    )
    .reset_index()
    .sort_values("faturamento", ascending=False)
)
ranking_clientes["ticket_medio"] = ranking_clientes.apply(
    lambda linha: linha["faturamento"] / linha["compras"]
    if linha["compras"] else 0,
    axis=1
)
top_clientes = ranking_clientes.head(10).copy()

col_clientes_grafico, col_clientes_resumo = st.columns([1.6, 1])
with col_clientes_grafico:
    fig_clientes = px.bar(
        top_clientes.sort_values("faturamento", ascending=True),
        x="faturamento",
        y="cliente",
        orientation="h",
        color="faturamento",
        color_continuous_scale=["#164e63", "#0e7490", "#38bdf8", "#a78bfa"],
        hover_data={
            "compras": True,
            "unidades": ":,.0f",
            "ticket_medio": ":,.2f"
        },
        labels={
            "cliente": "Cliente",
            "faturamento": "Faturamento",
            "compras": "Compras (notas fiscais)",
            "unidades": "Unidades",
            "ticket_medio": "Ticket médio por compra"
        }
    )
    fig_clientes.update_layout(coloraxis_showscale=False)
    fig_clientes.update_xaxes(title="Faturamento", tickprefix="R$ ", tickformat="~s")
    fig_clientes.update_yaxes(title="")
    grafico_layout(fig_clientes, 390)
    st.plotly_chart(
        fig_clientes,
        use_container_width=True,
        config={"displayModeBar": False}
    )

with col_clientes_resumo:
    st.markdown('<div class="panel">', unsafe_allow_html=True)
    st.markdown("**DESTAQUE DO PERÍODO**")
    if not top_clientes.empty:
        cliente_lider = top_clientes.iloc[0]
        st.caption("Maior cliente por faturamento")
        st.markdown(
            f'<div class="customer-name-wrap">{cliente_lider["cliente"]}</div>',
            unsafe_allow_html=True
        )
        st.metric("Faturamento", compactar_moeda(cliente_lider["faturamento"]))
        st.metric("Compras (notas fiscais)", inteiro(cliente_lider["compras"]))
        st.metric("Ticket médio", compactar_moeda(cliente_lider["ticket_medio"]))
    st.markdown('</div>', unsafe_allow_html=True)

with st.expander("Ver ranking completo de clientes"):
    tabela_clientes = ranking_clientes[[
        "id_cliente", "cliente", "faturamento", "compras", "unidades", "ticket_medio"
    ]].rename(columns={
        "id_cliente": "ID do cliente",
        "cliente": "Cliente",
        "faturamento": "Faturamento (R$)",
        "compras": "Compras (notas fiscais)",
        "unidades": "Unidades",
        "ticket_medio": "Ticket médio (R$)"
    })
    st.dataframe(
        tabela_clientes.style.format({
            "Faturamento (R$)": "R$ {:,.2f}",
            "Unidades": "{:,.0f}",
            "Ticket médio (R$)": "R$ {:,.2f}"
        }),
        use_container_width=True,
        hide_index=True,
        height=420
    )


# ============================================================
# 18. EVOLUÇÃO HISTÓRICA DA MARGEM ESTIMADA POR CATEGORIA
# ============================================================

st.markdown("---")
st.markdown(
    '<div class="section">◈ PROFITABILITY TRENDS / EVOLUÇÃO DA MARGEM POR CATEGORIA</div>',
    unsafe_allow_html=True
)
st.caption(
    "Análise anual da margem estimada por categoria, calculada pela diferença "
    "entre o valor de venda e o custo cadastrado atual multiplicado pela quantidade. "
    "Os resultados dependem do período e dos filtros comerciais selecionados."
)

margem_anual_categoria = calcular_margem_anual_categoria(df)

if not margem_anual_categoria.empty:
    categorias_margem_disponiveis = sorted(
        margem_anual_categoria["categoria"].dropna().unique().tolist()
    )
    categorias_margem_selecionadas = st.multiselect(
        "Categorias para comparar na evolução histórica",
        options=categorias_margem_disponiveis,
        default=categorias_margem_disponiveis,
        key="categorias_margem_historica"
    )

    margem_grafico = margem_anual_categoria[
        margem_anual_categoria["categoria"].isin(categorias_margem_selecionadas)
    ].copy()

    if not margem_grafico.empty:
        col_margem_valor, col_margem_pct = st.columns(2)

        with col_margem_valor:
            fig_margem_anual = px.line(
                margem_grafico,
                x="ano",
                y="margem_estimada",
                color="categoria",
                markers=True,
                labels={
                    "ano": "Ano",
                    "margem_estimada": "Margem estimada (R$)",
                    "categoria": "Categoria"
                },
                hover_data={
                    "faturamento": ":,.2f",
                    "custo_estimado": ":,.2f",
                    "margem_percentual": ":.2f"
                }
            )
            fig_margem_anual.update_layout(
                title="Margem estimada anual (R$)",
                xaxis=dict(dtick=1, title="Ano"),
                yaxis_title="Margem estimada",
                legend_title_text="Categoria",
                hovermode="x unified"
            )
            fig_margem_anual.update_traces(line=dict(width=3))
            grafico_layout(fig_margem_anual, 430)
            st.plotly_chart(
                fig_margem_anual,
                use_container_width=True,
                config={"displayModeBar": False}
            )

        with col_margem_pct:
            fig_margem_pct = px.line(
                margem_grafico,
                x="ano",
                y="margem_percentual",
                color="categoria",
                markers=True,
                labels={
                    "ano": "Ano",
                    "margem_percentual": "Margem estimada (%)",
                    "categoria": "Categoria"
                },
                hover_data={
                    "faturamento": ":,.2f",
                    "margem_estimada": ":,.2f"
                }
            )
            fig_margem_pct.update_layout(
                title="Margem estimada percentual por ano",
                xaxis=dict(dtick=1, title="Ano"),
                yaxis_title="Margem estimada (%)",
                legend_title_text="Categoria",
                hovermode="x unified"
            )
            fig_margem_pct.update_traces(line=dict(width=3))
            grafico_layout(fig_margem_pct, 430)
            st.plotly_chart(
                fig_margem_pct,
                use_container_width=True,
                config={"displayModeBar": False}
            )

        with st.expander("Ver tabela anual de margem por categoria"):
            tabela_margem_anual = margem_grafico.sort_values(
                ["ano", "margem_estimada"], ascending=[True, False]
            ).rename(columns={
                "ano": "Ano",
                "categoria": "Categoria",
                "faturamento": "Faturamento (R$)",
                "custo_estimado": "Custo estimado (R$)",
                "margem_estimada": "Margem estimada (R$)",
                "margem_percentual": "Margem estimada (%)",
                "unidades": "Unidades"
            })
            st.dataframe(
                tabela_margem_anual.style.format({
                    "Faturamento (R$)": "R$ {:,.2f}",
                    "Custo estimado (R$)": "R$ {:,.2f}",
                    "Margem estimada (R$)": "R$ {:,.2f}",
                    "Margem estimada (%)": "{:.2f}%",
                    "Unidades": "{:,.0f}"
                }),
                use_container_width=True,
                hide_index=True,
                height=420
            )
    else:
        st.info("Selecione pelo menos uma categoria para visualizar a evolução histórica.")
else:
    st.info("Não há vendas no período e nos filtros selecionados.")


# ============================================================
# 19. DETALHAMENTO E EXPORTAÇÃO
# ============================================================

st.markdown("---")

st.markdown(
    '<div class="section">◈ DATA EXPLORER / DETALHAMENTO</div>',
    unsafe_allow_html=True
)

aba1, aba2, aba3 = st.tabs([
    "Vendedores",
    "Categorias",
    "Produtos"
])

with aba1:

    st.dataframe(
        ranking.rename(columns={
            "id_vendedor": "ID",
            "vendedor": "Vendedor",
            "faturamento": "Faturamento",
            "notas": "Notas fiscais"
        }),
        use_container_width=True,
        hide_index=True
    )

with aba2:

    st.dataframe(
        vendas_categoria.rename(columns={
            "categoria": "Categoria",
            "faturamento": "Faturamento"
        }),
        use_container_width=True,
        hide_index=True
    )

with aba3:

    st.dataframe(
        top_produtos.rename(columns={
            "produto": "Produto",
            "faturamento": "Faturamento",
            "unidades": "Unidades"
        }),
        use_container_width=True,
        hide_index=True
    )

with st.expander("Ver observações metodológicas"):

    st.markdown("""
    - O faturamento é calculado pela soma de `valor_venda_real` dos itens.
    - As notas são contadas de forma distinta, evitando duplicação por item.
    - O ranking de vendedores considera o identificador e o nome.
    - O ranking de clientes considera o ID do cliente, o faturamento e notas fiscais distintas.
    - A margem é estimada usando o custo atualmente cadastrado no produto
      multiplicado pela quantidade vendida.
    - Portanto, a margem não representa necessariamente o lucro histórico
      contábil, pois não temos confirmação de custos históricos por venda.
    """)

csv = df.to_csv(
    index=False,
    sep=";",
    decimal=",",
    encoding="utf-8-sig"
)

st.download_button(
    "⬇ Exportar dados filtrados em CSV",
    data=csv,
    file_name="insightsai_dados_filtrados.csv",
    mime="text/csv",
    use_container_width=True
)



# ============================================================
# 19.5. CINCO INSIGHTS DO ENUNCIADO - RESPOSTAS EXPLÍCITAS
# ============================================================

st.markdown("---")
st.markdown(
    '<div class="section">◈ BUSINESS QUESTIONS / CINCO INSIGHTS DO PROJETO</div>',
    unsafe_allow_html=True
)
st.caption(
    f"Respostas calculadas diretamente dos dados do PostgreSQL para o recorte "
    f"de {inicio.strftime('%d/%m/%Y')} a {fim.strftime('%d/%m/%Y')}, "
    "respeitando os filtros comerciais selecionados."
)

# INSIGHT 01 — Receita mensal e indícios de sazonalidade
with st.container(border=True):
    st.markdown("### INSIGHT 01 — Evolução da Receita")
    st.markdown("**Pergunta:** Qual a evolução das vendas mês a mês? Existe sazonalidade?")
    if not serie.empty:
        serie_insight = serie.sort_values("data_venda").copy()
        melhor_mes = serie_insight.loc[serie_insight["faturamento"].idxmax()]
        pior_mes = serie_insight.loc[serie_insight["faturamento"].idxmin()]
        c1, c2, c3 = st.columns(3)
        c1.metric("Faturamento no recorte", compactar_moeda(serie_insight["faturamento"].sum()))
        c2.metric("Maior mês", melhor_mes["data_venda"].strftime("%m/%Y"), compactar_moeda(melhor_mes["faturamento"]))
        c3.metric("Menor mês", pior_mes["data_venda"].strftime("%m/%Y"), compactar_moeda(pior_mes["faturamento"]))
        fig_insight_mensal = px.line(
            serie_insight, x="data_venda", y="faturamento", markers=True,
            labels={"data_venda": "Mês", "faturamento": "Faturamento (R$)"}
        )
        fig_insight_mensal.update_traces(line=dict(width=3), hovertemplate="%{x|%m/%Y}<br>R$ %{y:,.2f}<extra></extra>")
        grafico_layout(fig_insight_mensal, 320)
        st.plotly_chart(fig_insight_mensal, use_container_width=True, config={"displayModeBar": False}, key="insight_receita_mensal")
        # Sazonalidade: compara a média de faturamento dos meses do calendário
        # dentro do recorte; não afirma causalidade e exige mais de um ano para robustez.
        base_sazonal = df.copy()
        base_sazonal["mes_num"] = base_sazonal["data_venda"].dt.month
        base_sazonal["ano_mes"] = base_sazonal["data_venda"].dt.to_period("M")
        mensal_sazonal = base_sazonal.groupby(["ano_mes", "mes_num"], as_index=False).agg(faturamento=("valor_venda_real", "sum"))
        sazonal = mensal_sazonal.groupby("mes_num", as_index=False).agg(media_mensal=("faturamento", "mean"), ocorrencias=("faturamento", "count"))
        media_geral_mes = float(mensal_sazonal["faturamento"].mean()) if not mensal_sazonal.empty else 0
        sazonal["desvio_media_pct"] = sazonal["media_mensal"].apply(lambda x: (x / media_geral_mes - 1) * 100 if media_geral_mes else 0)
        nomes_meses = {1:"Jan",2:"Fev",3:"Mar",4:"Abr",5:"Mai",6:"Jun",7:"Jul",8:"Ago",9:"Set",10:"Out",11:"Nov",12:"Dez"}
        sazonal["mês"] = sazonal["mes_num"].map(nomes_meses)
        st.markdown("**Evolução mensal e sazonalidade**")
        st.dataframe(serie_insight.rename(columns={"data_venda":"Mês", "faturamento":"Faturamento (R$)", "notas":"Notas fiscais"}).style.format({"Faturamento (R$)":"R$ {:,.2f}"}), use_container_width=True, hide_index=True)
        if len(mensal_sazonal) >= 12 and mensal_sazonal["ano_mes"].nunique() >= 2:
            sazonal = sazonal.sort_values("media_mensal", ascending=False)
            meses_altos = ", ".join(sazonal.head(3)["mês"].tolist())
            st.info(f"Indício sazonal: as maiores médias mensais no recorte aparecem em {meses_altos}. Isso é uma associação descritiva, não prova a causa do comportamento.")
        else:
            st.info("O recorte ainda não contém pelo menos 12 meses distribuídos em dois anos. Não há histórico suficiente para afirmar sazonalidade com segurança.")
    else:
        st.info("Não há dados mensais para o recorte selecionado.")

# INSIGHT 02 — Top 5 e comissão simulada
with st.container(border=True):
    st.markdown("### INSIGHT 02 — Performance de Vendas")
    st.markdown("**Pergunta:** Quem são os top 5 vendedores e qual a comissão a ser paga a eles (regra de 2,5%)?")
    ranking_insight = (df[df["id_vendedor"].notna()].groupby(["id_vendedor", "vendedor"], as_index=False)
        .agg(faturamento=("valor_venda_real", "sum"), notas=("id_nota", "nunique"))
        .sort_values("faturamento", ascending=False).head(5))
    if not ranking_insight.empty:
        ranking_insight["comissao_simulada"] = ranking_insight["faturamento"] * 0.025
        ranking_exibicao = ranking_insight.rename(columns={"id_vendedor":"ID", "vendedor":"Vendedor", "faturamento":"Faturamento (R$)", "notas":"Notas fiscais", "comissao_simulada":"Comissão simulada (2,5%)"})
        st.dataframe(ranking_exibicao.style.format({"Faturamento (R$)":"R$ {:,.2f}", "Comissão simulada (2,5%)":"R$ {:,.2f}"}), use_container_width=True, hide_index=True)
        st.caption("A comissão é uma simulação matemática de 2,5% sobre o faturamento no recorte; os dados não comprovam pagamento efetivo.")
    else:
        st.info("Não há vendedores identificados no recorte selecionado.")

# INSIGHT 03 — Categorias por margem estimada e volume
with st.container(border=True):
    st.markdown("### INSIGHT 03 — Análise de Produto")
    st.markdown("**Pergunta:** Quais categorias têm a maior margem estimada ou volume de vendas?")
    categorias_insight = (df.groupby("categoria", as_index=False)
        .agg(faturamento=("valor_venda_real", "sum"), custo_estimado=("custo_estimado", "sum"), margem_estimada=("margem_estimada", "sum"), unidades=("quantidade", "sum")))
    if not categorias_insight.empty:
        categorias_insight["margem_percentual"] = categorias_insight.apply(lambda r: r["margem_estimada"] / r["faturamento"] * 100 if r["faturamento"] else 0, axis=1)
        c1, c2 = st.columns(2)
        maior_margem = categorias_insight.sort_values("margem_percentual", ascending=False).iloc[0]
        maior_volume = categorias_insight.sort_values("unidades", ascending=False).iloc[0]
        c1.metric("Maior margem percentual estimada", str(maior_margem["categoria"]), f"{maior_margem['margem_percentual']:.2f}%")
        c2.metric("Maior volume vendido", str(maior_volume["categoria"]), f"{maior_volume['unidades']:,.0f} unidades")
        tab_cat = categorias_insight.sort_values("faturamento", ascending=False).rename(columns={"categoria":"Categoria", "faturamento":"Faturamento (R$)", "custo_estimado":"Custo estimado (R$)", "margem_estimada":"Margem estimada (R$)", "margem_percentual":"Margem estimada (%)", "unidades":"Unidades"})
        st.dataframe(tab_cat.style.format({"Faturamento (R$)":"R$ {:,.2f}", "Custo estimado (R$)":"R$ {:,.2f}", "Margem estimada (R$)":"R$ {:,.2f}", "Margem estimada (%)":"{:.2f}%", "Unidades":"{:,.0f}"}), use_container_width=True, hide_index=True)
        st.caption("Margem estimada = faturamento menos custo atualmente cadastrado multiplicado pela quantidade. Não equivale necessariamente ao lucro histórico ou líquido.")
    else:
        st.info("Não há dados de produtos/categorias no recorte selecionado.")

# INSIGHT 04 — Taxa atual por UF, com denominador de todos os títulos
with st.container(border=True):
    st.markdown("### INSIGHT 04 — Risco Financeiro")
    st.markdown("**Pergunta:** Qual é a taxa de inadimplência por Estado (UF) dos clientes?")
    st.caption("Critério adotado: todos os títulos entram no denominador; somente títulos atualmente atrasados entram no numerador. A taxa histórica de parcelas pagas em atraso é um indicador diferente.")
    if not df_inadimplencia.empty and "total_titulos" in df_inadimplencia.columns:
        uf_insight = df_inadimplencia.copy()
        uf_insight["taxa_qtd"] = uf_insight.apply(lambda r: r["parcelas_atualmente_atrasadas"] / r["total_titulos"] * 100 if r["total_titulos"] else 0, axis=1)
        uf_insight["taxa_valor"] = uf_insight.apply(lambda r: r["valor_atualmente_inadimplente"] / r["valor_total_titulos"] * 100 if r["valor_total_titulos"] else 0, axis=1)
        uf_insight = uf_insight.sort_values("taxa_qtd", ascending=False)
        uf_tabela = uf_insight[["uf", "total_titulos", "parcelas_atualmente_atrasadas", "taxa_qtd", "valor_total_titulos", "valor_atualmente_inadimplente", "taxa_valor"]].rename(columns={"uf":"UF", "total_titulos":"Todos os títulos", "parcelas_atualmente_atrasadas":"Títulos atrasados", "taxa_qtd":"Inadimplência por quantidade (%)", "valor_total_titulos":"Valor total dos títulos (R$)", "valor_atualmente_inadimplente":"Valor atrasado (R$)", "taxa_valor":"Inadimplência por valor (%)"})
        st.dataframe(uf_tabela.style.format({"Inadimplência por quantidade (%)":"{:.2f}%", "Valor total dos títulos (R$)":"R$ {:,.2f}", "Valor atrasado (R$)":"R$ {:,.2f}", "Inadimplência por valor (%)":"{:.2f}%"}), use_container_width=True, hide_index=True)
        if not uf_insight.empty:
            total_titulos_uf = int(uf_insight["total_titulos"].sum())
            total_atrasados_uf = int(uf_insight["parcelas_atualmente_atrasadas"].sum())
            valor_total_uf = float(uf_insight["valor_total_titulos"].sum())
            valor_atrasado_uf = float(uf_insight["valor_atualmente_inadimplente"].sum())
            taxa_global_qtd = (
                total_atrasados_uf / total_titulos_uf * 100
                if total_titulos_uf else 0
            )
            taxa_global_valor = (
                valor_atrasado_uf / valor_total_uf * 100
                if valor_total_uf else 0
            )

            maior_taxa_qtd = uf_insight.sort_values(
                "taxa_qtd", ascending=False
            ).iloc[0]
            maior_taxa_valor = uf_insight.sort_values(
                "taxa_valor", ascending=False
            ).iloc[0]
            maior_volume = uf_insight.sort_values(
                "parcelas_atualmente_atrasadas", ascending=False
            ).iloc[0]

            st.markdown("#### Resumo consolidado")
            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Todos os títulos", f"{total_titulos_uf:,}".replace(",", "."))
            k2.metric("Títulos atualmente atrasados", f"{total_atrasados_uf:,}".replace(",", "."))
            k3.metric("Inadimplência por quantidade", f"{taxa_global_qtd:.2f}%")
            k4.metric("Inadimplência por valor", f"{taxa_global_valor:.2f}%")

            st.markdown("#### Principais leituras por UF")
            a, b, c = st.columns(3)
            a.metric(
                "Maior taxa por quantidade",
                f"{maior_taxa_qtd['uf']} · {maior_taxa_qtd['taxa_qtd']:.2f}%",
                f"{int(maior_taxa_qtd['parcelas_atualmente_atrasadas'])} de {int(maior_taxa_qtd['total_titulos'])} títulos"
            )
            b.metric(
                "Maior taxa por valor",
                f"{maior_taxa_valor['uf']} · {maior_taxa_valor['taxa_valor']:.2f}%",
                f"R$ {float(maior_taxa_valor['valor_atualmente_inadimplente']):,.2f} atrasados".replace(",", "X").replace(".", ",").replace("X", ".")
            )
            c.metric(
                "Maior quantidade de atrasados",
                f"{maior_volume['uf']} · {int(maior_volume['parcelas_atualmente_atrasadas'])}",
                f"de {int(maior_volume['total_titulos'])} títulos"
            )

            st.info(
                "Interpretação: a maior taxa percentual não representa necessariamente o maior volume de títulos ou o maior valor em atraso. "
                "Compare os três indicadores antes de concluir qual UF concentra o maior risco."
            )
            st.caption(
                "Nota metodológica: o denominador inclui todos os títulos, inclusive liquidados e cancelados, conforme o critério definido para este projeto. "
                "O numerador considera somente títulos em aberto, vencidos e sem data de recebimento. "
                "A taxa por quantidade e a taxa por valor são indicadores distintos."
            )
    else:
        st.warning("Os dados financeiros não retornaram os totais de todos os títulos. Confira a atualização do arquivo etl.py antes de interpretar este indicador.")

# INSIGHT EXTRA — Vendedores abaixo da média
with st.container(border=True):
    st.markdown("### INSIGHT EXTRA — Desempenho abaixo da média")
    st.markdown("**Pergunta:** Quais vendedores estão abaixo da média, qual a diferença e como melhorar o desempenho?")
    if not desempenho_vendedores.empty:
        abaixo_insight = desempenho_vendedores[desempenho_vendedores["faturamento"] < media_faturamento_vendedor].copy()
        st.metric("Média de faturamento por vendedor", compactar_moeda(media_faturamento_vendedor))
        if not abaixo_insight.empty:
            abaixo_insight["distancia_media"] = media_faturamento_vendedor - abaixo_insight["faturamento"]
            tabela_abaixo = abaixo_insight[["id_vendedor", "vendedor", "faturamento", "distancia_media", "diferenca_media_percentual", "notas"]].rename(columns={"id_vendedor":"ID", "vendedor":"Vendedor", "faturamento":"Faturamento (R$)", "distancia_media":"Abaixo da média (R$)", "diferenca_media_percentual":"Diferença da média (%)", "notas":"Notas fiscais"})
            st.dataframe(tabela_abaixo.style.format({"Faturamento (R$)":"R$ {:,.2f}", "Abaixo da média (R$)":"R$ {:,.2f}", "Diferença da média (%)":"{:.2f}%"}), use_container_width=True, hide_index=True)
            st.markdown("**Recomendações para investigação e melhoria:**")
            st.markdown("""- Comparar carteira, região, mix de produtos e tempo de atuação antes de concluir que o desempenho individual é inferior.
- Identificar vendedores com menor número de notas e avaliar oportunidades de prospecção e reativação de clientes.
- Comparar conversão, ticket médio e categorias vendidas para direcionar treinamento e acompanhamento.""")
        else:
            st.success("Todos os vendedores identificados estão na média ou acima dela neste recorte.")
        st.caption("A média é simples entre vendedores com vendas no recorte; não ajusta diferenças de carteira, território ou tempo de atuação.")
    else:
        st.info("Não há dados suficientes de vendedores para esta comparação.")



# ============================================================
# 20. CHATBOT INSIGHTSAI - CONTEXTO DO DASHBOARD
# ============================================================

st.markdown("---")
st.markdown(
    '<div class="section">◈ INSIGHTSAI / ASSISTENTE DO DASHBOARD</div>',
    unsafe_allow_html=True
)

st.caption(
    "Faça perguntas sobre os indicadores exibidos. O assistente utiliza "
    "somente os dados já carregados e filtrados nesta tela; não consulta o banco."
)

def preparar_contexto_chat():
    """Monta um resumo compacto com os dados já presentes na memória do dashboard."""

    categorias_chat = (
        df.groupby("categoria", as_index=False)
        .agg(
            faturamento=("valor_venda_real", "sum"),
            custo_estimado=("custo_estimado", "sum"),
            margem_estimada=("margem_estimada", "sum"),
            unidades=("quantidade", "sum")
        )
        .sort_values("faturamento", ascending=False)
        .head(9)
    )
    categorias_chat["margem_percentual"] = categorias_chat.apply(
        lambda linha: (
            float(linha["margem_estimada"]) / float(linha["faturamento"]) * 100
            if float(linha["faturamento"]) else 0
        ),
        axis=1
    )

    vendedores_chat = (
        df.groupby(["id_vendedor", "vendedor"], dropna=False)
        .agg(
            faturamento=("valor_venda_real", "sum"),
            notas=("id_nota", "nunique")
        )
        .reset_index()
        .sort_values("faturamento", ascending=False)
        .head(10)
    )
    vendedores_chat["comissao_2_5"] = vendedores_chat["faturamento"] * 0.025

    desempenho_vendedores_chat = (
        df[df["id_vendedor"].notna()]
        .groupby(["id_vendedor", "vendedor"], dropna=False)
        .agg(
            faturamento=("valor_venda_real", "sum"),
            notas=("id_nota", "nunique")
        )
        .reset_index()
        .sort_values("faturamento", ascending=False)
    )
    media_vendedores_chat = (
        float(desempenho_vendedores_chat["faturamento"].mean())
        if not desempenho_vendedores_chat.empty else 0.0
    )

    clientes_chat = (
        df.groupby(["id_cliente", "cliente"], dropna=False)
        .agg(
            faturamento=("valor_venda_real", "sum"),
            compras=("id_nota", "nunique"),
            unidades=("quantidade", "sum")
        )
        .reset_index()
        .sort_values("faturamento", ascending=False)
        .head(10)
    )

    produtos_chat = (
        df.groupby("produto", as_index=False)
        .agg(
            faturamento=("valor_venda_real", "sum"),
            unidades=("quantidade", "sum"),
            margem_estimada=("margem_estimada", "sum")
        )
        .sort_values("faturamento", ascending=False)
        .head(5)
    )

    serie_chat = serie.copy()
    serie_chat["mes"] = serie_chat["data_venda"].dt.strftime("%m/%Y")
    serie_chat = serie_chat[["mes", "faturamento", "notas"]]

    margem_historica_chat = (
        margem_anual_categoria.sort_values(["ano", "categoria"])
        if "margem_anual_categoria" in globals() and not margem_anual_categoria.empty
        else pd.DataFrame(columns=[
            "ano", "categoria", "faturamento", "custo_estimado",
            "margem_estimada", "margem_percentual", "unidades"
        ])
    )

    dias_chat = vendas_dia.dropna().copy()

    contexto = {
        "escopo": "Dados do dashboard já filtrados; não representa necessariamente todo o banco.",
        "filtros": {
            "data_inicio": str(inicio),
            "data_fim": str(fim),
            "categorias": categorias_selecionadas or "Todas",
            "vendedores": [
                f"{nome} (ID {identificador})"
                for identificador, nome in vendedores_selecionados
            ] or "Todos",
            "fonte_vendas": "Data Warehouse (dw.fato_vendas)"
        },
        "indicadores_financeiros": {
            "total_inadimplente_atual": round(float(total_inadimplente), 2),
            "total_em_aberto": round(float(total_em_aberto), 2),
            "total_titulos": int(df_inadimplencia["total_titulos"].sum()),
            "valor_total_titulos": round(float(df_inadimplencia["valor_total_titulos"].sum()), 2),
            "taxa_inadimplencia_quantidade_percentual": round(
                float(df_inadimplencia["parcelas_atualmente_atrasadas"].sum()) /
                float(df_inadimplencia["total_titulos"].sum()) * 100
                if float(df_inadimplencia["total_titulos"].sum()) else 0, 2
            ),
            "taxa_inadimplencia_valor_percentual": round(
                float(df_inadimplencia["valor_atualmente_inadimplente"].sum()) /
                float(df_inadimplencia["valor_total_titulos"].sum()) * 100
                if float(df_inadimplencia["valor_total_titulos"].sum()) else 0, 2
            ),
            "parcelas_atualmente_atrasadas": int(
                df_inadimplencia["parcelas_atualmente_atrasadas"].sum()
            ),
            "parcelas_liquidadas": int(total_liquidadas),
            "parcelas_pagas_em_atraso": int(total_pagas_atraso),
            "taxa_historica_pagamento_em_atraso_percentual": round(
                float(taxa_atraso_historica), 2
            )
        },
        "inadimplencia_por_uf": [
            {
                "uf": str(r.uf),
                "total_titulos": int(r.total_titulos),
                "titulos_atrasados": int(r.parcelas_atualmente_atrasadas),
                "valor_total_titulos": round(float(r.valor_total_titulos), 2),
                "valor_titulos_atrasados": round(float(r.valor_atualmente_inadimplente), 2),
                "taxa_inadimplencia_quantidade_percentual": round(
                    float(r.taxa_inadimplencia_quantidade), 2
                ),
                "taxa_inadimplencia_valor_percentual": round(
                    float(r.taxa_inadimplencia_valor), 2
                ),
                "parcelas_liquidadas": int(r.parcelas_liquidadas),
                "parcelas_pagas_em_atraso": int(r.parcelas_pagas_em_atraso),
                "taxa_historica_pagamento_atraso_percentual": round(
                    float(r.taxa_atraso_historica), 2
                )
            }
            for r in df_inadimplencia.itertuples(index=False)
        ],
        "indicadores": {
            "faturamento": round(float(faturamento), 2),
            "custo_estimado": round(float(custo_estimado), 2),
            "margem_estimada": round(float(margem_estimada), 2),
            "margem_percentual": round(float(margem_percentual), 2),
            "ticket_medio": round(float(ticket_medio), 2),
            "notas_fiscais": int(notas),
            "unidades": round(float(unidades), 2),
            "produtos_distintos": int(produtos),
            "vendedores_ativos": int(vendedores_ativos),
            "faturamento_por_dia": round(float(faturamento_por_dia), 2),
            "variacao_vs_periodo_anterior_percentual": (
                round(float(variacao), 2) if variacao is not None else None
            )
        },
        "vendas_por_categoria": [
            {
                "categoria": str(r.categoria),
                "faturamento": round(float(r.faturamento), 2),
                "custo_estimado": round(float(r.custo_estimado), 2),
                "margem_estimada": round(float(r.margem_estimada), 2),
                "margem_percentual": round(float(r.margem_percentual), 2),
                "unidades": round(float(r.unidades), 2)
            }
            for r in categorias_chat.itertuples(index=False)
        ],
        "evolucao_anual_margem_por_categoria": [
            {
                "ano": int(r.ano),
                "categoria": str(r.categoria),
                "faturamento": round(float(r.faturamento), 2),
                "custo_estimado": round(float(r.custo_estimado), 2),
                "margem_estimada": round(float(r.margem_estimada), 2),
                "margem_percentual": round(float(r.margem_percentual), 2),
                "unidades": round(float(r.unidades), 2)
            }
            for r in margem_historica_chat.itertuples(index=False)
        ],
        "top_vendedores": [
            {
                "id": int(r.id_vendedor) if pd.notna(r.id_vendedor) else None,
                "nome": str(r.vendedor),
                "faturamento": round(float(r.faturamento), 2),
                "notas": int(r.notas),
                "comissao_2_5": round(float(r.comissao_2_5), 2)
            }
            for r in vendedores_chat.itertuples(index=False)
        ],
        "desempenho_vendedores_vs_media": {
            "media_faturamento_por_vendedor": round(media_vendedores_chat, 2),
            "vendedores": [
                {
                    "id": int(r.id_vendedor),
                    "nome": str(r.vendedor),
                    "faturamento": round(float(r.faturamento), 2),
                    "notas": int(r.notas),
                    "diferenca_media_percentual": round(
                        ((float(r.faturamento) - media_vendedores_chat) / media_vendedores_chat * 100)
                        if media_vendedores_chat else 0, 2
                    ),
                    "classificacao": (
                        "Acima ou na média" if float(r.faturamento) >= media_vendedores_chat
                        else "Abaixo da média"
                    )
                }
                for r in desempenho_vendedores_chat.itertuples(index=False)
            ]
        },
        "top_clientes_por_faturamento": [
            {
                "id_cliente": int(r.id_cliente) if pd.notna(r.id_cliente) else None,
                "cliente": str(r.cliente),
                "faturamento": round(float(r.faturamento), 2),
                "compras_notas_fiscais": int(r.compras),
                "unidades": round(float(r.unidades), 2)
            }
            for r in clientes_chat.itertuples(index=False)
        ],
        "top_produtos_por_faturamento": [
            {
                "produto": str(r.produto),
                "faturamento": round(float(r.faturamento), 2),
                "unidades": round(float(r.unidades), 2),
                "margem_estimada": round(float(r.margem_estimada), 2)
            }
            for r in produtos_chat.itertuples(index=False)
        ],
        "evolucao_mensal": [
            {
                "mes": str(r.mes),
                "faturamento": round(float(r.faturamento), 2),
                "notas": int(r.notas)
            }
            for r in serie_chat.itertuples(index=False)
        ],
        "faturamento_por_dia_semana": [
            {
                "dia": str(r.dia_semana),
                "faturamento": round(float(r.faturamento), 2),
                "notas": int(r.notas)
            }
            for r in dias_chat.itertuples(index=False)
        ],
        "limitacoes": [
            "Os indicadores financeiros de inadimplência são agregados e atualizados pelo cache a cada 5 minutos.",
            "A taxa histórica mede parcelas liquidadas recebidas após o vencimento; não equivale ao percentual atualmente em atraso.",
            "A taxa atual por UF usa todos os títulos como denominador; o numerador considera somente títulos em aberto com vencimento anterior à data atual.",
            "A margem é estimada com o custo atualmente cadastrado do produto multiplicado pela quantidade.",
            "A margem estimada não equivale a lucro líquido ou EBITDA.",
            "O histórico completo do chatbot é carregado uma vez e mantido em cache por uma hora; inclui agregados anuais, por categoria, vendedores e clientes, independentemente dos filtros visuais.",
            "A comissão de 2,5% é uma simulação aplicada ao faturamento por vendedor."
        ]
    }
    return json.dumps(contexto, ensure_ascii=False, separators=(",", ":"))


renderizar_chatbot(
    preparar_contexto_chat=preparar_contexto_chat,
    data_min=data_min,
    data_max=data_max,
    carregar_historico_completo_chat=carregar_historico_completo_chat
)


# ============================================================
# 20.1 DOCUMENTO DE AGRADECIMENTO EM PDF
# ============================================================

def gerar_pdf_ate_a_proxima_jornada():
    """Gera uma carta breve de agradecimento para acompanhar o CSV."""
    buffer = BytesIO()
    documento = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=2.2 * cm,
        leftMargin=2.2 * cm,
        topMargin=2.5 * cm,
        bottomMargin=2.2 * cm,
        title="Até a Próxima Jornada",
        author="Felipe Lira",
        subject="Mensagem de agradecimento ao professor"
    )

    estilos = getSampleStyleSheet()
    estilo_marca = ParagraphStyle(
        "MarcaInsightsAI", parent=estilos["Normal"], fontName="Helvetica-Bold",
        fontSize=9, leading=13, textColor=colors.HexColor("#087E9B"),
        alignment=TA_CENTER, spaceAfter=8
    )
    estilo_titulo = ParagraphStyle(
        "TituloJornada", parent=estilos["Title"], fontName="Helvetica-Bold",
        fontSize=25, leading=31, textColor=colors.HexColor("#102A43"),
        alignment=TA_CENTER, spaceBefore=12, spaceAfter=18
    )
    estilo_corpo = ParagraphStyle(
        "CorpoAgradecimento", parent=estilos["BodyText"],
        fontName="Helvetica", fontSize=11.5, leading=19,
        textColor=colors.HexColor("#344054"), alignment=TA_LEFT,
        spaceAfter=13
    )
    estilo_destaque = ParagraphStyle(
        "DestaqueAgradecimento", parent=estilo_corpo,
        fontName="Helvetica-Bold", textColor=colors.HexColor("#087E9B"),
        alignment=TA_CENTER, spaceBefore=8, spaceAfter=14
    )
    estilo_assinatura = ParagraphStyle(
        "AssinaturaAgradecimento", parent=estilo_corpo,
        fontName="Helvetica-Bold", spaceBefore=8
    )

    conteudo = [
        Spacer(1, 0.8 * cm),
        Paragraph("INSIGHTSAI  |  DATA & BUSINESS INTELLIGENCE", estilo_marca),
        HRFlowable(width="100%", thickness=1.2, color=colors.HexColor("#18B6D2"), spaceBefore=5, spaceAfter=18),
        Paragraph("Até a Próxima Jornada", estilo_titulo),
        Spacer(1, 0.35 * cm),
        Paragraph("Professor Daniel,", estilo_corpo),
        Paragraph(
            "Ao chegar ao fim desta etapa, quero deixar registrado meu sincero agradecimento "
            "pelo tempo que dedicou às aulas, pela paciência em cada explicação e pela generosidade "
            "com que compartilhou seus conhecimentos.",
            estilo_corpo
        ),
        Paragraph(
            "Cada aula me trouxe novos aprendizados, desafios e uma maneira mais ampla de enxergar "
            "a tecnologia e os dados. Mais do que conteúdos e ferramentas, levo conhecimentos que "
            "certamente farão diferença nos próximos passos da minha trajetória.",
            estilo_corpo
        ),
        Paragraph(
            "Sei que ensinar exige dedicação, atenção e compromisso. Agradeço também pela "
            "compreensão diante das minhas dúvidas, pelo incentivo ao longo do caminho e por "
            "ter contribuído de forma tão importante para o meu desenvolvimento.",
            estilo_corpo
        ),
        Spacer(1, 0.2 * cm),
        Paragraph(
            "Espero que este encerramento seja apenas uma pausa entre encontros e que nossos "
            "caminhos voltem a se cruzar em novas aulas, projetos ou oportunidades. Até lá, "
            "seguirei colocando em prática tudo aquilo que aprendi.",
            estilo_corpo
        ),
        Spacer(1, 0.25 * cm),
        Paragraph("Muito obrigado por fazer parte desta jornada!", estilo_destaque),
        Paragraph("Com gratidão,", estilo_assinatura),
        Paragraph("Felipe Lira", estilo_corpo),
        Spacer(1, 1.0 * cm),
    ]

    faixa = Table(
        [[Paragraph("O aprendizado continua para além da sala de aula.", ParagraphStyle(
            "FaixaFinal", parent=estilos["Normal"], fontName="Helvetica-Oblique",
            fontSize=9, textColor=colors.white, alignment=TA_CENTER
        ))]],
        colWidths=[16.5 * cm]
    )
    faixa.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#102A43")),
        ("TOPPADDING", (0, 0), (-1, -1), 12),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
    ]))
    conteudo.append(faixa)

    def rodape(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#D9E2EC"))
        canvas.setLineWidth(0.5)
        canvas.line(2.2 * cm, 1.55 * cm, A4[0] - 2.2 * cm, 1.55 * cm)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#8293A5"))
        canvas.drawString(2.2 * cm, 1.15 * cm, "INSIGHTSAI")
        canvas.drawRightString(A4[0] - 2.2 * cm, 1.15 * cm, f"Página {doc.page}")
        canvas.restoreState()

    documento.build(conteudo, onFirstPage=rodape, onLaterPages=rodape)
    return buffer.getvalue()


# ============================================================
# 20.2 ENVIO DE RELATÓRIO POR E-MAIL
# ============================================================

st.markdown("---")
st.markdown(
    '<div class="section">◈ REPORT DELIVERY / ENVIAR RELATÓRIO</div>',
    unsafe_allow_html=True
)

with st.form("form_envio_relatorio", clear_on_submit=False):
    destinatario = st.text_input(
        "E-mail do destinatário",
        placeholder="nome@empresa.com",
        help="Informe o endereço que receberá o relatório."
    )
    assunto_email = st.text_input(
        "Assunto",
        value=f"InsightsAI | Relatório {inicio.strftime('%d/%m/%Y')} a {fim.strftime('%d/%m/%Y')}"
    )
    enviar_email = st.form_submit_button("✉ Enviar relatório", use_container_width=True)

if enviar_email:
    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER", "")
    smtp_password = os.getenv("SMTP_PASSWORD", "")
    email_from = os.getenv("EMAIL_FROM", smtp_user)

    if not destinatario or "@" not in destinatario or "." not in destinatario.split("@")[-1]:
        st.error("Informe um endereço de e-mail válido.")
    elif not smtp_user or not smtp_password or not email_from:
        st.error(
            "O envio ainda não está configurado. Adicione SMTP_HOST, SMTP_PORT, "
            "SMTP_USER, SMTP_PASSWORD e EMAIL_FROM ao arquivo .env."
        )
    else:
        try:
            corpo_insights = "".join(
                f"<li>{html.escape(msg)}</li>" for _, msg in insights
            )
            html_email = f"""
            <html><body style="font-family:Arial,sans-serif;color:#172033">
              <h2>INSIGHTSAI</h2>
              <p><b>Período:</b> {inicio.strftime('%d/%m/%Y')} a {fim.strftime('%d/%m/%Y')}</p>
              <p><b>Filtros:</b> Categorias: {html.escape(', '.join(categorias_selecionadas) if categorias_selecionadas else 'Todas')} | Vendedores: {html.escape(', '.join(f'{n} (ID {i})' for i,n in vendedores_selecionados) if vendedores_selecionados else 'Todos')}</p>
              <h3>Indicadores executivos</h3>
              <ul>
                <li>Faturamento: {brl(faturamento)}</li>
                <li>Margem estimada: {percentual(margem_percentual)} ({brl(margem_estimada)})</li>
                <li>Ticket médio: {brl(ticket_medio)}</li>
                <li>Notas fiscais: {inteiro(notas)}</li>
                <li>Unidades vendidas: {inteiro(unidades)}</li>
                <li>Variação ante período anterior: {percentual(variacao) if variacao is not None else 'Não disponível'}</li>
              </ul>
              <h3>Insights automáticos</h3>
              <ul>{corpo_insights}</ul>
              <p style="color:#667085;font-size:12px">Margem estimada calculada com o custo atualmente cadastrado dos produtos; não equivale necessariamente ao lucro contábil. Relatório gerado automaticamente pelo InsightsAI.</p>
            </body></html>
            """

            mensagem = MIMEMultipart()
            mensagem["From"] = email_from
            mensagem["To"] = destinatario.strip()
            mensagem["Subject"] = assunto_email
            mensagem.attach(MIMEText(html_email, "html", "utf-8"))

            # Anexa o CSV diretamente, sem compactação, para o destinatário receber
            # exatamente dois arquivos: CSV e PDF.
            csv_anexo = df.to_csv(
                index=False, sep=";", decimal=",", encoding="utf-8-sig"
            ).encode("utf-8-sig")
            anexo_csv = MIMEApplication(csv_anexo, _subtype="csv")
            anexo_csv.add_header(
                "Content-Disposition", "attachment",
                filename="insightsai_dados_filtrados.csv"
            )
            mensagem.attach(anexo_csv)

            # Carta de agradecimento em PDF, enviada como segundo anexo.
            pdf_agradecimento = gerar_pdf_ate_a_proxima_jornada()
            anexo_pdf = MIMEApplication(pdf_agradecimento, _subtype="pdf")
            anexo_pdf.add_header(
                "Content-Disposition", "attachment",
                filename="ate_a_proxima_jornada.pdf"
            )
            mensagem.attach(anexo_pdf)

            # Verificação interna do limite: não exibe diagnóstico na interface.
            # O Gmail aceita mensagens de até 25 MB; usamos 24 MB como margem.
            tamanho_mensagem_mb = len(mensagem.as_bytes()) / (1024 * 1024)
            if tamanho_mensagem_mb > 24:
                raise ValueError(
                    f"O e-mail ficou com {tamanho_mensagem_mb:.2f} MB, acima da "
                    "margem segura de 24 MB. Reduza o período ou os filtros do relatório."
                )

            # Compatibilidade SMTP:
            # porta 465 usa TLS implícito (SMTP_SSL);
            # porta 587 normalmente usa STARTTLS.
            # SMTP_SECURITY pode sobrescrever: ssl, starttls ou auto.
            smtp_security = os.getenv("SMTP_SECURITY", "auto").strip().lower()
            if smtp_security not in {"auto", "ssl", "starttls"}:
                raise ValueError(
                    "SMTP_SECURITY inválido. Use 'auto', 'ssl' ou 'starttls'."
                )

            if smtp_security == "auto":
                smtp_security = "ssl" if smtp_port == 465 else "starttls"

            contexto_tls = ssl.create_default_context()

            if smtp_security == "ssl":
                with smtplib.SMTP_SSL(
                    smtp_host,
                    smtp_port,
                    timeout=30,
                    context=contexto_tls
                ) as servidor:
                    servidor.ehlo()
                    servidor.login(smtp_user, smtp_password)
                    servidor.send_message(mensagem)
            else:
                with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as servidor:
                    servidor.ehlo()
                    if not servidor.has_extn("starttls"):
                        raise RuntimeError(
                            "O servidor SMTP não anunciou suporte a STARTTLS. "
                            "Confira SMTP_HOST e SMTP_PORT no .env."
                        )
                    servidor.starttls(context=contexto_tls)
                    servidor.ehlo()
                    servidor.login(smtp_user, smtp_password)
                    servidor.send_message(mensagem)

            st.success(f"Relatório enviado com sucesso para {destinatario.strip()}.")
        except Exception as erro:
            st.error(f"Não foi possível enviar o e-mail: {erro}")


# ============================================================
# 21. RODAPÉ
# ============================================================

st.markdown("---")

st.markdown("""
<div style="text-align:center; color:#71839e; font-size:.72rem; padding:12px">
    INSIGHTSAI · DATA & BUSINESS INTELLIGENCE PLATFORM<br>
    DATA SOURCE: POSTGRESQL · PROCESSING: PYTHON / PANDAS · VISUALIZATION: PLOTLY
</div>
""", unsafe_allow_html=True)
