#!/usr/bin/env python3
"""Compara una precarga fija y una base continua en un tramo local del modelo.
No abre puertos. La medicion simulada promedia una vuelta de dos marcas.
"""
import argparse
import ctypes
import json
import math
from pathlib import Path
import simular_pid_dos_marcas as pulsos
from panel.simulacion import Simulacion, Salida


def ejecutar(lib,modelo,anticipado,tau,desigualdad,factor):
    assert lib.configurar(.005,.004,0.)
    if not anticipado:assert lib.precargar(.7)
    sensor=pulsos.Sensor(desigualdad,vuelta_completa=True)
    n,c=1100.,0.
    e=math.exp(-2)
    instante=lambda rpm:-3*math.log(rpm/1300*(1-e)+e)
    comienzo=instante(1100);duracion=instante(500)-comienzo
    filas=[]
    for k in range(math.ceil(duracion/.02)+1):
        t=min(k*.02,duracion);absoluto=t+comienzo
        if not 500<=n<=1100:break
        ref=1300*(math.exp(-absoluto/3)-e)/(1-e)
        pendiente=1300/3*math.exp(-absoluto/3)/(1-e)
        base=lib.calcularBase(ref,pendiente) if anticipado else 0.
        ahora=round(t*1e6);muestra=round(sensor.ultimo*1e6)
        r=lib.calcularAnticipado(ref,sensor.rpm,ahora,muestra,base) if anticipado else lib.calcularMuestra(ref,sensor.rpm,ahora,muestra,True)
        assert r.disponible and r.omitidos==0
        angulo=lib.convertir(r.limitada)
        filas.append(dict(t_tramo_s=t,t_referencia_s=absoluto,referencia_rpm=ref,rpm_real_simulada=n,
            rpm_medida_simulada=sensor.rpm,error_real_rpm=n-ref,base=base,pid_i=r.i,servo_grados=angulo))
        if t>=duracion:break
        dt=min(.02,duracion-t)
        n,c=sensor.propagar(n,c,pulsos.aporte(modelo,angulo,factor),t,dt,modelo,tau)
    banda=[f for f in filas if 550<=f['referencia_rpm']<=1050]
    errores=[f['error_real_rpm'] for f in banda]
    return filas,dict(anticipado=anticipado,tau_s=tau,desigualdad_vueltas=desigualdad,factor_freno=factor,
        cubre_banda=bool(banda) and banda[-1]['referencia_rpm']<=560,
        mae_real_rpm=sum(map(abs,errores))/len(errores),error_minimo_rpm=min(errores),
        error_maximo_rpm=max(errores),salto_maximo_grados=max([0]+[abs(a['servo_grados']-b['servo_grados']) for a,b in zip(filas,filas[1:])]))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--salida',type=Path,default=pulsos.base.RESULTADOS/'anticipacion_exponencial')
    args=parser.parse_args();args.salida.mkdir(parents=True,exist_ok=True)
    modelo=pulsos.modelo_actual();resultados=[];nominales={}
    puente=Simulacion(pulsos.base.FIRMWARE)
    try:
        lib=puente.lib
        lib.precargar.argtypes=[ctypes.c_float];lib.precargar.restype=ctypes.c_bool
        lib.calcularBase.argtypes=[ctypes.c_float]*2;lib.calcularBase.restype=ctypes.c_float
        lib.calcularMuestra.argtypes=[ctypes.c_float,ctypes.c_float,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_bool]
        lib.calcularMuestra.restype=Salida
        lib.calcularAnticipado.argtypes=[ctypes.c_float,ctypes.c_float,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_float]
        lib.calcularAnticipado.restype=Salida
        for anticipado in (False,True):
            for tau in (.12,.25):
                for desigualdad in (-.006,0.,.006):
                    for factor in (.8,1.,1.2):
                        filas,m=ejecutar(lib,modelo,anticipado,tau,desigualdad,factor);resultados.append(m)
                        if tau==.12 and desigualdad==.006 and factor==1:
                            nominales[anticipado]=filas
                            pulsos.base.guardar(args.salida/('continua.csv' if anticipado else 'precarga.csv'),filas)
    finally:puente.cerrar()
    pulsos.base.guardar(args.salida/'sensibilidad.csv',resultados)
    resumen=[]
    for anticipado in (False,True):
        R=[r for r in resultados if r['anticipado']==anticipado]
        resumen.append(dict(anticipado=anticipado,casos=len(R),casos_cubiertos=sum(r['cubre_banda'] for r in R),
            peor_mae_real_rpm=max(r['mae_real_rpm'] for r in R),error_minimo_rpm=min(r['error_minimo_rpm'] for r in R),
            salto_maximo_grados=max(r['salto_maximo_grados'] for r in R)))
    pulsos.base.guardar(args.salida/'resumen.csv',resumen)
    (args.salida/'limites.json').write_text(json.dumps(dict(modelo=modelo,limites=[
        'Solo tramo de 1100 a 500 RPM de la exponencial 1300 RPM y seis segundos',
        'Precarga inicial 0,7 en modo anterior e integral cero en modo anticipado',
        'Contacto inicial cero e historia de sensor estacionaria supuestos al entrar al tramo',
        'No reproduce marca completa, fallos de señal, retardo electrico ni estados del ensayo',
        'Usa el mismo ajuste para planta y base, no es validacion independiente',
        'No demuestra mejora fisica ni reproduce el cierre']),indent=2,ensure_ascii=False))
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        fig,axs=plt.subplots(2,1,figsize=(10,7),constrained_layout=True)
        for modo,F in nominales.items():
            t=[f['t_tramo_s'] for f in F];nombre='Base continua' if modo else 'Precarga fija'
            axs[0].plot(t,[f['rpm_real_simulada'] for f in F],label=nombre)
            axs[1].step(t,[f['servo_grados'] for f in F],where='post',label=nombre)
        F=nominales[True];axs[0].plot([f['t_tramo_s'] for f in F],[f['referencia_rpm'] for f in F],'k--',label='Referencia')
        axs[0].set(ylabel='RPM verdaderas simuladas');axs[1].set(ylabel='Servo [grados]',xlabel='Tiempo desde entrada al tramo [s]')
        for ax in axs:ax.grid(alpha=.2);ax.legend()
        fig.suptitle('Comparacion local con medicion de una vuelta. No es validacion fisica')
        fig.savefig(args.salida/'comparacion.png',dpi=150);plt.close(fig)
    except ImportError:pass
    for r in resumen:print(r)


if __name__=='__main__':main()
