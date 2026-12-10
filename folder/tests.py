"""Pruebas automáticas de la API. Se corren con:  python manage.py test"""
import json
import os
from datetime import timedelta

from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, RequestFactory, TestCase, override_settings
from django.utils import timezone

from .models import Avance, CambioGuia, Carta, Nivel, Requisito, Seguimiento, Usuario
from .permisos import ip_de


class Base(TestCase):
    def setUp(self):
        cache.clear()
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
        return self.json('post', '/api/sesion', {'email': email, 'password': clave})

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

    def test_cada_cambio_de_la_guia_queda_en_el_historial(self):
        lista = self.client.get('/api/catalogo').json()['catalog']['crema_ts']
        nuevo = {**lista[0], 'id': 'nuevo_req', 'title': 'Requisito nuevo'}
        lista[1]['title'] = 'Título corregido'
        self.client.force_login(self.kardex)
        self.guardar_folder('crema_ts', [lista[1], lista[0], nuevo])  # editó, cambió el orden, agregó, quitó
        self.guardar_folder('crema_ts', [lista[1], lista[0], nuevo])  # sin cambios: no se anota
        self.assertEqual(CambioGuia.objects.count(), 1)
        cambio = self.client.get('/api/panel').json()['cambiosGuia'][0]
        self.assertEqual((cambio['nombre'], cambio['version']), ('Personal de Kardex', 2))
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
                                                'password': 'secreta123', 'confirmar': 'secreta123'})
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
                                            'password': 'secreta123', 'confirmar': 'secreta123'})
        self.assertEqual(Usuario.objects.get(email='x@example.com').rol, 'estudiante')

    def test_registro_valida_clave_y_correo_repetido(self):
        malo = {'nombre': 'A', 'email': 'a@x.com', 'password': 'corta', 'confirmar': 'corta'}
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
            self.client.post('/api/sesion', json.dumps({'email': 'kardex@mifolder.test', 'password': 'mala'}),
                             content_type='application/json', **atacante)
        r = self.client.post('/api/sesion', json.dumps({'email': 'kardex@mifolder.test', 'password': 'kardex2026'}),
                             content_type='application/json', HTTP_X_FORWARDED_FOR='198.51.100.7')
        self.assertEqual(r.status_code, 200)

    def test_tope_de_intentos_por_correo_desde_muchas_ip(self):
        with override_settings(PROXIES_CONFIABLES=1):
            for i in range(30):
                self.client.post('/api/sesion', json.dumps({'email': 'kardex@mifolder.test', 'password': 'mala'}),
                                 content_type='application/json', HTTP_X_FORWARDED_FOR=f'203.0.113.{i}')
            r = self.client.post('/api/sesion', json.dumps({'email': 'kardex@mifolder.test', 'password': 'kardex2026'}),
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
        r = self.json('post', '/api/sesion', {'email': 'kardex@mifolder.test', 'password': 'kardex2026'},
                      cliente=cliente)
        self.assertEqual(r.status_code, 403)
        self.assertIn('Recarga la página', r.json()['message'])
        token = cliente.get('/api/sesion').cookies['csrftoken'].value
        r = cliente.post('/api/sesion', json.dumps({'email': 'kardex@mifolder.test', 'password': 'kardex2026'}),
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
        self.assertEqual(self.ingresar('ana@x.com', clave).status_code, 200)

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
