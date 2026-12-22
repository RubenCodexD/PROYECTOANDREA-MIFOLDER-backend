"""Lista de estudiantes inscritos (Excel que carga el Técnico Académico). El personal de recepción y
los becarios (informes TUS) buscan por C.I., R.U. o nombre; cada búsqueda devuelve pocas
coincidencias. La pestaña "Comunicar" (comunicados.py) la muestra por páginas."""
import re

from django.db import transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.http import JsonResponse

from ..models import CambioPersonal, CargaInscritos, Inscrito
from ..permisos import ErrorApi, api
from .validar import cuerpo, iso

MAX_FILAS = 20000
MAX_SUGERENCIAS = 8


def _puede_buscar(usuario):
    if not (usuario.tiene('recepcion') or usuario.tiene('informes') or usuario.tiene('comunicar')):
        raise ErrorApi('No tienes permiso para esto. Pídelo al Técnico Académico de Kardex.', 403)


def _limpio(valor, maximo):
    return ' '.join(str(valor if valor is not None else '').split())[:maximo]


def _celular(valor):
    """El celular del Excel (la columna es opcional): los 8 dígitos, o vacío si no hay uno válido."""
    m = re.search(r'(?<!\d)(?:\+?591)?([67]\d{7})(?!\d)', re.sub(r'(?<=\d)[ .-](?=\d)', '', str(valor or '')))
    return m[1] if m else ''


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
                    gestion=_limpio(f.get('gestion'), 20), telefono=_celular(f.get('telefono')))


def _info():
    c = CargaInscritos.objects.filter(pk=1).first()
    if not c:
        return {'total': 0, 'archivo': None, 'cargado': None, 'cargadoPor': None}
    return {'total': c.total, 'archivo': c.archivo, 'cargado': iso(c.cargado), 'cargadoPor': c.cargado_nombre}


@api('GET')
def estado(request):
    _puede_buscar(request.user)
    return JsonResponse(_info())


@api('GET', limite=300)
def buscar(request):
    """Sugerencias mientras se escribe: ?q= (C.I., R.U. o partes del nombre; desde 3 caracteres)."""
    _puede_buscar(request.user)
    q = ' '.join(request.GET.get('q', '').split()).upper()[:60]
    if len(q) < 3:
        return JsonResponse({'inscritos': []})
    nombre = Q()
    for palabra in q.split():
        nombre &= Q(nombre__icontains=palabra)
    # Primero el C.I. o R.U. exacto, después los demás por nombre.
    lista = (Inscrito.objects.filter(Q(ci__startswith=q) | Q(ru__startswith=q) | nombre)
             .annotate(exacto=Case(When(Q(ci=q) | Q(ru=q), then=Value(0)), default=Value(1),
                                   output_field=IntegerField()))
             .order_by('exacto', 'nombre')[:MAX_SUGERENCIAS])
    return JsonResponse({'inscritos': [
        {'ci': u.ci, 'ru': u.ru, 'nombre': u.nombre, 'materias': u.materias, 'gestion': u.gestion}
        for u in lista]})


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
            # Los celulares que anotó el personal no se pierden si el Excel nuevo no los trae.
            anotados = dict(Inscrito.objects.exclude(telefono='').values_list('ci', 'telefono'))
            for u in validas.values():
                u.telefono = u.telefono or anotados.get(u.ci, '')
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
