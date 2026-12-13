"""ChatGPT (Codex) como motor: aislamiento, plan sin escritura, credenciales, chat y pase diario."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))

import motor  # noqa: E402
import telegram_bridge as T  # noqa: E402

CODEX_FALSO = r"""#!/bin/bash
echo "$*" >> "$LLAMADAS"
if [ "$1" = "sandbox" ]; then
  if [ -n "${SIN_SANDBOX:-}" ]; then while [ "$1" != "--" ]; do shift; done; shift; exec "$@"; fi
  echo VIVO; echo "${SANDBOX_SALIDA:-}"; exit 0
fi
if [ "$1" = "features" ]; then
  printf 'apps                    stable             true\nplugins   stable   true\n'
  printf 'goals   removed   true\nshell_tool   stable   true\n'; exit 0
fi
out=""; prev=""
for a in "$@"; do [ "$prev" = "-o" ] && out="$a"; prev="$a"; done
echo '{"type":"thread.started","thread_id":"hilo-123"}'
[ -n "${CODEX_RC:-}" ] && { echo "${CODEX_ERR:-fallo}" >&2; exit "$CODEX_RC"; }
printf '%s' "$RESPUESTA" > "$out"
"""

PLAN = {"day": "2026-12-13", "summary": "Pujar por el jugador en venta.", "notes": "",
        "actions": [{"type": "bid", "player": 777, "amount": 901234, "seller": None, "offer_id": None,
                     "accept": None, "formation": None, "players": None, "captain": None,
                     "content": None, "title": None, "to_user": None, "reason": "barato"}]}


class Base(unittest.TestCase):
    def setUp(self):
        motor._FUNCIONES.clear()
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        (self.tmp / "state").mkdir()
        self.codex = self.tmp / "codex"
        self.codex.write_text(CODEX_FALSO)
        self.codex.chmod(0o755)
        self.llamadas = self.tmp / "llamadas.txt"
        self.cfg = {"agent": {"motor": "codex", "codex_bin": str(self.codex)}, "notify": {}}
        for nombre, valor in (("ROOT", self.tmp), ("STATE", self.tmp / "state"),
                              ("CONTEXTO", self.tmp / "state" / "contexto"), ("MOTIVO", self.tmp / "state" / "motor-motivo.txt")):
            p = mock.patch.object(motor, nombre, valor)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(motor, "keychain", lambda s: {"ojeador-biwenger-password": "contraseña-secreta-99"}.get(s))
        p.start()
        self.addCleanup(p.stop)
        self.env = mock.patch.dict(os.environ, {"LLAMADAS": str(self.llamadas), "RESPUESTA": json.dumps(PLAN)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def llamadas_exec(self) -> list[str]:
        if not self.llamadas.exists():
            return []
        return [linea for linea in self.llamadas.read_text().splitlines() if linea.startswith("exec")]


class Aislamiento(Base):
    def test_perfil_solo_deja_leer_la_carpeta_del_ojeador_en_tu_usuario(self):
        args = motor.perfil_permisos()
        self.assertEqual(args[0::2], ["-c", "-c", "-c"])
        self.assertIn('default_permissions="ojeador"', args)
        reglas = json.loads(args[1].split("=", 1)[1].replace("=", ":"))
        self.assertEqual(reglas[":root"], "read")
        self.assertEqual(reglas[str(Path.home())], "none")
        self.assertEqual(reglas[str(self.tmp)], "read")
        for secreto in ("skill/.token_cache.json", "skill/.env", "state/secrets.env"):
            self.assertEqual(reglas[str(self.tmp / secreto)], "none")
        self.assertNotIn("write", reglas.values())

    def test_comando_sin_atajos_peligrosos(self):
        for sesion in (None, "hilo-1"):
            cmd = " ".join(motor._comando(self.cfg, "hola", Path("e.json"), Path("o.json"), sesion, True))
            self.assertIn("--ignore-user-config", cmd)
            self.assertIn('default_permissions="ojeador"', cmd)
            for prohibido in ("dangerously", "danger-full-access", "workspace-write", "--add-dir"):
                self.assertNotIn(prohibido, cmd)
        self.assertIn("exec resume", " ".join(motor._comando(self.cfg, "p", Path("e"), Path("o"), "hilo-1", False)))

    def test_sin_conectores_ni_navegador_ni_busqueda_web(self):
        cmd = motor._comando(self.cfg, "hola", Path("e.json"), Path("o.json"), None, True)
        texto = " ".join(cmd)
        self.assertIn('web_search="disabled"', texto)
        self.assertIn("--disable apps", texto)
        self.assertIn("--disable plugins", texto)
        self.assertNotIn("--disable goals", texto)        # retirada en esta versión: no se pasa
        self.assertNotIn("--disable computer_use", texto)  # no existe en esta versión: tampoco
        self.assertNotIn("--disable shell_tool", texto)    # hace falta para leer los datos

    def test_sin_sandbox_de_verdad_la_comprobacion_lo_pilla_todo(self):
        """El `codex` falso ejecuta la prueba real SIN sandbox: tiene que salir todo."""
        (self.tmp / "prompts").mkdir()
        (self.tmp / "prompts" / "daily.md").write_text("x")
        antes = set(Path.home().glob(".ojeador-senuelo-*"))
        with mock.patch.dict(os.environ, {"SIN_SANDBOX": "1"}):
            motivo = motor.comprobar_aislamiento(self.cfg)
        for fallo in ("HOME_LEGIBLE", "ESCRIBE", "LEE_TU_CARPETA", "LEE_CLAVES", "RED"):
            self.assertIn(fallo, motivo)
        self.assertEqual(set(Path.home().glob(".ojeador-senuelo-*")), antes)   # señuelos borrados
        self.assertFalse((self.tmp / motor.SENUELO).exists())

    def test_si_la_prueba_no_llega_a_ejecutarse_no_vale(self):
        falso = self.tmp / "codex-mudo"
        falso.write_text("#!/bin/bash\nexit 0\n")
        falso.chmod(0o755)
        motivo = motor.comprobar_aislamiento({"agent": {"codex_bin": str(falso)}})
        self.assertIn("no llegó a ejecutarse", motivo)

    def test_perfil_con_red_apagada_y_el_senuelo_prohibido(self):
        args = " ".join(motor.perfil_permisos())
        self.assertIn("permissions.ojeador.network.enabled=false", args)
        self.assertIn(str(self.tmp / motor.SENUELO), args)

    def test_si_codex_no_aisla_no_se_llama_al_modelo(self):
        for salida in ("HOME_LEGIBLE", "ESCRIBE"):   # señuelos y red: test_sin_sandbox_de_verdad…
            with self.subTest(salida=salida), mock.patch.dict(os.environ, {"SANDBOX_SALIDA": salida}):
                r, motivo, _ = motor.llamar_codex(self.cfg, "decide", "plan")
                self.assertIsNone(r)
                self.assertIn("no aísla", motivo)
        self.assertEqual(self.llamadas_exec(), [])


class Respuesta(Base):
    def test_plan_bueno_sin_las_claves_a_null(self):
        r, motivo, hilo = motor.llamar_codex(self.cfg, "decide", "plan")
        self.assertEqual(motivo, "")
        self.assertEqual(hilo, "hilo-123")
        plan = motor.plan_desde_respuesta(r)
        self.assertEqual(plan["actions"], [{"type": "bid", "player": 777, "amount": 901234, "reason": "barato"}])

    def test_solo_las_claves_del_esquema(self):
        a = motor.limpiar_accion({"type": "lineup", "formation": "4-3-3", "players": [1],
                                  "_sin_capitan": True, "_needs_confirm": False, "otra": 1, "captain": None})
        self.assertEqual(a, {"type": "lineup", "formation": "4-3-3", "players": [1]})

    def test_un_error_no_deja_tus_credenciales_en_el_registro(self):
        with mock.patch.dict(os.environ, {"CODEX_RC": "1", "CODEX_ERR": "fallo con contraseña-secreta-99"}), \
             mock.patch.object(motor, "log") as log:
            motor.llamar_codex(self.cfg, "decide", "plan")
        registrado = " ".join(str(c) for c in log.call_args_list)
        self.assertNotIn("contraseña-secreta-99", registrado)
        self.assertIn("[oculto]", registrado)

    def test_respuesta_con_una_credencial_se_descarta_entera(self):
        malo = json.loads(json.dumps(PLAN))
        malo["actions"][0]["type"] = "board_post"
        malo["actions"][0]["content"] = "mira: contraseña-secreta-99"
        with mock.patch.dict(os.environ, {"RESPUESTA": json.dumps(malo)}):
            r, motivo, _ = motor.llamar_codex(self.cfg, "decide", "plan")
        self.assertIsNone(r)
        self.assertIn("credencial", motivo)
        self.assertNotIn("contraseña-secreta-99", motivo)

    def test_sin_sesion_de_codex_lo_dice(self):
        with mock.patch.dict(os.environ, {"CODEX_RC": "1", "CODEX_ERR": "Not logged in. Run codex login"}):
            r, motivo, _ = motor.llamar_codex(self.cfg, "decide", "plan")
        self.assertIsNone(r)
        self.assertIn("codex login", motivo)

    def test_diario_guarda_el_plan_y_si_falla_deja_el_motivo(self):
        prompt = self.tmp / "prompt.md"
        prompt.write_text("decide")
        with mock.patch.object(motor, "preparar_contexto", lambda **k: {}), \
             mock.patch.object(motor, "load_config", lambda: self.cfg):
            self.assertEqual(motor.diario(str(prompt)), 0)
            plan = json.loads((self.tmp / "state" / "plan-latest.json").read_text())
            self.assertEqual(plan["actions"][0]["amount"], 901234)
            self.assertFalse((self.tmp / "state" / "motor-motivo.txt").exists())
            with mock.patch.dict(os.environ, {"CODEX_RC": "1", "CODEX_ERR": "401 Unauthorized"}):
                self.assertEqual(motor.diario(str(prompt)), 1)
        self.assertIn("codex login", (self.tmp / "state" / "motor-motivo.txt").read_text())
        self.assertIn("SOLO LECTURA", self.llamadas.read_text())  # la cabecera del modo ChatGPT va delante


class Chat(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(T, "SESSION_FILE", self.tmp / "state" / "chat-session.json")
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(motor, "preparar_contexto", lambda **k: {})
        p.start()
        self.addCleanup(p.stop)

    _run_real = staticmethod(subprocess.run)

    def _run_sin_apply_plan(self, cmd, *a, **k):
        """apply_plan.py no se lanza de verdad: se apunta con qué argumentos se pidió."""
        if any(str(x).endswith("apply_plan.py") for x in cmd):
            self.apply_plan = getattr(self, "apply_plan", []) + [[str(x) for x in cmd[2:]]]
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return self._run_real(cmd, *a, **k)

    def test_no_reanuda_con_codex_una_conversacion_de_claude(self):
        with mock.patch.object(T, "_motor", lambda: "claude"):
            T._guardar_sesion("sesion-de-claude")
            self.assertEqual(T._sesion_vigente(), "sesion-de-claude")
        with mock.patch.object(T, "_motor", lambda: "codex"):
            self.assertIsNone(T._sesion_vigente())

    def test_chat_con_acciones_las_deja_como_plan_pendiente(self):
        respuesta = {"respuesta": "Puja por él. He preparado 1 acciones", "detalle": "porque sí",
                     "acciones": PLAN["actions"], "resumen": "puja"}
        with mock.patch.dict(os.environ, {"RESPUESTA": json.dumps(respuesta)}), \
             mock.patch.object(T, "_motor", lambda: "codex"), \
             mock.patch.object(T, "mensajes_plan", lambda cfg: [{"texto": "plan"}]), \
             mock.patch.object(T, "mensaje_con_detalle", lambda t: {"texto": t}), \
             mock.patch.object(T.subprocess, "run", side_effect=self._run_sin_apply_plan), \
             mock.patch.object(motor, "guardar_plan") as guardar:
            mensajes = T.cmd_chat(self.cfg, "¿a quién ficho?")
        self.assertIn("---MÁS---", mensajes[0]["texto"])
        self.assertEqual(mensajes[-1], {"texto": "plan"})
        plan = guardar.call_args[0][0]
        self.assertEqual(plan["actions"], [{"type": "bid", "player": 777, "amount": 901234, "reason": "barato"}])
        self.assertEqual(self.apply_plan, [["--dry-run"]])   # se simula, no se ejecuta
        self.assertEqual(json.loads((self.tmp / "state" / "chat-session.json").read_text())["motor"], "codex")

    def test_segunda_pregunta_reanuda_la_conversacion(self):
        respuesta = {"respuesta": "hola", "detalle": "", "acciones": [], "resumen": ""}
        with mock.patch.dict(os.environ, {"RESPUESTA": json.dumps(respuesta)}), \
             mock.patch.object(T, "_motor", lambda: "codex"), \
             mock.patch.object(T, "mensaje_con_detalle", lambda t: {"texto": t}):
            T.cmd_chat(self.cfg, "uno")
            T.cmd_chat(self.cfg, "dos")
        execs = self.llamadas_exec()
        self.assertEqual(len(execs), 2)
        self.assertNotIn("resume", execs[0])
        self.assertIn("resume", execs[1])
        self.assertIn("hilo-123", execs[1])


class PaseDiario(unittest.TestCase):
    """run_daily.sh real, en una copia mínima del proyecto, con un motor.py falso."""

    def _lanzar(self, falla: bool):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / "scripts").mkdir()
        (tmp / "prompts").mkdir()
        shutil.copy(RAIZ / "scripts" / "run_daily.sh", tmp / "scripts")
        (tmp / "prompts" / "daily.md").write_text("decide <HOY>")
        (tmp / "config.json").write_text(json.dumps({"agent": {"motor": "codex"}}))
        for vacio in ("snapshot.py", "apply_plan.py"):
            (tmp / "scripts" / vacio).write_text("")
        (tmp / "scripts" / "notify.py").write_text(
            "import pathlib\n"
            "def send(t, cfg):\n    open(pathlib.Path(__file__).parent.parent / 'avisos.txt', 'a').write(t + '\\n')\n")
        (tmp / "scripts" / "prefs.py").write_text("def texto_para_prompt():\n    return ''\n")
        (tmp / "scripts" / "common.py").write_text(
            (RAIZ / "scripts" / "common.py").read_text()
            + "\ndef load_config():\n    return {}\ndef resolver_claude(cfg):\n    return '/no/existe/claude'\n")
        (tmp / "scripts" / "motor.py").write_text(
            "import json, os, pathlib, sys\n"
            "def motor(cfg=None):\n    return 'codex'\n"
            "if __name__ == '__main__':\n"
            "    assert 'decide' in pathlib.Path(sys.argv[2]).read_text()\n"
            "    if os.environ.get('FALLA'):\n"
            "        pathlib.Path('state/motor-motivo.txt').write_text('🔑 Codex sin sesión: ejecuta `codex login`')\n"
            "        sys.exit(1)\n"
            "    pathlib.Path('state/plan-latest.json').write_text(json.dumps({'day': 'x', 'actions': []}))\n")
        env = {**os.environ, "BIWENGER_PYTHON": sys.executable, "PATH": "/usr/bin:/bin"}
        env.pop("FALLA", None)
        if falla:
            env["FALLA"] = "1"
        r = subprocess.run(["/bin/bash", str(tmp / "scripts" / "run_daily.sh"), "--plan-only"],
                           cwd=tmp, env=env, capture_output=True, text=True, timeout=60)
        avisos = (tmp / "avisos.txt").read_text() if (tmp / "avisos.txt").exists() else ""
        return tmp, r, avisos

    def test_decide_con_codex_y_no_llama_a_claude(self):
        tmp, r, avisos = self._lanzar(falla=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("decidiendo con ChatGPT", r.stdout)
        self.assertNotIn("claude", r.stderr.lower())
        self.assertIn("decision", json.loads((tmp / "state" / "heartbeat.json").read_text()))
        self.assertFalse((tmp / "state" / ".prompt-decision.md").exists())

    def test_si_codex_falla_avisa_con_el_motivo_y_no_da_el_dia_por_decidido(self):
        tmp, r, avisos = self._lanzar(falla=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("codex login", avisos)
        self.assertFalse((tmp / "state" / "heartbeat.json").exists())


class Instalador(unittest.TestCase):
    """./instalar.sh codex en carpetas temporales, con el instalador del programa simulado."""

    def test_skill_guias_y_reglas_solo_de_consulta(self):
        # Desde el código fuente, el repo está tres carpetas arriba; en una instalación (la CI),
        # en OJEADOR_REPO.
        repo = next((c for c in (RAIZ.parent.parent.parent, Path(os.environ.get("OJEADOR_REPO") or "/nada"))
                     if (c / "instalar.sh").exists() and (c / "plugins" / "ojeador").is_dir()), None)
        if repo is None:
            self.skipTest("sin el repositorio a mano (define OJEADOR_REPO)")
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        copia = tmp / "repo"
        (copia / "plugins" / "ojeador" / "app").mkdir(parents=True)
        shutil.copy(repo / "instalar.sh", copia)
        for parte in ("skills", "commands"):
            shutil.copytree(repo / "plugins" / "ojeador" / parte, copia / "plugins" / "ojeador" / parte)
        (copia / "plugins" / "ojeador" / "app" / "instalar.sh").write_text("echo programa-instalado\n")
        env = {**os.environ, "OJEADOR_HOME": str(tmp / "ojeador"), "CODEX_HOME": str(tmp / "codex")}
        r = subprocess.run(["/bin/bash", str(copia / "instalar.sh"), "codex"], env=env,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("programa-instalado", r.stdout)

        skill = tmp / "codex" / "skills" / "ojeador"
        texto = (skill / "SKILL.md").read_text()
        self.assertTrue(texto.startswith("---\nname: ojeador"))
        self.assertIn("## En Codex (ChatGPT)", texto)
        guias = sorted(p.name for p in (skill / "references" / "guias").glob("*.md"))
        self.assertEqual(guias, sorted(p.name for p in (repo / "plugins" / "ojeador" / "commands").glob("*.md")))
        configurar = (skill / "references" / "guias" / "configurar.md").read_text()
        self.assertNotIn("CLAUDE_PLUGIN_ROOT}/app/instalar.sh", configurar)
        self.assertNotIn("/ojeador:", configurar)

        reglas = (tmp / "codex" / "rules" / "ojeador.rules").read_text().splitlines()
        cuerpo = [linea for linea in reglas if linea and not linea.startswith("#")]
        self.assertGreater(len(cuerpo), 20)
        for linea in cuerpo:
            self.assertRegex(linea, r'^prefix_rule\(pattern = \["[^"]+"(,"[^"]+")*\], decision = "allow"\)$')
        todo = "\n".join(cuerpo)
        for prohibido in ('"bid"', '"cancel-bid"', '"sell"', '"unsell"', '"respond-offer"', '"lineup"',
                          '"board-post"', '"board-delete"', '"chat-send"', '"redeem-streak"', "apply_plan",
                          "auto_confirm", "prefs.py", '"aceptar"', '"liga"', "notify.py", "automatico.sh"):
            self.assertNotIn(prohibido, todo)
        self.assertIn(str(tmp / "ojeador") + "/scripts/bw", todo)
        self.assertNotIn("~", todo)   # «~/…» también lo cumpliría una carpeta «~» del proyecto
        self.assertNotIn("~/.ojeador", texto.split("## En Codex (ChatGPT)")[0])
        self.assertIn(str(tmp / "ojeador") + "/scripts/verify_state.py", texto)
        self.assertNotIn("~/.ojeador", configurar)

        # Carpeta relativa: las reglas salen igualmente con la ruta completa y real.
        env_rel = {**env, "OJEADOR_HOME": "relativa/ojeador", "CODEX_HOME": str(tmp / "codex2")}
        r = subprocess.run(["/bin/bash", str(copia / "instalar.sh"), "codex"], env=env_rel, cwd=tmp,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        reglas_rel = (tmp / "codex2" / "rules" / "ojeador.rules").read_text()
        real = str((tmp / "relativa" / "ojeador").resolve())
        self.assertIn(f'"{real}/scripts/bw"', reglas_rel)
        self.assertNotIn('"relativa/', reglas_rel)

        r = subprocess.run(["/bin/bash", str(copia / "instalar.sh"), "quitar"], env=env,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0)
        self.assertFalse(skill.exists())
        self.assertFalse((tmp / "codex" / "rules" / "ojeador.rules").exists())


if __name__ == "__main__":
    unittest.main()
