
import pandas as pd
import plotly.express as px
from sqlalchemy import text
from conexao import engine

# 1. EXTRAÇÃO DOS DADOS

sql = """
    SELECT
        nf.id_cliente,
        p.nome AS cliente,
        COUNT(DISTINCT nf.id) AS quantidade_compras,
        SUM(inf.valor_venda_real) AS faturamento
    FROM vendas.nota_fiscal nf
    JOIN vendas.item_nota_fiscal inf
        ON inf.id_nota_fiscal = nf.id
    LEFT JOIN geral.vi_lista_pessoas p
        ON p.id = nf.id_cliente
    GROUP BY nf.id_cliente, p.nome
    ORDER BY faturamento DESC
    LIMIT 10
"""

try:
    df = pd.read_sql(text(sql), engine)

    # 2. TRATAMENTO
    df["cliente"] = df["cliente"].fillna("Não identificado")
    df["faturamento"] = df["faturamento"].round(2)

    print("\n===== TOP 10 CLIENTES =====")
    print(df.to_string(index=False))

    # 3. GRÁFICO
    fig = px.bar(
        df.sort_values("faturamento"),
        x="faturamento",
        y="cliente",
        orientation="h",
        title="Top 10 clientes por faturamento",
        labels={
            "faturamento": "Faturamento (R$)",
            "cliente": "Cliente"
        },
        text="faturamento"
    )

    fig.update_traces(
        texttemplate="R$ %{x:,.0f}",
        textposition="outside"
    )

    fig.update_layout(
        template="plotly_dark",
        showlegend=False
    )

    fig.show()

    # 4. EXPORTAÇÃO
    df.to_csv(
        "top_10_clientes.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\nArquivo top_10_clientes.csv exportado!")

finally:
    engine.dispose()
