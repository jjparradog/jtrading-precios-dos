# jtrading-precios-dos

Precios públicos de criptomonedas y dos series públicas de la Reserva Federal, bajados una vez al día por GitHub Actions.
Aquí solo hay datos y el script corto que los baja: no hay estrategias, señales ni cuentas,
y no se usa ninguna clave.

- Velas de Coinbase contra USD: 1h y 1d desde 2020, y 4h armadas de las de 1h.
- Tasa efectiva de fondos federales (EFFR), diaria desde 2020, de la API pública de la Fed de Nueva York (`datos/historico/fed/EFFR.csv`).
- Índice amplio del dólar (DTWEXBGS), diario desde 2020, de FRED, la Reserva Federal de St. Louis (`datos/historico/fred/`).
- Monedas: las marcadas como activas en `datos/monedas.json`.
- Qué respondió en la última corrida: `datos/historico/estado.json`.

Correrlo a mano: `python3 datos/precios.py` (Python 3.10 o más, sin dependencias).

## Avisos de las fuentes

EFFR: © Federal Reserve Bank of New York. Content from the New York Fed subject to the Terms of Use at newyorkfed.org.
The New York Fed is not responsible for publication of the EFFR by this repository, does not sanction or endorse any
particular republication, and has no liability for your use. Fuente gratuita: https://www.newyorkfed.org/markets/reference-rates/effr

Este repositorio no está afiliado a la Fed de Nueva York, a la Reserva Federal de St. Louis ni a Coinbase.

## Avisos de reguladores

`datos/historico/alertas.json`: fecha, fuente, país, título y enlace de los avisos públicos más
recientes de la Superfinanciera (Colombia), la SEC y la CFTC (EE.UU.), la CNMV (España) y la ESMA
(Unión Europea). Se leen una vez al día de sus páginas públicas, respetando robots.txt. Los
avisos son de cada regulador; aquí solo se guarda el título y el enlace a la fuente.

## Forex

`datos/historico/forex/{PAR}.csv`: un tipo de cambio por día desde 2005 (EURUSD, GBPUSD, AUDUSD,
USDJPY, USDCHF, USDCAD, USDMXN, USDBRL y USDCOP si está disponible), de Frankfurter
(frankfurter.dev), que junta las tasas de referencia de bancos centrales. Sin clave. Es un
precio por día, no velas. Tipos de cambio: Frankfurter (frankfurter.dev).

## Stablecoins

`datos/historico/stablecoins.json`: precio de USDT, USDC y FDUSD frente a 1 USD, capitalización,
cambio de 24 horas y precio diario de los últimos 90 días, cada 6 horas. Sirve para ver si una
stablecoin se separa del dólar. Datos de [CoinGecko](https://www.coingecko.com).

## Universo cripto y tendencias

`datos/historico/universo.json`: las 25 criptomonedas que cumplen reglas fijas (entre las 100 de
mayor capitalización, sin stablecoins ni fichas envueltas, volumen diario de 20 millones de USD o
más y al menos 24 meses de velas en Binance) y las 10 que más subieron en 30 días fuera de ese
grupo, marcadas "a prueba". Datos de [CoinGecko](https://www.coingecko.com) y del listado
público de [Binance Vision](https://data.binance.vision) (solo se mira qué archivos existen).
