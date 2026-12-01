#include "anticipacion.h"
#include "configuracion.h"
#include <math.h>
namespace Anticipacion {
float calcular(float rpm, float desaceleracion) {
  if (!isfinite(rpm) || !isfinite(desaceleracion) || rpm < 0 || desaceleracion < 0) return NAN;
  const float aporte = desaceleracion - (41.34f + 0.05481f * rpm);
  if (aporte <= 0) return 0;
  // Disco de seis ventanas, fuente 5,0 V; medido el 30 nov 2026, 21:35-21:45.
  // 37 grados es el borde de contacto; 32 es el limite medido de la esponja.
  const float c[] = {0,13.0f,51.0f,129.0f,276.0f};
  const float grados[] = {37,36,35,34,32};
  float angulo = 32;
  for (int i=1;i<5;++i) {
    if (aporte <= c[i]) {
      angulo = grados[i-1] + (grados[i]-grados[i-1]) * (aporte-c[i-1])/(c[i]-c[i-1]);
      break;
    }
  }
  const float u = (Configuracion::anguloLiberado-angulo) /
      static_cast<float>(Configuracion::anguloLiberado-Configuracion::anguloMinimoEnsayo);
  return u < 0 ? 0 : (u > 1 ? 1 : u);
}
}
