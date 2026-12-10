import json
import os
from pathlib import Path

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

        email = os.environ.get('KARDEX_EMAIL', 'kardex@mifolder.test').strip().lower()
        if not Usuario.objects.filter(email=email).exists():
            Usuario.objects.create_user(email, os.environ.get('KARDEX_PASSWORD', 'kardex2026'),
                                        nombre='Personal de Kardex', rol='kardex')
        if opciones['verbosity']:
            self.stdout.write(self.style.SUCCESS('Guía y cuenta de Kardex listas.'))
