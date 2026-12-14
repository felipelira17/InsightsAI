
import os
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

# 1. Configurar conexao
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

        print("=" * 55)
        print("TECHVENDAS ANALYTICS")
        print("PRIMEIRA ANALISE COM PANDAS")
        print("=" * 55)

        # 2. Carregar vendas por vendedor
        consulta_vendedores = text("""
            SELECT
    nf.id_vendedor,
    pf.nome AS vendedor,
    COUNT(*) AS notas,
    SUM(nf.valor) AS faturamento
FROM vendas.nota_fiscal nf
JOIN geral.pessoa_fisica pf
    ON pf.id = nf.id_vendedor
GROUP BY nf.id_vendedor, pf.nome
ORDER BY faturamento DESC
        """)

        df_vendedores = pd.read_sql_query(
            consulta_vendedores, conexao
        )

        print("\nFATURAMENTO POR VENDEDOR")
        print(df_vendedores.to_string(index=False))

        # 3. Carregar vendas por categoria
        consulta_categorias = text("""
            SELECT
                c.descricao AS categoria,
                SUM(inf.valor_venda_real) AS faturamento,
                SUM(inf.quantidade) AS unidades_vendidas
            FROM vendas.item_nota_fiscal inf
            JOIN vendas.produto pr
                ON pr.id = inf.id_produto
            JOIN vendas.categoria c
                ON c.id = pr.id_categoria
            GROUP BY c.descricao
            ORDER BY faturamento DESC
        """)

        df_categorias = pd.read_sql_query(
            consulta_categorias, conexao
        )

        print("\nFATURAMENTO POR CATEGORIA")
        print(df_categorias.to_string(index=False))

        # 4. Carregar faturamento mensal
        consulta_mensal = text("""
            SELECT
                DATE_TRUNC('month', data_venda) AS mes,
                SUM(valor) AS faturamento,
                COUNT(*) AS quantidade_notas
            FROM vendas.nota_fiscal
            GROUP BY DATE_TRUNC('month', data_venda)
            ORDER BY mes
        """)

        df_mensal = pd.read_sql_query(
            consulta_mensal, conexao
        )

        print("\nFATURAMENTO MENSAL")
        print(df_mensal.tail(12).to_string(index=False))

        # 5. Salvar os resultados
        df_vendedores.to_csv(
            "vendas_por_vendedor.csv",
            index=False,
            encoding="utf-8-sig"
        )

        df_categorias.to_csv(
            "vendas_por_categoria.csv",
            index=False,
            encoding="utf-8-sig"
        )

        df_mensal.to_csv(
            "faturamento_mensal.csv",
            index=False,
            encoding="utf-8-sig"
        )

        print("\nANALISE CONCLUIDA!")
        print("Arquivos CSV gerados com sucesso.")

except Exception as erro:
    print("\nErro durante a analise:")
    print(erro)

finally:
    engine.dispose()
