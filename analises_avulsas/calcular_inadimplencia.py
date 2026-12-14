
import pandas as pd
from sqlalchemy import text
from conexao import engine

consultas = {
    "COLUNAS DA TABELA DE SITUACOES": """
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = 'financeiro'
          AND table_name = 'situacao_titulo'
        ORDER BY ordinal_position
    """,

    "RESUMO DAS CONTAS EM ABERTO": """
        SELECT
            COUNT(*) AS quantidade,
            COUNT(*) FILTER (
                WHERE vencimento < CURRENT_DATE
            ) AS parcelas_vencidas,
            COUNT(*) FILTER (
                WHERE vencimento >= CURRENT_DATE
            ) AS parcelas_a_vencer,
            SUM(valor_atual) AS valor_total_em_aberto,
            SUM(valor_atual) FILTER (
                WHERE vencimento < CURRENT_DATE
            ) AS valor_vencido,
            SUM(valor_atual) FILTER (
                WHERE vencimento >= CURRENT_DATE
            ) AS valor_a_vencer
        FROM financeiro.conta_receber
        WHERE id_situacao = 1
    """,

    "VALIDACAO DE CLIENTES POR ID": """
        SELECT
            COUNT(*) AS total_linhas,
            COUNT(DISTINCT id) AS clientes_distintos
        FROM geral.vi_lista_pessoas
    """,

    "INADIMPLENCIA POR ESTADO": """
        SELECT
            COALESCE(p.sigla, 'SEM UF') AS uf,
            COUNT(*) AS parcelas_em_aberto,
            COUNT(*) FILTER (
                WHERE cr.vencimento < CURRENT_DATE
            ) AS parcelas_vencidas,
            SUM(cr.valor_atual) AS valor_em_aberto,
            SUM(cr.valor_atual) FILTER (
                WHERE cr.vencimento < CURRENT_DATE
            ) AS valor_vencido
        FROM financeiro.conta_receber cr
        JOIN vendas.parcela pa
            ON pa.id = cr.id_parcela
        JOIN vendas.nota_fiscal nf
            ON nf.id = pa.id_nota_fiscal
        LEFT JOIN geral.vi_lista_pessoas p
            ON p.id = nf.id_cliente
        WHERE cr.id_situacao = 1
        GROUP BY COALESCE(p.sigla, 'SEM UF')
        ORDER BY valor_vencido DESC NULLS LAST
    """
}

try:
    for titulo, sql in consultas.items():
        print("\n" + "=" * 65)
        print(titulo)
        print("=" * 65)

        df = pd.read_sql(text(sql), engine)

        if df.empty:
            print("Nenhum resultado encontrado.")
        else:
            print(df.to_string(index=False))

finally:
    engine.dispose()
