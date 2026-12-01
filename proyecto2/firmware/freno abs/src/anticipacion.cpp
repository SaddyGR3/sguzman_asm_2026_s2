#include "anticipacion.h"
#include "configuracion.h"
#include <math.h>
namespace Anticipacion {
float calcular(float rpm, float desaceleracion) {
  if (!isfinite(rpm) || !isfinite(desaceleracion) || rpm < 0 || desaceleracion < 0) return NAN;
  const float aporte = desaceleracion - (39.0486657f + 0.02823902f * rpm);
  if (aporte <= 0) return 0;
  // Tramo monotono medido. No invertir los puntos fuertes no monotonos.
  // 36 grados es el borde liberado supuesto de esta tabla local.
  const float c[] = {0,52.972878f,157.215680f,197.656849f,494.276611f};
  const float grados[] = {36,35,34,33,30};
  float angulo = 30;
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
