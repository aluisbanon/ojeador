<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.ojeador.daily</string>

  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>__OJEADOR_HOME__/scripts/run_daily.sh</string>
    <string>--plan-only</string>
  </array>

  <key>WorkingDirectory</key>
  <string>__OJEADOR_HOME__</string>

  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    <key>HOME</key>
    <string>__HOME__</string>
    <key>LANG</key>
    <string>es_ES.UTF-8</string>
  </dict>

  <!-- MODO AUTOMATICO, activado el 2026-09-17 a peticion del usuario.
       Partido en DOS FASES el 2026-09-23 (peticion del usuario, freno de
       seguridad): esta pasada solo DECIDE Y SIMULA (--plan-only), nunca toca
       dinero real -- deja todo en state/pending.json para revisar con `plan`,
       descartar con `ko N` o frenar del todo con `pausa`.
       Movido a las 13:00 el 2026-09-24 (peticion del usuario): la "pregunta"
       va a mediodia, y la ejecucion real (com.ojeador.execute) corre
       mas tarde con horario VARIABLE segun haya o no jornada arrancando ese
       dia -- ver should_execute.py y ese plist para el porque. -->
  <key>StartCalendarInterval</key>
  <array>
    <dict>
      <key>Hour</key><integer>13</integer>
      <key>Minute</key><integer>0</integer>
    </dict>
  </array>

  <key>RunAtLoad</key>
  <false/>

  <key>StandardOutPath</key>
  <string>__OJEADOR_HOME__/logs/launchd.out.log</string>
  <key>StandardErrorPath</key>
  <string>__OJEADOR_HOME__/logs/launchd.err.log</string>

  <key>ProcessType</key>
  <string>Background</string>
</dict>
</plist>
