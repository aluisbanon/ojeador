# El Ojeador

**Tu segundo entrenador para la liga de Biwenger.** El Ojeador es un asistente para
[Claude Code](https://claude.com/claude-code) o para ChatGPT en
[Codex](https://developers.openai.com/codex), el que uses, que analiza tu liga con datos (mercado,
rivales, puntos, calendario) y te dice a quién fichar, cuánto pujar, a quién vender y
qué once poner. Si tú quieres, también lo hace por ti.

> ⚠️ **Proyecto no oficial**, gratuito y de código abierto, **sin relación con Biwenger ni
> con LaLiga**. Funciona con tu propia cuenta, en tu nombre y **bajo tu responsabilidad**.
> Antes de usarlo, lee el [aviso legal](AVISO-LEGAL.md).

## Qué hace

- **Te habla con datos:** regularidad de cada jugador, euros por punto, tendencia de
  precio, titularidades, calendario y temporada pasada.
- **Calcula pujas:** estima cuánto puede y suele pujar cada rival por un jugador y te
  sugiere un importe con su fiabilidad.
- **Mide a tus rivales:** caja real, plantillas, puntos débiles y estilo de mercado.
- **Te propone el once y el capitán** de cada jornada, sin huecos ni lesionados.
- **Aprende de ti:** cuando corriges una decisión, la guarda como regla.
- **Telegram opcional:** avisos de ofertas y pujas, y aprobar propuestas con un botón.
  Cada puja y cada oferta te dice cuánto está por encima o por debajo del valor de mercado
  (🟢/🔴, en euros y en %).

## Modo prudente por defecto

El Ojeador **no toca tu cuenta sin tu permiso**:

1. Mientras no aceptes el aviso legal, solo consulta.
2. De serie (`dry_run: true`) analiza y **propone**; cada acción la apruebas tú.
3. El modo automático (que puje, venda o alinee solo) lo activas tú con
   `/ojeador:automatico activar`, dentro de los límites que fijes (tope por puja,
   gasto diario, acciones permitidas).
4. Freno de emergencia: `pausa` por Telegram o `touch ~/.ojeador/state/PAUSE`.

Escribir en el tablón o el chat de la liga está desactivado de serie.

## Requisitos

- macOS (usa el Llavero y `launchd`).
- [Claude Code](https://claude.com/claude-code) o [Codex](https://developers.openai.com/codex)
  (ChatGPT), con tu propia cuenta.
- Python 3.10 o superior (`brew install python`).
- Una cuenta de Biwenger con correo y contraseña. Si entras con Google o Apple, crea antes
  una contraseña en Biwenger.

## Ligas con otras reglas

El Ojeador se ha probado en **una liga con las reglas normales** de Biwenger: sistema de puntos
por defecto, subastas en el mercado diario, sin cláusulas, cesiones, salarios ni sobres, saldo
de los rivales oculto y puja máxima de saldo + 25 % del equipo. El dinero y los jugadores con
los que empezó tu liga los calcula solo.

Al configurarlo, te dice qué reglas de tu liga son distintas de esas (`configurar.py estado`,
línea `reglas_sin_probar`). Puede que funcione igual o que algo no salga bien: las cifras de los
rivales, por ejemplo, se comprueban contra tu saldo real y, si no cuadran, no se dan.

**Si lo pruebas con otras reglas, cuéntalo** en un
[issue](https://github.com/aluisbanon/ojeador/issues): qué reglas tiene tu liga y qué ha ido bien
o mal. Cada liga probada lo mejora para todos.

## Instalación

### Con Claude Code

```
/plugin marketplace add aluisbanon/ojeador
/plugin install ojeador@ojeador
/ojeador:configurar
```

`/ojeador:configurar` copia El Ojeador a `~/.ojeador`, te enseña el aviso legal, te
pide que guardes tus credenciales en el Llavero (Claude no las ve) y elige tu liga.

### Con ChatGPT (Codex)

En la app Terminal:

```
git clone https://github.com/aluisbanon/ojeador
cd ojeador
./instalar.sh codex
```

Después abre Codex y pídeselo con naturalidad: «configura El Ojeador». Hace lo mismo que
`/ojeador:configurar`, y las contraseñas las escribes tú en la Terminal (ChatGPT no las ve).

`./instalar.sh codex` deja que Codex ejecute sin preguntarte **solo las consultas** de
El Ojeador (necesitan internet y tu Llavero, que Codex bloquea de serie). Pujar, vender,
cambiar la alineación o tocar tus ficheros te lo sigue preguntando siempre.

## Uso

Pregunta en lenguaje normal: «¿a quién ficho para el lateral?», «¿cuánto pujo por
Fermín?», «¿qué once pongo esta jornada?», «¿cómo va Rival A de caja?».

| Comando | Para qué |
|---|---|
| `/ojeador:hoy` | Parte del día: caja, riesgos, mercado y qué harías |
| `/ojeador:mercado` | Mejores pujas del mercado, con importe |
| `/ojeador:alineacion` | Mejor once y capitán de la próxima jornada |
| `/ojeador:telegram` | Conectar tu propio bot de Telegram |
| `/ojeador:automatico` | Instalar las tareas automáticas y activar o desactivar el modo automático |
| `/ojeador:configurar` | Instalar, actualizar o cambiar de liga |

En Codex no hay comandos con barra: pide lo mismo con tus palabras («dame el parte de hoy»,
«mira el mercado», «qué once pongo», «conecta Telegram», «activa el modo automático»).

### Modo automático y Telegram con ChatGPT

Las tareas automáticas y el chat del bot de Telegram usan Claude de serie. Para que usen
ChatGPT:

```
python3 ~/.ojeador/scripts/configurar.py motor codex
```

(`motor claude` para volver). Necesitas haber entrado en Codex con tu cuenta (`codex login`);
gasta del cupo de tu plan de ChatGPT. En este modo ChatGPT **no puede ejecutar nada ni
conectarse a internet**: El Ojeador saca antes los datos, ChatGPT solo los lee (dentro de tu
carpeta personal, únicamente `~/.ojeador` y sin los ficheros con claves) y devuelve su plan,
que pasa por los mismos límites y aprobaciones que el de Claude.

## Sesión de Claude y límite de uso

Con Claude, las tareas automáticas usan `claude -p` con tu cuenta. Para que no dependan de la sesión
normal de Claude Code, que puede caducar en un Mac que no usas a diario, puedes darles un
token propio de larga duración (unos 12 meses):

1. En Terminal: `claude setup-token`, entra con tu cuenta y copia el token.
2. Guárdalo en el Llavero (te lo pide sin que se vea):
   `security add-generic-password -a "$USER" -s ojeador-claude-token -w`

Si la sesión se cae, el bot te avisa con 🔑 y los comandos sin modelo siguen funcionando.

Las tareas automáticas comparten el cupo de tu suscripción de Claude. Si el pase de las 13:00
se queda sin cupo, te avisa por Telegram y lo reintenta **una vez** cuando se reinicia el
cupo. Si otra pasada ya decidió o el reintento llega tarde, no lo repite.

## Dónde están tus datos

Todo se queda en tu Mac: el código y los datos en `~/.ojeador`, y las credenciales en
el Llavero. El Ojeador no tiene servidores ni recoge datos. Claude (Anthropic) o ChatGPT
(OpenAI), el que uses, procesa lo que le preguntas, y Telegram los avisos si lo activas. Más detalle en
[SECURITY.md](SECURITY.md).

## Chat de la liga (opcional)

Leer y escribir en el chat de la liga va por Firebase, con una clave web de Biwenger que
El Ojeador no distribuye. Si quieres usarlo, ponla tú en `~/.ojeador/config.json` →
`chat.firebase_api_key`. Sin ella, todo lo demás funciona igual.

## Actualizar y desinstalar

- **Actualizar:** `/plugin update ojeador` y luego `/ojeador:configurar` (conserva tu
  configuración, tus datos y tus lecciones).
- **Desinstalar:** `~/.ojeador/scripts/automatico.sh quitar`, `/plugin uninstall ojeador`
  y borra `~/.ojeador` y las entradas `ojeador-*` del Llavero.
- **En Codex:** para actualizar, `git pull` y `./instalar.sh codex`; para quitar la skill y
  las reglas, `./instalar.sh quitar` (y lo mismo de arriba para tus datos).

## Licencia

[MIT](LICENSE) · © 2026 [aluisbanon](https://aluisbanon.com). Usar El Ojeador implica
aceptar el [aviso legal](AVISO-LEGAL.md).
