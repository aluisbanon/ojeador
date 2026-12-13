"""Reglas de la liga: cuáles no se han probado y que nunca se guarde el código de invitación."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from reglas_liga import PROBADO, reglas_de, sin_probar  # noqa: E402


def liga(**cambios):
    ajustes = {k: v for k, (_, v, _) in PROBADO.items() if k not in ("scoreID", "type")}
    ajustes |= {"secret": "CODIGO-DE-INVITACION", "description": "x"}
    data = {"id": 1, "scoreID": 1, "type": "normal", "settings": ajustes}
    for k, v in cambios.items():
        (data if k in ("scoreID", "type") else ajustes)[k] = v
    return {"data": data}


class ReglasLiga(unittest.TestCase):
    def test_liga_como_la_probada_no_avisa(self):
        self.assertEqual(sin_probar(reglas_de(liga())), [])

    def test_avisa_de_lo_distinto_en_palabras(self):
        avisos = sin_probar(reglas_de(liga(clause="enabled", scoreID=5, maximumBid="balance")))
        self.assertEqual(len(avisos), 3)
        self.assertTrue(any(a.startswith("Cláusulas: enabled (probado con: desactivadas)") for a in avisos))
        self.assertTrue(any(a.startswith("Sistema de puntos: 5") for a in avisos))

    def test_nunca_guarda_el_codigo_de_invitacion(self):
        reglas = reglas_de(liga())
        self.assertNotIn("secret", reglas)
        self.assertNotIn("CODIGO-DE-INVITACION", repr(reglas))

    def test_sin_datos_no_inventa_avisos(self):
        self.assertEqual(sin_probar(reglas_de({})), [])


try:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skill" / "scripts"))
    from biwenger_client import BiwengerClient  # necesita requests (el Python del venv)
except ImportError:  # pragma: no cover
    BiwengerClient = None


@unittest.skipIf(BiwengerClient is None, "sin requests: se prueba con el Python del venv")
class ClienteReglas(unittest.TestCase):
    def test_el_cliente_quita_el_codigo_de_invitacion(self):
        class Falso:
            league_id = 1

            def _request(self, metodo, url, params=None):
                return liga()

        salida = BiwengerClient.get_league_settings(Falso())
        self.assertNotIn("CODIGO-DE-INVITACION", repr(salida))
        self.assertEqual(salida["data"]["settings"]["clause"], "disabled")
        self.assertEqual(salida["data"]["scoreID"], 1)


if __name__ == "__main__":
    unittest.main()
