"""La guía de requisitos (todos la leen, solo Kardex la cambia) y el conteo de cartas."""
import re

from django.db import transaction
from django.http import JsonResponse

from ..models import CambioGuia, Carta, Colacion, Nivel, Requisito
from ..permisos import ErrorApi, api
from .validar import cuerpo, fecha_real, texto

CODIGO = re.compile(r'[a-zA-Z0-9_-]{1,100}')


@api('GET', login=False)
def catalogo(request):
    colacion = Colacion.actual()
    guia, procesos, versiones = {}, {}, {}
    for nivel in Nivel.objects.prefetch_related('requisitos'):
        guia[nivel.clave] = [r.para_pagina() for r in nivel.requisitos.all()]
        procesos[nivel.clave] = nivel.proceso
        versiones[nivel.clave] = nivel.version
    return JsonResponse({
        'catalog': guia,
        'process': procesos,
        # Cada folder tiene un número de versión: si dos personas de Kardex editan a la vez,
        # la segunda recibe un aviso en lugar de borrar sin saberlo lo que guardó la primera.
        'versiones': versiones,
        'colacion': {
            'fecha': colacion.fecha.isoformat() if colacion.fecha else None,
            'texto': colacion.texto or None,
        },
    })


@api('PUT', permiso='guia')
def catalogo_actualizar(request, clave):
    """Reemplaza la lista completa de un folder (así también se guarda el orden)."""
    datos = cuerpo(request)
    lista = datos.get('requisitos')
    if not isinstance(lista, list) or len(lista) > 100:
        raise ErrorApi('«requisitos» no es válido.')
    version = datos.get('version')
    if not isinstance(version, int) or isinstance(version, bool):
        raise ErrorApi('«version» no es válido.')

    limpios, vistos = [], set()
    for r in lista:
        if not isinstance(r, dict):
            raise ErrorApi('Cada requisito debe ser un objeto.')
        codigo = str(r.get('id') or '').strip()
        if not CODIGO.fullmatch(codigo) or codigo in vistos:
            raise ErrorApi(f'El identificador «{codigo}» no es válido o está repetido.')
        vistos.add(codigo)
        texto(r.get('title'), 'title', 160, True)
        texto(r.get('description'), 'description', 1200, True)
        texto(r.get('where'), 'where', 400, True)
        texto(r.get('how'), 'how', 1600, True)
        texto(r.get('cost'), 'cost', 150)
        texto(r.get('time'), 'time', 150)
        texto(r.get('check'), 'check', 1000, True)
        texto(r.get('condition'), 'condition', 2000)
        texto(r.get('source'), 'source', 400, True)
        if r.get('validity') not in (None, '', *Requisito.VIGENCIAS):
            raise ErrorApi('«validity» no es válido.')
        if not fecha_real(r.get('date')):
            raise ErrorApi('«date» debe tener la forma AAAA-MM-DD.')
        if 'verified' in r and not isinstance(r['verified'], bool):
            raise ErrorApi('«verified» debe ser verdadero o falso.')
        limpios.append(r)
    proceso = texto(datos.get('proceso'), 'proceso', 6000)

    with transaction.atomic():
        nivel = Nivel.objects.select_for_update().filter(clave=clave).first()
        if not nivel:
            raise ErrorApi('Ese folder no existe.', 404)
        if nivel.version != version:
            raise ErrorApi('Otra persona de Kardex cambió este folder hace un momento. '
                           'Recarga la página para ver sus cambios y vuelve a hacer el tuyo.', 409)
        antes = {r.codigo: r for r in nivel.requisitos.all()}
        orden_antes = list(antes)
        nivel.requisitos.exclude(codigo__in=vistos).delete()
        for orden, r in enumerate(limpios):
            Requisito.objects.update_or_create(
                nivel=nivel, codigo=str(r['id']).strip(),
                defaults={**{k: v for k, v in Requisito.desde_pagina(r).items() if k != 'codigo'},
                          'orden': orden})
        resumen = resumen_de_cambios(antes, orden_antes, limpios, nivel.proceso != proceso)
        nivel.proceso = proceso
        nivel.version += 1
        nivel.save()
        if resumen:
            CambioGuia.objects.create(usuario=request.user, nombre=request.user.nombre, nivel=nivel.clave,
                                      version=nivel.version, resumen=resumen)
    return JsonResponse({'ok': True, 'version': nivel.version})


def resumen_de_cambios(antes, orden_antes, nuevos, cambio_proceso):
    """Texto corto de lo que cambió en un folder, para el historial de la guía."""
    partes = []
    codigos = [str(r['id']).strip() for r in nuevos]
    agregados = [r['title'] for r in nuevos if str(r['id']).strip() not in antes]
    quitados = [r.titulo for c, r in antes.items() if c not in codigos]
    editados = []
    for r in nuevos:
        viejo = antes.get(str(r['id']).strip())
        if not viejo:
            continue
        nuevo = Requisito.desde_pagina(r)
        if any(str(getattr(viejo, k)) != str(v) for k, v in nuevo.items() if k not in ('codigo', 'fecha'))                 or viejo.fecha.isoformat() != nuevo['fecha']:
            editados.append(r['title'])
    if agregados:
        partes.append('Agregó: ' + ', '.join(agregados))
    if quitados:
        partes.append('Quitó: ' + ', '.join(quitados))
    if editados:
        partes.append('Editó: ' + ', '.join(editados))
    if [c for c in codigos if c in antes] != [c for c in orden_antes if c in codigos]:
        partes.append('Cambió el orden')
    if cambio_proceso:
        partes.append('Cambió "¿Qué sigue después?"')
    return '. '.join(partes)[:2000]


@api('POST', login=False, limite=30)
def cartas(request):
    """Cuenta cuántas cartas se generan de cada tipo (sin guardar ningún dato de la carta)."""
    tipo = cuerpo(request).get('tipo')
    if tipo not in Carta.TIPOS:
        raise ErrorApi('«tipo» no es válido.')
    Carta.objects.create(tipo=tipo)
    return JsonResponse({'ok': True})
