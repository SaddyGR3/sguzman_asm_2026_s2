#pragma once
#include "pid.h"
namespace ControlPID {
enum class Ganancia { Kp, Ki, Kd };
struct Ganancias { float kp, ki, kd; };
constexpr float kpMaximo = 0.1f;
constexpr float kiMaximo = 0.1f;
constexpr float kdMaximo = 0.01f;
void iniciar();
Ganancias leerGanancias();
bool configurarGanancia(Ganancia tipo, float valor);
void informarGanancias();
uint32_t leerPeriodoUs();
bool configurarPeriodoMs(int periodoMs);
void informarPeriodo();
void informarTemporizacion();
void informarAntibloqueo();
bool editarAntibloqueo();
bool cambiarAntibloqueo(const char *campo, int valor);
bool aplicarAntibloqueo();
void descartarAntibloqueo();
bool listoParaActuar();
void reiniciar();
bool precargarArranque(float accion);
bool anticipacionActiva();
float calcularAccionBase(uint32_t ahoraMs);
void actualizar();
const PID::Resultado &leer();
const char *nombreEstado();
uint32_t leerTiempoCalculoUs();
}
