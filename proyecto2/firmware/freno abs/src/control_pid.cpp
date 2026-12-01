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
}
void iniciar() {
  controlador.configurar({Configuracion::pidKp, Configuracion::pidKi,
      Configuracion::pidKd, Configuracion::pidTauDerivadaS,
      Configuracion::periodoPidUs, Configuracion::intervaloMaximoPidUs});
  tiempoCalculoUs = 0;
}
bool listoParaActuar() {
  return Configuracion::actuacionPIDHabilitada &&
      controlador.leer().estado != PID::Estado::SinConfigurar &&
      (Configuracion::pidKp > 0 || Configuracion::pidKi > 0 || Configuracion::pidKd > 0);
}
void reiniciar() { controlador.reiniciar(); tiempoCalculoUs = 0; }
bool precargarArranque(float accion) {
  return listoParaActuar() && Configuracion::pidKi > 0 && controlador.precargarIntegral(accion);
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
  if (calculado) tiempoCalculoUs = micros() - inicioCalculo;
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
      return Configuracion::pidKp == 0 && Configuracion::pidKi == 0 && Configuracion::pidKd == 0
          ? "GANANCIAS_CERO" : (Ensayos::leerEstado() == Ensayos::Estado::Pid ? "CONTROLANDO" : "OBSERVACION");
    case PID::Estado::MedicionInvalida: return "MEDICION_INVALIDA";
    case PID::Estado::EntradaInvalida: return "ENTRADA_INVALIDA";
    case PID::Estado::TiempoExcedido: return "TIEMPO_EXCEDIDO";
    case PID::Estado::ErrorNumerico: return "ERROR_NUMERICO";
  }
  return "DESCONOCIDO";
}
}
