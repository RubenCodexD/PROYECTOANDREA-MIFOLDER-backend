"""Conexión mínima (estilo DB-API 2.0, como sqlite3) a Turso por HTTP, sin instalar nada.

Usa el protocolo "Hrana over HTTP" de Turso/libSQL: cada envío es un POST a /v2/pipeline.
- Fuera de una transacción, cada consulta abre y cierra su propio "stream" (una conexión en Turso).
- Desde BEGIN hasta COMMIT/ROLLBACK se reutiliza el mismo stream con el "baton" que devuelve Turso.
Los errores son las mismas clases de sqlite3, así Django los trata igual que con SQLite local.
"""
import base64
import datetime
import http.client
import json
import re
from collections import deque
from collections.abc import Mapping
from sqlite3 import IntegrityError, InterfaceError, OperationalError
from urllib.parse import parse_qs, urlsplit

paramstyle = 'qmark'

_BEGIN = re.compile(r'\s*BEGIN\b', re.I)
# ROLLBACK TO <savepoint> no termina la transacción.
_FIN = re.compile(r'\s*(COMMIT|END|ROLLBACK(?!\s+(TRANSACTION\s+)?TO\b))\b', re.I)
_FOREIGN_KEYS = re.compile(r'\s*PRAGMA\s+foreign_keys\s*=\s*(\w+)', re.I)


def connect(url, auth_token='', timeout=30):
    return Connection(url, auth_token, timeout)


def _en_transaccion(sql, actual):
    """Estado de la transacción después de ejecutar `sql`."""
    if _BEGIN.match(sql):
        return True
    if _FIN.match(sql):
        return False
    return actual


def _valor(v):
    """Valor de Python => valor de Turso."""
    if v is None:
        return {'type': 'null'}
    if isinstance(v, bool):
        v = int(v)
    if isinstance(v, int):
        return {'type': 'integer', 'value': str(v)}
    if isinstance(v, float):
        return {'type': 'float', 'value': v}
    if isinstance(v, (bytes, bytearray, memoryview)):
        return {'type': 'blob', 'base64': base64.b64encode(bytes(v)).decode()}
    if isinstance(v, datetime.datetime):
        v = v.isoformat(' ')
    elif isinstance(v, datetime.date):
        v = v.isoformat()
    return {'type': 'text', 'value': str(v)}


def _python(v):
    """Valor de Turso => valor de Python (los mismos tipos que devuelve sqlite3)."""
    tipo = v['type']
    if tipo == 'null':
        return None
    if tipo == 'integer':
        return int(v['value'])
    if tipo == 'float':
        return float(v['value'])
    if tipo == 'blob':
        b = v['base64']
        return base64.b64decode(b + '=' * (-len(b) % 4))
    return v['value']


def _sentencia(sql, params=()):
    stmt = {'sql': sql, 'want_rows': True}
    if isinstance(params, Mapping):
        stmt['named_args'] = [{'name': k if k[:1] in ':@$' else ':' + k, 'value': _valor(v)}
                              for k, v in params.items()]
    elif params:
        stmt['args'] = [_valor(v) for v in params]
    return {'type': 'execute', 'stmt': stmt}


def _error(e):
    mensaje = e.get('message') or 'Error de Turso'
    codigo = e.get('code') or ''
    if 'CONSTRAINT' in codigo or 'constraint failed' in mensaje:
        return IntegrityError(mensaje)
    return OperationalError(mensaje)


class Cursor:
    arraysize = 1

    def __init__(self, connection):
        self.connection = connection
        self.description = None
        self.rowcount = -1
        self.lastrowid = None
        self._filas = deque()

    def _cargar(self, resultado):
        cols = resultado.get('cols') or []
        self.description = tuple((c.get('name'), None, None, None, None, None, None) for c in cols) or None
        self._filas = deque(tuple(_python(v) for v in fila) for fila in resultado.get('rows') or [])
        self.rowcount = resultado.get('affected_row_count', -1)
        if resultado.get('last_insert_rowid') is not None:
            self.lastrowid = int(resultado['last_insert_rowid'])

    def execute(self, sql, params=()):
        self._cargar(self.connection._ejecutar([(sql, params)])[0])
        return self

    def executemany(self, sql, lista_params):
        resultados = self.connection._ejecutar([(sql, p) for p in lista_params])
        self.description, self._filas = None, deque()
        self.rowcount = sum(r.get('affected_row_count', 0) for r in resultados)
        return self

    def fetchone(self):
        return self._filas.popleft() if self._filas else None

    def fetchmany(self, size=None):
        size = size or self.arraysize
        return [self._filas.popleft() for _ in range(min(size, len(self._filas)))]

    def fetchall(self):
        filas, self._filas = list(self._filas), deque()
        return filas

    def __iter__(self):
        return iter(self.fetchone, None)

    def close(self):
        self._filas = deque()


class Connection:
    # Lo usa Django (sqlite3 lo tiene). Aquí siempre es "autocommit": las transacciones se abren con BEGIN.
    isolation_level = None

    def __init__(self, url, auth_token='', timeout=30):
        partes = urlsplit(url)
        if partes.scheme not in ('libsql', 'https', 'wss', 'http', 'ws'):
            raise InterfaceError(f'URL de Turso no válida: {url!r} (debe empezar con libsql:// o https://)')
        self._segura = partes.scheme in ('libsql', 'https', 'wss')
        self._host = partes.hostname
        self._puerto = partes.port
        self._ruta = partes.path.rstrip('/') + '/v2/pipeline'
        # El token también puede venir en la URL: libsql://...?authToken=xxx
        self._token = auth_token or parse_qs(partes.query).get('authToken', [''])[0]
        self._timeout = timeout
        self._http = None
        self._baton = None
        self._foreign_keys = True
        self.in_transaction = False

    # --- HTTP ---

    def _post(self, cuerpo):
        datos = json.dumps(cuerpo).encode()
        cabeceras = {'Content-Type': 'application/json'}
        if self._token:
            cabeceras['Authorization'] = f'Bearer {self._token}'
        for intento in range(2):
            reutilizada = self._http is not None
            if not reutilizada:
                clase = http.client.HTTPSConnection if self._segura else http.client.HTTPConnection
                self._http = clase(self._host, self._puerto, timeout=self._timeout)
            try:
                self._http.request('POST', self._ruta, datos, cabeceras)
                respuesta = self._http.getresponse()
                texto = respuesta.read()
                break
            except (http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError) as e:
                # Turso cerró la conexión que estaba guardada sin usar: se reintenta una vez con una nueva.
                self._http.close()
                self._http = None
                if intento or not reutilizada:
                    raise OperationalError(f'No se pudo conectar con Turso: {e}') from e
            except OSError as e:
                self._http.close()
                self._http = None
                raise OperationalError(f'No se pudo conectar con Turso: {e}') from e
        if respuesta.status != 200:
            try:
                detalle = json.loads(texto).get('error') or texto.decode()
            except ValueError:
                detalle = texto.decode(errors='replace')
            if respuesta.status in (401, 403):
                detalle = f'token inválido o vencido ({detalle})'
            raise OperationalError(f'Turso respondió {respuesta.status}: {detalle}')
        return json.loads(texto)

    # --- Consultas ---

    def _ejecutar(self, sentencias):
        """Ejecuta [(sql, params), ...] en Turso y devuelve el resultado de cada una."""
        pedidos = []
        if self._baton is None:  # stream nuevo: se repite la configuración de la conexión
            pedidos.append(_sentencia(f"PRAGMA foreign_keys = {'ON' if self._foreign_keys else 'OFF'}"))
        inicio = len(pedidos)
        abierta = self.in_transaction
        for sql, params in sentencias:
            pedidos.append(_sentencia(sql, params))
            abierta = _en_transaccion(sql, abierta)
        if not abierta:
            pedidos.append({'type': 'close'})

        try:
            respuesta = self._post({'baton': self._baton, 'requests': pedidos})
        except OperationalError:
            # Si se pierde el stream, Turso deshace la transacción que estaba abierta.
            self._baton, self.in_transaction = None, False
            raise
        resultados = respuesta['results']

        error = None
        en_transaccion = self.in_transaction
        for (sql, _), r in zip(sentencias, resultados[inicio:]):
            if r['type'] != 'ok':
                error = error or r['error']
                continue
            if not en_transaccion and (m := _FOREIGN_KEYS.match(sql)):
                self._foreign_keys = m[1].upper() in ('ON', '1', 'TRUE', 'YES')
            en_transaccion = _en_transaccion(sql, en_transaccion)
        if inicio and resultados[0]['type'] != 'ok':
            error = resultados[0]['error']

        if abierta:
            self._baton = respuesta.get('baton')
            self.in_transaction = en_transaccion
            if not en_transaccion:  # el BEGIN falló: no se deja el stream abierto
                self._cerrar_stream()
        else:
            self._baton, self.in_transaction = None, False
        if error:
            raise _error(error)
        return [r['response']['result'] for r in resultados[inicio:inicio + len(sentencias)]]

    def _cerrar_stream(self):
        if self._baton is not None:
            baton, self._baton = self._baton, None
            try:
                self._post({'baton': baton, 'requests': [{'type': 'close'}]})
            except OperationalError:
                pass

    def cursor(self, factory=None):
        return (factory or Cursor)(self)

    def execute(self, sql, params=()):
        return self.cursor().execute(sql, params)

    def commit(self):
        if self.in_transaction:
            self._ejecutar([('COMMIT', ())])

    def rollback(self):
        if self.in_transaction:
            self._ejecutar([('ROLLBACK', ())])

    def close(self):
        self._cerrar_stream()
        self.in_transaction = False
        if self._http is not None:
            self._http.close()
            self._http = None
