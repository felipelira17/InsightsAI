
import os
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

        print("=" * 50)
        print("TECHVENDAS ANALYTICS")
        print("DIAGNOSTICO DA BASE DE DADOS")
        print("=" * 50)

        # 1. Quantidade de registros
        tabelas = [
            "nota_fiscal",
            "item_nota_fiscal",
            "produto",
            "categoria",
            "parcela"
        ]

        print("\n1. VOLUME DE DADOS")

        for tabela in tabelas:
            consulta = text(
                f"SELECT COUNT(*) FROM vendas.{tabela}"
            )
            quantidade = conexao.execute(consulta).scalar()

            print(f"{tabela}: {quantidade} registros")

        # 2. Periodo das vendas
        consulta_periodo = text("""
            SELECT
                MIN(data_venda) AS primeira_venda,
                MAX(data_venda) AS ultima_venda,
                COUNT(*) AS quantidade_vendas,
                SUM(valor) AS faturamento
            FROM vendas.nota_fiscal
        """)

        periodo = conexao.execute(consulta_periodo).fetchone()

        print("\n2. PERIODO E FATURAMENTO")
        print(f"Primeira venda: {periodo[0]}")
        print(f"Ultima venda: {periodo[1]}")
        print(f"Quantidade de notas: {periodo[2]}")
        print(f"Faturamento registrado: R$ {periodo[3]}")

        # 3. Vendas por ano
        consulta_ano = text("""
            SELECT
                EXTRACT(YEAR FROM data_venda) AS ano,
                COUNT(*) AS quantidade_notas,
                SUM(valor) AS faturamento
            FROM vendas.nota_fiscal
            GROUP BY EXTRACT(YEAR FROM data_venda)
            ORDER BY ano
        """)

        print("\n3. FATURAMENTO POR ANO")

        for linha in conexao.execute(consulta_ano):
            print(
                f"Ano: {linha[0]} | "
                f"Notas: {linha[1]} | "
                f"Faturamento: R$ {linha[2]}"
            )

except Exception as erro:
    print("Erro no diagnostico:")
    print(erro)

finally:
    engine.dispose()
