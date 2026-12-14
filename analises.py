"""Indicadores e agregações analíticas do TechVendas Intelligence."""
import pandas as pd


def calcular_desempenho_vendedores(df):
    """Retorna desempenho, média e contagens para o recorte recebido."""
    base = df[df["id_vendedor"].notna()].copy()
    resultado = (
        base.groupby(["id_vendedor", "vendedor"], dropna=False)
        .agg(
            faturamento=("valor_venda_real", "sum"),
            notas=("id_nota", "nunique"),
            unidades=("quantidade", "sum")
        )
        .reset_index()
    )
    media = float(resultado["faturamento"].mean()) if not resultado.empty else 0.0
    if not resultado.empty:
        resultado["diferenca_media"] = resultado["faturamento"] - media
        resultado["diferenca_media_percentual"] = (
            resultado["diferenca_media"] / media * 100 if media else 0
        )
        resultado["classificacao"] = resultado["faturamento"].apply(
            lambda valor: "Acima da média" if valor >= media else "Abaixo da média"
        )
        resultado = resultado.sort_values("faturamento", ascending=False).reset_index(drop=True)
    acima = int((resultado["faturamento"] >= media).sum()) if not resultado.empty else 0
    abaixo = int((resultado["faturamento"] < media).sum()) if not resultado.empty else 0
    return resultado, media, acima, abaixo


def calcular_margem_anual_categoria(df):
    """Agrega faturamento, custo e margem estimada por ano e categoria."""
    colunas = ["ano", "categoria", "faturamento", "custo_estimado", "margem_estimada", "unidades", "margem_percentual"]
    if df.empty:
        return pd.DataFrame(columns=colunas)
    base = df.copy()
    base["ano"] = base["data_venda"].dt.year
    resultado = (
        base.groupby(["ano", "categoria"], as_index=False)
        .agg(
            faturamento=("valor_venda_real", "sum"),
            custo_estimado=("custo_estimado", "sum"),
            margem_estimada=("margem_estimada", "sum"),
            unidades=("quantidade", "sum")
        )
    )
    resultado["margem_percentual"] = resultado.apply(
        lambda linha: linha["margem_estimada"] / linha["faturamento"] * 100
        if linha["faturamento"] else 0, axis=1
    )
    return resultado[colunas]
