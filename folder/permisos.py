"""Quién puede usar cada dirección de la API y límite de pedidos por minuto."""
import json
from functools import wraps

from django.conf import settings
from django.core.cache import caches
from django.http import JsonResponse


intentos = caches['intentos']


def ip_de(request):
    """IP real del visitante. Detrás de proxies (nginx, Render), cada proxy agrega a
    X-Forwarded-For la IP de quien le habló; con PROXIES_CONFIABLES = n, la IP del visitante es
    la n-ésima desde el final. Las de más a la izquierda las puede inventar cualquiera.
    Con PROXY_CLAVE la dice el Worker de Cloudflare (proxy.py ya comprobó la clave)."""
    if settings.PROXY_CLAVE:
        return request.META.get('HTTP_X_VISITANTE_IP', '') or request.META.get('REMOTE_ADDR', '')
    n = settings.PROXIES_CONFIABLES
    if n > 0:
        cadena = [x.strip() for x in request.META.get('HTTP_X_FORWARDED_FOR', '').split(',') if x.strip()]
        if len(cadena) >= n:
            return cadena[-n]
    return request.META.get('REMOTE_ADDR', '')


# ---------- Límite de intentos (cuenta por minuto, en la caché del servidor) ----------
def anotar_intento(llave, segundos=60):
    intentos.add(llave, 0, segundos)
    try:
        return intentos.incr(llave)
    except ValueError:  # la llave venció justo entre add() e incr()
        intentos.set(llave, 1, segundos)
        return 1


def intentos_agotados(llave, maximo):
    return intentos.get(llave, 0) >= maximo


# ---------- Errores de la API ----------
class ErrorApi(Exception):
    """Se convierte en {"message": ..., "errores": [...]} con el código HTTP indicado."""

    def __init__(self, mensaje, estado=422, errores=None):
        super().__init__(mensaje)
        self.mensaje, self.estado, self.errores = mensaje, estado, errores or [mensaje]


def respuesta_error(mensaje, estado, errores=None):
    return JsonResponse({'message': mensaje, 'errores': errores or [mensaje]}, status=estado)


def api(*metodos, login=True, kardex=False, personal=False, permiso=None, limite=None):
    """Vista JSON: valida método y permisos, limita pedidos por minuto, lee request.json
    y convierte ErrorApi en una respuesta {"message": ...}.

    kardex=True: solo el Técnico Académico de Kardex.
    personal=True: cualquiera del personal (técnico, auxiliar, consultor o becario), sin importar sus permisos.
    permiso="notas" (u otro de Usuario.PERMISOS): el técnico o alguien del personal con ese permiso.
    Con varios, permiso=("recepcion", "comunicar"), alcanza con tener uno."""
    permisos = (permiso,) if isinstance(permiso, str) else permiso
    def decorador(vista):
        @wraps(vista)
        def envuelta(request, *args, **kwargs):
            try:
                if request.method not in metodos:
                    raise ErrorApi('Método no permitido.', 405)
                if login and not request.user.is_authenticated:
                    raise ErrorApi('Inicia sesión para continuar.', 401)
                if kardex and not request.user.es_kardex:
                    raise ErrorApi('Solo para el Técnico Académico de Kardex.', 403)
                if personal and not request.user.es_personal:
                    raise ErrorApi('Solo para el personal de Kardex.', 403)
                if permisos and not any(request.user.tiene(p) for p in permisos):
                    raise ErrorApi('No tienes permiso para esto. Pídelo al Técnico Académico de Kardex.', 403)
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
