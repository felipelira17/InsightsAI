
from sqlalchemy import text
from conexao import engine

consultas = {

    "TABELAS DO SCHEMA FINANCEIRO": """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'financeiro'
        ORDER BY table_name
    """,

    "SITUACOES DOS TITULOS": """
        SELECT
            id_situacao,
            COUNT(*) AS quantidade,
            SUM(valor_original) AS valor_original,
            SUM(valor_atual) AS valor_atual,
            COUNT(data_recebimento) AS recebidos,
            COUNT(*) FILTER (
                WHERE vencimento < CURRENT_DATE
                  AND data_recebimento IS NULL
            ) AS vencidos_sem_recebimento
        FROM financeiro.conta_receber
        GROUP BY id_situacao
        ORDER BY id_situacao
    """,

    "RELACIONAMENTO ENTRE CONTAS E PARCELAS": """
        SELECT
            COUNT(*) AS total_contas,
            COUNT(DISTINCT cr.id_parcela) AS parcelas_distintas,
            COUNT(*) FILTER (
                WHERE p.id IS NOT NULL
            ) AS contas_com_parcela,
            COUNT(*) FILTER (
                WHERE p.id IS NULL
            ) AS contas_sem_parcela
        FROM financeiro.conta_receber cr
        LEFT JOIN vendas.parcela p
            ON p.id = cr.id_parcela
    """,

    "SITUACAO DA VIEW DE CONTAS A RECEBER": """
        SELECT
            situacao,
            COUNT(*) AS quantidade,
            SUM(valor_parcela) AS valor_total
        FROM financeiro.contas_receber_vendas
        GROUP BY situacao
        ORDER BY quantidade DESC
    """,

    "VALIDACAO DOS ESTADOS DOS CLIENTES": """
        SELECT
            COUNT(*) AS total_clientes,
            COUNT(DISTINCT sigla) AS estados,
            COUNT(*) FILTER (
                WHERE sigla IS NULL OR sigla = ''
            ) AS sem_estado
        FROM geral.vi_lista_pessoas
    """,

    "ESTADOS CADASTRADOS": """
        SELECT
            sigla,
            descricao
        FROM geral.estado
        ORDER BY sigla
    """
}

try:

    with engine.connect() as conexao:

        for titulo, sql in consultas.items():

            print("\n" + "=" * 70)
            print(titulo)
            print("=" * 70)

            resultado = conexao.execute(text(sql))

            for linha in resultado:
                print(dict(linha._mapping))

except Exception as erro:

    print("ERRO NO DIAGNOSTICO:")
    print(erro)

finally:
    engine.dispose()
