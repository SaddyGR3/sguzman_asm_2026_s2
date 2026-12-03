#pragma once
#include <stdint.h>
#include <stddef.h>

namespace Antibloqueo {
struct Configuracion {
  uint32_t ventanaUs, toleranciaUs, confirmacionUs, huecoMaximoUs;
  float excesoRpm, minimaPreviaRpm;
};
enum class Cambio { Ninguno, Candidato, Descartado, Deteccion, FinEpisodio };
enum class Motivo { Condicion = 1, Medicion = 2, SinFreno = 3, Hueco = 4, Tiempo = 5, Historial = 6 };
struct Muestra { uint32_t instanteUs; float rpm, referencia; };
struct Evaluacion {
  float rpmPrevia, rpmActual, referenciaPrevia, referenciaActual, exceso;
  uint32_t intervaloUs, confirmadoUs;
  Motivo motivo;
};
// Observa datos y emite cambios de estado. No tiene acceso al servo ni al PID.
class Observador {
 public:
  bool configurar(const Configuracion &configuracion);
  void reiniciar();
  Cambio actualizar(const Muestra &muestra, bool valida, bool frenando);
  bool excesoReciente(uint32_t minimoUs, uint32_t maximoUs, float &exceso, uint32_t &intervaloUs) const;
  const Evaluacion &leer() const { return evaluacion_; }
 private:
  static constexpr size_t capacidad = 64;
  Configuracion config_{};
  Muestra historia_[capacidad]{};
  size_t inicio_ = 0, cantidad_ = 0;
  bool configurado_ = false, tieneUltima_ = false, candidato_ = false, detectado_ = false;
  uint32_t ultimaUs_ = 0, inicioCandidatoUs_ = 0;
  Evaluacion evaluacion_{};
  Cambio interrumpir(Motivo motivo, bool borrarHistoria);
};
}
