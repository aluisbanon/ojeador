#!/usr/bin/env python3
"""Cuánto pujarán los rivales por un jugador y qué puja hace falta para ganarlo.

Modelo inspirado en Biwtools (biwtools.es, revisado el 2026-10-29) y reimplementado con
nuestro ledger. Biwtools solo lo enseña; aquí alimenta a L1 ("la señal es si algún
rival necesita esa posición y tiene puja_maxima para pagarla").

1. Observaciones: cada compra a la LIGA del ledger (tipo `market`, se resuelven en el
   corte de las 07:00) es una puja ganadora. Sobrepuja = pagado / valor de mercado del
   día anterior - 1. Se anotan además la tendencia de 7 días y si era titular entonces.
2. Curva de la liga (con 8 pujas o más): regresión sobre log(1 + sobrepuja) con
   log(precio) (pendiente entre -1,5 y 0: cuanto más caro, menos % se sobrepuja),
   tendencia 7d (0..4), titularidad (0..0,6, solo si hay 3+ titulares y 3+ suplentes)
   y un ajuste por tramo (cortes 250k/800k/1,5M/4M/8M/12M) encogido n/(n+3) y capado a
   ±25%. Cada rival se personaliza con la media de sus residuos, encogida igual.
3. Si no hay curva, escalera: rival en el tramo (3+) -> rival relativo a la liga en el
   tramo (5+) -> liga en el tramo (5+) -> media global del rival.
4. Tope: la sobrepuja en euros no pasa de 1,25 x la mayor vista en la liga, y nadie
   puja por encima de su `puja_maxima`.
5. Puja sugerida: supera la estimación más alta entre los rivales que NO van sobrados en
   esa posición (más jugadores que la media de la liga), redondeada a la siguiente
   decena de miles. Si un rival sobrado estimaría más, se da también la "puja segura".
6. Cómo pagaría cada rival: con caja, vendiendo (sin bajar de 11 jugadores ni de los
   mínimos por línea, banquillo antes que titulares, cobrando un 95% por el -5% que
   puede ofrecer la liga) o solo estirando la puja máxima ("sobre el papel").

Para un jugador de OTRO MANAGER esto es orientativo: no hay corte, decide su dueño
cuando quiera (ver SKILL.md). Lo útil ahí es saber quién más podría tentarle.

Las cifras de rivales salen de state/verify-latest.json. Si tiene más de 6 h (o con
`--refrescar`) se ejecuta antes verify_state.py, que es de solo lectura.

Uso:
    ./pujas.py raphinha                # un jugador (slug o id)
    ./pujas.py --mercado               # todo lo que está en venta
    ./pujas.py --curva                 # la curva de la liga y de cada rival
    ./pujas.py raphinha --json
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from common import STATE, load_config  # noqa: E402
from metricas import (POS, _fecha, buscar, cj, ficha, parecidos, tendencia_7d,  # noqa: E402
                      titularidad)

VERIFY = STATE / "verify-latest.json"
CACHE_OBS = STATE / "pujas-observaciones.json"
MINIMOS = {"POR": 1, "DEF": 3, "MED": 3, "DEL": 1}

MIN_LIGA_MODELO = 8
MIN_RIVAL_TRAMO = 3
MIN_LIGA_TRAMO = 5
TOPE_EUR = 1.25
CORTES = [250_000, 800_000, 1_500_000, 4_000_000, 8_000_000, 12_000_000]
LOG_075, LOG_125 = math.log(0.75), math.log(1.25)


def tramo(precio: float) -> str:
    return ("0-1M" if precio < 1e6 else "1-5M" if precio < 5e6
            else "5-10M" if precio < 1e7 else ">10M")


def _corte(precio: float) -> int:
    return sum(precio >= c for c in CORTES)


def _cap(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


# --------------------------------------------------------------------------- observaciones
def _precio_dia_anterior(prices: list, ts: int) -> int | None:
    dia = _dt.datetime.fromtimestamp(ts).date()
    previos = [p for p in prices if _fecha(p[0]) < dia]
    return previos[-1][1] if previos else None


def observaciones(cfg: dict) -> list[dict]:
    """Compras a la liga del ledger con su contexto. Cacheadas: el pasado no cambia."""
    ledger = json.loads((ROOT / "skill" / "data" / "ledger.json").read_text(encoding="utf-8"))
    cache = json.loads(CACHE_OBS.read_text(encoding="utf-8")) if CACHE_OBS.exists() else {}
    allp = None
    for clave, e in ledger.get("entries", {}).items():
        if e.get("type") != "market" or clave in cache:
            continue
        if allp is None:
            allp = cj(cfg, "all-players")["data"].get("players") or {}
        slug = (allp.get(str(e["player"])) or {}).get("slug")
        obs = None
        if slug:
            try:
                d = ficha(cfg, slug)
                prices = [p for p in d.get("prices") or []
                          if _fecha(p[0]) < _dt.datetime.fromtimestamp(e["date"]).date()]
                mp = _precio_dia_anterior(prices, e["date"])
                previos = [r for r in d.get("reports") or []
                           if ((r.get("match") or {}).get("date") or 0) < e["date"]]
                tit = titularidad(previos, 3)
                if mp:
                    obs = {"manager": e["user_id"], "nombre": e.get("user"), "ts": e["date"],
                           "jugador": e["player"], "valor": mp, "pagado": e["amount"],
                           "pct": e["amount"] / mp - 1, "trend7d": tendencia_7d(prices),
                           "titular": None if not tit else tit["pct"] >= 50}
            except Exception:  # noqa: BLE001
                obs = None
        cache[clave] = obs
    CACHE_OBS.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    return [o for o in cache.values() if o]


# --------------------------------------------------------------------------- modelo
def _y(pct: float) -> float:
    return math.log(max(1 + pct, 0.5))


def _x_trend(t):
    return 0.0 if t is None else _cap(t, -0.3, 0.3)


def _x_tit(t):
    return 0.0 if t is None else (0.5 if t else -0.5)


def _pendiente(xs, ys, minvar):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return (sxy / sxx if sxx >= n * minvar else 0.0), mx


def ajustar(obs: list[dict]) -> dict | None:
    if len(obs) < MIN_LIGA_MODELO:
        return None
    n = len(obs)
    lx = [math.log(o["valor"]) for o in obs]
    y = [_y(o["pct"]) for o in obs]
    b, mx = _pendiente(lx, y, 0.16)
    b = _cap(b, -1.5, 0)
    a = sum(y) / n - b * mx
    res = [yi - (a + b * xi) for xi, yi in zip(lx, y)]

    tr = [_x_trend(o["trend7d"]) for o in obs]
    c_tr, mt = _pendiente(tr, res, 4e-4)
    c_tr = _cap(c_tr, 0, 4)
    res = [r - c_tr * (t - mt) for r, t in zip(res, tr)]
    a -= c_tr * mt

    ti = [_x_tit(o["titular"]) for o in obs]
    c_ti = 0.0
    if sum(t > 0 for t in ti) >= 3 and sum(t < 0 for t in ti) >= 3:
        c_ti, mti = _pendiente(ti, res, 0.02)
        c_ti = _cap(c_ti, 0, 0.6)
        res = [r - c_ti * (t - mti) for r, t in zip(res, ti)]
        a -= c_ti * mti

    grupos: list[list[float]] = [[] for _ in range(len(CORTES) + 1)]
    for o, r in zip(obs, res):
        grupos[_corte(o["valor"])].append(r)
    offs = [0.0 if not g else _cap(sum(g) / len(g) * len(g) / (len(g) + 3), LOG_075, LOG_125)
            for g in grupos]
    return {"a": a, "b": b, "c_trend": c_tr, "c_titular": c_ti, "offsets": offs, "n": n}


def _pred(m: dict, precio: float, trend, tit) -> float:
    return (m["a"] + m["b"] * math.log(precio) + m["c_trend"] * _x_trend(trend)
            + m["c_titular"] * _x_tit(tit) + m["offsets"][_corte(precio)])


def _sesgo(m: dict, propias: list[dict]) -> float:
    res = [_y(o["pct"]) - _pred(m, o["valor"], o["trend7d"], o["titular"]) for o in propias]
    n = len(res)
    return _cap(sum(res) / n * n / (n + 3), LOG_075, LOG_125)


def _resumen(pcts: list[float]) -> dict:
    return {"n": len(pcts), "media": sum(pcts) / len(pcts)}


class Estimador:
    def __init__(self, obs: list[dict]):
        self.obs = obs
        self.modelo = ajustar(obs)
        self.por_rival: dict[str, list[dict]] = {}
        for o in obs:
            self.por_rival.setdefault(str(o["manager"]), []).append(o)
        self.max_eur = max((o["pct"] * o["valor"] for o in obs), default=0)

    def liga_tramo(self, t: str):
        p = [o["pct"] for o in self.obs if tramo(o["valor"]) == t]
        return _resumen(p) if p else None

    def estimar(self, precio: float, rival: str, techo: float, trend=None, tit=None) -> dict | None:
        propias = self.por_rival.get(str(rival), [])
        t = tramo(precio)
        rt = [o["pct"] for o in propias if tramo(o["valor"]) == t]
        lt = self.liga_tramo(t)
        todas = _resumen([o["pct"] for o in self.obs]) if self.obs else None
        if self.modelo and propias:
            pct = math.exp(_pred(self.modelo, precio, trend, tit) + _sesgo(self.modelo, propias)) - 1
            fuente, n = "curva ajustada al rival", len(propias)
        elif self.modelo:
            pct = math.exp(_pred(self.modelo, precio, trend, tit)) - 1
            fuente, n = "curva de la liga", self.modelo["n"]
        elif len(rt) >= MIN_RIVAL_TRAMO:
            pct, fuente, n = sum(rt) / len(rt), "sus pujas en el tramo", len(rt)
        elif propias and lt and lt["n"] >= MIN_LIGA_TRAMO and todas:
            mr = sum(o["pct"] for o in propias) / len(propias)
            f = _cap((1 + mr) / (1 + todas["media"]), 0.75, 1.25)
            pct, fuente, n = (1 + lt["media"]) * f - 1, "liga en el tramo ajustada al rival", lt["n"]
        elif lt and lt["n"] >= MIN_LIGA_TRAMO:
            pct, fuente, n = lt["media"], "liga en el tramo", lt["n"]
        elif propias:
            pct = sum(o["pct"] for o in propias) / len(propias)
            fuente, n = "media global del rival", len(propias)
        else:
            return None
        importe = precio * (1 + pct)
        capado = importe > precio + self.max_eur * TOPE_EUR
        if capado:
            importe = precio + self.max_eur * TOPE_EUR
        if techo < precio:
            return {"pct": pct, "importe": None, "fuente": fuente, "n": n, "capado": capado}
        importe = max(precio, min(round(importe), techo))
        return {"pct": importe / precio - 1, "importe": importe, "fuente": fuente, "n": n,
                "capado": capado}

    def fiabilidad(self, precio: float, fuente_rival: dict | None) -> tuple[str, str]:
        n = len(self.obs)
        en_tramo = sum(tramo(o["valor"]) == tramo(precio) for o in self.obs)
        if n < MIN_LIGA_MODELO:
            return "baja", f"solo {n} pujas vistas en la liga"
        if en_tramo == 0:
            return "baja", "ninguna puja vista en este tramo de precio: se extrapola"
        if (fuente_rival and fuente_rival["fuente"] == "curva ajustada al rival"
                and fuente_rival["n"] >= 3 and en_tramo >= MIN_LIGA_TRAMO):
            return "alta", f"{en_tramo} pujas en el tramo y {fuente_rival['n']} propias del rival que marca"
        return "media", f"{en_tramo} pujas en el tramo, poco historial del rival que marca"


# --------------------------------------------------------------------------- rivales
def como_pagaria(m: dict, precio: float) -> dict:
    if m["caja"] >= precio:
        return {"como": "caja", "vender": []}
    if m["puja_maxima"] < precio:
        return {"como": "no llega", "vender": []}
    plantilla = m.get("plantilla")
    if plantilla is None:
        return {"como": "sobre el papel", "vender": [], "nota": "sin plantilla en verify"}
    cuenta = {k: 0 for k in MINIMOS}
    for p in plantilla:
        if p["pos"] in cuenta:
            cuenta[p["pos"]] += 1
    total, falta, vender = len(plantilla), precio - m["caja"], []
    # Primero banquillo, y dentro de cada grupo los más caros: menos ventas.
    for p in sorted(plantilla, key=lambda p: (p["en_once"], -p["precio"])):
        if falta <= 0:
            break
        if total - 1 < 11 or cuenta.get(p["pos"], 0) - 1 < MINIMOS.get(p["pos"], 0):
            continue
        vender.append(p)
        total -= 1
        cuenta[p["pos"]] -= 1
        falta -= p["precio"] * 0.95
    if falta <= 0:
        return {"como": f"vendiendo {len(vender)}", "vender": [p["id"] for p in vender]}
    return {"como": "sobre el papel", "vender": []}


def cargar_rivales(cfg: dict, refrescar: bool) -> tuple[dict, str, list[str]]:
    avisos = []
    caduco = not VERIFY.exists() or (
        _dt.datetime.now().timestamp() - VERIFY.stat().st_mtime) / 3600 > 6
    if refrescar or caduco:
        # verify_state necesita `requests`: va con el python del venv de la skill.
        py = cfg["agent"]["client_python"]
        p = subprocess.run([py if Path(py).exists() else sys.executable,
                            str(ROOT / "scripts" / "verify_state.py"), "--save", "--quiet"],
                           capture_output=True, text=True, timeout=600)
        if p.returncode != 0:
            avisos.append(f"verify_state.py falló: {(p.stderr or p.stdout or '').strip()[-200:]}")
    v = json.loads(VERIFY.read_text(encoding="utf-8"))
    edad_h = (_dt.datetime.now().timestamp() - VERIFY.stat().st_mtime) / 3600
    if edad_h > 6:
        avisos.append(f"verify-latest.json tiene {edad_h:.0f} h: cifras de rivales caducas "
                      f"(usa --refrescar)")
    if v.get("aborta"):
        avisos.append("verify_state ABORTÓ: no uses estas cifras de rivales")
    yo = next((uid for uid, m in v["managers"].items() if "balance_real" in m), None)
    rivales = {uid: m for uid, m in v["managers"].items() if uid != yo}
    if any("plantilla" not in m for m in rivales.values()):
        avisos.append("verify-latest.json es anterior a la versión con plantillas: "
                      "'cómo pagaría' no puede calcular ventas (usa --refrescar)")
    return rivales, yo, avisos


def analizar(est: Estimador, rivales: dict, precio: int, pos: str, trend=None, tit=None) -> dict:
    media_pos = None
    conteos = [m["posiciones"].get(pos, 0) for m in rivales.values() if m.get("posiciones")]
    if conteos:
        media_pos = math.ceil(sum(conteos) / len(conteos))
    filas = []
    for uid, m in rivales.items():
        e = est.estimar(precio, uid, m["puja_maxima"], trend, tit)
        en_pos = m["posiciones"].get(pos, 0)
        filas.append({
            "rival": m["nombre"], "id": uid, "puja_maxima": m["puja_maxima"],
            "estimacion": e, "en_pos": en_pos,
            "sobrado": media_pos is not None and en_pos > media_pos,
            "le_falta": pos in (m.get("faltan_para_once") or {}),
            **como_pagaria(m, precio),
        })
    con_cifra = [f for f in filas if f["estimacion"] and f["estimacion"]["importe"]]
    interesados = [f for f in con_cifra if not f["sobrado"]]
    arriba = lambda fs: max(fs, key=lambda f: f["estimacion"]["importe"]) if fs else None  # noqa: E731
    marca, maximo = arriba(interesados), arriba(con_cifra)
    redondeo = lambda x: math.ceil((x + 1) / 1e4) * 1e4  # noqa: E731
    sugerida = max(redondeo(marca["estimacion"]["importe"]), precio) if marca else precio
    segura = None
    if maximo and maximo is not marca:
        s = max(redondeo(maximo["estimacion"]["importe"]), precio)
        segura = {"importe": s, "rival": maximo["rival"]} if s != sugerida else None
    nivel, motivo = est.fiabilidad(precio, marca["estimacion"] if marca else None)
    resumen = {k: sum(f["como"].startswith(k) for f in filas)
               for k in ("caja", "vendiendo", "sobre el papel")}
    return {"precio": precio, "pos": pos, "tramo": tramo(precio), "media_pos_liga": media_pos,
            "sugerida": sugerida, "marca": marca["rival"] if marca else None, "segura": segura,
            "fiabilidad": nivel, "fiabilidad_motivo": motivo,
            "pueden": sum(f["como"] != "no llega" for f in filas), "rivales_total": len(filas),
            "resumen": resumen, "filas": filas}


# --------------------------------------------------------------------------- salida
def _m(x) -> str:
    return "—" if x is None else f"{x / 1e6:.2f}M"


def render(nombre: str, dueño: str, a: dict) -> str:
    out = [f"🎯 {nombre} ({a['pos']}, {_m(a['precio'])}, tramo {a['tramo']}) — {dueño}",
           f"Puja sugerida: {_m(a['sugerida'])}"
           + (f" (supera a {a['marca']})" if a["marca"] else "")
           + f" · fiabilidad {a['fiabilidad']}: {a['fiabilidad_motivo']}"]
    if a["segura"]:
        out.append(f"Puja segura: {_m(a['segura']['importe'])} (por si puja {a['segura']['rival']}, "
                   f"aunque va sobrado en {a['pos']})")
    r = a["resumen"]
    out.append(f"{a['pueden']}/{a['rivales_total']} pueden pujar: {r['caja']} con caja · "
               f"{r['vendiendo']} vendiendo · {r['sobre el papel']} solo sobre el papel")
    for f in sorted(a["filas"], key=lambda f: -((f["estimacion"] or {}).get("importe") or 0)):
        e = f["estimacion"]
        est = (f"{_m(e['importe'])} ({e['pct'] * 100:+.0f}%, {e['fuente']}, n={e['n']})"
               if e and e["importe"] else "—")
        marca = " ↑sobrado" if f["sobrado"] else (" ⚠️le falta" if f["le_falta"] else "")
        out.append(f"  · {f['rival']}: {est} · {f['como']} · máx {_m(f['puja_maxima'])} · "
                   f"{f['en_pos']} en {a['pos']}{marca}")
    return "\n".join(out)


def render_curva(est: Estimador) -> str:
    out = [f"Pujas observadas: {len(est.obs)}"]
    m = est.modelo
    if m:
        out.append(f"Curva: pendiente precio {m['b']:+.2f} · tendencia {m['c_trend']:.2f} · "
                   f"titular {m['c_titular']:.2f}")
        for precio in (300_000, 1_000_000, 3_000_000, 6_000_000, 10_000_000, 15_000_000):
            out.append(f"  {_m(precio)}: {(math.exp(_pred(m, precio, None, None)) - 1) * 100:+.1f}%")
    else:
        out.append(f"Sin curva (hacen falta {MIN_LIGA_MODELO} pujas)")
    for uid, propias in sorted(est.por_rival.items(), key=lambda kv: -len(kv[1])):
        media = sum(o["pct"] for o in propias) / len(propias)
        sesgo = f" · sesgo {(math.exp(_sesgo(m, propias)) - 1) * 100:+.1f}%" if m else ""
        out.append(f"  {propias[0]['nombre']}: {len(propias)} pujas · media {media * 100:+.1f}%{sesgo}")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("jugadores", nargs="*")
    ap.add_argument("--mercado", action="store_true")
    ap.add_argument("--curva", action="store_true")
    ap.add_argument("--refrescar", action="store_true")
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args()

    cfg = load_config()
    est = Estimador(observaciones(cfg))
    if args.curva:
        print(render_curva(est))
        if not args.jugadores and not args.mercado:
            return 0

    db = cj(cfg, "all-players")["data"]
    allp = db.get("players") or {}
    objetivo = list(args.jugadores)
    # El mercado se mira SIEMPRE en vivo, también para un jugador suelto: sin esto,
    # `puja X` no sabía si X estaba en venta ni quién lo vendía (2026-11-02).
    vendedor, mercado_ok = {}, True
    try:
        ventas = cj(cfg, "market")["data"].get("sales") or []
    except Exception:  # noqa: BLE001
        ventas, mercado_ok = [], False
    for s in ventas:
        pid = (s.get("player") or {}).get("id")
        vendedor[str(pid)] = ((s.get("user") or {}).get("name") or "la liga", s.get("price"))
        if args.mercado:
            objetivo.append(str(pid))
    if not objetivo:
        ap.error("di qué jugadores (slug/id), --mercado o --curva")

    rivales, _yo, avisos = cargar_rivales(cfg, args.refrescar)
    if not mercado_ok:
        avisos.append("no pude consultar el mercado: no sé si está en venta")
    salida = []
    for x in dict.fromkeys(objetivo):
        hallados = buscar(allp, x, set(vendedor))
        if len(hallados) != 1:
            if hallados:
                error = "ambiguo: " + ", ".join(h["slug"] for h in hallados[:8])
            else:
                cerca = parecidos(allp, x, vendedor) or parecidos(allp, x)
                error = "no sé qué jugador es (no es que no esté en venta)"
                if cerca:
                    error += ". ¿Quizá " + ", ".join(
                        f"{h['name']}{' (en venta)' if str(h['id']) in vendedor else ''}"
                        for h in cerca) + "?"
            salida.append({"jugador": x, "error": error})
            continue
        info = hallados[0]
        d = ficha(cfg, info["slug"])
        en_venta = str(info["id"]) in vendedor
        dueño, precio = vendedor.get(str(info["id"]), (None, None))
        precio = precio or d.get("price")
        tit = titularidad(d.get("reports") or [], 3)
        a = analizar(est, rivales, precio, POS.get(d.get("position"), "?"),
                     tendencia_7d(d.get("prices") or []), None if not tit else tit["pct"] >= 50)
        salida.append({"jugador": d.get("name"), "slug": d.get("slug"), "id": info["id"],
                       "en_venta": en_venta if mercado_ok else None,
                       "dueño": dueño or "?", **a})

    if args.as_json:
        print(json.dumps({"avisos": avisos, "jugadores": salida}, ensure_ascii=False, indent=1))
        return 0
    for aviso in avisos:
        print(f"⚠️ {aviso}")
    for s in salida:
        if "error" in s:
            print(f"{s['jugador']}: {s['error']}")
            continue
        if s["en_venta"] is None:
            dueño = "mercado sin consultar: no sé si está en venta"
        elif not s["en_venta"]:
            dueño = "❌ NO está en venta ahora mismo: no se puede pujar por él"
        elif s["dueño"] == "la liga":
            dueño = "✅ en venta, libre: se resuelve a las 07:00"
        else:
            dueño = f"✅ en venta, lo vende {s['dueño']}: decide él, sin hora de cierre"
        print(render(s["jugador"], dueño, s))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
