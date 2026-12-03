#include <Arduino.h>
#include "control_pid.h"
#include "configuracion.h"
#include "ensayos.h"
#include "medicion.h"
#include "referencia.h"
#include "freno.h"
#include "registro.h"
#include "anticipacion.h"
#include <math.h>

namespace ControlPID {
namespace {
PID::Controlador controlador;
uint32_t tiempoCalculoUs = 0;
uint32_t periodoActivoUs = Configuracion::periodoPidUs;
uint32_t calculos = 0, dtMinimoUs = 0, dtMaximoUs = 0, calculoMaximoUs = 0, omitidosMaximos = 0;
Ganancias activas{Configuracion::pidKp, Configuracion::pidKi, Configuracion::pidKd};
bool configurarControlador(const Ganancias &g) {
  return controlador.configurar({g.kp, g.ki, g.kd, Configuracion::pidTauDerivadaS,
      periodoActivoUs, Configuracion::intervaloMaximoPidUs});
}
void informarGanancia(Ganancia tipo) {
  const char *evento = tipo == Ganancia::Kp ? "PID_KP_X1000000" :
      tipo == Ganancia::Ki ? "PID_KI_X1000000" : "PID_KD_X1000000";
  const float valor = tipo == Ganancia::Kp ? activas.kp :
      tipo == Ganancia::Ki ? activas.ki : activas.kd;
  Registro::emitirEvento(evento, static_cast<int>(valor * 1000000.0f + 0.5f), micros());
}
}
void iniciar() {
  activas = {Configuracion::pidKp, Configuracion::pidKi, Configuracion::pidKd};
  periodoActivoUs = Configuracion::periodoPidUs;
  configurarControlador(activas);
  reiniciar();
}
Ganancias leerGanancias() { return activas; }
uint32_t leerPeriodoUs() { return periodoActivoUs; }
void informarPeriodo() {
  Registro::emitirEvento("PID_PERIODO_US", static_cast<int>(periodoActivoUs), micros());
}
bool configurarPeriodoMs(int periodoMs) {
  if (Ensayos::estaActivo() || (periodoMs != 20 && periodoMs != 50)) {
    Registro::emitirEvento("PID_PERIODO_RECHAZADO", periodoMs, micros());
    return false;
  }
  periodoActivoUs = static_cast<uint32_t>(periodoMs) * 1000;
  configurarControlador(activas);
  reiniciar();
  informarPeriodo();
  return true;
}
void informarTemporizacion() {
  // Resumen de todos los calculos, independiente del diagnostico de 100 ms.
  Registro::emitirEvento("PID_CALCULOS", static_cast<int>(calculos), micros());
  Registro::emitirEvento("PID_DT_MIN_US", static_cast<int>(dtMinimoUs), micros());
  Registro::emitirEvento("PID_DT_MAX_US", static_cast<int>(dtMaximoUs), micros());
  Registro::emitirEvento("PID_CALCULO_MAX_US", static_cast<int>(calculoMaximoUs), micros());
  Registro::emitirEvento("PID_OMITIDOS", static_cast<int>(omitidosMaximos), micros());
}
void informarGanancias() {
  informarGanancia(Ganancia::Kp);
  informarGanancia(Ganancia::Ki);
  informarGanancia(Ganancia::Kd);
}
bool configurarGanancia(Ganancia tipo, float valor) {
  const float maximo = tipo == Ganancia::Kp ? kpMaximo : tipo == Ganancia::Ki ? kiMaximo : kdMaximo;
  if (Ensayos::estaActivo() || !isfinite(valor) || valor < 0 || valor > maximo) {
    Registro::emitirEvento("PID_GANANCIA_RECHAZADA", static_cast<int>(tipo), micros());
    return false;
  }
  Ganancias nuevas = activas;
  if (tipo == Ganancia::Kp) nuevas.kp = valor;
  else if (tipo == Ganancia::Ki) nuevas.ki = valor;
  else nuevas.kd = valor;
  if (!configurarControlador(nuevas)) {
    Registro::emitirEvento("PID_GANANCIA_RECHAZADA", static_cast<int>(tipo), micros());
    return false;
  }
  activas = nuevas;
  tiempoCalculoUs = 0;
  informarGanancia(tipo);
  return true;
}
bool listoParaActuar() {
  return Configuracion::actuacionPIDHabilitada &&
      controlador.leer().estado != PID::Estado::SinConfigurar &&
      (activas.kp > 0 || activas.ki > 0 || activas.kd > 0);
}
void reiniciar() {
  controlador.reiniciar();
  tiempoCalculoUs = calculos = dtMinimoUs = dtMaximoUs = calculoMaximoUs = omitidosMaximos = 0;
}
bool precargarArranque(float accion) {
  return listoParaActuar() && activas.ki > 0 && controlador.precargarIntegral(accion);
}
bool anticipacionActiva() {
  if (!listoParaActuar() || !Referencia::disponible()) return false;
  return Referencia::tipo() == Referencia::Tipo::Lineal
      ? Configuracion::pidAnticipacionLineal : Configuracion::pidAnticipacionExponencial;
}
float calcularAccionBase(uint32_t ahoraMs) {
  return anticipacionActiva()
      ? Anticipacion::calcular(Referencia::evaluar(ahoraMs), Referencia::desaceleracion(ahoraMs)) : 0;
}
const PID::Resultado &leer() { return controlador.leer(); }
uint32_t leerTiempoCalculoUs() { return tiempoCalculoUs; }

void actualizar() {
  const bool actuando = Ensayos::leerEstado() == Ensayos::Estado::Pid;
  if ((!actuando && Ensayos::leerEstado() != Ensayos::Estado::Fijo) || !Referencia::disponible()) return;
  const uint32_t inicioCalculo = micros();
  const Medicion::Lectura l = Medicion::leerLectura();
  const uint32_t ahora = micros();
  const uint32_t instanteReferenciaMs = millis();
  const float referencia = Referencia::evaluar(instanteReferenciaMs);
  const bool anticipado = actuando && anticipacionActiva();
  const float base = anticipado ? calcularAccionBase(instanteReferenciaMs) : 0;
  const bool valida = actuando ? Ensayos::lecturaPidConfiable() : l.valida;
  if (actuando && !valida) {
    controlador.suspenderMedicion();
    return; // Conservar accion e integral; Ensayos resuelve la perdida persistente.
  }
  const bool calculado = controlador.actualizar(referencia, {l.rpm, l.instanteUs, valida}, ahora, base, anticipado);
  if (calculado) {
    tiempoCalculoUs = micros() - inicioCalculo;
    ++calculos;
    if (tiempoCalculoUs > calculoMaximoUs) calculoMaximoUs = tiempoCalculoUs;
  }
  const PID::Resultado &resultado = controlador.leer();
  if (calculado || resultado.estado == PID::Estado::TiempoExcedido) {
    const uint32_t dt = resultado.dtUs;
    if (dt && (!dtMinimoUs || dt < dtMinimoUs)) dtMinimoUs = dt;
    if (dt > dtMaximoUs) dtMaximoUs = dt;
    if (resultado.omitidos > omitidosMaximos) omitidosMaximos = resultado.omitidos;
  }
  if (!actuando) return; // El ensayo fijo conserva su angulo.
  const PID::Resultado &r = controlador.leer();
  if (r.disponible) {
    if (calculado && !Freno::aplicarAccion(r.limitada))
      Ensayos::fallarControl("PID_ACCION_INVALIDA");
    return;
  }
  if (r.estado == PID::Estado::MedicionInvalida) {
    // Mantener la ultima accion: una lectura falsa no debe soltar la zapata.
    // El ensayo decide recuperacion, parada o fallo persistente.
  } else if (r.estado == PID::Estado::TiempoExcedido) {
    Registro::emitirEvento("PID_RETRASO_US", static_cast<int>(r.dtUs), micros());
    Ensayos::fallarControl("PID_FALLO_TIEMPO");
  } else if (r.estado == PID::Estado::ErrorNumerico) {
    Ensayos::fallarControl("PID_ERROR_NUMERICO");
  } else {
    Ensayos::fallarControl("PID_DATOS_INVALIDOS");
  }
}
const char *nombreEstado() {
  switch (controlador.leer().estado) {
    case PID::Estado::Inactivo: return "INACTIVO";
    case PID::Estado::SinConfigurar: return "SIN_CONFIGURAR";
    case PID::Estado::Valido:
      return activas.kp == 0 && activas.ki == 0 && activas.kd == 0
          ? "GANANCIAS_CERO" : (Ensayos::leerEstado() == Ensayos::Estado::Pid ? "CONTROLANDO" : "OBSERVACION");
    case PID::Estado::MedicionInvalida: return "MEDICION_INVALIDA";
    case PID::Estado::EntradaInvalida: return "ENTRADA_INVALIDA";
    case PID::Estado::TiempoExcedido: return "TIEMPO_EXCEDIDO";
    case PID::Estado::ErrorNumerico: return "ERROR_NUMERICO";
  }
  return "DESCONOCIDO";
}
}
