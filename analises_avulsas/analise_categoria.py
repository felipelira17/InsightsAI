
import pandas as pd
from sqlalchemy import text
from conexao import engine

sql = """
    SELECT
        c.descricao AS categoria,
        SUM(inf.quantidade) AS unidades_vendidas,
        SUM(inf.valor_venda_real) AS faturamento,
        SUM(p.valor_custo * inf.quantidade) AS custo_estimado,
        SUM(inf.valor_venda_real)
          - SUM(p.valor_custo * inf.quantidade) AS margem_reais

    FROM vendas.item_nota_fiscal inf

    JOIN vendas.produto p
        ON p.id = inf.id_produto

    JOIN vendas.categoria c
        ON c.id = p.id_categoria

    GROUP BY c.id, c.descricao
    ORDER BY faturamento DESC
"""

try:
    df = pd.read_sql(text(sql), engine)

    df["margem_percentual"] = (
        df["margem_reais"] / df["faturamento"] * 100
    )

    df = df.round(2)

    print("\n===== RENTABILIDADE POR CATEGORIA =====")
    print(df.to_string(index=False))

    print("\n===== RANKINGS =====")

    print("\nMaior faturamento:")
    print(df.loc[df["faturamento"].idxmax(), ["categoria", "faturamento"]])

    print("\nMaior margem percentual:")
    print(df.loc[df["margem_percentual"].idxmax(),
                 ["categoria", "margem_percentual"]])

    print("\nMaior margem em reais:")
    print(df.loc[df["margem_reais"].idxmax(),
                 ["categoria", "margem_reais"]])

    df.to_csv(
        "resultados_categorias.csv",
        index=False,
        encoding="utf-8-sig"
    )

finally:
    engine.dispose()
