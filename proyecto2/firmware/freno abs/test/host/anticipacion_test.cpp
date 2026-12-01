#include "anticipacion.h"
#include "referencia.h"
#include <cassert>
#include <cmath>
#include <iostream>
int main() {
  assert(std::isnan(Anticipacion::calcular(NAN,100)));
  assert(std::isnan(Anticipacion::calcular(100,-1)));
  assert(Anticipacion::calcular(1300,10)==0);
  assert(std::fabs(Anticipacion::calcular(1000,41.34f+.05481f*1000+129.0f)-11.0f/13)<.0001f);
  assert(std::fabs(Anticipacion::calcular(1000,2000)-1.0f)<.0001f);
  // Nodos nuevos e interpolacion a mitad de cada tramo, en la escala 45..32.
  const float aporte[] = {13,51,129,276};
  const float angulo[] = {36,35,34,32};
  for(int i=0;i<4;++i) {
    const float libre=41.34f+.05481f*1000;
    assert(std::fabs(Anticipacion::calcular(1000,libre+aporte[i])-(45-angulo[i])/13)<.0001f);
    const float previo=i?aporte[i-1]:0;
    const float gradoPrevio=i?angulo[i-1]:37;
    assert(std::fabs(Anticipacion::calcular(1000,libre+(previo+aporte[i])/2)-
                     (45-(gradoPrevio+angulo[i])/2)/13)<.0001f);
  }
  assert(Referencia::iniciar(Referencia::Tipo::Exponencial,1300,6000,100));
  float anterior=1;
  for(unsigned t=100;t<6100;t+=20) {
    float pendiente=Referencia::desaceleracion(t);
    float u=Anticipacion::calcular(Referencia::evaluar(t),pendiente);
    assert(std::isfinite(u) && u>=0 && u<=1.0f && u<=anterior+.00001f);
    anterior=u;
  }
  assert(Referencia::desaceleracion(6100)==0);
  assert(Anticipacion::calcular(Referencia::evaluar(6100),Referencia::desaceleracion(6100))==0);
  assert(Referencia::iniciar(Referencia::Tipo::Lineal,1100,6000,100));
  const float baseActual = Anticipacion::calcular(Referencia::evaluar(100),Referencia::desaceleracion(100));
  assert(baseActual>.79f && baseActual<.81f);
  assert(Referencia::iniciar(Referencia::Tipo::Lineal,1300,6000,100));
  const float baseAnterior = Anticipacion::calcular(Referencia::evaluar(100),Referencia::desaceleracion(100));
  assert(baseAnterior>baseActual && baseAnterior<.85f);
  Referencia::reiniciar();assert(std::isnan(Referencia::desaceleracion(0)));
  std::cout<<"Base anticipada decreciente, inversion, limites y fin correctos\n";
}
