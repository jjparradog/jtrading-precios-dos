"""Precio de las stablecoins frente a 1 USD, de la API pública de CoinGecko, sin clave.

Sirve para vigilar si una stablecoin se separa de su paridad con el dólar. Guarda el precio
de hoy, la capitalización, el cambio de 24 horas y el precio diario de los últimos 90 días,
con el mayor desvío del periodo. Escribe datos/historico/stablecoins.json.
Datos: CoinGecko (coingecko.com).
"""
import json, os, time, urllib.request
from datetime import datetime, timezone

UA = "jtrading-datos/1.0 (datos publicos)"
AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(AQUI, "historico", "stablecoins.json")
API = "https://api.coingecko.com/api/v3"
# id de CoinGecko -> (símbolo, emisor, página oficial de reservas)
MONEDAS = {
    "tether": ("USDT", "Tether", "https://tether.to/en/transparency/"),
    "usd-coin": ("USDC", "Circle", "https://www.circle.com/transparency"),
    "first-digital-usd": ("FDUSD", "First Digital", "https://firstdigitallabs.com/transparency"),
}


def pedir(url):
    ultimo = None
    for i in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            ultimo = e
            time.sleep(20 * (i + 1))   # la API sin clave admite pocas consultas por minuto
    raise ultimo


def main():
    ids = ",".join(MONEDAS)
    hoy = pedir(f"{API}/simple/price?ids={ids}&vs_currencies=usd&include_market_cap=true&include_24hr_change=true&include_last_updated_at=true")
    out = {"actualizado": datetime.now(timezone.utc).isoformat(timespec="seconds"), "fuente": "CoinGecko", "monedas": {}}
    for cid, (sim, emisor, reservas) in MONEDAS.items():
        h = hoy.get(cid, {})
        fila = {"simbolo": sim, "emisor": emisor, "reservas": reservas, "precio": h.get("usd"),
                "capitalizacion": h.get("usd_market_cap"), "cambio_24h_pct": h.get("usd_24h_change"),
                "hora": datetime.fromtimestamp(h["last_updated_at"], timezone.utc).isoformat(timespec="minutes") if h.get("last_updated_at") else None}
        try:
            time.sleep(15)
            serie = pedir(f"{API}/coins/{cid}/market_chart?vs_currency=usd&days=90&interval=daily")["prices"]
            fila["serie"] = [[datetime.fromtimestamp(t / 1000, timezone.utc).strftime("%Y-%m-%d"), round(p, 5)] for t, p in serie]
            desv = [abs(p - 1) * 100 for _, p in fila["serie"]]
            fila["desvio_max_90d_pct"] = round(max(desv), 3) if desv else None
        except Exception as e:
            fila["serie"], fila["error_serie"] = [], str(e)[:120]
        out["monedas"][sim] = fila
        print(sim, fila["precio"], fila.get("desvio_max_90d_pct"))
    if not any(m["precio"] for m in out["monedas"].values()):
        raise SystemExit("CoinGecko no devolvió precios")
    os.makedirs(os.path.dirname(SALIDA), exist_ok=True)
    with open(SALIDA, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
