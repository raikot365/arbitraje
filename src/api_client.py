import json
import logging
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from src.config import OFICIAL_ENTITIES, CRIPTO_EXCHANGES, BRIDGE_LIST

logger = logging.getLogger(__name__)

class APIClient:
    def __init__(self):
        self.session = requests.Session()
    
    def get_initial_tasas(self):
        tasas = {"Ninguna (0%)": 0.0}
        try:
            r1 = self.session.get("https://rendimientos.co/api/config", timeout=10)
            r1.raise_for_status()
            for item in r1.json().get("garantizados", []):
                name = item.get("nombre", "")
                clean = name.lower().replace("á", "a")
                tna = float(item.get("tna", 0))
                if any(x in clean for x in ["uala", "naranja", "fiwind"]):
                    tasas[f"{name} ({tna}%)"] = tna
                    
            r2 = self.session.get("https://rendimientos.co/api/fci", timeout=10)
            r2.raise_for_status()
            for item in r2.json().get("data", []):
                name = item.get("nombre", "")
                tna = float(item.get("tna", 0))
                if "cocos" in name.lower(): tasas[f"Cocos FCI ({tna}%)"] = tna
                elif "mercado fondo" in name.lower(): tasas[f"Mercado Pago ({tna}%)"] = tna
        except requests.RequestException as e:
            logger.error(f"Error fetching tasas: {e}")
        except Exception as e:
            logger.error(f"Unexpected error parsing tasas: {e}")
        return tasas

    def fetch_fees(self):
        try:
            r = self.session.get("https://criptoya.com/api/fees", timeout=10)
            r.raise_for_status()
            data = r.json()
            fees = {}
            for ex, assets in data.items():
                fees[ex] = {}
                for coin, networks in assets.items():
                    try:
                        min_fee = min(net.get("withdraw", 0) for net in networks.values())
                        fees[ex][coin] = min_fee
                    except:
                        pass
            for eid, name in CRIPTO_EXCHANGES.items():
                if eid in fees:
                    fees[name.lower()] = fees[eid]
            return fees
        except ValueError as e:
            logger.error(f"Invalid JSON fetching fees: {e}")
        except requests.RequestException as e:
            logger.error(f"Error fetching fees: {e}")
        except Exception as e:
            logger.error(f"Unexpected error parsing fees: {e}")
        return {}

    def fetch_mep_full(self):
        try:
            r = self.session.get("https://criptoya.com/api/dolar", timeout=10)
            r.raise_for_status()
            data = r.json()
            return {"ci": float(data["mep"]["al30"]["ci"]["price"]), "24hs": float(data["mep"]["al30"]["24hs"]["price"])}
        except ValueError as e:
            logger.error(f"Invalid JSON fetching mep: {e}")
        except requests.RequestException as e:
            logger.error(f"Error fetching mep: {e}")
        except Exception as e:
            logger.error(f"Unexpected error parsing mep: {e}")
        return None

    def fetch_parities(self, active_bridges):
        p = {}
        try:
            r = self.session.get("https://criptoya.com/api/usdt/usd/0.1", timeout=10)
            r.raise_for_status()
            data = r.json()
            for ex in active_bridges:
                if ex in data:
                    p[ex] = (ex, float(data[ex].get("totalAsk", 0)), float(data[ex].get("totalBid", 0)))
                else:
                    p[ex] = (ex, None, None)
        except ValueError as e:
            logger.error(f"Invalid JSON fetching parities: {e}")
        except requests.RequestException as e:
            logger.error(f"Error fetching parities: {e}")
        except Exception as e:
            logger.error(f"Unexpected error parsing parities: {e}")
        return p

    def fetch_oficial_api(self, active_keys):
        try:
            r = self.session.get("https://api.comparadolar.ar/usd", timeout=15)
            r.raise_for_status()
            p = {}
            for item in r.json():
                slug = item.get("name", "").lower().replace(" ", "").replace("á", "a")
                if f"oficial_{slug}" in active_keys:
                    pretty = OFICIAL_ENTITIES.get(slug, item.get("prettyName", slug).replace("á", "a"))
                    p[pretty] = {"ask": float(item.get("ask", 0)), "bid": float(item.get("bid", 0))}
            return p
        except ValueError as e:
            logger.error(f"Invalid JSON fetching oficial: {e}")
        except requests.RequestException as e:
            logger.error(f"Error fetching oficial: {e}")
        except Exception as e:
            logger.error(f"Unexpected error parsing oficial: {e}")
        return {}

    def fetch_coin_criptoya(self, active_ids, coin="usdt"):
        p = {}
        try:
            r = self.session.get(f"https://criptoya.com/api/{coin}/ars/0.1", timeout=10)
            r.raise_for_status()
            data = r.json()
            for eid, details in data.items():
                if eid in active_ids:
                    name = CRIPTO_EXCHANGES.get(eid, eid.capitalize())
                    p[name] = {"ask": float(details["totalAsk"]), "bid": float(details["totalBid"])}
        except ValueError as e:
            logger.error(f"Invalid JSON fetching {coin}: {e}")
        except requests.RequestException as e:
            logger.error(f"Error fetching {coin}: {e}")
        except Exception as e:
            logger.error(f"Unexpected error parsing {coin}: {e}")
        return p

    def fetch_usdt_criptoya(self, active_ids):
        return self.fetch_coin_criptoya(active_ids, "usdt")

    def fetch_binance_tickers(self):
        try:
            r = self.session.get('https://api.binance.com/api/v3/ticker/bookTicker', timeout=10)
            r.raise_for_status()
            data = r.json()
            tickers = {}
            for t in data:
                tickers[t["symbol"]] = {"ask": float(t["askPrice"]), "bid": float(t["bidPrice"])}
            return tickers
        except Exception as e:
            logger.error(f"Error fetching Binance tickers: {e}")
        return {}

    def fetch_calculator_prices(self, cripto_keys=None, bridge_keys=None, only_binance_spot=True):
        """
        Obtiene manualmente los precios para las calculadoras USDT -> USDC -> USD y USDT -> USD:
        - Si only_binance_spot=True: consulta todos los pares en Binance Spot (USDTARS, USDCUSDT, USDCUSD, USDTUSD).
        - Si only_binance_spot=False: consulta el mejor precio en CriptoYa (usdt/ars, usdc/usd, usdt/usd) y USDCUSDT en Binance Spot.
        """
        result = {
            "usdt_ars": None,
            "usdc_usdt": None,
            "usdc_usd": None,
            "usdt_usd": None,
        }

        if only_binance_spot:
            try:
                symbols = json.dumps(["USDTARS", "USDCUSDT", "USDCUSD", "USDTUSD"], separators=(",", ":"))
                r = self.session.get(
                    "https://api.binance.com/api/v3/ticker/bookTicker",
                    params={"symbols": symbols},
                    timeout=10,
                )
                r.raise_for_status()
                tickers = {t["symbol"]: t for t in r.json() if isinstance(t, dict) and "symbol" in t}

                if "USDTARS" in tickers:
                    ask = float(tickers["USDTARS"].get("askPrice", 0) or 0)
                    if ask > 0:
                        result["usdt_ars"] = {"price": ask, "exchange": "Binance Spot"}

                if "USDCUSDT" in tickers:
                    ask = float(tickers["USDCUSDT"].get("askPrice", 0) or 0)
                    if ask > 0:
                        result["usdc_usdt"] = {"price": ask, "exchange": "Binance Spot"}

                if "USDCUSD" in tickers:
                    bid = float(tickers["USDCUSD"].get("bidPrice", 0) or 0)
                    if bid > 0:
                        result["usdc_usd"] = {"price": bid, "exchange": "Binance Spot"}

                if "USDTUSD" in tickers:
                    bid = float(tickers["USDTUSD"].get("bidPrice", 0) or 0)
                    if bid > 0:
                        result["usdt_usd"] = {"price": bid, "exchange": "Binance Spot"}
            except Exception as e:
                logger.error(f"Error fetching calculator prices from Binance Spot: {e}")
            return result

        active_cripto = cripto_keys if cripto_keys else list(CRIPTO_EXCHANGES.keys())
        active_bridges = bridge_keys if bridge_keys else list(BRIDGE_LIST.keys())

        # 1. Precio de compra de USDT en ARS (menor ask > 0)
        try:
            p_usdt = self.fetch_coin_criptoya(active_cripto, "usdt")
            valid_usdt = {k: v for k, v in p_usdt.items() if v.get("ask", 0) > 0}
            if valid_usdt:
                best_ex = min(valid_usdt, key=lambda x: valid_usdt[x]["ask"])
                result["usdt_ars"] = {"price": valid_usdt[best_ex]["ask"], "exchange": best_ex}
        except Exception as e:
            logger.error(f"Error fetching calculator USDT/ARS: {e}")

        # 2. Tasa USDC/USDT en Binance Spot (askPrice: cuántos USDT cuesta 1 USDC)
        try:
            r = self.session.get(
                "https://api.binance.com/api/v3/ticker/bookTicker",
                params={"symbol": "USDCUSDT"},
                timeout=10,
            )
            r.raise_for_status()
            data = r.json()
            ask_price = float(data.get("askPrice", 0))
            if ask_price > 0:
                result["usdc_usdt"] = {"price": ask_price, "exchange": "Binance Spot"}
        except Exception as e:
            logger.error(f"Error fetching calculator USDC/USDT: {e}")

        # 3. Paridad USDC/USD y USDT/USD en CriptoYa (mayor totalBid > 0 para vender cripto y recibir USD)
        for coin, key in [("usdc", "usdc_usd"), ("usdt", "usdt_usd")]:
            try:
                r = self.session.get(f"https://criptoya.com/api/{coin}/usd/0.1", timeout=10)
                r.raise_for_status()
                data = r.json()
                candidates = {}
                for eid, details in data.items():
                    if not isinstance(details, dict):
                        continue
                    bid = float(details.get("totalBid", 0) or 0)
                    if bid > 0 and eid in active_bridges:
                        name = BRIDGE_LIST.get(eid, CRIPTO_EXCHANGES.get(eid, eid.capitalize()))
                        candidates[name] = bid
                # Fallback a todos los exchanges conocidos si ninguno de los bridges activos devolvió precio
                if not candidates:
                    for eid, details in data.items():
                        if not isinstance(details, dict):
                            continue
                        bid = float(details.get("totalBid", 0) or 0)
                        if bid > 0:
                            name = BRIDGE_LIST.get(eid, CRIPTO_EXCHANGES.get(eid, eid.capitalize()))
                            candidates[name] = bid
                if candidates:
                    best_ex = max(candidates, key=lambda x: candidates[x])
                    result[key] = {"price": candidates[best_ex], "exchange": best_ex}
            except Exception as e:
                logger.error(f"Error fetching calculator {coin.upper()}/USD: {e}")

        return result
