<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.ojeador.ledgerharvester</string>

  <key>ProgramArguments</key>
  <array>
    <string>__OJEADOR_HOME__/skill/scripts/.venv/bin/python</string>
    <string>__OJEADOR_HOME__/skill/scripts/ledger_harvester.py</string>
  </array>

  <key>WorkingDirectory</key>
  <string>__OJEADOR_HOME__/skill/scripts</string>

  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    <key>HOME</key>
    <string>__HOME__</string>
    <key>LANG</key>
    <string>es_ES.UTF-8</string>
  </dict>

  <!-- Cada hora en punto, las 24h: solo lee el tablon (GET /home) y fusiona
       movimientos nuevos en data/ledger.json. No decide ni ejecuta nada sobre
       la cuenta -- existe unicamente para que el bonus dailyStreak y las
       ventas de rivales no se pierdan en la ventana rodante de ~8 entradas
       del tablon antes de que alguien (el usuario o Claude) lo consulte. -->
  <key>StartCalendarInterval</key>
  <array>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>0</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>1</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>2</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>3</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>4</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>5</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>6</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>7</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>8</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>9</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>10</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>11</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>12</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>13</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>14</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>15</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>16</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>17</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>18</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>19</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>20</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>21</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>22</integer></dict>
    <dict><key>Minute</key><integer>0</integer><key>Hour</key><integer>23</integer></dict>
  </array>

  <key>RunAtLoad</key>
  <true/>

  <key>StandardOutPath</key>
  <string>__OJEADOR_HOME__/logs/harvester.out.log</string>
  <key>StandardErrorPath</key>
  <string>__OJEADOR_HOME__/logs/harvester.err.log</string>

  <key>ProcessType</key>
  <string>Background</string>
</dict>
</plist>
