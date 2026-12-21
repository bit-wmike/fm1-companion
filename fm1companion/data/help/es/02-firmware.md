# Cambiar de firmware y volver al original

El FM-1 puede ejecutar distintos firmwares, p. ej. **Melodee**, **Skiff**, **SLOOP**, **KARMA** o el firmware
oficial de M-VAVE. Todo lo necesario está en **una sola** página: [Firmware+](app://page/discover) (barra lateral ›
*Datos y herramientas*).

* **Todos los firmwares** – el catálogo: buscar, ver, probar en el simulador, *Añadir a mis firmwares*.
* **Instalar y versiones** – [aquí](app://page/firmware) instalas, actualizas y cambias: elige versiones
  de un firmware, *Solo descargar* varias versiones (también de un firmware que aún no está en el dispositivo) y
  luego salta entre ellas, *Instalar archivo .fwsc propio …*, *Añadir firmware …* (enlace o repositorio),
  *Volver al original …* y el camino de vuelta desde V16 pasando por V15.
* **Novedades** y **Herramientas y conocimiento** – nuevas versiones de los firmwares que sigues y enlaces útiles.

Si hay una actualización para tu FM-1, también se muestra en el [Resumen](app://page/overview) (*Firmware y actualizaciones*).

## Cómo cambiar

1. **Haz una copia de seguridad** (Ctrl+B). Antes de cada actualización la app también hace una por sí sola (siempre, no se puede
   desactivar) y recuerda a qué firmware pertenece.
2. En [Firmware+ › Instalar y versiones](app://page/firmware) elige el firmware y la versión, y luego *Instalar en el FM-1
   activo*.
3. **No desconectes la alimentación ni el USB** hasta que la app indique “listo”. Cierra otros programas que envíen MIDI.
4. Si más tarde vuelves a un firmware, la app te ofrece la copia de seguridad correspondiente.

## Un cambio pasa siempre por la V15 original

Cuando **cambias** a otro firmware, la app instala primero el **firmware original V15** de M-VAVE sin modificar
(con suma de comprobación) y después el nuevo firmware: dos instalaciones en un solo plan. El motivo: los autores de
los firmwares esperan que se parta de la V15 original, y un cambio directo desde otro firmware de la comunidad ya
ha dejado inservible al menos un dispositivo. El plan de instalación lo indica: “Cambio de X a Y: la app instala
primero el firmware original V15 y después Y”.

Lo que conviene saber sobre el paso por V15:

* El firmware original **no tiene protección de arranque**: mantén la alimentación y el USB conectados mientras se
  escribe.
* Los datos guardados del firmware anterior **pueden quedarse** en la flash (el paso por V15 solo escribe la zona
  del firmware). El firmware original puede leerlos como propios: los presets pueden verse corruptos hasta que se
  instale el firmware de destino.
* Este camino en dos pasos **todavía no se ha ejecutado con esta app en un FM-1 real**, solo en la simulación. En
  un FM-1 real se ha ejecutado hasta ahora: una actualización dentro de Melodee. El plan lo repite en cada
  instalación.
* La V15 original (≈ 0,9 MB) se descarga cuando hace falta por primera vez; el plan indica si ya está en este
  ordenador. *Descargar la V15 original para usarla sin conexión* en
  [Firmware+ › Instalar y versiones](app://page/firmware) la obtiene de antemano.
* Si el firmware en ejecución rechaza la V15 original (el FM-1 muestra “FAILED -5”), no se escribe nada. La app
  indica entonces qué camino queda.

* **Actualización o vuelta atrás dentro del mismo firmware** (p. ej. SLOOP 2.8.5 → 2.8.6, KARMA 3.1 → 3.0.5):
  directamente, sin el paso por V15, también cuando el catálogo indica que el firmware se instala desde V15 (el FM-1
  ya funciona con él y con su cargador de actualización). Un fork es un firmware propio: SLOOP → KARMA es un cambio.
* **Firmware no reconocido** (la app no sabe qué funciona en el FM-1): cuenta como cambio, así que pasa por V15.
* **El FM-1 ya funciona con la V15 original**, o **vuelves a la V15 original**: directamente.
* **V16**: como antes: a V16 desde un firmware de la comunidad y la vuelta desde V16 pasan siempre por V15.
* La **copia de seguridad** se hace antes del primer paso, como en toda instalación.
* Si el cambio se detiene tras el paso por V15 (cable, alimentación, cancelación), el FM-1 funciona con la V15
  original. La app recuerda el destino: [Firmware+ › Instalar y versiones](app://page/firmware) muestra
  *Continuar: instalar …*; el paso por V15 no se repite. Si se detuvo *durante* un paso, termínalo primero en la página
  [Recuperación](app://page/recovery).
* Los expertos pueden marcar en el plan *Experto: instalar directamente sin el paso por V15*. Está desactivado por
  defecto, no se recuerda y el plan advierte de que no es el punto de partida que esperan la mayoría de los autores
  de firmware. No hay ningún ajuste para ello.
* *Cancelar* funciona mientras no se haya escrito nada; con un firmware de la familia Felucca también mientras el
  FM-1 comprueba el paquete. En cuanto la instalación ya no se puede detener, el botón lo indica.

## Volver al firmware original

* Melodee incluye un camino **de vuelta al firmware oficial** (V15); antes se hace una copia de seguridad.
* Los archivos y actualizadores oficiales están disponibles en M-VAVE: <https://www.m-vave.com/download>.
* El estado actual del firmware oficial y actualizadores alternativos (también para Linux) se recopilan en
  [awesome-fm-1](https://github.com/cicloid/awesome-fm-1).

## FM-1 más reciente (logo en el frontal)

Los FM-1 vendidos desde finales de 2026 – los reconoces por el **logo de M-VAVE impreso en el frontal** – llevan otro
chip de memoria (UCUN UC25HQ80 en lugar del chip Puya). No tienen ningún defecto, pero las versiones de firmware
anteriores no conocen el chip. En una unidad así **no guardan nada**, y la mayoría **ya no se pueden actualizar ni
sustituir**: el FM-1 se queda atascado en esa versión hasta que se vuelve a escribir el firmware original en modo de
arranque ROM ([Modo de actualización y rescate](help:03-update-modus), Etapa 2).

Lo que hace la app:

* Te pregunta **una vez por dispositivo**: «¿Tu FM-1 tiene el logo de M-VAVE en el frontal?» (Sí / No / No lo sé).
  La app no puede leer el chip por MIDI. Puedes cambiar la respuesta en las páginas *Dispositivos* (botón
  *Unidad …*) y *Resumen*.
* En una **unidad más reciente** no instala ninguna versión que no conozca el chip: el plan lo dice y nombra la
  primera versión que conoce el chip (no probada por esta app). No hay ninguna opción de experto para esto.
* Si la app **no sabe** qué unidad tienes, una versión así solo se instala si confirmas en el plan que tu FM-1 no
  tiene logo en el frontal.
* En una **unidad anterior** no cambia nada.
* «Unidad más reciente» se mantiene: una vez guardado para un dispositivo – por tu respuesta o porque se leyó el
  chip –, sigue así hasta que lo cambies tú (*Unidad …*, con confirmación). Si más tarde se lee un chip anterior
  con el mismo dispositivo, la app lo sigue tratando como unidad más reciente y te lo dice; puede que sean dos FM-1
  en un mismo perfil.

Primeras versiones que conocen el chip más reciente (leído en el código de los firmwares, a 17 de noviembre de 2026):
Melodee 1.6.0, Skiff 2.2, SLOOP 2.8.5, KARMA 3.0.4, JIANT FM V10.6z, Felucca 1.8.2, ChoralRoot 0.29.1,
CoralFlower 0.7, X0X 1.2.1, FoMni 0.4.1, AMB-1 1.3.1, LOOM-8 0.13, Hortator 1.0.1, TransitFM1 0.1.4. Sin ninguna
versión publicada conocida: ORBIT, gr!mm. No probados en este chip según sus autores: m-bootloader (una unidad así no
arrancó después) y SLOOP 3, que lo necesita. Para el resto de firmwares del catálogo la app no lo sabe – entonces
trata una unidad más reciente como «no compatible».

Otras formas de saber qué chip tienes: **M-Flasher** lo muestra en *Device info* (FLASH CHIP: `0xB36014` es el más
reciente, `0x856014` el anterior), **m-bootloader** lo muestra en su menú, y la recuperación (Etapa 2) lo lee en modo de
arranque ROM – la app lo guarda entonces por sí sola para el dispositivo.

Sinceramente: **con esta app solo se ha probado una cosa en un FM-1 más reciente – Skiff 2.7 se instaló una vez en una unidad y guarda bien en ella.** Nada más se ha probado en una unidad así. El V15 original es el camino de
vuelta que nombran los autores de Felucca, ChoralRoot, TransitFM1 y de la herramienta de rescate para estas unidades;
nadie ha dejado escrito si el paquete V16 funciona en ellas. La herramienta de rescate incluida
(MvaveFM1Unbricker 1.2.1) conoce ambos chips.

## Conviene saber

* Los proyectos y presets de un firmware no encajan automáticamente en otro. Por eso: copias de seguridad por firmware.
* Melodee 1.6 incluye un archivo de recursos (fuente, sonidos de fábrica). A partir de 1.6.0, el cargador de actualización lo escribe
  por sí solo; si aún falta (p. ej. en la primera actualización desde 1.5.1), la app lo escribe después.
* Actualización a **Melodee 1.6.0**: tu copia de seguridad es tu camino de vuelta, los proyectos pueden sonar distinto – consulta
  [Melodee 1.6.0](help:14-melodee-1-6-0).
* **SLOOP 3** (beta pública) es un caso aparte: necesita m-bootloader y la app no lo instala; consulta
  [SLOOP 3](help:15-sloop3).
* Si algo sale mal: [Modo de actualización y rescate](help:03-update-modus).

## Hubs USB

Con un buen cable conectado directamente al ordenador, instalar es lo más sencillo. A través de un **hub USB** la
conexión se corta más a menudo por un momento, o el FM-1 tarda más en volver tras sus reinicios – entonces una
instalación empieza pero no termina. Por eso la app detecta un hub delante del FM-1 y pasa por sí sola al
**modo USB cuidadoso** (se indica en el plan de instalación):

* espera más al cargador de actualización y al reinicio, responde más despacio a las peticiones del FM-1 y solo
  tiene una respuesta en camino a la vez;
* si la conexión se corta mientras escribe, espera al **mismo** FM-1 en modo de actualización y vuelve a empezar
  la escritura (hasta 3 veces) – solo con el cargador que corresponde al paquete, igual que *Terminar la
  instalación* en la página [Recuperación](app://page/recovery). Todas las comprobaciones de seguridad siguen igual.

Ajustes › *Modo USB cuidadoso al flashear*: automático (predeterminado), siempre o nunca.

Si aun así no funciona:

1. Conecta el FM-1 **directamente** al ordenador con un cable de datos corto – en una Raspberry Pi mejor a un
   **puerto USB 2 negro**. Si necesitas un hub: uno con **fuente de alimentación propia**, sin otros dispositivos
   que consuman mucho.
2. La [comprobación del sistema](app://action/syscheck) muestra cómo está conectado el FM-1 (hubs, velocidad, USB 2/3) y si
   el **ahorro de energía USB** (autosuspend) está activado para el FM-1 o su hub. La **regla udev** opcional de la
   app lo desactiva: `./install.sh --usb-power-rule` (o la casilla del instalador gráfico), o a mano
   `sudo install -m 0644 packaging/udev/60-fm1-companion.rules /etc/udev/rules.d/` y
   `sudo udevadm control --reload-rules`. El paquete Debian la incluye en `/usr/share/fm1-companion/udev/`.
3. Cada instalación escribe un **registro de flasheo** (cada petición del FM-1, peticiones repetidas, cortes,
   mensajes del kernel de ese momento). Forma parte del informe de errores ([Ayuda › Diagnóstico e informe de errores](app://action/syscheck)) –
   adjúntalo cuando informes de un problema.
