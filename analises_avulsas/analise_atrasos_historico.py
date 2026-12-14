
import pandas as pd
from sqlalchemy import text
from conexao import engine

sql = """
    SELECT
        p.sigla AS uf,

        COUNT(*) AS total_parcelas_liquidadas,

        COUNT(*) FILTER (
            WHERE cr.data_recebimento::date > cr.vencimento::date
        ) AS parcelas_pagas_em_atraso,

        ROUND(
            100.0 * COUNT(*) FILTER (
                WHERE cr.data_recebimento::date > cr.vencimento::date
            ) / NULLIF(COUNT(*), 0),
            2
        ) AS percentual_parcelas_em_atraso,

        COALESCE(
            SUM(cr.valor_original) FILTER (
                WHERE cr.data_recebimento::date > cr.vencimento::date
            ), 0
        ) AS valor_original_pago_em_atraso,

        COALESCE(SUM(cr.valor_original), 0)
            AS valor_original_total

    FROM financeiro.conta_receber cr

    JOIN vendas.parcela pa
        ON pa.id = cr.id_parcela

    JOIN vendas.nota_fiscal nf
        ON nf.id = pa.id_nota_fiscal

    JOIN geral.vi_lista_pessoas p
        ON p.id = nf.id_cliente

    WHERE cr.id_situacao = 3
      AND cr.data_recebimento IS NOT NULL

    GROUP BY p.sigla
    ORDER BY percentual_parcelas_em_atraso DESC
"""

try:
    df = pd.read_sql(text(sql), engine)

    print("\n--- ATRASOS HISTORICOS POR ESTADO ---")
    print(df.to_string(index=False))

    print("\n--- RESUMO GERAL ---")

    resumo = pd.read_sql(text("""
        SELECT
            COUNT(*) AS parcelas_liquidadas,

            COUNT(*) FILTER (
                WHERE data_recebimento::date > vencimento::date
            ) AS parcelas_pagas_em_atraso,

            ROUND(
                100.0 * COUNT(*) FILTER (
                    WHERE data_recebimento::date > vencimento::date
                ) / NULLIF(COUNT(*), 0),
                2
            ) AS percentual_pago_em_atraso

        FROM financeiro.conta_receber
        WHERE id_situacao = 3
    """), engine)

    print(resumo.to_string(index=False))

finally:
    engine.dispose()
