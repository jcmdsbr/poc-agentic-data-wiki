FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Usuário sem privilégios de root
RUN useradd -m appuser && chown -R appuser /app
USER appuser

ENTRYPOINT ["python", "workflow.py"]
# Passe o caminho do DDL como argumento:
#   docker run --env-file .env poc-wiki-dados ddl/exemplo.sql
CMD []
