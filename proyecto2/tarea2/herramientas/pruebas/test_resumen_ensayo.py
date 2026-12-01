"""Resumen por ensayo con diagnosticos simulados; sin puertos ni hardware."""
import io
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from panel_frenado import Banco, DestinoCSV
from registrar_ensayo import Registro, ENCABEZADO_DIAGNOSTICO


def receptor(banco):
    return Registro(io.StringIO(), DestinoCSV(io.StringIO(), 'eventos', banco),
                    DestinoCSV(io.StringIO(), 'diagnostico', banco), silencioso=True)


def diagnostico(registro, error, referencia, modo='PID', estado='RECIENTE'):
    d = dict.fromkeys(ENCABEZADO_DIAGNOSTICO, '0')
    d.update(estado_medicion=estado, modo=modo, pid_estado='INACTIVO',
             rpm_validada='600' if estado == 'RECIENTE' else 'nan',
             referencia_rpm=str(referencia), error_rpm=str(error))
    registro.procesar('#DIAG,' + ','.join(d[k] for k in ENCABEZADO_DIAGNOSTICO))


class PruebasResumenEnsayo(unittest.TestCase):
    def test_rmse_filtro_fin_y_siguiente_ensayo(self):
        banco = Banco('.')
        registro = receptor(banco)
        diagnostico(registro, 999, 900)  # No pertenece a un ensayo iniciado.
        registro.procesar('#EVENT,0,ENSAYO_PID_INICIO,18')
        diagnostico(registro, -10, 1000)
        diagnostico(registro, 20, 500)
        diagnostico(registro, 999, 300)  # Umbral estricto.
        diagnostico(registro, 999, 299)
        diagnostico(registro, 999, 900, estado='SOSPECHOSA')
        diagnostico(registro, 999, 900, estado='ANTIGUA')
        diagnostico(registro, math.nan, 900)
        diagnostico(registro, 999, math.nan)
        diagnostico(registro, 999, 900, modo='PREPARACION')
        self.assertIsNone(banco.estado_actual()['resumen_ensayo'])
        registro.procesar('#EVENT,6000,ENSAYO_PID_FIN_PARADA,18')
        resumen = banco.estado_actual()['resumen_ensayo']
        self.assertEqual((resumen['modo'], resumen['numero'], resumen['muestras']), ('PID', 18, 2))
        self.assertAlmostEqual(resumen['rmse'], math.sqrt(250))
        self.assertEqual(resumen['mae'], 15)
        self.assertEqual(resumen['porcentaje'], 2.5)
        self.assertEqual(resumen['texto'], '2.5 %')
        self.assertEqual(resumen['detalle'], 'error promedio · ensayo PID #18')
        mensajes = [e['texto'] for e in banco.estado_actual()['eventos'] if 'RMSE' in e['texto']]
        self.assertEqual(mensajes, ['ensayo PID #18 · error promedio 2.5 % · RMSE 15.8 RPM'])
        diagnostico(registro, 999, 900, modo='FINALIZADO')
        diagnostico(registro, 999, 900)
        registro.procesar('#EVENT,6010,ENSAYO_PID_FIN_PARADA,18')
        self.assertEqual(banco.estado_actual()['resumen_ensayo'], resumen)
        registro.procesar('#EVENT,7000,ENSAYO_FIJO_INICIO,19')
        self.assertIsNone(banco.estado_actual()['resumen_ensayo'])
        diagnostico(registro, -4, 500, modo='FIJO')
        registro.procesar('#EVENT,13000,ENSAYO_FIN_DURACION_SIN_SENAL,19')
        resumen = banco.estado_actual()['resumen_ensayo']
        self.assertEqual((resumen['rmse'], resumen['mae'], resumen['numero'], resumen['muestras']), (4, 4, 19, 1))

    def test_porcentaje_promedia_cada_referencia_y_usa_valor_absoluto(self):
        banco = Banco('.')
        registro = receptor(banco)
        registro.procesar('#EVENT,0,ENSAYO_PID_INICIO,20')
        diagnostico(registro, -10, 1000)  # 1 %
        diagnostico(registro, 20, 400)    # 5 %: media 3 %, no cociente de medias.
        diagnostico(registro, 300, 300)   # Fuera de la banda.
        diagnostico(registro, 200, 1000, estado='SOSPECHOSA')
        registro.procesar('#EVENT,6000,ENSAYO_PID_FIN_PARADA,20')
        resumen = banco.estado_actual()['resumen_ensayo']
        self.assertEqual(resumen['muestras'], 2)
        self.assertEqual(resumen['porcentaje'], 3)
        self.assertEqual(resumen['texto'], '3.0 %')
        self.assertAlmostEqual(resumen['rmse'], math.sqrt(250))
        self.assertEqual(banco.estado_actual()['eventos'][-1]['texto'],
                         'ensayo PID #20 · error promedio 3.0 % · RMSE 15.8 RPM')

    def test_finales_y_sin_muestras_validas(self):
        for fin in ('ENSAYO_PID_FIN_BAJA_RPM', 'ENSAYO_FIN_DURACION', 'ENSAYO_CANCELADO',
                    'FALLO_MEDICION', 'PID_FIN_NO_CONFIRMADO'):
            with self.subTest(fin=fin):
                banco = Banco('.')
                registro = receptor(banco)
                registro.procesar('#EVENT,0,ENSAYO_PID_INICIO,20')
                diagnostico(registro, 10, 300)
                diagnostico(registro, math.nan, 600, estado='SIN_SENAL')
                registro.procesar('#EVENT,6000,' + fin + ',20')
                resumen = banco.estado_actual()['resumen_ensayo']
                self.assertEqual(resumen['muestras'], 0)
                self.assertIsNone(resumen['rmse'])
                self.assertIsNone(resumen['mae'])
                self.assertIsNone(resumen['porcentaje'])
                self.assertEqual(resumen['texto'], '—')
                self.assertIn('ensayo PID #20', resumen['detalle'])
                self.assertIn('sin muestras válidas', banco.estado_actual()['eventos'][-1]['texto'])

    def test_simulador_completo_conserva_numero_del_inicio(self):
        from panel.simulacion import Simulacion
        from panel_frenado import FIRMWARE
        banco = Banco('.')
        registro = receptor(banco)
        sim = Simulacion(FIRMWARE)
        self.addCleanup(sim.cerrar)
        sim.comando('preparar')
        for _ in range(100):
            for linea in sim.paso(): registro.procesar(linea)
        sim.comando('fijo32')
        for _ in range(420):
            for linea in sim.paso(): registro.procesar(linea)
        resumen = banco.estado_actual()['resumen_ensayo']
        self.assertEqual((resumen['modo'], resumen['numero']), ('FIJO', 1))
        # Contrastar las metricas con las filas realmente recibidas, sin usar los acumuladores.
        muestras = [d['error_rpm'] for d in banco.historia if d['modo'] == 'FIJO'
                    and d['estado_medicion'] == 'RECIENTE' and d['referencia_rpm'] > 300
                    and math.isfinite(d['error_rpm'])]
        self.assertEqual(resumen['muestras'], len(muestras))
        self.assertGreater(len(muestras), 0)
        self.assertAlmostEqual(resumen['rmse'], math.sqrt(sum(e*e for e in muestras)/len(muestras)))
        self.assertAlmostEqual(resumen['mae'], sum(abs(e) for e in muestras)/len(muestras))
