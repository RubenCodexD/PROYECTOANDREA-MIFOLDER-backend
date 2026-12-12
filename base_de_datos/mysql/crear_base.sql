-- Mi Folder · crea la base y el usuario en MySQL 8.
-- Ejecútalo UNA vez, conectado como root (en Toad Edge, MySQL Workbench o la consola "mysql").
-- Antes cambia CAMBIA_ESTA_CLAVE por una contraseña larga y guárdala: va en DATABASE_URL.
-- Después, en la carpeta backend:  python manage.py migrate  y  python manage.py cargar_guia

CREATE DATABASE IF NOT EXISTS mi_folder
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

-- Usuario solo para la página. 'localhost' = Django corre en la misma máquina que MySQL.
-- Si Django corre en otro servidor, cambia 'localhost' por la IP de ese servidor.
CREATE USER IF NOT EXISTS 'mifolder'@'localhost' IDENTIFIED BY 'CAMBIA_ESTA_CLAVE';

-- Solo sobre la base mi_folder (no sobre las demás bases del servidor).
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP, REFERENCES
  ON mi_folder.* TO 'mifolder'@'localhost';
FLUSH PRIVILEGES;

-- Con esto, en backend/.env:
--   DATABASE_URL=mysql://mifolder:CAMBIA_ESTA_CLAVE@localhost:3306/mi_folder
-- (si la contraseña tiene @ : / # o %, escríbela codificada: @ = %40, : = %3A, / = %2F, # = %23, % = %25)
