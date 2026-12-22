"""Configuración del backend de Mi Folder. Los valores sensibles se leen del archivo .env (ver .env.example).

El backend solo responde JSON en /api/... . La página (React) vive en su propio repositorio:
en desarrollo Vite reenvía /api a este servidor y en producción lo hace nginx (mismo dominio).
"""
import os
import sys
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent  # carpeta del repositorio del backend
load_dotenv(BASE_DIR / '.env')


def lista(nombre):
    return [x.strip() for x in os.environ.get(nombre, '').split(',') if x.strip()]


# Modo desarrollo SOLO si se pide (DEBUG=true en .env). Si falta la variable, queda apagado:
# así un servidor mal configurado nunca muestra errores internos a los visitantes.
DEBUG = os.environ.get('DEBUG', 'false').lower() in ('1', 'true', 'si', 'yes')
PRUEBAS = sys.argv[1:2] == ['test']
SECRET_KEY = os.environ.get('SECRET_KEY') or ('clave-solo-para-desarrollo' if DEBUG or PRUEBAS else None)
if not SECRET_KEY:
    raise ImproperlyConfigured(
        'Falta SECRET_KEY. En tu computadora copia .env.example como .env (trae DEBUG=true); '
        'en el servidor pon una SECRET_KEY propia.')

# En Render el dominio llega en RENDER_EXTERNAL_HOSTNAME.
_render = os.environ.get('RENDER_EXTERNAL_HOSTNAME')
ALLOWED_HOSTS = lista('ALLOWED_HOSTS') + ([_render] if _render else [])
if DEBUG:
    ALLOWED_HOSTS += ['localhost', '127.0.0.1', '[::1]']
# Dirección pública del frontend (por ejemplo https://mifolder.onrender.com): el navegador manda
# los pedidos desde ahí y nginx los reenvía aquí, así que Django debe confiar en ese origen.
CSRF_TRUSTED_ORIGINS = lista('CSRF_TRUSTED_ORIGINS') + ([f'https://{_render}'] if _render else [])
if DEBUG:  # el servidor de desarrollo de Vite (npm run dev) reenvía /api a Django
    CSRF_TRUSTED_ORIGINS += ['http://localhost:5173', 'http://127.0.0.1:5173',
                             'http://localhost:4173', 'http://127.0.0.1:4173']  # npm run preview

INSTALLED_APPS = [
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'folder',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'folder.proxy.SoloDesdeLaPagina',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'django.middleware.csp.ContentSecurityPolicyMiddleware',
]
# La API solo devuelve JSON: el navegador no debe cargar ni ejecutar nada desde sus respuestas.
# (La política de la página está en el nginx del frontend.)
SECURE_CSP = {'default-src': ["'none'"], 'frame-ancestors': ["'none'"]}

# Tamaño máximo de un pedido. El más grande es publicar una convocatoria: 3 MB de archivo (4 MB en base64) y su portada.
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

ROOT_URLCONF = 'config.urls'
WSGI_APPLICATION = 'config.wsgi.application'
APPEND_SLASH = False

TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': ['django.template.context_processors.request']},
}]

# Base de datos:
# - DATABASE_URL=mysql://usuario:clave@host:3306/mi_folder  -> MySQL (la base oficial publicada).
# - Sin DATABASE_URL -> SQLite local (db.sqlite3), para programar sin instalar nada.
# - TURSO_DATABASE_URL -> Turso (SQLite en la nube), la opción del proyecto original.
# "manage.py test" siempre usa SQLite local: las pruebas nunca tocan la base real.
TURSO_DATABASE_URL = os.environ.get('TURSO_DATABASE_URL', '').strip()
if TURSO_DATABASE_URL and sys.argv[1:2] != ['test']:
    DATABASES = {'default': {
        'ENGINE': 'config.turso',
        'NAME': TURSO_DATABASE_URL,
        'OPTIONS': {'auth_token': os.environ.get('TURSO_AUTH_TOKEN', '').strip()},
        'CONN_MAX_AGE': 600,
    }}
else:
    # Si DATABASE_URL está vacía (como en .env.example) también se usa SQLite local.
    _url = '' if PRUEBAS else os.environ.get('DATABASE_URL', '').strip()
    DATABASES = {'default': dj_database_url.parse(_url or f'sqlite:///{BASE_DIR / "db.sqlite3"}',
                                                  conn_max_age=600, conn_health_checks=True)}
    if DATABASES['default']['ENGINE'] == 'django.db.backends.mysql':
        # utf8mb4: tildes, ñ y emojis. Modo estricto: MySQL rechaza datos que no caben en vez
        # de recortarlos en silencio.
        DATABASES['default']['OPTIONS'] = {
            'charset': 'utf8mb4',
            'init_command': "SET sql_mode='STRICT_TRANS_TABLES'",
        }
        if os.environ.get('MYSQL_SSL', '').strip().lower() == 'true':
            # Si la base está en otro servidor (en la nube), la conexión va cifrada.
            DATABASES['default']['OPTIONS']['ssl_mode'] = 'REQUIRED'
    elif DATABASES['default']['ENGINE'] == 'django.db.backends.postgresql':
        # PostgreSQL (Supabase, Neon o tu propio servidor). Si está en otro servidor, la conexión va cifrada.
        if os.environ.get('POSTGRES_SSL', '').strip().lower() == 'true':
            DATABASES['default']['OPTIONS'] = {'sslmode': 'require'}
        if os.environ.get('POSTGRES_POOLER_TRANSACCION', '').strip().lower() == 'true':
            # Pooler en modo "transacción" (puerto 6543 de Supabase): no admite cursores del lado del servidor
            # y la conexión no se puede reutilizar entre pedidos.
            DATABASES['default']['DISABLE_SERVER_SIDE_CURSORS'] = True
            DATABASES['default']['CONN_MAX_AGE'] = 0
            DATABASES['default']['CONN_HEALTH_CHECKS'] = False
    elif DATABASES['default']['ENGINE'] == 'django.db.backends.sqlite3':
        # Si dos pedidos escriben a la vez, el segundo espera su turno (hasta 20 s)
        # en lugar de fallar con "database is locked".
        DATABASES['default']['OPTIONS'] = {'transaction_mode': 'IMMEDIATE', 'timeout': 20}

AUTH_USER_MODEL = 'folder.Usuario'
# Contraseñas: mínimo 8 caracteres, distintas del nombre o correo, no de la lista de
# contraseñas más comunes (como "password" o "12345678") y no solo números.
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
     'OPTIONS': {'user_attributes': ['email', 'nombre']}},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
     'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]
# Cuántos proxies de confianza hay delante de Django (para saber la IP real del visitante en
# los límites de intentos). 0 = usar la dirección de la conexión. Ver README ("Publicar").
PROXIES_CONFIABLES = int(os.environ.get('PROXIES_CONFIABLES', '0') or 0)
# Clave que comparten este servidor y el Worker de Cloudflare (ver folder/proxy.py y DESPLIEGUE.md). Con ella, la IP
# del visitante la dice el Worker y PROXIES_CONFIABLES ya no se usa. Vacía = apagado.
PROXY_CLAVE = os.environ.get('PROXY_CLAVE', '').strip()
# Los contadores de intentos van en su propia caché, con mucho lugar. La caché de fábrica guarda solo 300 datos: con
# muchas visitas se borraban los contadores y el límite de intentos volvía a cero.
CACHES = {
    'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'general',
                'OPTIONS': {'MAX_ENTRIES': 20_000}},
    'intentos': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'intentos',
                 'OPTIONS': {'MAX_ENTRIES': 100_000}},
}
# ID de cliente de "Ingresar con Google" (Google Cloud Console). Vacío = el botón no aparece.
GOOGLE_CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID', '').strip()

# Contraseña pública de ejemplo de la cuenta de Kardex: el panel avisa si todavía se usa.
CLAVE_KARDEX_EJEMPLO = 'kardex2026'

# Sesión: dura 2 horas sin actividad (con "Recordarme" se amplía a 30 días al ingresar).
SESSION_COOKIE_AGE = 60 * 60 * 2
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_SAMESITE = 'Lax'
# El JavaScript de la página lee la cookie csrftoken y la manda en la cabecera X-CSRFToken.
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SAMESITE = 'Lax'
CSRF_FAILURE_VIEW = 'folder.permisos.csrf_fallido'

if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = 'same-origin'

LANGUAGE_CODE = 'es'
TIME_ZONE = 'America/La_Paz'
USE_I18N = True
USE_TZ = True

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
