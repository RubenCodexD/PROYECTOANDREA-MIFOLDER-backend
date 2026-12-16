"""Formularios: validan lo que escribe la persona y producen los mensajes de error."""
import re

from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.validators import validate_email

from .models import Usuario


# Usuario del personal de Kardex: un correo o un nombre sin espacios (marina.gonzales). Los estudiantes
# siempre tienen un correo (con @), así que un usuario sin @ nunca se confunde con el de un estudiante.
USUARIO = re.compile(r'[a-z0-9][a-z0-9._-]{2,59}')


def usuario_valido(valor):
    valor = valor.strip().lower()
    if '@' in valor:
        validate_email(valor)
    elif not USUARIO.fullmatch(valor):
        raise forms.ValidationError(
            'El usuario lleva de 3 a 60 letras minúsculas, números, punto, guion o guion bajo, sin espacios '
            '(por ejemplo: marina.gonzales). También puede ser un correo.')
    return valor


def telefono_valido(valor):
    """Celular boliviano: 8 dígitos que empiezan con 6 o 7 (se acepta con +591). Devuelve solo los 8 dígitos."""
    digitos = re.sub(r'\D', '', str(valor or ''))
    if len(digitos) == 11 and digitos.startswith('591'):
        digitos = digitos[3:]
    if not re.fullmatch(r'[67]\d{7}', digitos):
        raise forms.ValidationError('Escribe tu celular de 8 dígitos, por ejemplo 70012345.')
    return digitos


class IngresoForm(forms.Form):
    # Estudiantes: su correo. Personal de Kardex: su usuario (que también puede ser un correo).
    email = forms.CharField(label='Usuario o correo', max_length=160)
    password = forms.CharField(label='Contraseña')
    recordar = forms.BooleanField(required=False)
    # Desde qué pantalla ingresa: cada tipo de cuenta tiene su propia entrada.
    ambito = forms.ChoiceField(choices=[('estudiante', ''), ('personal', '')], required=False)

    def clean_email(self):
        return self.cleaned_data['email'].strip().lower()

    def clean_ambito(self):
        return self.cleaned_data.get('ambito') or 'estudiante'


class _ClaveNuevaMixin(forms.Form):
    """Contraseña nueva escrita dos veces."""
    password = forms.CharField(label='Contraseña')
    confirmar = forms.CharField(label='Repite la contraseña')

    def usuario_para_validar(self):
        """Cuenta con la que se compara la contraseña (no puede parecerse a su nombre o correo)."""
        return getattr(self, 'usuario', None)

    def clean_password(self):
        validate_password(self.cleaned_data['password'], self.usuario_para_validar())
        return self.cleaned_data['password']

    def clean(self):
        datos = super().clean()
        if datos.get('password') and datos.get('confirmar') and datos['password'] != datos['confirmar']:
            self.add_error('confirmar', 'Las contraseñas no coinciden.')
        return datos


class RegistroForm(_ClaveNuevaMixin, forms.ModelForm):
    # El mixin va primero: así su clean() (contraseñas iguales) sí se ejecuta.
    telefono = forms.CharField(label='Celular', max_length=20)
    acepta_contacto = forms.BooleanField(
        required=True, error_messages={'required': 'Acepta que Kardex te contacte por tu trámite para inscribirte.'})

    def clean_telefono(self):
        return telefono_valido(self.cleaned_data['telefono'])

    class Meta:
        model = Usuario
        fields = ['nombre', 'registro_universitario', 'email']  # el rol nunca se acepta desde la web

    def clean_email(self):
        return self.cleaned_data['email'].strip().lower()

    def usuario_para_validar(self):
        # La cuenta todavía no existe: se compara con el nombre y el correo que escribió.
        return Usuario(email=self.cleaned_data.get('email', ''), nombre=self.cleaned_data.get('nombre', ''))


class CuentaForm(forms.ModelForm):
    # Solo para estudiantes. Vacío = sin celular (se puede quitar); si lo escribe, debe aceptar el contacto.
    telefono = forms.CharField(label='Celular', max_length=20, required=False)
    acepta_contacto = forms.BooleanField(required=False)

    class Meta:
        model = Usuario
        fields = ['nombre', 'registro_universitario']

    def clean_telefono(self):
        valor = (self.cleaned_data.get('telefono') or '').strip()
        return telefono_valido(valor) if valor else ''

    def clean(self):
        datos = super().clean()
        ya = self.instance.contacto_aceptado
        if datos.get('telefono') and not (datos.get('acepta_contacto') or ya):
            self.add_error('acepta_contacto', 'Acepta que Kardex te contacte por tu trámite.')
        return datos


class CambioClaveForm(_ClaveNuevaMixin):
    clave_actual = forms.CharField(label='Contraseña actual')

    def __init__(self, usuario, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.usuario = usuario

    def clean_clave_actual(self):
        if not self.usuario.check_password(self.cleaned_data['clave_actual']):
            raise forms.ValidationError('La contraseña actual no es correcta.')
        return self.cleaned_data['clave_actual']

    def clean(self):
        datos = super().clean()
        if datos.get('password') and datos.get('password') == datos.get('clave_actual'):
            self.add_error('password', 'La contraseña nueva debe ser distinta de la actual.')
        return datos


class PersonaForm(forms.Form):
    """Datos de una cuenta del personal que crea el técnico."""
    nombre = forms.CharField(label='Nombres y apellidos', max_length=120)
    email = forms.CharField(label='Usuario', max_length=160)  # usuario (o correo) con el que ingresa

    def clean_nombre(self):
        nombre = ' '.join(self.cleaned_data['nombre'].split())
        if len(nombre) < 3:
            raise forms.ValidationError('Escribe el nombre completo.')
        return nombre

    def clean_email(self):
        return usuario_valido(self.cleaned_data['email'])


class NotaForm(forms.Form):
    detalle = forms.CharField(label='Nota', max_length=1000)


class ColacionForm(forms.Form):
    fecha = forms.DateField(label='Fecha', required=False, input_formats=['%Y-%m-%d'])
    texto = forms.CharField(label='Nombre del acto', required=False, max_length=150)
