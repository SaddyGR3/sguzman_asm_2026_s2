"""Modelo fijo, comprobación independiente y paquetes portables sin hardware."""
from copy import deepcopy
import csv
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modelo_identificacion import comprobar_modelo, estimar_modelo, huella
from resultados_identificacion import cargar_resultado, guardar_resultado
from test_modelo_identificacion import seis, ajustar, ensayo


class ResultadosIdentificacionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = ajustar(seis(sesgo=2))

    def test_comprobacion_nunca_reajusta_coeficientes(self):
        modelo = deepcopy(self.base['modelo'])
        antes = deepcopy(modelo)
        datos = seis(sesgo=20)
        with patch('modelo_identificacion._ajustar_libre', side_effect=AssertionError('No debe reajustar')):
            r = comprobar_modelo(modelo, datos[2], datos[5])
        self.assertEqual(modelo, antes)
        self.assertEqual(r['modelo'], modelo)
        self.assertEqual(r['banda_rpm'], self.base['banda_rpm'])
        self.assertGreater(r['comprobacion'][1]['rmse_reservada'], self.base['comprobacion'][1]['rmse_reservada'])
        for c in r['comprobacion']:
            self.assertEqual(c['muestras_evaluadas'], c['mediciones'] - 1)

    def test_modelo_modificado_no_se_comprueba(self):
        modelo = deepcopy(self.base['modelo'])
        modelo['c_rpm_s'] += 1
        es = seis()
        with self.assertRaisesRegex(ValueError, 'modificado'):
            comprobar_modelo(modelo, es[2], es[5])

    def test_paquete_portable_metricas_datos_graficas_y_huellas(self):
        originales = deepcopy(self.base)
        with tempfile.TemporaryDirectory() as tmp:
            carpeta = guardar_resultado(self.base, tmp)
            self.assertEqual(self.base, originales)
            movida = Path(tmp) / 'otra computadora'
            carpeta.rename(movida)
            with patch('modelo_identificacion._ajustar_libre', side_effect=AssertionError('No debe reajustar')):
                cargado = cargar_resultado(movida)
            self.assertEqual(cargado['modelo']['id_modelo'], self.base['modelo']['id_modelo'])
            self.assertEqual(len(cargado['corridas']), 6)
            manifest = json.loads((movida/'manifest.json').read_text())
            for nombre, sha in manifest['archivos'].items():
                self.assertEqual(hashlib.sha256((movida/nombre).read_bytes()).hexdigest(), sha)
            with (movida/'metricas.csv').open(encoding='utf-8-sig', newline='') as f:
                metricas = list(csv.DictReader(f))
            self.assertEqual(len(metricas), 6)
            self.assertEqual([m['uso'] for m in metricas], ['ajuste', 'ajuste', 'reservada']*2)
            for i, c in enumerate(self.base['corridas'], 1):
                with (movida/f'corrida_{i:02d}/predicciones.csv').open(encoding='utf-8-sig', newline='') as f:
                    filas = list(csv.DictReader(f))
                self.assertEqual(filas[0]['evaluada'], 'False')
                errores = [float(p['error_rpm']) for p in filas if p['evaluada'] == 'True']
                self.assertAlmostEqual(sum(abs(x) for x in errores)/len(errores), float(metricas[i-1]['mae']))
                for tipo in ('prediccion', 'error'):
                    ET.parse(movida/f'corrida_{i:02d}/{tipo}.svg')
                    self.assertTrue((movida/f'corrida_{i:02d}/{tipo}.png').read_bytes().startswith(b'\x89PNG'))
            self.assertIn('SIMULACION', (movida/'RESUMEN.md').read_text())
            self.assertIn('Comprobación reservada', (movida/'RESUMEN.md').read_text())

    def test_json_autosuficiente_y_rutas_de_otro_sistema(self):
        es = seis()
        for i, e in enumerate(es):
            e.identidad_guardada = (f'C:\\ensayos\\captura_{i}', e.archivo, e.epoca, e.inicio_ms, e.numero)
        r = ajustar(es)
        # Se verifica el archivo autosuficiente, sin exportar ni leer los originales.
        with tempfile.TemporaryDirectory() as tmp:
            archivo = Path(tmp)/'modelo.json'
            archivo.write_text(json.dumps(dict(version_formato=1, sha256_resultado=huella(r), resultado=r)))
            cargado = cargar_resultado(archivo)
            self.assertEqual(cargado['corridas'][0]['identidad'][0], 'C:\\ensayos\\captura_0')
            self.assertEqual(cargado['modelo']['id_modelo'], r['modelo']['id_modelo'])

    def test_guardado_fallido_no_deja_paquete_parcial_ni_borra_archivos(self):
        with tempfile.TemporaryDirectory() as tmp:
            existente = Path(tmp)/'conservar.txt'
            existente.write_text('original')
            with patch('resultados_identificacion._guardar_grafica', side_effect=OSError('disco lleno')):
                with self.assertRaisesRegex(OSError, 'disco lleno'):
                    guardar_resultado(self.base, tmp)
            self.assertEqual(list(Path(tmp).iterdir()), [existente])
            self.assertEqual(existente.read_text(), 'original')

    def test_archivos_corruptos_version_y_metricas_incoherentes(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'modelo.json'
            for datos in [dict(version_formato=999), dict(version_formato=1, resultado=self.base, sha256_resultado='incorrecto'),
                    dict(version_formato=1, resultado=[]), dict(version_formato=1, resultado={'modelo': []})]:
                with self.subTest(datos=datos.get('version_formato')):
                    p.write_text(json.dumps(datos))
                    with self.assertRaises(ValueError):cargar_resultado(p)
            incorrecto = deepcopy(self.base)
            incorrecto['corridas'][2]['mae'] += 1
            p.write_text(json.dumps(dict(version_formato=1, resultado=incorrecto, sha256_resultado=huella(incorrecto))))
            with self.assertRaisesRegex(ValueError, 'no corresponden'):cargar_resultado(p)
            p.write_text('{"version_formato":1,"resultado":NaN}')
            with self.assertRaises(ValueError):cargar_resultado(p)


class InterfazResultadosTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        from escritorio.ventana import VentanaBanco
        from panel_frenado import Banco
        self.app = QApplication.instance() or QApplication([])
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.v = VentanaBanco(Banco(Path(self.tmp.name)), temporizadores=False)
        self.addCleanup(self.v.close)
        self.v.abrir_identificacion()
        self.d = self.v.identificacion

    def esperar(self):
        limite = time.monotonic()+30
        while self.v._trabajos and time.monotonic()<limite:
            self.v.actualizar();self.app.processEvents();time.sleep(.01)
        self.v.actualizar();self.app.processEvents()
        self.assertFalse(self.v._trabajos)

    def test_interfaz_guarda_abre_y_restaurar_filtros(self):
        es = seis(sesgo=2)
        for e in es:
            e.seleccion = dict(banda_rpm=[200, 1250], inicio_minimo_s=.4, marcas_antiguas=None)
        r = ajustar(es)
        self.d.aplicar_resultado(r)
        self.assertEqual(self.d.minimo.value(), 200)
        self.assertEqual(self.d.comprobacion_reservada.rowCount(), 2)
        self.assertTrue(self.d.grafica_error.historia)
        self.d.guardar_en(self.tmp.name)
        self.esperar()
        ruta = self.d.ruta_guardada
        self.assertIsNotNone(ruta, self.d.estado_resultados.text())
        self.d.vaciar()
        self.assertIsNone(self.d.resultado)
        with patch('modelo_identificacion._ajustar_libre', side_effect=AssertionError('No debe reajustar')):
            self.d.abrir_resultado(ruta/'modelo.json')
            self.esperar()
        self.assertEqual(self.d.modelo_fijo['id_modelo'], r['modelo']['id_modelo'])
        self.assertEqual(len(self.d.revisiones), 6)
        self.assertEqual(self.d.metricas_modelo.rowCount(), 6)
        self.assertEqual(self.d.selector_modelo.count(), 6)
        self.assertTrue(self.d.grafica_error.historia)
        self.assertIn('No se recalcularon', self.d.estado_resultados.text())
        self.d.grab().save('/tmp/identificacion-final/resultados-abiertos.png')

    def test_cambiar_reservada_conserva_modelo_y_recomprueba_sin_ajuste(self):
        es = seis(sesgo=2)
        extra = ensayo(7, 45, sesgo=15)
        r = ajustar(es)
        self.d.mostrar((es+[extra], []))
        for uso, codigo in zip(self.d.usos, ['libre_ajuste']*2+['libre_reservada']+['freno_ajuste']*2+['freno_reservada']):
            uso.setCurrentIndex(uso.findData(codigo))
        self.d.mostrar_modelo((r, None))
        self.d.usos[2].setCurrentIndex(0)
        self.assertIsNotNone(self.d.modelo_fijo)
        self.assertIsNone(self.d.resultado)
        self.d.usos[6].setCurrentIndex(self.d.usos[6].findData('libre_reservada'))
        with patch('modelo_identificacion._ajustar_libre', side_effect=AssertionError('No debe reajustar')):
            self.d.comprobar_reservadas()
            self.esperar()
        self.assertEqual(self.d.modelo_fijo['id_modelo'], r['modelo']['id_modelo'])
        self.assertEqual(self.d.resultado['corridas'][2]['identidad'][4], 7)
        self.assertEqual(self.d.selector_modelo.count(), 6)
        self.assertNotEqual(self.d.resultado['corridas'][2]['rmse'], r['corridas'][2]['rmse'])
        self.d.usos[0].setCurrentIndex(0)
        self.assertIsNone(self.d.modelo_fijo)

    def test_error_de_exportacion_conserva_resultado(self):
        self.d.aplicar_resultado(ajustar(seis()))
        identificador = self.d.modelo_fijo['id_modelo']
        with patch('escritorio.identificacion.guardar_resultado', side_effect=OSError('sin espacio')):
            self.d.guardar_en(self.tmp.name)
            self.esperar()
        self.assertIn('No se guardó', self.d.estado_resultados.text())
        self.assertEqual(self.d.modelo_fijo['id_modelo'], identificador)
        self.assertIsNotNone(self.d.resultado)


if __name__ == '__main__':unittest.main()
