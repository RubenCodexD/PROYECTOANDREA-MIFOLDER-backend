"""Convocatorias de la carrera: las ve todo el mundo y las publica cualquier persona del personal de Kardex
(técnico, auxiliar, consultor o becario). El archivo (PDF o imagen) se guarda en la base de datos para que no se
pierda al volver a publicar el servidor."""
import base64
import binascii
import re

from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.views.decorators.csp import csp_override

from ..models import Convocatoria
from ..permisos import ErrorApi, api
from .logo import FIRMAS, _leer_imagen
from .validar import cuerpo, fecha_real, iso, texto

MAX_MB = 3
MAX_BYTES = MAX_MB * 1024 * 1024
# Tope para no llenar la base de datos gratuita (500 MB): 60 archivos de 3 MB son unos 180 MB.
MAX_CONVOCATORIAS = 60
FIRMAS_ARCHIVO = {**FIRMAS, 'application/pdf': lambda d: d.startswith(b'%PDF-')}
EXTENSIONES = {'application/pdf': 'pdf', 'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp'}


def _leer_archivo(valor):
    m = re.fullmatch(r'data:(application/pdf|image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=]+)', str(valor or ''))
    if not m:
        raise ErrorApi('Sube la convocatoria en PDF, PNG, JPG o WebP.')
    tipo, contenido = m.groups()
    grande = ErrorApi(f'El archivo es muy grande (máximo {MAX_MB} MB).')
    if len(contenido) > MAX_BYTES * 4 // 3 + 4:
        raise grande
    try:
        datos = base64.b64decode(contenido, validate=True)
    except binascii.Error:
        raise ErrorApi('El archivo está dañado.')
    if len(datos) > MAX_BYTES:
        raise grande
    if not FIRMAS_ARCHIVO[tipo](datos):
        raise ErrorApi('El archivo no es un PDF ni una imagen válida.')
    return tipo, datos


def _puede_borrar(usuario, c):
    """Quien la publicó o el Técnico Académico."""
    return usuario.is_authenticated and usuario.es_personal and (usuario.es_kardex or c.publicado_por_id == usuario.pk)


def convocatoria_json(c, usuario):
    return {
        'id': c.id,
        'titulo': c.titulo,
        'descripcion': c.descripcion,
        'cierre': iso(c.cierre),
        'cerrada': bool(c.cierre and c.cierre < timezone.localdate()),
        'esPdf': c.tipo == 'application/pdf',
        'publicado': iso(c.creado),
        # Solo para el personal: los nombres de los becarios no salen en la página pública.
        'publicadoPor': c.publicado_nombre if usuario.is_authenticated and usuario.es_personal else None,
        'puedeBorrar': _puede_borrar(usuario, c),
    }


@api('GET', login=False)
def lista(request):
    # Sin los archivos: pesan, y cada uno se pide aparte.
    filas = Convocatoria.objects.defer('archivo', 'portada')
    return JsonResponse({'convocatorias': [convocatoria_json(c, request.user) for c in filas]})


@api('POST', personal=True, limite=20)
def publicar(request):
    datos = cuerpo(request)
    titulo = texto(datos.get('titulo'), 'título', 160, obligatorio=True)
    descripcion = texto(datos.get('descripcion'), 'descripción', 1500)
    cierre = None
    if datos.get('cierre'):
        cierre = fecha_real(datos['cierre'])
        if not cierre:
            raise ErrorApi('La fecha de cierre no es válida.')
    tipo, archivo = _leer_archivo(datos.get('archivo'))
    _, portada = _leer_imagen(datos.get('portada'))
    if Convocatoria.objects.count() >= MAX_CONVOCATORIAS:
        raise ErrorApi(f'Ya hay {MAX_CONVOCATORIAS} convocatorias. Borra las más antiguas para publicar otra.')
    c = Convocatoria.objects.create(titulo=titulo, descripcion=descripcion, cierre=cierre, archivo=archivo, tipo=tipo,
                                    portada=portada, publicado_por=request.user, publicado_nombre=request.user.nombre)
    return JsonResponse({'convocatoria': convocatoria_json(c, request.user)}, status=201)


def _buscar(pk, *campos):
    c = Convocatoria.objects.only('id', *campos).filter(pk=pk).first()
    if not c:
        raise ErrorApi('Esa convocatoria ya no está publicada.', 404)
    return c


@api('DELETE', personal=True, limite=30)
def borrar(request, pk):
    c = _buscar(pk, 'publicado_por')
    if not _puede_borrar(request.user, c):
        raise ErrorApi('Solo puede borrarla quien la publicó o el Técnico Académico de Kardex.', 403)
    Convocatoria.objects.filter(pk=c.pk).delete()
    return JsonResponse({'ok': True})


# El visor de PDF e imágenes del navegador necesita algo más que la política de la API ("nada").
@csp_override({'default-src': ["'none'"], 'img-src': ["'self'"], 'object-src': ["'self'"],
               'style-src': ["'unsafe-inline'"], 'frame-ancestors': ["'none'"]})
@api('GET', login=False)
def archivo(request, pk):
    c = _buscar(pk, 'titulo', 'archivo', 'tipo')
    r = HttpResponse(bytes(c.archivo), content_type=c.tipo)
    nombre = re.sub(r'[^\w -]+', '-', c.titulo).strip()[:80] or 'convocatoria'
    r['Content-Disposition'] = content_disposition_header(False, f'{nombre}.{EXTENSIONES[c.tipo]}')
    r['Cache-Control'] = 'public, max-age=3600'
    return r


@api('GET', login=False)
def portada(request, pk):
    c = _buscar(pk, 'portada')
    datos = bytes(c.portada)
    r = HttpResponse(datos, content_type=next(t for t, es in FIRMAS.items() if es(datos)))
    r['Cache-Control'] = 'public, max-age=86400'
    return r
