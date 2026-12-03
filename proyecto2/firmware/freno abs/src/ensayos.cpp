#include <Arduino.h>
#include <math.h>
#include "ensayos.h"
#include "configuracion.h"
#include "freno.h"
#include "medicion.h"
#include "motor.h"
#include "registro.h"
#include "referencia.h"
#include "control_pid.h"

namespace Ensayos {
using namespace Configuracion;
namespace {
Estado estado = Estado::Reposo;
PerfilVelocidad perfilVelocidad = perfilVelocidadInicial;
Referencia::Tipo tipoReferencia = Referencia::Tipo::Lineal;
uint32_t inicioPreparacionMs = 0;
uint32_t inicioEnsayoMs = 0;
uint32_t pulsosAlPreparar = 0;
uint32_t duracionMs = duracionEnsayoFijoMs;
uint32_t numeroEnsayo = 0;
bool esperandoRecuperacion = false;
uint32_t inicioInvalidaMs = 0;
uint32_t tiempoEnsayoFinalMs = 0;
float rpmInicialFijo = 0;
uint32_t ultimaMuestraFijoUs = 0, muestrasFijo = 0;
bool bajaVelocidadFijo = false, avisoPosibleParada = false;
bool confirmandoFin = false;
bool confiablePid = false;
float ultimaRpmPid = 0;
uint32_t ultimoRechazoUs = 0;
float ultimaRpmRechazada = NAN;
uint32_t inicioConfirmacionMs = 0;
bool preparacionAutomatica = false, ensayoArmado = false;
Estado modoArmado = Estado::Fijo;
int anguloArmado = anguloLiberado;
uint32_t inicioDescensoMs = 0, muestraAlApagarUs = 0;


void cambiarEstado(Estado nuevo) {
  estado = nuevo;
  informarEstado();
}

void terminar(Estado destino, const char *motivo) {
  const bool eraPID = estado == Estado::Pid;
  if (estado == Estado::Fijo || eraPID) tiempoEnsayoFinalMs = millis() - inicioEnsayoMs;
  esperandoRecuperacion = false;
  confirmandoFin = false;
  preparacionAutomatica = ensayoArmado = false;
  if (destino != Estado::Finalizado) Referencia::reiniciar();
  Motor::establecerEncendido(false);
  // La orden directa tambien detiene cualquier rampa pendiente.
  if (eraPID) Freno::aplicarAccion(0);
  else Freno::fijarAngulo(anguloLiberado);
  ControlPID::terminarPerturbacion(destino != Estado::Finalizado);
  if (eraPID) ControlPID::informarTemporizacion();
  ControlPID::reiniciar();
  Registro::emitirEvento(motivo, static_cast<int>(numeroEnsayo), micros());
  cambiarEstado(destino);
}
}

const char *nombreEstado() {
  switch (estado) {
    case Estado::Reposo: return "REPOSO";
    case Estado::Preparacion: return "PREPARACION";
    case Estado::DescensoLibre: return "DESCENSO_LIBRE";
    case Estado::Fijo: return "FIJO";
    case Estado::Pid: return "PID";
    case Estado::Finalizado: return "FINALIZADO";
    case Estado::Cancelado: return "CANCELADO";
    case Estado::Fallo: return "FALLO";
  }
  return "DESCONOCIDO";
}


Estado leerEstado() { return estado; }
bool lecturaPidConfiable() { return confiablePid; }

bool estaActivo() {
  return estado == Estado::Preparacion || estado == Estado::DescensoLibre ||
         estado == Estado::Fijo || estado == Estado::Pid;
}

void informarEstado() {
  // Texto de diagnostico separado del CSV y de los eventos numericos.
  Serial.print("#ESTADO,");
  Serial.println(nombreEstado());
}

void iniciar() {
  estado = Estado::Reposo;
  perfilVelocidad = perfilVelocidadInicial;
  tipoReferencia = Referencia::Tipo::Lineal;
  duracionMs = duracionEnsayoFijoMs;
  numeroEnsayo = 0;
  preparacionAutomatica = ensayoArmado = false;
  Referencia::reiniciar();
  informarEstado();
}

float leerRpmInicio() {
  return perfilVelocidad == PerfilVelocidad::DiscoActual ? rpmInicioDiscoActual : rpmInicioRapidoAnterior;
}
float leerRpmCorte() {
  return perfilVelocidad == PerfilVelocidad::DiscoActual ? rpmCorteDiscoActual : rpmCorteRapidoAnterior;
}
void informarPerfil() {
  Registro::emitirEvento("PERFIL_INICIO_RPM", static_cast<int>(leerRpmInicio()), micros());
}
void configurarPerfil(PerfilVelocidad perfil) {
  if (estaActivo()) {
    Registro::emitirEvento("PERFIL_CAMBIO_RECHAZADO",
        perfil == PerfilVelocidad::DiscoActual ? 1100 : 1300, micros());
    return;
  }
  perfilVelocidad = perfil;
  informarPerfil();
}

void configurarReferencia(int tipo) {
  if (estaActivo()) {
    Registro::emitirEvento("REFERENCIA_BLOQUEADA_ENSAYO", tipo, micros());
    return;
  }
  if (tipo != 0 && tipo != 1) {
    Registro::emitirEvento("REFERENCIA_INVALIDA", tipo, micros());
    return;
  }
  tipoReferencia = static_cast<Referencia::Tipo>(tipo);
  Registro::emitirEvento("REFERENCIA_TIPO", tipo, micros());
}

void configurarDuracion(int nuevaDuracionMs) {
  if (estaActivo()) {
    Registro::emitirEvento("ENSAYO_OCUPADO", 0, micros());
    return;
  }
  if (nuevaDuracionMs < static_cast<int>(duracionMinimaEnsayoMs) ||
      nuevaDuracionMs > static_cast<int>(duracionMaximaEnsayoMs)) {
    Registro::emitirEvento("DURACION_INVALIDA", nuevaDuracionMs, micros());
    return;
  }
  duracionMs = static_cast<uint32_t>(nuevaDuracionMs);
  Registro::emitirEvento("ENSAYO_DURACION_MS", nuevaDuracionMs, micros());
}

namespace {
void prepararBase(bool automatico) {
  if (estaActivo()) {
    Registro::emitirEvento("ENSAYO_OCUPADO", 0, micros());
    return;
  }
  if (!Motor::estaHabilitado()) {
    Registro::emitirEvento("MOTOR_NO_HABILITADO", 1, micros());
    return;
  }
  Referencia::reiniciar();
  ControlPID::reiniciar();
  Freno::fijarAngulo(anguloLiberado);
  uint32_t rechazados;
  Medicion::leerConteos(pulsosAlPreparar, rechazados);
  if (!Motor::establecerEncendido(true)) {
    terminar(Estado::Fallo, "FALLO_MOTOR");
    return;
  }
  inicioPreparacionMs = millis();
  preparacionAutomatica = automatico;
  ensayoArmado = false;
  if (automatico) {
    Registro::emitirEvento("AUTO_CORTE_OBJETIVO_RPM", static_cast<int>(leerRpmCorte()), micros());
    Registro::emitirEvento("AUTO_INICIO_OBJETIVO_RPM", static_cast<int>(leerRpmInicio()), micros());
  }
  esperandoRecuperacion = false;
  tiempoEnsayoFinalMs = 0;
  cambiarEstado(Estado::Preparacion);
}

}
void preparar() { prepararBase(false); }
void prepararAutomatico() { prepararBase(true); }

namespace {
void iniciarEnsayo(Estado modo, int angulo, bool automatico = false) {
  if ((automatico && estado != Estado::DescensoLibre) ||
      (!automatico && estado != Estado::Preparacion)) {
    Registro::emitirEvento("REQUIERE_PREPARAR", 0, micros());
    return;
  }
  if (preparacionAutomatica && !automatico) {
    Registro::emitirEvento("AUTO_REQUIERE_ARMAR", 0, micros());
    return;
  }
  if (!automatico && millis() - inicioPreparacionMs >= tiempoMaximoPreparacionMs) {
    terminar(Estado::Fallo, "FALLO_TIEMPO_PREPARACION");
    return;
  }
  if (angulo < anguloMinimoEnsayo || angulo > anguloMaximoEnsayo) {
    Registro::emitirEvento("ANGULO_ENSAYO_INVALIDO", angulo, micros());
    return;
  }
  const Medicion::Lectura lectura = Medicion::leerLectura();
  if (!lectura.valida || !isfinite(lectura.rpm) || lectura.rpm <= 0.0f ||
      lectura.antiguedadUs > antiguedadMaximaInicioUs ||
      lectura.pulsosAceptados - pulsosAlPreparar < 2) {
    // Se puede reintentar mientras no venza el tiempo de preparacion.
    Registro::emitirEvento("MEDICION_INICIO_INVALIDA", 0, micros());
    return;
  }
  if (Motor::estaEncendido() && !Motor::establecerEncendido(false)) {
    terminar(Estado::Fallo, "FALLO_MOTOR");
    return;
  }
  ensayoArmado = false;
  preparacionAutomatica = false;
  ++numeroEnsayo;
  inicioEnsayoMs = millis();
  rpmInicialFijo = lectura.rpm;
  ultimaRpmPid = lectura.rpm;
  confiablePid = true;
  ultimaRpmRechazada = NAN;
  ultimoRechazoUs = 0;
  ultimaMuestraFijoUs = lectura.instanteUs;
  muestrasFijo = 0;
  bajaVelocidadFijo = avisoPosibleParada = false;
  ControlPID::reiniciar();
  if (!Referencia::iniciar(tipoReferencia, lectura.rpm, duracionMs, inicioEnsayoMs)) {
    terminar(Estado::Fallo, "FALLO_REFERENCIA");
    return;
  }
  esperandoRecuperacion = false;
  tiempoEnsayoFinalMs = 0;
  float accionInicial = 0;
  const bool anticipado = modo == Estado::Pid && ControlPID::anticipacionActiva();
  if (anticipado) accionInicial = ControlPID::calcularAccionBase(millis());
  else if (modo == Estado::Pid && duracionMs == pidDuracionPrecargaMs) {
    const float precarga = tipoReferencia == Referencia::Tipo::Lineal
        ? pidAccionInicial : pidAccionInicialExponencial;
    if (ControlPID::precargarArranque(precarga)) accionInicial = precarga;
  }
  if (modo == Estado::Pid) {
    Registro::emitirEvento("PID_PRECARGA_X1000000", static_cast<int>((anticipado ? 0 : accionInicial) * 1000000.0f + 0.5f), micros());
    Registro::emitirEvento("PID_ANTICIPACION", anticipado ? 1 : 0, micros());
    Registro::emitirEvento("PID_MODELO_ANTICIPACION", anticipado ? 1 : 0, micros());
    Registro::emitirEvento("PID_BASE_INICIAL_X1000000", static_cast<int>(accionInicial * 1000000.0f + 0.5f), micros());
    ControlPID::informarGanancias();
    ControlPID::informarRegiones();
    ControlPID::informarPeriodo();
    ControlPID::informarAntibloqueo();
    Registro::emitirEvento("PID_ANGULO_MINIMO", anguloMinimoEnsayo, micros());
    Registro::emitirEvento("PID_ANGULO_LIBERADO", anguloLiberado, micros());
  }
  Registro::emitirEvento("REFERENCIA_TIPO", static_cast<int>(tipoReferencia), micros());
  Registro::emitirEvento("REFERENCIA_FORMA_X1000", tipoReferencia == Referencia::Tipo::Exponencial
      ? static_cast<int>(Referencia::formaExponencial * 1000) : 0, micros());
  Registro::emitirEvento("MARCAS_POR_VUELTA", marcasPorVuelta, micros());
  Registro::emitirEvento("MEDICION_INTERVALOS", marcasPorVuelta, micros());
  Registro::emitirEvento("MEDICION_VUELTA_COMPLETA", 1, micros());
  Registro::emitirEvento(modo == Estado::Pid ? "ENSAYO_PID_INICIO" : "ENSAYO_FIJO_INICIO", static_cast<int>(numeroEnsayo), micros());
  Registro::emitirEvento("ENSAYO_DURACION_MS", static_cast<int>(duracionMs), micros());
  Registro::emitirEvento("RPM_INICIAL_X100", static_cast<int>(lectura.rpm * 100.0f + 0.5f), micros());
  Registro::emitirEvento(tipoReferencia == Referencia::Tipo::Lineal
      ? "REFERENCIA_LINEAL_MS" : "REFERENCIA_EXPONENCIAL_MS", static_cast<int>(duracionMs), micros());
  Freno::fijarAngulo(angulo);
  if (modo == Estado::Pid) Freno::aplicarAccion(accionInicial);
  confirmandoFin = false;
  cambiarEstado(modo);
  if (modo == Estado::Pid) ControlPID::iniciarPerturbacionPid(duracionMs);
}

}

namespace {
void armarAutomatico(Estado modo, int angulo) {
  if (angulo < anguloMinimoEnsayo || angulo > anguloMaximoEnsayo) {
    Registro::emitirEvento("ANGULO_ENSAYO_INVALIDO", angulo, micros());
    return;
  }
  if (!estaActivo()) prepararAutomatico();
  if (!preparacionAutomatica || ensayoArmado ||
      (estado != Estado::Preparacion && estado != Estado::DescensoLibre)) {
    Registro::emitirEvento("ENSAYO_OCUPADO", 0, micros());
    return;
  }
  if (estado == Estado::DescensoLibre) {
    const Medicion::Lectura l = Medicion::leerLectura();
    if (!l.valida || l.rpm <= leerRpmInicio()) {
      Registro::emitirEvento("AUTO_ORDEN_TARDIA", 0, micros());
      return;
    }
  }
  modoArmado = modo;
  anguloArmado = angulo;
  ensayoArmado = true;
  Registro::emitirEvento(modo == Estado::Pid ? "AUTO_PID_ARMADO" : "AUTO_FIJO_ARMADO", angulo, micros());
}
}
void armarFijoAutomatico(int angulo) { armarAutomatico(Estado::Fijo, angulo); }
void armarPIDAutomatico() {
  if (!actuacionPIDHabilitada) {
    Registro::emitirEvento("PID_ACTUACION_DESHABILITADA", 0, micros());
    return;
  }
  if (!ControlPID::listoParaActuar()) {
    Registro::emitirEvento("PID_GANANCIAS_NO_CONFIGURADAS", 0, micros());
    return;
  }
  armarAutomatico(Estado::Pid, anguloLiberado);
}

void iniciarFijo(int angulo) { iniciarEnsayo(Estado::Fijo, angulo); }

void iniciarPID() {
  if (!actuacionPIDHabilitada) {
    Registro::emitirEvento("PID_ACTUACION_DESHABILITADA", 0, micros());
    return;
  }
  if (!ControlPID::listoParaActuar()) {
    Registro::emitirEvento("PID_GANANCIAS_NO_CONFIGURADAS", 0, micros());
    return;
  }
  iniciarEnsayo(Estado::Pid, anguloLiberado);
}

void fallarControl(const char *motivo) {
  if (estado == Estado::Pid) terminar(Estado::Fallo, motivo);
}

void cancelar() {
  // Disponible tambien desde reposo o un estado terminal y en modo manual.
  terminar(Estado::Cancelado, "ENSAYO_CANCELADO");
}

uint32_t leerTiempoEnsayoMs() {
  return (estado == Estado::Fijo || estado == Estado::Pid) ? millis() - inicioEnsayoMs : tiempoEnsayoFinalMs;
}

void actualizar() {
  const uint32_t ahora = millis();
  if (estaActivo()) {
    const Medicion::Lectura l = Medicion::leerLectura();
    if (estado == Estado::Pid) {
      const float rpm = l.valida ? l.rpm : l.rpmCruda;
      const bool salto = isfinite(rpm) && rpm > ultimaRpmPid + saltoMaximoPidRpm;
      confiablePid = l.valida && isfinite(l.rpm) && l.rpm >= 0 && !salto;
      if (salto && (l.instanteUs != ultimoRechazoUs || rpm != ultimaRpmRechazada)) {
        // Valor del evento en RPM; un evento por muestra, sin inundar cada loop.
        Registro::emitirEvento("PID_LECTURA_RECHAZADA_RPM", static_cast<int>(rpm), micros());
        ultimoRechazoUs = l.instanteUs;
        ultimaRpmRechazada = rpm;
      }
      if (confiablePid) ultimaRpmPid = l.rpm;
    }
    if (estado == Estado::Fijo && l.valida && l.instanteUs != ultimaMuestraFijoUs) {
      ultimaMuestraFijoUs = l.instanteUs;
      ++muestrasFijo;
      bajaVelocidadFijo = muestrasFijo >= muestrasMinimasParadaFijo &&
          l.rpm <= rpmPosibleParadaFijo && l.rpm <= rpmInicialFijo * proporcionPosibleParadaFijo;
      if (avisoPosibleParada)
        Registro::emitirEvento("FIJO_SENAL_RECUPERADA", static_cast<int>(numeroEnsayo), micros());
      avisoPosibleParada = false;
    }
    if (l.estado == Medicion::Estado::Sospechosa || l.estado == Medicion::Estado::Desbordamiento ||
        l.estado == Medicion::Estado::UnaMarca)
      bajaVelocidadFijo = false;
    const bool posibleParada = estado == Estado::Fijo && !Motor::estaEncendido() &&
        bajaVelocidadFijo && l.estado == Medicion::Estado::SinSenal;
    if (posibleParada && !avisoPosibleParada) {
      Registro::emitirEvento("FIJO_POSIBLE_PARADA_SIN_PULSOS", static_cast<int>(numeroEnsayo), micros());
      avisoPosibleParada = true;
    }
    // Conserva la duracion de FIJO y sus NaN. No confirma parada ni autoriza al PID.
    const bool gracia = posibleParada || (estado == Estado::Preparacion &&
                        ahora - inicioPreparacionMs < graciaMedicionPreparacionMs);
    const bool confiable = estado == Estado::Pid ? confiablePid : l.valida;
    if (confiable || gracia) esperandoRecuperacion = false;
    else if (!esperandoRecuperacion) {
      esperandoRecuperacion = true;
      inicioInvalidaMs = ahora;
    } else if (ahora - inicioInvalidaMs >= falloMedicionPersistenteMs) {
      // Parada inferida por referencia y perdida persistente, no una RPM cero medida.
      const bool paradaPid = estado == Estado::Pid && !Motor::estaEncendido() &&
          (ahora - inicioEnsayoMs >= duracionMs ||
           Referencia::evaluar(ahora) <= rpmPosibleParadaPid);
      terminar(paradaPid ? Estado::Finalizado : Estado::Fallo,
               paradaPid ? "ENSAYO_PID_FIN_PARADA" : "FALLO_MEDICION");
      return;
    }
  }
  if (preparacionAutomatica &&
      (estado == Estado::Preparacion || estado == Estado::DescensoLibre)) {
    if (estado == Estado::Preparacion && ahora - inicioPreparacionMs >= tiempoMaximoPreparacionMs) {
      terminar(Estado::Fallo, "FALLO_TIEMPO_PREPARACION");
      return;
    }
    if (estado == Estado::DescensoLibre && ahora - inicioDescensoMs >= tiempoMaximoDescensoMs) {
      terminar(Estado::Fallo, "FALLO_TIEMPO_DESCENSO");
      return;
    }
    const Medicion::Lectura l = Medicion::leerLectura();
    const bool reciente = l.valida && isfinite(l.rpm) &&
        l.antiguedadUs <= antiguedadMaximaInicioUs &&
        l.pulsosAceptados - pulsosAlPreparar >= 2;
    if (estado == Estado::Preparacion && reciente && l.rpm >= leerRpmCorte()) {
      if (!Motor::establecerEncendido(false)) {
        terminar(Estado::Fallo, "FALLO_MOTOR");
        return;
      }
      inicioDescensoMs = ahora;
      muestraAlApagarUs = l.instanteUs;
      Registro::emitirEvento("AUTO_MOTOR_OFF_RPM_X100", static_cast<int>(l.rpm * 100 + 0.5f), micros());
      cambiarEstado(Estado::DescensoLibre);
    } else if (estado == Estado::DescensoLibre && reciente &&
               l.instanteUs != muestraAlApagarUs && l.rpm <= leerRpmInicio()) {
      if (!ensayoArmado) {
        terminar(Estado::Fallo, "AUTO_SIN_ENSAYO_ARMADO");
        return;
      }
      Registro::emitirEvento("AUTO_INICIO_RPM_X100", static_cast<int>(l.rpm * 100 + 0.5f), micros());
      iniciarEnsayo(modoArmado, anguloArmado, true);
      return;
    }
  }
  if (estado == Estado::DescensoLibre && ahora - inicioDescensoMs >= tiempoMaximoDescensoMs) {
    terminar(Estado::Fallo, "FALLO_TIEMPO_DESCENSO");
  } else if (estado == Estado::Preparacion &&
      ahora - inicioPreparacionMs >= tiempoMaximoPreparacionMs) {
    terminar(Estado::Fallo, "FALLO_TIEMPO_PREPARACION");
  } else if (estado == Estado::Fijo && ahora - inicioEnsayoMs >= duracionMs) {
    // Es un final por tiempo. No certifica que el disco este detenido.
    terminar(Estado::Finalizado, avisoPosibleParada ?
        "ENSAYO_FIN_DURACION_SIN_SENAL" : "ENSAYO_FIN_DURACION");
  } else if (estado == Estado::Pid && ahora - inicioEnsayoMs >= duracionMs) {
    const Medicion::Lectura l = Medicion::leerLectura();
    if (confiablePid && l.rpm <= rpmFinPid) {
      if (!confirmandoFin) { confirmandoFin = true; inicioConfirmacionMs = ahora; }
      else if (ahora - inicioConfirmacionMs >= confirmacionFinPidMs) {
        terminar(Estado::Finalizado, "ENSAYO_PID_FIN_BAJA_RPM");
        return;
      }
    } else confirmandoFin = false;
    if (ahora - inicioEnsayoMs - duracionMs >= tiempoExtraFinPidMs)
      terminar(confiablePid ? Estado::Fallo : Estado::Finalizado,
               confiablePid ? "PID_FIN_NO_CONFIRMADO" : "ENSAYO_PID_FIN_PARADA");
  }
}
}
