"""
GHOST HUNTER — GOLD ONLY
Marche : XAUUSD uniquement
Capital : 300 EUR | Risque : 3 EUR/trade (1%)
Sessions : London (7h-16h UTC) + New York (13h-21h UTC)
Vantage Markets - MetaTrader 5
"""

import pandas as pd
import pandas_ta as ta
import time
import requests
import yfinance as yf
from datetime import datetime, timezone
import threading

# ============================================================
TELEGRAM_TOKEN = "8424572198:AAEaPpAi6xxjmjur3KVjrgZFyShihrrGhg0"
CHAT_ID        = "-5247089607"
SYMBOL         = "GC=F"
MT5_NAME       = "XAUUSD"
RISQUE_EUR     = 3.0        # 1% de 300€
PIP_VAL        = 1.0        # 1 lot XAUUSD = 100oz
PIP_SIZE       = 0.01
SCAN_INTERVAL  = 300        # 5 minutes
last_signal    = None
sent_ids       = set()
# ============================================================


def send_telegram(msg):
    url = "https://api.telegram.org/bot" + TELEGRAM_TOKEN + "/sendMessage"
    for _ in range(3):
        try:
            r = requests.post(url, json={
                "chat_id": CHAT_ID, "text": msg,
                "parse_mode": "Markdown", "disable_notification": False
            }, timeout=10)
            r.raise_for_status()
            print("  [TG] OK")
            return True
        except:
            time.sleep(3)
    return False


def is_session_active():
    """
    Sessions actives pour le Gold :
    - London Open : 7h-10h UTC (fort mouvement)
    - London/NY Overlap : 13h-16h UTC (MEILLEURE session Gold)
    - New York : 13h-21h UTC
    On evite entre 21h et 7h UTC (marche mort)
    """
    h = datetime.now(timezone.utc).hour
    return 7 <= h < 21


def get_session_name():
    h = datetime.now(timezone.utc).hour
    if 13 <= h < 16:
        return "🔥 OVERLAP London/NY"
    elif 7 <= h < 13:
        return "🇬🇧 Session London"
    elif 16 <= h < 21:
        return "🇺🇸 Session New York"
    return "hors session"


def get_data(interval, period):
    try:
        df = yf.Ticker(SYMBOL).history(period=period, interval=interval)
        if df is None or len(df) < 30:
            return None
        df = df.rename(columns={"Open":"open","High":"high","Low":"low",
                                  "Close":"close","Volume":"volume"})
        return df[["open","high","low","close","volume"]].dropna()
    except:
        return None


def get_price():
    for _ in range(3):
        try:
            df = yf.Ticker(SYMBOL).history(period="1d", interval="5m")
            if not df.empty:
                return float(df["Close"].iloc[-1])
        except:
            pass
        time.sleep(2)
    return None


def calcul_lots(entry, sl):
    dist = abs(entry - sl)
    if dist == 0:
        return 0.01
    pips = dist / PIP_SIZE
    l = RISQUE_EUR / (pips * PIP_VAL)
    return max(0.01, min(round(l, 2), 10.0))


def analyze():
    """
    STRATEGIE GOLD — 3 TIMEFRAMES

    FILTRE 1 — Tendance D1 (EMA200)
    L'or a des tendances tres marquees sur D1.
    On trade UNIQUEMENT dans le sens de la tendance D1.
    Prix > EMA200 D1 = on cherche des BUY
    Prix < EMA200 D1 = on cherche des SELL

    FILTRE 2 — Structure H4 (EMA50 + RSI)
    H4 confirme que la tendance est toujours en place.
    EMA50 H4 doit etre aligne avec D1.
    RSI H4 doit etre en zone favorable (pas en retournement).

    ENTREE H1 — Pullback sur EMA50 (point d entree optimal)
    Le Gold revient toujours tester sa EMA50 H1 apres un mouvement.
    C est la le meilleur point d entree car :
    - Le risque est minimal (SL sous l EMA50)
    - Le potentiel de gain est maximal
    - C est exactement la ou les institutionnels entrent

    Confirmation : RSI + MACD dans le bon sens

    SL : sous/sur le plus bas/haut swing des 20 dernieres bougies H1
    + marge de 0.3x ATR pour eviter les stop hunts
    Minimum : 1.5x ATR (jamais trop serre)

    TP : bases sur l ATR moyen du Gold
    TP1 = 1.5x ATR (atteint en quelques heures)
    TP2 = 3.0x ATR (objectif de la journee)
    TP3 = 5.0x ATR (si fort mouvement directionnel)
    """

    global last_signal

    # Donnees
    df_d1 = get_data("1d", "1y")
    df_h4 = get_data("4h", "6mo")
    df_h1 = get_data("1h", "3mo")

    if any(d is None for d in [df_d1, df_h4, df_h1]):
        print("  [SKIP] Donnees manquantes")
        return None

    if len(df_d1) < 200 or len(df_h4) < 50 or len(df_h1) < 50:
        print("  [SKIP] Historique insuffisant")
        return None

    try:
        # D1
        df_d1["ema200"] = ta.ema(df_d1["close"], length=200)
        df_d1["rsi"]    = ta.rsi(df_d1["close"], length=14)

        # H4
        df_h4["ema50"]  = ta.ema(df_h4["close"], length=50)
        df_h4["ema200"] = ta.ema(df_h4["close"], length=200)
        df_h4["rsi"]    = ta.rsi(df_h4["close"], length=14)

        # H1
        df_h1["ema21"]  = ta.ema(df_h1["close"], length=21)
        df_h1["ema50"]  = ta.ema(df_h1["close"], length=50)
        df_h1["rsi"]    = ta.rsi(df_h1["close"], length=14)
        df_h1["atr"]    = ta.atr(df_h1["high"], df_h1["low"], df_h1["close"], length=14)

        macd = ta.macd(df_h1["close"], fast=12, slow=26, signal=9)
        if macd is None:
            return None
        df_h1["macd"]     = macd["MACD_12_26_9"]
        df_h1["macd_sig"] = macd["MACDs_12_26_9"]
        df_h1["macd_hist"]= macd["MACDh_12_26_9"]

    except Exception as e:
        print("  [ERR] Indicateurs : " + str(e))
        return None

    d1  = df_d1.iloc[-1]
    h4  = df_h4.iloc[-1]
    h1  = df_h1.iloc[-1]
    h1p = df_h1.iloc[-2]

    for v in [d1["ema200"], h4["ema50"], h4["rsi"],
              h1["ema21"], h1["ema50"], h1["rsi"], h1["atr"],
              h1["macd"], h1["macd_sig"]]:
        if pd.isna(v):
            print("  [SKIP] NaN detecte")
            return None

    prix   = float(h1["close"])
    atr    = float(h1["atr"])
    rsi_h1 = float(h1["rsi"])
    rsi_h4 = float(h4["rsi"])
    rsi_d1 = float(d1["rsi"])

    # ══════════════════════════
    # FILTRE 1 : TENDANCE D1
    # ══════════════════════════
    bull_d1 = prix > float(d1["ema200"])
    bear_d1 = prix < float(d1["ema200"])

    # ══════════════════════════
    # FILTRE 2 : CONFIRMATION H4
    # ══════════════════════════
    bull_h4 = (float(h4["close"]) > float(h4["ema50"]) and
               float(h4["ema50"]) > float(h4["ema200"]) and
               40 < rsi_h4 < 75)

    bear_h4 = (float(h4["close"]) < float(h4["ema50"]) and
               float(h4["ema50"]) < float(h4["ema200"]) and
               25 < rsi_h4 < 60)

    # ══════════════════════════
    # ENTREE H1 : PULLBACK EMA50
    # ══════════════════════════
    # MACD croisement
    macd_up   = float(h1p["macd"]) < float(h1p["macd_sig"]) and float(h1["macd"]) > float(h1["macd_sig"])
    macd_down = float(h1p["macd"]) > float(h1p["macd_sig"]) and float(h1["macd"]) < float(h1["macd_sig"])

    # Prix proche de EMA50 H1 (pullback)
    dist_ema50 = abs(prix - float(h1["ema50"])) / prix
    near_ema50 = dist_ema50 < 0.008  # Dans 0.8% de l EMA50

    # Prix qui rebondit sur EMA21 H1
    rebond_21_bull = (float(h1p["close"]) <= float(h1p["ema21"]) and
                      float(h1["close"]) > float(h1["ema21"]))
    rebond_21_bear = (float(h1p["close"]) >= float(h1p["ema21"]) and
                      float(h1["close"]) < float(h1["ema21"]))

    # ══════════════════════════
    # SIGNAL FINAL
    # ══════════════════════════
    buy = (
        bull_d1 and
        bull_h4 and
        (macd_up or near_ema50 or rebond_21_bull) and
        35 < rsi_h1 < 70
    )

    sell = (
        bear_d1 and
        bear_h4 and
        (macd_down or near_ema50 or rebond_21_bear) and
        30 < rsi_h1 < 65
    )

    direction = "BUY" if buy else ("SELL" if sell else None)

    print("  [DBG] D1_bull=" + str(bull_d1) +
          " H4_bull=" + str(bull_h4) +
          " MACD_up=" + str(macd_up) +
          " near_ema50=" + str(near_ema50) +
          " RSI_H1=" + str(round(rsi_h1, 1)) +
          " => " + (direction or "aucun"))

    if direction is None:
        return None

    if last_signal == direction:
        return None
    last_signal = direction

    # ══════════════════════════
    # SL — INTELLIGENT
    # ══════════════════════════
    swing_low  = float(df_h1["low"].iloc[-20:].min())
    swing_high = float(df_h1["high"].iloc[-20:].max())

    if direction == "BUY":
        entry  = round(prix, 2)
        sl     = round(swing_low - 0.3 * atr, 2)
        sl     = min(sl, entry - 1.5 * atr)   # Max 1.5 ATR
        sl_l   = round(sl - 0.5, 2)           # Limite SL 0.5 sous declenchement
        tp1    = round(entry + 1.5 * atr, 2)
        tp2    = round(entry + 3.0 * atr, 2)
        tp3    = round(entry + 5.0 * atr, 2)
    else:
        entry  = round(prix, 2)
        sl     = round(swing_high + 0.3 * atr, 2)
        sl     = max(sl, entry + 1.5 * atr)
        sl_l   = round(sl + 0.5, 2)
        tp1    = round(entry - 1.5 * atr, 2)
        tp2    = round(entry - 3.0 * atr, 2)
        tp3    = round(entry - 5.0 * atr, 2)

    dist     = abs(entry - sl)
    nb_lots  = calcul_lots(entry, sl)
    pips     = dist / PIP_SIZE
    perte    = round(min(pips * PIP_VAL * nb_lots, RISQUE_EUR), 2)
    r        = atr / dist if dist > 0 else 1
    g1       = round(perte * r * 1.5, 2)
    g2       = round(perte * r * 3.0, 2)
    g3       = round(perte * r * 5.0, 2)
    ratio    = round(5.0 * atr / dist, 1)

    return {
        "direction": direction, "entry": entry,
        "sl": sl, "sl_l": sl_l,
        "tp1": tp1, "tp2": tp2, "tp3": tp3,
        "lots": nb_lots, "perte": perte,
        "g1": g1, "g2": g2, "g3": g3,
        "rsi": round(rsi_h1, 1), "atr": round(atr, 2),
        "ratio": ratio, "session": get_session_name()
    }


def alert_msg(s):
    now    = datetime.now().strftime("%d/%m/%Y %H:%M")
    action = "BUY" if s["direction"] == "BUY" else "SELL"
    sens   = "ACHAT" if s["direction"] == "BUY" else "VENTE"
    lines = [
        "\U0001F947 *" + sens + " - XAUUSD*",
        "_" + now + " | " + s["session"] + "_",
        "",
        "Symbole MT5 : `XAUUSD`",
        "Action : `" + action + "`",
        "Prix entree : `" + str(s["entry"]) + "`",
        "Volume : `" + str(s["lots"]) + "` lots",
        "",
        "\u2705 TP 1: `" + str(s["tp1"]) + "`  _(+" + str(s["g1"]) + "\u20ac)_",
        "\u2705 TP 2: `" + str(s["tp2"]) + "`  _(+" + str(s["g2"]) + "\u20ac)_",
        "\u2705 TP 3: `" + str(s["tp3"]) + "`  _(+" + str(s["g3"]) + "\u20ac)_",
        "",
        "\U0001F512 SL : `" + str(s["sl"]) + "`  _(-" + str(s["perte"]) + "\u20ac max)_",
        "   Limite SL : `" + str(s["sl_l"]) + "`",
        "",
        "*Deplacement SL :*",
        "Apres TP1 \u2192 SL a `" + str(s["entry"]) + "` _(Break Even)_",
        "Apres TP2 \u2192 SL a `" + str(s["tp1"]) + "` _(profit garanti)_",
        "",
        "RSI : " + str(s["rsi"]) + "  |  ATR : " + str(s["atr"]) + "  |  Ratio 1:" + str(s["ratio"]),
    ]
    return "\n".join(lines)


def monitor(s):
    direction = s["direction"]
    entry     = s["entry"]
    sl        = s["sl"]
    tp1       = s["tp1"]
    tp2       = s["tp2"]
    tp3       = s["tp3"]
    atr       = s["atr"]
    cur_sl    = sl
    t1 = t2   = False
    n         = 0

    print("  [MONITOR] XAUUSD actif")

    while n < 192:
        time.sleep(600)
        n += 1
        p = get_price()
        if p is None:
            continue

        if direction == "BUY":
            if t1:
                ns = round(p - 1.5 * atr, 2)
                if ns > cur_sl:
                    cur_sl = ns

            if p <= cur_sl:
                send_telegram("\U0001F6D1 *STOP LOSS - XAUUSD*\n`" + str(round(p,2)) + "`\nFerme sur MT5 maintenant.\nPerte : -" + str(s["perte"]) + "\u20ac")
                break
            if not t1 and p >= tp1:
                t1 = True
                cur_sl = entry
                send_telegram("\n".join([
                    "\U0001F514\U0001F514 *BREAK EVEN - XAUUSD* \U0001F514\U0001F514",
                    "",
                    "TP1 touche : `" + str(round(p,2)) + "`",
                    "",
                    "*DEPLACE SL A `" + str(entry) + "` MAINTENANT*",
                    "Ferme 33% de ta position",
                    "",
                    "Laisse courir \u2192 TP2 : `" + str(tp2) + "`"
                ]))
            elif t1 and not t2 and p >= tp2:
                t2 = True
                cur_sl = tp1
                send_telegram("\n".join([
                    "\u2705 *TP2 ATTEINT - XAUUSD*",
                    "Prix : `" + str(round(p,2)) + "`",
                    "",
                    "Ferme 33% de ta position",
                    "*Deplace SL a `" + str(tp1) + "`*",
                    "",
                    "Laisse courir \u2192 TP3 : `" + str(tp3) + "`"
                ]))
            elif t2 and p >= tp3:
                send_telegram("\U0001F3C6 *TP3 ATTEINT - XAUUSD*\nPrix : `" + str(round(p,2)) + "`\n\nFerme les 34% restants.\n\u2705 Trade termine - excellent !")
                break

        else:
            if t1:
                ns = round(p + 1.5 * atr, 2)
                if ns < cur_sl:
                    cur_sl = ns

            if p >= cur_sl:
                send_telegram("\U0001F6D1 *STOP LOSS - XAUUSD*\n`" + str(round(p,2)) + "`\nFerme sur MT5 maintenant.\nPerte : -" + str(s["perte"]) + "\u20ac")
                break
            if not t1 and p <= tp1:
                t1 = True
                cur_sl = entry
                send_telegram("\n".join([
                    "\U0001F514\U0001F514 *BREAK EVEN - XAUUSD* \U0001F514\U0001F514",
                    "",
                    "TP1 touche : `" + str(round(p,2)) + "`",
                    "",
                    "*DEPLACE SL A `" + str(entry) + "` MAINTENANT*",
                    "Ferme 33% de ta position",
                    "",
                    "Laisse courir \u2192 TP2 : `" + str(tp2) + "`"
                ]))
            elif t1 and not t2 and p <= tp2:
                t2 = True
                cur_sl = tp1
                send_telegram("\n".join([
                    "\u2705 *TP2 ATTEINT - XAUUSD*",
                    "Prix : `" + str(round(p,2)) + "`",
                    "",
                    "Ferme 33% de ta position",
                    "*Deplace SL a `" + str(tp1) + "`*",
                    "",
                    "Laisse courir \u2192 TP3 : `" + str(tp3) + "`"
                ]))
            elif t2 and p <= tp3:
                send_telegram("\U0001F3C6 *TP3 ATTEINT - XAUUSD*\nPrix : `" + str(round(p,2)) + "`\n\nFerme les 34% restants.\n\u2705 Trade termine - excellent !")
                break

    print("  [MONITOR] XAUUSD termine")


def main():
    print("=" * 50)
    print("  GHOST HUNTER — GOLD ONLY")
    print("  Capital 300EUR | Risque 3EUR/trade")
    print("=" * 50)

    send_telegram("\n".join([
        "\U0001F947 *GHOST HUNTER GOLD DEMARRE*",
        "",
        "Courtier : Vantage Markets - MT5",
        "Marche : XAUUSD uniquement",
        "Capital : 300\u20ac | Risque : 3\u20ac/trade (1%)",
        "",
        "Sessions actives :",
        "\U0001F1EC\U0001F1E7 London : 7h-16h UTC",
        "\U0001F525 Overlap : 13h-16h UTC (meilleure)",
        "\U0001F1FA\U0001F1F8 New York : 13h-21h UTC",
        "",
        "Strategie Trend Following 3 TF :",
        "D1 : Tendance de fond (EMA200)",
        "H4 : Confirmation (EMA50 + RSI)",
        "H1 : Entree precise (Pullback EMA50 + MACD)",
        "SL : Swing + 1.5x ATR minimum",
        "TP : 1.5x / 3x / 5x ATR",
        "",
        "_Scan toutes les 5 minutes pendant les sessions_"
    ]))

    while True:
        now = datetime.now()
        utc_h = datetime.now(timezone.utc).hour

        if not is_session_active():
            print("[" + now.strftime("%H:%M:%S") + "] Hors session (UTC " + str(utc_h) + "h) — en attente...")
            time.sleep(SCAN_INTERVAL)
            continue

        print("\n[" + now.strftime("%H:%M:%S") + "] Scan | " + get_session_name())

        try:
            sid = "XAUUSD_" + now.strftime("%Y%m%d%H")
            if sid not in sent_ids:
                r = analyze()
                if r is not None:
                    print("  => SIGNAL " + r["direction"] + " XAUUSD")
                    send_telegram(alert_msg(r))
                    sent_ids.add(sid)
                    threading.Thread(target=monitor, args=(r,), daemon=True).start()
                else:
                    print("  Aucun signal")
        except Exception as e:
            print("  ERR: " + str(e))

        # Nettoyage
        today = now.strftime("%Y%m%d")
        old = [k for k in list(sent_ids) if today not in k]
        for k in old:
            sent_ids.discard(k)

        time.sleep(SCAN_INTERVAL)


if __name__ == "__main__":
    main()
