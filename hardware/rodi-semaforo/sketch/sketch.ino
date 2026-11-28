// Rodi Vision - semaforo del mostrador (parte Arduino del UNO Q).
//
// Pantalla Grove LCD RGB Backlight v4.0 por I2C (SDA/SCL), sin librerias externas:
//   - texto:  controlador LCD en la direccion 0x3E
//   - color:  controlador RGB (PCA9633) en la direccion 0x62 (v4.0; la v5.0 usa 0x30)
// Buzzer Grove (opcional) en el pin 8.
//
// La parte Python (python/main.py) llama a estas funciones por el Bridge.

#include <Arduino_RouterBridge.h>
#include <Wire.h>

const uint8_t LCD_ADDR = 0x3E;
const uint8_t RGB_ADDR = 0x62;
const int PIN_BUZZER = 8;

// Orden de los registros de color (se puede cambiar desde Python con "orden_color").
uint8_t REG_R = 0x04, REG_G = 0x03, REG_B = 0x02;

uint8_t lcdComando(uint8_t c) {
  Wire.beginTransmission(LCD_ADDR);
  Wire.write(0x80);
  Wire.write(c);
  uint8_t err = Wire.endTransmission();
  delay(2);
  return err;
}

void lcdTexto(const String &t) {
  for (unsigned int i = 0; i < t.length() && i < 16; i++) {
    Wire.beginTransmission(LCD_ADDR);
    Wire.write(0x40);
    Wire.write((uint8_t)t[i]);
    Wire.endTransmission();
    delayMicroseconds(100);
  }
}

void rgbRegistro(uint8_t reg, uint8_t valor) {
  Wire.beginTransmission(RGB_ADDR);
  Wire.write(reg);
  Wire.write(valor);
  Wire.endTransmission();
}

void ponerColor(uint8_t r, uint8_t g, uint8_t b) {
  rgbRegistro(REG_R, r);
  rgbRegistro(REG_G, g);
  rgbRegistro(REG_B, b);
}

// Secuencia de arranque del controlador de texto (como la libreria de Seeed: lenta y repetida).
String iniciarTexto() {
  // 0x38 = bus de 8 bits, 2 lineas, 5x8. Por I2C el controlador va en modo 8 bits:
  // con 0x28 (4 bits) interpreta mal todo lo que llega despues y no sale texto.
  delay(60);
  uint8_t e1 = lcdComando(0x38);
  delay(5);
  lcdComando(0x38);
  delay(1);
  lcdComando(0x38);
  lcdComando(0x38);
  lcdComando(0x0C);       // pantalla encendida, sin cursor
  lcdComando(0x01);       // borrar
  delay(3);
  lcdComando(0x06);       // escribir de izquierda a derecha
  return String("lcd_init_err=") + String(e1);
}

void iniciarColor() {
  rgbRegistro(0x00, 0x00);  // MODE1: normal
  rgbRegistro(0x08, 0xAA);  // LEDOUT: los 4 canales por PWM individual
  rgbRegistro(0x01, 0x20);  // MODE2
}

void escribir(const String &linea1, const String &linea2) {
  lcdComando(0x01);
  delay(3);
  lcdComando(0x80);
  lcdTexto(linea1);
  lcdComando(0xC0);
  lcdTexto(linea2);
}

// ---------------------------------------------------------------- Bridge

// Color (0-255) + dos lineas de hasta 16 caracteres + pitido (ms, 0 = sin pitido).
void mostrar(int r, int g, int b, String linea1, String linea2, int pitido_ms) {
  ponerColor(r, g, b);
  escribir(linea1, linea2);
  if (pitido_ms > 0) {
    digitalWrite(PIN_BUZZER, HIGH);
    delay(pitido_ms);
    digitalWrite(PIN_BUZZER, LOW);
  }
}

// Diagnostico: direcciones I2C que responden, p. ej. "3E 62".
String escanear() {
  String s = "";
  for (uint8_t a = 1; a < 127; a++) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) {
      if (a < 16) s += "0";
      s += String(a, HEX) + " ";
    }
  }
  return s.length() ? s : String("ninguna");
}

// Diagnostico: enciende SOLO un registro de color (0x02 a 0x05) y escribe cual es.
void canal(int reg) {
  for (uint8_t r = 0x02; r <= 0x05; r++) rgbRegistro(r, 0);
  rgbRegistro((uint8_t)reg, 255);
  escribir("Prueba de color", String("Registro 0") + String(reg, HEX));
}

// Diagnostico: escribe un registro cualquiera del chip de color.
void rgb_reg(int reg, int valor) {
  rgbRegistro((uint8_t)reg, (uint8_t)valor);
}

// Reinicia el texto y devuelve el resultado.
String reiniciar_texto() {
  return iniciarTexto();
}

// Cambia el orden de los registros de color si el canal verde/azul no coincide.
void orden_color(int r, int g, int b) {
  REG_R = (uint8_t)r;
  REG_G = (uint8_t)g;
  REG_B = (uint8_t)b;
}

void setup() {
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);
  Wire.begin();
  iniciarTexto();
  iniciarColor();
  ponerColor(0, 60, 160);
  escribir("Rodi Vision", "Arrancando...");

  Bridge.begin();
  Bridge.provide("mostrar", mostrar);
  Bridge.provide("escanear", escanear);
  Bridge.provide("canal", canal);
  Bridge.provide("reiniciar_texto", reiniciar_texto);
  Bridge.provide("orden_color", orden_color);
  Bridge.provide("rgb_reg", rgb_reg);
}

void loop() {
}
