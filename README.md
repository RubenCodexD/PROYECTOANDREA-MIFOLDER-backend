# Mi Folder · Backend (API)

API de **Mi Folder**, la guía para armar los folders de titulación en Kardex
(Ingeniería de Sistemas, UPEA). Hecha con **Python y Django**. Solo responde JSON en `/api/...`.

La página (React) está en el repositorio **mi-folder-frontend**. En desarrollo Vite reenvía
`/api` a este servidor y en producción lo hace Cloudflare (o nginx): el navegador ve un solo dominio, así que la
sesión y la protección CSRF funcionan sin CORS.

## Qué hace

- **Estudiantes:** guardan en su cuenta los documentos que ya tienen, las fechas de los que
  vencen y la etapa de su trámite. Pueden avisar a Kardex que pausaron su trámite y por qué.
- **Personal de Kardex:** edita la guía de requisitos (todos ven el cambio) y ve un panel con
  estadísticas y el **seguimiento** de cada estudiante: quién pausó su trámite, quién no avanza
  hace más de 30 días y a quién se le venció la tenencia de documentos. También deja notas, da contraseñas nuevas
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

### En otra computadora (bajado desde GitHub)

Lo que tiene claves o datos **no se sube** a GitHub: el archivo `.env`, la base de datos
(`db.sqlite3`) y el entorno `.venv`. Por eso en cada computadora nueva hay que hacer **todos** los
pasos de arriba. Esa computadora empieza con su propia base vacía: no tiene las cuentas, las
recepciones ni la lista de inscritos de las otras.

Además del backend, el frontend se corre en **otra terminal**, dentro de su carpeta:

```
npm install
npm run dev
```

### Si aparece "Falta SECRET_KEY"

Falta el archivo `.env`. Dentro de la carpeta del backend (donde está `manage.py`):

```
copy .env.example .env          (en Linux/Mac: cp .env.example .env)
python manage.py migrate
python manage.py cargar_guia
python manage.py runserver
```

Ese `.env` de ejemplo sirve **solo para probar en una computadora**. En el servidor se pone una
`SECRET_KEY` propia y no se pone `DEBUG=true`.

Para programar no hace falta instalar ninguna base de datos: usa SQLite (`db.sqlite3`) mientras
`DATABASE_URL` esté vacía. La beta publicada usa **PostgreSQL** en Supabase; también funciona con **MySQL** (ver "Base de datos").

**Cuenta del Técnico Académico de Kardex (solo en tu computadora):** `kardex@mifolder.test` / `kardex2026`.
Es la cuenta principal: desde el panel, en **Personal y permisos**, crea las cuentas del auxiliar de
Kardex, consultor(a) y becarios y marca qué puede hacer cada uno. Su nombre sale de `KARDEX_NOMBRE`.
Publicado (`DEBUG=false`), `cargar_guia` **no** crea la cuenta si `KARDEX_PASSWORD` falta, es la de
ejemplo o es débil: lo avisa en el registro (log) del servicio. El panel avisa mientras se siga
usando la contraseña de ejemplo.

**Importante:** `DEBUG` viene apagado si no lo pones. Por eso en tu computadora necesitas el `.env`
(copiado de `.env.example`, que trae `DEBUG=true`).

El personal (auxiliar, consultor(a), becarios) se crea desde la página. Solo para dar el rol de
**técnico** (`kardex`) a otra cuenta ya creada hace falta la base de datos:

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
| `folder/proxy.py` | Con `PROXY_CLAVE`, solo acepta lo que llega por la página (Worker de Cloudflare). |
| `folder/models.py` | Las tablas como clases de Python. |
| `folder/forms.py` | Validación de formularios (registro, contraseñas, notas, colación). |
| `folder/calculos.py` | Las cuentas del panel: avance, vencimiento de la tenencia de documentos, estudiantes "estancados". |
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
| `POST /api/sesion/google` | todos | Ingresar o crear la cuenta de estudiante con Google (manda el comprobante de Google y, si se leyó del récord, el R.U.). Solo si `GOOGLE_CLIENT_ID` está puesto. |
| `POST /api/registro` | todos | Crear cuenta de estudiante. |
| `GET` / `PATCH /api/cuenta` · `POST /api/cuenta/clave` | con sesión | Mis datos · cambiar contraseña. |
| `GET /api/catalogo` | todos | La guía, el proceso, la versión de cada folder y la fecha de colación. |
| `PUT /api/catalogo/<folder>` | Kardex | Guardar un folder (manda la `version` que leyó). |
| `GET /api/salud` | todos | Comprueba que el servidor y la base responden (para el aviso que lo mantiene despierto). |
| `GET /api/convocatorias` · `GET /api/convocatorias/<id>/archivo` · `GET /api/convocatorias/<id>/portada` | todos | Lista de convocatorias · el PDF o la imagen · su portada. |
| `POST /api/convocatorias/publicar` | todo el personal | Publicar una convocatoria (PDF o imagen, máximo 3 MB). |
| `DELETE /api/convocatorias/<id>` | quien la publicó o el técnico | Borrarla. |
| `POST /api/cartas` | todos | Contar una carta generada (solo el tipo). |
| `GET` / `PUT /api/avance` | con sesión | Mi avance. |
| `POST /api/seguimiento` | con sesión | Pausar o retomar mi trámite. |
| `GET /api/comunicados?buscar=&filtro=&pagina=` | permiso `comunicar` | Estudiantes del Excel de inscritos (20 por página) con su celular, su folder y lo que ya se les avisó. |
| `POST /api/comunicados/enviar` | permiso `comunicar` | Mensaje a la página del estudiante y/o constancia de WhatsApp. |
| `POST /api/comunicados/<id>/leido` | el estudiante | Marca el mensaje como leído. |
| `GET /api/comunicar` | permiso `comunicar` | Folders en trámite: a quién falta avisar, quién volvió. |
| `POST /api/recepciones/<id>/avisos` | permiso `recepcion` o `comunicar` | Deja constancia de que el personal avisó al estudiante (WhatsApp, correo o llamada). |
| `GET /api/mi-tramite` | con sesión | Lo que Kardex registró en recepción del folder del estudiante. Solo si Kardex vinculó la cuenta con su carnet; si no, responde `sinVincular`. |
| `GET /api/panel?buscar=&pagina=` | permiso `ver_panel` | Estadísticas, seguimiento (50 por página) y últimos cambios de la guía. |
| `GET /api/panel/estudiantes/<id>` | permiso `ver_panel` | Ficha e historial de un estudiante. |
| `POST /api/panel/estudiantes/<id>/notas` | permiso `notas` | Nota en el historial (queda con el nombre de quien la escribió). |
| `POST /api/panel/estudiantes/<id>/clave` | permiso `claves` | Contraseña nueva para un estudiante. |
| `POST /api/panel/estudiantes/<id>/vincular` | permiso `recepcion` o `claves` | El personal vio su carnet: la cuenta ya ve su trámite y sus mensajes (`{"vinculada": true}`; `false` lo deshace). |
| `PUT /api/panel/colacion` | permiso `colacion` | Fecha límite del acto de colación. |
| `GET` · `POST /api/personal` | técnico | Lista del personal e historial · crear una cuenta (devuelve la contraseña una vez). |
| `PATCH /api/personal/<id>` | técnico | Cambiar cargo, permisos, nombre o desactivar / activar. |
| `POST /api/personal/<id>/clave` | técnico | Contraseña nueva para alguien del personal. |
| `POST /api/personal/entregar-cargo` | técnico | Cambio de gestión: entrega el cargo de técnico (pide su contraseña). |
| `GET /api/creditos` | todos | Técnico, consultor(a) y auxiliar activos, para el pie de la página, la versión del logo propio y la gestión. |
| `PUT /api/personal/gestion` | técnico | Año que sale en el pie (`null` = año actual). |
| `GET /api/logo-kardex` | todos | Logo propio de Kardex (404 si usa el de la página). |
| `PUT` · `DELETE /api/personal/logo` | técnico | Cambiar el logo (PNG, JPG o WebP, máximo 600 KB) · volver al original. |
| `GET /api/inscritos` · `GET /api/inscritos/buscar?q=` | permiso `recepcion`, `comunicar` o `informes` | Cuántos hay cargados · sugerencias por C.I., R.U. o nombre (máximo 8). |
| `POST` · `DELETE /api/personal/inscritos` | técnico | Cargar (reemplaza) o borrar la lista de inscritos. |
| `GET` · `POST /api/recepciones` | permiso `recepcion` | Lista (buscar, tipo, estado) · registrar un folder recibido (la hora queda guardada). |
| `GET` · `PATCH` · `DELETE /api/recepciones/<id>` | permiso `recepcion` | Ver · revisar con checks y observaciones · borrar (solo el técnico). |

`PUT /api/catalogo/<folder>` (editar la guía) pide el permiso `guia`.

### Roles y permisos

| Rol (`rol`) | Cargo | Qué puede hacer |
| --- | --- | --- |
| `kardex` | Técnico Kardex Académico Universitario | Todo, y es el único que crea al personal y le da permisos. |
| `auxiliar` | Auxiliar de Kardex | Lo que el técnico le marque. Al crearlo: recepción, comunicar, ver panel, notas y contraseñas. |
| `consultor` | Consultor(a) de Kardex | Lo que el técnico le marque. Al crearlo: comunicar, actas y memorándums. |
| `becario` | Becario(a) de Kardex | Lo que el técnico le marque. Al crearlo: comunicar e informes técnicos TUS. |
| `estudiante` | — | Su propio avance. Toda cuenta creada desde "Registro" es de estudiante. |

Permisos: `ver_panel`, `notas`, `claves`, `guia`, `colacion`, `recepcion`, `comunicar`, `informes`, `documentos`.
`notas`, `claves` y `colacion` incluyen `ver_panel` (están dentro del panel de estudiantes).
Los informes TUS y las actas y memorándums se generan en el navegador: el récord y el Excel no se
envían al servidor (por eso no tienen dirección en la API).
El servidor revisa el permiso en **cada** pedido: si el técnico quita un permiso o desactiva una
cuenta, vale desde el siguiente clic de esa persona (una cuenta desactivada pierde su sesión).

`GET /` responde `{"estado": "ok"}`: sirve para revisar que el servidor está vivo.

## Cómo ingresa cada persona del personal de Kardex

Nadie del personal se registra solo: **la cuenta de cada persona la crea el Técnico Kardex Académico
Universitario** (en esta gestión, la Lic. Natalia) y ella decide qué puede hacer cada uno. El personal
cambia cada gestión, pero las pantallas son las mismas: solo se crean o desactivan cuentas.

| Persona | Cómo entra | Qué ve al entrar (menú **Kardex**) | ¿La Lic. Naty da permisos? |
| --- | --- | --- | --- |
| **Técnico Kardex Académico Universitario** | Su cuenta la crea el servidor la primera vez (`KARDEX_EMAIL` y `KARDEX_PASSWORD`, ver "Publicar"). | Todo: recepción, informes, actas y memos, seguimiento de estudiantes, editar la guía y **Personal y permisos**. | No: tiene todos los permisos. |
| **Auxiliar de Kardex** | La técnica crea su cuenta en **Kardex → Personal y permisos → Agregar** (cargo "Auxiliar de Kardex"). La página muestra una contraseña una sola vez: se la entrega en persona. | **Recepción de folders**: registra nombre, C.I., expedido y R.U. (o los lee del récord), el tipo de folder y revisa con checks cada documento. Queda la hora. También el seguimiento de estudiantes. | Sí. Al crearlo ya vienen marcados: recepción, comunicar, ver el panel, notas y contraseñas. Se pueden cambiar. |
| **Consultor(a)** | Igual: la técnica crea su cuenta (cargo "Consultor(a) de Kardex"). | **Actas y memorándums de defensa**: sube el cronograma de defensa (o un Excel con hoja DATOS) y descarga el acta y los memos en Word (.zip) o la planilla en Excel. | Sí. Al crearlo ya vienen marcados: comunicar, y actas y memorándums. |
| **Becarios** | Igual: la técnica crea una cuenta para cada becario (cargo "Becario(a) de Kardex"). | **Informes técnicos TUS**: sube el récord y se llenan solos nombre, C.I., expedido, R.U., tipo (1 o 2 planes) y las gestiones; descarga el Word. | Sí. Al crearlo ya vienen marcados: comunicar e informes técnicos TUS. |

**Personal y estudiantes son cuentas distintas.** El personal ingresa con **usuario y contraseña** en
`/personal/ingresar` (sin Google ni registro). Los estudiantes ingresan o se inscriben en `/ingresar` y
`/registro` (con Google o con correo). Cada pantalla rechaza el otro tipo de cuenta. Si un becario también
hace su trámite, tiene **dos cuentas**: la de becario (usuario y contraseña de la técnica) y su cuenta de
estudiante (su Google). Por eso el usuario del personal **no debe ser** el Gmail con el que la persona ingresa
como estudiante; un usuario sin `@` nunca choca con el correo de un estudiante.

Pasos para cada persona nueva:
1. Ingresa a **https://(la página)/personal/ingresar** (pantalla **aparte** de la de estudiantes) con el
   **usuario** que le dio la técnica (por ejemplo `marina.gonzales`, sin espacios) y la contraseña temporal.
2. La página la lleva a **Mi cuenta** para cambiar esa contraseña (solo ella la sabrá).
3. Desde el menú **Kardex** usa sus herramientas.

Lo que la técnica ve de los demás: **todas las recepciones** (con la hora y quién registró y revisó),
el **historial del personal** (quién creó cada cuenta y cambió permisos) y quién escribió cada nota.

**Cambio de gestión (al año siguiente):**
- La técnica **desactiva** las cuentas de quienes ya no están (por ejemplo, becarios que terminaron) y
  crea las de las personas nuevas. El pie de la página cambia solo: muestra al técnico, consultor(a) y
  auxiliar con cuenta activa. En "Cómo sale su cargo en el pie" se puede escribir, por ejemplo, "Consultora Kardex".
- Para el nuevo técnico: la técnica crea su cuenta y luego usa **Personal y permisos → Cambio de gestión:
  entregar el cargo de técnico** (pide su contraseña). La cuenta anterior queda desactivada.
- Si el técnico se fue sin entregar el cargo, en el servidor:
  `python manage.py nombrar_tecnico correo@nuevo.com --nombre "Lic. Nombre Apellido"`
  (muestra una contraseña temporal si la cuenta es nueva).

## Recepción y despacho de folders

1. **La técnica** sube la *Lista de estudiantes inscritos con asignaturas tomadas* (.xlsx) en
   **Kardex → Recepción de folders**. Al subir otra, reemplaza a la anterior.
2. **El auxiliar** escribe C.I., R.U. o nombre: aparecen sugerencias y al elegir se llenan los datos
   (también puede leer el récord o escribir a mano). Los becarios usan el mismo buscador en los
   informes TUS.
3. En Técnico Superior y Licenciatura, antes de registrar una ventana pide confirmar qué venció el
   estudiante: todo 6º (Técnico Superior **con monografía**), todo 8º (**directo**) o todo incluido
   Taller de Grado II (Licenciatura). Las **modalidades** se registran sin esa ventana.
4. **Cuenta del estudiante:** con su carnet a la vista, el auxiliar pulsa **Vi su carnet: vincular**. Hasta entonces la
   cuenta no ve el trámite ni los mensajes, porque el R.U. y el nombre los puede escribir cualquiera. En la revisión puede
   ver la **imagen de ejemplo** de cada documento. Si dos personas cambian el mismo folder, la segunda recibe un aviso.
5. Para entregar: **Carta de conformidad (PDF)**. Pregunta el año de gestión del estudiante, lleva solo
   su firma y puede marcar el folder como **despachado**; en la lista se ve el estado y el trámite.
6. **Seguimiento del trámite** (en el detalle de la recepción). Después de recibir el folder, el personal anota
   la **etapa**: En Kardex → En Registros y Admisiones → En Vicerrectorado u otra oficina → **Volvió a Kardex:
   puede recogerlo** → Entregado (esta última se marca sola al despachar con la carta). También anota el **código
   que da Registros y Admisiones**. El estudiante lo ve en su cuenta (línea de tiempo, código y un aviso en todas
   las páginas cuando ya puede recoger su folder). Cada cambio queda en el historial con quién lo hizo.
7. **Avisar por WhatsApp.** Cualquier persona con permiso de recepción pulsa **WhatsApp: su código** o
   **WhatsApp: venir a recoger**: se abre WhatsApp con el mensaje y el celular listos (el del estudiante en su
   cuenta o el que se anote en la recepción) y esa persona lo envía. El sistema solo deja constancia de quién avisó y
   cuándo; no envía mensajes solo. El celular se pide al inscribirse (con consentimiento) y, a quien entra con
   Google, en una ventana la primera vez.
8. **Pestaña Comunicar** (permiso `comunicar`, lo tiene todo el personal salvo que la técnica se lo quite). Muestra a
   los estudiantes del Excel del punto 1; si ese Excel tiene una columna **CELULAR**, también toma el número. Se
   elige un mensaje listo o se escribe uno, y se envía **a la página del estudiante** (lo ve al ingresar con su
   cuenta; al pulsar "Entendido" el personal ve que lo leyó), **por WhatsApp**, o por los dos.
9. **Descargar en Excel**: C.I., R.U., nombre, fecha y hora de recepción, quién recibió, trámite,
   requisito, estado y despacho (con filtros por fecha, tipo y estado).

## Ingreso con Google (opcional)

Los estudiantes pueden crear su cuenta o ingresar con **Continuar con Google**. El personal de Kardex
**no** ingresa por aquí: sigue con su contraseña.

1. En https://console.cloud.google.com/apis/credentials crea un **ID de cliente de OAuth** tipo
   *Aplicación web* (conviene hacerlo con un correo de Kardex, no personal, para que no se pierda al
   cambiar la gestión).
2. En *Orígenes autorizados de JavaScript* agrega `http://localhost:5173` y la dirección de la página en
   producción (con `https://`).
3. Copia el ID (termina en `.apps.googleusercontent.com`) en `GOOGLE_CLIENT_ID` del `.env` del backend.
   Sin ese valor el botón no aparece y todo lo demás sigue igual.

El servidor verifica el comprobante de Google (firma, vencimiento y que sea para este ID); no recibe la
contraseña de Google. Si ya existe una cuenta con ese correo y contraseña, Google **no** se une sola a
ella (se pide ingresar con la contraseña): así nadie toma una cuenta registrando un correo ajeno.
La pantalla debe estar en **https** en producción; el frontend ya permite los dominios de Google en su CSP.

## Base de datos

La beta publicada usa **PostgreSQL** en Supabase (ver [DESPLIEGUE.md](DESPLIEGUE.md)). También funciona con **MySQL 8**; los pasos
de abajo son para MySQL. En tu computadora puedes seguir usando SQLite
(`db.sqlite3`) dejando `DATABASE_URL` vacía; las tablas son las mismas porque las crea Django.

1. Crea la base y su usuario con [`base_de_datos/mysql/crear_base.sql`](base_de_datos/mysql/crear_base.sql)
   (en Toad Edge, MySQL Workbench o la consola `mysql`, conectado como root).
2. En `.env`: `DATABASE_URL=mysql://mifolder:TU_CLAVE@localhost:3306/mi_folder`
3. `python manage.py migrate` (crea las tablas) y `python manage.py cargar_guia` (guía y cuenta del técnico).

El diagrama, el diccionario de datos y el esquema para revisar en Toad
([`base_de_datos/mysql/esquema_mysql.sql`](base_de_datos/mysql/esquema_mysql.sql)) están en
[`base_de_datos/MODELO.md`](base_de_datos/MODELO.md). El conector de Python es `mysqlclient`
(ya está en `requirements.txt`). Sigue disponible Turso (SQLite en la nube, `config/turso/`), la
opción del proyecto original.

## Convocatorias

`GET /api/convocatorias` es pública. Publica cualquiera del personal (`POST /api/convocatorias/publicar`), sin permiso
especial; borra quien la publicó o el técnico. El archivo (PDF o imagen, máximo 3 MB) va en la base de datos porque Render
gratis no conserva archivos. Código: `folder/api/convocatorias.py`.

## Publicar en Render

> **Guía paso a paso (Supabase + Render + Cloudflare Workers, todo gratis; es la que usa la beta): [DESPLIEGUE.md](DESPLIEGUE.md).**
> La base puede ser **PostgreSQL** (`DATABASE_URL=postgresql://...` y `POSTGRES_SSL=true`) además de MySQL.

1. Ten una base **MySQL 8** creada con `base_de_datos/mysql/crear_base.sql` (en tu servidor o en un
   servicio de MySQL en la nube).
2. Crea un **Web Service** con Docker desde este repositorio (usa el `Dockerfile`).
3. Variables de entorno del servicio:
   - `SECRET_KEY` (obligatoria).
   - `DATABASE_URL=mysql://usuario:clave@host:3306/mi_folder` y `MYSQL_SSL=true` si MySQL está en
     otro servidor.
   - `KARDEX_EMAIL`, `KARDEX_PASSWORD` (segura: no la de ejemplo, no solo números, 8 caracteres o más)
     y `KARDEX_NOMBRE` (nombre del Técnico Académico de Kardex).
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
- En un equipo donde la persona ya ingresó, los intentos fallidos de otros no la dejan fuera (cookie firmada `equipo`).
- Las cartas y los avisos de pausa también tienen límite por minuto; el registro, 60 cuentas nuevas por hora y conexión.
- El avance solo guarda los datos que usa la página (máximo 150 KB).
- Las cuentas nuevas siempre son de estudiante; el rol `kardex` (técnico) solo se asigna desde la base de datos.
- El personal solo puede lo que el técnico le marcó; cada pedido se revisa en el servidor. Las
  contraseñas que da el técnico se muestran una sola vez y la página pide cambiarlas.
- Historial del personal: quién creó cada cuenta, cambió permisos o la desactivó.
- Con `DEBUG=false` las cookies de sesión solo viajan por HTTPS.
- El récord académico nunca llega a este servidor: se lee en el navegador.
