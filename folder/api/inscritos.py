"""Lista de estudiantes inscritos (Excel que carga el Técnico Académico). El personal de recepción
busca de a uno por C.I.; la lista completa nunca se entrega por la API."""
import re

from django.db import transaction
from django.http import JsonResponse

from ..models import CambioPersonal, CargaInscritos, Inscrito
from ..permisos import ErrorApi, api
from .validar import cuerpo, iso

MAX_FILAS = 20000


def _limpio(valor, maximo):
    return ' '.join(str(valor if valor is not None else '').split())[:maximo]


def _fila(f):
    """Devuelve un Inscrito o None si la fila no sirve (sin C.I. o sin nombre válidos)."""
    if not isinstance(f, dict):
        return None
    ci = _limpio(f.get('ci'), 20).upper().replace(' ', '')
    ru = _limpio(f.get('ru'), 20).replace(' ', '')
    nombre = _limpio(f.get('nombre'), 160).upper()
    if not re.fullmatch(r'\d{4,12}(-[0-9A-Z]{1,3})?', ci) or len(nombre) < 3 or not re.fullmatch(r'\d{4,12}', ru):
        return None
    return Inscrito(ci=ci, ru=ru, nombre=nombre, materias=_limpio(f.get('materias'), 500),
                    gestion=_limpio(f.get('gestion'), 20))


def _info():
    c = CargaInscritos.objects.filter(pk=1).first()
    if not c:
        return {'total': 0, 'archivo': None, 'cargado': None, 'cargadoPor': None}
    return {'total': c.total, 'archivo': c.archivo, 'cargado': iso(c.cargado), 'cargadoPor': c.cargado_nombre}


@api('GET', permiso='recepcion')
def estado(request):
    return JsonResponse(_info())


@api('GET', permiso='recepcion', limite=120)
def buscar(request):
    ci = ''.join(request.GET.get('ci', '').split()).upper()[:20]
    u = Inscrito.objects.filter(ci=ci).first() if ci else None
    return JsonResponse({'inscrito': u and {
        'ci': u.ci, 'ru': u.ru, 'nombre': u.nombre, 'materias': u.materias, 'gestion': u.gestion}})


@api('POST', 'DELETE', kardex=True, limite=10)
def cargar(request):
    if request.method == 'DELETE':
        with transaction.atomic():
            Inscrito.objects.all().delete()
            CargaInscritos.objects.all().delete()
        resumen = 'Borró la lista de inscritos.'
    else:
        datos = cuerpo(request)
        filas = datos.get('filas')
        if not isinstance(filas, list) or not filas:
            raise ErrorApi('El Excel no tiene estudiantes.')
        if len(filas) > MAX_FILAS:
            raise ErrorApi(f'La lista es muy grande (máximo {MAX_FILAS}).')
        validas = {}
        for f in filas:
            u = _fila(f)
            if u:
                validas[u.ci] = u  # si un C.I. se repite, queda la última fila
        if not validas:
            raise ErrorApi('No se reconoció ningún estudiante (se necesitan carnet, R.U. y nombres).')
        with transaction.atomic():
            Inscrito.objects.all().delete()
            Inscrito.objects.bulk_create(validas.values(), batch_size=500)
            CargaInscritos.objects.update_or_create(pk=1, defaults={
                'archivo': _limpio(datos.get('archivo'), 200) or 'lista.xlsx', 'total': len(validas),
                'cargado_nombre': request.user.nombre})
        resumen = f'Cargó la lista de inscritos ({len(validas)} estudiantes).'
    CambioPersonal.objects.create(usuario=request.user, nombre=request.user.nombre, persona=request.user,
                                  persona_nombre='Lista de inscritos', resumen=resumen)
    info = _info()
    if request.method == 'POST':
        info['omitidas'] = len(filas) - info['total']
    return JsonResponse(info)
