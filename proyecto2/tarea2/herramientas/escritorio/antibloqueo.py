"""Revisión de eventos guardados sin enviar órdenes a la maqueta."""
from pathlib import Path
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QFileDialog, QTableWidget, QTableWidgetItem, QHeaderView
from antibloqueo_panel import leer_eventos


class VentanaAntibloqueo(QWidget):
    def __init__(self, carpeta='', parent=None):
        super().__init__(parent)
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
        aviso = QLabel('La detección no demuestra bloqueo físico. Los tiempos pertenecen al reloj de cada captura. Los reinicios y ensayos se conservan como separadores.')
        aviso.setWordWrap(True)
        caja.addWidget(aviso)
        self.tabla = QTableWidget(0, 5)
        self.tabla.setHorizontalHeaderLabels(['Archivo', 'Tiempo · ms', 'Evento', 'Detalle', 'Código original'])
        self.tabla.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.tabla.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        caja.addWidget(self.tabla)
        if carpeta:
            self.cargar()
        else:
            self.resumen.setText('Selecciona una carpeta que contenga eventos_*.csv.')

    def elegir(self):
        carpeta = QFileDialog.getExistingDirectory(self, 'Carpeta de captura', self.carpeta)
        if carpeta:
            self.carpeta = carpeta
            self.cargar()

    def cargar(self):
        try:
            filas, omitidas = leer_eventos(self.carpeta)
        except (ValueError, OSError) as exc:
            self.tabla.setRowCount(0)
            self.resumen.setText(str(exc))
            return
        self.tabla.setRowCount(len(filas))
        for i, f in enumerate(filas):
            valores = [f['archivo'], f['tiempo_ms'], f['titulo'], f['detalle'], f['tipo']]
            for j, v in enumerate(valores):
                self.tabla.setItem(i, j, QTableWidgetItem(str(v)))
        detecciones = sum(f['tipo'] == 'AB_OBS_DETECCION' for f in filas)
        liberaciones = sum(f['tipo'] == 'AB_LIBERACION_INICIO' for f in filas)
        regresos = sum(f['tipo'] == 'AB_RETORNO_FIN' for f in filas)
        self.resumen.setText(f'{Path(self.carpeta)}\nDetecciones {detecciones} · liberaciones {liberaciones} · regresos completados {regresos} · filas ilegibles {omitidas}' +
            ('\nEsta captura no registra eventos del antibloqueo.' if not any(f['tipo'].startswith('AB_') for f in filas) else ''))
