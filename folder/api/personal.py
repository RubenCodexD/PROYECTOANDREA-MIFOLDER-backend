"""Personal de Kardex: el Técnico Académico crea las cuentas del auxiliar, consultor(a) y becarios,
elige qué puede hacer cada uno, les da contraseña y puede desactivar sus cuentas."""
from django.db import transaction
from django.http import JsonResponse

from ..forms import PersonaForm
from ..models import Ajuste, CambioPersonal, LogoKardex, Usuario
from ..permisos import ErrorApi, api
from .panel import clave_temporal
from .validar import cuerpo, formulario, iso

# Cargos que el técnico puede dar desde la página (nunca "kardex": eso solo desde la base de datos).
CARGOS_ASIGNABLES = [c for c in Usuario.CARGOS if c != Usuario.TECNICO]


def persona_json(u):
    return {
        'id': u.id,
        'nombre': u.nombre,
        'email': u.email,
        'rol': u.rol,
        'cargo': u.cargo,
        'cargoTexto': u.cargo_texto,
        'permisos': u.permisos_efectivos() if u.is_active else Usuario.limpiar_permisos(u.permisos or []),
        'activo': u.is_active,
        'esTecnico': u.es_kardex,
        'debeCambiarClave': u.debe_cambiar_clave,
        'creado': iso(u.creado),
    }


def _persona(pk):
    u = Usuario.objects.filter(pk=pk, rol__in=CARGOS_ASIGNABLES).first()
    if not u:
        raise ErrorApi('No encontramos a esa persona del personal.', 404)
    return u


def _cargo(valor):
    if valor not in CARGOS_ASIGNABLES:
        raise ErrorApi('Elige un cargo: auxiliar de Kardex, consultor(a) o becario(a).')
    return valor


def _permisos(valor):
    if not isinstance(valor, list) or not all(isinstance(p, str) for p in valor):
        raise ErrorApi('Los permisos deben ser una lista.')
    desconocidos = [p for p in valor if p not in Usuario.PERMISOS]
    if desconocidos:
        raise ErrorApi('Hay permisos que no existen: ' + ', '.join(desconocidos[:5]))
    return Usuario.limpiar_permisos(valor)


def _anotar(request, persona, resumen):
    CambioPersonal.objects.create(usuario=request.user, nombre=request.user.nombre,
                                  persona=persona, persona_nombre=persona.nombre, resumen=resumen)


def _nombres_permisos(lista):
    return ', '.join(Usuario.PERMISOS[p].split(':')[0].lower() for p in lista) or 'ninguno'


@api('GET', 'POST', kardex=True, limite=60)
def personal(request):
    if request.method == 'POST':
        datos = cuerpo(request)
        limpio = formulario(PersonaForm({'nombre': str(datos.get('nombre') or ''),
                                         'email': str(datos.get('email') or '')}))
        rol = _cargo(datos.get('rol'))
        permisos = (_permisos(datos['permisos']) if 'permisos' in datos
                    else Usuario.PERMISOS_INICIALES.get(rol, []))
        if Usuario.objects.filter(email=limpio['email']).exists():
            raise ErrorApi('Ya existe una cuenta con ese correo.', 409)
        clave = clave_temporal()
        persona = Usuario.objects.create_user(limpio['email'], clave, nombre=limpio['nombre'], rol=rol,
                                              permisos=permisos, debe_cambiar_clave=True)
        _anotar(request, persona, f'Creó la cuenta como {persona.cargo}. Permisos: {_nombres_permisos(permisos)}.')
        # La contraseña se muestra una sola vez: el técnico se la entrega a la persona.
        return JsonResponse({'persona': persona_json(persona), 'clave': clave}, status=201)

    # Primero las cuentas activas; dentro de cada grupo, por cargo (técnico, auxiliar, ...) y nombre.
    orden = {c: i for i, c in enumerate(Usuario.CARGOS)}
    personas = sorted(Usuario.objects.filter(rol__in=Usuario.CARGOS),
                      key=lambda u: (not u.is_active, orden[u.rol], u.nombre.lower()))
    return JsonResponse({
        'personas': [persona_json(u) for u in personas],
        'cargos': [{'clave': c, 'texto': Usuario.CARGOS[c], 'permisosIniciales': Usuario.PERMISOS_INICIALES[c]}
                   for c in CARGOS_ASIGNABLES],
        'permisos': [{'clave': k, 'texto': t} for k, t in Usuario.PERMISOS.items()],
        'cambios': [
            {'id': c.id, 'creado': iso(c.creado), 'nombre': c.nombre, 'persona': c.persona_nombre,
             'resumen': c.resumen}
            for c in CambioPersonal.objects.all()[:20]
        ],
    })


@api('PATCH', kardex=True, limite=60)
def persona(request, pk):
    """Cambia el cargo, los permisos, el nombre o si la cuenta está activa."""
    u = _persona(pk)
    datos = cuerpo(request)
    cambios = []
    if 'nombre' in datos:
        limpio = formulario(PersonaForm({'nombre': str(datos['nombre'] or ''), 'email': u.email}))
        if limpio['nombre'] != u.nombre:
            cambios.append(f'Cambió el nombre de "{u.nombre}" a "{limpio["nombre"]}".')
            u.nombre = limpio['nombre']
    if 'cargoTexto' in datos:
        texto = ' '.join(str(datos['cargoTexto'] or '').split())[:80]
        if texto != u.cargo_texto:
            cambios.append(f'Su cargo en el pie ahora dice "{texto or Usuario.CARGOS[u.rol]}".')
            u.cargo_texto = texto
    if 'rol' in datos:
        rol = _cargo(datos['rol'])
        if rol != u.rol:
            cambios.append(f'Cambió el cargo de {u.cargo} a {Usuario.CARGOS[rol]}.')
            u.rol = rol
    if 'permisos' in datos:
        permisos = _permisos(datos['permisos'])
        if permisos != Usuario.limpiar_permisos(u.permisos or []):
            cambios.append(f'Permisos: {_nombres_permisos(permisos)}.')
            u.permisos = permisos
    if 'activo' in datos:
        if not isinstance(datos['activo'], bool):
            raise ErrorApi('"activo" debe ser verdadero o falso.')
        if datos['activo'] != u.is_active:
            cambios.append('Activó la cuenta.' if datos['activo'] else 'Desactivó la cuenta.')
            u.is_active = datos['activo']
    if cambios:
        u.save()
        _anotar(request, u, ' '.join(cambios))
    return JsonResponse({'persona': persona_json(u)})


@api('POST', kardex=True, limite=30)
def persona_clave(request, pk):
    """La persona olvidó su contraseña: el técnico le da una nueva (se muestra una sola vez)."""
    u = _persona(pk)
    clave = clave_temporal()
    u.set_password(clave)
    u.debe_cambiar_clave = True
    u.save()
    _anotar(request, u, 'Le dio una contraseña nueva.')
    return JsonResponse({'clave': clave})


@api('POST', kardex=True, limite=10)
def entregar_cargo(request):
    """Cambio de gestión: el técnico entrega su cargo a alguien del personal (por ejemplo, a quien
    lo reemplaza el próximo año). Pide su contraseña. La persona elegida pasa a ser el técnico y la
    cuenta del técnico anterior queda desactivada (su historial se conserva)."""
    datos = cuerpo(request)
    if not request.user.check_password(str(datos.get('clave') or '')):
        raise ErrorApi('Tu contraseña no es correcta.', 400)
    try:
        nuevo = _persona(int(datos.get('persona')))
    except (TypeError, ValueError):
        raise ErrorApi('Elige a quién entregas el cargo.')
    if not nuevo.is_active:
        raise ErrorApi('Primero vuelve a activar esa cuenta.')
    anterior = request.user
    with transaction.atomic():
        nuevo.rol, nuevo.permisos, nuevo.cargo_texto = Usuario.TECNICO, [], ''
        nuevo.save()
        anterior.is_active = False
        anterior.save()
        _anotar(request, nuevo, f'{anterior.nombre} le entregó el cargo de Técnico Kardex Académico Universitario. '
                                f'La cuenta de {anterior.nombre} quedó desactivada.')
    return JsonResponse({'ok': True, 'tecnico': persona_json(nuevo)})


@api('GET', login=False)
def creditos(request):
    """Personal de Kardex que sale en el pie de la página (técnico, consultor(a) y auxiliar activos).
    Cuando cambia el personal en otra gestión, el pie cambia solo."""
    orden = {c: i for i, c in enumerate(Usuario.CARGOS_EN_PIE)}
    personas = sorted(Usuario.objects.filter(rol__in=Usuario.CARGOS_EN_PIE, is_active=True),
                      key=lambda u: (orden[u.rol], u.creado))
    logo = LogoKardex.objects.filter(pk=1).only('actualizado').first()
    return JsonResponse({
        'kardex': [{'cargo': u.cargo, 'nombre': u.nombre} for u in personas],
        'logo': logo.version if logo else None,  # None = el logo que trae la página
        'gestion': Ajuste.gestion_actual(),
    })


@api('PUT', kardex=True, limite=20)
def gestion(request):
    """Cambiar la gestión que sale en el pie. null = volver al año actual."""
    valor = cuerpo(request).get('gestion')
    if valor is not None and (type(valor) is not int or not 2000 <= valor <= 2100):
        raise ErrorApi('Escribe el año de la gestión, por ejemplo 2026.')
    Ajuste.objects.update_or_create(pk=1, defaults={'gestion': valor})
    CambioPersonal.objects.create(usuario=request.user, nombre=request.user.nombre,
                                  persona=request.user, persona_nombre='Gestión',
                                  resumen=f'Puso la gestión {valor}.' if valor else 'Dejó la gestión en el año actual.')
    return JsonResponse({'gestion': Ajuste.gestion_actual()})
