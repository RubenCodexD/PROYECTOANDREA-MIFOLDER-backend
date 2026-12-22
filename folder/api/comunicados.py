"""Pestaña "Comunicar": los estudiantes salen del Excel de inscritos que carga el Técnico Académico.
El mensaje se deja en la página del estudiante (lo ve al ingresar con su cuenta) y/o por WhatsApp
(lo envía la persona desde su WhatsApp; aquí solo queda constancia de quién avisó)."""
import re

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Q
from django.http import JsonResponse
from django.utils import timezone

from ..forms import telefono_valido
from ..models import AvisoRecepcion, Comunicado, Inscrito, Recepcion, Usuario
from ..permisos import ErrorApi, api
from .estudiante import es_de, palabras_de, solo_digitos
from .validar import cuerpo, iso

POR_PAGINA = 20
MAX_MENSAJE = 1500


def _ya_comunicados():
    """Con algún mensaje de esta pestaña, o avisados desde "Folders en trámite"."""
    return (Q(ru__in=Comunicado.objects.values('ru'))
            | Q(ru__in=Recepcion.objects.filter(avisos__motivo__in=['codigo', 'recoger']).values('ru')))


def _folder_de(recepciones):
    """El folder del que se habla: el más nuevo sin entregar o, si todos se entregaron, el último."""
    return next((r for r in recepciones if not r.despachado), recepciones[0] if recepciones else None)


def _filas(inscritos):
    """Arma las filas de una página con pocas consultas (no una por estudiante)."""
    rus = {i.ru for i in inscritos}
    recepciones, comunicados, cuentas = {}, {}, {}
    for r in Recepcion.objects.filter(ru__in=rus):
        recepciones.setdefault(r.ru, []).append(r)
    for c in Comunicado.objects.filter(ru__in=rus):
        comunicados.setdefault(c.ru, []).append(c)
    if rus:
        con_ru = Q()
        for ru in rus:
            con_ru |= Q(registro_universitario__contains=ru)
        for u in Usuario.objects.filter(con_ru, rol='estudiante', is_active=True):
            cuentas.setdefault(solo_digitos(u.registro_universitario), []).append(u)
    filas = []
    for i in inscritos:
        folder = _folder_de(recepciones.get(i.ru, []))
        cuenta = next((u for u in cuentas.get(i.ru, []) if es_de(u, i.ru, i.nombre)), None)
        parecida = any(palabras_de(u.nombre) & palabras_de(i.nombre) for u in cuentas.get(i.ru, []))
        filas.append({
            'ci': i.ci, 'ru': i.ru, 'nombre': i.nombre, 'gestion': i.gestion,
            'telefono': ((folder and folder.telefono) or i.telefono
                         or (cuenta.telefono if cuenta and cuenta.contacto_aceptado else '')),
            'tieneCuenta': bool(cuenta),
            'cuentaSinVincular': not cuenta and parecida,  # verá el mensaje cuando Kardex la vincule
            'folder': folder and {
                'id': folder.id, 'tipoNombre': Recepcion.TIPOS.get(folder.tipo, folder.tipo), 'etapa': folder.etapa,
                'etapaTexto': Recepcion.ETAPAS.get(folder.etapa, folder.etapa), 'codigo': folder.codigo_seguimiento,
                'faltan': [d['titulo'] for d in folder.documentos if d.get('estado') == 'falta'],
            },
            'comunicados': [{
                'id': c.id, 'mensaje': c.mensaje, 'enPagina': c.en_pagina, 'porWhatsapp': c.por_whatsapp,
                'nombre': c.enviado_nombre, 'creado': iso(c.creado), 'leido': iso(c.leido),
            } for c in comunicados.get(i.ru, [])[:8]],
        })
    return filas


@api('GET', permiso='comunicar', limite=120)
def lista(request):
    """Los estudiantes del Excel, de 20 en 20: ?buscar= (C.I., R.U. o nombre) &filtro= &pagina="""
    encontrados = Inscrito.objects.all()
    for palabra in request.GET.get('buscar', '')[:100].split():
        encontrados = encontrados.filter(
            Q(nombre__icontains=palabra) | Q(ci__startswith=palabra.upper()) | Q(ru__startswith=palabra))
    avisados = encontrados.filter(_ya_comunicados())
    cuentas = {'todos': encontrados.count(), 'comunicados': avisados.count()}
    cuentas['sin_comunicar'] = cuentas['todos'] - cuentas['comunicados']
    filtro = request.GET.get('filtro')
    if filtro not in cuentas:
        filtro = 'todos'
    elegidos = {'comunicados': avisados, 'sin_comunicar': encontrados.exclude(_ya_comunicados())}.get(filtro, encontrados)
    paginas = max(1, -(-cuentas[filtro] // POR_PAGINA))
    try:
        pagina = min(max(1, int(request.GET.get('pagina', 1))), paginas)
    except ValueError:
        pagina = 1
    desde = (pagina - 1) * POR_PAGINA
    return JsonResponse({
        'cuentas': cuentas, 'pagina': pagina, 'paginas': paginas,
        'filas': _filas(list(elegidos.order_by('nombre', 'id')[desde:desde + POR_PAGINA])),
    })


@api('POST', permiso='comunicar', limite=60)
def enviar(request):
    datos = cuerpo(request)
    i = Inscrito.objects.filter(ci=str(datos.get('ci') or '')).first()
    if not i:
        raise ErrorApi('Ese estudiante ya no está en la lista. Recarga la página.', 404)
    motivo = datos.get('motivo')
    if motivo not in Comunicado.MOTIVOS:
        raise ErrorApi('Elige de qué trata el mensaje.')
    mensaje = re.sub(r'\n{3,}', '\n\n', str(datos.get('mensaje') or '').replace('\r', '')).strip()
    if not mensaje:
        raise ErrorApi('Escribe el mensaje.')
    if len(mensaje) > MAX_MENSAJE:
        raise ErrorApi(f'El mensaje es muy largo (máximo {MAX_MENSAJE} caracteres).')
    en_pagina, por_whatsapp = datos.get('enPagina') is True, datos.get('porWhatsapp') is True
    if not (en_pagina or por_whatsapp):
        raise ErrorApi('Elige por dónde avisarle: su página, WhatsApp o los dos.')
    telefono = ''
    if por_whatsapp:
        try:
            telefono = telefono_valido(datos.get('telefono'))
        except ValidationError:
            raise ErrorApi('Escribe el celular del estudiante (8 dígitos) para avisarle por WhatsApp.')
    folder = _folder_de(list(Recepcion.objects.filter(ru=i.ru)))
    with transaction.atomic():
        Comunicado.objects.create(
            ru=i.ru, ci=i.ci, nombre=i.nombre, motivo=motivo, mensaje=mensaje, en_pagina=en_pagina,
            por_whatsapp=por_whatsapp, enviado_por=request.user, enviado_nombre=request.user.nombre)
        if telefono and telefono != _filas([i])[0]['telefono']:
            # El celular corregido aquí queda guardado para la próxima vez.
            Inscrito.objects.filter(pk=i.pk).update(telefono=telefono)
            if folder and folder.telefono:
                Recepcion.objects.filter(pk=folder.pk).update(telefono=telefono, version=F('version') + 1)
        if folder and motivo in ('codigo', 'recoger'):
            # También cuenta en "Folders en trámite": así nadie le avisa dos veces lo mismo.
            AvisoRecepcion.objects.create(recepcion=folder, canal='whatsapp' if por_whatsapp else 'pagina',
                                          motivo=motivo, nombre=request.user.nombre)
    i.refresh_from_db()
    return JsonResponse({'fila': _filas([i])[0]}, status=201)


@api('POST', limite=60)
def leido(request, pk):
    """El estudiante marca "Entendido": el personal ve que ya lo leyó."""
    c = Comunicado.objects.filter(pk=pk, en_pagina=True).first()
    if not c or not es_de(request.user, c.ru, c.nombre):
        raise ErrorApi('No encontramos ese mensaje.', 404)
    if not c.leido:
        c.leido = timezone.now()
        c.save(update_fields=['leido'])
    return JsonResponse({'ok': True})
