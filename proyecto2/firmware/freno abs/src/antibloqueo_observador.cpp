#include "antibloqueo_observador.h"
#include <math.h>

namespace Antibloqueo {
bool Observador::configurar(const Configuracion &c) {
  configurado_ = c.ventanaUs > 0 && c.ventanaUs <= 1000000 && c.toleranciaUs <= c.ventanaUs &&
      c.confirmacionUs > 0 && c.confirmacionUs <= 1000000 && c.huecoMaximoUs > 0 &&
      c.huecoMaximoUs <= c.ventanaUs && isfinite(c.excesoRpm) && c.excesoRpm > 0 &&
      isfinite(c.minimaPreviaRpm) && c.minimaPreviaRpm >= 0;
  config_ = c;
  reiniciar();
  return configurado_;
}
void Observador::reiniciar() {
  inicio_ = cantidad_ = 0;
  tieneUltima_ = candidato_ = detectado_ = false;
  ultimaUs_ = inicioCandidatoUs_ = 0;
  evaluacion_ = {};
}
Cambio Observador::interrumpir(Motivo motivo, bool borrarHistoria) {
  const Cambio cambio = detectado_ ? Cambio::FinEpisodio : candidato_ ? Cambio::Descartado : Cambio::Ninguno;
  candidato_ = detectado_ = false;
  evaluacion_.motivo = motivo;
  if (borrarHistoria) inicio_ = cantidad_ = 0;
  return cambio;
}
Cambio Observador::actualizar(const Muestra &m, bool valida, bool frenando) {
  if (!configurado_) return Cambio::Ninguno;
  if (!valida || !isfinite(m.rpm) || !isfinite(m.referencia) || m.rpm < 0 || m.referencia < 0)
    return interrumpir(Motivo::Medicion, true);
  if (!frenando) return interrumpir(Motivo::SinFreno, true);
  Cambio pendiente = Cambio::Ninguno;
  if (tieneUltima_) {
    const uint32_t dt = m.instanteUs - ultimaUs_;
    if (!dt) return Cambio::Ninguno;
    if (dt >= 0x80000000U) pendiente = interrumpir(Motivo::Tiempo, true);
    else if (dt > config_.huecoMaximoUs) pendiente = interrumpir(Motivo::Hueco, true);
  }
  tieneUltima_ = true;
  ultimaUs_ = m.instanteUs;
  const uint32_t maximo = config_.ventanaUs + config_.toleranciaUs;
  while (cantidad_ && m.instanteUs - historia_[inicio_].instanteUs > maximo) {
    inicio_ = (inicio_ + 1) % capacidad;
    --cantidad_;
  }
  if (cantidad_ == capacidad) {
    pendiente = interrumpir(Motivo::Historial, true);
  }
  historia_[(inicio_ + cantidad_) % capacidad] = m;
  ++cantidad_;
  const Muestra *previa = nullptr;
  for (size_t i = 0; i < cantidad_; ++i) {
    const Muestra &p = historia_[(inicio_ + i) % capacidad];
    if (m.instanteUs - p.instanteUs >= config_.ventanaUs) previa = &p;
    else break;
  }
  if (!previa) {
    if (pendiente != Cambio::Ninguno) return pendiente;
    return interrumpir(Motivo::Historial, false);
  }
  const float exceso = (previa->rpm - m.rpm) - (previa->referencia - m.referencia);
  // Una confirmacion ya iniciada conserva la habilitacion por velocidad previa.
  if (exceso < config_.excesoRpm || (!candidato_ && !detectado_ && previa->rpm <= config_.minimaPreviaRpm))
    return interrumpir(Motivo::Condicion, false);
  evaluacion_ = {previa->rpm, m.rpm, previa->referencia, m.referencia, exceso,
      m.instanteUs - previa->instanteUs, candidato_ || detectado_ ? m.instanteUs - inicioCandidatoUs_ : 0,
      Motivo::Condicion};
  if (detectado_) return Cambio::Ninguno;
  if (!candidato_) {
    candidato_ = true;
    inicioCandidatoUs_ = m.instanteUs;
    return Cambio::Candidato;
  }
  if (evaluacion_.confirmadoUs >= config_.confirmacionUs) {
    detectado_ = true;
    return Cambio::Deteccion;
  }
  return Cambio::Ninguno;
}
bool Observador::excesoReciente(uint32_t minimoUs, uint32_t maximoUs, float &exceso,
                               uint32_t &intervaloUs) const {
  if (cantidad_ < 2) return false;
  const Muestra &actual = historia_[(inicio_ + cantidad_ - 1) % capacidad];
  for (size_t i = cantidad_ - 1; i > 0; --i) {
    const Muestra &previa = historia_[(inicio_ + i - 1) % capacidad];
    const uint32_t dt = actual.instanteUs - previa.instanteUs;
    if (dt > maximoUs) return false;
    if (dt >= minimoUs) {
      exceso = (previa.rpm - actual.rpm) - (previa.referencia - actual.referencia);
      intervaloUs = dt;
      return true;
    }
  }
  return false;
}

}
