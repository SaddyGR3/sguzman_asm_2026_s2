"""Regresión contra las referencias y pruebas sin hardware de la ventana."""
import contextlib
import csv
import importlib.util
import io
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

HERRAMIENTAS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERRAMIENTAS))
from analisis import modelo as m


class PruebasModeloAnalisis(unittest.TestCase):
    def test_resultados_documentados(self):
        cs, cz = m.ceros_pi()
        self.assertAlmostEqual(cs, -1.6)
        self.assertAlmostEqual(cz, .9690, places=4)
        esperados = ([-2.02+1.50j, -2.02-1.50j], [-6.69, -2.07],
                     [-2.59+1.13j, -2.59-1.13j])
        for punto, esperado in zip(m.PUNTOS, esperados):
            r = m.analizar(punto)
            np.testing.assert_allclose(r['s'], esperado, atol=.01)
        medio = m.analizar(m.PUNTOS[1], d=6)
        self.assertAlmostEqual(medio['alpha'], .99771, places=5)
        self.assertAlmostEqual(medio['margen'], 1.3, delta=.1)

    def test_equivalencia_con_polos_py_para_todos_los_retardos(self):
        ruta = HERRAMIENTAS.parent / 'analisis/referencia_analisis/polos.py'
        with patch.object(sys, 'argv', [str(ruta)]), contextlib.redirect_stdout(io.StringIO()):
            ref = runpy.run_path(str(ruta))
        self.assertEqual(m.PUNTOS, tuple(ref['PUNTOS']))
        for punto in m.PUNTOS:
            K, p = punto[4], m.B + punto[3]
            for d in (0, 2, 6):
                np.testing.assert_allclose(m.polos_z(K, p, d), ref['polos_z'](K, p, d), atol=1e-12)
                self.assertEqual(m.margen(K, p, d), ref['margen'](K, p, d))
                self.assertLess(m.analizar(punto, d=d)['radio'], 1)

    def test_modelo_y_tablas_de_validar(self):
        ruta = HERRAMIENTAS.parent / 'analisis/referencia_analisis/validar.py'
        ref = runpy.run_path(str(ruta))
        for propio, original in ((m.ANGULOS, 'ANG'), (m.C0, 'C0'), (m.C1, 'C1')):
            np.testing.assert_array_equal(propio, ref[original])
        self.assertEqual((m.A, m.B, m.TS), (ref['A'], ref['B'], ref['Ts']))
        self.assertEqual(m.ANTICIPACION, tuple(zip(ref['TANG'][::-1], ref['TDEC'][::-1])))
        for angulo in m.ANGULOS:
            t = np.array([0., .1, 1.])
            p = m.B + np.interp(angulo, m.ANGULOS, m.C1)
            aa = m.A + np.interp(angulo, m.ANGULOS, m.C0)
            esperado = (1300 + aa/p)*np.exp(-p*t)-aa/p
            np.testing.assert_allclose(m.velocidad(t, angulo), esperado)
            self.assertEqual(m.velocidad([1000], angulo)[0], 0)

    def test_escalon_contra_recursion_planta_pi_y_retardo(self):
        # Implementación independiente como estados planta + integrador + cola.
        for punto in m.PUNTOS:
            for d in (0, 2, 6):
                t, y = m.escalon(punto, d=d, duracion=12)
                p, K = m.B + punto[3], punto[4]
                alpha = np.exp(-p*m.TS)
                beta = K*(1-alpha)/p
                integral, estado, acciones, esperado = 0., 0., [], []
                for k in range(len(t)):
                    esperado.append(estado)
                    error = 1 - estado
                    integral += .008*m.TS*error
                    acciones.append(.005*error + integral)
                    accion = acciones[k-d] if k >= d else 0.
                    estado = alpha*estado + beta*accion
                np.testing.assert_allclose(y, esperado, atol=2e-9)
                self.assertAlmostEqual(y[-1], 1, delta=1e-5)
                np.testing.assert_allclose(np.diff(t), m.TS, atol=1e-14)

    def test_prioridad_y_ganancias_limite(self):
        self.assertEqual(m.elegir_ganancias()[:2], (.005, .008))
        self.assertEqual(m.elegir_ganancias({'kp': .01}, {'kp': .02, 'ki': 0})[:2], (.01, 0))
        self.assertEqual(m.elegir_ganancias({'kp': float('nan')}, {'kp': .02})[:2], (.02, .008))
        self.assertEqual(m.ceros_pi(0, .008), (None, 0))
        self.assertEqual(m.ceros_pi(0, 0), (None, None))
        np.testing.assert_array_equal(m.escalon(m.PUNTOS[0], 0, 0)[1], 0)
        for kp, ki in ((-1, 0), (0, float('inf')), (float('nan'), .008)):
            with self.assertRaises(ValueError):
                m.analizar(m.PUNTOS[0], kp, ki)
        with self.assertRaises(ValueError):
            m.polos_z(1001, .18481, -1)

    def test_ajuste_sintetico_numpy_y_filtro_rpm(self):
        for c0, c1, n0 in ((117, .089, 1300), (60.5, .031, 1120), (0, 0, 1300)):
            t = np.linspace(0, 20, 1001)
            n = (n0 + (m.A+c0)/(m.B+c1))*np.exp(-(m.B+c1)*t) - (m.A+c0)/(m.B+c1)
            r = m.ajustar_corrida(np.vstack(([-1, 1300], np.column_stack((t, n)), [21, np.nan])))
            self.assertAlmostEqual(r['c0'], c0, delta=1e-5)
            self.assertAlmostEqual(r['c1'], c1, delta=1e-7)
            self.assertAlmostEqual(r['n0'], n0, delta=1e-5)
            self.assertLess(r['rmse'], 1e-7)
            self.assertTrue(np.all(r['datos'][:, 1] >= 100))
            self.assertTrue(np.all(r['datos'][:, 0] >= 0))
        with self.assertRaises(ValueError):
            m.ajustar_corrida([[0, 1300], [0, 1250], [1, 50]])

    def test_margenes_50_ms(self):
        for retardo, esperados in ((0, (9.8, 4.5, 7.7)), (.120, (2.8, 1.3, 2.2))):
            for punto, esperado in zip(m.PUNTOS, esperados):
                r = m.analizar(punto, d=round(retardo/.05), ts=.05)
                self.assertAlmostEqual(r['margen'], esperado, delta=.2)
                self.assertAlmostEqual(r['alpha'], np.exp(-r['p']*.05))
        self.assertEqual(round(.040/.05), 1)
        self.assertEqual(round(.120/.05), 2)
        self.assertAlmostEqual(m.ceros_pi(ts=.05)[1], .005/.0054)

    def test_escalon_50_ms_con_estados(self):
        for punto in m.PUNTOS:
            for d in (0, 1, 2):
                ts = .05
                t, y = m.escalon(punto, d=d, ts=ts)
                alpha = np.exp(-(m.B+punto[3])*ts)
                beta = punto[4]*(1-alpha)/(m.B+punto[3])
                estado, integral, acciones, esperado = 0., 0., [], []
                for k in range(len(t)):
                    esperado.append(estado)
                    error = 1-estado
                    integral += .008*ts*error
                    acciones.append(.005*error+integral)
                    estado = alpha*estado + beta*(acciones[k-d] if k >= d else 0)
                np.testing.assert_allclose(y, esperado, atol=2e-9)
                np.testing.assert_allclose(np.diff(t), ts)

    def test_k_entre_angulos_vecinos(self):
        vecinos = m.ganancias_vecinas({35: dict(c0=60.5, c1=.031),
                                      34: dict(c0=117, c1=.089)})
        self.assertEqual(vecinos[0][:2], (35, 34))
        self.assertAlmostEqual(vecinos[0][2], ((117+.089*800)-(60.5+.031*800))*13)


@unittest.skipUnless(importlib.util.find_spec('PySide6'), 'Requiere PySide6')
class PruebasVentanaAnalisis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def cerrar_ventana(self, ventana):
        # Destruir explícitamente los widgets de estas pruebas antes de que
        # otras suites procesen eventos Qt. close() solo los oculta y deja
        # ciclos Matplotlib/Qt pendientes del recolector de Python.
        from PySide6.QtCore import QCoreApplication, QEvent
        from shiboken6 import isValid
        if isValid(ventana):
            ventana.close()
            self.app.processEvents()
            ventana.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_abrir_desde_principal_y_recalcular_sin_ordenes(self):
        from escritorio.ventana import VentanaBanco
        from panel_frenado import Banco
        banco = Banco('/tmp/analisis-no-usado')
        with patch.object(banco, 'enviar', side_effect=AssertionError('No enviar órdenes')), \
                patch('escritorio.ventana.listar_puertos', side_effect=AssertionError('No buscar puertos')):
            ventana = VentanaBanco(banco=banco, temporizadores=False)
            self.addCleanup(self.cerrar_ventana, ventana)
            ventana.boton_analisis.click()
            analisis = ventana.analisis
            self.addCleanup(self.cerrar_ventana, analisis)
            self.assertEqual(analisis.pestanas.count(), 3)
            self.assertEqual(analisis.kp, ventana.ganancias_pid['kp'].value())
            ventana.ganancias_pid['ki'].setValue(.008)
            self.assertEqual(analisis.ki, .008)
            ventana.actual = dict(fuente='ESP32', activo=True, ganancias_pid=dict(kp=.007, ki=.009),
                                 confirmaciones_ganancias_pid=dict(kp=1, ki=2))
            ventana._actualizar_analisis()
            self.assertEqual((analisis.kp, analisis.ki), (.007, .009))
            analisis.punto.setCurrentIndex(1)
            analisis.retardo.setCurrentIndex(2)
            self.assertIn('medio', analisis.estado_control.text())
            self.assertEqual(analisis.tabla_control.rowCount(), 3)
            self.assertEqual(len(analisis.ax_modelo.lines), 8)
            for canvas in (analisis.canvas_modelo, analisis.canvas_control):
                canvas.draw()
            # Ganancias cero y Kp cero deben poder representarse.
            analisis.actualizar_ganancias(dict(kp=0, ki=0))
            analisis.canvas_control.draw()
            analisis.actualizar_ganancias(dict(kp=0, ki=.008))
            analisis.canvas_control.draw()

    def test_superponer_captura_fija_sin_reajustar(self):
        from escritorio.ventana_analisis import VentanaAnalisis, leer_superposicion
        from PySide6.QtWidgets import QFileDialog
        with tempfile.TemporaryDirectory() as temporal:
            carpeta = Path(temporal)
            (carpeta / 'metadatos.json').write_text('{"fuente":"ESP32"}')
            with (carpeta / 'eventos_1.csv').open('w') as f:
                w = csv.writer(f)
                w.writerow(['tiempo_ms', 'tipo', 'valor'])
                w.writerows([(1000, 'ENSAYO_FIJO_INICIO', 1), (1000, 'SERVO_CMD', 35),
                             (1400, 'ENSAYO_FIN_DURACION', 1),
                             (1500, 'ENSAYO_PID_INICIO', 2), (1700, 'ENSAYO_PID_FIN_PARADA', 2)])
            with (carpeta / 'diagnostico_1.csv').open('w') as f:
                w = csv.writer(f)
                w.writerow(['tiempo_ms', 'modo', 'rpm_validada'])
                w.writerows([(1000, 'FIJO', 1300), (1100, 'FIJO', 1280),
                             (1200, 'FIJO', 'nan'), (1300, 'FIJO', 1240), (1600, 'PID', 1200)])
            corridas, omitidas = leer_superposicion(carpeta)
            self.assertEqual((len(corridas), omitidas), (1, 0))
            self.assertIn('35°', corridas[0][0])
            np.testing.assert_allclose(corridas[0][1], [[0, 1300], [.1, 1280], [.3, 1240]])
            ventana = VentanaAnalisis()
            self.addCleanup(self.cerrar_ventana, ventana)
            with patch.object(QFileDialog, 'getExistingDirectory', return_value=temporal):
                ventana.superponer()
            self.assertEqual(len(ventana.ax_modelo.lines), 9)
            with patch.object(QFileDialog, 'getExistingDirectory', return_value=''):
                ventana.superponer()
            self.assertEqual(len(ventana.capturas), 1)
            ventana.canvas_modelo.draw()

    def test_origen_sin_placa_y_confirmaciones_de_conexion_actual(self):
        from escritorio.ventana import VentanaBanco
        from panel_frenado import Banco
        banco = Banco('/tmp/analisis-sin-placa')
        with patch.object(banco, 'enviar', side_effect=AssertionError('No enviar')), \
                patch('escritorio.ventana.listar_puertos', side_effect=AssertionError('No puertos')):
            ventana = VentanaBanco(banco=banco, temporizadores=False)
            self.addCleanup(self.cerrar_ventana, ventana)
            ventana.abrir_analisis()
            analisis = ventana.analisis
            self.addCleanup(self.cerrar_ventana, analisis)
            self.assertNotIn('ESP32', analisis.origen)
            self.assertIn('campo', analisis.origen)
            for activo, revisiones, esperado in ((False, dict(kp=1, ki=2), False),
                                                 (True, {}, False),
                                                 (True, dict(kp=1, ki=2), True)):
                ventana.actual = dict(fuente='ESP32', activo=activo,
                                     ganancias_pid=dict(kp=.007, ki=.009),
                                     confirmaciones_ganancias_pid=revisiones)
                ventana._actualizar_analisis()
                self.assertEqual('ESP32' in analisis.origen, esperado)
            ventana.actual['activo'] = False
            ventana._actualizar_analisis()
            self.assertNotIn('ESP32', analisis.ganancias.text())
        self.assertIn('documentado', m.elegir_ganancias()[2])

    def test_selector_ajuste_promedios_y_comparacion(self):
        from escritorio.ventana_analisis import VentanaAnalisis
        from PySide6.QtWidgets import QTableWidget, QHeaderView
        ventana = VentanaAnalisis()
        self.addCleanup(self.cerrar_ventana, ventana)
        originales = (m.C0.copy(), m.C1.copy(), m.PUNTOS)
        t = np.linspace(0, 5, 101)
        ventana.capturas = [(f'{angulo}° · ensayo {i}',
                             np.column_stack((t, m.curva(t, c0, c1, 1300))))
                            for i, (angulo, c0, c1) in enumerate(
                                ((35, 61, .032), (35, 63, .034), (34, 118, .09)))]
        ventana.ajustar_capturas()
        ventana.dibujar_modelo()
        ventana.recalcular()
        self.assertEqual(len(ventana.ajustes), 3)
        self.assertAlmostEqual(ventana.promedios[35]['c0'], 62, places=4)
        self.assertEqual(ventana.tabla_ajustes.rowCount(), 4)
        self.assertEqual(ventana.tabla_k.rowCount(), 1)
        self.assertEqual(len(ventana.ax_modelo.lines), 14)
        ventana.boton_nuevos.click()
        self.assertEqual(ventana.pestanas.currentIndex(), 1)
        self.assertEqual(ventana.tabla_nuevos.rowCount(), 5)
        ventana.selector_ts.setCurrentIndex(1)
        self.assertEqual(ventana.ts, .05)
        for i, esperado in enumerate((9.8, 4.5, 7.7)):
            self.assertAlmostEqual(float(ventana.tabla_control.item(i, 6).text()), esperado, delta=.2)
        ventana.retardo.setCurrentIndex(1)
        self.assertIn('d = 1', ventana.retardo.currentText())
        ventana.retardo.setCurrentIndex(2)
        self.assertIn('d = 2', ventana.retardo.currentText())
        for i, esperado in enumerate((2.8, 1.3, 2.2)):
            self.assertAlmostEqual(float(ventana.tabla_control.item(i, 6).text()), esperado, delta=.2)
        self.assertIn('Ts = 50 ms', ventana.ganancias.text())
        self.assertEqual(len(ventana.axes_planta[0].collections), 4)
        self.assertEqual(len(ventana.axes_planta[1].collections), 4)
        for vista in ventana.findChildren(QTableWidget):
            self.assertFalse(vista.horizontalHeader().stretchLastSection())
            self.assertEqual(vista.horizontalHeader().sectionResizeMode(0), QHeaderView.ResizeMode.ResizeToContents)
        np.testing.assert_array_equal(m.C0, originales[0])
        np.testing.assert_array_equal(m.C1, originales[1])
        self.assertEqual(m.PUNTOS, originales[2])
        for canvas in (ventana.canvas_modelo, ventana.canvas_polos, ventana.canvas_control):
            canvas.draw()
        # El plano completo también debe incluir polos nuevos inestables lejanos.
        ventana.promedios[34]['c0'] = 100000
        ventana.recalcular()
        for coleccion in ventana.axes[1].collections:
            coordenadas = coleccion.get_offsets()
            self.assertTrue(np.all(np.abs(coordenadas) < ventana.axes[1].get_xlim()[1]))


if __name__ == '__main__':
    unittest.main()
