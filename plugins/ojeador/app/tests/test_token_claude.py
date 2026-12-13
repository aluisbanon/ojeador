"""Token propio de Claude: se pasa a `claude -p`, no se mezcla con otros proyectos y avisa si cae."""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import common  # noqa: E402


class TokenClaude(unittest.TestCase):
    def test_token_propio_va_al_entorno(self):
        with mock.patch.object(common, "keychain", return_value="tok- prue\nba") as k:
            env = common.entorno_claude()
        k.assert_called_with("ojeador-claude-token")
        self.assertEqual(env["CLAUDE_CODE_OAUTH_TOKEN"], "tok-prueba")
        self.assertEqual(env["CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"], "1")

    def test_sin_token_usa_la_sesion_normal(self):
        with mock.patch.object(common, "keychain", return_value=None), \
             mock.patch.dict("os.environ", {"HOME": "/x"}, clear=True):
            self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", common.entorno_claude())

    def test_detecta_el_error_real(self):
        self.assertTrue(common.fallo_de_sesion("Failed to authenticate: OAuth session expired and could not be refreshed"))
        self.assertFalse(common.fallo_de_sesion('{"result": "Ficha a Pedri"}'))

    def test_errores_sin_secretos(self):
        t = common.censurar("x sk-ant-oat01-AbC_d-123 y 1234567890:AAH" + "a" * 33)
        self.assertNotIn("sk-ant", t)
        self.assertNotIn("AAH", t)

    def test_el_diario_exporta_el_token(self):
        sh = (Path(__file__).resolve().parent.parent / "scripts" / "run_daily.sh").read_text()
        self.assertIn("export CLAUDE_CODE_OAUTH_TOKEN", sh)
        self.assertIn("from common import token_claude", sh)
        r = subprocess.run(["bash", "-n", str(Path(__file__).resolve().parent.parent / "scripts" / "run_daily.sh")])
        self.assertEqual(r.returncode, 0)


class Auditoria20261119(unittest.TestCase):
    def test_claude_no_lee_claves(self):
        prohibido = common.herramientas_prohibidas().split(",")
        for regla in ("Read(./skill/.env)", "Read(./state/secrets.env)", "Read(./skill/.token_cache.json)",
                      "Grep(./skill/.env)", "Read(~/.ssh/**)", "Read(~/.aws/**)"):
            self.assertIn(regla, prohibido)

    def test_huella_distingue_alineaciones_y_ofertas(self):
        import telegram_bridge as T
        a = {"type": "lineup", "formation": "4-3-3", "players": [1, 2, 3], "captain": 1}
        self.assertNotEqual(T._huella(a), T._huella({**a, "players": [1, 2, 4]}))
        self.assertNotEqual(T._huella(a), T._huella({**a, "captain": 2}))
        o = {"type": "respond_offer", "offer_id": 7, "accept": True}
        self.assertNotEqual(T._huella(o), T._huella({**o, "accept": False}))

    def test_diario_no_reutiliza_plan_viejo(self):
        sh = (Path(__file__).resolve().parent.parent / "scripts" / "run_daily.sh").read_text()
        self.assertIn('PLAN_ANTES="$(stat -f %m state/plan-latest.json', sh)
        self.assertIn('[ "$CLAUDE_RC" -ne 0 ] || [ "$PLAN_DESPUES" = "$PLAN_ANTES" ]', sh)
        self.assertIn('--disallowed-tools "$DISALLOWED"', sh)


if __name__ == "__main__":
    unittest.main()
