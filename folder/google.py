"""Verifica el comprobante ("credential") que entrega el botón "Ingresar con Google".
Se separa en su propio archivo para poder reemplazarlo en las pruebas (sin llamar a Google)."""
from django.conf import settings
from google.auth.transport import requests as transporte
from google.oauth2 import id_token


def verificar(credential):
    """Devuelve los datos de la cuenta de Google o lanza ValueError si el comprobante no sirve.
    Comprueba firma, vencimiento y que fue emitido para el ID de cliente de esta página."""
    return id_token.verify_oauth2_token(credential, transporte.Request(), settings.GOOGLE_CLIENT_ID)
