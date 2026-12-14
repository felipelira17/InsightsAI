
import os
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

load_dotenv()

url = URL.create(
    drivername="postgresql+psycopg2",
    username=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
    host=os.getenv("DB_HOST"),
    port=int(os.getenv("DB_PORT")),
    database=os.getenv("DB_NAME")
)

engine = create_engine(url)

try:
    with engine.connect() as conexao:

        # 1. Rentabilidade por produto
        consulta_produtos = text("""
            SELECT
                pr.nome AS produto,
                c.descricao AS categoria,
                SUM(inf.quantidade) AS unidades,
                SUM(inf.valor_venda_real) AS faturamento,
                SUM(pr.valor_custo * inf.quantidade) AS custo_estimado
            FROM vendas.item_nota_fiscal inf
            JOIN vendas.produto pr
                ON pr.id = inf.id_produto
            JOIN vendas.categoria c
                ON c.id = pr.id_categoria
            GROUP BY pr.nome, c.descricao
            ORDER BY faturamento DESC
        """)

        df_produtos = pd.read_sql_query(
            consulta_produtos, conexao
        )

        df_produtos["margem"] = (
            df_produtos["faturamento"] -
            df_produtos["custo_estimado"]
        )

        df_produtos["margem_percentual"] = (
            df_produtos["margem"] /
            df_produtos["faturamento"] * 100
        )

        print("\nTOP 10 PRODUTOS POR FATURAMENTO")
        print(
            df_produtos.head(10).to_string(index=False)
        )

        # 2. Resultado geral de rentabilidade
        faturamento = df_produtos["faturamento"].sum()
        custo = df_produtos["custo_estimado"].sum()
        margem = faturamento - custo

        print("\nRENTABILIDADE GERAL")
        print(f"Faturamento: R$ {faturamento:,.2f}")
        print(f"Custo estimado: R$ {custo:,.2f}")
        print(f"Margem estimada: R$ {margem:,.2f}")
        print(
            f"Margem percentual: "
            f"{margem / faturamento * 100:.2f}%"
        )

        # 3. Conferencia dos vendedores
        consulta_vendedores = text("""
            SELECT
                pf.nome AS vendedor,
                COUNT(*) AS notas,
                SUM(nf.valor) AS faturamento
            FROM vendas.nota_fiscal nf
            JOIN geral.pessoa_fisica pf
                ON pf.id = nf.id_vendedor
            GROUP BY pf.nome
            ORDER BY faturamento DESC
        """)

        df_vendedores = pd.read_sql_query(
            consulta_vendedores, conexao
        )

        print("\nCONFERENCIA DOS VENDEDORES")
        print(df_vendedores.to_string(index=False))

        # 4. Exportar resultados
        df_produtos.to_csv(
            "rentabilidade_produtos.csv",
            index=False,
            encoding="utf-8-sig"
        )

        df_vendedores.to_csv(
            "conferencia_vendedores.csv",
            index=False,
            encoding="utf-8-sig"
        )

        print("\nARQUIVOS GERADOS COM SUCESSO!")

except Exception as erro:
    print("Erro:", erro)

finally:
    engine.dispose()
