"""Hallazgos de la auditoría del 2026-12-13 al añadir ChatGPT (Codex), que valen para los dos motores."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))
sys.path.insert(0, str(RAIZ / "skill" / "scripts"))
import apply_plan as A  # noqa: E402
import common  # noqa: E402

try:
    import biwenger_client as B  # necesita requests (el Python del venv)
except ImportError:  # pragma: no cover
    B = None

G = {"allowed_actions": ["respond_offer", "lineup", "bid"], "confirm_above_eur": 10_000_000,
     "max_actions_per_run": 5}


class CamposInternosDelPlan(unittest.TestCase):
    def test_el_plan_no_puede_traer_campos_internos(self):
        ventas = {"plantilla": 20, "ofertas": {7: {"players": [5], "amount": 20_000_000}},
                  "valores": {5: 19_000_000}, "estados": {}}
        ok, _ = A.validate([{"type": "respond_offer", "offer_id": 7, "accept": True,
                             "_needs_confirm": False, "_amount": 1, "_sin_capitan": True}],
                           G, 1_000_000, ventas=ventas)
        self.assertTrue(ok[0]["_needs_confirm"])
        self.assertEqual(ok[0]["_amount"], 20_000_000)
        self.assertNotIn("_sin_capitan", ok[0])


class ClaudeNoLeeLasClavesDeCodex(unittest.TestCase):
    def test_codex_prohibido(self):
        self.assertIn("Read(~/.codex/**)", common.herramientas_prohibidas())


class BwSinCodigoConLaRuta(unittest.TestCase):
    def test_la_ruta_va_como_argumento(self):
        bw = (RAIZ / "scripts" / "bw").read_text()
        self.assertNotIn('"\'"$ROOT"\'"', bw)
        self.assertIn('sys.argv[1]+"/scripts"', bw)


@unittest.skipIf(B is None, "sin requests: se prueba con el Python del venv")
class RutasDeLaApi(unittest.TestCase):
    def test_identificadores_limpios(self):
        for bueno in ("lamine-yamal", "34127", 34127, "roundPoints", "2026"):
            self.assertEqual(B._seg(bueno), str(bueno))
        for malo in ("../../messages/auth-token", "a/b", "x?y=1", "x#y", "..", ".", "", "a b"):
            with self.assertRaises(ValueError, msg=malo):
                B._seg(malo)

    def test_request_no_envia_rutas_con_puntos(self):
        cliente = B.BiwengerClient.__new__(B.BiwengerClient)
        for url in (f"{B.BASE_URL}/owners/history/../../messages/auth-token",
                    f"{B.BASE_URL}/owners/history/%2e%2e/x"):
            with self.assertRaises(ValueError):
                cliente._request("GET", url)


if __name__ == "__main__":
    unittest.main()
