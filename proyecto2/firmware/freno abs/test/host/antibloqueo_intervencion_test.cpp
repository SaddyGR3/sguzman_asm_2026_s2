#include "antibloqueo_intervencion.h"
#include <cassert>
#include <cmath>
#include <iostream>
using namespace Antibloqueo;
int main() {
  Intervencion s;
  assert(s.configurar(200000,1));
  assert(s.seleccionar(false,.8f,1000)==.8f);
  assert(s.seleccionar(true,.8f,2000)==0);
  assert(s.fase()==Fase::Liberacion);
  assert(s.mantenerLiberacion(201999));
  assert(s.seleccionar(true,1,201999)==0); // No prolongar la liberacion por otra deteccion.
  assert(!s.mantenerLiberacion(202000));
  assert(s.seleccionar(false,.8f,202000)==0);
  assert(s.fase()==Fase::Retorno);
  assert(std::fabs(s.seleccionar(false,.8f,252000)-.05f)<1e-6f);
  assert(std::fabs(s.seleccionar(false,.8f,302000)-.1f)<1e-6f);
  assert(std::fabs(s.seleccionar(false,.08f,322000)-.08f)<1e-6f); // Nunca superar lo pedido.
  assert(s.fase()==Fase::Finalizada);
  assert(s.seleccionar(true,.5f,342000)==.5f); // Una sola intervencion.
  s.reiniciar();
  assert(s.seleccionar(true,.5f,400000)==0);
  s.reiniciar(); // Cancelacion o ensayo nuevo no hereda la liberacion.
  assert(s.seleccionar(false,.5f,420000)==.5f);
  const uint32_t t=0xffff0000U;
  s.reiniciar();assert(s.seleccionar(true,.5f,t)==0);
  assert(s.seleccionar(false,.5f,t+200000U)==0);
  assert(std::fabs(s.seleccionar(false,.5f,t+250000U)-.05f)<1e-6f);
  assert(std::isnan(s.seleccionar(false,NAN,t+260000U)));
  // El retorno no finaliza sin confirmar compatibilidad del PID con la accion.
  s.configurar(200000,1);
  s.seleccionar(true,.5f,1000,false);
  s.seleccionar(false,.5f,201000,false);
  assert(!s.finalizarRetorno(true)); // Todavia no alcanzo la solicitud.
  s.pausarRetorno(401000);
  assert(std::fabs(s.seleccionar(false,.5f,421000,false)-.02f)<1e-6f);
  s.seleccionar(false,0,441000,false);
  assert(s.fase()==Fase::Retorno);
  assert(!s.finalizarRetorno(false));
  assert(s.finalizarRetorno(true));
  assert(s.fase()==Fase::Finalizada);
  assert(!s.configurar(0,1));
  assert(!s.configurar(200000,0));
  assert(!s.configurar(200000,INFINITY));
  std::cout<<"Intervencion, liberacion, retorno limitado, reinicio y wrap correctos\n";
}
