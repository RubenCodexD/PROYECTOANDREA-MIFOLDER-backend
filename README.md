# Mi Folder · Backend (API)

API de **Mi Folder**, la guía para armar los folders de titulación en Kardex
(Ingeniería de Sistemas, UPEA). Hecha con **Python y Django**. Solo responde JSON en `/api/...`.

La página (React) está en el repositorio **mi-folder-frontend**. En desarrollo Vite reenvía
`/api` a este servidor y en producción lo hace nginx: el navegador ve un solo dominio, así que la
sesión y la protección CSRF funcionan sin CORS.

## Qué hace

- **Estudiantes:** guardan en su cuenta los documentos que ya tienen, las fechas de los que
  vencen y la etapa de su trámite. Pueden avisar a Kardex que pausaron su trámite y por qué.
- **Personal de Kardex:** edita la guía de requisitos (todos ven el cambio) y ve un panel con
  estadísticas y el **seguimiento** de cada estudiante: quién pausó su trámite, quién no avanza
  hace más de 30 días y a quién se le venció la tencia. También deja notas, da contraseñas nuevas
  y pone la **fecha límite del acto de colación**.

## Cómo correrlo en tu computadora

Necesitas **Python 3.12 o más nuevo** (`python --version`). Dentro de esta carpeta:

```
python -m venv .venv
.venv\Scripts\activate          (en Linux/Mac: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env          (en Linux/Mac: cp .env.example .env)
python manage.py migrate
python manage.py cargar_guia
python manage.py runserver
```

La API queda en http://127.0.0.1:8000/api/ . Para ver la página, corre también el frontend
(`npm run dev` en su repositorio) y abre http://localhost:5173.

No hace falta instalar ninguna base de datos: usa SQLite (`db.sqlite3`) mientras no pongas
`DATABASE_URL` o `TURSO_DATABASE_URL` en `.env`.

**Cuenta de Kardex inicial (solo en tu computadora):** `kardex@mifolder.test` / `kardex2026`.
Publicado (`DEBUG=false`), `cargar_guia` **no** crea la cuenta si `KARDEX_PASSWORD` falta, es la de
ejemplo o es débil: lo avisa en el registro (log) del servicio. El panel avisa mientras se siga
usando la contraseña de ejemplo.

**Importante:** `DEBUG` viene apagado si no lo pones. Por eso en tu computadora necesitas el `.env`
(copiado de `.env.example`, que trae `DEBUG=true`).

Para dar el rol `kardex` a otra cuenta ya creada:

```
python manage.py shell -c "from folder.models import Usuario; Usuario.objects.filter(email='correo@ejemplo.com').update(rol='kardex')"
```

## Pruebas

```
python manage.py test
```

## Cómo está organizado (para aprender)

| Carpeta / archivo | Qué hay ahí |
| --- | --- |
| `folder/urls.py` | Todas las direcciones de la API. **Empieza a leer por aquí.** |
| `folder/api/cuentas.py` | Ingresar, salir, registrarse y "Mi cuenta". |
| `folder/api/guia.py` | La guía de requisitos (leer y editar) y el conteo de cartas. |
| `folder/api/estudiante.py` | El avance del estudiante y el aviso de pausa de su trámite. |
| `folder/api/panel.py` | El panel de Kardex: estadísticas, seguimiento, notas, contraseñas, colación. |
| `folder/api/validar.py` | Validaciones pequeñas que usan todas las vistas. |
| `folder/permisos.py` | Quién entra a cada dirección (`@api(...)`) y el límite de pedidos por minuto. |
| `folder/models.py` | Las tablas como clases de Python. |
| `folder/forms.py` | Validación de formularios (registro, contraseñas, notas, colación). |
| `folder/calculos.py` | Las cuentas del panel: avance, vencimiento de la tencia, estudiantes "estancados". |
| `folder/datos/catalogo.json` | Los 38 requisitos iniciales. `cargar_guia` los carga solo la primera vez. |
| `folder/migrations/` | Cómo se crean las tablas (las genera Django con `makemigrations`). |
| `folder/tests.py` | Pruebas automáticas de la API. |
| `config/` | Configuración de Django (`settings.py`) y el conector de Turso. |
| `base_de_datos/` | Diagrama, diccionario de datos y archivos `.sql`. |

## La API

Todas las respuestas son JSON. Los errores llegan como `{"message": "...", "errores": ["..."]}`.
Los pedidos que cambian algo (POST, PUT, PATCH, DELETE) necesitan la cabecera `X-CSRFToken`
con el valor de la cookie `csrftoken` (la deja `GET /api/sesion`).

| Método y dirección | Quién | Para qué |
| --- | --- | --- |
| `GET /api/sesion` | todos | Quién inició sesión y los motivos de pausa. |
| `POST /api/sesion` · `DELETE /api/sesion` | todos | Ingresar · salir. |
| `POST /api/registro` | todos | Crear cuenta de estudiante. |
| `GET` / `PATCH /api/cuenta` · `POST /api/cuenta/clave` | con sesión | Mis datos · cambiar contraseña. |
| `GET /api/catalogo` | todos | La guía, el proceso, la versión de cada folder y la fecha de colación. |
| `PUT /api/catalogo/<folder>` | Kardex | Guardar un folder (manda la `version` que leyó). |
| `POST /api/cartas` | todos | Contar una carta generada (solo el tipo). |
| `GET` / `PUT /api/avance` | con sesión | Mi avance. |
| `POST /api/seguimiento` | con sesión | Pausar o retomar mi trámite. |
| `GET /api/panel?buscar=&pagina=` | Kardex | Estadísticas, seguimiento (50 por página) y últimos cambios de la guía. |
| `GET /api/panel/estudiantes/<id>` | Kardex | Ficha e historial de un estudiante. |
| `POST /api/panel/estudiantes/<id>/notas` · `/clave` | Kardex | Nota · contraseña nueva. |
| `PUT /api/panel/colacion` | Kardex | Fecha límite del acto de colación. |

`GET /` responde `{"estado": "ok"}`: sirve para revisar que el servidor está vivo.

## Base de datos

SQLite (`db.sqlite3`) en tu computadora, o **Turso** (SQLite en la nube) si pones
`TURSO_DATABASE_URL` y `TURSO_AUTH_TOKEN` en `.env`. El diagrama, el diccionario de datos, los archivos
`.sql` y los pasos para Turso están en [`base_de_datos/MODELO.md`](base_de_datos/MODELO.md).
El conector está en `config/turso/` (Python puro, sin instalar nada extra).

## Publicar en Render

1. Crea una base en **Turso** (o PostgreSQL).
2. Crea un **Web Service** con Docker desde este repositorio (usa el `Dockerfile`).
3. Variables de entorno del servicio:
   - `SECRET_KEY` (obligatoria).
   - `TURSO_DATABASE_URL` y `TURSO_AUTH_TOKEN` (o `DATABASE_URL` si usas PostgreSQL).
   - `KARDEX_EMAIL` y `KARDEX_PASSWORD` (segura: no la de ejemplo, no solo números, 8 caracteres o más).
   - `PROXIES_CONFIABLES`: cuántos proxies hay entre el visitante y Django, para que los límites de
     intentos de ingreso usen la IP real de cada persona. Con el frontend de nginx en Render suelen
     ser **2** (Render delante de nginx y Render delante del backend). Si no estás seguro, déjalo en
     `0`: funciona igual, solo que los límites se cuentan por correo y no por persona.
   - `CSRF_TRUSTED_ORIGINS` = la dirección pública del frontend, por ejemplo
     `https://mifolder.onrender.com`.
   - `DEBUG` ya viene en `false` en la imagen.
4. Al iniciar, el servicio crea o actualiza las tablas y carga la guía solo.
5. Copia la dirección de este servicio (por ejemplo `https://mifolder-api.onrender.com`): el
   frontend la necesita en su variable `BACKEND_URL`.

## Seguridad

- Contraseñas con hash (PBKDF2), protección CSRF en toda la API y consultas seguras (ORM) contra inyección SQL.
- Intentos de ingreso limitados: 5 por minuto por correo e IP, 30 cada 15 minutos por correo y 50 por
  minuto por IP. Alguien desde otra conexión ya no puede bloquear tu ingreso con 5 intentos.
- Contraseñas: mínimo 8 caracteres, no comunes, no solo números y no parecidas al nombre o correo.
- `DEBUG` apagado por defecto; la cuenta de Kardex nunca se crea con la contraseña de ejemplo al publicar.
- La API responde con `Content-Security-Policy: default-src 'none'`.
- Historial de cambios de la guía: quién cambió qué folder y cuándo (se ve en el panel).
- Las cartas y los avisos de pausa también tienen límite por minuto.
- Las cuentas nuevas siempre son de estudiante; el rol `kardex` solo se asigna desde la base de datos.
- Con `DEBUG=false` las cookies de sesión solo viajan por HTTPS.
- El récord académico nunca llega a este servidor: se lee en el navegador.
