"""Solo la página publicada habla con la API.

Con PROXY_CLAVE (la misma en Render y como secreto del Worker de Cloudflare), el Worker manda la clave y la IP real
del visitante, y lo que llega directo al servidor sin la clave se rechaza: así nadie inventa su IP para saltarse los
límites de intentos. Sin PROXY_CLAVE no cambia nada (en tu computadora o con nginx, ver PROXIES_CONFIABLES)."""
from django.conf import settings
from django.utils.crypto import constant_time_compare

from .permisos import respuesta_error

LIBRES = {'/', '/api/salud'}  # el "health check" de Render y el aviso que mantiene despierto el servidor


def viene_de_la_pagina(request):
    return bool(settings.PROXY_CLAVE) and constant_time_compare(
        request.META.get('HTTP_X_PROXY_CLAVE', ''), settings.PROXY_CLAVE)


class SoloDesdeLaPagina:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if settings.PROXY_CLAVE and request.path not in LIBRES and not viene_de_la_pagina(request):
            return respuesta_error('Entra por la página de Mi Folder.', 403)
        return self.get_response(request)
