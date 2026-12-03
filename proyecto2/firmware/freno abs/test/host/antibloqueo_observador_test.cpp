#include "antibloqueo_observador.h"
#include <cassert>
#include <cmath>
#include <iostream>
using namespace Antibloqueo;
Configuracion config{200000,25000,60000,100000,50,400};
Muestra muestra(uint32_t ms,float caida=0,float base=1100,uint32_t origen=0){
  return {origen+ms*1000,base-.2f*ms-caida,base-100-.2f*ms};
}
void historial(Observador &o,uint32_t origen=0,float base=1100){
  for(uint32_t t=0;t<=220;t+=20)assert(o.actualizar(muestra(t,0,base,origen),true,true)==Cambio::Ninguno);
}
int main(){
  Observador o;assert(o.configurar(config));
  historial(o);
  assert(o.actualizar(muestra(240,80),true,true)==Cambio::Candidato);
  assert(o.leer().exceso==80 && o.leer().rpmActual>o.leer().referenciaActual);
  for(int k=0;k<100;k++)assert(o.actualizar(muestra(240,80),true,true)==Cambio::Ninguno);
  assert(o.leer().confirmadoUs==0);
  assert(o.actualizar(muestra(260,80),true,true)==Cambio::Ninguno);
  assert(o.actualizar(muestra(280,80),true,true)==Cambio::Ninguno);
  assert(o.actualizar(muestra(300,80),true,true)==Cambio::Deteccion);
  assert(o.leer().confirmadoUs==60000 && o.leer().intervaloUs==200000);
  // El escalon sigue en la ventana larga, pero los ultimos 60 ms ya se estabilizaron.
  float reciente = NAN;
  uint32_t intervalo = 0;
  assert(o.excesoReciente(60000, 100000, reciente, intervalo));
  assert(intervalo == 60000 && std::fabs(reciente) < 1e-5f);
  assert(!o.excesoReciente(61000, 70000, reciente, intervalo));
  for(uint32_t t=320;t<440;t+=20)assert(o.actualizar(muestra(t,80),true,true)==Cambio::Ninguno);
  assert(o.actualizar(muestra(440,80),true,true)==Cambio::FinEpisodio);
  // No se exige que la velocidad posterior siga por encima de 400 RPM.
  o.reiniciar();historial(o,0,500);
  assert(o.actualizar(muestra(240,300,500),true,true)==Cambio::Candidato);
  for(uint32_t t=260;t<300;t+=20)o.actualizar(muestra(t,300,500),true,true);
  assert(o.actualizar(muestra(300,300,500),true,true)==Cambio::Deteccion);
  assert(o.leer().confirmadoUs==60000);
  // Medicion invalida y falta de freno cortan la confirmacion y el historial.
  for(bool invalida:{false,true}){
    o.reiniciar();historial(o);o.actualizar(muestra(240,80),true,true);
    assert(o.actualizar(muestra(260,80),!invalida,invalida)==Cambio::Descartado);
    assert(o.actualizar(muestra(280,80),true,true)==Cambio::Ninguno);
  }
  // Los huecos y los reinicios no se contabilizan como tiempo confirmado.
  o.reiniciar();historial(o);o.actualizar(muestra(240,80),true,true);
  assert(o.actualizar(muestra(400,80),true,true)==Cambio::Descartado);
  assert(o.leer().motivo==Motivo::Hueco);
  o.reiniciar();historial(o);o.actualizar(muestra(240,80),true,true);
  assert(o.actualizar(muestra(10,80),true,true)==Cambio::Descartado);
  assert(o.leer().motivo==Motivo::Tiempo);
  // Un wrap natural de micros conserva tiempos relativos correctos.
  o.reiniciar();const uint32_t origen=0xffff0000U;historial(o,origen);
  assert(o.actualizar(muestra(240,80,1100,origen),true,true)==Cambio::Candidato);
  for(uint32_t t=260;t<300;t+=20)o.actualizar(muestra(t,80,1100,origen),true,true);
  assert(o.actualizar(muestra(300,80,1100,origen),true,true)==Cambio::Deteccion);
  // Se admite hasta 225 ms, no se inventa una referencia para otro intervalo.
  o.reiniciar();for(uint32_t t=0;t<225;t+=45)o.actualizar(muestra(t),true,true);
  assert(o.actualizar(muestra(225,80),true,true)==Cambio::Candidato);
  assert(o.leer().intervaloUs==225000);
  o.reiniciar();for(uint32_t t=0;t<=600;t+=60)assert(o.actualizar(muestra(t,t>=240?80:0),true,true)==Cambio::Ninguno);
  o.reiniciar();historial(o,0,350);
  assert(o.actualizar(muestra(240,100,350),true,true)==Cambio::Ninguno);
  o.reiniciar();historial(o);o.actualizar(muestra(240,80),true,true);
  assert(o.actualizar({260000,NAN,900},true,true)==Cambio::Descartado);
  Configuracion mala=config;mala.excesoRpm=0;assert(!o.configurar(mala));
  std::cout<<"Detector observador, umbrales, confirmacion, lecturas, historial y wrap correctos\n";
}
