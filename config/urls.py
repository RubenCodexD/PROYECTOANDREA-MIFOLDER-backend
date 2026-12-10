from django.http import JsonResponse
from django.urls import include, path

from folder.permisos import respuesta_error


def inicio(request):
    """La raíz solo confirma que el backend está vivo (sirve para el "health check" de Render)."""
    return JsonResponse({'servicio': 'Mi Folder · API', 'estado': 'ok', 'api': '/api/'})


urlpatterns = [
    path('', inicio),
    path('api/', include('folder.urls')),
]


def no_encontrado(request, exception=None):
    return respuesta_error('Esa dirección no existe.', 404)


def error_servidor(request):
    return respuesta_error('Ocurrió un error en el servidor. Inténtalo de nuevo en unos minutos.', 500)


handler404 = no_encontrado
handler500 = error_servidor
