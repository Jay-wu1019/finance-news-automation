"""
個股查詢資料：產生 docs/data/stocks.json 給網頁搜尋用。
名單：證交所、櫃買中心、Nasdaq；價格：Yahoo Finance（每批 20 檔）。
每一檔的前一日收盤都跟官方名單核對，對不起來就不顯示價格。
任何一個名單抓不到時，沿用上一次的名單，只更新價格。
"""

import json
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

log = logging.getLogger(__name__)
PATH = "docs/data/stocks.json"
TPE = timezone(timedelta(hours=8))
NY = ZoneInfo("America/New_York")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/124.0.0.0 Safari/537.36", "Accept": "application/json, text/plain, */*"}
US_LIMIT = 3000  # 依市值取前幾大
TW_CODE = re.compile(r"^(\d{4}|00\d{2,4}[A-Z]?)$")
LISTED, OTC, US, US_ETF = "上市", "上櫃", "美股", "美股 ETF"

ZH = dict(p.split("=") for p in """AAPL=蘋果 MSFT=微軟 NVDA=輝達 GOOGL=Alphabet、谷歌、Google GOOG=Alphabet、谷歌、Google AMZN=亞馬遜 META=Meta、臉書 TSLA=特斯拉
TSM=台積電ADR AVGO=博通 LLY=禮來 BRK-B=波克夏 BRK-A=波克夏 WMT=沃爾瑪 JPM=摩根大通 V=威士卡、Visa MA=萬事達卡 AMD=超微 JNJ=嬌生 XOM=埃克森美孚 ABBV=艾伯維 ASML=艾司摩爾
CSCO=思科 COST=好市多 KO=可口可樂 PG=寶僑 CVX=雪佛龍 MRK=默沙東 HD=家得寶 ORCL=甲骨文 BAC=美國銀行 UNH=聯合健康 NVS=諾華 PM=菲利普莫里斯 AZN=阿斯特捷利康 INTC=英特爾 TM=豐田汽車
HSBC=匯豐 SHEL=殼牌 AMGN=安進 MS=摩根士丹利 GS=高盛 CAT=開拓重工 NFLX=網飛 TXN=德州儀器 MU=美光 QCOM=高通 ADBE=Adobe CRM=Salesforce PEP=百事 DIS=迪士尼 MCD=麥當勞 NKE=耐吉
SBUX=星巴克 BA=波音 GE=奇異航太 F=福特 GM=通用汽車 PFE=輝瑞 MRNA=莫德納 NVO=諾和諾德 WFC=富國銀行 C=花旗 AXP=美國運通 BLK=貝萊德 BABA=阿里巴巴 PDD=拼多多 JD=京東 BIDU=百度 NIO=蔚來 SONY=索尼
HMC=本田汽車 UBER=優步 ABNB=Airbnb PYPL=PayPal T=AT&T VZ=威訊 TMUS=T-Mobile UPS=優比速 FDX=聯邦快遞 LMT=洛克希德馬丁 RTX=雷神 HON=漢威聯合 DE=強鹿 MMM=3M AMAT=應用材料 LRCX=科林研發
KLAC=科磊 ARM=安謀 MRVL=邁威爾 SMCI=美超微 DELL=戴爾 HPQ=惠普 WDC=威騰 STX=希捷 UMC=聯電ADR ASX=日月光ADR CHT=中華電信ADR BP=英國石油 TTE=道達爾 UL=聯合利華 SNY=賽諾菲 GSK=葛蘭素史克 SAP=思愛普
LULU=露露檸檬 TGT=目標百貨 LOW=勞氏 BKNG=Booking MAR=萬豪 HLT=希爾頓 CCL=嘉年華郵輪 DAL=達美航空 UAL=聯合航空 EL=雅詩蘭黛 CL=高露潔 KHC=卡夫亨氏 RIVN=Rivian RACE=法拉利 COIN=Coinbase MSTR=微策略""".split())
ETFS = dict(p.split("=", 1) for p in """SPY=標普 500 ETF|VOO=標普 500 ETF（Vanguard）|IVV=標普 500 ETF（iShares）|QQQ=那斯達克 100 ETF|QQQM=那斯達克 100 ETF（小額版）|DIA=道瓊工業 ETF|IWM=羅素 2000 小型股 ETF
VTI=美國整體股市 ETF|VT=全球股市 ETF|VXUS=美國以外股市 ETF|VEA=成熟市場 ETF|VWO=新興市場 ETF|EWT=台灣股市 ETF|EWJ=日本股市 ETF|SCHD=美國高股息 ETF|VYM=美國高股息 ETF（Vanguard）|VIG=股息成長 ETF
TLT=美國 20 年期以上公債 ETF|IEF=美國 7 至 10 年期公債 ETF|SHY=美國 1 至 3 年期公債 ETF|BND=美國整體債券 ETF|AGG=美國綜合債券 ETF|LQD=投資等級公司債 ETF|HYG=非投資等級債 ETF|GLD=黃金 ETF|SLV=白銀 ETF
SMH=半導體 ETF|SOXX=半導體 ETF（iShares）|XLK=科技類股 ETF|XLF=金融類股 ETF|XLV=醫療類股 ETF|XLE=能源類股 ETF|VNQ=美國不動產 ETF""".replace("\n", "|").split("|"))
SECTOR = {"Technology": "科技", "Health Care": "醫療保健", "Finance": "金融", "Consumer Discretionary": "非必需消費",
          "Consumer Staples": "必需消費", "Industrials": "工業", "Energy": "能源", "Utilities": "公用事業",
          "Real Estate": "不動產", "Telecommunications": "電信", "Basic Materials": "原物料"}


def get(url, timeout=45, **params):
    r = requests.get(url, headers=HEADERS, params=params or None, timeout=timeout)
    r.raise_for_status()
    return r.json()


def num(v):
    try:
        return float(re.sub(r"[,$%\s]", "", str(v)))
    except ValueError:
        return None


def roc(t):
    return datetime(int(t[:-4]) + 1911, int(t[-4:-2]), int(t[-2:])).date().isoformat()


def row(market, code, name, yahoo, **kw):
    return {"m": market, "c": code, "n": name, "y": yahoo, **{k: v for k, v in kw.items() if v not in (None, "")}}


def load_listed():
    """證交所上市股票與 ETF，附本益比、殖利率、股價淨值比"""
    ratio = {}
    try:
        for r in get("https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL"):
            ratio[r["Code"]] = r
    except Exception as e:
        log.warning("本益比資料失敗：%s", e)
    out = []
    for r in get("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"):
        if TW_CODE.match(r["Code"]):
            x = ratio.get(r["Code"], {})
            out.append(row(LISTED, r["Code"], r["Name"].strip(), r["Code"] + ".TW", ref=num(r["ClosingPrice"]), rd=roc(r["Date"]),
                           chg=num(r["Change"]) or None,  # 除權息和剛上市的股票官方也填 0，不能當成平盤
                           pe=num(x.get("PEratio")), dy=num(x.get("DividendYield")), pb=num(x.get("PBratio")),
                           xd=roc(x["Date"]) if x else None))
    return out


def load_otc():
    """櫃買中心上櫃股票與 ETF（檔案大、回應慢，給長一點時間）"""
    url = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
    for attempt in range(3):  # 這個來源常傳到一半斷線，最多試三次
        try:
            data = get(url, timeout=100)
            break
        except Exception as e:
            if attempt == 2:
                raise
            log.warning("櫃買中心第 %d 次失敗，重試：%s", attempt + 1, e)
            time.sleep(5)
    return [row(OTC, r["SecuritiesCompanyCode"], r["CompanyName"].strip(), r["SecuritiesCompanyCode"] + ".TWO",
                ref=num(r["Close"]), rd=roc(r["Date"]), chg=num(r["Change"]))
            for r in data
            if TW_CODE.match(r["SecuritiesCompanyCode"])]


def load_us():
    """美股依市值取前 US_LIMIT 大，加上常見 ETF"""
    rows = get("https://api.nasdaq.com/api/screener/stocks", tableonly="true", download="true")["data"]["rows"]
    rows = sorted((r for r in rows if num(r["marketCap"]) and "^" not in r["symbol"]), key=lambda r: -num(r["marketCap"]))
    out = []
    for r in rows[:US_LIMIT]:
        code = r["symbol"].strip().replace("/", "-")
        name = re.sub(r"\s+(Class [A-Z] )?(Common Stock|Common Shares|Ordinary Shares?|American Depositary Shares?).*$", "", r["name"]).strip()
        last, chg = num(r["lastsale"]), num(r["netchange"])
        out.append(row(US, code, name, code, z=ZH.get(code), s=SECTOR.get(r["sector"]), cap=round(num(r["marketCap"]) / 1e8),
                       ref=round(last - chg, 4) if last and chg is not None else None))
    return out + [row(US_ETF, c, n, c) for c, n in ETFS.items()]


def load_exdiv():
    """近日除息名單：{(代號, 日期): 每股現金股利}。除息日的參考價會先扣掉配息，核對時要算進去"""
    out = {}
    for url, code, day, suffix in (
            ("https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL", "Code", "Date", ".TW"),
            ("https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost", "SecuritiesCompanyCode", "ExRrightsExDividendDate", ".TWO")):
        try:
            for attempt in range(3):  # 櫃買中心常傳到一半斷線；少了名單，當天除息的股票會核對不過
                try:
                    data = get(url, timeout=60)
                    break
                except Exception:
                    if attempt == 2:
                        raise
                    time.sleep(5)
            for r in data:
                cash = num(r["CashDividend"])
                if cash:
                    out[(r[code] + suffix, roc(r[day]))] = cash
        except Exception as e:
            log.warning("除息名單失敗：%s", e)
    return out


def spark(codes):
    for attempt in range(3):
        try:
            data = get("https://query1.finance.yahoo.com/v7/finance/spark", timeout=25, symbols=",".join(codes), range="1d", interval="1d")
            return {r["symbol"]: r["response"][0]["meta"] for r in data["spark"]["result"] or []}
        except Exception as e:
            err = e
            time.sleep(1.5 * (attempt + 1))
    log.warning("一批報價失敗：%s", err)
    return {}


def etf_refs():
    """美股 ETF 沒有官方名單可核對，改用日線的前一根收盤；缺資料就不給，價格會顯示暫無"""
    codes, out = list(ETFS), {}
    for i in range(0, len(codes), 20):
        data = get("https://query1.finance.yahoo.com/v7/finance/spark", symbols=",".join(codes[i:i + 20]), range="5d", interval="1d")
        for x in data["spark"]["result"] or []:
            closes = x["response"][0]["indicators"]["quote"][0]["close"]
            if len(closes) > 1 and closes[-2]:
                out[x["symbol"]] = closes[-2]
    return out


def priced(r, meta, exdiv):
    """回傳（現價, 漲跌幅, 時間）；跟官方資料對不起來就回傳 None"""
    p, prev, t = meta.get("regularMarketPrice"), meta.get("chartPreviousClose"), meta.get("regularMarketTime")
    if not p or not prev or not t or (r["m"] == US_ETF and not r.get("ref")):
        return None
    ref = r.get("ref")
    if ref and r["m"] in (LISTED, OTC):
        day = datetime.fromtimestamp(t, TPE).date().isoformat()
        cash = exdiv.get((r["y"], day), 0)
        if day < r["rd"] or abs((p if day == r["rd"] else prev) / (ref if day == r["rd"] else ref - cash) - 1) > 0.005:
            return None
        if cash:
            r["x"] = cash
        elif day == r["rd"] and r.get("chg") is not None and ref - r["chg"] > 0:
            prev = ref - r["chg"]  # 冷門股 Yahoo 的前收常停在更早幾天，同一天就以官方漲跌為準
        if re.match(r"[1-9]\d{3}$", r["c"]) and abs(p / prev - 1) > 0.105:  # 一般股票單日漲跌停 10%
            return None
    elif "last" in r:  # 沿用舊名單的美股，基準要看報價日期：同一天用原本的前收，換日才用上次核對過的收盤價
        day, (close, seen) = datetime.fromtimestamp(t, NY).date(), r["last"]
        old_day = seen and datetime.fromtimestamp(seen, NY).date()
        base = None if not old_day or day < old_day else ref if day == old_day else close
        if not base or abs(prev / base - 1) > 0.005:
            return None
        r["ref"] = base
    elif ref and abs(prev / ref - 1) > 0.005:
        return None
    return p, (p / prev - 1) * 100, t


def roll(r, closed, us_closed=False):
    """
    沿用舊名單時，把核對基準往前推到最近一次「已核對過的收盤價」，名單連續幾天抓不到也不會過期。
    只有收盤後產生的檔案能這樣做；盤中的價格不是收盤價。
    美股名單沒有日期，先把（收盤價, 報價時間）記在 last，核對時再決定用哪個基準。
    """
    r = dict(r)
    p, t = r.pop("p", None), r.pop("t", None)
    r.pop("g", None), r.pop("x", None)
    if closed and p and t and r["m"] in (LISTED, OTC):
        day = datetime.fromtimestamp(t, TPE).date().isoformat()
        if day > r.get("rd", ""):
            r["ref"], r["rd"] = p, day
            r.pop("chg", None)  # 官方漲跌只屬於原本那一天
    elif r["m"] == US:
        r["last"] = (p if us_closed else None, p and t)
    return r


def build():
    try:
        with open(PATH, encoding="utf-8") as f:
            data = json.load(f)
        old, closed, us_closed = data["rows"], not data["tw"], not data["us"]
    except Exception:
        old, closed, us_closed = [], False, False
    rows = []
    for fn, markets in ((load_listed, (LISTED,)), (load_otc, (OTC,)), (load_us, (US, US_ETF))):
        try:
            part = fn()
            if len(part) < 300:
                raise ValueError(f"只有 {len(part)} 筆")
        except Exception as e:
            part = [roll(r, closed, us_closed) for r in old if r["m"] in markets]
            log.warning("%s 失敗，沿用舊名單 %d 筆：%s", fn.__name__, len(part), e)
        rows += part
    exdiv = load_exdiv()
    try:
        refs = etf_refs()
    except Exception as e:
        refs = {}
        log.warning("ETF 核對資料失敗：%s", e)
    for r in rows:
        if r["m"] == US_ETF:
            r["ref"] = refs.get(r["y"])
    codes = [r["y"] for r in rows]
    metas = {}
    with ThreadPoolExecutor(6) as pool:
        for m in pool.map(spark, [codes[i:i + 20] for i in range(0, len(codes), 20)]):
            metas.update(m)
    ok, bad = 0, []
    for r in rows:
        q = priced(r, metas.get(r["y"], {}), exdiv)
        if q and not (r["m"] in (LISTED, OTC) and "ref" not in r):
            r["p"], r["g"], r["t"] = round(q[0], 4), round(q[1], 2), q[2]
            ok += 1
        elif r["y"] in metas:
            bad.append(r["c"])
        r.pop("last", None)
    if ok < len(rows) * 0.9:
        raise ValueError(f"只有 {ok}/{len(rows)} 檔有可信的價格，保留舊檔")

    def is_open(code):
        s = metas.get(code, {}).get("currentTradingPeriod", {}).get("regular", {})
        return s.get("start", 0) <= time.time() < s.get("end", 0)

    data = {"tw": is_open("2330.TW"), "us": is_open("AAPL"), "rows": rows}
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    with open(PATH, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace('},{"m"', '},\n{"m"'))
    log.info("個股查詢：%d 檔，%d 檔有價格，%d 檔核對不符", len(rows), ok, len(bad))
    return {"total": len(rows), "ok": ok, "bad": bad}


def count_rows():
    with open(PATH, encoding="utf-8") as f:
        return len(json.load(f)["rows"])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(build())
