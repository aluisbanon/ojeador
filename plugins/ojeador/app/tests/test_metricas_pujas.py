"""Tests de scripts/metricas.py y scripts/pujas.py. Solo stdlib, sin red:

    python3 -m unittest discover tests
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import metricas as M  # noqa: E402
import pujas as P  # noqa: E402


def serie(valores, desde=261001):
    return [[desde + i, v] for i, v in enumerate(valores)]


class Metricas(unittest.TestCase):
    def test_regularidad(self):
        self.assertIsNone(M.regularidad([5, 5, 5, 5]))
        self.assertEqual(M.regularidad([6, 7, 5, 6, 6])["etiqueta"], "Regular")
        self.assertEqual(M.regularidad([0, 0, 0, 0, 20])["etiqueta"], "A rachas")

    def test_rango(self):
        r = M.rango_precio(serie([1_000_000, 2_000_000, 1_500_000]))
        self.assertEqual((r["pct"], r["nivel"]), (50, "medio"))
        self.assertIsNone(M.rango_precio(serie([1_000_000, 1_000_000])))

    def test_precio_7d_no_inventa_giros(self):
        # Caso Olmo 2026-10-29: bajadas que frenan no deben proyectar una subida.
        olmo = serie([10_520_000, 10_510_000, 9_950_000, 9_370_000, 8_870_000,
                      8_780_000, 8_550_000, 8_410_000, 8_260_000, 8_160_000], 261020)
        self.assertLess(M.precio_7d(olmo), 8_160_000)

    def test_precio_7d_pocos_datos(self):
        self.assertIsNone(M.precio_7d(serie([1, 2])))

    def test_titularidad(self):
        fin = {"status": "finished"}
        reports = [
            {"match": fin, "points": {"1": 6}, "events": []},                   # titular
            {"match": fin, "points": {"1": 2}, "events": [{"type": 5}]},        # entra
            {"match": fin, "events": []},                                       # no juega
            {"match": fin, "points": {"1": 4}, "events": [{"type": 4}]},        # sustituido
            {"match": {"status": "pending"}},
        ]
        t = M.titularidad(reports)
        self.assertEqual((t["titular"], t["suplente"], t["no_jugo"], t["pct"]), (2, 1, 1, 50))

    def test_calendario(self):
        season = {"rounds": [{"status": "pending", "short": "J9", "games": [
            {"date": 2, "status": "pending", "home": {"id": 1, "difficulty": {"rating": 30}},
             "away": {"id": 2, "difficulty": {"rating": 70}}},
            {"date": 1, "status": "pending", "home": {"id": 3, "difficulty": {"rating": 50}},
             "away": {"id": 1, "difficulty": {"rating": 40}}},
        ]}]}
        c = M.calendario(season, 1)
        self.assertEqual([p["dificultad"] for p in c["partidos"]], [40, 30])
        self.assertEqual((c["media"], c["nivel"]), (35, "fácil"))

    def test_buscar(self):
        allp = {"1": {"id": 1, "name": "Fermín", "slug": "fermin-lopez"},
                "2": {"id": 2, "name": "Eric García", "slug": "eric-garcia"},
                "3": {"id": 3, "name": "Pablo García", "slug": "pablo-garcia"}}
        self.assertEqual([x["id"] for x in M.buscar(allp, "fermin")], [1])
        self.assertEqual(len(M.buscar(allp, "garcia")), 2)
        self.assertEqual([x["id"] for x in M.buscar(allp, "Eric García")], [2])


def obs(manager, valor, pct, trend=None, tit=None):
    return {"manager": manager, "nombre": f"R{manager}", "valor": valor, "pct": pct,
            "trend7d": trend, "titular": tit}


class Pujas(unittest.TestCase):
    def test_escalera_sin_curva(self):
        e = P.Estimador([obs(1, 2e6, 0.10), obs(1, 3e6, 0.20), obs(1, 4e6, 0.30)])
        r = e.estimar(2_500_000, "1", 10e6)
        self.assertEqual(r["fuente"], "sus pujas en el tramo")
        self.assertAlmostEqual(r["pct"], 0.20, places=2)

    def test_tope_puja_maxima(self):
        e = P.Estimador([obs(1, 2e6, 0.50)] * 3)
        self.assertEqual(e.estimar(2_000_000, "1", 2_400_000)["importe"], 2_400_000)
        self.assertIsNone(e.estimar(2_000_000, "1", 1_000_000)["importe"])

    def test_curva_con_8(self):
        datos = [obs(i % 3, v, p) for i, (v, p) in enumerate(
            [(5e5, .2), (8e5, .15), (1e6, .1), (2e6, .08), (3e6, .05), (5e6, .03), (8e6, .02), (12e6, .01)])]
        e = P.Estimador(datos)
        self.assertIsNotNone(e.modelo)
        self.assertLessEqual(e.modelo["b"], 0)
        barato = e.estimar(600_000, "0", 50e6)["pct"]
        caro = e.estimar(10_000_000, "0", 50e6)["pct"]
        self.assertGreater(barato, caro)

    def test_como_pagaria(self):
        plantilla = ([{"id": i, "pos": "DEF", "precio": 1e6, "en_once": i < 4} for i in range(6)]
                     + [{"id": 10 + i, "pos": "MED", "precio": 1e6, "en_once": True} for i in range(4)]
                     + [{"id": 20 + i, "pos": "DEL", "precio": 1e6, "en_once": True} for i in range(2)]
                     + [{"id": 30, "pos": "POR", "precio": 1e6, "en_once": True}])
        m = {"caja": 1e6, "puja_maxima": 5e6, "plantilla": plantilla}
        self.assertEqual(P.como_pagaria(m, 9e5)["como"], "caja")
        r = P.como_pagaria(m, 2.5e6)
        self.assertEqual(r["como"], "vendiendo 2")
        self.assertEqual(set(r["vender"]), {4, 5})       # banquillo primero
        self.assertEqual(P.como_pagaria(m, 4.5e6)["como"], "sobre el papel")  # se quedaría con <11
        self.assertEqual(P.como_pagaria(m, 6e6)["como"], "no llega")

    def test_sugerida_ignora_sobrados(self):
        e = P.Estimador([obs(1, 2e6, 0.05)] * 3 + [obs(2, 2e6, 0.40)] * 3)
        rivales = {
            "1": {"nombre": "Necesita", "caja": 9e6, "puja_maxima": 9e6, "posiciones": {"DEL": 1}},
            "2": {"nombre": "Sobrado", "caja": 9e6, "puja_maxima": 9e6, "posiciones": {"DEL": 5}},
        }
        a = P.analizar(e, rivales, 2_000_000, "DEL")
        self.assertEqual(a["marca"], "Necesita")
        self.assertEqual(a["sugerida"], 2_110_000)
        self.assertEqual(a["segura"]["rival"], "Sobrado")


if __name__ == "__main__":
    unittest.main()
