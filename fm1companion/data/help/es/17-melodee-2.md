# Melodee 2 (beta)

**Melodee 2.0.0-beta.1** es una beta del autor de Melodee que **cambia cómo se guardan los datos**: cada sintetizador es
un módulo, DRUM pasó a ser sintetizadores de kit y un SAMPLER de 16 pads, y 2.0 no lee en absoluto los datos de
Melodee 1.x. Solo el **instalador web** propio de Melodee (Advanced installs › Pre-release, en Chrome o Edge) convierte
los proyectos y sonidos de un FM-1 con 1.x durante la actualización, y antes guarda una copia 1.x en tu ordenador.
Conserva ese archivo: es tu camino de vuelta.

## Qué hace la aplicación con Melodee 2

* **Lo reconoce** y siempre indica «Melodee 2 beta, solo lectura».
* **Copias de seguridad: solo lectura.** [Copias de seguridad](app://page/backups) › «Hacer copia ahora» funciona como antes (el
  protocolo solo lee). El archivo se marca como copia de Melodee 2 y tiene 65 partes, incluidos los kits grabados del
  SAMPLER.
* **Sin restauración.** La aplicación no restaura ninguna copia en Melodee 2, ni ninguna copia de Melodee 2 en otro
  firmware: Melodee 1.x no puede leer los datos de 2.0, 2.0 no lee los de 1.x, y restaurar en 2.0 no se ha probado con
  esta aplicación. El editor propio de Melodee 2 puede restaurar sus archivos.
* **Sin Estudio.** El gemelo del Estudio es Melodee 1.6. No trae nada de un FM-1 con Melodee 2, no abre sus copias y
  nunca escribe en él.
* **Sin escrituras desde las páginas de la aplicación** (patrones, sonidos, presets). MIDI funciona como siempre.
* **El editor.** La página [Editor](app://page/editor) abre el editor del repositorio de Melodee en la versión del
  propio FM-1 – para 2.0 es el editor 2.0 del autor. El editor de la web de Melodee sigue siendo el de 1.6.1 y no debe
  usarse con 2.0; la aplicación nunca abre un editor 1.x para un FM-1 con 2.x, ni al revés.
* **Sin instalación.** La aplicación no instala Melodee 2 – su instalador no convertiría tus datos. Volver de 2.0 a 1.x
  no se ha probado; la aplicación avisa antes de que dejes Melodee 2.

Nada de esto se ha probado todavía con un FM-1 real con Melodee 2.
