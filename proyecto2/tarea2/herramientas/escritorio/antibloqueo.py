"""Revisión de eventos guardados sin enviar órdenes a la maqueta."""
from pathlib import Path
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QHeaderView, QLabel,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from antibloqueo_panel import leer_eventos
from catalogo_capturas import resolver_carpeta_captura
from .selector_capturas import elegir_captura


EVENTOS_PRINCIPALES = {
    'REINICIO', 'ENSAYO_PID_INICIO', 'ENSAYO_CANCELADO', 'AB_OBS_MODO',
    'AB_OBS_CANDIDATO', 'AB_OBS_DESCARTE', 'AB_OBS_DETECCION', 'AB_OBS_FIN_EPISODIO',
    'AB_LIBERACION_INICIO', 'AB_RETORNO_INICIO', 'AB_RETORNO_FIN',
    'AB_I_LIMITE', 'AB_CFG_RECHAZADA', 'AB_ACTUACION_OMITIDA',
    'PERT_INICIO', 'PERT_INICIO_PROGRAMADO_MS', 'PERT_INICIO_ENSAYO_MS',
    'PERT_FIN', 'PERT_INTERRUMPIDA', 'PERT_OMITIDA',
}


class VentanaAntibloqueo(QWidget):
    def __init__(self, carpeta='', parent=None):
        super().__init__(parent)
        self.setObjectName('contenido')
        self.filas = []
        self.setWindowTitle('Antibloqueo · revisar captura')
        self.resize(1000, 620)
        self.carpeta = carpeta
        caja = QVBoxLayout(self)
        fila = QHBoxLayout()
        elegir = QPushButton('Elegir carpeta de captura')
        elegir.clicked.connect(self.elegir)
        recargar = QPushButton('Actualizar lectura')
        recargar.clicked.connect(self.cargar)
        fila.addWidget(elegir); fila.addWidget(recargar); fila.addStretch()
        caja.addLayout(fila)
        self.resumen = QLabel()
        self.resumen.setWordWrap(True)
        caja.addWidget(self.resumen)
        aviso = QLabel('El tiempo hasta la decisión va desde que aparece el candidato hasta su descarte o confirmación. '
                       'Usa los tiempos registrados con resolución de 1 ms. '
                       'El tiempo por debajo de la referencia se consulta por separado.')
        aviso.setObjectName('ayuda')
        aviso.setWordWrap(True)
        caja.addWidget(aviso)
        self.mostrar_detalles = QCheckBox('Mostrar configuración y detalles técnicos')
        self.mostrar_detalles.toggled.connect(self._mostrar_eventos)
        caja.addWidget(self.mostrar_detalles)
        self.tabla = QTableWidget(0, 6)
        self.tabla.setHorizontalHeaderLabels(['Archivo', 'Tiempo · ms', 'Evento', 'Detalle', 'Tiempo hasta la decisión · ms', 'Código original'])
        self.tabla.verticalHeader().hide()
        self.tabla.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.tabla.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        caja.addWidget(self.tabla)
        if carpeta:
            self.cargar()
        else:
            self.resumen.setText('Selecciona una carpeta que contenga eventos_*.csv.')

    def elegir(self):
        carpeta = elegir_captura(self, 'Revisar captura de antibloqueo', self.carpeta or '.')
        if carpeta:
            self.carpeta = carpeta
            self.cargar()

    def cargar(self):
        try:
            self.carpeta = str(resolver_carpeta_captura(self.carpeta))
            filas, omitidas = leer_eventos(self.carpeta)
        except (ValueError, OSError) as exc:
            self.filas = []
            self._mostrar_eventos()
            self.resumen.setText(str(exc))
            return
        self.filas = filas
        self._mostrar_eventos()
        candidatos = sum(f['tipo'] == 'AB_OBS_CANDIDATO' for f in filas)
        descartes = sum(f['tipo'] == 'AB_OBS_DESCARTE' for f in filas)
        detecciones = sum(f['tipo'] == 'AB_OBS_DETECCION' for f in filas)
        liberaciones = sum(f['tipo'] == 'AB_LIBERACION_INICIO' for f in filas)
        regresos = sum(f['tipo'] == 'AB_RETORNO_FIN' for f in filas)
        self.resumen.setText(f'{Path(self.carpeta)}\nCandidatos {candidatos} · descartes {descartes} · Detecciones {detecciones} · liberaciones {liberaciones} · regresos completados {regresos} · filas ilegibles {omitidas}' +
            ('\nEsta captura no registra eventos del antibloqueo.' if not any(f['tipo'].startswith('AB_') for f in filas) else ''))

    def _mostrar_eventos(self):
        filas = (self.filas if self.mostrar_detalles.isChecked() else
                 [fila for fila in self.filas if fila['tipo'] in EVENTOS_PRINCIPALES])
        self.tabla.setRowCount(len(filas))
        for i, f in enumerate(filas):
            duracion = f['duracion_candidato_ms']
            valores = [f['archivo'], f['tiempo_ms'], f['titulo'], f['detalle'],
                       '—' if duracion is None else duracion, f['tipo']]
            for j, v in enumerate(valores):
                self.tabla.setItem(i, j, QTableWidgetItem(str(v)))
