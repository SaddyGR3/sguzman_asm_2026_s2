#pragma once
#include <stdint.h>
#include <math.h>

namespace Antibloqueo {
enum class Fase { Seguimiento, Liberacion, Retorno, Finalizada };
// Selecciona una orden normalizada. No escribe al servo ni modifica el PID.
// La primera version admite una sola intervencion por ensayo.
class Intervencion {
 public:
  bool configurar(uint32_t liberacionUs, float aumentoPorSegundo) {
    valido_ = liberacionUs > 0 && liberacionUs < 0x80000000U &&
        isfinite(aumentoPorSegundo) && aumentoPorSegundo > 0;
    duracionUs_ = liberacionUs;
    aumento_ = aumentoPorSegundo;
    reiniciar();
    return valido_;
  }
  void reiniciar() { fase_ = Fase::Seguimiento; inicioUs_ = ultimoUs_ = 0; orden_ = 0; alcanzo_ = false; }
  Fase fase() const { return fase_; }
  bool mantenerLiberacion(uint32_t ahoraUs) const {
    return fase_ == Fase::Liberacion && ahoraUs - inicioUs_ < duracionUs_;
  }
  float seleccionar(bool deteccion, float solicitud, uint32_t ahoraUs, bool permitirFin = true) {
    if (!valido_ || !isfinite(solicitud) || solicitud < 0 || solicitud > 1) return NAN;
    if (fase_ == Fase::Seguimiento && deteccion) {
      fase_ = Fase::Liberacion;
      inicioUs_ = ahoraUs;
      orden_ = 0;
    }
    if (fase_ == Fase::Liberacion) {
      if (mantenerLiberacion(ahoraUs)) return 0;
      fase_ = Fase::Retorno;
      ultimoUs_ = ahoraUs;
      orden_ = 0;
    }
    if (fase_ == Fase::Retorno) {
      const uint32_t dtUs = ahoraUs - ultimoUs_;
      if (dtUs >= 0x80000000U) return NAN;
      const float techo = orden_ + aumento_ * (dtUs * 1e-6f);
      orden_ = solicitud < techo ? solicitud : techo;
      ultimoUs_ = ahoraUs;
      alcanzo_ = orden_ >= solicitud;
      if (alcanzo_ && permitirFin) fase_ = Fase::Finalizada;
      return orden_;
    }
    return solicitud;
  }
  void pausarRetorno(uint32_t ahoraUs) {
    if (fase_ == Fase::Retorno) ultimoUs_ = ahoraUs;
  }
  bool finalizarRetorno(bool compatible) {
    if (fase_ != Fase::Retorno || !alcanzo_ || !compatible) return false;
    fase_ = Fase::Finalizada;
    return true;
  }
 private:
  Fase fase_ = Fase::Seguimiento;
  bool valido_ = false, alcanzo_ = false;
  uint32_t duracionUs_ = 0, inicioUs_ = 0, ultimoUs_ = 0;
  float aumento_ = 0, orden_ = 0;
};
}
