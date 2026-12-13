"""Logo de Kardex que se ve en Inicio. El público lo lee; solo el Técnico Académico lo cambia."""
import base64
import binascii
import re

from django.http import HttpResponse, JsonResponse

from ..models import CambioPersonal, LogoKardex
from ..permisos import ErrorApi, api
from .validar import cuerpo

MAX_BYTES = 600 * 1024
# Solo imágenes de mapa de bits (nunca SVG: puede traer código). Se comprueba el contenido,
# no solo el nombre que declara el navegador.
FIRMAS = {
    'image/png': lambda d: d.startswith(b'\x89PNG\r\n\x1a\n'),
    'image/jpeg': lambda d: d.startswith(b'\xff\xd8\xff'),
    'image/webp': lambda d: d[:4] == b'RIFF' and d[8:12] == b'WEBP',
}


def _leer_imagen(valor):
    m = re.fullmatch(r'data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=]+)', str(valor or ''))
    if not m:
        raise ErrorApi('Sube una imagen PNG, JPG o WebP.')
    tipo, texto = m.groups()
    if len(texto) > MAX_BYTES * 4 // 3 + 4:
        raise ErrorApi('La imagen es muy grande (máximo 600 KB).')
    try:
        datos = base64.b64decode(texto, validate=True)
    except binascii.Error:
        raise ErrorApi('La imagen está dañada.')
    if len(datos) > MAX_BYTES:
        raise ErrorApi('La imagen es muy grande (máximo 600 KB).')
    if not FIRMAS[tipo](datos):
        raise ErrorApi('El archivo no es una imagen válida.')
    return tipo, datos


@api('GET', login=False)
def logo(request):
    fila = LogoKardex.objects.filter(pk=1).first()
    if not fila:
        raise ErrorApi('No hay un logo propio.', 404)
    r = HttpResponse(bytes(fila.imagen), content_type=fila.tipo)
    # La dirección lleva ?v=<versión>: al cambiar el logo cambia la dirección.
    r['Cache-Control'] = 'public, max-age=86400'
    return r


@api('PUT', 'DELETE', kardex=True, limite=20)
def cambiar_logo(request):
    if request.method == 'DELETE':
        LogoKardex.objects.all().delete()
        version, resumen = None, 'Volvió al logo de Kardex original.'
    else:
        tipo, datos = _leer_imagen(cuerpo(request).get('imagen'))
        fila, _ = LogoKardex.objects.update_or_create(
            pk=1, defaults={'imagen': datos, 'tipo': tipo, 'subido_nombre': request.user.nombre})
        version, resumen = fila.version, 'Cambió el logo de Kardex.'
    CambioPersonal.objects.create(usuario=request.user, nombre=request.user.nombre,
                                  persona=request.user, persona_nombre='Logo de Kardex', resumen=resumen)
    return JsonResponse({'logo': version})
