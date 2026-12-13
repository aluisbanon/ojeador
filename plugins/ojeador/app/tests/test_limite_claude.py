"""Límite de uso de Claude (2026-12-09): reintento tras el reinicio y avisos que no se repiten cada hora."""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))
import common  # noqa: E402
import explain_claude_log as E  # noqa: E402

# Salida real de `claude -p` el 2026-12-09 a las 13:00 (sin campos irrelevantes).
REAL = {"type": "result", "subtype": "success", "is_error": True, "terminal_reason": "api_error",
        "api_error_status": 429, "api_error_origin": "first_party", "api_error": "usage_limit_reached",
        "result": "You've hit your session limit · resets 1:40pm (Europe/Madrid)", "num_turns": 1}
A_LAS_13 = dt.datetime(2026, 12, 9, 13, 0, 3)


class Deteccion(unittest.TestCase):
    def test_reconoce_el_error_real(self):
        lim = common.limite_de_uso(REAL)
        self.assertIsNotNone(lim)
        self.assertEqual(common.hora_de_reinicio(lim["texto"], A_LAS_13), dt.datetime(2026, 12, 9, 13, 40))

    def test_formatos_de_hora(self):
        h = common.hora_de_reinicio
        self.assertEqual(h("resets 5pm", A_LAS_13), dt.datetime(2026, 12, 9, 17, 0))
        self.assertEqual(h("resets 12am", A_LAS_13), dt.datetime(2026, 12, 10, 0, 0))
        self.assertEqual(h("resets 12:30pm", A_LAS_13), dt.datetime(2026, 12, 10, 12, 30))  # ya pasó hoy
        self.assertEqual(h("weekly limit · resets Dec 14, 9am", A_LAS_13), dt.datetime(2026, 12, 14, 9, 0))
        self.assertEqual(h("resets Jan 3 at 9am", A_LAS_13), dt.datetime(2027, 1, 3, 9, 0))
        self.assertIsNone(h("sin hora", A_LAS_13))

    def test_una_respuesta_buena_no_es_un_limite(self):
        ok = {"is_error": False, "terminal_reason": "completed",
              "result": "Hoy no pujo: el usage limit de la liga es de 3 fichajes"}
        self.assertIsNone(common.limite_de_uso(ok))
        self.assertIsNone(common.motivo_claude(ok))

    def test_motivos(self):
        self.assertIn("sin cupo", common.motivo_claude(REAL))
        self.assertIn("13:40", common.motivo_claude(REAL))
        sesion = {"is_error": True, "result": "Failed to authenticate: OAuth session expired"}
        self.assertTrue(common.motivo_claude(sesion).startswith("🔑"))


class Espera(unittest.TestCase):
    def test_reintenta_cinco_minutos_despues(self):
        obj, hora = E.espera(REAL, ahora=A_LAS_13, max_min=270)
        self.assertEqual(hora, "13:45")
        self.assertEqual(obj, int(dt.datetime(2026, 12, 9, 13, 45).timestamp()))

    def test_no_espera_si_el_reinicio_queda_lejos(self):
        semanal = {**REAL, "result": "You've hit your weekly limit · resets Dec 14, 9am"}
        self.assertIsNone(E.espera(semanal, ahora=A_LAS_13, max_min=270))
        tarde = {**REAL, "result": "You've hit your session limit · resets 6pm"}
        self.assertIsNone(E.espera(tarde, ahora=A_LAS_13, max_min=270))

    def test_no_espera_por_otros_fallos(self):
        self.assertIsNone(E.espera({"is_error": True, "result": "Failed to authenticate"}, ahora=A_LAS_13))
        self.assertIsNone(E.espera(None, ahora=A_LAS_13))


class AvisoLatido(unittest.TestCase):
    def setUp(self):
        import watch
        self.W = watch
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "logs").mkdir()
        self.addCleanup(shutil.rmtree, self.tmp)

    def _latido(self, horas_decision: float, horas_informe: float = 2) -> None:
        ahora = time.time()
        (self.tmp / "heartbeat.json").write_text(json.dumps({
            "decision": {"ts": ahora - horas_decision * 3600, "iso": "2026-12-08T13:05:01"},
            "informe": {"ts": ahora - horas_informe * 3600, "iso": "2026-12-10T07:30:09"}}))

    def test_texto_con_hora_real_y_motivo(self):
        self._latido(30)
        (self.tmp / "logs" / "claude-2026-12-09.json").write_text(json.dumps(REAL))
        with mock.patch.object(self.W, "STATE", self.tmp), mock.patch.object(self.W, "LOGS", self.tmp / "logs"):
            texto = self.W.aviso_latido()
        self.assertIn("30h", texto)
        self.assertNotIn("20:30", texto)
        self.assertIn("Próximo intento: ", texto)
        self.assertIn("a las 13:00.", texto)  # lo lee del plist del repo
        self.assertIn("Intento fallido hoy a las", texto)
        self.assertIn(": ⏳ Claude se quedó sin cupo", texto)

    def test_cuando_y_proximo_pase(self):
        ahora = dt.datetime(2026, 12, 10, 10, 0)
        self.assertEqual(self.W._cuando(dt.datetime(2026, 12, 9, 13, 0, 3), ahora), "ayer a las 13:00")
        self.assertEqual(self.W._cuando(dt.datetime(2026, 12, 8, 13, 5), ahora), "el 8-dic a las 13:05")
        self.assertEqual(self.W._proximo_pase(ahora), "hoy a las 13:00")
        self.assertEqual(self.W._proximo_pase(dt.datetime(2026, 12, 10, 13, 30)), "mañana a las 13:00")

    def test_un_log_anterior_a_la_ultima_decision_no_es_el_motivo(self):
        log = self.tmp / "logs" / "claude-2026-12-09.json"
        log.write_text(json.dumps(REAL))
        os.utime(log, (time.time() - 40 * 3600,) * 2)
        self._latido(30)
        with mock.patch.object(self.W, "STATE", self.tmp), mock.patch.object(self.W, "LOGS", self.tmp / "logs"):
            texto = self.W.aviso_latido()
        self.assertNotIn("sin cupo", texto)
        self.assertIn("El informe diario SI corre", texto)

    def test_no_repite_cada_hora(self):
        estado: dict = {}
        t0 = 1_000_000.0
        self.assertTrue(self.W.toca_avisar_latido(estado, t0))
        for h in range(1, 12):
            self.assertFalse(self.W.toca_avisar_latido(estado, t0 + h * 3600))
        self.assertTrue(self.W.toca_avisar_latido(estado, t0 + 12 * 3600))


FALSO_CLAUDE = """#!/bin/bash
n=$(cat "$CONTADOR" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "$CONTADOR"
if [ "$n" -eq 1 ]; then echo "$SALIDA_LIMITE"; exit 1; fi
echo '{"actions": []}' > state/plan-latest.json
echo '{"is_error": false, "terminal_reason": "completed", "result": "ok"}'
"""


class RunDailyReintenta(unittest.TestCase):
    """Ejecuta el run_daily.sh real en una copia mínima del proyecto con un `claude` falso."""

    def _lanzar(self, desfase_s: int, sleep_sh: str = "exit 0", desfase_desde: int = 1):
        """`date +%s` va adelantado `desfase_s` a partir de su llamada número `desfase_desde`."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / "scripts").mkdir()
        (tmp / "prompts").mkdir()
        shutil.copy(RAIZ / "scripts" / "run_daily.sh", tmp / "scripts")
        shutil.copy(RAIZ / "scripts" / "explain_claude_log.py", tmp / "scripts")
        (tmp / "prompts" / "daily.md").write_text("decide <HOY>")
        (tmp / "config.json").write_text(json.dumps({"agent": {"claude_model": ""}}))
        (tmp / "scripts" / "snapshot.py").write_text("")
        (tmp / "scripts" / "apply_plan.py").write_text("")
        (tmp / "scripts" / "notify.py").write_text(
            "import pathlib\n"
            "def send(t, cfg):\n    open(pathlib.Path(__file__).parent.parent / 'avisos.txt', 'a').write(t + '\\n')\n")
        (tmp / "scripts" / "prefs.py").write_text("def texto_para_prompt():\n    return ''\n")
        claude = tmp / "claude-falso"
        claude.write_text(FALSO_CLAUDE)
        claude.chmod(0o755)
        # common.py mínimo: rutas, sin token y el detector real del límite.
        real = (RAIZ / "scripts" / "common.py").read_text()
        (tmp / "scripts" / "common.py").write_text(
            real + f"\ndef load_config():\n    return {{}}\n"
                   f"def resolver_claude(cfg):\n    return {str(claude)!r}\n"
                   f"def token_claude():\n    return ''\n")

        # Reinicio en un par de minutos (la hora de reinicio solo tiene minutos).
        # Para no esperar de verdad, el reloj del bucle se adelanta con un `date` falso.
        # +2 min y no +1: la hora solo lleva minutos, y con +1 a las hh:mm:59 el reinicio quedaba
        # ya en el pasado al comprobarlo (falló así en el Air el 2026-12-13 a las 18:09:51).
        reinicio = (dt.datetime.now() + dt.timedelta(minutes=2)).strftime("%-I:%M%p").lower()
        salida = json.dumps({**REAL, "result": f"You've hit your session limit · resets {reinicio}"})
        bin_falso = tmp / "bin"
        bin_falso.mkdir()
        (bin_falso / "date").write_text(
            '#!/bin/bash\nif [ "$1" = "+%s" ]; then\n'
            '  n=$(cat "$DATE_N" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "$DATE_N"\n'
            f'  if [ "$n" -ge {desfase_desde} ]; then echo $(( $(/bin/date +%s) + {desfase_s} )); '
            'else /bin/date +%s; fi\n'
            'else /bin/date "$@"; fi\n')
        (bin_falso / "date").chmod(0o755)
        (bin_falso / "sleep").write_text(f"#!/bin/bash\n{sleep_sh}\n")
        (bin_falso / "sleep").chmod(0o755)

        env = {**os.environ, "PATH": f"{bin_falso}:/usr/bin:/bin", "BIWENGER_PYTHON": sys.executable,
               "CONTADOR": str(tmp / "n"), "DATE_N": str(tmp / "date_n"), "SALIDA_LIMITE": salida}
        env.pop("BIWENGER_REINTENTO", None)
        r = subprocess.run(["/bin/bash", str(tmp / "scripts" / "run_daily.sh"), "--plan-only"],
                           cwd=tmp, env=env, capture_output=True, text=True, timeout=60)
        avisos = (tmp / "avisos.txt").read_text() if (tmp / "avisos.txt").exists() else ""
        return tmp, r, avisos, int((tmp / "n").read_text())

    def test_limite_espera_suelta_el_lock_y_reintenta_una_vez(self):
        tmp, r, avisos, llamadas = self._lanzar(900)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(llamadas, 2)                                    # un reintento, no más
        self.assertIn("reintento tras el límite de uso", r.stdout)
        self.assertIn("sin cupo", avisos)
        self.assertIn("lo reintento solo a las", avisos)
        self.assertNotIn("❌", avisos)
        self.assertTrue((tmp / "logs" / f"claude-{dt.date.today():%Y-%m-%d}-limite.json").exists())
        self.assertFalse((tmp / "state" / ".run.lock").exists())
        self.assertIn("decision", json.loads((tmp / "state" / "heartbeat.json").read_text()))

    def test_no_reintenta_si_otra_pasada_decidio_mientras_esperaba(self):
        # Mientras espera (primer `sleep`), otra pasada deja su latido de decisión.
        otra = ('echo \'{"decision": {"ts": 123, "iso": "x"}}\' > state/heartbeat.json')
        tmp, r, avisos, llamadas = self._lanzar(900, sleep_sh=otra, desfase_desde=2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(llamadas, 1)
        self.assertIn("otra pasada ya decidió", r.stdout)
        self.assertNotIn("❌", avisos)

    def test_reintento_que_llega_tarde_se_descarta(self):
        tmp, r, avisos, llamadas = self._lanzar(6 * 3600)   # p. ej. el Mac estuvo suspendido
        self.assertEqual(r.returncode, 1)
        self.assertEqual(llamadas, 1)
        self.assertIn("llegó tarde", avisos)

    def test_otro_fallo_avisa_ya_y_no_reintenta(self):
        sh = (RAIZ / "scripts" / "run_daily.sh").read_text()
        self.assertIn('BIWENGER_REINTENTO=1 exec', sh)
        self.assertIn('[ -z "${BIWENGER_REINTENTO:-}" ] && [ "$MODE" != "on-demand" ]', sh)
        self.assertIn("❌ El agente no ha podido decidir hoy", sh)


class Auditoria20261210(unittest.TestCase):
    def test_hora_malformada_no_revienta(self):
        for t in ("resets 1:99pm", "resets 13pm", "resets 0am", "resets Feb 30, 1pm", "resets Xyz 3, 1pm"):
            self.assertIsNone(common.hora_de_reinicio(t, A_LAS_13), t)
        self.assertIsNone(common.limite_de_uso({**REAL, "result": "hit your limit · resets 1:99pm"})["reinicio"])

    def test_un_log_raro_no_tumba_el_aviso(self):
        import watch
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / "logs").mkdir()
        (tmp / "heartbeat.json").write_text(json.dumps({"decision": {"ts": time.time() - 30 * 3600}}))
        # Antes de la auditoría esto lanzaba ValueError y watch.py no mandaba ningún aviso.
        (tmp / "logs" / "claude-2026-12-09.json").write_text(
            json.dumps({**REAL, "result": "You've hit your session limit · resets 1:99pm"}))
        with mock.patch.object(watch, "STATE", tmp), mock.patch.object(watch, "LOGS", tmp / "logs"):
            texto = watch.aviso_latido()
        self.assertIn("30h", texto)
        self.assertIn("sin cupo", texto)
        (tmp / "logs" / "claude-2026-12-09.json").write_text("[1, 2]")   # JSON válido pero no dict
        with mock.patch.object(watch, "STATE", tmp), mock.patch.object(watch, "LOGS", tmp / "logs"):
            self.assertIn("30h", watch.aviso_latido())

    def test_el_error_se_registra_censurado(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        log = tmp / "c.json"
        log.write_text(json.dumps({**REAL, "result": "fallo con sk-ant-oat01-SECRETO123\ny otra linea"}))
        r = subprocess.run([sys.executable, str(RAIZ / "scripts" / "explain_claude_log.py"), str(log)],
                           capture_output=True, text=True)
        self.assertNotIn("sk-ant", r.stdout)
        self.assertIn("[oculto] y otra linea", r.stdout)


if __name__ == "__main__":
    unittest.main()
