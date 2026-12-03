#include <Arduino.h>
#include <stdlib.h>
#include <errno.h>
#include <math.h>
#include <string.h>
#include "comandos.h"
#include "ensayos.h"
#include "configuracion.h"
#include "freno.h"
#include "medicion.h"
#include "motor.h"
#include "registro.h"
#include "referencia.h"
#include "control_pid.h"

namespace Comandos {
using namespace Configuracion;
namespace {
char lineaComando[24];
size_t longitudComando = 0;
bool descartandoLinea = false;

bool leerEntero(const char *texto, int &valor) {
  if (*texto == '\0') {
    return false;
  }
  char *final = nullptr;
  const long numero = strtol(texto, &final, 10);
  if (final == texto || *final != '\0' || numero < -32768 || numero > 32767) {
    return false;
  }
  valor = static_cast<int>(numero);
  return true;
}

void procesarComando(const char *comando) {
  // Cancelar y consultar siguen disponibles mientras el ensayo gobierna actuadores.
  if (strcmp(comando, "cancelar") == 0) {
    ControlPID::descartarAntibloqueo();
    Ensayos::cancelar();
    return;
  }
  if (strcmp(comando, "estado") == 0) {
    Ensayos::informarEstado();
    return;
  }
  if (strcmp(comando, "perfil") == 0) {
    Ensayos::informarPerfil();
    return;
  }
  if (strcmp(comando, "perfil_1300") == 0 || strcmp(comando, "perfil_1100") == 0) {
    Ensayos::configurarPerfil(strcmp(comando, "perfil_1100") == 0
        ? PerfilVelocidad::DiscoActual : PerfilVelocidad::RapidoAnterior);
    return;
  }
  if (strcmp(comando, "pert_off") == 0) {
    ControlPID::configurarPerturbacion(0, 0);
    return;
  }
  if (strncmp(comando, "pert", 4) == 0) {
    char *fin;
    const long duracion = strtol(comando + 4, &fin, 10);
    if (fin == comando + 4 || *fin != ',' || duracion < 50 || duracion > 500) {
      Registro::emitirEvento("PERT_RECHAZADA", 1, micros());
      return;
    }
    const char *inicioAumento = fin + 1;
    const long aumento = strtol(inicioAumento, &fin, 10);
    int momento = 50;
    if (fin != inicioAumento && aumento >= 10 && aumento <= 50 &&
        (*fin == '\0' || (*fin == ',' && leerEntero(fin + 1, momento))))
      ControlPID::configurarPerturbacion(static_cast<int>(duracion), static_cast<int>(aumento), momento);
    else Registro::emitirEvento("PERT_RECHAZADA", 1, micros());
    return;
  }
  if (strcmp(comando, "antibloqueo") == 0) { ControlPID::informarAntibloqueo(); return; }
  if (strcmp(comando, "ab_editar") == 0) { ControlPID::editarAntibloqueo(); return; }
  if (strcmp(comando, "ab_aplicar") == 0) { ControlPID::aplicarAntibloqueo(); return; }
  if (strcmp(comando, "ab_descartar") == 0) { ControlPID::descartarAntibloqueo(); return; }
  if (strncmp(comando, "ab_", 3) == 0) {
    char campo[16];
    size_t n = 0;
    while (n < sizeof(campo) - 1 && comando[3+n] >= 'a' && comando[3+n] <= 'z') {
      campo[n] = comando[3+n]; ++n;
    }
    campo[n] = '\0';
    int valor;
    ControlPID::cambiarAntibloqueo(campo, leerEntero(comando+3+n, valor) ? valor : -32768);
    return;
  }
  if (strcmp(comando, "periodo_pid") == 0) {
    ControlPID::informarPeriodo();
    return;
  }
  if (strncmp(comando, "periodo", 7) == 0) {
    int periodo;
    ControlPID::configurarPeriodoMs(leerEntero(comando + 7, periodo) ? periodo : -1);
    return;
  }
  if (strcmp(comando, "ganancias") == 0) {
    ControlPID::informarGanancias();
    return;
  }
  if (strcmp(comando, "regiones") == 0) {
    ControlPID::informarRegiones();
    return;
  }
  if (strcmp(comando, "region_on") == 0 || strcmp(comando, "region_off") == 0) {
    ControlPID::configurarModoRegiones(strcmp(comando, "region_on") == 0);
    return;
  }
  if (strncmp(comando, "region_umbral", 13) == 0 || strncmp(comando, "region_banda", 12) == 0) {
    const bool esUmbral = comando[7] == 'u';
    int valor;
    const char *texto = comando + (esUmbral ? 13 : 12);
    ControlPID::configurarLimitesRegiones(
        esUmbral ? (leerEntero(texto, valor) ? valor : -1) : ControlPID::leerUmbralRpm(),
        esUmbral ? ControlPID::leerBandaRpm() : (leerEntero(texto, valor) ? valor : -1));
    return;
  }
  if (strncmp(comando, "alta_", 5) == 0 || strncmp(comando, "baja_", 5) == 0) {
    const bool alta = comando[0] == 'a';
    const char *texto = comando + 5;
    if (strncmp(texto, "kp", 2) != 0 && strncmp(texto, "ki", 2) != 0 && strncmp(texto, "kd", 2) != 0) {
      Registro::emitirEvento("PID_REGION_RECHAZADA", 2, micros());
      return;
    }
    const ControlPID::Ganancia tipo = texto[1] == 'p' ? ControlPID::Ganancia::Kp :
        texto[1] == 'i' ? ControlPID::Ganancia::Ki : ControlPID::Ganancia::Kd;
    texto += 2;
    char *final = nullptr;
    errno = 0;
    const float valor = strtof(texto, &final);
    const bool valido = final != texto && *final == '\0' && errno != ERANGE;
    ControlPID::configurarGananciaRegion(alta, tipo, valido ? valor : NAN);
    return;
  }
  if (strncmp(comando, "kp", 2) == 0 || strncmp(comando, "ki", 2) == 0 ||
      strncmp(comando, "kd", 2) == 0) {
    const ControlPID::Ganancia tipo = comando[1] == 'p' ? ControlPID::Ganancia::Kp :
        comando[1] == 'i' ? ControlPID::Ganancia::Ki : ControlPID::Ganancia::Kd;
    const char *texto = comando + 2;
    char *final = nullptr;
    errno = 0;
    const float valor = strtof(texto, &final);
    // NAN hace que la misma validacion reporte tambien los errores de sintaxis.
    const bool valido = final != texto && *final == '\0' && errno != ERANGE;
    ControlPID::configurarGanancia(tipo, valido ? valor : NAN);
    return;
  }
  if (strncmp(comando, "curva_", 6) == 0) {
    if (strcmp(comando, "curva_lineal") == 0) Ensayos::configurarReferencia(0);
    else if (strcmp(comando, "curva_exponencial") == 0) Ensayos::configurarReferencia(1);
    else Registro::emitirEvento("REFERENCIA_INVALIDA", 0, micros());
    return;
  }
  if (strcmp(comando, "sensor_on") == 0 || strcmp(comando, "sensor_off") == 0) {
    if (Ensayos::estaActivo() || Motor::estaEncendido()) {
      Registro::emitirEvento("SENSOR_REQUIERE_REPOSO", 0, micros());
    } else {
      Medicion::configurarDiagnostico(strcmp(comando, "sensor_on") == 0);
    }
    return;
  }
  if (Medicion::diagnosticoActivo() &&
      (strcmp(comando, "preparar") == 0 || strcmp(comando, "motor_on") == 0)) {
    Registro::emitirEvento("SENSOR_DIAGNOSTICO_ACTIVO", 0, micros());
    return;
  }
  if (strcmp(comando, "motor_off") == 0 && Ensayos::estaActivo()) {
    Ensayos::cancelar();
    return;
  }
  if (strcmp(comando, "auto_preparar") == 0 || strcmp(comando, "auto_pid") == 0 ||
      strncmp(comando, "auto_fijo", 9) == 0) {
    if (Medicion::diagnosticoActivo()) {
      Registro::emitirEvento("SENSOR_DIAGNOSTICO_ACTIVO", 0, micros());
      return;
    }
    if (strcmp(comando, "auto_preparar") == 0) Ensayos::prepararAutomatico();
    else if (strcmp(comando, "auto_pid") == 0) Ensayos::armarPIDAutomatico();
    else {
      int angulo;
      if (leerEntero(comando + 9, angulo)) Ensayos::armarFijoAutomatico(angulo);
      else Registro::emitirEvento("COMANDO_INVALIDO", 0, micros());
    }
    return;
  }
  if (strncmp(comando, "fijo", 4) == 0) {
    int angulo;
    if (leerEntero(comando + 4, angulo)) {
      Ensayos::iniciarFijo(angulo);
    } else {
      Registro::emitirEvento("COMANDO_INVALIDO", 0, micros());
    }
    return;
  }
  if (strcmp(comando, "pid") == 0) {
    Ensayos::iniciarPID();
    return;
  }
  if (Ensayos::estaActivo() && strcmp(comando, "?") != 0 &&
      strcmp(comando, "v") != 0) {
    Registro::emitirEvento("COMANDO_BLOQUEADO_ENSAYO", 0, micros());
    return;
  }
  if (strcmp(comando, "preparar") == 0) {
    Ensayos::preparar();
    return;
  }
  if (strncmp(comando, "tiempo", 6) == 0) {
    int duracion;
    if (leerEntero(comando + 6, duracion)) {
      Ensayos::configurarDuracion(duracion);
    } else {
      Registro::emitirEvento("COMANDO_INVALIDO", 0, micros());
    }
    return;
  }
  if (strcmp(comando, "r") == 0) {
    Medicion::reiniciar();
    Referencia::reiniciar();
    ControlPID::reiniciar();
    Registro::reiniciar();
  } else if (strcmp(comando, "+") == 0) {
    Freno::fijarAngulo(min(Freno::leerAngulo() + Freno::leerPaso(), anguloMaximo));
  } else if (strcmp(comando, "-") == 0) {
    Freno::fijarAngulo(max(Freno::leerAngulo() - Freno::leerPaso(), anguloMinimo));
  } else if (comando[0] == 'g') {
    int angulo;
    if (leerEntero(comando + 1, angulo)) {
      Freno::fijarAngulo(angulo);
    } else {
      Registro::emitirEvento("COMANDO_INVALIDO", 0, micros());
    }
  } else if (comando[0] == 'p') {
    int paso;
    if (leerEntero(comando + 1, paso) && paso >= 1 && paso <= 10) {
      Freno::fijarPaso(paso);
    } else {
      Registro::emitirEvento("PASO_INVALIDO", 0, micros());
    }
  } else if (strcmp(comando, "m") == 0) {
    // Marca manual aproximada: pulsar al apagar la fuente del motor.
    Registro::emitirEvento("MOTOR_OFF_MANUAL", 1, micros());
  } else if (strcmp(comando, "c") == 0) {
    Registro::emitirEvento("CONTACTO_INICIAL", Freno::leerAngulo(), micros());
  } else if (strcmp(comando, "f") == 0) {
    Registro::emitirEvento("CONTACTO_UTIL", Freno::leerAngulo(), micros());
  } else if (strcmp(comando, "v") == 0) {
    uint32_t pulsos;
    uint32_t rechazados;
    Medicion::leerConteos(pulsos, rechazados);
    Registro::emitirEvento("PULSOS", static_cast<int>(pulsos), micros());
    Registro::emitirEvento("PULSOS_RECHAZADOS", static_cast<int>(rechazados), micros());
  } else if (strcmp(comando, "0") == 0) {
    Freno::iniciarRampa();
  } else if (strcmp(comando, "s") == 0) {
    Freno::detenerRampa();
  } else if (strcmp(comando, "90") == 0) {
    Freno::fijarAngulo(90);
  } else if (strcmp(comando, "motor_on") == 0) {
    Motor::establecerEncendido(true);
  } else if (strcmp(comando, "motor_off") == 0) {
    Motor::establecerEncendido(false);
  } else if (strcmp(comando, "?") == 0) {
    Registro::imprimirAyuda();
  } else if (*comando != '\0') {
    Registro::emitirEvento("COMANDO_INVALIDO", 0, micros());
  }
}
}

void leerComandos() {
  while (Serial.available() > 0) {
    const char recibido = static_cast<char>(Serial.read());
    if (recibido == '\r' || recibido == '\n') {
      if (descartandoLinea) {
        descartandoLinea = false;
        longitudComando = 0;
        continue;
      }
      if (longitudComando > 0) {
        lineaComando[longitudComando] = '\0';
        procesarComando(lineaComando);
        longitudComando = 0;
      }
    } else if (descartandoLinea) {
      continue;
    } else if (longitudComando < sizeof(lineaComando) - 1) {
      lineaComando[longitudComando++] = recibido;
    } else {
      longitudComando = 0;
      descartandoLinea = true;
      Registro::emitirEvento("COMANDO_MUY_LARGO", 0, micros());
    }
  }
}
}
