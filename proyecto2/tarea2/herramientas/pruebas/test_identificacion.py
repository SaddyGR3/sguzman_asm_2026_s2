"""Revisión de datos sintéticos con intervalos conocidos y UI sin hardware."""
import csv
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from identificar_capturas import revisar_captura


def escribir(ruta, nombre, columnas, filas):
    with (ruta / nombre).open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=columnas)
        w.writeheader()
        w.writerows(filas)


def captura(ruta, marcas=6, ventana=6):
    ruta.mkdir(exist_ok=True)
    (ruta / 'metadatos.json').write_text(json.dumps(dict(fuente='ESP32')))
    eventos = [(900, 'MARCAS_POR_VUELTA', marcas), (900, 'MEDICION_INTERVALOS', ventana),
        (1000, 'ENSAYO_FIJO_INICIO', 1), (1000, 'RPM_INICIAL_X100', 100000),
        (1000, 'ENSAYO_DURACION_MS', 2000), (1001, 'SERVO_CMD', 35),
        (2999, 'SERVO_CMD', 45), (3000, 'ENSAYO_FIN_DURACION', 1)]
    eventos = [dict(tiempo_ms=t, tipo=k, valor=v) for t, k, v in eventos]
    filas = []
    for i in range(20):
        # Una medición se repite en dos diagnósticos consecutivos.
        pulso = i // 2 + 10
        periodo = 60000 + (i // 2) * 1000
        edad = 10000 + (i % 2) * 100000
        filas.append(dict(tiempo_ms=1000 + i * 100, rpm_validada=60000000 * ventana / (periodo * marcas),
            estado_medicion='RECIENTE', periodo_us=periodo, antiguedad_us=edad,
            pulsos_aceptados=pulso, modo='FIJO', motor_encendido=0, perdidos_cola=0))
    guardar(ruta, eventos, filas)
    return eventos, filas


def guardar(ruta, eventos, filas):
    escribir(ruta, 'eventos_1.csv', ['tiempo_ms', 'tipo', 'valor'], eventos)
    escribir(ruta, 'diagnostico_1.csv', list(filas[0]), filas)


class IdentificacionTest(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)
        self.ruta = Path(self.temporal.name)
        self.eventos, self.filas = captura(self.ruta)

    def revisar(self, **opciones):
        return revisar_captura(self.ruta, **opciones)[0]

    def test_intervalos_promedio_deduplicados_y_original_intacto(self):
        originales = {p.name: p.read_bytes() for p in self.ruta.iterdir()}
        e = self.revisar()
        self.assertTrue(e.utilizable, e.errores)
        self.assertEqual(e.angulo, 35)
        self.assertEqual(e.repetidas, 10)
        self.assertEqual(len(e.intervalos), 7)
        primer = e.intervalos[0]
        self.assertAlmostEqual(primer['t_fin_s'], .59)
        self.assertAlmostEqual(primer['t_inicio_s'], .527)
        self.assertAlmostEqual(primer['rpm'], 60000000 / 63000)
        self.assertEqual(originales, {p.name: p.read_bytes() for p in self.ruta.iterdir()})

    def test_evento_del_sensor_ligeramente_tardio_no_simula_reinicio(self):
        self.eventos.insert(6, dict(tiempo_ms=995, tipo='MEDICION_PULSO_FUSIONADO', valor=30266))
        guardar(self.ruta, self.eventos, self.filas)
        ensayo = self.revisar()
        self.assertEqual(ensayo.epoca, 0)
        self.assertTrue(ensayo.utilizable, ensayo.errores)

    def test_marcas_antiguas_sin_inferir_y_override_solo_si_faltan(self):
        self.eventos = [x for x in self.eventos if x['tipo'] not in ('MARCAS_POR_VUELTA', 'MEDICION_INTERVALOS')]
        guardar(self.ruta, self.eventos, self.filas)
        self.assertFalse(self.revisar().utilizable)
        # La misma fórmula corresponde a un sensor antiguo de una ventana.
        e = self.revisar(marcas_antiguas=1)
        self.assertTrue(e.utilizable, e.errores)
        self.assertTrue(any('se usaron 1 por vuelta' in a for a in e.avisos))
        captura(self.ruta)
        self.assertEqual(self.revisar(marcas_antiguas=2).configuracion['marcas_efectivas'], 6)

    def test_sector_y_vuelta_completa_no_se_confunden(self):
        captura(self.ruta, marcas=2, ventana=1)
        e = self.revisar(banda=(100, 1300))
        self.assertTrue(e.utilizable, e.errores)
        self.assertAlmostEqual(e.intervalos[0]['rpm'], 60000000 / (63000 * 2))
        self.filas[8]['rpm_validada'] = 123
        guardar(self.ruta, self.eventos, self.filas)
        self.assertTrue(any('RPM no corresponden' in x for x in self.revisar().errores))

    def test_fallos_cancelacion_huecos_y_mediciones_invalidas(self):
        for tipo in ('ENSAYO_CANCELADO', 'FALLO_MEDICION'):
            self.eventos[-1]['tipo'] = tipo
            guardar(self.ruta, self.eventos, self.filas)
            self.assertFalse(self.revisar().utilizable)
        self.eventos[-1]['tipo'] = 'ENSAYO_FIN_DURACION'
        self.filas.pop(9)
        guardar(self.ruta, self.eventos, self.filas)
        self.assertTrue(any('huecos' in x for x in self.revisar().errores))
        self.eventos, self.filas = captura(self.ruta)
        for f in self.filas:
            f['estado_medicion'] = 'SIN_SENAL'
        guardar(self.ruta, self.eventos, self.filas)
        self.assertFalse(self.revisar().utilizable)
        self.assertEqual(self.revisar().intervalos, [])

    def test_datos_incoherentes_y_motor(self):
        self.filas[9]['antiguedad_us'] += 5000
        self.filas[12]['motor_encendido'] = 1
        self.filas[15]['perdidos_cola'] = 1
        guardar(self.ruta, self.eventos, self.filas)
        e = self.revisar()
        self.assertFalse(e.utilizable)
        self.assertTrue(any('incoherentes' in x for x in e.errores))
        self.assertTrue(any('motor encendido' in x for x in e.errores))

    def test_reinicio_no_hereda_config_y_pid_excluido(self):
        segunda = [dict(e) for e in self.eventos if e['tipo'] not in ('MARCAS_POR_VUELTA', 'MEDICION_INTERVALOS')]
        for e in segunda:
            e['tiempo_ms'] -= 500
        d2 = [dict(d, tiempo_ms=d['tiempo_ms'] - 500) for d in self.filas]
        guardar(self.ruta, self.eventos + segunda, self.filas + d2)
        ensayos = revisar_captura(self.ruta)
        self.assertEqual(len(ensayos), 2)
        self.assertNotEqual(ensayos[0].identidad, ensayos[1].identidad)
        self.assertTrue(ensayos[0].utilizable)
        self.assertFalse(ensayos[1].utilizable)
        self.assertIsNone(ensayos[1].configuracion['marcas_efectivas'])
        self.eventos[2]['tipo'] = 'ENSAYO_PID_INICIO'
        guardar(self.ruta, self.eventos, self.filas)
        self.assertTrue(any('ensayo PID' in x for x in self.revisar().errores))

    def test_ensayo_abierto_y_cambio_angulo(self):
        guardar(self.ruta, self.eventos[:-1], self.filas)
        self.assertFalse(self.revisar().utilizable)
        self.eventos.insert(6, dict(tiempo_ms=1800, tipo='SERVO_CMD', valor=34))
        guardar(self.ruta, self.eventos, self.filas)
        self.assertTrue(any('ángulo fijo' in x for x in self.revisar().errores))

    def test_varios_ensayos_misma_epoca_y_diagnostico_ausente(self):
        segunda = [dict(e, tiempo_ms=e['tiempo_ms'] + 3000) for e in self.eventos]
        for e in segunda:
            if e['tipo'] in ('ENSAYO_FIJO_INICIO', 'ENSAYO_FIN_DURACION'):
                e['valor'] = 2
        guardar(self.ruta, self.eventos + segunda,
            self.filas + [dict(d, tiempo_ms=d['tiempo_ms'] + 3000) for d in self.filas])
        es = revisar_captura(self.ruta)
        self.assertEqual([e.numero for e in es], [1, 2])
        self.assertTrue(all(e.utilizable for e in es))
        self.assertEqual(es[0].intervalos, es[1].intervalos)
        (self.ruta / 'diagnostico_1.csv').unlink()
        self.assertTrue(all(not e.utilizable for e in revisar_captura(self.ruta)))

    def test_interfaz_carga_en_hilo_y_selecciona_ensayo(self):
        import time
        from PySide6.QtWidgets import QApplication
        from escritorio.ventana import VentanaBanco
        from panel_frenado import Banco
        app = QApplication.instance() or QApplication([])
        banco = Banco(salida=self.ruta / 'salida')
        ventana = VentanaBanco(banco, temporizadores=False)
        self.addCleanup(ventana.close)
        ventana.abrir_identificacion()
        dialogo = ventana.identificacion
        dialogo.agregar_carpeta(self.ruta)
        limite = time.monotonic() + 5
        while not dialogo.releer.isEnabled() and time.monotonic() < limite:
            app.processEvents()
            time.sleep(.01)
        self.assertEqual(dialogo.tabla.rowCount(), 1)
        self.assertTrue(dialogo.revisiones[0].utilizable)
        self.assertIn('ESP32', dialogo.detalle.toPlainText())
        self.assertEqual(len(dialogo.grafica.historia), 7)
        dialogo.vaciar()
        self.assertEqual(dialogo.tabla.rowCount(), 0)


if __name__ == '__main__':
    unittest.main()
