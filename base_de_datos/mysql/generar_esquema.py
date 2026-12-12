"""Vuelve a generar esquema_mysql.sql desde las migraciones, SIN necesitar un servidor MySQL.
Uso (desde la carpeta backend):  python base_de_datos/mysql/generar_esquema.py"""
import os
import sys
from pathlib import Path

backend = Path(__file__).resolve().parents[2]
salida = Path(__file__).with_name('esquema_mysql.sql')
CABECERA = """-- Mi Folder · esquema para MySQL 8 (generado desde las migraciones de Django).
-- NO hace falta ejecutarlo: "python manage.py migrate" crea estas mismas tablas.
-- Sirve para revisar las tablas en Toad o para crearlas a mano en una base vacía.
-- Va en orden: cada bloque es una migración (por eso hay ALTER TABLE después de CREATE TABLE).
-- Se vuelve a generar cuando cambian los modelos (ver MODELO.md).

SET NAMES utf8mb4;

"""
sys.path.insert(0, str(backend))
os.chdir(backend)
os.environ['DATABASE_URL'] = 'mysql://u:p@localhost:3306/mi_folder'
os.environ['DEBUG'] = 'true'
os.environ['TURSO_DATABASE_URL'] = ''
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

import django  # noqa: E402
from django.db.backends.mysql import base  # noqa: E402

# Finge un servidor MySQL 8.0 para no necesitar conexión.
base.DatabaseWrapper.mysql_server_data = {
    'version': '8.0.40', 'sql_mode': 'STRICT_TRANS_TABLES', 'default_storage_engine': 'InnoDB',
    'sql_auto_is_null': False, 'lower_case_table_names': 0, 'has_zoneinfo_database': True,
}
base.DatabaseWrapper.mysql_server_info = '8.0.40'
from django.db.backends.mysql import features  # noqa: E402
features.DatabaseFeatures._mysql_storage_engine = 'InnoDB'
django.setup()

from django.db import connection  # noqa: E402
from django.db.backends.mysql.schema import DatabaseSchemaEditor  # noqa: E402
from django.db.migrations.loader import MigrationLoader  # noqa: E402


def quote_value(self, value):
    if isinstance(value, bool):
        return '1' if value else '0'
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("\\", "\\\\").replace("'", "''") + "'"


DatabaseSchemaEditor.quote_value = quote_value


def _field_should_be_indexed(self, model, field):
    # Igual que Django con InnoDB: las llaves foráneas ya tienen índice por su restricción.
    from django.db.backends.base.schema import BaseDatabaseSchemaEditor
    if not BaseDatabaseSchemaEditor._field_should_be_indexed(self, model, field):
        return False
    return not (field.get_internal_type() == 'ForeignKey' and field.db_constraint)


DatabaseSchemaEditor._field_should_be_indexed = _field_should_be_indexed

loader = MigrationLoader(None, ignore_no_migrations=True)
plan = []
for nodo in sorted(loader.graph.leaf_nodes()):
    for paso in loader.graph.forwards_plan(nodo):
        if paso not in plan:
            plan.append(paso)

partes = []
for clave in plan:
    migracion = loader.graph.nodes[clave]
    estado = loader.project_state(clave, at_end=False)
    with connection.schema_editor(collect_sql=True, atomic=False) as editor:
        migracion.apply(estado, editor, collect_sql=True)
    sql = [x for x in editor.collected_sql if not x.startswith('--')]
    if sql:
        partes.append(f'-- ===== {clave[0]}.{clave[1]} =====\n' + '\n'.join(sql) + '\n')
salida.write_text(CABECERA + '\n'.join(partes), encoding='utf-8')
print(len(plan), 'migraciones')
