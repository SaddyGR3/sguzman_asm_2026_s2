"""Pruebas de la ventana nativa sin abrir puertos ni controlar hardware."""
import copy
import csv
import importlib.util
import json
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace

if importlib.util.find_spec('PySide6') is None:
    raise unittest.SkipTest('La interfaz de escritorio requiere PySide6')
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication, QFileDialog, QScrollArea
from escritorio.ventana import SeccionPlegable, VentanaBanco
from panel_frenado import Banco, DestinoCSV, validar_comando
from registrar_ensayo import Registro
import banco_frenado


class BancoFalso:
    def __init__(self):
        self.secuencia = 0
        self.ordenes = []
        self.desconexiones = 0
        self.estado = dict(activo=False, fuente='SIN CONEXION', ultimo={}, historia=[],
                           eventos=[], curva='lineal', carpeta='', sensor={})

    def estado_actual(self):
        return copy.deepcopy(self.estado)

    def enviar(self, comando):
        self.ordenes.append(comando)

    def desconectar(self):
        self.desconexiones += 1
        self.estado['activo'] = False

    def iniciar(self, opciones):
        raise OSError('Puerto de prueba no disponible')


class PruebasEscritorio(unittest.TestCase):
    def test_lanzador_aisla_tema_gnome_sin_clave(self):
        if sys.platform != 'linux':
            self.skipTest('El complemento GTK solo aplica en Linux')
        from PySide6.QtCore import QLibraryInfo
        origen = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath))
        if not (origen / 'platformthemes' / 'libqgtk3.so').is_file():
            self.skipTest('El complemento GTK no esta instalado')
        anteriores = QApplication.libraryPaths()
        with patch.dict(os.environ, {'XDG_CURRENT_DESKTOP': 'GNOME'}), patch.object(
                banco_frenado.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='overrides\n')):
            temporal = banco_frenado.aislar_tema_gnome_incompatible()
        try:
            self.assertIsNotNone(temporal)
            ruta = Path(QApplication.libraryPaths()[0])
            self.assertTrue((ruta / 'platforms').is_dir())
            self.assertFalse((ruta / 'platformthemes').exists())
        finally:
            QApplication.setLibraryPaths(anteriores)
            if temporal:
                temporal.cleanup()

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def esperar(self, condicion, ventana=None, segundos=6):
        limite = time.monotonic() + segundos
        while time.monotonic() < limite:
            self.app.processEvents()
            if ventana:
                ventana.actualizar()
            if condicion():
                return
            time.sleep(.01)
        raise AssertionError('La ventana no llegó al estado esperado')

    def crear(self, banco=None):
        ventana = VentanaBanco(banco=banco or BancoFalso(), busqueda=lambda: {'puertos': []}, temporizadores=False)
        self.addCleanup(self.limpiar, ventana)
        return ventana

    def limpiar(self, ventana):
        self.esperar(lambda: not ventana._trabajos, segundos=8)
        ventana._espera_cancelacion = None
        if isinstance(ventana.banco, BancoFalso):
            ventana.banco.estado['activo'] = False
            ventana.banco.estado['ultimo'] = {}
        else:
            ventana.banco.desconectar()
        ventana.close()
        self.app.processEvents()

    def test_tarjeta_error_resumen_persistencia_y_reinicio(self):
        from test_resumen_ensayo import receptor, diagnostico
        banco = Banco('.')
        registro = receptor(banco)
        ventana = self.crear(banco)
        registro.procesar('#EVENT,0,ENSAYO_PID_INICIO,18')
        diagnostico(registro, -10, 1000)
        ventana.actualizar()
        self.assertEqual(ventana.valores['error_rpm'].text(), '-10')
        self.assertEqual(ventana.unidades['error_rpm'].text(), 'medida − referencia')
        diagnostico(registro, 20, 500)
        diagnostico(registro, 999, 300)
        registro.procesar('#EVENT,6000,ENSAYO_PID_FIN_PARADA,18')
        ventana.actualizar()
        self.assertEqual(ventana.valores['error_rpm'].text(), '2.5 %')
        self.assertEqual(ventana.valores['error_rpm'].styleSheet(), '')
        self.assertEqual(ventana.unidades['error_rpm'].text(), 'error promedio · ensayo PID #18')
        self.assertIn('ensayo PID #18 · error promedio 2.5 % · RMSE 15.8 RPM', ventana.eventos.toPlainText())
        diagnostico(registro, 999, 0, modo='FINALIZADO')
        ventana.actualizar()
        self.assertEqual(ventana.valores['error_rpm'].text(), '2.5 %')
        registro.procesar('#EVENT,7000,ENSAYO_FIJO_INICIO,19')
        diagnostico(registro, 7, 900, modo='FIJO')
        ventana.actualizar()
        self.assertEqual(ventana.valores['error_rpm'].text(), '7')
        self.assertEqual(ventana.unidades['error_rpm'].text(), 'medida − referencia')
        registro.procesar('#EVENT,8000,ENSAYO_FIJO_INICIO,20')
        registro.procesar('#EVENT,9000,ENSAYO_FIN_DURACION,20')
        ventana.actualizar()
        self.assertEqual(ventana.valores['error_rpm'].text(), '—')
        self.assertIn('ensayo FIJO #20', ventana.unidades['error_rpm'].text())

    def test_perfil_confirmacion_borrador_y_bloqueo(self):
        banco = BancoFalso()
        banco.estado.update(activo=True, fuente='ESP32', ultimo={'modo': 'REPOSO'})
        ventana = self.crear(banco)
        self.assertIn('sin confirmar', ventana.estado_perfil.text())
        ventana.perfil.setCurrentIndex(1)
        self.assertIn('Sin enviar', ventana.estado_envio_perfil.text())
        banco.estado.update(perfil_inicio_rpm=1100, confirmacion_perfil=1)
        ventana.actualizar()
        self.assertEqual(ventana.perfil.currentData(), 1100)
        self.assertIn('1200 RPM', ventana.ayuda_perfil.text())
        self.assertIn('1100 RPM', ventana.estado_perfil.text())
        ventana.perfil.setCurrentIndex(0)
        ventana.actualizar()
        self.assertIn('Sin enviar', ventana.estado_envio_perfil.text())
        ventana.boton_perfil.click()
        self.assertEqual(banco.ordenes, ['perfil_1300'])
        self.assertIn('1100 RPM', ventana.estado_perfil.text())
        banco.estado.update(perfil_inicio_rpm=1300, confirmacion_perfil=2)
        ventana.actualizar()
        self.assertEqual(ventana.estado_envio_perfil.text(), 'Perfil confirmado.')
        self.assertIn('1400 RPM', ventana.ayuda_perfil.text())
        for modo in ('PREPARACION', 'DESCENSO_LIBRE', 'FIJO', 'PID'):
            banco.estado['ultimo']['modo'] = modo
            ventana.actualizar()
            self.assertFalse(ventana.boton_perfil.isEnabled())
            self.assertFalse(ventana.perfil.isEnabled())
            ventana.enviar_perfil()
        self.assertEqual(banco.ordenes, ['perfil_1300'])
        banco.estado.update(perfil_inicio_rpm=None, confirmacion_perfil=None)
        ventana.actualizar()
        banco.estado.update(perfil_inicio_rpm=1100, confirmacion_perfil=1)
        ventana.actualizar()
        self.assertEqual(ventana.perfil.currentData(), 1100)

    def test_perfil_parser_y_validacion(self):
        banco = Banco('.')
        self.assertIsNone(banco.estado_actual()['perfil_inicio_rpm'])
        for comando in ('perfil', 'perfil_1300', 'perfil_1100'):
            self.assertEqual(validar_comando(comando), comando)
        for comando in ('perfil_1200', 'perfil_1100x'):
            with self.assertRaises(ValueError):
                validar_comando(comando)
        for valor in ('1100', '1300'):
            banco.fila('eventos', ['0', 'PERFIL_INICIO_RPM', valor])
            self.assertEqual(banco.estado_actual()['perfil_inicio_rpm'], int(valor))
        for valor in ('1200', 'nan'):
            banco.fila('eventos', ['0', 'PERFIL_INICIO_RPM', valor])
            self.assertEqual(banco.estado_actual()['perfil_inicio_rpm'], 1300)
        banco.fila('eventos', ['0', 'PERFIL_CAMBIO_RECHAZADO', '1100'])
        self.assertEqual(banco.estado_actual()['perfil_inicio_rpm'], 1300)

    def test_ganancias_pid_envio_confirmacion_y_bloqueo(self):
        banco = BancoFalso()
        banco.estado.update(activo=True, fuente='ESP32', ultimo={'modo': 'REPOSO'})
        ventana = self.crear(banco)
        self.assertIn('sin confirmar', ventana.estado_ganancias_pid.text())
        for clave, defecto, maximo in (('kp', .005, .1), ('ki', .004, .1), ('kd', 0, .01)):
            campo = ventana.ganancias_pid[clave]
            self.assertEqual(campo.value(), defecto)
            self.assertEqual((campo.minimum(), campo.maximum(), campo.decimals()), (0, maximo, 6))
        ventana.ganancias_pid['kp'].setValue(.006)
        ventana.ganancias_pid['kd'].setValue(.0005)
        ventana.boton_ganancias_pid.click()
        self.assertEqual(banco.ordenes, ['kp0.006000', 'ki0.004000', 'kd0.000500'])
        self.assertIn('sin confirmar', ventana.estado_ganancias_pid.text())
        banco.estado['ganancias_pid'] = dict(kp=.005, ki=.004, kd=.0005)
        ventana.actualizar()
        self.assertIn('Kp 0.005000', ventana.estado_ganancias_pid.text())
        self.assertIn('Kd 0.000500', ventana.estado_ganancias_pid.text())
        self.assertNotIn('0.006000', ventana.estado_ganancias_pid.text())
        banco.ordenes.clear()
        for modo in ('PREPARACION', 'DESCENSO_LIBRE', 'FIJO', 'PID'):
            banco.estado['ultimo']['modo'] = modo
            ventana.actualizar()
            self.assertFalse(ventana.boton_ganancias_pid.isEnabled())
            ventana.boton_ganancias_pid.click()
            ventana.enviar_ganancias_pid()  # La funcion tambien se protege de un estado desactualizado.
            self.assertEqual(banco.ordenes, [])
        banco.estado['ultimo']['modo'] = 'FINALIZADO'
        ventana.actualizar()
        self.assertTrue(ventana.boton_ganancias_pid.isEnabled())
        banco.estado['fuente'] = 'SIMULACION'
        ventana.actualizar()
        self.assertFalse(ventana.boton_ganancias_pid.isEnabled())

    def test_confirmaciones_sincronizan_campos_y_preservan_borradores(self):
        banco = BancoFalso()
        banco.estado.update(activo=True, fuente='ESP32', ultimo={'modo': 'REPOSO'},
            ganancias_pid=dict(kp=.010, ki=.008, kd=.0005),
            confirmaciones_ganancias_pid=dict(kp=1, ki=2, kd=3))
        ventana = self.crear(banco)
        for clave, valor in banco.estado['ganancias_pid'].items():
            self.assertEqual(ventana.ganancias_pid[clave].value(), valor)
        self.assertEqual(ventana.estado_envio_ganancias_pid.text(), 'Ganancias confirmadas.')
        ventana.ganancias_pid['kp'].setValue(.02)
        self.assertIn('Sin enviar', ventana.estado_envio_ganancias_pid.text())
        self.assertIn('Kp', ventana.estado_envio_ganancias_pid.text())
        for _ in range(3): ventana.actualizar()
        self.assertEqual(ventana.ganancias_pid['kp'].value(), .02)
        # Confirmar otra ganancia no borra el borrador de Kp.
        banco.estado['ganancias_pid']['ki'] = .009
        banco.estado['confirmaciones_ganancias_pid']['ki'] = 4
        ventana.actualizar()
        self.assertEqual(ventana.ganancias_pid['ki'].value(), .009)
        self.assertEqual(ventana.ganancias_pid['kp'].value(), .02)
        # Una nueva confirmacion de Kp actualiza incluso si el valor confirmado se repite.
        banco.estado['confirmaciones_ganancias_pid']['kp'] = 5
        ventana.actualizar()
        self.assertEqual(ventana.ganancias_pid['kp'].value(), .01)
        self.assertNotIn('Sin enviar', ventana.estado_envio_ganancias_pid.text())
        self.assertEqual(banco.ordenes, [])

    def test_confirmacion_con_foco_no_borra_edicion(self):
        banco = BancoFalso()
        banco.estado.update(activo=True, fuente='ESP32', ultimo={'modo': 'REPOSO'},
            ganancias_pid=dict(kp=.01, ki=.004, kd=0),
            confirmaciones_ganancias_pid=dict(kp=1, ki=2, kd=3))
        ventana = self.crear(banco)
        ventana.show()
        ventana.activateWindow()
        ventana.grupo_ganancias_pid.boton.setChecked(True)
        campo = ventana.ganancias_pid['kp']
        campo.setFocus()
        self.app.processEvents()
        self.assertTrue(campo.hasFocus() or campo.lineEdit().hasFocus())
        campo.setValue(.012345)
        campo.lineEdit().setText('0.0123')
        texto = campo.lineEdit().text()
        banco.estado['ganancias_pid'].update(kp=.03, ki=.009)
        banco.estado['confirmaciones_ganancias_pid'].update(kp=4, ki=5)
        ventana.actualizar()
        self.assertEqual(campo.lineEdit().text(), texto)
        self.assertEqual(ventana.ganancias_pid['ki'].value(), .009)
        self.assertIn('Kp 0.030000', ventana.estado_ganancias_pid.text())
        self.assertIn('Sin enviar', ventana.estado_envio_ganancias_pid.text())
        ventana.boton_estado.setFocus()
        self.app.processEvents()
        ventana.actualizar()
        self.assertAlmostEqual(campo.value(), .0123)
        self.assertIn('Sin enviar', ventana.estado_envio_ganancias_pid.text())
        banco.estado['ganancias_pid']['kp'] = .025
        banco.estado['confirmaciones_ganancias_pid']['kp'] = 6
        ventana.actualizar()
        self.assertEqual(campo.value(), .025)
        self.assertNotIn('Sin enviar', ventana.estado_envio_ganancias_pid.text())

    def test_reconexion_sincroniza_aunque_placa_conserve_ganancias(self):
        banco = BancoFalso()
        banco.estado.update(activo=True, fuente='ESP32', ultimo={'modo': 'REPOSO'},
            ganancias_pid=dict(kp=.01, ki=.004, kd=0))
        ventana = self.crear(banco)
        ventana.ganancias_pid['kp'].setValue(.02)
        banco.estado['ganancias_pid'] = {}
        ventana.actualizar()
        self.assertIn('Esperando', ventana.estado_envio_ganancias_pid.text())
        banco.estado['ganancias_pid'] = dict(kp=.01, ki=.004, kd=0)
        ventana.actualizar()
        self.assertEqual(ventana.ganancias_pid['kp'].value(), .01)
        self.assertEqual(ventana.estado_envio_ganancias_pid.text(), 'Ganancias confirmadas.')

    def test_conexion_consulta_ganancias_sin_enviar_campos(self):
        banco = BancoFalso()
        def abrir(opciones):
            banco.estado.update(activo=True, fuente='ESP32', ultimo={'modo': 'REPOSO'}, ganancias_pid={})
        banco.iniciar = abrir
        ventana = self.crear(banco)
        ventana.puerto.setCurrentText('puerto-ficticio')
        ventana.ganancias_pid['kp'].setValue(.02)
        ventana.conectar()
        self.esperar(lambda: not ventana._trabajos)
        self.assertEqual(banco.ordenes, ['ganancias', 'perfil', 'periodo_pid', 'antibloqueo'])
        self.assertIn('sin confirmar', ventana.estado_ganancias_pid.text())

    def test_ganancias_parser_estado_y_csv(self):
        banco = Banco('/tmp/no-usado')
        archivo = io.StringIO()
        registro = Registro(io.StringIO(), DestinoCSV(archivo, 'eventos', banco), silencioso=True)
        self.assertEqual(banco.estado_actual()['ganancias_pid'], {})
        for clave, valor in (('KP', 6000), ('KI', 4000), ('KD', 500)):
            registro.procesar(f'#EVENT,100,PID_{clave}_X1000000,{valor}')
        self.assertEqual(banco.estado_actual()['ganancias_pid'], dict(kp=.006, ki=.004, kd=.0005))
        anteriores = banco.estado_actual()['confirmaciones_ganancias_pid']
        registro.procesar('#EVENT,100,PID_KP_X1000000,6000')
        actuales = banco.estado_actual()['confirmaciones_ganancias_pid']
        self.assertGreater(actuales['kp'], anteriores['kp'])
        self.assertEqual(actuales['ki'], anteriores['ki'])
        registro.procesar('#EVENT,101,PID_GANANCIA_RECHAZADA,0')
        self.assertEqual(banco.estado_actual()['ganancias_pid']['kp'], .006)
        for clave in ('KP', 'KI', 'KD'):
            self.assertIn('PID_' + clave + '_X1000000', archivo.getvalue())
        self.assertIn('PID_GANANCIA_RECHAZADA', archivo.getvalue())
        # La confirmacion no depende de que el evento siga visible en el historial.
        for i in range(200): banco.evento('Otro evento')
        self.assertEqual(banco.estado_actual()['ganancias_pid']['kd'], .0005)

    def test_arranque_usb_consulta_y_guarda_ganancias(self):
        class PuertoFalso:
            in_waiting = 1
            def __init__(self):
                self.ordenes = []
                self.partes = [b'#READY: firmware de prueba\n']
            def write(self, datos):
                self.ordenes.append(datos)
                if datos == b'antibloqueo\n':
                    from antibloqueo_panel import CAMPOS
                    lineas = ['#EVENT,-1,AB_CFG_INICIO,1']
                    lineas += [f'#EVENT,-1,AB_CFG_{k.upper()},{v[2]}' for k, v in CAMPOS.items()]
                    self.partes.append(('\n'.join(lineas) + '\n#EVENT,-1,AB_CFG_FIN,1\n').encode())
                if datos == b'periodo_pid\n':
                    self.partes.append(b'#EVENT,-1,PID_PERIODO_US,50000\n')
                if datos == b'perfil\n':
                    self.partes.append(b'#EVENT,-1,PERFIL_INICIO_RPM,1100\n')
                if datos == b'ganancias\n':
                    self.partes.append(b'#EVENT,-1,PID_KP_X1000000,5000\n'
                        b'#EVENT,-1,PID_KI_X1000000,4000\n#EVENT,-1,PID_KD_X1000000,500\n')
            def flush(self): pass
            def close(self): pass
            def read(self, cantidad):
                if self.partes: return self.partes.pop(0)
                time.sleep(.01)
                return b''
        puerto = PuertoFalso()
        with tempfile.TemporaryDirectory() as temporal:
            banco = Banco(temporal)
            falso = SimpleNamespace(Serial=lambda *args, **kwargs: puerto)
            try:
                with patch.dict(sys.modules, {'serial': falso}):
                    banco.iniciar(dict(fuente='ESP32', puerto='ficticio'))
                self.esperar(lambda: banco.estado_actual()['ganancias_pid'].get('kd') == .0005)
                self.esperar(lambda: banco.estado_actual()['perfil_inicio_rpm'] == 1100)
                self.esperar(lambda: banco.estado_actual()['periodo_pid_us'] == 50000)
                self.esperar(lambda: banco.estado_actual()['antibloqueo'] is not None)
                self.assertEqual(banco.estado_actual()['antibloqueo']['modo'], 1)
                self.assertEqual(puerto.ordenes, [b'ganancias\n', b'perfil\n', b'periodo_pid\n', b'antibloqueo\n'])
                # Los valores provienen de los eventos de la placa y se guardan en la captura.
                banco.desconectar()
                archivo = Path(banco.carpeta) / 'eventos_1.csv'
                self.assertIn('PID_KD_X1000000,500', archivo.read_text())
                self.assertIn('PID_PERIODO_US,50000', archivo.read_text())
                self.assertIn('AB_CFG_MODO,1', archivo.read_text())
                self.assertIsNone(banco.estado_actual()['antibloqueo'])
                # Al volver a conectar no conservar confirmaciones de la sesion anterior.
                puerto.partes.clear()
                with patch.dict(sys.modules, {'serial': falso}):
                    banco.iniciar(dict(fuente='ESP32', puerto='ficticio'))
                self.assertEqual(banco.estado_actual()['ganancias_pid'], {})
                self.assertIsNone(banco.estado_actual()['periodo_pid_us'])
                self.assertIsNone(banco.estado_actual()['perfil_inicio_rpm'])
            finally:
                banco.desconectar()

    def test_validacion_comandos_ganancias(self):
        for comando in ('ganancias', 'kp0.005000', 'ki0', 'kd0.0005', 'kp0.1', 'ki0.1', 'kd0.01', 'kd5e-4'):
            self.assertEqual(validar_comando(comando), comando)
        for comando in ('kp-1', 'kinan', 'kdinf', 'kp0.100001', 'ki0.100001', 'kd0.010001', 'kp', 'kd.001x', 'kd0\npreparar'):
            with self.assertRaises(ValueError): validar_comando(comando)

    def test_seleccion_usb_no_abre_ni_elige_entre_varios(self):
        ventana = self.crear()
        ventana.mostrar_puertos({'puertos': ['/dev/ttyUSB0']})
        self.assertEqual(ventana.puerto.currentText(), '/dev/ttyUSB0')
        ventana.mostrar_puertos({'puertos': ['/dev/ttyUSB1', '/dev/ttyUSB2']})
        self.assertEqual(ventana.puerto.currentText(), '')
        ventana.puerto.setCurrentText('/dev/ttyUSB2')
        ventana.mostrar_puertos({'puertos': ['/dev/ttyUSB1', '/dev/ttyUSB2']})
        self.assertEqual(ventana.puerto.currentText(), '/dev/ttyUSB2')
        self.assertEqual(ventana.banco.ordenes, [])
        self.assertFalse(ventana.banco.estado['activo'])

    def test_distribucion_paralela_y_diagnostico_completo(self):
        ventana = self.crear()
        ventana.fuente.setCurrentIndex(1)
        ventana.show()
        secciones = {w.boton.text(): w.boton for w in ventana.findChildren(SeccionPlegable)}
        self.assertNotIn('Señal y temporización', secciones)
        self.assertNotIn('Velocidad y eventos', secciones)
        self.assertFalse(secciones['Antibloqueo'].isChecked())
        for ancho in (1080, 1440):
            ventana.resize(ancho, 940)
            self.app.processEvents()
            ganancias = list(ventana.ganancias.values())
            self.assertEqual(len({campo.y() for campo in ganancias}), 1)
            self.assertEqual([campo.x() for campo in ganancias], sorted(campo.x() for campo in ganancias))
            for campo in ganancias:
                self.assertGreater(campo.lineEdit().width(), 40)
            cajas = ventana.cajas_diagnostico
            posiciones = [caja.mapTo(ventana.paneles_diagnostico, caja.rect().topLeft()) for caja in cajas]
            self.assertEqual(len({pos.y() for pos in posiciones}), 1)
            self.assertLess(posiciones[0].x(), posiciones[1].x())
            self.assertLess(posiciones[1].x(), posiciones[2].x())
            self.assertEqual(len(ventana.etiquetas_diagnostico), 17)
            self.assertFalse(cajas[0].findChildren(QScrollArea))
            for etiqueta in ventana.etiquetas_diagnostico.values():
                self.assertTrue(cajas[0].rect().contains(etiqueta.geometry()))
        secciones['Ensayo automático'].click()
        self.assertFalse(ventana.boton_pid.isVisible())
        self.assertTrue(ventana.boton_cancelar.isVisible())
        self.assertTrue(ventana.graficas['velocidad'].isVisible())

    def test_error_conexion_libera_controles(self):
        ventana = self.crear()
        ventana.puerto.setCurrentText('/dev/puerto-de-prueba')
        ventana.conectar()
        self.esperar(lambda: not ventana._trabajos)
        self.assertIn('Puerto de prueba no disponible', ventana.aviso.text())
        self.assertTrue(ventana.boton_conectar.isEnabled())

    def test_exponencial_esp32(self):
        banco = BancoFalso()
        banco.estado.update(activo=True, fuente='ESP32', ultimo={'modo': 'REPOSO'}, curva=None)
        ventana = self.crear(banco)
        ventana.actualizar()
        self.assertTrue(ventana.curva.isEnabled())
        self.assertTrue(ventana.boton_curva.isEnabled())
        self.assertFalse(ventana.curva.model().item(ventana.curva.findData('coseno')).isEnabled())
        ventana.curva.setCurrentIndex(ventana.curva.findData('exponencial'))
        ventana.boton_curva.click()
        self.assertEqual(banco.ordenes[-1], 'curva_exponencial')
        banco.estado['curva'] = 'exponencial'
        ventana.actualizar()
        self.assertIn('Exponencial', ventana.estado_curva.text())
        banco.estado['ultimo']['modo'] = 'PID'
        ventana.actualizar()
        self.assertFalse(ventana.curva.isEnabled())
        self.assertFalse(ventana.boton_curva.isEnabled())

    def test_pausa_cero_y_limites(self):
        banco = BancoFalso()
        banco.estado.update(activo=True, fuente='ESP32', edad_diag_s=.1,
            ultimo=dict(modo='REPOSO', rpm_mostrada=0, cero_estimado=True,
                        estado_medicion='SIN_SENAL', motor_encendido=0),
            historia=[dict(t_pc_s=1, rpm_mostrada=0)])
        ventana = self.crear(banco)
        ventana.actualizar()
        self.assertEqual(ventana.valores['rpm_mostrada'].text(), '0')
        self.assertIn('estimado', ventana.unidades['rpm_mostrada'].text())
        self.assertEqual((ventana.angulo_fijo.minimum(), ventana.angulo_fijo.maximum()), (25, 45))
        self.assertTrue(ventana.curva.isEnabled())
        self.assertFalse(ventana.boton_pico.isEnabled())
        ventana.alternar_pausa()
        banco.estado['historia'].append(dict(t_pc_s=2, rpm_mostrada=50))
        banco.estado['ultimo']['rpm_mostrada'] = 50
        ventana.actualizar()
        self.assertEqual(ventana.valores['rpm_mostrada'].text(), '0')
        self.assertEqual(ventana.graficas['velocidad'].historia[-1]['t_pc_s'], 1)
        ventana.alternar_pausa()
        self.assertEqual(ventana.valores['rpm_mostrada'].text(), '50')
        self.assertEqual(ventana.graficas['velocidad'].historia[-1]['t_pc_s'], 2)
        ventana.cruda.setChecked(False)
        self.assertNotIn('rpm_cruda_grafica', [s[0] for s in ventana.graficas['velocidad'].series_visibles()])

    def test_ciclo_envia_duracion_y_no_cambia_lo_armado(self):
        banco = BancoFalso()
        banco.estado.update(activo=True, fuente='ESP32', ultimo={'modo': 'REPOSO'})
        ventana = self.crear(banco)
        ventana.duracion.setValue(7)
        ventana.boton_fijo.click()
        self.assertEqual(banco.ordenes, ['tiempo7000', 'auto_fijo30'])
        banco.ordenes.clear()
        banco.estado['ultimo']['modo'] = 'PREPARACION'
        ventana.actualizar()
        ventana.boton_libre.click()
        self.assertEqual(banco.ordenes, ['auto_fijo45'])

    def test_pid_fisico_envia_figura_seleccionada_antes_del_ciclo(self):
        banco = BancoFalso()
        banco.estado.update(activo=True, fuente='ESP32', ultimo={'modo': 'REPOSO'}, curva='exponencial')
        ventana = self.crear(banco)
        ventana.actualizar()
        self.assertEqual(ventana.curva.currentData(), 'lineal')
        ventana.boton_pid.click()
        self.assertEqual(banco.ordenes, ['curva_lineal', 'tiempo6000', 'auto_pid'])
        banco.ordenes.clear()
        banco.estado['ultimo']['modo'] = 'PREPARACION'
        ventana.actualizar()
        ventana.boton_pid.click()
        self.assertEqual(banco.ordenes, [])
        self.assertIn('no está confirmada', ventana.aviso.text())

    def test_cancelacion_confirmada_antes_de_desconectar(self):
        banco = BancoFalso()
        banco.estado.update(activo=True, fuente='ESP32', ultimo={'modo': 'PREPARACION', 'motor_encendido': 1})
        ventana = self.crear(banco)
        with patch.object(ventana, 'confirmar_cancelacion', return_value=True):
            ventana.desconectar()
        self.assertEqual(banco.ordenes, ['cancelar'])
        self.assertEqual(banco.desconexiones, 0)
        banco.estado['ultimo'].update(modo='CANCELADO', motor_encendido=0)
        ventana.actualizar()
        self.assertEqual(banco.desconexiones, 0)
        banco.secuencia = 1
        banco.estado['eventos'] = [dict(id=1, hora='00.00.00', texto='ENSAYO_CANCELADO')]
        ventana.actualizar()
        self.esperar(lambda: not ventana._trabajos)
        self.assertEqual(banco.desconexiones, 1)

    def test_cancelacion_sin_confirmacion_no_cierra(self):
        banco = BancoFalso()
        banco.estado.update(activo=True, fuente='ESP32', ultimo={'modo': 'PREPARACION', 'motor_encendido': 1})
        ventana = self.crear(banco)
        with patch.object(ventana, 'confirmar_cancelacion', return_value=True):
            ventana.desconectar()
        ventana._espera_cancelacion = (time.monotonic() - 1, 0)
        ventana.actualizar()
        self.assertIn('No se confirmó', ventana.aviso.text())
        self.assertEqual(banco.desconexiones, 0)
        self.assertTrue(banco.estado['activo'])

    def test_perdida_conexion_no_afirma_una_parada(self):
        banco = BancoFalso()
        banco.estado.update(activo=False, fuente='ESP32', ultimo={'modo': 'PREPARACION', 'motor_encendido': 1})
        ventana = self.crear(banco)
        with patch.object(ventana, 'confirmar_sin_conexion', return_value=False) as confirmar:
            ventana.desconectar(cerrar=True)
        confirmar.assert_called_once_with(True)
        self.assertEqual(banco.desconexiones, 0)
        self.assertEqual(banco.ordenes, [])
        with patch.object(ventana, 'confirmar_sin_conexion', return_value=True):
            ventana.desconectar()
        self.esperar(lambda: not ventana._trabajos)
        self.assertEqual(banco.desconexiones, 1)

    def test_cerrar_durante_una_operacion_espera_su_fin(self):
        banco = BancoFalso()
        def abrir(opciones):
            time.sleep(.08)
            banco.estado.update(activo=True, fuente='SIMULACION', ultimo={'modo': 'REPOSO'})
        banco.iniciar = abrir
        ventana = self.crear(banco)
        ventana.fuente.setCurrentIndex(1)
        ventana.show()
        ventana.conectar()
        ventana.close()
        self.esperar(lambda: banco.desconexiones == 1 and not ventana._trabajos and not ventana.isVisible())

    def test_simulacion_real_csv_y_exportacion_sin_http(self):
        with tempfile.TemporaryDirectory() as temporal:
            banco = Banco(temporal)
            ventana = self.crear(banco)
            ventana.fuente.setCurrentIndex(1)
            ventana.duracion.setValue(1)
            ventana.show()
            with patch('panel_frenado.crear_servidor', side_effect=AssertionError('No debe abrir HTTP')):
                ventana.conectar()
                self.esperar(lambda: banco.estado_actual()['activo'] and not ventana._trabajos, ventana)
                ventana.boton_fijo.click()
                fases = set()
                def terminado():
                    fases.add(banco.estado_actual()['ultimo'].get('modo'))
                    return 'FINALIZADO' in fases
                self.esperar(terminado, ventana, segundos=7)
            self.assertTrue({'PREPARACION', 'DESCENSO_LIBRE', 'FIJO', 'FINALIZADO'} <= fases)
            carpeta = Path(banco.carpeta)
            self.assertEqual(json.loads((carpeta / 'metadatos.json').read_text())['interfaz'], 'escritorio')
            with (carpeta / 'diagnostico_1.csv').open() as archivo:
                filas = list(csv.DictReader(archivo))
            self.assertTrue(any(f['modo'] == 'DESCENSO_LIBRE' for f in filas))
            self.assertTrue(any(f['modo'] == 'FIJO' for f in filas))
            png = str(carpeta / 'grafica.png')
            with patch.object(QFileDialog, 'getSaveFileName', return_value=(png, 'PNG')):
                ventana.guardar_grafica()
            self.assertEqual(Path(png).read_bytes()[:8], b'\x89PNG\r\n\x1a\n')
            # Comprobar que los controles caben sin desplazamiento horizontal.
            self.app.processEvents()
            lateral = ventana.findChildren(QScrollArea)[0]
            self.assertLessEqual(lateral.widget().minimumSizeHint().width(), lateral.viewport().width())
            ventana.desconectar()
            self.esperar(lambda: not ventana._trabajos)
            self.assertFalse(banco.estado_actual()['activo'])

    def test_lanzador_desde_otra_carpeta(self):
        with tempfile.TemporaryDirectory() as temporal:
            python = '/usr/bin/python3' if Path('/usr/bin/python3').exists() else sys.executable
            resultado = subprocess.run([python, str(Path(banco_frenado.__file__)),
                '--comprobar', '--sin-instalar'], cwd=temporal, capture_output=True, text=True, timeout=20)
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertIn('Entorno listo', resultado.stdout)
        self.assertIn('pyserial', resultado.stdout)
