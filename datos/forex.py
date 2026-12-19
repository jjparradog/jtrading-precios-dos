"""Tipos de cambio diarios desde 2005, de Frankfurter (frankfurter.dev), sin clave.

Frankfurter junta las tasas de referencia de bancos centrales (el Banco Central Europeo y
otros). Es un precio por día, no velas: no hay apertura, máximo ni mínimo. Por eso en
JTrading solo sirven las estrategias que miran el cierre (los filtros de tendencia).
Escribe datos/historico/forex/{PAR}.csv con columnas timestamp,close.
Tipos de cambio: Frankfurter (frankfurter.dev).
"""
import csv, json, os, sys, time, urllib.request
from datetime import date, datetime, timezone

UA = "jtrading-datos/1.0 (datos publicos)"
AQUI = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(AQUI, "historico", "forex")
DESDE = 2005
# par en convención de mercado -> (moneda contra USD, invertir)
PARES = {"EURUSD": ("EUR", True), "GBPUSD": ("GBP", True), "AUDUSD": ("AUD", True), "USDJPY": ("JPY", False),
         "USDCHF": ("CHF", False), "USDCAD": ("CAD", False), "USDMXN": ("MXN", False), "USDBRL": ("BRL", False),
         "USDCOP": ("COP", False)}


def pedir(url):
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            ultimo = e
            time.sleep(10 * (i + 1))
    raise ultimo


def serie(moneda, desde, hasta):
    """{fecha: tasa} de USD a la moneda. Prueba la API v2 y, si falla, la v1."""
    out = {}
    try:
        d = pedir(f"https://api.frankfurter.dev/v2/rates?from={desde}&to={hasta}&base=USD&quotes={moneda}")
        filas = d if isinstance(d, list) else d.get("rates", d.get("data", []))
        if isinstance(filas, list):
            for x in filas:
                if (x.get("quote") or moneda) == moneda and x.get("rate") is not None:
                    out[x["date"]] = float(x["rate"])
        elif isinstance(filas, dict):
            for f, v in filas.items():
                if isinstance(v, dict) and moneda in v:
                    out[f] = float(v[moneda])
    except Exception:
        pass
    if not out:
        d = pedir(f"https://api.frankfurter.dev/v1/{desde}..{hasta}?base=USD&symbols={moneda}")
        for f, v in d.get("rates", {}).items():
            if moneda in v:
                out[f] = float(v[moneda])
    return out


def main():
    os.makedirs(DIR, exist_ok=True)
    hoy = date.today().isoformat()
    estado = {}
    for par, (mon, inv) in PARES.items():
        tasas = {}
        try:
            for y in range(DESDE, date.today().year + 1, 5):   # de a 5 años por pedido
                tasas.update(serie(mon, f"{y}-01-01", min(f"{y + 4}-12-31", hoy)))
                time.sleep(1)
            if not tasas:
                raise RuntimeError("sin datos")
            with open(os.path.join(DIR, f"{par}.csv"), "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["timestamp", "close"])
                for d_, v in sorted(tasas.items()):
                    ts = int(datetime.strptime(d_[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
                    w.writerow([ts, round(1 / v if inv else v, 6)])
            estado[par] = {"ok": True, "dias": len(tasas), "desde": min(tasas), "hasta": max(tasas)}
        except Exception as e:
            estado[par] = {"ok": False, "nota": f"{type(e).__name__}: {str(e)[:100]}"}
        print(par, estado[par], flush=True)
    json.dump({"actualizado": datetime.now(timezone.utc).isoformat(timespec="seconds"), "pares": estado},
              open(os.path.join(DIR, "estado.json"), "w"), indent=1)
    return 0 if any(v["ok"] for v in estado.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
