"""Tests de los botones de Telegram (scripts/telegram_bridge.py). Sin red: _api se
sustituye por un falso que apunta las llamadas.

    python3 -m unittest discover tests
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import telegram_bridge as T  # noqa: E402

PUJA = {"n": 1, "type": "bid", "player": 99, "amount": 1_970_000, "seller": None,
        "reason": "Le falta un DEF titular y RivalG puja +11% en este tramo."}


class FalsoTelegram:
    def __init__(self):
        self.llamadas = []

    def __call__(self, token, metodo, _timeout=40, **params):
        self.llamadas.append((metodo, params))
        return {"ok": True, "result": {"message_id": 500 + len(self.llamadas)}}

    def ultima(self, metodo):
        return next(p for m, p in reversed(self.llamadas) if m == metodo)


class Botones(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig = (T._api, T.DETALLES_FILE, T._contexto_plan, T.cmd_decidir,
                     T.registrar_historico, T.STATE, T.log)
        T.log = lambda *a, **k: None          # que los tests no ensucien logs/
        T.STATE = Path(self.tmp.name)
        T.DETALLES_FILE = T.STATE / "detalles.json"
        self.tg = FalsoTelegram()
        T._api = self.tg
        self.acciones = [dict(PUJA)]
        T._contexto_plan = lambda cfg: ({"day": "2026-10-31"}, self.acciones,
                                        {"99": {"name": "Gayà"}}, {})
        self.decididas = []
        T.cmd_decidir = lambda cfg, n, aprobar, **k: self.decididas.append((n, aprobar)) or "✅ Ejecutada"
        T.registrar_historico = lambda *a, **k: None

    def tearDown(self):
        (T._api, T.DETALLES_FILE, T._contexto_plan, T.cmd_decidir,
         T.registrar_historico, T.STATE, T.log) = self.orig
        self.tmp.cleanup()

    def pulsar(self, data, texto="1. Puja"):
        T.atender_boton({}, "tok", "42", {"id": "cb", "data": data,
                                          "message": {"message_id": 7, "text": texto,
                                                      "chat": {"id": 42}}})

    def botones(self):
        params = self.tg.ultima("editMessageText")
        if "reply_markup" not in params:
            return []
        return [b["callback_data"] for fila in json.loads(params["reply_markup"])["inline_keyboard"]
                for b in fila]

    def test_mensajes_plan_cortos_con_botones(self):
        msgs = T.mensajes_plan({})
        self.assertEqual(len(msgs), 2)
        self.assertNotIn("RivalG", msgs[1]["texto"])          # el porqué va en Más info
        datos = [d for fila in msgs[1]["botones"] for _, d in fila]
        h = T._huella(PUJA)
        self.assertEqual(datos, [f"si:1:{h}", f"no:1:{h}", f"info:1:{h}"])

    def test_mas_info_despliega_y_menos_recoge(self):
        h = T._huella(PUJA)
        self.pulsar(f"info:1:{h}")
        self.assertIn("RivalG", self.tg.ultima("editMessageText")["text"])
        self.assertIn(f"menos:1:{h}", self.botones())
        self.pulsar(f"menos:1:{h}")
        self.assertNotIn("RivalG", self.tg.ultima("editMessageText")["text"])

    def test_si_pide_confirmar_antes_de_ejecutar(self):
        h = T._huella(PUJA)
        self.pulsar(f"si:1:{h}")
        self.assertEqual(self.decididas, [])
        self.assertIn(f"conf:1:{h}", self.botones())
        self.pulsar(f"conf:1:{h}")
        self.assertEqual(self.decididas, [(1, True)])
        self.assertEqual(self.botones(), [])                       # sin botones al acabar

    def test_no_descarta_sin_confirmar(self):
        self.pulsar(f"no:1:{T._huella(PUJA)}")
        self.assertEqual(self.decididas, [(1, False)])

    def test_boton_viejo_no_aprueba_otra_accion(self):
        h = T._huella(PUJA)
        self.acciones[0] = {**PUJA, "amount": 5_000_000}           # el plan cambió
        self.pulsar(f"conf:1:{h}")
        self.assertEqual(self.decididas, [])
        self.assertIn("ya no está pendiente", self.tg.ultima("editMessageText")["text"])

    def test_respuesta_corta_con_detalle(self):
        m = T.mensaje_con_detalle("Puja 1,97M por Gayà.\n---MÁS---\nPorque RivalG...")
        self.assertEqual(m["texto"], "Puja 1,97M por Gayà.")
        clave = m["botones"][0][0][1].split(":")[1]
        self.pulsar(f"det:{clave}")
        self.assertIn("Porque RivalG", self.tg.ultima("editMessageText")["text"])
        self.assertEqual(T.mensaje_con_detalle("Hola"), {"texto": "Hola"})

    def test_enviar_pone_botones_solo_en_el_ultimo_trozo(self):
        T.enviar("tok", "42", "x" * (T.MAX_LEN + 10), [[("A", "a")]])
        envios = [p for m, p in self.tg.llamadas if m == "sendMessage"]
        self.assertEqual(len(envios), 2)
        self.assertNotIn("reply_markup", envios[0])
        self.assertIn("reply_markup", envios[1])


if __name__ == "__main__":
    unittest.main()


class DiferenciaMercado(unittest.TestCase):
    PLAYERS = {"99": {"name": "Pedri", "position": "MC", "team": "Barcelona", "price": 1_800_000},
               "7": {"name": "Toljan", "position": "DF", "team": "Sassuolo", "price": 990_000}}

    def test_puja_cara_en_rojo(self):
        corta, _ = T._describir(PUJA, self.PLAYERS, {})
        self.assertIn("🔴 +170.000 € (+9,4 %) vs mercado 1.800.000 €", corta)

    def test_puja_barata_en_verde(self):
        corta, _ = T._describir({**PUJA, "amount": 1_700_000}, self.PLAYERS, {})
        self.assertIn("🟢 −100.000 € (−5,6 %)", corta)

    def test_oferta_por_encima_en_verde(self):
        a = {"n": 2, "type": "respond_offer", "player": None, "amount": 0, "offer_id": 5,
             "accept": True, "_oferta": {"amount": 1_015_200, "players": [7]}}
        corta, _ = T._describir(a, self.PLAYERS, {})
        self.assertIn("Toljan", corta)
        self.assertIn("1.015.200 €", corta)
        self.assertIn("✅ aceptar", corta)
        self.assertIn("🟢 +25.200 € (+2,5 %) vs mercado 990.000 €", corta)

    def test_oferta_por_debajo_en_rojo(self):
        a = {"n": 2, "type": "respond_offer", "offer_id": 5, "accept": False,
             "_oferta": {"amount": 900_000, "players": [7]}}
        corta, _ = T._describir(a, self.PLAYERS, {})
        self.assertIn("❌ rechazar", corta)
        self.assertIn("🔴 −90.000 € (−9,1 %)", corta)

    def test_sin_precio_no_inventa(self):
        corta, _ = T._describir({**PUJA, "player": 12345}, self.PLAYERS, {})
        self.assertNotIn("mercado", corta)

    def test_la_huella_no_cambia_por_la_oferta_mostrada(self):
        a = {"n": 2, "type": "respond_offer", "offer_id": 5, "accept": True}
        self.assertEqual(T._huella(a), T._huella({**a, "_oferta": {"amount": 1, "players": [7]}}))

    def test_solo_ofertas_recibidas(self):
        team = {"data": {"id": 1, "offers": [
            {"id": 10, "amount": 5, "requestedPlayers": [7], "from": {"id": 2}, "to": {"id": 1}},
            {"id": 11, "amount": 6, "requestedPlayers": [8], "from": {"id": 1}, "to": {"id": 3}}]}}
        self.assertEqual(T._leer_ofertas(team), {10: {"amount": 5, "players": [7]}})

    def test_oferta_que_no_coincide_con_el_plan(self):
        a = {"n": 2, "type": "respond_offer", "player": 99, "amount": 2_000_000, "offer_id": 5,
             "accept": True, "_oferta": {"amount": 1_015_200, "players": [7]}}
        corta, _ = T._describir(a, self.PLAYERS, {})
        self.assertIn("Toljan", corta)            # lo real, no lo que dice el plan
        self.assertNotIn("Pedri", corta)
        self.assertIn("1.015.200 €", corta)
        self.assertIn("no coincide", corta)
        self.assertNotIn("🟢", corta)

    def test_oferta_no_encontrada(self):
        a = {"n": 2, "type": "respond_offer", "offer_id": 5, "accept": True, "_oferta": None}
        corta, _ = T._describir(a, self.PLAYERS, {})
        self.assertIn("no encuentro esta oferta", corta)

    def test_precios_viejos_no_dan_color(self):
        corta, _ = T._describir({**PUJA, "_precios_frescos": False}, self.PLAYERS, {})
        self.assertIn("sin precio de mercado actualizado", corta)
        self.assertNotIn("🔴", corta)

    def test_indice_reciente(self):
        import datetime as dt
        orig = T.STATE
        with tempfile.TemporaryDirectory() as d:
            T.STATE = Path(d)
            try:
                self.assertFalse(T._indice_reciente(6))          # sin índice
                for horas, esperado in ((1, True), (8, False)):
                    ts = (dt.datetime.now() - dt.timedelta(hours=horas)).isoformat()
                    (T.STATE / "players-index.json").write_text(json.dumps({"_ts": ts}))
                    self.assertEqual(T._indice_reciente(6), esperado)
            finally:
                T.STATE = orig
