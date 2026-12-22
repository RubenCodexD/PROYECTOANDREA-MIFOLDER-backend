"""Direcciones de la API. Todas responden JSON y viven bajo /api/ (ver config/urls.py)."""
from django.urls import path

from .api import comunicados, convocatorias, cuentas, estudiante, guia, inscritos, logo, panel, personal, recepcion, salud

urlpatterns = [
    # Cuentas
    path('sesion', cuentas.sesion),                 # GET quién soy · POST ingresar · DELETE salir
    path('sesion/google', cuentas.google),          # POST ingresar o crear la cuenta con Google
    path('registro', cuentas.registro),             # POST crear cuenta de estudiante
    path('cuenta', cuentas.cuenta),                 # GET / PATCH mis datos
    path('cuenta/clave', cuentas.cuenta_clave),     # POST cambiar mi contraseña

    # Guía de requisitos y cartas
    path('salud', salud.salud),                     # GET comprobación liviana (servidor + base de datos)
    path('catalogo', guia.catalogo),                # GET la guía (todos)
    path('catalogo/<str:clave>', guia.catalogo_actualizar),  # PUT un folder (solo Kardex)
    path('cartas', guia.cartas),                    # POST contar una carta generada

    # Convocatorias (las ve todo el mundo; las publica cualquiera del personal)
    path('convocatorias', convocatorias.lista),                      # GET lista
    path('convocatorias/publicar', convocatorias.publicar),          # POST nueva
    path('convocatorias/<int:pk>', convocatorias.borrar),            # DELETE (quien la publicó o el técnico)
    path('convocatorias/<int:pk>/archivo', convocatorias.archivo),   # GET el PDF o la imagen
    path('convocatorias/<int:pk>/portada', convocatorias.portada),   # GET la imagen de la lista

    # El estudiante
    path('avance', estudiante.avance),              # GET / PUT mi avance
    path('seguimiento', estudiante.seguimiento),    # POST pausar o retomar mi trámite
    path('mi-tramite', estudiante.mi_tramite),      # GET lo que Kardex registró de mi folder

    # Panel de Kardex
    path('panel', panel.panel),
    path('panel/estudiantes/<int:pk>', panel.estudiante),
    path('panel/estudiantes/<int:pk>/notas', panel.nota),
    path('panel/estudiantes/<int:pk>/clave', panel.nueva_clave),
    path('panel/estudiantes/<int:pk>/vincular', panel.vincular),  # POST el personal vio su carnet
    path('panel/colacion', panel.colacion),

    # Personal de Kardex (solo el Técnico Académico)
    path('personal', personal.personal),                        # GET lista · POST crear cuenta
    path('personal/<int:pk>', personal.persona),                # PATCH cargo, permisos, activa
    path('personal/<int:pk>/clave', personal.persona_clave),    # POST contraseña nueva
    path('personal/entregar-cargo', personal.entregar_cargo),   # POST cambio de gestión del técnico
    path('creditos', personal.creditos),                        # GET personal que sale en el pie (público)
    path('personal/gestion', personal.gestion),                 # PUT gestión del pie (solo el técnico)
    path('logo-kardex', logo.logo),                             # GET logo propio (público)
    path('personal/logo', logo.cambiar_logo),                   # PUT / DELETE logo (solo el técnico)

    # Recepción de folders (auxiliar de Kardex; el técnico ve todas)
    path('inscritos', inscritos.estado),                        # GET cuántos hay y quién los cargó
    path('inscritos/buscar', inscritos.buscar),                 # GET ?ci= un estudiante
    path('personal/inscritos', inscritos.cargar),               # POST / DELETE la lista (solo el técnico)
    path('recepciones', recepcion.recepciones),                 # GET lista · POST registrar
    path('recepciones/<int:pk>/avisos', recepcion.avisar),      # POST dejar constancia de un aviso al estudiante
    path('comunicar', recepcion.comunicar),                     # GET folders en trámite: a quién falta avisar
    path('comunicados', comunicados.lista),                     # GET estudiantes del Excel, por páginas
    path('comunicados/enviar', comunicados.enviar),             # POST mensaje a su página y/o WhatsApp
    path('comunicados/<int:pk>/leido', comunicados.leido),      # POST el estudiante lo leyó
    path('recepciones/<int:pk>', recepcion.recepcion),          # GET · PATCH checks · DELETE (técnico)
]
