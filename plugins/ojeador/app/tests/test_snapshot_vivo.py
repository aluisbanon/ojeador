"""De madrugada no hay foto del día: apply_plan saca una completa antes de validar,
y si sale incompleta no ejecuta nada."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import apply_plan as A  # noqa: E402
import common  # noqa: E402

BUENO = {"status": 200, "data": {"status": {"maximumBid": 25_000_000}}}
CFG = {"snapshot": {"commands": {k: f"{k}.json" for k in A.IMPRESCINDIBLES}}}


class FotoDelDia(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.hoy = Path(self.tmp.name) / "hoy"
        self.orig = (common.snapshot_dir, subprocess.run, A.log, A.SNAPSHOT_LOCK, A.RUN_LOCK)
        common.snapshot_dir = lambda day=None: self.hoy
        A.SNAPSHOT_LOCK = Path(self.tmp.name) / ".snapshot.lock"
        A.RUN_LOCK = Path(self.tmp.name) / ".run.lock"
        A.log = lambda *a, **k: None
        self.lanzado = 0

    def tearDown(self):
        common.snapshot_dir, subprocess.run, A.log, A.SNAPSHOT_LOCK, A.RUN_LOCK = self.orig
        self.tmp.cleanup()

    def _falso_snapshot(self, escribe: dict, rc: int = 0):
        def run(*a, **k):
            self.lanzado += 1
            self.hoy.mkdir(exist_ok=True)
            for nombre, datos in escribe.items():
                (self.hoy / f"{nombre}.json").write_text(json.dumps(datos))
            return subprocess.CompletedProcess(a, rc, "", "")
        subprocess.run = run

    def _escribir(self, datos: dict):
        self.hoy.mkdir(exist_ok=True)
        for nombre, d in datos.items():
            (self.hoy / f"{nombre}.json").write_text(json.dumps(d))

    def test_con_foto_no_saca_otra(self):
        self._escribir({k: BUENO for k in A.IMPRESCINDIBLES})
        self._falso_snapshot({})
        self.assertTrue(A.asegurar_snapshot_de_hoy(CFG))
        self.assertEqual(self.lanzado, 0)

    def test_sin_foto_la_saca_y_valida_con_ella(self):
        self._falso_snapshot({k: BUENO for k in A.IMPRESCINDIBLES})
        self.assertTrue(A.asegurar_snapshot_de_hoy(CFG))
        self.assertEqual(self.lanzado, 1)
        self.assertEqual(A.read_max_bid(CFG), 25_000_000)

    def test_foto_incompleta_no_ejecuta_nada(self):
        self._falso_snapshot({"market": BUENO, "team": BUENO, "home": {"_raw": "error 500"},
                              "season": {"status": 200, "error": "x"}})   # 200 pero sin datos
        self.assertFalse(A.asegurar_snapshot_de_hoy(CFG))
        self.assertFalse(A.SNAPSHOT_LOCK.exists())

    def test_foto_parcial_de_antes_se_vuelve_a_sacar(self):
        self._escribir({"market": BUENO})             # una captura anterior a medias
        self._falso_snapshot({k: BUENO for k in A.IMPRESCINDIBLES})
        self.assertTrue(A.asegurar_snapshot_de_hoy(CFG))
        self.assertEqual(self.lanzado, 1)

    def test_con_la_pasada_diaria_en_marcha_no_captura_y_sigue_como_siempre(self):
        A.RUN_LOCK.mkdir()
        self._escribir({"market": BUENO})
        self._falso_snapshot({k: BUENO for k in A.IMPRESCINDIBLES})
        self.assertTrue(A.asegurar_snapshot_de_hoy(CFG))
        self.assertEqual(self.lanzado, 0)

    def test_dos_capturas_a_la_vez(self):
        A.SNAPSHOT_LOCK.mkdir()
        self._falso_snapshot({k: BUENO for k in A.IMPRESCINDIBLES})
        self.assertFalse(A.asegurar_snapshot_de_hoy(CFG))
        self.assertEqual(self.lanzado, 0)
        self.assertFalse(A.asegurar_snapshot_de_hoy(CFG))

    def test_snapshot_fallido_no_ejecuta_nada(self):
        self._falso_snapshot({}, rc=2)
        self.assertFalse(A.asegurar_snapshot_de_hoy(CFG))


if __name__ == "__main__":
    unittest.main()
