"""Chatbot InsightsAI: linguagem natural -> SQL PostgreSQL somente leitura."""
import json
import os
import re
import urllib.request
import urllib.error
import unicodedata
from datetime import date, datetime
from decimal import Decimal

import streamlit as st
from sqlalchemy import text

try:
    from conexao import engine
except Exception:
    engine = None


GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
# Mantém o mesmo modelo que já era utilizado no chatbot original.
DEFAULT_MODEL = "openai/gpt-oss-120b"
MAX_ROWS = 500
MAX_SQL_CHARS = 12000
SYSTEM_SCHEMAS = {"information_schema", "pg_catalog"}
BUSINESS_SCHEMAS = {"dw", "financeiro", "geral", "rh", "vendas"}

BLOCKED_SQL = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|grant|revoke|"
    r"execute|call|copy|vacuum|analyze|refresh|comment|listen|notify|"
    r"lock|discard|set|reset|do| into|pg_read_file|pg_write_file)\b",
    re.IGNORECASE,
)
DANGEROUS_FUNCTIONS = re.compile(
    r"\b(pg_sleep|dblink|lo_import|lo_export|pg_read_file|"
    r"pg_ls_dir|pg_stat_file|set_config)\s*\(",
    re.IGNORECASE,
)


def _groq(messages, max_tokens=1200, temperature=0):
    """Chama a Groq, controla o orçamento de geração e diagnostica respostas vazias."""
    from dotenv import load_dotenv
    load_dotenv()

    api_key = os.getenv("GROQ_API_KEY") or os.getenv("GROQ_API_KEY_INSIGHTSAI")
    if not api_key:
        try:
            api_key = st.secrets.get("GROQ_API_KEY") or st.secrets.get("GROQ_API_KEY_INSIGHTSAI")
        except Exception:
            api_key = None
    if not api_key:
        raise RuntimeError(
            "Configure GROQ_API_KEY no arquivo .env ou nos secrets do Streamlit."
        )

    model = os.getenv("GROQ_MODEL", DEFAULT_MODEL)
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        # Parâmetro recomendado para modelos de raciocínio compatíveis com Groq.
        "max_completion_tokens": max_tokens,
    }
    if "gpt-oss" in model.lower():
        # Reduz tokens internos de raciocínio para sobrar orçamento para o SQL/resposta.
        payload["reasoning_effort"] = "low"

    request = urllib.request.Request(
        GROQ_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "InsightsAI/1.0 (Python; Streamlit; Groq API client)",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")[:1200]
        if error.code == 429:
            retry_after = error.headers.get("Retry-After") if error.headers else None
            wait_hint = f" Aguarde aproximadamente {retry_after} segundos antes de tentar novamente." if retry_after else " Aguarde a renovação da janela de tokens antes de tentar novamente."
            raise RuntimeError(
                "Limite temporário de tokens da Groq atingido. Nenhuma consulta SQL foi executada. "
                "Para evitar consumo repetido, não reenvie a pergunta imediatamente." + wait_hint
            ) from error
        raise RuntimeError(f"Erro Groq HTTP {error.code}: {detail}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Falha de conexão com a Groq: {error}") from error

    choices = result.get("choices") or []
    if not choices:
        raise RuntimeError(
            "A Groq retornou uma resposta sem choices. "
            f"Detalhe: {json.dumps(result, ensure_ascii=False)[:900]}"
        )

    choice = choices[0] or {}
    message = choice.get("message") or {}
    content = message.get("content")

    # Alguns modelos podem retornar conteúdo em blocos.
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict):
                value = part.get("text") or part.get("content")
                if value:
                    parts.append(str(value))
            elif part:
                parts.append(str(part))
        content = "\n".join(parts)

    answer = str(content or "").strip()
    usage = result.get("usage") or {}
    usage_data = {
        "prompt_tokens": usage.get("prompt_tokens", 0),
        "completion_tokens": usage.get("completion_tokens", 0),
        "total_tokens": usage.get("total_tokens", 0),
    }

    if not answer:
        finish_reason = choice.get("finish_reason", "não informado")
        reasoning = message.get("reasoning") or message.get("reasoning_content") or ""
        reasoning_preview = str(reasoning).strip()[:350]
        detail = (
            f"finish_reason={finish_reason}; "
            f"tokens_prompt={usage_data['prompt_tokens']}; "
            f"tokens_completion={usage_data['completion_tokens']}; "
            f"tokens_total={usage_data['total_tokens']}."
        )
        if reasoning_preview:
            detail += f" Trecho de reasoning retornado: {reasoning_preview}"
        if finish_reason == "length":
            detail += (
                " O limite de geração foi consumido antes de produzir texto. "
                "O ajuste reasoning_effort=low foi aplicado para o GPT-OSS."
            )
        raise RuntimeError("A Groq retornou conteúdo vazio. " + detail)

    return answer, usage_data


@st.cache_data(ttl=300, show_spinner=False)
def _get_schema(_engine):
    """
    Descobre tabelas, views, colunas e chaves estrangeiras somente nos cinco
    schemas de negócio autorizados para o InsightsAI.
    """
    columns_query = text("""
        SELECT
            c.table_schema,
            c.table_name,
            c.column_name,
            c.data_type,
            c.is_nullable
        FROM information_schema.columns c
        JOIN information_schema.tables t
          ON t.table_schema = c.table_schema
         AND t.table_name = c.table_name
        WHERE c.table_schema = ANY(:business_schemas)
          AND c.table_schema NOT LIKE 'pg_toast%'
          AND c.table_schema NOT LIKE 'pg_temp_%'
          AND t.table_type IN ('BASE TABLE', 'VIEW', 'FOREIGN')
        ORDER BY c.table_schema, c.table_name, c.ordinal_position
    """)

    fk_query = text("""
        SELECT
            tc.table_schema,
            tc.table_name,
            kcu.column_name,
            ccu.table_schema AS foreign_table_schema,
            ccu.table_name AS foreign_table_name,
            ccu.column_name AS foreign_column_name
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON tc.constraint_name = kcu.constraint_name
         AND tc.table_schema = kcu.table_schema
         AND tc.table_name = kcu.table_name
        JOIN information_schema.constraint_column_usage ccu
          ON ccu.constraint_name = tc.constraint_name
         AND ccu.constraint_schema = tc.constraint_schema
        WHERE tc.constraint_type = 'FOREIGN KEY'
          AND tc.table_schema = ANY(:business_schemas)
        ORDER BY tc.table_schema, tc.table_name, kcu.ordinal_position
    """)

    with _engine.connect() as connection:
        params = {"business_schemas": sorted(BUSINESS_SCHEMAS)}
        column_rows = connection.execute(columns_query, params).mappings().all()
        fk_rows = connection.execute(fk_query, params).mappings().all()

    tables = {}
    allowed_schemas = set()

    for row in column_rows:
        schema_name = row["table_schema"]
        table_name = row["table_name"]
        allowed_schemas.add(schema_name)
        table = f"{schema_name}.{table_name}"
        nullable = " NULL" if row["is_nullable"] == "YES" else " NOT NULL"
        tables.setdefault(table, []).append(
            f"{row['column_name']} ({row['data_type']}{nullable})"
        )

    if not tables:
        raise RuntimeError(
            "Não encontrei tabelas de negócio acessíveis à conexão PostgreSQL. "
            "Verifique as permissões do usuário do banco."
        )

    relationships = []
    for row in fk_rows:
        relationships.append(
            f"{row['table_schema']}.{row['table_name']}.{row['column_name']} -> "
            f"{row['foreign_table_schema']}.{row['foreign_table_name']}."
            f"{row['foreign_column_name']}"
        )

    schema_text = "TABELAS E COLUNAS (todos os schemas de negócio acessíveis):\n"
    schema_text += "\n".join(
        f"{table}: {', '.join(columns)}"
        for table, columns in tables.items()
    )
    if relationships:
        schema_text += "\n\nRELACIONAMENTOS (chaves estrangeiras declaradas):\n"
        schema_text += "\n".join(relationships)
    else:
        schema_text += (
            "\n\nO banco não declarou chaves estrangeiras. "
            "Infira relacionamentos somente quando nomes e tipos das colunas "
            "forem compatíveis; não invente vínculos."
        )

    return schema_text, sorted(allowed_schemas)



def _normalize_search_text(value):
    """Normaliza acentos e caixa para comparar perguntas com nomes do catálogo."""
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return value.lower()


def _schema_for_question(full_schema, question, max_tables=40, max_chars=22000):
    """
    Recupera o catálogo completo sempre que ele couber no contexto.
    Quando o banco crescer além do limite, seleciona tabelas relevantes e
    expande os relacionamentos declarados em múltiplas camadas.
    """
    # Com o catálogo atual (38 tabelas/views), enviar todos os objetos evita
    # que uma tabela necessária a um JOIN seja descartada pelo ranqueamento.
    if len(full_schema) <= max_chars:
        return full_schema

    lines = full_schema.splitlines()
    table_lines = []
    relationship_lines = []
    in_relationships = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("RELACIONAMENTOS"):
            in_relationships = True
            continue
        if in_relationships:
            if stripped:
                relationship_lines.append(stripped)
        elif re.match(r"^[a-zA-Z_]\w*\.[a-zA-Z_]\w*:", stripped):
            table_lines.append(stripped)

    if not table_lines:
        return full_schema[:max_chars]

    q = _normalize_search_text(question)
    terms = set(re.findall(r"[a-z_]{3,}", q))

    synonym_groups = {
        "inadimplencia": {
            "inadimplencia", "inadimplente", "atraso", "atrasada", "atrasado",
            "vencida", "vencido", "vencimento", "parcela", "parcelas",
            "titulo", "titulos", "receber", "recebimento", "cobranca",
            "cobrancas", "pagamento", "pagamentos", "baixa", "quitacao",
            "financeiro", "devedor", "devedores", "aberto", "abertos",
            "liquidacao", "situacao", "status", "conta_receber",
        },
        "geografia": {
            "estado", "estados", "uf", "cidade", "cidades", "municipio",
            "municipios", "endereco", "enderecos", "localidade", "regiao",
            "cep", "bairro", "pais",
        },
        "vendas": {
            "venda", "vendas", "faturamento", "nota", "notas", "fiscal",
            "produto", "produtos", "item", "itens", "comercial", "receita",
            "valor", "quantidade",
        },
        "cliente": {
            "cliente", "clientes", "pessoa", "pessoas", "cpf", "nome",
            "comprador", "consumidor",
        },
        "vendedor": {
            "vendedor", "vendedores", "venda", "vendas", "pessoa",
            "funcionario", "funcionarios", "comissao",
        },
        "rh": {
            "funcionario", "funcionarios", "colaborador", "colaboradores",
            "folha", "salario", "rh", "cargo", "admissao",
        },
        "fornecedor": {
            "fornecedor", "fornecedores", "produto", "produtos", "compra",
            "compras", "estoque", "razao_social", "pessoa_juridica",
        },
        "pagamento": {
            "pagamento", "pagamentos", "forma", "formas", "transacao",
            "transacoes", "cartao", "dinheiro", "pix", "boleto",
            "parcelamento", "id_forma_pagto", "forma_pagamento",
        },
        "financeiro": {
            "financeiro", "conta_receber", "contas_receber", "parcela",
            "parcelas", "titulo", "titulos", "vencimento", "recebimento",
            "valor_atual", "valor_original", "situacao_titulo",
        },
    }

    expanded_terms = set(terms)
    for group in synonym_groups.values():
        if terms.intersection(group):
            expanded_terms.update(group)

    # Termos compostos comuns no negócio também são pesquisados como partes.
    expanded_terms.update({
        "data_venda", "data_vencimento", "data_pagamento",
        "id_cliente", "id_vendedor", "id_pessoa", "valor_venda_real",
    })

    scored = []
    for line in table_lines:
        table_name, _, columns_text = line.partition(":")
        normalized_line = _normalize_search_text(table_name + " " + columns_text)
        words = set(re.findall(r"[a-z_]{3,}", normalized_line))
        table_words = set(re.findall(r"[a-z_]{3,}", _normalize_search_text(table_name)))

        score = len(expanded_terms.intersection(words))
        score += 3 * len(terms.intersection(table_words))

        # Bônus para nomes de colunas que normalmente determinam a métrica.
        if terms.intersection({"inadimplencia", "atraso", "vencida", "vencido"}):
            if any(token in normalized_line for token in (
                "vencimento", "data_vencimento", "data_recebimento",
                "situacao", "status", "valor_pago",
            )):
                score += 5
        if terms.intersection({"estado", "uf", "cidade", "municipio"}):
            if any(token in normalized_line for token in (
                "uf", "estado", "cidade", "municipio", "id_estado",
            )):
                score += 5

        scored.append((score, line))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    selected = [line for score, line in scored[:max_tables] if score > 0]
    if not selected:
        selected = [line for _, line in scored[:max_tables]]

    selected_tables = {
        line.split(":", 1)[0].strip()
        for line in selected
    }

    # Expande o grafo de chaves estrangeiras em até três camadas. Isso permite
    # chegar de uma tabela-fato às dimensões relacionadas sem inventar vínculos.
    table_line_by_name = {
        line.split(":", 1)[0].strip(): line
        for line in table_lines
    }
    expanded_tables = set(selected_tables)
    for _ in range(3):
        newly_related = set()
        for rel in relationship_lines:
            left, _, right = rel.partition("->")
            left_table = ".".join(left.split(".")[:2])
            right_table = ".".join(right.strip().split(".")[:2])
            if left_table in expanded_tables and right_table not in expanded_tables:
                newly_related.add(right_table)
            elif right_table in expanded_tables and left_table not in expanded_tables:
                newly_related.add(left_table)
        newly_related.intersection_update(table_line_by_name)
        if not newly_related:
            break
        expanded_tables.update(newly_related)

    # Mantém primeiro as tabelas melhor ranqueadas e acrescenta as relacionadas
    # de forma estável, sem depender da ordem de um set.
    ranked_names = [
        line.split(":", 1)[0].strip()
        for score, line in scored
        if score > 0 and line.split(":", 1)[0].strip() in expanded_tables
    ]
    ordered_names = list(dict.fromkeys(ranked_names + sorted(expanded_tables)))
    selected = [
        table_line_by_name[name]
        for name in ordered_names[:max_tables + 20]
        if name in table_line_by_name
    ]
    selected_tables = {
        line.split(":", 1)[0].strip()
        for line in selected
    }

    relevant_relationships = []
    for rel in relationship_lines:
        left, _, right = rel.partition("->")
        left_table = ".".join(left.split(".")[:2])
        right_table = ".".join(right.strip().split(".")[:2])
        if left_table in selected_tables and right_table in selected_tables:
            relevant_relationships.append(rel)

    result = (
        "CATÁLOGO RELEVANTE RECUPERADO DO CATÁLOGO COMPLETO. "
        "Se faltar uma tabela essencial, use apenas tabelas listadas neste catálogo; "
        "não invente nomes. Tabelas selecionadas:\n"
        + "\n".join(selected)
    )
    if relevant_relationships:
        result += "\nRELACIONAMENTOS DECLARADOS:\n" + "\n".join(relevant_relationships[:80])

    return result[:max_chars]

def _compact_dashboard_context(context_builder, data_min, data_max):
    """Envia à IA somente o período ativo, sem despejar os indicadores do painel."""
    context = {
        "periodo_dos_filtros_do_dashboard": {
            "inicio": str(data_min) if data_min is not None else None,
            "fim": str(data_max) if data_max is not None else None,
        },
        "regras_de_negocio": [
            "Faturamento = soma de vendas.item_nota_fiscal.valor_venda_real.",
            "Margem estimada = valor de venda menos valor_custo atual do produto vezes quantidade.",
            "Margem estimada não é lucro líquido nem lucro contábil histórico.",
            "Comissão de 2,5% é apenas simulação, não comprova pagamento.",
            "Para contar notas fiscais, usar COUNT(DISTINCT vendas.nota_fiscal.id).",
            "Inadimplência atual e parcelas historicamente pagas em atraso são métricas diferentes.",
        ],
    }

    # O builder é mantido na assinatura para compatibilidade com app.py.
    # Não enviamos seu JSON completo: isso evita elevar desnecessariamente os tokens.
    return json.dumps(context, ensure_ascii=False, separators=(",", ":"))



def _validate_sql_structure(sql):
    """
    Verifica se a consulta está completa antes de enviá-la ao PostgreSQL.
    Detecta especialmente CTEs WITH sem fechamento ou sem SELECT final.
    """
    statement = sql.strip().rstrip(";").strip()
    if not re.match(r"^(select|with)\b", statement, re.I):
        raise ValueError("A resposta não começa com SELECT ou WITH.")

    # Conta parênteses sem considerar conteúdo dentro de strings SQL.
    depth = 0
    in_single = False
    i = 0
    while i < len(statement):
        char = statement[i]
        if char == "'":
            if in_single and i + 1 < len(statement) and statement[i + 1] == "'":
                i += 2
                continue
            in_single = not in_single
        elif not in_single:
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth < 0:
                    raise ValueError("SQL incompleto: parêntese de fechamento sem abertura.")
        i += 1

    if in_single:
        raise ValueError("SQL incompleto: string não foi fechada.")
    if depth != 0:
        raise ValueError(
            "SQL incompleto: há CTE ou subconsulta sem parêntese de fechamento."
        )

    if re.match(r"^with\b", statement, re.I):
        # O SELECT principal precisa aparecer depois da definição da(s) CTE(s).
        # Exige ao menos um fechamento de CTE seguido pelo SELECT externo.
        if not re.search(r"\)\s*select\b", statement, re.I):
            raise ValueError(
                "SQL incompleto: a cláusula WITH precisa terminar com um SELECT principal."
            )

    # Impede que o modelo entregue somente uma definição CTE.
    if not re.search(r"\bselect\b", statement, re.I):
        raise ValueError("SQL incompleto: não foi encontrado SELECT.")

    return True


def _validate_percentage_semantics(question, sql):
    """Bloqueia denominador percentual calculado após filtrar a própria dimensão."""
    q = (question or "").lower()
    asks_percentage = bool(re.search(
        r"\b(percentual|porcentagem|percentagem|participa[cç][aã]o|"
        r"participacao|propor[cç][aã]o|taxa|fatia|representa)\b", q, re.I
    ))
    if not asks_percentage:
        return True

    normalized = re.sub(r"\s+", " ", sql.lower())
    has_window_total = bool(re.search(
        r"\bsum\s*\(\s*sum\s*\([^)]*\)\s*\)\s*over\s*\(\s*\)", normalized, re.I
    )) or bool(re.search(
        r"\bsum\s*\([^)]*\)\s*over\s*\(\s*\)", normalized, re.I
    ))
    if not has_window_total or not re.search(r"\bgroup\s+by\b", normalized, re.I):
        return True

    where_match = re.search(
        r"\bwhere\b(.*?)(?:\bgroup\s+by\b|\border\s+by\b|\blimit\b|$)",
        normalized, re.I
    )
    group_match = re.search(
        r"\bgroup\s+by\b(.*?)(?:\border\s+by\b|\blimit\b|$)",
        normalized, re.I
    )
    if not where_match or not group_match:
        return True

    filtered = set(re.findall(
        r"\b([a-z_]\w*\.[a-z_]\w*)\s*=\s*(?:'[^']*'|\d+)",
        where_match.group(1), re.I
    ))
    grouped = set(re.findall(r"\b([a-z_]\w*\.[a-z_]\w*)\b", group_match.group(1), re.I))
    if filtered.intersection(grouped):
        raise ValueError(
            "Validação matemática: a consulta filtra uma dimensão no WHERE e "
            "usa o conjunto filtrado como denominador da participação. Calcule "
            "primeiro o total de todas as categorias/estados em uma CTE ou "
            "subconsulta; aplique o filtro do item solicitado somente na consulta externa."
        )
    return True

def _remove_sql_comments_and_check_single_statement(sql):
    """Remove comentários SQL sem tocar em literais e rejeita 2ª instrução."""
    out = []
    i = 0
    quote = None
    dollar_tag = None
    n = len(sql)
    while i < n:
        if dollar_tag:
            if sql.startswith(dollar_tag, i):
                out.append(dollar_tag)
                i += len(dollar_tag)
                dollar_tag = None
            else:
                out.append(sql[i])
                i += 1
            continue
        if quote:
            ch = sql[i]
            out.append(ch)
            if ch == quote:
                if i + 1 < n and sql[i + 1] == quote:
                    out.append(sql[i + 1])
                    i += 2
                    continue
                quote = None
            elif ch == "\\" and quote == "'" and i + 1 < n:
                out.append(sql[i + 1])
                i += 2
                continue
            i += 1
            continue
        if sql[i] in ("'", '"'):
            quote = sql[i]
            out.append(sql[i])
            i += 1
            continue
        if sql[i] == "$":
            m = re.match(r"\$[a-zA-Z_0-9]*\$", sql[i:])
            if m:
                dollar_tag = m.group(0)
                out.append(dollar_tag)
                i += len(dollar_tag)
                continue
        if sql.startswith("--", i):
            end = sql.find("\n", i)
            i = n if end < 0 else end + 1
            out.append("\n")
            continue
        if sql.startswith("/*", i):
            end = sql.find("*/", i + 2)
            if end < 0:
                raise ValueError("Comentário SQL não foi fechado.")
            i = end + 2
            out.append(" ")
            continue
        if sql[i] == ";":
            if sql[i + 1:].strip():
                raise ValueError("Somente uma instrução SQL é permitida.")
            i += 1
            continue
        out.append(sql[i])
        i += 1
    if quote or dollar_tag:
        raise ValueError("A consulta contém uma string SQL não fechada.")
    return "".join(out).strip()


def _clean_and_validate_sql(raw_sql, allowed_schemas=None):
    """Aceita uma única consulta SELECT e acrescenta/limita LIMIT."""
    sql = raw_sql.strip()
    sql = re.sub(r"^```(?:sql)?\s*", "", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\s*```$", "", sql).strip()
    sql = re.sub(r"^SQLQuery:\s*", "", sql, flags=re.IGNORECASE).strip()

    if len(sql) > MAX_SQL_CHARS:
        raise ValueError("A consulta gerada excedeu o tamanho permitido.")
    sql = _remove_sql_comments_and_check_single_statement(sql)
    if not re.match(r"^(select|with)\b", sql, flags=re.IGNORECASE):
        raise ValueError("A IA não gerou uma consulta SELECT válida.")
    if BLOCKED_SQL.search(sql) or DANGEROUS_FUNCTIONS.search(sql):
        raise ValueError("A consulta contém uma instrução ou função não permitida.")

    _validate_sql_structure(sql)

    # Evita acesso a schemas fora da área de negócio.
    # EXTRACT usa a palavra FROM dentro de uma expressão (EXTRACT(YEAR FROM
    # nf.data_venda)); isso não é uma cláusula FROM nem uma referência a schema.
    # Retiramos essas expressões da varredura para não interpretar o alias nf
    # como se fosse o nome de um schema.
    sql_for_schema_scan = re.sub(
        r"\bEXTRACT\s*\([^)]*\)",
        " ",
        sql,
        flags=re.IGNORECASE,
    )
    referenced = re.findall(
        r"\b(?:from|join)\s+([a-zA-Z_][\w$]*)\.([a-zA-Z_][\w$]*)",
        sql_for_schema_scan,
        flags=re.IGNORECASE,
    )
    allowed = {s.lower() for s in (allowed_schemas or [])}
    for schema, _table in referenced:
        if schema.lower() not in allowed:
            raise ValueError(
                f"O schema '{schema}' não foi encontrado entre os schemas "
                "de negócio acessíveis pela conexão."
            )

    # Também bloqueia referências explícitas a tabelas sem schema.
    # CTEs e subconsultas são aceitas; tabelas reais devem usar schema.
    # Exige schema explícito para tabelas reais; permite CTEs e subconsultas.
    ctes = {
        name.lower()
        for name in re.findall(
            r"(?:with|,)\s*([a-zA-Z_]\w*)\s+as\s*\(",
            sql,
            re.I,
        )
    }
    unqualified = re.findall(
        r"\b(?:from|join)\s+(?!\()(?!(?:[a-zA-Z_]\w*)\.)"
        r"([a-zA-Z_]\w*)",
        sql,
        re.I,
    )
    if any(name.lower() not in ctes for name in unqualified):
        raise ValueError(
            "Qualifique as tabelas com o schema correspondente, por exemplo schema.tabela."
        )

    limit_match = re.search(r"\blimit\s+(\d+)\b", sql, flags=re.IGNORECASE)
    if limit_match:
        requested = min(int(limit_match.group(1)), MAX_ROWS)
        sql = re.sub(
            r"\blimit\s+\d+\b",
            f"LIMIT {requested}",
            sql,
            count=1,
            flags=re.IGNORECASE,
        )
    else:
        sql += f"\nLIMIT {MAX_ROWS}"

    return sql


def _execute_read_only(sql, allowed_schemas=None):
    """Executa a consulta em transação somente leitura, com timeout e limite."""
    if engine is None:
        raise RuntimeError("Não foi possível importar engine de conexao.py.")

    safe_sql = _clean_and_validate_sql(sql, allowed_schemas=allowed_schemas)
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            connection.execute(text("SET LOCAL statement_timeout = '15000ms'"))
            result = connection.execute(text(safe_sql))
            columns = list(result.keys())
            rows = result.fetchmany(MAX_ROWS)

            serialized_rows = []
            for row in rows:
                item = {}
                for column, value in zip(columns, row):
                    if isinstance(value, (date, datetime)):
                        value = value.isoformat()
                    elif isinstance(value, Decimal):
                        value = float(value)
                    elif not isinstance(value, (str, int, float, bool, type(None))):
                        value = str(value)
                    item[column] = value
                serialized_rows.append(item)
            transaction.rollback()
        except Exception:
            transaction.rollback()
            raise

    return safe_sql, columns, serialized_rows



def _extract_sql_statement(model_text):
    """
    Extrai uma única consulta SELECT/WITH mesmo quando o modelo adiciona
    cercas Markdown, rótulos ou uma frase introdutória.
    """
    if not model_text:
        raise ValueError("A IA retornou uma resposta vazia ao gerar o SQL.")

    text_out = model_text.strip()
    text_out = re.sub(r"```(?:postgresql|postgres|sql)?", "", text_out, flags=re.I)
    text_out = text_out.replace("```", "").strip()
    text_out = re.sub(r"^\s*(?:sqlquery|sql)\s*:\s*", "", text_out, flags=re.I)

    # Se houver texto antes da consulta, começa no primeiro SELECT ou WITH.
    match = re.search(r"\b(select|with)\b", text_out, flags=re.I)
    if not match:
        preview = text_out[:350].replace("\n", " ")
        raise ValueError(
            "A IA não retornou SQL. Resposta recebida: " + preview
        )

    statement = text_out[match.start():].strip()

    # Remove explicações posteriores somente se estiverem separadas por
    # delimitadores comuns; a validação SQL ainda controla múltiplas instruções.
    statement = re.split(
        r"\n\s*(?:explica(?:ção|tion)|observa(?:ção|tion)|"
        r"nota|a consulta|query explanation)\s*:",
        statement,
        maxsplit=1,
        flags=re.I,
    )[0].strip()

    # Mantém somente a primeira instrução SQL.
    if ";" in statement:
        statement = statement.split(";", 1)[0].strip()

    return statement


def _generate_sql_with_repair(question, schema, context, history, allowed_schemas=None):
    """Gera SQL completo e faz uma única tentativa de reparo se estiver incompleto."""
    raw, usage_first = _generate_sql(
        question,
        schema,
        context,
        history,
        allowed_schemas=allowed_schemas,
    )
    if allowed_schemas is None:
        allowed_schemas = sorted({
            line.split(".", 1)[0]
            for line in re.findall(
                r"(?m)^([a-zA-Z_]\w*)\.[a-zA-Z_]\w*:",
                schema,
            )
        })

    first_error = None
    try:
        extracted = _extract_sql_statement(raw)
        _validate_sql_structure(extracted)
        _clean_and_validate_sql(extracted, allowed_schemas=allowed_schemas)
        return extracted, usage_first
    except Exception as error:
        first_error = error

    repair_messages = [
        {
            "role": "system",
            "content": (
                "Gere APENAS SQL PostgreSQL completo, válido e somente leitura. "
                "Prefira uma consulta SELECT direta; não use WITH/CTE. "
                "Se usar CTE, feche cada parêntese e escreva o SELECT principal após a CTE. "
                "Não inclua LIMIT dentro de uma CTE por engano. Não escreva explicações."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Pergunta: {question}\n"
                f"Catálogo disponível:\n{schema}\n"
                f"Contexto: {context}\n"
                f"SQL anterior incompleto/inválido:\n{raw[:500]}\n"
                f"Erro de validação: {str(first_error)[:300]}\n"
                "Reescreva a consulta completa em SQL PostgreSQL. "
                "A resposta deve terminar na consulta principal, não dentro de uma CTE."
            ),
        },
    ]
    repaired_raw, usage_second = _groq(
        repair_messages,
        max_tokens=650,
        temperature=0,
    )
    repaired_sql = _extract_sql_statement(repaired_raw)
    _validate_sql_structure(repaired_sql)
    _clean_and_validate_sql(repaired_sql, allowed_schemas=allowed_schemas)

    usage = {
        key: usage_first.get(key, 0) + usage_second.get(key, 0)
        for key in ("prompt_tokens", "completion_tokens", "total_tokens")
    }
    return repaired_sql, usage

def _generate_sql(question, schema, context, history, allowed_schemas=None):
    allowed_schemas = allowed_schemas or []
    system_prompt = f"""
Você gera SQL PostgreSQL para o InsightsAI. Responda APENAS com UMA consulta SELECT completa, sem markdown nem explicação. Evite WITH/CTE; prefira SELECT direto com JOINs e agregações.
Use somente tabelas/colunas do catálogo relevante abaixo e qualifique tabelas com schema.
A seleção é um recorte do catálogo completo, não uma restrição do banco. Se precisar
de outra tabela, use apenas nomes que constem no catálogo recebido; não invente nomes.
Somente leitura. Não use DDL/DML, comandos administrativos ou funções perigosas.
Para perguntas de vendedor/cliente, use respectivamente nota_fiscal.id_vendedor /
id_cliente e agrupe por ID + nome. O ID deve aparecer no SELECT e no GROUP BY.
Em qualquer ranking ou agrupamento por pessoa/empresa (cliente, vendedor, funcionário,
fornecedor), inclua o identificador primário no SELECT e no GROUP BY sempre que existir
no catálogo. Nunca consolide homônimos apenas pelo nome. Ao cruzar schemas, use as
chaves estrangeiras declaradas no catálogo; se não houver FK, só use vínculo lógico
quando as colunas e seus significados forem compatíveis e deixe isso claro.
Para fornecedor, inclua pessoa_juridica.id no SELECT e no GROUP BY, além da razão social.
Compare nomes com UPPER(TRIM(nome)). Nunca agrupe pessoas/empresas apenas pelo nome.
Para forma de pagamento, use nota_fiscal.id_forma_pagto = forma_pagamento.id,
forma_pagamento.descricao; conte notas com COUNT(DISTINCT nota_fiscal.id) e some
item_nota_fiscal.valor_venda_real para valor transacionado.
Para vendas: item_nota_fiscal liga à nota_fiscal por id_nota_fiscal; faturamento é
SUM(valor_venda_real). Conte notas com COUNT(DISTINCT nota_fiscal.id).
Para inadimplência, use financeiro.conta_receber (valor_original, valor_atual,
vencimento, data_recebimento, id_situacao, id_parcela), financeiro.situacao_titulo,
vendas.parcela e vendas.nota_fiscal. id_situacao=3 representa LIQUIDADA e
id_situacao=1 representa EM_ABERTO conforme diagnóstico do projeto. Atraso histórico
pago: id_situacao=3 AND data_recebimento > vencimento. Atraso atual: id_situacao=1,
vencimento < CURRENT_DATE e data_recebimento IS NULL. Não compare cr.id_situacao
com st.id em uma condição de atraso; o JOIN já relaciona essas chaves.
Quando a pergunta solicitar títulos com vencimento em um ano específico (ex.: 2025),
filtre vencimento >= DATE '2025-01-01' AND vencimento < DATE '2026-01-01',
exclua id_situacao=4 (CANCELADA) e apresente separadamente por UF: total não
cancelado, liquidados, liquidados após vencimento, em aberto ainda não vencidos,
em aberto vencidos atualmente e taxa atual de inadimplência. Para essa taxa use
(títulos em aberto vencidos atualmente / total de títulos não cancelados do recorte)
* 100; nomeie-a como taxa atual no recorte, não como atraso histórico. Não classifique
como inadimplente atualmente um título já liquidado, mesmo que tenha sido pago após
o vencimento. Inclua as colunas solicitadas mesmo quando o valor for zero, usando
COUNT(*) FILTER (WHERE ...) ou SUM(CASE WHEN ... THEN 1 ELSE 0 END).
Para saldo atual geral, apresente valor total em aberto (id_situacao=1), valor vencido
(id_situacao=1 AND vencimento < CURRENT_DATE AND data_recebimento IS NULL) e
quantidade de títulos vencidos, agrupando por situação quando solicitado.
Para análise por UF do cliente, use geral.vi_lista_pessoas (id, sigla) ligado ao
cliente da nota fiscal; agregue primeiro os títulos por pessoa/UF para evitar duplicação.
Para valores de contas a receber use valor_atual ou valor_original, nunca cr.valor.
Para análises geográficas, procure primeiro dimensões de cliente/localidade e
colunas explícitas de UF/sigla; quando houver coluna uf e coluna estado, prefira
a UF para comparar siglas como CE, SP e RJ. Não presuma que estado armazene siglas.
Para ranking por estado, relacione endereço/localidade à pessoa ou cliente conforme
as chaves e relacionamentos reais do catálogo.
REGRA OBRIGATÓRIA PARA PERCENTUAIS/PARTICIPAÇÃO:
Se a pergunta pedir participação de estado, vendedor, produto, categoria ou outra
dimensão no total, calcule primeiro o total geral sem filtrar a dimensão desejada.
Use uma CTE/subconsulta que agrupe todos os elementos; somente na consulta externa
filtre o elemento solicitado. Nunca filtre estado='CE' na mesma camada que calcula
SUM(SUM(valor)) OVER() como denominador, pois isso produz 100% artificial.
Diferencie participação no faturamento de taxa de inadimplência, conversão ou margem.
Respeite o período pedido pelo usuário. Se disser "neste período", use os filtros
do dashboard: {context}
A consulta precisa estar completa, com todos os JOINs, WHERE, GROUP BY e ORDER BY necessários. Nunca pare após definir uma CTE. Se usar WITH, feche todos os parênteses e escreva obrigatoriamente o SELECT principal depois das CTEs. Use agregações; evite SELECT *. LIMIT {MAX_ROWS}.
SCHEMAS PERMITIDOS (nomes reais; aliases como nf, pf, i NÃO são schemas):
{", ".join(allowed_schemas) if allowed_schemas else "nenhum"}
CATÁLOGO:
{schema}
""".strip()

    messages = [{"role": "system", "content": system_prompt}]
    for message in history[-2:]:
        if message.get("role") in ("user", "assistant"):
            messages.append({
                "role": message["role"],
                "content": str(message.get("content", ""))[:300],
            })
    messages.append({"role": "user", "content": question})
    return _groq(messages, max_tokens=700, temperature=0)


def _explain_result(question, sql, columns, rows):
    # Resultado curto: o banco já fez o trabalho pesado; só as linhas retornadas
    # são enviadas à IA para interpretação.
    result_json = json.dumps(rows, ensure_ascii=False, default=str)
    if len(result_json) > 30000:
        result_json = result_json[:30000] + "... (resultado truncado para interpretação)"

    messages = [
        {
            "role": "system",
            "content": (
                "Você é o analista executivo do InsightsAI. Responda em português "
                "brasileiro, de forma clara e objetiva. Baseie todos os números "
                "exclusivamente no resultado SQL. Não invente causas nem dados. "
                "Use R$, percentuais e tabelas quando forem úteis. Diferencie "
                "margem estimada de lucro contábil. Comissão de 2,5% é simulação. "
                "Se o resultado estiver vazio, informe que não foram encontrados registros. "
                "REGRA CRÍTICA: pessoa é identificada pelo ID, nunca apenas pelo nome. "
                "Nomes iguais com IDs diferentes devem ser apresentados separadamente. "
                "Não confunda quantidade de cadastros em pessoa_fisica com quantidade "
                "de vendedores vinculados a notas fiscais ou clientes vinculados a notas. "
                "Vendedor é identificado por nota_fiscal.id_vendedor; cliente por "
                "nota_fiscal.id_cliente; fornecedor de produto por produto.id_fornecedor. "
                "Sempre inclua os IDs de clientes, vendedores, funcionários e fornecedores "
                "no resultado quando essas chaves estiverem disponíveis; agrupe por ID e "
                "nome/razão social. Não elimine colunas de identificação ao resumir tabelas "
                "ou rankings. "
                "Uma mesma pessoa pode ter mais de uma função. Se houver homônimos, "
                "mostre o ID de cada um. Ausência de vendas vinculadas não prova que "
                "a pessoa não seja funcionária ou não ocupe o cargo de vendedor. "
                "Nunca exiba CPF ou data de nascimento em respostas comerciais."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Pergunta: {question}\nColunas: {columns}\n"
                f"Resultado SQL: {result_json}\n"
                "Interprete os dados e responda diretamente."
            ),
        },
    ]
    return _groq(messages, max_tokens=900, temperature=0.2)



def _extract_named_seller_count(question):
    """Extrai o nome em perguntas explícitas sobre quantidade de vendedores."""
    normalized = re.sub(r"\s+", " ", question.strip())
    pattern = re.compile(
        r"\bquant[oa]s?\s+vendedor(?:es|as)?\s+"
        r"(?:chamad[oa]s?|com\s+nome|de\s+nome)\s+"
        r"(.+?)(?:\s+existem\b|\s+há\b|\?|$)",
        re.IGNORECASE,
    )
    match = pattern.search(normalized)
    if not match:
        return None

    name = match.group(1).strip(" \t\r\n?.!,;:\"'")
    # Evita transformar o restante da frase em nome.
    name = re.sub(r"\s+", " ", name)
    return name or None




def _extract_top_sellers_year(question):
    """Reconhece pedidos de Top N vendedores em um ano."""
    q = _normalize_search_text(question)
    if "vendedor" not in q or not re.search(r"\b20\d{2}\b", q):
        return None
    asks_top = bool(re.search(
        r"\btop\s*(?:5|cinco)\b|\branking\b|\bmais\s+venderam\b|\bmaiores?\s+vendedores\b",
        q,
        re.I,
    ))
    if not asks_top:
        return None
    match = re.search(r"\b(20\d{2})\b", q)
    return int(match.group(1)) if match else None


def _top_sellers_year_query(year):
    """Top 5 vendedores por faturamento de itens no ano, agrupados por ID."""
    next_year = year + 1
    return f"""
SELECT
    pf.id AS id_vendedor,
    pf.nome AS vendedor,
    COUNT(DISTINCT nf.id) AS quantidade_notas,
    COALESCE(SUM(i.valor_venda_real), 0) AS faturamento
FROM vendas.nota_fiscal AS nf
JOIN geral.pessoa_fisica AS pf
  ON pf.id = nf.id_vendedor
JOIN vendas.item_nota_fiscal AS i
  ON i.id_nota_fiscal = nf.id
WHERE nf.data_venda >= DATE '{year}-01-01'
  AND nf.data_venda < DATE '{next_year}-01-01'
GROUP BY pf.id, pf.nome
ORDER BY faturamento DESC, quantidade_notas DESC, pf.nome, pf.id
LIMIT 5
""".strip()


def _answer_top_sellers_year(year, sql, allowed_schemas):
    executed_sql, columns, rows = _execute_read_only(
        sql, allowed_schemas=allowed_schemas
    )
    if not rows:
        answer = f"Não encontrei vendas vinculadas a vendedores em {year}."
    else:
        lines = [
            f"**Top 5 vendedores por faturamento em {year}**",
            "",
            "| Posição | ID | Vendedor | Notas fiscais | Faturamento |",
            "|---:|---:|---|---:|---:|",
        ]
        for pos, row in enumerate(rows, start=1):
            money = "R$ " + f"{Decimal(str(row['faturamento'] or 0)):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
            lines.append(
                f"| {pos} | {row['id_vendedor']} | {row['vendedor']} | "
                f"{int(row['quantidade_notas'] or 0):,} | {money} |"
            )
        lines.extend([
            "",
            "Critério: soma de `vendas.item_nota_fiscal.valor_venda_real`; "
            "cada vendedor é identificado pelo ID, evitando juntar homônimos.",
        ])
        answer = "\n".join(lines)
    return answer, executed_sql, {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }


def _extract_top_seller_year(question):
    """Reconhece perguntas diretas sobre o vendedor com maior faturamento em um ano."""
    q = re.sub(r"\s+", " ", question.strip().lower())
    patterns = [
        r"\bquem\s+(?:foi\s+)?(?:o\s+)?vendeu\s+mais\s+em\s+(20\d{2})\b",
        r"\bqual\s+(?:foi\s+)?(?:o\s+)?vendedor\s+(?:que\s+)?mais\s+vendeu\s+em\s+(20\d{2})\b",
        r"\bquem\s+teve\s+(?:o\s+)?maior\s+faturamento\s+em\s+(20\d{2})\b",
        r"\bqual\s+vendedor\s+teve\s+(?:o\s+)?maior\s+faturamento\s+em\s+(20\d{2})\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, q, flags=re.I)
        if match:
            return int(match.group(1))
    return None


def _top_seller_year_query(year):
    """Ranking por faturamento de itens, identificando cada vendedor pelo ID."""
    next_year = year + 1
    return f"""
        SELECT
            pf.id AS id_vendedor,
            pf.nome AS vendedor,
            COUNT(DISTINCT nf.id) AS quantidade_notas,
            COALESCE(SUM(i.valor_venda_real), 0) AS faturamento
        FROM vendas.nota_fiscal nf
        JOIN geral.pessoa_fisica pf
          ON pf.id = nf.id_vendedor
        JOIN vendas.item_nota_fiscal i
          ON i.id_nota_fiscal = nf.id
        WHERE nf.data_venda >= DATE '{year}-01-01'
          AND nf.data_venda < DATE '{next_year}-01-01'
        GROUP BY pf.id, pf.nome
        ORDER BY faturamento DESC
        LIMIT 1
    """.strip()


def _answer_top_seller_year(year, sql, allowed_schemas):
    executed_sql, columns, rows = _execute_read_only(
        sql,
        allowed_schemas=allowed_schemas,
    )
    if not rows:
        answer = f"Não encontrei vendas vinculadas a vendedores em {year}."
    else:
        row = rows[0]
        answer = (
            f"**Maior faturamento em {year}: {row['vendedor']}** "
            f"(ID {row['id_vendedor']}).\\n\\n"
            f"Faturamento: **R$ {row['faturamento']:,.2f}**; "
            f"notas fiscais: **{row['quantidade_notas']:,}**."
        )
    return answer, executed_sql, {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }

def _identity_query_for_named_sellers(name):
    """Consulta determinística: só conta IDs com notas como vendedor."""
    safe_name = name.replace("'", "''")
    return f"""
        SELECT
            pf.id AS id_pessoa,
            pf.nome,
            COUNT(DISTINCT nf.id) AS total_notas
        FROM geral.pessoa_fisica pf
        JOIN vendas.nota_fiscal nf
          ON nf.id_vendedor = pf.id
        WHERE UPPER(TRIM(pf.nome)) = UPPER(TRIM('{safe_name}'))
        GROUP BY pf.id, pf.nome
        HAVING COUNT(DISTINCT nf.id) > 0
        ORDER BY pf.id
    """.strip()


def _normalize_name_equalities(sql):
    """
    Normaliza comparações simples de igualdade em colunas .nome.
    Ex.: pf.nome = 'X' -> UPPER(TRIM(pf.nome)) = UPPER(TRIM('X')).
    """
    pattern = re.compile(
        r"(?<![\w.])([a-zA-Z_]\w*)\.nome\s*=\s*('(?:''|[^'])*')",
        re.IGNORECASE,
    )
    return pattern.sub(
        lambda m: (
            f"UPPER(TRIM({m.group(1)}.nome)) = "
            f"UPPER(TRIM({m.group(2)}))"
        ),
        sql,
    )


def _answer_named_seller_count(name, sql):
    """Executa a consulta determinística e responde sem depender da IA."""
    executed_sql, columns, rows = _execute_read_only(sql)
    count = len(rows)

    if count == 0:
        answer = (
            f"Não encontrei vendedores com o nome **{name}**. "
            "A contagem considera somente pessoas com pelo menos uma nota fiscal "
            "vinculada a `nota_fiscal.id_vendedor`."
        )
    else:
        lines = [
            f"Encontrei **{count} vendedor(es)** com o nome **{name}** "
            "e vendas registradas:"
        ]
        for row in rows:
            lines.append(
                f"- **{row['nome']}** — ID **{row['id_pessoa']}** "
                f"({row['total_notas']:,} notas fiscais)"
            )
        lines.append(
            "\nA contagem considera IDs distintos com notas como vendedor, "
            "não todos os cadastros de pessoas físicas com esse nome."
        )
        answer = "\n".join(lines)

    no_tokens = {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }
    return answer, executed_sql, no_tokens



def _catalog_for_sql_tables(full_schema, sql, fallback_schema):
    """Monta catálogo de reparo com as colunas reais das tabelas citadas no SQL."""
    referenced = {
        f"{schema}.{table}"
        for schema, table in re.findall(
            r"\b(?:FROM|JOIN)\s+([a-zA-Z_]\w*)\.([a-zA-Z_]\w*)",
            sql,
            flags=re.I,
        )
    }

    table_lines = {}
    relationship_lines = []
    in_relationships = False

    for line in full_schema.splitlines():
        stripped = line.strip()
        if stripped.startswith("RELACIONAMENTOS"):
            in_relationships = True
            continue
        if in_relationships:
            if stripped:
                relationship_lines.append(stripped)
        elif re.match(r"^[a-zA-Z_]\w*\.[a-zA-Z_]\w*:", stripped):
            name = stripped.split(":", 1)[0].strip()
            table_lines[name] = stripped

    selected = [table_lines[name] for name in sorted(referenced) if name in table_lines]
    if not selected:
        selected = fallback_schema.splitlines()

    selected_names = {
        line.split(":", 1)[0].strip()
        for line in selected
        if ":" in line
    }
    relevant_fks = []
    for rel in relationship_lines:
        left, _, right = rel.partition("->")
        left_table = ".".join(left.split(".")[:2])
        right_table = ".".join(right.strip().split(".")[:2])
        if left_table in selected_names or right_table in selected_names:
            relevant_fks.append(rel)

    result = "CATÁLOGO EXATO DAS TABELAS USADAS NA CONSULTA:\n" + "\n".join(selected)
    if relevant_fks:
        result += "\nRELACIONAMENTOS DECLARADOS:\n" + "\n".join(relevant_fks[:40])
    return result[:14000]



def _repair_scalar_aggregate_grouping(sql, database_error):
    """
    Corrige um caso PostgreSQL específico e seguro:
    SELECT com agregação externa + CROSS JOIN de subconsulta escalar
    agregada, quando a coluna escalar é usada diretamente no SELECT.
    MAX() preserva o único valor produzido pela subconsulta e satisfaz
    a regra de agrupamento do PostgreSQL.
    """
    error_text = str(database_error).lower()
    grouping_error = (
        "groupingerror" in error_text
        or "must appear in the group by clause" in error_text
        or "must appear in the GROUP BY clause".lower() in error_text
        or "column" in error_text and "group by" in error_text
    )
    if not grouping_error:
        return None

    normalized = re.sub(r"\s+", " ", sql)
    # Identifica alias de uma subconsulta escalar que calcula SUM(...).
    scalar_aliases = re.findall(
        r"\b(?:cross\s+join|join)\s*\(\s*select\b"
        r"(?:(?!\)\s+[a-z_]\w*).)*?\bsum\s*\(",
        normalized,
        flags=re.I,
    )
    if not scalar_aliases:
        return None

    alias_matches = re.findall(
        r"\)\s*(?:as\s+)?([a-z_]\w*)\s+"
        r"(?:where\b|join\b|cross\s+join\b|group\s+by\b|order\s+by\b|limit\b|$)",
        normalized,
        flags=re.I,
    )
    # Fallback: alias imediatamente após a subconsulta, conforme SQL comum:
    # CROSS JOIN (SELECT ...) AS tot WHERE ...
    if not alias_matches:
        alias_matches = re.findall(
            r"\)\s*(?:as\s+)?([a-z_]\w*)\s+where\b",
            normalized,
            flags=re.I,
        )

    if not alias_matches:
        return None

    alias = alias_matches[-1]
    if not re.search(r"\b(sum|count|avg|min|max)\s*\(", normalized, re.I):
        return None
    if re.search(r"\bgroup\s+by\b", normalized, re.I):
        return None

    # Apenas agrega a coluna escalar no denominador. Não altera a soma do numerador.
    pattern = rf"\bNULLIF\s*\(\s*{re.escape(alias)}\.([a-z_]\w*)\s*,\s*0\s*\)"
    if not re.search(pattern, sql, re.I):
        return None

    fixed = re.sub(
        pattern,
        lambda m: f"NULLIF(MAX({alias}.{m.group(1)}), 0)",
        sql,
        count=1,
        flags=re.I,
    )
    return fixed if fixed != sql else None

def _repair_sql_after_database_error(
    question,
    failed_sql,
    database_error,
    full_schema,
    fallback_schema,
    context,
    allowed_schemas,
):
    """
    Corrige uma consulta rejeitada pelo PostgreSQL usando o erro real e as
    colunas existentes nas tabelas citadas. Faz uma única nova tentativa.
    """
    exact_catalog = _catalog_for_sql_tables(
        full_schema,
        failed_sql,
        fallback_schema,
    )

    messages = [
        {
            "role": "system",
            "content": (
                "Você é especialista em PostgreSQL. Gere APENAS uma consulta SELECT "
                "completa, somente leitura. O SQL anterior falhou no PostgreSQL. "
                "Corrija usando EXCLUSIVAMENTE tabelas e colunas presentes no catálogo "
                "exato abaixo. Não reutilize colunas que o erro informou que não existem. "
                "Não invente nomes de colunas, tabelas ou relacionamentos. "
                "Para financeiro.conta_receber, use valor_atual ou valor_original; "
                "não use coluna valor. Para atraso pago, compare data_recebimento > vencimento "
                "somente em títulos liquidados. Para vendas, use nota_fiscal.id_forma_pagto "
                "ligada a vendas.forma_pagamento.id. Inclua IDs de pessoas/empresas no SELECT "
                "e GROUP BY sempre que existirem. "
                "Se o catálogo não permitir responder, retorne SELECT NULL AS "
                "diagnostico WHERE FALSE."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Pergunta original: {question}\n"
                f"Erro real do PostgreSQL: {str(database_error)[:900]}\n"
                f"SQL que falhou:\n{failed_sql[:1800]}\n"
                f"Contexto do período: {context[:1000]}\n"
                f"{exact_catalog}\n"
                "Se houver agregação no SELECT externo e uma coluna vier de CROSS JOIN (SELECT SUM(...) ...), use MAX(alias.coluna) ou inclua a coluna no GROUP BY. Como a subconsulta é escalar, MAX preserva o valor. Reescreva a consulta completa e use apenas as colunas listadas."
            ),
        },
    ]

    repaired_raw, usage = _groq(messages, max_tokens=700, temperature=0)
    repaired_sql = _extract_sql_statement(repaired_raw)
    _validate_sql_structure(repaired_sql)
    _clean_and_validate_sql(repaired_sql, allowed_schemas=allowed_schemas)
    return repaired_sql, usage



def _is_catalog_inventory_question(question):
    """Identifica pedidos de inventário de schemas, tabelas e áreas do banco."""
    q = _normalize_search_text(question)
    asks_catalog = any(term in q for term in (
        "schema", "schemas", "estrutura do banco", "estrutura do banco de dados",
        "tabelas do banco", "todas as tabelas", "areas de negocio",
        "areas de negocio existentes", "catalogo do banco",
    ))
    asks_listing = any(term in q for term in (
        "liste", "listar", "listagem", "levantamento", "relacao",
        "relacione", "mostre", "quais", "todos", "todas",
    ))
    return asks_catalog and asks_listing


def _answer_catalog_inventory(full_schema):
    """Responde inventário diretamente do catálogo já consultado no PostgreSQL."""
    inventory = {}
    for line in full_schema.splitlines():
        match = re.match(r"^([a-zA-Z_]\w*)\.([a-zA-Z_]\w*):", line.strip())
        if match:
            schema_name, table_name = match.groups()
            inventory.setdefault(schema_name, []).append(table_name)

    if not inventory:
        answer = "Não encontrei schemas ou tabelas de negócio acessíveis à conexão."
    else:
        lines = ["**Inventário dos schemas de negócio acessíveis no PostgreSQL**", ""]
        total_tables = 0
        for schema_name in sorted(inventory):
            tables = sorted(set(inventory[schema_name]))
            total_tables += len(tables)
            lines.append(f"**Schema `{schema_name}` — {len(tables)} tabela(s)/view(s)**")
            lines.extend(f"- `{table}`" for table in tables)
            lines.append("")
        lines.append(
            f"**Total: {len(inventory)} schemas e {total_tables} tabelas/views.**"
        )
        lines.append(
            "\n*Observação: schemas internos do PostgreSQL, como "
            "`information_schema` e `pg_catalog`, não são listados como áreas de negócio.*"
        )
        answer = "\n".join(lines)

    sql_display = (
        "-- Levantamento determinístico do catálogo PostgreSQL.\n"
        "-- _get_schema() consulta information_schema.columns,\n"
        "-- information_schema.tables e information_schema.table_constraints.\n"
        "-- Schemas internos são excluídos; não há SQL gerado pela IA nesta pergunta."
    )
    no_tokens = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    return answer, sql_display, no_tokens





def _is_catalog_fk_question(question):
    """Prioriza pedidos explícitos de chaves estrangeiras sobre inventário."""
    q = _normalize_search_text(question)
    return any(term in q for term in (
        "chave estrangeira", "chaves estrangeiras", "foreign key",
        "constraints do tipo", "constraints foreign key",
    ))


def _answer_catalog_foreign_keys(full_schema):
    """Consulta FKs declaradas nos cinco schemas em transação READ ONLY."""
    sql = """SELECT
    tc.table_schema AS schema_origem,
    tc.table_name AS tabela_origem,
    kcu.column_name AS coluna_origem,
    ccu.table_schema AS schema_destino,
    ccu.table_name AS tabela_destino,
    ccu.column_name AS coluna_destino
FROM information_schema.table_constraints tc
JOIN information_schema.key_column_usage kcu
  ON tc.constraint_name = kcu.constraint_name
 AND tc.constraint_schema = kcu.constraint_schema
 AND tc.table_name = kcu.table_name
JOIN information_schema.constraint_column_usage ccu
  ON ccu.constraint_name = tc.constraint_name
 AND ccu.constraint_schema = tc.constraint_schema
WHERE tc.constraint_type = 'FOREIGN KEY'
  AND tc.table_schema IN ('dw', 'financeiro', 'geral', 'rh', 'vendas')
ORDER BY tc.table_schema, tc.table_name, kcu.ordinal_position"""

    if engine is None:
        raise RuntimeError("Conexão PostgreSQL indisponível. Verifique conexao.py.")

    # information_schema é metadado do sistema; a consulta é executada em
    # transação READ ONLY, sem passar pelo validador que limita schemas de negócio.
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            connection.execute(text("SET LOCAL statement_timeout = '15000ms'"))
            result = connection.execute(text(sql)).mappings().all()
            transaction.rollback()
        except Exception:
            transaction.rollback()
            raise

    if result:
        lines = [
            "**Chaves estrangeiras declaradas no PostgreSQL**", "",
            "| Schema origem | Tabela origem | Coluna origem | Schema destino | Tabela destino | Coluna destino |",
            "|---|---|---|---|---|---|",
        ]
        for row in result:
            lines.append(
                "| `{schema_origem}` | `{tabela_origem}` | `{coluna_origem}` | "
                "`{schema_destino}` | `{tabela_destino}` | `{coluna_destino}` |".format(**row)
            )
    else:
        lines = ["**Nenhuma chave estrangeira declarada foi encontrada nos cinco schemas consultados.**"]

    known_tables = []
    for raw_line in full_schema.splitlines():
        match = re.match(r"^([a-zA-Z_]\w*)\.([a-zA-Z_]\w*):", raw_line.strip())
        if match and match.group(1) in {"dw", "financeiro", "geral", "rh", "vendas"}:
            known_tables.append(f"{match.group(1)}.{match.group(2)}")
    fk_tables = {f"{r['schema_origem']}.{r['tabela_origem']}" for r in result}
    no_fk = sorted(set(known_tables) - fk_tables)
    lines.extend(["", f"**Objetos sem chave estrangeira de saída declarada: {len(no_fk)} de {len(set(known_tables))}.**"])
    if no_fk:
        lines.extend(f"- `{name}`" for name in no_fk)
    lines.append("\n*Views e tabelas sem FK declarada podem ainda ter relacionamentos lógicos; eles não foram inferidos aqui.*")
    return "\n".join(lines), sql, _zero_usage()

def _is_catalog_detail_question(question):
    """Detecta perguntas sobre metadados: colunas, tipos e relacionamentos."""
    q = _normalize_search_text(question)
    metadata_terms = (
        "coluna", "colunas", "campo", "campos", "tipo de dado", "tipos de dados",
        "estrutura da tabela", "estrutura de tabela", "chave estrangeira",
        "chaves estrangeiras", "relacionamento", "relacionamentos",
        "quais tabelas possuem", "em quais tabelas", "nullable", "nulo", "nulos",
    )
    return any(term in q for term in metadata_terms)


def _answer_catalog_detail(question, full_schema):
    """Responde metadados diretamente do catálogo carregado, sem chamar a Groq."""
    q = _normalize_search_text(question)
    table_catalog = {}
    relationships = []
    in_relationships = False

    for raw_line in full_schema.splitlines():
        line = raw_line.strip()
        if line.startswith("RELACIONAMENTOS"):
            in_relationships = True
            continue
        if not line:
            continue
        if in_relationships:
            relationships.append(line)
            continue
        match = re.match(r"^([a-zA-Z_]\w*)\.([a-zA-Z_]\w*):\s*(.*)$", line)
        if match:
            schema_name, table_name, raw_columns = match.groups()
            columns = []
            for item in raw_columns.split(","):
                col = re.match(r"^\s*([a-zA-Z_]\w*)\s*\((.*?)\)\s*$", item)
                if col:
                    columns.append((col.group(1), col.group(2)))
            table_catalog[f"{schema_name}.{table_name}".lower()] = columns

    if not table_catalog:
        return "Não consegui recuperar a lista de tabelas e colunas do catálogo PostgreSQL.", "-- Consulta interna ao catálogo via _get_schema(); sem SQL gerado pela IA.", _zero_usage()

    # Detecta o nome da tabela pelo nome qualificado ou pelo nome simples exato.
    mentioned = []
    for qualified in table_catalog:
        schema_name, table_name = qualified.split(".", 1)
        if re.search(rf"(?<![\w]){re.escape(qualified)}(?![\w])", q):
            mentioned.append(qualified)
        elif re.search(rf"(?<![\w.]){re.escape(table_name)}(?![\w])", q):
            mentioned.append(qualified)
    mentioned = sorted(set(mentioned), key=lambda x: (x.count("."), x))

    # Pesquisa de uma coluna em todo o banco, quando a pergunta pede onde ela existe.
    if not mentioned:
        col_match = re.search(r"(?:coluna|campo)\s+[\"'`]?([a-z_][a-z0-9_]*)", q)
        if col_match:
            wanted = col_match.group(1)
            found = []
            for table, cols in table_catalog.items():
                for name, dtype in cols:
                    if name.lower() == wanted:
                        found.append((table, name, dtype))
            if found:
                lines = [f"**Tabelas que possuem a coluna `{wanted}`**", "", "| Tabela | Coluna | Tipo / nulabilidade |", "|---|---|---|"]
                lines.extend(f"| `{t}` | `{name}` | {dtype} |" for t, name, dtype in found)
                return "\n".join(lines), "-- Metadados obtidos por _get_schema() via information_schema.columns; sem SQL gerado pela IA.", _zero_usage()

    if not mentioned:
        return (
            "Identifiquei uma pergunta sobre a estrutura do banco, mas não consegui determinar a tabela. "
            "Informe o nome no formato `schema.tabela` para eu listar suas colunas e tipos.",
            "-- Metadados obtidos por _get_schema(); nenhuma consulta SQL de negócio foi executada.",
            _zero_usage(),
        )

    asks_relationships = any(term in q for term in ("relacionamento", "relacionamentos", "chave estrangeira", "chaves estrangeiras", "se relaciona", "ligada", "ligado"))
    output = []
    for table in mentioned:
        cols = table_catalog[table]
        schema_name, table_name = table.split(".", 1)
        output.extend([f"**Estrutura de `{table}`**", "", "| # | Coluna | Tipo de dado | Nulabilidade |", "|---:|---|---|---|"])
        for idx, (name, dtype) in enumerate(cols, 1):
            nullable = "Aceita NULL" if " NULL" in dtype and "NOT NULL" not in dtype else "NOT NULL"
            clean_type = dtype.replace(" NOT NULL", "").replace(" NULL", "")
            output.append(f"| {idx} | `{name}` | {clean_type} | {nullable} |")
        if asks_relationships:
            related = [r for r in relationships if r.lower().startswith(table + ".") or f"-> {table}." in r.lower()]
            output.extend(["", "**Relacionamentos declarados por chave estrangeira**"])
            output.extend([f"- `{r}`" for r in related] if related else ["- Não há chave estrangeira declarada envolvendo esta tabela no catálogo."])
        output.append("")

    if not asks_relationships and len(mentioned) == 1:
        output.append("**Observação:** os tipos e a nulabilidade vêm dos metadados do PostgreSQL. A ausência de uma chave estrangeira declarada não prova que não exista relacionamento lógico entre tabelas.")
    return "\n".join(output).strip(), "-- Metadados consultados por _get_schema() via information_schema.columns e information_schema.table_constraints.\n-- Nenhum SQL de negócio foi gerado pela IA.", _zero_usage()

def _extract_year_bounds(question):
    """Extrai intervalo explícito de anos; retorna (ano_inicial, ano_final) ou None."""
    q = _normalize_search_text(question)
    m = re.search(r"(?:entre\s+)?(20\d{2})\s+(?:e|a|ate)\s+(20\d{2})", q)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return (min(a, b), max(a, b))
    years = re.findall(r"\b(20\d{2})\b", q)
    if len(years) == 1:
        y = int(years[0])
        return (y, y)
    return None


def _zero_usage():
    return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}



def _is_key_integrity_audit_question(question):
    """Detecta auditorias de integridade/duplicidade de chaves em tabelas."""
    q = _normalize_search_text(question)
    asks_integrity = any(term in q for term in (
        "integridade", "duplicidade", "duplicidades", "ids duplicados",
        "identificadores duplicados", "valores nulos nos identificadores",
        "auditoria de chaves", "chaves das tabelas",
    ))
    mentions_target = any(term in q for term in (
        "nota_fiscal", "item_nota_fiscal", "notas fiscais", "itens da nota",
    ))
    asks_metrics = any(term in q for term in (
        "total de registros", "ids distintos", "ids duplicados",
        "valores nulos", "quantidade de ids", "chaves",
    ))
    return asks_integrity and mentions_target and asks_metrics


def _answer_key_integrity_audit(allowed_schemas):
    """Audita IDs primários e a FK dos itens; somente SELECT, sem Groq."""
    sql = """
SELECT
    'vendas.nota_fiscal' AS tabela,
    'id' AS campo,
    COUNT(*)::bigint AS total_registros,
    COUNT(DISTINCT id)::bigint AS valores_distintos,
    (COUNT(id) - COUNT(DISTINCT id))::bigint AS duplicidades,
    COUNT(*) FILTER (WHERE id IS NULL)::bigint AS valores_nulos
FROM vendas.nota_fiscal
UNION ALL
SELECT
    'vendas.item_nota_fiscal',
    'id',
    COUNT(*)::bigint,
    COUNT(DISTINCT id)::bigint,
    (COUNT(id) - COUNT(DISTINCT id))::bigint,
    COUNT(*) FILTER (WHERE id IS NULL)::bigint
FROM vendas.item_nota_fiscal
UNION ALL
SELECT
    'vendas.item_nota_fiscal',
    'id_nota_fiscal (FK)',
    COUNT(*)::bigint,
    COUNT(DISTINCT id_nota_fiscal)::bigint,
    NULL::bigint,
    COUNT(*) FILTER (WHERE id_nota_fiscal IS NULL)::bigint
FROM vendas.item_nota_fiscal
ORDER BY tabela, campo
""".strip()
    executed, columns, rows = _execute_read_only(sql, allowed_schemas=allowed_schemas)
    lines = [
        "**Auditoria de integridade das chaves — PostgreSQL**", "",
        "| Tabela | Campo | Registros | Valores distintos | Duplicidades | Nulos |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for row in rows:
        duplicates = (
            "Não aplicável (FK pode se repetir)"
            if row["duplicidades"] is None
            else f"{int(row['duplicidades']):,}".replace(",", ".")
        )
        lines.append(
            f"| `{row['tabela']}` | `{row['campo']}` | "
            f"{int(row['total_registros']):,}".replace(",", ".") + " | "
            f"{int(row['valores_distintos']):,}".replace(",", ".") + " | "
            f"{duplicates} | {int(row['valores_nulos']):,}".replace(",", ".") + " |"
        )
    pk_rows = [row for row in rows if row["campo"] == "id"]
    duplicate_total = sum(int(row["duplicidades"] or 0) for row in pk_rows)
    null_total = sum(int(row["valores_nulos"] or 0) for row in rows)
    lines.extend([
        "", "**Conclusão**",
        "- Os identificadores `id` das duas tabelas não apresentam duplicidades."
        if duplicate_total == 0 else
        f"- Foram encontradas {duplicate_total:,} duplicidades nos IDs primários.".replace(",", "."),
        "- Não foram encontrados valores nulos nos campos auditados."
        if null_total == 0 else
        f"- Foram encontrados {null_total:,} valores nulos.".replace(",", "."),
        "- `id_nota_fiscal` é uma chave estrangeira: sua repetição é normal, pois uma nota pode conter vários itens.",
        "- A unicidade observada nos dados não substitui a confirmação de PRIMARY KEY/UNIQUE nas constraints.",
    ])
    return "\n".join(lines), executed, _zero_usage()


def _is_historical_sales_summary_question(question):
    """Reconhece a auditoria histórica básica de faturamento transacional."""
    q = _normalize_search_text(question)
    sales_terms = any(term in q for term in ("faturamento historico", "faturamento total", "vendas historicas"))
    asks_period = any(term in q for term in ("por ano", "anual", "primeira", "ultima", "historico"))
    asks_counts = any(term in q for term in ("notas fiscais", "itens vendidos", "quantidade de notas"))
    return sales_terms and asks_period and asks_counts


def _format_brl(value):
    number = Decimal(str(value or 0)).quantize(Decimal("0.01"))
    return "R$ " + f"{number:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")



def _is_historical_sales_audit_question(question):
    """Reconhece pedidos explícitos de auditoria independente das vendas."""
    q = _normalize_search_text(question)
    asks_audit = any(term in q for term in (
        "auditoria", "audite", "auditoria independente", "recalcule",
        "duplicando", "inflando", "notas sem itens", "sem itens",
        "count(*)", "count(id)",
    ))
    asks_sales = any(term in q for term in (
        "faturamento", "vendas", "nota fiscal", "notas fiscais",
        "itens vendidos", "item_nota_fiscal",
    ))
    return asks_audit and asks_sales


def _answer_historical_sales_audit(allowed_schemas):
    """
    Auditoria independente com duas consultas SELECT separadas:
    1) totais calculados diretamente em cada tabela, sem JOIN;
    2) totais anuais com LEFT JOIN para reconciliação.
    Ambas rodam na mesma transação READ ONLY, encerrada com ROLLBACK.
    """
    totals_sql = """SELECT
    (SELECT COUNT(*) FROM vendas.nota_fiscal) AS notas_fiscais_diretas,
    (SELECT COUNT(*) FROM vendas.item_nota_fiscal) AS itens_diretos,
    (SELECT COALESCE(SUM(valor_venda_real), 0)
       FROM vendas.item_nota_fiscal) AS faturamento_direto,
    (SELECT COUNT(*)
       FROM vendas.nota_fiscal
      WHERE NOT EXISTS (
          SELECT 1
            FROM vendas.item_nota_fiscal
           WHERE vendas.item_nota_fiscal.id_nota_fiscal = vendas.nota_fiscal.id
      )) AS notas_sem_itens,
    (SELECT COUNT(*)
       FROM vendas.item_nota_fiscal
      WHERE NOT EXISTS (
          SELECT 1
            FROM vendas.nota_fiscal
           WHERE vendas.nota_fiscal.id = vendas.item_nota_fiscal.id_nota_fiscal
      )) AS itens_sem_nota,
    (SELECT MIN(data_venda) FROM vendas.nota_fiscal) AS primeira_venda,
    (SELECT MAX(data_venda) FROM vendas.nota_fiscal) AS ultima_venda"""

    annual_sql = """SELECT
    EXTRACT(YEAR FROM vendas.nota_fiscal.data_venda)::integer AS ano,
    COUNT(DISTINCT vendas.nota_fiscal.id) AS notas_distintas,
    COUNT(vendas.item_nota_fiscal.id_nota_fiscal) AS itens_no_join,
    COALESCE(SUM(vendas.item_nota_fiscal.valor_venda_real), 0) AS faturamento_no_join
FROM vendas.nota_fiscal
LEFT JOIN vendas.item_nota_fiscal
  ON vendas.item_nota_fiscal.id_nota_fiscal = vendas.nota_fiscal.id
GROUP BY EXTRACT(YEAR FROM vendas.nota_fiscal.data_venda)
ORDER BY ano NULLS LAST"""

    if engine is None:
        raise RuntimeError("Conexão PostgreSQL indisponível. Verifique conexao.py.")

    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            connection.execute(text("SET LOCAL statement_timeout = '15000ms'"))
            totals_row = connection.execute(text(totals_sql)).mappings().one()
            annual_rows = connection.execute(text(annual_sql)).mappings().all()
            transaction.rollback()
        except Exception:
            transaction.rollback()
            raise

    direct_invoices = int(totals_row["notas_fiscais_diretas"] or 0)
    direct_items = int(totals_row["itens_diretos"] or 0)
    direct_revenue = Decimal(str(totals_row["faturamento_direto"] or 0))
    annual_items = sum(int(row["itens_no_join"] or 0) for row in annual_rows)
    annual_revenue = sum(
        (Decimal(str(row["faturamento_no_join"] or 0)) for row in annual_rows),
        Decimal("0"),
    )
    annual_invoices = sum(int(row["notas_distintas"] or 0) for row in annual_rows)
    no_item_invoices = int(totals_row["notas_sem_itens"] or 0)
    orphan_items = int(totals_row["itens_sem_nota"] or 0)

    item_count_ok = direct_items == annual_items
    revenue_ok = direct_revenue == annual_revenue
    invoice_count_ok = direct_invoices == annual_invoices
    no_orphans = orphan_items == 0

    def fmt_int(value):
        return f"{int(value):,}".replace(",", ".")

    lines = [
        "**Auditoria independente do faturamento — PostgreSQL**",
        "",
        "**Totais calculados diretamente, sem JOIN**",
        "",
        f"- Notas fiscais: **{fmt_int(direct_invoices)}**",
        f"- Linhas de itens: **{fmt_int(direct_items)}**",
        f"- Faturamento somado diretamente na tabela de itens: **{_format_brl(direct_revenue)}**",
        f"- Notas fiscais sem itens: **{fmt_int(no_item_invoices)}**",
        f"- Itens sem nota fiscal correspondente: **{fmt_int(orphan_items)}**",
        f"- Primeira venda: **{totals_row['primeira_venda']}**",
        f"- Última venda: **{totals_row['ultima_venda']}**",
        "",
        "**Reconciliação com a consulta anual usando LEFT JOIN**",
        "",
        "| Ano | Notas distintas | Linhas de itens no JOIN | Faturamento no JOIN |",
        "|---:|---:|---:|---:|",
    ]
    for row in annual_rows:
        year = row["ano"] if row["ano"] is not None else "Sem data"
        lines.append(
            f"| {year} | {fmt_int(row['notas_distintas'])} | "
            f"{fmt_int(row['itens_no_join'])} | {_format_brl(row['faturamento_no_join'])} |"
        )

    lines.extend([
        "",
        "**Conferências**",
        f"- Notas diretas versus soma anual: **{fmt_int(direct_invoices)} vs. {fmt_int(annual_invoices)}** — "
        f"{'CONFERE' if invoice_count_ok else 'DIVERGÊNCIA'}.",
        f"- Itens diretos versus linhas do JOIN: **{fmt_int(direct_items)} vs. {fmt_int(annual_items)}** — "
        f"{'CONFERE' if item_count_ok else 'DIVERGÊNCIA'}.",
        f"- Faturamento direto versus soma anual: **{_format_brl(direct_revenue)} vs. {_format_brl(annual_revenue)}** — "
        f"{'CONFERE' if revenue_ok else 'DIVERGÊNCIA'}.",
        f"- Itens sem nota correspondente: **{fmt_int(orphan_items)}** — "
        f"{'nenhum órfão encontrado' if no_orphans else 'há itens órfãos; eles não entram no JOIN anual'}.",
        "",
        "**Interpretação técnica**",
        "- A contagem direta de itens usa `COUNT(*)` na própria `vendas.item_nota_fiscal`, portanto cada linha é contada uma vez.",
        "- Na consulta anual, `COUNT(vendas.item_nota_fiscal.id_nota_fiscal)` conta somente linhas efetivamente relacionadas; não conta a linha vazia criada pelo LEFT JOIN para nota sem item.",
        "- O faturamento direto é somado sem JOIN. A soma anual é calculada após relacionar cada item à sua nota.",
        "- Notas sem itens não aumentam a contagem de itens nem o faturamento. Itens sem nota, se existirem, aparecem no total direto, mas não na análise anual.",
        "- Como `vendas.nota_fiscal.id` identifica a nota, cada item se relaciona a no máximo uma nota por essa chave; a conferência dos totais diretos com o JOIN detecta divergências de cobertura ou agregação.",
    ])

    if invoice_count_ok and item_count_ok and revenue_ok and no_orphans:
        lines.extend(["", "**Resultado da auditoria:** os totais diretos e os totais anuais reconciliam; não foi identificada inflação nos valores pelo JOIN testado."])
    else:
        lines.extend(["", "**Resultado da auditoria:** há divergência que precisa ser investigada. Não considere o indicador homologado."])

    combined_sql = (
        "-- CONSULTA 1: totais independentes, sem JOIN\n"
        + totals_sql
        + ";\n\n-- CONSULTA 2: reconciliação anual com LEFT JOIN\n"
        + annual_sql
        + ";"
    )
    return "\n".join(lines), combined_sql, _zero_usage()


def _answer_historical_sales_summary(allowed_schemas):
    """Calcula faturamento por ano diretamente no PostgreSQL, sem Groq."""
    # Sem aliases curtos: alguns validadores simplificados podem confundir
    # identificadores como nf.coluna com referências schema.tabela.
    sql_query = """SELECT
    EXTRACT(YEAR FROM vendas.nota_fiscal.data_venda)::integer AS ano,
    COUNT(DISTINCT vendas.nota_fiscal.id) AS notas_fiscais,
    COUNT(vendas.item_nota_fiscal.id_nota_fiscal) AS itens_vendidos,
    COALESCE(SUM(vendas.item_nota_fiscal.valor_venda_real), 0) AS faturamento,
    MIN(vendas.nota_fiscal.data_venda) AS primeira_venda,
    MAX(vendas.nota_fiscal.data_venda) AS ultima_venda
FROM vendas.nota_fiscal
LEFT JOIN vendas.item_nota_fiscal
  ON vendas.item_nota_fiscal.id_nota_fiscal = vendas.nota_fiscal.id
GROUP BY EXTRACT(YEAR FROM vendas.nota_fiscal.data_venda)
ORDER BY ano NULLS LAST"""
    executed_sql, columns, rows = _execute_read_only(
        sql_query, allowed_schemas=allowed_schemas
    )
    if not rows:
        return (
            "Não foram encontrados registros de notas fiscais para calcular o faturamento histórico.",
            executed_sql, _zero_usage()
        )

    annual = [row for row in rows if row.get("ano") is not None]
    unknown_date = next((row for row in rows if row.get("ano") is None), None)
    total_invoices = sum(int(row.get("notas_fiscais") or 0) for row in rows)
    total_items = sum(int(row.get("itens_vendidos") or 0) for row in rows)
    total_revenue = sum((Decimal(str(row.get("faturamento") or 0)) for row in rows), Decimal("0"))
    first_date = min((str(row["primeira_venda"]) for row in rows if row.get("primeira_venda") is not None), default=None)
    last_date = max((str(row["ultima_venda"]) for row in rows if row.get("ultima_venda") is not None), default=None)

    lines = [
        "**Faturamento histórico — dados transacionais do PostgreSQL**",
        "",
        f"- **Faturamento total:** {_format_brl(total_revenue)}",
        f"- **Notas fiscais distintas:** {total_invoices:,}".replace(",", "."),
        f"- **Itens vendidos:** {total_items:,}".replace(",", "."),
        f"- **Primeira data de venda:** {first_date if first_date is not None else 'Não disponível'}",
        f"- **Última data de venda:** {last_date if last_date is not None else 'Não disponível'}",
        "",
        "**Faturamento por ano**",
        "",
        "| Ano | Notas distintas | Itens | Faturamento |",
        "|---:|---:|---:|---:|",
    ]
    for row in annual:
        lines.append(
            f"| {int(row['ano'])} | {int(row['notas_fiscais'] or 0):,} | "
            f"{int(row['itens_vendidos'] or 0):,} | {_format_brl(row['faturamento'])} |".replace(",", ".")
        )
    if unknown_date:
        lines.extend([
            "",
            "**Registros sem data de venda:** "
            f"{int(unknown_date['notas_fiscais'] or 0)} nota(s), "
            f"{int(unknown_date['itens_vendidos'] or 0)} item(ns), "
            f"{_format_brl(unknown_date['faturamento'])}."
        ])
    annual_sum = sum((Decimal(str(row.get("faturamento") or 0)) for row in annual), Decimal("0"))
    if unknown_date:
        annual_sum += Decimal(str(unknown_date.get("faturamento") or 0))
    reconciled = annual_sum == total_revenue
    lines.extend([
        "",
        f"**Conferência:** soma dos períodos = {_format_brl(annual_sum)}; "
        f"total calculado = {_format_brl(total_revenue)}. "
        f"{'Os valores conferem.' if reconciled else 'ATENÇÃO: os valores não conferem.'}",
        "",
        "**Critério:** faturamento = SUM(vendas.item_nota_fiscal.valor_venda_real); "
        "notas = COUNT(DISTINCT vendas.nota_fiscal.id); itens = contagem das linhas "
        "de vendas.item_nota_fiscal. A nota fiscal é ligada aos itens por id_nota_fiscal. "
        "Notas sem itens são mantidas pela junção LEFT e contribuem com zero para o faturamento.",
    ])
    return "\n".join(lines), executed_sql, _zero_usage()


def _answer_payment_methods(question, allowed_schemas):
    """Ranking determinístico de formas de pagamento com notas e valor vendido."""
    years = _extract_year_bounds(question)
    date_filter = ""
    if years:
        start, end = years[0], years[1] + 1
        date_filter = (
            f"WHERE nf.data_venda >= DATE '{start}-01-01' "
            f"AND nf.data_venda < DATE '{end}-01-01'"
        )
    sql = f"""
        SELECT
            fp.id AS id_forma_pagamento,
            fp.descricao AS forma_pagamento,
            COUNT(DISTINCT nf.id) AS quantidade_transacoes,
            COALESCE(SUM(i.valor_venda_real), 0) AS valor_total
        FROM vendas.nota_fiscal nf
        JOIN vendas.forma_pagamento fp ON fp.id = nf.id_forma_pagto
        LEFT JOIN vendas.item_nota_fiscal i ON i.id_nota_fiscal = nf.id
        {date_filter}
        GROUP BY fp.id, fp.descricao
        ORDER BY quantidade_transacoes DESC, valor_total DESC
        LIMIT 20
    """.strip()
    executed, cols, rows = _execute_read_only(sql, allowed_schemas=allowed_schemas)
    if not rows:
        answer = "Não encontrei transações associadas a formas de pagamento no período solicitado."
    else:
        period = f" em {years[0]}" if years and years[0] == years[1] else (
            f" entre {years[0]} e {years[1]}" if years else " em todo o histórico"
        )
        lines = [f"**Formas de pagamento mais utilizadas{period}**", "",
                 "| Forma de pagamento | Transações (notas) | Valor total |",
                 "|---|---:|---:|"]
        for r in rows:
            lines.append(
                f"| {r['forma_pagamento']} (ID {r['id_forma_pagamento']}) | "
                f"{r['quantidade_transacoes']:,} | R$ {r['valor_total']:,.2f} |"
            )
        answer = "\n".join(lines)
    return answer, executed, _zero_usage()


def _answer_supplier_ranking(allowed_schemas):
    """Top fornecedores por produtos cadastrados; distingue homônimos pelo ID."""
    sql = """
        SELECT
            pj.id AS id_fornecedor,
            pj.razao_social AS fornecedor,
            COUNT(p.id) AS quantidade_produtos
        FROM vendas.produto p
        JOIN geral.pessoa_juridica pj ON pj.id = p.id_fornecedor
        GROUP BY pj.id, pj.razao_social
        ORDER BY quantidade_produtos DESC, pj.razao_social, pj.id
        LIMIT 5
    """.strip()
    executed, cols, rows = _execute_read_only(sql, allowed_schemas=allowed_schemas)
    if not rows:
        answer = "Não encontrei produtos vinculados a fornecedores cadastrados."
    else:
        lines = ["**Top 5 fornecedores por quantidade de produtos**", "",
                 "| ID | Fornecedor | Produtos |", "|---:|---|---:|"]
        for r in rows:
            lines.append(
                f"| {r['id_fornecedor']} | {r['fornecedor']} | {r['quantidade_produtos']:,} |"
            )
        answer = "\n".join(lines)
    return answer, executed, _zero_usage()


def _answer_delinquency_by_state(question, allowed_schemas):
    """Resumo de atraso histórico e inadimplência atual por UF, sem misturar métricas."""
    years = _extract_year_bounds(question)
    if years:
        start, end = years[0], years[1] + 1
        date_filter = (
            f"WHERE cr.vencimento >= DATE '{start}-01-01' "
            f"AND cr.vencimento < DATE '{end}-01-01' "
            "AND cr.id_situacao <> 4"
        )
        period_label = str(start) if start == end - 1 else f"{start} a {end - 1}"
    else:
        date_filter = "WHERE cr.id_situacao <> 4"
        period_label = "todo o histórico"

    sql = f"""
        WITH pessoas_uf AS (
            SELECT DISTINCT ON (id) id, sigla
            FROM geral.vi_lista_pessoas
            ORDER BY id
        ), titulos AS (
            SELECT
                cr.id,
                cr.id_situacao,
                cr.vencimento,
                cr.data_recebimento,
                COALESCE(cr.valor_atual, cr.valor_original, 0) AS valor,
                COALESCE(pu.sigla, 'Não informado') AS uf
            FROM financeiro.conta_receber cr
            JOIN vendas.parcela pa ON pa.id = cr.id_parcela
            JOIN vendas.nota_fiscal nf ON nf.id = pa.id_nota_fiscal
            LEFT JOIN pessoas_uf pu ON pu.id = nf.id_cliente
            {date_filter}
        )
        SELECT
            uf,
            COUNT(*) AS titulos_nao_cancelados,
            COUNT(*) FILTER (WHERE id_situacao = 3) AS titulos_liquidados,
            COUNT(*) FILTER (
                WHERE id_situacao = 3 AND data_recebimento > vencimento
            ) AS pagos_apos_vencimento,
            COUNT(*) FILTER (
                WHERE id_situacao = 1 AND vencimento >= CURRENT_DATE
            ) AS em_aberto_nao_vencidos,
            COUNT(*) FILTER (
                WHERE id_situacao = 1
                  AND vencimento < CURRENT_DATE
                  AND data_recebimento IS NULL
            ) AS em_aberto_vencidos,
            COALESCE(SUM(valor) FILTER (
                WHERE id_situacao = 1
                  AND vencimento < CURRENT_DATE
                  AND data_recebimento IS NULL
            ), 0) AS valor_em_aberto_vencido,
            ROUND(
                100.0 * COUNT(*) FILTER (
                    WHERE id_situacao = 1
                      AND vencimento < CURRENT_DATE
                      AND data_recebimento IS NULL
                ) / NULLIF(COUNT(*), 0), 2
            ) AS taxa_inadimplencia_atual
        FROM titulos
        GROUP BY uf
        ORDER BY em_aberto_vencidos DESC, valor_em_aberto_vencido DESC, uf
        LIMIT 100
    """.strip()

    executed, cols, rows = _execute_read_only(sql, allowed_schemas=allowed_schemas)
    if not rows:
        answer = f"Não encontrei títulos não cancelados com vencimento em {period_label}."
    else:
        lines = [
            f"**Situação dos títulos por UF — vencimento em {period_label}**", "",
            "| UF | Não cancelados | Liquidados | Pagos após vencimento | Em aberto não vencidos | Em aberto vencidos | Valor vencido | Taxa atual |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for r in rows:
            rate = r["taxa_inadimplencia_atual"]
            rate_text = "não calculável" if rate is None else f"{float(rate):.2f}%"
            lines.append(
                f"| {r['uf']} | {r['titulos_nao_cancelados']:,} | "
                f"{r['titulos_liquidados']:,} | {r['pagos_apos_vencimento']:,} | "
                f"{r['em_aberto_nao_vencidos']:,} | {r['em_aberto_vencidos']:,} | "
                f"R$ {float(r['valor_em_aberto_vencido']):,.2f} | {rate_text} |"
            )
        lines += [
            "",
            "**Critérios:** títulos cancelados (id_situacao = 4) foram excluídos. "
            "Pagamento histórico em atraso = título liquidado (id_situacao = 3) "
            "com data_recebimento posterior ao vencimento. Inadimplência atual = "
            "título em aberto (id_situacao = 1), vencimento anterior à data atual "
            "e sem data_recebimento.",
            "A taxa atual no recorte é: títulos atualmente vencidos e em aberto ÷ "
            "total de títulos não cancelados do recorte × 100. Ela não é a taxa "
            "histórica de pagamentos em atraso."
        ]
        answer = "\n".join(lines)
    return answer, executed, _zero_usage()


def _is_current_receivables_question(question):
    q = _normalize_search_text(question)
    mentions_receivables = any(term in q for term in (
        "titulo", "titulos", "conta a receber", "contas a receber",
        "receber", "situacao financeira"
    ))
    asks_current_balance = any(term in q for term in (
        "atualmente", "situacao financeira", "valor total em aberto",
        "valor vencido", "titulos vencidos", "saldo em aberto",
        "resumo geral dos titulos"
    ))
    return mentions_receivables and asks_current_balance


def _answer_current_receivables(allowed_schemas):
    """Calcula saldo em aberto uma única vez e separa vencidos de não vencidos."""
    sql = """
        SELECT
            cr.id_situacao,
            CASE
                WHEN cr.id_situacao = 1 THEN 'EM_ABERTO'
                WHEN cr.id_situacao = 3 THEN 'LIQUIDADA'
                ELSE 'OUTRA'
            END AS descricao,
            COUNT(*) AS quantidade_titulos,
            COALESCE(SUM(COALESCE(cr.valor_atual, cr.valor_original, 0)), 0)
                AS valor_total_situacao,
            COUNT(*) FILTER (
                WHERE cr.id_situacao = 1
                  AND cr.vencimento < CURRENT_DATE
                  AND cr.data_recebimento IS NULL
            ) AS quantidade_vencidos,
            COALESCE(SUM(COALESCE(cr.valor_atual, cr.valor_original, 0)) FILTER (
                WHERE cr.id_situacao = 1
                  AND cr.vencimento < CURRENT_DATE
                  AND cr.data_recebimento IS NULL
            ), 0) AS valor_vencido,
            COUNT(*) FILTER (
                WHERE cr.id_situacao = 1
                  AND (cr.vencimento >= CURRENT_DATE OR cr.vencimento IS NULL)
            ) AS quantidade_nao_vencidos,
            COALESCE(SUM(COALESCE(cr.valor_atual, cr.valor_original, 0)) FILTER (
                WHERE cr.id_situacao = 1
                  AND (cr.vencimento >= CURRENT_DATE OR cr.vencimento IS NULL)
            ), 0) AS valor_nao_vencido
        FROM financeiro.conta_receber cr
        WHERE cr.id_situacao <> 4
        GROUP BY cr.id_situacao
        ORDER BY cr.id_situacao
    """.strip()
    executed, cols, rows = _execute_read_only(sql, allowed_schemas=allowed_schemas)

    open_row = next((r for r in rows if r["id_situacao"] == 1), None)
    liquidated_row = next((r for r in rows if r["id_situacao"] == 3), None)
    open_count = int(open_row["quantidade_titulos"]) if open_row else 0
    open_total = float(open_row["valor_total_situacao"]) if open_row else 0.0
    overdue_count = int(open_row["quantidade_vencidos"]) if open_row else 0
    overdue_value = float(open_row["valor_vencido"]) if open_row else 0.0
    not_due_count = int(open_row["quantidade_nao_vencidos"]) if open_row else 0
    not_due_value = float(open_row["valor_nao_vencido"]) if open_row else 0.0
    liquidated_count = int(liquidated_row["quantidade_titulos"]) if liquidated_row else 0
    noncancelled_count = sum(int(r["quantidade_titulos"]) for r in rows)

    lines = [
        "**Situação financeira atual dos títulos a receber**", "",
        "| Situação | ID | Quantidade | Valor total | Títulos vencidos | Valor vencido |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        lines.append(
            f"| {r['descricao']} | {r['id_situacao']} | "
            f"{int(r['quantidade_titulos']):,} | "
            f"R$ {float(r['valor_total_situacao']):,.2f} | "
            f"{int(r['quantidade_vencidos']):,} | "
            f"R$ {float(r['valor_vencido']):,.2f} |"
        )
    lines += [
        "",
        "**Detalhamento do saldo em aberto**",
        f"- Títulos em aberto: **{open_count:,}** — **R$ {open_total:,.2f}**.",
        f"- Em aberto não vencidos (ou sem vencimento): **{not_due_count:,}** — **R$ {not_due_value:,.2f}**.",
        f"- Em aberto vencidos e não recebidos: **{overdue_count:,}** — **R$ {overdue_value:,.2f}**.",
        f"- Títulos liquidados: **{liquidated_count:,}**.",
        f"- Total de títulos não cancelados: **{noncancelled_count:,}**.",
        "",
        "**Conferência:** o valor total em aberto é calculado diretamente sobre todos os "
        "títulos com id_situacao = 1. O valor não vencido mais o valor vencido deve "
        "reconciliar com esse total; eventual diferença decorre de títulos sem "
        "vencimento ou valores nulos e será explicitada pelo detalhamento.",
        "Títulos cancelados (id_situacao = 4) foram excluídos. "
        "Valores usam valor_atual, com valor_original como alternativa quando nulo."
    ]
    answer = "\n".join(lines)
    return answer, executed, _zero_usage()




def _is_receivable_value_comparison_question(question):
    q = _normalize_search_text(question)
    mentions_fields = "valor_atual" in q and "valor_original" in q
    mentions_comparison = any(term in q for term in (
        "compare", "diferenca", "razao", "maior diferenca", "menor que",
    ))
    return mentions_fields and mentions_comparison and _extract_year_bounds(question) is not None


def _answer_receivable_value_comparison(question, allowed_schemas):
    """Compara valor_atual e valor_original sem Groq, sem coalesce e sem misturá-los."""
    years = _extract_year_bounds(question)
    start, end = years[0], years[1] + 1
    base = f"""
        FROM financeiro.conta_receber cr
        WHERE cr.vencimento >= DATE '{start}-01-01'
          AND cr.vencimento < DATE '{end}-01-01'
          AND cr.id_situacao = 3
    """
    stats_sql = f"""
        SELECT
            COUNT(*) AS quantidade_titulos,
            SUM(cr.valor_atual) AS soma_valor_atual,
            SUM(cr.valor_original) AS soma_valor_original,
            COUNT(*) FILTER (WHERE cr.valor_atual IS NULL) AS qtd_valor_atual_nulo,
            COUNT(*) FILTER (WHERE cr.valor_original IS NULL) AS qtd_valor_original_nulo,
            COUNT(*) FILTER (WHERE cr.valor_atual < cr.valor_original) AS atual_menor,
            COUNT(*) FILTER (WHERE cr.valor_atual = cr.valor_original) AS valores_iguais,
            COUNT(*) FILTER (WHERE cr.valor_atual > cr.valor_original) AS atual_maior,
            SUM(cr.valor_original - cr.valor_atual) FILTER (
                WHERE cr.valor_atual IS NOT NULL AND cr.valor_original IS NOT NULL
            ) AS diferenca_total_original_menos_atual,
            SUM(cr.valor_atual - cr.valor_original) FILTER (
                WHERE cr.valor_atual < cr.valor_original
            ) AS diferenca_categoria_atual_menor,
            SUM(cr.valor_atual - cr.valor_original) FILTER (
                WHERE cr.valor_atual = cr.valor_original
            ) AS diferenca_categoria_iguais,
            SUM(cr.valor_atual - cr.valor_original) FILTER (
                WHERE cr.valor_atual > cr.valor_original
            ) AS diferenca_categoria_atual_maior,
            MIN(cr.valor_atual / NULLIF(cr.valor_original, 0)) FILTER (
                WHERE cr.valor_atual IS NOT NULL AND cr.valor_original IS NOT NULL AND cr.valor_original <> 0
            ) AS razao_minima,
            MAX(cr.valor_atual / NULLIF(cr.valor_original, 0)) FILTER (
                WHERE cr.valor_atual IS NOT NULL AND cr.valor_original IS NOT NULL AND cr.valor_original <> 0
            ) AS razao_maxima,
            AVG(cr.valor_atual / NULLIF(cr.valor_original, 0)) FILTER (
                WHERE cr.valor_atual IS NOT NULL AND cr.valor_original IS NOT NULL AND cr.valor_original <> 0
            ) AS razao_media
        {base}
    """.strip()
    top_sql = f"""
        SELECT cr.id AS id_titulo, cr.valor_original, cr.valor_atual,
               ABS(cr.valor_original - cr.valor_atual) AS diferenca_absoluta
        {base}
          AND cr.valor_original IS NOT NULL
          AND cr.valor_atual IS NOT NULL
        ORDER BY ABS(cr.valor_original - cr.valor_atual) DESC, cr.id
        LIMIT 10
    """.strip()
    executed1, _, rows1 = _execute_read_only(stats_sql, allowed_schemas=allowed_schemas)
    executed2, _, rows2 = _execute_read_only(top_sql, allowed_schemas=allowed_schemas)
    r = rows1[0] if rows1 else {}

    def money(value):
        return "Não disponível" if value is None else f"R$ {float(value):,.2f}"

    def number(value):
        return "Não disponível" if value is None else f"{float(value):.6f}"

    original = r.get("soma_valor_original")
    actual = r.get("soma_valor_atual")
    diff = None if original is None or actual is None else float(original) - float(actual)
    pct = None if original in (None, 0) or diff is None else diff / float(original) * 100
    lines = [
        f"**Comparação de valores dos títulos liquidados com vencimento em {start}**", "",
        f"- Quantidade de títulos: **{int(r.get('quantidade_titulos') or 0):,}**.",
        "", "| Indicador | Resultado |", "|---|---:|",
        f"| Soma de valor_atual | {money(actual)} |",
        f"| Soma de valor_original | {money(original)} |",
        f"| Diferença (original − atual) | {money(diff)} |",
        f"| Diferença percentual sobre original | {'Não calculável' if pct is None else f'{pct:.2f}%'} |",
        f"| valor_atual nulo | {int(r.get('qtd_valor_atual_nulo') or 0):,} |",
        f"| valor_original nulo | {int(r.get('qtd_valor_original_nulo') or 0):,} |",
        f"| valor_atual menor / igual / maior | {int(r.get('atual_menor') or 0):,} / {int(r.get('valores_iguais') or 0):,} / {int(r.get('atual_maior') or 0):,} |",
        f"| Diferença somada (atual menor) | {money(r.get('diferenca_categoria_atual_menor'))} |",
        f"| Diferença somada (iguais) | {money(r.get('diferenca_categoria_iguais'))} |",
        f"| Diferença somada (atual maior) | {money(r.get('diferenca_categoria_atual_maior'))} |",
        f"| Razão atual/original — mínima | {number(r.get('razao_minima'))} |",
        f"| Razão atual/original — máxima | {number(r.get('razao_maxima'))} |",
        f"| Razão atual/original — média | {number(r.get('razao_media'))} |",
        "", "**10 títulos com maior diferença absoluta**", "",
        "| ID do título | Valor original | Valor atual | Diferença absoluta |",
        "|---:|---:|---:|---:|",
    ]
    for row in rows2:
        lines.append(
            f"| {row['id_titulo']} | {money(row['valor_original'])} | "
            f"{money(row['valor_atual'])} | {money(row['diferenca_absoluta'])} |"
        )
    lines += ["", "**Critério:** soma e comparação dos campos separadamente, sem substituir valores nulos por zero. A diferença é uma divergência entre campos; não prova desconto, pagamento parcial ou qualquer causa operacional."]
    return "\n".join(lines), executed1 + "\n\n-- Top 10 maiores diferenças\n" + executed2, _zero_usage()

def _is_receivables_audit_year_question(question):
    """Detecta auditoria/reconciliação de títulos por ano sem chamar a Groq."""
    q = _normalize_search_text(question)
    has_audit = any(term in q for term in (
        "auditoria", "audite", "reconciliacao", "compare a soma",
        "diferencas ou duplicidades", "quantidade total de titulos"
    ))
    has_receivables = any(term in q for term in (
        "titulo", "titulos", "conta a receber", "contas a receber", "vencimento"
    ))
    return has_audit and has_receivables and _extract_year_bounds(question) is not None


def _answer_receivables_audit_year(question, allowed_schemas):
    """Auditoria determinística por UF e total geral; não consome tokens Groq."""
    years = _extract_year_bounds(question)
    start, end = years[0], years[1] + 1
    sql = f"""
        WITH pessoas_uf AS (
            SELECT DISTINCT ON (id) id, sigla
            FROM geral.vi_lista_pessoas
            ORDER BY id
        ), titulos AS (
            SELECT
                cr.id,
                cr.id_situacao,
                cr.vencimento,
                cr.data_recebimento,
                COALESCE(cr.valor_atual, cr.valor_original, 0) AS valor,
                pu.sigla AS uf
            FROM financeiro.conta_receber cr
            JOIN vendas.parcela pa ON pa.id = cr.id_parcela
            JOIN vendas.nota_fiscal nf ON nf.id = pa.id_nota_fiscal
            LEFT JOIN pessoas_uf pu ON pu.id = nf.id_cliente
            WHERE cr.vencimento >= DATE '{start}-01-01'
              AND cr.vencimento < DATE '{end}-01-01'
              AND cr.id_situacao <> 4
        )
        SELECT
            CASE WHEN GROUPING(uf) = 1 THEN 'TOTAL GERAL'
                 ELSE COALESCE(uf, 'Não informado') END AS uf,
            COUNT(*) AS linhas_join,
            COUNT(DISTINCT id) AS titulos_distintos,
            COUNT(*) - COUNT(DISTINCT id) AS possiveis_duplicidades,
            COUNT(*) FILTER (WHERE uf IS NULL) AS sem_uf_identificada,
            COUNT(*) FILTER (WHERE id_situacao = 3) AS liquidados,
            COUNT(*) FILTER (
                WHERE id_situacao = 3 AND data_recebimento > vencimento
            ) AS pagos_apos_vencimento,
            COUNT(*) FILTER (WHERE id_situacao = 1) AS em_aberto,
            COALESCE(SUM(valor) FILTER (WHERE id_situacao = 1), 0) AS valor_em_aberto,
            COALESCE(SUM(valor) FILTER (WHERE id_situacao = 3), 0) AS valor_liquidado,
            COALESCE(SUM(valor) FILTER (WHERE id_situacao NOT IN (1, 3)), 0) AS valor_outras_situacoes
        FROM titulos
        GROUP BY GROUPING SETS ((uf), ())
        ORDER BY GROUPING(uf), uf NULLS LAST
        LIMIT 100
    """.strip()
    executed, cols, rows = _execute_read_only(sql, allowed_schemas=allowed_schemas)
    total = next((r for r in rows if r["uf"] == "TOTAL GERAL"), None)
    by_uf = [r for r in rows if r["uf"] != "TOTAL GERAL"]
    if not total:
        answer = f"Não encontrei títulos não cancelados com vencimento em {start}."
    else:
        sum_by_uf = sum(int(r["titulos_distintos"]) for r in by_uf)
        total_count = int(total["titulos_distintos"])
        sum_uf_open = sum(int(r["em_aberto"]) for r in by_uf)
        sum_uf_paid = sum(int(r["liquidados"]) for r in by_uf)
        dup_total = sum(int(r["possiveis_duplicidades"]) for r in by_uf)
        lines = [
            f"**Auditoria dos títulos com vencimento em {start} — por UF**", "",
            "| UF | Não cancelados | Liquidados | Pagos após vencimento | Em aberto | Sem UF | Duplicidades no JOIN | Valor em aberto | Valor liquidado |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|"
        ]
        for r in by_uf:
            lines.append(
                f"| {r['uf'] or 'Não informado'} | {int(r['titulos_distintos']):,} | "
                f"{int(r['liquidados']):,} | {int(r['pagos_apos_vencimento']):,} | "
                f"{int(r['em_aberto']):,} | {int(r['sem_uf_identificada']):,} | "
                f"{int(r['possiveis_duplicidades']):,} | "
                f"R$ {float(r['valor_em_aberto']):,.2f} | R$ {float(r['valor_liquidado']):,.2f} |"
            )
        lines += [
            "", "**Total geral (consulta independente na mesma base):**",
            f"- Títulos não cancelados: **{total_count:,}**.",
            f"- Liquidados: **{int(total['liquidados']):,}**.",
            f"- Pagos após o vencimento: **{int(total['pagos_apos_vencimento']):,}**.",
            f"- Em aberto: **{int(total['em_aberto']):,}**.",
            f"- Sem UF identificada: **{int(total['sem_uf_identificada']):,}**.",
            f"- Valor em aberto: **R$ {float(total['valor_em_aberto']):,.2f}**.",
            f"- Valor liquidado: **R$ {float(total['valor_liquidado']):,.2f}**.",
            f"- Valor em outras situações não canceladas: **R$ {float(total['valor_outras_situacoes']):,.2f}**.",
            "", "**Conferência:**",
            f"- Soma dos títulos distintos por UF: **{sum_by_uf:,}**; total geral: **{total_count:,}**.",
            f"- Diferença entre soma por UF e total geral: **{sum_by_uf - total_count:,}**.",
            f"- Possíveis duplicidades detectadas nos JOINs por UF: **{dup_total:,}**.",
            f"- Diferença de liquidados por UF versus total geral: **{sum_uf_paid - int(total['liquidados']):,}**; "
            f"diferença de em aberto: **{sum_uf_open - int(total['em_aberto']):,}**.",
            "",
            "**Critérios:** período definido por vencimento no ano solicitado; situação 4 excluída; "
            "situação 3 = liquidado; situação 1 = em aberto. 'Sem UF' identifica cliente sem sigla "
            "localizável. Valores usam valor_atual, com valor_original como alternativa e zero se ambos forem nulos."
        ]
        answer = "\n".join(lines)
    return answer, executed, _zero_usage()

def _is_payment_question(question):
    q = _normalize_search_text(question)
    return any(term in q for term in (
        "forma de pagamento", "formas de pagamento", "meio de pagamento",
        "meios de pagamento", "transacoes por pagamento", "pagamento mais utilizado",
    ))




def _is_monthly_sales_comparison_question(question):
    """Detecta comparação de faturamento mês a mês entre dois anos explícitos."""
    q = _normalize_search_text(question)
    years = _extract_year_bounds(question)
    asks_monthly = any(term in q for term in (
        "mensal", "por mes", "mes a mes", "meses", "12 meses",
        "janeiro a dezembro", "de janeiro a dezembro",
    ))
    asks_comparison = any(term in q for term in (
        "compar", "variacao", "crescimento", "evolucao", "ano contra ano",
        "em relacao", " versus ", " vs ",
    ))
    asks_revenue = any(term in q for term in (
        "faturamento", "receita", "valor vendido", "vendas",
    ))
    return bool(years and years[0] != years[1] and asks_monthly and asks_revenue and asks_comparison)


def _answer_monthly_sales_comparison(question, allowed_schemas):
    """Compara faturamento mensal de dois anos, com agregação segura por nota."""
    years = _extract_year_bounds(question)
    if not years or years[0] == years[1]:
        raise ValueError("Informe dois anos diferentes, por exemplo 2024 e 2025.")
    year_a, year_b = years
    first_year, last_year = min(year_a, year_b), max(year_a, year_b)
    next_year = last_year + 1

    sql = f"""
WITH meses AS (
    SELECT generate_series(1, 12)::integer AS numero_mes
), faturamento_mensal AS (
    SELECT
        EXTRACT(YEAR FROM nf.data_venda)::integer AS ano,
        EXTRACT(MONTH FROM nf.data_venda)::integer AS numero_mes,
        COALESCE(SUM(i.valor_venda_real), 0) AS faturamento
    FROM vendas.nota_fiscal nf
    JOIN vendas.item_nota_fiscal i
      ON i.id_nota_fiscal = nf.id
    WHERE nf.data_venda >= DATE '{first_year}-01-01'
      AND nf.data_venda < DATE '{next_year}-01-01'
    GROUP BY
        EXTRACT(YEAR FROM nf.data_venda)::integer,
        EXTRACT(MONTH FROM nf.data_venda)::integer
)
SELECT
    m.numero_mes,
    COALESCE(MAX(f.faturamento) FILTER (WHERE f.ano = {year_a}), 0) AS faturamento_{year_a},
    COALESCE(MAX(f.faturamento) FILTER (WHERE f.ano = {year_b}), 0) AS faturamento_{year_b}
FROM meses m
LEFT JOIN faturamento_mensal f
  ON f.numero_mes = m.numero_mes
GROUP BY m.numero_mes
ORDER BY m.numero_mes
""".strip()
    executed, columns, rows = _execute_read_only(sql, allowed_schemas=allowed_schemas)

    month_names = [
        "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
        "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
    ]
    total_a = Decimal("0")
    total_b = Decimal("0")
    prepared = []
    for row in rows:
        a = Decimal(str(row.get(f"faturamento_{year_a}") or 0))
        b = Decimal(str(row.get(f"faturamento_{year_b}") or 0))
        total_a += a
        total_b += b
        variation = None if a == 0 else ((b - a) / a) * Decimal("100")
        prepared.append({"month": int(row["numero_mes"]), "a": a, "b": b, "variation": variation})

    def money(value):
        value = value.quantize(Decimal("0.01"))
        return "R$ " + f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    def pct(value):
        if value is None:
            return "—"
        sign = "+" if value > 0 else ""
        return sign + f"{value.quantize(Decimal('0.01')):.2f}%".replace(".", ",")

    lines = [
        f"**Comparação do faturamento mensal — {year_a} x {year_b}**",
        "",
        "| Mês | Faturamento " + str(year_a) + " | Faturamento " + str(year_b) + " | Variação " + str(year_b) + " vs. " + str(year_a) + " |",
        "|---|---:|---:|---:|",
    ]
    for item in prepared:
        lines.append(
            f"| {month_names[item['month'] - 1]} | {money(item['a'])} | "
            f"{money(item['b'])} | {pct(item['variation'])} |"
        )

    annual_variation = None if total_a == 0 else ((total_b - total_a) / total_a) * Decimal("100")
    lines.extend([
        "",
        f"**Total de {year_a}:** {money(total_a)}  ",
        f"**Total de {year_b}:** {money(total_b)}  ",
        f"**Variação total:** {pct(annual_variation)}",
        "",
        "**Meses com maior crescimento percentual**",
    ])
    ranked = [item for item in prepared if item["variation"] is not None]
    ranked.sort(key=lambda item: item["variation"], reverse=True)
    if ranked:
        for item in ranked[:3]:
            lines.append(
                f"- {month_names[item['month'] - 1]}: {pct(item['variation'])} "
                f"({money(item['a'])} para {money(item['b'])})."
            )
    else:
        lines.append("- Não foi possível calcular crescimento percentual porque a base do primeiro ano é zero em todos os meses.")

    lines.extend([
        "",
        "**Critério de cálculo**",
        "- Faturamento = soma de `vendas.item_nota_fiscal.valor_venda_real`, vinculada à nota por `id_nota_fiscal`.",
        "- O mês de referência é `vendas.nota_fiscal.data_venda`; o período considera os anos-calendário completos.",
        "- Meses sem faturamento aparecem com R$ 0,00. Quando o primeiro ano tem valor zero, a variação percentual daquele mês é apresentada como não calculável (—).",
        "- A variação percentual é `(faturamento do segundo ano - faturamento do primeiro ano) / faturamento do primeiro ano × 100`.",
    ])
    return "\n".join(lines), executed, _zero_usage()


def _is_integrated_monthly_sales_finance_question(question):
    """Detecta análise mensal que combina vendas e títulos financeiros."""
    q = _normalize_search_text(question)
    asks_monthly = any(term in q for term in (
        "por mes", "mes a mes", "mes a cada mes", "mensalmente",
        "mensal", "cada mes", "de janeiro a dezembro",
        "janeiro a dezembro", "ao longo do ano",
    ))
    asks_sales = any(term in q for term in (
        "faturamento", "notas fiscais", "nota fiscal",
        "clientes distintos", "vendas",
    ))
    asks_finance = any(term in q for term in (
        "titulos financeiros", "titulos liquidados", "titulos em aberto",
        "financeiro", "contas a receber",
    ))
    return asks_monthly and asks_sales and asks_finance and _extract_year_bounds(question) is not None


def _answer_integrated_monthly_sales_finance(question, allowed_schemas):
    """
    Análise mensal por mês de venda. Agrega notas/itens e títulos financeiros
    em CTEs independentes para impedir multiplicação de valores em JOINs.
    """
    years = _extract_year_bounds(question)
    if not years or years[0] != years[1]:
        raise ValueError("Informe um único ano para a análise mensal, por exemplo 2025.")
    year = years[0]
    next_year = year + 1

    sql = f"""
WITH meses AS (
    SELECT generate_series(
        DATE '{year}-01-01',
        DATE '{year}-12-01',
        INTERVAL '1 month'
    )::date AS mes
),
vendas_por_nota AS (
    SELECT
        nf.id AS id_nota,
        date_trunc('month', nf.data_venda)::date AS mes,
        nf.id_cliente,
        COALESCE(SUM(i.valor_venda_real), 0) AS faturamento_nota
    FROM vendas.nota_fiscal nf
    LEFT JOIN vendas.item_nota_fiscal i
      ON i.id_nota_fiscal = nf.id
    WHERE nf.data_venda >= DATE '{year}-01-01'
      AND nf.data_venda < DATE '{next_year}-01-01'
    GROUP BY nf.id, date_trunc('month', nf.data_venda)::date, nf.id_cliente
),
vendas_mes AS (
    SELECT
        mes,
        COUNT(DISTINCT id_nota) AS notas_fiscais,
        COUNT(DISTINCT id_cliente) AS clientes_distintos,
        COALESCE(SUM(faturamento_nota), 0) AS faturamento
    FROM vendas_por_nota
    GROUP BY mes
),
titulos_mes AS (
    SELECT
        date_trunc('month', nf.data_venda)::date AS mes,
        COUNT(DISTINCT cr.id) FILTER (WHERE cr.id_situacao = 3) AS titulos_liquidados,
        COUNT(DISTINCT cr.id) FILTER (WHERE cr.id_situacao = 1) AS titulos_em_aberto,
        COALESCE(SUM(COALESCE(cr.valor_atual, cr.valor_original, 0))
            FILTER (WHERE cr.id_situacao = 3), 0) AS valor_titulos_liquidados,
        COALESCE(SUM(COALESCE(cr.valor_atual, cr.valor_original, 0))
            FILTER (WHERE cr.id_situacao = 1), 0) AS valor_titulos_em_aberto
    FROM financeiro.conta_receber cr
    JOIN vendas.parcela pa
      ON pa.id = cr.id_parcela
    JOIN vendas.nota_fiscal nf
      ON nf.id = pa.id_nota_fiscal
    WHERE nf.data_venda >= DATE '{year}-01-01'
      AND nf.data_venda < DATE '{next_year}-01-01'
      AND cr.id_situacao IN (1, 3)
    GROUP BY date_trunc('month', nf.data_venda)::date
)
SELECT
    to_char(m.mes, 'MM/YYYY') AS mes,
    COALESCE(vm.faturamento, 0) AS faturamento_vendas,
    COALESCE(vm.notas_fiscais, 0) AS notas_fiscais,
    COALESCE(vm.clientes_distintos, 0) AS clientes_distintos,
    COALESCE(tm.titulos_liquidados, 0) AS quantidade_titulos_liquidados,
    COALESCE(tm.valor_titulos_liquidados, 0) AS valor_titulos_liquidados,
    COALESCE(tm.titulos_em_aberto, 0) AS quantidade_titulos_em_aberto,
    COALESCE(tm.valor_titulos_em_aberto, 0) AS valor_titulos_em_aberto
FROM meses m
LEFT JOIN vendas_mes vm ON vm.mes = m.mes
LEFT JOIN titulos_mes tm ON tm.mes = m.mes
ORDER BY m.mes
""".strip()

    executed, columns, rows = _execute_read_only(sql, allowed_schemas=allowed_schemas)

    def money(value):
        number = Decimal(str(value or 0)).quantize(Decimal("0.01"))
        return "R$ " + f"{number:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    lines = [
        f"**Análise integrada mensal de vendas e títulos financeiros — {year}**",
        "",
        "O mês de referência é o mês da **data da venda (`nota_fiscal.data_venda`)**. "
        "Os conjuntos de vendas e títulos foram agregados separadamente antes do JOIN.",
        "",
        "| Mês | Faturamento | Notas | Clientes | Títulos liquidados | Valor liquidado | Títulos em aberto | Valor em aberto |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row['mes']} | {money(row['faturamento_vendas'])} | "
            f"{int(row['notas_fiscais'] or 0):,}".replace(",", ".") + " | "
            f"{int(row['clientes_distintos'] or 0):,}".replace(",", ".") + " | "
            f"{int(row['quantidade_titulos_liquidados'] or 0):,}".replace(",", ".") + " | "
            f"{money(row['valor_titulos_liquidados'])} | "
            f"{int(row['quantidade_titulos_em_aberto'] or 0):,}".replace(",", ".") + " | "
            f"{money(row['valor_titulos_em_aberto'])} |"
        )

    lines.extend([
        "",
        "**Critérios e ressalvas**",
        "- Faturamento = soma de `vendas.item_nota_fiscal.valor_venda_real`, agregado por nota antes da consolidação mensal.",
        "- Notas e clientes são contados distintamente por mês de venda.",
        "- Títulos são vinculados à venda por `financeiro.conta_receber.id_parcela` → `vendas.parcela.id` → `vendas.parcela.id_nota_fiscal` → `vendas.nota_fiscal.id`.",
        "- Situação 3 = liquidado; situação 1 = em aberto. Outras situações não entram nesses dois grupos.",
        "- Valores dos títulos usam `valor_atual`, com `valor_original` como alternativa quando `valor_atual` é NULL. São valores dos títulos, não necessariamente fluxo de caixa recebido no mês.",
        "- Os valores financeiros são agrupados pelo mês da venda associada, não pelo vencimento nem pela data efetiva de recebimento.",
    ])
    return "\n".join(lines), executed, _zero_usage()


def _is_top_customer_question(question):
    """Só ativa a rota Top 5 quando há intenção explícita de ranking de clientes."""
    q = _normalize_search_text(question)
    asks_top_five = bool(re.search(
        r"\btop\s*(?:5|cinco)\b|\b(?:5|cinco)\s+maiores\b",
        q,
    ))
    asks_customer_ranking = "cliente" in q and any(term in q for term in (
        "top", "ranking", "maiores clientes", "clientes que mais",
        "clientes com maior faturamento",
    ))
    return asks_top_five and asks_customer_ranking


def _answer_top_customers(question, allowed_schemas):
    """Top 5 clientes por faturamento, sempre preservando a identidade por ID."""
    years = _extract_year_bounds(question)
    date_filter = ""
    if years:
        start, end = years[0], years[1] + 1
        date_filter = (
            f"WHERE nf.data_venda >= DATE '{start}-01-01' "
            f"AND nf.data_venda < DATE '{end}-01-01'"
        )
    sql = f"""
        SELECT
            cli.id AS id_cliente,
            cli.nome AS nome_cliente,
            COUNT(DISTINCT nf.id) AS quantidade_notas_fiscais,
            COALESCE(SUM(i.valor_venda_real), 0) AS faturamento_total
        FROM vendas.nota_fiscal nf
        JOIN vendas.item_nota_fiscal i ON i.id_nota_fiscal = nf.id
        LEFT JOIN (
            SELECT DISTINCT ON (id) id, nome
            FROM geral.vi_lista_pessoas
            ORDER BY id
        ) cli ON cli.id = nf.id_cliente
        {date_filter}
        GROUP BY cli.id, cli.nome
        ORDER BY faturamento_total DESC, cli.nome, cli.id
        LIMIT 5
    """.strip()
    executed, cols, rows = _execute_read_only(sql, allowed_schemas=allowed_schemas)
    if not rows:
        answer = "Não encontrei clientes com faturamento no período solicitado."
    else:
        period = f" em {years[0]}" if years and years[0] == years[1] else (
            f" entre {years[0]} e {years[1]}" if years else " em todo o histórico"
        )
        lines = [f"**Top 5 clientes por faturamento{period}**", "",
                 "| ID | Cliente | Notas fiscais | Faturamento |",
                 "|---:|---|---:|---:|"]
        for r in rows:
            lines.append(
                f"| {r['id_cliente']} | {r['nome_cliente'] or 'Não identificado'} | "
                f"{r['quantidade_notas_fiscais']:,} | R$ {r['faturamento_total']:,.2f} |"
            )
        answer = "\n".join(lines)
    return answer, executed, _zero_usage()

def _is_supplier_top_question(question):
    q = _normalize_search_text(question)
    return "fornecedor" in q and any(term in q for term in (
        "top", "maior", "maiores", "quantidade", "produtos", "ranking"
    ))


def _is_state_delinquency_question(question):
    q = _normalize_search_text(question)
    return ("inadimpl" in q or "atraso" in q) and any(
        term in q for term in ("estado", "estados", "uf", "unidade federativa")
    )



def _is_receivables_sales_status_audit_question(question):
    """Detecta auditoria de situação dos títulos ligados às vendas em um ano."""
    q = _normalize_search_text(question)
    has_audit = any(term in q for term in (
        "auditoria independente", "auditoria dos titulos",
        "auditoria de titulos", "titulos financeiros",
        "titulos por situacao", "situacao financeira",
    ))
    has_sales_period = (
        "vendas" in q
        and bool(re.search(r"\b20\d{2}\b", q))
        and any(term in q for term in ("liquidados", "em aberto", "cancelados", "situacao"))
    )
    return has_audit and has_sales_period


def _answer_receivables_sales_status_audit(question, allowed_schemas):
    """Audita títulos por situação para vendas do ano pedido e órfãos globais."""
    match = re.search(r"\b(20\d{2})\b", question)
    if not match:
        raise ValueError("Informe o ano da auditoria.")
    year = int(match.group(1))
    next_year = year + 1

    sql = f"""
SELECT
    'SITUACAO'::text AS tipo_linha,
    cr.id_situacao,
    COALESCE(st.descricao, 'Situação sem descrição/cadastro') AS descricao,
    COUNT(DISTINCT cr.id)::bigint AS quantidade_titulos,
    COALESCE(SUM(cr.valor_original), 0)::numeric AS soma_valor_original,
    COALESCE(SUM(cr.valor_atual), 0)::numeric AS soma_valor_atual
FROM financeiro.conta_receber cr
JOIN vendas.parcela pa
  ON pa.id = cr.id_parcela
JOIN vendas.nota_fiscal nf
  ON nf.id = pa.id_nota_fiscal
LEFT JOIN financeiro.situacao_titulo st
  ON st.id = cr.id_situacao
WHERE nf.data_venda >= DATE '{year}-01-01'
  AND nf.data_venda < DATE '{next_year}-01-01'
GROUP BY cr.id_situacao, st.descricao

UNION ALL

SELECT
    'SEM_PARCELA (GLOBAL)'::text,
    NULL::integer,
    'Título sem parcela correspondente',
    COUNT(*)::bigint,
    COALESCE(SUM(cr.valor_original), 0)::numeric,
    COALESCE(SUM(cr.valor_atual), 0)::numeric
FROM financeiro.conta_receber cr
LEFT JOIN vendas.parcela pa
  ON pa.id = cr.id_parcela
WHERE pa.id IS NULL

UNION ALL

SELECT
    'SEM_NOTA_FISCAL (GLOBAL)'::text,
    NULL::integer,
    'Parcela sem nota fiscal correspondente',
    COUNT(*)::bigint,
    COALESCE(SUM(cr.valor_original), 0)::numeric,
    COALESCE(SUM(cr.valor_atual), 0)::numeric
FROM financeiro.conta_receber cr
JOIN vendas.parcela pa
  ON pa.id = cr.id_parcela
LEFT JOIN vendas.nota_fiscal nf
  ON nf.id = pa.id_nota_fiscal
WHERE nf.id IS NULL

ORDER BY tipo_linha, id_situacao
""".strip()

    executed, columns, rows = _execute_read_only(sql, allowed_schemas=allowed_schemas)

    def fmt_money(value):
        return "R$ " + f"{Decimal(str(value or 0)):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    status_rows = [r for r in rows if r["tipo_linha"] == "SITUACAO"]
    orphan_rows = [r for r in rows if r["tipo_linha"] != "SITUACAO"]
    total_titles = sum(int(r["quantidade_titulos"] or 0) for r in status_rows)
    total_open = sum(
        int(r["quantidade_titulos"] or 0)
        for r in status_rows
        if _normalize_search_text(r["descricao"]).replace(" ", "_") == "em_aberto"
    )
    total_open_value = sum(
        Decimal(str(r["soma_valor_atual"] or 0))
        for r in status_rows
        if _normalize_search_text(r["descricao"]).replace(" ", "_") == "em_aberto"
    )

    lines = [
        f"**Auditoria independente dos títulos vinculados às vendas de {year}**",
        "",
        "| Situação | ID | Quantidade | Soma valor_original | Soma valor_atual |",
        "|---|---:|---:|---:|---:|",
    ]
    for r in status_rows:
        lines.append(
            f"| {r['descricao']} | {r['id_situacao']} | "
            f"{int(r['quantidade_titulos'] or 0):,}".replace(",", ".") + " | "
            f"{fmt_money(r['soma_valor_original'])} | {fmt_money(r['soma_valor_atual'])} |"
        )
    lines.extend([
        "",
        f"**Total de títulos vinculados às vendas de {year}: {total_titles:,}**".replace(",", "."),
        f"**Títulos EM_ABERTO identificados pelo texto da situação: {total_open:,}**".replace(",", "."),
        f"**Valor atual desses títulos: {fmt_money(total_open_value)}**",
        "",
        "**Verificação de vínculos sem ano de venda atribuível (contagem global):**",
        "| Verificação | Quantidade | Valor original | Valor atual |",
        "|---|---:|---:|---:|",
    ])
    for r in orphan_rows:
        lines.append(
            f"| {r['descricao']} | {int(r['quantidade_titulos'] or 0):,}".replace(",", ".") + " | "
            f"{fmt_money(r['soma_valor_original'])} | {fmt_money(r['soma_valor_atual'])} |"
        )
    lines.extend([
        "",
        "**Critérios:** os títulos vinculados são classificados pela descrição cadastrada em `financeiro.situacao_titulo`, sem presumir códigos. Os registros sem vínculo são contados globalmente, pois não é possível atribuir-lhes o ano da venda.",
        "**Atenção:** esta consulta usa o mês/ano da venda associada, não o vencimento nem a data de recebimento.",
    ])
    return "\n".join(lines), executed, _zero_usage()



def _extract_category_top_year(question):
    """Identifica perguntas sobre a categoria mais vendida em um ano."""
    q = _normalize_search_text(question)
    if "categoria" not in q or not re.search(r"\b20\d{2}\b", q):
        return None
    asks_top = any(term in q for term in (
        "qual categoria", "categoria vendeu mais", "categoria mais vendida",
        "categoria que mais vendeu", "maior categoria",
        "ranking de categoria", "top categoria",
    ))
    if not asks_top:
        return None
    match = re.search(r"\b(20\d{2})\b", q)
    return int(match.group(1)) if match else None


def _answer_top_category_year(question, year, allowed_schemas):
    """Ranking determinístico de categoria, com quantidade e faturamento."""
    q = _normalize_search_text(question)
    # "Vendeu mais" sem referência a valor/faturamento significa volume.
    rank_by_revenue = any(term in q for term in (
        "faturamento", "receita", "valor vendido", "maior valor",
    ))
    order_expression = (
        "faturamento DESC, quantidade_vendida DESC"
        if rank_by_revenue
        else "quantidade_vendida DESC, faturamento DESC"
    )
    next_year = year + 1
    sql = f"""
SELECT
    categoria.id AS id_categoria,
    categoria.descricao AS categoria,
    COALESCE(SUM(item.quantidade), 0) AS quantidade_vendida,
    COALESCE(SUM(item.valor_venda_real), 0) AS faturamento,
    COUNT(DISTINCT nota.id) AS notas_fiscais
FROM vendas.nota_fiscal AS nota
JOIN vendas.item_nota_fiscal AS item
  ON item.id_nota_fiscal = nota.id
JOIN vendas.produto AS produto
  ON produto.id = item.id_produto
JOIN vendas.categoria AS categoria
  ON categoria.id = produto.id_categoria
WHERE nota.data_venda >= DATE '{year}-01-01'
  AND nota.data_venda < DATE '{next_year}-01-01'
GROUP BY categoria.id, categoria.descricao
ORDER BY {order_expression}, categoria.descricao, categoria.id
LIMIT 1
""".strip()

    executed, columns, rows = _execute_read_only(
        sql, allowed_schemas=allowed_schemas
    )
    if not rows:
        answer = f"Não encontrei vendas associadas a categorias em {year}."
    else:
        row = rows[0]
        criterio = "faturamento" if rank_by_revenue else "quantidade de unidades"
        money = "R$ " + f"{Decimal(str(row['faturamento'] or 0)):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        answer = (
            f"**Categoria líder em {year} por {criterio}: {row['categoria']}** "
            f"(ID {row['id_categoria']}).\\n\\n"
            f"- Quantidade vendida: **{int(row['quantidade_vendida'] or 0):,}**\\n"
            f"- Faturamento: **{money}**\\n"
            f"- Notas fiscais: **{int(row['notas_fiscais'] or 0):,}**"
        )
    return answer, executed, _zero_usage()


def _answer(question, context_builder, data_min, data_max, history):
    if engine is None:
        raise RuntimeError("Conexão PostgreSQL indisponível. Verifique conexao.py.")

    # Descobre a lista completa de schemas acessíveis uma única vez por pergunta.
    # Isso impede que aliases SQL (ex.: nf) sejam confundidos com schemas.
    full_schema, allowed_schemas = _get_schema(engine)

    # Ranking de categorias: rota determinística evita SQL genérico e falso schema "nf".
    category_year = _extract_category_top_year(question)
    if category_year is not None:
        return _answer_top_category_year(question, category_year, allowed_schemas)

    # Auditoria financeira de títulos por situação: prioridade sobre metadados.
    if _is_receivables_sales_status_audit_question(question):
        return _answer_receivables_sales_status_audit(question, allowed_schemas)

    # Pedidos explícitos de FOREIGN KEY têm prioridade sobre palavras como
    # "liste", "schemas" e "tabelas", evitando cair por engano no inventário.
    if _is_catalog_fk_question(question):
        return _answer_catalog_foreign_keys(full_schema)

    # Inventário do banco: usa o catálogo consultado internamente, sem pedir
    # ao modelo que consulte information_schema (schema de sistema bloqueado).
    if _is_catalog_inventory_question(question):
        return _answer_catalog_inventory(full_schema)

    # Perguntas sobre estrutura, colunas, tipos e relacionamentos são respondidas
    # diretamente dos metadados já carregados; não passam pelo gerador Groq/SQL.
    if _is_catalog_detail_question(question):
        return _answer_catalog_detail(question, full_schema)

    # Comparação de valor_original e valor_atual: rotina determinística para
    # evitar SQL livre e consumo de tokens em uma auditoria financeira.
    if _is_receivable_value_comparison_question(question):
        return _answer_receivable_value_comparison(question, allowed_schemas)

    # Auditorias de títulos por ano usam SQL determinístico para evitar
    # prompts grandes e garantir reconciliação entre UF e total geral.
    if _is_receivables_audit_year_question(question):
        return _answer_receivables_audit_year(question, allowed_schemas)

    # Perguntas por UF sobre inadimplência/atraso têm prioridade sobre o resumo
    # financeiro geral: elas também mencionam títulos vencidos e em aberto.
    if _is_state_delinquency_question(question):
        return _answer_delinquency_by_state(question, allowed_schemas)

    # Saldos atuais de contas a receber: cálculo determinístico para impedir
    # que a IA reutilize o total em aberto como se fosse apenas o saldo não vencido.
    if _is_current_receivables_question(question):
        return _answer_current_receivables(allowed_schemas)

    # Comparação de faturamento mês a mês entre dois anos: cálculo determinístico.
    if _is_monthly_sales_comparison_question(question):
        return _answer_monthly_sales_comparison(question, allowed_schemas)

    # Análise integrada mensal: deve preceder rankings para que o ano (ex. 2025)
    # e a palavra "clientes" nunca desviem a pergunta para Top 5.
    if _is_integrated_monthly_sales_finance_question(question):
        return _answer_integrated_monthly_sales_finance(question, allowed_schemas)

    # Consultas críticas com esquema e regras já confirmados no projeto:
    # executadas diretamente, sem SQL inventado pela IA.
    if _is_payment_question(question):
        return _answer_payment_methods(question, allowed_schemas)

    if _is_supplier_top_question(question):
        return _answer_supplier_ranking(allowed_schemas)

    if _is_top_customer_question(question):
        return _answer_top_customers(question, allowed_schemas)

    # Auditoria de integridade das chaves antes das consultas genéricas.
    if _is_key_integrity_audit_question(question):
        return _answer_key_integrity_audit(allowed_schemas)

    # Auditoria explícita das vendas: duas consultas SELECT independentes,
    # sem JOIN no total-base e sem SQL composto/UNION gerado pelo Groq.
    if _is_historical_sales_audit_question(question):
        return _answer_historical_sales_audit(allowed_schemas)

    # Auditoria histórica básica de vendas: cálculo direto no PostgreSQL, sem Groq.
    # Evita rate limit e garante que totais e reconciliação sejam aritméticos.
    if _is_historical_sales_summary_question(question):
        return _answer_historical_sales_summary(allowed_schemas)

    # Top 5 vendedores por ano: consulta determinística evita aliases inválidos
    # gerados pelo modelo (por exemplo, interpretar nf como schema).
    top_sellers_year = _extract_top_sellers_year(question)
    if top_sellers_year is not None:
        deterministic_sql = _top_sellers_year_query(top_sellers_year)
        return _answer_top_sellers_year(
            top_sellers_year, deterministic_sql, allowed_schemas
        )

    # Ranking simples de vendedor por ano usa SQL determinístico, sem Groq.
    seller_year = _extract_top_seller_year(question)
    if seller_year is not None:
        deterministic_sql = _top_seller_year_query(seller_year)
        return _answer_top_seller_year(
            seller_year,
            deterministic_sql,
            allowed_schemas,
        )

    # Perguntas explícitas sobre quantos vendedores têm determinado nome
    # usam SQL determinístico, sem depender da interpretação livre do modelo.
    named_seller = _extract_named_seller_count(question)
    if named_seller:
        deterministic_sql = _identity_query_for_named_sellers(named_seller)
        executed_sql, columns, rows = _execute_read_only(
            deterministic_sql,
            allowed_schemas=allowed_schemas,
        )
        count = len(rows)
        if count == 0:
            answer = (
                f"Não encontrei vendedores com o nome **{named_seller}**. "
                "A contagem considera IDs com notas vinculadas a id_vendedor."
            )
        else:
            lines = [
                f"Encontrei **{count} vendedor(es)** com o nome "
                f"**{named_seller}**:"
            ]
            for row in rows:
                lines.append(
                    f"- **{row['nome']}** — ID **{row['id_pessoa']}** "
                    f"({row['total_notas']:,} notas fiscais)"
                )
            answer = "\n".join(lines)
        return answer, executed_sql, {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        }

    schema = _schema_for_question(full_schema, question)
    context = _compact_dashboard_context(context_builder, data_min, data_max)
    sql_text, usage_sql = _generate_sql_with_repair(
        question,
        schema,
        context,
        history,
        allowed_schemas=allowed_schemas,
    )
    sql_text = _normalize_name_equalities(sql_text)
    try:
        _validate_percentage_semantics(question, sql_text)
        sql, columns, rows = _execute_read_only(
            sql_text,
            allowed_schemas=allowed_schemas,
        )
    except Exception as database_error:
        # Primeiro tenta uma correção determinística para erro conhecido do
        # PostgreSQL: coluna escalar fora do GROUP BY em SELECT agregado.
        repaired_sql = _repair_scalar_aggregate_grouping(sql_text, database_error)
        if repaired_sql:
            _validate_percentage_semantics(question, repaired_sql)
            sql, columns, rows = _execute_read_only(
                repaired_sql,
                allowed_schemas=allowed_schemas,
            )
            sql_text = sql
        else:
            # Para outros erros, pede correção baseada no erro real e no catálogo.
            repaired_sql, usage_repair = _repair_sql_after_database_error(
                question=question,
                failed_sql=sql_text,
                database_error=database_error,
                full_schema=full_schema,
                fallback_schema=schema,
                context=context,
                allowed_schemas=allowed_schemas,
            )
            _validate_percentage_semantics(question, repaired_sql)
            sql, columns, rows = _execute_read_only(
                repaired_sql,
                allowed_schemas=allowed_schemas,
            )
            sql_text = sql
            usage_sql = {
                key: usage_sql.get(key, 0) + usage_repair.get(key, 0)
                for key in ("prompt_tokens", "completion_tokens", "total_tokens")
            }

    answer, usage_answer = _explain_result(question, sql, columns, rows)
    usage = {
        key: usage_sql.get(key, 0) + usage_answer.get(key, 0)
        for key in ("prompt_tokens", "completion_tokens", "total_tokens")
    }
    return answer, sql, usage


def renderizar_chatbot(
    preparar_contexto_chat=None,
    data_min=None,
    data_max=None,
    carregar_historico_completo_chat=None,
    preparar_contexto_historico_chat=None,
):
    """Assinatura compatível com as chamadas atuais de app.py."""
    from dotenv import load_dotenv
    load_dotenv()

    key = "insightsai_chat"
    if key not in st.session_state:
        st.session_state[key] = []

    col_info, col_action = st.columns([4, 1])
    with col_info:
        st.markdown("**Assistente InsightsAI · Analista de dados**")
        st.caption(
            "Consulta aos dados de todos os schemas de negócio acessíveis no PostgreSQL. "
            "Somente leitura; o banco executa os cálculos."
        )
    with col_action:
        if st.button("Limpar conversa", key="insightsai_limpar_chat", use_container_width=True):
            st.session_state[key] = []
            st.rerun()

    for message in st.session_state[key]:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if message.get("sql"):
                with st.expander("Ver SQL executado"):
                    st.code(message["sql"], language="sql")

    question = st.chat_input(
        "Pergunte sobre qualquer assunto disponível nas tabelas do banco de dados...",
        key="insightsai_pergunta",
    )

    if question:
        history = list(st.session_state[key])
        st.session_state[key].append({"role": "user", "content": question})

        with st.chat_message("user"):
            st.markdown(question)

        with st.chat_message("assistant"):
            try:
                with st.spinner("Consultando os dados no PostgreSQL..."):
                    answer, sql, usage = _answer(
                        question,
                        preparar_contexto_chat,
                        data_min,
                        data_max,
                        history,
                    )
                st.markdown(answer)
                with st.expander("Ver SQL executado"):
                    st.code(sql, language="sql")
                st.caption(
                    f"Consumo desta pergunta: {usage['total_tokens']:,} tokens "
                    f"(entrada: {usage['prompt_tokens']:,} · saída: "
                    f"{usage['completion_tokens']:,})."
                )
                st.session_state[key].append({
                    "role": "assistant",
                    "content": answer,
                    "sql": sql,
                })
            except Exception as error:
                safe_message = (
                    f"Não consegui concluir a consulta. **Detalhe técnico:** {error}\n\n"
                    "A consulta não foi executada se não passou pelas validações de segurança."
                )
                st.error(safe_message)
                st.session_state[key].append({
                    "role": "assistant",
                    "content": safe_message,
                })
