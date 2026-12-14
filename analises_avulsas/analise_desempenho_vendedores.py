
import pandas as pd
import plotly.express as px
from sqlalchemy import text
from conexao import engine

sql = """
    SELECT
        nf.id_vendedor,
        pf.nome AS vendedor,
        COUNT(DISTINCT nf.id) AS quantidade_vendas,
        SUM(inf.valor_venda_real) AS faturamento
    FROM vendas.nota_fiscal nf
    JOIN vendas.item_nota_fiscal inf
        ON inf.id_nota_fiscal = nf.id
    LEFT JOIN geral.pessoa_fisica pf
        ON pf.id = nf.id_vendedor
    GROUP BY nf.id_vendedor, pf.nome
"""

try:
    df = pd.read_sql(text(sql), engine)

    df["vendedor"] = df["vendedor"].fillna("Não identificado")
    df["faturamento"] = df["faturamento"].fillna(0)

    # Identificação única para cada vendedor
    df["identificacao"] = (
        df["vendedor"] + " (ID " +
        df["id_vendedor"].astype(str) + ")"
    )

    # Média por vendedor
    media = df["faturamento"].mean()

    # Classificação
    df["desempenho"] = df["faturamento"].apply(
        lambda valor: "Acima da média"
        if valor >= media else "Abaixo da média"
    )

    df["diferenca_media"] = df["faturamento"] - media

    # Resultados
    print("\n===== RESUMO =====")
    print(f"Total de vendedores: {len(df)}")
    print(f"Faturamento médio: R$ {media:,.2f}")
    print(f"Abaixo da média: {(df['faturamento'] < media).sum()}")
    print(f"Acima ou igual: {(df['faturamento'] >= media).sum()}")

    print("\n===== RANKING COMPLETO =====")

    print(
        df.sort_values("faturamento", ascending=False)[
            ["id_vendedor", "vendedor", "quantidade_vendas",
             "faturamento", "desempenho"]
        ].round(2).to_string(index=False)
    )

    print("\n===== FRANCISCO CARLOS DA SILVA =====")

    print(
        df[df["vendedor"].str.contains(
            "FRANCISCO CARLOS DA SILVA",
            case=False
        )][
            ["id_vendedor", "vendedor", "faturamento", "desempenho"]
        ].to_string(index=False)
    )

    # Gráfico com identificação única
    grafico = df.sort_values("faturamento")

    fig = px.bar(
        grafico,
        x="faturamento",
        y="identificacao",
        orientation="h",
        color="desempenho",
        title="Desempenho dos vendedores em relação à média",
        labels={
            "faturamento": "Faturamento (R$)",
            "identificacao": "Vendedor",
            "desempenho": "Classificação"
        },
        hover_data=[
            "quantidade_vendas",
            "diferenca_media"
        ],
        color_discrete_map={
            "Acima da média": "#00C896",
            "Abaixo da média": "#636EFA"
        }
    )

    fig.add_vline(
        x=media,
        line_dash="dash",
        line_color="white",
        annotation_text=f"Média: R$ {media:,.0f}"
    )

    fig.update_layout(
        template="plotly_dark",
        height=850
    )

    fig.show()

    # Exportação
    df.to_csv(
        "desempenho_vendedores.csv",
        index=False,
        encoding="utf-8-sig"
    )

finally:
    engine.dispose()
