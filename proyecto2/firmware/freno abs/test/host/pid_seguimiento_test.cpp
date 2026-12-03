#include "pid.h"
#include <cassert>
#include <cmath>
#include <iostream>
void cerca(float a,float b){assert(std::fabs(a-b)<2e-6f);}
int main(){
  PID::Controlador c;
  assert(!c.seguirAccion(0));
  assert(c.configurar({.01f,.001f,0,.05f,20000,100000}));
  assert(!c.seguirAccion(0));
  assert(c.precargarIntegral(.5f));
  assert(c.actualizar(1000,{1050,1000,true},1000));
  cerca(c.leer().limitada,1);
  assert(c.seguirAccion(0));
  cerca(c.leer().i,-.5f);cerca(c.leer().limitada,0);
  // Al volver al calculo normal, la compensacion negativa no desaparece.
  assert(c.actualizar(1000,{1050,21000,true},21000));
  cerca(c.leer().i,-.499f);cerca(c.leer().limitada,.001f);
  const float previa=c.leer().i;
  assert(!c.seguirAccion(NAN) && !c.seguirAccion(-.1f) && !c.seguirAccion(1.1f));
  cerca(c.leer().i,previa);
  c.suspenderMedicion();assert(!c.seguirAccion(0));
  assert(c.actualizar(1000,{1050,300000,true},300000));
  cerca(c.leer().i,previa);assert(c.leer().dtUs==0);
  // Se compensa la base ademas de P. Un Ki nulo no impide el ajuste externo.
  assert(c.configurar({.01f,0,0,.05f,20000,100000}));
  c.actualizar(1000,{1020,1000,true},1000,.4f,true);
  assert(c.seguirAccion(.1f));cerca(c.leer().i,-.5f);cerca(c.leer().solicitada,.1f);
  c.actualizar(1000,{1020,21000,true},21000,.4f,true);cerca(c.leer().limitada,.1f);
  // Limites imposibles de compensar se reflejan en el residuo de salida.
  c.actualizar(1000,{1300,41000,true},41000,.4f,true);
  assert(c.seguirAccion(0));cerca(c.leer().i,-1);cerca(c.leer().limitada,1);
  // La derivada tambien se considera y se conservan los tiempos del calculo.
  assert(c.configurar({.001f,.001f,.0001f,.05f,20000,100000}));
  c.actualizar(1000,{1100,1000,true},1000,.2f,true);
  c.actualizar(1000,{1110,21000,true},21000,.2f,true);
  assert(c.leer().d>0);
  const auto r=c.leer();assert(c.seguirAccion(.15f));
  cerca(c.leer().i,.15f-.2f-r.p-r.d);cerca(c.leer().limitada,.15f);
  cerca(c.leer().p,r.p);cerca(c.leer().d,r.d);assert(c.leer().dtUs==r.dtUs);
  // Reiniciar recupera el comportamiento historico sin seguimiento externo.
  c.reiniciar();c.actualizar(1000,{1100,1000,true},1000);
  cerca(c.leer().i,0);
  c.actualizar(1200,{1100,21000,true},21000);
  cerca(c.leer().i,0); // Sin seguimiento externo el rango historico vuelve a ser no negativo.
  std::cout<<"Seguimiento de I con base, P, D, limites, pausa y reinicio correcto\n";
}
