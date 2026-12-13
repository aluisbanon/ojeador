# Aviso legal y condiciones de uso de El Ojeador

**Versión 1.0 · 14 de noviembre de 2026**

Léelo entero antes de usar El Ojeador. Al instalarlo y aceptarlo en `/ojeador:configurar`
declaras que lo has leído, que lo entiendes y que lo aceptas. Si no estás de acuerdo con
algo, no uses El Ojeador.

## 1. Qué es El Ojeador

El Ojeador es un proyecto personal de código abierto, **gratuito y sin ánimo de lucro**,
publicado con la licencia MIT (ver `LICENSE`). Es un asistente que analiza tu liga de
Biwenger, te propone decisiones (pujas, ventas, alineación) y, solo si tú lo activas, las
ejecuta en tu cuenta.

No se vende, no tiene versión de pago, no muestra publicidad y sus autores no obtienen
ningún beneficio económico por él.

## 2. Proyecto no oficial: sin relación con Biwenger ni con LaLiga

El Ojeador **no es un producto oficial** y **no tiene ninguna relación, acuerdo, patrocinio
ni aprobación** de Biwenger ni de su titular, de Diario AS, de LaLiga, de ningún club, de
Anthropic ni de OpenAI.

«Biwenger», «LaLiga» y el resto de marcas, nombres y logotipos citados pertenecen a sus
respectivos titulares. Se mencionan únicamente para indicar con qué servicio es compatible
El Ojeador. El Ojeador no usa sus logotipos ni su imagen.

El Ojeador no usa ninguna API pública ni documentada por Biwenger: se comunica con los
mismos servicios que usa la web de Biwenger cuando inicias sesión con tu cuenta. Esa forma de
acceso puede dejar de funcionar o cambiar en cualquier momento sin previo aviso.

## 3. Lo usas con tu cuenta, en tu nombre y bajo tu responsabilidad

- El Ojeador actúa **con tu propia cuenta de Biwenger**, con las credenciales que tú le das,
  y todo lo que hace lo hace **en tu nombre**.
- **Eres el único responsable** de revisar y cumplir las condiciones de uso de Biwenger y de
  cualquier otro servicio que conectes. Algunos servicios prohíben o limitan el uso de
  herramientas automáticas. **Si las condiciones de Biwenger no permiten el uso que vas a
  hacer, no uses El Ojeador** o úsalo solo en modo de consulta.
- Usar herramientas automáticas puede llevar a que Biwenger **limite, suspenda o cierre tu
  cuenta**, o a que otros participantes de tu liga se quejen. Aceptas ese riesgo.
- Si tu liga tiene normas propias (por ejemplo, prohibir bots o automatismos), respétalas y,
  ante la duda, informa a los demás participantes de que usas un asistente.
- **Usa El Ojeador solo con tu propia cuenta.** No lo uses con cuentas de terceros, ni para
  acceder a datos que tu cuenta no puede ver, ni para saltarte limitaciones o medidas de
  seguridad del servicio.

## 4. Modo prudente por defecto

El Ojeador viene configurado para no tocar tu cuenta sin tu permiso:

- Mientras no aceptes este aviso, **no envía ninguna orden** a tu cuenta (pujar, vender,
  alinear ni escribir). Solo consulta.
- Con la opción `guardrails.dry_run` activa (la de serie), **analiza y propone, pero no
  ejecuta nada** que no apruebes tú una a una.
- Si desactivas el modo prudente para que actúe solo, lo haces **por decisión propia y bajo
  tu responsabilidad**, dentro de los límites que fijes en `config.json`.
- Va a un ritmo prudente (una petición cada medio segundo como mucho) y se identifica como
  El Ojeador en cada petición: no se hace pasar por un navegador ni por una persona.

## 5. Sin garantías

El Ojeador se ofrece **«tal cual»**, sin garantía de ningún tipo, ni expresa ni implícita.
En concreto, no se garantiza que:

- funcione en todo momento, ni que siga funcionando si Biwenger cambia su web;
- sus análisis, estimaciones o recomendaciones sean correctos. Parte del análisis lo hace un
  modelo de inteligencia artificial (Claude o ChatGPT, el que elijas), que **puede equivocarse**;
- sus decisiones te hagan ganar puntos, valor de equipo ni la liga.

## 6. Limitación de responsabilidad

En la medida máxima permitida por la ley aplicable, los autores y colaboradores de El Ojeador
**no serán responsables** de ningún daño o perjuicio derivado de su uso o de la imposibilidad
de usarlo, entre otros: pérdida de puntos, de dinero del juego, de jugadores o de valor de
equipo; suspensión o cierre de tu cuenta; conflictos con otros participantes; reclamaciones
de terceros; o pérdida de datos.

Nada de lo anterior excluye ni limita la responsabilidad que, según la ley, no pueda
excluirse o limitarse (por ejemplo, la derivada de dolo).

## 7. Sin dinero real ni apuestas

El dinero de Biwenger es **ficticio**. El Ojeador no está pensado ni debe usarse para
apuestas, juegos de azar ni ligas con premios en dinero real. Si participas en una liga con
premios, comprueba antes si sus normas permiten herramientas como esta; la responsabilidad es
tuya.

## 8. Tus datos y los de tu liga

- El Ojeador **funciona en tu ordenador**. Tus credenciales se guardan en el Llavero de tu
  Mac y tus datos en tu carpeta `~/.ojeador`. **Los autores de El Ojeador no reciben ningún
  dato tuyo**: no hay servidores propios, ni analítica, ni telemetría.
- Para analizar, El Ojeador usa **Claude Code** (de Anthropic) o **Codex** (ChatGPT, de OpenAI),
  el que elijas, con tu propia cuenta, y si lo activas, **Telegram** para avisarte. Esos servicios reciben la información necesaria para
  funcionar y se rigen por sus propias condiciones y políticas de privacidad.
- El Ojeador guarda en tu ordenador datos de tu liga que tu cuenta ya puede ver, también de
  otros participantes (nombres de equipo, plantillas, movimientos de mercado). Úsalos solo
  para tu uso personal en el juego. **No los publiques ni los compartas**, ni siquiera al
  informar de un fallo: borra antes cualquier dato de otras personas.

## 9. Uso responsable

Al usar El Ojeador te comprometes a no:

- usarlo para molestar, engañar o perjudicar a otros participantes, ni para publicar en su
  nombre mensajes que puedan resultar ofensivos o engañosos (escribir en el tablón o en el
  chat está desactivado de serie);
- usarlo para sobrecargar los servicios de Biwenger, ni modificarlo para hacer peticiones
  de forma masiva o más rápida que el ritmo prudente que trae;
- venderlo como si fuera un servicio de Biwenger o presentarlo como oficial.

## 10. Cambios en este aviso

Este aviso puede cambiar en futuras versiones. Si cambia, El Ojeador te pedirá que vuelvas a
aceptarlo y no enviará órdenes a tu cuenta hasta que lo hagas.

## 11. Ley aplicable

Este aviso se rige por la legislación española, sin perjuicio de los derechos que te
reconozca como consumidor la ley de tu país de residencia.

## 12. Contacto

Para dudas o problemas: abre una incidencia en el repositorio de GitHub o escribe a
hola@aluisbanon.com. Si representas a Biwenger o a otro titular de derechos y crees que algo
de este proyecto te perjudica, escríbenos y lo revisaremos de inmediato.
