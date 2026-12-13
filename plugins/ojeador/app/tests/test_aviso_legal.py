"""El aviso legal y el modo prudente frenan cualquier escritura en la cuenta."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))
sys.path.insert(0, str(RAIZ / "skill" / "scripts"))

import common  # noqa: E402

try:
    import biwenger_client as bc  # noqa: E402
except ImportError:  # sin requests (python del sistema): se prueba solo common
    bc = None


class AvisoLegal(unittest.TestCase):
    def cfg(self, aceptado, dry_run):
        return {"aviso_legal": {"aceptado": aceptado, "version": common.AVISO_LEGAL_VERSION if aceptado else None},
                "guardrails": {"dry_run": dry_run}}

    def test_modo_prudente(self):
        self.assertTrue(common.modo_prudente(self.cfg(None, False)))        # sin aceptar
        self.assertTrue(common.modo_prudente(self.cfg("2026-11-14", True)))  # dry_run
        self.assertFalse(common.modo_prudente(self.cfg("2026-11-14", False)))

    def test_version_vieja_no_vale(self):
        cfg = {"aviso_legal": {"aceptado": "2026-01-01", "version": "0.9"}}
        self.assertFalse(common.aviso_aceptado(cfg))

    @unittest.skipIf(bc is None, "requests no instalado")
    def test_cliente_bloquea_escrituras(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "config.json"
            original = bc.CONFIG_PATH
            bc.CONFIG_PATH = ruta
            try:
                ruta.write_text(json.dumps({"aviso_legal": {}}))
                with self.assertRaises(bc.AvisoLegalNoAceptado):
                    bc.exigir_aviso_legal()
                ruta.write_text(json.dumps({"aviso_legal": {"aceptado": "2026-11-14",
                                                            "version": bc.AVISO_LEGAL_VERSION}}))
                bc.exigir_aviso_legal()  # no lanza
            finally:
                bc.CONFIG_PATH = original

    @unittest.skipIf(bc is None, "requests no instalado")
    def test_versiones_coinciden(self):
        self.assertEqual(bc.AVISO_LEGAL_VERSION, common.AVISO_LEGAL_VERSION)


if __name__ == "__main__":
    unittest.main()
