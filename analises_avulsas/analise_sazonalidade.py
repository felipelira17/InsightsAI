
import pandas as pd
import plotly.express as px
from sqlalchemy import text
from conexao import engine

# ==========================================
# 1. EXTRAÇÃO DOS DADOS
# ==========================================

sql = """
    SELECT
        EXTRACT(YEAR FROM data_venda)::int AS ano,
        EXTRACT(MONTH FROM data_venda)::int AS mes,
        SUM(valor) AS faturamento,
        COUNT(*) AS quantidade_vendas
    FROM vendas.nota_fiscal
    GROUP BY 1, 2
    ORDER BY 1, 2
"""

try:
    df = pd.read_sql(text(sql), engine)

    # ==========================================
    # 2. TRATAMENTO DOS DADOS
    # ==========================================

    # Exclui dezembro de 2026, pois está incompleto
    df = df[
        ~((df["ano"] == 2026) & (df["mes"] == 12))
    ].copy()

    meses = {
        1: "Jan", 2: "Fev", 3: "Mar",
        4: "Abr", 5: "Mai", 6: "Jun",
        7: "Jul", 8: "Ago", 9: "Set",
        10: "Out", 11: "Nov", 12: "Dez"
    }

    df["mes_nome"] = df["mes"].map(meses)

    # ==========================================
    # 3. ANÁLISE DE SAZONALIDADE
    # ==========================================

    sazonalidade = (
        df.groupby("mes", as_index=False)
        .agg(
            faturamento=("faturamento", "mean"),
            media_vendas=("quantidade_vendas", "mean")
        )
    )

    sazonalidade["mes_nome"] = sazonalidade["mes"].map(meses)

    sazonalidade = sazonalidade.sort_values(
        "faturamento", ascending=False
    )

    print("\n===== FATURAMENTO MÉDIO POR MÊS =====")
    print(
        sazonalidade[
            ["mes_nome", "faturamento", "media_vendas"]
        ].round(2).to_string(index=False)
    )

    # ==========================================
    # 4. MELHOR E PIOR MÊS
    # ==========================================

    melhor = sazonalidade.iloc[0]
    pior = sazonalidade.iloc[-1]

    diferenca = (
        (melhor["faturamento"] - pior["faturamento"])
        / pior["faturamento"]
    ) * 100

    print("\n===== RESULTADO DA SAZONALIDADE =====")
    print(f"Melhor mês: {melhor['mes_nome']}")
    print(f"Pior mês: {pior['mes_nome']}")
    print(f"Diferença: {diferenca:.2f}%")

    # ==========================================
    # 5. GRÁFICO DE SAZONALIDADE
    # ==========================================

    ordem_meses = list(meses.values())

    grafico = sazonalidade.sort_values("mes").copy()

    fig = px.bar(
        grafico,
        x="mes_nome",
        y="faturamento",
        title="Faturamento médio por mês",
        labels={
            "mes_nome": "Mês",
            "faturamento": "Faturamento médio (R$)"
        },
        text="faturamento",
        category_orders={"mes_nome": ordem_meses}
    )

    fig.update_traces(
        texttemplate="R$ %{y:,.0f}",
        textposition="outside"
    )

    fig.update_layout(
        template="plotly_dark",
        xaxis_title="Mês",
        yaxis_title="Faturamento médio (R$)",
        showlegend=False
    )

    fig.show()

    # ==========================================
    # 6. EXPORTAÇÃO DOS RESULTADOS
    # ==========================================

    df.to_csv(
        "faturamento_mensal_completo.csv",
        index=False,
        encoding="utf-8-sig"
    )

    sazonalidade.to_csv(
        "analise_sazonalidade.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\nArquivos CSV exportados com sucesso!")

finally:
    engine.dispose()
