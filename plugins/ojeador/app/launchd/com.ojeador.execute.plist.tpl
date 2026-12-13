<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.ojeador.execute</string>

  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/python3</string>
    <string>__OJEADOR_HOME__/scripts/auto_confirm_pending.py</string>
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

  <!-- FASE 2 del pipeline diario, anadida el 2026-09-23 y con horario VARIABLE
       desde el 2026-09-24 (ambos a peticion del usuario): aprueba de verdad
       lo que siga en state/pending.json -- salvo `pausa` de por medio, en
       cuyo caso no toca nada y lo avisa. Es el hueco real de "puedo parar si
       veo un problema" que pedia el usuario.

       El arranque de jornada varia de dia en dia, asi que esta pasada se
       lanza cada 15 minutos (Minute 0/15/30/45, todas las horas) pero
       should_execute.py decide en cada disparo si TOCA de verdad: como mucho
       2h antes del arranque de la jornada si hoy arranca una, o a las 23:00
       si no arranca ninguna -- las demas veces sale sin hacer nada. Ver
       should_execute.py para el detalle completo. -->
  <key>StartCalendarInterval</key>
  <array>
    <dict><key>Minute</key><integer>0</integer></dict>
    <dict><key>Minute</key><integer>15</integer></dict>
    <dict><key>Minute</key><integer>30</integer></dict>
    <dict><key>Minute</key><integer>45</integer></dict>
  </array>

  <key>RunAtLoad</key>
  <false/>

  <key>StandardOutPath</key>
  <string>__OJEADOR_HOME__/logs/launchd-execute.out.log</string>
  <key>StandardErrorPath</key>
  <string>__OJEADOR_HOME__/logs/launchd-execute.err.log</string>

  <key>ProcessType</key>
  <string>Background</string>
</dict>
</plist>
