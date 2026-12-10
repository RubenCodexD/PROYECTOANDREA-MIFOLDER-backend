"""Motor de Django para Turso: es el mismo motor de SQLite, solo cambia la conexión (HTTP a Turso).

Se activa en settings.py cuando existe TURSO_DATABASE_URL. Las tablas, migraciones y consultas
son las mismas que con db.sqlite3, porque Turso es SQLite (libSQL) en la nube.
"""
from collections.abc import Mapping

from django.core.exceptions import ImproperlyConfigured
from django.db.backends.base.operations import BaseDatabaseOperations
from django.db.backends.sqlite3 import base as sqlite
from django.db.backends.sqlite3.creation import DatabaseCreation as SQLiteCreation
from django.db.backends.sqlite3.features import DatabaseFeatures as SQLiteFeatures
from django.db.backends.sqlite3.operations import DatabaseOperations as SQLiteOperations
from django.utils.asyncio import async_unsafe

from . import dbapi


class CursorDjango(dbapi.Cursor):
    """Cambia los %s de Django por los ? de SQLite (igual que SQLiteCursorWrapper)."""
    convert_query = sqlite.SQLiteCursorWrapper.convert_query

    def execute(self, query, params=None):
        if params is None:
            return super().execute(query)
        nombres = list(params) if isinstance(params, Mapping) else None
        return super().execute(self.convert_query(query, param_names=nombres), params)

    def executemany(self, query, lista_params):
        lista_params = list(lista_params)
        nombres = list(lista_params[0]) if lista_params and isinstance(lista_params[0], Mapping) else None
        return super().executemany(self.convert_query(query, param_names=nombres), lista_params)


class DatabaseFeatures(SQLiteFeatures):
    # SQLite lo lee de la conexión local; por HTTP se usa el límite clásico de SQLite.
    max_query_params = 999


class DatabaseOperations(SQLiteOperations):
    def last_executed_query(self, cursor, sql, params):
        # El de SQLite le pregunta a la base cómo citar cada valor; aquí sería un viaje extra a Turso.
        return BaseDatabaseOperations.last_executed_query(self, cursor, sql, params)


class DatabaseCreation(SQLiteCreation):
    """Pruebas contra Turso solo con una base aparte, puesta en DATABASES['default']['TEST']['NAME']."""

    def _get_test_db_name(self):
        nombre = self.connection.settings_dict['TEST']['NAME']
        if not nombre:
            raise ImproperlyConfigured(
                "Para correr pruebas en Turso pon la URL de una base de PRUEBAS en TEST['NAME'] "
                "(nunca la base real: las pruebas la llenan con datos).")
        return nombre

    def _create_test_db(self, verbosity, autoclobber, keepdb=False):
        return self._get_test_db_name()

    def _destroy_test_db(self, test_database_name, verbosity):
        pass


class DatabaseWrapper(sqlite.DatabaseWrapper):
    display_name = 'Turso (libSQL)'
    creation_class = DatabaseCreation
    features_class = DatabaseFeatures
    ops_class = DatabaseOperations

    def get_connection_params(self):
        opciones = self.settings_dict['OPTIONS']
        if not self.settings_dict['NAME']:
            raise ImproperlyConfigured('Falta la URL de Turso (TURSO_DATABASE_URL).')
        self.transaction_mode = None
        self.init_commands = []
        return {'url': self.settings_dict['NAME'], 'auth_token': opciones.get('auth_token', ''),
                'timeout': opciones.get('timeout', 30)}

    @async_unsafe
    def get_new_connection(self, conn_params):
        # Las funciones propias de Django para SQLite (fechas truncadas, REGEXP...) no existen en Turso;
        # esta app no las usa. PRAGMA foreign_keys = ON lo envía dbapi en cada conexión.
        return dbapi.connect(**conn_params)

    def create_cursor(self, name=None):
        return self.connection.cursor(factory=CursorDjango)

    def get_database_version(self):
        with self.temporary_connection() as cursor:
            cursor.execute('SELECT sqlite_version()')
            return tuple(int(x) for x in cursor.fetchone()[0].split('.')[:3])
