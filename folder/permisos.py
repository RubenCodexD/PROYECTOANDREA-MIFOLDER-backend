"""Quién puede usar cada dirección de la API y límite de pedidos por minuto."""
import json
from functools import wraps

from django.core.cache import cache
from django.http import JsonResponse


def ip_de(request):
    return request.META.get('REMOTE_ADDR', '')


# ---------- Límite de intentos (cuenta por minuto, en la caché del servidor) ----------
def anotar_intento(llave, segundos=60):
    cache.add(llave, 0, segundos)
    try:
        return cache.incr(llave)
    except ValueError:  # la llave venció justo entre add() e incr()
        cache.set(llave, 1, segundos)
        return 1


def intentos_agotados(llave, maximo):
    return cache.get(llave, 0) >= maximo


# ---------- Errores de la API ----------
class ErrorApi(Exception):
    """Se convierte en {"message": ..., "errores": [...]} con el código HTTP indicado."""

    def __init__(self, mensaje, estado=422, errores=None):
        super().__init__(mensaje)
        self.mensaje, self.estado, self.errores = mensaje, estado, errores or [mensaje]


def respuesta_error(mensaje, estado, errores=None):
    return JsonResponse({'message': mensaje, 'errores': errores or [mensaje]}, status=estado)


def api(*metodos, login=True, kardex=False, limite=None):
    """Vista JSON: valida método y permisos, limita pedidos por minuto, lee request.json
    y convierte ErrorApi en una respuesta {"message": ...}."""
    def decorador(vista):
        @wraps(vista)
        def envuelta(request, *args, **kwargs):
            try:
                if request.method not in metodos:
                    raise ErrorApi('Método no permitido.', 405)
                if login and not request.user.is_authenticated:
                    raise ErrorApi('Inicia sesión para continuar.', 401)
                if kardex and not request.user.es_kardex:
                    raise ErrorApi('Solo para el personal de Kardex.', 403)
                if limite:
                    quien = request.user.pk or ip_de(request)
                    if anotar_intento(f'api:{vista.__name__}:{quien}') > limite:
                        raise ErrorApi('Demasiados pedidos. Espera un minuto.', 429)
                request.json = None
                if request.body and request.content_type == 'application/json':
                    try:
                        request.json = json.loads(request.body)
                    except ValueError:
                        raise ErrorApi('El cuerpo del pedido debe ser JSON.', 400)
                return vista(request, *args, **kwargs)
            except ErrorApi as e:
                return respuesta_error(e.mensaje, e.estado, e.errores)
        return envuelta
    return decorador


def csrf_fallido(request, reason=''):
    """Django llama a esta vista cuando falta o no coincide el token CSRF (ver settings)."""
    return respuesta_error('La sesión expiró. Recarga la página.', 403)
