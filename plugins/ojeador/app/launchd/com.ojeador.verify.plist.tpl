<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.ojeador.verify</string>

  <key>ProgramArguments</key>
  <array>
    <string>__OJEADOR_HOME__/skill/scripts/.venv/bin/python</string>
    <string>__OJEADOR_HOME__/scripts/verify_state.py</string>
    <string>--save</string>
    <string>--quiet</string>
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

  <!-- Cada hora al minuto 5: el harvester del ledger corre en punto (:00), asi
       que a :05 el ledger ya esta fresco y la verificacion parte de datos al dia.
       Deja el resultado en state/verify-latest.json, que lee quick_state.py (el
       hook de cada mensaje) sin volver a llamar a la API. -->
  <key>StartCalendarInterval</key>
  <array>
    <dict><key>Minute</key><integer>5</integer></dict>
  </array>

  <key>RunAtLoad</key>
  <true/>

  <key>StandardOutPath</key>
  <string>__OJEADOR_HOME__/logs/verify.out.log</string>
  <key>StandardErrorPath</key>
  <string>__OJEADOR_HOME__/logs/verify.err.log</string>

  <key>ProcessType</key>
  <string>Background</string>
</dict>
</plist>
