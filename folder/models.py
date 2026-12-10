"""Las tablas de la base de datos como clases de Python."""
import re
from datetime import date

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models


class UsuarioManager(BaseUserManager):
    def create_user(self, email, password, **campos):
        usuario = self.model(email=email.strip().lower(), **campos)
        usuario.set_password(password)
        usuario.save(using=self._db)
        return usuario


class Usuario(AbstractBaseUser):
    """Cuenta de estudiante o de personal de Kardex. Se ingresa con el correo."""
    email = models.EmailField('Correo', max_length=160, unique=True)
    nombre = models.CharField('Nombres y apellidos', max_length=120)
    registro_universitario = models.CharField('Registro universitario', max_length=40, blank=True)
    # "estudiante" (por defecto) o "kardex". El rol kardex solo se asigna desde la base de datos.
    rol = models.CharField(max_length=20, default='estudiante')
    creado = models.DateTimeField(auto_now_add=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['nombre']
    objects = UsuarioManager()

    def __str__(self):
        return self.nombre

    @property
    def es_kardex(self):
        return self.rol == 'kardex'

    @property
    def primer_nombre(self):
        return self.nombre.split(' ')[0]

    def mi_avance(self):
        """El avance del estudiante, o None si todavía no guardó nada."""
        try:
            return self.avance
        except Avance.DoesNotExist:
            return None


class Nivel(models.Model):
    """Uno de los cuatro folders, con el texto de "¿Qué sigue después?"."""
    CLAVES = ['azul', 'naranja', 'crema_ts', 'crema_lic']

    clave = models.CharField(max_length=20, primary_key=True)
    proceso = models.TextField(blank=True)
    # Sube en 1 cada vez que Kardex guarda este folder (evita que dos editores se pisen).
    version = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name_plural = 'niveles'


class Requisito(models.Model):
    """Cada documento que se pide en un folder. "orden" define el orden de la carpeta."""
    # Nombre de cada campo en la base de datos => nombre que usa el JavaScript de la página.
    CAMPOS = {
        'codigo': 'id', 'titulo': 'title', 'descripcion': 'description', 'donde': 'where',
        'como': 'how', 'costo': 'cost', 'tiempo': 'time', 'revisar': 'check',
        'condicion': 'condition', 'vigencia': 'validity', 'fuente': 'source', 'fecha': 'date',
    }
    # "gestion": el documento vale hasta el 31 de diciembre del año en que se sacó.
    VIGENCIAS = ['gestion']

    nivel = models.ForeignKey(Nivel, on_delete=models.CASCADE, related_name='requisitos')
    codigo = models.CharField(max_length=100)
    orden = models.PositiveSmallIntegerField(default=0)
    titulo = models.CharField(max_length=160)
    descripcion = models.TextField()
    donde = models.CharField(max_length=400)
    como = models.TextField()
    costo = models.CharField(max_length=150, blank=True)
    tiempo = models.CharField(max_length=150, blank=True)
    revisar = models.TextField()
    condicion = models.TextField(blank=True)
    vigencia = models.CharField(max_length=10, blank=True)  # '' (no vence) o "gestion"
    fuente = models.CharField(max_length=400)
    fecha = models.DateField()
    verificado = models.BooleanField(default=False)

    class Meta:
        ordering = ['orden']
        constraints = [models.UniqueConstraint(fields=['nivel', 'codigo'], name='requisito_unico')]

    @staticmethod
    def vence_el(fecha, vigencia):
        """Último día en que vale un documento sacado en `fecha` (AAAA-MM-DD), o None si no vence."""
        m = re.fullmatch(r'(\d{4})-\d{2}-\d{2}', str(fecha or ''))
        if vigencia != 'gestion' or not m or int(m[1]) < 1:
            return None
        return date(int(m[1]), 12, 31)

    def para_pagina(self):
        """Convierte el requisito al formato que entiende la página (core.js)."""
        r = {campo: str(getattr(self, col)) for col, campo in self.CAMPOS.items()}
        r['date'] = self.fecha.isoformat()
        r['verified'] = self.verificado
        return r

    @classmethod
    def desde_pagina(cls, r):
        """Convierte un requisito enviado por la página al formato de la base de datos."""
        datos = {col: str(r.get(campo) or '').strip() for col, campo in cls.CAMPOS.items()}
        if datos['vigencia'] not in cls.VIGENCIAS:
            datos['vigencia'] = ''
        datos['verificado'] = r.get('verified') is True
        return datos


class Avance(models.Model):
    """Avance de cada estudiante: documentos marcados, etapa del trámite y fechas de los que vencen."""
    usuario = models.OneToOneField(Usuario, on_delete=models.CASCADE, related_name='avance')
    nivel = models.CharField(max_length=20, default='azul')
    marcados = models.JSONField(default=dict, blank=True)
    no_aplica = models.JSONField(default=dict, blank=True)
    tramite = models.JSONField(default=dict, blank=True)
    fechas = models.JSONField(default=dict, blank=True)
    actualizado = models.DateTimeField(auto_now=True)


class Carta(models.Model):
    """Registro de cartas generadas. Solo el tipo y la fecha: ningún dato personal."""
    TIPOS = {
        'cert_ts': 'Calificaciones y conclusión · TS',
        'cert_lic': 'Calificaciones y conclusión · Licenciatura',
        'res_ts': 'Resolución H.C.C. · TS',
        'mod_ts': 'Modalidad de graduación · TS',
        'mod_lic': 'Modalidad de graduación · Licenciatura',
    }
    tipo = models.CharField(max_length=20)
    creado = models.DateTimeField(auto_now_add=True)


class Seguimiento(models.Model):
    """Historial: pausas del estudiante y notas de Kardex."""
    MOTIVOS = {
        'dinero': 'Falta de dinero para los depósitos',
        'tiempo': 'Falta de tiempo o trabajo',
        'documento': 'Me falta un documento difícil de conseguir',
        'requisito': 'No entendí algún requisito',
        'kardex': 'Esperando una respuesta de Kardex',
        'vencido': 'Se me venció un documento',
        'otro': 'Otro motivo',
    }
    RETOMADO = 'retomado'
    NOTA = 'nota'

    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name='seguimientos')
    autor = models.CharField(max_length=12)  # "estudiante" o "kardex"
    motivo = models.CharField(max_length=20)
    detalle = models.TextField(blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']

    def texto(self):
        if self.motivo in self.MOTIVOS:
            return self.MOTIVOS[self.motivo]
        return 'Retomó su trámite' if self.motivo == self.RETOMADO else 'Nota de Kardex'


class Colacion(models.Model):
    """Fecha límite del acto de colación. Siempre hay una sola fila (la pone Kardex en el panel)."""
    fecha = models.DateField(null=True, blank=True)
    texto = models.CharField(max_length=150, blank=True)

    @classmethod
    def actual(cls):
        return cls.objects.get_or_create(pk=1)[0]


class CambioGuia(models.Model):
    """Historial de cambios de la guía: quién guardó qué folder, cuándo y qué cambió."""
    usuario = models.ForeignKey(Usuario, null=True, on_delete=models.SET_NULL, related_name='cambios_guia')
    nombre = models.CharField(max_length=120)  # se guarda aparte por si después se borra la cuenta
    nivel = models.CharField(max_length=20)
    version = models.PositiveIntegerField()
    resumen = models.TextField()
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']
