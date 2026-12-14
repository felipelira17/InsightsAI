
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

        consulta = text("""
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

        df = pd.read_sql_query(consulta, conexao)

        print("\nVENDEDORES POR IDENTIFICADOR")
        print(df.to_string(index=False))

        print("\nQUANTIDADE DE CADASTROS:")
        print(df["id_vendedor"].nunique())

except Exception as erro:
    print("Erro:", erro)

finally:
    engine.dispose()
