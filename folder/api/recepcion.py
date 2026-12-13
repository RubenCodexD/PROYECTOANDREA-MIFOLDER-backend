"""Recepción de folders: el auxiliar de Kardex registra al estudiante (nombre, C.I., R.U.), el tipo de
folder que entrega y revisa con check cada documento. Queda la hora de recepción y quién la hizo.
El Técnico Académico de Kardex ve todas (tiene todos los permisos)."""
import re
from datetime import datetime, time, timedelta

from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from ..models import Recepcion, Requisito
from ..permisos import ErrorApi, api
from .validar import cuerpo, iso

POR_PAGINA = 30
ESTADOS = ('entregado', 'no_aplica', 'falta')


def recepcion_json(r, detalle=False):
    datos = {
        'id': r.id,
        'nombre': r.nombre,
        'ci': r.ci,
        'expedido': r.expedido,
        'ru': r.ru,
        'tipo': r.tipo,
        'tipoNombre': Recepcion.TIPOS.get(r.tipo, r.tipo),
        'recibido': iso(r.recibido),
        'completoDesde': iso(r.completo_desde),
        'requisito': r.requisito or None,
        'requisitoTexto': Recepcion.REQUISITOS.get(r.requisito),
        'despachado': iso(r.despachado),
        'despachadoPor': r.despachado_nombre or None,
        'completo': r.completo,
        'faltan': r.faltan,
        'total': len(r.documentos),
        'registradoPor': r.registrado_nombre,
        'revisadoPor': r.revisado_nombre or None,
        'actualizado': iso(r.actualizado),
    }
    if detalle:
        datos['documentos'] = r.documentos
        datos['observaciones'] = r.observaciones
    return datos


def _texto(datos, campo, nombre, maximo, patron=None, ejemplo=''):
    valor = ' '.join(str(datos.get(campo) or '').split())
    if not valor:
        raise ErrorApi(f'Falta {nombre}.')
    if len(valor) > maximo:
        raise ErrorApi(f'{nombre.capitalize()}: máximo {maximo} caracteres.')
    if patron and not re.fullmatch(patron, valor):
        raise ErrorApi(f'{nombre.capitalize()} no es válido{ejemplo}.')
    return valor


def _datos_estudiante(datos, parcial=False):
    """Valida nombre, C.I., expedido y R.U. Con parcial=True solo los que vienen."""
    limpio, errores = {}, []
    reglas = {
        'nombre': lambda: _texto(datos, 'nombre', 'el nombre', 160).upper(),
        'ci': lambda: _texto(datos, 'ci', 'el C.I.', 20, r'\d{4,12}(-[0-9A-Za-z]{1,3})?', ' (ejemplo: 1234567 o 1234567-1A)').upper(),
        'ru': lambda: _texto(datos, 'ru', 'el R.U.', 20, r'\d{4,12}', ' (solo números)'),
    }
    for campo, regla in reglas.items():
        if parcial and campo not in datos:
            continue
        try:
            limpio[campo] = regla()
        except ErrorApi as e:
            errores.append(e.mensaje)
    if not parcial or 'expedido' in datos:
        exp = str(datos.get('expedido') or '').strip().upper().rstrip('.')
        if exp not in Recepcion.EXPEDIDOS:
            errores.append('Elige dónde se expidió el C.I. (LP, OR, CB, SC, PT, CH, TJ, BN o PD).')
        limpio['expedido'] = exp
    if len(str(limpio.get('nombre', 'xxx'))) < 3:
        errores.append('Escribe el nombre completo.')
    if errores:
        raise ErrorApi(errores[0], errores=errores)
    return limpio


def _recibido(valor):
    """Hora de recepción: ahora, o la que se indique (no en el futuro ni de hace más de 7 días)."""
    if not valor:
        return timezone.now()
    fecha = parse_datetime(str(valor))
    if not fecha:
        raise ErrorApi('La hora de recepción no es válida.')
    if timezone.is_naive(fecha):
        fecha = timezone.make_aware(fecha)
    ahora = timezone.now()
    if fecha > ahora + timedelta(minutes=5) or fecha < ahora - timedelta(days=7):
        raise ErrorApi('La hora de recepción debe ser de los últimos 7 días.')
    return fecha


def parse_date_seguro(texto):
    try:
        return parse_date(texto) if texto else None
    except ValueError:  # fecha imposible, como 2026-02-30
        return None


def _inicio_de(dia):
    return timezone.make_aware(datetime.combine(dia, time.min))


def _aplicar_estados(documentos, estados):
    if estados is None:
        return documentos
    if not isinstance(estados, dict):
        raise ErrorApi('"documentos" debe ser un objeto {código: estado}.')
    validos = {d['codigo'] for d in documentos}
    for codigo, estado in estados.items():
        if codigo not in validos:
            raise ErrorApi('Hay un documento que no es de este folder.')
        if estado not in ESTADOS:
            raise ErrorApi('Cada documento debe estar "entregado", "no_aplica" o "falta".')
    return [{**d, 'estado': estados.get(d['codigo'], d['estado'])} for d in documentos]


def _marcar_completo(r):
    if r.completo and not r.completo_desde:
        r.completo_desde = timezone.now()
    elif not r.completo:
        r.completo_desde = None


@api('GET', 'POST', permiso='recepcion', limite=120)
def recepciones(request):
    if request.method == 'POST':
        datos = cuerpo(request)
        limpio = _datos_estudiante(datos)
        tipo = datos.get('tipo')
        if tipo not in Recepcion.TIPOS:
            raise ErrorApi('Elige el tipo de folder: Técnico Superior, Licenciatura o una modalidad.')
        requisito = datos.get('requisito')
        if requisito not in Recepcion.REQUISITOS_POR_TIPO[tipo]:
            raise ErrorApi('Confirma qué semestres venció el estudiante para este tipo de folder.')
        repetida = Recepcion.objects.filter(ru=limpio['ru'], tipo=tipo).first()
        if repetida:
            raise ErrorApi(
                f'Este R.U. ya tiene una recepción de {Recepcion.TIPOS[tipo]} '
                f'({timezone.localtime(repetida.recibido):%d/%m/%Y %H:%M}). Ábrela para seguir revisando.',
                409)
        # La lista de documentos sale de la guía de ese folder (en su orden) y se guarda tal cual.
        documentos = [{'codigo': q.codigo, 'titulo': q.titulo, 'estado': 'falta'}
                      for q in Requisito.objects.filter(nivel_id=tipo).order_by('orden')]
        r = Recepcion(**limpio, tipo=tipo, requisito=requisito, recibido=_recibido(datos.get('recibido')),
                      documentos=_aplicar_estados(documentos, datos.get('documentos')),
                      observaciones=str(datos.get('observaciones') or '').strip()[:2000],
                      registrado_por=request.user, registrado_nombre=request.user.nombre)
        _marcar_completo(r)
        r.save()
        return JsonResponse({'recepcion': recepcion_json(r, detalle=True)}, status=201)

    lista = Recepcion.objects.all()
    buscar = request.GET.get('buscar', '').strip()[:100]
    if buscar:
        lista = lista.filter(Q(nombre__icontains=buscar) | Q(ci__icontains=buscar) | Q(ru__icontains=buscar))
    tipo = request.GET.get('tipo', '')
    if tipo in Recepcion.TIPOS:
        lista = lista.filter(tipo=tipo)
    # Rango de fechas de recepción (día local, AAAA-MM-DD).
    desde, hasta = request.GET.get('desde', ''), request.GET.get('hasta', '')
    if parse_date_seguro(desde):
        lista = lista.filter(recibido__gte=_inicio_de(parse_date_seguro(desde)))
    if parse_date_seguro(hasta):
        lista = lista.filter(recibido__lt=_inicio_de(parse_date_seguro(hasta) + timedelta(days=1)))
    filas = list(lista)
    estado = request.GET.get('estado', '')
    if estado == 'completo':
        filas = [r for r in filas if r.completo]
    elif estado == 'pendiente':
        filas = [r for r in filas if not r.completo]
    if request.GET.get('todas') == '1':  # para exportar a Excel: todas las filtradas, sin páginas
        return JsonResponse({'filas': [recepcion_json(r) for r in filas[:5000]]})
    paginas = max(1, -(-len(filas) // POR_PAGINA))
    try:
        pagina = min(max(1, int(request.GET.get('pagina', 1))), paginas)
    except ValueError:
        pagina = 1
    hoy = timezone.localdate()
    todas = list(Recepcion.objects.all())
    return JsonResponse({
        'resumen': {
            'total': len(todas),
            'hoy': sum(1 for r in todas if timezone.localtime(r.recibido).date() == hoy),
            'completos': sum(1 for r in todas if r.completo),
            'pendientes': sum(1 for r in todas if not r.completo),
        },
        'tipos': [{'clave': k, 'texto': t} for k, t in Recepcion.TIPOS.items()],
        'expedidos': Recepcion.EXPEDIDOS,
        'pagina': pagina,
        'paginas': paginas,
        'encontrados': len(filas),
        'filas': [recepcion_json(r) for r in filas[(pagina - 1) * POR_PAGINA:pagina * POR_PAGINA]],
    })


def _recepcion(pk):
    r = Recepcion.objects.filter(pk=pk).first()
    if not r:
        raise ErrorApi('No encontramos esa recepción.', 404)
    return r


@api('GET', 'PATCH', 'DELETE', permiso='recepcion', limite=120)
def recepcion(request, pk):
    r = _recepcion(pk)
    if request.method == 'DELETE':
        # Borrar solo lo puede el técnico (por ejemplo, si se registró dos veces por error).
        if not request.user.es_kardex:
            raise ErrorApi('Solo el Técnico Académico de Kardex puede borrar una recepción.', 403)
        r.delete()
        return JsonResponse({'ok': True})
    if request.method == 'PATCH':
        datos = cuerpo(request)
        for campo, valor in _datos_estudiante(datos, parcial=True).items():
            setattr(r, campo, valor)
        if 'recibido' in datos:
            r.recibido = _recibido(datos['recibido'])
        r.documentos = _aplicar_estados(r.documentos, datos.get('documentos'))
        if 'despachado' in datos:
            if datos['despachado'] is True:
                if not r.despachado:
                    r.despachado, r.despachado_nombre = timezone.now(), request.user.nombre
            elif datos['despachado'] is False:
                if not request.user.es_kardex:
                    raise ErrorApi('Solo el Técnico Académico puede anular un despacho.', 403)
                r.despachado, r.despachado_nombre = None, ''
            else:
                raise ErrorApi('"despachado" debe ser verdadero o falso.')
        if 'observaciones' in datos:
            r.observaciones = str(datos['observaciones'] or '').strip()[:2000]
        r.revisado_nombre = request.user.nombre
        _marcar_completo(r)
        r.save()
    return JsonResponse({'recepcion': recepcion_json(r, detalle=True)})
