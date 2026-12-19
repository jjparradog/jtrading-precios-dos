"""Medición de arbitraje entre exchanges de cripto. Solo mide: no opera, no tiene claves, no mueve nada.

Cada vez que corre, lee el libro de órdenes público (APIs de mercado sin clave) de cada exchange,
para cada moneda contra USDT, y calcula para 100, 500 y 1.000 USDT:
  - comprar en el exchange más barato recorriendo su libro (no solo el mejor precio),
  - vender en el más caro recorriendo su libro,
  - restar la comisión de tomador de cada lado (tarifa de lista del nivel más bajo, aproximada).
El retiro para mover las monedas no se resta en cada operación: se asume que hay saldo en ambos
exchanges y se rebalancea de vez en cuando. Su costo aproximado va aparte.

Si un exchange no responde desde el servidor (algunos bloquean Estados Unidos), se anota y se sigue.
Salida: datos/historico/arbitraje.json (último resumen) y arbitraje.csv (una fila por moneda y corrida).
"""
import csv
import json
import os
import time
import urllib.request
from datetime import datetime, timezone

MONEDAS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "TRX", "LTC", "LINK", "AVAX"]
MONTOS = [100, 500, 1000]
# Comisión de tomador por lado, tarifa de lista del nivel más bajo (aproximada; cambia con descuentos y nivel).
COMISION = {"binance": 0.0010, "okx": 0.0010, "kucoin": 0.0010, "gate": 0.0010, "bitget": 0.0010, "mexc": 0.0005,
            "bybit": 0.0010, "htx": 0.0020, "kraken": 0.0040, "coinbase": 0.0060, "bitstamp": 0.0040}
AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(AQUI, "historico", "arbitraje")
UA = "jtrading-precios/1.0 (medicion en papel)"


def leer(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def libro(ex, m):
    """(asks, bids) como listas [(precio, cantidad)] ordenadas."""
    if ex == "binance":
        d = leer(f"https://data-api.binance.vision/api/v3/depth?symbol={m}USDT&limit=100")
        a, b = d["asks"], d["bids"]
    elif ex == "okx":
        d = leer(f"https://www.okx.com/api/v5/market/books?instId={m}-USDT&sz=100")["data"][0]
        a, b = d["asks"], d["bids"]
    elif ex == "kucoin":
        d = leer(f"https://api.kucoin.com/api/v1/market/orderbook/level2_100?symbol={m}-USDT")["data"]
        a, b = d["asks"], d["bids"]
    elif ex == "gate":
        d = leer(f"https://api.gateio.ws/api/v4/spot/order_book?currency_pair={m}_USDT&limit=100")
        a, b = d["asks"], d["bids"]
    elif ex == "bitget":
        d = leer(f"https://api.bitget.com/api/v2/spot/market/orderbook?symbol={m}USDT&limit=100")["data"]
        a, b = d["asks"], d["bids"]
    elif ex == "mexc":
        d = leer(f"https://api.mexc.com/api/v3/depth?symbol={m}USDT&limit=100")
        a, b = d["asks"], d["bids"]
    elif ex == "bybit":
        d = leer(f"https://api.bybit.com/v5/market/orderbook?category=spot&symbol={m}USDT&limit=100")["result"]
        a, b = d["a"], d["b"]
    elif ex == "htx":
        d = leer(f"https://api.htx.com/market/depth?symbol={m.lower()}usdt&type=step0&depth=20")["tick"]
        a, b = d["asks"], d["bids"]
    elif ex == "kraken":
        par = {"BTC": "XBT", "DOGE": "XDG"}.get(m, m) + "USDT"
        d = leer(f"https://api.kraken.com/0/public/Depth?pair={par}&count=100")
        if d.get("error"):
            raise LookupError(d["error"])
        d = next(iter(d["result"].values()))
        a, b = d["asks"], d["bids"]
    elif ex == "coinbase":
        d = leer(f"https://api.exchange.coinbase.com/products/{m}-USDT/book?level=2")
        a, b = d["asks"][:100], d["bids"][:100]
    elif ex == "bitstamp":
        d = leer(f"https://www.bitstamp.net/api/v2/order_book/{m.lower()}usdt/")
        a, b = d["asks"][:100], d["bids"][:100]
    a = sorted(((float(x[0]), float(x[1])) for x in a), key=lambda x: x[0])
    b = sorted(((float(x[0]), float(x[1])) for x in b), key=lambda x: -x[0])
    if not a or not b:
        raise LookupError("libro vacío")
    return a, b


def comprar(asks, usdt):
    """Monedas que se obtienen gastando usdt; None si el libro no alcanza."""
    q, resto = 0.0, usdt
    for p, c in asks:
        gasto = min(resto, p * c)
        q += gasto / p
        resto -= gasto
        if resto <= 1e-9:
            return q
    return None


def vender(bids, q):
    """USDT que se obtienen vendiendo q monedas; None si el libro no alcanza."""
    u, resto = 0.0, q
    for p, c in bids:
        v = min(resto, c)
        u += v * p
        resto -= v
        if resto <= 1e-12:
            return u
    return None


def main():
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    fallas, resumen = {}, {}
    filas = []
    for m in MONEDAS:
        libros = {}
        for ex in COMISION:
            try:
                libros[ex] = libro(ex, m)
            except Exception as e:
                fallas.setdefault(ex, f"{type(e).__name__}: {str(e)[:60]}")
            time.sleep(0.2)
        if len(libros) < 2:
            continue
        r = {"exchanges": len(libros)}
        for monto in MONTOS:
            mejor = None
            for ec, (asks, _) in libros.items():
                q = comprar(asks, monto)
                if q is None:
                    continue
                q *= 1 - COMISION[ec]
                for ev, (_, bids) in libros.items():
                    if ev == ec:
                        continue
                    u = vender(bids, q)
                    if u is None:
                        continue
                    neto = u * (1 - COMISION[ev]) - monto
                    bruto_pct = (bids[0][0] / asks[0][0] - 1) * 100
                    if mejor is None or neto > mejor["neto_usdt"]:
                        mejor = {"compra": ec, "venta": ev, "neto_usdt": round(neto, 3), "neto_pct": round(neto / monto * 100, 3),
                                 "diferencia_bruta_pct": round(bruto_pct, 3)}
            r[str(monto)] = mejor
        resumen[m] = r
        if r.get("1000"):
            x = r["1000"]
            filas.append([ahora, m, len(libros), x["compra"], x["venta"], x["diferencia_bruta_pct"], x["neto_pct"],
                          (r.get("100") or {}).get("neto_pct"), (r.get("500") or {}).get("neto_pct")])
    for ex in list(fallas):
        if any(ex in [v.get("compra"), v.get("venta")] for r in resumen.values() for v in r.values() if isinstance(v, dict)):
            pass
    os.makedirs(os.path.dirname(SALIDA), exist_ok=True)
    json.dump({"actualizado": ahora, "comision_tomador": COMISION, "no_respondieron": fallas, "monedas": resumen,
               "nota": "Neto después de comisiones de tomador en ambos lados, sin contar retiros (se asume saldo en ambos exchanges)."},
              open(SALIDA + ".json", "w"), indent=1)
    nuevo = not os.path.exists(SALIDA + ".csv")
    with open(SALIDA + ".csv", "a", newline="") as f:
        w = csv.writer(f)
        if nuevo:
            w.writerow(["fecha", "moneda", "exchanges", "compra", "venta", "diferencia_bruta_pct", "neto_1000_pct", "neto_100_pct", "neto_500_pct"])
        w.writerows(filas)
    for m, r in resumen.items():
        x = r.get("1000")
        print(m, r["exchanges"], x, flush=True)
    print("no respondieron:", fallas)


if __name__ == "__main__":
    main()
