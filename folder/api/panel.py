"""Panel de Kardex: estadísticas, seguimiento de estudiantes, notas, contraseñas y colación."""
import secrets
import string

from django.conf import settings
from django.db import transaction
from django.db.models import Count
from django.http import JsonResponse
from django.utils import timezone

from .. import calculos
from ..forms import ColacionForm, NotaForm
from ..models import CambioGuia, Carta, Colacion, Recepcion, Requisito, Seguimiento, Usuario
from ..permisos import ErrorApi, api
from .estudiante import solo_digitos
from .recepcion import recepciones_de
from .validar import cuerpo, formulario, iso

NIVELES_CORTO = {'azul': 'Azul', 'naranja': 'Naranja', 'crema_ts': 'Crema T.S.', 'crema_lic': 'Crema Lic.'}
NIVELES_LARGO = {'azul': 'Azul · Técnico Superior', 'naranja': 'Naranja · Licenciatura',
                 'crema_ts': 'Crema · Técnico Superior', 'crema_lic': 'Crema · Licenciatura'}
POR_PAGINA = 50


def clave_temporal():
    """Contraseña fácil de dictar, por ejemplo folder-4821k7p. Se muestra una sola vez."""
    alfabeto = string.ascii_lowercase + string.digits
    return f'folder-{secrets.randbelow(9000) + 1000}' + ''.join(secrets.choice(alfabeto) for _ in range(3))


def _requisitos():
    todos = list(Requisito.objects.all())
    por_nivel = {}
    for r in todos:
        por_nivel.setdefault(r.nivel_id, []).append(r)
    return todos, por_nivel, {(r.nivel_id, r.codigo): r for r in todos}


def _estudiante(pk):
    u = Usuario.objects.filter(pk=pk, rol='estudiante').first()
    if not u:
        raise ErrorApi('No encontramos a ese estudiante.', 404)
    return u


def _colacion_json(c):
    return {'fecha': c.fecha.isoformat() if c.fecha else None, 'texto': c.texto or None}


def fila_json(f, nombres=NIVELES_CORTO):
    u, t, p = f['user'], f['tencia'], f['pausa']
    return {
        'id': u.id,
        'nombre': u.nombre,
        'email': u.email,
        'registroUniversitario': u.registro_universitario,
        'nivel': f['nivel'],
        'nivelNombre': nombres.get(f['nivel']),
        'porcentaje': f['porcentaje'],
        'dias': f['dias'],
        'diasTexto': f['dias_texto'],
        'entregado': f['entregado'],
        'inactivo': f['inactivo'],
        'atencion': f['atencion'],
        'pausa': p and {'motivo': p.texto(), 'desde': iso(p.creado)},
        'tencia': t and {'estado': t['estado'], 'sacada': iso(t['sacada']),
                         'vence': iso(t['vence']), 'dias': t['dias']},
    }


@api('GET', permiso='ver_panel')
def panel(request):
    todos, por_nivel, indice = _requisitos()
    estudiantes = (Usuario.objects.filter(rol='estudiante')
                   .select_related('avance').prefetch_related('seguimientos'))
    filas = [calculos.fila_estudiante(u, por_nivel, indice) for u in estudiantes]
    filas.sort(key=lambda f: (f['atencion'], f['dias']), reverse=True)

    # Buscador: por nombre, R.U. o correo (sin importar mayúsculas).
    buscar = request.GET.get('buscar', '').strip()[:100]
    encontrados = [f for f in filas if buscar.lower() in
                   f'{f["user"].nombre} {f["user"].registro_universitario} {f["user"].email}'.lower()]
    paginas = max(1, -(-len(encontrados) // POR_PAGINA))
    try:
        pagina = min(max(1, int(request.GET.get('pagina', 1))), paginas)
    except ValueError:
        pagina = 1
    inicio = (pagina - 1) * POR_PAGINA

    etapas = dict.fromkeys(NIVELES_CORTO, 0)
    motivos = dict.fromkeys(Seguimiento.MOTIVOS, 0)
    for f in filas:
        if f['nivel'] in etapas:
            etapas[f['nivel']] += 1
        if f['pausa'] and f['pausa'].motivo in motivos:
            motivos[f['pausa'].motivo] += 1
    cartas = dict(Carta.objects.values_list('tipo').annotate(total=Count('id')))
    # Folders que recibió el auxiliar en la ventanilla, por trámite (no depende de las cuentas de estudiantes).
    recibidos = dict(Recepcion.objects.values_list('tipo').annotate(total=Count('id')))
    despachados = dict(Recepcion.objects.filter(despachado__isnull=False).values_list('tipo')
                       .annotate(total=Count('id')))

    def tencias(estado):
        return sum(1 for f in filas if f['tencia'] and f['tencia']['estado'] == estado)

    return JsonResponse({
        'resumen': {
            'estudiantes': len(filas),
            'requisitos': len(todos),
            'entregados': sum(1 for f in filas if f['entregado']),
            'enPausa': sum(1 for f in filas if f['pausa']),
            'inactivos': sum(1 for f in filas if f['inactivo']),
            'vencidas': tencias('vencida'),
            'porVencer': tencias('por_vencer'),
            'totalCartas': sum(cartas.values()),
            'diasInactivo': calculos.DIAS_INACTIVO,
        },
        'etapas': [{'clave': k, 'texto': NIVELES_LARGO[k], 'total': etapas[k]} for k in NIVELES_LARGO],
        'motivos': [{'clave': k, 'texto': t, 'total': motivos[k]} for k, t in Seguimiento.MOTIVOS.items()],
        'cartas': [{'clave': k, 'texto': t, 'total': cartas.get(k, 0)} for k, t in Carta.TIPOS.items()],
        'recepciones': [{'clave': k, 'texto': t, 'recibidos': recibidos.get(k, 0), 'despachados': despachados.get(k, 0)}
                        for k, t in Recepcion.TIPOS.items()],
        # Aviso si la cuenta todavía usa la contraseña de ejemplo o la que le dio el técnico.
        'claveInicial': (request.user.debe_cambiar_clave
                         or request.user.check_password(settings.CLAVE_KARDEX_EJEMPLO)),
        'colacion': _colacion_json(Colacion.actual()),
        # Últimos cambios de la guía: quién, cuándo y qué.
        'cambiosGuia': [
            {'id': c.id, 'creado': iso(c.creado), 'nombre': c.nombre,
             'nivel': NIVELES_LARGO.get(c.nivel, c.nivel), 'version': c.version, 'resumen': c.resumen}
            for c in CambioGuia.objects.all()[:15]
        ],
        'buscar': buscar,
        'pagina': pagina,
        'paginas': paginas,
        'encontrados': len(encontrados),
        'filas': [fila_json(f) for f in encontrados[inicio:inicio + POR_PAGINA]],
    })


@api('GET', permiso='ver_panel')
def estudiante(request, pk):
    u = _estudiante(pk)
    _, por_nivel, indice = _requisitos()
    fila = calculos.fila_estudiante(u, por_nivel, indice)
    return JsonResponse({
        'estudiante': {'id': u.id, 'nombre': u.nombre, 'email': u.email,
                       'registroUniversitario': u.registro_universitario, 'creado': iso(u.creado),
                       'celular': u.telefono if u.contacto_aceptado else '',
                       'vinculada': u.esta_vinculada,
                       'vinculadaPor': u.vinculado_nombre if u.esta_vinculada else None,
                       'recepciones': [{'id': r.id, 'tipoNombre': Recepcion.TIPOS.get(r.tipo, r.tipo),
                                        'etapaTexto': Recepcion.ETAPAS.get(r.etapa, r.etapa),
                                        'despachado': iso(r.despachado)} for r in recepciones_de(u)]},
        'fila': fila_json(fila, NIVELES_LARGO),
        'historial': [
            {'id': s.id, 'creado': iso(s.creado), 'autor': s.autor, 'autorNombre': s.autor_nombre or None,
             'texto': s.texto(), 'detalle': s.detalle}
            for s in u.seguimientos.all()
        ],
    })


@api('POST', permiso='notas')
def nota(request, pk):
    u = _estudiante(pk)
    datos = formulario(NotaForm(cuerpo(request)))
    Seguimiento.objects.create(usuario=u, autor='kardex', autor_nombre=request.user.nombre,
                               motivo=Seguimiento.NOTA, detalle=datos['detalle'])
    return JsonResponse({'ok': True}, status=201)


@api('POST', permiso='claves')
def nueva_clave(request, pk):
    """El estudiante olvidó su contraseña: Kardex le da una nueva (se muestra una sola vez)."""
    u = _estudiante(pk)
    clave = clave_temporal()
    u.set_password(clave)
    u.debe_cambiar_clave = True  # la página se lo pide al ingresar
    u.save()
    Seguimiento.objects.create(usuario=u, autor='kardex', autor_nombre=request.user.nombre,
                               motivo=Seguimiento.NOTA, detalle='Kardex le dio una contraseña nueva.')
    return JsonResponse({'clave': clave})


@api('POST', permiso=('recepcion', 'claves'), limite=60)
def vincular(request, pk):
    """El personal vio el carnet: el R.U. de esta cuenta es de esa persona, y desde ahora ve su trámite y sus mensajes.
    Solo puede haber una cuenta vinculada por R.U. Con {"vinculada": false} se deshace."""
    u = _estudiante(pk)
    vinculada = cuerpo(request).get('vinculada')
    if not isinstance(vinculada, bool):
        raise ErrorApi('«vinculada» debe ser verdadero o falso.')
    ru = solo_digitos(u.registro_universitario)
    if vinculada and not (u.is_active and 4 <= len(ru) <= 12):
        raise ErrorApi('La cuenta no tiene un R.U. válido. El estudiante lo escribe en «Mi cuenta».')
    with transaction.atomic():
        if vinculada:
            for otra in Usuario.objects.select_for_update().filter(ru_vinculado=ru).exclude(pk=u.pk):
                _poner_vinculo(otra, '', request.user.nombre, 'Kardex quitó el vínculo: su R.U. se vinculó a otra cuenta.')
        _poner_vinculo(u, ru if vinculada else '', request.user.nombre,
                       f'Kardex vinculó su cuenta con el R.U. {ru} (vio su carnet).' if vinculada
                       else 'Kardex quitó el vínculo de su cuenta.')
    return JsonResponse({'vinculada': u.esta_vinculada})


def _poner_vinculo(u, ru, quien, detalle):
    u.ru_vinculado, u.vinculado, u.vinculado_nombre = ru, timezone.now() if ru else None, quien if ru else ''
    u.save(update_fields=['ru_vinculado', 'vinculado', 'vinculado_nombre'])
    Seguimiento.objects.create(usuario=u, autor='kardex', autor_nombre=quien, motivo=Seguimiento.NOTA, detalle=detalle)


@api('PUT', permiso='colacion')
def colacion(request):
    datos = cuerpo(request)
    form = ColacionForm({'fecha': str(datos.get('fecha') or ''), 'texto': str(datos.get('texto') or '')})
    limpio = formulario(form)
    c = Colacion.actual()
    c.fecha, c.texto = limpio['fecha'], limpio['texto']
    c.save()
    return JsonResponse(_colacion_json(c))
