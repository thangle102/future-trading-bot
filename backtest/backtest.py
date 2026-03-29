# %%
# =============================================================================
# FUTURES PERPETUAL BACKTEST  —  v2  (+bankruptcy gate patch)
# =============================================================================
import os, sys
import pandas as pd
import numpy as np
from binance.client import Client
from datetime import timedelta, datetime, timezone
import warnings
import plotly.graph_objects as go
from plotly.subplots import make_subplots
warnings.filterwarnings("ignore")

try:
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
except NameError:
    SCRIPT_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))
if not SCRIPT_DIR or SCRIPT_DIR == os.sep:
    SCRIPT_DIR = os.getcwd()
print("Output dir:", SCRIPT_DIR)
for sub in ("ohlcv", "equity", "trades"):
    os.makedirs(os.path.join(SCRIPT_DIR, sub), exist_ok=True)

# %%
# =============================================================================
# SIGNAL PARAMETERS  —  SC_Lev5_Stop30  (grid-search winner)
# =============================================================================
btc_ema_short_seed        = 
btc_ema_long_seed         = 
lookback_mom_seed         = 
vol_lookback_seed         = 
recent_high_lookback_seed = 
cooldown_days_seed        = 

btc_ema_short        = btc_ema_short_seed        
btc_ema_long         = btc_ema_long_seed         
lookback_mom         = lookback_mom_seed         
vol_lookback         = vol_lookback_seed         
recent_high_lookback = recent_high_lookback_seed 
cooldown_days        = cooldown_days_seed      



TAKER_FEE             = 0.0005
MAKER_FEE             = 0.0002
FALLBACK_FUNDING_RATE_8H = 0.0001
FUNDING_PERIODS_PER_DAY  = 3
LIQUIDATION_BUFFER    = 0.002
LIQUIDATION_FEE_RATE  = 0.000125
EXPOSURE_BULL         = 
EXPOSURE_BEAR         = 
DEFAULT_LEVERAGE      = 
TOP_N_ACTIVE          = 
MIN_HOLD_DAYS         = 
REBAL_DAYS            = 
EVICTION_GAP          = 
REDUCE_THRESHOLD      = 
MIN_SCORE_THRESHOLD   =
MIN_SCORE_SECOND      = 
CONFIRM_LOOKBACK      = 
MAX_DD_FREEZE_BTC     =
MAX_DD_FREEZE_COIN    =

# Risk controls
STOP_LOSS_PCT         = 
PORTFOLIO_STOP_PCT    = 
RESUME_AFTER_DAYS     = 
RESUME_MAX_DAYS       = 

# Enhanced short signal (runs independently alongside longs, no regime switch)
# Fires when ALL 3: high funding rate + above Bollinger upper band + BTC weakening.
# Validated: -3% to -6% avg return next 7d when all 3 fire simultaneously.
ALLOW_ENHANCED_SHORT  = 
SHORT_FUND_THRESH     = 
SHORT_BB_PERIOD       = 
SHORT_BB_MULT         = 
SHORT_BTC_DD_THRESH   = 
SHORT_BTC_EMA_THRESH  = 
SHORT_EXP             = 
SHORT_MAX_N           = 
SHORT_MIN_HOLD        = 
SHORT_STOP_LOSS_PCT   =

warmup_days = max(btc_ema_short, btc_ema_long, vol_lookback, lookback_mom,
                  recent_high_lookback, cooldown_days, CONFIRM_LOOKBACK)
print("Warm-up window:", warmup_days, "days")

TOTAL_CAPITAL = 1000
CANDIDATE_UNIVERSE = [
    "BTCUSDT", 
    "ETHUSDT",  
    "XRPUSDT",
    "SOLUSDT", 
    "ADAUSDT",  
    "DOGEUSDT", 
    "HBARUSDT",
    "TRXUSDT", 
    "LINKUSDT", 
    "XLMUSDT",
    "VIRTUALUSDT", 
    "SUIUSDT", 
    "HUMAUSDT",
    "PEPEUSDT",
]

today          = datetime.now(timezone.utc).date()
start_trade_dt = datetime.strptime("2022-01-01", "%Y-%m-%d").date()
end_trade_dt = datetime.strptime("2024-01-01", "%Y-%m-%d").date()
START_DATE     = (start_trade_dt + timedelta(days=-warmup_days)).strftime("%Y-%m-%d")
END_DATE       = today.strftime("%Y-%m-%d")
# END_DATE       = end_trade_dt.strftime("%Y-%m-%d")
print(START_DATE, "->", END_DATE)

FUTURES_LISTING_DT  = {}
COIN_LEVERAGE_TIERS = {}
_FALLBACK_TIERS = [(50_000, 20, 0.010), (1_000_000, 10, 0.025), (1e15, 5, 0.050)]

_FUTURES_SYMBOL_MAP = {
    "PEPEUSDT": "1000PEPEUSDT",
    "SHIBUSDT": "1000SHIBUSDT",
}

_KNOWN_LISTING_DATES = {
    "BTCUSDT":     "2019-09-13",
    "ETHUSDT":     "2019-11-27",
    "XRPUSDT":     "2020-01-06",
    "SOLUSDT":     "2021-09-29",
    "ADAUSDT":     "2020-01-31",
    "DOGEUSDT":    "2021-05-07",
    "HBARUSDT":    "2023-07-11",
    "TRXUSDT":     "2020-05-14",
    "LINKUSDT":    "2020-01-06",
    "XLMUSDT":     "2020-01-31",
    "VIRTUALUSDT": "2025-01-15",
    "SUIUSDT":     "2023-05-05",
    "HUMAUSDT":    "2025-03-10",
    "PEPEUSDT":    "2023-05-05",
}

def fetch_futures_specs(coins, client):
    global FUTURES_LISTING_DT, COIN_LEVERAGE_TIERS
    print("  Fetching futures exchange info (listing dates)...")
    try:
        info    = client.futures_exchange_info()
        sym_map = {s["symbol"]: s for s in info.get("symbols", [])}
        for coin in coins:
            futures_sym = _FUTURES_SYMBOL_MAP.get(coin, coin)
            meta = sym_map.get(futures_sym) or sym_map.get(coin)
            if meta and "onboardDate" in meta:
                FUTURES_LISTING_DT[coin] = pd.Timestamp(meta["onboardDate"], unit="ms")
            elif meta and "deliveryDate" not in meta:
                FUTURES_LISTING_DT[coin] = pd.Timestamp("2018-01-01")
            elif coin in _KNOWN_LISTING_DATES:
                FUTURES_LISTING_DT[coin] = pd.Timestamp(_KNOWN_LISTING_DATES[coin])
                print(f"    {coin}: not in exchange info -> using known listing date {_KNOWN_LISTING_DATES[coin]}")
            else:
                FUTURES_LISTING_DT[coin] = pd.Timestamp("2099-01-01")
                print(f"    {coin}: NOT found in futures exchange info -- will be skipped")
    except Exception as e:
        print(f"  futures_exchange_info failed: {e}")
        for coin in coins:
            if coin not in FUTURES_LISTING_DT:
                date = _KNOWN_LISTING_DATES.get(coin, "2018-01-01")
                FUTURES_LISTING_DT[coin] = pd.Timestamp(date)

    print("  Fetching leverage brackets...")
    try:
        raw_brackets = client.futures_leverage_bracket()
        bracket_map  = {item["symbol"]: item["brackets"] for item in raw_brackets}
        for coin in coins:
            brackets = bracket_map.get(coin)
            if not brackets:
                COIN_LEVERAGE_TIERS[coin] = _FALLBACK_TIERS
                continue
            brackets = sorted(brackets, key=lambda b: b["notionalFloor"])
            tiers = []
            for b in brackets:
                max_notl = float(b["notionalCap"])
                max_lev  = int(b["initialLeverage"])
                mm_rate  = float(b["maintMarginRatio"])
                tiers.append((max_notl, max_lev, mm_rate))
            if tiers and tiers[-1][0] == 0:
                tiers[-1] = (1e15, tiers[-1][1], tiers[-1][2])
            COIN_LEVERAGE_TIERS[coin] = tiers
    except Exception as e:
        print(f"  futures_leverage_bracket failed: {e}")
        for coin in coins:
            if coin not in COIN_LEVERAGE_TIERS:
                COIN_LEVERAGE_TIERS[coin] = _FALLBACK_TIERS

def get_coin_leverage_mm(coin, notional):
    tiers = COIN_LEVERAGE_TIERS.get(coin, _FALLBACK_TIERS)
    for max_notl, max_lev, mm_rate in tiers:
        if notional <= max_notl:
            return max_lev, mm_rate
    _, max_lev, mm_rate = tiers[-1]
    return max_lev, mm_rate

def get_effective_leverage(coin, notional, user_lev):
    exch_max, mm_rate = get_coin_leverage_mm(coin, notional)
    return min(exch_max, user_lev), mm_rate

# %%
def fetch_all_data(coins, start_date, end_date, client=None):
    if client is None:
        client = Client()
    all_data = {}
    for coin in coins:
        try:
            klines = client.get_historical_klines(
                coin, Client.KLINE_INTERVAL_1DAY,
                start_str=start_date, end_str=end_date)
            if not klines:
                print(f"  Skipping {coin} - no OHLCV data")
                continue
            df = pd.DataFrame(klines, columns=[
                "Open time","Open","High","Low","Close","Volume",
                "Close time","Quote asset volume","Number of trades",
                "Taker buy base asset volume","Taker buy quote asset volume","Ignore"
            ])[["Open time","Open","High","Low","Close","Volume"]]
            df.columns = ["date","open","high","low","close","volume"]
            df["date"] = pd.to_datetime(df["date"], unit="ms")
            df[["open","high","low","close","volume"]] = df[["open","high","low","close","volume"]].astype(float)
            all_data[coin] = df
            print(f"  {coin}: {len(df)} days")
        except Exception as e:
            print(f"  Failed {coin}: {e}")
    return all_data

def fetch_funding_rates(coins, start_date, end_date, client=None):
    if client is None:
        client = Client()
    funding = {}
    start_ms = int(pd.Timestamp(start_date).timestamp() * 1000)
    end_ms   = int(pd.Timestamp(end_date).timestamp() * 1000)
    for coin in coins:
        try:
            records, limit, curr_ms = [], 1000, start_ms
            while curr_ms < end_ms:
                data = client.futures_funding_rate(symbol=coin, startTime=curr_ms, endTime=end_ms, limit=limit)
                if not data:
                    break
                records.extend(data)
                curr_ms = data[-1]["fundingTime"] + 1
                if len(data) < limit:
                    break
            if records:
                df_f = pd.DataFrame(records)
                df_f["date"] = pd.to_datetime(df_f["fundingTime"], unit="ms").dt.normalize()
                df_f["fundingRate"] = df_f["fundingRate"].astype(float)
                funding[coin] = df_f.groupby("date")["fundingRate"].mean()
                print(f"  Funding {coin}: {len(funding[coin])} days fetched")
            else:
                funding[coin] = None
        except Exception as e:
            print(f"  Funding fetch failed for {coin}: {e} - using fallback")
            funding[coin] = None
    return funding

def get_daily_topN(all_data, top_n=len(CANDIDATE_UNIVERSE)):
    all_dates = sorted({d for df in all_data.values() for d in df["date"]})
    topN_dict = {}
    for d in all_dates:
        dt = pd.to_datetime(d)
        caps = {}
        for c, df in all_data.items():
            prev = df.loc[df["date"] < dt, "close"]
            if len(prev):
                caps[c] = float(prev.iloc[-1])
        topN_dict[dt] = sorted(caps, key=caps.get, reverse=True)[:top_n]
    return all_dates, topN_dict


def compute_signal_score(df):
    """
    Proprietary signal logic.
    Combines momentum and volatility
    """
    return score

def get_enhanced_short_candidates(futures_available, all_data):
    """
    Proprietary short signal logic.
    Combines multiple market conditions.
    """
    return enhanced_shorts


# %%
def backtest_futures(all_data, daily_date, topN_dict, funding_rates,
                     total_capital        = TOTAL_CAPITAL,
                     default_leverage     = DEFAULT_LEVERAGE,
                     taker_fee            = TAKER_FEE,
                     liquidation_fee_rate = LIQUIDATION_FEE_RATE,
                     fallback_funding_8h  = FALLBACK_FUNDING_RATE_8H,
                     funding_periods_day  = FUNDING_PERIODS_PER_DAY,
                     liquidation_buffer   = LIQUIDATION_BUFFER,
                     allow_short          = True,
                     allow_enhanced_short = ALLOW_ENHANCED_SHORT,
                     short_fund_thresh    = SHORT_FUND_THRESH,
                     short_bb_period      = SHORT_BB_PERIOD,
                     short_bb_mult        = SHORT_BB_MULT,
                     short_btc_dd_thresh  = SHORT_BTC_DD_THRESH,
                     short_btc_ema_thresh = SHORT_BTC_EMA_THRESH,
                     short_exp            = SHORT_EXP,
                     short_max_n          = SHORT_MAX_N,
                     short_min_hold       = SHORT_MIN_HOLD,
                     short_stop_loss_pct  = SHORT_STOP_LOSS_PCT,
                     btc_symbol           = "BTCUSDT",
                     btc_ema_short        = btc_ema_short,
                     btc_ema_long         = btc_ema_long,
                     lookback_mom         = lookback_mom,
                     vol_lookback         = vol_lookback,
                     exposure_bull        = EXPOSURE_BULL,
                     exposure_bear        = EXPOSURE_BEAR,
                     top_n_active         = TOP_N_ACTIVE,
                     min_hold_days        = MIN_HOLD_DAYS,
                     rebal_days           = REBAL_DAYS,
                     eviction_gap         = EVICTION_GAP,
                     reduce_threshold     = REDUCE_THRESHOLD,
                     min_score_threshold  = MIN_SCORE_THRESHOLD,
                     min_score_second     = MIN_SCORE_SECOND,
                     confirm_lookback     = CONFIRM_LOOKBACK,
                     stop_loss_pct        = STOP_LOSS_PCT,
                     portfolio_stop_pct   = PORTFOLIO_STOP_PCT,
                     resume_after_days    = RESUME_AFTER_DAYS,
                     resume_max_days      = RESUME_MAX_DAYS,
                     blend_equal_weight   = 0,
                     min_trade            = 5,
                     max_dd_freeze_btc    = MAX_DD_FREEZE_BTC,
                     max_dd_freeze_coin   = MAX_DD_FREEZE_COIN,
                     recent_high_lookback = recent_high_lookback,
                     warmup_days          = warmup_days,
                     tol                  = 0.001,
                     adjust_param         = False,
                     detailed             = True):

    wallet_balance     = float(total_capital)
    positions          = {}
    equity_history     = []
    trades             = []
    is_bankrupt        = False
    last_rebalance_dt  = None

    equity_peak        = float(total_capital)
    stopped_on         = None
    resume_ready       = False  # smart re-entry gate

    btc_df = all_data[btc_symbol].copy().sort_values("date").reset_index(drop=True)
    btc_df["EMA_short"] = btc_df["close"].ewm(span=btc_ema_short, adjust=False).mean()
    btc_df["EMA_long"]  = btc_df["close"].ewm(span=btc_ema_long,  adjust=False).mean()
    btc_df["EMA_50"]    = btc_df["close"].ewm(span=50,            adjust=False).mean()
    btc_df["EMA_5"]     = btc_df["close"].ewm(span=5,             adjust=False).mean()

    trade_start = daily_date[0] + pd.Timedelta(days=warmup_days)

    def mark_prices(dt):
        return {c: float(df.loc[df["date"] < dt, "close"].iloc[-1])
                for c, df in all_data.items() if len(df.loc[df["date"] < dt]) > 0}

    def unrealised_pnl(px):
        return sum((px.get(c, p["entry_px"]) - p["entry_px"]) * p["qty"]
                   * (1 if p["side"] == "LONG" else -1)
                   for c, p in positions.items())

    def total_maint_margin(px):
        total = 0.0
        for c, p in positions.items():
            p_now = px.get(c, p["entry_px"])
            notl  = p_now * p["qty"]
            _, mm_rate = get_coin_leverage_mm(c, notl)
            total += notl * mm_rate
        return total

    def get_funding_rate(coin, dt):
        series = funding_rates.get(coin)
        if series is not None:
            dt_norm = dt.normalize() if hasattr(dt, "normalize") else pd.Timestamp(dt).normalize()
            if dt_norm in series.index:
                return float(series.loc[dt_norm])
        return fallback_funding_8h

    def do_close(coin, px_mark, reason, dt, qty_close=None, fee_rate=None):
        nonlocal wallet_balance
        pos = positions.get(coin)
        if pos is None:
            return 0.0
        if fee_rate is None:
            fee_rate = taker_fee
        exec_px    = px_mark * (1 - tol if pos["side"] == "LONG" else 1 + tol)
        qty        = min(qty_close or pos["qty"], pos["qty"])
        frac       = qty / pos["qty"]
        notl       = qty * exec_px
        fee        = notl * fee_rate
        rpnl       = (exec_px - pos["entry_px"]) * qty * (1 if pos["side"] == "LONG" else -1)
        rel_margin = pos["margin"] * frac
        wallet_balance += rel_margin + rpnl - fee
        if wallet_balance < 0:
            wallet_balance = 0.0
        trades.append({"date": dt, "coin": coin,
                       "type": f'CLOSE_{pos["side"]}_{reason}',
                       "side": pos["side"], "price": exec_px,
                       "qty": qty, "notional": notl,
                       "fee": fee, "realised_pnl": rpnl,
                       "leverage": pos["lev"],
                       "wallet_balance": wallet_balance})
        if frac >= 0.9999:
            del positions[coin]
        else:
            pos["qty"]    -= qty
            pos["margin"] -= rel_margin
        return rpnl

    def do_open(coin, side, px, target_notl, dt, user_lev):
        nonlocal wallet_balance
        if target_notl < min_trade:
            return
        _, mm_rate = get_coin_leverage_mm(coin, target_notl)

        # lev = user_lev
        lev, mm_rate = get_effective_leverage(coin, target_notl, user_lev)
        
        margin_spend = target_notl / lev
        if margin_spend < min_trade:
            return
        exec_px = px * (1 + tol if side == "LONG" else 1 - tol)
        qty     = target_notl / exec_px
        fee     = target_notl * taker_fee
        cost    = margin_spend + fee
        if cost > wallet_balance:
            scale        = (wallet_balance / cost) * 0.999
            target_notl *= scale
            qty         *= scale
            margin_spend = target_notl / lev
            fee          = target_notl * taker_fee
            cost         = margin_spend + fee
        if margin_spend < min_trade:
            return
        wallet_balance -= cost
        if coin in positions and positions[coin]["side"] == side:
            p = positions[coin]
            tot_qty       = p["qty"] + qty
            p["entry_px"] = (p["entry_px"] * p["qty"] + exec_px * qty) / tot_qty
            p["qty"]      = tot_qty
            p["margin"]  += margin_spend
            p["lev"]      = lev
            p["mm_rate"]  = max(p["mm_rate"], mm_rate)
        else:
            positions[coin] = {"side": side, "qty": qty, "entry_px": exec_px,
                               "margin": margin_spend, "lev": lev, "mm_rate": mm_rate,
                               "entry_dt": dt}
        trades.append({"date": dt, "coin": coin, "type": f"OPEN_{side}",
                       "side": side, "price": exec_px, "qty": qty,
                       "notional": target_notl, "fee": fee, "realised_pnl": 0.0,
                       "leverage": lev, "wallet_balance": wallet_balance})

    for current_date in daily_date:
        dt = pd.to_datetime(current_date)
        px = mark_prices(dt)

        if adjust_param:
            if dt.year % 4 == 2:
                _lm, _vl, _rhl = 7, 60, 28
            else:
                _lm  = lookback_mom_seed 
                _vl  = vol_lookback_seed 
                _rhl = recent_high_lookback_seed 
        else:
            _lm, _vl, _rhl = lookback_mom, vol_lookback, recent_high_lookback
        _wu = max(btc_ema_short, btc_ema_long, _vl, _lm, _rhl, cooldown_days)

        # WARMUP
        if dt < trade_start:
            upnl = unrealised_pnl(px)
            equity_history.append({
                "date": dt, "wallet_balance": wallet_balance,
                "unrealised_pnl": upnl, "equity": wallet_balance + upnl,
                "note": "WARMUP", "regime": "WARMUP",
                "daily_funding": 0.0, "num_positions": 0,
                "margin_ratio": 0.0, "margin_used": 0.0,
                "available_margin": wallet_balance + upnl,
                "buy_frozen": False, "btc_drawdown": 0.0,
            })
            continue

        # BANKRUPTCY GATE
        if is_bankrupt:
            equity_history.append({
                "date": dt, "wallet_balance": 0.0,
                "unrealised_pnl": 0.0, "equity": 0.0,
                "note": "BANKRUPT", "regime": "BANKRUPT",
                "daily_funding": 0.0, "num_positions": 0,
                "margin_ratio": 0.0, "margin_used": 0.0,
                "available_margin": 0.0,
                "buy_frozen": True, "btc_drawdown": 0.0,
            })
            continue

        # PRE-FUNDING LIQUIDATION CHECK
        upnl_pre = unrealised_pnl(px)
        mm_pre   = total_maint_margin(px)
        if positions and (wallet_balance + upnl_pre) <= mm_pre * (1 + liquidation_buffer):
            print(f"WARNING: PRE-FUNDING LIQ {dt.date()}")
            liq_fee = taker_fee + liquidation_fee_rate
            for coin in list(positions):
                do_close(coin, px.get(coin, positions[coin]["entry_px"]), "LIQUIDATION", dt, fee_rate=liq_fee)
            wallet_balance = max(0.0, wallet_balance)

        # FUNDING SETTLEMENT
        daily_funding = 0.0
        for coin, pos in list(positions.items()):
            p_now   = px.get(coin, pos["entry_px"])
            payment = p_now * pos["qty"] * get_funding_rate(coin, dt) * funding_periods_day
            if pos["side"] == "LONG":
                wallet_balance -= payment;  daily_funding -= payment
            else:
                wallet_balance += payment;  daily_funding += payment
        wallet_balance = max(0.0, wallet_balance)

        # POST-FUNDING LIQUIDATION CHECK
        upnl   = unrealised_pnl(px)
        mm_sum = total_maint_margin(px)
        if positions and (wallet_balance + upnl) <= mm_sum * (1 + liquidation_buffer):
            print(f"WARNING: POST-FUNDING LIQ {dt.date()}")
            liq_fee = taker_fee + liquidation_fee_rate
            for coin in list(positions):
                do_close(coin, px.get(coin, positions[coin]["entry_px"]), "LIQUIDATION", dt, fee_rate=liq_fee)
            wallet_balance = max(0.0, wallet_balance)

        # PER-POSITION STOP LOSS
        if stop_loss_pct > 0:
            for coin in list(positions):
                pos   = positions[coin]
                p_now = px.get(coin, pos["entry_px"])
                if pos["side"] == "LONG":
                    loss      = (pos["entry_px"] - p_now) / pos["entry_px"]
                    threshold = stop_loss_pct
                else:
                    loss      = (p_now - pos["entry_px"]) / pos["entry_px"]
                    threshold = short_stop_loss_pct
                if loss > threshold:
                    do_close(coin, p_now, "STOP_LOSS", dt)
            wallet_balance = max(0.0, wallet_balance)

        # PORTFOLIO TRAILING STOP
        upnl  = unrealised_pnl(px)
        equity = max(0.0, wallet_balance + upnl)
        if equity > equity_peak:
            equity_peak = equity
        if (equity_peak > float(total_capital) and
                equity < equity_peak * (1.0 - portfolio_stop_pct)):
            if positions:
                print(f"PORTFOLIO STOP {dt.date()} | eq={equity:.0f} peak={equity_peak:.0f} "
                      f"dd={1-equity/equity_peak:.1%}")
                for coin in list(positions):
                    do_close(coin, px.get(coin, positions[coin]["entry_px"]), "PORTFOLIO_STOP", dt)
                wallet_balance = max(0.0, wallet_balance)
                equity_peak   = wallet_balance
                stopped_on    = dt
                resume_ready  = False

        # SMART COOLDOWN
        # Minimum RESUME_AFTER_DAYS flat after stop, then wait for BTC
        # EMA5 > EMA10 (momentum turning up) AND BTC within 10% of its 7d high.
        # Hard cap RESUME_MAX_DAYS: re-enter regardless to avoid missing bull runs.
        if stopped_on is not None and not resume_ready:
            days_out    = (dt - stopped_on).days
            hard_cap    = days_out >= resume_max_days
            min_done    = days_out >= resume_after_days
            btc_recent  = btc_df[btc_df["date"] < dt].tail(10)
            ema5_now    = float(btc_recent["EMA_5"].iloc[-1])     if len(btc_recent) else 0
            ema10_now   = float(btc_recent["EMA_short"].iloc[-1]) if len(btc_recent) else 0
            ema_cross   = ema5_now > ema10_now
            btc_closes  = btc_df.loc[btc_df["date"] < dt, "close"]
            btc_px_now  = float(btc_closes.iloc[-1]) if len(btc_closes) else 0
            bh7         = btc_closes.tail(7)
            not_falling = len(bh7) > 0 and (1 - btc_px_now / bh7.max()) < 0.10
            if hard_cap or (min_done and ema_cross and not_falling):
                resume_ready = True
        if stopped_on is not None and not resume_ready:
            equity = max(0.0, wallet_balance + unrealised_pnl(px))
            equity_history.append({
                "date": dt, "wallet_balance": wallet_balance,
                "unrealised_pnl": 0.0, "equity": equity,
                "note": "COOLDOWN", "regime": "COOLDOWN",
                "daily_funding": daily_funding, "num_positions": 0,
                "margin_ratio": 0.0, "margin_used": 0.0,
                "available_margin": equity, "buy_frozen": True, "btc_drawdown": 0.0,
                "equity_peak": equity_peak, "pct_from_peak": equity/equity_peak - 1,
            })
            continue

        # BTC REGIME
        btc_hist = btc_df[btc_df["date"] < dt].tail(btc_ema_long * 2)
        regime, btc_dd = "neutral", 0.0
        if len(btc_hist) >= btc_ema_long:
            ema_s     = btc_hist["EMA_short"].iloc[-1]
            ema_l     = btc_hist["EMA_long"].iloc[-1]
            regime    = ("bull" if (ema_s - ema_l) / (ema_l + 1e-8) > 0.002
                         else "bear" if (ema_s - ema_l) / (ema_l + 1e-8) < -0.002
                         else "neutral")

        btc_px_hist = btc_df.loc[btc_df["date"] < dt, "close"]
        if len(btc_px_hist):
            rh      = float(btc_px_hist.tail(_rhl).max())
            curr_b  = float(btc_px_hist.iloc[-1])
            btc_dd  = max(0.0, 1.0 - curr_b / rh) if rh > 0 else 0.0
        global_freeze = btc_dd > max_dd_freeze_btc

        # BTC macro weakening: used by enhanced short signal
        btc_macro_weak = False
        if allow_enhanced_short:
            btc_ema_hist = btc_df[btc_df["date"] < dt].tail(100)
            if len(btc_ema_hist) >= 50:
                ema20_val  = float(btc_ema_hist["EMA_long"].iloc[-1])
                ema50_val  = float(btc_ema_hist["EMA_50"].iloc[-1])
                ema_ratio  = (ema20_val - ema50_val) / (ema50_val + 1e-8)
                btc_macro_weak = (btc_dd > short_btc_dd_thresh and
                                  ema_ratio < short_btc_ema_thresh)

        # FUTURES AVAILABILITY
        futures_available = {
            c for c in CANDIDATE_UNIVERSE
            if FUTURES_LISTING_DT.get(c, pd.Timestamp("2099-01-01")) <= dt
        }

        # MOMENTUM SCORES
        candidates = [c for c in topN_dict.get(dt, []) if c in futures_available]
        scores = {}
        for coin in candidates:
            hist = all_data[coin][all_data[coin]["date"] < dt].tail(_wu).reset_index(drop=True)
            if len(hist) < _lm:
                scores[coin] = 0.0; continue
            mom = hist["close"].iloc[-1] / hist["close"].iloc[-_lm] - 1
            vol = hist["close"].pct_change().dropna().tail(_vl).std()
            scores[coin] = compute_signal_score(hist)

        sorted_cands = sorted(candidates, key=lambda c: scores.get(c, 0.0), reverse=True)
        # Apply per-slot minimum score threshold AND 30-day confirmation:
        # slot 0 (best coin) must meet min_score_threshold
        # slot 1 (second coin) must meet min_score_second
        # BOTH slots: coin must also be positive over the past confirm_lookback days
        # This prevents entering on 1-week spikes within a broader downtrend.
        active_cands = []
        for rank, coin in enumerate(sorted_cands[:top_n_active]):
            thresh = min_score_second if rank > 0 else min_score_threshold
            if scores.get(coin, 0.0) < thresh:
                continue
            # 30-day confirmation: must be positive over the longer window
            if confirm_lookback > 0:
                hist_c = all_data[coin][all_data[coin]["date"] < dt].tail(confirm_lookback + 1)
                if len(hist_c) >= confirm_lookback:
                    mom_long = hist_c["close"].iloc[-1] / hist_c["close"].iloc[0] - 1
                    if mom_long <= 0.0:
                        continue  # coin is negative over 30d — skip
            active_cands.append(coin)
        if not active_cands and regime == "bear" and allow_short:
            active_cands = sorted_cands[:top_n_active]

        # ENHANCED SHORT CANDIDATES
        # Independent of long regime — fires alongside longs
        enhanced_shorts = get_enhanced_short_candidates(futures_available, all_data)

        raw = np.array([scores.get(c, 0.0) for c in active_cands], dtype=float)
        if raw.sum() <= 1e-12:
            weights = np.ones(len(active_cands)) / max(len(active_cands), 1)
        else:
            sig_w   = raw / raw.sum()
            eq_w    = np.ones(len(active_cands)) / max(len(active_cands), 1)
            weights = blend_equal_weight * eq_w + (1 - blend_equal_weight) * sig_w
            weights /= weights.sum() + 1e-12

        # EQUITY & TARGETS
        upnl   = unrealised_pnl(px)
        equity = wallet_balance + upnl
        m_used = sum(p["margin"] for p in positions.values())

        if regime == "bear" and allow_short:
            exposure_now = exposure_bear
        elif regime == "bull":
            exposure_now = exposure_bull
        else:
            exposure_now = exposure_bull * 0.6

        tgt_notional = {c: exposure_now * equity * w
                        for c, w in zip(active_cands, weights)}

        # CLOSE STALE / REGIME-FLIP
        days_since_rebal = (dt - last_rebalance_dt).days if last_rebalance_dt else 999
        time_rebal       = days_since_rebal >= rebal_days

        held_in_active   = [c for c in active_cands if c in positions]
        new_in_active    = [c for c in active_cands if c not in positions]
        eviction_trigger = False
        if held_in_active and new_in_active:
            worst_held_score = min(scores.get(c, 0) for c in held_in_active)
            best_new_score   = max(scores.get(c, 0) for c in new_in_active)
            eviction_trigger = best_new_score > worst_held_score * (1 + EVICTION_GAP)
        elif new_in_active and not positions:
            eviction_trigger = True

        rebal_allowed    = time_rebal or eviction_trigger

        for coin in list(positions):
            pos       = positions[coin]
            p_now     = px.get(coin, pos["entry_px"])
            days_held = (dt - pos.get("entry_dt", dt)).days

            if pos["side"] == "SHORT":
                # Enhanced short: cover when macro flips or signal disappears
                if allow_enhanced_short:
                    if not btc_macro_weak and days_held >= short_min_hold:
                        do_close(coin, p_now, "SHORT_COVER_MACRO", dt); continue
                    if coin not in enhanced_shorts and days_held >= short_min_hold:
                        do_close(coin, p_now, "SHORT_COVER_SIGNAL", dt); continue
                    continue
                # Regime-based short: flip when regime changes
                if regime != "bear":
                    do_close(coin, p_now, "REGIME_FLIP", dt)
                continue

            # LONG cleanup
            if regime == "bear" and allow_short:
                do_close(coin, p_now, "REGIME_FLIP", dt); continue
            if coin not in active_cands:
                if days_held >= min_hold_days:
                    do_close(coin, p_now, "REBALANCE", dt)
                continue
            if rebal_allowed:
                cur_notl = p_now * pos["qty"]
                delta    = tgt_notional.get(coin, 0.0) - cur_notl
                if delta < -(min_trade * pos["lev"]):
                    # Only trim if notional exceeds target by more than REDUCE_THRESHOLD.
                    # e.g. threshold=1.0 → only trim if current is >2x the target.
                    # Lets winners run through strong trends instead of selling early.
                    tgt = tgt_notional.get(coin, 0.0)
                    excess = (-delta) / (tgt + 1e-8)
                    if tgt > 0 and excess > reduce_threshold:
                        qty_sell = min(-delta / p_now, pos["qty"])
                        if (-delta / pos["lev"]) > min_trade and qty_sell * p_now > min_trade:
                            do_close(coin, p_now, "REDUCE", dt, qty_close=qty_sell)

        # BUY ORDERS
        buy_orders = []
        if rebal_allowed:
            for coin, w in zip(active_cands, weights):
                p_now = px.get(coin)
                if p_now is None: continue
                side = "LONG"
                if regime == "bear" and allow_short:
                    side = "SHORT"
                if side == "LONG" and global_freeze:
                    continue
                if side == "LONG":
                    c_hist = all_data[coin].loc[all_data[coin]["date"] < dt, "close"]
                    if len(c_hist):
                        rh_c = float(c_hist.tail(_rhl).max())
                        if rh_c > 0 and (1.0 - p_now / rh_c) > max_dd_freeze_coin:
                            continue
                if coin not in futures_available:
                    continue
                tgt_notl   = tgt_notional[coin]
                cur_notl   = (positions[coin]["qty"] * p_now
                              if coin in positions and positions[coin]["side"] == side else 0.0)
                delta_notl = tgt_notl - cur_notl
                if delta_notl / default_leverage < min_trade:
                    continue
                if cur_notl > 0 and delta_notl < 0.05 * (wallet_balance + unrealised_pnl(px)):
                    continue
                buy_orders.append((coin, side, p_now, delta_notl, delta_notl / default_leverage))

        buy_orders.sort(key=lambda x: x[4], reverse=True)

        upnl   = unrealised_pnl(px)
        equity = wallet_balance + upnl
        m_used = sum(p["margin"] for p in positions.values())
        avail  = max(0.0, equity - m_used)

        any_opened = False
        for coin, side, p_now, delta_notl, margin_needed in buy_orders:
            if avail < min_trade: break
            actual_notl   = min(delta_notl, avail * default_leverage)
            actual_margin = actual_notl / default_leverage
            if actual_margin < min_trade: continue
            do_open(coin, side, p_now, actual_notl, dt, default_leverage)
            avail -= actual_margin + actual_notl * taker_fee
            any_opened = True

        if any_opened:
            last_rebalance_dt = dt

        # ── ENHANCED SHORT OPENS ──────────────────────────────────────────────
        # Shorts bypass the BTC crash freeze — crashes are the best time to short.
        if allow_enhanced_short and enhanced_shorts:
            upnl_s = unrealised_pnl(px)
            eq_s   = wallet_balance + upnl_s
            for coin in enhanced_shorts:
                if coin not in futures_available: continue
                if coin in positions and positions[coin]["side"] == "SHORT": continue
                p_now_s = px.get(coin)
                if p_now_s is None: continue
                tgt_notl      = short_exp * eq_s
                avail_s       = max(0.0, eq_s - sum(p["margin"] for p in positions.values()))
                if avail_s < min_trade: continue
                actual_notl   = min(tgt_notl, avail_s * default_leverage)
                actual_margin = actual_notl / default_leverage
                if actual_margin < min_trade: continue
                do_open(coin, "SHORT", p_now_s, actual_notl, dt, default_leverage)
                fund_pct = get_funding_rate(coin, dt) * funding_periods_day
                print(f"  📉 SHORT {coin} {dt.date()} | "
                      f"fund={fund_pct:.4%}/day  price={p_now_s:.4g}  notl={actual_notl:.0f}")

        # SNAPSHOT
        upnl           = unrealised_pnl(px)
        equity         = max(0.0, wallet_balance + upnl)
        wallet_balance = max(0.0, wallet_balance)
        m_used         = sum(p["margin"] for p in positions.values())
        mm_sum         = total_maint_margin(px)
        avail          = max(0.0, equity - m_used)
        m_ratio        = mm_sum / (equity + 1e-8)

        row = {"date": dt, "wallet_balance": wallet_balance,
               "unrealised_pnl": upnl, "equity": equity,
               "margin_used": m_used, "available_margin": avail,
               "maintenance_margin": mm_sum, "margin_ratio": m_ratio,
               "daily_funding": daily_funding, "regime": regime,
               "btc_drawdown": btc_dd, "buy_frozen": global_freeze,
               "num_positions": len(positions),
               "exposure_used": exposure_now,
               "btc_macro_weak": btc_macro_weak,
               "enhanced_shorts": ",".join(enhanced_shorts) if enhanced_shorts else "",
               "days_since_rebal": days_since_rebal,
               "equity_peak": equity_peak,
               "pct_from_peak": (equity / equity_peak - 1.0) if equity_peak > 0 else 0.0}
        if detailed:
            for c in CANDIDATE_UNIVERSE:
                if c in positions:
                    pos    = positions[c]
                    p_now  = px.get(c, pos["entry_px"])
                    upnl_c = (p_now - pos["entry_px"]) * pos["qty"] * (1 if pos["side"] == "LONG" else -1)
                    row[f"{c}_side"]    = pos["side"]
                    row[f"{c}_qty"]     = pos["qty"]
                    row[f"{c}_upnl"]    = upnl_c
                    row[f"{c}_notional"]= p_now * pos["qty"]
                    row[f"{c}_lev"]     = pos["lev"]
                else:
                    row[f"{c}_side"]    = "FLAT"
                    row[f"{c}_qty"]     = 0.0
                    row[f"{c}_upnl"]    = 0.0
                    row[f"{c}_notional"]= 0.0
                    row[f"{c}_lev"]     = 0.0
        equity_history.append(row)

        # BANKRUPTCY LATCH
        if equity <= 0:
            is_bankrupt    = True
            wallet_balance = 0.0
            positions.clear()
            print(f"BANKRUPT on {dt.date()}")

    print("Last date:", dt.date())
    return pd.DataFrame(equity_history), pd.DataFrame(trades)

# %%
def generate_hold_df(all_data, window_size=warmup_days):
    hold_df = pd.DataFrame({"date": sorted({d for df in all_data.values() for d in df["date"]})})
    for coin in CANDIDATE_UNIVERSE:
        if coin not in all_data:
            continue
        df = all_data[coin].sort_values("date").reset_index(drop=True)
        eq_list, shares = [], None
        for i, d in enumerate(hold_df["date"]):
            past  = df.loc[df["date"] <= d, "close"]
            price = past.iloc[-1] if len(past) else np.nan
            if shares is None and i >= window_size and not np.isnan(price):
                shares = TOTAL_CAPITAL / price
            eq_list.append(TOTAL_CAPITAL if (shares is None or np.isnan(price)) else shares * price)
        hold_df[coin + "_hold"] = eq_list
    hold_df["average_hold"] = hold_df.iloc[:, 1:].mean(axis=1)
    return hold_df

# %%
_client = Client()

print("\n-- Fetching futures specs --")
fetch_futures_specs(CANDIDATE_UNIVERSE, _client)

print("\n-- Fetching OHLCV --")
all_data = fetch_all_data(CANDIDATE_UNIVERSE, START_DATE, END_DATE, client=_client)

print("\n-- Fetching funding rates --")
funding_rates = fetch_funding_rates(CANDIDATE_UNIVERSE, START_DATE, END_DATE, client=_client)

print("\n-- Building date universe --")
daily_date, topN_dict = get_daily_topN(all_data)

print("\n-- Running backtest --")
portfolio_df, trades_df = backtest_futures(all_data, daily_date, topN_dict, funding_rates)

print("\n-- Building hold benchmark --")
hold_df = generate_hold_df(all_data)

def get_holdings_str(row):
    parts = [f"{c}({row.get(f'{c}_side','?')})"
             for c in CANDIDATE_UNIVERSE if row.get(f"{c}_qty", 0) > 0]
    return ", ".join(parts) if parts else "FLAT"

portfolio_df["holdings_str"] = portfolio_df.apply(get_holdings_str, axis=1)

portfolio_df.to_csv(os.path.join(SCRIPT_DIR, "portfolio_df_futures.csv"), index=False)
trades_df.to_csv(   os.path.join(SCRIPT_DIR, "trades_futures.csv"),       index=False)
print(f"CSVs saved to {SCRIPT_DIR}")

active = portfolio_df[~portfolio_df["regime"].isin(["WARMUP", "BANKRUPT", "COOLDOWN"])]
if len(active):
    eq_series = active["equity"]
    max_dd    = (1 - eq_series / eq_series.cummax()).max()
    total_ret = eq_series.iloc[-1] / TOTAL_CAPITAL - 1
    cum_fund  = active["daily_funding"].sum()
    n_liq     = trades_df["type"].str.contains("LIQUIDATION").sum() if len(trades_df) else 0
    print(f"\n{'─'*55}")
    print(f"  Final equity         : {eq_series.iloc[-1]:>10.2f} USDT")
    print(f"  Total return         : {total_ret:>10.2%}")
    print(f"  Max drawdown         : {max_dd:>10.2%}")
    print(f"  Cumulative funding   : {cum_fund:>10.2f} USDT")
    print(f"  Total trades         : {len(trades_df):>10}")
    print(f"  Liquidation events   : {n_liq:>10}")
    print(f"{'─'*55}")

# %%
warmup_rows   = portfolio_df[portfolio_df["regime"] == "WARMUP"]
trading_rows  = portfolio_df[~portfolio_df["regime"].isin(["WARMUP", "BANKRUPT", "COOLDOWN"])].copy()
bankrupt_rows = portfolio_df[portfolio_df["regime"].isin(["BANKRUPT", "COOLDOWN"])]

if len(warmup_rows):
    anchor = warmup_rows.iloc[[-1]].copy()
    anchor["equity"]            = float(TOTAL_CAPITAL)
    anchor["wallet_balance"]    = float(TOTAL_CAPITAL)
    anchor["unrealised_pnl"]    = 0.0
    anchor["margin_used"]       = 0.0
    anchor["available_margin"]  = float(TOTAL_CAPITAL)
    anchor["maintenance_margin"]= 0.0
    anchor["margin_ratio"]      = 0.0
    anchor["daily_funding"]     = 0.0
    anchor["holdings_str"]      = "FLAT"
    plot_df = pd.concat([anchor, trading_rows, bankrupt_rows], ignore_index=True)
    plot_df = plot_df.sort_values("date").reset_index(drop=True)
else:
    plot_df = pd.concat([trading_rows, bankrupt_rows], ignore_index=True).sort_values("date").reset_index(drop=True)

hold_plot = hold_df[hold_df["date"].isin(plot_df["date"])].reset_index(drop=True)
if len(hold_plot) != len(plot_df):
    hold_plot = hold_df[warmup_days - 1:].reset_index(drop=True)
    if len(hold_plot) != len(plot_df):
        hold_plot = hold_df[hold_df["date"].isin(plot_df["date"])].reset_index(drop=True)

fig = make_subplots(rows=3, cols=1, shared_xaxes=True,
    subplot_titles=["Equity Curve (USDT)",
                    "Margin Ratio  [red = liquidation threshold]",
                    "Daily Funding (USDT) - green=received / red=paid"],
    row_heights=[0.58, 0.21, 0.21], vertical_spacing=0.06)

fig.add_trace(go.Scatter(x=plot_df["date"], y=plot_df["equity"],
    name="Futures Strategy", mode="lines", line=dict(width=3, color="#00d4ff"),
    hovertemplate="Equity: %{y:.2f}<br>%{customdata}<extra></extra>",
    customdata=plot_df["holdings_str"]), row=1, col=1)

fig.add_trace(go.Scatter(x=plot_df["date"], y=plot_df["wallet_balance"],
    name="Wallet Balance (realised)", mode="lines",
    line=dict(width=1.5, color="#7fba00", dash="dot")), row=1, col=1)

for coin in CANDIDATE_UNIVERSE:
    col = coin + "_hold"
    if col in hold_plot.columns:
        fig.add_trace(go.Scatter(x=plot_df["date"], y=hold_plot[col].values,
            name=f"Hold {coin}", mode="lines", line=dict(dash="dash"), opacity=0.35,
            hovertemplate=f"{coin}: %{{y:.2f}}<extra></extra>"), row=1, col=1)

fig.add_trace(go.Scatter(x=plot_df["date"], y=hold_plot["average_hold"].values,
    name="Avg Hold (spot)", mode="lines",
    line=dict(width=2.5, color="white", dash="dash")), row=1, col=1)

fig.add_trace(go.Scatter(x=plot_df["date"], y=plot_df["margin_ratio"],
    name="Margin Ratio", mode="lines", line=dict(width=1.5, color="orange"),
    fill="tozeroy", fillcolor="rgba(255,165,0,0.12)"), row=2, col=1)

liq_line = 0.004 * (1 + LIQUIDATION_BUFFER)
fig.add_hline(y=liq_line, row=2, col=1,
    line=dict(color="red", dash="dash", width=1.5),
    annotation_text=f"~Liq threshold ({liq_line:.3%})",
    annotation_font_color="red")

fund_colors = ["#7fba00" if v >= 0 else "#ff4444" for v in plot_df["daily_funding"]]
fig.add_trace(go.Bar(x=plot_df["date"], y=plot_df["daily_funding"],
    name="Daily Funding", marker_color=fund_colors), row=3, col=1)

fig.update_layout(
    title=f"Futures Perpetual Backtest  |  Up to {DEFAULT_LEVERAGE}x Leverage  |  {TOTAL_CAPITAL} USDT",
    paper_bgcolor="#0d1117", plot_bgcolor="#161b22",
    font=dict(color="#c9d1d9", family="monospace", size=12),
    hovermode="x unified", width=1600, height=950,
    legend=dict(bgcolor="rgba(13,17,23,0.8)", font=dict(size=10), x=1.01, y=1, xanchor="left"))
for ax in ("xaxis","xaxis2","xaxis3","yaxis","yaxis2","yaxis3"):
    fig.update_layout(**{ax: dict(gridcolor="#21262d", zerolinecolor="#30363d")})

html_path = os.path.join(SCRIPT_DIR, "futures_portfolio_plot.html")
fig.write_html(html_path)
fig.show(renderer="browser")
print("Plot saved ->", html_path)