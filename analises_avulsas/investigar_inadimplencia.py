
from sqlalchemy import text
from conexao import engine

try:
    with engine.connect() as conexao:

        consulta = text("""
            SELECT
                table_schema,
                table_name,
                column_name,
                data_type
            FROM information_schema.columns
            WHERE table_schema IN (
                'financeiro',
                'geral',
                'vendas'
            )
            AND (
                table_name ILIKE '%conta%'
                OR table_name ILIKE '%receb%'
                OR table_name ILIKE '%cliente%'
                OR table_name ILIKE '%pessoa%'
                OR table_name ILIKE '%endere%'
                OR table_name ILIKE '%cidade%'
                OR table_name ILIKE '%municip%'
                OR table_name ILIKE '%estado%'
                OR table_name ILIKE '%uf%'
                OR table_name ILIKE '%parcela%'
                OR table_name ILIKE '%pagamento%'
            )
            ORDER BY
                table_schema,
                table_name,
                ordinal_position
        """)

        resultado = conexao.execute(consulta)

        print("\n========== ESTRUTURA FINANCEIRA E CADASTRAL ==========\n")

        tabela_atual = None

        for linha in resultado:

            nome_tabela = f"{linha[0]}.{linha[1]}"

            if nome_tabela != tabela_atual:
                print(f"\nTABELA: {nome_tabela}")
                print("-" * 60)
                tabela_atual = nome_tabela

            print(
                f"Coluna: {linha[2]:30} "
                f"Tipo: {linha[3]}"
            )

except Exception as erro:
    print("Erro ao investigar o banco:")
    print(erro)

finally:
    engine.dispose()
