#!/usr/bin/env python3
"""Métricas por jugador que Biwenger no da hechas.

Ideas tomadas de Biwtools (biwtools.es, revisado el 2026-10-29) y reimplementadas aquí
con nuestros datos; sus umbrales se mantienen para que las etiquetas signifiquen lo mismo:

- Regularidad: coeficiente de variación de los puntos (desviación / max(|media|, 2)),
  con 5 partidos o más. <=0,85 Regular, <=1,05 Alterna, más A rachas.
- Rango de precio: dónde está hoy entre el mínimo y el máximo de los últimos 365 días
  (0% suelo, 100% techo). <=33% barato, <=66% medio, más caro.
- Precio a 7 días: recta sobre las últimas 7 variaciones diarias proyectada 7 días,
  promediada con la tendencia real de 7 días y capada a ±30%. Es una orientación,
  no una predicción: L9/L10 siguen mandando sobre el incremento DIARIO.
- €/punto: precio / media de puntos de la temporada (cuánto cuesta cada punto).
- Calendario: media de `difficulty.rating` de Biwenger en los próximos partidos.
  <=40 fácil, <=60 medio, más exigente.
- Temporada pasada: media por partido según Diario AS (score 1) y SofaScore (score 2).

Lo que añadimos nosotros:
- Titularidad reciente: % de los últimos partidos de su equipo en los que fue TITULAR,
  sacado de `reports[].events`. Biwtools lo trae de un servicio propio que no publica;
  esto es un proxy con datos de Biwenger. Evento 5 = entra desde el banquillo,
  evento 4 = sustituido (deducido el 2026-10-29 cruzando minutos de 10 jugadores:
  el 5 aparece siempre en la 2ª parte y nunca con un 4 previo). Sin `points` en el
  report = no jugó.

Uso:
    ./metricas.py raphinha pedri          # por slug (o id)
    ./metricas.py --plantilla             # mi plantilla
    ./metricas.py --mercado               # lo que hay en venta ahora
    ./metricas.py --plantilla --json
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from common import score_id, DATA, load_config, run_client, today  # noqa: E402

POS = {1: "POR", 2: "DEF", 3: "MED", 4: "DEL"}
SCORE_ID = score_id()  # sistema de puntuación de tu liga (config.json)
EV_ENTRA, EV_SALE = 5, 4
N_TITULARIDAD = 5       # partidos recientes de su equipo que se miran
N_CALENDARIO = 3


def cj(cfg, *args):
    p = run_client(cfg, list(args), timeout=90)
    if p.returncode != 0:
        raise RuntimeError(f"{args}: {(p.stderr or '')[:160]}")
    return json.loads(p.stdout)


def ficha(cfg: dict, slug: str) -> dict:
    """Ficha del jugador, cacheada por día en data/YYYY-MM-DD/players/."""
    path = DATA / today() / "players" / f"{slug}.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            pass
    d = cj(cfg, "player", slug)["data"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d


def _norm(t: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode()
    return " ".join(t.lower().replace("-", " ").split())


# Palabras con las que se escribe a mano un nombre en una frase ("puja por Valverde",
# "ficha a Gayà") y que no forman parte del nombre.
_CONECTORES = {"por", "a", "al", "el", "la", "los", "las", "de", "del", "para", "con",
               "contra", "sobre", "jugador", "delantero", "defensa", "medio", "portero"}


def limpiar_nombre(texto: str) -> str:
    """Quita lo que no es nombre: conectores delante y "…", "?", "." detrás.

    Caso real 2026-11-01: "Puja por Tsitaishvili…" buscaba "por Tsitaishvili…" y no
    encontraba nada, y el bot respondió como si no estuviera en el mercado."""
    t = str(texto).strip().strip("¿¡")
    t = t.rstrip(" .…?!,;:")
    partes = t.split()
    while len(partes) > 1 and _norm(partes[0]) in _CONECTORES:
        partes.pop(0)
    return " ".join(partes)


def buscar(allp: dict, texto: str, preferidos: set | None = None) -> list[dict]:
    """Jugadores que encajan con un id, un slug o un nombre escrito a mano
    ("fermin", "Vinícius", "por Valverde…"). Exacto primero; si no, los que lo
    contienen. Si hay varios y solo uno está en `preferidos` (ids, p. ej. los que
    están en venta), se queda con ese."""
    texto = limpiar_nombre(texto)
    if texto.isdigit():
        return [allp[texto]] if texto in allp else []
    q = _norm(texto)
    if not q:
        return []
    exactos = [v for v in allp.values() if q in (_norm(v.get("slug")), _norm(v.get("name")))]
    hallados = exactos or [v for v in allp.values()
                           if q in _norm(v.get("name")) or q in _norm(v.get("slug"))]
    if len(hallados) > 1 and preferidos:
        pref = {str(x) for x in preferidos}
        en_pref = [v for v in hallados if str(v.get("id")) in pref]
        if len(en_pref) == 1:
            return en_pref
    return hallados


def parecidos(allp: dict, texto: str, ids=None, n: int = 5, corte: float = 0.7) -> list[dict]:
    """Nombres parecidos para cuando `buscar` no encuentra nada (erratas: "tsias",
    "sitaish"). Compara con cada palabra del nombre y con su principio. `ids` limita
    la búsqueda (p. ej. a los que están en venta)."""
    from difflib import SequenceMatcher
    q = _norm(limpiar_nombre(texto)).replace(" ", "")
    if len(q) < 3:
        return []
    universo = (allp.values() if ids is None
                else [allp[str(i)] for i in ids if str(i) in allp])
    puntuados = []
    for v in universo:
        palabras = _norm(v.get("name")).split() + [_norm(v.get("name")).replace(" ", "")]
        mejor = 0.0
        for w in palabras:
            mejor = max(mejor, SequenceMatcher(None, q, w).ratio(),
                        SequenceMatcher(None, q, w[:len(q)]).ratio())
        if mejor >= corte:
            puntuados.append((mejor, v))
    puntuados.sort(key=lambda x: -x[0])
    return [v for _, v in puntuados[:n]]


# --------------------------------------------------------------------------- cálculos
def regularidad(puntos: list[float]) -> dict | None:
    if len(puntos) < 5:
        return None
    media = sum(puntos) / len(puntos)
    sd = math.sqrt(sum((x - media) ** 2 for x in puntos) / len(puntos))
    cv = sd / max(abs(media), 2)
    etiqueta = "Regular" if cv <= 0.85 else "Alterna" if cv <= 1.05 else "A rachas"
    return {"etiqueta": etiqueta, "cv": round(cv, 2), "sd": round(sd, 1)}


def _fecha(yymmdd: int) -> _dt.date:
    s = str(yymmdd)
    return _dt.date(2000 + int(s[:2]), int(s[2:4]), int(s[4:6]))


def rango_precio(prices: list) -> dict | None:
    if not prices:
        return None
    fin = _fecha(prices[-1][0])
    año = [p for d, p in prices if (fin - _fecha(d)).days <= 365]
    lo, hi, hoy = min(año), max(año), prices[-1][1]
    if hi <= lo:
        return None
    pct = max(0.0, min(1.0, (hoy - lo) / (hi - lo)))
    nivel = "barato" if pct <= 0.33 else "medio" if pct <= 0.66 else "caro"
    return {"pct": round(pct * 100), "nivel": nivel, "min": lo, "max": hi}


def tendencia_7d(prices: list) -> float | None:
    """Variación relativa en ~7 días, capada a ±30% (como hace Biwtools)."""
    if len(prices) < 2:
        return None
    fin = _fecha(prices[-1][0])
    objetivo = fin - _dt.timedelta(days=7)
    ref = min(prices[:-1], key=lambda x: abs((_fecha(x[0]) - objetivo).days))
    if abs((_fecha(ref[0]) - objetivo).days) > 4 or not ref[1]:
        return None
    return max(-0.3, min(0.3, prices[-1][1] / ref[1] - 1))


def precio_7d(prices: list) -> int | None:
    """Proyección orientativa del precio dentro de 7 días."""
    t7 = tendencia_7d(prices)
    ult = prices[-8:]
    deltas = [b[1] - a[1] for a, b in zip(ult, ult[1:])]
    n = len(deltas)
    if n < 3 or t7 is None:
        return None
    precio = prices[-1][1]
    tope = precio * 0.3
    por_tendencia = max(-tope, min(tope, precio * t7))
    xm = (n - 1) / 2
    ym = sum(deltas) / n
    den = sum((i - xm) ** 2 for i in range(n))
    pend = sum((i - xm) * (d - ym) for i, d in enumerate(deltas)) / den if den else 0
    base = ym - pend * xm
    # Cada incremento proyectado se queda dentro de lo ya visto. Biwtools no lo hace y
    # la recta inventa giros: Olmo el 2026-10-29 llevaba 9 bajadas seguidas frenando
    # (-580k ... -100k) y sin este tope salía "subirá a 8,36M".
    lo, hi = min(deltas), max(deltas)
    por_recta = max(-tope, min(tope, sum(max(lo, min(hi, base + pend * i))
                                         for i in range(n, n + 7))))
    return round((precio + (por_tendencia + por_recta) / 2) / 1e4) * 1e4


def titularidad(reports: list, n: int = N_TITULARIDAD) -> dict | None:
    jugados = [r for r in reports if (r.get("match") or {}).get("status") == "finished"][-n:]
    if not jugados:
        return None
    titular = suplente = 0
    for r in jugados:
        if not r.get("points"):
            continue
        tipos = {e.get("type") for e in (r.get("events") or [])}
        if EV_ENTRA in tipos:
            suplente += 1
        else:
            titular += 1
    return {"pct": round(100 * titular / len(jugados)), "titular": titular,
            "suplente": suplente, "no_jugo": len(jugados) - titular - suplente,
            "partidos": len(jugados)}


def temporada_pasada(seasons: list) -> dict | None:
    previa = next((s for s in (seasons or []) if not s.get("selected")), None)
    if not previa or not previa.get("games"):
        return None
    g, pts = previa["games"], previa.get("points") or {}
    as_ = pts.get("1") / g if pts.get("1") is not None else None
    sofa = pts.get("2") / g if pts.get("2") is not None else None
    combinada = (as_ + sofa) / 2 if as_ is not None and sofa is not None else None
    r = lambda x: None if x is None else round(x, 1)  # noqa: E731
    return {"partidos": g, "as": r(as_), "sofascore": r(sofa), "combinada": r(combinada)}


def calendario(season: dict, team_id: int, n: int = N_CALENDARIO) -> dict | None:
    """Próximos `n` partidos del equipo con la dificultad que calcula Biwenger.

    `games[].home.difficulty.rating` es la dificultad PARA el equipo local (y la de
    `away` para el visitante). Es una lectura del campo, no algo documentado: en el
    Málaga (65) - Espanyol (7) de la J8 el Málaga tenía 39 y el Espanyol 15, con el
    Espanyol arriba en la tabla.
    """
    proximos = []
    for ronda in season.get("rounds") or []:
        if ronda.get("status") == "finished":
            continue
        for g in ronda.get("games") or []:
            if g.get("status") in ("finished", "postponed"):
                continue
            for lado, otro in (("home", "away"), ("away", "home")):
                if (g.get(lado) or {}).get("id") == team_id:
                    dif = ((g[lado].get("difficulty") or {}).get("rating"))
                    proximos.append({"fecha": g.get("date"), "ronda": ronda.get("short"),
                                     "rival": (g.get(otro) or {}).get("id"),
                                     "casa": lado == "home", "dificultad": dif})
    proximos.sort(key=lambda x: x["fecha"] or 0)
    proximos = proximos[:n]
    difs = [p["dificultad"] for p in proximos if p["dificultad"] is not None]
    if not difs:
        return {"partidos": proximos, "media": None, "nivel": None} if proximos else None
    media = round(sum(difs) / len(difs))
    nivel = "fácil" if media <= 40 else "medio" if media <= 60 else "exigente"
    return {"partidos": proximos, "media": media, "nivel": nivel}


def metricas(d: dict, season: dict | None = None) -> dict:
    reports = d.get("reports") or []
    puntos = [(r.get("points") or {}).get(SCORE_ID) for r in reports if r.get("points")]
    puntos = [p for p in puntos if p is not None]
    media = sum(puntos) / len(puntos) if puntos else None
    prices = d.get("prices") or []
    precio = d.get("price") or (prices[-1][1] if prices else None)
    t7 = tendencia_7d(prices)
    return {
        "id": d.get("id"), "slug": d.get("slug"), "nombre": d.get("name"),
        "pos": POS.get(d.get("position"), "?"), "equipo": (d.get("team") or {}).get("name"),
        "estado": d.get("status"), "precio": precio,
        "media": round(media, 1) if media is not None else None, "partidos": len(puntos),
        "eur_por_punto": round(precio / media) if precio and media and media > 0 else None,
        "regularidad": regularidad(puntos),
        "rango_precio": rango_precio(prices),
        "tendencia_7d": round(t7 * 100, 1) if t7 is not None else None,
        "precio_7d": precio_7d(prices),
        "titularidad": titularidad(reports),
        "temporada_pasada": temporada_pasada(d.get("seasons")),
        "calendario": calendario(season, (d.get("team") or {}).get("id")) if season else None,
    }


# --------------------------------------------------------------------------- salida
def _m(x) -> str:
    return "—" if x is None else f"{x / 1e6:.2f}M"


def linea(m: dict) -> str:
    reg = (m["regularidad"] or {}).get("etiqueta", "—")
    rp = m["rango_precio"]
    rango = f"{rp['pct']}% ({rp['nivel']})" if rp else "—"
    tit = m["titularidad"]
    tit_s = f"{tit['pct']}% tit ({tit['titular']}/{tit['partidos']})" if tit else "—"
    cal = m["calendario"] or {}
    cal_s = f"{cal['media']} {cal['nivel']}" if cal.get("media") is not None else "—"
    t7 = "—" if m["tendencia_7d"] is None else f"{m['tendencia_7d']:+.1f}%"
    epp = "—" if m["eur_por_punto"] is None else f"{m['eur_por_punto'] / 1e3:.0f}k€/pt"
    tp = m["temporada_pasada"] or {}
    tp_s = f"{tp['combinada']}" if tp.get("combinada") is not None else "—"
    return (f"{m['nombre']} ({m['pos']}, {m['equipo']}) {_m(m['precio'])} · media "
            f"{'—' if m['media'] is None else m['media']} en {m['partidos']} · {epp} · {reg} · rango {rango} · 7d {t7} → {_m(m['precio_7d'])}"
            f" · {tit_s} · calendario {cal_s} · pasada {tp_s}"
            + ("" if m["estado"] in (None, "ok") else f" · ⚠️ {m['estado']}"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("jugadores", nargs="*", help="nombres, slugs o ids")
    ap.add_argument("--plantilla", action="store_true")
    ap.add_argument("--mercado", action="store_true")
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args()

    cfg = load_config()
    allp = (cj(cfg, "all-players")["data"].get("players")) or {}
    slug_de = lambda x: (allp.get(str(x)) or {}).get("slug")  # noqa: E731

    objetivo = []
    for x in args.jugadores:
        hallados = buscar(allp, x)
        if len(hallados) > 1:
            print(f"'{x}' es ambiguo: " + ", ".join(h["slug"] for h in hallados[:8]), file=sys.stderr)
        objetivo += [h["slug"] for h in hallados[:1]] or [x]
    if args.plantilla:
        objetivo += [slug_de(p["id"]) for p in cj(cfg, "team")["data"].get("players") or []]
    if args.mercado:
        ventas = cj(cfg, "market")["data"].get("sales") or []
        objetivo += [slug_de((s.get("player") or {}).get("id")) for s in ventas]
    objetivo = [s for s in dict.fromkeys(objetivo) if s]
    if not objetivo:
        ap.error("di qué jugadores (slug/id), --plantilla o --mercado")

    season = cj(cfg, "season")["data"]
    salida = []
    for slug in objetivo:
        try:
            salida.append(metricas(ficha(cfg, slug), season))
        except Exception as exc:  # noqa: BLE001
            salida.append({"slug": slug, "error": str(exc)[:160]})

    if args.as_json:
        print(json.dumps(salida, ensure_ascii=False, indent=1))
    else:
        for m in salida:
            print(f"{m['slug']}: ERROR {m['error']}" if "error" in m else linea(m))
    return 0


if __name__ == "__main__":
    sys.exit(main())
