"""Validaciones pequeñas que comparten las vistas de la API."""
import re
from datetime import date

from django.utils import timezone

from ..permisos import ErrorApi

FECHA = re.compile(r'\d{4}-\d{2}-\d{2}')


def cuerpo(request):
    """El JSON del pedido como diccionario (vacío si no vino un objeto)."""
    return request.json if isinstance(request.json, dict) else {}


def fecha_real(valor):
    """date si `valor` es una fecha AAAA-MM-DD que existe; si no, None."""
    if not isinstance(valor, str) or not FECHA.fullmatch(valor):
        return None
    try:
        return date.fromisoformat(valor)
    except ValueError:
        return None


def objeto(datos, campo, maximo=None):
    valor = datos.get(campo)
    if not isinstance(valor, dict) or (maximo and len(valor) > maximo):
        raise ErrorApi(f'«{campo}» no es válido.')
    return valor


def texto(valor, campo, maximo, obligatorio=False):
    valor = '' if valor is None else valor
    if not isinstance(valor, str):
        raise ErrorApi(f'«{campo}» debe ser texto.')
    valor = valor.strip()
    if obligatorio and not valor:
        raise ErrorApi(f'«{campo}» es obligatorio.')
    if len(valor) > maximo:
        raise ErrorApi(f'«{campo}» no puede pasar de {maximo} caracteres.')
    return valor


def formulario(form):
    """Valida un formulario de Django; si tiene errores, responde 422 con todos los mensajes."""
    if form.is_valid():
        return form.cleaned_data
    mensajes = []
    for campo, lista in form.errors.items():
        prefijo = '' if campo == '__all__' or campo not in form.fields else f'{form.fields[campo].label}: '
        mensajes += [prefijo + e for e in lista]
    raise ErrorApi(mensajes[0], 422, mensajes)


def iso(valor):
    """Fecha o fecha y hora en texto ISO (las horas en la zona de La Paz), o None."""
    if valor is None:
        return None
    if hasattr(valor, 'tzinfo'):
        return timezone.localtime(valor).isoformat(timespec='seconds')
    return valor.isoformat()
