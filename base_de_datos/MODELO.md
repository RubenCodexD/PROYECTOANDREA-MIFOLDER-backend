# Modelo de la base de datos · Mi Folder

La beta publicada usa **PostgreSQL** (Supabase). También funciona con **MySQL 8**. Para programar, en tu
computadora puede ser **SQLite** (`db.sqlite3`, sin instalar nada) o **Turso** (SQLite en la nube). Las tablas
son las mismas en todas porque las crea Django desde `folder/models.py`.

| Archivo | Para qué |
| --- | --- |
| `MODELO.md` | Este documento: diagrama y diccionario de datos. |
| `mysql/crear_base.sql` | Crea la base `mi_folder` y su usuario en MySQL (ejecutar una vez como root). |
| `mysql/esquema_mysql.sql` | Las tablas en SQL de MySQL, para revisarlas en Toad (las crea `migrate`). |
| `mysql/generar_esquema.py` | Vuelve a generar `esquema_mysql.sql` sin necesitar un servidor MySQL. |
| `esquema.sql` | Solo las tablas en SQL de SQLite (vacías). |
| `mi_folder.sql` | Base SQLite completa: tablas + la guía de 38 requisitos, sin cuentas (la del técnico la crea `cargar_guia`). |
| `../db.sqlite3` | Tu base local. No está en GitHub: la crean `migrate` y `cargar_guia`. |

Las tablas se definen en `folder/models.py`; los archivos `.sql` salen de las migraciones
(`python manage.py migrate` + `python manage.py cargar_guia`). Si cambias un modelo, crea la migración
con `python manage.py makemigrations`, aplícala con `migrate` (en MySQL, SQLite o Turso) y vuelve a
generar el esquema de MySQL con `python base_de_datos/mysql/generar_esquema.py`.

## Diagrama entidad-relación

```mermaid
erDiagram
    folder_usuario ||--o| folder_avance : "tiene (0 o 1)"
    folder_usuario ||--o{ folder_seguimiento : "tiene historial"
    folder_nivel ||--o{ folder_requisito : "pide"
    folder_usuario |o--o{ folder_cambioguia : "editó la guía"
    folder_usuario |o--o{ folder_cambiopersonal : "hizo el cambio (técnico)"
    folder_usuario |o--o{ folder_cambiopersonal : "recibió el cambio (personal)"
    folder_usuario |o--o{ folder_recepcion : "registró (auxiliar)"

    folder_usuario {
        integer id PK
        varchar(128) password "hash PBKDF2"
        datetime last_login "puede ser NULL"
        varchar(160) email UK "se ingresa con el correo"
        varchar(120) nombre
        varchar(40) registro_universitario
        varchar(20) rol "estudiante | kardex | auxiliar | consultor | becario"
        json permisos "lista: ver_panel, notas, claves, guia, colacion"
        bool is_active "false = cuenta desactivada"
        bool debe_cambiar_clave
        varchar(80) cargo_texto "cómo sale en el pie"
        datetime creado
    }
    folder_recepcion {
        integer id PK
        varchar(160) nombre
        varchar(20) ci
        varchar(4) expedido
        varchar(20) ru
        varchar(20) tipo "azul | naranja | crema_ts | crema_lic"
        json documentos "checks: entregado | no_aplica | falta"
        text observaciones
        datetime recibido "hora de recepción"
        datetime completo_desde
        bigint registrado_por_id FK
        varchar(120) registrado_nombre
        varchar(120) revisado_nombre
        datetime actualizado
    }
    folder_cambiopersonal {
        integer id PK
        bigint usuario_id FK "quién hizo el cambio"
        varchar(120) nombre
        bigint persona_id FK "a quién"
        varchar(120) persona_nombre
        text resumen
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
        varchar(120) autor_nombre "quién del personal"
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
| `rol` | varchar(20) | `estudiante` (por defecto), `kardex` (Técnico Académico de Kardex), `auxiliar`, `consultor` o `becario`. |
| `permisos` | json | Solo para auxiliar, consultor y becario: lista con `ver_panel`, `notas`, `claves`, `guia`, `colacion`, `recepcion`, `comunicar`, `informes`, `documentos`. El técnico los marca en "Personal y permisos". El técnico tiene todos sin necesitar esta lista. |
| `is_active` | bool | `true` por defecto. `false` = el técnico desactivó la cuenta: no puede ingresar y pierde su sesión. |
| `cargo_texto` | varchar(80) | Opcional: cómo sale su cargo en el pie (por ejemplo "Consultora Kardex"). Vacío = el nombre del cargo. |
| `debe_cambiar_clave` | bool | `true` cuando el técnico le dio la contraseña; vuelve a `false` cuando la persona la cambia. |
| `telefono` | varchar(20) | Celular de 8 dígitos (sin +591) para avisarle de su trámite. Vacío si no lo escribió. |
| `contacto_aceptado` | datetime | Cuándo aceptó que Kardex lo contacte. NULL si no. |
| `google_sub` | varchar(64) | **Único**, puede ser NULL. Identificador de su cuenta de Google si ingresa con Google (solo estudiantes). |
| `ru_vinculado` | varchar(20) | R.U. que Kardex comprobó con el carnet (solo números, con índice). La cuenta ve su trámite mientras sea igual a su R.U. |
| `vinculado`, `vinculado_nombre` | datetime, varchar(120) | Cuándo y quién lo comprobó. |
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
| `autor` | varchar(12) | `estudiante` o `kardex` (cualquier persona del personal). |
| `autor_nombre` | varchar(120) | Nombre de quien del personal escribió la nota (vacío en notas antiguas o del estudiante). |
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

### `folder_cambiopersonal` (modelo `CambioPersonal`)
Historial del personal: una fila cada vez que el técnico crea una cuenta, cambia cargo o permisos,
da una contraseña nueva o desactiva / activa una cuenta.

| Columna | Tipo | Reglas |
| --- | --- | --- |
| `id` | integer | Clave primaria. Se lista del más nuevo al más viejo. |
| `usuario_id` | bigint | FK → `folder_usuario.id` (el técnico). NULL si se borra la cuenta. |
| `nombre` | varchar(120) | Nombre del técnico (copia). |
| `persona_id` | bigint | FK → `folder_usuario.id` (la persona del personal). NULL si se borra la cuenta. |
| `persona_nombre` | varchar(120) | Nombre de la persona (copia). |
| `resumen` | text | Qué cambió, por ejemplo "Permisos: ver el panel, escribir notas…". |
| `creado` | datetime | Fecha y hora del cambio. |

### `folder_recepcion` (modelo `Recepcion`)
Folders recibidos en Kardex. Los registra el auxiliar de Kardex; el técnico ve todos.

| Columna | Tipo | Reglas |
| --- | --- | --- |
| `id` | integer | Clave primaria. Se lista de la recepción más nueva a la más vieja. |
| `nombre` | varchar(160) | Apellidos y nombres del estudiante, en mayúsculas. |
| `ci` | varchar(20) | C.I. (números, con complemento opcional: `1234567-1A`). Con índice. |
| `expedido` | varchar(4) | `LP`, `OR`, `CB`, `SC`, `PT`, `CH`, `TJ`, `BN` o `PD`. |
| `ru` | varchar(20) | R.U. (solo números). Con índice. No se repite el mismo R.U. con el mismo tipo. |
| `tipo` | varchar(20) | `azul` (Técnico Superior), `naranja` (Licenciatura), `crema_ts` (Modalidad TS), `crema_lic` (Modalidad Lic.). |
| `documentos` | json | Lista copiada de la guía al recibir: `[{"codigo", "titulo", "estado"}]`, estado `entregado`, `no_aplica` o `falta`. |
| `observaciones` | text | Opcional. |
| `recibido` | datetime | **Hora de recepción** (la del registro, o la que se indique de los últimos 7 días). |
| `completo_desde` | datetime | Cuándo quedó sin documentos en `falta`. NULL si aún falta algo. |
| `registrado_por_id` | bigint | FK → `folder_usuario.id` (quien registró). NULL si se borra la cuenta. |
| `registrado_nombre`, `revisado_nombre` | varchar(120) | Quién registró y quién hizo la última revisión (copias). |
| `actualizado` | datetime | Última revisión. |
| `version` | integer | Sube en 1 con cada cambio: si dos personas revisan el mismo folder, la segunda recibe un aviso. |
| `requisito` | varchar(20) | `ts_monografia`, `ts_directo` o `licenciatura` (lo confirmado al recibir). |
| `despachado`, `despachado_nombre` | datetime, varchar(120) | Cuándo se entregó con carta de conformidad y quién. |
| `etapa` | varchar(20) | Dónde está el trámite: `kardex` (por defecto), `registros`, `vicerrectorado`, `listo` (volvió a Kardex: puede recogerlo) o `entregado` (solo al despachar con la carta). |
| `codigo_seguimiento` | varchar(40) | Código que da Registros y Admisiones (puede estar vacío). |
| `telefono` | varchar(20) | Celular de contacto anotado en la recepción; vacío = se usa el de la cuenta del estudiante. |

### `folder_movimientorecepcion` (modelo `MovimientoRecepcion`) y `folder_avisorecepcion` (modelo `AvisoRecepcion`)
Historial de cada recepción. `folder_movimientorecepcion`: un renglón por cada cambio de etapa o de código
(`recepcion_id`, `etapa`, `codigo`, `nota`, `nombre` de quien lo hizo, `creado`). `folder_avisorecepcion`: cada vez
que alguien del personal avisó al estudiante o anotó algo sobre su comunicación (`canal` whatsapp, correo, llamada o
presencial; `motivo` codigo, recoger, otro, volvio u observacion; `nota` opcional; `nombre`, `creado`). Se borran junto con la recepción.

### `folder_logokardex` (modelo `LogoKardex`)
Logo propio de Kardex (una sola fila, `id = 1`). Si no hay fila, se muestra el logo que trae la página.

| Columna | Tipo | Reglas |
| --- | --- | --- |
| `id` | integer | Siempre 1. |
| `imagen` | blob (longblob en MySQL) | Los bytes de la imagen (PNG, JPG o WebP; máximo 600 KB). |
| `tipo` | varchar(20) | `image/png`, `image/jpeg` o `image/webp`. |
| `actualizado` | datetime | Cambia al subir otro logo. |
| `subido_nombre` | varchar(120) | Quién lo subió. |

### `folder_convocatoria` (modelo `Convocatoria`)
Convocatorias que publica el personal y ve todo el mundo (máximo 60, para cuidar el espacio de la base).

| Columna | Tipo | Reglas |
| --- | --- | --- |
| `titulo` | varchar(160) | Obligatorio. |
| `descripcion` | text | Opcional, hasta 1500 caracteres. |
| `cierre` | date | Opcional. Después de ese día la página dice "Cerró". |
| `archivo` | blob (longblob en MySQL, bytea en PostgreSQL) | PDF, PNG, JPG o WebP; máximo 3 MB. |
| `tipo` | varchar(20) | Tipo del archivo, comprobado por su contenido. |
| `portada` | blob | Imagen de la primera página, para la lista. |
| `publicado_por_id`, `publicado_nombre` | bigint, varchar(120) | Quién la publicó (el nombre solo lo ve el personal). |
| `creado` | datetime | Fecha de publicación. |

### `folder_comunicado` (modelo `Comunicado`)
Mensajes de la pestaña "Comunicar". Guarda R.U. y nombre, no una llave foránea, porque la lista de inscritos se
reemplaza en cada carga y el mensaje debe quedar.

| Columna | Tipo | Reglas |
| --- | --- | --- |
| `ru`, `ci`, `nombre` | varchar | Del estudiante, como estaban en la lista. `ru` tiene índice. |
| `motivo` | varchar(20) | `codigo`, `recoger`, `faltan` o `libre`. |
| `mensaje` | text | Hasta 1500 caracteres. |
| `en_pagina`, `por_whatsapp` | bool | Por dónde se avisó (al menos uno). |
| `leido` | datetime | Cuándo el estudiante pulsó "Entendido". Vacío = sin leer. |
| `enviado_por_id`, `enviado_nombre` | bigint, varchar(120) | Quién avisó (el estudiante no lo ve). |
| `creado` | datetime | Cuándo se envió. |

### `folder_ajuste` (modelo `Ajuste`)
Una sola fila (`id = 1`). `gestion` es el año que sale en el pie de la página; vacía o sin fila, se usa el
año actual. La cambia el técnico en **Personal y permisos**.

### `folder_inscrito` (modelo `Inscrito`) y `folder_cargainscritos` (modelo `CargaInscritos`)
Lista de estudiantes inscritos que carga el técnico desde Excel; se reemplaza en cada carga.
`folder_inscrito`: `ci` (único), `ru`, `nombre`, `materias`, `gestion`,
`telefono` (columna CELULAR del Excel, opcional, o el que anota el personal; se conserva al cargar otra lista). `folder_cargainscritos` (una fila):
`archivo`, `total`, `cargado`, `cargado_nombre`.

### `folder_carta` (modelo `Carta`)
Contador de cartas generadas. `tipo`: `cert_ts`, `cert_lic`, `res_ts`, `mod_ts`, `mod_lic`.

### `folder_colacion` (modelo `Colacion`)
Una sola fila (`id = 1`) con la fecha límite del acto de colación y un texto.

### Tablas de Django
`django_migrations` (migraciones aplicadas), `django_session` (sesiones abiertas),
`django_content_type`, `auth_permission`, `auth_group`, `auth_group_permissions`.
Las crea `python manage.py migrate`; no hace falta tocarlas.

## Conectar con MySQL (y verla en Toad)

1. Instala **MySQL Server 8** (o usa uno en la nube).
2. Abre una herramienta que se conecte a MySQL, entra como `root` y ejecuta
   `base_de_datos/mysql/crear_base.sql` (antes cambia `CAMBIA_ESTA_CLAVE`). Crea la base `mi_folder`
   con `utf8mb4` (tildes y ñ) y el usuario `mifolder`, que solo puede tocar esa base.
   - **Toad Edge** o **Toad for MySQL** sí se conectan a MySQL. **Toad for Oracle no**: solo abre bases Oracle.
   - También sirven MySQL Workbench (gratis, de MySQL) o DBeaver.
3. En `backend/.env`:
   ```
   DATABASE_URL=mysql://mifolder:TU_CLAVE@localhost:3306/mi_folder
   ```
4. En la carpeta backend: `python manage.py migrate` (crea todas las tablas) y
   `python manage.py cargar_guia` (la guía y la cuenta del Técnico Académico de Kardex).
5. `python manage.py runserver`: la página ya guarda en MySQL. En Toad verás las tablas `folder_*`.

**Pasar a MySQL lo que ya tienes en SQLite** (cuentas y avances): con `DATABASE_URL` vacía ejecuta
`python manage.py dumpdata folder --indent 2 -o datos.json`; luego pon la URL de MySQL en `.env`,
ejecuta `python manage.py migrate` y `python manage.py loaddata datos.json` (sin `cargar_guia`: la guía
y las cuentas ya vienen en `datos.json`).

Notas:
- La conexión usa `utf8mb4` y el modo estricto de MySQL (rechaza datos que no caben en vez de recortarlos).
- Si MySQL está en otro servidor, pon `MYSQL_SSL=true` para que la conexión vaya cifrada.
- `python manage.py test` siempre usa SQLite local: las pruebas nunca tocan tu base MySQL.
- No edites las tablas a mano en Toad mientras la página está en uso (sobre todo `folder_usuario`):
  cambia cuentas y permisos desde el panel, así queda en el historial.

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
   - Desde el archivo SQL: `turso db shell mi-folder < base_de_datos/mi_folder.sql` y después `python manage.py cargar_guia`
     (crea la cuenta del técnico)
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
