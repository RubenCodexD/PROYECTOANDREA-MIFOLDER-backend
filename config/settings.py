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


DEBUG = os.environ.get('DEBUG', 'true').lower() in ('1', 'true', 'si', 'yes')
SECRET_KEY = os.environ.get('SECRET_KEY') or ('clave-solo-para-desarrollo' if DEBUG else None)
if not SECRET_KEY:
    raise ImproperlyConfigured('Falta SECRET_KEY en el entorno (obligatoria cuando DEBUG=false).')

# En Render el dominio llega en RENDER_EXTERNAL_HOSTNAME.
_render = os.environ.get('RENDER_EXTERNAL_HOSTNAME')
ALLOWED_HOSTS = lista('ALLOWED_HOSTS') + ([_render] if _render else [])
if DEBUG:
    ALLOWED_HOSTS += ['localhost', '127.0.0.1', '[::1]']
# Dirección pública del frontend (por ejemplo https://mifolder.onrender.com): el navegador manda
# los pedidos desde ahí y nginx los reenvía aquí, así que Django debe confiar en ese origen.
CSRF_TRUSTED_ORIGINS = lista('CSRF_TRUSTED_ORIGINS') + ([f'https://{_render}'] if _render else [])
if DEBUG:  # el servidor de desarrollo de Vite (npm run dev) reenvía /api a Django
    CSRF_TRUSTED_ORIGINS += ['http://localhost:5173', 'http://127.0.0.1:5173']

INSTALLED_APPS = [
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'folder',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'
WSGI_APPLICATION = 'config.wsgi.application'
APPEND_SLASH = False

TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': ['django.template.context_processors.request']},
}]

# SQLite por defecto (db.sqlite3, sin instalar nada).
# Con TURSO_DATABASE_URL se usa Turso (la misma base SQLite, pero en la nube).
# Con DATABASE_URL se usa otra base (por ejemplo, PostgreSQL).
# "manage.py test" siempre usa SQLite local: las pruebas nunca tocan Turso.
TURSO_DATABASE_URL = os.environ.get('TURSO_DATABASE_URL', '').strip()
if TURSO_DATABASE_URL and sys.argv[1:2] != ['test']:
    DATABASES = {'default': {
        'ENGINE': 'config.turso',
        'NAME': TURSO_DATABASE_URL,
        'OPTIONS': {'auth_token': os.environ.get('TURSO_AUTH_TOKEN', '').strip()},
        'CONN_MAX_AGE': 600,
    }}
else:
    DATABASES = {'default': dj_database_url.config(
        default=f'sqlite:///{BASE_DIR / "db.sqlite3"}', conn_max_age=600)}
    if DATABASES['default']['ENGINE'] == 'django.db.backends.sqlite3':
        # Si dos pedidos escriben a la vez, el segundo espera su turno (hasta 20 s)
        # en lugar de fallar con "database is locked".
        DATABASES['default']['OPTIONS'] = {'transaction_mode': 'IMMEDIATE', 'timeout': 20}

AUTH_USER_MODEL = 'folder.Usuario'
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
     'OPTIONS': {'min_length': 8}},
]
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
