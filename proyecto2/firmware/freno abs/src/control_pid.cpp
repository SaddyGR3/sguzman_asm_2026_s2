#include <Arduino.h>
#include "control_pid.h"
#include "configuracion.h"
#include "ensayos.h"
#include "medicion.h"
#include "referencia.h"
#include "freno.h"
#include "registro.h"
#include "anticipacion.h"
#include "antibloqueo_observador.h"
#include "antibloqueo_intervencion.h"
#include "ajustes_antibloqueo.h"
#include <string.h>
#include "motor.h"
#include <math.h>

namespace ControlPID {
namespace {
PID::Controlador controlador;
Antibloqueo::Observador observador;
Antibloqueo::Intervencion intervencion;
Antibloqueo::Ajustes ajustesAB = Antibloqueo::iniciales(), borradorAB = ajustesAB;
bool editandoAB = false, borradorABValido = false;
bool actuarAntibloqueo() { return ajustesAB.modo == 2; }
bool observacionIniciada = false;
bool integralEnLimite = false;
bool observar(const Medicion::Lectura &l, uint32_t ahoraUs, uint32_t ahoraMs, float accionPrevia) {
  if (ajustesAB.modo == 0) return false;
  if (!observacionIniciada) {
    observador.configurar({(ajustesAB.ventana * 1000U), (ajustesAB.tolerancia * 1000U),
        (ajustesAB.confirmacion * 1000U), (ajustesAB.hueco * 1000U),
        static_cast<float>(ajustesAB.exceso), static_cast<float>(ajustesAB.minima)});
    observacionIniciada = true;
    Registro::emitirEvento("AB_OBS_MODO", actuarAntibloqueo() ? 2 : 1, ahoraUs);
    if (actuarAntibloqueo()) {
      Registro::emitirEvento("AB_SEGUIMIENTO_I", 1, ahoraUs);
      Registro::emitirEvento("AB_LIBERACION_US", (ajustesAB.liberacion * 1000U), ahoraUs);
      Registro::emitirEvento("AB_AUMENTO_X1000", static_cast<int>((ajustesAB.aumento / 1000.0f) * 1000), ahoraUs);
    }
    Registro::emitirEvento("AB_OBS_VENTANA_US", (ajustesAB.ventana * 1000U), ahoraUs);
    Registro::emitirEvento("AB_OBS_TOLERANCIA_US", (ajustesAB.tolerancia * 1000U), ahoraUs);
    Registro::emitirEvento("AB_OBS_HUECO_MAX_US", (ajustesAB.hueco * 1000U), ahoraUs);
    Registro::emitirEvento("AB_OBS_CONFIRMACION_US", (ajustesAB.confirmacion * 1000U), ahoraUs);
    Registro::emitirEvento("AB_OBS_UMBRAL_X100", static_cast<int>((ajustesAB.exceso) * 100), ahoraUs);
    Registro::emitirEvento("AB_OBS_MIN_PREVIA_X100", static_cast<int>((ajustesAB.minima) * 100), ahoraUs);
  }
  const uint32_t edad = ahoraUs - l.instanteUs;
  const bool valida = Ensayos::lecturaPidConfiable() && l.estado == Medicion::Estado::Reciente &&
      edad <= (ajustesAB.hueco * 1000U) &&
      (static_cast<uint64_t>(Ensayos::leerTiempoEnsayoMs()) * 1000 >= edad);
  const float referencia = valida ? Referencia::evaluar(ahoraMs - edad / 1000) : NAN;
  const auto cambio = observador.actualizar({l.instanteUs, l.rpm, referencia}, valida,
      !Motor::estaEncendido() && isfinite(accionPrevia) && accionPrevia > 0);
  const auto &e = observador.leer();
  if (cambio == Antibloqueo::Cambio::Candidato)
    Registro::emitirEvento("AB_OBS_CANDIDATO", static_cast<int>(e.exceso * 100), ahoraUs);
  else if (cambio == Antibloqueo::Cambio::Descartado)
    Registro::emitirEvento("AB_OBS_DESCARTE", static_cast<int>(e.motivo), ahoraUs);
  else if (cambio == Antibloqueo::Cambio::FinEpisodio)
    Registro::emitirEvento("AB_OBS_FIN_EPISODIO", static_cast<int>(e.motivo), ahoraUs);
  else if (cambio == Antibloqueo::Cambio::Deteccion) {
    Registro::emitirEvento("AB_OBS_DETECCION", static_cast<int>(e.exceso * 100), ahoraUs);
    Registro::emitirEvento("AB_OBS_PREVIA_X100", static_cast<int>(e.rpmPrevia * 100), ahoraUs);
    Registro::emitirEvento("AB_OBS_ACTUAL_X100", static_cast<int>(e.rpmActual * 100), ahoraUs);
    Registro::emitirEvento("AB_OBS_REF_PREVIA_X100", static_cast<int>(e.referenciaPrevia * 100), ahoraUs);
    Registro::emitirEvento("AB_OBS_REF_ACTUAL_X100", static_cast<int>(e.referenciaActual * 100), ahoraUs);
    Registro::emitirEvento("AB_OBS_INTERVALO_US", e.intervaloUs, ahoraUs);
    Registro::emitirEvento("AB_OBS_EDAD_US", edad, ahoraUs);
    Registro::emitirEvento("AB_OBS_CONFIRMADO_US", e.confirmadoUs, ahoraUs);
    Registro::emitirEvento("AB_OBS_ACCION_PREVIA_X1000", static_cast<int>(accionPrevia * 1000), ahoraUs);
  }
  return cambio == Antibloqueo::Cambio::Deteccion;
}
float seleccionarAccion(bool deteccion, float solicitud, uint32_t ahoraUs) {
  const auto previa = intervencion.fase();
  const float accion = intervencion.seleccionar(deteccion, solicitud, ahoraUs, false);
  const auto fase = intervencion.fase();
  if (previa != fase) {
    if (fase == Antibloqueo::Fase::Liberacion) {
      Registro::emitirEvento("AB_I_PAUSA_X1000000", static_cast<int>(controlador.leer().i * 1000000), ahoraUs);
      controlador.suspenderMedicion(); // Preserva I, reinicia tiempos y memoria derivativa.
      Registro::emitirEvento("AB_LIBERACION_INICIO", 0, ahoraUs);
    } else {
      if (previa == Antibloqueo::Fase::Liberacion)
        Registro::emitirEvento("AB_RETORNO_INICIO", 0, ahoraUs);
    }
  }
  return accion;
}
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
void informarAntibloqueo() {
  const uint32_t t = micros();
  Registro::emitirEvento("AB_CFG_INICIO", 1, t);
  const int valores[] = {ajustesAB.modo, ajustesAB.ventana, ajustesAB.tolerancia,
      ajustesAB.confirmacion, ajustesAB.hueco, ajustesAB.exceso, ajustesAB.minima,
      ajustesAB.liberacion, ajustesAB.aumento};
  const char *eventos[] = {"AB_CFG_MODO", "AB_CFG_VENTANA", "AB_CFG_TOLERANCIA",
      "AB_CFG_CONFIRMACION", "AB_CFG_HUECO", "AB_CFG_EXCESO", "AB_CFG_MINIMA",
      "AB_CFG_LIBERACION", "AB_CFG_AUMENTO"};
  for (int i = 0; i < 9; ++i) Registro::emitirEvento(eventos[i], valores[i], t);
  Registro::emitirEvento("AB_CFG_FIN", 1, t);
}
void descartarAntibloqueo() { editandoAB = borradorABValido = false; }
bool editarAntibloqueo() {
  descartarAntibloqueo();
  if (Ensayos::estaActivo()) {
    Registro::emitirEvento("AB_CFG_RECHAZADA", 1, micros());
    return false;
  }
  borradorAB = ajustesAB;
  editandoAB = borradorABValido = true;
  return true;
}
bool cambiarAntibloqueo(const char *campo, int valor) {
  if (!editandoAB || Ensayos::estaActivo()) {
    borradorABValido = false;
    Registro::emitirEvento("AB_CFG_RECHAZADA", 2, micros());
    return false;
  }
  int *destinos[] = {&borradorAB.modo, &borradorAB.ventana, &borradorAB.tolerancia,
      &borradorAB.confirmacion, &borradorAB.hueco, &borradorAB.exceso, &borradorAB.minima,
      &borradorAB.liberacion, &borradorAB.aumento};
  const char *nombres[] = {"modo", "ventana", "tolerancia", "confirmacion", "hueco",
      "exceso", "minima", "liberacion", "aumento"};
  for (int i = 0; i < 9; ++i) if (strcmp(campo, nombres[i]) == 0) {
    *destinos[i] = valor;
    return true;
  }
  borradorABValido = false;
  Registro::emitirEvento("AB_CFG_RECHAZADA", 3, micros());
  return false;
}
bool aplicarAntibloqueo() {
  if (!editandoAB || !borradorABValido || Ensayos::estaActivo() || !Antibloqueo::validos(borradorAB)) {
    descartarAntibloqueo();
    Registro::emitirEvento("AB_CFG_RECHAZADA", 4, micros());
    return false;
  }
  ajustesAB = borradorAB;
  descartarAntibloqueo();
  reiniciar();
  informarAntibloqueo();
  return true;
}
void iniciar() {
  ajustesAB = Antibloqueo::iniciales();
  descartarAntibloqueo();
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
  observador.reiniciar();
  intervencion.configurar((ajustesAB.liberacion * 1000U),
      (ajustesAB.aumento / 1000.0f));
  observacionIniciada = false;
  integralEnLimite = false;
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
  const float accionPrevia = actuando ? Freno::leerAccionAplicada() : NAN;
  const bool valida = actuando ? Ensayos::lecturaPidConfiable() : l.valida;
  if (actuando && actuarAntibloqueo() && intervencion.mantenerLiberacion(ahora)) {
    observar(l, ahora, instanteReferenciaMs, accionPrevia);
    // La orden cero ya se aplico al entrar. Ensayos conserva prioridad para cancelar o fallar.
    return;
  }
  if (actuando && !valida) {
    if (actuarAntibloqueo()) intervencion.pausarRetorno(ahora);
    controlador.suspenderMedicion();
    observar(l, ahora, instanteReferenciaMs, accionPrevia);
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
    if (actuarAntibloqueo()) {
      // Copiar antes de observar. Al intervenir se suspende el resultado del PID.
      const float solicitud = r.limitada;
      const bool deteccion = observar(l, ahora, instanteReferenciaMs, accionPrevia);
      if (calculado || deteccion) {
        const auto fasePrevia = intervencion.fase();
        const float accion = seleccionarAccion(deteccion, solicitud, ahora);
        if (!Freno::aplicarAccion(accion)) {
          Ensayos::fallarControl("AB_ACCION_INVALIDA");
          return;
        }
        if (intervencion.fase() == Antibloqueo::Fase::Retorno) {
          // Seguir la orden cuantizada enviada al servo, no una posicion fisica medida.
          const float aplicada = Freno::leerAccionAplicada();
          if (!controlador.seguirAccion(aplicada)) {
            Ensayos::fallarControl("AB_SEGUIMIENTO_FALLO");
            return;
          }
          const float residuo = controlador.leer().limitada - aplicada;
          const bool enLimite = fabsf(residuo) > 1e-6f;
          const bool fin = intervencion.finalizarRetorno(!enLimite);
          if (fasePrevia == Antibloqueo::Fase::Liberacion || fin || enLimite != integralEnLimite) {
            Registro::emitirEvento("AB_I_SEGUIMIENTO_X1000000", static_cast<int>(controlador.leer().i * 1000000), ahora);
            Registro::emitirEvento("AB_I_LIMITE", enLimite ? 1 : 0, ahora);
            Registro::emitirEvento("AB_RETORNO_RESIDUO_X1000000", static_cast<int>(residuo * 1000000), ahora);
          }
          integralEnLimite = enLimite;
          if (fin) Registro::emitirEvento("AB_RETORNO_FIN", 1, ahora);
        }
      }
    } else {
      if (calculado && !Freno::aplicarAccion(r.limitada))
        Ensayos::fallarControl("PID_ACCION_INVALIDA");
      if (Ensayos::leerEstado() == Ensayos::Estado::Pid) observar(l, ahora, instanteReferenciaMs, accionPrevia);
    }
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
  if (actuarAntibloqueo() && Ensayos::leerEstado() == Ensayos::Estado::Pid &&
      intervencion.fase() == Antibloqueo::Fase::Liberacion) return "AB_LIBERACION";
  if (actuarAntibloqueo() && Ensayos::leerEstado() == Ensayos::Estado::Pid &&
      intervencion.fase() == Antibloqueo::Fase::Retorno) return "AB_RETORNO";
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
