"""Cuentas: sesión (ingresar / salir), registro y "Mi cuenta"."""
import re

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.core import signing
from django.http import JsonResponse
from django.utils import timezone
from django.utils.crypto import get_random_string
from django.views.decorators.csrf import ensure_csrf_cookie

from .. import google as google_api
from ..forms import CambioClaveForm, CuentaForm, IngresoForm, RegistroForm
from ..models import Seguimiento, Usuario
from ..permisos import ErrorApi, anotar_intento, api, intentos_agotados, ip_de
from .validar import cuerpo, formulario, iso

# Límites de intentos fallidos de ingreso:
# - 5 por minuto para un correo desde una misma IP (el caso normal: alguien adivinando).
# - 30 cada 15 minutos para un correo desde cualquier IP (por si usan muchas IP).
# - 50 por minuto desde una misma IP con cualquier correo (probar muchas cuentas).
# Así, alguien desde otra IP ya no puede bloquear el ingreso de una persona con 5 intentos.
LIMITES_INGRESO = [
    ('login:{email}|{ip}', 5, 60, 'Demasiados intentos. Espera un minuto.'),
    ('login-correo:{email}', 30, 15 * 60,
     'Demasiados intentos con este correo. Espera 15 minutos o pide a Kardex una contraseña nueva.'),
    ('login-ip:{ip}', 50, 60, 'Demasiados intentos desde esta conexión. Espera un minuto.'),
]


# Equipos donde una persona ya ingresó: una cookie firmada con sus cuentas. Desde ahí, los intentos fallidos de otros no
# la dejan fuera: en vez de los límites por correo e IP se usa uno propio de ese equipo.
COOKIE_EQUIPO = 'equipo'
DIAS_EQUIPO = 180
MAX_REGISTROS_HORA = 60  # por conexión: un laboratorio o una feria comparten la misma IP


def equipo_de(request):
    """{'id': identificador del equipo, 'cuentas': [ids]} o uno nuevo si la cookie falta o fue cambiada."""
    try:
        e = signing.loads(request.COOKIES.get(COOKIE_EQUIPO, ''), salt=COOKIE_EQUIPO, max_age=DIAS_EQUIPO * 86400)
        return {'id': str(e['id']), 'cuentas': [int(x) for x in e['cuentas']]}
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        return {'id': get_random_string(16), 'cuentas': []}


def recordar_equipo(request, respuesta, usuario):
    e = equipo_de(request)
    e['cuentas'] = [usuario.pk, *(x for x in e['cuentas'] if x != usuario.pk)][:8]
    respuesta.set_cookie(COOKIE_EQUIPO, signing.dumps(e, salt=COOKIE_EQUIPO), max_age=DIAS_EQUIPO * 86400,
                         httponly=True, secure=settings.SESSION_COOKIE_SECURE, samesite='Lax', path='/api/')
    return respuesta


def usuario_json(u):
    return {
        'id': u.id,
        'nombre': u.nombre,
        'primerNombre': u.primer_nombre,
        'email': u.email,
        'registroUniversitario': u.registro_universitario,
        'telefono': u.telefono,
        'rol': u.rol,
        'cargo': u.cargo,
        'permisos': u.permisos_efectivos(),
        'debeCambiarClave': u.debe_cambiar_clave,
        'creado': iso(u.creado),
    }


# ---------- Sesión ----------
@ensure_csrf_cookie  # deja la cookie csrftoken que la página manda en cada cambio
@api('GET', 'POST', 'DELETE', login=False)
def sesion(request):
    if request.method == 'GET':
        u = request.user if request.user.is_authenticated else None
        return JsonResponse({
            'usuario': usuario_json(u) if u else None,
            'motivos': Seguimiento.MOTIVOS,
            'googleClientId': settings.GOOGLE_CLIENT_ID or None,
        })

    if request.method == 'DELETE':
        logout(request)
        return JsonResponse({'ok': True})

    datos = formulario(IngresoForm(cuerpo(request)))
    limites = [(llave.format(email=datos['email'], ip=ip_de(request)), maximo, segundos, mensaje)
               for llave, maximo, segundos, mensaje in LIMITES_INGRESO]
    equipo = equipo_de(request)
    if equipo['cuentas'] and Usuario.objects.filter(email=datos['email'], pk__in=equipo['cuentas']).exists():
        # Tampoco cuentan los intentos de otros en la misma red (en la universidad muchos comparten la IP).
        limites = [(f'login-equipo:{equipo["id"]}:{datos["email"]}', 15, 15 * 60,
                    'Demasiados intentos. Espera 15 minutos o pide a Kardex una contraseña nueva.')]
    for llave, maximo, _, mensaje in limites:
        if intentos_agotados(llave, maximo):
            raise ErrorApi(mensaje, 429)
    usuario = authenticate(request, email=datos['email'], password=datos['password'])
    if usuario is not None and datos['ambito'] == 'personal' and usuario.rol == 'estudiante':
        usuario = None  # una cuenta de estudiante no entra por la pantalla del personal (ni se dice que existe)
    if usuario is None:
        for llave, _, segundos, _ in limites:
            anotar_intento(llave, segundos)
        raise ErrorApi('Usuario o contraseña incorrectos.', 400)
    if datos['ambito'] != 'personal' and usuario.rol != 'estudiante':
        raise ErrorApi('Esta cuenta es del personal de Kardex. Ingresa por «Personal de Kardex».', 400)
    login(request, usuario)
    request.session.set_expiry(60 * 60 * 24 * 30 if datos['recordar'] else None)
    return recordar_equipo(request, JsonResponse({'usuario': usuario_json(usuario)}), usuario)


@api('POST', login=False, limite=30)
def google(request):
    """Ingresar o crear la cuenta de estudiante con Google. Recibe el comprobante de Google y,
    opcionalmente, el R.U. leído del récord. El personal de Kardex no ingresa por aquí."""
    if not settings.GOOGLE_CLIENT_ID:
        raise ErrorApi('El ingreso con Google no está activado.', 404)
    if request.user.is_authenticated:
        raise ErrorApi('Ya iniciaste sesión.', 400)
    datos = cuerpo(request)
    try:
        g = google_api.verificar(str(datos.get('credential') or ''))
    except ValueError:
        raise ErrorApi('No se pudo verificar tu cuenta de Google. Inténtalo de nuevo.', 400)
    email = str(g.get('email') or '').strip().lower()
    if not g.get('sub') or not email or g.get('email_verified') is not True:
        raise ErrorApi('Tu cuenta de Google no tiene un correo verificado.', 400)
    usuario = Usuario.objects.filter(google_sub=g['sub']).first()
    if usuario is None:
        existente = Usuario.objects.filter(email=email).first()
        if existente and existente.rol != 'estudiante':
            raise ErrorApi('Ese correo es de una cuenta del personal de Kardex. Para ver tu avance como estudiante '
                           'usa otra cuenta de Google.', 409)
        if existente:
            # No se une sola a una cuenta que ya existe: alguien pudo registrar ese correo sin ser su dueño.
            raise ErrorApi('Ya existe una cuenta con este correo. Ingresa con tu contraseña.', 409)
        ru = re.sub(r'\D', '', str(datos.get('ru') or ''))
        _limitar_registros(request)
        nombre = ' '.join(str(g.get('name') or email.split('@')[0]).split())[:120]
        usuario = Usuario(email=email, nombre=nombre, google_sub=g['sub'],
                          registro_universitario=ru if 4 <= len(ru) <= 12 else '')
        usuario.set_unusable_password()
        usuario.save()
        estado = 201
    else:
        estado = 200
    if usuario.rol != 'estudiante' or not usuario.is_active:
        raise ErrorApi('Esta cuenta no puede ingresar con Google.', 403)
    login(request, usuario, backend='django.contrib.auth.backends.ModelBackend')
    return JsonResponse({'usuario': usuario_json(usuario)}, status=estado)


def _limitar_registros(request):
    """Cuentas nuevas por hora desde una misma conexión (evita llenar la base con cuentas falsas)."""
    if anotar_intento(f'registros:{ip_de(request)}', 3600) > MAX_REGISTROS_HORA:
        raise ErrorApi('Se crearon muchas cuentas desde esta conexión. Espera una hora o usa otra red.', 429)


@api('POST', login=False, limite=20)
def registro(request):
    if request.user.is_authenticated:
        raise ErrorApi('Ya iniciaste sesión. Cierra sesión para crear otra cuenta.', 400)
    datos = formulario(RegistroForm(cuerpo(request)))
    _limitar_registros(request)
    # Toda cuenta nueva es de estudiante. El personal lo crea el técnico desde el panel.
    usuario = Usuario.objects.create_user(
        datos['email'], datos['password'],
        nombre=datos['nombre'], registro_universitario=datos['registro_universitario'],
        telefono=datos['telefono'], contacto_aceptado=timezone.now())
    login(request, usuario)
    return recordar_equipo(request, JsonResponse({'usuario': usuario_json(usuario)}, status=201), usuario)


# ---------- Mi cuenta ----------
def _cuenta_form(request, datos=None):
    form = CuentaForm(datos, instance=request.user)
    if request.user.es_personal:
        for campo in ('registro_universitario', 'telefono', 'acepta_contacto'):
            del form.fields[campo]
    return form


def _cuenta_json(u):
    mio = u.mi_avance()
    return {'usuario': usuario_json(u), 'marcados': len(mio.marcados) if mio else 0}


@api('GET', 'PATCH')
def cuenta(request):
    if request.method == 'PATCH':
        form = _cuenta_form(request, cuerpo(request))
        datos = formulario(form)
        usuario = form.save(commit=False)
        if 'telefono' in datos:
            usuario.telefono = datos['telefono']
            if datos['telefono'] and not usuario.contacto_aceptado:
                usuario.contacto_aceptado = timezone.now()
            if not datos['telefono']:
                usuario.contacto_aceptado = None
        usuario.save()
    return JsonResponse(_cuenta_json(request.user))


@api('POST')
def cuenta_clave(request):
    datos = formulario(CambioClaveForm(request.user, cuerpo(request)))
    request.user.set_password(datos['password'])
    request.user.debe_cambiar_clave = False
    request.user.save()
    update_session_auth_hash(request, request.user)  # sigue con la sesión abierta
    return JsonResponse({'ok': True})
