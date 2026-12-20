# Tocar varios FM-1 juntos

Puedes tocar varios FM-1 desde uno de ellos – por ejemplo, **Melodee toca otros dos** (uno con SHRUB y otro con h1).
Esta página explica qué conexiones pueden funcionar y cómo ayuda la aplicación. **Nada de esto se ha probado todavía
con FM-1 reales**: sigue la documentación de los propios firmwares. Por favor, cuéntanos qué funciona.

## Lo que no funciona: el conector TRS

El conector TRS de 3,5 mm del FM-1 es **solo una entrada MIDI**, con cualquier firmware. Ningún FM-1 puede enviar MIDI
por él, así que un cable TRS entre dos FM-1, un divisor o un «MIDI thru» por TRS no hacen nada. El TRS sirve solo para
entrar *en* un FM-1, desde una interfaz USB-MIDI o un controlador con salida TRS (tipo A) o DIN.

## Sin ordenador

* **Bluetooth: Melodee 2 → SHRUB.** El CONNECT OUT de Bluetooth de Melodee encuentra otro dispositivo visible; pon el
  Bluetooth de SHRUB en ON (visible). Melodee 2 mantiene conectados un ordenador y un dispositivo a la vez. El
  emparejamiento entre estos dos no se ha probado.
* **Host USB: Melodee 2 → h1.** HOME › USB HOST convierte el puerto USB-C de Melodee en host, y usa el **primer**
  dispositivo MIDI que encuentra. El FM-1 **no da corriente** a ese puerto: pon entre los dos un **hub USB con fuente
  propia** (o un adaptador OTG con alimentación). h1 no tiene Bluetooth, por eso h1 va por USB. Mientras Melodee es host
  USB, su audio USB está apagado.
* **Canales.** Melodee envía las notas de cada pista MIDI (pistas 5–8, y las pistas 1–4 puestas como MIDI) en el canal
  de esa pista, por USB y Bluetooth a la vez. Da a cada receptor su propio canal: MIDI CH en SHRUB (no OMNI), CHAN en la
  página MIDI de h1. Mantén las pistas de sintetizador propias de Melodee fuera de esos canales.
* **Reloj.** Melodee con CLK INT envía su reloj. SHRUB lo sigue. **h1 ignora el reloj MIDI**: su looper, su secuenciador
  y su arpegiador van al tempo propio de h1 – toca h1 desde una pista MIDI de Melodee, así sus notas llegan a tiempo.

## Con el ordenador (la Pi) como centro

Conecta los tres FM-1 al ordenador, mejor a través de un **hub USB con fuente propia**, y deja apagado el USB HOST de
Melodee.

* En la página [MIDI](app://page/midi) › pestaña «Conexiones», **«Melodee toca los demás FM-1»** conecta, tras
  preguntar, la salida MIDI de Melodee a cada uno de los otros FM-1 que encuentra. Las reglas de canales y reloj de
  arriba siguen valiendo.
* El ordenador también puede ser el maestro de reloj: pon Melodee en CLK USB e inicia el reloj en la pestaña «Reloj».
  Ese reloj va a un puerto; si Melodee lleva el tempo, los demás reciben su reloj por las conexiones.
* Guarda las conexiones como plantilla en la misma pestaña para restablecerlas con un clic.

## Mezclar y grabar el sonido

Ningún FM-1 tiene entrada de audio, así que ninguno puede mezclar a los demás. Lleva las tres salidas de audio de
3,5 mm a una mesa de mezclas pequeña, o graba cada FM-1 por audio USB en el ordenador: Melodee envía estéreo o cuatro
pistas, h1 envía diez canales (la mezcla y cuatro pistas estéreo); de SHRUB se menciona audio USB hacia un ordenador,
pero sus canales no están documentados. La página [Grabación](app://page/recorder) graba un FM-1 cada vez.
