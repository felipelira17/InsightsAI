
import pandas as pd
from sqlalchemy import text
from conexao import engine

sql = """
    SELECT
        s.id,
        s.descricao,
        COUNT(cr.id) AS quantidade,
        COALESCE(SUM(cr.valor_original), 0) AS valor_original,
        COALESCE(SUM(cr.valor_atual), 0) AS valor_atual,
        MIN(cr.vencimento) AS primeiro_vencimento,
        MAX(cr.vencimento) AS ultimo_vencimento
    FROM financeiro.situacao_titulo s
    LEFT JOIN financeiro.conta_receber cr
        ON cr.id_situacao = s.id
    GROUP BY s.id, s.descricao
    ORDER BY s.id
"""

try:
    df = pd.read_sql(text(sql), engine)
    print(df.to_string(index=False))

finally:
    engine.dispose()
