"""Pruebas automáticas de la API. Se corren con:  python manage.py test"""
import base64
import json
import os
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import caches
from django.core.management import call_command
from django.test import Client, RequestFactory, TestCase, override_settings
from django.utils import timezone

from .models import Avance, CambioGuia, CambioPersonal, Carta, Comunicado, Convocatoria, Inscrito, LogoKardex, Nivel, Recepcion, Requisito, Seguimiento, Usuario
from .permisos import ip_de


class Base(TestCase):
    def setUp(self):
        caches['intentos'].clear()
        with override_settings(DEBUG=True):  # en desarrollo se permite la contraseña de ejemplo
            call_command('cargar_guia', verbosity=0)
        self.kardex = Usuario.objects.get(rol='kardex')

    # ---- ayudas ----
    def estudiante(self, email='est@x.com', clave='secreta123', **campos):
        campos.setdefault('nombre', 'Estudiante')
        return Usuario.objects.create_user(email, clave, **campos)

    def json(self, metodo, url, datos=None, cliente=None):
        cliente = cliente or self.client
        cuerpo = None if datos is None else json.dumps(datos)
        return getattr(cliente, metodo)(url, cuerpo, content_type='application/json')

    def ingresar(self, email, clave):
        u = Usuario.objects.filter(email__iexact=email).first()
        ambito = 'personal' if u and u.rol != 'estudiante' else 'estudiante'
        return self.json('post', '/api/sesion', {'email': email, 'password': clave, 'ambito': ambito})

    def vincular(self, u):
        """Como si Kardex hubiera visto su carnet."""
        u.ru_vinculado = ''.join(c for c in u.registro_universitario if c.isdigit())
        u.save()
        return u

    def avance_de(self, u, fechas=None, marcados=None):
        Avance.objects.create(usuario=u, nivel='azul', marcados=marcados or {}, fechas=fechas or {})

    def guardar_folder(self, clave, requisitos, proceso='', version=None):
        if version is None:
            version = Nivel.objects.get(clave=clave).version
        return self.json('put', f'/api/catalogo/{clave}',
                         {'requisitos': requisitos, 'proceso': proceso, 'version': version})


class GuiaTest(Base):
    def test_el_catalogo_viene_de_la_base_de_datos(self):
        r = self.client.get('/api/catalogo').json()
        self.assertEqual(len(r['catalog']['azul']), 15)
        self.assertEqual(r['catalog']['azul'][0]['id'], 'azul_carta')
        self.assertIn('where', r['catalog']['azul'][0])
        tencia = next(x for x in r['catalog']['azul'] if x['id'] == 'azul_documentos')
        self.assertEqual(tencia['validity'], 'gestion')
        self.assertEqual(r['versiones']['azul'], 1)

    def test_kardex_reordena_edita_y_borra_requisitos(self):
        lista = self.client.get('/api/catalogo').json()['catalog']['crema_ts'][::-1]
        lista[0]['title'] = 'Título corregido'
        lista.pop()
        self.client.force_login(self.kardex)
        r = self.guardar_folder('crema_ts', lista, 'Nuevo proceso')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['version'], 2)
        nuevo = self.client.get('/api/catalogo').json()
        self.assertEqual(len(nuevo['catalog']['crema_ts']), len(lista))
        self.assertEqual(nuevo['catalog']['crema_ts'][0]['title'], 'Título corregido')
        self.assertEqual(nuevo['catalog']['crema_ts'][0]['id'], lista[0]['id'])
        self.assertEqual(nuevo['process']['crema_ts'], 'Nuevo proceso')
        self.assertEqual(nuevo['versiones']['crema_ts'], 2)

    def test_dos_editores_no_se_pisan_los_cambios(self):
        lista = self.client.get('/api/catalogo').json()['catalog']['azul']
        self.client.force_login(self.kardex)
        self.assertEqual(self.guardar_folder('azul', lista[:-1], version=1).status_code, 200)
        # El segundo editor todavía tenía la versión 1: recibe un aviso y no se borra nada.
        r = self.guardar_folder('azul', lista[:3], version=1)
        self.assertEqual(r.status_code, 409)
        self.assertIn('Recarga', r.json()['message'])
        self.assertEqual(Requisito.objects.filter(nivel='azul').count(), 14)

    def test_kardex_no_puede_guardar_requisitos_incompletos(self):
        self.client.force_login(self.kardex)
        r = self.guardar_folder('azul', [{'id': 'x', 'title': ''}])
        self.assertEqual(r.status_code, 422)
        self.assertEqual(Requisito.objects.filter(nivel='azul').count(), 15)
        self.assertEqual(self.json('put', '/api/catalogo/azul', {'requisitos': []}).status_code, 422)  # sin versión
        self.assertEqual(self.guardar_folder('inventado', [], version=1).status_code, 404)

    def test_volver_a_cargar_no_borra_los_cambios_de_kardex(self):
        Requisito.objects.filter(codigo='azul_ci').update(titulo='Editado por Kardex')
        with override_settings(DEBUG=True):
            call_command('cargar_guia', verbosity=0)
        self.assertEqual(Requisito.objects.get(codigo='azul_ci').titulo, 'Editado por Kardex')
        self.assertEqual(Usuario.objects.filter(rol='kardex').count(), 1)

    def test_se_cuentan_las_cartas_y_el_panel_las_muestra(self):
        self.assertEqual(self.json('post', '/api/cartas', {'tipo': 'cert_ts'}).status_code, 200)
        self.assertEqual(self.json('post', '/api/cartas', {'tipo': 'inventado'}).status_code, 422)
        self.assertEqual(Carta.objects.count(), 1)
        self.client.force_login(self.kardex)
        r = self.client.get('/api/panel').json()
        self.assertEqual(r['resumen']['totalCartas'], 1)
        cert = next(c for c in r['cartas'] if c['clave'] == 'cert_ts')
        self.assertEqual((cert['texto'], cert['total']), ('Calificaciones y conclusión · TS', 1))

    def test_el_panel_cuenta_los_folders_recibidos_y_despachados(self):
        from django.utils import timezone as tz
        for i, (tipo, despachado) in enumerate([('azul', True), ('azul', False), ('crema_ts', False)]):
            Recepcion.objects.create(nombre='X', ci=f'100000{i}', expedido='LP', ru=f'20000000{i}', tipo=tipo,
                                     recibido=tz.now(), registrado_nombre='Aux',
                                     despachado=tz.now() if despachado else None)
        self.client.force_login(self.kardex)
        filas = {f['clave']: f for f in self.client.get('/api/panel').json()['recepciones']}
        self.assertEqual((filas['azul']['recibidos'], filas['azul']['despachados']), (2, 1))
        self.assertEqual((filas['crema_ts']['recibidos'], filas['crema_ts']['despachados']), (1, 0))
        self.assertEqual((filas['naranja']['recibidos'], filas['naranja']['despachados']), (0, 0))

    def test_cada_cambio_de_la_guia_queda_en_el_historial(self):
        lista = self.client.get('/api/catalogo').json()['catalog']['crema_ts']
        nuevo = {**lista[0], 'id': 'nuevo_req', 'title': 'Requisito nuevo'}
        lista[1]['title'] = 'Título corregido'
        self.client.force_login(self.kardex)
        self.guardar_folder('crema_ts', [lista[1], lista[0], nuevo])  # editó, cambió el orden, agregó, quitó
        self.guardar_folder('crema_ts', [lista[1], lista[0], nuevo])  # sin cambios: no se anota
        self.assertEqual(CambioGuia.objects.count(), 1)
        cambio = self.client.get('/api/panel').json()['cambiosGuia'][0]
        self.assertEqual((cambio['nombre'], cambio['version']), (self.kardex.nombre, 2))
        for texto in ('Agregó: Requisito nuevo', 'Quitó:', 'Editó: Título corregido', 'Cambió el orden'):
            self.assertIn(texto, cambio['resumen'])

    def test_las_cartas_tienen_limite_por_minuto(self):
        for _ in range(30):
            self.json('post', '/api/cartas', {'tipo': 'cert_ts'})
        self.assertEqual(self.json('post', '/api/cartas', {'tipo': 'cert_ts'}).status_code, 429)

    def test_la_tencia_vale_hasta_fin_de_anio(self):
        self.assertEqual(Requisito.vence_el('2026-03-15', 'gestion').isoformat(), '2026-12-31')
        self.assertIsNone(Requisito.vence_el('2026-03-15', ''))
        self.assertIsNone(Requisito.vence_el('no es fecha', 'gestion'))


class CuentasTest(Base):
    def test_sesion_sin_cuenta_y_motivos(self):
        r = self.client.get('/api/sesion')
        self.assertEqual(r.json()['usuario'], None)
        self.assertEqual(r.json()['motivos']['dinero'], Seguimiento.MOTIVOS['dinero'])
        self.assertIn('csrftoken', r.cookies)

    def test_un_estudiante_se_registra_y_guarda_su_avance(self):
        r = self.json('post', '/api/registro', {'nombre': 'Ana Quispe', 'email': 'Ana@Example.com',
                                                'password': 'secreta123', 'confirmar': 'secreta123', 'telefono': '70012345', 'acepta_contacto': True})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()['usuario']['rol'], 'estudiante')
        self.assertEqual(self.client.get('/api/sesion').json()['usuario']['email'], 'ana@example.com')
        self.assertEqual(self.client.get('/api/avance').json(), {'avance': None, 'pausa': None})

        self.json('put', '/api/avance', {
            'level': 'naranja',
            'progress': {'real:naranja:naranja_ci': True, 'real:naranja:otro': False, 'mal formado': True},
            'excluded': {}, 'workflow': {'azul': {'screened': True}}})
        a = self.client.get('/api/avance').json()['avance']
        self.assertEqual(a['level'], 'naranja')
        self.assertEqual(a['progress'], {'real:naranja:naranja_ci': True})
        self.assertTrue(a['workflow']['azul']['screened'])

    def test_una_cuenta_nueva_nunca_es_de_kardex(self):
        self.json('post', '/api/registro', {'nombre': 'Intruso', 'email': 'x@example.com', 'rol': 'kardex',
                                            'password': 'secreta123', 'confirmar': 'secreta123', 'telefono': '70012345', 'acepta_contacto': True})
        self.assertEqual(Usuario.objects.get(email='x@example.com').rol, 'estudiante')

    def test_registro_valida_clave_y_correo_repetido(self):
        malo = {'nombre': 'A', 'email': 'a@x.com', 'password': 'corta', 'confirmar': 'corta', 'telefono': '70012345', 'acepta_contacto': True}
        r = self.json('post', '/api/registro', malo)
        self.assertEqual(r.status_code, 422)
        self.assertIn('demasiado corta', r.json()['message'])
        self.estudiante('a@x.com')
        r = self.json('post', '/api/registro', {**malo, 'password': 'secreta123', 'confirmar': 'secreta123'})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(Usuario.objects.filter(email='a@x.com').count(), 1)
        r = self.json('post', '/api/registro', {**malo, 'email': 'b@x.com', 'password': 'secreta123',
                                                'confirmar': 'otra12345'})
        self.assertIn('no coinciden', r.json()['message'])

    def test_ingreso_con_clave_incorrecta_y_correcta(self):
        r = self.ingresar('kardex@mifolder.test', 'mala')
        self.assertEqual(r.status_code, 400)
        self.assertIn('incorrectos', r.json()['message'])
        r = self.ingresar('KARDEX@mifolder.test', 'kardex2026')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['usuario']['rol'], 'kardex')
        self.assertEqual(self.client.get('/api/sesion').json()['usuario']['rol'], 'kardex')

    def test_ingreso_se_bloquea_tras_5_intentos(self):
        for _ in range(5):
            self.ingresar('kardex@mifolder.test', 'mala')
        r = self.ingresar('kardex@mifolder.test', 'kardex2026')
        self.assertEqual(r.status_code, 429)
        self.assertIn('Demasiados intentos', r.json()['message'])

    @override_settings(PROXIES_CONFIABLES=1)
    def test_otra_persona_no_puede_bloquear_tu_ingreso(self):
        atacante = {'HTTP_X_FORWARDED_FOR': '203.0.113.9'}
        for _ in range(5):
            self.client.post('/api/sesion', json.dumps({'email': 'kardex@mifolder.test', 'password': 'mala', 'ambito': 'personal'}),
                             content_type='application/json', **atacante)
        r = self.client.post('/api/sesion', json.dumps({'email': 'kardex@mifolder.test', 'password': 'kardex2026', 'ambito': 'personal'}),
                             content_type='application/json', HTTP_X_FORWARDED_FOR='198.51.100.7')
        self.assertEqual(r.status_code, 200)

    def test_tope_de_intentos_por_correo_desde_muchas_ip(self):
        with override_settings(PROXIES_CONFIABLES=1):
            for i in range(30):
                self.client.post('/api/sesion', json.dumps({'email': 'kardex@mifolder.test', 'password': 'mala', 'ambito': 'personal'}),
                                 content_type='application/json', HTTP_X_FORWARDED_FOR=f'203.0.113.{i}')
            r = self.client.post('/api/sesion', json.dumps({'email': 'kardex@mifolder.test', 'password': 'kardex2026', 'ambito': 'personal'}),
                                 content_type='application/json', HTTP_X_FORWARDED_FOR='198.51.100.7')
        self.assertEqual(r.status_code, 429)
        self.assertIn('15 minutos', r.json()['message'])

    def test_ip_real_detras_de_proxies(self):
        pedido = RequestFactory().get('/', HTTP_X_FORWARDED_FOR='1.1.1.1, 9.9.9.9, 10.0.0.2', REMOTE_ADDR='10.0.0.3')
        with override_settings(PROXIES_CONFIABLES=0):
            self.assertEqual(ip_de(pedido), '10.0.0.3')
        with override_settings(PROXIES_CONFIABLES=2):
            self.assertEqual(ip_de(pedido), '9.9.9.9')  # "1.1.1.1" lo pudo inventar el visitante

    def test_no_se_aceptan_contrasenas_debiles(self):
        for clave in ('12345678', 'password', 'qwertyuiop'):
            r = self.json('post', '/api/registro', {'nombre': 'Ana', 'email': 'ana@x.com',
                                                    'password': clave, 'confirmar': clave})
            self.assertEqual(r.status_code, 422, clave)
        r = self.json('post', '/api/registro', {'nombre': 'Ana Quispe', 'email': 'anaquispe@x.com',
                                                'password': 'anaquispe1', 'confirmar': 'anaquispe1'})
        self.assertEqual(r.status_code, 422)  # parecida al correo
        self.assertFalse(Usuario.objects.filter(email__startswith='ana').exists())

    def test_publicado_no_se_crea_kardex_con_la_clave_de_ejemplo(self):
        Usuario.objects.all().delete()
        for clave in ('', 'kardex2026', '12345678'):
            with self.subTest(clave=clave), override_settings(DEBUG=False), \
                    self.settings(), self._env(KARDEX_PASSWORD=clave):
                call_command('cargar_guia', verbosity=0, stderr=open(os.devnull, 'w'))
                self.assertFalse(Usuario.objects.filter(rol='kardex').exists())
        with override_settings(DEBUG=False), self._env(KARDEX_PASSWORD='Una-Clave-Larga-De-Kardex-2027'):
            call_command('cargar_guia', verbosity=0)
        self.assertTrue(Usuario.objects.filter(rol='kardex').exists())

    def _env(self, **valores):
        from unittest import mock
        return mock.patch.dict(os.environ, valores)

    def test_salir_cierra_la_sesion(self):
        self.client.force_login(self.estudiante())
        self.assertEqual(self.client.delete('/api/sesion').status_code, 200)
        self.assertIsNone(self.client.get('/api/sesion').json()['usuario'])
        self.assertEqual(self.client.get('/api/avance').status_code, 401)

    def test_mi_cuenta_muestra_y_guarda_los_datos(self):
        self.assertEqual(self.client.get('/api/cuenta').status_code, 401)
        e = self.estudiante(nombre='Ana Quispe')
        self.client.force_login(e)
        self.assertEqual(self.client.get('/api/cuenta').json()['usuario']['primerNombre'], 'Ana')
        r = self.json('patch', '/api/cuenta', {'nombre': 'Ana Q. Mamani', 'registro_universitario': '201900123'})
        self.assertEqual(r.json()['usuario']['registroUniversitario'], '201900123')
        e.refresh_from_db()
        self.assertEqual((e.nombre, e.registro_universitario), ('Ana Q. Mamani', '201900123'))
        self.assertEqual(self.json('patch', '/api/cuenta', {'nombre': ''}).status_code, 422)

    def test_el_estudiante_cambia_su_contrasena(self):
        e = self.estudiante('ana@x.com')
        self.client.force_login(e)
        datos = {'password': 'nueva12345', 'confirmar': 'nueva12345'}
        r = self.json('post', '/api/cuenta/clave', {'clave_actual': 'equivocada', **datos})
        self.assertIn('no es correcta', r.json()['message'])
        self.assertEqual(self.json('post', '/api/cuenta/clave', {'clave_actual': 'secreta123', **datos}).status_code, 200)
        self.assertEqual(self.client.get('/api/cuenta').status_code, 200)  # sigue con la sesión abierta
        self.client.delete('/api/sesion')
        self.assertEqual(self.ingresar('ana@x.com', 'nueva12345').status_code, 200)

    @override_settings(DEBUG=False)
    def test_sin_token_csrf_no_se_puede_cambiar_nada(self):
        cliente = Client(enforce_csrf_checks=True)
        r = self.json('post', '/api/sesion', {'email': 'kardex@mifolder.test', 'password': 'kardex2026', 'ambito': 'personal'},
                      cliente=cliente)
        self.assertEqual(r.status_code, 403)
        self.assertIn('Recarga la página', r.json()['message'])
        token = cliente.get('/api/sesion').cookies['csrftoken'].value
        r = cliente.post('/api/sesion', json.dumps({'email': 'kardex@mifolder.test', 'password': 'kardex2026', 'ambito': 'personal'}),
                         content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code, 200)


class PermisosTest(Base):
    def test_sin_sesion_no_hay_avance_ni_edicion(self):
        self.assertEqual(self.client.get('/api/avance').status_code, 401)
        self.assertEqual(self.guardar_folder('azul', []).status_code, 401)
        self.assertEqual(self.json('post', '/api/seguimiento', {'motivo': 'dinero'}).status_code, 401)
        self.assertEqual(self.client.get('/api/panel').status_code, 401)

    def test_un_estudiante_no_puede_editar_la_guia_ni_ver_el_panel(self):
        self.client.force_login(self.estudiante())
        self.assertEqual(self.guardar_folder('azul', []).status_code, 403)
        r = self.client.get('/api/panel')
        self.assertEqual(r.status_code, 403)
        self.assertIn('Kardex', r.json()['message'])

    def test_un_estudiante_no_entra_al_seguimiento_de_otros(self):
        otro = self.estudiante('otro@x.com')
        self.client.force_login(self.estudiante())
        self.assertEqual(self.client.get(f'/api/panel/estudiantes/{otro.id}').status_code, 403)
        self.assertEqual(self.json('post', f'/api/panel/estudiantes/{otro.id}/notas', {'detalle': 'x'}).status_code, 403)
        self.assertEqual(self.client.post(f'/api/panel/estudiantes/{otro.id}/clave').status_code, 403)
        self.assertEqual(self.json('put', '/api/panel/colacion', {'fecha': '2026-11-23'}).status_code, 403)
        self.assertEqual(otro.seguimientos.count(), 0)

    def test_metodo_no_permitido_y_json_roto(self):
        self.assertEqual(self.client.delete('/api/catalogo').status_code, 405)
        r = self.client.post('/api/cartas', '{roto', content_type='application/json')
        self.assertEqual(r.status_code, 400)


class EstudianteTest(Base):
    def test_se_guardan_las_fechas_de_los_documentos(self):
        self.client.force_login(self.estudiante())
        self.json('put', '/api/avance', {'level': 'azul', 'progress': {}, 'excluded': {}, 'workflow': {}, 'dates': {
            'real:azul:azul_documentos': '2026-02-10', 'real:azul:x': 'mal',
            'real:azul:y': '2026-99-99', 'mala clave': '2026-01-01'}})
        self.assertEqual(self.client.get('/api/avance').json()['avance']['dates'],
                         {'real:azul:azul_documentos': '2026-02-10'})

    def test_guardar_sin_cambios_no_mueve_la_ultima_actividad(self):
        self.client.force_login(self.estudiante())
        cuerpo = {'level': 'azul', 'progress': {}, 'excluded': {}, 'workflow': {}}
        self.json('put', '/api/avance', cuerpo)
        Avance.objects.update(actualizado=timezone.now() - timedelta(days=5))
        self.json('put', '/api/avance', cuerpo)
        self.assertGreaterEqual((timezone.now() - Avance.objects.get().actualizado).days, 5)

    def test_el_estudiante_pausa_y_retoma_su_tramite(self):
        u = self.estudiante()
        self.client.force_login(u)
        r = self.json('post', '/api/seguimiento', {'motivo': 'dinero', 'detalle': 'Junto para el depósito'})
        self.assertEqual(r.json()['pausa']['motivo'], Seguimiento.MOTIVOS['dinero'])
        self.assertEqual(self.client.get('/api/avance').json()['pausa']['motivo'], Seguimiento.MOTIVOS['dinero'])
        self.assertEqual(self.json('post', '/api/seguimiento', {'motivo': 'inventado'}).status_code, 422)
        self.assertIsNone(self.json('post', '/api/seguimiento', {'motivo': 'retomado'}).json()['pausa'])
        self.assertIsNone(self.client.get('/api/avance').json()['pausa'])
        self.assertEqual(u.seguimientos.count(), 2)


class PanelTest(Base):
    def test_el_panel_muestra_quien_necesita_atencion(self):
        pausado = self.estudiante('p@x.com', nombre='Estudiante Pausado')
        Seguimiento.objects.create(usuario=pausado, autor='estudiante', motivo='tiempo')
        quieto = self.estudiante('q@x.com', nombre='Estudiante Quieto')
        Usuario.objects.filter(pk=quieto.pk).update(creado=timezone.now() - timedelta(days=60))
        vencido = self.estudiante('v@x.com', nombre='Estudiante Vencido')
        self.avance_de(vencido, {'real:azul:azul_documentos': f'{timezone.localdate().year - 1}-05-01'})
        self.estudiante('bien@x.com', nombre='Estudiante Al Día')

        self.client.force_login(self.kardex)
        r = self.client.get('/api/panel').json()
        self.assertEqual(r['resumen']['estudiantes'], 4)
        self.assertEqual((r['resumen']['enPausa'], r['resumen']['inactivos'], r['resumen']['vencidas']), (1, 1, 1))
        filas = {f['nombre']: f for f in r['filas']}
        self.assertEqual(filas['Estudiante Pausado']['pausa']['motivo'], Seguimiento.MOTIVOS['tiempo'])
        self.assertTrue(filas['Estudiante Quieto']['inactivo'])
        self.assertEqual(filas['Estudiante Vencido']['tencia']['estado'], 'vencida')
        self.assertEqual(r['filas'][-1]['nombre'], 'Estudiante Al Día')  # los que necesitan atención van primero
        tiempo = next(m for m in r['motivos'] if m['clave'] == 'tiempo')
        self.assertEqual(tiempo['total'], 1)

        detalle = self.client.get(f'/api/panel/estudiantes/{vencido.id}').json()
        self.assertEqual(detalle['fila']['nivelNombre'], 'Azul · Técnico Superior')
        self.assertEqual(detalle['fila']['tencia']['vence'], f'{timezone.localdate().year - 1}-12-31')
        self.assertEqual(self.client.get(f'/api/panel/estudiantes/{self.kardex.id}').status_code, 404)

    def test_kardex_anota_y_pone_la_fecha_de_colacion(self):
        e = self.estudiante()
        self.client.force_login(self.kardex)
        self.json('post', f'/api/panel/estudiantes/{e.id}/notas', {'detalle': 'Se le llamó por teléfono'})
        historial = self.client.get(f'/api/panel/estudiantes/{e.id}').json()['historial']
        self.assertEqual((historial[0]['texto'], historial[0]['detalle']), ('Nota de Kardex', 'Se le llamó por teléfono'))
        self.assertEqual(self.json('post', f'/api/panel/estudiantes/{e.id}/notas', {'detalle': ''}).status_code, 422)

        r = self.json('put', '/api/panel/colacion', {'fecha': '2026-11-23', 'texto': 'Colación de diciembre'})
        self.assertEqual(r.json(), {'fecha': '2026-11-23', 'texto': 'Colación de diciembre'})
        self.assertEqual(self.client.get('/api/catalogo').json()['colacion'],
                         {'fecha': '2026-11-23', 'texto': 'Colación de diciembre'})
        r = self.json('put', '/api/panel/colacion', {'fecha': '23/11/2026'})
        self.assertEqual(r.status_code, 422)
        self.assertIn('Fecha', r.json()['message'])
        self.assertEqual(self.client.get('/api/catalogo').json()['colacion']['fecha'], '2026-11-23')
        self.json('put', '/api/panel/colacion', {'fecha': None})
        self.assertIsNone(self.client.get('/api/catalogo').json()['colacion']['fecha'])

    def test_kardex_da_una_contrasena_nueva_a_quien_la_olvido(self):
        u = self.estudiante('ana@x.com')
        self.client.force_login(self.kardex)
        clave = self.client.post(f'/api/panel/estudiantes/{u.id}/clave').json()['clave']
        self.assertRegex(clave, r'^folder-\d{4}[a-z0-9]{3}$')
        detalle = self.client.get(f'/api/panel/estudiantes/{u.id}').json()
        self.assertEqual(detalle['historial'][0]['detalle'], 'Kardex le dio una contraseña nueva.')
        self.assertNotIn(clave, json.dumps(detalle))  # se muestra una sola vez
        self.client.delete('/api/sesion')
        r = self.ingresar('ana@x.com', clave)
        self.assertEqual((r.status_code, r.json()['usuario']['debeCambiarClave']), (200, True))  # se le pide cambiarla

    def test_el_panel_busca_pagina_y_avisa_la_clave_de_ejemplo(self):
        self.estudiante('a@x.com', nombre='Ana Quispe', registro_universitario='200111')
        self.estudiante('b@x.com', nombre='Beto Mamani')
        self.client.force_login(self.kardex)
        r = self.client.get('/api/panel').json()
        self.assertTrue(r['claveInicial'])
        self.assertEqual({f['nombre'] for f in r['filas']}, {'Ana Quispe', 'Beto Mamani'})
        self.assertEqual([f['nombre'] for f in self.client.get('/api/panel?buscar=quispe').json()['filas']], ['Ana Quispe'])
        self.assertEqual([f['nombre'] for f in self.client.get('/api/panel?buscar=200111').json()['filas']], ['Ana Quispe'])
        self.assertEqual(self.client.get('/api/panel?buscar=nadie').json()['encontrados'], 0)

        for i in range(60):
            self.estudiante(f'e{i}@x.com', nombre=f'Estudiante {i}')
        p2 = self.client.get('/api/panel?pagina=2').json()
        self.assertEqual((p2['pagina'], p2['paginas'], len(p2['filas'])), (2, 2, 12))
        self.assertEqual(self.client.get('/api/panel?pagina=xx').json()['pagina'], 1)


class PersonalTest(Base):
    """El técnico crea al auxiliar, consultor(a) y becarios y decide qué puede hacer cada uno."""

    def crear(self, rol='auxiliar', permisos=None, email='aux@kardex.test', nombre='Ana Auxiliar'):
        self.client.force_login(self.kardex)
        datos = {'nombre': nombre, 'email': email, 'rol': rol}
        if permisos is not None:
            datos['permisos'] = permisos
        r = self.json('post', '/api/personal', datos)
        self.client.logout()
        return r

    def test_el_tecnico_crea_al_personal_con_permisos_iniciales(self):
        r = self.crear('auxiliar')
        self.assertEqual(r.status_code, 201)
        self.assertRegex(r.json()['clave'], r'^folder-\d{4}[a-z0-9]{3}$')
        aux = Usuario.objects.get(email='aux@kardex.test')
        self.assertEqual(aux.rol, 'auxiliar')
        self.assertEqual(aux.permisos, ['ver_panel', 'notas', 'claves', 'recepcion', 'comunicar'])
        self.assertTrue(aux.debe_cambiar_clave)
        self.assertEqual(self.crear('consultor', email='c@kardex.test').json()['persona']['permisos'], ['comunicar', 'documentos'])
        b = self.crear('becario', email='b@kardex.test').json()['persona']
        self.assertEqual((b['cargo'], b['permisos']), ('Becario(a) de Kardex', ['comunicar', 'informes']))
        # Queda en el historial y la persona puede ingresar con la contraseña que se le dio.
        self.assertIn('Auxiliar de Kardex', CambioPersonal.objects.last().resumen)
        self.assertEqual(self.ingresar('aux@kardex.test', r.json()['clave']).json()['usuario']['cargo'],
                         'Auxiliar de Kardex')

    def test_solo_el_tecnico_maneja_al_personal(self):
        self.crear('auxiliar', ['ver_panel', 'notas', 'claves', 'guia', 'colacion'])
        aux = Usuario.objects.get(email='aux@kardex.test')
        est = self.estudiante()
        for quien in (aux, est):
            self.client.force_login(quien)
            self.assertEqual(self.client.get('/api/personal').status_code, 403)
            self.assertEqual(self.json('post', '/api/personal',
                                       {'nombre': 'Otro', 'email': 'o@x.com', 'rol': 'auxiliar'}).status_code, 403)
            self.assertEqual(self.json('patch', f'/api/personal/{aux.pk}', {'activo': False}).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get('/api/personal').status_code, 401)

    def test_no_se_puede_crear_otro_tecnico_ni_tocar_su_cuenta(self):
        self.client.force_login(self.kardex)
        r = self.json('post', '/api/personal', {'nombre': 'Falso Técnico', 'email': 'f@x.com', 'rol': 'kardex'})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.json('patch', f'/api/personal/{self.kardex.pk}', {'activo': False}).status_code, 404)
        est = self.estudiante()
        self.assertEqual(self.json('patch', f'/api/personal/{est.pk}', {'rol': 'auxiliar'}).status_code, 404)
        self.crear('becario', email='b@kardex.test')
        self.client.force_login(self.kardex)
        b = Usuario.objects.get(email='b@kardex.test')
        self.assertEqual(self.json('patch', f'/api/personal/{b.pk}', {'rol': 'kardex'}).status_code, 422)
        self.assertEqual(self.json('patch', f'/api/personal/{b.pk}', {'permisos': ['todo']}).status_code, 422)
        self.assertEqual(Usuario.objects.filter(rol='kardex').count(), 1)

    def test_correo_repetido_y_datos_invalidos(self):
        self.estudiante(email='ya@x.com')
        self.client.force_login(self.kardex)
        self.assertEqual(self.json('post', '/api/personal',
                                   {'nombre': 'Ana', 'email': 'YA@x.com', 'rol': 'auxiliar'}).status_code, 409)
        r = self.json('post', '/api/personal', {'nombre': '', 'email': 'no es usuario', 'rol': 'auxiliar'})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(len(r.json()['errores']), 2)

    def test_cada_permiso_abre_solo_lo_suyo(self):
        self.crear('becario', [], email='b@kardex.test')
        b = Usuario.objects.get(email='b@kardex.test')
        est = self.estudiante()
        self.client.force_login(b)
        # Sin permisos: nada del panel.
        self.assertEqual(self.client.get('/api/panel').status_code, 403)
        # Solo ver: entra al panel pero no anota, no da claves, no edita la guía ni la colación.
        b.permisos = ['ver_panel']
        b.save()
        self.assertEqual(self.client.get('/api/panel').status_code, 200)
        self.assertEqual(self.client.get(f'/api/panel/estudiantes/{est.pk}').status_code, 200)
        self.assertEqual(self.json('post', f'/api/panel/estudiantes/{est.pk}/notas', {'detalle': 'x'}).status_code, 403)
        self.assertEqual(self.client.post(f'/api/panel/estudiantes/{est.pk}/clave').status_code, 403)
        self.assertEqual(self.json('put', '/api/panel/colacion', {'fecha': '2027-01-10'}).status_code, 403)
        lista = self.client.get('/api/catalogo').json()['catalog']['azul']
        self.assertEqual(self.guardar_folder('azul', lista).status_code, 403)
        # Con notas: la nota queda con su nombre.
        b.permisos = ['ver_panel', 'notas']
        b.save()
        self.assertEqual(self.json('post', f'/api/panel/estudiantes/{est.pk}/notas', {'detalle': 'Llamar'}).status_code, 201)
        historial = self.client.get(f'/api/panel/estudiantes/{est.pk}').json()['historial']
        self.assertEqual(historial[0]['autorNombre'], 'Ana Auxiliar')
        # Con guía y colación.
        b.permisos = ['ver_panel', 'guia', 'colacion']
        b.save()
        self.assertEqual(self.guardar_folder('azul', lista).status_code, 200)
        self.assertEqual(self.json('put', '/api/panel/colacion', {'fecha': '2027-01-10'}).status_code, 200)
        self.assertEqual(CambioGuia.objects.first().nombre, 'Ana Auxiliar')

    def test_las_herramientas_no_necesitan_el_panel_de_estudiantes(self):
        self.crear('becario', email='b@kardex.test')
        b = Usuario.objects.get(email='b@kardex.test')
        self.client.force_login(b)
        self.assertEqual(self.client.get('/api/panel').status_code, 403)
        self.assertEqual(self.client.get('/api/recepciones').status_code, 403)
        self.client.force_login(self.kardex)
        r = self.json('patch', f'/api/personal/{b.pk}', {'permisos': ['informes', 'documentos', 'recepcion']})
        self.assertEqual(r.json()['persona']['permisos'], ['recepcion', 'informes', 'documentos'])
        r = self.json('patch', f'/api/personal/{b.pk}', {'permisos': ['colacion']})
        self.assertEqual(r.json()['persona']['permisos'], ['ver_panel', 'colacion'])

    def test_el_pie_muestra_al_personal_activo_de_esta_gestion(self):
        self.kardex.nombre = 'Lic. Natalia Natividad Tusco Cruz'
        self.kardex.save()
        self.crear('auxiliar', email='a@kardex.test', nombre='Sc. Lic. Miguel Angel Guarachi')
        self.crear('consultor', email='c@kardex.test', nombre='Marina Gonzales Valencia')
        self.crear('becario', email='b@kardex.test', nombre='Becario Uno')
        c = Usuario.objects.get(email='c@kardex.test')
        self.client.force_login(self.kardex)
        self.json('patch', f'/api/personal/{c.pk}', {'cargoTexto': 'Consultora Kardex'})
        self.client.logout()
        pie = self.client.get('/api/creditos').json()['kardex']
        self.assertEqual([(p['cargo'], p['nombre']) for p in pie], [
            ('Técnico Kardex Académico Universitario', 'Lic. Natalia Natividad Tusco Cruz'),
            ('Consultora Kardex', 'Marina Gonzales Valencia'),
            ('Auxiliar de Kardex', 'Sc. Lic. Miguel Angel Guarachi'),
        ])
        c.is_active = False
        c.save()
        self.assertEqual(len(self.client.get('/api/creditos').json()['kardex']), 2)

    def test_el_tecnico_entrega_el_cargo_en_el_cambio_de_gestion(self):
        self.crear('auxiliar', email='nuevo@kardex.test', nombre='Nuevo Técnico')
        nuevo = Usuario.objects.get(email='nuevo@kardex.test')
        self.client.force_login(self.kardex)
        self.assertEqual(self.json('post', '/api/personal/entregar-cargo',
                                   {'persona': nuevo.pk, 'clave': 'mal'}).status_code, 400)
        r = self.json('post', '/api/personal/entregar-cargo', {'persona': nuevo.pk, 'clave': 'kardex2026'})
        self.assertEqual(r.status_code, 200)
        nuevo.refresh_from_db()
        self.kardex.refresh_from_db()
        self.assertEqual((nuevo.rol, nuevo.es_kardex), ('kardex', True))
        self.assertFalse(self.kardex.is_active)
        self.assertEqual(self.client.get('/api/personal').status_code, 401)  # su sesión se cerró
        self.assertIn('le entregó el cargo', CambioPersonal.objects.first().resumen)

    def test_nombrar_tecnico_desde_el_servidor(self):
        from io import StringIO
        salida = StringIO()
        call_command('nombrar_tecnico', 'otra@kardex.test', nombre='Lic. Otra Persona', stdout=salida)
        otra = Usuario.objects.get(email='otra@kardex.test')
        self.assertTrue(otra.es_kardex and otra.debe_cambiar_clave)
        self.assertIn('Contraseña temporal', salida.getvalue())
        self.kardex.refresh_from_db()
        self.assertFalse(self.kardex.is_active)

    def test_el_tecnico_cambia_permisos_y_cualquier_permiso_incluye_ver(self):
        self.crear('consultor', email='c@kardex.test')
        c = Usuario.objects.get(email='c@kardex.test')
        self.client.force_login(self.kardex)
        r = self.json('patch', f'/api/personal/{c.pk}', {'permisos': ['notas'], 'rol': 'auxiliar', 'nombre': '  Carla   Q. '})
        self.assertEqual(r.status_code, 200)
        c.refresh_from_db()
        self.assertEqual(c.permisos, ['ver_panel', 'notas'])
        self.assertEqual((c.rol, c.nombre), ('auxiliar', 'Carla Q.'))
        self.assertIn('Cambió el cargo', CambioPersonal.objects.first().resumen)
        lista = self.client.get('/api/personal').json()
        self.assertEqual(lista['personas'][0]['esTecnico'], True)
        self.assertEqual([x['clave'] for x in lista['cargos']], ['auxiliar', 'consultor', 'becario'])

    def test_una_cuenta_desactivada_no_ingresa_y_pierde_su_sesion(self):
        clave = self.crear('auxiliar').json()['clave']
        aux = Usuario.objects.get(email='aux@kardex.test')
        otro = Client()
        self.assertEqual(self.ingresar('aux@kardex.test', clave).status_code, 200)
        self.json('post', '/api/sesion', {'email': 'aux@kardex.test', 'password': clave, 'ambito': 'personal'}, cliente=otro)
        self.assertEqual(otro.get('/api/panel').status_code, 200)
        self.client.force_login(self.kardex)
        self.assertEqual(self.json('patch', f'/api/personal/{aux.pk}', {'activo': False}).json()['persona']['activo'], False)
        self.client.logout()
        self.assertEqual(otro.get('/api/panel').status_code, 401)
        self.assertEqual(self.ingresar('aux@kardex.test', clave).status_code, 400)
        # Reactivada: vuelve con los mismos permisos.
        self.client.force_login(self.kardex)
        self.json('patch', f'/api/personal/{aux.pk}', {'activo': True})
        self.client.logout()
        self.assertEqual(self.ingresar('aux@kardex.test', clave).json()['usuario']['permisos'],
                         ['ver_panel', 'notas', 'claves', 'recepcion', 'comunicar'])

    def test_contrasena_nueva_y_aviso_hasta_que_la_cambie(self):
        self.crear('auxiliar')
        aux = Usuario.objects.get(email='aux@kardex.test')
        self.client.force_login(self.kardex)
        clave = self.client.post(f'/api/personal/{aux.pk}/clave').json()['clave']
        self.client.logout()
        self.ingresar('aux@kardex.test', clave)
        self.assertTrue(self.client.get('/api/panel').json()['claveInicial'])
        r = self.json('post', '/api/cuenta/clave',
                      {'clave_actual': clave, 'password': 'NuevaClave#2027', 'confirmar': 'NuevaClave#2027'})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(self.client.get('/api/panel').json()['claveInicial'])
        self.assertFalse(self.client.get('/api/sesion').json()['usuario']['debeCambiarClave'])


class RecepcionTest(Base):
    """El auxiliar registra el folder que entrega el estudiante y lo revisa con checks."""

    def setUp(self):
        super().setUp()
        self.aux = Usuario.objects.create_user('aux@kardex.test', 'clave-aux-2026', nombre='Ana Auxiliar',
                                               rol='auxiliar', permisos=['recepcion'])
        self.client.force_login(self.aux)

    def registrar(self, **datos):
        base = {'nombre': 'perez quispe juan', 'ci': '1234567', 'expedido': 'LP.', 'ru': '200012345', 'tipo': 'azul'}
        d = {**base, **datos}
        if not d['tipo'].startswith('crema'):
            d.setdefault('requisito', 'licenciatura' if d['tipo'] == 'naranja' else 'ts_directo')
        return self.json('post', '/api/recepciones', d)

    def test_registra_con_la_lista_de_la_guia_y_la_hora(self):
        r = self.registrar()
        self.assertEqual(r.status_code, 201)
        d = r.json()['recepcion']
        self.assertEqual((d['nombre'], d['expedido'], d['tipoNombre']), ('PEREZ QUISPE JUAN', 'LP', 'Técnico Superior'))
        self.assertEqual(len(d['documentos']), Requisito.objects.filter(nivel_id='azul').count())
        self.assertEqual(d['faltan'], d['total'])
        self.assertFalse(d['completo'])
        self.assertEqual(d['registradoPor'], 'Ana Auxiliar')
        self.assertIsNotNone(d['recibido'])

    def test_los_cuatro_tipos_de_folder(self):
        for i, tipo in enumerate(['azul', 'naranja', 'crema_ts', 'crema_lic']):
            d = self.registrar(tipo=tipo, ru=f'20001234{i}').json()['recepcion']
            self.assertEqual(len(d['documentos']), Requisito.objects.filter(nivel_id=tipo).count())
        self.assertEqual(self.registrar(tipo='otro', ru='999999').status_code, 422)

    def test_las_modalidades_no_piden_requisito_y_los_despachos_se_cuentan(self):
        d = self.registrar(tipo='crema_ts').json()['recepcion']
        self.assertIsNone(d['requisito'])
        self.assertEqual(self.registrar(tipo='azul', ru='999999', requisito='').status_code, 422)
        self.json('patch', f'/api/recepciones/{d["id"]}', {'despachado': True})
        r = self.client.get('/api/recepciones?estado=despachado').json()
        self.assertEqual((r['resumen']['despachados'], r['encontrados']), (1, 1))

    def test_revisar_con_checks_hasta_completar(self):
        d = self.registrar().json()['recepcion']
        codigos = [x['codigo'] for x in d['documentos']]
        estados = {c: 'entregado' for c in codigos}
        estados[codigos[0]] = 'no_aplica'
        estados[codigos[1]] = 'falta'
        r = self.json('patch', f'/api/recepciones/{d["id"]}', {'documentos': estados, 'observaciones': 'Falta 1'}).json()['recepcion']
        self.assertEqual((r['faltan'], r['completo'], r['completoDesde']), (1, False, None))
        estados[codigos[1]] = 'entregado'
        r = self.json('patch', f'/api/recepciones/{d["id"]}', {'documentos': estados}).json()['recepcion']
        self.assertTrue(r['completo'])
        self.assertIsNotNone(r['completoDesde'])
        self.assertEqual(r['revisadoPor'], 'Ana Auxiliar')
        self.assertEqual(self.json('patch', f'/api/recepciones/{d["id"]}', {'documentos': {'inventado': 'entregado'}}).status_code, 422)
        self.assertEqual(self.json('patch', f'/api/recepciones/{d["id"]}', {'documentos': {codigos[0]: 'quizas'}}).status_code, 422)

    def test_dos_personas_no_se_borran_los_cambios(self):
        d = self.registrar().json()['recepcion']
        url, codigos = f'/api/recepciones/{d["id"]}', [x['codigo'] for x in d['documentos']]
        r = self.json('patch', url, {'documentos': {codigos[0]: 'entregado'}, 'version': d['version']})
        self.assertEqual((r.status_code, r.json()['recepcion']['version']), (200, d['version'] + 1))
        r = self.json('patch', url, {'documentos': {codigos[0]: 'falta'}, 'version': d['version']})  # abrió antes del cambio
        self.assertEqual(r.status_code, 409)
        self.assertIn('Ana Auxiliar', r.json()['message'])
        self.assertEqual(Recepcion.objects.get().documentos[0]['estado'], 'entregado')

    def test_datos_invalidos_y_repetidos(self):
        r = self.registrar(ci='abc', ru='12x', expedido='XX', nombre='')
        self.assertEqual(r.status_code, 422)
        self.assertEqual(len(r.json()['errores']), 4)
        self.registrar()
        self.assertEqual(self.registrar().status_code, 409)  # mismo R.U. y mismo folder
        self.assertEqual(self.registrar(tipo='naranja').status_code, 201)

    def test_hora_de_recepcion_indicada(self):
        from django.utils.dateparse import parse_datetime
        hace_una_hora = timezone.now() - timedelta(hours=1)
        d = self.registrar(recibido=hace_una_hora.isoformat()).json()['recepcion']
        self.assertLess(abs((parse_datetime(d['recibido']) - hace_una_hora).total_seconds()), 1)
        self.assertEqual(self.registrar(ru='3', recibido=(timezone.now() + timedelta(days=1)).isoformat()).status_code, 422)

    def test_requisito_academico_despacho_y_exportacion(self):
        self.assertEqual(self.registrar(requisito='licenciatura').status_code, 422)  # no corresponde a TS
        self.assertEqual(self.registrar(requisito='').status_code, 422)
        d = self.registrar(requisito='ts_monografia').json()['recepcion']
        self.assertIn('monografía', d['requisitoTexto'])
        r = self.json('patch', f'/api/recepciones/{d["id"]}', {'despachado': True}).json()['recepcion']
        self.assertEqual(r['despachadoPor'], 'Ana Auxiliar')
        self.assertIsNotNone(r['despachado'])
        self.assertEqual(self.json('patch', f'/api/recepciones/{d["id"]}', {'despachado': False}).status_code, 403)
        hoy = timezone.localdate().isoformat()
        todas = self.client.get(f'/api/recepciones?todas=1&desde={hoy}&hasta={hoy}').json()['filas']
        self.assertEqual(len(todas), 1)
        manana = (timezone.localdate() + timedelta(days=1)).isoformat()
        self.assertEqual(self.client.get(f'/api/recepciones?todas=1&desde={manana}').json()['filas'], [])
        self.assertEqual(len(self.client.get('/api/recepciones?todas=1&desde=2026-02-30').json()['filas']), 1)

    def test_la_tecnica_ve_todo_y_solo_ella_borra(self):
        d = self.registrar().json()['recepcion']
        self.assertEqual(self.client.delete(f'/api/recepciones/{d["id"]}').status_code, 403)
        self.client.force_login(self.kardex)
        lista = self.client.get('/api/recepciones?buscar=perez').json()
        self.assertEqual((lista['encontrados'], lista['resumen']['hoy']), (1, 1))
        self.assertEqual(self.client.get('/api/recepciones?estado=completo').json()['encontrados'], 0)
        self.assertEqual(self.client.delete(f'/api/recepciones/{d["id"]}').status_code, 200)
        self.assertFalse(Recepcion.objects.exists())

    def test_sin_permiso_no_entra(self):
        est = self.estudiante()
        self.client.force_login(est)
        self.assertEqual(self.client.get('/api/recepciones').status_code, 403)
        self.aux.permisos = ['ver_panel']
        self.aux.save()
        self.client.force_login(self.aux)
        self.assertEqual(self.registrar().status_code, 403)


class LogoTest(Base):
    PNG = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='

    def test_el_tecnico_cambia_y_restaura_el_logo(self):
        self.assertIsNone(self.client.get('/api/creditos').json()['logo'])
        self.assertEqual(self.client.get('/api/logo-kardex').status_code, 404)
        self.client.force_login(self.kardex)
        r = self.json('put', '/api/personal/logo', {'imagen': self.PNG})
        self.assertEqual(r.status_code, 200)
        version = r.json()['logo']
        self.client.logout()
        self.assertEqual(self.client.get('/api/creditos').json()['logo'], version)
        img = self.client.get(f'/api/logo-kardex?v={version}')
        self.assertEqual((img.status_code, img['Content-Type'], img['X-Content-Type-Options']), (200, 'image/png', 'nosniff'))
        self.assertTrue(img.content.startswith(b'\x89PNG'))
        self.client.force_login(self.kardex)
        r = self.client.delete('/api/personal/logo')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIsNone(r.json()['logo'])
        self.assertFalse(LogoKardex.objects.exists())

    def test_solo_el_tecnico_y_solo_imagenes(self):
        self.assertEqual(self.json('put', '/api/personal/logo', {'imagen': self.PNG}).status_code, 401)
        aux = Usuario.objects.create_user('aux@kardex.test', 'clave-aux-2026', nombre='Aux', rol='auxiliar',
                                          permisos=['recepcion'])
        self.client.force_login(aux)
        self.assertEqual(self.json('put', '/api/personal/logo', {'imagen': self.PNG}).status_code, 403)
        self.client.force_login(self.kardex)
        for mala in ['data:image/svg+xml;base64,PHN2Zz4=', 'data:image/png;base64,aG9sYQ==', 'hola', '',
                     'data:image/png;base64,' + 'A' * 900_000]:
            self.assertEqual(self.json('put', '/api/personal/logo', {'imagen': mala}).status_code, 422)
        self.assertFalse(LogoKardex.objects.exists())


class ConvocatoriasTest(Base):
    PDF = 'data:application/pdf;base64,' + base64.b64encode(b'%PDF-1.4 prueba').decode()

    def datos(self, **extra):
        return {'titulo': 'Titulación 2026', 'archivo': self.PDF, 'portada': LogoTest.PNG, **extra}

    def personal(self, rol):
        return Usuario.objects.create_user(f'{rol}@kardex.test', 'clave-2026-x', nombre=f'Persona {rol}', rol=rol, permisos=[])

    def test_los_cuatro_cargos_publican_y_todos_la_ven(self):
        for u in [self.kardex, *(self.personal(r) for r in ['auxiliar', 'consultor', 'becario'])]:
            self.client.force_login(u)
            r = self.json('post', '/api/convocatorias/publicar', self.datos(titulo=f'De {u.rol}'))
            self.assertEqual(r.status_code, 201, r.content)
        self.client.logout()
        filas = self.client.get('/api/convocatorias').json()['convocatorias']
        self.assertEqual([f['titulo'] for f in filas], ['De becario', 'De consultor', 'De auxiliar', 'De kardex'])
        self.assertFalse(any(f['puedeBorrar'] or f['publicadoPor'] for f in filas))
        a = self.client.get(f'/api/convocatorias/{filas[0]["id"]}/archivo')
        self.assertEqual((a.status_code, a['Content-Type'], a['X-Content-Type-Options']), (200, 'application/pdf', 'nosniff'))
        self.assertTrue(a.content.startswith(b'%PDF-') and a['Content-Disposition'].startswith('inline'))
        p = self.client.get(f'/api/convocatorias/{filas[0]["id"]}/portada')
        self.assertEqual((p.status_code, p['Content-Type']), (200, 'image/png'))
        self.assertEqual(self.client.get('/api/convocatorias/9999/archivo').status_code, 404)

    def test_un_estudiante_o_visitante_no_publica_ni_borra(self):
        c = Convocatoria.objects.create(titulo='x', archivo=b'%PDF-', tipo='application/pdf', portada=b'')
        alumno = self.estudiante()
        for esperado in (401, 403):
            self.assertEqual(self.json('post', '/api/convocatorias/publicar', self.datos()).status_code, esperado)
            self.assertEqual(self.client.delete(f'/api/convocatorias/{c.pk}').status_code, esperado)
            self.client.force_login(alumno)
        self.assertEqual(Convocatoria.objects.count(), 1)

    def test_borra_quien_la_publico_o_el_tecnico(self):
        becario, auxiliar = self.personal('becario'), self.personal('auxiliar')
        self.client.force_login(becario)
        ids = [self.json('post', '/api/convocatorias/publicar', self.datos()).json()['convocatoria']['id'] for _ in range(2)]
        self.client.force_login(auxiliar)
        self.assertEqual(self.client.delete(f'/api/convocatorias/{ids[0]}').status_code, 403)
        self.client.force_login(becario)
        self.assertEqual(self.client.delete(f'/api/convocatorias/{ids[0]}').status_code, 200)
        self.client.force_login(self.kardex)
        self.assertEqual(self.client.delete(f'/api/convocatorias/{ids[1]}').status_code, 200)
        self.assertFalse(Convocatoria.objects.exists())

    def test_valida_archivo_titulo_y_cierre(self):
        self.client.force_login(self.kardex)
        falso = 'data:application/pdf;base64,' + base64.b64encode(b'<script>').decode()
        enorme = 'data:application/pdf;base64,' + base64.b64encode(b'%PDF-' + b'0' * (3 * 1024 * 1024)).decode()
        for mal in [{'titulo': ' '}, {'archivo': falso}, {'archivo': enorme}, {'archivo': 'data:text/html;base64,aG9sYQ=='},
                    {'portada': ''}, {'cierre': '2026-02-31'}]:
            self.assertEqual(self.json('post', '/api/convocatorias/publicar', self.datos(**mal)).status_code, 422, list(mal))
        ayer = (timezone.localdate() - timedelta(days=1)).isoformat()
        r = self.json('post', '/api/convocatorias/publicar', self.datos(cierre=ayer)).json()['convocatoria']
        self.assertEqual((r['cierre'], r['cerrada']), (ayer, True))
        hoy = timezone.localdate().isoformat()
        self.assertFalse(self.json('post', '/api/convocatorias/publicar', self.datos(cierre=hoy)).json()['convocatoria']['cerrada'])
        limite = b'%PDF-' + b'0' * (3 * 1024 * 1024 - 5)  # justo 3 MB: entra
        justo = 'data:application/pdf;base64,' + base64.b64encode(limite).decode()
        self.assertEqual(self.json('post', '/api/convocatorias/publicar', self.datos(archivo=justo)).status_code, 201)


class GestionTest(Base):
    def test_el_pie_muestra_la_gestion_y_solo_el_tecnico_la_cambia(self):
        hoy = timezone.localdate().year
        self.assertEqual(self.client.get('/api/creditos').json()['gestion'], hoy)
        self.assertEqual(self.json('put', '/api/personal/gestion', {'gestion': 2027}).status_code, 401)
        self.client.force_login(self.kardex)
        for mala in ['2027', 1999, 2101, True, 2027.5]:
            self.assertEqual(self.json('put', '/api/personal/gestion', {'gestion': mala}).status_code, 422, mala)
        self.assertEqual(self.json('put', '/api/personal/gestion', {'gestion': 2027}).json()['gestion'], 2027)
        self.assertEqual(self.client.get('/api/creditos').json()['gestion'], 2027)
        self.assertEqual(self.json('put', '/api/personal/gestion', {'gestion': None}).json()['gestion'], hoy)


class ContactoYEtapasTest(Base):
    """Celular al inscribirse, etapas del trámite, código de Registros y Admisiones y avisos."""

    def setUp(self):
        super().setUp()
        self.aux = Usuario.objects.create_user('aux@kardex.test', 'clave-aux-2026', nombre='Ana Auxiliar',
                                               rol='auxiliar', permisos=['recepcion', 'comunicar'])

    def registro(self, **extra):
        d = {'nombre': 'Ana Quispe', 'email': 'ana@example.com', 'password': 'secreta123', 'confirmar': 'secreta123',
             'telefono': '+591 70012345', 'acepta_contacto': True, **extra}
        return self.json('post', '/api/registro', d)

    def test_el_registro_pide_celular_valido_y_aceptar_el_contacto(self):
        r = self.registro()
        self.assertEqual((r.status_code, r.json()['usuario']['telefono']), (201, '70012345'))
        u = Usuario.objects.get(email='ana@example.com')
        self.assertIsNotNone(u.contacto_aceptado)
        for malo in [{'telefono': ''}, {'telefono': '12345'}, {'telefono': '50012345'}, {'acepta_contacto': False}]:
            self.client.logout()
            self.assertEqual(self.registro(email='otra@example.com', **malo).status_code, 422, malo)

    def test_mi_cuenta_cambia_el_celular_y_el_personal_no_lo_usa(self):
        self.registro()
        self.assertEqual(self.json('patch', '/api/cuenta', {'nombre': 'Ana Quispe', 'telefono': '78912345'}).status_code, 200)
        self.assertEqual(self.client.get('/api/cuenta').json()['usuario']['telefono'], '78912345')
        self.assertEqual(self.json('patch', '/api/cuenta', {'nombre': 'Ana Quispe', 'telefono': ''}).status_code, 200)
        self.assertIsNone(Usuario.objects.get(email='ana@example.com').contacto_aceptado)  # quitó el celular
        self.client.force_login(self.aux)
        self.assertEqual(self.json('patch', '/api/cuenta', {'nombre': 'Ana Auxiliar', 'telefono': 'abc'}).status_code, 200)
        self.assertEqual(Usuario.objects.get(pk=self.aux.pk).telefono, '')

    def recibir(self, **extra):
        self.client.force_login(self.aux)
        d = {'nombre': 'perez quispe ana', 'ci': '1234567', 'expedido': 'LP', 'ru': '200012345', 'tipo': 'azul',
             'requisito': 'ts_directo', **extra}
        return self.json('post', '/api/recepciones', d).json()['recepcion']

    def test_las_etapas_el_codigo_y_la_entrega_dejan_historial(self):
        r = self.recibir()
        self.assertEqual((r['etapa'], r['codigo'], len(r['movimientos'])), ('kardex', '', 1))
        url = f'/api/recepciones/{r["id"]}'
        d = self.json('patch', url, {'etapa': 'registros', 'codigo': 'RA-2026/0457', 'nota': 'Se envió hoy'}).json()['recepcion']
        self.assertEqual((d['etapa'], d['codigo'], d['etapaTexto']), ('registros', 'RA-2026/0457', 'En Registros y Admisiones'))
        self.assertEqual((d['movimientos'][0]['nota'], d['movimientos'][0]['nombre']), ('Se envió hoy', 'Ana Auxiliar'))
        self.assertEqual(self.json('patch', url, {'etapa': 'entregado'}).status_code, 422)  # solo con la carta
        self.assertEqual(self.json('patch', url, {'etapa': 'inventada'}).status_code, 422)
        self.assertEqual(self.json('patch', url, {'codigo': '<script>'}).status_code, 422)
        self.assertEqual(self.json('patch', url, {'etapa': 'listo'}).json()['recepcion']['etapa'], 'listo')
        self.assertEqual(self.client.get('/api/recepciones?etapa=listo').json()['encontrados'], 1)
        self.assertEqual(self.client.get('/api/recepciones?etapa=registros').json()['encontrados'], 0)
        d = self.json('patch', url, {'despachado': True}).json()['recepcion']
        self.assertEqual(d['etapa'], 'entregado')
        self.assertEqual(self.json('patch', url, {'etapa': 'kardex'}).status_code, 422)  # ya entregado
        self.assertEqual(len(d['movimientos']), 4)

    def test_salud_responde_sin_ingresar_y_sin_datos(self):
        self.client.logout()
        r = self.client.get('/api/salud')
        self.assertEqual((r.status_code, r.json(), r['Cache-Control']), (200, {'ok': True}, 'no-store'))
        self.assertEqual(self.client.head('/api/salud').status_code, 200)
        self.assertEqual(self.client.post('/api/salud').status_code, 405)

    def test_el_celular_es_opcional_al_recibir_y_se_valida_si_se_escribe(self):
        r = self.recibir()
        self.assertEqual(r['telefono'], '')
        self.assertEqual(self.recibir(ru='200099999', telefono='+591 71234567')['telefono'], '71234567')
        malo = self.json('post', '/api/recepciones', {'nombre': 'otro nombre', 'ci': '7654321', 'expedido': 'LP',
                                                       'ru': '200088888', 'tipo': 'azul', 'requisito': 'ts_directo',
                                                       'telefono': '123'})
        self.assertEqual(malo.status_code, 422)

    def test_panel_de_comunicar_avisos_volvio_y_observaciones(self):
        r = self.recibir(telefono='70012345')
        url = f'/api/recepciones/{r["id"]}'
        ver = lambda filtro: self.client.get(f'/api/comunicar?filtro={filtro}').json()
        self.assertEqual(ver('por_avisar')['filas'], [])  # todavía no hay nada que decirle
        self.json('patch', url, {'etapa': 'registros', 'codigo': 'RA-9'})
        f = ver('por_avisar')['filas']
        self.assertEqual((len(f), f[0]['telefono'], f[0]['comunicoCodigo']), (1, '70012345', False))
        self.assertEqual(self.json('post', url + '/avisos', {'motivo': 'codigo'}).status_code, 422)  # falta el canal
        self.assertEqual(self.json('post', url + '/avisos', {'motivo': 'observacion', 'canal': 'whatsapp'}).status_code, 422)
        self.assertEqual(self.json('post', url + '/avisos', {'motivo': 'codigo', 'canal': 'whatsapp'}).status_code, 201)
        c = ver('avisados')
        self.assertEqual((c['cuentas']['por_avisar'], len(c['filas']), c['filas'][0]['comunicoCodigo']), (0, 1, True))
        self.assertEqual(self.json('post', url + '/avisos', {'motivo': 'observacion', 'nota': 'No contesta'}).status_code, 201)
        self.assertEqual(self.json('post', url + '/avisos', {'motivo': 'volvio'}).status_code, 201)
        v = ver('volvieron')['filas']
        self.assertEqual((len(v), v[0]['volvio'], v[0]['avisos'][1]['nota'], v[0]['avisos'][0]['canal']), (1, True, 'No contesta', 'En persona'))
        self.assertEqual(ver('avisados')['filas'], [])

    def test_el_personal_toma_el_celular_aunque_el_nombre_tenga_un_error_de_tipeo(self):
        r = self.recibir()
        self.client.logout()
        self.registro(nombre='Ana Perex', **{'registro_universitario': '200012345'})  # una sola palabra coincide
        self.assertTrue(self.client.get('/api/mi-tramite').json()['sinVincular'])
        self.client.force_login(self.aux)
        ver = lambda: self.client.get(f'/api/recepciones/{r["id"]}').json()['recepcion']
        # Sin vincular no se usa su celular: podría ser de otra persona que escribió este R.U.
        self.assertEqual((ver()['telefono'], ver()['cuentas'][0]['vinculada']), ('', False))
        self.assertEqual(self.json('post', f'/api/panel/estudiantes/{ver()["cuentas"][0]["id"]}/vincular', {'vinculada': True}).status_code, 200)
        self.assertEqual((ver()['telefono'], ver()['cuentas'][0]['vinculadaPor']), ('70012345', 'Ana Auxiliar'))

    def test_el_estudiante_ve_etapa_y_codigo_y_el_personal_registra_avisos(self):
        r = self.recibir()
        self.json('patch', f'/api/recepciones/{r["id"]}', {'etapa': 'registros', 'codigo': 'RA-1'})
        self.client.logout()
        self.registro(nombre='Ana Perez Quispe', **{'registro_universitario': '200012345'})
        self.vincular(Usuario.objects.get(email='ana@example.com'))
        t = self.client.get('/api/mi-tramite').json()
        e = t['recepciones'][0]
        self.assertEqual((e['tipo'], e['etapa'], e['codigo'], len(e['movimientos'])), ('azul', 'registros', 'RA-1', 2))
        self.assertNotIn('nombre', e['movimientos'][0])  # el estudiante no ve quién del personal lo cambió
        # El personal toma el celular de la cuenta del estudiante y deja constancia del aviso.
        self.client.force_login(self.aux)
        d = self.client.get(f'/api/recepciones/{r["id"]}').json()['recepcion']
        self.assertEqual(d['telefono'], '70012345')
        a = self.json('post', f'/api/recepciones/{r["id"]}/avisos', {'canal': 'whatsapp', 'motivo': 'codigo'})
        self.assertEqual(a.status_code, 201)
        self.assertEqual(a.json()['recepcion']['avisos'][0]['nombre'], 'Ana Auxiliar')
        self.assertEqual(self.json('post', f'/api/recepciones/{r["id"]}/avisos', {'canal': 'paloma', 'motivo': 'codigo'}).status_code, 422)
        self.client.force_login(self.estudiante())
        self.assertEqual(self.json('post', f'/api/recepciones/{r["id"]}/avisos', {'canal': 'whatsapp', 'motivo': 'codigo'}).status_code, 403)


class AccesoSeparadoTest(Base):
    """Personal con usuario y contraseña (pantalla aparte); estudiantes por su lado."""

    def entrar(self, usuario, clave, ambito):
        return self.json('post', '/api/sesion', {'email': usuario, 'password': clave, 'ambito': ambito})

    def test_el_personal_ingresa_con_un_usuario_sin_correo(self):
        self.client.force_login(self.kardex)
        r = self.json('post', '/api/personal', {'nombre': 'Marina Gonzales', 'email': 'Marina.Gonzales', 'rol': 'consultor'})
        self.assertEqual((r.status_code, r.json()['persona']['email']), (201, 'marina.gonzales'))
        clave = r.json()['clave']
        self.client.logout()
        self.assertEqual(self.entrar('marina.gonzales', clave, 'personal').status_code, 200)
        for malo in ['ab', 'con espacio', 'Ñandu', '-mal', 'a' * 61]:
            self.client.force_login(self.kardex)
            self.assertEqual(self.json('post', '/api/personal', {'nombre': 'Otra Persona', 'email': malo, 'rol': 'auxiliar'}).status_code, 422, malo)

    def test_cada_cuenta_entra_por_su_pantalla(self):
        self.client.force_login(self.kardex)
        r = self.json('post', '/api/personal', {'nombre': 'Beca Rio', 'email': 'beca.rio', 'rol': 'becario'})
        clave = r.json()['clave']
        self.client.logout()
        Usuario.objects.create_user('beca@gmail.com', 'clave-larga-2026', nombre='Beca Rio', registro_universitario='200012345')
        # El personal por la pantalla de estudiantes: se le indica la correcta.
        r = self.entrar('beca.rio', clave, 'estudiante')
        self.assertEqual(r.status_code, 400)
        self.assertIn('Personal de Kardex', r.json()['message'])
        self.assertNotIn('_auth_user_id', self.client.session)
        # Un estudiante por la pantalla del personal: error genérico.
        r = self.entrar('beca@gmail.com', 'clave-larga-2026', 'personal')
        self.assertEqual((r.status_code, r.json()['message']), (400, 'Usuario o contraseña incorrectos.'))
        # Cada una por la suya: dos cuentas distintas de la misma persona.
        self.assertEqual(self.entrar('beca.rio', clave, 'personal').json()['usuario']['rol'], 'becario')
        self.client.logout()
        self.assertEqual(self.entrar('beca@gmail.com', 'clave-larga-2026', 'estudiante').json()['usuario']['rol'], 'estudiante')

    @override_settings(GOOGLE_CLIENT_ID='cliente.apps.googleusercontent.com')
    def test_un_correo_del_personal_no_se_usa_para_google(self):
        Usuario.objects.create_user('beca@gmail.com', 'clave-larga-2026', nombre='Beca', rol='becario')
        datos = {'sub': 'g-9', 'email': 'beca@gmail.com', 'email_verified': True, 'name': 'Beca'}
        with patch('folder.google.verificar', return_value=datos):
            r = self.json('post', '/api/sesion/google', {'credential': 'x'})
        self.assertEqual(r.status_code, 409)
        self.assertIn('personal de Kardex', r.json()['message'])


class GoogleTest(Base):
    """Ingreso con Google: se reemplaza la verificación para no llamar a Google."""

    def verificado(self, **datos):
        base = {'sub': 'g-123', 'email': 'ana@gmail.com', 'email_verified': True, 'name': 'Ana Quispe Mamani'}
        return patch('folder.google.verificar', return_value={**base, **datos})

    def entrar(self, **extra):
        return self.json('post', '/api/sesion/google', {'credential': 'x', **extra})

    @override_settings(GOOGLE_CLIENT_ID='cliente.apps.googleusercontent.com')
    def test_crea_la_cuenta_de_estudiante_y_la_siguiente_vez_ingresa(self):
        with self.verificado():
            r = self.entrar(ru='200012345')
        self.assertEqual(r.status_code, 201)
        u = r.json()['usuario']
        self.assertEqual((u['rol'], u['registroUniversitario'], u['nombre']), ('estudiante', '200012345', 'Ana Quispe Mamani'))
        self.assertFalse(Usuario.objects.get(email='ana@gmail.com').has_usable_password())
        self.assertEqual(self.client.get('/api/sesion').json()['usuario']['email'], 'ana@gmail.com')
        self.client.logout()
        with self.verificado():
            self.assertEqual(self.entrar().status_code, 200)
        self.assertEqual(Usuario.objects.filter(google_sub='g-123').count(), 1)

    @override_settings(GOOGLE_CLIENT_ID='cliente.apps.googleusercontent.com')
    def test_rechaza_comprobantes_malos_correos_sin_verificar_y_cuentas_existentes(self):
        with patch('folder.google.verificar', side_effect=ValueError('mal')):
            self.assertEqual(self.entrar().status_code, 400)
        with self.verificado(email_verified=False):
            self.assertEqual(self.entrar().status_code, 400)
        Usuario.objects.create_user('ana@gmail.com', 'clave-larga-2026', nombre='Otra Ana')
        with self.verificado():
            r = self.entrar()
        self.assertEqual(r.status_code, 409)  # no se une sola a una cuenta con contraseña
        self.assertFalse(Usuario.objects.filter(google_sub='g-123').exists())
        self.assertNotIn('_auth_user_id', self.client.session)

    @override_settings(GOOGLE_CLIENT_ID='cliente.apps.googleusercontent.com')
    def test_el_personal_no_ingresa_con_google(self):
        Usuario.objects.filter(pk=self.kardex.pk).update(google_sub='g-123')
        with self.verificado():
            self.assertEqual(self.entrar().status_code, 403)

    def test_sin_id_de_cliente_no_hay_google(self):
        self.assertIsNone(self.client.get('/api/sesion').json()['googleClientId'])
        self.assertEqual(self.entrar().status_code, 404)
        with override_settings(GOOGLE_CLIENT_ID='cliente.apps.googleusercontent.com'):
            self.assertEqual(self.client.get('/api/sesion').json()['googleClientId'], 'cliente.apps.googleusercontent.com')


class MiTramiteTest(Base):
    """El estudiante ve lo que Kardex registró de su folder (lo actualiza el personal)."""

    def crear(self, nombre='PEREZ QUISPE JUAN', ru='200012345', tipo='azul'):
        return Recepcion.objects.create(
            nombre=nombre, ci='1234567', expedido='LP', ru=ru, tipo=tipo, recibido=timezone.now(), registrado_nombre='Aux',
            documentos=[{'codigo': 'a', 'titulo': 'Carta', 'estado': 'entregado'}, {'codigo': 'b', 'titulo': 'Foto', 'estado': 'falta'}])

    def estudiante_con(self, nombre, ru):
        u = Usuario.objects.create_user('est@x.com', 'clave-larga-2026', nombre=nombre, registro_universitario=ru)
        self.client.force_login(self.vincular(u))
        return u

    def test_ve_su_recepcion_y_se_actualiza_con_lo_que_hace_el_personal(self):
        r = self.crear()
        self.estudiante_con('Juan Perez Quispe', 'R.U. 200012345')
        d = self.client.get('/api/mi-tramite').json()['recepciones']
        self.assertEqual((len(d), d[0]['faltan'], d[0]['despachado']), (1, 1, None))
        r.documentos[1]['estado'] = 'entregado'
        r.despachado = timezone.now()
        r.save()
        d = self.client.get('/api/mi-tramite').json()['recepciones'][0]
        self.assertEqual((d['faltan'], d['completo']), (0, True))
        self.assertIsNotNone(d['despachado'])

    def test_no_ve_la_recepcion_de_otra_persona(self):
        self.crear()
        self.estudiante_con('Maria Lopez Rojas', '200012345')  # mismo R.U., otro nombre
        self.assertEqual(self.client.get('/api/mi-tramite').json()['recepciones'], [])

    def test_escribir_el_ru_y_el_nombre_de_otro_no_muestra_nada(self):
        """Cualquiera puede registrarse con datos ajenos: hasta que Kardex vea el carnet no hay trámite ni mensajes."""
        self.crear()
        c = Comunicado.objects.create(ru='200012345', ci='1', nombre='PEREZ QUISPE JUAN', motivo='libre', mensaje='Privado',
                                      en_pagina=True, enviado_nombre='Aux')
        intruso = self.estudiante('intruso@x.com', nombre='Juan Perez Quispe', registro_universitario='200012345')
        self.client.force_login(intruso)
        self.assertEqual(self.client.get('/api/mi-tramite').json(),
                         {'sinRu': False, 'sinVincular': True, 'recepciones': [], 'comunicados': []})
        self.assertEqual(self.client.post(f'/api/comunicados/{c.pk}/leido').status_code, 404)

    def test_si_cambia_su_ru_se_vuelve_a_comprobar(self):
        self.crear(ru='200099999')
        self.estudiante_con('Juan Perez Quispe', '200012345')
        self.json('patch', '/api/cuenta', {'nombre': 'Juan Perez Quispe', 'registro_universitario': '200099999'})
        self.assertTrue(self.client.get('/api/mi-tramite').json()['sinVincular'])

    def test_vincular_pide_permiso_y_es_una_sola_cuenta_por_ru(self):
        a = self.estudiante('a@x.com', nombre='Juan Perez', registro_universitario='200012345')
        b = self.estudiante('b@x.com', nombre='Juan Perez', registro_universitario='R.U. 200012345')
        url = lambda u: f'/api/panel/estudiantes/{u.pk}/vincular'
        beca = Usuario.objects.create_user('beca', 'clave-beca-2026', nombre='Beca', rol='becario', permisos=['comunicar'])
        for quien, estado in ((a, 403), (beca, 403), (self.kardex, 200)):
            self.client.force_login(quien)
            self.assertEqual(self.json('post', url(a), {'vinculada': True}).status_code, estado)
        self.json('post', url(b), {'vinculada': True})
        a.refresh_from_db(), b.refresh_from_db()
        self.assertEqual((a.esta_vinculada, b.esta_vinculada), (False, True))
        self.assertIn('vio su carnet', b.seguimientos.first().detalle)
        self.json('post', url(b), {'vinculada': False})
        b.refresh_from_db()
        self.assertFalse(b.esta_vinculada)
        sin_ru = self.estudiante('c@x.com')
        self.assertEqual(self.json('post', url(sin_ru), {'vinculada': True}).status_code, 422)
        self.assertEqual(self.json('post', url(a), {'vinculada': 'si'}).status_code, 422)

    def test_sin_ru_lo_avisa_y_pide_sesion(self):
        self.estudiante_con('Juan Perez Quispe', '')
        self.assertTrue(self.client.get('/api/mi-tramite').json()['sinRu'])
        self.client.logout()
        self.assertEqual(self.client.get('/api/mi-tramite').status_code, 401)


class InscritosTest(Base):
    FILAS = [
        {'ci': '1234567', 'ru': '200012345', 'nombre': 'perez quispe juan', 'materias': 'TGR-956', 'gestion': 'II 2026'},
        {'ci': '7654321', 'ru': '200054321', 'nombre': 'mamani rojas ana'},
        {'ci': 'abc', 'ru': '1', 'nombre': 'x'},  # inválida: se omite
    ]

    def test_el_tecnico_carga_y_el_auxiliar_busca_por_ci(self):
        aux = Usuario.objects.create_user('aux@kardex.test', 'clave-aux-2026', nombre='Ana Auxiliar',
                                          rol='auxiliar', permisos=['recepcion'])
        self.client.force_login(aux)
        self.assertEqual(self.json('post', '/api/personal/inscritos', {'filas': self.FILAS}).status_code, 403)
        self.client.force_login(self.kardex)
        r = self.json('post', '/api/personal/inscritos', {'archivo': 'lista.xlsx', 'filas': self.FILAS})
        self.assertEqual((r.status_code, r.json()['total'], r.json()['omitidas']), (200, 2, 1))
        self.client.force_login(aux)
        self.assertEqual(self.client.get('/api/inscritos').json()['total'], 2)
        nombres = lambda q: [x['nombre'] for x in self.client.get('/api/inscritos/buscar', {'q': q}).json()['inscritos']]
        for q in ['1234567', '2000123', 'juan perez', 'QUISPE']:
            self.assertEqual(nombres(q), ['PEREZ QUISPE JUAN'], q)
        self.assertEqual((nombres('99999'), nombres('12')), ([], []))  # sin coincidencias o muy corto
        becario = Usuario.objects.create_user('beca@kardex.test', 'clave-beca-2026', nombre='Beca', rol='becario',
                                              permisos=['informes'])
        self.client.force_login(becario)
        self.assertEqual(nombres('mamani'), ['MAMANI ROJAS ANA'])
        self.client.force_login(self.kardex)
        self.json('post', '/api/personal/inscritos', {'filas': self.FILAS[:1]})  # reemplaza
        self.assertEqual(Inscrito.objects.count(), 1)
        self.assertEqual(self.client.delete('/api/personal/inscritos').json()['total'], 0)

    def test_sin_permiso_no_se_busca(self):
        self.client.force_login(self.estudiante())
        self.assertEqual(self.client.get('/api/inscritos/buscar?q=1234567').status_code, 403)
        self.client.force_login(self.kardex)
        self.assertEqual(self.json('post', '/api/personal/inscritos', {'filas': []}).status_code, 422)


class ComunicadosTest(Base):
    """Pestaña "Comunicar": estudiantes del Excel, mensaje en su página y por WhatsApp."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.kardex)
        self.cargar()
        self.beca = Usuario.objects.create_user('beca@kardex.test', 'clave-beca-2026', nombre='Beto Becario',
                                                rol='becario', permisos=['comunicar'])
        self.client.force_login(self.beca)

    def cargar(self, celular='+591 700-12345'):
        return self.json('post', '/api/personal/inscritos', {'filas': [
            {'ci': '1234567', 'ru': '200012345', 'nombre': 'perez quispe juan', 'telefono': celular},
            {'ci': '7654321', 'ru': '200054321', 'nombre': 'mamani rojas ana', 'telefono': 'no tiene'}]})

    def ver(self, **q):
        return self.client.get('/api/comunicados', q).json()

    def enviar(self, **extra):
        return self.json('post', '/api/comunicados/enviar', {
            'ci': '1234567', 'motivo': 'libre', 'mensaje': 'Hola', 'enPagina': True, **extra})

    def test_la_lista_sale_del_excel_con_su_celular(self):
        d = self.ver()
        self.assertEqual([(f['nombre'], f['telefono']) for f in d['filas']],
                         [('MAMANI ROJAS ANA', ''), ('PEREZ QUISPE JUAN', '70012345')])
        for q in ['1234567', '200012345', 'juan perez']:
            self.assertEqual([f['ci'] for f in self.ver(buscar=q)['filas']], ['1234567'], q)

    def test_el_estudiante_lee_su_mensaje_y_el_personal_lo_ve_leido(self):
        self.assertEqual(self.enviar(mensaje='Traiga su fotocopia').status_code, 201)
        self.assertEqual(self.ver()['cuentas'], {'todos': 2, 'comunicados': 1, 'sin_comunicar': 1})
        self.assertEqual([f['ci'] for f in self.ver(filtro='sin_comunicar')['filas']], ['7654321'])
        pk = Comunicado.objects.get().pk
        otro = self.vincular(self.estudiante(nombre='Maria Lopez', registro_universitario='200012345'))  # mismo R.U., otro nombre
        self.client.force_login(otro)
        self.assertEqual(self.client.get('/api/mi-tramite').json()['comunicados'], [])
        self.assertEqual(self.client.post(f'/api/comunicados/{pk}/leido').status_code, 404)
        juan = self.estudiante('juan@x.com', nombre='Juan Perez', registro_universitario='200012345')
        self.client.force_login(self.beca)
        f = self.ver(filtro='comunicados')['filas'][0]
        self.assertEqual((f['tieneCuenta'], f['cuentaSinVincular']), (False, True))
        self.client.force_login(self.vincular(juan))
        m = self.client.get('/api/mi-tramite').json()['comunicados']
        self.assertEqual((len(m), m[0]['mensaje'], m[0]['leido']), (1, 'Traiga su fotocopia', False))
        self.assertNotIn('nombre', m[0])  # no ve quién del personal lo escribió
        self.assertEqual(self.client.post(f'/api/comunicados/{pk}/leido').status_code, 200)
        self.client.force_login(self.beca)
        f = self.ver(filtro='comunicados')['filas'][0]
        self.assertTrue(f['tieneCuenta'])
        self.assertIsNotNone(f['comunicados'][0]['leido'])

    def test_solo_whatsapp_no_sale_en_la_pagina_y_guarda_el_celular(self):
        r = self.enviar(ci='7654321', enPagina=False, porWhatsapp=True)
        self.assertEqual(r.status_code, 422)  # no tiene celular
        r = self.enviar(ci='7654321', enPagina=False, porWhatsapp=True, telefono='71111111')
        self.assertEqual(r.json()['fila']['telefono'], '71111111')
        self.client.force_login(self.estudiante(nombre='Ana Mamani Rojas', registro_universitario='200054321'))
        self.assertEqual(self.client.get('/api/mi-tramite').json()['comunicados'], [])
        # Otra carga del Excel no borra el celular anotado ni los mensajes.
        self.client.force_login(self.kardex)
        self.cargar(celular='')
        self.assertEqual({f['telefono'] for f in self.ver()['filas']}, {'70012345', '71111111'})
        self.assertEqual(self.ver()['cuentas']['comunicados'], 1)

    def test_avisar_el_codigo_cuenta_en_los_folders_en_tramite(self):
        r = Recepcion.objects.create(
            nombre='PEREZ QUISPE JUAN', ci='1234567', expedido='LP', ru='200012345', tipo='azul', recibido=timezone.now(),
            registrado_nombre='Aux', etapa='registros', codigo_seguimiento='RA-1',
            documentos=[{'codigo': 'b', 'titulo': 'Foto', 'estado': 'falta'}])
        f = self.ver(buscar='juan')['filas'][0]['folder']
        self.assertEqual((f['id'], f['codigo'], f['faltan']), (r.pk, 'RA-1', ['Foto']))
        self.assertEqual(self.client.get('/api/comunicar').json()['cuentas']['por_avisar'], 1)
        self.enviar(motivo='codigo')
        self.assertEqual(self.client.get('/api/comunicar').json()['cuentas']['por_avisar'], 0)
        # Sin permiso de recepción puede anotar el aviso, pero no recibe el detalle del folder.
        a = self.json('post', f'/api/recepciones/{r.pk}/avisos', {'motivo': 'volvio'})
        self.assertEqual((a.status_code, a.json()), (201, {'ok': True}))
        self.assertEqual(self.client.get(f'/api/recepciones/{r.pk}').status_code, 403)

    def test_valida_y_pide_permiso(self):
        for malo in [{'ci': '999'}, {'motivo': 'x'}, {'mensaje': '  '}, {'mensaje': 'a' * 1501}, {'enPagina': False}]:
            self.assertIn(self.enviar(**malo).status_code, (404, 422), malo)
        self.beca.permisos = ['informes']
        self.beca.save()
        self.assertEqual((self.client.get('/api/comunicados').status_code, self.enviar().status_code), (403, 403))
        self.client.force_login(self.estudiante())
        self.assertEqual((self.client.get('/api/comunicados').status_code, self.enviar().status_code), (403, 403))


class AbusosTest(Base):
    """Correcciones de la revisión de seguridad del 22/12/2026."""

    def entrar(self, cliente, clave='kardex2026', **extra):
        return cliente.post('/api/sesion', json.dumps({'email': 'kardex@mifolder.test', 'password': clave, 'ambito': 'personal'}),
                            content_type='application/json', **extra)

    def test_no_se_puede_dejar_fuera_al_tecnico_en_su_equipo(self):
        suyo = Client()
        self.assertEqual(self.entrar(suyo).status_code, 200)
        suyo.delete('/api/sesion')
        for i in range(30):
            self.entrar(Client(), 'mala', REMOTE_ADDR=f'203.0.113.{i // 5}')
        self.assertEqual(self.entrar(Client(), REMOTE_ADDR='198.51.100.7').status_code, 429)  # equipo desconocido
        self.assertEqual(self.entrar(suyo, REMOTE_ADDR='203.0.113.0').status_code, 200)  # el suyo, aun con la misma IP
        for _ in range(15):
            self.entrar(suyo, 'mala')
        self.assertEqual(self.entrar(suyo).status_code, 429)  # ese equipo también tiene su límite

    def test_la_cookie_del_equipo_no_sirve_para_otra_cuenta_ni_cambiada(self):
        ajeno = Client()
        self.estudiante('ana@x.com')
        self.json('post', '/api/sesion', {'email': 'ana@x.com', 'password': 'secreta123'}, cliente=ajeno)
        ajeno.delete('/api/sesion')
        self.assertTrue(ajeno.cookies['equipo']['httponly'])
        for _ in range(5):
            self.entrar(ajeno, 'mala')
        self.assertEqual(self.entrar(ajeno).status_code, 429)
        ajeno.cookies['equipo'] = ajeno.cookies['equipo'].value[:-2] + 'xx'
        self.assertEqual(self.entrar(ajeno).status_code, 429)

    def test_muchas_visitas_no_borran_los_contadores(self):
        for _ in range(5):
            self.ingresar('kardex@mifolder.test', 'mala')
        for i in range(2000):
            caches['intentos'].add(f'api:otra:{i}', 0, 60)
        self.assertEqual(self.ingresar('kardex@mifolder.test', 'mala').status_code, 429)

    @override_settings(PROXY_CLAVE='clave-del-worker')
    def test_solo_se_entra_por_la_pagina_y_la_ip_la_dice_el_worker(self):
        self.assertEqual(self.client.get('/api/catalogo').status_code, 403)
        self.assertEqual(self.client.get('/api/catalogo', HTTP_X_PROXY_CLAVE='otra').status_code, 403)
        self.assertEqual(self.client.get('/api/catalogo', HTTP_X_PROXY_CLAVE='clave-del-worker').status_code, 200)
        self.assertEqual((self.client.get('/api/salud').status_code, self.client.get('/').status_code), (200, 200))
        pedido = RequestFactory().get('/', HTTP_X_FORWARDED_FOR='1.2.3.4, 9.9.9.9', HTTP_X_VISITANTE_IP='8.8.8.8')
        self.assertEqual(ip_de(pedido), '8.8.8.8')

    def test_el_avance_solo_guarda_lo_que_usa_la_pagina(self):
        self.client.force_login(self.estudiante())
        base = {'level': 'azul', 'progress': {}, 'excluded': {}, 'dates': {}}
        compra = {'quantity': 70, 'cost': 210, 'total': 220, 'lines': 21, 'plans': [3, 4], 'basura': 'x'}
        r = self.json('put', '/api/avance', {**base, 'workflow': {
            'azul': {'screened': True, 'delivered': 'si', 'otro': 'A' * 1000, 'purchase': compra}, 'naranja': {'purchase': None}}})
        self.assertEqual(r.status_code, 200)
        del compra['basura']
        self.assertEqual(Avance.objects.get().tramite, {
            'azul': {'screened': True, 'delivered': False, 'returned': False, 'purchase': compra},
            'naranja': {'screened': False, 'delivered': False, 'returned': False, 'purchase': None}})
        r = self.json('put', '/api/avance', {**base, 'workflow': {'azul': {'x': 'A' * 200_000}}})
        self.assertEqual(r.status_code, 413)

    def test_las_cuentas_nuevas_por_conexion_tienen_limite(self):
        def crear(i):
            return self.json('post', '/api/registro', {
                'nombre': 'Ana Quispe', 'email': f'n{i}@x.com', 'password': 'secreta123', 'confirmar': 'secreta123',
                'telefono': '70012345', 'acepta_contacto': True}, cliente=Client()).status_code
        with patch('folder.api.cuentas.MAX_REGISTROS_HORA', 3):
            self.assertEqual([crear(i) for i in range(5)], [201, 201, 201, 429, 429])


class DireccionesTest(Base):
    def test_la_raiz_confirma_que_el_backend_esta_vivo(self):
        self.assertEqual(self.client.get('/').json()['estado'], 'ok')
        self.assertEqual(self.client.get('/folder/azul').status_code, 404)  # la página vive en el frontend

    def test_la_api_no_deja_cargar_nada_en_el_navegador(self):
        r = self.client.get('/api/catalogo')
        self.assertIn("default-src 'none'", r['Content-Security-Policy'])
        self.assertEqual(r['X-Frame-Options'], 'DENY')

    def test_api_inexistente_responde_json(self):
        r = self.client.get('/api/no-existe')
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()['message'], 'Esa dirección no existe.')
