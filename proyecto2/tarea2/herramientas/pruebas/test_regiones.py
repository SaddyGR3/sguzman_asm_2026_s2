"""Comparación regional sobre dos corridas sintéticas de igual duración."""
from pathlib import Path
import os
from types import SimpleNamespace
import unittest

from comparar_capturas import Ensayo
from comparar_regiones import evaluar
from panel_frenado import Banco

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')


class PruebasRegiones(unittest.TestCase):
    def ensayo(self, regional):
        config = dict(PID_REGION_MODO=int(regional), PID_REGION_UMBRAL_RPM=800,
                      PID_REGION_BANDA_RPM=50, PID_PERIODO_US=20000,
                      REFERENCIA_TIPO=0, REFERENCIA_FORMA_X1000=0,
                      ENSAYO_DURACION_MS=1000, PERFIL_INICIO_RPM=1100,
                      MARCAS_POR_VUELTA=6, MEDICION_INTERVALOS=6,
                      PID_ANTICIPACION=1, PID_MODELO_ANTICIPACION=1,
                      PID_KP_X1000000=5000, PID_KI_X1000000=4000,
                      PID_KD_X1000000=0, PID_ANGULO_MINIMO=32,
                      PID_ANGULO_LIBERADO=45, RPM_INICIAL_X100=100000)
        for zona in ('ALTA', 'BAJA'):
            for ganancia, valor in (('KP', 5000), ('KI', 4000), ('KD', 0)):
                config[f'PID_{zona}_{ganancia}_X1000000'] = valor
        e = Ensayo(Path('regional' if regional else 'fijo'), 'eventos_1.csv',
                   1, 0, 0, 'ESP32', config, 1000, 'ENSAYO_PID_FIN_PARADA')
        for i in range(11):
            t = i / 10
            referencia = 1000 - 400 * t
            error = (5 if regional else 10) if referencia >= 800 else (8 if regional else 12)
            e.filas.append(dict(t=t, rpm=referencia + error, referencia=referencia,
                                valida=True, accion=.5 + .01 * i))
        if regional:
            e.transiciones = [dict(t_ms=0, alta=True), dict(t_ms=600, alta=False)]
        return e

    def test_metricas_por_zona_y_transicion(self):
        r = evaluar(self.ensayo(False), self.ensayo(True))
        self.assertEqual(r['zonas_por_referencia']['alta']['fijas']['mae_rpm'], 10)
        self.assertEqual(r['zonas_por_referencia']['baja']['regiones']['mae_rpm'], 8)
        self.assertEqual(len(r['transiciones']), 1)
        self.assertAlmostEqual(r['transiciones'][0]['delta_u'], .01)

    def test_rechaza_diferencia_de_condiciones(self):
        fijo, regional = self.ensayo(False), self.ensayo(True)
        regional.configuracion['PID_PERIODO_US'] = 50000
        with self.assertRaisesRegex(ValueError, 'PID_PERIODO_US'):
            evaluar(fijo, regional)

    def test_app_configura_y_confirma_ambas_regiones(self):
        from PySide6.QtWidgets import QApplication
        from escritorio.ventana import VentanaBanco
        app = QApplication.instance() or QApplication([])
        banco = Banco('.')
        banco.fuente = 'ESP32'
        banco.hilo = SimpleNamespace(is_alive=lambda: True)
        banco.ultimo = dict(modo='REPOSO')
        ventana = VentanaBanco(banco, temporizadores=False)
        try:
            eventos = [('PID_REGION_MODO', 0), ('PID_REGION_UMBRAL_RPM', 800),
                       ('PID_REGION_BANDA_RPM', 50)]
            for zona in ('ALTA', 'BAJA'):
                eventos.extend((f'PID_{zona}_{k}_X1000000', valor)
                               for k, valor in (('KP', 5000), ('KI', 4000), ('KD', 0)))
            for tipo, valor in eventos:
                banco.fila('eventos', ['0', tipo, str(valor)])
            ventana.actualizar()
            self.assertIn('ganancias fijas', ventana.estado_regiones_pid.text())
            self.assertEqual(ventana.campos_regiones['umbral_rpm'].value(), 800)
            ventana.campos_regiones['umbral_rpm'].setValue(850)
            banco.fila('eventos', ['1', 'PID_REGION_UMBRAL_RPM', '800'])
            ventana.actualizar()
            self.assertEqual(ventana.campos_regiones['umbral_rpm'].value(), 850)
            ventana.enviar_regiones_pid()
            comandos = [banco.ordenes.get_nowait() for _ in range(9)]
            self.assertEqual(comandos[:3], ['region_off', 'region_umbral850', 'region_banda50'])
            ventana.enviar_modo_regiones(True)
            self.assertTrue(banco.ordenes.empty())
            banco.fila('eventos', ['2', 'PID_REGION_UMBRAL_RPM', '850'])
            ventana.actualizar()
            ventana.enviar_modo_regiones(True)
            self.assertEqual(banco.ordenes.get_nowait(), 'region_on')
            banco.ultimo = dict(modo='PID')
            ventana.actualizar()
            self.assertFalse(ventana.boton_guardar_regiones.isEnabled())
            self.assertFalse(ventana.boton_region_on.isEnabled())
        finally:
            banco.hilo = None
            banco.ultimo = {}
            ventana.close()
            app.processEvents()


if __name__ == '__main__':
    unittest.main()
