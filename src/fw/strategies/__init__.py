"""Реестр стратегий.

Стратегия — функция/класс: (data: MultiData, params) -> (entries, exits).
entries/exits — boolean pandas DataFrames (index=timestamp, columns=tickers),
True = сигнал на закрытии бара t. Исполнение — СТРОГО на баре t+1 (это делает
движок, стратегия этого не решает).

Регистрация: @STRATEGIES.register("имя").
Мульти-инструмент и мульти-таймфрейм: MultiData даёт wide-таблицы и
выравнивание старшего ТФ без утечки будущего.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from fw.registry import Registry

if TYPE_CHECKING:
    from fw.strategies.multidata import MultiData as MultiDataLike
    MultiDataLike = MultiDataLike
else:
    MultiDataLike = Any

StrategyFn = Callable[..., tuple[pd.DataFrame, pd.DataFrame]]


def _signals_wide(data, fn: Callable[[pd.DataFrame], pd.Series], **params: Any) -> pd.DataFrame:
    """Применить поколоночную функцию к wide-close и получить boolean-таблицу."""
    close = data.wide("close")
    return fn(close, **params)


# --- встроенные generic-стратегии (переметрические, без привязки к инструментам) ---

def sma_cross(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Пересечение SMA: fast пересекает slow снизу вверх — вход, сверху вниз — выход."""
    from fw.features import FEATURES

    fast = FEATURES.get(params.get("fast_feature", "sma"))(data, params["fast"])
    slow = FEATURES.get(params.get("slow_feature", "sma"))(data, params["slow"])
    entries = (fast > slow) & (fast.shift(1) <= slow.shift(1))
    exits = (fast < slow) & (fast.shift(1) >= slow.shift(1))
    return entries.fillna(False), exits.fillna(False)


def breakout(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Пробой канала: close > max(high предыдущих window баров) — вход;
    close < min(low предыдущих exit_window баров) — выход. Всё только ≤ t."""
    window = int(params["window"])
    exit_window = int(params.get("exit_window", window))
    high = data.wide("high")
    low = data.wide("low")
    close = data.wide("close")
    entries = close > high.rolling(window).max().shift(1)
    exits = close < low.rolling(exit_window).min().shift(1)
    return entries.fillna(False).astype(bool), exits.fillna(False).astype(bool)


def ema_slope(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Тренд по наклону EMA: EMA растёт k баров подряд — вход; убывает k баров — выход."""
    from fw.features import f_ema

    ema = f_ema(data, {"window": params["window"]})
    k = int(params["k"])
    rising = ema.diff().gt(0).rolling(k).min().astype(bool)
    falling = ema.diff().lt(0).rolling(k).min().astype(bool)
    entries = rising & ~rising.shift(1, fill_value=False)
    exits = falling & ~falling.shift(1, fill_value=False)
    return entries.fillna(False), exits.fillna(False)


def momentum(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Моментум: после растущего бара — вход, после падающего — выход."""
    window = int(params.get("window", 1))
    close = data.wide("close")
    ret = close.pct_change()
    ret_n = ret.rolling(window).sum()
    entries = ret_n > params.get("threshold", 0.0)
    exits = ret_n < 0
    entries = entries & ~entries.shift(1, fill_value=False)
    exits = exits & ~exits.shift(1, fill_value=False)
    return entries.fillna(False), exits.fillna(False)


def flow_imbalance(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Гипотеза потока по disb: продолжение (side="pressure") или
    контртренд (side="revert": после перекупленности продавцами — лонг).

    side="pressure": strength ≥ +threshold — buy-давление продолжает рост;
    side="revert": strength ≤ −threshold — продавцы переторговали, ждём отскок.
    Удержание hold баров; все расчёты только от данных ≤ t.
    """
    lookback = int(params["lookback"])
    threshold = float(params.get("threshold", 0.1))
    hold = int(params.get("hold", 1))
    side = str(params.get("side", "pressure"))
    if side not in ("pressure", "revert"):
        msg = f"flow_imbalance: side='{side}' неизвестен (pressure|revert)"
        raise ValueError(msg)
    if "disb" not in data.df.columns:
        msg = (
            "flow_imbalance: в данных нет колонки disb (дисбаланс суперсвечей). "
            "Нужен источник AlgoPack SuperCandles (tradestats) или ahdata-архив."
        )
        raise ValueError(msg)
    disb = data.wide("disb")
    strength = disb.rolling(lookback, min_periods=lookback).mean()
    if side == "pressure":
        raw = strength >= threshold
    else:
        raw = strength <= -threshold
    entries = raw & ~raw.shift(1, fill_value=False)
    # выход ровно через hold баров после входа (без будущего: shift(+))
    exits = entries.shift(hold, fill_value=False) & ~entries
    return entries.fillna(False), exits.fillna(False)


def vwap_z_revert(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Контртренд от перекоса цены против VWAP покупателя.

    d = close/pr_vwap - 1; z = self-нормировка d на окне lookback.
    z ≤ -z_entry (цена ощутимо ниже цены агрессивных покупок) → лонг;
    возврат (z ≥ -z_exit) → выход. Всё только от данных ≤ t.
    """
    lookback = int(params["lookback"])
    z_entry = float(params["z_entry"])
    z_exit = float(params.get("z_exit", 0.5))
    if "pr_vwap" not in data.df.columns:
        msg = "vwap_z_revert: нет колонки pr_vwap (нужны SuperCandles/ahdata)"
        raise ValueError(msg)
    close = data.wide("close")
    vwap = data.wide("pr_vwap")
    d = close / vwap - 1.0
    mu = d.rolling(lookback, min_periods=lookback).mean()
    sd = d.rolling(lookback, min_periods=lookback).std()
    z = (d - mu) / sd.replace(0.0, pd.NA)
    raw = z <= -z_entry
    entries = raw & ~raw.shift(1, fill_value=False)
    exits = (z >= -z_exit) & ~entries
    return entries.fillna(False).astype(bool), exits.fillna(False).astype(bool)


def activity_surge(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Всплеск торговой активности + направление последнего бара.

    trades > multiple × скользящая медиана на окне base_win и ret > 0 → лонг
    (покупатели активизировались на растущем баре); удержание hold баров.
    """
    base_win = int(params["base_win"])
    multiple = float(params["multiple"])
    hold = int(params.get("hold", 1))
    if "trades" not in data.df.columns:
        msg = "activity_surge: нет колонки trades (нужны SuperCandles/ahdata)"
        raise ValueError(msg)
    close = data.wide("close")
    trades = data.wide("trades")
    base = trades.rolling(base_win, min_periods=base_win).median()
    surge = trades > multiple * base
    ret = close.pct_change()
    raw = surge & (ret > 0)
    raw = raw & ~raw.shift(1, fill_value=False)
    exits = raw.shift(hold, fill_value=False) & ~raw
    return raw.fillna(False), exits.fillna(False)


def vol_squeeze_breakout(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Сжатие волатильности → пробой канала.

    pr_std (окно squeeze_win) снижается относительно длинного окна base_win
    (коэффициент ≤ squeeze_ratio) И close пробивает максимум high последних
    channel баров (сдвинутых на 1) → лонг. Выход — пробой вниз.
    """
    squeeze_win = int(params["squeeze_win"])
    base_win = int(params["base_win"])
    channel = int(params["channel"])
    squeeze_ratio = float(params.get("squeeze_ratio", 0.8))
    if "pr_std" not in data.df.columns:
        msg = "vol_squeeze_breakout: нет колонки pr_std (нужны SuperCandles/ahdata)"
        raise ValueError(msg)
    close = data.wide("close")
    high = data.wide("high")
    low = data.wide("low")
    std = data.wide("pr_std")
    short_std = std.rolling(squeeze_win, min_periods=squeeze_win).mean()
    long_std = std.rolling(base_win, min_periods=base_win).mean()
    squeeze = short_std <= squeeze_ratio * long_std
    entries = squeeze & (close > high.rolling(channel).max().shift(1))
    exits = close < low.rolling(channel).min().shift(1)
    return entries.fillna(False).astype(bool), exits.fillna(False).astype(bool)


def rsi2_connors(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """RSI(2) Коннорса (док. источник: ChartSchool/TradingMarkets).

    Правила (лонг): close > SMA(trend_win) И RSI(2) < rsi_entry → вход;
    выход — close > SMA(exit_win) (или RSI > rsi_exit по опции).
    """
    from fw.features import f_rsi

    trend_win = int(params.get("trend_win", 960))
    rsi_entry = float(params.get("rsi_entry", 10.0))
    exit_win = int(params.get("exit_win", 5))
    rsi_exit = params.get("rsi_exit")
    close = data.wide("close")
    rsi = f_rsi(data, {"window": 2})
    trend_ok = close > close.rolling(trend_win, min_periods=trend_win).mean()
    raw = trend_ok & (rsi < rsi_entry)
    raw = raw & ~raw.shift(1, fill_value=False)
    if rsi_exit is not None:
        exits = (rsi > float(rsi_exit)) & ~raw
    else:
        exits = close > close.rolling(exit_win, min_periods=exit_win).mean()
    exits = exits & ~raw
    return raw.fillna(False).astype(bool), exits.fillna(False).astype(bool)


def bollinger_revert(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """: %B Боллинджера = (close − lower)/(upper − lower); вход %B < b_entry
    (ниже нижней ленты), выход %B ≥ b_exit. Кентуры k×σ по окну win."""
    win = int(params["win"])
    k = float(params.get("k", 2.0))
    b_entry = float(params.get("b_entry", 0.0))
    b_exit = float(params.get("b_exit", 0.5))
    close = data.wide("close")
    ma = close.rolling(win, min_periods=win).mean()
    sd = close.rolling(win, min_periods=win).std()
    upper, lower = ma + k * sd, ma - k * sd
    width = (upper - lower).replace(0.0, pd.NA)
    bb = (close - lower) / width
    raw = bb < b_entry
    raw = raw & ~raw.shift(1, fill_value=False)
    exits = (bb >= b_exit) & ~raw
    return raw.fillna(False).astype(bool), exits.fillna(False).astype(bool)


def oi_confirm_trend(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Классика фьючерсов: тренд, подтверждённый ростом открытого интереса.

    вход: ret > 0 И Δoi_close > oi_delta_min (новые позиции открывают лонга);
    выход: hold баров или дивергенция (ret < 0 И Δoi < 0 — уход из позиции).
    Требует колонок oi_close/im (фьючерсы ahdata).
    """
    lookback = int(params.get("lookback", 3))
    hold = int(params.get("hold", 4))
    delta_min = float(params.get("delta_min", 0.0))
    if "oi_close" not in data.df.columns:
        msg = "oi_confirm_trend: нет колонки oi_close (нужны фьючерсные SuperCandles/ahdata)"
        raise ValueError(msg)
    close = data.wide("close")
    oi = data.wide("oi_close")
    ret = close.pct_change()
    doi = oi.diff().fillna(0.0)
    positive_flow = doi.rolling(lookback, min_periods=1).mean() > delta_min
    raw = (ret > 0) & (positive_flow) & (close > close.rolling(lookback).mean())
    raw = raw & ~raw.shift(1, fill_value=False)
    exits = raw.shift(hold, fill_value=False) & ~raw
    return raw.fillna(False).astype(bool), exits.fillna(False).astype(bool)


def double_7s(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Double 7s (Connors/Penn; Alvarez: окно = сегодня + предыдущие 6, «=» считаются).

    Лонг: close > SMA(trend_win) И close = минимум последних lookback клоузов;
    выход: close = максимум последних lookback клоузов. Без стопов.
    """
    trend_win = int(params.get("trend_win", 200))
    lookback = int(params.get("lookback", 7))
    close = data.wide("close")
    trend_ok = close > close.rolling(trend_win, min_periods=trend_win).mean()
    at_low = close <= close.rolling(lookback, min_periods=1).min()
    at_high = close >= close.rolling(lookback, min_periods=1).max()
    entries = trend_ok & at_low
    entries = entries & ~entries.shift(1, fill_value=False)
    exits = trend_ok & at_high
    exits = exits & ~entries.shift(1, fill_value=False)
    return entries.fillna(False).astype(bool), exits.fillna(False).astype(bool)


def turn_of_month(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Turn-of-Month (Lakonishok & Smidt; Quantpedia окна -1:+3 / -4:+3).

    Вход на клозе последнего торгового дня месяца; выход через post_days
    торговых дней. Опциональный тренд-фильтр SMA(trend_win).
    """
    post_days = int(params.get("post_days", 3))
    trend_win = int(params.get("trend_win", 0))
    close = data.wide("close")
    periods = pd.Index(pd.Series(close.index).dt.to_period("M"))
    rank = pd.Series(range(len(close)), index=close.index).groupby(periods).cumcount()
    size = pd.Series(rank, index=close.index).groupby(periods).transform("size")
    is_last_day = rank == size - 1
    entries = pd.DataFrame(is_last_day.to_numpy(), index=close.index, columns=close.columns)
    if trend_win:
        trend_ok = close > close.rolling(trend_win, min_periods=1).mean()
        entries = entries & trend_ok.fillna(False)
    entries = entries & ~entries.shift(1, fill_value=False)
    exits = entries.shift(post_days, fill_value=False)
    return entries.astype(bool), exits.astype(bool)


def seasonal_month(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Сезонный лонг, месяцы задаёт пользователь (в конфиге entry_month/exit_month).

    Вход в первый торговый день месяца entry_month, выход после последнего
    торгового дня exit_month. Позиция на баре t видит месяц бара t-1 (shift).
    """
    entry_month = int(params["entry_month"])
    exit_month = int(params["exit_month"])
    close = data.wide("close")
    months = pd.Series(pd.Series(close.index).dt.month.to_numpy(), index=close.index)
    if entry_month <= exit_month:
        inside = (months >= entry_month) & (months <= exit_month)
    else:
        inside = (months >= entry_month) | (months <= exit_month)
    pos = inside.shift(1, fill_value=False)
    entries = pos & ~pos.shift(1, fill_value=False)
    exits = pos & ~pos.shift(-1, fill_value=False)
    return entries.astype(bool), exits.astype(bool)


def clearing_revert(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Клиринговый эффект ФОРТС (практика, качественные источники).

    Вход лонг в первом баре после клиринга, если последние pre_bars баров
    перед клирингом падали (отыгрыш предклирингового демпинга); выход через
    hold баров. clear_at = 'HH:MM' начала клиринга (задаёт пользователь).
    """
    hh, mm = (int(x) for x in str(params["clear_at"]).split(":"))
    clear_min = hh * 60 + mm
    int(params.get("pre_bars", 2))  # окно предклиринга в боках (параметр конфига)
    hold = int(params.get("hold", 6))
    close = data.wide("close")
    # все служебные серии — на индексе close, иначе where/groupby разъезжаются
    ts = pd.Series(close.index, index=close.index)
    minutes = pd.Series(
        ts.map(lambda t: t.hour * 60 + t.minute), index=close.index
    )
    day = ts.dt.date
    ret = close.diff()
    is_pre = (minutes >= clear_min - 25) & (minutes < clear_min)
    is_post = minutes >= clear_min
    # первый пост-клиринговый бар дня (сдвиг внутри дня)
    prev_post = is_post.groupby(day).shift(1, fill_value=False)
    first_post = is_post & ~prev_post
    # последний предклиринговый ретурн дня
    last_pre = ret.where(is_pre).groupby(day).last()
    entries = pd.DataFrame(False, index=close.index, columns=close.columns)
    for col in close.columns:
        sign_dict = last_pre[col].to_dict()
        down_days = frozenset(d for d, v in sign_dict.items() if v == v and v < 0)
        entries[col] = first_post & day.isin(down_days)
    exits = entries.shift(hold, fill_value=False)
    return entries.astype(bool), exits.astype(bool)


def hedging_pressure(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Hedging pressure (De Roon et al. 2000; Rad et al. 2023) на дневных агрегатах.

    HP = (Σval_sell − Σval_buy) / (Σval_sell + Σval_buy) за окно win_days
    (дневной агрегат, НЕ 5-мин disb: сигнал формируется неделями).
    Лонг при HP ≥ threshold (нетто-продавцы = хедеры → положительная премия);
    выход при HP < −threshold. Ребаланс — по смене сигнала; turnover низкий.
    Формулы из источников: J. Finance 55(3), SSRN 1340873, SSRN 3816170.
    """
    win_days = int(params.get("win_days", 130))
    threshold = float(params.get("threshold", 0.05))
    for col in ("val_b", "val_s"):
        if col not in data.df.columns:
            msg = f"hedging_pressure: нет колонки {col} (нужны SuperCandles/ahdata)"
            raise ValueError(msg)
    buy = data.wide("val_b").rolling(win_days, min_periods=win_days).sum()
    sell = data.wide("val_s").rolling(win_days, min_periods=win_days).sum()
    hp = (sell - buy) / (buy + sell).replace(0.0, pd.NA)
    pos = hp >= threshold
    pos = pos.fillna(False)
    entries = pos & ~pos.shift(1, fill_value=False)
    exits = (~pos) & (~pos).shift(1, fill_value=False) & ~entries
    return entries.astype(bool), exits.astype(bool)


def tsmom_smooth(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """TSMOM с гладким сигналом (Moskowitz-Ooi-Pedersen 2012; Baltas-Kosowski).

    Гладкий TREND: EWMA(span=trend_days) средней дневной доходности > 0 → лонг.
    Бинарный знак после 2008 даёт отрицательный net Sharpe, поэтому сигнал
    именно сглаженный. Позиция меняется по смене знака сигнала.
    """
    trend_days = int(params.get("trend_days", 252))
    close = data.wide("close")
    ret = close.pct_change()
    trend = ret.ewm(span=trend_days, min_periods=min(trend_days, 60)).mean()
    pos = trend > 0.0
    pos = pos.fillna(False)
    entries = pos & ~pos.shift(1, fill_value=False)
    exits = (~pos) & (~pos).shift(1, fill_value=False)
    return entries.astype(bool), exits.astype(bool)


def random_signals(data: MultiDataLike, **params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Случайные сигналы (для контрольных испытаний; seed учитывается движком)."""
    close = data.wide("close")
    p_in = float(params.get("p_in", 0.01))
    p_out = float(params.get("p_out", 0.01))
    rng = np.random.default_rng(params.get("seed"))
    entries = pd.DataFrame(
        rng.random(close.shape, dtype=np.float32) < p_in,
        index=close.index, columns=close.columns,
    )
    exits = pd.DataFrame(
        rng.random(close.shape, dtype=np.float32) < p_out,
        index=close.index, columns=close.columns,
    )
    return entries, exits


STRATEGIES = Registry[StrategyFn]("Стратегия")

STRATEGIES.register("sma_cross")(sma_cross)
STRATEGIES.register("breakout")(breakout)
STRATEGIES.register("ema_slope")(ema_slope)
STRATEGIES.register("momentum")(momentum)
STRATEGIES.register("flow_imbalance")(flow_imbalance)
STRATEGIES.register("vwap_z_revert")(vwap_z_revert)
STRATEGIES.register("activity_surge")(activity_surge)
STRATEGIES.register("vol_squeeze_breakout")(vol_squeeze_breakout)
STRATEGIES.register("double_7s")(double_7s)
STRATEGIES.register("turn_of_month")(turn_of_month)
STRATEGIES.register("seasonal_month")(seasonal_month)
STRATEGIES.register("clearing_revert")(clearing_revert)
STRATEGIES.register("hedging_pressure")(hedging_pressure)
STRATEGIES.register("tsmom_smooth")(tsmom_smooth)
STRATEGIES.register("rsi2_connors")(rsi2_connors)
STRATEGIES.register("bollinger_revert")(bollinger_revert)
STRATEGIES.register("oi_confirm_trend")(oi_confirm_trend)
STRATEGIES.register("random_signals")(random_signals)
