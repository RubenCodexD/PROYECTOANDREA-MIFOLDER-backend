# Guía para publicar la beta de Mi Folder (gratis)

Tres servicios, en este orden: **Supabase** (base de datos) → **Render** (backend) → **Cloudflare**
(frontend). Al final se vuelve a Render para unirlos.

```
Navegador ──► Cloudflare ──(/api)──► Render (Django) ──► Supabase (PostgreSQL)
              (página de React)            (la API)            (tablas y datos)
```

> Los límites gratis cambian seguido. Antes de empezar, revisa en cada página de precios que sigan
> iguales (los números de abajo son los de diciembre de 2026). Los enlaces los escribí de memoria: si alguno
> ya no abre, entra por la página principal del servicio.

## Lo que necesitas antes

- Una cuenta de **GitHub** con los dos repositorios ya subidos (`...-backend` y `...-frontend`).
- Una cuenta en cada servicio (puedes entrar con GitHub): [Supabase](https://supabase.com/dashboard),
  [Render](https://dashboard.render.com/) y [Cloudflare](https://dash.cloudflare.com/sign-up).
- Una **clave secreta** para Django. Genérala en tu computadora y guárdala (no la compartas):

```powershell
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

- Una **contraseña segura** para la cuenta del Técnico de Kardex (8 caracteres o más, no solo números,
  no la de ejemplo).

---

## Paso 1 · Supabase (la base de datos)

1. Entra a <https://supabase.com/dashboard/new> y crea un **proyecto nuevo**.
2. **Nombre:** `mi-folder`. **Contraseña de la base de datos:** una larga y segura; **guárdala** (después
   no se puede ver, solo cambiar).
3. **Región:** *South America (São Paulo)*. Es la más cercana a Bolivia y hace las consultas más rápidas.
4. Espera 1 o 2 minutos a que termine de crearse.
5. Arriba pulsa el botón **Connect** y elige **Session pooler** (no "Direct connection"). Copia la dirección,
   que se parece a:

```
postgresql://postgres.TUPROYECTO:[YOUR-PASSWORD]@aws-0-sa-east-1.pooler.supabase.com:5432/postgres
```

6. Cambia `[YOUR-PASSWORD]` por tu contraseña. **Si tiene símbolos** (`@ : / # ? %`), escríbelos codificados
   (por ejemplo `@` = `%40`, `#` = `%23`, `/` = `%2F`). Esa será tu `DATABASE_URL`.

> **Por qué "Session pooler":** la conexión directa de Supabase usa IPv6 y Render gratis solo usa IPv4. El
> *Session pooler* sí funciona con IPv4. No uses el puerto 6543 (modo transacción) salvo que pongas
> `POSTGRES_POOLER_TRANSACCION=true`.

No crees tablas a mano: el backend las crea solo al arrancar.

## Paso 2 · Render (el backend)

1. Entra a <https://dashboard.render.com/> → **New +** → **Web Service**.
2. Conecta GitHub y elige el repositorio **backend**.
3. Configura:
   - **Language / Runtime:** `Docker` (usa el `Dockerfile` de la raíz).
   - **Region:** la más cercana a São Paulo que ofrezca (por ejemplo *Oregon* o *Ohio* si no hay otra; con
     Supabase en São Paulo, cuanto más cerca, mejor).
   - **Instance type:** `Free`.
4. En **Environment Variables** agrega:

| Variable | Valor |
|---|---|
| `SECRET_KEY` | la clave que generaste |
| `DATABASE_URL` | la dirección del Session pooler (paso 1) |
| `POSTGRES_SSL` | `true` |
| `KARDEX_EMAIL` | el usuario del Técnico (puede ser un correo o un usuario) |
| `KARDEX_PASSWORD` | la contraseña segura del Técnico |
| `KARDEX_NOMBRE` | el nombre del Técnico, por ejemplo `Lic. Natalia Natividad Tusco Cruz` |
| `PROXIES_CONFIABLES` | `2` (deja de usarse cuando pones `PROXY_CLAVE`, paso 5) |
| `GOOGLE_CLIENT_ID` | solo si vas a usar "Ingresar con Google" (paso 6) |

   Todavía **no** pongas `CSRF_TRUSTED_ORIGINS`: se agrega en el paso 4, cuando ya tengas la dirección del frontend.
5. Pulsa **Create Web Service**. La primera vez tarda varios minutos (construye la imagen, crea las tablas
   en Supabase y carga la guía).
6. Cuando diga **Live**, copia la dirección pública, por ejemplo `https://mi-folder-api.onrender.com`.
   Prueba abrir `https://mi-folder-api.onrender.com/api/catalogo`: debe mostrar texto JSON.

## Paso 3 · Cloudflare (el frontend)

Cloudflare ahora crea los proyectos desde Git como **Workers con archivos estáticos** (la carpeta `worker/` y
`wrangler.jsonc` del repositorio frontend lo configuran todo).

1. Entra a <https://dash.cloudflare.com/> → **Cómputo → Workers y Pages** → **Crear aplicación** →
   **Desde repositorio Git** → **Conectar GitHub** y elige el repositorio **frontend**.
2. **Nombre del proyecto:** `mi-folder` (debe ser igual al `name` de `wrangler.jsonc`).
3. Compilación:
   - **Build command:** `npm run build`
   - **Deploy command:** `npx wrangler deploy` (ya viene así)
   - **Root directory:** vacío.
4. **Desplegar.** Al terminar te da una dirección como `https://mi-folder.TUCUENTA.workers.dev`.

La dirección del backend está en `wrangler.jsonc` (`BACKEND_URL`); si cambia, edítala ahí y vuelve a subir.
`worker/index.js` reenvía `/api` al backend (así el navegador ve un solo dominio y la sesión y el CSRF
funcionan sin CORS) y `public/_headers` pone las cabeceras de seguridad. Cloudflare sirve `index.html` para
cualquier ruta de React.

## Paso 4 · Unir los dos (volver a Render)

1. En Render → tu servicio → **Environment** → agrega:

| Variable | Valor |
|---|---|
| `CSRF_TRUSTED_ORIGINS` | `https://mi-folder.TUCUENTA.workers.dev` (la dirección del frontend, con `https://`) |

2. Guarda: Render reinicia solo.
3. Abre `https://mi-folder.TUCUENTA.workers.dev`: debe verse la página y, en **Mis folders**, la guía cargada.
   Ingresa en `https://mi-folder.TUCUENTA.workers.dev/personal/ingresar` con `KARDEX_EMAIL` y `KARDEX_PASSWORD`.

## Paso 5 · Que solo se entre por la página (`PROXY_CLAVE`)

El backend de Render también tiene una dirección pública. Con una clave compartida solo acepta lo que llega por la página
y sabe la IP real de cada visitante. **Respeta el orden:** si la pones primero en Render, la página deja de funcionar hasta
que la pongas en Cloudflare.

1. Genera una clave (no la compartas ni la escribas en el código):

```powershell
python -c "import secrets; print(secrets.token_urlsafe(40))"
```

2. **Cloudflare:** tu Worker `mi-folder` → **Configuración → Variables y secretos → Agregar**. Tipo **Secreto**, nombre
   `PROXY_CLAVE`, valor la clave. Guarda y despliega. (Como *Secreto* se conserva en cada publicación; como *Texto* se borra.)
3. **Render:** tu servicio → **Environment** → agrega `PROXY_CLAVE` con **el mismo** valor. Espera a que diga **Live**.
4. Comprueba: la página funciona y puedes ingresar; `https://mi-folder-api.onrender.com/api/catalogo` responde
   "Entra por la página de Mi Folder."; y `https://mi-folder-api.onrender.com/api/salud` sigue respondiendo `{"ok": true}`.

Si la página muestra ese mensaje, las dos claves no son iguales. Para volver atrás, borra `PROXY_CLAVE` en Render.

## Paso 6 (opcional) · Ingresar con Google

1. En <https://console.cloud.google.com/apis/credentials> crea un **ID de cliente de OAuth**, tipo
   **Aplicación web**.
2. En **Orígenes autorizados de JavaScript** agrega `https://mi-folder.TUCUENTA.workers.dev`.
3. Copia el ID y ponlo en Render como `GOOGLE_CLIENT_ID`. Sin esta variable el botón no aparece.

## Paso 7 · Que no se duerma (recomendado)

- **Render gratis se duerme a los 15 minutos sin visitas** y tarda cerca de 1 minuto en despertar.
- **Supabase gratis se pausa tras 1 semana sin actividad.**
- Solución: en <https://cron-job.org> crea un trabajo (cronjob) con **zona horaria** `America/La_Paz` que llame por GET a
  `https://mi-folder-api.onrender.com/api/salud` **cada 10 minutos, de 7:00 a 18:50**. `/api/salud` es pública, no
  devuelve datos y hace una consulta mínima a la base (`SELECT 1`), así despierta el backend y toca Supabase.
- Gasta unas 370 de las 750 horas gratis de Render al mes; no tengas un segundo servicio gratis encendido en la misma cuenta.

---

## Comprobaciones (hazlas antes de anunciar la beta)

- [ ] `https://mi-folder.TUCUENTA.workers.dev` abre en el celular y en la computadora.
- [ ] Recargar la página en `/folders` no da error 404.
- [ ] El Técnico ingresa en `/personal/ingresar`.
- [ ] Un estudiante se registra en `/registro` y ve **Mis folders**.
- [ ] Salir y volver a ingresar mantiene los datos (están en Supabase, no en Render).
- [ ] En Supabase → **Table Editor** aparecen las tablas `folder_*`.
- [ ] **`PROXY_CLAVE` puesta** en Cloudflare y en Render (paso 5): el backend directo responde "Entra por la página".
- [ ] Cambiaste la contraseña inicial del Técnico si usaste una temporal.

## Problemas comunes

| Síntoma | Causa y solución |
|---|---|
| Render dice `Falta SECRET_KEY` | Agrega la variable `SECRET_KEY`. |
| `could not translate host name` o `Network is unreachable` | Usaste "Direct connection" (IPv6). Cambia a **Session pooler**. |
| `password authentication failed` | Contraseña mal escrita o con símbolos sin codificar (`@` → `%40`). |
| `SSL` / `no encryption` | Pon `POSTGRES_SSL=true`. |
| La página abre pero `/api` da error 500 con "Falta BACKEND_URL" | Revisa `BACKEND_URL` en `wrangler.jsonc` (debe empezar con `https://`) y vuelve a subir. |
| Al ingresar sale "La sesión expiró. Recarga la página." y recargar no lo arregla | Falta `CSRF_TRUSTED_ORIGINS` en Render, o tiene `/` al final, o es otra dirección. |
| `DisallowedHost` | Render solo agrega su propio dominio. Si usas otro, ponlo en `ALLOWED_HOSTS`. |
| Primera visita muy lenta | Render estaba dormido (ver paso 7). |
| El botón de Google no aparece o da error | Revisa `GOOGLE_CLIENT_ID` y el origen autorizado (paso 6). |

## Cambiar de servidor más adelante

Para pasar la base de Supabase a tu propia computadora con Debian (o a otro Postgres), se hace una copia con
`pg_dump` y se restaura con `pg_restore`; después solo cambia `DATABASE_URL`. El código no cambia:

```powershell
pg_dump "DIRECCION_DE_SUPABASE" --schema=public --no-owner --no-privileges --format=custom -f mi_folder.dump
pg_restore --no-owner -d mi_folder mi_folder.dump
```

Haz un **simulacro** antes del lanzamiento: restaura esa copia en otra base y arranca el backend contra ella.

## Lo que no se probó

La beta ya está publicada con Supabase, Render y Cloudflare. Las pruebas automáticas corren en SQLite, no en
PostgreSQL. Falta comprobar en producción `PROXY_CLAVE` (paso 5) y hacer el simulacro
de restaurar una copia de la base. Si algo falla, revisa la tabla de problemas y los *logs* de Render
(**Logs**) y de Cloudflare (**tu Worker → Registros**).
