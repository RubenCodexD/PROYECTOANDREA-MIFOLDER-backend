"""Formularios: validan lo que escribe la persona y producen los mensajes de error."""
from django import forms
from django.contrib.auth.password_validation import validate_password

from .models import Usuario


class IngresoForm(forms.Form):
    email = forms.EmailField(label='Correo')
    password = forms.CharField(label='Contraseña')
    recordar = forms.BooleanField(required=False)

    def clean_email(self):
        return self.cleaned_data['email'].strip().lower()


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
    class Meta:
        model = Usuario
        fields = ['nombre', 'registro_universitario', 'email']  # el rol nunca se acepta desde la web

    def clean_email(self):
        return self.cleaned_data['email'].strip().lower()

    def usuario_para_validar(self):
        # La cuenta todavía no existe: se compara con el nombre y el correo que escribió.
        return Usuario(email=self.cleaned_data.get('email', ''), nombre=self.cleaned_data.get('nombre', ''))


class CuentaForm(forms.ModelForm):
    class Meta:
        model = Usuario
        fields = ['nombre', 'registro_universitario']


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
    email = forms.EmailField(label='Correo', max_length=160)

    def clean_nombre(self):
        nombre = ' '.join(self.cleaned_data['nombre'].split())
        if len(nombre) < 3:
            raise forms.ValidationError('Escribe el nombre completo.')
        return nombre

    def clean_email(self):
        return self.cleaned_data['email'].strip().lower()


class NotaForm(forms.Form):
    detalle = forms.CharField(label='Nota', max_length=1000)


class ColacionForm(forms.Form):
    fecha = forms.DateField(label='Fecha', required=False, input_formats=['%Y-%m-%d'])
    texto = forms.CharField(label='Nombre del acto', required=False, max_length=150)
