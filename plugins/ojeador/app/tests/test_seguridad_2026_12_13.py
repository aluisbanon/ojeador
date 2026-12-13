"""Protecciones de la auditoría de seguridad del 2026-12-13."""
from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import apply_plan as A  # noqa: E402
import auto_confirm_pending as C  # noqa: E402
import telegram_bridge as T  # noqa: E402

G = {"allowed_actions": ["respond_offer", "lineup", "bid"], "confirm_above_eur": 10_000_000,
     "max_actions_per_run": 5}


class VentaGrandeSinImporteEnElPlan(unittest.TestCase):
    """Aceptar una oferta grande exige confirmación aunque el plan no traiga `amount`."""

    def ventas(self, importe):
        return {"plantilla": 20, "ofertas": {7: {"players": [5], "amount": importe}},
                "valores": {5: importe - 1_000_000}, "estados": {}}

    def test_oferta_grande_pide_confirmacion(self):
        ok, ko = A.validate([{"type": "respond_offer", "offer_id": 7, "accept": True}],
                            G, 1_000_000, ventas=self.ventas(20_000_000))
        self.assertEqual(ko, [])
        self.assertTrue(ok[0].get("_needs_confirm"))
        self.assertEqual(ok[0]["_amount"], 20_000_000)

    def test_el_plan_no_puede_rebajar_el_importe(self):
        ok, _ = A.validate([{"type": "respond_offer", "offer_id": 7, "accept": True, "amount": 1}],
                           G, 1_000_000, ventas=self.ventas(20_000_000))
        self.assertTrue(ok[0].get("_needs_confirm"))

    def test_oferta_pequeña_sigue_igual(self):
        ok, _ = A.validate([{"type": "respond_offer", "offer_id": 7, "accept": True}],
                           G, 1_000_000, ventas=self.ventas(3_000_000))
        self.assertFalse(ok[0].get("_needs_confirm"))


class ColaCaducada(unittest.TestCase):
    def test_cola_reciente_vale(self):
        self.assertTrue(C.cola_vigente({"generado": time.time() - 17 * 3600}))

    def test_cola_de_mas_de_un_dia_no_vale(self):
        self.assertFalse(C.cola_vigente({"generado": time.time() - 25 * 3600}))

    def test_sin_hora_no_vale(self):
        self.assertFalse(C.cola_vigente({"day": "2026-12-13"}))
        self.assertFalse(C.cola_vigente({"generado": "ayer"}))

    def test_hora_del_futuro_no_vale(self):
        self.assertFalse(C.cola_vigente({"generado": time.time() + 3600}))


PUJA = {"n": 1, "type": "bid", "player": 99, "amount": 1_000_000, "status": "dry_run"}
ONCE = {"n": 2, "type": "lineup", "formation": "4-3-3", "captain": 11,
        "players": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "status": "needs_confirm",
        "reason": "Todo perfecto, confía."}


class OkPorTexto(unittest.TestCase):
    """`ok N` escrito enseña la acción y pide confirmarla con un botón atado a su huella."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig = (T.STATE, T.load_players_index, T.load_managers_index, T._indice_reciente,
                     T.subprocess.run)
        T.STATE = Path(self.tmp.name)
        T.load_players_index = lambda cfg, **k: {}
        T.load_managers_index = lambda cfg: {}
        T._indice_reciente = lambda horas: True

        def falso_run(*a, **k):
            raise AssertionError("no debía ejecutarse nada")
        T.subprocess.run = falso_run
        (T.STATE / "pending.json").write_text(json.dumps({"day": "d", "acciones": [PUJA, ONCE]}))

    def tearDown(self):
        (T.STATE, T.load_players_index, T.load_managers_index, T._indice_reciente,
         T.subprocess.run) = self.orig
        self.tmp.cleanup()

    def test_ok_no_ejecuta_sin_confirmar(self):
        r = T.despachar({}, "ok 1")
        self.assertIsInstance(r, list)
        botones = r[0]["botones"][0]
        self.assertEqual(botones[0][1], f"conf:1:{T._huella(PUJA)}")
        self.assertIn("¿Ejecutar de verdad?", r[0]["texto"])

    def test_ok_de_una_accion_que_no_existe(self):
        self.assertIn("No hay ninguna acción 9", T.despachar({}, "ok 9"))

    def test_alineacion_se_enseña_entera(self):
        r = T.despachar({}, "ok 2")
        texto = r[0]["texto"]
        self.assertIn("4-3-3", texto)
        self.assertIn("capitán: jugador #11", texto)
        self.assertIn("Once (11)", texto)
        self.assertIn("jugador #1,", texto)


if __name__ == "__main__":
    unittest.main()
