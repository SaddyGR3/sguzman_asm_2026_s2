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
struct Pulso {
  bool armado = false, programado = false, activo = false;
  uint32_t duracionMs = 0, inicioProgramadoMs = 0, inicioUs = 0;
  int aumentoPct = 0, momentoPct = 50;
  float orden = 0, ordenAntesDelPulso = 0;
} pulso;

void cerrarPulso(bool interrumpido) {
  if (!pulso.activo) return;
  pulso.activo = false;
  Registro::emitirEvento(interrumpido ? "PERT_INTERRUMPIDA" : "PERT_FIN",
                        static_cast<int>((micros() - pulso.inicioUs) / 1000U), micros());
}

float accionConPerturbacion(float solicitud, uint32_t ahora) {
  if (pulso.activo && ahora - pulso.inicioUs >= pulso.duracionMs * 1000U)
    cerrarPulso(false);
  if (actuarAntibloqueo() && intervencion.fase() != Antibloqueo::Fase::Seguimiento) {
    if (pulso.programado) Registro::emitirEvento("PERT_OMITIDA", 1, ahora);
    pulso.programado = false;
    cerrarPulso(true);
    return solicitud;
  }
  if (pulso.programado && Ensayos::leerTiempoEnsayoMs() >= pulso.inicioProgramadoMs) {
    pulso.programado = false;
    pulso.ordenAntesDelPulso = solicitud;
    pulso.orden = fminf(1.0f, solicitud + pulso.aumentoPct / 100.0f);
    const int normal = Freno::anguloParaAccion(solicitud);
    const int extra = Freno::anguloParaAccion(pulso.orden);
    if (normal == extra) {
      Registro::emitirEvento("PERT_OMITIDA", 2, ahora);
      return solicitud;
    }
    pulso.activo = true;
    pulso.inicioUs = ahora;
    const uint32_t inicioEnsayoMs = Ensayos::leerTiempoEnsayoMs();
    Registro::emitirEvento("PERT_INICIO", extra, ahora);
    Registro::emitirEvento("PERT_INICIO_ENSAYO_MS", inicioEnsayoMs, ahora);
    Registro::emitirEvento("PERT_ANGULO_BASE", normal, ahora);
  }
  return pulso.activo ? fmaxf(solicitud, pulso.orden) : solicitud;
}
bool observar(const Medicion::Lectura &l, uint32_t ahoraUs, uint32_t ahoraMs, float accionPrevia) {
  if (ajustesAB.modo == 0) return false;
  if (!observacionIniciada) {
    observador.configurar({(ajustesAB.ventana * 1000U), (ajustesAB.tolerancia * 1000U),
        (ajustesAB.confirmacion * 1000U), (ajustesAB.hueco * 1000U),
        static_cast<float>(ajustesAB.exceso), static_cast<float>(ajustesAB.minima)});
    observacionIniciada = true;
    Registro::emitirEvento("AB_OBS_MODO", actuarAntibloqueo() ? 2 : 1, ahoraUs);
    if (actuarAntibloqueo()) {
      Registro::emitirEvento("AB_I_CONGELADA", 1, ahoraUs);
      Registro::emitirEvento("AB_AFLOJE_GRADOS", Configuracion::antibloqueoAflojeGrados, ahoraUs);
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
void intentarLiberacion(float solicitud, uint32_t ahoraUs) {
  if (intervencion.fase() != Antibloqueo::Fase::Seguimiento) return;
  float exceso = 0;
  uint32_t intervaloUs = 0;
  const uint32_t ventanaUs = ajustesAB.ventana * 1000U;
  const uint32_t minimoUs = ventanaUs < Configuracion::antibloqueoRecienteMinUs
      ? ventanaUs : Configuracion::antibloqueoRecienteMinUs;
  if (!observador.excesoReciente(minimoUs, Configuracion::antibloqueoRecienteMaxUs,
                                exceso, intervaloUs)) {
    Registro::emitirEvento("AB_ACTUACION_OMITIDA", 1, ahoraUs);
    return;
  }
  Registro::emitirEvento("AB_EXCESO_RECIENTE_X100", static_cast<int>(exceso * 100), ahoraUs);
  Registro::emitirEvento("AB_INTERVALO_RECIENTE_US", intervaloUs, ahoraUs);
  // El umbral mantiene la misma pendiente que en la ventana larga.
  const float umbral = ajustesAB.exceso * (intervaloUs / static_cast<float>(ventanaUs));
  if (exceso < umbral) {
    Registro::emitirEvento("AB_ACTUACION_OMITIDA", 2, ahoraUs);
    return;
  }
  const int liberado = Configuracion::anguloLiberado;
  const int grados = liberado - Configuracion::anguloMinimoEnsayo;
  const int objetivo = Freno::leerAngulo() + Configuracion::antibloqueoAflojeGrados;
  const int angulo = objetivo < liberado ? objetivo : liberado;
  // El pulso puede imponer más freno aunque el PID ya pida aflojar.
  const bool pulsoVigente = pulso.activo && ahoraUs - pulso.inicioUs < pulso.duracionMs * 1000U;
  const float ordenVigente = pulsoVigente ? fmaxf(solicitud, pulso.orden) : solicitud;
  if (Freno::anguloParaAccion(ordenVigente) >= angulo) {
    Registro::emitirEvento("AB_ACTUACION_OMITIDA", 3, ahoraUs);
    return;
  }
  // Al cortar el pulso, respetar una solicitud del PID que ya afloje más.
  const float accion = fminf(solicitud, (liberado - angulo) / static_cast<float>(grados));
  if (intervencion.iniciar(accion, ahoraUs)) {
    Registro::emitirEvento("AB_I_PAUSA_X1000000", static_cast<int>(controlador.leer().i * 1000000), ahoraUs);
    controlador.suspenderMedicion();
    Registro::emitirEvento("AB_LIBERACION_INICIO", Freno::anguloParaAccion(accion), ahoraUs);
    // La selección de la orden final interrumpe el pulso en esta misma actualización.
  }
}
uint32_t tiempoCalculoUs = 0;
uint32_t periodoActivoUs = Configuracion::periodoPidUs;
uint32_t calculos = 0, dtMinimoUs = 0, dtMaximoUs = 0, calculoMaximoUs = 0, omitidosMaximos = 0;
Ganancias activas{Configuracion::pidKp, Configuracion::pidKi, Configuracion::pidKd};
Ganancias alta{Configuracion::pidKp, Configuracion::pidKi, Configuracion::pidKd};
Ganancias baja{Configuracion::pidKp, Configuracion::pidRegionBajaKi, Configuracion::pidKd};
bool regiones = false, regionSeleccionada = false, regionAlta = true;
int umbralRpm = Configuracion::pidRegionUmbralRpm;
int bandaRpm = Configuracion::pidRegionBandaRpm;
uint32_t ultimaMuestraRegionUs = 0;
bool gananciasUtiles(const Ganancias &g) { return g.kp > 0 || g.ki > 0 || g.kd > 0; }
bool valorGananciaValido(Ganancia tipo, float valor) {
  const float maximo = tipo == Ganancia::Kp ? kpMaximo : tipo == Ganancia::Ki ? kiMaximo : kdMaximo;
  return isfinite(valor) && valor >= 0 && valor <= maximo;
}
void asignarGanancia(Ganancias &g, Ganancia tipo, float valor) {
  if (tipo == Ganancia::Kp) g.kp = valor;
  else if (tipo == Ganancia::Ki) g.ki = valor;
  else g.kd = valor;
}
void informarRegionGanancias(bool esAlta) {
  const Ganancias &g = esAlta ? alta : baja;
  // Los nombres de eventos son constantes para conservar el CSV numerico.
  Registro::emitirEvento(esAlta ? "PID_ALTA_KP_X1000000" : "PID_BAJA_KP_X1000000", static_cast<int>(g.kp * 1000000.0f + 0.5f), micros());
  Registro::emitirEvento(esAlta ? "PID_ALTA_KI_X1000000" : "PID_BAJA_KI_X1000000", static_cast<int>(g.ki * 1000000.0f + 0.5f), micros());
  Registro::emitirEvento(esAlta ? "PID_ALTA_KD_X1000000" : "PID_BAJA_KD_X1000000", static_cast<int>(g.kd * 1000000.0f + 0.5f), micros());
}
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
  if (pulso.armado) Registro::emitirEvento("PERT_MOMENTO_PCT", pulso.momentoPct, t);
  Registro::emitirEvento("PERT_ARMADA", pulso.armado ? 1 : 0, t);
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
void configurarPerturbacion(int duracionMs, int aumentoPct, int momentoPct) {
  if (Ensayos::estaActivo() || (duracionMs != 0 &&
      (duracionMs < 50 || duracionMs > 500 || aumentoPct < 10 || aumentoPct > 50 ||
       momentoPct < 0 || momentoPct > 100))) {
    Registro::emitirEvento("PERT_RECHAZADA", 1, micros());
    return;
  }
  pulso.armado = duracionMs != 0;
  pulso.duracionMs = duracionMs;
  pulso.aumentoPct = aumentoPct;
  pulso.momentoPct = momentoPct;
  const uint32_t t = micros();
  if (pulso.armado) Registro::emitirEvento("PERT_MOMENTO_PCT", pulso.momentoPct, t);
  Registro::emitirEvento("PERT_CONFIGURADA", pulso.armado ? 1 : 0, t);
}

void iniciarPerturbacionPid(uint32_t duracionEnsayoMs) {
  if (!pulso.armado) return;
  pulso.armado = false;
  const uint32_t t = micros();
  Registro::emitirEvento("PERT_ARMADA", 0, t);
  pulso.inicioProgramadoMs = duracionEnsayoMs * pulso.momentoPct / 100U;
  pulso.programado = true;
  Registro::emitirEvento("PERT_INICIO_PROGRAMADO_MS", pulso.inicioProgramadoMs, t);
  Registro::emitirEvento("PERT_DURACION_MS", pulso.duracionMs, t);
  Registro::emitirEvento("PERT_AUMENTO_PCT", pulso.aumentoPct, t);
}

void terminarPerturbacion(bool cancelarArmado) {
  if (cancelarArmado && pulso.armado) {
    pulso.armado = false;
    Registro::emitirEvento("PERT_ARMADA", 0, micros());
  }
  if (pulso.programado) Registro::emitirEvento("PERT_OMITIDA", 4, micros());
  pulso.programado = false;
  cerrarPulso(true);
}

void iniciar() {
  pulso = Pulso{};
  ajustesAB = Antibloqueo::iniciales();
  descartarAntibloqueo();
  activas = {Configuracion::pidKp, Configuracion::pidKi, Configuracion::pidKd};
  alta = activas;
  baja = {Configuracion::pidKp, Configuracion::pidRegionBajaKi, Configuracion::pidKd};
  regiones = false;
  umbralRpm = Configuracion::pidRegionUmbralRpm;
  bandaRpm = Configuracion::pidRegionBandaRpm;
  periodoActivoUs = Configuracion::periodoPidUs;
  configurarControlador(activas);
  reiniciar();
}
Ganancias leerGanancias() { return activas; }
Ganancias leerGananciasRegion(bool esAlta) { return esAlta ? alta : baja; }
bool regionesHabilitadas() { return regiones; }
int leerUmbralRpm() { return umbralRpm; }
int leerBandaRpm() { return bandaRpm; }
void informarRegiones() {
  Registro::emitirEvento("PID_REGION_MODO", regiones ? 1 : 0, micros());
  Registro::emitirEvento("PID_REGION_UMBRAL_RPM", umbralRpm, micros());
  Registro::emitirEvento("PID_REGION_BANDA_RPM", bandaRpm, micros());
  informarRegionGanancias(true);
  informarRegionGanancias(false);
}
bool configurarModoRegiones(bool habilitado) {
  if (Ensayos::estaActivo() || (habilitado && (!gananciasUtiles(alta) || !gananciasUtiles(baja)))) {
    Registro::emitirEvento("PID_REGION_RECHAZADA", 0, micros());
    return false;
  }
  regiones = habilitado;
  reiniciar();
  informarRegiones();
  return true;
}
bool configurarLimitesRegiones(int umbral, int banda) {
  if (Ensayos::estaActivo() || umbral < 200 || umbral > 1200 || banda < 10 || banda > 200 ||
      umbral <= banda || umbral + banda >= static_cast<int>(Configuracion::rpmMaximaMedible)) {
    Registro::emitirEvento("PID_REGION_RECHAZADA", 1, micros());
    return false;
  }
  umbralRpm = umbral;
  bandaRpm = banda;
  informarRegiones();
  return true;
}
bool configurarGananciaRegion(bool esAlta, Ganancia tipo, float valor) {
  if (Ensayos::estaActivo() || !valorGananciaValido(tipo, valor)) {
    Registro::emitirEvento("PID_REGION_RECHAZADA", 2, micros());
    return false;
  }
  Ganancias nuevas = esAlta ? alta : baja;
  asignarGanancia(nuevas, tipo, valor);
  if (regiones && !gananciasUtiles(nuevas)) {
    Registro::emitirEvento("PID_REGION_RECHAZADA", 2, micros());
    return false;
  }
  if (esAlta) alta = nuevas;
  else baja = nuevas;
  reiniciar();
  informarRegionGanancias(esAlta);
  return true;
}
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
  if (Ensayos::estaActivo() || !valorGananciaValido(tipo, valor)) {
    Registro::emitirEvento("PID_GANANCIA_RECHAZADA", static_cast<int>(tipo), micros());
    return false;
  }
  Ganancias nuevas = activas;
  asignarGanancia(nuevas, tipo, valor);
  if (!regiones && !configurarControlador(nuevas)) {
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
      (regiones ? gananciasUtiles(alta) && gananciasUtiles(baja) : gananciasUtiles(activas));
}
void reiniciar() {
  controlador.reiniciar();
  observador.reiniciar();
  intervencion.configurar((ajustesAB.liberacion * 1000U),
      (ajustesAB.aumento / 1000.0f));
  observacionIniciada = false;
  regionSeleccionada = false;
  regionAlta = true;
  ultimaMuestraRegionUs = 0;
  const Ganancias &g = regiones ? alta : activas;
  controlador.cambiarGanancias(g.kp, g.ki, g.kd);
  tiempoCalculoUs = calculos = dtMinimoUs = dtMaximoUs = calculoMaximoUs = omitidosMaximos = 0;
}
bool precargarArranque(float accion) {
  return listoParaActuar() && (regiones ? alta.ki > 0 : activas.ki > 0) && controlador.precargarIntegral(accion);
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
    // La orden parcial ya se aplico al entrar. Ensayos conserva prioridad para cancelar o fallar.
    return;
  }
  if (actuando && !valida) {
    if (pulso.programado && Ensayos::leerTiempoEnsayoMs() >= pulso.inicioProgramadoMs) {
      pulso.programado = false;
      Registro::emitirEvento("PERT_OMITIDA", 5, ahora);
    }
    if (pulso.activo) {
      Freno::aplicarAccion(pulso.ordenAntesDelPulso);
      cerrarPulso(true);
    }
    if (actuarAntibloqueo()) intervencion.pausarRetorno(ahora);
    controlador.suspenderMedicion();
    observar(l, ahora, instanteReferenciaMs, accionPrevia);
    return; // Conservar accion e integral; Ensayos resuelve la perdida persistente.
  }
  const auto faseAB = intervencion.fase();
  const bool integrar = !actuando || !actuarAntibloqueo() ||
      (faseAB != Antibloqueo::Fase::Liberacion && faseAB != Antibloqueo::Fase::Retorno);
  // Aplazar cambios de región mientras el antibloqueo conserva la integral.
  if (actuando && regiones && integrar && valida && isfinite(l.rpm) &&
      (!regionSeleccionada || l.instanteUs != ultimaMuestraRegionUs)) {
    bool nuevaAlta = regionAlta;
    if (!regionSeleccionada) nuevaAlta = l.rpm >= umbralRpm;
    else if (regionAlta && l.rpm <= umbralRpm - bandaRpm) nuevaAlta = false;
    else if (!regionAlta && l.rpm >= umbralRpm + bandaRpm) nuevaAlta = true;
    ultimaMuestraRegionUs = l.instanteUs;
    if (!regionSeleccionada || nuevaAlta != regionAlta) {
      const Ganancias &g = nuevaAlta ? alta : baja;
      if (!controlador.cambiarGanancias(g.kp, g.ki, g.kd)) {
        Ensayos::fallarControl("PID_REGION_ERROR");
        return;
      }
      regionAlta = nuevaAlta;
      regionSeleccionada = true;
      Registro::emitirEvento("PID_REGION_CAMBIO", regionAlta ? 1 : 0, micros());
      Registro::emitirEvento("PID_REGION_RPM_X100", static_cast<int>(l.rpm * 100.0f + 0.5f), micros());
    }
  }
  const bool calculado = controlador.actualizar(referencia, {l.rpm, l.instanteUs, valida},
                                                  ahora, base, anticipado, integrar);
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
      if (deteccion) intentarLiberacion(solicitud, ahora);
      const auto previa = intervencion.fase();
      if (calculado || (deteccion && previa == Antibloqueo::Fase::Liberacion)) {
        const float accion = intervencion.seleccionar(solicitud, ahora);
        if (!Freno::aplicarAccion(accionConPerturbacion(accion, ahora))) {
          Ensayos::fallarControl("AB_ACCION_INVALIDA");
          return;
        }
        const auto fase = intervencion.fase();
        if (previa == Antibloqueo::Fase::Liberacion && fase != previa)
          Registro::emitirEvento("AB_RETORNO_INICIO", Freno::leerAngulo(), ahora);
        if (previa != Antibloqueo::Fase::Finalizada && fase == Antibloqueo::Fase::Finalizada) {
          Registro::emitirEvento("AB_I_RETORNO_X1000000", static_cast<int>(controlador.leer().i * 1000000), ahora);
          Registro::emitirEvento("AB_RETORNO_FIN", 1, ahora);
        }
      }
    } else {
      if (calculado && !Freno::aplicarAccion(accionConPerturbacion(r.limitada, ahora)))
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
      return (regiones ? !gananciasUtiles(alta) || !gananciasUtiles(baja) : !gananciasUtiles(activas))
          ? "GANANCIAS_CERO" : (Ensayos::leerEstado() == Ensayos::Estado::Pid ? "CONTROLANDO" : "OBSERVACION");
    case PID::Estado::MedicionInvalida: return "MEDICION_INVALIDA";
    case PID::Estado::EntradaInvalida: return "ENTRADA_INVALIDA";
    case PID::Estado::TiempoExcedido: return "TIEMPO_EXCEDIDO";
    case PID::Estado::ErrorNumerico: return "ERROR_NUMERICO";
  }
  return "DESCONOCIDO";
}
}
