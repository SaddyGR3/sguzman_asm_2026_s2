#pragma once
#include <Arduino.h>

namespace Configuracion {
constexpr int pinServo = 18;
constexpr int pinSensor = 34;
constexpr int pinMotor = 25;
// Disco MDF de seis ventanas, espaciadas 60 grados. Cada ventana debe dar una deteccion.
constexpr int marcasPorVuelta = 6;
constexpr int nivelMarcaSensor = LOW;
// Valores provisionales para rechazar transiciones breves. Validar en maqueta.
constexpr uint32_t minimoZonaLibreUs = 100;
constexpr uint32_t minimoMarcaUs = 100;

// Se conserva el rango manual de calibracion del firmware anterior.
// El futuro control automatico usara limites calibrados independientes.
constexpr int anguloMinimo = 0;
constexpr int anguloMaximo = 90;
constexpr int anguloLiberado = 45;
// Rango provisional observado en maqueta. No limita la calibracion manual.
// 45 liberado y 32 limite medido para proteger la esponja de la zapata.
constexpr int anguloMinimoEnsayo = 32;
constexpr int anguloMaximoEnsayo = 45;
constexpr uint32_t duracionEnsayoFijoMs = 10000;
constexpr uint32_t duracionMinimaEnsayoMs = 100;
constexpr uint32_t duracionMaximaEnsayoMs = 30000;
constexpr uint32_t tiempoMaximoPreparacionMs = 60000;
// Con 4 V en la alimentacion del driver, el montaje alcanza 1400 RPM.
// Conservar el perfil de 1200/1100 para repetir las pruebas anteriores.
enum class PerfilVelocidad { DiscoActual, RapidoAnterior };
constexpr PerfilVelocidad perfilVelocidadInicial = PerfilVelocidad::RapidoAnterior;
constexpr float rpmCorteDiscoActual = 1200.0f;
constexpr float rpmInicioDiscoActual = 1100.0f;
constexpr float rpmCorteRapidoAnterior = 1400.0f;
constexpr float rpmInicioRapidoAnterior = 1300.0f;
constexpr uint32_t tiempoMaximoDescensoMs = 15000;
static_assert(rpmCorteDiscoActual > rpmInicioDiscoActual && rpmInicioDiscoActual > 0,
              "Umbrales del disco actual inconsistentes");
static_assert(rpmCorteRapidoAnterior > rpmInicioRapidoAnterior,
              "Umbrales del perfil rapido inconsistentes");
// Antiguedad maxima para iniciar un ensayo.
constexpr uint32_t antiguedadMaximaInicioUs = 250000;
constexpr uint32_t velocidadNormal = 11;
constexpr uint32_t velocidadLenta = 18;
constexpr int puntoDesaceleracion = 20;

// Con seis ventanas, 1800 RPM deja margen sobre las 1400 previstas y rechaza
// pulsos espurios de 3,3 a 5,5 ms que antes podian reiniciar la vuelta medida.
// Se conserva el limite historico de 3000 RPM para una y dos marcas.
constexpr uint32_t rpmMaximaMedible = marcasPorVuelta == 6 ? 1800 : 3000;
static_assert(rpmMaximaMedible > rpmCorteRapidoAnterior,
              "El filtro debe admitir el corte de 1400 RPM");
constexpr uint32_t tiempoMinimoPulsoUs = 60000000ULL /
    (static_cast<uint64_t>(rpmMaximaMedible) * marcasPorVuelta);
constexpr uint32_t tiempoSinPulsoParaCeroUs = 1000000;
constexpr uint32_t intervaloRegistroMs = 100;
// Umbrales provisionales. No representan calibracion fisica final.
constexpr uint32_t antiguedadMinimaUs = 250000;
constexpr uint32_t multiplicadorAntiguedad = 3;
constexpr uint32_t falloMedicionPersistenteMs = 1500;
// Solo FIJO. Una ausencia tras desacelerar puede ser parada o perdida del sensor.
constexpr float rpmPosibleParadaFijo = 400.0f;
constexpr float proporcionPosibleParadaFijo = 0.5f;
constexpr uint32_t muestrasMinimasParadaFijo = 3;
constexpr uint32_t graciaMedicionPreparacionMs = 3000;
constexpr uint32_t capacidadColaPulsos = 32;
// Solo incrementos bruscos de RPM. Una desaceleracion rapida no se rechaza.
constexpr uint32_t factorSaltoNumerador = 18;
constexpr uint32_t factorSaltoDenominador = 10;
constexpr uint32_t confirmacionesSalto = 3;
constexpr uint32_t toleranciaConfirmacionPorcentaje = 20;

// Actuacion fisica habilitada. Ajuste PI exploratorio, pendiente de evaluar.
constexpr bool actuacionPIDHabilitada = true;
// Solo PID: conservar la accion ante ruido y admitir parada con senal perdida al final.
constexpr float saltoMaximoPidRpm = 150.0f;
constexpr float rpmPosibleParadaPid = 350.0f;
constexpr float rpmFinPid = 100.0f;
constexpr uint32_t confirmacionFinPidMs = 300;
constexpr uint32_t tiempoExtraFinPidMs = 2000;
// Kp conservado y Ki aumentado para comparar. D desactivado.
constexpr float pidKp = 0.005f;
constexpr float pidKi = 0.004f;
constexpr float pidKd = 0.0f;
// Punto inicial de prueba para el extra; ajustar con capturas fisicas.
constexpr int pidRegionUmbralRpm = 800;
constexpr int pidRegionBandaRpm = 50;
// Candidato regional ensayado el 2 de diciembre; el modo inicia apagado.
constexpr float pidRegionBajaKi = 0.008f;
// Respaldo lineal de seis segundos si se deshabilita su anticipacion.
constexpr float pidAccionInicial = 0.55f;
// La base lineal usa la pendiente y RPM reales del inicio de cada ensayo.
constexpr bool pidAnticipacionLineal = true;
// Respaldo de seis segundos si se deshabilita la anticipacion exponencial.
constexpr float pidAccionInicialExponencial = 0.70f;
// Sustituye la precarga exponencial fija por una base dependiente de la curva.
constexpr bool pidAnticipacionExponencial = true;
static_assert(pidAccionInicialExponencial >= 0 && pidAccionInicialExponencial <= 1,
              "Precarga exponencial fuera de rango");
constexpr uint32_t pidDuracionPrecargaMs = 6000;
static_assert(pidAccionInicial >= 0 && pidAccionInicial <= 1, "Precarga PID fuera de rango");
constexpr float pidTauDerivadaS = 0.1f;
constexpr uint32_t periodoPidUs = 20000;
constexpr uint32_t intervaloMaximoPidUs = 100000;

// Detector y actuacion separados. Actuacion deshabilitada por defecto hasta disponer de controles y pruebas fisicas.
constexpr bool antibloqueoObservadorHabilitado = true;
constexpr bool antibloqueoActuacionHabilitada = false;
constexpr uint32_t antibloqueoLiberacionUs = 100000;
constexpr int antibloqueoAflojeGrados = 2;
constexpr uint32_t antibloqueoRecienteMinUs = 60000;
constexpr uint32_t antibloqueoRecienteMaxUs = 100000;
constexpr float antibloqueoAumentoPorSegundo = 1.0f;
constexpr uint32_t antibloqueoVentanaUs = 200000;
constexpr uint32_t antibloqueoToleranciaUs = 25000;
constexpr uint32_t antibloqueoConfirmacionUs = 60000;
constexpr uint32_t antibloqueoHuecoMaximoUs = 100000;
constexpr float antibloqueoExcesoRpm = 50.0f;
constexpr float antibloqueoMinimaPreviaRpm = 400.0f;

// Control habilitado para probar el driver con IN1 en GPIO25 e IN2 a GND.
// HIGH enciende y LOW apaga. Comprobar el funcionamiento en la maqueta.
constexpr bool controlMotorHabilitado = true;
constexpr uint8_t nivelMotorEncendido = HIGH;
static_assert(anguloMinimoEnsayo >= anguloMinimo &&
              anguloMaximoEnsayo <= anguloMaximo &&
              anguloMinimoEnsayo <= anguloMaximoEnsayo,
              "Rango de ensayo fuera del rango manual");
static_assert(anguloLiberado == anguloMaximoEnsayo && anguloMinimoEnsayo < anguloLiberado,
              "Rango de accion del freno inconsistente");
static_assert(capacidadColaPulsos >= 2, "Cola de pulsos demasiado pequena");
static_assert(tiempoSinPulsoParaCeroUs >= antiguedadMinimaUs,
              "Antiguedades de medicion inconsistentes");
static_assert(tiempoMinimoPulsoUs >= minimoZonaLibreUs + minimoMarcaUs,
              "Marcas demasiado estrechas para los tiempos minimos del detector");
static_assert(marcasPorVuelta > 0 && marcasPorVuelta <= 64,
              "La ventana admite entre una y 64 marcas por vuelta");
}
