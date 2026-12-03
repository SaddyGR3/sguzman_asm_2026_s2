#include "antibloqueo_intervencion.h"
#include <cassert>
#include <cmath>
#include <iostream>
using namespace Antibloqueo;
int main() {
  Intervencion s;
  assert(s.configurar(100000, 1));
  assert(s.seleccionar(.8f, 1000) == .8f);
  assert(s.iniciar(.4f, 2000));
  assert(s.mantenerLiberacion(101999));
  assert(!s.iniciar(.1f, 101999));
  assert(s.seleccionar(.8f, 101999) == .4f);
  assert(!s.mantenerLiberacion(102000));
  assert(s.seleccionar(.8f, 102000) == .4f);
  assert(s.fase() == Fase::Retorno);
  assert(std::fabs(s.seleccionar(.8f, 152000) - .45f) < 1e-6f);
  s.pausarRetorno(302000);
  assert(std::fabs(s.seleccionar(.8f, 322000) - .47f) < 1e-6f);
  assert(s.seleccionar(.3f, 342000) == .3f);
  assert(s.fase() == Fase::Finalizada);
  assert(!s.iniciar(.1f, 362000));
  s.reiniciar();
  const uint32_t t = 0xffff0000U;
  assert(s.iniciar(.4f, t));
  assert(s.seleccionar(.8f, t + 100000U) == .4f);
  assert(std::fabs(s.seleccionar(.8f, t + 150000U) - .45f) < 1e-6f);
  assert(std::isnan(s.seleccionar(NAN, t + 160000U)));
  s.reiniciar();
  assert(s.seleccionar(.5f, 420000) == .5f);
  assert(!s.configurar(0, 1));
  assert(!s.configurar(100000, 0));
  std::cout << "Afloje parcial, retorno limitado, pausa, reinicio y wrap correctos\n";
}
