-- Mi Folder · esquema para MySQL 8 (generado desde las migraciones de Django).
-- NO hace falta ejecutarlo: "python manage.py migrate" crea estas mismas tablas.
-- Sirve para revisar las tablas en Toad o para crearlas a mano en una base vacía.
-- Va en orden: cada bloque es una migración (por eso hay ALTER TABLE después de CREATE TABLE).
-- Se vuelve a generar cuando cambian los modelos (ver MODELO.md).

SET NAMES utf8mb4;

-- ===== contenttypes.0001_initial =====
CREATE TABLE `django_content_type` (`id` integer AUTO_INCREMENT NOT NULL PRIMARY KEY, `name` varchar(100) NOT NULL, `app_label` varchar(100) NOT NULL, `model` varchar(100) NOT NULL);
ALTER TABLE `django_content_type` ADD CONSTRAINT `django_content_type_app_label_model_76bd3d3b_uniq` UNIQUE (`app_label`, `model`);

-- ===== contenttypes.0002_remove_content_type_name =====
ALTER TABLE `django_content_type` MODIFY `name` varchar(100) NULL;
ALTER TABLE `django_content_type` DROP COLUMN `name`;

-- ===== auth.0001_initial =====
CREATE TABLE `auth_permission` (`id` integer AUTO_INCREMENT NOT NULL PRIMARY KEY, `name` varchar(50) NOT NULL, `content_type_id` integer NOT NULL, `codename` varchar(100) NOT NULL);
CREATE TABLE `auth_group` (`id` integer AUTO_INCREMENT NOT NULL PRIMARY KEY, `name` varchar(80) NOT NULL UNIQUE);
CREATE TABLE `auth_group_permissions` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `group_id` integer NOT NULL, `permission_id` integer NOT NULL);
ALTER TABLE `auth_permission` ADD CONSTRAINT `auth_permission_content_type_id_codename_01ab375a_uniq` UNIQUE (`content_type_id`, `codename`);
ALTER TABLE `auth_permission` ADD CONSTRAINT `auth_permission_content_type_id_2f476e4b_fk_django_co` FOREIGN KEY (`content_type_id`) REFERENCES `django_content_type` (`id`);
ALTER TABLE `auth_group_permissions` ADD CONSTRAINT `auth_group_permissions_group_id_permission_id_0cd325b0_uniq` UNIQUE (`group_id`, `permission_id`);
ALTER TABLE `auth_group_permissions` ADD CONSTRAINT `auth_group_permissions_group_id_b120cbf9_fk_auth_group_id` FOREIGN KEY (`group_id`) REFERENCES `auth_group` (`id`);
ALTER TABLE `auth_group_permissions` ADD CONSTRAINT `auth_group_permissio_permission_id_84c5c92e_fk_auth_perm` FOREIGN KEY (`permission_id`) REFERENCES `auth_permission` (`id`);

-- ===== auth.0002_alter_permission_name_max_length =====
ALTER TABLE `auth_permission` MODIFY `name` varchar(255) NOT NULL;

-- ===== auth.0010_alter_group_name_max_length =====
ALTER TABLE `auth_group` MODIFY `name` varchar(150) NOT NULL;

-- ===== folder.0001_initial =====
CREATE TABLE `folder_usuario` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `password` varchar(128) NOT NULL, `last_login` datetime(6) NULL, `email` varchar(160) NOT NULL UNIQUE, `nombre` varchar(120) NOT NULL, `registro_universitario` varchar(40) NOT NULL, `rol` varchar(20) NOT NULL, `creado` datetime(6) NOT NULL);
CREATE TABLE `folder_carta` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `tipo` varchar(20) NOT NULL, `creado` datetime(6) NOT NULL);
CREATE TABLE `folder_colacion` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `fecha` date NULL, `texto` varchar(150) NOT NULL);
CREATE TABLE `folder_nivel` (`clave` varchar(20) NOT NULL PRIMARY KEY, `proceso` longtext NOT NULL);
CREATE TABLE `folder_avance` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `nivel` varchar(20) NOT NULL, `marcados` json NOT NULL, `no_aplica` json NOT NULL, `tramite` json NOT NULL, `fechas` json NOT NULL, `actualizado` datetime(6) NOT NULL, `usuario_id` bigint NOT NULL UNIQUE);
CREATE TABLE `folder_seguimiento` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `autor` varchar(12) NOT NULL, `motivo` varchar(20) NOT NULL, `detalle` longtext NOT NULL, `creado` datetime(6) NOT NULL, `usuario_id` bigint NOT NULL);
CREATE TABLE `folder_requisito` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `codigo` varchar(100) NOT NULL, `orden` smallint UNSIGNED NOT NULL CHECK (`orden` >= 0), `titulo` varchar(160) NOT NULL, `descripcion` longtext NOT NULL, `donde` varchar(400) NOT NULL, `como` longtext NOT NULL, `costo` varchar(150) NOT NULL, `tiempo` varchar(150) NOT NULL, `revisar` longtext NOT NULL, `condicion` longtext NOT NULL, `vigencia` varchar(10) NOT NULL, `fuente` varchar(400) NOT NULL, `fecha` date NOT NULL, `verificado` bool NOT NULL, `nivel_id` varchar(20) NOT NULL, CONSTRAINT `requisito_unico` UNIQUE (`nivel_id`, `codigo`));
ALTER TABLE `folder_avance` ADD CONSTRAINT `folder_avance_usuario_id_49c2a29b_fk_folder_usuario_id` FOREIGN KEY (`usuario_id`) REFERENCES `folder_usuario` (`id`);
ALTER TABLE `folder_seguimiento` ADD CONSTRAINT `folder_seguimiento_usuario_id_9a4658a0_fk_folder_usuario_id` FOREIGN KEY (`usuario_id`) REFERENCES `folder_usuario` (`id`);
ALTER TABLE `folder_requisito` ADD CONSTRAINT `folder_requisito_nivel_id_e6cc8af3_fk_folder_nivel_clave` FOREIGN KEY (`nivel_id`) REFERENCES `folder_nivel` (`clave`);

-- ===== folder.0002_version_de_la_guia =====
ALTER TABLE `folder_nivel` ADD COLUMN `version` integer UNSIGNED DEFAULT 1 NOT NULL CHECK (`version` >= 0);
ALTER TABLE `folder_nivel` ALTER COLUMN `version` DROP DEFAULT;

-- ===== folder.0003_historial_de_la_guia =====
CREATE TABLE `folder_cambioguia` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `nombre` varchar(120) NOT NULL, `nivel` varchar(20) NOT NULL, `version` integer UNSIGNED NOT NULL CHECK (`version` >= 0), `resumen` longtext NOT NULL, `creado` datetime(6) NOT NULL, `usuario_id` bigint NULL);
ALTER TABLE `folder_cambioguia` ADD CONSTRAINT `folder_cambioguia_usuario_id_194d355b_fk_folder_usuario_id` FOREIGN KEY (`usuario_id`) REFERENCES `folder_usuario` (`id`);

-- ===== folder.0004_personal_y_permisos =====
ALTER TABLE `folder_seguimiento` ADD COLUMN `autor_nombre` varchar(120) DEFAULT '' NOT NULL;
ALTER TABLE `folder_seguimiento` ALTER COLUMN `autor_nombre` DROP DEFAULT;
ALTER TABLE `folder_usuario` ADD COLUMN `debe_cambiar_clave` bool DEFAULT 0 NOT NULL;
ALTER TABLE `folder_usuario` ALTER COLUMN `debe_cambiar_clave` DROP DEFAULT;
ALTER TABLE `folder_usuario` ADD COLUMN `is_active` bool DEFAULT 1 NOT NULL;
ALTER TABLE `folder_usuario` ALTER COLUMN `is_active` DROP DEFAULT;
ALTER TABLE `folder_usuario` ADD COLUMN `permisos` json DEFAULT ('[]') NOT NULL;
CREATE TABLE `folder_cambiopersonal` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `nombre` varchar(120) NOT NULL, `persona_nombre` varchar(120) NOT NULL, `resumen` longtext NOT NULL, `creado` datetime(6) NOT NULL, `persona_id` bigint NULL, `usuario_id` bigint NULL);
ALTER TABLE `folder_cambiopersonal` ADD CONSTRAINT `folder_cambiopersonal_persona_id_5792d1a4_fk_folder_usuario_id` FOREIGN KEY (`persona_id`) REFERENCES `folder_usuario` (`id`);
ALTER TABLE `folder_cambiopersonal` ADD CONSTRAINT `folder_cambiopersonal_usuario_id_2abaadf8_fk_folder_usuario_id` FOREIGN KEY (`usuario_id`) REFERENCES `folder_usuario` (`id`);

-- ===== folder.0005_recepcion_y_cargos =====
ALTER TABLE `folder_usuario` ADD COLUMN `cargo_texto` varchar(80) DEFAULT '' NOT NULL;
ALTER TABLE `folder_usuario` ALTER COLUMN `cargo_texto` DROP DEFAULT;
CREATE TABLE `folder_recepcion` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `nombre` varchar(160) NOT NULL, `ci` varchar(20) NOT NULL, `expedido` varchar(4) NOT NULL, `ru` varchar(20) NOT NULL, `tipo` varchar(20) NOT NULL, `documentos` json NOT NULL, `observaciones` longtext NOT NULL, `recibido` datetime(6) NOT NULL, `completo_desde` datetime(6) NULL, `registrado_nombre` varchar(120) NOT NULL, `revisado_nombre` varchar(120) NOT NULL, `actualizado` datetime(6) NOT NULL, `registrado_por_id` bigint NULL);
ALTER TABLE `folder_recepcion` ADD CONSTRAINT `folder_recepcion_registrado_por_id_817219f5_fk_folder_usuario_id` FOREIGN KEY (`registrado_por_id`) REFERENCES `folder_usuario` (`id`);
CREATE INDEX `folder_rece_ru_6428d4_idx` ON `folder_recepcion` (`ru`);
CREATE INDEX `folder_rece_ci_a571e8_idx` ON `folder_recepcion` (`ci`);

-- ===== folder.0006_logo_kardex =====
CREATE TABLE `folder_logokardex` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `imagen` longblob NOT NULL, `tipo` varchar(20) NOT NULL, `actualizado` datetime(6) NOT NULL, `subido_nombre` varchar(120) NOT NULL);

-- ===== folder.0007_inscritos_y_despacho =====
CREATE TABLE `folder_cargainscritos` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `archivo` varchar(200) NOT NULL, `total` integer UNSIGNED NOT NULL CHECK (`total` >= 0), `cargado` datetime(6) NOT NULL, `cargado_nombre` varchar(120) NOT NULL);
CREATE TABLE `folder_inscrito` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `ci` varchar(20) NOT NULL UNIQUE, `ru` varchar(20) NOT NULL, `nombre` varchar(160) NOT NULL, `materias` varchar(500) NOT NULL, `gestion` varchar(20) NOT NULL);
ALTER TABLE `folder_recepcion` ADD COLUMN `despachado` datetime(6) NULL;
ALTER TABLE `folder_recepcion` ADD COLUMN `despachado_nombre` varchar(120) DEFAULT '' NOT NULL;
ALTER TABLE `folder_recepcion` ALTER COLUMN `despachado_nombre` DROP DEFAULT;
ALTER TABLE `folder_recepcion` ADD COLUMN `requisito` varchar(20) DEFAULT '' NOT NULL;
ALTER TABLE `folder_recepcion` ALTER COLUMN `requisito` DROP DEFAULT;

-- ===== folder.0008_ajuste =====
CREATE TABLE `folder_ajuste` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `gestion` smallint UNSIGNED NULL CHECK (`gestion` >= 0));

-- ===== folder.0009_google =====
ALTER TABLE `folder_usuario` ADD COLUMN `google_sub` varchar(64) NULL UNIQUE;

-- ===== folder.0010_telefono_etapas_avisos =====
ALTER TABLE `folder_ajuste` ADD COLUMN `enlace_seguimiento` varchar(200) DEFAULT '' NOT NULL;
ALTER TABLE `folder_ajuste` ALTER COLUMN `enlace_seguimiento` DROP DEFAULT;
ALTER TABLE `folder_recepcion` ADD COLUMN `codigo_seguimiento` varchar(40) DEFAULT '' NOT NULL;
ALTER TABLE `folder_recepcion` ALTER COLUMN `codigo_seguimiento` DROP DEFAULT;
ALTER TABLE `folder_recepcion` ADD COLUMN `etapa` varchar(20) DEFAULT 'kardex' NOT NULL;
ALTER TABLE `folder_recepcion` ALTER COLUMN `etapa` DROP DEFAULT;
ALTER TABLE `folder_recepcion` ADD COLUMN `telefono` varchar(20) DEFAULT '' NOT NULL;
ALTER TABLE `folder_recepcion` ALTER COLUMN `telefono` DROP DEFAULT;
ALTER TABLE `folder_usuario` ADD COLUMN `contacto_aceptado` datetime(6) NULL;
ALTER TABLE `folder_usuario` ADD COLUMN `telefono` varchar(20) DEFAULT '' NOT NULL;
ALTER TABLE `folder_usuario` ALTER COLUMN `telefono` DROP DEFAULT;
CREATE TABLE `folder_avisorecepcion` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `canal` varchar(20) NOT NULL, `motivo` varchar(20) NOT NULL, `nombre` varchar(120) NOT NULL, `creado` datetime(6) NOT NULL, `recepcion_id` bigint NOT NULL);
CREATE TABLE `folder_movimientorecepcion` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `etapa` varchar(20) NOT NULL, `codigo` varchar(40) NOT NULL, `nota` varchar(200) NOT NULL, `nombre` varchar(120) NOT NULL, `creado` datetime(6) NOT NULL, `recepcion_id` bigint NOT NULL);
ALTER TABLE `folder_avisorecepcion` ADD CONSTRAINT `folder_avisorecepcio_recepcion_id_ebc8b499_fk_folder_re` FOREIGN KEY (`recepcion_id`) REFERENCES `folder_recepcion` (`id`);
ALTER TABLE `folder_movimientorecepcion` ADD CONSTRAINT `folder_movimientorec_recepcion_id_3c34964c_fk_folder_re` FOREIGN KEY (`recepcion_id`) REFERENCES `folder_recepcion` (`id`);

-- ===== folder.0011_quitar_enlace_seguimiento =====
ALTER TABLE `folder_ajuste` DROP COLUMN `enlace_seguimiento`;

-- ===== folder.0012_aviso_nota =====
ALTER TABLE `folder_avisorecepcion` ADD COLUMN `nota` varchar(300) DEFAULT '' NOT NULL;
ALTER TABLE `folder_avisorecepcion` ALTER COLUMN `nota` DROP DEFAULT;

-- ===== folder.0013_convocatorias =====
CREATE TABLE `folder_convocatoria` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `titulo` varchar(160) NOT NULL, `descripcion` longtext NOT NULL, `cierre` date NULL, `archivo` longblob NOT NULL, `tipo` varchar(20) NOT NULL, `portada` longblob NOT NULL, `publicado_nombre` varchar(120) NOT NULL, `creado` datetime(6) NOT NULL, `publicado_por_id` bigint NULL);
ALTER TABLE `folder_convocatoria` ADD CONSTRAINT `folder_convocatoria_publicado_por_id_8aa5fb05_fk_folder_us` FOREIGN KEY (`publicado_por_id`) REFERENCES `folder_usuario` (`id`);

-- ===== folder.0014_comunicados =====
CREATE TABLE `folder_comunicado` (`id` bigint AUTO_INCREMENT NOT NULL PRIMARY KEY, `ru` varchar(20) NOT NULL, `ci` varchar(20) NOT NULL, `nombre` varchar(160) NOT NULL, `motivo` varchar(20) NOT NULL, `mensaje` longtext NOT NULL, `en_pagina` bool NOT NULL, `por_whatsapp` bool NOT NULL, `leido` datetime(6) NULL, `enviado_nombre` varchar(120) NOT NULL, `creado` datetime(6) NOT NULL);
ALTER TABLE `folder_inscrito` ADD COLUMN `telefono` varchar(20) DEFAULT '' NOT NULL;
ALTER TABLE `folder_inscrito` ALTER COLUMN `telefono` DROP DEFAULT;
CREATE INDEX `folder_insc_ru_e7ac96_idx` ON `folder_inscrito` (`ru`);
CREATE INDEX `folder_insc_nombre_36b57e_idx` ON `folder_inscrito` (`nombre`);
ALTER TABLE `folder_comunicado` ADD COLUMN `enviado_por_id` bigint NULL , ADD CONSTRAINT `folder_comunicado_enviado_por_id_ae72842e_fk_folder_usuario_id` FOREIGN KEY (`enviado_por_id`) REFERENCES `folder_usuario`(`id`);
CREATE INDEX `folder_comunicado_ru_c38cf274` ON `folder_comunicado` (`ru`);

-- ===== folder.0015_seguridad =====
ALTER TABLE `folder_recepcion` ADD COLUMN `version` integer UNSIGNED DEFAULT 1 NOT NULL CHECK (`version` >= 0);
ALTER TABLE `folder_recepcion` ALTER COLUMN `version` DROP DEFAULT;
ALTER TABLE `folder_usuario` ADD COLUMN `ru_vinculado` varchar(20) DEFAULT '' NOT NULL;
ALTER TABLE `folder_usuario` ALTER COLUMN `ru_vinculado` DROP DEFAULT;
ALTER TABLE `folder_usuario` ADD COLUMN `vinculado` datetime(6) NULL;
ALTER TABLE `folder_usuario` ADD COLUMN `vinculado_nombre` varchar(120) DEFAULT '' NOT NULL;
ALTER TABLE `folder_usuario` ALTER COLUMN `vinculado_nombre` DROP DEFAULT;
CREATE INDEX `folder_usuario_ru_vinculado_97c69083` ON `folder_usuario` (`ru_vinculado`);

-- ===== sessions.0001_initial =====
CREATE TABLE `django_session` (`session_key` varchar(40) NOT NULL PRIMARY KEY, `session_data` longtext NOT NULL, `expire_date` datetime(6) NOT NULL);
CREATE INDEX `django_session_expire_date_a5c62663` ON `django_session` (`expire_date`);
