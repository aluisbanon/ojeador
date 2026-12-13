<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.ojeador.relist</string>

  <key>ProgramArguments</key>
  <array>
    <string>__OJEADOR_HOME__/skill/scripts/.venv/bin/python</string>
    <string>__OJEADOR_HOME__/scripts/relist.py</string>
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

  <!-- Cada 3h: los listados caducan a las 48h de publicarse, a cualquier hora
       del dia, y el agente solo decide una vez al dia. Con ventana de 18h y
       pasadas cada 3h ningun listado se queda fuera del mercado. -->
  <key>StartInterval</key>
  <integer>10800</integer>

  <key>RunAtLoad</key>
  <false/>

  <key>StandardOutPath</key>
  <string>__OJEADOR_HOME__/logs/relist.out.log</string>
  <key>StandardErrorPath</key>
  <string>__OJEADOR_HOME__/logs/relist.err.log</string>

  <key>ProcessType</key>
  <string>Background</string>
</dict>
</plist>
