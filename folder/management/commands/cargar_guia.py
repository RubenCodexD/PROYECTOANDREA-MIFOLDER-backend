import json
import os
from pathlib import Path

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand

from folder.models import Nivel, Requisito, Usuario


class Command(BaseCommand):
    help = 'Carga la guía de requisitos (solo la primera vez) y crea la cuenta de Kardex.'

    def handle(self, *args, **opciones):
        datos = json.loads((Path(__file__).resolve().parents[2] / 'datos' / 'catalogo.json').read_text('utf-8'))

        # Solo carga la guía la primera vez: si Kardex ya la editó, no se pisan sus cambios.
        for clave in Nivel.CLAVES:
            nivel, creado = Nivel.objects.get_or_create(
                clave=clave, defaults={'proceso': datos['process'].get(clave, '')})
            if creado:
                for orden, r in enumerate(datos['catalog'].get(clave, [])):
                    Requisito.objects.create(nivel=nivel, orden=orden, **Requisito.desde_pagina(r))

        self.cuenta_kardex(opciones['verbosity'])
        if opciones['verbosity']:
            self.stdout.write(self.style.SUCCESS('Guía lista.'))

    def cuenta_kardex(self, verbosidad):
        email = os.environ.get('KARDEX_EMAIL', 'kardex@mifolder.test').strip().lower()
        if Usuario.objects.filter(email=email).exists():
            return
        clave = os.environ.get('KARDEX_PASSWORD', '')
        if settings.DEBUG:
            # En tu computadora se puede usar la contraseña de ejemplo.
            clave = clave or settings.CLAVE_KARDEX_EJEMPLO
        else:
            # Publicado: nunca se crea la cuenta con la contraseña de ejemplo (está en el README)
            # ni con una contraseña débil. El servidor igual arranca, pero sin esa cuenta.
            problema = None
            if not clave:
                problema = 'falta la variable KARDEX_PASSWORD'
            elif clave == settings.CLAVE_KARDEX_EJEMPLO:
                problema = 'KARDEX_PASSWORD es la contraseña de ejemplo'
            else:
                try:
                    validate_password(clave, Usuario(email=email, nombre='Personal de Kardex'))
                except ValidationError as e:
                    problema = 'KARDEX_PASSWORD no es segura: ' + ' '.join(e.messages)
            if problema:
                self.stderr.write(self.style.ERROR(
                    f'No se creó la cuenta de Kardex ({email}): {problema}. '
                    'Pon una contraseña segura en KARDEX_PASSWORD y vuelve a desplegar.'))
                return
        Usuario.objects.create_user(email, clave, nombre='Personal de Kardex', rol='kardex')
        if verbosidad:
            self.stdout.write(self.style.SUCCESS(f'Cuenta de Kardex creada: {email}'))
