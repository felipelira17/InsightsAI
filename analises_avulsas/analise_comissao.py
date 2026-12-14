
import pandas as pd
from sqlalchemy import text
from conexao import engine

# Comissão definida no trabalho: 2,5%
ALIQUOTA_COMISSAO = 0.025

sql = """
    SELECT
        nf.id_vendedor,
        pf.nome AS vendedor,

        COUNT(DISTINCT nf.id) AS quantidade_vendas,

        SUM(inf.valor_venda_real) AS faturamento

    FROM vendas.nota_fiscal nf

    INNER JOIN vendas.item_nota_fiscal inf
        ON inf.id_nota_fiscal = nf.id

    LEFT JOIN geral.pessoa_fisica pf
        ON pf.id = nf.id_vendedor

    GROUP BY
        nf.id_vendedor,
        pf.nome

    ORDER BY faturamento DESC
"""

try:
    df = pd.read_sql(text(sql), engine)

    # Calcula a comissão de cada vendedor
    df["comissao"] = df["faturamento"] * ALIQUOTA_COMISSAO

    # Seleciona os cinco primeiros
    top5 = df.head(5).copy()

    # Formatação dos valores
    colunas_valores = ["faturamento", "comissao"]

    for coluna in colunas_valores:
        top5[coluna] = top5[coluna].round(2)

    print("\n========== TOP 5 VENDEDORES ==========")

    print(
        top5[
            [
                "id_vendedor",
                "vendedor",
                "quantidade_vendas",
                "faturamento",
                "comissao"
            ]
        ].to_string(index=False)
    )

    print("\n========== RESUMO DAS COMISSÕES ==========")

    print(
        f"Faturamento dos cinco vendedores: "
        f"R$ {top5['faturamento'].sum():,.2f}"
    )

    print(
        f"Total de comissões: "
        f"R$ {top5['comissao'].sum():,.2f}"
    )

finally:
    engine.dispose()
