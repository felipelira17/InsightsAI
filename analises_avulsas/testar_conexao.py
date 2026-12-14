
from sqlalchemy import text
from conexao import engine

try:
    with engine.connect() as conexao:
        resultado = conexao.execute(
            text("SELECT version()")
        )

        print("Conexão realizada com sucesso!")
        print(resultado.scalar())

except Exception as erro:
    print("Erro ao conectar:", erro)
