#!/usr/bin/env python3
"""Reglas de la liga que cambian cómo juega El Ojeador, y cuáles están probadas (2026-12-13).

El Ojeador se ha probado en UNA liga, con las reglas de abajo (`PROBADO`). Con otras puede
funcionar igual o fallar en algo. `configurar.py liga` lee las reglas de tu liga y te dice
cuáles son distintas, para que lo sepas y, si lo pruebas, lo cuentes.
"""
from __future__ import annotations

# clave de Biwenger -> (cómo se llama para una persona, valor probado, cómo se lee cada valor)
PROBADO: dict[str, tuple[str, object, dict]] = {
    "scoreID": ("Sistema de puntos", 1, {1: "el de por defecto"}),
    "type": ("Tipo de liga", "normal", {}),
    "auctions": ("Subastas en el mercado", True, {True: "sí", False: "no"}),
    "clause": ("Cláusulas", "disabled", {"disabled": "desactivadas"}),
    "loans": ("Cesiones", "disabled", {"disabled": "desactivadas"}),
    "exchanges": ("Intercambios entre managers", False, {True: "sí", False: "no"}),
    "envelopes": ("Sobres", "disabled", {"disabled": "desactivados"}),
    "salariesFixed": ("Salarios fijos", 0, {0: "no"}),
    "salariesVariable": ("Salarios variables", 0, {0: "no"}),
    "maximumBid": ("Puja máxima", "quarterTeam", {"quarterTeam": "saldo + 25 % del equipo"}),
    "balance": ("Saldo de los rivales", "hidden", {"hidden": "oculto"}),
    "bonusAllowNegative": ("Bonos negativos", False, {True: "sí", False: "no"}),
    "marketSpeed": ("Mercado", "daily", {"daily": "diario"}),
    "transfersMode": ("Traspasos", "instant", {"instant": "al momento"}),
    "immediateSales": ("Venta inmediata al mercado", 0, {0: "no"}),
    "autoSale": ("Venta automática", 0, {0: "no"}),
    "lineupCaptain": ("Capitán", True, {True: "sí", False: "no"}),
    "lineupReserves": ("Suplentes que entran solos", False, {True: "sí", False: "no"}),
    "lineupCoach": ("Entrenador en la alineación", False, {True: "sí", False: "no"}),
    "lineupStriker": ("Delantero estrella", False, {True: "sí", False: "no"}),
    "teamMaxSize": ("Máximo de jugadores", 20, {}),
    "teamMaxClubPlayers": ("Máximo por equipo de LaLiga", 0, {0: "sin límite"}),
    "teamMaxValue": ("Valor máximo de plantilla", 0, {0: "sin límite"}),
    "jackpot": ("Bote", 0, {0: "no"}),
}


def _texto(valor, nombres: dict) -> str:
    if valor in nombres:
        return str(nombres[valor])
    return "sí" if valor is True else "no" if valor is False else str(valor)


def reglas_de(liga: dict) -> dict:
    """Solo las reglas de `PROBADO` (nunca el código de invitación ni nada más)."""
    data = (liga or {}).get("data") or {}
    ajustes = data.get("settings") or {}
    return {k: (data.get(k) if k in ("scoreID", "type") else ajustes.get(k))
            for k in PROBADO if (data.get(k) if k in ("scoreID", "type") else ajustes.get(k)) is not None}


def sin_probar(reglas: dict) -> list[str]:
    """Reglas de tu liga distintas de las probadas, explicadas para una persona."""
    fuera = []
    for clave, (nombre, probado, nombres) in PROBADO.items():
        if clave in reglas and reglas[clave] != probado:
            fuera.append(f"{nombre}: {_texto(reglas[clave], nombres)} "
                         f"(probado con: {_texto(probado, nombres)})")
    return fuera
