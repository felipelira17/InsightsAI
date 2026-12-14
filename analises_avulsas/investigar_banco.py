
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

        # 1. Descobrir as chaves estrangeiras
        consulta_fk = text("""
            SELECT
                tc.table_name AS tabela,
                kcu.column_name AS coluna,
                ccu.table_name AS tabela_referenciada,
                ccu.column_name AS coluna_referenciada
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
                ON tc.constraint_name = kcu.constraint_name
                AND tc.constraint_schema = kcu.constraint_schema
            JOIN information_schema.constraint_column_usage ccu
                ON ccu.constraint_name = tc.constraint_name
                AND ccu.constraint_schema = tc.constraint_schema
            WHERE tc.constraint_type = 'FOREIGN KEY'
              AND tc.constraint_schema = 'vendas'
            ORDER BY tc.table_name;
        """)

        print("\n=== RELACIONAMENTOS DO BANCO ===")

        for linha in conexao.execute(consulta_fk):
            print(
                f"{linha[0]}.{linha[1]} -> "
                f"{linha[2]}.{linha[3]}"
            )

        # 2. Descobrir a definição das views
        consulta_views = text("""
            SELECT
                viewname,
                definition
            FROM pg_views
            WHERE schemaname = 'vendas'
            ORDER BY viewname;
        """)

        print("\n=== DEFINIÇÃO DAS VIEWS ===")

        for linha in conexao.execute(consulta_views):
            print(f"\nVIEW: {linha[0]}")
            print(linha[1])

except Exception as erro:
    print("Erro na investigação:")
    print(erro)

finally:
    engine.dispose()
