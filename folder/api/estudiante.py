"""El avance del estudiante que inició sesión y el aviso de pausa de su trámite."""
import re

from django.http import JsonResponse
from django.utils import timezone

from ..models import Avance, Nivel, Seguimiento
from ..permisos import ErrorApi, api
from .validar import cuerpo, fecha_real, objeto, texto

CLAVE_AVANCE = re.compile(r'(real|demo):[a-z_]{1,20}:[a-zA-Z0-9_-]{1,100}')


def pausa_json(s):
    if not s or s.motivo == Seguimiento.RETOMADO:
        return None
    return {'motivo': s.texto(), 'desde': timezone.localtime(s.creado).strftime('%Y-%m-%d')}


@api('GET', 'PUT')
def avance(request):
    if request.method == 'GET':
        mio = request.user.mi_avance()
        ultimo = request.user.seguimientos.filter(autor='estudiante').first()
        return JsonResponse({
            'avance': mio and {
                'level': mio.nivel, 'progress': mio.marcados, 'excluded': mio.no_aplica,
                'workflow': mio.tramite, 'dates': mio.fechas,
            },
            'pausa': pausa_json(ultimo),
        })

    datos = cuerpo(request)
    if datos.get('level') not in Nivel.CLAVES:
        raise ErrorApi('«level» no es válido.')
    marcados = objeto(datos, 'progress', 500)
    no_aplica = objeto(datos, 'excluded', 500)
    flujo = objeto(datos, 'workflow')
    if not all(isinstance(v, dict) for v in flujo.values()):
        raise ErrorApi('«workflow» no es válido.')
    fechas = datos.get('dates') or {}
    if not isinstance(fechas, dict) or len(fechas) > 100:
        raise ErrorApi('«dates» no es válido.')

    nuevos = {
        'nivel': datos['level'],
        # Solo se guardan claves con forma "real:azul:azul_ci" marcadas en true.
        'marcados': {k: True for k, v in marcados.items() if v is True and CLAVE_AVANCE.fullmatch(k)},
        'no_aplica': {k: True for k, v in no_aplica.items() if v is True and CLAVE_AVANCE.fullmatch(k)},
        'tramite': {k: v for k, v in flujo.items() if k in ('azul', 'naranja')},
        # Solo fechas que existen, de claves con la misma forma.
        'fechas': {k: v for k, v in fechas.items() if fecha_real(v) and CLAVE_AVANCE.fullmatch(k)},
    }
    mio, creado = Avance.objects.get_or_create(usuario=request.user, defaults=nuevos)
    cambios = [c for c, v in nuevos.items() if getattr(mio, c) != v]
    if cambios:  # sin cambios no se toca "actualizado": así el panel sabe cuándo avanzó de verdad
        for c in cambios:
            setattr(mio, c, nuevos[c])
        mio.save(update_fields=[*cambios, 'actualizado'])
    return JsonResponse({'ok': True})


@api('POST', limite=20)
def seguimiento(request):
    """El estudiante avisa que pausó su trámite (y por qué) o que lo retomó."""
    datos = cuerpo(request)
    motivo = datos.get('motivo')
    if motivo not in (*Seguimiento.MOTIVOS, Seguimiento.RETOMADO):
        raise ErrorApi('«motivo» no es válido.')
    detalle = texto(datos.get('detalle'), 'detalle', 500)
    s = Seguimiento.objects.create(
        usuario=request.user, autor='estudiante', motivo=motivo, detalle=detalle)
    return JsonResponse({'pausa': pausa_json(s)})
