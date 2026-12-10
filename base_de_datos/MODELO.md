# Modelo de la base de datos · Mi Folder

La base es **SQLite**. En tu computadora vive en `db.sqlite3`; en la nube puede vivir en
**Turso**, que también es SQLite (libSQL), así que las tablas son exactamente las mismas.

| Archivo | Para qué |
| --- | --- |
| `MODELO.md` | Este documento: diagrama y diccionario de datos. |
| `esquema.sql` | Solo las tablas (vacías). |
| `mi_folder.sql` | Base completa: tablas + la guía de 38 requisitos + la cuenta de Kardex. |
| `../db.sqlite3` | La misma base completa, lista para usar con `python manage.py runserver`. |

Las tablas se definen en `folder/models.py`; los archivos `.sql` salen de las migraciones
(`python manage.py migrate` + `python manage.py cargar_guia`). Si cambias un modelo, crea la migración
con `python manage.py makemigrations` y vuelve a aplicarla con `migrate` (en SQLite o en Turso).

## Diagrama entidad-relación

```mermaid
erDiagram
    folder_usuario ||--o| folder_avance : "tiene (0 o 1)"
    folder_usuario ||--o{ folder_seguimiento : "tiene historial"
    folder_nivel ||--o{ folder_requisito : "pide"
    folder_usuario |o--o{ folder_cambioguia : "editó la guía"

    folder_usuario {
        integer id PK
        varchar(128) password "hash PBKDF2"
        datetime last_login "puede ser NULL"
        varchar(160) email UK "se ingresa con el correo"
        varchar(120) nombre
        varchar(40) registro_universitario
        varchar(20) rol "estudiante | kardex"
        datetime creado
    }
    folder_avance {
        integer id PK
        bigint usuario_id FK, UK
        varchar(20) nivel "azul | naranja | crema_ts | crema_lic"
        text marcados "JSON"
        text no_aplica "JSON"
        text tramite "JSON"
        text fechas "JSON"
        datetime actualizado
    }
    folder_seguimiento {
        integer id PK
        bigint usuario_id FK
        varchar(12) autor "estudiante | kardex"
        varchar(20) motivo
        text detalle
        datetime creado
    }
    folder_nivel {
        varchar(20) clave PK "azul | naranja | crema_ts | crema_lic"
        text proceso "¿Qué sigue después?"
        integer version "sube en 1 al guardar"
    }
    folder_requisito {
        integer id PK
        varchar(20) nivel_id FK
        varchar(100) codigo "único por nivel"
        smallint orden
        varchar(160) titulo
        text descripcion
        varchar(400) donde
        text como
        varchar(150) costo
        varchar(150) tiempo
        text revisar
        text condicion
        varchar(10) vigencia "'' | gestion"
        varchar(400) fuente
        date fecha
        bool verificado
    }
    folder_carta {
        integer id PK
        varchar(20) tipo
        datetime creado
    }
    folder_colacion {
        integer id PK "siempre 1"
        date fecha "puede ser NULL"
        varchar(150) texto
    }
```

`folder_carta` y `folder_colacion` no se relacionan con otras tablas: `Carta` guarda solo el tipo y
la fecha (ningún dato personal) y `Colacion` tiene una sola fila.

## Diccionario de datos

### `folder_usuario` (modelo `Usuario`)
Cuentas de estudiantes y del personal de Kardex.

| Columna | Tipo | Reglas |
| --- | --- | --- |
| `id` | integer | Clave primaria, autoincremental. |
| `password` | varchar(128) | Contraseña con hash (nunca en texto plano). |
| `last_login` | datetime | Último ingreso. Puede ser NULL. |
| `email` | varchar(160) | **Único.** Se guarda en minúsculas. |
| `nombre` | varchar(120) | Nombres y apellidos. |
| `registro_universitario` | varchar(40) | Opcional (texto vacío). |
| `rol` | varchar(20) | `estudiante` (por defecto) o `kardex`. |
| `creado` | datetime | Fecha de registro. |

### `folder_avance` (modelo `Avance`)
Lo que cada estudiante marcó. Uno por usuario (relación 1 a 1).

| Columna | Tipo | Reglas |
| --- | --- | --- |
| `id` | integer | Clave primaria. |
| `usuario_id` | bigint | FK → `folder_usuario.id`, **única**. Se borra con el usuario. |
| `nivel` | varchar(20) | Folder en el que está (`azul` por defecto). |
| `marcados` | text (JSON) | `{ "codigo": true }` documentos que ya tiene. |
| `no_aplica` | text (JSON) | Documentos que no le corresponden. |
| `tramite` | text (JSON) | Etapa del trámite y pausa. |
| `fechas` | text (JSON) | Fecha en que sacó los documentos que vencen. |
| `actualizado` | datetime | Se actualiza solo al guardar. |

### `folder_seguimiento` (modelo `Seguimiento`)
Historial: pausas del estudiante, cuándo retoma y notas de Kardex.

| Columna | Tipo | Reglas |
| --- | --- | --- |
| `id` | integer | Clave primaria. Se lista del más nuevo al más viejo. |
| `usuario_id` | bigint | FK → `folder_usuario.id`. Se borra con el usuario. Con índice. |
| `autor` | varchar(12) | `estudiante` o `kardex`. |
| `motivo` | varchar(20) | `dinero`, `tiempo`, `documento`, `requisito`, `kardex`, `vencido`, `otro`, `retomado` o `nota`. |
| `detalle` | text | Opcional. |
| `creado` | datetime | Fecha del registro. |

### `folder_nivel` (modelo `Nivel`)
Los cuatro folders.

| Columna | Tipo | Reglas |
| --- | --- | --- |
| `clave` | varchar(20) | Clave primaria: `azul`, `naranja`, `crema_ts`, `crema_lic`. |
| `proceso` | text | Texto de "¿Qué sigue después?". |
| `version` | integer | Empieza en 1 y sube cada vez que Kardex guarda el folder. Si dos personas editan a la vez, la segunda recibe un aviso en lugar de borrar los cambios de la primera. |

### `folder_requisito` (modelo `Requisito`)
Cada documento que se pide en un folder (38 al inicio).

| Columna | Tipo | Reglas |
| --- | --- | --- |
| `id` | integer | Clave primaria. |
| `nivel_id` | varchar(20) | FK → `folder_nivel.clave`. Con índice. |
| `codigo` | varchar(100) | Identificador del documento. **Único junto con `nivel_id`** (`requisito_unico`). |
| `orden` | smallint | Orden dentro de la carpeta (≥ 0). |
| `titulo`, `descripcion`, `donde`, `como`, `revisar` | texto | Obligatorios. |
| `costo`, `tiempo`, `condicion` | texto | Opcionales. |
| `vigencia` | varchar(10) | Vacío (no vence) o `gestion` (vale hasta el 31 de diciembre). |
| `fuente` | varchar(400) | De dónde sale la información. |
| `fecha` | date | Fecha en que se revisó la información. |
| `verificado` | bool | Si Kardex confirmó el dato. |

### `folder_cambioguia` (modelo `CambioGuia`)
Historial de cambios de la guía. Una fila cada vez que Kardex guarda un folder con cambios.

| Columna | Tipo | Reglas |
| --- | --- | --- |
| `id` | integer | Clave primaria. Se lista del más nuevo al más viejo. |
| `usuario_id` | bigint | FK → `folder_usuario.id`. Si se borra la cuenta queda en NULL (el historial no se pierde). |
| `nombre` | varchar(120) | Nombre de quien hizo el cambio (copia, por si se borra la cuenta). |
| `nivel` | varchar(20) | Folder que cambió (`azul`, `naranja`, `crema_ts`, `crema_lic`). |
| `version` | integer | Versión del folder después del cambio. |
| `resumen` | text | Qué cambió: requisitos agregados, quitados, editados, orden y "¿Qué sigue después?". |
| `creado` | datetime | Fecha y hora del cambio. |

### `folder_carta` (modelo `Carta`)
Contador de cartas generadas. `tipo`: `cert_ts`, `cert_lic`, `res_ts`, `mod_ts`, `mod_lic`.

### `folder_colacion` (modelo `Colacion`)
Una sola fila (`id = 1`) con la fecha límite del acto de colación y un texto.

### Tablas de Django
`django_migrations` (migraciones aplicadas), `django_session` (sesiones abiertas),
`django_content_type`, `auth_permission`, `auth_group`, `auth_group_permissions`.
Las crea `python manage.py migrate`; no hace falta tocarlas.

## Conectar con Turso

El proyecto ya trae el conector (`config/turso/`): no hay que instalar nada más.
Se activa solo cuando `.env` tiene `TURSO_DATABASE_URL`. Los comandos `python manage.py ...` se ejecutan dentro de la carpeta del backend.

1. Instala la CLI de Turso y entra a tu cuenta (`turso auth login`). En Windows la CLI corre dentro de WSL.
2. Crea la base. Elige **una** de estas formas:
   - Vacía, y que Django cree las tablas (recomendado):
     ```
     turso db create mi-folder
     ```
     y luego, con el paso 4 listo: `python manage.py migrate` y `python manage.py cargar_guia`.
   - Subiendo esta base SQLite tal cual (con la guía y la cuenta de Kardex):
     ```
     turso db create mi-folder --from-file db.sqlite3
     ```
   - Desde el archivo SQL: `turso db shell mi-folder < base_de_datos/mi_folder.sql`
3. Saca la URL y un token:
   ```
   turso db show mi-folder --url
   turso db tokens create mi-folder
   ```
4. Ponlos en `.env`:
   ```
   TURSO_DATABASE_URL=libsql://mi-folder-tuusuario.turso.io
   TURSO_AUTH_TOKEN=eyJhbGciOi...
   ```
5. `python manage.py runserver`: la página ya guarda en Turso. Para volver a SQLite local, deja
   `TURSO_DATABASE_URL` vacío.

**Pasar los datos que ya tienes en tu `db.sqlite3` local a Turso** (cuentas y avances):
con `.env` sin Turso ejecuta
`python manage.py dumpdata folder --indent 2 -o datos.json`; luego pon la URL y el token de Turso en `.env`,
ejecuta `python manage.py migrate` y después `python manage.py loaddata datos.json`
(en una base de Turso recién creada, **sin** `cargar_guia`: la guía y la cuenta de Kardex ya vienen en `datos.json`).
Otra forma más simple: `turso db create mi-folder --from-file db.sqlite3` sube tu archivo local completo.

**Notas:**
- `python manage.py test` siempre usa SQLite local: las pruebas nunca tocan tu base de Turso.
- En Render (o Docker) basta con poner `TURSO_DATABASE_URL` y `TURSO_AUTH_TOKEN` en las variables de entorno.
- La cuenta inicial de Kardex es `kardex@mifolder.test` / `kardex2026`: cámbiala antes de publicar.
