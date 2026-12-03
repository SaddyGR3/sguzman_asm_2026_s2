"""Criterio experimental común, captura local y recarga desde estado sin hardware."""
import contextlib
import csv
import importlib.util
import io
import os
from pathlib import Path
import re
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

HERRAMIENTAS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERRAMIENTAS))
from analisis.experimentos import Corrida, referencia, evaluar, leer_experimentos, agrupar


def sintetica(tipo='PID', error=10, n0=1200, tiempos=(0, .2, .5, 1, 4.5, 5)):
    c = Corrida('eventos_1.csv', 0, 1, tipo, 1000, 'ESP32', n0=n0,
                ganancias=dict(kp=.005, ki=.008, kd=0), fin_ms=7000, fin='ENSAYO_PID_FIN_PARADA')
    c.filas = [dict(t=t, rpm=max(0, n0*(1-t/6))+error, u=1 if i % 2 else .5)
               for i, t in enumerate(tiempos)]
    c.eventos = [(1000, 'SERVO_CMD', 45), (1200, 'SERVO_CMD', 35), (1300, 'SERVO_CMD', 38),
                 (1400, 'MEDICION_PULSO_FUSIONADO', 30000),
                 (1500, 'MEDICION_PULSO_RECHAZADO', 1000)]
    return c


def escribir_captura(carpeta):
    (carpeta/'metadatos.json').write_text('{"fuente":"ESP32"}')
    with (carpeta/'eventos_1.csv').open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['tiempo_ms', 'tipo', 'valor'])
        w.writerows([(900, 'PID_KP_X1000000', 5000), (900, 'PID_KI_X1000000', 8000),
                     (900, 'PID_KD_X1000000', 0), (1000, 'ENSAYO_FIJO_INICIO', 1),
                     (1000, 'RPM_INICIAL_X100', 130000), (1000, 'SERVO_CMD', 35),
                     (2000, 'SERVO_CMD', 45), (2000, 'ENSAYO_FIN_DURACION', 1),
                     (3000, 'ENSAYO_PID_INICIO', 2),
                     (3000, 'RPM_INICIAL_X100', 130000), (3000, 'SERVO_CMD', 45),
                     (3500, 'SERVO_CMD', 35), (3900, 'MEDICION_PULSO_FUSIONADO', 30000),
                     (4000, 'ENSAYO_PID_FIN_PARADA', 2)])
    with (carpeta/'diagnostico_1.csv').open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['tiempo_ms', 'modo', 'tiempo_ensayo_ms', 'rpm_validada', 'u_aplicada', 'referencia_rpm'])
        for inicio, tipo, error in ((1000, 'FIJO', 40), (3000, 'PID', 10)):
            for ms in (100, 200, 500, 900):
                w.writerow([inicio+ms, tipo, ms, 1300*(1-ms/6000)+error, 1, 0])


class PruebasCriterioExperimentos(unittest.TestCase):
    def test_error_conocido_y_iae_con_intervalos_reales(self):
        c = sintetica()
        r = evaluar(c)
        # Los dos últimos puntos tienen ref = 300 y 200: quedan fuera.
        self.assertEqual(r['muestras'], 4)
        self.assertEqual(r['rmse'], 10)
        self.assertEqual(r['iae'], 10)  # |10| * (0 + .2 + .3 + .5)
        self.assertEqual(r['sesgo'], 10)
        self.assertAlmostEqual(r['porcentaje'], np.mean([1000/1200, 1000/1160, 1000/1100, 1000/1000]))
        self.assertIs(r['cumple'], True)
        self.assertEqual(r['ultima'], 5)
        self.assertEqual(r['saturacion'], 50)
        self.assertEqual(r['servo'], 13)
        self.assertEqual((r['fusionados'], r['rechazados']), (1, 1))

    def test_validez_ref_estricta_y_signo(self):
        c = sintetica(error=-10)
        c.filas[1]['rpm'] = np.nan
        r = evaluar(c)
        self.assertEqual(r['muestras'], 3)
        self.assertEqual(r['rmse'], 10)
        self.assertEqual(r['sesgo'], -10)
        self.assertEqual(r['iae'], 10)  # intervalos entre las seleccionadas
        self.assertFalse(r['seleccion'][-2])  # ref == 300
        c.filas[-1]['rpm'] = np.nan
        self.assertEqual(evaluar(c)['ultima'], 4.5)
        c.filas[0]['u'] = np.nan
        self.assertIsNone(evaluar(c)['saturacion'])

    def test_cumple_es_estrictamente_menor_que_tres(self):
        for porcentaje, cumple in ((2.9, True), (3, False), (3.1, False)):
            c = sintetica(tiempos=(0,))
            c.filas[0]['rpm'] = c.n0*(1+porcentaje/100)
            self.assertAlmostEqual(evaluar(c)['porcentaje'], porcentaje)
            self.assertIs(evaluar(c)['cumple'], cumple)

    def test_sin_datos_sin_n0_y_fijo_no_inventan_datos(self):
        c = sintetica(tipo='FIJO')
        r = evaluar(c)
        self.assertIsNone(r['servo'])
        self.assertIsNone(r['saturacion'])
        c.n0 = np.nan
        self.assertIsNone(evaluar(c)['cumple'])
        c.filas = []
        r = evaluar(c)
        for k in ('rmse', 'iae', 'porcentaje', 'sesgo', 'ultima', 'cumple'):
            self.assertIsNone(r[k])
        with self.assertRaises(ValueError):
            referencia([0], 1300, 8)

    def test_T_comun_y_agrupacion_muestral(self):
        corridas = [sintetica(tipo='FIJO', error=e, n0=1300) for e in (20, 40)]
        corridas += [sintetica(error=10, n0=1300), sintetica(error=15, n0=1100)]
        resultados = [evaluar(c) for c in corridas]
        grupos, mejoras = agrupar(corridas, resultados)
        self.assertEqual(len(grupos), 3)
        self.assertEqual(grupos[0]['n'], 2)
        self.assertAlmostEqual(grupos[0]['rmse'][0], 30)
        self.assertAlmostEqual(grupos[0]['rmse'][1], np.sqrt(200))
        self.assertIsNone(grupos[1]['rmse'][1])
        self.assertAlmostEqual(dict(mejoras)['~1300 RPM'], 3)
        self.assertIsNone(dict(mejoras)['~1100 RPM'])
        r12 = evaluar(corridas[0], 12)
        self.assertEqual(r12['muestras'], 6)
        self.assertNotEqual(r12['rmse'], resultados[0]['rmse'])

    def test_lectura_de_fijo_y_pid_no_usa_referencia_registrada(self):
        with tempfile.TemporaryDirectory() as d:
            carpeta = Path(d)
            escribir_captura(carpeta)
            corridas = leer_experimentos(carpeta)
            self.assertEqual([c.tipo for c in corridas], ['FIJO', 'PID'])
            self.assertEqual([c.n0 for c in corridas], [1300, 1300])
            self.assertEqual(corridas[0].configuracion, 'FIJO 35°')
            self.assertIn('ki=0.008', corridas[1].configuracion)
            self.assertEqual([evaluar(c)['rmse'] for c in corridas], [40, 10])
            self.assertEqual(corridas[-1].fin, 'ENSAYO_PID_FIN_PARADA')
            # Un ensayo posterior no hereda n0 del anterior.
            with (carpeta/'eventos_1.csv').open('a') as f:
                f.write('5000,ENSAYO_PID_INICIO,3\n6000,ENSAYO_PID_FIN_PARADA,3\n')
            self.assertTrue(np.isnan(leer_experimentos(carpeta)[-1].n0))

    def test_epocas_y_limites_sin_final(self):
        with tempfile.TemporaryDirectory() as d:
            carpeta = Path(d)
            escribir_captura(carpeta)
            with (carpeta/'eventos_1.csv').open('a') as f:
                f.write('0,ENSAYO_FIJO_INICIO,1\n0,RPM_INICIAL_X100,110000\n0,SERVO_CMD,36\n')
                f.write('500,ENSAYO_PID_INICIO,2\n500,RPM_INICIAL_X100,110000\n')
            with (carpeta/'diagnostico_1.csv').open('a') as f:
                f.write('100,FIJO,100,1080,0,0\n600,PID,100,1080,1,0\n')
            corridas = leer_experimentos(carpeta)
            self.assertEqual(len(corridas), 4)
            self.assertEqual(len(corridas[-2].filas), 1)
            self.assertEqual(corridas[-2].epoca, 1)
            self.assertEqual(corridas[-2].fin, 'SIN FINAL REGISTRADO')
            self.assertEqual(corridas[-1].ganancias, {})

    def test_regresion_con_metricas_bloque_sobre_captura_local(self):
        carpeta = HERRAMIENTAS.parent/'capturas/escritorio/reales/20261201_014024_313599'
        if not (carpeta/'serial.txt').exists():
            self.skipTest('Captura de contraste no disponible localmente')
        ruta = HERRAMIENTAS.parent/'analisis/referencia_analisis/metricas_bloque.py'
        salida = io.StringIO()
        with patch.object(sys, 'argv', [str(ruta), str(carpeta/'serial.txt')]), contextlib.redirect_stdout(salida):
            runpy.run_path(str(ruta))
        ref = re.findall(r'(FIJO|PID) (\d+) RMSE ([\d.]+) IAE [\d.]+ sesgo ([-\d.]+) ult_lect ([\d.]+)', salida.getvalue())
        corridas = leer_experimentos(carpeta)
        self.assertEqual(len(corridas), len(ref))
        for c, (tipo, numero, rmse, sesgo, ultima) in zip(corridas, ref):
            r = evaluar(c)
            self.assertEqual((c.tipo, c.numero), (tipo, int(numero)))
            self.assertAlmostEqual(r['rmse'], float(rmse), delta=.051)
            self.assertAlmostEqual(r['sesgo'], float(sesgo), delta=.051)
            self.assertAlmostEqual(r['ultima'], float(ultima))

    def test_captura_real_solicitada_si_existe(self):
        carpeta = HERRAMIENTAS.parent/'capturas/escritorio/reales/20261201_213658_271326'
        if not carpeta.exists():
            self.skipTest('La captura 20261201_213658_271326 no existe localmente')
        corridas = leer_experimentos(carpeta)
        self.assertEqual([c.tipo for c in corridas], ['FIJO', 'PID']*3)
        for c, esperado in zip(corridas, (46.7, 18.1, 42.9, 20.8, 36.0, 20.1)):
            self.assertAlmostEqual(evaluar(c)['rmse'], esperado, delta=.5)


@unittest.skipUnless(importlib.util.find_spec('PySide6'), 'Requiere PySide6')
class PruebasExperimentosQt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def cerrar(self, v):
        from PySide6.QtCore import QCoreApplication, QEvent
        from shiboken6 import isValid
        if isValid(v):
            v.close()
            self.app.processEvents()
            v.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_carga_seleccion_T_todas_y_cancelacion(self):
        from escritorio.ventana_analisis import VentanaAnalisis
        from PySide6.QtWidgets import QFileDialog
        with tempfile.TemporaryDirectory() as d:
            escribir_captura(Path(d))
            v = VentanaAnalisis()
            self.addCleanup(self.cerrar, v)
            self.assertEqual(v.pestanas.tabText(2), 'Experimentos')
            with patch.object(QFileDialog, 'getExistingDirectory', return_value=d):
                v.boton_cargar_experimentos.click()
            self.assertEqual(v.tabla_experimentos.rowCount(), 2)
            self.assertEqual(v.tabla_experimentos.currentRow(), 1)
            self.assertEqual(v.metricas_experimentos[1]['rmse'], 10)
            self.assertEqual(len(v.ax_barras_experimentos.patches), 2)
            v.tabla_experimentos.selectRow(0)
            self.assertIn('FIJO', v.axes_experimentos[0].lines[0].get_label())
            v.ver_todas_experimentos.setCurrentIndex(1)
            self.assertEqual(len(v.axes_experimentos[0].lines), 4)  # dos corridas + una ref + 300
            v.t_experimentos.setCurrentIndex(1)
            self.assertNotEqual(v.metricas_experimentos[0]['rmse'], 40)
            v.t_experimentos.setCurrentIndex(0)
            self.assertEqual(v.metricas_experimentos[0]['rmse'], 40)
            for canvas in (v.canvas_experimentos, v.canvas_barras_experimentos):
                canvas.draw()
            with patch.object(QFileDialog, 'getExistingDirectory', return_value=''):
                v.cargar_experimentos()
            self.assertEqual(len(v.corridas_experimentos), 2)

    def test_recarga_por_fin_solo_una_vez_desde_principal(self):
        from escritorio.ventana import VentanaBanco
        from panel_frenado import Banco
        with tempfile.TemporaryDirectory() as d:
            escribir_captura(Path(d))
            banco = Banco(Path(d))
            with patch.object(banco, 'enviar', side_effect=AssertionError('No serial')), \
                    patch('escritorio.ventana.listar_puertos', side_effect=AssertionError('No buscar puertos')):
                v = VentanaBanco(banco=banco, temporizadores=False)
                self.addCleanup(self.cerrar, v)
                v.abrir_analisis()
                a = v.analisis
                self.addCleanup(self.cerrar, a)
                estado = dict(carpeta=d, fuente='ESP32', activo=True, eventos=[])
                with patch.object(a, 'cargar_experimentos', wraps=a.cargar_experimentos) as cargar:
                    v.actual = estado
                    v._actualizar_analisis()
                    self.assertEqual(cargar.call_count, 0)
                    estado['eventos'] = [dict(id=10, texto='4000 · ENSAYO_PID_FIN_PARADA · 2')]
                    v._actualizar_analisis()
                    self.assertEqual(cargar.call_count, 1)
                    self.assertEqual(a.tabla_experimentos.currentRow(), 1)
                    v._actualizar_analisis()
                    self.assertEqual(cargar.call_count, 1)
                    # Evento visible antes del flush: la corrida previa también
                    # terminó en PARADA, pero tiene otro número. Hay que reintentar.
                    estado['eventos'].append(dict(id=11, texto='6000 · ENSAYO_PID_FIN_PARADA · 3'))
                    v._actualizar_analisis()
                    self.assertEqual(cargar.call_count, 2)
                    with (Path(d)/'eventos_1.csv').open('a') as archivo:
                        archivo.write('5000,ENSAYO_PID_INICIO,3\n5000,RPM_INICIAL_X100,130000\n6000,ENSAYO_PID_FIN_PARADA,3\n')
                    v._actualizar_analisis()
                    self.assertEqual(cargar.call_count, 3)
                    self.assertEqual(a.tabla_experimentos.currentRow(), 2)
                    a.hide()
                    estado['eventos'].append(dict(id=12, texto='7000 · ENSAYO_FIN_DURACION · 4'))
                    v._actualizar_analisis()
                    self.assertEqual(cargar.call_count, 3)


if __name__ == '__main__':
    unittest.main()
