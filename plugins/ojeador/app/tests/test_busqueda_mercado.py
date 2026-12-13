"""Búsqueda de jugadores y enrutado de "puja ..." en Telegram, con los mensajes
reales del 2026-11-01 que el bot contestó como si no estuvieran en el mercado.

    python3 -m unittest discover tests
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import metricas as M  # noqa: E402
import telegram_bridge as T  # noqa: E402

ALLP = {
    "41940": {"id": 41940, "name": "Tsitaishvili", "slug": "g-tsitaishvili"},
    "9402": {"id": 9402, "name": "Valverde", "slug": "fede-valverde"},
    "1": {"id": 1, "name": "Angel Ortiz", "slug": "angel-ortiz"},
    "2": {"id": 2, "name": "Lucas Ortiz", "slug": "lucas-ortiz"},
    "3": {"id": 3, "name": "Raul García", "slug": "raul-garcia"},
    "4": {"id": 4, "name": "Eric García", "slug": "eric-garcia"},
}
EN_VENTA = {"41940", "9402", "1", "3"}


def ids(xs):
    return [x["id"] for x in xs]


class Busqueda(unittest.TestCase):
    def test_frases_reales(self):
        for texto, esperado in [("por Tsitaishvili…", 41940), ("por Valverde", 9402),
                                ("Tsitaishvili…", 41940), ("sitaish", 41940),
                                ("a Valverde?", 9402), ("el delantero Tsitaishvili", 41940)]:
            with self.subTest(texto=texto):
                self.assertEqual(ids(M.buscar(ALLP, texto)), [esperado])

    def test_ambiguo_prefiere_en_venta(self):
        self.assertEqual(len(M.buscar(ALLP, "ortiz")), 2)
        self.assertEqual(ids(M.buscar(ALLP, "ortiz", EN_VENTA)), [1])
        self.assertEqual(ids(M.buscar(ALLP, "garcía", EN_VENTA)), [3])

    def test_ambiguo_si_ninguno_o_varios_en_venta(self):
        self.assertEqual(len(M.buscar(ALLP, "ortiz", {"999"})), 2)
        self.assertEqual(len(M.buscar(ALLP, "ortiz", {"1", "2"})), 2)

    def test_erratas_sugieren(self):
        self.assertEqual(M.buscar(ALLP, "tsias"), [])
        self.assertEqual(ids(M.parecidos(ALLP, "tsias", EN_VENTA))[:1], [41940])
        self.assertEqual(M.parecidos(ALLP, "zz"), [])

    def test_id_y_vacio(self):
        self.assertEqual(ids(M.buscar(ALLP, "9402")), [9402])
        self.assertEqual(M.buscar(ALLP, "  "), [])


class Enrutado(unittest.TestCase):
    def test_ordenes_van_al_agente(self):
        for texto in ["Puja por sitaish…", "Puja por Tsitaishvili…", "Puja por Valverde",
                      "Puja por el delantero que empieza por ts…",
                      "Puja por Valverde al mínimo más 15k más y vamos a intentar especular",
                      "puja valverde?", "puja valverde 1200000"]:
            with self.subTest(texto=texto):
                self.assertIsNone(T.comando_jugador(texto))
                self.assertTrue(T.es_conversacional(texto))

    def test_comando_a_secas(self):
        self.assertEqual(T.comando_jugador("puja valverde"), ("puja", "valverde"))
        self.assertEqual(T.comando_jugador("/puja Raul García"), ("puja", "Raul García"))
        self.assertEqual(T.comando_jugador("ficha 9402"), ("ficha", "9402"))
        self.assertFalse(T.es_conversacional("puja valverde"))
        self.assertIsNone(T.comando_jugador("pujas de ayer"))


if __name__ == "__main__":
    unittest.main()
