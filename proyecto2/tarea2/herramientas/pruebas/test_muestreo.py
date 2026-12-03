"""Ensayos guardados y comunicación simulada. No abre puertos ni controla hardware."""
import csv
import io
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from comparar_capturas import cargar_captura, comparar, epocas
from panel_frenado import Banco, DestinoCSV, validar_comando
from registrar_ensayo import Registro, ENCABEZADO_DIAGNOSTICO


def captura(carpeta, periodo=20000, factor=1, invalida=None, fuente='ESP32'):
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / 'metadatos.json').write_text(json.dumps(dict(fuente=fuente)))
    cfg = dict(PID_PERIODO_US=periodo, PID_KP_X1000000=5000, PID_KI_X1000000=4000,
               PID_KD_X1000000=0, REFERENCIA_TIPO=0, REFERENCIA_FORMA_X1000=0,
               MARCAS_POR_VUELTA=6, MEDICION_INTERVALOS=6, MEDICION_VUELTA_COMPLETA=1,
               PID_ANGULO_MINIMO=32, PID_ANGULO_LIBERADO=45, PID_ANTICIPACION=1,
               PID_MODELO_ANTICIPACION=1, PID_PRECARGA_X1000000=0, PERFIL_INICIO_RPM=1300)
    with (carpeta / 'eventos_1.csv').open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['tiempo_ms', 'tipo', 'valor'])
        w.writerows((1000, k, v) for k, v in cfg.items() if v is not None)
        w.writerows([(1000, 'ENSAYO_PID_INICIO', 1), (1000, 'ENSAYO_DURACION_MS', 600),
                     (1000, 'RPM_INICIAL_X100', 130000), (1600, 'PID_CALCULOS', 30),
                     (1600, 'PID_DT_MIN_US', periodo or 20000), (1600, 'PID_DT_MAX_US', (periodo or 20000) + 30),
                     (1600, 'PID_OMITIDOS', 0), (1600, 'PID_CALCULO_MAX_US', 8),
                     (1600, 'ENSAYO_PID_FIN_PARADA', 1)])
    with (carpeta / 'diagnostico_1.csv').open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=ENCABEZADO_DIAGNOSTICO)
        w.writeheader()
        for i in range(6):
            d = dict.fromkeys(ENCABEZADO_DIAGNOSTICO, 0)
            d.update(tiempo_ms=1000 + i * 100, tiempo_ensayo_ms=i * 100, modo='PID',
                     estado_medicion='ANTIGUA' if i == invalida else 'RECIENTE',
                     referencia_rpm=1000 - i * 100, rpm_validada=1000 - i * 100 + (i + 1) * 10 * factor,
                     error_rpm=(i + 1) * 10 * factor, pid_estado='CONTROLANDO')
            w.writerow(d)
    return cargar_captura(carpeta)[0]


class PruebasComparacion(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.raiz = Path(self.temp.name)

    def test_evento_del_sensor_fuera_de_orden_no_crea_otra_epoca(self):
        filas = [dict(tiempo_ms=str(t), tipo='MEDICION_PULSO_FUSIONADO')
                 for t in (110050, 110100, 110090, 110150, 0)]
        self.assertEqual([epoca for epoca, _ in epocas(filas, eventos=True)],
                         [0, 0, 0, 0, 1])

    def test_metricas_sobre_los_mismos_instantes_y_huecos_sin_cero(self):
        a = captura(self.raiz / 'A')
        b = captura(self.raiz / 'B', 50000, 2, invalida=2)
        r = comparar(a, b)
        self.assertEqual((r['muestras_comunes'], r['posiciones']), (5, 6))
        self.assertAlmostEqual(r['metricas'][0]['mae'], 36)
        self.assertAlmostEqual(r['metricas'][1]['mae'], 72)
        self.assertAlmostEqual(r['metricas'][0]['rmse'], math.sqrt(1640))
        self.assertAlmostEqual(r['cobertura_comun'], 100 * 5 / 6)
        self.assertTrue(math.isnan(r['grafica'][2]['rpm_1']))
        self.assertEqual(a.temporizacion['PID_DT_MAX_US'], 20030)
        self.assertEqual(r['avisos'], [])

    def test_ausencia_de_filas_no_se_interpola_ni_reutiliza(self):
        a = captura(self.raiz / 'A')
        b = captura(self.raiz / 'B', 50000)
        b.filas.pop(2)
        r = comparar(a, b)
        self.assertEqual(r['muestras_comunes'], 5)
        self.assertTrue(math.isnan(r['grafica'][2]['rpm_1']))

    def test_muestra_reciente_rechazada_por_pid_no_cuenta_como_valida(self):
        a = captura(self.raiz / 'A')
        captura(self.raiz / 'B', 50000)
        p = self.raiz / 'B/diagnostico_1.csv'
        with p.open() as f:
            filas = list(csv.DictReader(f))
        filas[2]['pid_estado'] = 'MEDICION_INVALIDA'
        with p.open('w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=ENCABEZADO_DIAGNOSTICO)
            w.writeheader()
            w.writerows(filas)
        b = cargar_captura(self.raiz / 'B')[0]
        self.assertFalse(b.filas[2]['valida'])
        self.assertEqual(comparar(a, b)['muestras_comunes'], 5)

    def test_advertencias_y_fuentes_no_se_mezclan(self):
        a = captura(self.raiz / 'A')
        b = captura(self.raiz / 'B', None)
        b.configuracion['PID_KP_X1000000'] = 8000
        r = comparar(a, b)
        self.assertTrue(any('Kp' in x for x in r['avisos']))
        self.assertTrue(any('captura antigua' in x for x in r['avisos']))
        b.fuente = 'SIMULACION'
        with self.assertRaisesRegex(ValueError, 'sin mezclarlas'):
            comparar(a, b)
        with self.assertRaisesRegex(ValueError, 'diferentes'):
            comparar(a, a)
        b.fuente = 'ESP32'
        b.fin_ms = None
        with self.assertRaisesRegex(ValueError, 'completa'):
            comparar(a, b)

    def test_ensayos_multiples_y_reinicio_del_reloj(self):
        a = captura(self.raiz / 'A')
        b = captura(self.raiz / 'B', 50000, 2)
        ep = self.raiz / 'A/eventos_1.csv'
        dp = self.raiz / 'A/diagnostico_1.csv'
        with (self.raiz / 'B/eventos_1.csv').open() as f:
            eventos = list(csv.reader(f))[1:]
        with ep.open('a', newline='') as f:
            w = csv.writer(f)
            w.writerow([-1, 'REINICIO', 1])
            w.writerow([0, 'RPM_INICIO', 1])
            w.writerows(eventos)
        with (self.raiz / 'B/diagnostico_1.csv').open() as f:
            datos = list(csv.DictReader(f))
        with dp.open('a', newline='') as f:
            w = csv.DictWriter(f, fieldnames=ENCABEZADO_DIAGNOSTICO)
            pausa = dict.fromkeys(ENCABEZADO_DIAGNOSTICO, '0')
            pausa.update(tiempo_ms='-1', modo='REPOSO')
            w.writerow(pausa)
            w.writerows(datos)
        ensayos = cargar_captura(self.raiz / 'A')
        self.assertEqual(len(ensayos), 2)
        self.assertEqual([len(e.filas) for e in ensayos], [6, 6])
        self.assertEqual([e.epoca for e in ensayos], [0, 1])
        self.assertEqual([e.configuracion['PID_PERIODO_US'] for e in ensayos], [20000, 50000])
        self.assertNotEqual(ensayos[0].identidad, ensayos[1].identidad)
        self.assertAlmostEqual(comparar(*ensayos)['metricas'][1]['mae'], 70)


class PruebasPeriodoAplicacion(unittest.TestCase):
    def test_comandos_confirmacion_y_csv(self):
        for c in ('periodo_pid', 'periodo20', 'periodo50'):
            self.assertEqual(validar_comando(c), c)
        for c in ('periodo0', 'periodo21', 'periodo-50', 'periodo50\npid'):
            with self.assertRaises(ValueError): validar_comando(c)
        banco = Banco('.')
        eventos = io.StringIO()
        r = Registro(io.StringIO(), DestinoCSV(eventos, 'eventos', banco), silencioso=True)
        self.assertIsNone(banco.estado_actual()['periodo_pid_us'])
        r.procesar('#EVENT,1,PID_PERIODO_US,50000')
        self.assertEqual(banco.estado_actual()['periodo_pid_us'], 50000)
        confirmacion = banco.estado_actual()['confirmacion_periodo_pid']
        r.procesar('#EVENT,2,PID_PERIODO_US,50000')
        self.assertGreater(banco.estado_actual()['confirmacion_periodo_pid'], confirmacion)
        r.procesar('#EVENT,3,PID_PERIODO_RECHAZADO,20')
        r.procesar('#EVENT,4,PID_PERIODO_US,777')
        self.assertEqual(banco.estado_actual()['periodo_pid_us'], 50000)
        self.assertIn('PID_PERIODO_US,50000', eventos.getvalue())
        banco.hilo = SimpleNamespace(is_alive=lambda: True)
        banco.fuente = 'SIMULACION'
        with self.assertRaisesRegex(ValueError, 'ESP32'):
            banco.enviar('periodo50')

    def test_interfaz_envio_bloqueo_y_comparador(self):
        from PySide6.QtWidgets import QApplication
        from escritorio.ventana import VentanaBanco
        app = QApplication.instance() or QApplication([])
        banco = Banco('.')
        banco.fuente = 'ESP32'
        banco.hilo = SimpleNamespace(is_alive=lambda: True)
        banco.ultimo = dict(modo='REPOSO')
        ventana = VentanaBanco(banco, temporizadores=False)
        try:
            ventana.periodo_pid.setCurrentIndex(1)
            ventana.enviar_periodo_pid()
            self.assertEqual(banco.ordenes.get_nowait(), 'periodo50')
            self.assertIsNone(banco.periodo_pid_us)
            self.assertIn('sin confirmar', ventana.estado_periodo_pid.text())
            banco.fila('eventos', ['0', 'PID_PERIODO_US', '50000'])
            ventana.actualizar()
            self.assertIn('50 ms', ventana.estado_periodo_pid.text())
            self.assertEqual(ventana.periodo_pid.currentData(), 50)
            for modo in ('PREPARACION', 'DESCENSO_LIBRE', 'PID', 'FIJO'):
                banco.ultimo = dict(modo=modo)
                ventana.actualizar()
                self.assertFalse(ventana.boton_periodo_pid.isEnabled())
                ventana.enviar_periodo_pid()
            self.assertTrue(banco.ordenes.empty())
            ventana.abrir_comparador()
            with tempfile.TemporaryDirectory() as temp:
                a = captura(Path(temp) / 'A')
                b = captura(Path(temp) / 'B', 50000, 2, invalida=2)
                c = ventana.comparador
                c.cargar_carpeta(0, a.carpeta)
                c.cargar_carpeta(1, b.carpeta)
                limite = time.monotonic() + 5
                while ventana._trabajos and time.monotonic() < limite:
                    app.processEvents()
                    time.sleep(.01)
                self.assertFalse(ventana._trabajos)
                app.processEvents()
                self.assertIn('50 ms', c.tabla.item(1, 1).text())
                self.assertEqual(c.resultado['muestras_comunes'], 5)
                self.assertTrue(c.grab().save('/tmp/freno-comparador-prueba.png'))
        finally:
            banco.hilo = None
            banco.ultimo = {}
            if ventana.comparador:
                ventana.comparador.close()
            ventana.close()
