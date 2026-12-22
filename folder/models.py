"""Las tablas de la base de datos como clases de Python."""
import re
from datetime import date

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.utils import timezone


class UsuarioManager(BaseUserManager):
    def create_user(self, email, password, **campos):
        usuario = self.model(email=email.strip().lower(), **campos)
        usuario.set_password(password)
        usuario.save(using=self._db)
        return usuario


class Usuario(AbstractBaseUser):
    """Cuenta de estudiante o de personal de Kardex. Se ingresa con el correo."""
    # Roles:
    # - "estudiante": toda cuenta creada desde la página de registro.
    # - "kardex": Técnico Académico de Kardex. Puede todo y es quien da permisos al resto del
    #   personal. Solo se asigna desde la base de datos (o con "manage.py cargar_guia").
    # - "auxiliar", "consultor", "becario": personal que crea el técnico desde el panel, con los
    #   permisos que él o ella le marque.
    TECNICO = 'kardex'
    CARGOS = {
        'kardex': 'Técnico Kardex Académico Universitario',
        'auxiliar': 'Auxiliar de Kardex',
        'consultor': 'Consultor(a) de Kardex',
        'becario': 'Becario(a) de Kardex',
    }
    # Cargos que salen en el pie de todas las páginas ("Kardex: ..."). Los becarios no salen.
    CARGOS_EN_PIE = ['kardex', 'consultor', 'auxiliar']
    # Lo que el técnico puede permitir a cada persona del personal.
    PERMISOS = {
        'ver_panel': 'Ver el panel: estadísticas, lista de estudiantes y su historial',
        'notas': 'Escribir notas en el historial de un estudiante',
        'claves': 'Dar una contraseña nueva a un estudiante',
        'guia': 'Editar la guía de requisitos',
        'colacion': 'Cambiar la fecha del acto de colación',
        'recepcion': 'Recepción de folders: registrar al estudiante y revisar con checks lo que entrega',
        'comunicar': 'Comunicar a estudiantes: ver la lista del Excel y avisar en su página o por WhatsApp',
        'informes': 'Informes técnicos TUS: llenar el informe leyendo el récord del estudiante',
        'documentos': 'Actas y memorándums de defensa: subir el Excel y generar los Word',
    }
    # Estos permisos están dentro del panel de estudiantes: necesitan "ver_panel".
    DENTRO_DEL_PANEL = {'notas', 'claves', 'colacion'}
    # Permisos que se marcan solos al crear a alguien de cada cargo (el técnico los puede cambiar).
    PERMISOS_INICIALES = {
        'auxiliar': ['ver_panel', 'notas', 'claves', 'recepcion', 'comunicar'],
        'consultor': ['comunicar', 'documentos'],
        'becario': ['comunicar', 'informes'],
    }

    email = models.EmailField('Correo', max_length=160, unique=True)
    nombre = models.CharField('Nombres y apellidos', max_length=120)
    registro_universitario = models.CharField('Registro universitario', max_length=40, blank=True)
    rol = models.CharField(max_length=20, default='estudiante')
    # Lista de claves de PERMISOS. Solo cuenta para auxiliar, consultor y becario.
    permisos = models.JSONField(default=list, blank=True)
    # False = cuenta desactivada por el técnico: no puede ingresar y se cierra su sesión.
    is_active = models.BooleanField('Activa', default=True)
    # Cómo se escribe su cargo en el pie de página, por ejemplo "Consultora Kardex". Vacío = el de CARGOS.
    cargo_texto = models.CharField('Cargo (como sale en el pie)', max_length=80, blank=True)
    # True cuando el técnico le dio una contraseña: se le pide cambiarla en "Mi cuenta".
    debe_cambiar_clave = models.BooleanField(default=False)
    # Identificador de la cuenta de Google con la que ingresa (solo estudiantes). None = sin Google.
    google_sub = models.CharField(max_length=64, null=True, blank=True, unique=True, default=None)
    # Celular (8 dígitos, sin +591) para que Kardex avise de su trámite, y cuándo aceptó que lo contacten.
    telefono = models.CharField('Celular', max_length=20, blank=True)
    contacto_aceptado = models.DateTimeField(null=True, blank=True)
    # R.U. que Kardex comprobó con el carnet (solo números). Mientras sea igual a su R.U., la cuenta ve su trámite y sus
    # mensajes: el R.U. y el nombre los puede escribir cualquiera. Si cambia su R.U., se vuelve a comprobar.
    ru_vinculado = models.CharField('R.U. comprobado', max_length=20, blank=True, default='', db_index=True)
    vinculado = models.DateTimeField(null=True, blank=True)
    vinculado_nombre = models.CharField('Quién lo comprobó', max_length=120, blank=True, default='')
    creado = models.DateTimeField(auto_now_add=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['nombre']
    objects = UsuarioManager()

    def __str__(self):
        return self.nombre

    @property
    def es_kardex(self):
        """Técnico Académico de Kardex (la cuenta principal)."""
        return self.rol == self.TECNICO

    @property
    def es_personal(self):
        return self.rol in self.CARGOS

    @property
    def cargo(self):
        return (self.cargo_texto or self.CARGOS.get(self.rol)) if self.es_personal else None

    def permisos_efectivos(self):
        """Lo que esta cuenta puede hacer en el panel."""
        if self.es_kardex:
            return list(self.PERMISOS)
        if not self.es_personal or not self.is_active:
            return []
        return [p for p in self.PERMISOS if p in (self.permisos or [])]

    def tiene(self, permiso):
        return permiso in self.permisos_efectivos()

    @classmethod
    def limpiar_permisos(cls, permisos):
        """Deja solo permisos conocidos, en orden. Notas, contraseñas y colación incluyen "ver_panel"."""
        elegidos = {p for p in permisos if p in cls.PERMISOS}
        if elegidos & cls.DENTRO_DEL_PANEL:
            elegidos.add('ver_panel')
        return [p for p in cls.PERMISOS if p in elegidos]

    @property
    def esta_vinculada(self):
        """¿Kardex comprobó con el carnet que este R.U. es de esta persona?"""
        return bool(self.ru_vinculado) and re.sub(r'\D', '', self.registro_universitario) == self.ru_vinculado

    @property
    def primer_nombre(self):
        """Primer nombre sin títulos: "Lic. Natalia Tusco" → "Natalia"."""
        palabras = self.nombre.split()
        nombres = [p for p in palabras if not p.endswith('.') and p.lower() not in {'lic', 'ing', 'msc', 'dr', 'dra', 'univ'}]
        return (nombres or palabras or [''])[0]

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
    # Quién del personal escribió la nota (se guarda el nombre por si después se borra la cuenta).
    autor_nombre = models.CharField(max_length=120, blank=True)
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


class CambioPersonal(models.Model):
    """Historial del personal: quién creó cada cuenta, le cambió permisos o la desactivó."""
    usuario = models.ForeignKey(Usuario, null=True, on_delete=models.SET_NULL, related_name='cambios_hechos')
    nombre = models.CharField(max_length=120)  # quién hizo el cambio (el técnico)
    persona = models.ForeignKey(Usuario, null=True, on_delete=models.SET_NULL, related_name='cambios_recibidos')
    persona_nombre = models.CharField(max_length=120)
    resumen = models.TextField()
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']


class Recepcion(models.Model):
    """Recepción de un folder en Kardex: quién lo entregó, a qué hora, de qué tipo y qué documentos
    se revisaron con check. La registra el auxiliar de Kardex; el técnico ve todas."""
    TIPOS = {
        'azul': 'Técnico Superior',
        'naranja': 'Licenciatura',
        'crema_ts': 'Modalidad de graduación · Técnico Superior',
        'crema_lic': 'Modalidad de graduación · Licenciatura',
    }
    EXPEDIDOS = ['LP', 'OR', 'CB', 'SC', 'PT', 'CH', 'TJ', 'BN', 'PD']
    # Lo que el estudiante ya venció (el auxiliar lo confirma antes de recibir el folder).
    REQUISITOS = {
        'ts_monografia': 'Técnico Superior con monografía (venció todo 6º semestre)',
        'ts_directo': 'Técnico Superior directo, sin monografía (venció todo 8º semestre)',
        'licenciatura': 'Licenciatura (venció todo, incluido Taller de Grado II)',
    }
    # Las modalidades (folders crema) no preguntan qué venció: eso ya se vio en el primer folder.
    REQUISITOS_POR_TIPO = {
        'azul': ['ts_monografia', 'ts_directo'], 'naranja': ['licenciatura'],
        'crema_ts': [], 'crema_lic': [],
    }

    # Dónde está el trámite después de recibirlo. "entregado" solo se marca al despachar con la carta.
    ETAPAS = {
        'kardex': 'En Kardex',
        'registros': 'En Registros y Admisiones',
        'vicerrectorado': 'En Vicerrectorado u otra oficina',
        'listo': 'Volvió a Kardex: puede recogerlo',
        'entregado': 'Entregado al estudiante',
    }
    ETAPAS_EDITABLES = ['kardex', 'registros', 'vicerrectorado', 'listo']

    nombre = models.CharField('Apellidos y nombres', max_length=160)
    ci = models.CharField('C.I.', max_length=20)
    expedido = models.CharField(max_length=4)
    ru = models.CharField('R.U.', max_length=20)
    tipo = models.CharField(max_length=20)  # clave de TIPOS (= el folder de la guía)
    # Lista de documentos revisados: [{"codigo", "titulo", "estado": "entregado|no_aplica|falta"}].
    # Se guarda el título también, por si después cambia la guía.
    documentos = models.JSONField(default=list, blank=True)
    observaciones = models.TextField(blank=True)
    requisito = models.CharField(max_length=20, blank=True)  # clave de REQUISITOS
    despachado = models.DateTimeField(null=True, blank=True)  # cuándo se entregó con conformidad
    despachado_nombre = models.CharField(max_length=120, blank=True)
    etapa = models.CharField(max_length=20, default='kardex')  # clave de ETAPAS
    codigo_seguimiento = models.CharField('Código de Registros y Admisiones', max_length=40, blank=True)
    telefono = models.CharField('Celular de contacto', max_length=20, blank=True)  # vacío = el de su cuenta
    recibido = models.DateTimeField('Hora de recepción')
    completo_desde = models.DateTimeField(null=True, blank=True)  # cuando quedó todo revisado
    registrado_por = models.ForeignKey(Usuario, null=True, on_delete=models.SET_NULL, related_name='recepciones')
    registrado_nombre = models.CharField(max_length=120)
    revisado_nombre = models.CharField(max_length=120, blank=True)  # quién hizo el último cambio
    actualizado = models.DateTimeField(auto_now=True)
    # Sube en 1 con cada cambio: si dos personas revisan el mismo folder, la segunda recibe un aviso.
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ['-recibido', '-id']
        indexes = [models.Index(fields=['ru']), models.Index(fields=['ci'])]

    @property
    def faltan(self):
        return sum(1 for d in self.documentos if d.get('estado') == 'falta')

    @property
    def completo(self):
        return bool(self.documentos) and self.faltan == 0


class MovimientoRecepcion(models.Model):
    """Historial del trámite: cada cambio de etapa o de código, con quién lo hizo."""
    recepcion = models.ForeignKey(Recepcion, on_delete=models.CASCADE, related_name='movimientos')
    etapa = models.CharField(max_length=20)
    codigo = models.CharField(max_length=40, blank=True)
    nota = models.CharField(max_length=200, blank=True)
    nombre = models.CharField('Quién', max_length=120)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado', '-id']


class AvisoRecepcion(models.Model):
    """Registro de cada vez que el personal avisó al estudiante (WhatsApp, correo o llamada)."""
    CANALES = {'whatsapp': 'WhatsApp', 'correo': 'Correo', 'llamada': 'Llamada', 'presencial': 'En persona',
               'pagina': 'En su página'}
    MOTIVOS = {'codigo': 'Su código de seguimiento', 'recoger': 'Venir a recoger su folder', 'otro': 'Otro aviso',
               'volvio': 'El estudiante ya volvió', 'observacion': 'Observación'}
    recepcion = models.ForeignKey(Recepcion, on_delete=models.CASCADE, related_name='avisos')
    canal = models.CharField(max_length=20)
    motivo = models.CharField(max_length=20)
    nota = models.CharField(max_length=300, blank=True, default='')
    nombre = models.CharField('Quién avisó', max_length=120)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado', '-id']


class LogoKardex(models.Model):
    """Logo propio de Kardex (una sola fila). Sin fila, la página muestra el logo que trae de fábrica.
    Se guarda en la base de datos para que no se pierda al volver a publicar el servidor."""
    imagen = models.BinaryField()
    tipo = models.CharField(max_length=20)  # image/png, image/jpeg o image/webp
    actualizado = models.DateTimeField(auto_now=True)
    subido_nombre = models.CharField(max_length=120, blank=True)

    @property
    def version(self):
        return int(self.actualizado.timestamp() * 1000)


class Convocatoria(models.Model):
    """Convocatoria de la carrera. La publica cualquier persona del personal y la ve todo el mundo.
    El archivo va en la base de datos: el servidor gratuito no guarda archivos entre despliegues."""
    titulo = models.CharField('título', max_length=160)
    descripcion = models.TextField('descripción', blank=True)
    cierre = models.DateField('fecha de cierre', null=True, blank=True)
    archivo = models.BinaryField()  # máximo 3 MB (ver api/convocatorias.py)
    tipo = models.CharField(max_length=20)  # application/pdf, image/png, image/jpeg o image/webp
    portada = models.BinaryField()  # imagen de la primera página, para la lista
    publicado_por = models.ForeignKey(Usuario, null=True, on_delete=models.SET_NULL, related_name='+')
    publicado_nombre = models.CharField(max_length=120)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado', '-id']


class Ajuste(models.Model):
    """Ajustes de Kardex que cambian con los años (una sola fila)."""
    # Gestión que sale en el pie de la página. Vacía = el año actual (cambia sola cada enero).
    gestion = models.PositiveSmallIntegerField('gestión', null=True, blank=True)

    @classmethod
    def gestion_actual(cls):
        fila = cls.objects.filter(pk=1).first()
        return (fila and fila.gestion) or timezone.localdate().year


class Inscrito(models.Model):
    """Estudiante de la lista de inscritos con materias tomadas (la carga el técnico desde Excel).
    El auxiliar busca por C.I. para llenar la recepción y la carta de conformidad."""
    ci = models.CharField('C.I.', max_length=20, unique=True)
    ru = models.CharField('R.U.', max_length=20)
    nombre = models.CharField(max_length=160)
    materias = models.CharField(max_length=500, blank=True)
    gestion = models.CharField(max_length=20, blank=True)
    telefono = models.CharField('Celular', max_length=20, blank=True, default='')  # columna CELULAR (opcional)

    class Meta:
        indexes = [models.Index(fields=['ru']), models.Index(fields=['nombre'])]


class Comunicado(models.Model):
    """Mensaje del personal a un estudiante de la lista. Guarda R.U. y nombre (no una llave foránea) porque
    la lista de inscritos se reemplaza en cada carga y el mensaje debe quedar."""
    MOTIVOS = {'codigo': 'Su código de seguimiento', 'recoger': 'Venir a recoger su folder',
               'faltan': 'Documentos que faltan', 'libre': 'Otro mensaje'}
    ru = models.CharField('R.U.', max_length=20, db_index=True)
    ci = models.CharField('C.I.', max_length=20)
    nombre = models.CharField(max_length=160)
    motivo = models.CharField(max_length=20)
    mensaje = models.TextField()
    en_pagina = models.BooleanField(default=False)  # el estudiante lo ve al ingresar con su cuenta
    por_whatsapp = models.BooleanField(default=False)  # lo envió la persona desde su WhatsApp
    leido = models.DateTimeField(null=True, blank=True)  # cuándo el estudiante pulsó "Entendido"
    enviado_por = models.ForeignKey(Usuario, null=True, on_delete=models.SET_NULL, related_name='+')
    enviado_nombre = models.CharField(max_length=120)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado', '-id']


class CargaInscritos(models.Model):
    """Datos de la última lista cargada (una sola fila)."""
    archivo = models.CharField(max_length=200)
    total = models.PositiveIntegerField(default=0)
    cargado = models.DateTimeField(auto_now=True)
    cargado_nombre = models.CharField(max_length=120)
