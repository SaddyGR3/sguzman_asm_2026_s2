"""Ajuste con soluciones analíticas independientes, sin sensores ni puertos físicos."""
from copy import deepcopy
import math
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from identificar_capturas import RevisionEnsayo
from modelo_identificacion import ajustar_modelo


def ensayo(indice, angulo, a=40, b=.045, c=90, n0=1250, sesgo=0):
    e = RevisionEnsayo(Path('/sinteticas') / str(indice), 'eventos_1.csv', indice, 0,
        1000, 'FIJO', 'SIMULACION', dict(marcas_efectivas=6, intervalos_efectivos=6),
        fin_ms=21000, final='ENSAYO_FIN_DURACION', angulo=angulo)
    A = a + (c if angulo != 45 else 0)
    for i in range(70):
        ti = .6 + i * .12
        tf = ti + .05 + .001 * (i % 7)
        if b == 0:
            rpm = n0 - A * (ti + tf) / 2
        else:
            rpm = ((n0 + A/b) * (math.exp(-b*ti) - math.exp(-b*tf)) / (b*(tf-ti)) - A/b)
        if rpm <= 150:
            break
        e.intervalos.append(dict(t_inicio_s=ti, t_fin_s=tf, t_centro_s=(ti+tf)/2,
            rpm=rpm + sesgo * (i / 70)**2, periodo_s=tf-ti, t_registro_s=tf+.01, pulsos_aceptados=i))
    return e


def seis(**opciones):
    return [ensayo(i+1, 45 if i < 3 else 35, n0=1250-i*8, **opciones) for i in range(6)]


def ajustar(es):
    return ajustar_modelo(es[:2], es[2], es[3:5], es[5])


class ModeloIdentificacionTest(unittest.TestCase):
    def test_recupera_coeficientes_de_medias_con_ventanas_variables(self):
        es = seis()
        originales = deepcopy(es)
        r = ajustar(es)
        self.assertAlmostEqual(r['a_rpm_s'], 40, places=5)
        self.assertAlmostEqual(r['b_s_inversa'], .045, places=7)
        self.assertAlmostEqual(r['c_rpm_s'], 90, places=5)
        self.assertEqual(es, originales)
        self.assertTrue(all(x['rmse'] < 1e-6 for x in r['corridas']))
        self.assertEqual([x['uso'] for x in r['corridas']], ['ajuste', 'ajuste', 'reservada'] * 2)

    def test_reservadas_no_cambian_parametros_ni_banda(self):
        es = seis()
        primero = ajustar(es)
        for k in (2, 5):
            for i, p in enumerate(es[k].intervalos):
                p['rpm'] += .8 * i
        segundo = ajustar(es)
        for k in ('a_rpm_s', 'b_s_inversa', 'c_rpm_s', 'banda_rpm'):
            self.assertEqual(primero[k], segundo[k])
        self.assertGreater(segundo['corridas'][2]['rmse'], 1)
        self.assertGreater(segundo['corridas'][5]['rmse'], 1)

    def test_limite_b_cero_y_modelo_sin_rozamiento_constante(self):
        r = ajustar(seis(b=0))
        self.assertAlmostEqual(r['a_rpm_s'], 40, places=5)
        self.assertLess(r['b_s_inversa'], 1e-7)
        self.assertAlmostEqual(r['c_rpm_s'], 90, places=5)
        r = ajustar(seis(a=0))
        self.assertAlmostEqual(r['a_rpm_s'], 0, places=4)
        self.assertAlmostEqual(r['b_s_inversa'], .045, places=6)

    def test_rechaza_reuso_fuente_sensor_y_angulos(self):
        es = seis()
        es[2] = es[0]
        with self.assertRaisesRegex(ValueError, 'distintos'):
            ajustar(es)
        for campo, valor, texto in [('fuente', 'ESP32', 'fuente'), ('angulo', 34, 'ángulos')]:
            es = seis()
            setattr(es[4], campo, valor)
            with self.assertRaisesRegex(ValueError, texto):
                ajustar(es)
        es = seis()
        es[3].configuracion['marcas_efectivas'] = 2
        with self.assertRaisesRegex(ValueError, 'sensor'):
            ajustar(es)

    def test_rechaza_insuficientes_invalidas_y_frenado_negativo(self):
        es = seis()
        es[0].intervalos = es[0].intervalos[:2]
        with self.assertRaisesRegex(ValueError, 'Faltan mediciones'):
            ajustar(es)
        es = seis()
        es[3].errores.append('Motor encendido')
        with self.assertRaisesRegex(ValueError, 'revisión'):
            ajustar(es)
        with self.assertRaisesRegex(ValueError, 'no aporta frenado'):
            ajustar(seis(c=-10))
        es = seis()
        for e in es[:2]:
            for p in e.intervalos:
                p['rpm'] = 2000 + p['rpm']
        with self.assertRaisesRegex(ValueError, 'banda común'):
            ajustar(es)

    def test_primera_medicion_no_entra_en_metricas(self):
        r = ajustar(seis(sesgo=10))
        for e in r['corridas']:
            errores = [p['modelo'] - p['rpm'] for p in e['grafica'][1:]]
            self.assertAlmostEqual(e['mae'], sum(abs(x) for x in errores) / len(errores))
            self.assertAlmostEqual(e['rmse'], math.sqrt(sum(x*x for x in errores) / len(errores)))
            self.assertAlmostEqual(e['grafica'][0]['modelo'], e['grafica'][0]['rpm'])

    def test_interfaz_asigna_ajusta_y_descarta_resultado_al_cambiar_filtros(self):
        from PySide6.QtWidgets import QApplication
        from escritorio.ventana import VentanaBanco
        from panel_frenado import Banco
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as carpeta:
            v = VentanaBanco(Banco(Path(carpeta)), temporizadores=False)
            self.addCleanup(v.close)
            v.abrir_identificacion()
            d = v.identificacion
            d.mostrar((seis(), []))
            for control, codigo in zip(d.usos, ['libre_ajuste', 'libre_ajuste', 'libre_reservada',
                    'freno_ajuste', 'freno_ajuste', 'freno_reservada']):
                control.setCurrentIndex(control.findData(codigo))
            d.ajustar_modelo()
            limite = time.monotonic()+5
            while not d.ajustar.isEnabled() and time.monotonic() < limite:
                app.processEvents()
                time.sleep(.01)
            self.assertIsNotNone(d.resultado, d.resumen_modelo.toPlainText())
            self.assertEqual(d.metricas_modelo.rowCount(), 6)
            self.assertIn('Frenado adicional', d.resumen_modelo.toPlainText())
            self.assertTrue(d.grafica_modelo.historia)
            d.usos[0].setCurrentIndex(0)
            self.assertIsNone(d.resultado)
            d.minimo.setValue(200)
            self.assertTrue(d.revision_pendiente)
            d.ajustar_modelo()
            self.assertIn('Vuelve a revisar', d.resumen_modelo.toPlainText())


if __name__ == '__main__':
    unittest.main()
