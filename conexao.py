
"""Conexão SQLAlchemy com PostgreSQL local ou Neon."""

import os
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

# Carrega o .env sem sobrescrever variáveis do ambiente de hospedagem.
load_dotenv(override=False)

# Verifica se existe uma conexão configurada para a nuvem.
DATABASE_URL = os.getenv("DATABASE_URL")

if DATABASE_URL:
    # Conexão com Neon
    url = DATABASE_URL

    # Garante o uso do driver psycopg2.
    if url.startswith("postgres://"):
        url = url.replace(
            "postgres://",
            "postgresql+psycopg2://",
            1
        )
    elif url.startswith("postgresql://"):
        url = url.replace(
            "postgresql://",
            "postgresql+psycopg2://",
            1
        )

else:
    # Conexão com PostgreSQL local
    url = URL.create(
        drivername="postgresql+psycopg2",
        username=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD", ""),
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        database=os.getenv("DB_NAME", "corporativo_local")
    )

# Cria o mecanismo de conexão.
engine = create_engine(
    url,
    pool_pre_ping=True,
    pool_recycle=1800
)
