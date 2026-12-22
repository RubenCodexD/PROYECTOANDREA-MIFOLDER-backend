"""Recepción de folders: el auxiliar de Kardex registra al estudiante (nombre, C.I., R.U.), el tipo de
folder que entrega y revisa con check cada documento. Queda la hora de recepción y quién la hizo.
El Técnico Académico de Kardex ve todas (tiene todos los permisos)."""
import re
from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from ..forms import telefono_valido
from ..models import AvisoRecepcion, MovimientoRecepcion, Recepcion, Requisito, Usuario
from ..permisos import ErrorApi, api
from .estudiante import palabras_de
from .validar import cuerpo, iso, texto

POR_PAGINA = 30
ESTADOS = ('entregado', 'no_aplica', 'falta')


CODIGO = re.compile(r'[A-Za-z0-9][A-Za-z0-9 ./_-]{0,39}')


def cuentas_de(r):
    """Las cuentas de estudiante que dicen ser de esta recepción (mismo R.U. y al menos una palabra del nombre). El
    personal comprueba con el carnet cuál es la suya y la vincula: solo esa ve el trámite."""
    return [u for u in Usuario.objects.filter(rol='estudiante', is_active=True, registro_universitario__contains=r.ru)
            if re.sub(r'\D', '', u.registro_universitario) == r.ru and palabras_de(u.nombre) & palabras_de(r.nombre)]


def recepciones_de(u):
    """Las recepciones de Kardex que corresponden a esta cuenta de estudiante (mismo criterio que `cuentas_de`)."""
    ru = re.sub(r'\D', '', u.registro_universitario or '')
    if not ru:
        return []
    mias = palabras_de(u.nombre)
    return [r for r in Recepcion.objects.filter(ru=ru) if mias & palabras_de(r.nombre)]


def telefono_de(r):
    """Celular para avisar: el anotado en la recepción o, si no, el de su cuenta (si aceptó que lo contacten).
    Solo de la cuenta vinculada: otra persona pudo registrarse con este R.U. y poner su propio celular."""
    if r.telefono:
        return r.telefono
    return next((u.telefono for u in cuentas_de(r) if u.esta_vinculada and u.contacto_aceptado), '')


def _mover(r, nombre, nota=''):
    MovimientoRecepcion.objects.create(recepcion=r, etapa=r.etapa, codigo=r.codigo_seguimiento, nota=nota, nombre=nombre)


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
        'etapa': r.etapa,
        'etapaTexto': Recepcion.ETAPAS.get(r.etapa, r.etapa),
        'codigo': r.codigo_seguimiento,
        'completo': r.completo,
        'faltan': r.faltan,
        'total': len(r.documentos),
        'registradoPor': r.registrado_nombre,
        'revisadoPor': r.revisado_nombre or None,
        'actualizado': iso(r.actualizado),
        'version': r.version,
    }
    if detalle:
        datos['documentos'] = r.documentos
        datos['observaciones'] = r.observaciones
        datos['telefono'] = telefono_de(r)
        datos['telefonoPropio'] = r.telefono
        datos['cuentas'] = [{'id': u.id, 'nombre': u.nombre, 'email': u.email, 'creado': iso(u.creado),
                             'vinculada': u.esta_vinculada, 'vinculadaPor': u.vinculado_nombre if u.esta_vinculada else None}
                            for u in cuentas_de(r)]
        datos['movimientos'] = [{'etapa': Recepcion.ETAPAS.get(m.etapa, m.etapa), 'codigo': m.codigo, 'nota': m.nota,
                                 'nombre': m.nombre, 'creado': iso(m.creado)} for m in r.movimientos.all()[:30]]
        datos['avisos'] = [{'canal': AvisoRecepcion.CANALES.get(a.canal, a.canal),
                            'motivo': AvisoRecepcion.MOTIVOS.get(a.motivo, a.motivo),
                            'nota': a.nota, 'nombre': a.nombre, 'creado': iso(a.creado)} for a in r.avisos.all()[:30]]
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
        posibles = Recepcion.REQUISITOS_POR_TIPO[tipo]
        requisito = datos.get('requisito') if posibles else ''
        if posibles and requisito not in posibles:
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
        telefono = ''
        if str(datos.get('telefono') or '').strip():  # el celular es opcional
            try:
                telefono = telefono_valido(datos['telefono'])
            except ValidationError as e:
                raise ErrorApi(e.messages[0])
        r = Recepcion(**limpio, telefono=telefono, tipo=tipo, requisito=requisito, recibido=_recibido(datos.get('recibido')),
                      documentos=_aplicar_estados(documentos, datos.get('documentos')),
                      observaciones=str(datos.get('observaciones') or '').strip()[:2000],
                      registrado_por=request.user, registrado_nombre=request.user.nombre)
        _marcar_completo(r)
        r.save()
        _mover(r, request.user.nombre, 'Folder recibido en Kardex')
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
    if request.GET.get('etapa', '') in Recepcion.ETAPAS:
        lista = lista.filter(etapa=request.GET['etapa'])
    filas = list(lista)
    estado = request.GET.get('estado', '')
    if estado == 'completo':
        filas = [r for r in filas if r.completo]
    elif estado == 'pendiente':
        filas = [r for r in filas if not r.completo]
    elif estado == 'despachado':
        filas = [r for r in filas if r.despachado]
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
            'despachados': sum(1 for r in todas if r.despachado),
        },
        'tipos': [{'clave': k, 'texto': t} for k, t in Recepcion.TIPOS.items()],
        'expedidos': Recepcion.EXPEDIDOS,
        'pagina': pagina,
        'paginas': paginas,
        'encontrados': len(filas),
        'filas': [recepcion_json(r) for r in filas[(pagina - 1) * POR_PAGINA:pagina * POR_PAGINA]],
    })


def _recepcion(pk, para_cambiar=False):
    todas = Recepcion.objects.select_for_update() if para_cambiar else Recepcion.objects
    r = todas.filter(pk=pk).first()
    if not r:
        raise ErrorApi('No encontramos esa recepción.', 404)
    return r


@api('GET', 'PATCH', 'DELETE', permiso='recepcion', limite=120)
@transaction.atomic
def recepcion(request, pk):
    r = _recepcion(pk, para_cambiar=request.method == 'PATCH')
    if request.method == 'DELETE':
        # Borrar solo lo puede el técnico (por ejemplo, si se registró dos veces por error).
        if not request.user.es_kardex:
            raise ErrorApi('Solo el Técnico Académico de Kardex puede borrar una recepción.', 403)
        r.delete()
        return JsonResponse({'ok': True})
    if request.method == 'PATCH':
        datos = cuerpo(request)
        if 'version' in datos and datos['version'] != r.version:
            raise ErrorApi(f'{r.revisado_nombre or "Otra persona"} cambió este folder mientras lo tenías abierto. '
                           'Recarga la página para ver sus cambios y vuelve a hacer el tuyo.', 409)
        for campo, valor in _datos_estudiante(datos, parcial=True).items():
            setattr(r, campo, valor)
        if 'recibido' in datos:
            r.recibido = _recibido(datos['recibido'])
        r.documentos = _aplicar_estados(r.documentos, datos.get('documentos'))
        cambio, nota = False, texto(datos.get('nota'), 'nota', 200)
        if 'etapa' in datos and datos['etapa'] != r.etapa:
            if datos['etapa'] not in Recepcion.ETAPAS_EDITABLES:
                raise ErrorApi('Esa etapa no existe. «Entregado» se marca al despachar con la carta de conformidad.')
            if r.despachado:
                raise ErrorApi('Este folder ya fue entregado al estudiante.')
            r.etapa, cambio = datos['etapa'], True
        if 'codigo' in datos:
            codigo = texto(datos['codigo'], 'código', 40)
            if codigo and not CODIGO.fullmatch(codigo):
                raise ErrorApi('El código solo lleva letras, números, espacios y . / _ -')
            cambio = cambio or codigo != r.codigo_seguimiento
            r.codigo_seguimiento = codigo
        if 'telefono' in datos:
            try:
                r.telefono = telefono_valido(datos['telefono']) if str(datos['telefono'] or '').strip() else ''
            except ValidationError as e:
                raise ErrorApi(e.messages[0])
        if 'despachado' in datos:
            if datos['despachado'] is True:
                if not r.despachado:
                    r.despachado, r.despachado_nombre = timezone.now(), request.user.nombre
                    r.etapa, cambio, nota = 'entregado', True, nota or 'Entregado con carta de conformidad'
            elif datos['despachado'] is False:
                if not request.user.es_kardex:
                    raise ErrorApi('Solo el Técnico Académico puede anular un despacho.', 403)
                if r.despachado:
                    r.etapa, cambio, nota = 'listo', True, nota or 'Despacho anulado'
                r.despachado, r.despachado_nombre = None, ''
            else:
                raise ErrorApi('"despachado" debe ser verdadero o falso.')
        if 'observaciones' in datos:
            r.observaciones = str(datos['observaciones'] or '').strip()[:2000]
        r.revisado_nombre = request.user.nombre
        r.version += 1
        _marcar_completo(r)
        r.save()
        if cambio:
            _mover(r, request.user.nombre, nota)
    return JsonResponse({'recepcion': recepcion_json(r, detalle=True)})


@api('POST', permiso=('recepcion', 'comunicar'), limite=60)
def avisar(request, pk):
    """Deja constancia de que alguien del personal avisó al estudiante (el mensaje lo envía esa persona),
    de que el estudiante ya volvió o de cualquier observación al comunicarse con él."""
    r = _recepcion(pk)
    datos = cuerpo(request)
    motivo = datos.get('motivo')
    if motivo not in AvisoRecepcion.MOTIVOS:
        raise ErrorApi('Elige el motivo del aviso.')
    nota = ' '.join(str(datos.get('nota') or '').split())[:300]
    if motivo in ('volvio', 'observacion'):
        canal = datos.get('canal') if datos.get('canal') in AvisoRecepcion.CANALES else 'presencial'
    elif datos.get('canal') in AvisoRecepcion.CANALES:
        canal = datos['canal']
    else:
        raise ErrorApi('Elige cómo se avisó.')
    if motivo == 'observacion' and not nota:
        raise ErrorApi('Escribe la observación.')
    AvisoRecepcion.objects.create(recepcion=r, canal=canal, motivo=motivo, nota=nota, nombre=request.user.nombre)
    if not request.user.tiene('recepcion'):  # el detalle del folder es solo para quien recibe
        return JsonResponse({'ok': True}, status=201)
    return JsonResponse({'recepcion': recepcion_json(r, detalle=True)}, status=201)


@api('GET', permiso='comunicar', limite=120)
def comunicar(request):
    """Panel para avisar a los estudiantes: quién ya fue avisado (código, recoger), quién volvió y las observaciones."""
    buscar = ' '.join(request.GET.get('buscar', '').split())[:100]
    filtro = request.GET.get('filtro', 'por_avisar')
    lista = Recepcion.objects.prefetch_related('avisos')
    if buscar:
        lista = lista.filter(Q(nombre__icontains=buscar) | Q(ci__icontains=buscar) | Q(ru__icontains=buscar)
                             | Q(codigo_seguimiento__icontains=buscar))
    filas = []
    for r in lista:
        avisos = list(r.avisos.all())  # del más nuevo al más viejo
        motivos = {a.motivo for a in avisos}
        volvio = 'volvio' in motivos
        fila = {
            'id': r.id, 'nombre': r.nombre, 'ru': r.ru, 'tipoNombre': Recepcion.TIPOS.get(r.tipo, r.tipo),
            'etapa': r.etapa, 'etapaTexto': Recepcion.ETAPAS.get(r.etapa, r.etapa), 'codigo': r.codigo_seguimiento,
            'telefono': telefono_de(r), 'entregado': bool(r.despachado),
            'comunicoCodigo': 'codigo' in motivos, 'comunicoRecoger': 'recoger' in motivos, 'volvio': volvio,
            'avisos': [{'id': a.id, 'motivo': a.motivo, 'motivoTexto': AvisoRecepcion.MOTIVOS.get(a.motivo, a.motivo),
                        'canal': AvisoRecepcion.CANALES.get(a.canal, a.canal), 'nota': a.nota, 'nombre': a.nombre,
                        'creado': iso(a.creado)} for a in avisos[:8]],
        }
        # Por avisar: ya hay algo que decirle (tiene código o ya puede recoger) y todavía no se le dijo.
        fila['porAvisar'] = not r.despachado and (
            (bool(r.codigo_seguimiento) and not fila['comunicoCodigo'])
            or (r.etapa == 'listo' and not fila['comunicoRecoger']))
        filas.append(fila)
    cuentas = {
        'por_avisar': sum(1 for f in filas if f['porAvisar']),
        'avisados': sum(1 for f in filas if not f['entregado'] and (f['comunicoCodigo'] or f['comunicoRecoger']) and not f['volvio']),
        'volvieron': sum(1 for f in filas if f['volvio']),
        'todos': len(filas),
    }
    elegidas = {
        'por_avisar': lambda f: f['porAvisar'],
        'avisados': lambda f: not f['entregado'] and (f['comunicoCodigo'] or f['comunicoRecoger']) and not f['volvio'],
        'volvieron': lambda f: f['volvio'],
        'todos': lambda f: True,
    }.get(filtro, lambda f: f['porAvisar'])
    return JsonResponse({'cuentas': cuentas, 'filas': [f for f in filas if elegidas(f)][:300]})
