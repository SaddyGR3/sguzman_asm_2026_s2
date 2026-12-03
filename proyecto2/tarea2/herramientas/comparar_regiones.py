#!/usr/bin/env python3
"""Compara una corrida PID fija y una por regiones de velocidad."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from comparar_capturas import cargar_captura, comparar


def unica(carpeta: Path, numero: int | None):
    ensayos = cargar_captura(carpeta)
    if numero is not None:
        ensayos = [e for e in ensayos if e.numero == numero]
    if len(ensayos) != 1:
        raise ValueError(f'{carpeta}: indica un número de ensayo PID único; coinciden {len(ensayos)}.')
    return ensayos[0]


def resumen(errores):
    n = len(errores)
    return dict(muestras=n, mae_rpm=sum(map(abs, errores)) / n if n else None,
                rmse_rpm=math.sqrt(sum(x*x for x in errores) / n) if n else None)


def evaluar(fijo, regional):
    if fijo.fuente != 'ESP32' or regional.fuente != 'ESP32':
        raise ValueError('La comparación del extra requiere dos capturas ESP32.')
    if fijo.configuracion.get('PID_REGION_MODO') != 0 or regional.configuracion.get('PID_REGION_MODO') != 1:
        raise ValueError('Confirma PID_REGION_MODO=0 para la fija y =1 para la regional.')
    claves = ('PID_PERIODO_US', 'REFERENCIA_TIPO', 'REFERENCIA_FORMA_X1000',
              'ENSAYO_DURACION_MS', 'PERFIL_INICIO_RPM', 'MARCAS_POR_VUELTA',
              'MEDICION_INTERVALOS', 'PID_ANTICIPACION', 'PID_MODELO_ANTICIPACION', 'PID_ANGULO_MINIMO',
              'PID_ANGULO_LIBERADO')
    faltan_condiciones = [k for k in claves if k not in fijo.configuracion or k not in regional.configuracion]
    if faltan_condiciones:
        raise ValueError('Faltan condiciones registradas: ' + ', '.join(faltan_condiciones))
    diferentes = [k for k in claves if fijo.configuracion.get(k) != regional.configuracion.get(k)]
    if diferentes:
        raise ValueError('Cambian o faltan condiciones de comparación: ' + ', '.join(diferentes))
    umbral = regional.configuracion.get('PID_REGION_UMBRAL_RPM')
    banda = regional.configuracion.get('PID_REGION_BANDA_RPM')
    if umbral is None or banda is None:
        raise ValueError('Faltan el umbral o la banda de las regiones.')
    faltantes = [k for k in ('PID_ALTA_KP_X1000000', 'PID_ALTA_KI_X1000000', 'PID_ALTA_KD_X1000000',
                            'PID_BAJA_KP_X1000000', 'PID_BAJA_KI_X1000000', 'PID_BAJA_KD_X1000000')
                 if k not in regional.configuracion]
    if faltantes:
        raise ValueError('Faltan ganancias regionales registradas: ' + ', '.join(faltantes))
    ganancias_fijas = {k.lower(): fijo.configuracion.get(f'PID_{k}_X1000000')
                       for k in ('KP', 'KI', 'KD')}
    if any(v is None for v in ganancias_fijas.values()):
        raise ValueError('Faltan las ganancias fijas registradas.')
    par = comparar(fijo, regional)
    zonas = {'alta': [[], []], 'baja': [[], []]}
    for fila in par['grafica']:
        rpm = fila.get('referencia_1')
        if not math.isfinite(rpm) or not all(math.isfinite(fila[f'rpm_{k}']) and
                                             math.isfinite(fila[f'referencia_{k}']) for k in (0, 1)):
            continue
        destino = zonas['alta' if rpm >= umbral else 'baja']
        for k in (0, 1):
            destino[k].append(fila[f'rpm_{k}'] - fila[f'referencia_{k}'])
    metricas = {zona: dict(fijas=resumen(pares[0]), regiones=resumen(pares[1]))
                for zona, pares in zonas.items()}
    saltos = []
    # La primera marca selecciona la región inicial; las demás son transiciones.
    for cambio in regional.transiciones[1:]:
        t = (cambio['t_ms'] - regional.inicio_ms) / 1000
        antes = [f for f in regional.filas if t - .20 <= f['t'] < t and math.isfinite(f['accion'])]
        despues = [f for f in regional.filas if t <= f['t'] <= t + .20 and math.isfinite(f['accion'])]
        saltos.append(dict(t_s=t, hacia='alta' if cambio['alta'] else 'baja',
                           delta_u=(despues[0]['accion'] - antes[-1]['accion']) if antes and despues else None))
    return dict(umbral_rpm=umbral, banda_rpm=banda,
                ganancias_fijas={k: v / 1000000 for k, v in ganancias_fijas.items()},
                ganancias_regionales={zona.lower(): {k.lower(): regional.configuracion[f'PID_{zona}_{k}_X1000000'] / 1000000
                                                  for k in ('KP', 'KI', 'KD')} for zona in ('ALTA', 'BAJA')},
                tramo_comun_s=[par['inicio_s'], par['fin_s']],
                cobertura_comun_porcentaje=par['cobertura_comun'],
                zonas_por_referencia=metricas, transiciones=saltos,
                avisos=par['avisos'] + ['El salto se estima con diagnóstico de 100 ms alrededor del cambio; puede omitir picos breves.'])


def resumir_ronda_regiones(carpeta, ronda):
    """Compara cada par sobre sus instantes comunes y conserva las seis filas."""
    ensayos = cargar_captura(carpeta)
    corridas = ronda['corridas']
    if len(corridas) != 6:
        raise ValueError('La ronda regional requiere seis corridas.')
    filas, avisos = [], []
    for indice in range(0, len(corridas), 2):
        par = indice // 2 + 1
        elegidos = []
        for esperado, corrida in enumerate(corridas[indice:indice + 2]):
            candidatos = [e for e in ensayos if e.numero == corrida['numero']
                          and e.inicio_ms == corrida['inicio_ms']]
            ensayo = candidatos[0] if len(candidatos) == 1 else None
            rpm = ensayo.configuracion.get('RPM_INICIAL_X100') if ensayo else None
            filas.append(dict(par=par, ensayo=corrida['numero'], regional=bool(esperado),
                              rpm_inicial=rpm / 100 if rpm is not None else None,
                              mae=None, rmse=None, cobertura=None, cobertura_comun=None))
            if (ensayo and ensayo.final == corrida['final']
                    and ensayo.configuracion.get('PID_REGION_MODO') == esperado
                    and ensayo.configuracion.get('PID_PERIODO_US') == corrida['periodo_ms'] * 1000):
                elegidos.append(ensayo)
        if len(elegidos) != 2:
            avisos.append(f'Par {par} · faltan datos o confirmaciones de uno de los ensayos.')
            continue
        try:
            comparacion = comparar(*elegidos)
        except ValueError as exc:
            avisos.append(f'Par {par} · {exc}')
            continue
        for fila, metricas in zip(filas[-2:], comparacion['metricas']):
            fila.update(metricas, cobertura_comun=comparacion['cobertura_comun'])
        avisos.extend(f'Par {par} · {aviso}' for aviso in comparacion['avisos']
                      if aviso != 'Ambos ensayos usan el mismo periodo nominal.')
    return dict(filas=filas, avisos=avisos)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('fijas', type=Path, help='carpeta con una corrida PID de ganancias fijas')
    p.add_argument('regiones', type=Path, help='carpeta con una corrida PID por regiones')
    p.add_argument('--fijas-numero', type=int, help='número de ensayo PID en la carpeta fija')
    p.add_argument('--regiones-numero', type=int, help='número de ensayo PID en la carpeta regional')
    p.add_argument('--salida', type=Path, help='guardar resumen JSON')
    args = p.parse_args()
    try:
        resultado = evaluar(unica(args.fijas, args.fijas_numero),
                           unica(args.regiones, args.regiones_numero))
    except ValueError as exc:
        p.error(str(exc))
    salida = json.dumps(resultado, ensure_ascii=False, indent=2)
    if args.salida:
        args.salida.write_text(salida + '\n', encoding='utf-8')
    print(salida)


if __name__ == '__main__':
    main()
