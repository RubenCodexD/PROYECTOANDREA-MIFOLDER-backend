"""Comprobación de que el servidor y la base de datos responden (para los avisos que lo mantienen despierto)."""
from django.db import connection
from django.http import JsonResponse

from ..permisos import api


@api('GET', 'HEAD', login=False, limite=30)
def salud(request):
    """Pública y liviana: no devuelve datos, solo hace una consulta mínima (SELECT 1) para tocar la base."""
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
    except Exception:
        respuesta = JsonResponse({'ok': False}, status=503)
    else:
        respuesta = JsonResponse({'ok': True})
    respuesta['Cache-Control'] = 'no-store'
    return respuesta
