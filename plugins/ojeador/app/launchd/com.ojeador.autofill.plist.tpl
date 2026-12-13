<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.ojeador.autofill</string>

  <key>ProgramArguments</key>
  <array>
    <string>__OJEADOR_HOME__/skill/scripts/.venv/bin/python</string>
    <string>__OJEADOR_HOME__/scripts/autofill_lineup.py</string>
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

  <!-- Cada 30 min, 24/7. A diferencia del resto de procesos, este SI corre de
       madrugada a proposito: una jornada puede arrancar a cualquier hora y un
       hueco vacio son -4 pts seguros. Rellenar huecos no cuesta creditos; poner
       capitan (2 creditos) solo se dispara en las 2h previas al inicio. -->
  <key>StartCalendarInterval</key>
  <array>
    <dict><key>Minute</key><integer>10</integer></dict>
    <dict><key>Minute</key><integer>40</integer></dict>
  </array>

  <key>RunAtLoad</key>
  <true/>

  <key>StandardOutPath</key>
  <string>__OJEADOR_HOME__/logs/autofill.out.log</string>
  <key>StandardErrorPath</key>
  <string>__OJEADOR_HOME__/logs/autofill.err.log</string>

  <key>ProcessType</key>
  <string>Background</string>
</dict>
</plist>
