"""Paquetes portables de identificación con datos, métricas y gráficas SVG."""
from copy import deepcopy
import csv
from datetime import datetime
import json
import math
import hashlib
from pathlib import Path
import shutil
import threading
import tempfile
from zoneinfo import ZoneInfo

from modelo_identificacion import comprobar_modelo, huella, recuperar_ensayo


VERSION = 1


def _equivalente(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_equivalente(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_equivalente(x, y) for x, y in zip(a, b))
    if isinstance(a, (float, int)) and isinstance(b, (float, int)) and not isinstance(a, bool) and not isinstance(b, bool):
        return math.isfinite(a) and math.isfinite(b) and math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-7)
    return type(a) is type(b) and a == b


def validar_resultado(resultado):
    """Comprueba coherencia con el modelo fijo sin recalcular sus parámetros."""
    if len(resultado['corridas']) != 6:
        raise ValueError('El resultado debe contener seis corridas.')
    reservas = [c for c in resultado['corridas'] if c['uso'] == 'reservada']
    if len(reservas) != 2 or [c['grupo'] for c in reservas] != ['libre', 'freno']:
        raise ValueError('Faltan las dos corridas reservadas del resultado.')
    comprobado = comprobar_modelo(resultado['modelo'], *[recuperar_ensayo(c['registro']) for c in reservas])
    if not _equivalente(comprobado, resultado):
        raise ValueError('Las predicciones o métricas no corresponden al modelo guardado.')


def cargar_resultado(ruta):
    ruta = Path(ruta)
    if ruta.is_dir():
        ruta = ruta / 'modelo.json'
    try:
        def constante_invalida(_):
            raise ValueError('El resultado contiene números no finitos.')
        datos = json.loads(ruta.read_text(encoding='utf-8'), parse_constant=constante_invalida)
        if datos['version_formato'] != VERSION:
            raise ValueError('La versión del archivo de resultados no está admitida.')
        resultado = datos['resultado']
        if huella(resultado) != datos['sha256_resultado']:
            raise ValueError('El archivo de resultados está incompleto o fue modificado.')
        validar_resultado(resultado)
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError, ZeroDivisionError) as exc:
        raise ValueError('El archivo no contiene un resultado de identificación válido.') from exc
    return resultado


def _csv(ruta, columnas, filas):
    with ruta.open('w', newline='', encoding='utf-8-sig') as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=columnas, extrasaction='ignore')
        escritor.writeheader()
        escritor.writerows(filas)


_graficas_lock = threading.Lock()


def _guardar_grafica(corrida, destino, error=False):
    # Figure y el renderizador Agg permiten exportar sin abrir otra ventana.
    try:
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg
    except ImportError as exc:
        raise ValueError('Falta Matplotlib para exportar las gráficas. Inicia con banco_frenado.py para preparar las dependencias.') from exc
    with _graficas_lock:
        figura = Figure(figsize=(10.2, 5.4), dpi=130, layout='constrained')
        FigureCanvasAgg(figura)
        figura.get_layout_engine().set(rect=(0, .055, 1, .945))
        ax = figura.add_subplot()
        filas = corrida['grafica'][1:] if error else corrida['grafica']
        t = [p['t_pc_s'] for p in filas]
        if error:
            ax.axhline(0, color='#65718a', linewidth=.8)
            ax.plot(t, [p['error_rpm'] for p in filas], color='#b64925', label='Modelo − medida')
            ax.set_ylabel('Error de predicción · RPM')
        else:
            ax.plot(t, [p['rpm'] for p in filas], color='#3368e8', label='Medida', linewidth=1.7)
            ax.plot(t, [p['modelo'] for p in filas], color='#d5692e', label='Modelo', linestyle='--', linewidth=1.7)
            ax.set_ylabel('Velocidad promediada · RPM')
            ax.set_ylim(bottom=0)
        identidad = corrida['identidad']
        nombre = str(identidad[0]).replace('\\', '/').rstrip('/').split('/')[-1]
        condicion = 'Giro libre' if corrida['grupo'] == 'libre' else 'Frenado fijo'
        uso = 'Comprobación reservada' if corrida['uso'] == 'reservada' else 'Ajuste'
        figura.suptitle(condicion + ' · ' + uso + '\n' + nombre + f' · ensayo {identidad[4]} · época {identidad[2]+1}', fontsize=12)
        ax.set_xlabel('Tiempo desde el inicio del ensayo · s')
        ax.set_xlim(corrida['grafica'][0]['t_pc_s'], corrida['grafica'][-1]['t_pc_s'])
        ax.grid(alpha=.25)
        ax.legend()
        figura.text(.01, .015, 'Solo el tramo dentro de la banda común. Primera ventana excluida de las métricas.', fontsize=8)
        figura.savefig(destino.with_suffix('.svg'))
        figura.savefig(destino.with_suffix('.png'))
        figura.clear()


def _resumen(resultado, fecha):
    r = resultado
    lineas = ['# Resultado de identificación', '', 'Guardado el ' + fecha + '.', '',
        '**Fuente ' + r['fuente'] + '.**', '',
        'El modelo se ajustó con cuatro corridas y se comprobó con otras dos reservadas. '
        'La comprobación mantiene los parámetros y la banda de ajuste. No certifica el montaje físico.', '',
        '| Parámetro | Valor |', '|---|---|',
        f"| Rozamiento constante a | {r['a_rpm_s']:.6f} RPM/s |",
        f"| Dependencia de la velocidad b | {r['b_s_inversa']:.8f} 1/s |",
        f"| Frenado adicional c | {r['c_rpm_s']:.6f} RPM/s |",
        f"| Giro libre | {r['angulo_libre']:g}° |", f"| Frenado fijo | {r['angulo_freno']:g}° |",
        f"| Banda común | {r['banda_rpm'][0]:.2f} a {r['banda_rpm'][1]:.2f} RPM |", '',
        'Se usa dn/dt = -a - b·n para el giro libre y dn/dt = -a - b·n - c para el freno fijo. '
        'n representa las RPM y t el tiempo en segundos.', '', '## Comprobación reservada', '',
        '| Condición | RMSE de ajuste | MAE reservado | RMSE reservado | Error máximo | Mediciones usadas |',
        '|---|---|---|---|---|---|']
    for c in r['comprobacion']:
        lineas.append(f"| {c['grupo']} | {c['rmse_ajuste']:.3f} RPM | {c['mae_reservada']:.3f} RPM | "
            f"{c['rmse_reservada']:.3f} RPM | {c['max_error']:.3f} RPM | {c['mediciones']} / {c['mediciones_disponibles']} |")
    lineas += ['', 'MAE es el error absoluto medio. RMSE da más peso a los errores grandes. '
        'La primera ventana conservada fija la condición inicial y no se incluye en las métricas. '
        'Las predicciones siguientes no se corrigen con las mediciones.', '', '## Corridas utilizadas', '',
        '| Corrida | Condición | Uso | RMSE | Gráficas |', '|---|---|---|---|---|']
    for i, c in enumerate(r['corridas'], 1):
        lineas.append(f"| {i} | {c['grupo']} | {c['uso']} | {c['rmse']:.3f} RPM | "
            f"[Predicción](corrida_{i:02d}/prediccion.svg) · [Error](corrida_{i:02d}/error.svg) |")
    lineas += ['', 'Cada carpeta corrida_XX incluye las mediciones conservadas tras la revisión y las predicciones evaluadas. '
        'modelo.json incorpora los parámetros, condiciones, identidades originales, filtros disponibles, datos y errores. '
        'Puedes abrir ese archivo en la aplicación sin tener las capturas originales. '
        'metricas.csv resume las seis corridas y manifest.json conserva las huellas de los archivos exportados.', '',
        '## Alcance y advertencias', '']
    lineas += ['- ' + a for a in r['avisos']]
    return '\n'.join(lineas) + '\n'


def guardar_resultado(resultado, carpeta_padre):
    """Publica una carpeta nueva solo cuando todo el paquete está escrito."""
    r = deepcopy(resultado)
    validar_resultado(r)
    padre = Path(carpeta_padre)
    if not padre.is_dir():
        raise ValueError('Selecciona una carpeta existente para guardar los resultados.')
    fecha = datetime.now(ZoneInfo('America/Costa_Rica'))
    temporal = Path(tempfile.mkdtemp(prefix=fecha.strftime('.identificacion_%Y%m%d_%H%M%S_'), dir=padre))
    destino = temporal.with_name(temporal.name[1:])
    try:
        datos = dict(version_formato=VERSION, guardado=fecha.isoformat(),
            sha256_resultado=huella(r), resultado=r)
        (temporal/'modelo.json').write_text(json.dumps(datos, ensure_ascii=False, allow_nan=False, indent=2), encoding='utf-8')
        columnas = ['corrida', 'grupo', 'uso', 'captura', 'archivo', 'epoca', 'ensayo', 'inicio_ms',
            'mae', 'rmse', 'max_error', 'sesgo', 'mediciones', 'mediciones_disponibles', 'muestras_evaluadas', 'cobertura']
        metricas = []
        for i, c in enumerate(r['corridas'], 1):
            carpeta = temporal / f'corrida_{i:02d}'
            carpeta.mkdir()
            _csv(carpeta/'mediciones.csv', ['t_registro_s', 'rpm', 'periodo_s', 't_inicio_s', 't_fin_s',
                't_centro_s', 'pulsos_aceptados'], c['registro']['intervalos'])
            _csv(carpeta/'predicciones.csv', ['t_pc_s', 't_inicio_s', 't_fin_s', 'rpm', 'modelo', 'error_rpm', 'evaluada'], c['grafica'])
            _guardar_grafica(c, carpeta/'prediccion')
            _guardar_grafica(c, carpeta/'error', error=True)
            ident = c['identidad']
            metricas.append(dict(c, corrida=i, captura=ident[0], archivo=ident[1], epoca=ident[2]+1,
                ensayo=ident[4], inicio_ms=ident[3]))
        _csv(temporal/'metricas.csv', columnas, metricas)
        (temporal/'RESUMEN.md').write_text(_resumen(r, fecha.strftime('%d/%m/%Y a las %H.%M.%S %Z')), encoding='utf-8')
        archivos = {str(p.relative_to(temporal)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(temporal.rglob('*')) if p.is_file()}
        (temporal/'manifest.json').write_text(json.dumps(dict(version_formato=VERSION, archivos=archivos), indent=2), encoding='utf-8')
        if destino.exists():
            raise FileExistsError('La carpeta de destino ya existe.')
        temporal.rename(destino)
    except BaseException:
        shutil.rmtree(temporal)
        raise
    return destino
