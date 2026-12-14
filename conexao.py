"""Conexão SQLAlchemy com o PostgreSQL local corporativo_local."""
import os
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

load_dotenv(override=True)

url = URL.create(
    drivername="postgresql+psycopg2",
    username=os.getenv("DB_USER", "postgres"),
    password=os.getenv("DB_PASSWORD", ""),
    host=os.getenv("DB_HOST", "localhost"),
    port=int(os.getenv("DB_PORT", "5432")),
    database="corporativo_local"
)

engine = create_engine(url, pool_pre_ping=True, pool_recycle=1800)
