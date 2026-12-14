"""Camada ETL do TechVendas Intelligence: extração, limpeza e agregações."""

import pandas as pd
import streamlit as st
from sqlalchemy import text
from datetime import timedelta
from conexao import engine


@st.cache_data(ttl=300, show_spinner=False)
def carregar_dimensoes():

    with engine.connect() as conexao:

        categorias = pd.read_sql_query(
            text("""
                SELECT id, descricao
                FROM vendas.categoria
                ORDER BY descricao
            """),
            conexao
        )

        vendedores = pd.read_sql_query(
            text("""
                SELECT DISTINCT
                    pf.id,
                    pf.nome
                FROM geral.pessoa_fisica pf
                JOIN vendas.nota_fiscal nf
                    ON nf.id_vendedor = pf.id
                ORDER BY pf.nome, pf.id
            """),
            conexao
        )

        pagamentos = pd.read_sql_query(
            text("""
                SELECT id, descricao
                FROM vendas.forma_pagamento
                ORDER BY descricao
            """),
            conexao
        )

        datas = pd.read_sql_query(
            text("""
                SELECT
                    MIN(data_venda)::date AS primeira_data,
                    MAX(data_venda)::date AS ultima_data
                FROM vendas.nota_fiscal
            """),
            conexao
        )

    return categorias, vendedores, pagamentos, datas


@st.cache_data(ttl=300, show_spinner=False)
def carregar_linhas(data_inicio, data_fim):

    consulta = text("""
        SELECT
            nf.id AS id_nota,
            nf.id_cliente,
            COALESCE(cli.nome, 'Cliente não identificado') AS cliente,
            nf.data_venda,
            nf.id_vendedor,
            pf.nome AS vendedor,
            nf.id_forma_pagto,
            fp.descricao AS forma_pagamento,

            i.id_produto,
            p.nome AS produto,
            p.id_categoria,
            c.descricao AS categoria,

            i.quantidade,
            i.valor_venda_real,
            p.valor_custo

        FROM vendas.nota_fiscal nf

        JOIN vendas.item_nota_fiscal i
            ON i.id_nota_fiscal = nf.id

        JOIN vendas.produto p
            ON p.id = i.id_produto

        JOIN vendas.categoria c
            ON c.id = p.id_categoria

        LEFT JOIN geral.pessoa_fisica pf
            ON pf.id = nf.id_vendedor

        LEFT JOIN (
            SELECT DISTINCT ON (id)
                id, nome
            FROM geral.vi_lista_pessoas
            ORDER BY id
        ) cli
            ON cli.id = nf.id_cliente

        LEFT JOIN vendas.forma_pagamento fp
            ON fp.id = nf.id_forma_pagto

        WHERE nf.data_venda >= :inicio
          AND nf.data_venda < :fim
    """)

    with engine.connect() as conexao:
        df = pd.read_sql_query(
            consulta,
            conexao,
            params={
                "inicio": data_inicio,
                "fim": data_fim + timedelta(days=1)
            }
        )

    if not df.empty:
        df["data_venda"] = pd.to_datetime(df["data_venda"])
        df["quantidade"] = pd.to_numeric(
            df["quantidade"], errors="coerce"
        ).fillna(0)

        df["valor_venda_real"] = pd.to_numeric(
            df["valor_venda_real"], errors="coerce"
        ).fillna(0)

        df["valor_custo"] = pd.to_numeric(
            df["valor_custo"], errors="coerce"
        ).fillna(0)

        df["custo_estimado"] = (
            df["valor_custo"] * df["quantidade"]
        )

        df["margem_estimada"] = (
            df["valor_venda_real"] - df["custo_estimado"]
        )

    return df


@st.cache_data(ttl=300, show_spinner=False)
def carregar_inadimplencia():
    """Indicadores financeiros por UF.
    Denominador: todos os títulos (abertos, liquidados e cancelados).
    Numerador: títulos EM_ABERTO (id_situacao=1), vencidos e sem recebimento.
    """

    consulta = text("""
        WITH pessoas_uf AS (
            SELECT DISTINCT ON (id) id, sigla
            FROM geral.vi_lista_pessoas
            ORDER BY id
        ), titulos AS (
            SELECT
                cr.id_situacao,
                cr.vencimento,
                cr.data_recebimento,
                COALESCE(cr.valor_atual, 0) AS valor_atual,
                COALESCE(pu.sigla, 'Não informado') AS uf
            FROM financeiro.conta_receber cr
            JOIN vendas.parcela pa ON pa.id = cr.id_parcela
            JOIN vendas.nota_fiscal nf ON nf.id = pa.id_nota_fiscal
            LEFT JOIN geral.pessoa pessoa ON pessoa.id = nf.id_cliente
            LEFT JOIN pessoas_uf pu ON pu.id = pessoa.id
        )
        SELECT
            uf,
            COUNT(*) AS total_titulos,
            COUNT(*) FILTER (WHERE id_situacao = 3) AS parcelas_liquidadas,
            COUNT(*) FILTER (WHERE id_situacao = 3 AND data_recebimento > vencimento)
                AS parcelas_pagas_em_atraso,
            -- Situação 1 = EM_ABERTO; situação 2 = ATRASADA (sem registros no diagnóstico).
            -- Atraso atual: título em aberto, vencimento anterior a hoje e sem recebimento.
            COUNT(*) FILTER (
                WHERE id_situacao = 1
                  AND vencimento < CURRENT_DATE
                  AND data_recebimento IS NULL
            ) AS parcelas_atualmente_atrasadas,
            COALESCE(SUM(valor_atual), 0) AS valor_total_titulos,
            COALESCE(SUM(valor_atual) FILTER (
                WHERE id_situacao = 1
                  AND vencimento < CURRENT_DATE
                  AND data_recebimento IS NULL
            ), 0) AS valor_atualmente_inadimplente,
            COALESCE(SUM(valor_atual) FILTER (WHERE id_situacao = 1), 0)
                AS valor_em_aberto
        FROM titulos
        GROUP BY uf
        ORDER BY uf
    """)

    with engine.connect() as conexao:
        resultado = pd.read_sql_query(consulta, conexao)

    colunas_numericas = [
        "total_titulos", "parcelas_liquidadas", "parcelas_pagas_em_atraso",
        "parcelas_atualmente_atrasadas", "valor_total_titulos",
        "valor_atualmente_inadimplente", "valor_em_aberto"
    ]
    for coluna in colunas_numericas:
        resultado[coluna] = pd.to_numeric(resultado[coluna], errors="coerce").fillna(0)

    resultado["taxa_inadimplencia_quantidade"] = resultado.apply(
        lambda r: r["parcelas_atualmente_atrasadas"] / r["total_titulos"] * 100
        if r["total_titulos"] else 0, axis=1
    )
    resultado["taxa_inadimplencia_valor"] = resultado.apply(
        lambda r: r["valor_atualmente_inadimplente"] / r["valor_total_titulos"] * 100
        if r["valor_total_titulos"] else 0, axis=1
    )
    resultado["taxa_atraso_historica"] = resultado.apply(
        lambda r: r["parcelas_pagas_em_atraso"] / r["parcelas_liquidadas"] * 100
        if r["parcelas_liquidadas"] else 0, axis=1
    )
    return resultado



@st.cache_data(ttl=3600, show_spinner=False)
def carregar_historico_completo_chat(data_inicio, data_fim):
    """Carrega a base histórica uma vez e mantém o resultado em cache por 1 hora."""
    return carregar_linhas(data_inicio, data_fim)


def preparar_contexto_historico_chat(df_historico):
    """Gera agregados históricos compactos para perguntas sobre qualquer ano."""
    base = df_historico.copy()
    base["ano"] = base["data_venda"].dt.year
    base["mes_numero"] = base["data_venda"].dt.month

    anual = (
        base.groupby("ano", as_index=False)
        .agg(
            faturamento=("valor_venda_real", "sum"),
            custo_estimado=("custo_estimado", "sum"),
            margem_estimada=("margem_estimada", "sum"),
            notas=("id_nota", "nunique"),
            unidades=("quantidade", "sum")
        )
        .sort_values("ano")
    )
    anual["margem_percentual"] = anual.apply(
        lambda r: float(r.margem_estimada) / float(r.faturamento) * 100
        if r.faturamento else 0, axis=1
    )

    categoria_ano = (
        base.groupby(["ano", "categoria"], as_index=False)
        .agg(
            faturamento=("valor_venda_real", "sum"),
            custo_estimado=("custo_estimado", "sum"),
            margem_estimada=("margem_estimada", "sum"),
            unidades=("quantidade", "sum")
        )
    )
    categoria_ano["margem_percentual"] = categoria_ano.apply(
        lambda r: float(r.margem_estimada) / float(r.faturamento) * 100
        if r.faturamento else 0, axis=1
    )

    vendedores_ano = (
        base[base["id_vendedor"].notna()]
        .groupby(["ano", "id_vendedor", "vendedor"], as_index=False)
        .agg(
            faturamento=("valor_venda_real", "sum"),
            notas=("id_nota", "nunique")
        )
        .sort_values(["ano", "faturamento"], ascending=[True, False])
        .groupby("ano", group_keys=False).head(5)
    )
    vendedores_ano["comissao_2_5"] = vendedores_ano["faturamento"] * 0.025

    clientes_ano = (
        base.groupby(["ano", "id_cliente", "cliente"], dropna=False, as_index=False)
        .agg(
            faturamento=("valor_venda_real", "sum"),
            compras=("id_nota", "nunique"),
            unidades=("quantidade", "sum")
        )
        .sort_values(["ano", "faturamento"], ascending=[True, False])
        .groupby("ano", group_keys=False).head(5)
    )

    sazonalidade = (
        base.groupby("mes_numero", as_index=False)
        .agg(faturamento_medio=("valor_venda_real", "sum"))
    )
    quantidade_anos = max(base["ano"].nunique(), 1)
    sazonalidade["faturamento_medio"] = sazonalidade["faturamento_medio"] / quantidade_anos

    return {
        "periodo_historico_disponivel": {
            "inicio": str(base["data_venda"].min().date()),
            "fim": str(base["data_venda"].max().date()),
            "anos": sorted(int(a) for a in base["ano"].unique())
        },
        "resumo_anual": [
            {
                "ano": int(r.ano),
                "faturamento": round(float(r.faturamento), 2),
                "custo_estimado": round(float(r.custo_estimado), 2),
                "margem_estimada": round(float(r.margem_estimada), 2),
                "margem_percentual": round(float(r.margem_percentual), 2),
                "notas_fiscais": int(r.notas),
                "unidades": round(float(r.unidades), 2)
            } for r in anual.itertuples(index=False)
        ],
        "margem_por_ano_e_categoria": [
            {
                "ano": int(r.ano), "categoria": str(r.categoria),
                "faturamento": round(float(r.faturamento), 2),
                "custo_estimado": round(float(r.custo_estimado), 2),
                "margem_estimada": round(float(r.margem_estimada), 2),
                "margem_percentual": round(float(r.margem_percentual), 2),
                "unidades": round(float(r.unidades), 2)
            } for r in categoria_ano.itertuples(index=False)
        ],
        "top_5_vendedores_por_ano": [
            {
                "ano": int(r.ano),
                "id_vendedor": int(r.id_vendedor),
                "vendedor": str(r.vendedor),
                "faturamento": round(float(r.faturamento), 2),
                "notas_fiscais": int(r.notas),
                "comissao_simulada_2_5": round(float(r.comissao_2_5), 2)
            } for r in vendedores_ano.itertuples(index=False)
        ],
        "top_5_clientes_por_ano": [
            {
                "ano": int(r.ano),
                "id_cliente": int(r.id_cliente) if pd.notna(r.id_cliente) else None,
                "cliente": str(r.cliente),
                "faturamento": round(float(r.faturamento), 2),
                "compras_notas_fiscais": int(r.compras),
                "unidades": round(float(r.unidades), 2)
            } for r in clientes_ano.itertuples(index=False)
        ],
        "sazonalidade_media_por_mes": [
            {"mes": int(r.mes_numero), "faturamento_medio": round(float(r.faturamento_medio), 2)}
            for r in sazonalidade.itertuples(index=False)
        ]
    }

