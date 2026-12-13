"""Instalación nueva o cambio de liga: el recolector recorre el tablón entero (13-dic)."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "skill" / "scripts"))
try:
    import ledger_harvester as H  # necesita requests (el Python del venv)
except ImportError:  # pragma: no cover
    H = None


def evento(i):
    return {"type": "transfer", "date": 1_700_000_000 + i,
            "content": [{"player": 100 + i, "amount": 1_000_000 + i, "from": {"id": 1}, "to": {"id": 2}}]}


class ClienteFalso:
    liga = 555
    tablon = [evento(i) for i in range(120)]   # 3 páginas de 50 (la última, corta)

    def __init__(self):
        self.league_id = ClienteFalso.liga
        self.paginas = 0
        self.home = 0

    def get_account(self):
        return {}

    def get_board_page(self, offset, limit):
        self.paginas += 1
        return {"data": self.tablon[offset:offset + limit]}

    def get_home(self):
        self.home += 1
        return {"data": {"league": {"board": self.tablon[-8:]}}}


@unittest.skipIf(H is None, "sin requests: se prueba con el Python del venv")
class HistoricoCompleto(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        (self.tmp / "data").mkdir()
        for nombre, valor in (("LEDGER_PATH", self.tmp / "data" / "ledger.json"),
                              ("LOG_DIR", self.tmp / "logs"), ("LOCK_PATH", self.tmp / "logs" / ".lock")):
            p = mock.patch.object(H, nombre, valor)
            p.start()
            self.addCleanup(p.stop)
        self.clientes = []

        def fabrica():
            c = ClienteFalso()
            self.clientes.append(c)
            return c
        p = mock.patch.object(H, "BiwengerClient", fabrica)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(H.sys, "argv", ["ledger_harvester.py"])
        p.start()
        self.addCleanup(p.stop)
        ClienteFalso.liga = 555

    def ledger(self):
        return json.loads((self.tmp / "data" / "ledger.json").read_text())

    def test_instalacion_nueva_recorre_el_tablon_entero(self):
        self.assertEqual(H.main(), 0)
        self.assertEqual(self.clientes[-1].paginas, 3)
        self.assertEqual(self.ledger()["backfill"]["league_id"], 555)
        self.assertGreater(len(self.ledger()["entries"]), 8)   # más que la ventana de /home

    def test_despues_solo_mira_lo_nuevo(self):
        H.main()
        H.main()
        self.assertEqual(self.clientes[-1].paginas, 0)
        self.assertEqual(self.clientes[-1].home, 1)

    def test_cambio_de_liga_empieza_de_cero_y_guarda_el_anterior(self):
        H.main()
        ClienteFalso.liga = 777
        H.main()
        self.assertEqual(self.ledger()["backfill"]["league_id"], 777)
        self.assertEqual(self.clientes[-1].paginas, 3)
        guardado = json.loads((self.tmp / "data" / "ledger-liga-555.json").read_text())
        self.assertEqual(guardado["backfill"]["league_id"], 555)


if __name__ == "__main__":
    unittest.main()
