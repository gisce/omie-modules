# -*- coding: utf-8 -*-
"""PORAS preventivo: comparacion exacta de ultima curva y omision segura.

Pruebas offline en Python 2.7 y 3.x, sin ERP ni servicios OMIE reales.
"""
from __future__ import absolute_import
import copy
import importlib
import os
import sys
import types
import unittest

from test_siom_control_ejecucion import FakeFields, FakeOsV

APP = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'giscedata_omie_api'))


def mensaje(valor, precio=50.0, agente='AG-1', unidad='U-1',
            mercado='MD', sesion=None, sentido='C', condicion='N'):
    validez = {'TipoMercado': mercado, 'Sesion': {'fecha': '2026-12-15'},
               'IndDefecto': condicion, 'TipoCasacion': 1}
    if mercado == 'MI':
        validez['Sesion']['num'] = sesion
    return {
        'IdMensaje': 'variable', 'VerMensaje': 1, 'FechaMensaje': '2026-12-14T12:00:00',
        'IdRemitente': agente,
        'Oferta': {
            'IdOferta': 'OF-distinto', 'NumOferta': 1,
            'IdUnidad': {'v': unidad, 'codMin': '', 'area': '1', 'tipo': 'UO'},
            'Validez': validez, 'ClaseOferta': sentido,
            'Comentario': 'texto distinto', 'UniPotencia': 'MW',
            'UniMonetaria': 'EURO', 'UniPrecio': 'EURO/MWh',
            'Detalle': {'Dia': '2026-12-15', 'Resolucion': 'PT15M', 'Blq': [
                {'num': 1, 'Per': '1', 'Ctn': valor, 'Prc': precio},
                {'num': 1, 'Per': '2', 'Ctn': 12., 'Prc': precio},
            ]},
        }
    }


class FakeCursor(object):
    def __init__(self):
        self.sql = []
    def execute(self, query, params=()):
        self.sql.append((query, params))


class FakeOferta(object):
    def __init__(self, propuestas, previas=None):
        self.propuestas = propuestas
        self.previas = previas if previas is not None else {}
        self.writes = []
    def mensaje_oferta_md_dicc(self, cr, uid, oid, context=None):
        return copy.deepcopy(self.propuestas.get(oid, self.previas.get(oid)['mensaje']
                             if oid in self.previas else None))
    mensaje_oferta_mi_dicc = mensaje_oferta_md_dicc
    def search(self, cr, uid, domain, context=None):
        filt = dict((item[0], item[2]) for item in domain)
        encontrados = []
        for oid, row in self.previas.items():
            m = row['mensaje']
            b = m['Oferta']
            sesion = b['Validez']['Sesion']
            attrs = {'tipo_mercado': b['Validez']['TipoMercado'],
                     'id_remitente': m['IdRemitente'],
                     'fecha_sesion': sesion['fecha'],
                     'id_unidad': b['IdUnidad']['v'],
                     'num_sesion': sesion.get('num'),
                     'clase_oferta': b['ClaseOferta'],
                     'state': row['state'], 'valida': row['valida'],
                     'sustituida': row['sustituida']}
            if all(attrs.get(k) == v for k, v in filt.items()):
                encontrados.append(oid)
        return encontrados
    def read(self, cr, uid, ids, fields, context=None):
        if not isinstance(ids, (list, tuple)):
            ids = [ids]
        return [{'id': oid, 'ver_mensaje': self.previas[oid]['version']}
                for oid in ids]
    def write(self, cr, uid, ids, vals, context=None):
        self.writes.append((list(ids), dict(vals)))
        for oid in ids:
            if oid in self.previas:
                self.previas[oid].update(dict(
                    (key, val) for key, val in vals.items()
                    if key in ('valida', 'sustituida', 'state')))
        return True


class FakeServicio(object):
    def __init__(self):
        self.calls = 0
        self.prechecks = 0
        self.precheck_error = None
    def comprobar_ausencia_pendientes(self, cr, permitir_local=False):
        self.prechecks += 1
        if self.precheck_error is not None:
            raise self.precheck_error
        return True
    def ultimos_identificadores(self, *args):
        return (None, None)
    def ejecutar_servicio(self, cr, uid, servicio, llamada, **kw):
        self.calls += 1
        return llamada()


class PORASTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.originals = {}
        for key in ('osv', 'omie', 'zeep', 'giscedata_omie_api',
                    'tools', 'tools.translate',
                    'giscedata_omie_api.siom_poras',
                    'giscedata_omie_api.siom_automatismos',
                    'giscedata_omie_api.giscedata_omie_siom_service_execution',
                    'giscedata_omie_api.giscedata_omie_oferta',
                    'giscedata_omie_api.utils'):
            cls.originals[key] = sys.modules.get(key)
        osv = types.ModuleType('osv')
        osv.osv = type('OSV', (), {'osv': FakeOsV, 'except_osv': ValueError})
        osv.fields = FakeFields()
        sys.modules['osv'] = osv
        omie = types.ModuleType('omie')
        class ClientOMIE(object):
            def ServicioAltaOfertasMD(self, MensajeOfertasMD):
                return {'Respuesta': [], 'ResumenOfertas': {'NumOfertasCorrectas': {'v': 1}}}
            def ServicioAltaOfertasMI(self, MensajeOfertasMI):
                return self.ServicioAltaOfertasMD(MensajeOfertasMI)
        omie.ClientOMIE = ClientOMIE
        sys.modules['omie'] = omie
        zeep = types.ModuleType('zeep')
        zeep.helpers = type('Helpers', (), {'serialize_object': staticmethod(lambda obj: obj)})
        sys.modules['zeep'] = zeep
        tools = types.ModuleType('tools')
        tools.__path__ = []
        translate = types.ModuleType('tools.translate')
        translate._ = lambda x: x
        sys.modules['tools'] = tools
        sys.modules['tools.translate'] = translate
        pkg = types.ModuleType('giscedata_omie_api')
        pkg.__path__ = [APP]
        sys.modules['giscedata_omie_api'] = pkg
        cls.poras = importlib.import_module('giscedata_omie_api.siom_poras')
        cls.auto = importlib.import_module('giscedata_omie_api.siom_automatismos')
        cls.siom = importlib.import_module('giscedata_omie_api.giscedata_omie_siom_service_execution')
        cls.mod = importlib.import_module('giscedata_omie_api.giscedata_omie_oferta')

    @classmethod
    def tearDownClass(cls):
        for key, old in cls.originals.items():
            if old is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = old

    def setUp(self):
        self.cr = FakeCursor()
        self.servicio = FakeServicio()
        self.propuestas = {}
        self.previas = {}
        self.oferta = FakeOferta(self.propuestas, self.previas)
        self.model = self.mod.GiscedataOmieOfertaExtend()
        self.model.pool = type('Pool', (), {'get': lambda _, n:
            self.servicio if n == 'giscedata.omie.siom.service.execution'
            else self.oferta})()
        self.model.read = lambda cr, uid, oid, fields: {
            'tipo_mercado': self.propuestas[oid]['Oferta']['Validez']['TipoMercado']}
        self.model.crear_respuesta_oferta = lambda *a, **k: {
            'num_ofertas_correctas': '1', 'id_mensaje_respuesta': 'RESP',
            'codigo_respuesta': '0'}
        self.model.update_origen = lambda *a, **k: True

    def _previa(self, oid, msg, version=1):
        self.previas[oid] = {'mensaje': msg, 'version': version,
                             'valida': True, 'sustituida': False,
                             'state': 'enviada'}

    def test_a_a_bloqueada_antes_de_soap(self):
        self._previa(1, mensaje(10.0))
        self.propuestas[2] = mensaje(10.0)
        with self.assertRaises(self.poras.OfertaOMIEDuplicada):
            self.model.enviar_oferta(self.cr, 7, [2],
                                    context={'_siom_automatismo': True})
        self.assertEqual(self.servicio.calls, 0)
        self.assertEqual(self.oferta.writes, [])

    def test_a_b_a_permitida(self):
        a, b = mensaje(10.0), mensaje(11.0)
        self._previa(1, a)
        self.propuestas[2] = b
        self.model.enviar_oferta(self.cr, 7, [2],
                                context={'_siom_automatismo': True})
        self.assertEqual(self.servicio.calls, 1)
        self.assertTrue(self.previas[1]['sustituida'])
        self._previa(2, b, version=2)
        self.propuestas[3] = a
        self.model.enviar_oferta(self.cr, 7, [3],
                                context={'_siom_automatismo': True})
        self.assertEqual(self.servicio.calls, 2)

    def test_energia_total_igual_pero_distribucion_distinta_permitida(self):
        a, b = mensaje(10.0), mensaje(11.0)
        b['Oferta']['Detalle']['Blq'][1]['Ctn'] = 11.0
        self._previa(1, a)
        self.propuestas[2] = b
        self.model.enviar_oferta(self.cr, 7, [2], context={'_siom_automatismo': True})
        self.assertEqual(self.servicio.calls, 1)

    def test_cambio_precio_permitido(self):
        self._previa(1, mensaje(10.0))
        self.propuestas[2] = mensaje(10.0, precio=55.0)
        self.model.enviar_oferta(self.cr, 7, [2], context={'_siom_automatismo': True})
        self.assertEqual(self.servicio.calls, 1)

    def test_cambio_condicion_compleja_permitido(self):
        self._previa(1, mensaje(10.0))
        self.propuestas[2] = mensaje(10.0, condicion='S')
        self.model.enviar_oferta(self.cr, 7, [2], context={'_siom_automatismo': True})
        self.assertEqual(self.servicio.calls, 1)

    def test_cambio_de_orden_o_comentario_no_impide_bloqueo(self):
        anterior = mensaje(10.0)
        nuevo = copy.deepcopy(anterior)
        nuevo['Oferta']['Detalle']['Blq'].reverse()
        nuevo['Oferta']['Comentario'] = 'otro comentario'
        nuevo['Oferta']['NumOferta'] = 99
        self._previa(1, anterior)
        self.propuestas[2] = nuevo
        with self.assertRaises(self.poras.OfertaOMIEDuplicada):
            self.model.enviar_oferta(self.cr, 7, [2], context={'_siom_automatismo': True})

    def test_ida_misma_sesion_y_sentido_se_bloquea(self):
        a = mensaje(10.0, mercado='MI', sesion='1')
        b = copy.deepcopy(a)
        b['Oferta']['NumOferta'] = 5
        self._previa(1, a)
        self.propuestas[2] = b
        with self.assertRaises(self.poras.OfertaOMIEDuplicada):
            self.model.enviar_oferta(self.cr, 7, [2],
                                    context={'_siom_automatismo': True})
        self.assertEqual(self.servicio.calls, 0)

    def test_manual_muestra_error_sin_soap(self):
        self._previa(1, mensaje(10.0))
        self.propuestas[2] = mensaje(10.0)
        with self.assertRaises(ValueError):
            self.model.enviar_oferta(self.cr, 7, [2])
        self.assertEqual(self.servicio.calls, 0)

    def test_no_cruzar_unidades_sentidos_agentes_y_sesiones(self):
        # En cada caso cambia UNA sola dimension respecto a MI/IDA3.
        base = dict(mercado='MI', sesion='3')
        casos = [dict(unidad='U-2'), dict(sentido='V'), dict(agente='AG-2'),
                 dict(sesion='1'), dict(sesion='2')]
        for kw in casos:
            self.setUp()
            self._previa(1, mensaje(10.0, **base))
            nueva = dict(base)
            nueva.update(kw)
            self.propuestas[2] = mensaje(10.0, **nueva)
            self.model.enviar_oferta(
                self.cr, 7, [2], context={'_siom_automatismo': True})
            self.assertEqual(self.servicio.calls, 1, kw)

    def test_no_cruzar_md_y_mi(self):
        self._previa(1, mensaje(10.0, mercado='MD'))
        self.propuestas[2] = mensaje(10.0, mercado='MI', sesion='1')
        self.model.enviar_oferta(
            self.cr, 7, [2], context={'_siom_automatismo': True})
        self.assertEqual(self.servicio.calls, 1)

    def test_poras_no_omite_con_siom_pendiente(self):
        self._previa(1, mensaje(10.0))
        self.propuestas[2] = mensaje(10.0)
        self.servicio.precheck_error = self.siom.EnvioOMIEPendiente('SIOM anterior sin conciliar')
        with self.assertRaises(self.siom.EnvioOMIEPendiente):
            self.model.enviar_oferta(
                self.cr, 7, [2], context={'_siom_automatismo': True})
        self.assertEqual(self.servicio.prechecks, 1)
        self.assertEqual(self.servicio.calls, 0)

    def test_poras_solo_prechequea_sospecha_duplicada(self):
        self._previa(1, mensaje(10.0))
        self.propuestas[2] = mensaje(11.0)
        self.model.enviar_oferta(
            self.cr, 7, [2], context={'_siom_automatismo': True})
        self.assertEqual(self.servicio.prechecks, 0)
        self.assertEqual(self.servicio.calls, 1)

    def test_lote_no_continua_ante_siom_pendiente(self):
        self._previa(1, mensaje(10.0))
        self.propuestas[2] = mensaje(10.0)
        self.servicio.precheck_error = self.siom.EnvioOMIEPendiente('SIOM pendiente')
        enviados = []
        def enviar(oid):
            enviados.append(oid)
            if oid == 2:
                self.model.enviar_oferta(
                    self.cr, 7, [oid], context={'_siom_automatismo': True})
        reporte = self.auto.ejecutar_lote(
            self.cr, [2, 3], enviar, lambda oid: 'enviada',
            es_bloqueo=lambda exc: isinstance(exc, self.siom.EnvioOMIEPendiente),
            es_omision=lambda exc: isinstance(exc, self.poras.OfertaOMIEDuplicada))
        self.assertEqual(enviados, [2])
        self.assertEqual([x['estado'] for x in reporte['ofertas']],
                         ['bloqueada', 'pendiente'])

    def test_lote_omite_duplicada_y_continua(self):
        enviados = []
        estados = {10: 'no_enviada', 11: 'enviada'}
        def enviar(oid):
            enviados.append(oid)
            if oid == 10:
                raise self.poras.OfertaOMIEDuplicada('misma curva')
        reporte = self.auto.ejecutar_lote(
            self.cr, [10, 11], enviar, lambda oid: estados[oid],
            es_omision=lambda exc: isinstance(exc, self.poras.OfertaOMIEDuplicada))
        self.assertEqual(enviados, [10, 11])
        self.assertEqual([x['estado'] for x in reporte['ofertas']], ['bloqueada', 'enviada'])
        self.assertEqual(reporte['totales']['pendiente'], 0)

    def test_lote_bloqueo_incierto_se_detiene(self):
        enviados = []
        def enviar(oid):
            enviados.append(oid)
            raise RuntimeError('transporte incierto')
        reporte = self.auto.ejecutar_lote(self.cr, [10, 11], enviar, lambda oid: 'no_enviada')
        self.assertEqual(enviados, [10])
        self.assertEqual(reporte['ofertas'][1]['estado'], 'pendiente')

if __name__ == '__main__':
    unittest.main()
