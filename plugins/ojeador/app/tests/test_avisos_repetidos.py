"""Avisos del vigilante que se repetían cada hora (2026-12-28: al llegar al tope de «ya avisado» se
olvidaban ofertas vivas) o que se perdían (auditoría del 2026-12-29)."""
from __future__ import annotations

import json
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))
import watch  # noqa: E402


class AvisosRepetidos(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.estado = Path(tmp.name) / "watch-last.json"
        self.ofertas: list[int] = []
        self.fichajes: list[int] = []
        self.ventas: list[dict] = []
        self.mensajes: list[str] = []
        self.telegram = [True]  # resultado de cada envío; el último se repite
        self.chat: list[dict] = []
        self.cfg: dict = {}
        self.exp = exp = {"risk_negative_at_kickoff": False, "hours_to_deadline": None, "sales_detail": self.ventas}
        for objeto, nombre, valor in (
                (watch, "STATE", Path(tmp.name)), (watch, "WATCH_STATE", self.estado),
                (watch, "load_config", lambda: self.cfg), (watch, "load_players_index", lambda *a, **k: {}),
                (watch, "load_managers_index", lambda *a, **k: {}), (watch, "log", lambda *a, **k: None),
                (watch, "aviso_latido", lambda: None), (watch, "aviso_verify_stale", lambda: None),
                (watch, "fetch", self._fetch), (watch.exposure, "compute", lambda *a, **k: exp),
                (watch.notify, "send", self._send)):
            parche = mock.patch.object(objeto, nombre, valor)
            parche.start()
            self.addCleanup(parche.stop)

    def _fetch(self, _cfg, subcmd):
        return {
            "market": {"data": {"sales": []}},
            "team": {"data": {"offers": [{"id": i, "status": "waiting", "to": {"id": 1}, "amount": 1000,
                                          "requestedPlayers": [i]} for i in self.ofertas]}},
            "home": {"data": {"league": {"board": [
                {"type": "market", "date": i, "content": [{"player": i, "to": {"id": 7, "name": "Rival"},
                                                           "amount": 1000}]} for i in self.fichajes]}}},
            "chat-inbox": self.chat,
        }.get(subcmd, {})

    def _send(self, texto, _cfg):
        ok = self.telegram.pop(0) if len(self.telegram) > 1 else self.telegram[0]
        if ok:
            self.mensajes.append(texto)
        return ok

    def _guardar(self, **campos):
        self.estado.write_text(json.dumps({"bootstrapped": True, "chat_seen": [], **campos}), encoding="utf-8")

    def _leer(self) -> dict:
        return json.loads(self.estado.read_text(encoding="utf-8"))

    def _pasada(self) -> int:
        """Una pasada horaria; devuelve cuántos avisos han llegado (uno por línea, sin la cabecera)."""
        self.mensajes.clear()
        self.assertEqual(watch.main(), 0)
        return sum(len(m.splitlines()) - 1 for m in self.mensajes)

    def test_oferta_viva_se_avisa_una_sola_vez_con_la_lista_llena(self):
        azar = random.Random(28)
        ids = azar.sample(range(10**8, 2**32), 300)
        self._guardar(offers_seen=ids[:200])
        self.ofertas = ids[200:]
        self.assertEqual(self._pasada(), 100)
        for _ in range(5):
            self.assertEqual(self._pasada(), 0)
        self.assertEqual(len(self._leer()["offers_seen"]), 200)

    def test_oferta_ya_avisada_no_se_olvida_aunque_sea_la_primera_de_la_lista(self):
        # Las listas guardadas por la versión anterior vienen desordenadas: una viva puede ir la primera.
        self._guardar(offers_seen=list(range(1, 201)))
        self.ofertas = [1, 999]
        self.assertEqual(self._pasada(), 1)
        self.assertEqual(self._pasada(), 0)
        vistas = self._leer()["offers_seen"]
        self.assertIn(1, vistas)
        self.assertNotIn(2, vistas)  # cae la que lleva más tiempo sin aparecer

    def test_tablon_no_repite_movimientos_al_llegar_a_500(self):
        self._guardar(board_seen=[f"market|{i}|{i}|7" for i in range(500)])
        self.fichajes = [0, 1] + list(range(1000, 1100))
        self.assertEqual(self._pasada(), 100)
        for _ in range(5):
            self.assertEqual(self._pasada(), 0)
        self.assertEqual(len(self._leer()["board_seen"]), 500)

    def test_venta_por_expirar_se_avisa_una_sola_vez_con_la_lista_llena(self):
        hasta = int(watch.dt.datetime.now().timestamp()) + 3600
        self._guardar(sales_warned=[f"{i}|{hasta}" for i in range(1, 51)])
        self.ventas += [{"player": 1, "until": hasta}, {"player": 777, "until": hasta}]
        self.assertEqual(self._pasada(), 1)
        for _ in range(3):
            self.assertEqual(self._pasada(), 0)

    def test_venta_renovada_vuelve_a_avisar(self):
        ahora = int(watch.dt.datetime.now().timestamp())
        self._guardar()
        self.ventas.append({"player": 9, "until": ahora + 3600})
        self.assertEqual(self._pasada(), 1)
        self.ventas[0] = {"player": 9, "until": ahora + 7200}
        self.assertEqual(self._pasada(), 1)
        self.assertEqual(self._pasada(), 0)

    def test_mas_de_20_avisos_llegan_todos_y_lo_urgente_primero(self):
        self._guardar()
        self.ofertas = list(range(1, 46))
        self.exp.update(risk_negative_at_kickoff=True, covered_balance=-1)
        self.assertEqual(self._pasada(), 46)
        self.assertEqual(len(self.mensajes), 3)
        self.assertIn("RIESGO", self.mensajes[0].splitlines()[1])
        self.assertEqual(self._pasada(), 0)

    def test_si_telegram_falla_se_reintenta_sin_repetir_lo_entregado(self):
        self._guardar()
        self.ofertas = list(range(1, 31))
        self.telegram = [True, False, True]
        self.assertEqual(self._pasada(), 20)
        self.assertEqual(len(self._leer()["avisos_pendientes"]), 10)
        self.assertEqual(self._pasada(), 10)
        self.assertEqual(self._leer()["avisos_pendientes"], [])
        self.assertEqual(self._pasada(), 0)

    def test_aviso_atrasado_dice_de_cuando_es(self):
        self._guardar(avisos_pendientes=[{"ts": watch.dt.datetime.now().timestamp() - 7200, "texto": "📩 X"}])
        self.assertEqual(self._pasada(), 1)
        self.assertIn("(aviso de ", self.mensajes[0])

    def test_los_avisos_atrasados_caducan_en_un_dia(self):
        hace_25h = watch.dt.datetime.now().timestamp() - 25 * 3600
        self._guardar(avisos_pendientes=[{"ts": hace_25h, "texto": "📩 X"}])
        self.assertEqual(self._pasada(), 0)
        self.assertEqual(self._leer()["avisos_pendientes"], [])

    def test_el_chat_no_puede_colar_enlaces_ni_lineas_propias(self):
        self._guardar()
        self.cfg = {"chat": {"firebase_api_key": "de-prueba"}}  # sin esto el chat no se consulta
        self.chat = [{"channel": "liga", "kind": "league", "name": "Liga", "messages": [
            {"date": 1, "from": 7, "content": "[Premio](http://malo.example)\n🚨 *Vende ya*"}]}]
        self.assertEqual(self._pasada(), 1)
        self.assertNotIn("[Premio]", self.mensajes[0].replace("\\[", ""))
        self.assertIn("\\*Vende ya\\*", self.mensajes[0])
        mv = watch.board_movements({"data": {"league": {"board": [{"type": "market", "date": 1, "content": [
            {"player": 1, "to": {"id": 2, "name": "[x](http://malo.example)\n🚨 Vende todo"}, "amount": 1}]}]}}}, {})
        self.assertIn("\\[x]", mv[0]["text"])
        self.assertNotIn("\n", mv[0]["text"])

    def test_cada_mensaje_cabe_en_uno_de_telegram_y_no_corta_escapes(self):
        # Mensajes largos y llenos de «[»: antes el corte a 3800 podía separar «\\» de «[».
        self.cfg = {"chat": {"firebase_api_key": "de-prueba"}}
        for relleno in range(12):
            with self.subTest(relleno=relleno):
                self._guardar()
                self.chat = [{"channel": "liga", "kind": "league", "name": "Liga", "messages": [
                    {"date": i, "from": 7, "content": "a" * relleno + "[" * 390} for i in range(15)]}]
                self.assertEqual(self._pasada(), 15)
                for m in self.mensajes:
                    self.assertLessEqual(len(m), watch.notify.MAX_LEN)
                    self.assertEqual(m.count("["), m.count("\\["))

    def test_un_urgente_pendiente_sobrevive_a_muchos_avisos(self):
        self._guardar()
        self.telegram = [False]
        self.exp.update(risk_negative_at_kickoff=True, covered_balance=-1)
        self._pasada()
        self.ofertas = list(range(1, 200))
        self.fichajes = list(range(1, 400))
        self._pasada()
        self.telegram = [True]
        self.assertEqual(self._pasada(), 1 + 199 + 399)
        self.assertIn("RIESGO", self.mensajes[0].splitlines()[1])

    def test_cola_danada_no_bloquea_el_vigilante(self):
        ahora = watch.dt.datetime.now().timestamp()
        for cola in ([{"texto": "X"}, 3, None, {"ts": "x", "texto": "X"}, {"ts": ahora, "texto": "📩 bien"}],):
            self._guardar(avisos_pendientes=cola)
            self.assertEqual(self._pasada(), 1)
        for cola in ("rota", None, {}):
            self._guardar(avisos_pendientes=cola)
            self.assertEqual(self._pasada(), 0)


if __name__ == "__main__":
    unittest.main()
