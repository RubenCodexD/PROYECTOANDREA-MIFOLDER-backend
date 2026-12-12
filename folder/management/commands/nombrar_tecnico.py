"""Por si el técnico se fue sin entregar el cargo desde la página (Personal y permisos → Entregar el
cargo). Uso, en la carpeta backend:

    python manage.py nombrar_tecnico correo@ejemplo.com --nombre "Lic. Nombre Apellido"

Si la cuenta existe, pasa a ser el técnico; si no existe, se crea y se muestra una contraseña
temporal (la página le pedirá cambiarla). Las demás cuentas de técnico quedan desactivadas."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from folder.api.panel import clave_temporal
from folder.models import CambioPersonal, Usuario


class Command(BaseCommand):
    help = 'Nombra al Técnico Kardex Académico Universitario (cambio de gestión sin la página).'

    def add_arguments(self, parser):
        parser.add_argument('email')
        parser.add_argument('--nombre', default='')

    def handle(self, email, nombre, **opciones):
        email = email.strip().lower()
        if '@' not in email:
            raise CommandError('Escribe un correo válido.')
        clave = None
        with transaction.atomic():
            u = Usuario.objects.filter(email=email).first()
            if u is None:
                if not nombre.strip():
                    raise CommandError('La cuenta no existe: agrega --nombre "Nombre completo".')
                clave = clave_temporal()
                u = Usuario.objects.create_user(email, clave, nombre=nombre.strip(), debe_cambiar_clave=True)
            elif u.rol == 'estudiante':
                raise CommandError('Esa cuenta es de un estudiante. Usa otro correo.')
            anteriores = list(Usuario.objects.filter(rol=Usuario.TECNICO, is_active=True).exclude(pk=u.pk))
            u.rol, u.permisos, u.cargo_texto, u.is_active = Usuario.TECNICO, [], '', True
            if nombre.strip():
                u.nombre = nombre.strip()
            u.save()
            for a in anteriores:
                a.is_active = False
                a.save()
            CambioPersonal.objects.create(
                nombre='manage.py nombrar_tecnico', persona=u, persona_nombre=u.nombre,
                resumen='Nombrado Técnico Kardex Académico Universitario desde el servidor.'
                        + (f' Se desactivó: {", ".join(a.nombre for a in anteriores)}.' if anteriores else ''))
        self.stdout.write(self.style.SUCCESS(f'{u.nombre} ({email}) ahora es el técnico de Kardex.'))
        if clave:
            self.stdout.write(f'Contraseña temporal (se muestra una sola vez): {clave}')
