-- Mi Folder · esquema (solo tablas, sin datos)
-- Generado desde las migraciones de Django (python manage.py migrate).

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS "auth_group" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "name" varchar(150) NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS "auth_group_permissions" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "group_id" integer NOT NULL REFERENCES "auth_group" ("id") DEFERRABLE INITIALLY DEFERRED, "permission_id" integer NOT NULL REFERENCES "auth_permission" ("id") DEFERRABLE INITIALLY DEFERRED);
CREATE TABLE IF NOT EXISTS "auth_permission" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "content_type_id" integer NOT NULL REFERENCES "django_content_type" ("id") DEFERRABLE INITIALLY DEFERRED, "codename" varchar(100) NOT NULL, "name" varchar(255) NOT NULL);
CREATE TABLE IF NOT EXISTS "django_content_type" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "app_label" varchar(100) NOT NULL, "model" varchar(100) NOT NULL);
CREATE TABLE IF NOT EXISTS "django_migrations" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "app" varchar(255) NOT NULL, "name" varchar(255) NOT NULL, "applied" datetime NOT NULL);
CREATE TABLE IF NOT EXISTS "django_session" ("session_key" varchar(40) NOT NULL PRIMARY KEY, "session_data" text NOT NULL, "expire_date" datetime NOT NULL);
CREATE TABLE IF NOT EXISTS "folder_avance" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "nivel" varchar(20) NOT NULL, "marcados" text NOT NULL CHECK ((JSON_VALID("marcados") OR "marcados" IS NULL)), "no_aplica" text NOT NULL CHECK ((JSON_VALID("no_aplica") OR "no_aplica" IS NULL)), "tramite" text NOT NULL CHECK ((JSON_VALID("tramite") OR "tramite" IS NULL)), "fechas" text NOT NULL CHECK ((JSON_VALID("fechas") OR "fechas" IS NULL)), "actualizado" datetime NOT NULL, "usuario_id" bigint NOT NULL UNIQUE REFERENCES "folder_usuario" ("id") DEFERRABLE INITIALLY DEFERRED);
CREATE TABLE IF NOT EXISTS "folder_cambioguia" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "nombre" varchar(120) NOT NULL, "nivel" varchar(20) NOT NULL, "version" integer unsigned NOT NULL CHECK ("version" >= 0), "resumen" text NOT NULL, "creado" datetime NOT NULL, "usuario_id" bigint NULL REFERENCES "folder_usuario" ("id") DEFERRABLE INITIALLY DEFERRED);
CREATE TABLE IF NOT EXISTS "folder_cambiopersonal" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "nombre" varchar(120) NOT NULL, "persona_nombre" varchar(120) NOT NULL, "resumen" text NOT NULL, "creado" datetime NOT NULL, "persona_id" bigint NULL REFERENCES "folder_usuario" ("id") DEFERRABLE INITIALLY DEFERRED, "usuario_id" bigint NULL REFERENCES "folder_usuario" ("id") DEFERRABLE INITIALLY DEFERRED);
CREATE TABLE IF NOT EXISTS "folder_carta" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "tipo" varchar(20) NOT NULL, "creado" datetime NOT NULL);
CREATE TABLE IF NOT EXISTS "folder_colacion" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "fecha" date NULL, "texto" varchar(150) NOT NULL);
CREATE TABLE IF NOT EXISTS "folder_nivel" ("clave" varchar(20) NOT NULL PRIMARY KEY, "proceso" text NOT NULL, "version" integer unsigned NOT NULL CHECK ("version" >= 0));
CREATE TABLE IF NOT EXISTS "folder_recepcion" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "nombre" varchar(160) NOT NULL, "ci" varchar(20) NOT NULL, "expedido" varchar(4) NOT NULL, "ru" varchar(20) NOT NULL, "tipo" varchar(20) NOT NULL, "documentos" text NOT NULL CHECK ((JSON_VALID("documentos") OR "documentos" IS NULL)), "observaciones" text NOT NULL, "recibido" datetime NOT NULL, "completo_desde" datetime NULL, "registrado_nombre" varchar(120) NOT NULL, "revisado_nombre" varchar(120) NOT NULL, "actualizado" datetime NOT NULL, "registrado_por_id" bigint NULL REFERENCES "folder_usuario" ("id") DEFERRABLE INITIALLY DEFERRED);
CREATE TABLE IF NOT EXISTS "folder_requisito" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "codigo" varchar(100) NOT NULL, "orden" smallint unsigned NOT NULL CHECK ("orden" >= 0), "titulo" varchar(160) NOT NULL, "descripcion" text NOT NULL, "donde" varchar(400) NOT NULL, "como" text NOT NULL, "costo" varchar(150) NOT NULL, "tiempo" varchar(150) NOT NULL, "revisar" text NOT NULL, "condicion" text NOT NULL, "vigencia" varchar(10) NOT NULL, "fuente" varchar(400) NOT NULL, "fecha" date NOT NULL, "verificado" bool NOT NULL, "nivel_id" varchar(20) NOT NULL REFERENCES "folder_nivel" ("clave") DEFERRABLE INITIALLY DEFERRED, CONSTRAINT "requisito_unico" UNIQUE ("nivel_id", "codigo"));
CREATE TABLE IF NOT EXISTS "folder_seguimiento" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "autor" varchar(12) NOT NULL, "motivo" varchar(20) NOT NULL, "detalle" text NOT NULL, "creado" datetime NOT NULL, "usuario_id" bigint NOT NULL REFERENCES "folder_usuario" ("id") DEFERRABLE INITIALLY DEFERRED, "autor_nombre" varchar(120) NOT NULL);
CREATE TABLE IF NOT EXISTS "folder_usuario" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "password" varchar(128) NOT NULL, "last_login" datetime NULL, "email" varchar(160) NOT NULL UNIQUE, "nombre" varchar(120) NOT NULL, "registro_universitario" varchar(40) NOT NULL, "rol" varchar(20) NOT NULL, "creado" datetime NOT NULL, "debe_cambiar_clave" bool NOT NULL, "is_active" bool NOT NULL, "permisos" text NOT NULL CHECK ((JSON_VALID("permisos") OR "permisos" IS NULL)), "cargo_texto" varchar(80) NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS "django_content_type_app_label_model_76bd3d3b_uniq" ON "django_content_type" ("app_label", "model");
CREATE UNIQUE INDEX IF NOT EXISTS "auth_group_permissions_group_id_permission_id_0cd325b0_uniq" ON "auth_group_permissions" ("group_id", "permission_id");
CREATE INDEX IF NOT EXISTS "auth_group_permissions_group_id_b120cbf9" ON "auth_group_permissions" ("group_id");
CREATE INDEX IF NOT EXISTS "auth_group_permissions_permission_id_84c5c92e" ON "auth_group_permissions" ("permission_id");
CREATE UNIQUE INDEX IF NOT EXISTS "auth_permission_content_type_id_codename_01ab375a_uniq" ON "auth_permission" ("content_type_id", "codename");
CREATE INDEX IF NOT EXISTS "auth_permission_content_type_id_2f476e4b" ON "auth_permission" ("content_type_id");
CREATE INDEX IF NOT EXISTS "folder_requisito_nivel_id_e6cc8af3" ON "folder_requisito" ("nivel_id");
CREATE INDEX IF NOT EXISTS "folder_cambioguia_usuario_id_194d355b" ON "folder_cambioguia" ("usuario_id");
CREATE INDEX IF NOT EXISTS "folder_seguimiento_usuario_id_9a4658a0" ON "folder_seguimiento" ("usuario_id");
CREATE INDEX IF NOT EXISTS "folder_cambiopersonal_persona_id_5792d1a4" ON "folder_cambiopersonal" ("persona_id");
CREATE INDEX IF NOT EXISTS "folder_cambiopersonal_usuario_id_2abaadf8" ON "folder_cambiopersonal" ("usuario_id");
CREATE INDEX IF NOT EXISTS "folder_recepcion_registrado_por_id_817219f5" ON "folder_recepcion" ("registrado_por_id");
CREATE INDEX IF NOT EXISTS "folder_rece_ru_6428d4_idx" ON "folder_recepcion" ("ru");
CREATE INDEX IF NOT EXISTS "folder_rece_ci_a571e8_idx" ON "folder_recepcion" ("ci");
CREATE INDEX IF NOT EXISTS "django_session_expire_date_a5c62663" ON "django_session" ("expire_date");
