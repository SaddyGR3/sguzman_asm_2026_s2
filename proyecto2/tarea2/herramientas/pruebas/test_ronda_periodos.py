"""Ronda automática con reloj, UART y planta simulados, sin hardware real."""
from collections import deque
import csv
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ronda_periodos import RondaPeriodos
from panel_frenado import Banco
from registrar_ensayo import ENCABEZADO_DIAGNOSTICO
from comparar_capturas import cargar_captura, comparar

CONFIG = dict(curva='lineal', duracion_ms=1000, perfil_rpm=1300, kp=.005, ki=.004, kd=0)


class Reloj:
    def __init__(self): self.t = 10.0
    def __call__(self): return self.t
    def avanzar(self, dt=.1): self.t += dt


class PruebasSecuenciaRonda(unittest.TestCase):
    def setUp(self):
        self.reloj = Reloj()
        self.ordenes, self.estados = [], []
        self.ronda = RondaPeriodos(self.ordenes.append, self.estados.append, self.reloj)
        self.ronda.iniciar('prueba', CONFIG)

    def confirmar(self):
        for k, v in list(self.ronda.pendientes.items()):
            self.ronda.evento(k, v, 1000)

    def datos(self, rpm=50, modo='FINALIZADO', estado='RECIENTE', motor=0):
        self.ronda.diagnostico(dict(rpm_validada=rpm, estado_medicion=estado,
            antiguedad_us=1500000, modo=modo, motor_encendido=motor, pid_estado='CONTROLANDO'))

    def terminar_primero(self):
        self.confirmar()
        self.ronda.evento('ENSAYO_PID_INICIO', 8, 1000)
        self.datos(200, modo='PID')
        self.ronda.evento('ENSAYO_PID_FIN_PARADA', 8, 2000)

    def test_orden_confirmaciones_y_reposo_antes_de_segunda_corrida(self):
        self.assertEqual(self.ordenes[0], 'periodo20')
        self.assertNotIn('auto_pid', self.ordenes)
        self.terminar_primero()
        self.datos()
        for _ in range(29):
            self.reloj.avanzar()
            self.datos()
            self.ronda.actualizar()
        self.assertNotIn('periodo50', self.ordenes)
        self.reloj.avanzar(.2)
        self.datos()
        self.ronda.actualizar()
        self.assertIn('periodo50', self.ordenes)
        self.assertEqual(self.ordenes.count('auto_pid'), 1)
        self.confirmar()
        self.assertEqual(self.ordenes.count('auto_pid'), 2)
        self.ronda.evento('ENSAYO_PID_INICIO', 9, 6000)
        self.ronda.evento('ENSAYO_PID_FIN_BAJA_RPM', 9, 7000)
        self.assertTrue(self.ronda.activa)
        self.datos()
        self.assertFalse(self.ronda.activa)
        self.assertEqual(self.ronda.fase, 'COMPLETADA')
        self.assertEqual([c['numero'] for c in self.ronda.corridas], [8, 9])
        self.assertEqual([c['periodo_ms'] for c in self.ronda.corridas], [20, 50])

    def test_sin_reposo_no_avanza_y_los_huecos_no_cuentan_como_reposo(self):
        self.terminar_primero()
        for _ in range(40):
            self.reloj.avanzar()
            self.datos(600)
            self.ronda.actualizar()
        self.assertNotIn('periodo50', self.ordenes)
        self.datos(50)
        self.reloj.avanzar(2)
        self.ronda.actualizar()
        self.assertFalse(self.ronda.activa)
        self.assertIn('diagnóstico', self.ronda.motivo)
        self.assertNotIn('periodo50', self.ordenes)

    def test_parada_inferida_necesita_medicion_baja_previa(self):
        self.terminar_primero()
        self.datos(float('nan'), estado='SIN_SENAL')
        self.assertIsNotNone(self.ronda.reposo_desde)
        self.assertEqual(self.ronda.corridas[0]['criterio_reanudacion'], 'PARADA_INFERIDA')
        self.ronda.ultima_rpm = 900
        self.datos(float('nan'), estado='SIN_SENAL')
        self.assertIsNone(self.ronda.reposo_desde)

    def test_fallo_cancelacion_reinicio_y_rechazo_impiden_segundo_ensayo(self):
        for tipo in ('FALLO_MEDICION', 'ENSAYO_CANCELADO', 'REINICIO',
                     'PID_GANANCIA_RECHAZADA', 'PID_PERIODO_RECHAZADO'):
            with self.subTest(tipo=tipo):
                ordenes = []
                r = RondaPeriodos(ordenes.append, lambda _: None, self.reloj)
                r.iniciar('x', CONFIG)
                r.evento(tipo, 1, 100)
                r.evento('ENSAYO_PID_FIN_PARADA', 1, 1000)
                self.assertFalse(r.activa)
                self.assertEqual(r.fase, 'INTERRUMPIDA')
                self.assertEqual(ordenes[-1], 'cancelar')
                self.assertNotIn('periodo50', ordenes)

    def test_confirmacion_incorrecta_y_timeout_no_arrancan_motor(self):
        self.ronda.evento('PID_PERIODO_US', 50000, 100)
        self.assertFalse(self.ronda.activa)
        self.assertNotIn('auto_pid', self.ordenes)
        self.setUp()
        for _ in range(60):
            self.reloj.avanzar()
            self.datos(0, modo='REPOSO')
            self.ronda.actualizar()
        self.assertEqual(self.ronda.fase, 'INTERRUMPIDA')
        self.assertNotIn('auto_pid', self.ordenes)

    def test_error_al_guardar_no_inicia_corrida(self):
        ordenes = []
        def fallo(_): raise OSError('sin espacio')
        r = RondaPeriodos(ordenes.append, fallo, self.reloj)
        r.iniciar('x', CONFIG)
        self.assertFalse(r.activa)
        self.assertEqual(ordenes, ['cancelar'])


class PuertoRonda:
    """Responde al protocolo real y genera dos bajadas ficticias de un segundo."""
    in_waiting = 1
    def __init__(self):
        self.partes = deque([b'#READY: UART simulada\n'])
        self.ordenes = []
        self.reloj = Reloj()
        self.periodo = 20000
        self.modo = 'REPOSO'
        self.numero = 0
        self.inicio = 0
        self.terminando = False
        self.rpm = 0

    def evento(self, tipo, valor):
        self.partes.append(f'#EVENT,{round(self.reloj.t * 1000)},{tipo},{valor}\n'.encode())

    def write(self, datos):
        self.ordenes.append(datos.decode().strip())
        c = self.ordenes[-1]
        if c in ('periodo20', 'periodo50'):
            self.periodo = int(c[7:]) * 1000
            self.evento('PID_PERIODO_US', self.periodo)
        elif c == 'periodo_pid': self.evento('PID_PERIODO_US', self.periodo)
        elif c in ('perfil', 'perfil_1300'): self.evento('PERFIL_INICIO_RPM', 1300)
        elif c == 'ganancias':
            for k, v in (('KP', 5000), ('KI', 4000), ('KD', 0)):
                self.evento('PID_' + k + '_X1000000', v)
        elif c.startswith(('kp', 'ki', 'kd')):
            self.evento('PID_' + c[:2].upper() + '_X1000000', round(float(c[2:]) * 1e6))
        elif c == 'curva_lineal': self.evento('REFERENCIA_TIPO', 0)
        elif c == 'tiempo1000': self.evento('ENSAYO_DURACION_MS', 1000)
        elif c == 'auto_pid':
            self.numero += 1
            self.modo = 'PID'
            self.inicio = self.reloj.t
            self.evento('PID_PERIODO_US', self.periodo)
            self.evento('ENSAYO_PID_INICIO', self.numero)
            self.evento('ENSAYO_DURACION_MS', 1000)
            self.evento('RPM_INICIAL_X100', 130000)
        elif c == 'cancelar':
            self.modo = 'CANCELADO'
            self.evento('ENSAYO_CANCELADO', self.numero)

    def read(self, cantidad):
        time.sleep(.002)
        if self.partes: return self.partes.popleft()
        self.reloj.avanzar()
        t = round((self.reloj.t - self.inicio) * 1000)
        referencia = max(0, 1300 * (1 - t / 1000)) if self.modo == 'PID' else 0
        self.rpm = referencia + (5 if self.periodo == 20000 else 10) if self.modo == 'PID' else 50
        if self.modo == 'PID' and t >= 1000:
            self.evento('ENSAYO_PID_FIN_PARADA', self.numero)
            self.modo = 'FINALIZADO'
        d = dict.fromkeys(ENCABEZADO_DIAGNOSTICO, '0')
        d.update(tiempo_ms=round(self.reloj.t * 1000), tiempo_ensayo_ms=max(0, t),
                 modo=self.modo, motor_encendido=0, rpm_validada=self.rpm,
                 referencia_rpm=referencia, error_rpm=self.rpm - referencia,
                 estado_medicion='RECIENTE', pid_estado='CONTROLANDO')
        return ('#DIAG,' + ','.join(str(d[k]) for k in ENCABEZADO_DIAGNOSTICO) + '\n').encode()

    def flush(self): pass
    def close(self): pass


class PuertoRegiones(PuertoRonda):
    def __init__(self):
        super().__init__()
        self.regional = 0
        self.modos_ensayados = []

    def informar_regiones(self):
        self.evento('PID_REGION_MODO', self.regional)
        self.evento('PID_REGION_UMBRAL_RPM', 800)
        self.evento('PID_REGION_BANDA_RPM', 50)
        for zona in ('ALTA', 'BAJA'):
            for ganancia, valor in (('KP', 5000), ('KI', 8000 if zona == 'BAJA' else 4000), ('KD', 0)):
                self.evento(f'PID_{zona}_{ganancia}_X1000000', valor)

    def write(self, datos):
        from antibloqueo_panel import CAMPOS
        comando = datos.decode().strip()
        super().write(datos)
        if comando == 'antibloqueo':
            self.evento('AB_CFG_INICIO', 1)
            for campo, (_, _, defecto) in CAMPOS.items():
                self.evento('AB_CFG_' + campo.upper(), defecto)
            self.evento('AB_CFG_FIN', 1)
        elif comando in ('regiones', 'region_off', 'region_on'):
            if comando != 'regiones':
                self.regional = int(comando == 'region_on')
            self.informar_regiones()
        elif comando == 'auto_pid':
            self.modos_ensayados.append(self.regional)


class PruebasIntegracionRonda(unittest.TestCase):
    def esperar(self, condicion):
        limite = time.monotonic() + 5
        while not condicion() and time.monotonic() < limite: time.sleep(.005)
        self.assertTrue(condicion())

    def test_cancelar_elimina_ordenes_de_preparacion_pendientes(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = Banco(tmp)
            banco.carpeta = tmp
            banco.fuente = 'ESP32'
            banco.hilo = SimpleNamespace(is_alive=lambda: True)
            banco.diagnosticado = time.monotonic()
            banco.ultimo = dict(modo='REPOSO', motor_encendido=0)
            banco.ganancias_pid = dict(kp=.005, ki=.004, kd=0)
            banco.perfil_inicio_rpm = 1300
            with self.assertRaisesRegex(ValueError, 'confirmación'):
                banco.iniciar_ronda(CONFIG)
            banco.periodo_pid_us = 20000
            banco.iniciar_ronda(CONFIG)
            self.assertEqual(banco.ordenes.qsize(), 7)
            banco.enviar('cancelar')
            self.assertEqual(banco.ordenes.qsize(), 1)
            self.assertEqual(banco.ordenes.get_nowait(), 'cancelar')
            self.assertFalse(banco.ronda.activa)
            banco.ronda.evento('ENSAYO_PID_FIN_PARADA', 1, 1000)
            self.assertTrue(banco.ordenes.empty())
            estado = json.loads(next(Path(tmp).glob('ronda_periodos_*.json')).read_text())
            self.assertEqual(estado['fase'], 'INTERRUMPIDA')

    def test_corte_uart_aborta_y_envia_cancelacion_sin_segunda_corrida(self):
        class PuertoCortado(PuertoRonda):
            def read(self, cantidad):
                if self.numero and self.reloj.t - self.inicio >= .3:
                    raise OSError('corte UART simulado')
                return super().read(cantidad)
        with tempfile.TemporaryDirectory() as tmp:
            puerto = PuertoCortado()
            banco = Banco(tmp)
            try:
                with patch.dict(sys.modules, {'serial': SimpleNamespace(Serial=lambda *a, **k: puerto)}):
                    banco.iniciar(dict(fuente='ESP32', puerto='UART-simulada'))
                self.esperar(lambda: banco.periodo_pid_us == 20000 and len(banco.ganancias_pid) == 3 and banco.diagnosticado is not None)
                banco.ronda.reloj = puerto.reloj
                banco.iniciar_ronda(CONFIG)
                self.esperar(lambda: banco.estado == 'DESCONECTADO')
                self.assertEqual(banco.ronda.fase, 'INTERRUMPIDA')
                self.assertEqual(puerto.ordenes.count('auto_pid'), 1)
                self.assertNotIn('periodo50', puerto.ordenes)
                self.assertEqual(puerto.ordenes[-1], 'cancelar')
            finally:
                banco.desconectar()

    def test_ronda_regional_alterna_seis_corridas_y_muestra_resultados(self):
        from PySide6.QtWidgets import QApplication, QTableWidget
        from escritorio.ventana import VentanaBanco

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            puerto = PuertoRegiones()
            banco = Banco(tmp)
            ventana = None
            try:
                with patch.dict(sys.modules, {'serial': SimpleNamespace(Serial=lambda *a, **kw: puerto)}):
                    banco.iniciar(dict(fuente='ESP32', puerto='UART-simulada'))
                self.esperar(lambda: banco.antibloqueo is not None and banco.diagnosticado is not None)
                banco.ronda_regiones.reloj = puerto.reloj
                ventana = VentanaBanco(banco, temporizadores=False)
                ventana.duracion.setValue(1)
                ventana.boton_ronda_regiones.click()
                self.assertTrue(banco.ronda_regiones.activa, ventana.aviso.text())
                with self.assertRaisesRegex(ValueError, 'ronda'):
                    banco.enviar('region_off')
                limite = time.monotonic() + 6
                while ventana.visor_ronda_regiones is None and time.monotonic() < limite:
                    ventana.actualizar()
                    app.processEvents()
                    time.sleep(.005)
                self.assertEqual(banco.ronda_regiones.fase, 'COMPLETADA', banco.ronda_regiones.motivo)
                self.assertEqual(puerto.modos_ensayados, [0, 1] * 3)
                self.assertEqual(puerto.regional, 0)
                self.assertIsNotNone(ventana.visor_ronda_regiones, ventana.aviso.text())
                tabla = ventana.visor_ronda_regiones.findChild(QTableWidget)
                self.assertEqual(tabla.rowCount(), 6)
                self.assertEqual([tabla.item(i, 2).text() for i in range(6)], ['Fijas', 'Regional'] * 3)
                self.assertEqual([tabla.item(i, 4).text() for i in range(6)], ['5,00'] * 6)
                self.assertEqual([tabla.item(i, 6).text() for i in range(6)], ['100,0 %'] * 6)
                carpeta = Path(banco.carpeta)
                informe = json.loads(next(carpeta.glob('comparacion_regiones_*.json')).read_text())
                self.assertEqual(informe['ronda']['configuracion']['periodo_ms'], 20)
                self.assertEqual(len(informe['filas']), 6)
            finally:
                banco.desconectar()
                if ventana is not None:
                    if ventana.visor_ronda_regiones is not None:
                        ventana.visor_ronda_regiones.close()
                    ventana.close()

    def test_uart_captura_agrupacion_y_resultados_automaticos(self):
        from PySide6.QtWidgets import QApplication
        from escritorio.ventana import VentanaBanco
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            puerto = PuertoRonda()
            banco = Banco(tmp)
            ventana = None
            try:
                with patch.dict(sys.modules, {'serial': SimpleNamespace(Serial=lambda *a, **k: puerto)}):
                    banco.iniciar(dict(fuente='ESP32', puerto='UART-simulada'))
                self.esperar(lambda: banco.periodo_pid_us == 20000 and len(banco.ganancias_pid) == 3 and banco.diagnosticado is not None)
                banco.ronda.reloj = puerto.reloj
                ventana = VentanaBanco(banco, temporizadores=False)
                ventana.duracion.setValue(1)
                ventana.iniciar_ronda()
                self.assertTrue(banco.ronda.activa)
                # Una configuración externa no puede alterar las condiciones de la pareja.
                with self.assertRaisesRegex(ValueError, 'ronda'):
                    banco.enviar('kp0.02')
                limite = time.monotonic() + 6
                while (banco.ronda.fase != 'COMPLETADA' or ventana._trabajos or ventana.comparador is None) and time.monotonic() < limite:
                    ventana.actualizar()
                    app.processEvents()
                    time.sleep(.005)
                self.assertEqual(banco.ronda.fase, 'COMPLETADA', banco.ronda.motivo)
                self.assertEqual(puerto.ordenes.count('auto_pid'), 2)
                self.assertLess(puerto.ordenes.index('periodo20'), puerto.ordenes.index('periodo50'))
                self.assertIsNotNone(ventana.comparador)
                self.assertIsNotNone(ventana.comparador.resultado)
                self.assertEqual([c['periodo_ms'] for c in banco.ronda.corridas], [20, 50])
                carpeta = Path(banco.carpeta)
                grupo = json.loads(next(carpeta.glob('ronda_periodos_*.json')).read_text())
                self.assertEqual(grupo['fase'], 'COMPLETADA')
                exportado = json.loads(next(carpeta.glob('comparacion_ronda_*.json')).read_text())
                self.assertGreater(exportado['comparacion']['muestras_comunes'], 0)
                ensayos = cargar_captura(carpeta)
                self.assertEqual(len(ensayos), 2)
                self.assertAlmostEqual(comparar(*ensayos)['metricas'][0]['mae'], 5)
                self.assertAlmostEqual(comparar(*ensayos)['metricas'][1]['mae'], 10)
                ventana.comparador.grab().save('/tmp/freno-ronda-resultados.png')
            finally:
                banco.desconectar()
                if ventana:
                    if ventana.comparador: ventana.comparador.close()
                    ventana.close()
