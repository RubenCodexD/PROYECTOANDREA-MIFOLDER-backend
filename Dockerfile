# Imagen del backend de Mi Folder (API) para Render o cualquier servicio con Docker.
# 1) Compila el conector de MySQL (mysqlclient) con las herramientas de compilación.
FROM python:3.13-slim AS compilar
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential pkg-config default-libmysqlclient-dev \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip wheel --no-cache-dir --wheel-dir /ruedas -r requirements.txt

# 2) Imagen final: solo la librería de MySQL que hace falta para correr (sin compiladores).
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DEBUG=false
RUN apt-get update && apt-get install -y --no-install-recommends libmariadb3 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=compilar /ruedas /ruedas
RUN pip install --no-cache-dir /ruedas/* && rm -rf /ruedas
COPY . .

# Al arrancar: crea o actualiza las tablas, carga la guía y la cuenta de Kardex, e inicia el servidor.
# Un solo proceso con varios hilos: así el límite de intentos de ingreso se cuenta bien
# (los intentos se guardan en la memoria de ese proceso).
CMD python manage.py migrate --noinput && python manage.py cargar_guia && \
    gunicorn config.wsgi --bind 0.0.0.0:${PORT:-8000} --workers 1 --threads 4
