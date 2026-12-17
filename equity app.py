# -*- coding: utf-8 -*-
# =====================================================================
# EQUITY INTRADAY AI AUTO-PICKUP  V1  (17-Dec-2026)
# Purani V127 file ke base pe, lekin ONLY EQUITY. Index / Option / PCR /
# GEX / Expiry / MaxPain - kuch nahi hai is file me.
#
# Purani file se liya gaya:
#  - PRIMARY_SEED_EQUITIES (token ke saath) + Angel scrip master idea
#  - add_indicators (EMA / VWAP session / RSI Wilder / MACD / ATR / ADX / BB)
#  - Forming candle ko closed mat maano (V56 wala rule)
#  - Setting URL query me yaad rakho, refresh pe na ude (V127 wala rule)
#  - Telegram secrets se (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID)
#  - Live na aaye to STALE / FAILED saaf likho, nakli number kabhi nahi
#
# Purani file ki equity wali galtiyan jo yahan FIX hain:
#  1) load_5000_equity_master() import pe hi network karta tha = slow boot.
#     Yahan khulte hi KOI network nahi. Scan dabane pe hi fetch hoga.
#  2) Equity quote/candle sirf Yahoo query1 tha (Cloud pe 403 = FAILED).
#     Yahan pehle Angel batch quote, phir Yahoo query2 > query1.
#  3) 52-week high na mile to price*1.18 nakli bana deta tha. Yahan None.
#  4) ZOMATO / TATAMOTORS purane symbol the. Ab ETERNAL / TMPV.
#  5) Ek stock manually dekhna padta tha. Yahan AUTO-PICKUP scanner hai.
#
# AUTO-PICKUP kaise kaam karta hai (2 stage, isliye fast hai):
#  Stage-1: Poori liquid list (129 stock) ka ek saath snapshot.
#           Angel mode me 50-50 ke batch = sirf 3 request.
#           % move + day range position + VWAP(avgPrice) + turnover se
#           top Long / top Short candidate chune jate hain.
#  Stage-2: Sirf un ~18 candidate ki 5-min candle aati hai, phir
#           15-min confirmation + 7 hisso wala AI matrix (100 number).
#  5000 stock scan karna bewakoofi hai: rate-limit lagega, illiquid
#  stock me trap hoga, aur scan 5 minute lega. Liquid list hi sahi hai.
#
# SAFETY: Is file me ORDER lagane ka code hi NAHI hai. Angel sirf
# READ-ONLY data ke liye hai. Pickup + alert milega, order tu khud
# broker app me lagayega. Galti se bhi real order nahi ja sakta.
# Ye paper / educational tool hai, profit ki guarantee nahi hai.
# =====================================================================

import base64
import gzip
import hashlib
import hmac
import json
import logging
import math
import os
import struct
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, time as dtime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import streamlit as st

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger("equity_ai")

IST = ZoneInfo("Asia/Kolkata")
APP_VERSION = "EQUITY V1.1"
REAL_ORDER_CODE_PRESENT = False  # jaan bujh ke: order function hai hi nahi

# ---------------------------------------------------------------------
# 1. LIQUID EQUITY UNIVERSE  (symbol: name, sector, angel_token ya None)
#    Token purani file ke seed se. Token na ho to Angel scrip master se
#    scan ke time pe milega. Quote me symbol match na ho to stock REJECT
#    hoga - galat stock ka price kabhi nahi dikhega.
# ---------------------------------------------------------------------
UNIVERSE = {
    # --- Core (purani file ke seed, symbol update ke saath) ---
    "RELIANCE": ("Reliance Industries", "Energy", "2885"),
    "TCS": ("Tata Consultancy Services", "IT", "11536"),
    "HDFCBANK": ("HDFC Bank", "Banking", "1333"),
    "ICICIBANK": ("ICICI Bank", "Banking", "4963"),
    "INFY": ("Infosys", "IT", "1594"),
    "SBIN": ("State Bank of India", "PSU Bank", "3045"),
    "BHARTIARTL": ("Bharti Airtel", "Telecom", "10604"),
    "TMPV": ("Tata Motors Passenger Vehicles", "Auto", "3456"),
    "ITC": ("ITC", "FMCG", "1660"),
    "LT": ("Larsen & Toubro", "Infra", "11483"),
    "HINDUNILVR": ("Hindustan Unilever", "FMCG", "1394"),
    "KOTAKBANK": ("Kotak Mahindra Bank", "Banking", "1922"),
    "AXISBANK": ("Axis Bank", "Banking", "5900"),
    "MARUTI": ("Maruti Suzuki", "Auto", "10999"),
    "SUNPHARMA": ("Sun Pharma", "Pharma", "3351"),
    "TITAN": ("Titan Company", "Consumer", "3506"),
    "BAJFINANCE": ("Bajaj Finance", "NBFC", "317"),
    "BAJAJFINSV": ("Bajaj Finserv", "Financials", "16675"),
    "TATASTEEL": ("Tata Steel", "Metals", "3499"),
    "ASIANPAINT": ("Asian Paints", "Paints", "236"),
    "NTPC": ("NTPC", "Power", "11630"),
    "POWERGRID": ("Power Grid Corp", "Power", "14977"),
    "ONGC": ("ONGC", "Oil & Gas", "2475"),
    "COALINDIA": ("Coal India", "Mining", "20374"),
    "M&M": ("Mahindra & Mahindra", "Auto", "2031"),
    "ADANIENT": ("Adani Enterprises", "Diversified", "25"),
    "ADANIPORTS": ("Adani Ports", "Ports", "15083"),
    "WIPRO": ("Wipro", "IT", "3787"),
    "TECHM": ("Tech Mahindra", "IT", "13538"),
    "HCLTECH": ("HCL Technologies", "IT", "7229"),
    "JSWSTEEL": ("JSW Steel", "Metals", "11723"),
    "TATACONSUM": ("Tata Consumer", "FMCG", "3432"),
    "BPCL": ("BPCL", "Refinery", "526"),
    "GRASIM": ("Grasim Industries", "Cement", "1232"),
    "ULTRACEMCO": ("UltraTech Cement", "Cement", "11532"),
    "HEROMOTOCO": ("Hero MotoCorp", "Auto", "1348"),
    "EICHERMOT": ("Eicher Motors", "Auto", "910"),
    "CIPLA": ("Cipla", "Pharma", "694"),
    "DRREDDY": ("Dr Reddy's Labs", "Pharma", "881"),
    "APOLLOHOSP": ("Apollo Hospitals", "Healthcare", "157"),
    "DIVISLAB": ("Divi's Labs", "Pharma", "10940"),
    "BRITANNIA": ("Britannia", "FMCG", "547"),
    "NESTLEIND": ("Nestle India", "FMCG", "17963"),
    "SUZLON": ("Suzlon Energy", "Renewable", None),  # purana token galat tha (360ONE aaya)
    "ETERNAL": ("Eternal (Zomato)", "Consumer Tech", "5097"),
    "JIOFIN": ("Jio Financial", "Financials", "18143"),
    "IRFC": ("IRFC", "Railway PSU", "2029"),
    "RVNL": ("Rail Vikas Nigam", "Railway", None),  # purana token galat tha (ABFRL aaya)
    "IREDA": ("IREDA", "Renewable Finance", None),  # purana token galat tha (bond aaya)
    "IRCTC": ("IRCTC", "Railway", "13611"),
    "HAL": ("Hindustan Aeronautics", "Defence", "2303"),
    "BEL": ("Bharat Electronics", "Defence", "383"),
    "COCHINSHIP": ("Cochin Shipyard", "Defence", "21808"),
    "MAZDOCK": ("Mazagon Dock", "Defence", "2032"),
    # --- Extra liquid (token scrip master se aayega) ---
    "ADANIGREEN": ("Adani Green Energy", "Power", None),
    "ADANIPOWER": ("Adani Power", "Power", None),
    "AMBUJACEM": ("Ambuja Cements", "Cement", None),
    "ASHOKLEY": ("Ashok Leyland", "Auto", None),
    "AUROPHARMA": ("Aurobindo Pharma", "Pharma", None),
    "BAJAJ-AUTO": ("Bajaj Auto", "Auto", None),
    "BANDHANBNK": ("Bandhan Bank", "Banking", None),
    "BANKBARODA": ("Bank of Baroda", "PSU Bank", None),
    "BHEL": ("BHEL", "Capital Goods", None),
    "CANBK": ("Canara Bank", "PSU Bank", None),
    "CHOLAFIN": ("Cholamandalam Finance", "NBFC", None),
    "CUMMINSIND": ("Cummins India", "Capital Goods", None),
    "DABUR": ("Dabur India", "FMCG", None),
    "DLF": ("DLF", "Realty", None),
    "DMART": ("Avenue Supermarts", "Retail", None),
    "GAIL": ("GAIL India", "Gas", None),
    "GODREJCP": ("Godrej Consumer", "FMCG", None),
    "HAVELLS": ("Havells India", "Consumer Durable", None),
    "HDFCLIFE": ("HDFC Life", "Insurance", None),
    "HINDALCO": ("Hindalco", "Metals", None),
    "HINDPETRO": ("HPCL", "Refinery", None),
    "ICICIGI": ("ICICI Lombard", "Insurance", None),
    "ICICIPRULI": ("ICICI Prudential Life", "Insurance", None),
    "IDEA": ("Vodafone Idea", "Telecom", None),
    "IDFCFIRSTB": ("IDFC First Bank", "Banking", None),
    "IEX": ("Indian Energy Exchange", "Power Exchange", None),
    "INDIGO": ("InterGlobe Aviation", "Airline", None),
    "INDUSINDBK": ("IndusInd Bank", "Banking", None),
    "IOC": ("Indian Oil Corp", "Refinery", None),
    "JINDALSTEL": ("Jindal Steel & Power", "Metals", None),
    "LICI": ("LIC India", "Insurance", None),
    "LODHA": ("Macrotech Developers", "Realty", None),
    "LTIM": ("LTIMindtree", "IT", None),
    "LUPIN": ("Lupin", "Pharma", None),
    "MARICO": ("Marico", "FMCG", None),
    "MAXHEALTH": ("Max Healthcare", "Healthcare", None),
    "MOTHERSON": ("Samvardhana Motherson", "Auto Ancillary", None),
    "MPHASIS": ("Mphasis", "IT", None),
    "NAUKRI": ("Info Edge", "Internet", None),
    "NHPC": ("NHPC", "Power", None),
    "NMDC": ("NMDC", "Mining", None),
    "OFSS": ("Oracle Financial Services", "IT", None),
    "PAGEIND": ("Page Industries", "Textile", None),
    "PAYTM": ("One97 Communications", "Fintech", None),
    "PERSISTENT": ("Persistent Systems", "IT", None),
    "PETRONET": ("Petronet LNG", "Gas", None),
    "PFC": ("Power Finance Corp", "NBFC", None),
    "PIDILITIND": ("Pidilite Industries", "Chemicals", None),
    "PNB": ("Punjab National Bank", "PSU Bank", None),
    "POLYCAB": ("Polycab India", "Cables", None),
    "RECLTD": ("REC Ltd", "NBFC", None),
    "SAIL": ("Steel Authority", "Metals", None),
    "SBILIFE": ("SBI Life Insurance", "Insurance", None),
    "SHREECEM": ("Shree Cement", "Cement", None),
    "SHRIRAMFIN": ("Shriram Finance", "NBFC", None),
    "SIEMENS": ("Siemens India", "Capital Goods", None),
    "SRF": ("SRF", "Chemicals", None),
    "SWIGGY": ("Swiggy", "Consumer Tech", None),
    "TATACHEM": ("Tata Chemicals", "Chemicals", None),
    "TATAPOWER": ("Tata Power", "Power", None),
    "TMCV": ("Tata Motors Commercial Vehicles", "Auto", None),
    "TORNTPHARM": ("Torrent Pharma", "Pharma", None),
    "TRENT": ("Trent", "Retail", None),
    "TVSMOTOR": ("TVS Motor", "Auto", None),
    "UNIONBANK": ("Union Bank", "PSU Bank", None),
    "UPL": ("UPL", "Agro Chemicals", None),
    "VBL": ("Varun Beverages", "Beverages", None),
    "VEDL": ("Vedanta", "Metals", None),
    "VOLTAS": ("Voltas", "Consumer Durable", None),
    "YESBANK": ("Yes Bank", "Banking", None),
    "ZYDUSLIFE": ("Zydus Lifesciences", "Pharma", None),
    "BSE": ("BSE Ltd", "Exchange", None),
    "MCX": ("MCX", "Exchange", None),
    "CDSL": ("CDSL", "Depository", None),
    "ANGELONE": ("Angel One", "Broking", None),
}
CORE_SYMBOLS = [s for s, v in UNIVERSE.items() if v[2]]
NIFTY_TOKEN = "99926000"  # sirf relative strength / regime ke liye, trade nahi

UA = {"User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/124 Mobile Safari/537.36"}

# Module level cache: rerun pe dobara network nahi, reboot pe saaf.
_CACHE = {"angel_jwt": "", "angel_jwt_ts": 0.0, "angel_err": "", "angel_fail_ts": 0.0,
          "scrip_tokens": {}, "scrip_ts": 0.0, "candles": {},
          "upstox_keys": {}, "upstox_ts": 0.0,
          "angel_candle_fails": 0, "angel_candle_dead_until": 0.0}


# ---------------------------------------------------------------------
# 2. CHHOTE HELPER
# ---------------------------------------------------------------------
def now_ist():
    return datetime.now(IST)


def fnum(v, default=None):
    try:
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return default
        return float(v)
    except Exception:
        return default


def market_phase(now=None):
    """(phase, label) - phase: PRE / ORB / OPEN / LUNCH / LATE / CLOSED"""
    now = now or now_ist()
    if now.weekday() >= 5:
        return "CLOSED", "Weekend - market band"
    t = now.time()
    if t < dtime(9, 15):
        return "PRE", "Market khula nahi (9:15 se pehle)"
    if t < dtime(9, 30):
        return "ORB", "9:15-9:30 ORB ban raha hai - jaldi mat karo"
    if t < dtime(12, 0):
        return "OPEN", "Market open - main trading time"
    if t < dtime(13, 15):
        return "LUNCH", "12:00-1:15 lunch chop - fake move zyada"
    if t < dtime(15, 0):
        return "OPEN", "Market open - afternoon trend"
    if t < dtime(15, 30):
        return "LATE", "3:00 ke baad naya entry nahi, sirf exit / square-off"
    return "CLOSED", "Market band - data last close ka hai"


def secret(name):
    """Purani file wala robust secret finder. Value kabhi print nahi hoti."""
    try:
        for cand in (name, name.upper(), name.lower(), name.replace("_", "")):
            if cand in st.secrets:
                val = st.secrets.get(cand)
                if val:
                    return str(val).strip()
        for k in list(st.secrets.keys()):
            if str(k).lower().replace("_", "") == name.lower().replace("_", ""):
                val = st.secrets.get(k)
                if val:
                    return str(val).strip()
    except Exception:
        pass
    return os.environ.get(name, "").strip()


def qp_get(name, default=""):
    try:
        v = st.query_params.get(name, default)
        return str(v) if v is not None else default
    except Exception:
        return default


def qp_set(name, value):
    """Setting URL me likho taaki refresh pe wahi khule. Secret kabhi nahi."""
    try:
        if qp_get(name, None) != str(value):
            st.query_params[name] = str(value)
    except Exception:
        pass


def qp_num(name, default):
    try:
        return float(qp_get(name, str(default)))
    except Exception:
        return float(default)


def yahoo_symbol(sym):
    if sym == "NIFTY":
        return "%5ENSEI"
    return urllib.parse.quote(sym + ".NS", safe="")


# ---------------------------------------------------------------------
# 3. ANGEL ONE - SIRF READ-ONLY DATA (order ka code hai hi nahi)
#    Secrets ke naam purani file wale hi: ANGEL_API_KEY, ANGEL_CLIENT_CODE,
#    ANGEL_PIN, ANGEL_TOTP_SECRET. SmartAPI package ki zaroorat nahi,
#    direct REST hai isliye requirements halka hai.
# ---------------------------------------------------------------------
def _totp(secret_b32):
    key = "".join(str(secret_b32).split()).upper()
    key += "=" * ((8 - len(key) % 8) % 8)
    raw = base64.b32decode(key)
    counter = int(time.time()) // 30
    digest = hmac.new(raw, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{code % 1000000:06d}"


def _angel_headers(jwt=""):
    h = {
        "Content-Type": "application/json", "Accept": "application/json",
        "X-UserType": "USER", "X-SourceID": "WEB",
        "X-ClientLocalIP": "127.0.0.1", "X-ClientPublicIP": "127.0.0.1",
        "X-MACAddress": "00:00:00:00:00:00",
        "X-PrivateKey": secret("ANGEL_API_KEY"),
        **UA,
    }
    if jwt:
        h["Authorization"] = "Bearer " + jwt
    return h


def angel_login(force=False):
    """JWT cache 6 ghante. Fail ho to wajah _CACHE['angel_err'] me, chhupa nahi."""
    if not force and _CACHE["angel_jwt"] and time.time() - _CACHE["angel_jwt_ts"] < 6 * 3600:
        return _CACHE["angel_jwt"]
    if not force and time.time() - _CACHE["angel_fail_ts"] < 60:
        return ""  # fail hua tha, 1 min tak baar baar login try karke slow mat karo
    api_key = secret("ANGEL_API_KEY")
    client = secret("ANGEL_CLIENT_CODE")
    pin = secret("ANGEL_PIN")
    totp_secret = secret("ANGEL_TOTP_SECRET")
    if not (api_key and client and pin and totp_secret):
        _CACHE["angel_err"] = "Angel secrets adhoore hain (API_KEY / CLIENT_CODE / PIN / TOTP_SECRET)"
        _CACHE["angel_fail_ts"] = time.time()
        return ""
    try:
        body = {"clientcode": client, "password": pin, "totp": _totp(totp_secret)}
        r = requests.post(
            "https://apiconnect.angelone.in/rest/auth/angelbroking/user/v1/loginByPassword",
            headers=_angel_headers(), data=json.dumps(body), timeout=8)
        j = r.json() if r.text else {}
        jwt = ((j.get("data") or {}).get("jwtToken") or "").strip()
        if r.ok and j.get("status") and jwt:
            _CACHE.update({"angel_jwt": jwt, "angel_jwt_ts": time.time(), "angel_err": ""})
            return jwt
        _CACHE["angel_err"] = f"Angel login fail: {str(j.get('message') or r.status_code)[:120]}"
    except Exception as e:
        _CACHE["angel_err"] = f"Angel login error: {str(e)[:120]}"
    _CACHE["angel_jwt"] = ""
    _CACHE["angel_fail_ts"] = time.time()
    return ""


def load_scrip_tokens(wanted):
    """Missing token Angel scrip master se, 24h cache. Sirf scan pe chalega."""
    missing = [s for s in wanted if s not in _CACHE["scrip_tokens"]]
    if not missing:
        return _CACHE["scrip_tokens"]
    if time.time() - _CACHE["scrip_ts"] < 3600 and _CACHE["scrip_tokens"]:
        return _CACHE["scrip_tokens"]  # baar baar bada file mat kheecho
    try:
        r = requests.get(
            "https://margincalculator.angelone.in/OpenAPI_File/files/OpenAPIScripMaster.json",
            headers=UA, timeout=25)
        if r.ok:
            want = set(missing)
            for item in r.json():
                if str(item.get("exch_seg", "")).upper() != "NSE":
                    continue
                name = str(item.get("name", "")).strip().upper()
                sym = str(item.get("symbol", "")).strip().upper()
                if name in want and sym == name + "-EQ":
                    _CACHE["scrip_tokens"][name] = str(item.get("token", "")).strip()
            _CACHE["scrip_ts"] = time.time()
    except Exception as e:
        logger.warning("scrip master fail: %s", e)
    return _CACHE["scrip_tokens"]


def token_for(sym):
    """Scrip master ka token pehle (taaza), seed token sirf fallback.
    Purani file ke kuch seed token galat nikle, isliye ye order hai."""
    if sym == "NIFTY":
        return NIFTY_TOKEN
    scrip_tok = _CACHE["scrip_tokens"].get(sym, "")
    if scrip_tok:
        return scrip_tok
    info = UNIVERSE.get(sym)
    return info[2] if info and info[2] else ""


def angel_quotes(symbols):
    """Batch FULL quote, 50 per request. Returns (dict, error_str)."""
    jwt = angel_login()
    if not jwt:
        return {}, _CACHE["angel_err"]
    load_scrip_tokens([s for s in symbols if s != "NIFTY"])  # sabke token taaza check
    token_map = {}
    for s in symbols:
        tok = token_for(s)
        if tok:
            token_map[str(tok)] = s
    if not token_map:
        return {}, "Kisi stock ka Angel token nahi mila"
    out, errors = {}, []
    tokens = list(token_map.keys())
    for attempt in (1, 2):  # 401 aaye to ek baar re-login
        out, errors, auth_fail = {}, [], False
        for i in range(0, len(tokens), 50):
            chunk = tokens[i:i + 50]
            try:
                r = requests.post(
                    "https://apiconnect.angelone.in/rest/secure/angelbroking/market/v1/quote/",
                    headers=_angel_headers(jwt),
                    data=json.dumps({"mode": "FULL", "exchangeTokens": {"NSE": chunk}}),
                    timeout=8)
                if r.status_code in (401, 403):
                    auth_fail = True
                    errors.append(f"Angel quote auth {r.status_code}")
                    break
                j = r.json() if r.text else {}
                rows = ((j.get("data") or {}).get("fetched") or [])
                for row in rows:
                    tok = str(row.get("symbolToken", "")).strip()
                    sym = token_map.get(tok)
                    if not sym:
                        continue
                    # Galat stock ka price kabhi nahi: symbol match check
                    tsym = str(row.get("tradingSymbol", "")).upper().replace("-EQ", "")
                    if sym != "NIFTY" and tsym and tsym != sym:
                        errors.append(f"{sym}: token pe {tsym} aaya, REJECT")
                        continue
                    depth = row.get("depth") or {}
                    buy0 = ((depth.get("buy") or [{}])[0] or {})
                    sell0 = ((depth.get("sell") or [{}])[0] or {})
                    ltp = fnum(row.get("ltp"))
                    prev = fnum(row.get("close"))
                    out[sym] = {
                        "symbol": sym, "ltp": ltp, "prev_close": prev,
                        "open": fnum(row.get("open")), "high": fnum(row.get("high")),
                        "low": fnum(row.get("low")),
                        "pct": fnum(row.get("percentChange"),
                                    ((ltp - prev) / prev * 100) if ltp and prev else None),
                        "volume": fnum(row.get("tradeVolume"), 0) or 0,
                        "avg_price": fnum(row.get("avgPrice")),  # din ka VWAP jaisa
                        "upper_circuit": fnum(row.get("upperCircuit")),
                        "lower_circuit": fnum(row.get("lowerCircuit")),
                        "bid": fnum(buy0.get("price")), "ask": fnum(sell0.get("price")),
                        "source": "ANGEL LIVE",
                    }
                unfetched = ((j.get("data") or {}).get("unfetched") or [])
                if unfetched:
                    errors.append(f"Angel unfetched: {len(unfetched)} stock")
            except Exception as e:
                errors.append(f"Angel quote error: {str(e)[:90]}")
        if auth_fail and attempt == 1:
            jwt = angel_login(force=True)
            if jwt:
                continue
        break
    return out, "; ".join(errors[:4])


def angel_candles(sym, token):
    """Angel candle. 403 khali jawab aana is endpoint ki jaani hui bimari hai
    (login + quote chalta hai, candle pe false rate-limit). Isliye status
    code ke saath error, ek retry, aur 3 baar fail ho to 30 min ke liye
    Angel candle band karke seedha Upstox pe jao (circuit breaker)."""
    if time.time() < _CACHE["angel_candle_dead_until"]:
        return pd.DataFrame(), "Angel candle 403 ki wajah se band hai, Upstox use ho raha hai"
    jwt = angel_login()
    if not jwt or not token:
        return pd.DataFrame(), _CACHE["angel_err"] or "token nahi"
    end = now_ist()
    start = end - timedelta(days=6)
    body = {
        "exchange": "NSE", "symboltoken": str(token), "interval": "FIVE_MINUTE",
        "fromdate": start.strftime("%Y-%m-%d") + " 09:15",
        "todate": end.strftime("%Y-%m-%d %H:%M"),
    }
    last_err = ""
    for attempt in (1, 2):
        try:
            r = requests.post(
                "https://apiconnect.angelone.in/rest/secure/angelbroking/historical/v1/getCandleData",
                headers=_angel_headers(jwt), data=json.dumps(body), timeout=8)
            try:
                j = r.json() if r.text else {}
            except Exception:
                j = {}
            rows = j.get("data") or []
            if rows:
                _CACHE["angel_candle_fails"] = 0
                df = pd.DataFrame(rows, columns=["datetime", "open", "high", "low", "close", "volume"])
                df["datetime"] = pd.to_datetime(df["datetime"])
                if df["datetime"].dt.tz is None:
                    df["datetime"] = df["datetime"].dt.tz_localize(IST)
                else:
                    df["datetime"] = df["datetime"].dt.tz_convert(IST)
                for c in ["open", "high", "low", "close", "volume"]:
                    df[c] = pd.to_numeric(df[c], errors="coerce")
                return df.dropna(subset=["close"]).reset_index(drop=True), ""
            snippet = (r.text or "khali jawab")[:70].replace("\n", " ")
            last_err = f"Angel candle HTTP {r.status_code}: {j.get('message') or snippet}"
            if r.status_code in (401,):
                jwt = angel_login(force=True)
                if jwt and attempt == 1:
                    continue
            if r.status_code in (403, 429) or not r.text:
                _CACHE["angel_candle_fails"] += 1
                if _CACHE["angel_candle_fails"] >= 3:
                    _CACHE["angel_candle_dead_until"] = time.time() + 1800
                if attempt == 1:
                    time.sleep(2.0)
                    continue
            break
        except Exception as e:
            last_err = f"Angel candle error: {str(e)[:90]}"
            break
    return pd.DataFrame(), last_err


# ---------------------------------------------------------------------
# 4. YAHOO FALLBACK (Angel na ho to) - query2 pehle, phir query1.
#    Yahoo intraday delay ho sakta hai, isliye label me saaf likha jayega.
# ---------------------------------------------------------------------
def yahoo_chart(sym):
    """Returns (df_5m, quote_dict, error). Ek hi request me candle + quote."""
    ysym = yahoo_symbol(sym)
    last_err = ""
    for base in ("https://query2.finance.yahoo.com", "https://query1.finance.yahoo.com"):
        try:
            r = requests.get(f"{base}/v8/finance/chart/{ysym}?interval=5m&range=5d",
                             headers=UA, timeout=4)
            if not r.ok:
                last_err = f"Yahoo {r.status_code}"
                continue
            result = (r.json().get("chart") or {}).get("result") or []
            if not result:
                last_err = "Yahoo khali result"
                continue
            data = result[0]
            meta = data.get("meta") or {}
            quotes = ((data.get("indicators") or {}).get("quote") or [{}])[0]
            stamps = data.get("timestamp") or []
            if not stamps:
                last_err = "Yahoo candle nahi"
                continue
            df = pd.DataFrame({
                "datetime": [datetime.fromtimestamp(ts, tz=IST) for ts in stamps],
                "open": quotes.get("open", []), "high": quotes.get("high", []),
                "low": quotes.get("low", []), "close": quotes.get("close", []),
                "volume": quotes.get("volume", []),
            }).dropna(subset=["close"]).reset_index(drop=True)
            ltp = fnum(meta.get("regularMarketPrice"))
            prev = fnum(meta.get("chartPreviousClose"))
            quote = {
                "symbol": sym, "ltp": ltp, "prev_close": prev,
                "open": None, "high": fnum(meta.get("regularMarketDayHigh")),
                "low": fnum(meta.get("regularMarketDayLow")),
                "pct": ((ltp - prev) / prev * 100) if ltp and prev else None,
                "volume": fnum(meta.get("regularMarketVolume"), 0) or 0,
                "avg_price": None, "upper_circuit": None, "lower_circuit": None,
                "bid": None, "ask": None, "source": "YAHOO (delay ho sakta hai)",
            }
            return df, quote, ""
        except Exception as e:
            last_err = f"Yahoo error: {str(e)[:70]}"
    return pd.DataFrame(), {}, last_err


def load_upstox_keys(wanted):
    """Upstox instrument_key (NSE_EQ|ISIN) unki public file se, cache ke saath.
    Ek baar poori universe ke key le lo, baar baar file mat kheecho."""
    missing = [s for s in wanted if s not in _CACHE["upstox_keys"]]
    if not missing:
        return _CACHE["upstox_keys"]
    if time.time() - _CACHE["upstox_ts"] < 3600 and _CACHE["upstox_keys"]:
        return _CACHE["upstox_keys"]
    try:
        r = requests.get(
            "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz",
            headers=UA, timeout=20)
        if r.ok:
            items = __import__("json").loads(gzip.decompress(r.content))
            want = set(wanted) | set(UNIVERSE.keys())
            for item in items:
                if str(item.get("segment", "")).upper() != "NSE_EQ":
                    continue
                tsym = str(item.get("trading_symbol", "")).strip().upper()
                if tsym in want and item.get("instrument_key"):
                    _CACHE["upstox_keys"][tsym] = str(item["instrument_key"])
            _CACHE["upstox_ts"] = time.time()
    except Exception as e:
        logger.warning("upstox keys fail: %s", e)
    return _CACHE["upstox_keys"]


def _parse_upstox_candles(rows):
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame([r[:6] for r in rows],
                      columns=["datetime", "open", "high", "low", "close", "volume"])
    df["datetime"] = pd.to_datetime(df["datetime"])
    if df["datetime"].dt.tz is None:
        df["datetime"] = df["datetime"].dt.tz_localize(IST)
    else:
        df["datetime"] = df["datetime"].dt.tz_convert(IST)
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.dropna(subset=["close"]).sort_values("datetime").reset_index(drop=True)


def upstox_candles(sym):
    """Upstox public historical candle (token nahi chahiye).
    Kal tak ka historical + aaj ka intraday jod ke deta hai."""
    if sym == "NIFTY":
        key = "NSE_INDEX|Nifty 50"
    else:
        load_upstox_keys([sym])
        key = _CACHE["upstox_keys"].get(sym, "")
    if not key:
        return pd.DataFrame(), f"Upstox key nahi mila {sym} ke liye"
    enc = urllib.parse.quote(key, safe="")
    today = now_ist().date()
    frm = today - timedelta(days=6)
    urls = [
        f"https://api.upstox.com/v3/historical-candle/{enc}/minutes/5/{today}/{frm}",
        f"https://api.upstox.com/v3/historical-candle/intraday/{enc}/minutes/5",
    ]
    frames, errors = [], []
    for url in urls:
        try:
            r = requests.get(url, headers={"Accept": "application/json", **UA}, timeout=6)
            if not r.ok:
                errors.append(f"Upstox HTTP {r.status_code}")
                continue
            rows = ((r.json().get("data") or {}).get("candles") or [])
            df = _parse_upstox_candles(rows)
            if not df.empty:
                frames.append(df)
        except Exception as e:
            errors.append(f"Upstox error: {str(e)[:60]}")
    if not frames:
        return pd.DataFrame(), "; ".join(errors) or "Upstox candle khali"
    out = pd.concat(frames).drop_duplicates(subset=["datetime"]).sort_values("datetime")
    return out.reset_index(drop=True), ""


def fetch_candles_cached(sym, prefer_angel):
    """Candle chain: Angel -> Upstox public -> Yahoo. Jo chale wahi, aur
    source saaf bataya jayega. 45 sec cache, rerun pe dobara fetch nahi.
    Returns (df, quote, error_note, candle_source)."""
    hit = _CACHE["candles"].get(sym)
    if hit and time.time() - hit[0] < 45:
        return hit[1], hit[2], hit[3], hit[4]
    df, quote, notes, source = pd.DataFrame(), {}, [], ""
    if prefer_angel:
        df, err = angel_candles(sym, token_for(sym))
        if not df.empty:
            source = "ANGEL"
        elif err:
            notes.append(err)
    if df.empty:
        df, err = upstox_candles(sym)
        if not df.empty:
            source = "UPSTOX"
        elif err:
            notes.append(err)
    if df.empty:
        df, quote, err = yahoo_chart(sym)
        if not df.empty:
            source = "YAHOO"
        elif err:
            notes.append(err)
    note = " | ".join(notes)
    _CACHE["candles"][sym] = (time.time(), df, quote, note, source)
    return df, quote, note, source


# ---------------------------------------------------------------------
# 5. INDICATORS (purani file ke add_indicators ka saaf version)
# ---------------------------------------------------------------------
def add_indicators(df):
    if df is None or df.empty or len(df) < 10:
        return pd.DataFrame()
    w = df.copy()
    close, high, low = w["close"], w["high"], w["low"]
    vol = w["volume"].fillna(0) if "volume" in w.columns else pd.Series(0.0, index=w.index)
    w["volume"] = vol
    w["EMA9"] = close.ewm(span=9, adjust=False).mean()
    w["EMA20"] = close.ewm(span=20, adjust=False).mean()
    w["EMA50"] = close.ewm(span=50, adjust=False).mean()
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    w["RSI"] = (100 - 100 / (1 + gain / loss.replace(0, np.nan))).fillna(50.0)
    w["MACD"] = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    w["MACD_SIGNAL"] = w["MACD"].ewm(span=9, adjust=False).mean()
    w["MACD_HIST"] = w["MACD"] - w["MACD_SIGNAL"]
    tr = pd.concat([high - low, (high - close.shift()).abs(),
                    (low - close.shift()).abs()], axis=1).max(axis=1)
    w["ATR"] = tr.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    plus_dm = high.diff().where((high.diff() > -low.diff()) & (high.diff() > 0), 0.0)
    minus_dm = (-low.diff()).where((-low.diff() > high.diff()) & (-low.diff() > 0), 0.0)
    atr = w["ATR"].replace(0, np.nan)
    plus_di = 100 * plus_dm.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean() / atr
    minus_di = 100 * minus_dm.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean() / atr
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    w["ADX"] = dx.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean().fillna(15.0)
    bb_mid = close.rolling(20, min_periods=10).mean()
    bb_std = close.rolling(20, min_periods=10).std().fillna(0.0)
    w["BB_UPPER"], w["BB_LOWER"] = bb_mid + 2 * bb_std, bb_mid - 2 * bb_std
    w["BB_PCTB"] = ((close - w["BB_LOWER"]) /
                    (w["BB_UPPER"] - w["BB_LOWER"]).replace(0, np.nan)).fillna(0.5)
    # Session VWAP: har din 9:15 pe reset (purani file wala hi rule)
    typical = (high + low + close) / 3.0
    day = pd.to_datetime(w["datetime"]).dt.date
    session = (day != day.shift(1)).cumsum()
    cum_vol = vol.groupby(session).cumsum().replace(0, np.nan)
    w["VWAP"] = (typical * vol).groupby(session).cumsum() / cum_vol
    w["VOL_AVG20"] = vol.rolling(20, min_periods=5).mean()
    # Supertrend (10, 3) - purani file ke bulletproof wala
    hl2 = (high + low) / 2.0
    upper = hl2 + 3.0 * w["ATR"].fillna(0)
    lower = hl2 - 3.0 * w["ATR"].fillna(0)
    st_line, st_dir = [], []
    cur_line, cur_dir = float(lower.iloc[0] or close.iloc[0]), 1
    for i in range(len(w)):
        c = float(close.iloc[i])
        lo, up = float(lower.iloc[i] or c), float(upper.iloc[i] or c)
        if cur_dir == 1:
            cur_line = max(cur_line, lo) if i else lo
            if c < cur_line:
                cur_dir, cur_line = -1, up
        else:
            cur_line = min(cur_line, up) if i else up
            if c > cur_line:
                cur_dir, cur_line = 1, lo
        st_line.append(cur_line)
        st_dir.append(cur_dir)
    w["SUPERTREND"] = st_line
    w["ST_DIR"] = st_dir
    return w


def split_closed(df, now=None):
    """Forming candle alag. Confirmation sirf CLOSED candle pe (FOMO fix)."""
    if df is None or df.empty:
        return df, None
    now = now or now_ist()
    last_start = pd.to_datetime(df["datetime"].iloc[-1])
    if last_start.tzinfo is None:
        last_start = last_start.tz_localize(IST)
    if now < last_start.to_pydatetime() + timedelta(minutes=5):
        return df.iloc[:-1].reset_index(drop=True), df.iloc[-1]
    return df.reset_index(drop=True), None


def resample_15m(df):
    if df is None or df.empty:
        return pd.DataFrame()
    w = df.copy()
    w["datetime"] = pd.to_datetime(w["datetime"])
    w = w.set_index("datetime").sort_index()
    out = w.resample("15min", origin="start_day", offset="15min").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    return out.dropna(subset=["close"]).reset_index()


# ---------------------------------------------------------------------
# 6. AI MATRIX - ek stock ka poora hisaab (100 number, 7 hisse)
# ---------------------------------------------------------------------
def _light(pts, full):
    if pts >= full * 0.7:
        return "🟢"
    if pts >= full * 0.35:
        return "🟡"
    return "🔴"


def analyze_stock(sym, quote, df_raw, nifty_ctx, cfg, candle_source=""):
    """Returns dict ya None. cfg: capital, risk_pct, max_sl_pct, brokerage."""
    if df_raw is None or df_raw.empty:
        return None
    closed, forming = split_closed(df_raw)
    if len(closed) < 30:
        return None
    df = add_indicators(closed)
    if df.empty:
        return None
    df15 = add_indicators(resample_15m(closed))
    row = df.iloc[-1]
    row15 = df15.iloc[-1] if not df15.empty else row
    today = now_ist().date()
    dts = pd.to_datetime(df["datetime"])
    today_mask = dts.dt.date == today
    if today_mask.sum() < 3:  # market band / chhutti: last session ko hi "aaj" maano
        last_day = dts.dt.date.iloc[-1]
        today_mask = dts.dt.date == last_day
        today = last_day
    tdf = df[today_mask]
    pdf = df[~today_mask]
    ltp = fnum(quote.get("ltp")) or float(row["close"])
    prev_close = fnum(quote.get("prev_close"))
    if not prev_close and not pdf.empty:
        prev_close = float(pdf["close"].iloc[-1])
    day_open = fnum(quote.get("open")) or float(tdf["open"].iloc[0])
    day_high = max(fnum(quote.get("high")) or 0, float(tdf["high"].max()))
    day_low = min([x for x in [fnum(quote.get("low")), float(tdf["low"].min())] if x] or [ltp])
    pct = ((ltp - prev_close) / prev_close * 100) if prev_close else 0.0
    from_open_pct = (ltp - day_open) / day_open * 100 if day_open else 0.0
    vwap = fnum(row.get("VWAP")) or fnum(quote.get("avg_price")) or ltp
    ema9, ema20, ema50 = float(row["EMA9"]), float(row["EMA20"]), float(row["EMA50"])
    ema20_15 = float(row15["EMA20"]) if "EMA20" in row15 else ema20
    rsi, adx = float(row["RSI"]), float(row["ADX"])
    macd_hist = float(row["MACD_HIST"])
    macd_hist_prev = float(df["MACD_HIST"].iloc[-2]) if len(df) > 2 else macd_hist
    atr = fnum(row.get("ATR")) or max(ltp * 0.004, 0.5)
    st_dir = int(row["ST_DIR"])
    bb_pctb = float(row["BB_PCTB"])
    # Volume: last 3 closed candle vs avg (ek candle ke spike pe bharosa nahi)
    vol_avg = fnum(row.get("VOL_AVG20")) or 0
    vol_recent = float(df["volume"].tail(3).mean()) if len(df) >= 3 else 0
    rvol = (vol_recent / vol_avg) if vol_avg > 0 else 0.0
    day_volume = fnum(quote.get("volume"), 0) or float(tdf["volume"].sum())
    turnover_cr = ltp * day_volume / 1e7
    # ORB 9:15-9:30
    orb = tdf[(dts[today_mask].dt.time >= dtime(9, 15)) & (dts[today_mask].dt.time < dtime(9, 30))]
    orb_high = float(orb["high"].max()) if len(orb) >= 2 else day_high
    orb_low = float(orb["low"].min()) if len(orb) >= 2 else day_low
    orb_ready = len(orb) >= 3
    # Kal ka high/low/close + CPR
    prev_high = float(pdf["high"].max()) if not pdf.empty else day_high
    prev_low = float(pdf["low"].min()) if not pdf.empty else day_low
    pivot = (prev_high + prev_low + (prev_close or ltp)) / 3.0
    # Structure: higher high / lower low (last 6 closed, 2 hisso me)
    recent = df.tail(12)
    hh = float(recent["high"].tail(6).max()) > float(recent["high"].head(6).max())
    ll = float(recent["low"].tail(6).min()) < float(recent["low"].head(6).min())
    swing_low = float(df["low"].tail(6).min())
    swing_high = float(df["high"].tail(6).max())
    nifty_pct = fnum((nifty_ctx or {}).get("pct"), 0.0) or 0.0
    rs = pct - nifty_pct  # relative strength
    vwap_dist_pct = (ltp - vwap) / vwap * 100 if vwap else 0.0
    range_pos = (ltp - day_low) / (day_high - day_low) if day_high > day_low else 0.5

    def score_side(side):
        """side = +1 Long, -1 Short. Mirror logic, rule ek hi (V55 wala)."""
        s = side
        parts = []
        # 1) Trend EMA 5m + 15m (15)
        pts = 0
        if s * (ltp - ema20) > 0:
            pts += 5
        if s * (ema20 - ema50) > 0:
            pts += 5
        if s * (ltp - ema20_15) > 0:
            pts += 5
        parts.append(("Trend EMA (5m+15m)", pts, 15,
                      f"LTP {ltp:.2f} | EMA20 {ema20:.2f} | EMA50 {ema50:.2f} | 15m EMA20 {ema20_15:.2f}"))
        # 2) VWAP (15)
        pts = 0
        if s * vwap_dist_pct > 0:
            pts += 9
            if abs(vwap_dist_pct) <= 0.8:
                pts += 6
            elif abs(vwap_dist_pct) <= 1.4:
                pts += 3
        parts.append(("VWAP", pts, 15, f"VWAP {vwap:.2f} | doori {vwap_dist_pct:+.2f}%"))
        # 3) Momentum RSI + MACD + Supertrend (15)
        pts = 0
        rsi_good = (55 <= rsi <= 72) if s > 0 else (28 <= rsi <= 45)
        rsi_ok = (50 <= rsi < 55 or 72 < rsi <= 78) if s > 0 else (45 < rsi <= 50 or 22 <= rsi < 28)
        pts += 6 if rsi_good else (3 if rsi_ok else 0)
        if s * macd_hist > 0:
            pts += 4
            if s * (macd_hist - macd_hist_prev) > 0:
                pts += 2
        if st_dir == s:
            pts += 3
        parts.append(("Momentum RSI/MACD/ST", pts, 15,
                      f"RSI {rsi:.0f} | MACD hist {macd_hist:+.2f} | Supertrend {'UP' if st_dir > 0 else 'DOWN'} | ADX {adx:.0f}"))
        # 4) Volume (15)
        pts = 15 if rvol >= 1.8 else 12 if rvol >= 1.4 else 9 if rvol >= 1.1 else 5 if rvol >= 0.8 else 2
        if turnover_cr < 5:
            pts = min(pts, 5)
        parts.append(("Volume RVOL", pts, 15,
                      f"RVOL {rvol:.2f}x (last 3 closed) | turnover ₹{turnover_cr:.1f} Cr"))
        # 5) Breakout / Structure (15)
        pts = 0
        notes = []
        if orb_ready and s * (ltp - (orb_high if s > 0 else orb_low)) > 0:
            pts += 6
            notes.append("ORB break")
        if s > 0 and ltp >= day_high * 0.998:
            pts += 5
            notes.append("day high pe")
        if s < 0 and ltp <= day_low * 1.002:
            pts += 5
            notes.append("day low pe")
        if s * (ltp - (prev_high if s > 0 else prev_low)) > 0:
            pts += 4
            notes.append("kal ka high/low break")
        if (s > 0 and hh) or (s < 0 and ll):
            pts += 2
            notes.append("HH" if s > 0 else "LL")
        pts = min(pts, 15)
        parts.append(("Breakout / Structure", pts, 15,
                      (", ".join(notes) if notes else "koi breakout nahi") +
                      f" | ORB {orb_low:.2f}-{orb_high:.2f}"))
        # 6) Relative strength vs Nifty (10)
        pts = 10 if s * rs >= 1.2 else 8 if s * rs >= 0.6 else 5 if s * rs >= 0.2 else 2 if s * rs >= -0.2 else 0
        parts.append(("Nifty se takat (RS)", pts, 10,
                      f"Stock {pct:+.2f}% | Nifty {nifty_pct:+.2f}% | RS {rs:+.2f}%"))
        # 7) Location / risk room (15): chase to nahi, saamne deewar to nahi
        pts = 15
        wall = prev_high if s > 0 else prev_low
        wall_dist = s * (wall - ltp) / ltp * 100  # saamne wali deewar ki doori %
        if 0 < wall_dist < 0.35:
            pts -= 8
        elif 0.35 <= wall_dist < 0.7:
            pts -= 4
        if abs(vwap_dist_pct) > 1.4:
            pts -= 6
        elif abs(vwap_dist_pct) > 1.0:
            pts -= 3
        if s > 0 and bb_pctb > 1.0:
            pts -= 3
        if s < 0 and bb_pctb < 0.0:
            pts -= 3
        if adx < 15:
            pts -= 4
        pts = max(0, pts)
        parts.append(("Location / Chase check", pts, 15,
                      f"Deewar {'PDH' if s > 0 else 'PDL'} {wall:.2f} ({wall_dist:+.2f}% door) | BB %B {bb_pctb:.2f} | Pivot {pivot:.2f}"))
        return sum(p[1] for p in parts), parts

    long_score, long_parts = score_side(+1)
    short_score, short_parts = score_side(-1)
    # Market regime adjustment (breadth) - alag se dikhega, chhupa nahi
    regime_adj = fnum((nifty_ctx or {}).get("regime_adj"), 0.0) or 0.0
    long_score = max(0, min(100, long_score + regime_adj))
    short_score = max(0, min(100, short_score - regime_adj))

    if long_score >= short_score:
        side, score, parts = "LONG", long_score, long_parts
    else:
        side, score, parts = "SHORT", short_score, short_parts
    s = 1 if side == "LONG" else -1

    # Hard gates / trap check
    traps = []
    phase, _ = market_phase()
    if phase == "ORB":
        traps.append("9:30 se pehle hai, ORB pura nahi bana")
    if phase == "LATE":
        traps.append("3:00 ke baad naya entry band")
    if phase in ("PRE", "CLOSED"):
        traps.append("Market band hai, ye last data hai")
    if s > 0 and rsi > 78:
        traps.append(f"RSI {rsi:.0f} overbought, upar chase mat karo")
    if s < 0 and rsi < 22:
        traps.append(f"RSI {rsi:.0f} oversold, neeche chase mat karo")
    if abs(vwap_dist_pct) > 1.6:
        traps.append(f"VWAP se {abs(vwap_dist_pct):.2f}% door, pullback ka wait karo")
    if adx < 15 and score < 78:
        traps.append(f"ADX {adx:.0f} sideways hai, breakout bina trade nahi")
    if turnover_cr < 3:
        traps.append(f"Turnover sirf ₹{turnover_cr:.1f} Cr, liquidity kam")
    bid, ask = fnum(quote.get("bid")), fnum(quote.get("ask"))
    spread_pct = ((ask - bid) / ltp * 100) if bid and ask and ask > bid else None
    if spread_pct is not None and spread_pct > 0.15:
        traps.append(f"Spread {spread_pct:.2f}% bada hai, slippage lagega")
    uc, lc = fnum(quote.get("upper_circuit")), fnum(quote.get("lower_circuit"))
    if s > 0 and uc and ltp >= uc * 0.995:
        traps.append("Upper circuit ke paas hai")
    if s < 0 and lc and ltp <= lc * 1.005:
        traps.append("Lower circuit ke paas hai")

    # Entry / SL / Target / Qty
    entry = ltp
    max_sl = entry * float(cfg.get("max_sl_pct", 1.2)) / 100.0
    if s > 0:
        struct_sl = max(swing_low, vwap * 0.9985, entry - 1.3 * atr)
        sl = min(struct_sl, entry - 0.35 * atr)
        sl = max(sl, entry - max_sl)
    else:
        struct_sl = min(swing_high, vwap * 1.0015, entry + 1.3 * atr)
        sl = max(struct_sl, entry + 0.35 * atr)
        sl = min(sl, entry + max_sl)
    risk_ps = abs(entry - sl)
    t1 = entry + s * 1.5 * risk_ps
    t2 = entry + s * 2.5 * risk_ps
    capital = float(cfg.get("capital", 50000))
    risk_amt = capital * float(cfg.get("risk_pct", 1.0)) / 100.0
    qty_by_risk = int(risk_amt // risk_ps) if risk_ps > 0 else 0
    qty_by_capital = int(capital // entry) if entry > 0 else 0
    qty = max(0, min(qty_by_risk, qty_by_capital))
    # Approx intraday charges (brokerage alag se input, baki andaz)
    turnover = entry * qty + t1 * qty
    charges = (2 * float(cfg.get("brokerage", 20)) + turnover * 0.0000345
               + (t1 * qty) * 0.00025 + (entry * qty) * 0.00003
               + turnover * 0.000001)
    charges *= 1.18  # GST andaz brokerage+exchange pe
    breakeven_pts = (charges / qty) if qty else 0

    if score >= 72 and not traps and qty > 0:
        verdict = "BUY KARO" if side == "LONG" else "SELL KARO"
        colour = "green" if side == "LONG" else "red"
    elif score >= 62:
        verdict = "HOLD KARO - WAIT"
        colour = "gold"
    else:
        verdict = "HOLD KARO - NO TRADE"
        colour = "gold"
    trigger = (max(orb_high, day_high) if s > 0 else min(orb_low, day_low))

    info = UNIVERSE.get(sym, (sym, "", None))
    return {
        "symbol": sym, "name": info[0], "sector": info[1], "side": side,
        "score": round(score), "long_score": round(long_score),
        "short_score": round(short_score), "verdict": verdict, "colour": colour,
        "ltp": round(ltp, 2), "pct": round(pct, 2),
        "from_open_pct": round(from_open_pct, 2), "rs": round(rs, 2),
        "vwap": round(vwap, 2), "rsi": round(rsi), "adx": round(adx),
        "rvol": round(rvol, 2), "turnover_cr": round(turnover_cr, 1),
        "day_high": round(day_high, 2), "day_low": round(day_low, 2),
        "orb_high": round(orb_high, 2), "orb_low": round(orb_low, 2),
        "prev_high": round(prev_high, 2), "prev_low": round(prev_low, 2),
        "entry": round(entry, 2), "sl": round(sl, 2),
        "t1": round(t1, 2), "t2": round(t2, 2), "trigger": round(trigger, 2),
        "risk_ps": round(risk_ps, 2), "qty": qty,
        "risk_amt": round(qty * risk_ps), "charges": round(charges),
        "breakeven_pts": round(breakeven_pts, 2),
        "parts": [(n, p, full, d, _light(p, full)) for n, p, full, d in parts],
        "traps": traps, "source": quote.get("source", ""),
        "candle_source": candle_source,
        "candle_time": str(pd.to_datetime(df["datetime"].iloc[-1]).strftime("%H:%M")),
        "forming": forming is not None,
    }


# ---------------------------------------------------------------------
# 7. AUTO-PICKUP SCANNER (2 stage)
# ---------------------------------------------------------------------
def pre_score(q, side):
    """Stage-1: bina candle ke candidate chuno. side +1 long, -1 short."""
    ltp, pct = fnum(q.get("ltp")), fnum(q.get("pct"))
    high, low = fnum(q.get("high")), fnum(q.get("low"))
    open_, avg = fnum(q.get("open")), fnum(q.get("avg_price"))
    vol = fnum(q.get("volume"), 0) or 0
    if not ltp or pct is None:
        return -999
    score = 0.0
    move = side * pct
    # Sweet spot 0.8% - 3.5%, usse zyada matlab chase / news spike
    if 0.8 <= move <= 3.5:
        score += 30
    elif 0.3 <= move < 0.8:
        score += 18
    elif 3.5 < move <= 5:
        score += 12
    elif move > 5:
        score -= 10
    elif move < -0.5:
        score -= 20
    if high and low and high > low:
        pos = (ltp - low) / (high - low)
        score += (pos if side > 0 else 1 - pos) * 25
    if avg:
        score += 15 if side * (ltp - avg) > 0 else -10
    if open_:
        score += 10 if side * (ltp - open_) > 0 else -5
    turnover_cr = ltp * vol / 1e7
    score += min(20, math.log10(max(turnover_cr, 0.1)) * 8 + 8)
    if turnover_cr < 3:
        score -= 25
    return score


def run_scan(symbols, cfg, progress=None):
    """Poora scan. Returns dict with results, breadth, regime, errors, timing."""
    started = time.time()
    errors = []
    symbols = [s for s in symbols if s]
    # Stage-1 Angel batch
    quotes, angel_err = angel_quotes(symbols + ["NIFTY"])
    source = "ANGEL LIVE"
    candle_cache = {}
    angel_stock_count = sum(1 for s in symbols if (quotes.get(s) or {}).get("ltp"))
    # Chhoti watchlist pe bhi Angel chalega: kam se kam 1/3 stock ka quote chahiye
    if angel_stock_count < max(1, math.ceil(len(symbols) / 3)):
        # Yahoo mode: universe chhota karo, candle bhi wahi se aayegi
        source = "YAHOO (delay ho sakta hai)"
        if angel_err:
            errors.append("Angel: " + angel_err)
        yahoo_symbols = symbols[:60]
        if progress:
            progress(0.1, f"Angel nahi chala, Yahoo se {len(yahoo_symbols)} stock scan ho raha hai...")
        quotes = {}
        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = {pool.submit(yahoo_chart, s): s for s in yahoo_symbols + ["NIFTY"]}
            done = 0
            for fut in as_completed(futs):
                sym = futs[fut]
                done += 1
                try:
                    df, q, err = fut.result()
                except Exception as e:
                    df, q, err = pd.DataFrame(), {}, str(e)[:70]
                if q.get("ltp"):
                    quotes[sym] = q
                    candle_cache[sym] = df
                elif sym != "NIFTY":
                    errors.append(f"{sym}: {err}")
                if progress and done % 10 == 0:
                    progress(0.1 + 0.4 * done / len(futs), f"Yahoo scan {done}/{len(futs)}...")
        symbols = yahoo_symbols
    elif angel_err:
        errors.append(angel_err)

    stock_quotes = {s: q for s, q in quotes.items() if s != "NIFTY" and q.get("ltp")}
    # Liquidity / price filter
    min_price = float(cfg.get("min_price", 50))
    stock_quotes = {s: q for s, q in stock_quotes.items()
                    if q["ltp"] >= min_price
                    and (q["ltp"] * (q.get("volume") or 0) / 1e7) >= 2}
    if not stock_quotes:
        return {"results": [], "errors": errors + ["Ek bhi stock ka live quote nahi aaya"],
                "source": source, "scanned": 0, "candidates": 0,
                "breadth": {}, "nifty": {}, "seconds": round(time.time() - started, 1),
                "time": now_ist().strftime("%H:%M:%S")}

    # Breadth + regime (asli data se, andaz nahi)
    pcts = [q["pct"] for q in stock_quotes.values() if q.get("pct") is not None]
    adv = sum(1 for p in pcts if p > 0.1)
    dec = sum(1 for p in pcts if p < -0.1)
    adv_pct = adv / max(1, adv + dec) * 100
    median_pct = float(np.median(pcts)) if pcts else 0.0
    nifty_q = quotes.get("NIFTY") or {}
    nifty_pct = fnum(nifty_q.get("pct"), median_pct)
    if nifty_pct is None:
        nifty_pct = median_pct
    regime_adj = 0.0
    if adv_pct >= 65 and nifty_pct > 0.2:
        regime, regime_adj = "BULLISH", 4.0
    elif adv_pct <= 35 and nifty_pct < -0.2:
        regime, regime_adj = "BEARISH", -4.0
    else:
        regime = "SIDEWAYS / MIXED"
    nifty_ctx = {"pct": nifty_pct, "ltp": nifty_q.get("ltp"), "regime_adj": regime_adj}

    # Candidate chuno
    direction = cfg.get("direction", "BOTH")
    long_cand = sorted(stock_quotes, key=lambda s: pre_score(stock_quotes[s], +1), reverse=True)
    short_cand = sorted(stock_quotes, key=lambda s: pre_score(stock_quotes[s], -1), reverse=True)
    cand = []
    if direction in ("BOTH", "LONG"):
        cand += [s for s in long_cand[:12] if pre_score(stock_quotes[s], +1) > 25]
    if direction in ("BOTH", "SHORT"):
        cand += [s for s in short_cand[:8] if pre_score(stock_quotes[s], -1) > 25]
    cand = list(dict.fromkeys(cand))[:18]
    if progress:
        progress(0.55, f"{len(stock_quotes)} stock dekhe, {len(cand)} candidate ki candle check ho rahi hai...")

    # Stage-2 candle + matrix (Angel historical rate-limit: dheere dheere)
    prefer_angel = source.startswith("ANGEL")
    results = []
    for i, sym in enumerate(cand):
        candle_source = "YAHOO"
        if sym in candle_cache:
            df = candle_cache[sym]
        else:
            df, _q, err, candle_source = fetch_candles_cached(sym, prefer_angel)
            if df.empty and err:
                errors.append(f"{sym} candle: {err}")
            time.sleep(0.3)  # rate-limit se neeche raho, chahe source koi bhi ho
        res = analyze_stock(sym, stock_quotes[sym], df, nifty_ctx, cfg,
                            candle_source=candle_source)
        if res:
            if direction == "LONG" and res["side"] != "LONG":
                res["verdict"], res["colour"] = "HOLD KARO - NO TRADE", "gold"
            if direction == "SHORT" and res["side"] != "SHORT":
                res["verdict"], res["colour"] = "HOLD KARO - NO TRADE", "gold"
            results.append(res)
        if progress:
            progress(0.55 + 0.45 * (i + 1) / max(1, len(cand)),
                     f"AI matrix {i + 1}/{len(cand)}: {sym}")
    candle_errs = [e for e in errors if " candle:" in e]
    if len(candle_errs) > 2:
        errors = [e for e in errors if " candle:" not in e]
        errors.append(f"{len(candle_errs)} stock ki candle nahi aayi. "
                      f"Example: {candle_errs[0]}")
    results.sort(key=lambda r: (r["verdict"] in ("BUY KARO", "SELL KARO"), r["score"]),
                 reverse=True)
    return {
        "results": results, "errors": errors[:8], "source": source,
        "scanned": len(stock_quotes), "candidates": len(cand),
        "breadth": {"adv": adv, "dec": dec, "adv_pct": round(adv_pct),
                    "median_pct": round(median_pct, 2), "regime": regime},
        "nifty": {"ltp": nifty_q.get("ltp"), "pct": round(nifty_pct, 2)},
        "seconds": round(time.time() - started, 1),
        "time": now_ist().strftime("%H:%M:%S"),
        "quotes": {s: {"ltp": q.get("ltp"), "pct": q.get("pct")}
                   for s, q in stock_quotes.items()},
    }


# ---------------------------------------------------------------------
# 8. TELEGRAM (sirf alert, order nahi) - token URL me kabhi nahi
# ---------------------------------------------------------------------
def telegram_send(text):
    token = secret("TELEGRAM_BOT_TOKEN")
    chat = secret("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return False, "Telegram secrets nahi mile"
    try:
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          json={"chat_id": chat, "text": text}, timeout=8)
        return r.ok, str(r.status_code)
    except Exception as e:
        return False, str(e)[:90]


def maybe_telegram_pickups(scan, min_score):
    sent = st.session_state.setdefault("tg_sent", {})
    today = now_ist().strftime("%Y-%m-%d")
    count = 0
    for r in scan.get("results", []):
        if r["verdict"] not in ("BUY KARO", "SELL KARO") or r["score"] < max(75, min_score):
            continue
        key = f"{today}-{r['symbol']}-{r['side']}"
        if key in sent and time.time() - sent[key] < 1800:
            continue  # 30 min me wahi stock dobara nahi, spam band
        top_reasons = "; ".join(f"{n} {p}/{f}" for n, p, f, _d, _l in r["parts"][:3])
        msg = (f"EQUITY AI PICKUP {r['verdict']} {r['symbol']} ({r['side']}) "
               f"Score {r['score']}/100\nEntry {r['entry']} | SL {r['sl']} | "
               f"T1 {r['t1']} | T2 {r['t2']} | Qty {r['qty']}\n"
               f"LTP {r['ltp']} ({r['pct']:+.2f}%) VWAP {r['vwap']} RSI {r['rsi']}\n"
               f"{top_reasons}\nPaper pehle check karo, order khud lagana hai.")
        ok, _info = telegram_send(msg)
        if ok:
            sent[key] = time.time()
            count += 1
    return count


# ---------------------------------------------------------------------
# 9. UI
# ---------------------------------------------------------------------
def verdict_box(r):
    bg = {"green": "#0d3b1e", "red": "#3b0d0d", "gold": "#3b320d"}[r["colour"]]
    fg = {"green": "#4ade80", "red": "#f87171", "gold": "#facc15"}[r["colour"]]
    st.markdown(
        f"<div style='background:{bg};border:1px solid {fg};border-radius:10px;"
        f"padding:10px 12px;margin:6px 0'>"
        f"<span style='color:{fg};font-size:20px;font-weight:800'>{r['verdict']}</span> "
        f"<span style='font-size:18px;font-weight:700'>{r['symbol']}</span> "
        f"<span style='opacity:.85'>{r['name']} | {r['sector']}</span><br>"
        f"Score <b>{r['score']}/100</b> (Long {r['long_score']} / Short {r['short_score']}) | "
        f"LTP <b>₹{r['ltp']}</b> ({r['pct']:+.2f}%) | VWAP ₹{r['vwap']} | "
        f"RSI {r['rsi']} | RVOL {r['rvol']}x<br>"
        f"Entry <b>₹{r['entry']}</b> | SL <b>₹{r['sl']}</b> | T1 <b>₹{r['t1']}</b> | "
        f"T2 <b>₹{r['t2']}</b> | Qty <b>{r['qty']}</b> | Risk ₹{r['risk_amt']} | "
        f"Charges andaz ₹{r['charges']}</div>",
        unsafe_allow_html=True)


def show_result_detail(r):
    verdict_box(r)
    if r["traps"]:
        st.warning("Trap check: " + " | ".join(r["traps"]))
    if r["verdict"].startswith("HOLD") and r["score"] >= 62:
        st.info(f"Wait trigger: {r['side']} ke liye ₹{r['trigger']} ke "
                f"{'upar' if r['side'] == 'LONG' else 'neeche'} closed candle + volume aaye tab socho.")
    rows = [{"": light, "Matrix": name, "Number": f"{pts}/{full}", "Detail": detail}
            for name, pts, full, detail, light in r["parts"]]
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    st.caption(f"Day {r['day_low']} - {r['day_high']} | ORB {r['orb_low']} - {r['orb_high']} | "
               f"Kal {r['prev_low']} - {r['prev_high']} | Turnover ₹{r['turnover_cr']} Cr | "
               f"Quote {r['source']} | Candle {r.get('candle_source') or '-'} | "
               f"Last closed candle {r['candle_time']}"
               f"{' | forming candle chal rahi hai, uspe confirm nahi kiya' if r['forming'] else ''}")


def paper_section(scan):
    st.subheader("Paper position (session me hi rahega)")
    positions = st.session_state.setdefault("paper", [])
    quotes = (scan or {}).get("quotes", {})
    if not positions:
        st.caption("Abhi koi paper position nahi. Upar pickup card se 'Paper me lo' dabao.")
        return
    for idx, pos in enumerate(list(positions)):
        q = quotes.get(pos["symbol"], {})
        ltp = fnum(q.get("ltp")) or pos["entry"]
        s = 1 if pos["side"] == "LONG" else -1
        pnl = (ltp - pos["entry"]) * s * pos["qty"]
        status = "chal raha hai"
        if s * (ltp - pos["sl"]) <= 0:
            status = "SL HIT - EXIT KARO"
        elif s * (ltp - pos["t2"]) >= 0:
            status = "T2 HIT - EXIT KARO"
        elif s * (ltp - pos["t1"]) >= 0:
            status = "T1 HIT - aadha book, SL cost pe lao"
        elif market_phase()[0] == "LATE":
            status = "3:15 square-off time paas hai"
        c1, c2 = st.columns([3, 1])
        c1.markdown(f"**{pos['symbol']} {pos['side']}** entry ₹{pos['entry']} x {pos['qty']} | "
                    f"LTP ₹{ltp} | P&L **₹{pnl:+.0f}** | SL {pos['sl']} T1 {pos['t1']} T2 {pos['t2']}<br>{status}",
                    unsafe_allow_html=True)
        if c2.button("Band karo", key=f"paper_close_{idx}"):
            positions.pop(idx)
            st.rerun()


def main():
    st.set_page_config(page_title="Equity Intraday AI Pickup", layout="centered",
                       initial_sidebar_state="collapsed")
    st.markdown("<style>.block-container{padding-top:1rem;padding-bottom:2rem}"
                "div[data-testid='stMetricValue']{font-size:20px}</style>",
                unsafe_allow_html=True)
    phase, phase_label = market_phase()
    st.title("Equity Intraday AI Pickup")
    st.caption(f"{APP_VERSION} | {now_ist().strftime('%d %b %Y %H:%M IST')} | {phase_label} | "
               "Sirf equity, koi option/index trade nahi")
    st.info("App khul gaya, abhi koi network nahi hua isliye fast hai. "
            "Neeche SCAN dabao, AI bot liquid stock me se intraday pickup khud chunege. "
            "Order lagane ka code is app me hai hi nahi.")

    # --- Sidebar setting (URL me yaad rahegi, refresh pe nahi udegi) ---
    with st.sidebar:
        st.header("Setting (yaad rahegi)")
        uni_options = ["Liquid 129", "Core 54", "Meri watchlist"]
        uni_default = qp_get("uni", "Liquid 129")
        universe_choice = st.selectbox("Universe", uni_options,
                                       index=uni_options.index(uni_default) if uni_default in uni_options else 0)
        qp_set("uni", universe_choice)
        watch_default = qp_get("watch", "RELIANCE,SBIN,TATAPOWER,ETERNAL")
        watch_text = st.text_input("Meri watchlist (comma se)", value=watch_default)
        qp_set("watch", watch_text)
        dir_options = ["BOTH", "LONG", "SHORT"]
        dir_default = qp_get("dir", "BOTH")
        direction = st.selectbox("Direction", dir_options,
                                 index=dir_options.index(dir_default) if dir_default in dir_options else 0)
        qp_set("dir", direction)
        min_score = st.slider("Strong pickup score kam se kam", 60, 85,
                              int(qp_get("score", "72") or 72))
        qp_set("score", min_score)
        capital = st.number_input("Capital per trade (₹)", 5000, 1000000,
                                  int(float(qp_get("cap", "50000") or 50000)), step=5000)
        qp_set("cap", int(capital))
        risk_pct = st.slider("Risk per trade %", 0.25, 3.0,
                             float(qp_get("risk", "1.0") or 1.0), step=0.25)
        qp_set("risk", risk_pct)
        max_sl_pct = st.slider("Max SL %", 0.5, 2.5,
                               float(qp_get("maxsl", "1.2") or 1.2), step=0.1)
        qp_set("maxsl", max_sl_pct)
        min_price = st.number_input("Kam se kam price ₹ (penny band)", 10, 1000,
                                    int(float(qp_get("minp", "50") or 50)), step=10)
        qp_set("minp", int(min_price))
        brokerage = st.number_input("Brokerage per order ₹ (andaz)", 0, 100,
                                    int(float(qp_get("brok", "20") or 20)))
        qp_set("brok", int(brokerage))
        tg_on = st.toggle("Telegram alert (strong pickup pe)", value=qp_get("tg", "0") == "1")
        qp_set("tg", "1" if tg_on else "0")
        auto_on = st.toggle("Auto scan (market time pe)", value=qp_get("auto", "0") == "1")
        qp_set("auto", "1" if auto_on else "0")
        auto_mins = st.selectbox("Auto scan har kitne minute", [1, 2, 3, 5],
                                 index=[1, 2, 3, 5].index(int(qp_get("intv", "2") or 2))
                                 if int(qp_get("intv", "2") or 2) in [1, 2, 3, 5] else 1)
        qp_set("intv", auto_mins)
        st.caption("Telegram token / Angel key URL me kabhi nahi jayegi. "
                   "Wo sirf Streamlit Secrets me rahegi: ANGEL_API_KEY, "
                   "ANGEL_CLIENT_CODE, ANGEL_PIN, ANGEL_TOTP_SECRET, "
                   "TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID")
        if st.button("Telegram test bhejo"):
            ok, info = telegram_send("Equity AI Pickup test - alert chal raha hai")
            st.success("Test gaya") if ok else st.error(f"Test fail: {info}")

    if universe_choice == "Core 54":
        symbols = CORE_SYMBOLS
    elif universe_choice == "Meri watchlist":
        symbols = [s.strip().upper() for s in watch_text.split(",") if s.strip()]
    else:
        symbols = list(UNIVERSE.keys())
    cfg = {"direction": direction, "capital": capital, "risk_pct": risk_pct,
           "max_sl_pct": max_sl_pct, "min_price": min_price, "brokerage": brokerage}

    # --- Auto scan: fragment sirf ghadi hai, scan main page pe hoga ---
    last_scan_ts = st.session_state.get("last_scan_ts", 0)
    auto_due = (auto_on and phase in ("ORB", "OPEN", "LUNCH")
                and time.time() - last_scan_ts >= auto_mins * 60)
    if auto_on:
        st.caption(f"Auto scan ON: har {auto_mins} min, sirf market time pe. "
                   f"Last scan: {st.session_state.get('scan', {}).get('time', 'abhi nahi')}")
        try:
            @st.fragment(run_every="30s")
            def _auto_clock():
                if time.time() - st.session_state.get("last_scan_ts", 0) >= auto_mins * 60:
                    st.rerun(scope="app")
            _auto_clock()
        except Exception:
            st.caption("Auto refresh is Streamlit version me nahi chala, SCAN dabana padega.")

    scan_clicked = st.button("SCAN KARO - AI PICKUP LAO", type="primary",
                             use_container_width=True)
    if scan_clicked or auto_due:
        bar = st.progress(0.05, text="Stage-1: poori list ka snapshot...")
        def progress(frac, text):
            bar.progress(min(0.99, frac), text=text)
        scan = run_scan(symbols, cfg, progress=progress)
        bar.progress(1.0, text="Ho gaya")
        st.session_state["scan"] = scan
        st.session_state["last_scan_ts"] = time.time()
        if tg_on:
            sent = maybe_telegram_pickups(scan, min_score)
            if sent:
                st.success(f"Telegram pe {sent} strong pickup gaya")

    scan = st.session_state.get("scan")
    if scan:
        b = scan.get("breadth", {})
        n = scan.get("nifty", {})
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Source", scan["source"].split(" ")[0])
        c2.metric("Stock dekhe", scan["scanned"])
        c3.metric("Candidate", scan["candidates"])
        c4.metric("Scan time", f"{scan['seconds']}s")
        st.caption(f"Time {scan['time']} | Source: {scan['source']} | "
                   f"Nifty {n.get('ltp') or 'nahi aaya'} ({n.get('pct', 0):+.2f}%) sirf RS ke liye | "
                   f"Breadth: {b.get('adv', 0)} up / {b.get('dec', 0)} down "
                   f"({b.get('adv_pct', 0)}% up) | Regime: **{b.get('regime', '-')}**")
        for err in scan.get("errors", []):
            st.warning(err)
        results = scan.get("results", [])
        strong = [r for r in results if r["verdict"] in ("BUY KARO", "SELL KARO")
                  and r["score"] >= min_score]
        watch = [r for r in results if r not in strong]
        st.subheader(f"AI Pickup ({len(strong)} strong)")
        if not strong:
            st.warning("Abhi koi strong pickup nahi hai. Ye bhi ek jawab hai: "
                       "HOLD KARO. Neeche watch list hai, trigger aaye tab hi socho.")
        for r in strong[:5]:
            show_result_detail(r)
            if st.button(f"Paper me lo: {r['symbol']}", key=f"paper_{r['symbol']}_{r['side']}"):
                st.session_state.setdefault("paper", []).append(
                    {"symbol": r["symbol"], "side": r["side"], "entry": r["entry"],
                     "qty": r["qty"], "sl": r["sl"], "t1": r["t1"], "t2": r["t2"]})
                st.success(f"{r['symbol']} paper me gaya")
        if watch:
            st.subheader("Watch list (trigger ka wait)")
            table = pd.DataFrame([{
                "Stock": r["symbol"], "Side": r["side"], "Score": r["score"],
                "Verdict": r["verdict"], "LTP": r["ltp"], "%": r["pct"],
                "RS%": r["rs"], "RSI": r["rsi"], "RVOL": r["rvol"],
                "Trigger": r["trigger"], "SL": r["sl"], "T1": r["t1"],
            } for r in watch])
            st.dataframe(table, hide_index=True, use_container_width=True)
            for r in watch[:3]:
                with st.expander(f"{r['symbol']} {r['side']} score {r['score']} - poora matrix"):
                    show_result_detail(r)

    paper_section(scan)

    # --- Ek stock manually check ---
    st.subheader("Ek stock khud check karo")
    manual = st.text_input("Symbol (jaise RELIANCE, SBIN, TATAPOWER)", value="").strip().upper()
    if st.button("Is stock ka matrix lao") and manual:
        with st.spinner(f"{manual} ki candle aa rahi hai..."):
            load_scrip_tokens([manual])
            df, yq, err, candle_source = fetch_candles_cached(manual, prefer_angel=True)
            quote = yq
            aq, _e = angel_quotes([manual, "NIFTY"])
            if aq.get(manual, {}).get("ltp"):
                quote = aq[manual]
            nifty_ctx = {"pct": fnum((aq.get("NIFTY") or {}).get("pct"), 0.0) or 0.0,
                         "regime_adj": 0.0}
            res = analyze_stock(manual, quote, df, nifty_ctx, cfg,
                                candle_source=candle_source)
        if res:
            st.session_state["manual_result"] = res
        else:
            st.error(f"{manual} ka data nahi aaya. {err} Symbol sahi hai? NSE symbol likho, -EQ mat lagao.")
    if st.session_state.get("manual_result"):
        show_result_detail(st.session_state["manual_result"])

    with st.expander("Ye AI bot pickup kaise chunta hai? (saaf hisaab)"):
        st.markdown(
            "- **Stage-1:** Liquid list ka snapshot. % move sweet spot, day range me jagah, "
            "VWAP ke upar/neeche, turnover. Isse top Long/Short candidate bante hain.\n"
            "- **Stage-2:** Sirf candidate ki 5-min candle. 7 hisse, 100 number: "
            "Trend EMA 15 + VWAP 15 + Momentum 15 + Volume 15 + Breakout 15 + "
            "Nifty se takat 10 + Location/chase check 15.\n"
            "- **Confirm sirf closed candle pe.** Chalti hui candle pe BUY nahi banta, "
            "isliye ek opposite candle pe FOMO exit wala chakkar kam hoga.\n"
            "- **Trap gate:** RSI extreme, VWAP se bahut door, ADX sideways, liquidity kam, "
            "spread bada, circuit paas, 3 baje ke baad entry - inme score zyada ho tab bhi HOLD.\n"
            "- **Qty risk se banti hai**, capital se nahi. SL hit ho to utna hi jaye jitna "
            "risk % set kiya hai. Leverage ka andaz app nahi lagata.\n"
            "- Ye rule-based scoring hai, jaadu nahi. Paper pe 2 hafte test karke hi paisa lagana.")
    st.caption("Paper / educational tool hai. Market me risk hai, SL bina trade mat karo. "
               "Data source upar saaf likha aata hai: ANGEL LIVE ya YAHOO delay wala.")


if __name__ == "__main__":
    main()
