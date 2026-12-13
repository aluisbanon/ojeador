"""Protecciones de la auditoría de seguridad del 2026-11-16."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import telegram_bridge as T  # noqa: E402

PUJA = {"n": 1, "type": "bid", "player": 99, "amount": 1_000_000, "status": "dry_run"}
GRANDE = {"n": 2, "type": "bid", "player": 98, "amount": 9_000_000, "status": "needs_confirm"}


class Decidir(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig = (T.STATE, T.load_players_index, T.subprocess.run)
        T.STATE = Path(self.tmp.name)
        T.load_players_index = lambda cfg: {}
        self.ejecutadas = []

        def falso_run(*a, **k):  # si se llega a ejecutar, se apunta
            self.ejecutadas.append(a)
            raise AssertionError("no debía ejecutarse")
        T.subprocess.run = falso_run
        (T.STATE / "pending.json").write_text(json.dumps({"day": "d", "acciones": [PUJA, GRANDE]}))

    def tearDown(self):
        T.STATE, T.load_players_index, T.subprocess.run = self.orig
        self.tmp.cleanup()

    def test_no_ejecuta_si_la_accion_ha_cambiado(self):
        r = T.cmd_decidir({}, 1, aprobar=True, huella=T._huella(GRANDE))
        self.assertIn("ha cambiado", r)
        self.assertEqual(self.ejecutadas, [])

    def test_lo_automatico_no_aprueba_lo_que_pide_ok(self):
        r = T.cmd_decidir({}, 2, aprobar=True, huella=T._huella(GRANDE), automatico=True)
        self.assertIn("necesita tu", r)
        self.assertEqual(self.ejecutadas, [])


class SoloElDueño(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig = (T._api, T.despachar, T.atender_boton, T.guardar_offset, T.leer_offset, T.log)
        self.atendidos = []
        T.despachar = lambda cfg, texto: self.atendidos.append(texto) or "ok"
        T.atender_boton = lambda cfg, token, chat, cq: self.atendidos.append("boton")
        T.guardar_offset = lambda v: None
        T.leer_offset = lambda: 0
        T.log = lambda *a, **k: None

    def tearDown(self):
        (T._api, T.despachar, T.atender_boton, T.guardar_offset, T.leer_offset, T.log) = self.orig
        self.tmp.cleanup()

    def pasar(self, updates):
        T._api = lambda token, metodo, **k: ({"ok": True, "result": updates} if metodo == "getUpdates"
                                             else {"ok": True, "result": {"message_id": 1}})
        T.una_pasada({}, "tok", "42")

    def test_grupo_con_el_mismo_id_no_vale(self):
        self.pasar([{"update_id": 1, "message": {"text": "estado", "chat": {"id": 42, "type": "group"},
                                                 "from": {"id": 7}}}])
        self.assertEqual(self.atendidos, [])

    def test_boton_de_otra_persona_no_vale(self):
        self.pasar([{"update_id": 1, "callback_query": {"id": "c", "data": "x", "from": {"id": 7},
                                                        "message": {"chat": {"id": 42}}}}])
        self.assertEqual(self.atendidos, [])

    def test_boton_del_dueño_si(self):
        self.pasar([{"update_id": 1, "callback_query": {"id": "c", "data": "x", "from": {"id": 42},
                                                        "message": {"chat": {"id": 42}}}}])
        self.assertEqual(self.atendidos, ["boton"])


class SinLoginPorTelegram(unittest.TestCase):
    def test_login_no_guarda_nada(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = {"agent": {"client_script": str(Path(d) / "skill" / "scripts" / "biwenger_client.py")}}
            r = T.despachar(cfg, "/login yo@ejemplo.es secreto123")
            self.assertIn("no se guardan por Telegram", r)
            self.assertFalse(any(Path(d).rglob(".env")))

    def test_credenciales_sueltas_no_llegan_al_modelo(self):
        self.assertIn("borra ese mensaje", T.despachar({}, "mi usuario es yo@ejemplo.es"))


if __name__ == "__main__":
    unittest.main()
