# Imagen del backend de Mi Folder (API) para Render o cualquier servicio con Docker.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DEBUG=false
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# Al arrancar: crea o actualiza las tablas, carga la guía y la cuenta de Kardex, e inicia el servidor.
# Un solo proceso con varios hilos: así el límite de intentos de ingreso se cuenta bien
# (los intentos se guardan en la memoria de ese proceso).
CMD python manage.py migrate --noinput && python manage.py cargar_guia && \
    gunicorn config.wsgi --bind 0.0.0.0:${PORT:-8000} --workers 1 --threads 4
