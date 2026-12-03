#include "pid.h"
#include <math.h>

namespace PID {
namespace {
float limitar(float valor) { return valor < 0 ? 0 : (valor > 1 ? 1 : valor); }
}
Controlador::Controlador() { reiniciar(); }

void Controlador::invalidar(Estado estado) {
  integral_ = derivadaFiltrada_ = ultimaRpm_ = ultimaBase_ = 0;
  ultimoAnticipado_ = integralExterna_ = false;
  temporizado_ = hayMuestra_ = false;
  resultado_ = {NAN,NAN,NAN,NAN,NAN,NAN,0,omitidos_,false,false,estado};
}
void Controlador::suspenderMedicion() {
  temporizado_ = hayMuestra_ = false;
  derivadaFiltrada_ = 0;
  resultado_ = {NAN,NAN,NAN,NAN,NAN,NAN,0,omitidos_,false,false,Estado::MedicionInvalida};
}
void Controlador::reiniciar() {
  omitidos_ = 0;
  invalidar(configurado_ ? Estado::Inactivo : Estado::SinConfigurar);
}
bool Controlador::cambiarGanancias(float kp, float ki, float kd) {
  if (!configurado_ || !isfinite(kp) || !isfinite(ki) || !isfinite(kd) ||
      kp < 0 || ki < 0 || kd < 0) return false;
  if (resultado_.disponible) {
    // Traslada P y D a la memoria I para conservar la orden del ultimo calculo.
    // Si I alcanza su limite, el siguiente calculo puede presentar un salto.
    const float nuevaIntegral = integral_ + parametros_.kp * resultado_.error +
        parametros_.kd * derivadaFiltrada_ -
        kp * resultado_.error - kd * derivadaFiltrada_;
    if (!isfinite(nuevaIntegral)) return false;
    integral_ = (ultimoAnticipado_ || integralExterna_)
        ? (nuevaIntegral < -1 ? -1 : (nuevaIntegral > 1 ? 1 : nuevaIntegral))
        : limitar(nuevaIntegral);
  }
  parametros_.kp = kp;
  parametros_.ki = ki;
  parametros_.kd = kd;
  return true;
}
bool Controlador::precargarIntegral(float accion) {
  // Solo antes del primer calculo. No reajustar la memoria durante el ensayo.
  if (!configurado_ || temporizado_ || !isfinite(accion) || accion < 0 || accion > 1) return false;
  integral_ = accion;
  return true;
}
bool Controlador::seguirAccion(float accion) {
  if (!configurado_ || !resultado_.disponible || resultado_.estado != Estado::Valido ||
      !isfinite(accion) || accion < 0 || accion > 1) return false;
  const float objetivo = accion - ultimaBase_ - resultado_.p - resultado_.d;
  if (!isfinite(objetivo)) return false;
  // La correccion externa puede necesitar I negativa incluso sin anticipacion.
  // Conservar ese rango al volver al control evita borrar la compensacion de golpe.
  integral_ = objetivo < -1 ? -1 : (objetivo > 1 ? 1 : objetivo);
  integralExterna_ = true;
  resultado_.i = integral_;
  resultado_.solicitada = ultimaBase_ + resultado_.p + integral_ + resultado_.d;
  const bool liberar = !ultimoAnticipado_ && resultado_.error < 0;
  resultado_.limitada = liberar ? 0 : limitar(resultado_.solicitada);
  resultado_.liberacion = ultimoAnticipado_ ? resultado_.limitada == 0 : liberar;
  return true;
}
const Resultado &Controlador::leer() const { return resultado_; }

bool Controlador::configurar(const Parametros &p) {
  configurado_ = isfinite(p.kp) && isfinite(p.ki) && isfinite(p.kd) &&
      p.kp >= 0 && p.ki >= 0 && p.kd >= 0 &&
      isfinite(p.tauDerivadaS) && p.tauDerivadaS > 0 &&
      p.periodoUs > 0 && p.intervaloMaximoUs >= p.periodoUs &&
      p.intervaloMaximoUs < 0x80000000UL;
  if (configurado_) parametros_ = p;
  reiniciar();
  return configurado_;
}

bool Controlador::actualizar(float referencia, const Muestra &m, uint32_t ahora, float accionBase, bool anticipado, bool integrar) {
  if (!configurado_) { invalidar(Estado::SinConfigurar); return false; }
  if (!m.valida || !isfinite(m.rpm) || m.rpm < 0 ||
      static_cast<int32_t>(ahora - m.instanteUs) < 0 ||
      (hayMuestra_ && static_cast<int32_t>(m.instanteUs - ultimaMuestraUs_) < 0)) {
    invalidar(Estado::MedicionInvalida); return false;
  }
  if (!isfinite(referencia) || referencia < 0 || !isfinite(accionBase) ||
      accionBase < 0 || accionBase > 1 || (!anticipado && accionBase != 0)) {
    invalidar(Estado::EntradaInvalida); return false;
  }
  const uint32_t dtUs = temporizado_ ? ahora - ultimoCalculoUs_ : 0;
  if (temporizado_ && dtUs < parametros_.periodoUs) return false;
  if (temporizado_ && dtUs > parametros_.intervaloMaximoUs) {
    omitidos_ += dtUs / parametros_.periodoUs - 1;
    invalidar(Estado::TiempoExcedido);
    resultado_.dtUs = dtUs;
    return false;
  }
  if (temporizado_) omitidos_ += dtUs / parametros_.periodoUs - 1;

  const float error = m.rpm - referencia;
  const float terminoP = parametros_.kp * error;
  if (hayMuestra_ && m.instanteUs != ultimaMuestraUs_) {
    const float dtMuestraS = (m.instanteUs - ultimaMuestraUs_) * 1e-6f;
    const float pendiente = (m.rpm - ultimaRpm_) / dtMuestraS;
    const float alfa = dtMuestraS / (parametros_.tauDerivadaS + dtMuestraS);
    derivadaFiltrada_ += alfa * (pendiente - derivadaFiltrada_);
  }
  // La derivada usa la medicion. Un cambio de referencia no produce un golpe D.
  const float terminoD = parametros_.kd * derivadaFiltrada_;
  const float incremento = integrar ? parametros_.ki * error * (dtUs * 1e-6f) : 0;
  const float candidata = integral_ + incremento;
  const float peticionCandidata = accionBase + terminoP + candidata + terminoD;
  if (!isfinite(error) || !isfinite(terminoP) || !isfinite(terminoD) ||
      !isfinite(incremento) || !isfinite(candidata) || !isfinite(peticionCandidata)) {
    invalidar(Estado::ErrorNumerico); return false;
  }

  // Con base anticipada I corrige en ambos sentidos respecto a esa base.
  const float integralAcotada = (anticipado || integralExterna_)
      ? (candidata < -1 ? -1 : (candidata > 1 ? 1 : candidata)) : limitar(candidata);
  // La anticipacion reduce la suma de forma continua al cruzar la referencia.
  // Sin base se conserva la liberacion completa bajo referencia.
  const bool liberar = !anticipado && error < 0;
  if (integrar && liberar) {
    // Liberar el freno no borra lo aprendido. El error negativo descarga I.
    // Se permite descargar aun si P + I + D queda bajo el limite inferior.
    integral_ = integralAcotada;
  }
  else if (integrar && !((peticionCandidata > 1 && incremento > 0) ||
             (peticionCandidata < 0 && incremento < 0))) {
    // La integral se expresa en unidades de accion y queda acotada.
    integral_ = integralAcotada;
  }
  const float solicitada = accionBase + terminoP + integral_ + terminoD;
  if (!isfinite(solicitada)) { invalidar(Estado::ErrorNumerico); return false; }
  const float limitada = liberar ? 0.0f : limitar(solicitada);
  resultado_ = {error,terminoP,integral_,terminoD,solicitada,
                limitada,dtUs,omitidos_,
                true,anticipado ? limitada == 0 : liberar,Estado::Valido};
  ultimaBase_ = accionBase;
  ultimoAnticipado_ = anticipado;
  ultimoCalculoUs_ = ahora;
  ultimaMuestraUs_ = m.instanteUs;
  ultimaRpm_ = m.rpm;
  hayMuestra_ = temporizado_ = true;
  return true;
}
}
