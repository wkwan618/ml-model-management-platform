from fastapi import APIRouter, BackgroundTasks, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
import json
import csv
import redis
import uuid
import threading
from datetime import datetime, timedelta
import os
import base64
import re
import torch
import pandas as pd
import math
from datetime import datetime as _dt
from zoneinfo import ZoneInfo
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import shutil
import glob

from commonPyLib.helpers.file import AppFolderPath
from commonPyLib.mlChart.models import Model, Model20d
from commonPyLib.mlChart.transformOneImage import transformOneImage
from commonPyLib.mlChart.createOneChart import createOneChart
from commonPyLib.fmp import FMP
from commonPyLib.fmp.cached_fmp import cached_fmp

router = APIRouter(prefix="/portfolio", tags=["portfolio"])

# Redis client for cross-worker job coordination
_REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
try:
    _redis = redis.Redis.from_url(_REDIS_URL, decode_responses=True)
except Exception:
    _redis = None

def _rset(key: str, value: Dict[str, Any], ttl_sec: int = 60 * 60 * 6) -> None:
    if _redis is not None:
        _redis.set(key, json.dumps(value), ex=ttl_sec)

def _rget(key: str) -> Optional[Dict[str, Any]]:
    if _redis is None:
        return None
    v = _redis.get(key)
    if not v:
        return None
    try:
        return json.loads(v)
    except Exception:
        return None


class PortfolioRequest(BaseModel):
    tickers: List[str]
    # Models and mode
    mode: str = Field("5d", description="'5d' | '20d' | 'combined'")
    modelPath5d: Optional[str] = None
    modelPath20d: Optional[str] = None
    lookback5d: int = 5
    lookback20d: int = 20
    chartsFolder5d: str = Field("./files/mlChart/charts/test5d")
    chartsFolder20d: str = Field("./files/mlChart/charts/test20d")

    # Time range and cadence
    fromDate: str
    toDate: str
    predictionRateDays: int = Field(7, ge=1, description="Days to hold before selling")

    # Portfolio policy
    portfolioType: str = Field("long", description="'long' | 'short' | 'long_short'")
    confidenceThreshold: float = 0.58
    startingBudget: float = Field(10000.0, ge=0, description="Starting cash budget for the portfolio")
    maxAllocation: float = Field(100.0, ge=0.1, le=100.0, description="Maximum percentage of budget that can be allocated to a single position")
    highestConfidence: bool = Field(False, description="If true, limit to top-K highest confidence signals each round")
    topK: Optional[int] = Field(None, ge=1, description="Maximum number of signals to take per round when highestConfidence is enabled")


class TodayRequest(BaseModel):
    tickers: List[str]
    mode: str = Field("5d", description="'5d' | '20d' | 'combined'")
    modelPath5d: Optional[str] = None
    modelPath20d: Optional[str] = None
    lookback5d: int = 5
    lookback20d: int = 20
    chartsFolder5d: str = Field("./files/mlChart/charts/test5d")
    chartsFolder20d: str = Field("./files/mlChart/charts/test20d")
    portfolioType: str = Field("long", description="'long' | 'short' | 'long_short'")
    confidenceThreshold: float = 0.58
    maxAllocation: float = Field(100.0, ge=0.1, le=100.0, description="Maximum percentage of budget that can be allocated to a single position")
    highestConfidence: bool = Field(False, description="If true, limit to top-K highest confidence signals")
    topK: Optional[int] = Field(None, ge=1)


@router.post("/run")
def run_portfolio(req: PortfolioRequest) -> Dict[str, Any]:
    print("Running portfolio with request: ", req)
    def resolve_path(p: Optional[str]) -> Optional[str]:
        if not p:
            return None
        current_dir = os.path.dirname(os.path.abspath(__file__))
        repo_root = os.path.normpath(os.path.join(current_dir, "..", ".."))
        norm = p.replace('\\', '/')
        return os.path.normpath(os.path.join(repo_root, norm)) if not os.path.isabs(p) else p

    def resolve_folder(p: Optional[str]) -> Optional[str]:
        if not p:
            return None
        current_dir = os.path.dirname(os.path.abspath(__file__))
        repo_root = os.path.normpath(os.path.join(current_dir, "..", ".."))
        norm = p.replace('\\', '/')
        return os.path.normpath(os.path.join(repo_root, norm)) if not os.path.isabs(p) else p

    def ensure_chart_exists(lookback_days: int, charts_folder: str, ticker: str, asof_date: str) -> None:
        try:
            folder_path = resolve_folder(charts_folder) or charts_folder
            os.makedirs(folder_path, exist_ok=True)
            file_name = f"{ticker}_{asof_date}.png"
            full_path = os.path.join(folder_path, file_name)
            if os.path.exists(full_path):
                return
            # First try to source an existing chart from devProject before creating a new one
            current_dir = os.path.dirname(os.path.abspath(__file__))
            repo_root = os.path.normpath(os.path.join(current_dir, "..", ".."))
            dev_project = os.path.join(repo_root, "files", "mlChart", "devProject")
            try:
                if os.path.isdir(dev_project):
                    # Prefer new naming first
                    candidate_new = os.path.join(dev_project, file_name)
                    if os.path.exists(candidate_new):
                        try:
                            shutil.copy2(candidate_new, full_path)
                            return
                        except Exception:
                            pass
                    # Fallback to legacy naming: {ticker}_*_asOfDate_*.png
                    legacy_pattern = os.path.join(dev_project, f"{ticker}_*_{asof_date}_*.png")
                    legacy_matches = glob.glob(legacy_pattern)
                    if legacy_matches:
                        try:
                            shutil.copy2(legacy_matches[0], full_path)
                            return
                        except Exception:
                            pass
            except Exception:
                # Do not block chart creation if devProject probing fails
                pass
            asof_dt = datetime.strptime(asof_date, "%Y-%m-%d")
            start_dt = asof_dt - timedelta(days=lookback_days * 2)
            end_dt = asof_dt - timedelta(days=1)
            start_date = start_dt.strftime("%Y-%m-%d")
            end_date = end_dt.strftime("%Y-%m-%d")
            prices = cached_fmp.getTickerHistoricalPrices(ticker, start_date, end_date)
            if not prices:
                return
            df = pd.DataFrame([
                {
                    'tradingDate': p.date,
                    'open': p.open,
                    'high': p.high,
                    'low': p.low,
                    'close': p.close,
                    'volume': p.volume,
                }
                for p in prices
            ])
            if df.empty or len(df) < lookback_days:
                return
            df = df.sort_values('tradingDate').reset_index(drop=True)
            df['movingAverage'] = df['close'].rolling(window=lookback_days, min_periods=1).mean()
            lookback_df = df.tail(lookback_days)
            tradingDates = lookback_df['tradingDate'].tolist()
            closes = lookback_df['close'].tolist()
            volumes = lookback_df['volume'].tolist()
            opens = lookback_df['open'].tolist()
            highs = lookback_df['high'].tolist()
            lows = lookback_df['low'].tolist()
            movingAverages = lookback_df['movingAverage'].tolist()
            createOneChart(
                tradingDates,
                closes,
                volumes,
                opens,
                highs,
                lows,
                movingAverages,
                lookback_days,
                folder_path,
                f"{ticker}_{asof_date}",
            )
        except Exception:
            pass

    # Resolve chart folders
    charts5d = resolve_folder(req.chartsFolder5d) if req.chartsFolder5d else None
    charts20d = resolve_folder(req.chartsFolder20d) if req.chartsFolder20d else None

    # Load models
    model5d = None
    model20d = None
    if req.mode in ("5d", "combined"):
        mp5 = resolve_path(req.modelPath5d) if req.modelPath5d else None
        if not mp5 or not os.path.exists(mp5):
            return {"ok": False, "error": "5d model not found or not provided"}
        model5d = Model()
        checkpoint = torch.load(mp5, map_location=torch.device('cpu'))
        model5d.load_state_dict(checkpoint['model_state_dict'])
        model5d.eval()
    if req.mode in ("20d", "combined"):
        mp20 = resolve_path(req.modelPath20d) if req.modelPath20d else None
        if req.mode == "20d" and (not mp20 or not os.path.exists(mp20)):
            return {"ok": False, "error": "20d model not found or not provided"}
        if mp20 and os.path.exists(mp20):
            model20d = Model20d()
            checkpoint = torch.load(mp20, map_location=torch.device('cpu'))
            model20d.load_state_dict(checkpoint['model_state_dict'])
            model20d.eval()

    # Build date schedule
    start_dt = datetime.strptime(req.fromDate, "%Y-%m-%d")
    # Interpret toDate: if user passed a year or year-begin (YYYY or YYYY-01-01),
    # expand to the end of that year, or to today if it's the current year
    to_raw = (req.toDate or "").strip()
    end_dt = None
    try:
        # Try full date first
        end_dt = datetime.strptime(to_raw, "%Y-%m-%d")
    except Exception:
        pass
    if end_dt is None:
        try:
            # Try year-only like "2025"
            year = int(to_raw[:4]) if len(to_raw) >= 4 and to_raw[:4].isdigit() else None
            if year is not None:
                now = datetime.now()
                if year == now.year:
                    end_dt = now
                else:
                    # December 31st of the selected year
                    end_dt = datetime(year, 12, 31)
        except Exception:
            pass
    # Special handling: if a "YYYY-01-01" was provided, interpret as year selection
    if end_dt is not None and to_raw.endswith("-01-01"):
        try:
            year = end_dt.year
            now = datetime.now()
            end_dt = now if year == now.year else datetime(year, 12, 31)
        except Exception:
            pass
    if end_dt is None:
        # Fallback to strict parse (will raise if invalid)
        end_dt = datetime.strptime(req.toDate, "%Y-%m-%d")
    if end_dt <= start_dt:
        return {"ok": False, "error": "Invalid date range"}

    asof_dates: List[str] = []
    d = start_dt
    while d <= end_dt:
        asof_dates.append(d.strftime("%Y-%m-%d"))
        d = d + timedelta(days=req.predictionRateDays)

    portfolio_type = (req.portfolioType or 'long').lower()
    conf_th = float(req.confidenceThreshold or 0.58)
    starting_budget = float(req.startingBudget or 0.0)
    max_allocation_pct = float(req.maxAllocation or 100.0) / 100.0  # Convert percentage to decimal

    total_invested = 0.0
    total_return_value = 0.0
    total_trades = 0
    wins_count = 0
    # Track long/short specific win rates
    wins_count_long = 0
    wins_count_short = 0
    total_long_trades = 0
    total_short_trades = 0
    trade_returns: List[float] = []
    trades: List[Dict[str, Any]] = []
    per_ticker: Dict[str, Dict[str, float]] = {}

    # Track equity curve by date: only show equity when we have active positions
    # Track active positions and their PnL over time
    initial_equity = starting_budget
    equity_points: List[Dict[str, Any]] = []
    # Track active positions: {ticker: {asOf: date, invested: amount, currentValue: amount}}
    active_positions: Dict[str, Dict[str, Any]] = {}

    # Collect per-interval stats rows
    interval_stats_rows: List[Dict[str, Any]] = []

    for asof_str in asof_dates:
        sell_dt = datetime.strptime(asof_str, "%Y-%m-%d") + timedelta(days=req.predictionRateDays)
        sell_str = sell_dt.strftime("%Y-%m-%d")
        # Compute realized PnL up to this as-of date to determine current budget for allocation
        realized_pnl_upto_asof = 0.0
        for t in trades:
            try:
                if t.get("sellOn") <= asof_str:
                    realized_pnl_upto_asof += float(t.get("pnl", 0.0))
            except Exception:
                pass
        current_budget_for_round = starting_budget + realized_pnl_upto_asof

        # Gather qualifying signals for this round
        predictions_all: List[Dict[str, Any]] = []  # all predictions over confidence threshold (ignore topK limit)
        round_signals: List[Dict[str, Any]] = []
        for ticker in req.tickers:
            try:
                prices = cached_fmp.getTickerHistoricalPrices(ticker, asof_str, sell_str)
                if not prices or len(prices) < 2:
                    continue
                start_price = prices[0].close
                end_price = prices[-1].close
                forward_change = (end_price - start_price) / start_price

                decision = None
                confidence = 0.0
                pred5 = pred20 = None
                conf5 = conf20 = None

                if req.mode == "5d" and model5d is not None:
                    folder5d = charts5d or req.chartsFolder5d
                    ensure_chart_exists(req.lookback5d, folder5d, ticker, asof_str)
                    expected_png = os.path.join(folder5d, f"{ticker}_{asof_str}.png")
                    if not os.path.exists(expected_png):
                        continue
                    vec = transformOneImage(req.lookback5d, f"{ticker}_{asof_str}", folder5d)
                    x = torch.from_numpy(vec.numpy()).unsqueeze(0)
                    with torch.no_grad():
                        out = model5d(x)
                        probs = torch.softmax(out, dim=1)
                        up_p = probs[0][0].item()
                        down_p = probs[0][1].item()
                    decision = "Up" if up_p > down_p else "Down"
                    confidence = max(up_p, down_p)
                elif req.mode == "20d" and model20d is not None:
                    folder20d = charts20d or req.chartsFolder20d
                    ensure_chart_exists(req.lookback20d, folder20d, ticker, asof_str)
                    expected_png = os.path.join(folder20d, f"{ticker}_{asof_str}.png")
                    if not os.path.exists(expected_png):
                        continue
                    vec = transformOneImage(req.lookback20d, f"{ticker}_{asof_str}", folder20d)
                    x = torch.from_numpy(vec.numpy()).unsqueeze(0)
                    with torch.no_grad():
                        out = model20d(x)
                        probs = torch.softmax(out, dim=1)
                        up_p = probs[0][0].item()
                        down_p = probs[0][1].item()
                    decision = "Up" if up_p > down_p else "Down"
                    confidence = max(up_p, down_p)
                elif req.mode == "combined" and model5d is not None and model20d is not None:
                    folder5d = charts5d or req.chartsFolder5d
                    folder20d = charts20d or req.chartsFolder20d
                    ensure_chart_exists(req.lookback5d, folder5d, ticker, asof_str)
                    ensure_chart_exists(req.lookback20d, folder20d, ticker, asof_str)
                    p5_path = os.path.join(folder5d, f"{ticker}_{asof_str}.png")
                    p20_path = os.path.join(folder20d, f"{ticker}_{asof_str}.png")
                    if not os.path.exists(p5_path) or not os.path.exists(p20_path):
                        continue
                    vec5 = transformOneImage(req.lookback5d, f"{ticker}_{asof_str}", folder5d)
                    vec20 = transformOneImage(req.lookback20d, f"{ticker}_{asof_str}", folder20d)
                    x5 = torch.from_numpy(vec5.numpy()).unsqueeze(0)
                    x20 = torch.from_numpy(vec20.numpy()).unsqueeze(0)
                    with torch.no_grad():
                        out5 = model5d(x5)
                        p5 = torch.softmax(out5, dim=1)
                        up5 = p5[0][0].item(); down5 = p5[0][1].item()
                        pred5 = "Up" if up5 > down5 else "Down"; conf5 = max(up5, down5)
                        out20 = model20d(x20)
                        p20 = torch.softmax(out20, dim=1)
                        up20 = p20[0][0].item(); down20 = p20[0][1].item()
                        pred20 = "Up" if up20 > down20 else "Down"; conf20 = max(up20, down20)
                    if pred5 == pred20 and conf5 is not None and conf20 is not None:
                        decision = pred5
                        confidence = min(conf5, conf20)

                if decision is None or confidence < conf_th:
                    continue

                # Track every prediction above threshold (ignore portfolio type and topK limits for stats)
                predictions_all.append({
                    "ticker": ticker,
                    "decision": decision,
                    "forwardChange": forward_change,
                })

                take_long = portfolio_type in ("long", "long_short") and decision == "Up"
                take_short = portfolio_type in ("short", "long_short") and decision == "Down"
                if not (take_long or take_short):
                    continue

                round_signals.append({
                    "ticker": ticker,
                    "decision": decision,
                    "confidence": confidence,
                    "startPrice": start_price,
                    "endPrice": end_price,
                    "forwardChange": forward_change,
                    "sellOn": sell_str,
                })
            except Exception:
                continue

        # Optionally limit to top-K by confidence
        if req.highestConfidence and req.topK and len(round_signals) > req.topK:
            round_signals.sort(key=lambda s: s.get("confidence", 0.0), reverse=True)
            round_signals = round_signals[: req.topK]

        # ---------- Build per-interval stats (predictions vs actuals; executed trades) ----------
        try:
            up_preds = sum(1 for p in predictions_all if p.get("decision") == "Up")
            down_preds = sum(1 for p in predictions_all if p.get("decision") == "Down")
            if (up_preds + down_preds) == 0:
                predicted_sentiment = "Neutral"
            else:
                predicted_sentiment = "Up" if up_preds >= down_preds else "Down"

            up_actual = sum(1 for p in predictions_all if (p.get("forwardChange", 0.0) or 0.0) > 0)
            down_actual = sum(1 for p in predictions_all if (p.get("forwardChange", 0.0) or 0.0) < 0)
            if (up_actual + down_actual) == 0:
                actual_sentiment = "Neutral"
            else:
                actual_sentiment = "Up" if up_actual >= down_actual else "Down"

            trades_executed = len(round_signals)
            up_trades = sum(1 for s in round_signals if s.get("decision") == "Up")
            down_trades = trades_executed - up_trades
            correct_trades = 0
            for s in round_signals:
                fc = s.get("forwardChange", 0.0) or 0.0
                dec = s.get("decision")
                if (dec == "Up" and fc > 0) or (dec == "Down" and fc < 0):
                    correct_trades += 1
            trades_accuracy = (correct_trades / trades_executed) if trades_executed > 0 else 0.0

            interval_stats_rows.append({
                "Date": asof_str,
                "Up Predictions": up_preds,
                "Down Predictions": down_preds,
                "Predicted Sentiment": predicted_sentiment,
                "Up Actual": up_actual,
                "Down Actual": down_actual,
                "Actual Sentiment": actual_sentiment,
                "Trades Executed": trades_executed,
                "Up Trades": up_trades,
                "Down Trades": down_trades,
                "Trades Accuracy": trades_accuracy,
            })
        except Exception:
            # Non-blocking on stats computation errors
            pass

        # Allocate current budget across signals with max allocation limit
        n = len(round_signals)
        if n > 0:
            # Calculate max allocation per trade based on percentage limit
            max_allocation_per_trade = current_budget_for_round * max_allocation_pct
            # Calculate even allocation across all signals
            even_allocation_per_trade = current_budget_for_round / n
            # Use the smaller of the two (respect max allocation limit)
            allocation_per_trade = min(max_allocation_per_trade, even_allocation_per_trade)
        else:
            allocation_per_trade = 0.0

        for sig in round_signals:
            ticker = sig["ticker"]
            decision = sig["decision"]
            confidence = sig["confidence"]
            start_price = sig["startPrice"]
            end_price = sig["endPrice"]
            forward_change = sig["forwardChange"]
            trade_ret = forward_change if decision == "Up" else (-forward_change)
            trade_pnl = allocation_per_trade * trade_ret
            invested = allocation_per_trade

            total_trades += 1
            total_invested += invested
            total_return_value += invested + trade_pnl
            trade_returns.append(trade_ret)
            if trade_ret > 0:
                wins_count += 1
                if decision == "Up":
                    wins_count_long += 1
                elif decision == "Down":
                    wins_count_short += 1

            if decision == "Up":
                total_long_trades += 1
            elif decision == "Down":
                total_short_trades += 1

            stats = per_ticker.setdefault(ticker, {"trades": 0.0, "pnl": 0.0})
            stats["trades"] += 1
            stats["pnl"] += trade_pnl

            trades.append({
                "ticker": ticker,
                "asOf": asof_str,
                "sellOn": sell_str,
                "decision": decision,
                "confidence": confidence,
                "startPrice": start_price,
                "endPrice": end_price,
                "returnPct": trade_ret,
                "pnl": trade_pnl,
                "invested": invested,
            })

            # Add to active positions for equity tracking
            active_positions[f"{ticker}_{asof_str}"] = {
                "ticker": ticker,
                "asOf": asof_str,
                "sellOn": sell_str,
                "invested": invested,
                "startPrice": start_price,
                "endPrice": end_price,
            }

    net_profit = total_return_value - total_invested
    avg_trade_ret = (sum(trade_returns) / len(trade_returns)) if trade_returns else 0.0
    # Final balance is starting budget plus realized net profit
    final_balance = starting_budget + net_profit
    # Overall return relative to starting budget only
    overall_ret_pct = ((final_balance - starting_budget) / starting_budget) if starting_budget > 0 else 0.0

    # Build equity curve: only show equity when we have active positions
    # Track equity as: starting_budget + realized_pnl_to_date - invested_active + current_value_active
    d_iter = datetime.strptime(req.fromDate, "%Y-%m-%d")
    end_iter = end_dt
    monthly_returns: Dict[str, List[float]] = {}
    last_month = None
    start_equity_month = initial_equity
    # Track year-end balances
    year_end_balances: Dict[str, float] = {}
    
    while d_iter <= end_iter:
        ds = d_iter.strftime("%Y-%m-%d")
        
        # Calculate current equity
        total_invested_so_far = 0
        current_value_active = 0
        realized_pnl_to_date = 0.0
        
        for pos_key, pos in active_positions.items():
            asof_dt = datetime.strptime(pos["asOf"], "%Y-%m-%d")
            sell_dt = datetime.strptime(pos["sellOn"], "%Y-%m-%d")
            current_dt = datetime.strptime(ds, "%Y-%m-%d")
            
            # If position is active (opened before today, not yet sold)
            if asof_dt <= current_dt < sell_dt:
                total_invested_so_far += pos["invested"]
                # Calculate current value based on price movement
                # For simplicity, use linear interpolation between start and end prices
                days_held = (current_dt - asof_dt).days
                total_days = (sell_dt - asof_dt).days
                if total_days > 0:
                    price_ratio = days_held / total_days
                    current_price = pos["startPrice"] + (pos["endPrice"] - pos["startPrice"]) * price_ratio
                    current_value = pos["invested"] * (current_price / pos["startPrice"])
                    current_value_active += current_value
        
        # Calculate realized PnL from completed trades
        for t in trades:
            try:
                if t.get("sellOn") <= ds:
                    realized_pnl_to_date += float(t.get("pnl", 0.0))
            except Exception:
                pass
        
        # Calculate total portfolio value: starting budget + realized profits + (current value of active positions - original investment in active positions)
        # This ensures we don't double-count the original investment
        total_portfolio_value = starting_budget + realized_pnl_to_date + (current_value_active - total_invested_so_far)
        # Update year-end balance tracker for this date's year
        year_key = ds[:4]
        year_end_balances[year_key] = total_portfolio_value
        
        # Only add equity point if we have active positions or if this is the first/last day
        if current_value_active > 0 or ds == req.fromDate or ds == req.toDate:
            overall_return_pct = (total_portfolio_value - starting_budget) / starting_budget
            equity_points.append({"date": ds, "equity": total_portfolio_value, "returnPct": overall_return_pct})
        
        # Monthly returns aggregation
        ym = ds[:7]
        if last_month is None:
            last_month = ym
            start_equity_month = starting_budget
        if ym != last_month:
            # close previous month
            if start_equity_month > 0:
                mret = (total_portfolio_value - start_equity_month) / start_equity_month
                monthly_returns.setdefault(last_month, []).append(mret)
            last_month = ym
            start_equity_month = total_portfolio_value
        d_iter += timedelta(days=1)
    
    # finalize last month
    if last_month is not None and start_equity_month > 0:
        # Use the final portfolio value from the last equity point
        final_portfolio_value = equity_points[-1]["equity"] if equity_points else starting_budget
        mret = (final_portfolio_value - start_equity_month) / start_equity_month
        monthly_returns.setdefault(last_month, []).append(mret)

    # Organize monthly returns by year
    monthly_returns_by_year: Dict[str, Dict[str, float]] = {}
    for month, returns in monthly_returns.items():
        year = month[:4]
        if year not in monthly_returns_by_year:
            monthly_returns_by_year[year] = {}
        # Average returns for the month
        monthly_returns_by_year[year][month] = sum(returns) / len(returns) if returns else 0.0
    
    # Calculate yearly returns
    yearly_returns: Dict[str, float] = {}
    for year, months in monthly_returns_by_year.items():
        if months:
            # Compound monthly returns to get yearly return
            yearly_ret = 1.0
            for month, ret in months.items():
                yearly_ret *= (1 + ret)
            yearly_returns[year] = yearly_ret - 1.0

    # Limit trades preview to avoid large payloads
    trades_preview = trades[:200]

    # ---------- Performance metrics (volatility, Sharpe, max drawdown) ----------
    def compute_metrics_from_equity(points: List[Dict[str, Any]]) -> Dict[str, float]:
        try:
            if not points or len(points) < 2:
                return {"volatilityAnnualized": 0.0, "sharpeRatio": 0.0, "maxDrawdown": 0.0}

            # Build daily returns from equity time-series
            daily_returns: List[float] = []
            prev_equity = float(points[0]["equity"]) if points[0].get("equity") is not None else None
            for i in range(1, len(points)):
                curr = points[i].get("equity")
                if curr is None or prev_equity is None or prev_equity <= 0:
                    prev_equity = curr if curr is not None else prev_equity
                    continue
                r = (float(curr) / float(prev_equity)) - 1.0
                daily_returns.append(r)
                prev_equity = curr

            if not daily_returns:
                return {"volatilityAnnualized": 0.0, "sharpeRatio": 0.0, "maxDrawdown": 0.0}

            n = len(daily_returns)
            mean_r = sum(daily_returns) / n
            # Sample standard deviation
            if n > 1:
                var = sum((r - mean_r) ** 2 for r in daily_returns) / (n - 1)
            else:
                var = 0.0
            std = math.sqrt(var) if var > 0 else 0.0

            trading_days = 252.0
            volatility_annual = std * math.sqrt(trading_days) if std > 0 else 0.0
            # Assume 2% annual risk-free rate
            rf_daily = 0.02 / trading_days
            sharpe = 0.0
            if std > 0:
                sharpe = ((mean_r - rf_daily) / std) * math.sqrt(trading_days)

            # Max drawdown from equity curve
            max_dd = 0.0
            peak = float(points[0]["equity"]) if points[0].get("equity") is not None else 0.0
            for p in points:
                eq = float(p.get("equity", 0.0))
                if eq > peak:
                    peak = eq
                if peak > 0:
                    dd = (eq - peak) / peak
                    if dd < max_dd:
                        max_dd = dd

            return {
                "volatilityAnnualized": volatility_annual,
                "sharpeRatio": sharpe,
                "maxDrawdown": max_dd,
            }
        except Exception:
            return {"volatilityAnnualized": 0.0, "sharpeRatio": 0.0, "maxDrawdown": 0.0}

    perf = compute_metrics_from_equity(equity_points)
    win_rate = (wins_count / total_trades) if total_trades > 0 else 0.0
    win_rate_long = (wins_count_long / total_long_trades) if total_long_trades > 0 else None
    win_rate_short = (wins_count_short / total_short_trades) if total_short_trades > 0 else None

    # ---------- Emit interval stats CSV ----------
    interval_stats_rel_path = None
    try:
        current_dir = os.path.dirname(os.path.abspath(__file__))
        repo_root = os.path.normpath(os.path.join(current_dir, "..", ".."))
        stats_dir = os.path.join(repo_root, "app", "portfolio")
        os.makedirs(stats_dir, exist_ok=True)
        stats_path = os.path.join(stats_dir, "trades_summary_by_interval.csv")
        if interval_stats_rows:
            df_stats = pd.DataFrame(interval_stats_rows)
            # Ensure columns order
            cols = [
                "Date",
                "Up Predictions",
                "Down Predictions",
                "Predicted Sentiment",
                "Up Actual",
                "Down Actual",
                "Actual Sentiment",
                "Trades Executed",
                "Up Trades",
                "Down Trades",
                "Trades Accuracy",
            ]
            df_stats = df_stats[cols]
            df_stats.to_csv(stats_path, index=False, quoting=csv.QUOTE_ALL)
            interval_stats_rel_path = os.path.relpath(stats_path, repo_root).replace("\\", "/")
    except Exception:
        pass

    # ---------- Auto-save summary image to app/log ----------
    try:
        current_dir = os.path.dirname(os.path.abspath(__file__))
        repo_root = os.path.normpath(os.path.join(current_dir, "..", ".."))
        # Save under app/portfolio/log as requested
        log_dir = os.path.join(repo_root, "app", "portfolio", "log")
        os.makedirs(log_dir, exist_ok=True)

        # Build filename e.g., 5D_(16 Sep 2025-0955)_Model1.png or COMBINED_(16 Sep 2025-2222)_Model1_Model2.png
        mode_label = (req.mode or '').upper()
        now = _dt.now(ZoneInfo("Asia/Hong_Kong"))
        date_label = f"{now.day} {now:%b} {now.year}-{now:%H%M}"
        # Derive model suffix(es)
        model_suffix = ""
        try:
            if req.mode == "5d" and req.modelPath5d:
                m1 = os.path.splitext(os.path.basename(str(req.modelPath5d)))[0]
                model_suffix = m1
            elif req.mode == "20d" and req.modelPath20d:
                m2 = os.path.splitext(os.path.basename(str(req.modelPath20d)))[0]
                model_suffix = m2
            elif req.mode == "combined":
                m1 = os.path.splitext(os.path.basename(str(req.modelPath5d))) [0] if req.modelPath5d else None
                m2 = os.path.splitext(os.path.basename(str(req.modelPath20d)))[0] if req.modelPath20d else None
                parts = [p for p in [m1, m2] if p]
                model_suffix = "_".join(parts)
        except Exception:
            model_suffix = ""
        if model_suffix:
            file_name = f"{mode_label}_({date_label})_{model_suffix}.png"
        else:
            file_name = f"{mode_label}_({date_label}).png"
        save_path = os.path.join(log_dir, file_name)

        # Prepare data for plotting
        dates = [p.get("date") for p in equity_points]
        returns = [float(p.get("returnPct", 0.0)) * 100.0 for p in equity_points]  # percent

        # Larger canvas for better readability and to fit stats/tickers and monthly table
        fig = plt.figure(figsize=(14, 12), dpi=200)
        fig.patch.set_facecolor('#0b1220')
        gs = fig.add_gridspec(nrows=2, ncols=1, height_ratios=[2, 1])
        ax = fig.add_subplot(gs[0])
        ax.set_facecolor('#0b1220')
        if dates and returns:
            ax.plot(range(len(dates)), returns, color='#4ade80', linewidth=2)
            ax.set_xlim(0, max(len(dates) - 1, 0))
            # X axis as years only: place ticks at first occurrence per year
            year_first_index: Dict[str, int] = {}
            for idx, d in enumerate(dates):
                try:
                    y = d[:4]
                except Exception:
                    y = ''
                if y and y not in year_first_index:
                    year_first_index[y] = idx
            tick_positions = [year_first_index[y] for y in sorted(year_first_index.keys())]
            tick_labels = sorted(year_first_index.keys())
            if tick_positions:
                ax.set_xticks(tick_positions)
                ax.set_xticklabels(tick_labels, rotation=0, color='#9ca3af')
        ax.grid(True, linestyle='--', alpha=0.2, color='#1f2937')
        # Include model name(s) in the title
        model_label = None
        try:
            if req.mode == "5d" and req.modelPath5d:
                model_label = os.path.basename(str(req.modelPath5d))
            elif req.mode == "20d" and req.modelPath20d:
                model_label = os.path.basename(str(req.modelPath20d))
            elif req.mode == "combined":
                p5 = os.path.basename(str(req.modelPath5d)) if req.modelPath5d else None
                p20 = os.path.basename(str(req.modelPath20d)) if req.modelPath20d else None
                if p5 or p20:
                    model_label = f"5D: {p5 or 'N/A'} | 20D: {p20 or 'N/A'}"
        except Exception:
            pass
        title_text = f"Portfolio Results - {mode_label}"
        if model_label:
            title_text += f"\nModel: {model_label}"
        ax.set_title(title_text, color='#f9fafb')
        ax.set_ylabel('Return %', color='#9ca3af')
        ax.tick_params(colors='#9ca3af')

        # Compose text block with key stats
        text_lines = [
            f"Trades: {total_trades}",
            f"Win Rate: {win_rate*100:.2f}%",
            f"Initial: ${starting_budget:,.2f}",
            f"Final: ${final_balance:,.2f}",
            f"Net Profit: ${net_profit:,.2f}",
            f"Overall Return: {overall_ret_pct*100:.2f}%",
            f"Portfolio: {portfolio_type}",
        ]
        if portfolio_type == 'long_short':
            try:
                if win_rate_long is not None:
                    text_lines.insert(2, f"Win Rate (Long): {win_rate_long*100:.2f}%")
                if win_rate_short is not None:
                    text_lines.insert(3 if win_rate_long is not None else 2, f"Win Rate (Short): {win_rate_short*100:.2f}%")
            except Exception:
                pass
        if not math.isnan(avg_trade_ret):
            text_lines.append(f"Avg Trade Return: {avg_trade_ret*100:.2f}%")
        text_lines += [
            f"Volatility (ann.): {perf.get('volatilityAnnualized', 0.0)*100:.2f}%",
            f"Sharpe: {perf.get('sharpeRatio', 0.0):.2f}",
            f"Max Drawdown: {perf.get('maxDrawdown', 0.0)*100:.2f}%",
        ]
        stats_text = "\n".join(text_lines)
        ax.text(1.02, 0.5, stats_text, transform=ax.transAxes, va='center', ha='left', color='#d1d5db')

        # Include list of tickers in the image, wrapped, positioned under the results block (right side)
        try:
            tickers_list = req.tickers or []
            tickers_str = ", ".join([str(t).upper() for t in tickers_list])
            # simple wrap at ~60 chars per line
            wrapped = []
            line = ''
            for part in tickers_str.split(', '):
                candidate = part if not line else f"{line}, {part}"
                if len(candidate) > 60:
                    if line:
                        wrapped.append(line)
                    line = part
                else:
                    line = candidate
            if line:
                wrapped.append(line)
            tickers_block = "Tickers:\n" + ("\n".join(wrapped) if wrapped else "-")
            # Place to the right of the chart, below the stats block
            ax.text(1.02, 0.08, tickers_block, transform=ax.transAxes, va='bottom', ha='left', color='#9ca3af', fontsize=8, bbox=dict(facecolor='#0b1220', alpha=0.6, edgecolor='#1f2937'))
        except Exception:
            pass

        # -------------------- Monthly returns table (years x months) --------------------
        try:
            tbl_ax = fig.add_subplot(gs[1])
            tbl_ax.set_facecolor('#0b1220')
            tbl_ax.axis('off')

            # Prepare table labels and data (add Year total at the end)
            months_labels = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec','Year']
            year_keys = sorted(monthly_returns_by_year.keys())
            cell_text = []
            cell_colors = []
            for y in year_keys:
                row_vals = []
                row_cols = []
                by_month = monthly_returns_by_year.get(y, {})
                for mi in range(1, 13):
                    mk = f"{y}-{mi:02d}"
                    v = by_month.get(mk)
                    if v is None:
                        row_vals.append('')
                        row_cols.append('#0b1220')
                    else:
                        pct = v * 100.0
                        row_vals.append((f"{pct:+.1f}%"))
                        # Green for >=0, red for <0
                        row_cols.append('#064e3b' if pct >= 0 else '#7f1d1d')
                # Append final yearly return
                yret = yearly_returns.get(y)
                if yret is None:
                    row_vals.append('')
                    row_cols.append('#0b1220')
                else:
                    ypct = yret * 100.0
                    row_vals.append(f"{ypct:+.1f}%")
                    row_cols.append('#065f46' if ypct >= 0 else '#7f1d1d')
                cell_text.append(row_vals)
                cell_colors.append(row_cols)

            table = tbl_ax.table(
                cellText=cell_text,
                rowLabels=year_keys,
                colLabels=months_labels,
                cellLoc='center',
                loc='center'
            )

            # Style header and cells
            table.auto_set_font_size(False)
            table.set_fontsize(8)
            table.scale(1.0, 1.2)
            # Header colors
            for col_idx in range(len(months_labels)):
                table[(0, col_idx)].set_facecolor('#1f2937')
                table[(0, col_idx)].get_text().set_color('#f9fafb')
            # Row headers (years)
            for row_idx in range(len(year_keys)):
                # Row header is at column -1 in matplotlib table api as key (row+1, -1)
                try:
                    hdr = table[(row_idx+1, -1)]
                    hdr.set_facecolor('#1f2937')
                    hdr.get_text().set_color('#f9fafb')
                except Exception:
                    pass
                for col_idx in range(len(months_labels)):
                    try:
                        cell = table[(row_idx+1, col_idx)]
                        cell.set_facecolor(cell_colors[row_idx][col_idx])
                        cell.get_text().set_color('#f9fafb')
                    except Exception:
                        pass
        except Exception:
            pass

        plt.tight_layout()
        fig.savefig(save_path, facecolor=fig.get_facecolor())
        plt.close(fig)
    except Exception:
        # Do not block API on image save errors
        pass

    print("Total trades: ", total_trades)
    return {
        "ok": True,
        "summary": {
            "totalTrades": total_trades,
            "winRate": win_rate,
            "winRateLong": win_rate_long,
            "winRateShort": win_rate_short,
            "initialInvestment": starting_budget,
            "finalBalance": final_balance,
            "netProfit": net_profit,
            "overallReturnPct": overall_ret_pct,
            "averageTradeReturnPct": avg_trade_ret,
            "volatilityAnnualized": perf.get("volatilityAnnualized", 0.0),
            "sharpeRatio": perf.get("sharpeRatio", 0.0),
            "maxDrawdown": perf.get("maxDrawdown", 0.0),
        },
        "perTicker": per_ticker,
        "tradesPreview": trades_preview,
        "trades": trades,
        "equityCurve": equity_points,
        "monthlyReturnsByYear": monthly_returns_by_year,
        "yearlyReturns": yearly_returns,
        "yearEndBalances": year_end_balances,
        "intervalStatsCsv": interval_stats_rel_path,
    }


@router.post("/today")
def portfolio_today(req: TodayRequest) -> Dict[str, Any]:
    """Return today's predictions only (no backtest), respecting confidence and portfolio type."""
    try:
        today = datetime.now().strftime("%Y-%m-%d")

        # Resolve chart folders
        def resolve_folder(p: Optional[str]) -> Optional[str]:
            if not p:
                return None
            current_dir = os.path.dirname(os.path.abspath(__file__))
            repo_root = os.path.normpath(os.path.join(current_dir, "..", ".."))
            norm = p.replace('\\', '/')
            return os.path.normpath(os.path.join(repo_root, norm)) if not os.path.isabs(p) else p

        charts5d = resolve_folder(req.chartsFolder5d) if req.chartsFolder5d else None
        charts20d = resolve_folder(req.chartsFolder20d) if req.chartsFolder20d else None

        # Load models as needed
        def resolve_path(p: Optional[str]) -> Optional[str]:
            if not p:
                return None
            current_dir = os.path.dirname(os.path.abspath(__file__))
            repo_root = os.path.normpath(os.path.join(current_dir, "..", ".."))
            norm = p.replace('\\', '/')
            return os.path.normpath(os.path.join(repo_root, norm)) if not os.path.isabs(p) else p

        model5d = None
        model20d = None
        if req.mode in ("5d", "combined"):
            mp5 = resolve_path(req.modelPath5d) if req.modelPath5d else None
            if not mp5 or not os.path.exists(mp5):
                return {"ok": False, "error": "5d model not found or not provided"}
            model5d = Model()
            checkpoint = torch.load(mp5, map_location=torch.device('cpu'))
            model5d.load_state_dict(checkpoint['model_state_dict'])
            model5d.eval()
        if req.mode in ("20d", "combined"):
            mp20 = resolve_path(req.modelPath20d) if req.modelPath20d else None
            if req.mode == "20d" and (not mp20 or not os.path.exists(mp20)):
                return {"ok": False, "error": "20d model not found or not provided"}
            if mp20 and os.path.exists(mp20):
                model20d = Model20d()
                checkpoint = torch.load(mp20, map_location=torch.device('cpu'))
                model20d.load_state_dict(checkpoint['model_state_dict'])
                model20d.eval()

        portfolio_type = (req.portfolioType or 'long').lower()
        conf_th = float(req.confidenceThreshold or 0.58)
        max_allocation_pct = float(req.maxAllocation or 100.0) / 100.0  # Convert percentage to decimal

        results: List[Dict[str, Any]] = []

        for ticker in req.tickers:
            try:
                decision = None
                confidence = 0.0
                pred5 = pred20 = None
                conf5 = conf20 = None

                if req.mode == "5d" and model5d is not None:
                    folder5d = charts5d or req.chartsFolder5d
                    # Ensure chart exists for today (will create from recent history if absent)
                    def ensure_chart_exists(lookback_days: int, charts_folder: str, ticker: str, asof_date: str) -> None:
                        try:
                            folder_path = resolve_folder(charts_folder) or charts_folder
                            os.makedirs(folder_path, exist_ok=True)
                            file_name = f"{ticker}_{asof_date}.png"
                            full_path = os.path.join(folder_path, file_name)
                            if os.path.exists(full_path):
                                return
                            asof_dt = datetime.strptime(asof_date, "%Y-%m-%d")
                            start_dt = asof_dt - timedelta(days=lookback_days * 2)
                            end_dt = asof_dt - timedelta(days=1)
                            start_date = start_dt.strftime("%Y-%m-%d")
                            end_date = end_dt.strftime("%Y-%m-%d")
                            prices = cached_fmp.getTickerHistoricalPrices(ticker, start_date, end_date)
                            if not prices:
                                return
                            df = pd.DataFrame([
                                {
                                    'tradingDate': p.date,
                                    'open': p.open,
                                    'high': p.high,
                                    'low': p.low,
                                    'close': p.close,
                                    'volume': p.volume,
                                }
                                for p in prices
                            ])
                            if df.empty or len(df) < lookback_days:
                                return
                            df = df.sort_values('tradingDate').reset_index(drop=True)
                            df['movingAverage'] = df['close'].rolling(window=lookback_days, min_periods=1).mean()
                            lookback_df = df.tail(lookback_days)
                            tradingDates = lookback_df['tradingDate'].tolist()
                            closes = lookback_df['close'].tolist()
                            volumes = lookback_df['volume'].tolist()
                            opens = lookback_df['open'].tolist()
                            highs = lookback_df['high'].tolist()
                            lows = lookback_df['low'].tolist()
                            movingAverages = lookback_df['movingAverage'].tolist()
                            createOneChart(
                                tradingDates,
                                closes,
                                volumes,
                                opens,
                                highs,
                                lows,
                                movingAverages,
                                lookback_days,
                                folder_path,
                                f"{ticker}_{asof_date}",
                            )
                        except Exception:
                            pass

                    ensure_chart_exists(req.lookback5d, folder5d, ticker, today)
                    expected_png = os.path.join(folder5d, f"{ticker}_{today}.png")
                    if os.path.exists(expected_png):
                        vec = transformOneImage(req.lookback5d, f"{ticker}_{today}", folder5d)
                        x = torch.from_numpy(vec.numpy()).unsqueeze(0)
                        with torch.no_grad():
                            out = model5d(x)
                            probs = torch.softmax(out, dim=1)
                            up_p = probs[0][0].item()
                            down_p = probs[0][1].item()
                        decision = "Up" if up_p > down_p else "Down"
                        confidence = max(up_p, down_p)

                elif req.mode == "20d" and model20d is not None:
                    folder20d = charts20d or req.chartsFolder20d
                    ensure_chart_exists(req.lookback20d, folder20d, ticker, today)
                    expected_png = os.path.join(folder20d, f"{ticker}_{today}.png")
                    if os.path.exists(expected_png):
                        vec = transformOneImage(req.lookback20d, f"{ticker}_{today}", folder20d)
                        x = torch.from_numpy(vec.numpy()).unsqueeze(0)
                        with torch.no_grad():
                            out = model20d(x)
                            probs = torch.softmax(out, dim=1)
                            up_p = probs[0][0].item()
                            down_p = probs[0][1].item()
                        decision = "Up" if up_p > down_p else "Down"
                        confidence = max(up_p, down_p)

                elif req.mode == "combined" and model5d is not None and model20d is not None:
                    folder5d = charts5d or req.chartsFolder5d
                    folder20d = charts20d or req.chartsFolder20d
                    ensure_chart_exists(req.lookback5d, folder5d, ticker, today)
                    ensure_chart_exists(req.lookback20d, folder20d, ticker, today)
                    p5_path = os.path.join(folder5d, f"{ticker}_{today}.png")
                    p20_path = os.path.join(folder20d, f"{ticker}_{today}.png")
                    if os.path.exists(p5_path) and os.path.exists(p20_path):
                        vec5 = transformOneImage(req.lookback5d, f"{ticker}_{today}", folder5d)
                        vec20 = transformOneImage(req.lookback20d, f"{ticker}_{today}", folder20d)
                        x5 = torch.from_numpy(vec5.numpy()).unsqueeze(0)
                        x20 = torch.from_numpy(vec20.numpy()).unsqueeze(0)
                        with torch.no_grad():
                            out5 = model5d(x5); p5 = torch.softmax(out5, dim=1)
                            up5 = p5[0][0].item(); down5 = p5[0][1].item()
                            pred5 = "Up" if up5 > down5 else "Down"; conf5 = max(up5, down5)
                            out20 = model20d(x20); p20 = torch.softmax(out20, dim=1)
                            up20 = p20[0][0].item(); down20 = p20[0][1].item()
                            pred20 = "Up" if up20 > down20 else "Down"; conf20 = max(up20, down20)
                        if pred5 == pred20 and conf5 is not None and conf20 is not None:
                            decision = pred5
                            confidence = min(conf5, conf20)

                if decision is None or confidence < conf_th:
                    continue

                take_long = portfolio_type in ("long", "long_short") and decision == "Up"
                take_short = portfolio_type in ("short", "long_short") and decision == "Down"
                if not (take_long or take_short):
                    continue

                results.append({
                    "ticker": ticker,
                    "decision": decision,
                    "confidence": confidence,
                })
            except Exception:
                continue

        # Optionally limit to top-K by confidence
        if req.highestConfidence and req.topK and len(results) > req.topK:
            results.sort(key=lambda s: s.get("confidence", 0.0), reverse=True)
            results = results[: req.topK]

        return {"ok": True, "date": today, "signals": results}
    except Exception as e:
        return {"ok": False, "error": str(e)}

@router.post("/save-results-image")
def save_results_image(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Save a base64 data URL PNG of the results to app/log/ with provided fileName.
    Expected payload: { "fileName": "5D_(16 Sep 2025).png", "dataUrl": "data:image/png;base64,..." }
    """
    try:
        file_name = str(payload.get("fileName") or "results.png")
        data_url = payload.get("dataUrl")
        if not data_url or not isinstance(data_url, str) or "," not in data_url:
            return {"ok": False, "error": "Invalid dataUrl"}

        # Sanitize filename
        file_name = re.sub(r"[^A-Za-z0-9_().\- ]+", "", file_name).strip()
        if not file_name.lower().endswith(".png"):
            file_name += ".png"

        header, b64 = data_url.split(",", 1)
        try:
            binary = base64.b64decode(b64, validate=True)
        except Exception:
            return {"ok": False, "error": "Failed to decode base64 data"}

        current_dir = os.path.dirname(os.path.abspath(__file__))
        repo_root = os.path.normpath(os.path.join(current_dir, "..", ".."))
        log_dir = os.path.join(repo_root, "app", "log")
        os.makedirs(log_dir, exist_ok=True)
        full_path = os.path.join(log_dir, file_name)
        with open(full_path, "wb") as f:
            f.write(binary)

        # Return relative path from repo root for convenience
        rel_path = os.path.relpath(full_path, repo_root).replace("\\", "/")
        return {"ok": True, "path": rel_path}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@router.get("/logs")
def list_portfolio_logs() -> Dict[str, Any]:
    try:
        current_dir = os.path.dirname(os.path.abspath(__file__))
        repo_root = os.path.normpath(os.path.join(current_dir, "..", ".."))
        log_dir = os.path.join(repo_root, "app", "portfolio", "log")
        os.makedirs(log_dir, exist_ok=True)
        files = []
        for name in os.listdir(log_dir):
            full = os.path.join(log_dir, name)
            if not os.path.isfile(full):
                continue
            try:
                stat = os.stat(full)
                files.append({
                    "name": name,
                    "size": stat.st_size,
                    "modified": stat.st_mtime,
                    "url": f"/portfolio/logs/file/{name}",
                })
            except Exception:
                continue
        files.sort(key=lambda x: x.get("modified", 0), reverse=True)
        return {"ok": True, "files": files}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@router.get("/logs/file/{filename}")
def get_portfolio_log_file(filename: str):
    try:
        # basic sanitize
        safe_name = re.sub(r"[^A-Za-z0-9_().\- ]+", "", filename).strip()
        current_dir = os.path.dirname(os.path.abspath(__file__))
        repo_root = os.path.normpath(os.path.join(current_dir, "..", ".."))
        log_dir = os.path.join(repo_root, "app", "portfolio", "log")
        full_path = os.path.join(log_dir, safe_name)
        if not os.path.isfile(full_path):
            return {"ok": False, "error": "File not found"}
        return FileResponse(full_path, media_type="image/png", filename=safe_name)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@router.get("/interval-stats-csv")
def get_interval_stats_csv():
    try:
        current_dir = os.path.dirname(os.path.abspath(__file__))
        repo_root = os.path.normpath(os.path.join(current_dir, "..", ".."))
        stats_dir = os.path.join(repo_root, "app", "portfolio")
        stats_path = os.path.join(stats_dir, "trades_summary_by_interval.csv")
        if not os.path.isfile(stats_path):
            return {"ok": False, "error": "CSV not found"}
        return FileResponse(stats_path, media_type="text/csv", filename="trades_summary_by_interval.csv")
    except Exception as e:
        return {"ok": False, "error": str(e)}

@router.get("/cache/stats")
def get_cache_stats() -> Dict[str, Any]:
    """Get FMP cache statistics"""
    stats = cached_fmp.get_cache_stats()
    return {
        "ok": True,
        "cache_stats": stats
    }


@router.post("/cache/clear")
def clear_cache() -> Dict[str, Any]:
    """Clear FMP cache"""
    cached_fmp.clear_cache()
    return {
        "ok": True,
        "message": "Cache cleared successfully"
    }


# --------------------
# Async job endpoints
# --------------------

# In-memory job store for dev use
_JOBS: Dict[str, Dict[str, Any]] = {}
_JOBS_LOCK = threading.Lock()

def _run_portfolio_job(job_id: str, req: PortfolioRequest) -> None:
    # update status to running in shared store
    _rset(f"portfolio:job:{job_id}", {"status": "running"})
    try:
        result = run_portfolio(req)
        _rset(f"portfolio:job:{job_id}", {"status": "done", "result": result})
    except Exception as exc:
        _rset(f"portfolio:job:{job_id}", {"status": "error", "error": str(exc)})

@router.post("/jobs/start")
def start_portfolio_job(req: PortfolioRequest) -> Dict[str, Any]:
    job_id = uuid.uuid4().hex
    _rset(f"portfolio:job:{job_id}", {"status": "pending", "createdAt": datetime.utcnow().isoformat()})
    thread = threading.Thread(target=_run_portfolio_job, args=(job_id, req), daemon=True)
    thread.start()
    return {"ok": True, "jobId": job_id}

@router.get("/jobs/status/{job_id}")
def get_portfolio_job_status(job_id: str) -> Dict[str, Any]:
    job = _rget(f"portfolio:job:{job_id}")
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return {"ok": True, "status": job.get("status"), "error": job.get("error")}

@router.get("/jobs/result/{job_id}")
def get_portfolio_job_result(job_id: str) -> Dict[str, Any]:
    job = _rget(f"portfolio:job:{job_id}")
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    if job.get("status") != "done":
        raise HTTPException(status_code=409, detail="job not finished")
    return job.get("result") or {"ok": False, "error": "no result"}


