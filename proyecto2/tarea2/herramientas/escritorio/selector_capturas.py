"""Selector de carpetas con un resumen de los ensayos registrados."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QLineEdit, QListWidget, QListWidgetItem,
    QVBoxLayout,
)

from catalogo_capturas import carpetas_recientes, resumen_captura


def elegir_captura(padre, titulo, inicio):
    try:
        carpetas = carpetas_recientes(inicio)
    except OSError:
        carpetas = []
    if not carpetas:
        return QFileDialog.getExistingDirectory(padre, titulo, str(inicio))

    dialogo = QDialog(padre)
    dialogo.setWindowTitle(titulo)
    dialogo.resize(770, 540)
    caja = QVBoxLayout(dialogo)
    filtro = QLineEdit()
    filtro.setPlaceholderText('Buscar por nombre, fecha o condición del ensayo')
    caja.addWidget(filtro)
    lista = QListWidget()
    lista.setWordWrap(True)
    caja.addWidget(lista)
    for carpeta in carpetas:
        item = QListWidgetItem(f'{resumen_captura(carpeta)}\n{carpeta.name}', lista)
        item.setData(Qt.ItemDataRole.UserRole, str(carpeta))
        item.setToolTip(str(carpeta))

    botones = QDialogButtonBox(QDialogButtonBox.StandardButton.Open | QDialogButtonBox.StandardButton.Cancel)
    abrir = botones.button(QDialogButtonBox.StandardButton.Open)
    explorar = botones.addButton('Buscar en otra carpeta…', QDialogButtonBox.ButtonRole.ActionRole)
    abrir.setText('Abrir captura')
    botones.button(QDialogButtonBox.StandardButton.Cancel).setText('Cancelar')
    caja.addWidget(botones)
    ruta_alternativa = ''

    def buscar():
        nonlocal ruta_alternativa
        ruta_alternativa = QFileDialog.getExistingDirectory(dialogo, titulo, str(inicio))
        if ruta_alternativa:
            dialogo.accept()

    def filtrar(texto):
        palabras = texto.casefold().split()
        primera_visible = None
        for indice in range(lista.count()):
            item = lista.item(indice)
            visible = all(palabra in item.text().casefold() for palabra in palabras)
            item.setHidden(not visible)
            if visible and primera_visible is None:
                primera_visible = item
        lista.setCurrentItem(primera_visible)
        abrir.setEnabled(primera_visible is not None)

    filtro.textChanged.connect(filtrar)
    botones.accepted.connect(dialogo.accept)
    botones.rejected.connect(dialogo.reject)
    explorar.clicked.connect(buscar)
    lista.itemDoubleClicked.connect(dialogo.accept)
    filtrar('')
    ruta = ''
    if dialogo.exec() == QDialog.DialogCode.Accepted:
        item = lista.currentItem()
        if item is not None and not item.isHidden():
            ruta = item.data(Qt.ItemDataRole.UserRole)
        ruta = ruta_alternativa or ruta
    dialogo.deleteLater()
    return ruta
