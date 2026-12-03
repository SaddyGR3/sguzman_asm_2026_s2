"""Configuración, confirmaciones y capturas sin hardware."""
import csv
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from antibloqueo_panel import CAMPOS, Confirmacion, comandos, validar, leer_eventos
from panel_frenado import Banco, validar_comando


def ajustes(**cambios):
    return dict({k: v[2] for k, v in CAMPOS.items()}, **{}) | cambios


def confirmar(banco, a):
    banco.fila('eventos', ['0', 'AB_CFG_INICIO', '1'])
    for k, v in a.items(): banco.fila('eventos', ['0', 'AB_CFG_' + k.upper(), str(v)])
    banco.fila('eventos', ['0', 'AB_CFG_FIN', '1'])


class PruebasAntibloqueo(unittest.TestCase):
    def banco(self):
        b = Banco(Path('/tmp'))
        b.fuente = 'ESP32'
        b.hilo = SimpleNamespace(is_alive=lambda: True)
        b.ultimo = dict(modo='REPOSO')
        return b

    def test_comandos_y_limites_coherentes(self):
        for c in comandos(ajustes()): self.assertEqual(validar_comando(c), c)
        for a in [ajustes(ventana=50, tolerancia=51), ajustes(hueco=201), ajustes(modo=3), ajustes(aumento=0), ajustes(exceso=True)]:
            with self.assertRaises(ValueError): validar(a)
        with self.assertRaises(ValueError): validar({'modo': 1})

    def test_confirmacion_exige_bloque_completo_y_sin_duplicados(self):
        b = self.banco()
        b.fila('eventos', ['0', 'AB_CFG_MODO', '2'])
        self.assertIsNone(b.antibloqueo)
        b.fila('eventos', ['0', 'AB_CFG_INICIO', '1'])
        b.fila('eventos', ['0', 'AB_CFG_MODO', '2'])
        b.fila('eventos', ['0', 'AB_CFG_FIN', '1'])
        self.assertIsNone(b.antibloqueo)
        confirmar(b, ajustes())
        self.assertEqual(b.antibloqueo, ajustes())
        frame = Confirmacion()
        frame.evento('AB_CFG_INICIO', 1)
        for k, v in ajustes().items(): frame.evento('AB_CFG_' + k.upper(), v)
        frame.evento('AB_CFG_MODO', 1)
        self.assertIsNone(frame.evento('AB_CFG_FIN', 1))

    def test_lote_y_bloqueo_hasta_confirmacion(self):
        b = self.banco()
        b.configurar_antibloqueo(ajustes(modo=2))
        self.assertEqual(list(b.ordenes.queue), comandos(ajustes(modo=2)))
        with self.assertRaises(ValueError): b.enviar('auto_pid')
        self.assertIsNone(b.antibloqueo)
        confirmar(b, ajustes(modo=2))
        self.assertFalse(b.estado_actual()['ab_pendiente'])
        self.assertEqual(b.antibloqueo['modo'], 2)
        b.enviar('auto_pid')

    def test_rechazo_timeout_y_reinicio_no_confirman(self):
        for caso in ('rechazo', 'timeout', 'reinicio', 'diferente'):
            b = self.banco(); b.configurar_antibloqueo(ajustes(modo=2))
            if caso == 'rechazo': b.fila('eventos', ['0', 'AB_CFG_RECHAZADA', '4'])
            elif caso == 'reinicio': b.fila('eventos', ['0', 'REINICIO', '1'])
            elif caso == 'diferente': confirmar(b, ajustes(modo=1))
            else: b.ab_pendiente['inicio'] = time.monotonic() - 6
            self.assertTrue(b.estado_actual()['ab_error'], caso)
            with self.assertRaises(ValueError): b.enviar('auto_pid')
            confirmar(b, ajustes(modo=1))
            self.assertFalse(b.estado_actual()['ab_error'])

    def test_no_mezcla_rondas_simulacion_ensayo_o_cola(self):
        b = self.banco()
        for campo, valor in [('fuente', 'SIMULACION'), ('ultimo', {'modo': 'PID'})]:
            previo = getattr(b, campo); setattr(b, campo, valor)
            with self.assertRaises(ValueError): b.configurar_antibloqueo(ajustes())
            setattr(b, campo, previo)
        b.ordenes.put('estado')
        with self.assertRaises(ValueError): b.configurar_antibloqueo(ajustes())
        self.assertEqual(list(b.ordenes.queue), ['estado'])
        b.fuente = 'SIMULACION'
        with self.assertRaises(ValueError): b.enviar('antibloqueo')

    def test_resumen_separa_ensayos_y_no_confunde_deteccion_con_actuacion(self):
        b = self.banco()
        for tipo, valor in [('ENSAYO_PID_INICIO', 1), ('AB_OBS_DETECCION', 6500)]:
            b.fila('eventos', ['100', tipo, str(valor)])
        self.assertEqual(b.ab_resumen['detecciones'], 1)
        self.assertEqual(b.ab_resumen['liberaciones'], 0)
        b.fila('eventos', ['100', 'AB_LIBERACION_INICIO', '0'])
        self.assertEqual(b.ab_resumen['fase'], 'Liberando')
        b.fila('eventos', ['200', 'AB_RETORNO_FIN', '1'])
        self.assertEqual(b.ab_resumen['fase'], 'PID con el mando')
        b.fila('eventos', ['300', 'ENSAYO_PID_INICIO', '2'])
        self.assertEqual(b.ab_resumen['liberaciones'], 0)
        b.fila('eventos', ['400', 'PID_FIN_NO_CONFIRMADO', '0'])
        self.assertEqual(b.ab_resumen['fase'], 'Ensayo terminado')

    def test_captura_portable_ilegibles_y_captura_antigua(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'eventos_1.csv'
            p.write_text('tiempo_ms,tipo,valor\n0,REINICIO,1\n10,AB_OBS_DETECCION,6500\n11,AB_LIBERACION_INICIO,0\n12,AB_OBS_DETECCION,x\n')
            filas, omitidas = leer_eventos(tmp)
            self.assertEqual(omitidas, 1)
            self.assertEqual(filas[1]['detalle'], '65 RPM de exceso')
            self.assertEqual(filas[2]['titulo'], 'Inicio de liberación')
            p.write_text('tiempo_ms,tipo,valor\n0,ENSAYO_PID_INICIO,1\n')
            self.assertFalse(any(f['tipo'].startswith('AB_') for f in leer_eventos(tmp)[0]))

    def test_duracion_candidato_usa_su_propio_ensayo_y_archivo(self):
        with tempfile.TemporaryDirectory() as tmp:
            carpeta = Path(tmp)
            encabezado = 'tiempo_ms,tipo,valor\n'
            (carpeta / 'eventos_1.csv').write_text(encabezado +
                '100,AB_OBS_CANDIDATO,5909\n133,AB_OBS_DESCARTE,1\n'
                '210,AB_OBS_CANDIDATO,5900\n210,AB_OBS_DESCARTE,1\n'
                '250,AB_OBS_CANDIDATO,6200\n300,AB_OBS_DETECCION,7100\n'
                '340,AB_OBS_CANDIDATO,5900\n349,ENSAYO_PID_FIN_PARADA,1\n'
                '350,AB_OBS_DESCARTE,1\n370,AB_OBS_CANDIDATO,5900\n'
                '-1,REINICIO,1\n400,AB_OBS_DESCARTE,1\n'
                '450,AB_OBS_CANDIDATO,5900\n')
            (carpeta / 'eventos_2.csv').write_text(encabezado + '470,AB_OBS_DESCARTE,1\n')
            filas, _ = leer_eventos(carpeta)
            duraciones = [f['duracion_candidato_ms'] for f in filas
                         if f['tipo'] in ('AB_OBS_DESCARTE', 'AB_OBS_DETECCION')]
            self.assertEqual(duraciones, [33, 0, 50, None, None, None])

    def test_comparacion_advierte_cambios_de_antibloqueo(self):
        from test_muestreo import captura
        from comparar_capturas import comparar
        with tempfile.TemporaryDirectory() as tmp:
            a = captura(Path(tmp)/'a')
            b = captura(Path(tmp)/'b', 50000)
            for ensayo in (a, b):
                ensayo.configuracion.update({'AB_CFG_'+k.upper(): v for k, v in ajustes().items()})
            self.assertFalse(any('antibloqueo' in x for x in comparar(a, b)['avisos']))
            b.configuracion['AB_CFG_MODO'] = 2
            self.assertTrue(any('antibloqueo' in x for x in comparar(a, b)['avisos']))

    def test_barra_envia_momento_y_muestra_lo_confirmado(self):
        from PySide6.QtWidgets import QApplication
        from escritorio.ventana import VentanaBanco
        app = QApplication.instance() or QApplication([])
        b = self.banco()
        v = VentanaBanco(b, temporizadores=False)
        self.assertEqual(v.momento_pert.value(), 50)
        v.momento_pert.setValue(25)
        self.assertIn('1,50 s', v.valor_momento_pert.text())
        v.armar_perturbacion()
        self.assertEqual(b.ordenes.get_nowait(), 'pert200,25,25')
        b.fila('eventos', ['0', 'PERT_MOMENTO_PCT', '25'])
        b.fila('eventos', ['0', 'PERT_CONFIGURADA', '1'])
        v.momento_pert.setValue(75)
        v.actualizar()
        self.assertIn('25 %', v.estado_pert.text())
        for comando in ('pert200,25,0', 'pert200,25,100', 'pert200,25'):
            self.assertEqual(validar_comando(comando), comando)
        with self.assertRaises(ValueError):
            validar_comando('pert200,25,101')
        b.fila('eventos', ['0', 'PERT_RECHAZADA', '1'])
        with self.assertRaises(ValueError):
            b.enviar('auto_pid')
        v.close()
        app.processEvents()

    def test_controles_y_revision_nativa(self):
        from PySide6.QtWidgets import QApplication
        from escritorio.ventana import VentanaBanco
        from escritorio.antibloqueo import VentanaAntibloqueo
        app = QApplication.instance() or QApplication([])
        b = self.banco()
        v = VentanaBanco(b)
        confirmar(b, ajustes())
        v.actualizar()
        self.assertEqual(v.ab_modo.currentData(), 1)
        v.ab_modo.setCurrentIndex(v.ab_modo.findData(2))
        v.enviar_antibloqueo()
        v.actualizar()
        self.assertIn('Esperando', v.estado_ab.text())
        self.assertFalse(v.boton_enviar_ab.isEnabled())
        confirmar(b, ajustes(modo=2))
        v.actualizar()
        self.assertIn('Actuar', v.estado_ab.text())
        self.assertFalse(v._ab_sin_confirmar(b.estado_actual()))
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/'eventos_1.csv').write_text('tiempo_ms,tipo,valor\n10,AB_OBS_DETECCION,6500\n')
            visor = VentanaAntibloqueo(tmp)
            self.assertEqual(visor.tabla.rowCount(), 1)
            self.assertIn('Detecciones 1', visor.resumen.text())
            visor.close()
        v.close()
        app.processEvents()


if __name__ == '__main__': unittest.main()
