"""Ventana nativa. Reutiliza Banco sin iniciar HTTP ni modificar el firmware.

Las conexiones, compilaciones de simulación y cierres de captura se ejecutan en
hilos para mantener la ventana disponible. Solo el hilo de Qt modifica widgets.
"""
from pathlib import Path
import signal
import json
import time

from PySide6.QtCore import QThread, QTimer, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QPalette
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog,
    QFrame, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLayout, QLineEdit,
    QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox,
    QStyleFactory, QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget,
)

from panel_frenado import Banco, RAIZ, seleccionar_puertos_usb
from .graficas import AZUL, NARANJA, VERDE, Grafica, numero
from .comparacion import VentanaComparacion
from .identificacion import VentanaIdentificacion
from .antibloqueo import VentanaAntibloqueo
from antibloqueo_panel import CAMPOS as CAMPOS_AB, ETIQUETAS as ETIQUETAS_AB, MODOS as MODOS_AB, validar as validar_ab
from comparar_capturas import cargar_captura, comparar
from comparar_regiones import resumir_ronda_regiones
from catalogo_capturas import resolver_carpeta_captura

ACTIVOS = {'PREPARACION', 'DESCENSO_LIBRE', 'FIJO', 'PID'}
NOMBRES_CURVA = {'lineal': 'Lineal', 'exponencial': 'Exponencial normalizada', 'coseno': 'Coseno suave'}

ESTILO = '''
QMainWindow, QWidget#contenido { background: #f2f4f7; color: #18243b; }
QWidget { font-family: sans-serif; font-size: 12px; color: #18243b; }
QFrame#cabecera { background: #14243b; border-radius: 9px; }
QFrame#cabecera QLabel { color: white; background: transparent; }
QLabel#titulo { font-size: 12px; font-weight: 700; }
QLabel#conexionCabecera { color: #b9c9de; }
QWidget#lateral { background: #f9fafc; }
QGroupBox { background: #ffffff; border: 1px solid #dce3ed; border-radius: 9px; margin-top: 13px; padding: 13px 10px 9px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 4px; }
QLabel#ayuda { color: #65718a; font-size: 11px; }
QLabel#aviso { color: #008478; }
QPushButton { background: #ffffff; border: 1px solid #cdd6e3; border-radius: 6px; padding: 8px 10px; }
QPushButton:hover { border-color: #3368e8; background: #edf3ff; }
QPushButton:disabled { color: #9aa5b5; background: #eef1f6; }
QPushButton#principal { background: #3368e8; color: white; border-color: #3368e8; font-weight: 600; }
QPushButton#principal:disabled { background: #a6bbed; border-color: #a6bbed; }
QPushButton#cicloPid { background: #b64d19; color: #ffffff; border-color: #a94516; font-weight: 700; }
QPushButton#cicloPid:hover { background: #a54618; border-color: #953e13; }
QPushButton#cicloPid:disabled { background: #866653; color: #ffffff; border-color: #795c4c; }
QToolButton#seccionPlegable { background: #ffffff; border: 1px solid #dce3ed; border-radius: 6px; padding: 8px; font-weight: 600; }
QFrame#contenidoControles { background: #ffffff; border: 1px solid #dce3ed; border-radius: 6px; }
QToolButton#seccionPlegable:hover { background: #edf3ff; }
QPushButton#cancelar { background: #fff0f2; color: #b42140; border-color: #edb8c4; font-weight: 600; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { background: white; border: 1px solid #cdd6e3; border-radius: 5px; padding: 5px; min-height: 20px; }
QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled { color: #929cac; background: #f0f2f6; }
QFrame#tarjeta { background: white; border: 1px solid #dce3ed; border-radius: 9px; }
QLabel#nombreTarjeta { font-size: 10px; color: #65718a; }
QLabel#valorTarjeta { font-size: 24px; font-weight: 650; }
QLabel#unidadTarjeta { color: #65718a; font-size: 10px; }
QTableWidget, QPlainTextEdit { background: white; border: none; gridline-color: #edf0f5; selection-background-color: #e4eeff; }
QHeaderView::section { background: #f4f7fb; border: none; padding: 7px; color: #65718a; }
QHeaderView, QTableCornerButton::section {
    background: #f4f7fb; border: none;
}
QTabWidget#pestanasHerramienta::pane { background: #f2f4f7; border: 1px solid #dce3ed; }
QTabWidget#pestanasHerramienta QTabBar::tab {
    background: #e8edf4; border: 1px solid #dce3ed; padding: 8px 14px;
}
QTabWidget#pestanasHerramienta QTabBar::tab:selected { background: #ffffff; font-weight: 600; }
QPlainTextEdit { font-family: monospace; font-size: 11px; }
QScrollArea { border: none; background: transparent; }
'''


class SeccionPlegable(QWidget):
    def __init__(self, titulo, contenido, expandida=False):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(4)
        self.boton = QToolButton()
        self.boton.setObjectName('seccionPlegable')
        self.boton.setText(titulo)
        self.boton.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.boton.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.boton.setCheckable(True)
        caja.addWidget(self.boton)
        caja.addWidget(contenido)

        def mostrar(abierta):
            self.boton.setArrowType(Qt.ArrowType.DownArrow if abierta else Qt.ArrowType.RightArrow)
            contenido.setVisible(abierta)

        self.boton.toggled.connect(mostrar)
        self.boton.setChecked(expandida)
        mostrar(expandida)


class Trabajo(QThread):
    resultado = Signal(object)
    error = Signal(str)

    def __init__(self, funcion):
        super().__init__()
        self.funcion = funcion

    def run(self):
        try:
            self.resultado.emit(self.funcion())
        except Exception as exc:
            self.error.emit(str(exc))


def listar_puertos():
    from serial.tools.list_ports import comports
    return seleccionar_puertos_usb(comports())


class VentanaBanco(QMainWindow):
    def __init__(self, banco=None, busqueda=None, temporizadores=True):
        super().__init__()
        self.banco = banco if banco is not None else Banco(RAIZ.parent / 'capturas' / 'escritorio')
        self.busqueda = busqueda or listar_puertos
        self._trabajos = {}
        self.actual = None
        self.vista = None
        self.pausado = False
        self.ultimo_evento = 0
        self._confirmaciones_pid_vistas = {}
        self._confirmacion_perfil_vista = None
        self._perfil_editado = False
        self._confirmacion_periodo_vista = None
        self._periodo_editado = False
        self._ab_editado = False
        self._ab_confirmacion_vista = None
        self.visor_ab = None
        self._confirmaciones_region_vistas = {}
        self._regiones_editadas = set()
        self.comparador = None
        self._ronda_resultado_visto = None
        self._ronda_regiones_vista = None
        self.visor_ronda_regiones = None
        self._puertos = None
        self._cierre_al_terminar = False
        self._espera_cancelacion = None
        self._estado_salida = None
        self._cierre_sin_confirmacion = False
        self.setWindowTitle('Sistema de control de frenado')
        self.resize(1440, 940)
        self.setMinimumSize(1080, 720)
        self._construir()
        self.reloj = QTimer(self)
        self.reloj.setInterval(200)
        self.reloj.timeout.connect(self.actualizar)
        self.reloj_puertos = QTimer(self)
        self.reloj_puertos.setInterval(2500)
        self.reloj_puertos.timeout.connect(self.buscar_puertos)
        if temporizadores:
            self.reloj.start()
            self.reloj_puertos.start()
            QTimer.singleShot(0, self.buscar_puertos)
        self.actualizar()

    def _ayuda(self, texto):
        etiqueta = QLabel(texto)
        etiqueta.setObjectName('ayuda')
        etiqueta.setWordWrap(True)
        etiqueta.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        return etiqueta

    def _boton(self, texto, funcion, nombre=None):
        boton = QPushButton(texto)
        if nombre:
            boton.setObjectName(nombre)
        boton.clicked.connect(funcion)
        return boton

    def _grupo(self, titulo, padre, expandida=False):
        contenido = QFrame()
        contenido.setObjectName('contenidoControles')
        caja = QVBoxLayout(contenido)
        caja.setContentsMargins(10, 8, 10, 9)
        caja.setSpacing(8)
        seccion = SeccionPlegable(titulo, contenido, expandida)
        padre.addWidget(seccion)
        return seccion, caja

    def _construir(self):
        contenedor = QWidget()
        contenedor.setObjectName('contenido')
        self.setCentralWidget(contenedor)
        raiz = QVBoxLayout(contenedor)
        raiz.setContentsMargins(12, 12, 12, 12)
        cabecera = QFrame()
        cabecera.setObjectName('cabecera')
        cab = QHBoxLayout(cabecera)
        titulo = QLabel('Sistema de control de frenado')
        titulo.setObjectName('titulo')
        self.conexion_cabecera = QLabel('Sin conexión')
        self.conexion_cabecera.setObjectName('conexionCabecera')
        cab.addWidget(titulo, 1)
        cab.addWidget(self.conexion_cabecera)
        raiz.addWidget(cabecera)
        cuerpo = QHBoxLayout()
        raiz.addLayout(cuerpo, 1)
        lateral_scroll = QScrollArea()
        lateral_scroll.setWidgetResizable(True)
        lateral_scroll.setFixedWidth(328)
        lateral_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lateral = QWidget()
        lateral.setObjectName('lateral')
        lateral_scroll.setWidget(lateral)
        controles = QVBoxLayout(lateral)
        controles.setContentsMargins(5, 0, 9, 6)
        controles.setSpacing(6)
        columna_izquierda = QWidget()
        caja_izquierda = QVBoxLayout(columna_izquierda)
        caja_izquierda.setContentsMargins(0, 0, 0, 0)
        caja_izquierda.addWidget(lateral_scroll, 1)
        cuerpo.addWidget(columna_izquierda)
        _, caja = self._grupo('Fuente de datos', controles, expandida=True)
        self.fuente = QComboBox()
        self.fuente.addItem('ESP32 · puerto USB', 'ESP32')
        self.fuente.addItem('Simulación · planta ficticia', 'SIMULACION')
        self.fuente.currentIndexChanged.connect(self.cambiar_fuente)
        caja.addWidget(self.fuente)
        self.campos_usb = QWidget()
        usb = QVBoxLayout(self.campos_usb)
        usb.setContentsMargins(0, 0, 0, 0)
        usb.addWidget(QLabel('Puerto a 115200 baudios'))
        fila = QHBoxLayout()
        self.puerto = QComboBox()
        self.puerto.setEditable(True)
        self.puerto.setMinimumContentsLength(12)
        self.puerto.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.puerto.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.puerto.lineEdit().setPlaceholderText('Detección automática o puerto manual')
        self.boton_buscar = self._boton('Buscar', lambda: self.buscar_puertos(forzar=True))
        fila.addWidget(self.puerto, 1)
        fila.addWidget(self.boton_buscar)
        usb.addLayout(fila)
        usb.addWidget(self._ayuda('La búsqueda no abre el puerto. Cierra el monitor de PlatformIO antes de conectar.'))
        caja.addWidget(self.campos_usb)
        self.campos_sim = QWidget()
        sim = QVBoxLayout(self.campos_sim)
        sim.setContentsMargins(0, 0, 0, 0)
        self.rpm_objetivo = QSpinBox()
        self.rpm_objetivo.setRange(100, 2000)
        self.rpm_objetivo.setSingleStep(100)
        self.rpm_objetivo.setValue(1500)
        sim.addWidget(QLabel('Objetivo al preparar · RPM'))
        sim.addWidget(self.rpm_objetivo)
        fila_ganancias = QHBoxLayout()
        fila_ganancias.setSpacing(6)
        self.ganancias = {}
        for nombre, valor in (('Kp', .005), ('Ki', 0), ('Kd', 0)):
            campo = QDoubleSpinBox()
            campo.setRange(0, 1)
            campo.setDecimals(4)
            campo.setSingleStep(.001)
            campo.setValue(valor)
            self.ganancias[nombre.lower()] = campo
            campo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            columna = QVBoxLayout()
            columna.setSpacing(4)
            columna.addWidget(QLabel(nombre))
            columna.addWidget(campo)
            fila_ganancias.addLayout(columna, 1)
        sim.addLayout(fila_ganancias)
        sim.addWidget(self._ayuda('Ganancias solo de simulación. El objetivo debe superar 1400 RPM para completar el ciclo.'))
        caja.addWidget(self.campos_sim)
        fila = QHBoxLayout()
        self.boton_conectar = self._boton('Conectar ESP32', self.conectar, 'principal')
        self.boton_desconectar = self._boton('Desconectar', self.desconectar)
        fila.addWidget(self.boton_conectar)
        fila.addWidget(self.boton_desconectar)
        caja.addLayout(fila)
        self.aviso = QLabel('Conecta la ESP32 o selecciona la simulación.')
        self.aviso.setObjectName('aviso')
        self.aviso.setTextFormat(Qt.TextFormat.PlainText)
        self.aviso.setWordWrap(True)
        caja.addWidget(self.aviso)

        _, caja = self._grupo('Ensayo automático', controles, expandida=True)
        caja.addWidget(QLabel('Velocidad inicial'))
        self.perfil = QComboBox()
        self.perfil.addItem('1300 RPM', 1300)
        self.perfil.addItem('1100 RPM', 1100)
        caja.addWidget(self.perfil)
        self.boton_perfil = self._boton('Enviar velocidad', self.enviar_perfil)
        caja.addWidget(self.boton_perfil)
        self.estado_perfil = self._ayuda('Confirmado ESP32 · sin confirmar')
        caja.addWidget(self.estado_perfil)
        self.estado_envio_perfil = self._ayuda('Esperando confirmación de la ESP32.')
        caja.addWidget(self.estado_envio_perfil)
        self.perfil.currentIndexChanged.connect(self._editar_perfil)
        caja.addWidget(QLabel('Figura de referencia'))
        self.curva = QComboBox()
        for codigo in ('lineal', 'exponencial'):
            nombre = NOMBRES_CURVA[codigo]
            self.curva.addItem(nombre, codigo)
        caja.addWidget(self.curva)
        self.boton_curva = self._boton('Aplicar figura', lambda: self.enviar('curva_' + self.curva.currentData()))
        caja.addWidget(self.boton_curva)
        self.estado_curva = self._ayuda('ESP32 · lineal o exponencial. Aplicar figura antes del ensayo.')
        caja.addWidget(self.estado_curva)
        fila = QHBoxLayout()
        self.duracion = QDoubleSpinBox()
        self.duracion.setRange(1, 30)
        self.duracion.setSingleStep(.5)
        self.duracion.setValue(6)
        self.duracion.setSuffix(' s')
        self.boton_duracion = self._boton('Enviar duración', lambda: self.enviar('tiempo' + str(round(self.duracion.value() * 1000))))
        fila.addWidget(self.duracion)
        fila.addWidget(self.boton_duracion)
        caja.addLayout(fila)
        self.boton_preparar = self._boton('Preparar', lambda: self.enviar('auto_preparar'))
        self.boton_pid = self._boton('Iniciar ciclo PID', lambda: self.iniciar_ciclo('auto_pid'), 'cicloPid')
        fila = QHBoxLayout()
        fila.addWidget(self.boton_preparar)
        fila.addWidget(self.boton_pid)
        caja.addLayout(fila)
        self.boton_libre = self._boton('Ciclo libre · sin freno mecánico', lambda: self.iniciar_ciclo('auto_fijo45'))
        caja.addWidget(self.boton_libre)
        caja.addWidget(QLabel('Ángulo fijo · grados'))
        fila = QHBoxLayout()
        self.angulo_fijo = QSpinBox()
        self.angulo_fijo.setRange(25, 45)
        self.angulo_fijo.setValue(30)
        self.boton_fijo = self._boton('Iniciar ciclo fijo', lambda: self.iniciar_ciclo('auto_fijo' + str(self.angulo_fijo.value())), 'principal')
        fila.addWidget(self.angulo_fijo)
        fila.addWidget(self.boton_fijo)
        caja.addLayout(fila)
        self.ayuda_perfil = self._ayuda('Velocidad inicial pendiente de confirmación de la ESP32.')
        caja.addWidget(self.ayuda_perfil)
        self.boton_cancelar = self._boton('Cancelar y liberar freno', lambda: self.enviar('cancelar'), 'cancelar')
        caja_izquierda.addWidget(self.boton_cancelar)
        fila = QHBoxLayout()
        self.boton_estado = self._boton('Consultar estado', lambda: self.enviar('estado'))
        self.boton_pico = self._boton('Simular pico', lambda: self.enviar('pico_simulado'))
        fila.addWidget(self.boton_estado)
        fila.addWidget(self.boton_pico)
        caja.addLayout(fila)

        self.grupo_ganancias_pid, caja_pid = self._grupo('Ganancias PID', caja)
        caja_pid.addWidget(QLabel('Periodo de cálculo'))
        self.periodo_pid = QComboBox()
        self.periodo_pid.addItem('20 ms · 50 cálculos/s', 20)
        self.periodo_pid.addItem('50 ms · 20 cálculos/s', 50)
        caja_pid.addWidget(self.periodo_pid)
        self.boton_periodo_pid = self._boton('Enviar periodo', self.enviar_periodo_pid)
        caja_pid.addWidget(self.boton_periodo_pid)
        self.estado_periodo_pid = self._ayuda('Confirmado ESP32 · sin confirmar')
        caja_pid.addWidget(self.estado_periodo_pid)
        self.estado_envio_periodo = self._ayuda('Esperando confirmación de la ESP32.')
        caja_pid.addWidget(self.estado_envio_periodo)
        self.periodo_pid.currentIndexChanged.connect(self._editar_periodo_pid)
        self.boton_ronda = self._boton('Iniciar ronda · 20 ms y 50 ms', self.iniciar_ronda)
        caja_pid.addWidget(self.boton_ronda)
        self.estado_ronda = self._ayuda('Dos ensayos consecutivos con la misma configuración.')
        caja_pid.addWidget(self.estado_ronda)
        self.boton_resultado_ronda = self._boton('Ver resultados de ronda', lambda: self.ver_resultados_ronda(forzar=True))
        caja_pid.addWidget(self.boton_resultado_ronda)
        self.ganancias_pid = {}
        for nombre, valor, maximo in (('Kp', .005, .1), ('Ki', .004, .1), ('Kd', 0, .01)):
            fila_pid = QHBoxLayout()
            campo = QDoubleSpinBox()
            campo.setDecimals(6)
            campo.setRange(0, maximo)
            campo.setSingleStep(.0001)
            campo.setValue(valor)
            self.ganancias_pid[nombre.lower()] = campo
            fila_pid.addWidget(QLabel(nombre))
            fila_pid.addWidget(campo, 1)
            caja_pid.addLayout(fila_pid)
        self.boton_ganancias_pid = self._boton('Enviar ganancias', self.enviar_ganancias_pid)
        caja_pid.addWidget(self.boton_ganancias_pid)
        self.estado_ganancias_pid = self._ayuda('Confirmadas ESP32 · sin confirmar')
        caja_pid.addWidget(self.estado_ganancias_pid)
        self.estado_envio_ganancias_pid = self._ayuda('Esperando confirmación de la ESP32.')
        caja_pid.addWidget(self.estado_envio_ganancias_pid)
        for campo in self.ganancias_pid.values():
            campo.valueChanged.connect(self._marcar_ganancias_pid)

        _, caja_regiones = self._grupo('Ganancias por regiones', controles)
        caja_regiones.addWidget(self._ayuda('Dos juegos PID según RPM validada. Configurar entre ensayos; guardar deja el modo fijo hasta pulsar Activar.'))
        self.campos_regiones = {}
        for clave, etiqueta, minimo, maximo, valor in (
                ('umbral_rpm', 'Umbral · RPM', 200, 1200, 800),
                ('banda_rpm', 'Histéresis · ±RPM', 10, 200, 50)):
            fila = QHBoxLayout()
            campo = QSpinBox()
            campo.setRange(minimo, maximo)
            campo.setValue(valor)
            self.campos_regiones[clave] = campo
            fila.addWidget(QLabel(etiqueta))
            fila.addWidget(campo, 1)
            caja_regiones.addLayout(fila)
        for zona, titulo in (('alta', 'Velocidad alta'), ('baja', 'Velocidad baja')):
            caja_regiones.addWidget(QLabel(titulo))
            fila = QHBoxLayout()
            for ganancia, valor, maximo in (('kp', .005, .1), ('ki', .008 if zona == 'baja' else .004, .1), ('kd', 0, .01)):
                campo = QDoubleSpinBox()
                campo.setDecimals(6)
                campo.setRange(0, maximo)
                campo.setSingleStep(.0001)
                campo.setValue(valor)
                campo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                self.campos_regiones[f'{zona}_{ganancia}'] = campo
                columna = QVBoxLayout()
                columna.addWidget(QLabel(ganancia.upper()))
                columna.addWidget(campo)
                fila.addLayout(columna, 1)
            caja_regiones.addLayout(fila)
        self.boton_guardar_regiones = self._boton('Guardar regiones', self.enviar_regiones_pid)
        caja_regiones.addWidget(self.boton_guardar_regiones)
        self.boton_region_on = self._boton('Activar regiones', lambda: self.enviar_modo_regiones(True))
        self.boton_region_off = self._boton('Usar ganancias fijas', lambda: self.enviar_modo_regiones(False))
        caja_regiones.addWidget(self.boton_region_on)
        caja_regiones.addWidget(self.boton_region_off)
        self.estado_regiones_pid = self._ayuda('ESP32 · esperando configuración regional.')
        self.estado_envio_regiones = self._ayuda('Los valores mostrados son un borrador hasta recibir confirmación.')
        caja_regiones.addWidget(self.estado_regiones_pid)
        caja_regiones.addWidget(self.estado_envio_regiones)
        self.boton_ronda_regiones = self._boton('Iniciar ronda · fijo y regional', self.iniciar_ronda_regiones)
        caja_regiones.addWidget(self.boton_ronda_regiones)
        self.estado_ronda_regiones = self._ayuda('Tres pares con la configuración confirmada de la ESP32.')
        caja_regiones.addWidget(self.estado_ronda_regiones)
        self.boton_resultado_regiones = self._boton('Ver resultados de la ronda regional', self.ver_resultados_regiones)
        caja_regiones.addWidget(self.boton_resultado_regiones)
        for clave, campo in self.campos_regiones.items():
            campo.valueChanged.connect(lambda _valor, nombre=clave: self._regiones_editadas.add(nombre))
            campo.valueChanged.connect(self._marcar_regiones_pid)

        _, caja_ab = self._grupo('Antibloqueo', controles)
        self.ab_modo = QComboBox()
        for valor, nombre in MODOS_AB.items(): self.ab_modo.addItem(nombre, valor)
        self.ab_modo.setCurrentIndex(1)
        caja_ab.addWidget(self.ab_modo)
        caja_ab.addWidget(self._ayuda('Actuar afloja el freno hasta 2° si la caída brusca persiste. Duración inicial de 100 ms.'))
        self.ab_ajustes = QWidget()
        rejilla_ab = QGridLayout(self.ab_ajustes)
        rejilla_ab.setContentsMargins(0, 0, 0, 0)
        self.ab_campos = {}
        for i, (clave, (menor, mayor, inicial)) in enumerate(CAMPOS_AB.items()):
            if clave == 'modo': continue
            campo = QDoubleSpinBox() if clave == 'aumento' else QSpinBox()
            escala = 1000 if clave == 'aumento' else 1
            if clave == 'aumento': campo.setDecimals(3); campo.setSingleStep(.1)
            campo.setRange(menor / escala, mayor / escala) if clave == 'aumento' else campo.setRange(menor, mayor)
            campo.setValue(inicial / escala if clave == 'aumento' else inicial)
            self.ab_campos[clave] = campo
            etiqueta = QLabel(ETIQUETAS_AB[clave])
            etiqueta.setWordWrap(True)
            campo.setMaximumWidth(92)
            rejilla_ab.addWidget(etiqueta, i - 1, 0)
            rejilla_ab.addWidget(campo, i - 1, 1)
            campo.valueChanged.connect(self._editar_ab)
        rejilla_ab.setColumnStretch(0, 1)
        self.ab_ajustes.setVisible(False)
        self.boton_ajustes_ab = self._boton('Mostrar ajustes', self.alternar_ajustes_ab)
        caja_ab.addWidget(self.boton_ajustes_ab)
        caja_ab.addWidget(self.ab_ajustes)
        self.ab_modo.currentIndexChanged.connect(self._editar_ab)
        self.boton_enviar_ab = self._boton('Enviar configuración', self.enviar_antibloqueo)
        self.boton_consultar_ab = self._boton('Consultar ESP32', self.consultar_antibloqueo)
        caja_ab.addWidget(self.boton_enviar_ab); caja_ab.addWidget(self.boton_consultar_ab)
        self.estado_ab = self._ayuda('ESP32 · sin confirmar')
        self.resumen_ab = self._ayuda('Sin ensayo')
        caja_ab.addWidget(self.estado_ab); caja_ab.addWidget(self.resumen_ab)
        self.boton_revisar_ab = self._boton('Revisar captura de antibloqueo', self.revisar_antibloqueo)
        caja_ab.addWidget(self.boton_revisar_ab)

        _, caja_pert = self._grupo('Perturbación de prueba', controles)
        self.duracion_pert = QSpinBox()
        self.duracion_pert.setRange(50, 500)
        self.duracion_pert.setValue(200)
        self.duracion_pert.setSuffix(' ms')
        self.aumento_pert = QSpinBox()
        self.aumento_pert.setRange(10, 50)
        self.aumento_pert.setValue(25)
        self.aumento_pert.setSuffix(' %')
        for etiqueta, campo in (('Duración', self.duracion_pert), ('Extra de frenado', self.aumento_pert)):
            fila_pert = QHBoxLayout()
            fila_pert.addWidget(QLabel(etiqueta), 1)
            fila_pert.addWidget(campo)
            caja_pert.addLayout(fila_pert)
        fila_momento = QHBoxLayout()
        etiqueta_momento = QLabel('Momento en la referencia')
        self.valor_momento_pert = QLabel()
        fila_momento.addWidget(etiqueta_momento, 1)
        fila_momento.addWidget(self.valor_momento_pert)
        caja_pert.addLayout(fila_momento)
        self.momento_pert = QSlider(Qt.Orientation.Horizontal)
        self.momento_pert.setAccessibleName('Momento de la perturbación · porcentaje')
        self.momento_pert.setRange(0, 100)
        self.momento_pert.setPageStep(10)
        self.momento_pert.setValue(50)
        caja_pert.addWidget(self.momento_pert)
        self.momento_pert.valueChanged.connect(self._actualizar_momento_pert)
        self.duracion.valueChanged.connect(self._actualizar_momento_pert)
        self._actualizar_momento_pert()
        self.boton_armar_pert = self._boton('Armar perturbación', self.armar_perturbacion)
        self.boton_desarmar_pert = self._boton('Desarmar', lambda: self.enviar('pert_off'))
        caja_pert.addWidget(self.boton_armar_pert)
        caja_pert.addWidget(self.boton_desarmar_pert)
        self.estado_pert = self._ayuda('Pulso para el siguiente Ciclo PID.')
        caja_pert.addWidget(self.estado_pert)

        _, caja = self._grupo('Control manual y calibración', controles)
        fila = QHBoxLayout()
        self.angulo_manual = QSpinBox()
        self.angulo_manual.setRange(0, 90)
        self.angulo_manual.setValue(45)
        self.angulo_manual.setSuffix('°')
        self.boton_angulo = self._boton('Enviar ángulo', lambda: self.enviar('g' + str(self.angulo_manual.value())))
        fila.addWidget(self.angulo_manual)
        fila.addWidget(self.boton_angulo)
        caja.addLayout(fila)
        caja.addWidget(self._ayuda('Rango manual de 0 a 90°. Para ensayos automáticos se usa 32 a 45°.'))
        fila = QHBoxLayout()
        self.boton_motor_on = self._boton('Encender motor', lambda: self.enviar('motor_on'))
        self.boton_motor_off = self._boton('Apagar motor', lambda: self.enviar('motor_off'))
        fila.addWidget(self.boton_motor_on)
        fila.addWidget(self.boton_motor_off)
        caja.addLayout(fila)
        fila = QHBoxLayout()
        self.comando = QLineEdit()
        self.comando.setPlaceholderText('Comando del firmware')
        self.boton_comando = self._boton('Enviar', self.enviar_texto)
        self.comando.returnPressed.connect(self.enviar_texto)
        fila.addWidget(self.comando)
        fila.addWidget(self.boton_comando)
        caja.addLayout(fila)
        fila = QHBoxLayout()
        self.boton_sensor_on = self._boton('Activar GPIO34', lambda: self.enviar('sensor_on'))
        self.boton_sensor_off = self._boton('Desactivar', lambda: self.enviar('sensor_off'))
        fila.addWidget(self.boton_sensor_on)
        fila.addWidget(self.boton_sensor_off)
        caja.addLayout(fila)
        _, caja = self._grupo('Captura automática', controles)
        caja.addWidget(self._ayuda('La carpeta recibe su nombre al cerrar la captura.'))
        self.carpeta = self._ayuda('Se crea al conectar la fuente.')
        self.carpeta.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        caja.addWidget(self.carpeta)
        self.boton_carpeta = self._boton('Abrir carpeta de captura', self.abrir_carpeta)
        caja.addWidget(self.boton_carpeta)
        self.boton_comparar = self._boton('Comparar capturas PID', self.abrir_comparador)
        caja.addWidget(self.boton_comparar)
        self.boton_identificacion = self._boton('Identificación · revisar capturas', self.abrir_identificacion)
        caja.addWidget(self.boton_identificacion)
        self.boton_analisis = self._boton('Análisis', self.abrir_analisis)
        caja.addWidget(self.boton_analisis)
        for campo in self.ganancias_pid.values():
            campo.valueChanged.connect(self._actualizar_analisis)
        controles.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        centro = QWidget()
        centro.setMinimumWidth(720)
        principal = QVBoxLayout(centro)
        principal.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        principal.setContentsMargins(5, 0, 5, 5)
        principal.setSpacing(12)
        scroll.setWidget(centro)
        cuerpo.addWidget(scroll, 1)
        fila = QHBoxLayout()
        self.estado_conexion = QLabel('Sin conexión')
        self.estado_conexion.setWordWrap(True)
        fila.addWidget(self.estado_conexion, 1)
        self.ventana_tiempo = QComboBox()
        for segundos in (15, 30, 60, 300):
            self.ventana_tiempo.addItem('Últimos ' + str(segundos) + ' s', segundos)
        self.ventana_tiempo.setCurrentIndex(1)
        self.ventana_tiempo.currentIndexChanged.connect(self.redibujar)
        self.boton_pausa = self._boton('Pausar vista', self.alternar_pausa)
        self.boton_pausa.setMinimumWidth(116)
        self.boton_imagen = self._boton('Guardar gráfica', self.guardar_grafica)
        fila.addWidget(self.ventana_tiempo)
        fila.addWidget(self.boton_pausa)
        fila.addWidget(self.boton_imagen)
        principal.addLayout(fila)
        resumen = QWidget()
        tarjetas = QGridLayout(resumen)
        tarjetas.setContentsMargins(0, 0, 0, 0)
        self.valores = {}
        self.unidades = {}
        especificaciones = (
            ('rpm_mostrada', 'VELOCIDAD', 'RPM'), ('referencia_rpm', 'REFERENCIA', 'RPM'),
            ('error_rpm', 'ERROR', 'medida − referencia'), ('angulo', 'ORDEN AL SERVO', 'grados'),
            ('u_aplicada', 'ACCIÓN AL SERVO', 'normalizada · 0 a 1'), ('tiempo', 'TIEMPO DE ENSAYO', 'segundos'),
        )
        for columna, (clave, nombre, unidad) in enumerate(especificaciones):
            tarjeta = QFrame()
            tarjeta.setObjectName('tarjeta')
            caja = QVBoxLayout(tarjeta)
            titulo = QLabel(nombre)
            titulo.setObjectName('nombreTarjeta')
            valor = QLabel('—')
            valor.setObjectName('valorTarjeta')
            if clave == 'error_rpm':
                valor.setWordWrap(True)
            etiqueta = QLabel(unidad)
            etiqueta.setObjectName('unidadTarjeta')
            etiqueta.setWordWrap(True)
            for widget in (titulo, valor, etiqueta):
                caja.addWidget(widget)
            self.valores[clave] = valor
            self.unidades[clave] = etiqueta
            tarjetas.addWidget(tarjeta, 0, columna)
        principal.addWidget(resumen)
        self.cruda = QCheckBox('Mostrar velocidad cruda · incluye picos')
        self.cruda.setChecked(False)
        self.cruda.toggled.connect(self.redibujar)
        velocidad = QWidget()
        caja_velocidad = QVBoxLayout(velocidad)
        caja_velocidad.setContentsMargins(0, 0, 0, 0)
        fila_velocidad = QHBoxLayout()
        fila_velocidad.addWidget(self.cruda)
        self.candidatos_visibles = QCheckBox('Mostrar candidatos de antibloqueo')
        self.candidatos_visibles.setChecked(True)
        self.candidatos_visibles.toggled.connect(self.redibujar)
        fila_velocidad.addWidget(self.candidatos_visibles)
        fila_velocidad.addStretch()
        caja_velocidad.addLayout(fila_velocidad)
        self.graficas = {}
        series = {
            'velocidad': ('Seguimiento de velocidad · RPM', [('rpm_mostrada', VERDE, 'Medida / cero estimado'), ('referencia_rpm', AZUL, 'Referencia'), ('rpm_cruda_grafica', NARANJA, 'Cruda')]),
            'accion': ('Acción de frenado · normalizada', [('u_solicitada', '#a183c4', 'Solicitada'), ('pid_u_limitada', AZUL, 'Limitada'), ('u_aplicada', VERDE, 'Al servo')]),
            'angulo': ('Orden angular · grados', [('angulo', NARANJA, 'Servo')]),
            'error': ('Error de seguimiento · RPM', [('error_rpm', '#c33c51', 'Error')]),
            'pid': ('Contribuciones del controlador', [('pid_p', AZUL, 'P'), ('pid_i', VERDE, 'I'), ('pid_d', NARANJA, 'D')]),
        }
        for clave, (titulo, datos) in series.items():
            self.graficas[clave] = Grafica(titulo, datos, angular=clave == 'angulo', grande=clave == 'velocidad',
                                             con_marcas=clave == 'velocidad')
        caja_velocidad.addWidget(self.graficas['velocidad'])
        principal.addWidget(velocidad)
        secundarias = QGridLayout()
        secundarias.setColumnStretch(0, 1)
        secundarias.setColumnStretch(1, 1)
        for i, clave in enumerate(('accion', 'angulo', 'error', 'pid')):
            secundarias.addWidget(self.graficas[clave], i // 2, i % 2)
        principal.addLayout(secundarias)
        self.paneles_diagnostico = QWidget()
        paneles = QHBoxLayout(self.paneles_diagnostico)
        paneles.setContentsMargins(0, 0, 0, 0)
        paneles.setSpacing(12)
        self.cajas_diagnostico = []
        for titulo in ('Señal y temporización', 'Eventos y órdenes', 'Sensor GPIO34'):
            grupo = QGroupBox(titulo)
            grupo.setMinimumWidth(0)
            grupo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            paneles.addWidget(grupo, 1)
            self.cajas_diagnostico.append(grupo)
        self.diagnostico = QGridLayout(self.cajas_diagnostico[0])
        self.diagnostico.setHorizontalSpacing(8)
        self.diagnostico.setVerticalSpacing(8)
        self.diagnostico.setColumnStretch(0, 3)
        self.diagnostico.setColumnStretch(1, 2)
        self.etiquetas_diagnostico = {}
        self.eventos = QPlainTextEdit()
        self.eventos.setReadOnly(True)
        self.eventos.setMaximumBlockCount(500)
        caja_eventos = QVBoxLayout(self.cajas_diagnostico[1])
        caja_eventos.addWidget(self.eventos)
        caja_sensor = QVBoxLayout(self.cajas_diagnostico[2])
        self.estado_sensor = QLabel('Diagnóstico GPIO34 desactivado')
        self.estado_sensor.setWordWrap(True)
        self.estado_sensor.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        caja_sensor.addWidget(self.estado_sensor)
        self.tabla_sensor = QTableWidget(0, 6)
        self.tabla_sensor.setHorizontalHeaderLabels(['ISR', 't · µs', 'Δt · µs', 'Nivel', 'Acept.', 'Cortos'])
        self.tabla_sensor.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tabla_sensor.verticalHeader().hide()
        self.tabla_sensor.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        caja_sensor.addWidget(self.tabla_sensor)
        principal.addWidget(self.paneles_diagnostico)
        principal.addWidget(self._ayuda('El cero tras un segundo sin pulsos es estimado y no se usa como RPM válida del PID. Pausar la vista no pausa la captura. El eje horizontal muestra segundos desde la conexión.'))
        principal.addStretch()
        self.botones_comando = [self.boton_curva, self.boton_duracion, self.boton_preparar,
            self.boton_pid, self.boton_libre, self.boton_fijo, self.boton_cancelar,
            self.boton_estado, self.boton_pico, self.boton_angulo, self.boton_comando,
            self.boton_motor_on, self.boton_motor_off, self.boton_sensor_on, self.boton_sensor_off]
        self.campos_sim.setVisible(False)

    def _ocupado(self):
        return any(k in self._trabajos for k in ('conectar', 'desconectar'))

    def _ejecutar(self, nombre, funcion, resultado):
        if nombre in self._trabajos:
            return
        trabajo = Trabajo(funcion)
        trabajo.nombre = nombre
        trabajo.al_resultado = resultado
        self._trabajos[nombre] = trabajo
        trabajo.resultado.connect(self._resultado_trabajo)
        trabajo.error.connect(self._error_trabajo)
        trabajo.finished.connect(self._termino_trabajo)
        trabajo.start()
        self._controles()

    @Slot(object)
    def _resultado_trabajo(self, resultado):
        self.sender().al_resultado(resultado)

    @Slot(str)
    def _error_trabajo(self, texto):
        self.mensaje(texto, error=True)

    @Slot()
    def _termino_trabajo(self):
        self._finalizar_trabajo(self.sender().nombre)

    def _finalizar_trabajo(self, nombre):
        trabajo = self._trabajos.pop(nombre)
        trabajo.deleteLater()
        self._controles()
        if self._cierre_al_terminar and not self._trabajos:
            self._cierre_al_terminar = False
            QTimer.singleShot(0, self.close)

    def mensaje(self, texto, error=False):
        self.aviso.setText(texto)
        self.aviso.setStyleSheet('color: #b42140;' if error else 'color: #008478;')

    def cambiar_fuente(self):
        sim = self.fuente.currentData() == 'SIMULACION'
        self.campos_sim.setVisible(sim)
        self.campos_usb.setVisible(not sim)
        self.boton_conectar.setText('Iniciar simulación' if sim else 'Conectar ESP32')
        if not sim:
            self.curva.setCurrentIndex(0)
            self.buscar_puertos(forzar=True)
        self._controles()

    def buscar_puertos(self, forzar=False):
        if self.fuente.currentData() != 'ESP32' or self._ocupado() or (self.actual and self.actual.get('activo')):
            return
        self._ejecutar('buscar', self.busqueda, lambda d: self.mostrar_puertos(d, forzar))

    def mostrar_puertos(self, datos, forzar=False):
        puertos = datos['puertos']
        anterior = self.puerto.currentText().strip()
        if puertos != self._puertos:
            self.puerto.blockSignals(True)
            self.puerto.clear()
            self.puerto.addItems(puertos)
            elegido = anterior if anterior in puertos else puertos[0] if len(puertos) == 1 else anterior if not puertos else ''
            self.puerto.setCurrentText(elegido)
            self.puerto.blockSignals(False)
            self._puertos = list(puertos)
            forzar = True
        if len(puertos) == 1 and not self.puerto.currentText().strip():
            self.puerto.setCurrentText(puertos[0])
        if forzar:
            if len(puertos) == 1:
                self.mensaje('Puerto USB seleccionado · ' + self.puerto.currentText())
            elif len(puertos) > 1:
                self.mensaje('Hay varios dispositivos USB. Elige el puerto de la ESP32.')
            else:
                self.mensaje(datos.get('aviso', 'No hay puertos USB. Puedes probar la simulación.'))

    def conectar(self):
        if self._ocupado() or (self.actual and self.actual.get('activo')):
            return
        opciones = dict(fuente=self.fuente.currentData(), puerto=self.puerto.currentText().strip(),
            rpm=self.rpm_objetivo.value(), duracion=self.duracion.value(), curva=self.curva.currentData(),
            interfaz='escritorio',
            **{k: campo.value() for k, campo in self.ganancias.items()})
        id_anterior = self.banco.secuencia

        def abrir():
            if opciones['fuente'] == 'ESP32' and not opciones['puerto']:
                dispositivos = self.busqueda()['puertos']
                if len(dispositivos) != 1:
                    raise ValueError('Elige el puerto USB de la ESP32.' if dispositivos else 'No se detecta la ESP32. Conéctala o selecciona Simulación.')
                opciones['puerto'] = dispositivos[0]
            self.banco.iniciar(opciones)
            return opciones

        def conectado(datos):
            self._cierre_sin_confirmacion = False
            self._confirmaciones_region_vistas.clear()
            self._regiones_editadas.clear()
            self.ultimo_evento = id_anterior
            self.eventos.clear()
            self.pausado = False
            self.boton_pausa.setText('Pausar vista')
            if datos['puerto']:
                self.puerto.setCurrentText(datos['puerto'])
            if datos['fuente'] == 'ESP32':
                self.enviar('ganancias')
                self.enviar('regiones')
                self.enviar('perfil')
                self.enviar('periodo_pid')
                self.enviar('antibloqueo')
            self.mensaje('Fuente conectada. Captura automática activa.')
            self.actualizar()

        self.mensaje('Preparando la fuente y la captura…')
        self._ejecutar('conectar', abrir, conectado)

    def _actualizar_momento_pert(self):
        momento = self.momento_pert.value()
        segundos = self.duracion.value() * momento / 100
        self.valor_momento_pert.setText(f'{momento} % · {numero(segundos, 2)} s')

    def armar_perturbacion(self):
        momento = self.momento_pert.value()
        momento_comando = f',{momento}' if momento != 50 else ''
        self.enviar(f'pert{self.duracion_pert.value()},{self.aumento_pert.value()}{momento_comando}')
        self.actualizar()

    def enviar(self, comando):
        try:
            self.banco.enviar(comando)
            self.mensaje('Orden enviada · ' + comando + ' · comprueba su evento')
            return True
        except (ValueError, RuntimeError) as exc:
            self.mensaje(str(exc), error=True)
            return False

    def _actualizar_ganancias_pid(self, estado):
        confirmadas = estado.get('ganancias_pid', {})
        revisiones = estado.get('confirmaciones_ganancias_pid', {})
        for clave, campo in self.ganancias_pid.items():
            if clave not in confirmadas:
                self._confirmaciones_pid_vistas.pop(clave, None)
                continue
            confirmacion = (revisiones.get(clave), confirmadas[clave])
            if self._confirmaciones_pid_vistas.get(clave) != confirmacion:
                # Consumir la confirmacion incluso con foco: conservar el borrador al salir.
                self._confirmaciones_pid_vistas[clave] = confirmacion
                if not (campo.hasFocus() or campo.lineEdit().hasFocus()):
                    campo.setValue(confirmadas[clave])
        self.estado_ganancias_pid.setText('Confirmadas ESP32 · ' + ' · '.join(
            nombre + ' ' + (format(confirmadas[clave], '.6f') if clave in confirmadas else 'sin confirmar')
            for nombre, clave in (('Kp', 'kp'), ('Ki', 'ki'), ('Kd', 'kd'))))
        self._marcar_ganancias_pid()

    def _marcar_ganancias_pid(self):
        confirmadas = (self.actual or {}).get('ganancias_pid', {})
        pendientes = [clave.capitalize() for clave, campo in self.ganancias_pid.items()
            if clave in confirmadas and round(campo.value() * 1000000) != round(confirmadas[clave] * 1000000)]
        if pendientes:
            texto = 'Sin enviar · ' + ', '.join(pendientes)
        elif len(confirmadas) < len(self.ganancias_pid):
            texto = 'Esperando confirmación de la ESP32.'
        else:
            texto = 'Ganancias confirmadas.'
        self.estado_envio_ganancias_pid.setText(texto)
        self.estado_envio_ganancias_pid.setStyleSheet('color: #a65d00; font-weight: 600;' if pendientes else '')

    def alternar_ajustes_ab(self):
        visible = not self.ab_ajustes.isVisible()
        self.ab_ajustes.setVisible(visible)
        self.boton_ajustes_ab.setText('Ocultar ajustes' if visible else 'Mostrar ajustes')

    def _valores_ab(self):
        return validar_ab(dict(modo=self.ab_modo.currentData(), **{
            k: round(c.value() * (1000 if k == 'aumento' else 1)) for k, c in self.ab_campos.items()}))

    def _editar_ab(self):
        self._ab_editado = True

    def consultar_antibloqueo(self):
        self._ab_editado = False
        self.enviar('antibloqueo')

    def enviar_antibloqueo(self):
        try:
            self.banco.configurar_antibloqueo(self._valores_ab())
            self.mensaje('Configuración enviada · espera la confirmación de la ESP32.')
        except (ValueError, RuntimeError) as exc:
            self.mensaje(str(exc), error=True)

    def _actualizar_antibloqueo(self, estado):
        ajustes = estado.get('antibloqueo')
        revision = estado.get('confirmacion_antibloqueo')
        if ajustes and revision != self._ab_confirmacion_vista:
            self._ab_confirmacion_vista = revision
            if not self._ab_editado:
                self.ab_modo.blockSignals(True)
                self.ab_modo.setCurrentIndex(self.ab_modo.findData(ajustes['modo']))
                self.ab_modo.blockSignals(False)
                for k, campo in self.ab_campos.items():
                    campo.blockSignals(True); campo.setValue(ajustes[k] / 1000 if k == 'aumento' else ajustes[k]); campo.blockSignals(False)
        try:
            diferentes = self._valores_ab() != ajustes
        except ValueError:
            diferentes = True
        if ajustes and not diferentes and not estado.get('ab_pendiente'): self._ab_editado = False
        texto = 'ESP32 · ' + (MODOS_AB.get(ajustes['modo'], 'sin confirmar') if ajustes else 'sin confirmar · requiere firmware compatible')
        if estado.get('ab_pendiente'): texto += '\nEsperando confirmación completa…'
        elif estado.get('ab_error'): texto += '\n' + estado['ab_error']
        elif diferentes and self._ab_editado: texto += '\nCambios sin confirmar · pulsa Enviar configuración.'
        self.estado_ab.setText(texto)
        r = estado.get('ab_resumen', {})
        self.resumen_ab.setText(f"{r.get('fase', 'Sin ensayo')} · detecciones {r.get('detecciones', 0)} · liberaciones {r.get('liberaciones', 0)}" +
            ('\n' + r['ultimo'] if r.get('ultimo') else ''))

    def revisar_antibloqueo(self):
        self.visor_ab = VentanaAntibloqueo(self.banco.estado_actual().get('carpeta', ''))
        self.visor_ab.show()

    def _ab_sin_confirmar(self, estado):
        if estado.get('ab_pendiente') or estado.get('ab_error'):
            return True
        try:
            return self._ab_editado and self._valores_ab() != estado.get('antibloqueo')
        except ValueError:
            return True

    def enviar_ganancias_pid(self):
        estado = self.banco.estado_actual()
        if not estado.get('activo') or estado.get('fuente') != 'ESP32' or estado.get('ultimo', {}).get('modo') in ACTIVOS:
            self.mensaje('Las ganancias se envían a la ESP32 entre ensayos.', error=True)
            return
        for nombre, campo in self.ganancias_pid.items():
            if not self.enviar(nombre + format(campo.value(), '.6f')):
                return

    def _actualizar_regiones_pid(self, estado):
        confirmadas = estado.get('regiones_pid', {})
        revisiones = estado.get('confirmaciones_regiones_pid', {})
        for clave, campo in self.campos_regiones.items():
            if clave not in confirmadas:
                self._confirmaciones_region_vistas.pop(clave, None)
                continue
            revision = revisiones.get(clave)
            escala = 1 if clave.endswith('_rpm') else 1000000
            if clave in self._regiones_editadas:
                if round(campo.value() * escala) == round(confirmadas[clave] * escala):
                    self._regiones_editadas.remove(clave)
                    self._confirmaciones_region_vistas[clave] = revision
                continue
            if revision != self._confirmaciones_region_vistas.get(clave) and not (
                    campo.hasFocus() or campo.lineEdit().hasFocus()):
                self._confirmaciones_region_vistas[clave] = revision
                campo.blockSignals(True)
                campo.setValue(confirmadas[clave])
                campo.blockSignals(False)
        modo = {0: 'ganancias fijas', 1: 'regiones activas'}.get(confirmadas.get('modo'), 'sin confirmar')
        zona = {0: 'baja', 1: 'alta'}.get(confirmadas.get('activa'), 'sin cambio registrado')
        self.estado_regiones_pid.setText(
            f'Confirmado ESP32 · {modo} · umbral {confirmadas.get("umbral_rpm", "—")} RPM · '
            f'banda ±{confirmadas.get("banda_rpm", "—")} RPM · última región {zona}.')
        self._marcar_regiones_pid()

    def _marcar_regiones_pid(self):
        confirmadas = (self.actual or {}).get('regiones_pid', {})
        pendientes = [clave for clave, campo in self.campos_regiones.items()
                      if clave in confirmadas and
                      round(campo.value() * (1 if clave.endswith('_rpm') else 1000000)) !=
                      round(confirmadas[clave] * (1 if clave.endswith('_rpm') else 1000000))]
        if pendientes:
            texto = 'Borrador sin confirmar · ' + ', '.join(pendientes)
        elif len(confirmadas) < 9:
            texto = 'Esperando configuración regional de la ESP32.'
        else:
            texto = 'Parámetros regionales confirmados.'
        self.estado_envio_regiones.setText(texto)
        self.estado_envio_regiones.setStyleSheet('color: #a65d00; font-weight: 600;' if pendientes else '')

    def enviar_regiones_pid(self):
        estado = self.banco.estado_actual()
        if not estado.get('activo') or estado.get('fuente') != 'ESP32' or estado.get('ultimo', {}).get('modo') in ACTIVOS:
            self.mensaje('Configura las regiones con la ESP32 conectada y el ensayo detenido.', error=True)
            return
        for zona in ('alta', 'baja'):
            if not any(self.campos_regiones[f'{zona}_{k}'].value() > 0 for k in ('kp', 'ki', 'kd')):
                self.mensaje('Cada región necesita al menos una ganancia positiva.', error=True)
                return
        # Desactivar antes de modificar permite cambiar todas las ganancias sin estados parciales.
        if not self.enviar('region_off'):
            return
        for clave, prefijo in (('umbral_rpm', 'region_umbral'), ('banda_rpm', 'region_banda')):
            if not self.enviar(prefijo + str(self.campos_regiones[clave].value())):
                return
        for zona in ('alta', 'baja'):
            for ganancia in ('kp', 'ki', 'kd'):
                if not self.enviar(f'{zona}_{ganancia}' + format(self.campos_regiones[f'{zona}_{ganancia}'].value(), '.6f')):
                    return
        self.mensaje('Configuración enviada. Espera las confirmaciones antes de activar regiones.')

    def enviar_modo_regiones(self, activar):
        estado = self.banco.estado_actual()
        if not estado.get('activo') or estado.get('fuente') != 'ESP32' or estado.get('ultimo', {}).get('modo') in ACTIVOS:
            self.mensaje('Cambia el modo regional solo entre ensayos con la ESP32 conectada.', error=True)
            return
        if activar and not self._regiones_confirmadas(estado):
            self.mensaje('Guarda y confirma los valores regionales antes de activarlos.', error=True)
            return
        self.enviar('region_on' if activar else 'region_off')

    def _regiones_confirmadas(self, estado):
        confirmadas = estado.get('regiones_pid', {})
        return all(clave in confirmadas and
                   round(campo.value() * (1 if clave.endswith('_rpm') else 1000000)) ==
                   round(confirmadas[clave] * (1 if clave.endswith('_rpm') else 1000000))
                   for clave, campo in self.campos_regiones.items())

    def _actualizar_perfil(self, estado):
        rpm = estado.get('perfil_inicio_rpm')
        confirmacion = (estado.get('confirmacion_perfil'), rpm) if rpm is not None else None
        if confirmacion != self._confirmacion_perfil_vista:
            self._confirmacion_perfil_vista = confirmacion
            if rpm in (1100, 1300):
                self.perfil.blockSignals(True)
                self.perfil.setCurrentIndex(self.perfil.findData(rpm))
                self.perfil.blockSignals(False)
                self._perfil_editado = False
        self.estado_perfil.setText('Confirmado ESP32 · ' + (f'{rpm} RPM' if rpm else 'sin confirmar'))
        self.ayuda_perfil.setText(
            f'Apaga a {rpm + 100} RPM, espera con freno liberado y comienza el ensayo al bajar a {rpm} RPM. '
            'La referencia parte de las RPM medidas al iniciar. La duración se envía al iniciar desde reposo.'
            if rpm else 'Velocidad inicial pendiente de confirmación de la ESP32.')
        self._marcar_perfil()

    def _editar_perfil(self):
        self._perfil_editado = True
        self._marcar_perfil()

    def _marcar_perfil(self):
        rpm = (self.actual or {}).get('perfil_inicio_rpm')
        self.estado_envio_perfil.setText('Perfil confirmado.' if rpm == self.perfil.currentData()
            else 'Sin enviar' if rpm is not None or self._perfil_editado else 'Esperando confirmación de la ESP32.')

    def enviar_perfil(self):
        estado = self.banco.estado_actual()
        if not estado.get('activo') or estado.get('fuente') != 'ESP32' or estado.get('ultimo', {}).get('modo') in ACTIVOS:
            self.mensaje('La velocidad inicial se envía a la ESP32 entre ensayos.', error=True)
            return
        self.enviar('perfil_' + str(self.perfil.currentData()))

    def _actualizar_periodo_pid(self, estado):
        periodo = estado.get('periodo_pid_us')
        confirmacion = (estado.get('confirmacion_periodo_pid'), periodo)
        if confirmacion != self._confirmacion_periodo_vista:
            self._confirmacion_periodo_vista = confirmacion
            if periodo in (20000, 50000):
                self.periodo_pid.blockSignals(True)
                self.periodo_pid.setCurrentIndex(self.periodo_pid.findData(periodo // 1000))
                self.periodo_pid.blockSignals(False)
                self._periodo_editado = False
        self.estado_periodo_pid.setText('Confirmado ESP32 · ' +
            (f'{periodo // 1000} ms' if periodo in (20000, 50000) else 'sin confirmar'))
        self._marcar_periodo_pid()

    def _editar_periodo_pid(self):
        self._periodo_editado = True
        self._marcar_periodo_pid()

    def _marcar_periodo_pid(self):
        periodo = (self.actual or {}).get('periodo_pid_us')
        if periodo == self.periodo_pid.currentData() * 1000:
            texto = 'Periodo confirmado.'
        elif periodo is None and not self._periodo_editado:
            texto = 'Esperando confirmación de la ESP32. Requiere firmware compatible.'
        else:
            texto = 'Sin confirmar · pulsa Enviar periodo.'
        self.estado_envio_periodo.setText(texto)

    def enviar_periodo_pid(self):
        estado = self.banco.estado_actual()
        if not estado.get('activo') or estado.get('fuente') != 'ESP32' or estado.get('ultimo', {}).get('modo') in ACTIVOS:
            self.mensaje('El periodo se envía a la ESP32 entre ensayos.', error=True)
            return
        self.enviar('periodo' + str(self.periodo_pid.currentData()))

    def iniciar_ronda(self):
        estado = self.banco.estado_actual()
        if self._ab_sin_confirmar(estado):
            self.mensaje('Envía y confirma el antibloqueo antes de iniciar la ronda.', error=True)
            return
        ganancias = estado.get('ganancias_pid', {})
        if any(k not in ganancias or round(c.value() * 1000000) != round(ganancias[k] * 1000000)
               for k, c in self.ganancias_pid.items()):
            self.mensaje('Envía y confirma las ganancias seleccionadas antes de iniciar la ronda.', error=True)
            return
        if estado.get('perfil_inicio_rpm') != self.perfil.currentData():
            self.mensaje('Envía y confirma la velocidad inicial antes de iniciar la ronda.', error=True)
            return
        try:
            self.banco.iniciar_ronda(dict(curva=self.curva.currentData(),
                duracion_ms=round(self.duracion.value() * 1000)))
            self.mensaje('Ronda iniciada · primero 20 ms y después 50 ms.')
        except (ValueError, OSError) as exc:
            self.mensaje(str(exc), error=True)
        self.actualizar()

    def iniciar_ronda_regiones(self):
        estado = self.banco.estado_actual()
        ganancias = estado.get('ganancias_pid', {})
        if self._ab_sin_confirmar(estado):
            self.mensaje('Envía y confirma el antibloqueo antes de iniciar la ronda.', error=True)
            return
        if not self._regiones_confirmadas(estado):
            self.mensaje('Guarda y confirma los valores de ambas regiones antes de iniciar.', error=True)
            return
        if any(k not in ganancias or round(campo.value() * 1000000) != round(ganancias[k] * 1000000)
               for k, campo in self.ganancias_pid.items()):
            self.mensaje('Envía y confirma las ganancias fijas antes de iniciar.', error=True)
            return
        if (estado.get('perfil_inicio_rpm') != self.perfil.currentData()
                or estado.get('periodo_pid_us') != self.periodo_pid.currentData() * 1000):
            self.mensaje('Confirma el perfil y el periodo seleccionados antes de iniciar.', error=True)
            return
        try:
            self.banco.iniciar_ronda_regiones(dict(curva=self.curva.currentData(),
                duracion_ms=round(self.duracion.value() * 1000)))
            self.mensaje('Ronda regional iniciada · alterna fijo y regional tres veces.')
        except (ValueError, OSError) as exc:
            self.mensaje(str(exc), error=True)
        self.actualizar()

    def _actualizar_ronda_regiones(self, ronda):
        fase = ronda.get('fase')
        nombres = {'CONFIGURANDO': 'Confirmando configuración',
            'ESPERANDO INICIO': 'Preparando el giro', 'ENSAYO': 'Ensayo en curso',
            'ESPERANDO REPOSO': 'Esperando el reposo del disco', 'FINALIZANDO': 'Confirmando el final',
            'RESTAURANDO': 'Restaurando el modo de ganancias inicial',
            'COMPLETADA': 'Seis corridas completadas', 'INTERRUMPIDA': 'Ronda interrumpida'}
        texto = nombres.get(fase, 'Tres pares con la configuración confirmada de la ESP32.')
        if ronda.get('activa') and fase != 'RESTAURANDO':
            modo = 'regional' if ronda['regional'] else 'fijo'
            texto = f"Corrida {ronda['paso']} de {ronda['cantidad']} · {modo} · {texto}"
        if ronda.get('motivo'):
            texto += '\n' + ronda['motivo']
        self.estado_ronda_regiones.setText(texto)
        if fase == 'COMPLETADA' and ronda['id'] != self._ronda_regiones_vista:
            self.ver_resultados_regiones()

    def ver_resultados_regiones(self):
        estado = self.banco.estado_actual()
        ronda = estado.get('ronda_regiones', {})
        if ronda.get('fase') != 'COMPLETADA' or 'resultado_regiones' in self._trabajos:
            return
        self._ronda_regiones_vista = ronda['id']
        carpeta = Path(estado['carpeta'])

        def leer():
            resultado = resumir_ronda_regiones(carpeta, ronda)
            ruta = resolver_carpeta_captura(carpeta) / f"comparacion_regiones_{ronda['id']}.json"
            temporal = ruta.with_suffix('.tmp')
            temporal.write_text(json.dumps(dict(ronda=ronda, **resultado), ensure_ascii=False,
                                            indent=2, allow_nan=False), encoding='utf-8')
            temporal.replace(ruta)
            return resultado

        self._ejecutar('resultado_regiones', leer, self._mostrar_resultados_regiones)

    def _mostrar_resultados_regiones(self, resultado):
        if self.visor_ronda_regiones is not None:
            self.visor_ronda_regiones.hide()
            self.visor_ronda_regiones.deleteLater()
        ventana = QDialog(self)
        ventana.setWindowTitle('Ronda de ganancias · fijo y regional')
        ventana.resize(860, 435)
        caja = QVBoxLayout(ventana)
        tabla = QTableWidget(len(resultado['filas']), 8)
        tabla.setHorizontalHeaderLabels(['Par', 'Ensayo', 'Ganancias', 'RPM iniciales', 'MAE · RPM',
                                         'RMSE · RPM', 'Cobertura', 'Cobertura común'])
        tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        tabla.verticalHeader().hide()
        tabla.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        for indice, fila in enumerate(resultado['filas']):
            valores = (str(fila['par']), str(fila['ensayo']), 'Regional' if fila['regional'] else 'Fijas',
                       numero(fila['rpm_inicial'], 1), numero(fila['mae'], 2), numero(fila['rmse'], 2),
                       (numero(fila['cobertura'], 1) + ' %') if fila['cobertura'] is not None else '—',
                       (numero(fila['cobertura_comun'], 1) + ' %') if fila['cobertura_comun'] is not None else '—')
            for columna, valor in enumerate(valores):
                tabla.setItem(indice, columna, QTableWidgetItem(valor))
        caja.addWidget(tabla)
        caja.addWidget(self._ayuda('El error de cada par usa los tiempos con datos válidos en ambas corridas. '
                                   'La cobertura muestra cuánto del tramo común tiene datos válidos.'))
        if resultado['avisos']:
            avisos = QPlainTextEdit('\n'.join(resultado['avisos']))
            avisos.setReadOnly(True)
            avisos.setMaximumHeight(90)
            caja.addWidget(avisos)
        self.visor_ronda_regiones = ventana
        ventana.show()

    def _actualizar_ronda(self, estado):
        r = estado.get('ronda_periodos', {})
        fase = r.get('fase', 'SIN RONDA')
        nombres = {'CONFIGURANDO': 'Confirmando configuración', 'ESPERANDO INICIO': 'Preparando el giro',
            'ENSAYO': 'Ensayo en curso', 'ESPERANDO REPOSO': 'Esperando baja velocidad o parada inferida estable',
            'FINALIZANDO': 'Confirmando el final', 'COMPLETADA': 'Ronda completada', 'INTERRUMPIDA': 'Ronda interrumpida'}
        texto = nombres.get(fase, 'Dos ensayos consecutivos con la misma configuración.')
        if r.get('activa'):
            texto += ' · ' + str(r['periodo_ms']) + ' ms'
        if r.get('motivo'):
            texto += '\n' + r['motivo']
        self.estado_ronda.setText(texto)
        if fase == 'COMPLETADA' and r.get('id') != self._ronda_resultado_visto:
            self.ver_resultados_ronda()

    def ver_resultados_ronda(self, forzar=False):
        estado = self.banco.estado_actual()
        ronda = estado.get('ronda_periodos', {})
        if ronda.get('fase') != 'COMPLETADA':
            return
        if not forzar and ronda.get('id') == self._ronda_resultado_visto:
            return
        if 'resultado_ronda' in self._trabajos:
            return
        self._ronda_resultado_visto = ronda['id']
        carpeta = Path(estado['carpeta'])

        def leer():
            ensayos = cargar_captura(carpeta)
            elegidos = []
            for c in ronda['corridas']:
                candidatos = [e for e in ensayos if e.numero == c['numero'] and e.inicio_ms == c['inicio_ms']]
                if len(candidatos) != 1:
                    raise ValueError('No se pudo identificar de forma única un ensayo de la ronda.')
                elegidos.append(candidatos[0])
            resultado = comparar(*elegidos)
            resumen = {k: v for k, v in resultado.items() if k != 'grafica'}
            ruta = resolver_carpeta_captura(carpeta) / ('comparacion_ronda_' + ronda['id'] + '.json')
            ruta.write_text(json.dumps(dict(ronda=ronda, comparacion=resumen), ensure_ascii=False,
                                      indent=2, allow_nan=False), encoding='utf-8')
            return elegidos

        def mostrar(ensayos):
            self.abrir_comparador()
            for i, ensayo in enumerate(ensayos):
                self.comparador.establecer_captura(i, carpeta, [ensayo])
            self.mensaje('Ronda completada. Resultados abiertos y comparación guardada en la captura.')

        self._ejecutar('resultado_ronda', leer, mostrar)

    def abrir_analisis(self):
        if not hasattr(self, 'analisis'):
            from .ventana_analisis import VentanaAnalisis
            self.analisis = VentanaAnalisis(self,
                self.banco.salida if hasattr(self.banco, 'salida') else RAIZ.parent / 'capturas')
        self._actualizar_analisis()
        self.analisis.show()
        self.analisis.raise_()
        self.analisis.activateWindow()

    def _actualizar_analisis(self, *_):
        if hasattr(self, 'analisis'):
            estado = self.actual or {}
            confirmadas = {k: v for k, v in estado.get('ganancias_pid', {}).items()
                           if estado.get('confirmaciones_ganancias_pid', {}).get(k) is not None}
            if estado.get('fuente') != 'ESP32' or not estado.get('activo'):
                confirmadas = {}
            self.analisis.actualizar_ganancias(confirmadas,
                {k: campo.value() for k, campo in self.ganancias_pid.items()})
            self.analisis.actualizar_sesion(estado)

    def abrir_identificacion(self):
        if not hasattr(self, 'identificacion'):
            self.identificacion = VentanaIdentificacion(self,
                self.banco.salida if hasattr(self.banco, 'salida') else RAIZ.parent / 'capturas')
        self.identificacion.actualizar_ronda(self.banco.estado_actual())
        self.identificacion.show()
        self.identificacion.raise_()
        self.identificacion.activateWindow()

    def abrir_comparador(self):
        if self.comparador is None:
            self.comparador = VentanaComparacion(self, self.banco.salida if hasattr(self.banco, 'salida') else RAIZ.parent / 'capturas')
        self.comparador.show()
        self.comparador.raise_()
        self.comparador.activateWindow()

    def enviar_texto(self):
        texto = self.comando.text().strip()
        if texto and self.enviar(texto):
            self.comando.clear()

    def iniciar_ciclo(self, comando):
        estado = self.banco.estado_actual()
        modo = estado.get('ultimo', {}).get('modo')
        if estado.get('fuente') == 'ESP32' and self._ab_sin_confirmar(estado):
            self.mensaje('Envía y confirma el antibloqueo antes de iniciar.', error=True)
            return
        if comando == 'auto_pid' and estado.get('fuente') == 'ESP32':
            seleccionada = self.curva.currentData()
            if modo in ACTIVOS:
                if estado.get('curva') != seleccionada:
                    self.mensaje('La figura seleccionada no está confirmada en la ESP32. Cancela la preparación, aplica la figura y vuelve a iniciar.', error=True)
                    return
            elif not self.enviar('curva_' + seleccionada):
                return
        if modo not in ACTIVOS:
            if not self.enviar('tiempo' + str(round(self.duracion.value() * 1000))):
                return
        self.enviar(comando)

    def alternar_pausa(self):
        self.pausado = not self.pausado
        self.boton_pausa.setText('Reanudar vista' if self.pausado else 'Pausar vista')
        if not self.pausado:
            self.actualizar()

    def redibujar(self):
        if self.vista:
            for grafica in self.graficas.values():
                grafica.establecer_datos(self.vista['historia'], self.ventana_tiempo.currentData(),
                                         self.cruda.isChecked(), self.vista.get('marcas_grafica', ()),
                                         mostrar_candidatos=self.candidatos_visibles.isChecked())

    def _controles(self):
        estado = self.actual or {}
        conectado = bool(estado.get('activo'))
        ocupado = self._ocupado() or self._espera_cancelacion is not None
        real = (estado.get('fuente') if conectado else self.fuente.currentData()) == 'ESP32'
        ronda_activa = (estado.get('ronda_periodos', {}).get('activa', False)
                        or estado.get('ronda_identificacion', {}).get('activa', False)
                        or estado.get('ronda_regiones', {}).get('activa', False))
        en_ensayo = conectado and (estado.get('ultimo', {}).get('modo') in ACTIVOS or ronda_activa)
        self.fuente.setEnabled(not conectado and not ocupado)
        self.campos_sim.setEnabled(not conectado and not ocupado)
        self.puerto.setEnabled(not conectado and not ocupado)
        self.boton_buscar.setEnabled(not conectado and not ocupado and 'buscar' not in self._trabajos)
        self.boton_conectar.setEnabled(not conectado and not ocupado)
        self.boton_desconectar.setEnabled(conectado and not ocupado)
        for boton in self.botones_comando:
            boton.setEnabled(conectado and not ocupado)
        for campo in self.ganancias_pid.values():
            campo.setEnabled(real and not en_ensayo and not ocupado)
        for campo in self.campos_regiones.values():
            campo.setEnabled(real and not en_ensayo and not ocupado)
        for boton in (self.boton_guardar_regiones, self.boton_region_on, self.boton_region_off):
            boton.setEnabled(conectado and real and not en_ensayo and not ocupado)
        self.boton_ganancias_pid.setEnabled(conectado and real and not en_ensayo and not ocupado)
        disponible_ab = conectado and real and not en_ensayo and not ocupado and not estado.get('ab_pendiente')
        espera_pert = estado.get('pert_espera')
        armada = estado.get('pert_armada')
        self.boton_armar_pert.setEnabled(disponible_ab and espera_pert is None)
        self.momento_pert.setEnabled(disponible_ab and espera_pert is None)
        self.boton_desarmar_pert.setEnabled(disponible_ab and (
            ((armada is True or estado.get('pert_rechazada')) and espera_pert is None) or
            (espera_pert is not None and espera_pert >= 5)))
        if espera_pert is not None:
            texto_pert = ('Esperando confirmación de la ESP32…' if espera_pert < 5 else
                          'Sin respuesta · consulta la ESP32 o comprueba el firmware.')
        elif estado.get('pert_rechazada'):
            texto_pert = 'La ESP32 rechazó el cambio. Comprueba la versión del firmware.'
        elif armada is True:
            momento = estado.get('pert_momento')
            texto_pert = f'Armada · {50 if momento is None else momento} % del siguiente Ciclo PID.'
        else:
            texto_pert = 'Pulso para el siguiente Ciclo PID.'
        self.estado_pert.setText(texto_pert)
        self.ab_modo.setEnabled(disponible_ab)
        self.ab_ajustes.setEnabled(disponible_ab)
        self.boton_enviar_ab.setEnabled(disponible_ab)
        self.boton_consultar_ab.setEnabled(conectado and real and not ocupado)
        self.periodo_pid.setEnabled(real and not en_ensayo and not ocupado)
        self.boton_periodo_pid.setEnabled(conectado and real and not en_ensayo and not ocupado)
        self.perfil.setEnabled(real and not en_ensayo and not ocupado)
        self.boton_perfil.setEnabled(conectado and real and not en_ensayo and not ocupado)
        self.boton_pico.setEnabled(conectado and not real and not ocupado)
        self.boton_sensor_on.setEnabled(conectado and real and not en_ensayo and not ocupado)
        self.boton_sensor_off.setEnabled(conectado and real and not en_ensayo and not ocupado)
        self.curva.setEnabled(not en_ensayo and not ocupado)
        self.boton_curva.setEnabled(conectado and not en_ensayo and not ocupado)
        self.boton_carpeta.setEnabled(bool(estado.get('carpeta')))
        self.boton_ronda_regiones.setEnabled(conectado and real and not en_ensayo and not ocupado)
        self.boton_resultado_regiones.setEnabled(estado.get('ronda_regiones', {}).get('fase') == 'COMPLETADA'
            and 'resultado_regiones' not in self._trabajos)
        self.boton_ronda.setEnabled(conectado and real and not en_ensayo and not ocupado)
        self.boton_resultado_ronda.setEnabled(estado.get('ronda_periodos', {}).get('fase') == 'COMPLETADA'
            and 'resultado_ronda' not in self._trabajos)
        if ronda_activa:
            for boton in self.botones_comando:
                boton.setEnabled(conectado and not ocupado and boton in
                    (self.boton_cancelar, self.boton_motor_off, self.boton_estado))
        for campo in (self.duracion, self.angulo_fijo, self.angulo_manual, self.comando):
            campo.setEnabled(not ronda_activa and not ocupado)
        if real:
            activa = NOMBRES_CURVA.get(estado.get('curva'), 'sin confirmar')
            self.estado_curva.setText('ESP32 · figura activa ' + activa + '. Pulsa Aplicar figura para confirmar la selección.')
        else:
            self.estado_curva.setText('Figura activa · ' + NOMBRES_CURVA.get(estado.get('curva'), self.curva.currentText()))

    def actualizar(self):
        estado = self.banco.estado_actual()
        self.actual = estado
        d = estado.get('ultimo', {})
        self._actualizar_ganancias_pid(estado)
        self._actualizar_regiones_pid(estado)
        self._actualizar_analisis()
        self._actualizar_perfil(estado)
        self._actualizar_periodo_pid(estado)
        self._actualizar_antibloqueo(estado)
        self._actualizar_ronda(estado)
        self._actualizar_ronda_regiones(estado.get('ronda_regiones', {}))
        if hasattr(self, 'identificacion'):
            self.identificacion.actualizar_ronda(estado)
        if estado.get('ronda_identificacion', {}).get('activa'):
            self.estado_ronda.setText('Ronda de identificación activa · consulta su ventana o pulsa Cancelar.')
        edad = estado.get('edad_diag_s')
        calidad = 'esperando diagnóstico' if edad is None else 'diagnóstico hace ' + numero(edad, 1) + ' s'
        if estado.get('activo') and (edad is None or edad > 1):
            calidad += ' · SIN DATOS RECIENTES'
        fuente = 'ESP32' if estado.get('fuente') == 'ESP32' else 'Simulación'
        self.conexion_cabecera.setText(fuente + ' conectada' if estado.get('activo') else 'Sin conexión')
        self.estado_conexion.setText(('● Conectado' if estado.get('activo') else '○ Desconectado') +
            ' · ' + estado.get('fuente', '') + ' · ' + d.get('modo', 'REPOSO') + ' · ' + calidad)
        self.carpeta.setText(estado.get('carpeta') or 'Se crea al conectar la fuente.')
        if estado.get('error'):
            self.mensaje(estado['error'], error=True)
        for evento in estado.get('eventos', []):
            if evento['id'] > self.ultimo_evento:
                self.eventos.appendPlainText(evento['hora'] + '  ' + evento['texto'])
                self.ultimo_evento = evento['id']
        if not self.pausado:
            self.vista = estado
            self._presentar(d, estado)
            self.redibujar()
        self._controles()
        if self._espera_cancelacion is not None:
            cerrar = self._estado_salida
            confirmado = d.get('modo') == 'CANCELADO' and d.get('motor_encendido') == 0 and estado.get('activo')
            # Exigir una muestra posterior al comando, no un CANCELADO de otra corrida.
            nuevo = any(e['id'] > self._espera_cancelacion[1] and 'ENSAYO_CANCELADO' in e['texto'] for e in estado.get('eventos', []))
            if confirmado and nuevo:
                self._espera_cancelacion = None
                self._desconectar_ahora(cerrar)
            elif time.monotonic() > self._espera_cancelacion[0]:
                self._espera_cancelacion = None
                self.mensaje('No se confirmó la cancelación. La ventana seguirá abierta. Comprueba el motor y la comunicación.', error=True)
                self._controles()

    def _presentar(self, d, estado):
        for clave, etiqueta in self.valores.items():
            valor = d.get(clave) if clave != 'tiempo' else (d['tiempo_ensayo_ms'] / 1000 if d.get('tiempo_ensayo_ms') is not None else None)
            etiqueta.setText(numero(valor, 2 if clave == 'u_aplicada' else 1 if clave == 'tiempo' else 0))
        resumen = estado.get('resumen_ensayo')
        if resumen:
            self.valores['error_rpm'].setText(resumen['texto'])
        self.unidades['error_rpm'].setText(resumen['detalle'] if resumen else 'medida − referencia')
        self.unidades['rpm_mostrada'].setText('RPM · cero estimado' if d.get('cero_estimado') else 'RPM')
        campos = [
            ('Modo', d.get('modo', '—')), ('Medición', d.get('estado_medicion', '—')),
            ('Estado PID', d.get('pid_estado', '—')),
            ('Motor ordenado', '—' if d.get('motor_encendido') is None else 'ENCENDIDO' if d['motor_encendido'] else 'APAGADO'),
            ('RPM cruda', numero(d.get('rpm_cruda'))), ('RPM del CSV histórico', numero(d.get('rpm_csv'))),
            ('Antigüedad · ms', numero(d['antiguedad_us'] / 1000, 1) if d.get('antiguedad_us') is not None else '—'),
            ('Pulsos aceptados', numero(d.get('pulsos_aceptados'))), ('Pulsos cortos rechazados', numero(d.get('pulsos_rechazados'))),
            ('Ventanas por vuelta · ESP32', numero(estado.get('marcas_por_vuelta'))),
            ('Intervalos por medición · ESP32', numero(estado.get('intervalos_medicion'))),
            ('Saltos rechazados', numero(d.get('saltos_rechazados'))), ('Pérdidas de cola', numero(d.get('perdidos_cola'))),
            ('Último periodo rechazado · µs', numero(d.get('ultimo_periodo_rechazado_us'))),
            ('Intervalo PID · ms', numero(d['pid_dt_us'] / 1000, 1) if d.get('pid_dt_us') is not None else '—'),
            ('Periodos omitidos', numero(d.get('pid_omitidos'))),
            ('Tiempo de cálculo · µs', 'No medido en ESP32' if estado.get('fuente') == 'SIMULACION' else numero(d.get('pid_tiempo_calculo_us'))),
        ]
        for fila, (nombre, valor) in enumerate(campos):
            if nombre not in self.etiquetas_diagnostico:
                etiqueta = QLabel(nombre)
                dato = QLabel()
                for elemento in (etiqueta, dato):
                    elemento.setWordWrap(True)
                    elemento.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                etiqueta.setStyleSheet('color: #65718a; font-size: 11px;')
                dato.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.diagnostico.addWidget(etiqueta, fila, 0)
                self.diagnostico.addWidget(dato, fila, 1)
                self.etiquetas_diagnostico[nombre] = dato
            self.etiquetas_diagnostico[nombre].setText(str(valor))
        sensor = estado.get('sensor', {})
        self.estado_sensor.setText(('Diagnóstico activo' if sensor.get('activo') else 'Diagnóstico desactivado') +
            ' · nivel ' + numero(sensor.get('nivel')) + ' · pérdidas ' + str(sensor.get('perdidos', 0)))
        cambios = sensor.get('cambios', [])
        self.tabla_sensor.setRowCount(len(cambios))
        for fila, cambio in enumerate(cambios):
            for columna, clave in enumerate(('numero', 'tiempo_us', 'intervalo_us', 'nivel', 'aceptados', 'cortos')):
                self.tabla_sensor.setItem(fila, columna, QTableWidgetItem(str(cambio[clave])))

    def confirmar_cancelacion(self, cerrar):
        dialogo = QMessageBox(self)
        dialogo.setWindowTitle('Hay una prueba o un motor activo')
        dialogo.setText('Para ' + ('cerrar la aplicación' if cerrar else 'desconectar') + ', primero se enviará Cancelar y se esperará su confirmación.')
        aceptar = dialogo.addButton('Cancelar y ' + ('cerrar' if cerrar else 'desconectar'), QMessageBox.ButtonRole.AcceptRole)
        volver = dialogo.addButton('Volver', QMessageBox.ButtonRole.RejectRole)
        dialogo.setDefaultButton(volver)
        dialogo.exec()
        return dialogo.clickedButton() is aceptar

    def confirmar_sin_conexion(self, cerrar):
        dialogo = QMessageBox(self)
        dialogo.setWindowTitle('Sin comunicación con la ESP32')
        dialogo.setText('El último estado recibido indicaba una prueba o un motor activo. Sin conexión no se puede confirmar su parada desde la aplicación.')
        aceptar = dialogo.addButton('Cerrar ventana' if cerrar else 'Cerrar captura', QMessageBox.ButtonRole.AcceptRole)
        volver = dialogo.addButton('Volver', QMessageBox.ButtonRole.RejectRole)
        dialogo.setDefaultButton(volver)
        dialogo.exec()
        return dialogo.clickedButton() is aceptar

    def desconectar(self, cerrar=False):
        if self._ocupado() or self._trabajos:
            if cerrar:
                self._cierre_al_terminar = True
            return
        estado = self.banco.estado_actual()
        d = estado.get('ultimo', {})
        activo = (d.get('modo') in ACTIVOS or d.get('motor_encendido') == 1
                  or estado.get('ronda_periodos', {}).get('activa', False)
                  or estado.get('ronda_identificacion', {}).get('activa', False)
                        or estado.get('ronda_regiones', {}).get('activa', False))
        if not estado.get('activo') and estado.get('fuente') == 'ESP32' and activo:
            if not self.confirmar_sin_conexion(cerrar):
                return
            self._cierre_sin_confirmacion = True
        if estado.get('activo') and estado.get('fuente') == 'ESP32' and activo:
            if not self.confirmar_cancelacion(cerrar):
                return
            id_anterior = self.banco.secuencia
            if self.enviar('cancelar'):
                self._estado_salida = cerrar
                self._espera_cancelacion = (time.monotonic() + 4, id_anterior)
                self.mensaje('Esperando confirmación de cancelación…')
                self._controles()
            return
        self._desconectar_ahora(cerrar)

    def _desconectar_ahora(self, cerrar=False):
        def listo(_):
            self.mensaje('Fuente desconectada. Captura guardada.')
            self.actualizar()
            if cerrar:
                self._cierre_al_terminar = True
        self._ejecutar('desconectar', self.banco.desconectar, listo)

    def closeEvent(self, evento):
        if self._espera_cancelacion is not None:
            evento.ignore()
            return
        estado = self.banco.estado_actual()
        d = estado.get('ultimo', {})
        sin_parada = estado.get('fuente') == 'ESP32' and (d.get('modo') in ACTIVOS or d.get('motor_encendido') == 1)
        if self._trabajos or estado.get('activo') or (sin_parada and not self._cierre_sin_confirmacion):
            evento.ignore()
            self.desconectar(cerrar=True)
            return
        self.reloj.stop()
        self.reloj_puertos.stop()
        evento.accept()

    def abrir_carpeta(self):
        ruta = self.banco.estado_actual().get('carpeta')
        if ruta:
            QDesktopServices.openUrl(QUrl.fromLocalFile(ruta))

    def guardar_grafica(self):
        archivo, _ = QFileDialog.getSaveFileName(self, 'Guardar gráfica de velocidad', 'seguimiento_frenado.png', 'Imagen PNG (*.png)')
        if archivo:
            if not Path(archivo).suffix:
                archivo += '.png'
            if self.graficas['velocidad'].grab().save(archivo, 'PNG'):
                self.mensaje('Gráfica guardada · ' + archivo)
            else:
                self.mensaje('No se pudo guardar la gráfica.', error=True)


def aplicar_tema(app):
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    paleta = QStyleFactory.create('Fusion').standardPalette()
    rol = QPalette.ColorRole
    paleta.setColor(rol.Window, QColor('#f2f4f7'))
    paleta.setColor(rol.Base, QColor('#ffffff'))
    paleta.setColor(rol.Highlight, QColor('#e4eeff'))
    for texto in (rol.WindowText, rol.Text, rol.ButtonText, rol.HighlightedText):
        for grupo in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
            paleta.setColor(grupo, texto, QColor('#18243b'))
    app.setPalette(paleta)
    app.setStyleSheet(ESTILO)


def ejecutar(salida=None, simulacion=False):
    app = QApplication.instance() or QApplication([])
    aplicar_tema(app)
    ventana = VentanaBanco(Banco(salida or RAIZ.parent / 'capturas' / 'escritorio'))
    ventana.show()
    if simulacion:
        ventana.fuente.setCurrentIndex(1)
        QTimer.singleShot(0, ventana.conectar)
    anterior = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, lambda *_: ventana.close())
    try:
        return app.exec()
    finally:
        signal.signal(signal.SIGINT, anterior)
