"""Direcciones de la API. Todas responden JSON y viven bajo /api/ (ver config/urls.py)."""
from django.urls import path

from .api import cuentas, estudiante, guia, panel

urlpatterns = [
    # Cuentas
    path('sesion', cuentas.sesion),                 # GET quién soy · POST ingresar · DELETE salir
    path('registro', cuentas.registro),             # POST crear cuenta de estudiante
    path('cuenta', cuentas.cuenta),                 # GET / PATCH mis datos
    path('cuenta/clave', cuentas.cuenta_clave),     # POST cambiar mi contraseña

    # Guía de requisitos y cartas
    path('catalogo', guia.catalogo),                # GET la guía (todos)
    path('catalogo/<str:clave>', guia.catalogo_actualizar),  # PUT un folder (solo Kardex)
    path('cartas', guia.cartas),                    # POST contar una carta generada

    # El estudiante
    path('avance', estudiante.avance),              # GET / PUT mi avance
    path('seguimiento', estudiante.seguimiento),    # POST pausar o retomar mi trámite

    # Panel de Kardex
    path('panel', panel.panel),
    path('panel/estudiantes/<int:pk>', panel.estudiante),
    path('panel/estudiantes/<int:pk>/notas', panel.nota),
    path('panel/estudiantes/<int:pk>/clave', panel.nueva_clave),
    path('panel/colacion', panel.colacion),
]
