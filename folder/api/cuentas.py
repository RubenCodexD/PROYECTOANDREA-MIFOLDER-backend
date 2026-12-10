"""Cuentas: sesión (ingresar / salir), registro y "Mi cuenta"."""
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie

from ..forms import CambioClaveForm, CuentaForm, IngresoForm, RegistroForm
from ..models import Seguimiento, Usuario
from ..permisos import ErrorApi, anotar_intento, api, intentos_agotados, ip_de
from .validar import cuerpo, formulario, iso

MAX_INTENTOS_INGRESO = 5  # por minuto, por correo y dirección IP


def usuario_json(u):
    return {
        'id': u.id,
        'nombre': u.nombre,
        'primerNombre': u.primer_nombre,
        'email': u.email,
        'registroUniversitario': u.registro_universitario,
        'rol': u.rol,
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
        })

    if request.method == 'DELETE':
        logout(request)
        return JsonResponse({'ok': True})

    datos = formulario(IngresoForm(cuerpo(request)))
    llave = f'login:{datos["email"]}|{ip_de(request)}'
    if intentos_agotados(llave, MAX_INTENTOS_INGRESO):
        raise ErrorApi('Demasiados intentos. Espera un minuto.', 429)
    usuario = authenticate(request, email=datos['email'], password=datos['password'])
    if usuario is None:
        anotar_intento(llave)
        raise ErrorApi('Correo o contraseña incorrectos.', 400)
    login(request, usuario)
    request.session.set_expiry(60 * 60 * 24 * 30 if datos['recordar'] else None)
    return JsonResponse({'usuario': usuario_json(usuario)})


@api('POST', login=False)
def registro(request):
    if request.user.is_authenticated:
        raise ErrorApi('Ya iniciaste sesión. Cierra sesión para crear otra cuenta.', 400)
    datos = formulario(RegistroForm(cuerpo(request)))
    # Toda cuenta nueva es de estudiante. El rol "kardex" solo se da desde la base de datos.
    usuario = Usuario.objects.create_user(
        datos['email'], datos['password'],
        nombre=datos['nombre'], registro_universitario=datos['registro_universitario'])
    login(request, usuario)
    return JsonResponse({'usuario': usuario_json(usuario)}, status=201)


# ---------- Mi cuenta ----------
def _cuenta_form(request, datos=None):
    form = CuentaForm(datos, instance=request.user)
    if request.user.es_kardex:
        del form.fields['registro_universitario']
    return form


def _cuenta_json(u):
    mio = u.mi_avance()
    return {'usuario': usuario_json(u), 'marcados': len(mio.marcados) if mio else 0}


@api('GET', 'PATCH')
def cuenta(request):
    if request.method == 'PATCH':
        form = _cuenta_form(request, cuerpo(request))
        formulario(form)
        form.save()
    return JsonResponse(_cuenta_json(request.user))


@api('POST')
def cuenta_clave(request):
    datos = formulario(CambioClaveForm(request.user, cuerpo(request)))
    request.user.set_password(datos['password'])
    request.user.save()
    update_session_auth_hash(request, request.user)  # sigue con la sesión abierta
    return JsonResponse({'ok': True})
