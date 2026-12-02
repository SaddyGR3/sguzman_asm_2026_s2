"""Exploración de capturas para preparar la identificación semiautomática."""
from pathlib import Path
from copy import deepcopy
import math

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFileDialog,
    QHBoxLayout, QHeaderView, QGroupBox, QLabel, QPlainTextEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QScrollArea, QTabWidget, QVBoxLayout, QWidget)

from identificar_capturas import revisar_captura
from modelo_identificacion import ajustar_modelo, comprobar_modelo, recuperar_ensayo
from resultados_identificacion import guardar_resultado, cargar_resultado
from .comparacion import GraficaComparacion
from .graficas import AZUL, NARANJA


class VentanaIdentificacion(QDialog):
    def __init__(self, padre, carpeta_inicial):
        super().__init__(padre)
        self.banco_ventana = padre
        self.carpeta_inicial = str(carpeta_inicial)
        self.carpetas = []
        self.revisiones = []
        self.resultado = None
        self.modelo_fijo = None
        self.ruta_guardada = None
        self.usos = []
        self.revision_pendiente = False
        self.ronda_vista = None
        self.setWindowTitle('Identificación · capturas y modelo')
        self.resize(1100, 850)
        marco = QVBoxLayout(self)
        self.pestanas = QTabWidget()
        marco.addWidget(self.pestanas)
        capturas = QWidget()
        desplazamiento = QScrollArea()
        desplazamiento.setWidgetResizable(True)
        desplazamiento.setWidget(capturas)
        self.pestanas.addTab(desplazamiento, 'Capturas')
        raiz = QVBoxLayout(capturas)
        ayuda = QLabel('Agrega carpetas de captura o una carpeta que las contenga. '
            'Revisa los datos y asigna dos corridas de ajuste y una reservada a cada condición.')
        ayuda.setWordWrap(True)
        raiz.addWidget(ayuda)
        self._crear_ronda(raiz)
        fila = QHBoxLayout()
        self.abrir = QPushButton('Agregar carpeta')
        self.abrir.clicked.connect(self.seleccionar)
        self.releer = QPushButton('Volver a revisar')
        self.releer.clicked.connect(self.revisar)
        self.limpiar = QPushButton('Limpiar lista')
        self.limpiar.clicked.connect(self.vaciar)
        for w in (self.abrir, self.releer, self.limpiar):
            fila.addWidget(w)
        raiz.addLayout(fila)
        fila = QHBoxLayout()
        self.marcas = QComboBox()
        for texto, valor in [('Sin confirmar', None), ('1 ventana', 1), ('2 ventanas', 2), ('6 ventanas', 6)]:
            self.marcas.addItem(texto, valor)
        fila.addWidget(QLabel('Ventanas en capturas antiguas'))
        fila.addWidget(self.marcas)
        self.minimo, self.maximo, self.inicio = QDoubleSpinBox(), QDoubleSpinBox(), QDoubleSpinBox()
        for control, valor, limite in ((self.minimo, 150, 10000), (self.maximo, 1300, 10000), (self.inicio, .5, 300)):
            control.setRange(0, limite)
            control.setValue(valor)
        for texto, control in (('RPM mín.', self.minimo), ('RPM máx.', self.maximo), ('Inicio del tramo · s', self.inicio)):
            fila.addWidget(QLabel(texto))
            fila.addWidget(control)
        raiz.addLayout(fila)
        nota = QLabel('El dato manual solo se aplica donde falta el registro de ventanas. '
            'Revisa juntas capturas antiguas del mismo montaje y pulsa Volver a revisar al cambiar los filtros.')
        nota.setWordWrap(True)
        raiz.addWidget(nota)
        self.estado = QLabel('Sin capturas cargadas.')
        self.estado.setWordWrap(True)
        self.estado.setTextFormat(Qt.TextFormat.PlainText)
        raiz.addWidget(self.estado)
        self.tabla = QTableWidget(0, 9)
        self.tabla.setMinimumHeight(200)
        self.tabla.setHorizontalHeaderLabels(['Captura / archivo', 'Ensayo / época', 'Tipo', 'Ángulo', 'Inicio · RPM', 'Duración · s', 'Mediciones', 'Revisión', 'Uso'])
        self.tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.tabla.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tabla.setStyleSheet('QTableWidget { selection-color: #18243b; }')
        self.tabla.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tabla.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.tabla.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tabla.itemSelectionChanged.connect(self.mostrar_detalle)
        raiz.addWidget(self.tabla, 1)
        self.detalle = QPlainTextEdit()
        self.detalle.setReadOnly(True)
        self.detalle.setMaximumHeight(180)
        raiz.addWidget(self.detalle)
        self.grafica = GraficaComparacion('Mediciones únicas del tramo · RPM', [('rpm', AZUL, 'RPM medidas')])
        raiz.addWidget(self.grafica, 1)
        self._crear_modelo()
        self.marcas.currentIndexChanged.connect(self.filtros_modificados)
        for control in (self.minimo, self.maximo, self.inicio):
            control.valueChanged.connect(self.filtros_modificados)

    def seleccionar(self):
        carpeta = QFileDialog.getExistingDirectory(self, 'Agregar capturas', self.carpeta_inicial)
        if carpeta:
            self.agregar_carpeta(carpeta)

    def agregar_carpeta(self, carpeta):
        ruta = Path(carpeta).resolve()
        candidatas = [ruta] if any(ruta.glob('eventos_*.csv')) else [p for p in sorted(ruta.iterdir())
            if p.is_dir() and any(p.glob('eventos_*.csv'))]
        for p in candidatas:
            if p not in self.carpetas:
                self.carpetas.append(p)
        self.carpeta_inicial = str(ruta.parent)
        if candidatas:
            self.revisar()
        else:
            self.estado.setText('No se encontraron capturas en esa carpeta ni en sus subcarpetas inmediatas.')

    def vaciar(self):
        self.carpetas.clear()
        self.mostrar(([], []))

    def revisar(self):
        if not self.carpetas:
            return
        carpetas = list(self.carpetas)
        opciones = dict(marcas_antiguas=self.marcas.currentData(),
            banda=(self.minimo.value(), self.maximo.value()), inicio_minimo=self.inicio.value())
        self.limpiar_modelo()
        self._ocupar_modelo(True)
        self.estado.setText('Revisando capturas…')
        for boton in (self.abrir, self.releer, self.limpiar, self.marcas, self.minimo, self.maximo, self.inicio):
            boton.setEnabled(False)

        def leer():
            revisiones, errores = [], []
            for carpeta in carpetas:
                try:
                    revisiones.extend(revisar_captura(carpeta, **opciones))
                except (OSError, ValueError, KeyError) as exc:
                    errores.append(carpeta.name + ' · ' + str(exc))
            return revisiones, errores

        self.banco_ventana._ejecutar('identificacion_lectura', leer, self.mostrar)

    def mostrar(self, resultado):
        self.limpiar_modelo()
        self._ocupar_modelo(False)
        self.revision_pendiente = False
        self.revisiones, errores = resultado
        self.usos = []
        for boton in (self.abrir, self.releer, self.limpiar, self.marcas, self.minimo, self.maximo, self.inicio):
            boton.setEnabled(True)
        self.tabla.setRowCount(0)
        for e in self.revisiones:
            fila = self.tabla.rowCount()
            self.tabla.insertRow(fila)
            cfg = e.configuracion
            valores = [e.carpeta.name + ' / ' + e.archivo, f'{e.numero} / {e.epoca + 1}', e.modo,
                'Sin confirmar' if e.angulo is None else f'{e.angulo:g}°',
                self.formato(cfg.get('RPM_INICIAL_X100', math.nan) / 100),
                self.formato(cfg.get('ENSAYO_DURACION_MS', math.nan) / 1000), str(len(e.intervalos)),
                'Utilizable' if e.utilizable else 'Revisar motivos']
            for columna, valor in enumerate(valores):
                item = QTableWidgetItem(valor)
                item.setToolTip(str(e.carpeta))
                self.tabla.setItem(fila, columna, item)
            uso = QComboBox()
            for texto, codigo in [('No usar', ''), ('Libre · ajuste', 'libre_ajuste'),
                    ('Libre · reservada', 'libre_reservada'), ('Freno · ajuste', 'freno_ajuste'),
                    ('Freno · reservada', 'freno_reservada')]:
                uso.addItem(texto, codigo)
            uso.setEnabled(e.utilizable and e.modo == 'FIJO')
            uso.currentIndexChanged.connect(self.cambiar_usos)
            self.usos.append(uso)
            self.tabla.setCellWidget(fila, 8, uso)
        cantidad = sum(e.utilizable for e in self.revisiones)
        texto = f'Ensayos encontrados {len(self.revisiones)} · utilizables para preparar el ajuste {cantidad}.'
        if errores:
            texto += '\n' + '\n'.join(errores)
        self.estado.setText(texto)
        self.detalle.clear()
        self.grafica.establecer_datos([], 30, False)
        if self.revisiones:
            self.tabla.selectRow(0)

    @staticmethod
    def formato(valor):
        return f'{valor:.2f}' if math.isfinite(valor) else 'Sin registrar'

    def mostrar_detalle(self):
        i = self.tabla.currentRow()
        if not 0 <= i < len(self.revisiones):
            return
        e = self.revisiones[i]
        cfg = e.configuracion
        lineas = [str(e.carpeta), e.archivo + f' · ensayo {e.numero} · época {e.epoca + 1}',
            e.fuente + ' · ' + e.final,
            'Duración registrada ' + self.formato((e.fin_ms - e.inicio_ms) / 1000 if e.fin_ms is not None else math.nan) + ' s',
            f"Ventanas por vuelta {cfg.get('marcas_efectivas')} · intervalos por medición {cfg.get('intervalos_efectivos')}",
            f'{e.repetidas} repeticiones eliminadas · {e.descartadas} filas descartadas']
        if e.intervalos:
            lineas.append(f"Tramo conservado {e.intervalos[0]['t_inicio_s']:.3f} a {e.intervalos[-1]['t_fin_s']:.3f} s")
        if e.seleccion:
            seleccion = e.seleccion
            lineas.append(f"Filtros de esta revisión · {seleccion['banda_rpm'][0]:g} a {seleccion['banda_rpm'][1]:g} RPM · inicio {seleccion['inicio_minimo_s']:g} s")
        lineas.extend('Revisar · ' + x for x in e.errores)
        lineas.extend('Aviso · ' + x for x in e.avisos)
        self.detalle.setPlainText('\n'.join(lineas))
        # Se muestran los centros de las ventanas observadas. No se interpolan RPM.
        datos = [dict(t_pc_s=x['t_centro_s'], rpm=x['rpm']) for x in e.intervalos]
        self.grafica.establecer_datos(datos, 300, False)


    def _crear_modelo(self):
        pagina = QWidget()
        desplazamiento = QScrollArea()
        desplazamiento.setWidgetResizable(True)
        desplazamiento.setWidget(pagina)
        self.pestanas.addTab(desplazamiento, 'Modelo')
        raiz = QVBoxLayout(pagina)
        ayuda = QLabel('En Capturas asigna cuatro ensayos al ajuste y dos a comprobación reservada. '
            'Confirma los ángulos y pulsa Ajustar modelo. La aplicación estima el rozamiento y '
            'el frenado adicional a ese ángulo. No cambia parámetros de la ESP32.')
        ayuda.setWordWrap(True)
        raiz.addWidget(ayuda)
        fila = QHBoxLayout()
        self.angulo_libre, self.angulo_freno = QDoubleSpinBox(), QDoubleSpinBox()
        for control, valor in ((self.angulo_libre, 45), (self.angulo_freno, 35)):
            control.setRange(0, 180)
            control.setValue(valor)
            control.valueChanged.connect(self.limpiar_modelo)
        fila.addWidget(QLabel('Ángulo con freno liberado · grados'))
        fila.addWidget(self.angulo_libre)
        fila.addWidget(QLabel('Ángulo de frenado · grados'))
        fila.addWidget(self.angulo_freno)
        self.ajustar = QPushButton('Ajustar modelo')
        self.ajustar.clicked.connect(self.ajustar_modelo)
        fila.addWidget(self.ajustar)
        raiz.addLayout(fila)
        fila = QHBoxLayout()
        self.comprobar = QPushButton('Comprobar reservadas')
        self.comprobar.clicked.connect(self.comprobar_reservadas)
        self.guardar = QPushButton('Guardar resultados')
        self.guardar.clicked.connect(self.elegir_guardado)
        self.abrir_resultados = QPushButton('Abrir resultados guardados')
        self.abrir_resultados.clicked.connect(self.elegir_resultado)
        for boton in (self.comprobar, self.guardar, self.abrir_resultados):
            fila.addWidget(boton)
        raiz.addLayout(fila)
        self.estado_resultados = QLabel('Los resultados guardados se pueden abrir sin las capturas originales.')
        self.estado_resultados.setWordWrap(True)
        self.estado_resultados.setTextFormat(Qt.TextFormat.PlainText)
        raiz.addWidget(self.estado_resultados)
        self.comprobacion_reservada = QTableWidget(0, 6)
        self.comprobacion_reservada.setHorizontalHeaderLabels(['Reservada', 'RMSE ajuste · RPM', 'MAE reserva · RPM', 'RMSE reserva · RPM', 'Máximo · RPM', 'Mediciones usadas'])
        self.comprobacion_reservada.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.comprobacion_reservada.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.comprobacion_reservada.setMinimumHeight(100)
        self.comprobacion_reservada.setMaximumHeight(100)
        raiz.addWidget(self.comprobacion_reservada)
        self.resumen_modelo = QPlainTextEdit()
        self.resumen_modelo.setReadOnly(True)
        self.resumen_modelo.setMinimumHeight(160)
        raiz.addWidget(self.resumen_modelo)
        self.metricas_modelo = QTableWidget(0, 6)
        self.metricas_modelo.setMinimumHeight(225)
        self.metricas_modelo.setMaximumHeight(225)
        self.metricas_modelo.setHorizontalHeaderLabels(['Ensayo', 'Uso', 'MAE · RPM', 'RMSE · RPM', 'Error máximo · RPM', 'Mediciones usadas'])
        self.metricas_modelo.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.metricas_modelo.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        raiz.addWidget(self.metricas_modelo, 1)
        self.selector_modelo = QComboBox()
        self.selector_modelo.currentIndexChanged.connect(self.mostrar_prediccion)
        raiz.addWidget(self.selector_modelo)
        self.grafica_modelo = GraficaComparacion('Medición y predicción promediada · RPM',
            [('rpm', AZUL, 'Medida'), ('modelo', NARANJA, 'Modelo')], grande=True)
        raiz.addWidget(self.grafica_modelo, 2)
        self.grafica_error = GraficaComparacion('Error de predicción · modelo − medida · RPM',
            [('error_rpm', NARANJA, 'Error')])
        raiz.addWidget(self.grafica_error)
        nota = QLabel('MAE es el error absoluto medio. RMSE da mayor peso a los errores grandes. '
            'La primera ventana del tramo fija la condición inicial y se excluye del error. '
            'No se corrige la predicción con las mediciones siguientes. No se extrapola a otros ángulos ni a la parada.')
        nota.setWordWrap(True)
        raiz.addWidget(nota)
        self.limpiar_modelo()

    def _ocupar_modelo(self, ocupado):
        self._ocupacion_modelo = ocupado
        for control in (self.ajustar, self.angulo_libre, self.angulo_freno, self.tabla, self.abrir,
                self.releer, self.limpiar, self.marcas, self.minimo, self.maximo, self.inicio):
            control.setEnabled(not ocupado)
        self._controles_resultados()

    def filtros_modificados(self):
        self.revision_pendiente = True
        self.limpiar_modelo()
        self.estado.setText('Filtros modificados. Pulsa Volver a revisar antes de ajustar el modelo.')

    def limpiar_modelo(self, *_, conservar_modelo=False):
        self.resultado = None
        self.ruta_guardada = None
        if not conservar_modelo:
            self.modelo_fijo = None
        if not hasattr(self, 'grafica_modelo'):
            return
        self.resumen_modelo.setPlainText('Modelo fijado. Selecciona las corridas reservadas y pulsa Comprobar reservadas.'
            if self.modelo_fijo is not None else 'Sin modelo ajustado para la selección actual.')
        self.comprobacion_reservada.setRowCount(0)
        self.grafica_error.establecer_datos([], 30, False)
        self.estado_resultados.setText('Sin resultados guardados para esta selección.')
        self._controles_resultados()
        self.metricas_modelo.setRowCount(0)
        self.selector_modelo.clear()
        self.grafica_modelo.establecer_datos([], 30, False)

    def ajustar_modelo(self):
        self.limpiar_modelo()
        if self.revision_pendiente:
            self.resumen_modelo.setPlainText('Vuelve a revisar las capturas con los filtros actuales.')
            return
        grupos = {k: [] for k in ('libre_ajuste', 'libre_reservada', 'freno_ajuste', 'freno_reservada')}
        for ensayo, uso in zip(self.revisiones, self.usos):
            codigo = uso.currentData()
            if codigo:
                grupos[codigo].append(ensayo)
        if any(len(grupos[k]) != n for k, n in (('libre_ajuste', 2), ('freno_ajuste', 2),
                ('libre_reservada', 1), ('freno_reservada', 1))):
            self.resumen_modelo.setPlainText('Selecciona exactamente dos corridas de ajuste y una reservada por condición en la pestaña Capturas.')
            return
        opciones = dict(libres_ajuste=grupos['libre_ajuste'], libre_reservada=grupos['libre_reservada'][0],
            frenos_ajuste=grupos['freno_ajuste'], freno_reservado=grupos['freno_reservada'][0],
            angulo_libre=self.angulo_libre.value(), angulo_freno=self.angulo_freno.value())
        self._ocupar_modelo(True)
        for control in (self.abrir, self.releer, self.limpiar, self.marcas, self.minimo, self.maximo, self.inicio):
            control.setEnabled(False)
        self.resumen_modelo.setPlainText('Ajustando el modelo con las cuatro corridas seleccionadas…')

        def calcular():
            try:
                return ajustar_modelo(**opciones), None
            except (ValueError, OverflowError, ZeroDivisionError) as exc:
                return None, str(exc)

        self.banco_ventana._ejecutar('identificacion_modelo', calcular, self.mostrar_modelo)

    def mostrar_modelo(self, salida):
        self._ocupar_modelo(False)
        for control in (self.abrir, self.releer, self.limpiar, self.marcas, self.minimo, self.maximo, self.inicio):
            control.setEnabled(True)
        self.resultado, error = salida
        if error:
            self.resumen_modelo.setPlainText(error)
            return
        r = self.resultado
        self.modelo_fijo = deepcopy(r['modelo'])
        self.comprobacion_reservada.setRowCount(2)
        for i, c in enumerate(r['comprobacion']):
            valores = [c['grupo']] + [f"{c[k]:.3f}" for k in ('rmse_ajuste', 'mae_reservada', 'rmse_reservada', 'max_error')]
            valores.append(f"{c['mediciones']} / {c['mediciones_disponibles']}")
            for j, texto in enumerate(valores):
                self.comprobacion_reservada.setItem(i, j, QTableWidgetItem(texto))
        self.selector_modelo.clear()
        self._controles_resultados()
        lineas = [r['fuente'] + f" · giro libre a {r['angulo_libre']:g}° · freno a {r['angulo_freno']:g}°",
            f"Rozamiento constante a = {r['a_rpm_s']:.4f} RPM/s",
            f"Rozamiento dependiente de la velocidad b = {r['b_s_inversa']:.6f} 1/s",
            f"Frenado adicional c = {r['c_rpm_s']:.4f} RPM/s",
            f"Banda común de ajuste {r['banda_rpm'][0]:.1f} a {r['banda_rpm'][1]:.1f} RPM",
            'Giro libre · dn/dt = -a - b·n. Con freno · dn/dt = -a - b·n - c.',
            'n representa las RPM y t el tiempo en segundos.']
        lineas.extend(r['avisos'])
        self.resumen_modelo.setPlainText('\n'.join(lineas))
        self.metricas_modelo.setRowCount(6)
        for i, corrida in enumerate(r['corridas']):
            identidad = corrida['identidad']
            nombre = str(identidad[0]).replace('\\', '/').rstrip('/').split('/')[-1] + f' · ensayo {identidad[4]} · época {identidad[2] + 1}'
            uso = corrida['grupo'] + ' · ' + corrida['uso']
            valores = [nombre, uso] + [f"{corrida[k]:.3f}" for k in ('mae', 'rmse', 'max_error')]
            valores.append(f"{corrida['mediciones']} / {corrida['mediciones_disponibles']}")
            for j, texto in enumerate(valores):
                item = QTableWidgetItem(texto)
                item.setToolTip(str(identidad))
                self.metricas_modelo.setItem(i, j, item)
            self.selector_modelo.addItem(nombre + ' · ' + uso)
        self.selector_modelo.setCurrentIndex(2)
        self.mostrar_prediccion()

    def mostrar_prediccion(self, *_):
        indice = self.selector_modelo.currentIndex()
        if self.resultado is not None and 0 <= indice < len(self.resultado['corridas']):
            datos = self.resultado['corridas'][indice]['grafica']
            self.grafica_modelo.establecer_datos(datos, 300, False)
            self.grafica_error.establecer_datos([p for p in datos if p['evaluada']], 300, False)


    def _crear_ronda(self, raiz):
        grupo = QGroupBox('Ronda de captura · ESP32')
        caja = QVBoxLayout(grupo)
        fila = QHBoxLayout()
        self.duracion_libre, self.duracion_freno = QDoubleSpinBox(), QDoubleSpinBox()
        for control, valor in ((self.duracion_libre, 20), (self.duracion_freno, 10)):
            control.setRange(1, 30)
            control.setValue(valor)
            control.setSuffix(' s')
            control.setDecimals(1)
        self.perfil_ronda = QComboBox()
        self.perfil_ronda.addItem('1300 RPM', 1300)
        self.perfil_ronda.addItem('1100 RPM', 1100)
        for texto, control in (('Giro libre', self.duracion_libre), ('Con freno', self.duracion_freno),
                ('Velocidad de inicio', self.perfil_ronda)):
            fila.addWidget(QLabel(texto))
            fila.addWidget(control)
        caja.addLayout(fila)
        nota = QLabel('Tres corridas a 45° y después tres al ángulo de freno de la pestaña Modelo. '
            'La tercera de cada grupo queda reservada. Las duraciones iniciales de 20 y 10 s deben comprobarse con la maqueta.')
        nota.setWordWrap(True)
        caja.addWidget(nota)
        fila = QHBoxLayout()
        self.iniciar_capturas = QPushButton('Iniciar seis corridas')
        self.iniciar_capturas.clicked.connect(self.iniciar_ronda_capturas)
        self.cancelar_capturas = QPushButton('Cancelar ronda')
        self.cancelar_capturas.clicked.connect(self.cancelar_ronda_capturas)
        self.cargar_ronda = QPushButton('Abrir las seis capturas')
        self.cargar_ronda.clicked.connect(lambda: self.cargar_capturas_ronda(forzar=True))
        for boton in (self.iniciar_capturas, self.cancelar_capturas, self.cargar_ronda):
            fila.addWidget(boton)
        caja.addLayout(fila)
        self.estado_capturas = QLabel('Conecta la ESP32 desde la ventana principal para ejecutar la ronda.')
        self.estado_capturas.setWordWrap(True)
        self.estado_capturas.setTextFormat(Qt.TextFormat.PlainText)
        caja.addWidget(self.estado_capturas)
        raiz.addWidget(grupo)

    def iniciar_ronda_capturas(self):
        if any(k.startswith('identificacion_') for k in self.banco_ventana._trabajos):
            self.estado_capturas.setText('Espera a que termine la lectura o el ajuste actual.')
            return
        if self.angulo_libre.value() != 45 or not self.angulo_freno.value().is_integer():
            self.estado_capturas.setText('La ronda requiere liberación a 45° y un ángulo entero de frenado entre 32° y 44°.')
            return
        try:
            self.banco_ventana.banco.iniciar_identificacion(dict(
                duracion_libre_ms=round(self.duracion_libre.value() * 1000),
                duracion_freno_ms=round(self.duracion_freno.value() * 1000),
                perfil_rpm=self.perfil_ronda.currentData(), angulo_freno=int(self.angulo_freno.value())))
            self.limpiar_modelo()
        except (ValueError, OSError) as exc:
            self.estado_capturas.setText(str(exc))
            return
        self.banco_ventana.actualizar()

    def cancelar_ronda_capturas(self):
        self.banco_ventana.enviar('cancelar')
        self.banco_ventana.actualizar()

    def actualizar_ronda(self, estado):
        ronda = estado.get('ronda_identificacion', {})
        activa = ronda.get('activa', False)
        otra = estado.get('ronda_periodos', {}).get('activa', False)
        trabajando = any(k.startswith('identificacion_') for k in self.banco_ventana._trabajos)
        self._controles_resultados(estado)
        disponible = (estado.get('activo') and estado.get('fuente') == 'ESP32'
            and estado.get('ultimo', {}).get('modo') not in ('PID', 'FIJO', 'PREPARACION', 'DESCENSO_LIBRE'))
        self.iniciar_capturas.setEnabled(bool(disponible and not activa and not otra and not trabajando))
        self.cancelar_capturas.setEnabled(activa and bool(estado.get('activo')))
        self.cargar_ronda.setEnabled(ronda.get('fase') == 'COMPLETADA' and not trabajando and not activa and not otra)
        for control in (self.duracion_libre, self.duracion_freno, self.perfil_ronda):
            control.setEnabled(not activa and not trabajando)
        for control in (self.abrir, self.releer, self.limpiar, self.marcas, self.minimo, self.maximo,
                        self.inicio, self.ajustar, self.angulo_libre, self.angulo_freno, self.tabla):
            control.setEnabled(not activa and not trabajando and (control is not self.releer or bool(self.carpetas)))
        fase = ronda.get('fase', 'SIN RONDA')
        nombres = {'CONFIGURANDO': 'Confirmando duración y perfil', 'ESPERANDO INICIO': 'Preparando el giro',
            'ENSAYO': 'Capturando', 'ESPERANDO REPOSO': 'Esperando baja velocidad o parada inferida estable',
            'FINALIZANDO': 'Confirmando el final', 'COMPLETADA': 'Seis corridas completadas',
            'INTERRUMPIDA': 'Ronda interrumpida', 'SIN RONDA': 'Sin ronda de identificación'}
        texto = nombres.get(fase, fase)
        if activa:
            grupo = 'giro libre' if ronda.get('corrida', 1) <= 3 else 'frenado fijo'
            texto += f" · corrida {ronda.get('corrida', 1)} de 6 · {grupo}"
        if ronda.get('motivo'):
            texto += '\n' + ronda['motivo']
        self.estado_capturas.setText(texto)
        if fase == 'COMPLETADA' and ronda.get('id') != self.ronda_vista and not trabajando:
            self.cargar_capturas_ronda()

    def cargar_capturas_ronda(self, forzar=False):
        estado = self.banco_ventana.banco.estado_actual()
        ronda = estado.get('ronda_identificacion', {})
        if ronda.get('fase') != 'COMPLETADA' or (not forzar and ronda.get('id') == self.ronda_vista):
            return
        if any(k.startswith('identificacion_') for k in self.banco_ventana._trabajos):
            return
        self.ronda_vista = ronda['id']
        carpeta = Path(estado['carpeta'])
        opciones = dict(marcas_antiguas=None, banda=(self.minimo.value(), self.maximo.value()),
            inicio_minimo=self.inicio.value())
        self.estado_capturas.setText('Leyendo las seis corridas y sus condiciones…')
        self.angulo_libre.setValue(45)
        self.angulo_freno.setValue(ronda['configuracion']['angulo_freno'])
        self._ocupar_modelo(True)

        def leer():
            try:
                ensayos = revisar_captura(carpeta, **opciones)
                seleccion = []
                for c in ronda['corridas']:
                    candidatos = [e for e in ensayos if (e.archivo, e.epoca, e.numero, e.inicio_ms)
                        == (c['archivo'], c['epoca'], c['numero'], c['inicio_ms'])]
                    if len(candidatos) != 1:
                        raise ValueError('No se identifica de forma única una corrida de la ronda.')
                    seleccion.append(candidatos[0])
                return seleccion, None
            except (ValueError, OSError, KeyError) as exc:
                return [], str(exc)

        def mostrar(salida):
            ensayos, error = salida
            if error:
                self._ocupar_modelo(False)
                self.estado_capturas.setText(error + ' Puedes volver a abrir las seis capturas.')
                return
            self.carpetas = [carpeta]
            self.mostrar((ensayos, []))
            for selector, ensayo, corrida in zip(self.usos, ensayos, ronda['corridas']):
                if ensayo.utilizable:
                    selector.setCurrentIndex(selector.findData(corrida['grupo'] + '_' + corrida['uso']))
            self.estado_capturas.setText('Las seis corridas están cargadas. Revisa los datos antes de ajustar el modelo.')
            self.pestanas.setCurrentIndex(0)
            self.show()
            self.raise_()

        self.banco_ventana._ejecutar('identificacion_ronda_lectura', leer, mostrar)


    def _controles_resultados(self, estado=None):
        estado = estado or self.banco_ventana.banco.estado_actual()
        ocupado = (getattr(self, '_ocupacion_modelo', False)
            or any(k.startswith('identificacion_') for k in self.banco_ventana._trabajos)
            or estado.get('ronda_identificacion', {}).get('activa', False))
        self.guardar.setEnabled(self.resultado is not None and not ocupado)
        self.abrir_resultados.setEnabled(not ocupado)
        self.comprobar.setEnabled(self.modelo_fijo is not None and not self.revision_pendiente and not ocupado)

    def cambiar_usos(self, *_):
        conservar = False
        if self.modelo_fijo is not None:
            actuales = {e.identidad for e, uso in zip(self.revisiones, self.usos)
                        if uso.currentData() in ('libre_ajuste', 'freno_ajuste')}
            anteriores = {tuple(c['identidad']) for c in self.modelo_fijo['ajuste']}
            grupos_correctos = all(uso.currentData() == c['grupo'] + '_ajuste'
                for c in self.modelo_fijo['ajuste'] for e, uso in zip(self.revisiones, self.usos)
                if e.identidad == tuple(c['identidad']))
            conservar = actuales == anteriores and grupos_correctos
        self.limpiar_modelo(conservar_modelo=conservar)

    def comprobar_reservadas(self):
        if self.modelo_fijo is None or self.revision_pendiente:
            return
        grupos = {k: [] for k in ('libre_reservada', 'freno_reservada')}
        for e, uso in zip(self.revisiones, self.usos):
            if uso.currentData() in grupos:
                grupos[uso.currentData()].append(e)
        if any(len(es) != 1 for es in grupos.values()):
            self.resumen_modelo.setPlainText('Selecciona una corrida reservada de cada condición.')
            return
        modelo = deepcopy(self.modelo_fijo)
        self.limpiar_modelo(conservar_modelo=True)
        self._ocupar_modelo(True)
        self.resumen_modelo.setPlainText('Comprobando las reservadas con los parámetros fijos…')

        def calcular():
            try:
                return comprobar_modelo(modelo, grupos['libre_reservada'][0], grupos['freno_reservada'][0]), None
            except (ValueError, OverflowError, ZeroDivisionError) as exc:
                return None, str(exc)

        self.banco_ventana._ejecutar('identificacion_comprobacion', calcular, self.mostrar_modelo)

    def elegir_guardado(self):
        if self.resultado is None:
            return
        carpeta = QFileDialog.getExistingDirectory(self, 'Guardar paquete de resultados', self.carpeta_inicial)
        if carpeta:
            self.guardar_en(carpeta)

    def guardar_en(self, carpeta):
        if self.resultado is None or not self.guardar.isEnabled():
            return
        resultado = deepcopy(self.resultado)
        self.estado_resultados.setText('Guardando datos, métricas y gráficas…')
        self._ocupar_modelo(True)

        def guardar():
            try:
                return guardar_resultado(resultado, carpeta), None
            except (OSError, ValueError) as exc:
                return None, str(exc)

        def mostrar(salida):
            ruta, error = salida
            self._ocupar_modelo(False)
            if error:
                self.estado_resultados.setText('No se guardó el paquete · ' + error)
            else:
                self.ruta_guardada = ruta
                self.estado_resultados.setText('Resultados guardados en ' + str(ruta))

        self.banco_ventana._ejecutar('identificacion_guardar', guardar, mostrar)

    def elegir_resultado(self):
        ruta, _ = QFileDialog.getOpenFileName(self, 'Abrir modelo.json de resultados', self.carpeta_inicial, 'Resultado de identificación (modelo.json)')
        if ruta:
            self.abrir_resultado(ruta)

    def abrir_resultado(self, ruta):
        if not self.abrir_resultados.isEnabled():
            return
        self.estado_resultados.setText('Abriendo el modelo y su comprobación…')
        self._ocupar_modelo(True)

        def leer():
            try:
                return cargar_resultado(ruta), None
            except (OSError, ValueError) as exc:
                return None, str(exc)

        def mostrar(salida):
            resultado, error = salida
            self._ocupar_modelo(False)
            if error:
                self.estado_resultados.setText('No se pudo abrir el resultado · ' + error)
                return
            self.aplicar_resultado(resultado)
            self.ruta_guardada = Path(ruta).parent if Path(ruta).is_file() else Path(ruta)
            self.estado_resultados.setText('Resultado guardado abierto desde ' + str(ruta) + '. No se recalcularon los parámetros.')

        self.banco_ventana._ejecutar('identificacion_abrir', leer, mostrar)

    def aplicar_resultado(self, resultado):
        ensayos = [recuperar_ensayo(c['registro']) for c in resultado['corridas']]
        self.carpetas = []
        self.mostrar((ensayos, []))
        seleccion = ensayos[0].seleccion
        if seleccion and all(e.seleccion == seleccion for e in ensayos):
            for control, valor in ((self.minimo, seleccion['banda_rpm'][0]),
                    (self.maximo, seleccion['banda_rpm'][1]), (self.inicio, seleccion['inicio_minimo_s'])):
                control.blockSignals(True)
                control.setValue(valor)
                control.blockSignals(False)
            self.marcas.blockSignals(True)
            self.marcas.setCurrentIndex(self.marcas.findData(seleccion['marcas_antiguas']))
            self.marcas.blockSignals(False)
        self.angulo_libre.setValue(resultado['angulo_libre'])
        self.angulo_freno.setValue(resultado['angulo_freno'])
        for uso, corrida in zip(self.usos, resultado['corridas']):
            uso.setCurrentIndex(uso.findData(corrida['grupo'] + '_' + corrida['uso']))
        self.estado.setText('Datos incorporados al resultado guardado. No se leyeron archivos de las capturas originales.')
        self.ronda_vista = self.banco_ventana.banco.estado_actual().get('ronda_identificacion', {}).get('id')
        self.mostrar_modelo((resultado, None))
        self.pestanas.setCurrentIndex(1)
