#include "anticipacion.h"
#include "referencia.h"
#include <cassert>
#include <cmath>
#include <iostream>
int main() {
  assert(std::isnan(Anticipacion::calcular(NAN,100)));
  assert(std::isnan(Anticipacion::calcular(100,-1)));
  assert(Anticipacion::calcular(1300,10)==0);
  assert(std::fabs(Anticipacion::calcular(1000,39.0486657f+.02823902f*1000+157.215680f)-.55f)<.0001f);
  assert(std::fabs(Anticipacion::calcular(1000,2000)-.75f)<.0001f);
  assert(Referencia::iniciar(Referencia::Tipo::Exponencial,1300,6000,100));
  float anterior=1;
  for(unsigned t=100;t<6100;t+=20) {
    float pendiente=Referencia::desaceleracion(t);
    float u=Anticipacion::calcular(Referencia::evaluar(t),pendiente);
    assert(std::isfinite(u) && u>=0 && u<=.75f && u<=anterior+.00001f);
    anterior=u;
  }
  assert(Referencia::desaceleracion(6100)==0);
  assert(Anticipacion::calcular(Referencia::evaluar(6100),Referencia::desaceleracion(6100))==0);
  assert(Referencia::iniciar(Referencia::Tipo::Lineal,1100,6000,100));
  const float baseActual = Anticipacion::calcular(Referencia::evaluar(100),Referencia::desaceleracion(100));
  assert(baseActual>.50f && baseActual<.55f);
  assert(Referencia::iniciar(Referencia::Tipo::Lineal,1300,6000,100));
  const float baseAnterior = Anticipacion::calcular(Referencia::evaluar(100),Referencia::desaceleracion(100));
  assert(baseAnterior>baseActual && baseAnterior<.55f);
  Referencia::reiniciar();assert(std::isnan(Referencia::desaceleracion(0)));
  std::cout<<"Base anticipada decreciente, inversion, limites y fin correctos\n";
}
