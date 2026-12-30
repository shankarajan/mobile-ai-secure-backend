FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY gateway gateway
COPY examples/templates.json examples/templates.json
RUN useradd --no-create-home app
USER app
CMD exec gunicorn --bind :${PORT:-8080} --workers 1 --threads 8 --timeout 90 "gateway.app:create()"
