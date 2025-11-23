#!/usr/bin/env python3
"""
Backtesting engine for ML trading strategies
Simulates trading based on model predictions over historical data
"""
import sys
import os
import json
import pandas as pd
import psycopg2
import requests
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, asdict
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
import uuid
import signal

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from fmp_client import FMPClient
from predict_api import predict_with_chart
from earnings_filter import EarningsFilter

# Global model cache for warm workers (module-level, persists across function calls in same process)
_WORKER_MODEL_CACHE = {}

def _initialize_worker(model_path: str, lookback_days: int):
    """
    Worker initializer - loads model ONCE per worker process
    Model stays warm in _WORKER_MODEL_CACHE for all subsequent predictions
    Also sets global _PRELOADED_MODEL for predict_api.py to use
    """
    import sys
    import predict_api
    from predictor import load_model
    
    global _WORKER_MODEL_CACHE
    
    cache_key = f"{model_path}_{lookback_days}"
    
    if cache_key not in _WORKER_MODEL_CACHE:
        print(f"Worker {os.getpid()}: Loading model (warm cache)", file=sys.stderr)
        try:
            model = load_model(model_path, lookback_days)
            _WORKER_MODEL_CACHE[cache_key] = model
            
            # Also set global in predict_api module so predict_with_chart can use it
            predict_api._PRELOADED_MODEL = model
            
            print(f"Worker {os.getpid()}: Model loaded and cached", file=sys.stderr)
        except Exception as e:
            print(f"Worker {os.getpid()}: Failed to load model: {e}", file=sys.stderr)
            raise
    else:
        print(f"Worker {os.getpid()}: Using cached model (already warm)", file=sys.stderr)
        # Ensure predict_api has the model
        predict_api._PRELOADED_MODEL = _WORKER_MODEL_CACHE[cache_key]

def _get_external_model_id(external_api_url: str, local_model_name: str, local_model_id: int) -> Optional[int]:
    """
    Map local model ID to external model ID by matching model names
    
    Args:
        external_api_url: Base URL of external API
        local_model_name: Name of the local model
        local_model_id: Local model ID (for logging)
    
    Returns:
        External model ID if found, None otherwise
    """
    try:
        print(f"[Model Mapping] Looking up external model ID for '{local_model_name}' (local ID: {local_model_id})", file=sys.stderr)
        
        response = requests.get(
            f"{external_api_url}/api/models",
            timeout=10,
            verify=False
        )
        response.raise_for_status()
        
        data = response.json()
        models = data.get('models', [])
        
        # Find model with matching name
        for model in models:
            if model.get('name') == local_model_name and model.get('status') == 'ready':
                external_id = model.get('id')
                print(f"[Model Mapping] ✓ Found match: Local ID {local_model_id} → External ID {external_id}", file=sys.stderr)
                return external_id
        
        print(f"[Model Mapping] ✗ No matching model found on external API for '{local_model_name}'", file=sys.stderr)
        return None
        
    except Exception as e:
        print(f"[Model Mapping] ✗ Failed to query external API models: {str(e)}", file=sys.stderr)
        return None


def _call_external_api(ticker: str, as_of_date: str, lookback_days: int, external_api_url: str, model_id: Optional[int], db_url: str, model_name: Optional[str] = None) -> Dict:
    """
    Call external prediction API instead of using local model
    Maps external API response format to internal prediction format
    Automatically maps local model ID to external model ID by name
    
    NOTE: Cache checking happens in batch BEFORE workers start (see _generate_predictions_parallel_warm).
    This function only runs for cache misses, so it directly calls the external API.
    
    Args:
        model_name: Local model name for ID mapping (optional)
    """
    # Generate unique job ID for tracking
    job_id = str(uuid.uuid4())
    
    try:
        # Map local model ID to external model ID if model name provided
        external_model_id = None
        if model_id and model_name:
            external_model_id = _get_external_model_id(external_api_url, model_name, model_id)
            if not external_model_id:
                print(f"[External API] Warning: Could not map model ID, using local ID {model_id}", file=sys.stderr)
                external_model_id = model_id  # Fallback to local ID
        elif model_id:
            external_model_id = model_id  # No name provided, use local ID directly
        
        # Call external API
        print(f"[External API] Job {job_id}: Calling {ticker} @ {as_of_date}", file=sys.stderr)
        
        # Build payload - include modelId if specified
        payload = {
            "ticker": ticker,
            "asOfDate": as_of_date,
            "lookbackDays": str(lookback_days),
            "jobId": job_id  # Include job ID in request for tracking
        }
        
        if external_model_id:
            payload["modelId"] = external_model_id
        
        response = requests.post(
            f"{external_api_url}/api/predict",
            json=payload,
            timeout=90,  # 90 second timeout for full chart generation + ML inference
            verify=False  # Skip SSL verification for Replit-to-Replit communication
        )
        response.raise_for_status()
        
        print(f"[External API] Job {job_id}: Success for {ticker} @ {as_of_date}", file=sys.stderr)
        
        api_data = response.json()
        
        # External API returns flat structure: { success: bool, prediction: 'Up'/'Down', confidence: float, ... }
        api_success = api_data.get('success', False)
        
        if not api_success:
            error_msg = api_data.get('error', 'Unknown error from external API')
            print(f"[External API] Job {job_id}: Failed for {ticker} @ {as_of_date} - {error_msg}", file=sys.stderr)
            return {'ticker': ticker, 'date': as_of_date, 'result': {'success': False, 'error': error_msg}, 'cache_hit': False, 'job_id': job_id}
        
        # Map external API flat response to internal format
        result = {
            'success': True,
            'prediction': {
                'prediction': api_data.get('prediction'),
                'confidence': float(api_data.get('confidence', 0.0)),
                'up_probability': float(api_data.get('up_probability', 0.0)),
                'down_probability': float(api_data.get('down_probability', 0.0)),
                'is_high_confidence': api_data.get('is_high_confidence', float(api_data.get('confidence', 0.0)) >= 0.7)
            }
        }
        
        # Save to cache
        if model_id and db_url:
            _save_prediction_to_cache(ticker, as_of_date, model_id, result, db_url)
        
        return {'ticker': ticker, 'date': as_of_date, 'result': result, 'cache_hit': False, 'job_id': job_id}
        
    except Exception as e:
        print(f"[External API] Job {job_id}: Exception for {ticker} @ {as_of_date} - {str(e)}", file=sys.stderr)
        return {'ticker': ticker, 'date': as_of_date, 'result': {'success': False, 'error': f'External API call failed: {str(e)}'}, 'cache_hit': False, 'job_id': job_id}


def _predict_with_routing(ticker: str, as_of_date: str, lookback_days: int, model_path: str, model_id: Optional[int], db_url: str, external_api_url: Optional[str] = None, chart_path: Optional[str] = None, model_name: Optional[str] = None) -> Dict:
    """
    Route prediction to either external API or local model based on configuration
    
    Args:
        chart_path: Optional pre-cached chart path (skips generation if provided)
        model_name: Model name for external API ID mapping (optional)
    """
    if external_api_url:
        # Use external API (chart_path not used for external API)
        return _call_external_api(ticker, as_of_date, lookback_days, external_api_url, model_id, db_url, model_name)
    else:
        # Use local model (warm worker) with optional cached chart
        return _warm_worker_predict(ticker, as_of_date, lookback_days, model_path, model_id, db_url, chart_path)


def _warm_worker_predict(ticker: str, as_of_date: str, lookback_days: int, model_path: str, model_id: Optional[int], db_url: str, chart_path: Optional[str] = None) -> Dict:
    """
    Prediction function for warm workers - reuses cached model from _WORKER_MODEL_CACHE
    
    NOTE: Cache checking happens in batch BEFORE workers start (see _generate_predictions_parallel_warm).
    This function only runs for cache misses, so it directly generates predictions.
    
    Args:
        chart_path: Optional pre-cached chart path (skips generation if provided)
    """
    global _WORKER_MODEL_CACHE
    
    cache_key = f"{model_path}_{lookback_days}"
    
    # Generate prediction using warm model (cache already checked in batch)
    try:
        # The model is already loaded in _WORKER_MODEL_CACHE by the initializer
        result = predict_with_chart(ticker, as_of_date, lookback_days, model_path, chart_path, db_url)
        
        # Save to cache (connection is short-lived, happens sequentially as results complete)
        if result.get('success') and model_id and db_url:
            _save_prediction_to_cache(ticker, as_of_date, model_id, result, db_url)
        
        return {'ticker': ticker, 'date': as_of_date, 'result': result, 'cache_hit': False}
    except Exception as e:
        return {'ticker': ticker, 'date': as_of_date, 'result': {'success': False, 'error': str(e)}, 'cache_hit': False}


@dataclass
class Trade:
    """Represents a single trade"""
    ticker: str
    entryDate: str
    exitDate: str
    entryPrice: float
    exitPrice: float
    shares: int
    direction: str  # 'long' or 'short'
    pnl: float
    pnlPct: float
    confidence: float
    prediction: str
    signalDate: Optional[str] = None  # Date when prediction signal was generated
    signalDatePrice: Optional[float] = None  # Stock price on signal date (may differ from entry for next_day modes)
    batchNumber: int = 1
    isBlocked: bool = False  # True if trade was blocked (e.g., by earnings filter)
    blockReason: Optional[str] = None  # Reason why trade was blocked


@dataclass
class BacktestConfig:
    """Backtesting configuration parameters"""
    model_path: str
    tickers: List[str]
    from_date: str
    to_date: str
    holding_period_days: int
    strategy_type: str  # 'long', 'short', or 'long_short'
    confidence_threshold: float
    starting_capital: float
    max_allocation_pct: float
    multiple_batch: bool = False
    prevent_overlapping_positions: bool = False  # Skip ticker if allocation is already full
    allocation_type: str = "fixed"  # 'fixed' or 'custom'
    allocation_mode: str = "relative"  # 'relative' (% of current equity) or 'absolute' (fixed $ from initial)
    monthly_alignment: bool = False  # Align trades to calendar months (first to last trading day)
    lookback_days: int = 20  # Default lookback period for model
    custom_allocations: Optional[Dict[str, float]] = None  # Ticker -> allocation percentage mapping
    external_api_url: Optional[str] = None  # If provided, use external API instead of local model
    # Entry timing configuration
    entry_timing: str = "same_day"  # 'same_day', 'next_day_standard', or 'next_day_signal_based'
    # Parallel processing configuration
    enable_parallel_prices: bool = False  # Enable parallel price fetching
    enable_parallel_predictions: bool = False  # Enable parallel predictions
    price_workers: int = 4  # Number of workers for price fetching
    prediction_workers: int = 4  # Number of workers for predictions
    prediction_batch_size: int = 5  # Number of tickers per prediction batch
    # Earnings filter configuration
    filter_earnings_events: bool = False  # Block trades that overlap with earnings events
    # Cache bypass configuration
    bypass_prediction_cache: bool = False  # Bypass prediction cache and force fresh predictions
    bypass_chart_cache: bool = False  # Bypass chart cache and force fresh chart generation


def get_or_create_prediction(ticker: str, as_of_date: str, lookback_days: int, model_file_path: str, model_id: Optional[int] = None, bypass_cache: bool = False) -> tuple[Dict, bool]:
    """
    Check cache for existing prediction, or generate new one if not found.
    
    Args:
        ticker: Stock ticker symbol
        as_of_date: Date for prediction (YYYY-MM-DD)
        lookback_days: Lookback period for model
        model_file_path: Path to model file
        model_id: Optional model ID for cache lookup
        bypass_cache: If True, skip cache and force fresh prediction
        
    Returns:
        tuple: (prediction_result, cache_hit)
            - prediction_result: Dict with prediction data
            - cache_hit: True if from cache, False if newly generated
    """
    # If bypass requested, skip cache entirely
    if bypass_cache:
        result = predict_with_chart(ticker, as_of_date, lookback_days, model_file_path)
        return result, False
    
    # If no model_id provided, we can't check cache - generate new prediction
    if not model_id:
        result = predict_with_chart(ticker, as_of_date, lookback_days, model_file_path)
        return result, False
    
    # Get database URL once at the beginning
    db_url = os.environ.get('DATABASE_URL', '')
    if not db_url:
        # No database configured, generate new prediction
        result = predict_with_chart(ticker, as_of_date, lookback_days, model_file_path)
        return result, False
    
    try:
        # Try to get cached prediction from database
        
        conn = psycopg2.connect(db_url)
        cursor = conn.cursor()
        
        # Check for existing prediction
        cursor.execute("""
            SELECT prediction, confidence, up_probability, down_probability
            FROM predictions
            WHERE ticker = %s AND as_of_date = %s AND model_id = %s
            LIMIT 1
        """, (ticker, as_of_date, model_id))
        
        cached = cursor.fetchone()
        cursor.close()
        conn.close()
        
        if cached:
            # Cache hit! Return cached prediction
            prediction, confidence, up_prob, down_prob = cached
            return {
                'success': True,
                'prediction': {
                    'prediction': prediction,
                    'confidence': float(confidence) if confidence else 0.0,
                    'up_probability': float(up_prob) if up_prob else 0.0,
                    'down_probability': float(down_prob) if down_prob else 0.0,
                    'is_high_confidence': float(confidence) >= 0.7 if confidence else False
                }
            }, True
        
    except Exception as e:
        # If cache lookup fails, just continue to generate new prediction
        print(f"Cache lookup failed for {ticker} on {as_of_date}: {e}", file=sys.stderr)
    
    # Cache miss or error - generate new prediction (model stays warm in this process)
    result = predict_with_chart(ticker, as_of_date, lookback_days, model_file_path)
    
    # Save the new prediction to cache for future use
    if result.get('success') and result.get('prediction') and model_id:
        try:
            conn = psycopg2.connect(db_url)
            cursor = conn.cursor()
            
            prediction_data = result['prediction']
            cursor.execute("""
                INSERT INTO predictions 
                (model_id, ticker, as_of_date, prediction, confidence, up_probability, down_probability)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
            """, (
                model_id,
                ticker,
                as_of_date,
                prediction_data.get('prediction'),
                str(prediction_data.get('confidence', 0.0)),
                str(prediction_data.get('up_probability', 0.0)),
                str(prediction_data.get('down_probability', 0.0))
            ))
            
            conn.commit()
            cursor.close()
            conn.close()
            print(f"Saved prediction to cache: {ticker} on {as_of_date}", file=sys.stderr)
        except Exception as save_error:
            # If save fails, just log it - don't break the backtest
            print(f"Failed to save prediction to cache: {save_error}", file=sys.stderr)
    
    return result, False


class BacktestEngine:
    """Main backtesting engine"""
    
    def __init__(self, config: BacktestConfig, model_id: Optional[int] = None, backtest_id: Optional[int] = None, model_name: Optional[str] = None):
        self.config = config
        self.model_id = model_id  # For cache lookup
        self.model_name = model_name  # For external API model ID mapping
        self.backtest_id = backtest_id  # For progress tracking
        self.fmp_client = FMPClient()
        self.trades: List[Trade] = []
        self.equity_history: List[Dict] = []
        self.current_equity = config.starting_capital
        self.active_positions: List[Dict] = []  # Track active positions with their exit dates
        self.max_aum_deployed_pct = 0.0  # Track maximum % of AUM deployed during backtest
        self.cache_hits = 0  # Track cache performance
        self.cache_misses = 0
        self.external_api_calls = 0  # Track external API job count
        # Parallel processing statistics
        self.parallel_price_time = 0.0
        self.sequential_prediction_time = 0.0
        self.price_cache_hits = 0
        self.price_cache_misses = 0
        # Persistent worker pool for warm predictions
        self._worker_pool = None
        # Signal handling - interruption flag
        self._interrupted = False
        self._interrupted_message = None
        # Failed predictions tracking
        self.failed_predictions: List[Dict] = []
        # Fixed allocation amounts for absolute mode (calculated once from initial capital)
        self.fixed_allocations: Dict[str, float] = {}
        self._calculate_fixed_allocations()
        # Earnings filter (initialize if enabled)
        self.earnings_filter: Optional[EarningsFilter] = None
        self.earnings_blocked_count = 0  # Track how many trades were blocked by earnings
        self.earnings_filter_requested = self.config.filter_earnings_events  # Track original intent
        if self.config.filter_earnings_events:
            try:
                print(f"[Earnings Filter] Initializing...", file=sys.stderr)
                self.earnings_filter = EarningsFilter()
                print(f"[Earnings Filter] ✅ Initialized successfully", file=sys.stderr)
            except Exception as e:
                print(f"\n{'='*60}", file=sys.stderr)
                print(f"[Earnings Filter] ❌ INITIALIZATION FAILED", file=sys.stderr)
                print(f"Error: {e}", file=sys.stderr)
                print(f"Earnings filtering will be DISABLED for this backtest", file=sys.stderr)
                print(f"{'='*60}\n", file=sys.stderr)
                self.config.filter_earnings_events = False
                self.earnings_filter = None
    
    def _calculate_fixed_allocations(self):
        """
        Calculate fixed dollar allocation amounts for each ticker based on initial capital.
        Only used when allocation_mode is 'absolute'.
        """
        if self.config.allocation_mode != "absolute":
            return
        
        # Calculate fixed allocation for each ticker
        for ticker in self.config.tickers:
            allocation_pct = self._get_allocation_pct_for_ticker(ticker)
            fixed_amount = self.config.starting_capital * (allocation_pct / 100.0)
            self.fixed_allocations[ticker] = fixed_amount
            print(f"Fixed allocation for {ticker}: ${fixed_amount:,.2f} ({allocation_pct}% of ${self.config.starting_capital:,.2f})", file=sys.stderr)
    
    def _calculate_current_aum_deployed_pct(self) -> float:
        """
        Calculate the current percentage of AUM deployed in active positions.
        Uses absolute position notionals so both long and short positions are counted.
        Returns 0 if no active positions.
        """
        if not self.active_positions or self.config.starting_capital == 0:
            return 0.0
        
        total_deployed = sum(
            abs(position['shares']) * position['entry_price']
            for position in self.active_positions
        )
        
        return (total_deployed / self.config.starting_capital) * 100.0
    
    def _calculate_up_prediction_pct(self, all_predictions: Optional[List[str]] = None) -> float:
        """
        Calculate the percentage of "Up" predictions out of all predictions made for the universe.
        
        Args:
            all_predictions: List of prediction strings ('Up' or 'Down') for all tickers in universe
        
        Returns:
            Percentage of Up predictions (0-100)
        """
        if not all_predictions or len(all_predictions) == 0:
            return 0.0
        
        up_count = sum(
            1 for pred in all_predictions
            if pred.lower() == 'up'
        )
        
        return (up_count / len(all_predictions)) * 100.0
    
    def _update_progress(self, progress_pct: int):
        """Update backtest progress and live data in database"""
        if not self.backtest_id:
            return
        
        db_url = os.environ.get('DATABASE_URL', '')
        if not db_url:
            return
        
        try:
            conn = psycopg2.connect(db_url)
            cursor = conn.cursor()
            
            # Prepare live data with equity curve and recent trades
            live_data = {
                'currentEquity': float(self.current_equity),
                'equityPoints': [
                    {'date': point['date'], 'equity': float(point['equity'])} 
                    for point in self.equity_history[-100:]  # Last 100 points for live chart
                ],
                'recentTrades': [
                    {
                        'ticker': t.ticker,
                        'entryDate': t.entryDate,
                        'exitDate': t.exitDate,
                        'pnl': float(t.pnl),
                        'pnlPct': float(t.pnlPct),
                        'direction': t.direction
                    }
                    for t in self.trades[-30:]  # Last 30 trades
                ],
                'totalTrades': len(self.trades),
                'activePositions': len(self.active_positions)
            }
            
            cursor.execute("""
                UPDATE backtests
                SET progress = %s,
                    live_data = %s
                WHERE id = %s
            """, (progress_pct, json.dumps(live_data), self.backtest_id))
            
            conn.commit()
            cursor.close()
            conn.close()
            print(f"Progress updated: {progress_pct}%", file=sys.stderr)
        except Exception as e:
            print(f"Failed to update progress: {e}", file=sys.stderr)
    
    def _handle_signal(self, signum, frame):
        """Signal handler for graceful shutdown"""
        signal_name = signal.Signals(signum).name
        print(f"\n[SIGNAL] Received {signal_name} - initiating graceful shutdown", file=sys.stderr)
        self._interrupted = True
        self._interrupted_message = f"Interrupted by system signal {signal_name}"
    
    def _mark_interrupted(self, message: str):
        """Mark backtest as interrupted in database"""
        if not self.backtest_id:
            return
        
        db_url = os.environ.get('DATABASE_URL', '')
        if not db_url:
            return
        
        try:
            conn = psycopg2.connect(db_url)
            cursor = conn.cursor()
            
            # Use last known progress from equity history
            last_progress = self.equity_history[-1]['progress'] if self.equity_history else 0
            
            cursor.execute("""
                UPDATE backtests
                SET status = 'failed',
                    progress = %s
                WHERE id = %s
            """, (last_progress, self.backtest_id))
            
            conn.commit()
            cursor.close()
            conn.close()
            print(f"[INTERRUPTED] Backtest marked as failed at {last_progress}% progress: {message}", file=sys.stderr)
        except Exception as e:
            print(f"Failed to mark backtest as interrupted: {e}", file=sys.stderr)
    
    def _generate_monthly_trading_dates(self, start_date: datetime, end_date: datetime) -> List[Tuple[datetime, datetime]]:
        """
        Generate monthly trading date pairs (entry, exit) aligned to calendar months
        Entry = first trading day of month (Mon-Fri)
        Exit = last trading day of month (Mon-Fri)
        
        Args:
            start_date: Backtest start date
            end_date: Backtest end date
            
        Returns:
            List of (entry_date, exit_date) tuples
        """
        from calendar import monthrange
        
        trading_dates = []
        current_date = start_date.replace(day=1)  # Start of first month
        
        while current_date <= end_date:
            # Get first and last day of this month
            year = current_date.year
            month = current_date.month
            _, last_day = monthrange(year, month)
            
            # Entry date: first trading day of month (skip weekends)
            entry_date = current_date.replace(day=1)
            while entry_date.weekday() >= 5:  # 5=Saturday, 6=Sunday
                entry_date += timedelta(days=1)
            
            # Exit date: last trading day of month (skip weekends)
            exit_date = current_date.replace(day=last_day)
            while exit_date.weekday() >= 5:  # 5=Saturday, 6=Sunday
                exit_date -= timedelta(days=1)
            
            # Only add if both entry and exit are within backtest range
            if entry_date >= start_date and exit_date <= end_date:
                trading_dates.append((entry_date, exit_date))
            
            # Move to next month
            if month == 12:
                current_date = current_date.replace(year=year + 1, month=1, day=1)
            else:
                current_date = current_date.replace(month=month + 1, day=1)
        
        return trading_dates
    
    def _get_allocation_pct_for_ticker(self, ticker: str) -> float:
        """
        Get the allocation percentage for a specific ticker
        
        Args:
            ticker: Ticker symbol
            
        Returns:
            Allocation percentage (0-100)
        """
        if self.config.allocation_type == "custom" and self.config.custom_allocations:
            return self.config.custom_allocations.get(ticker, self.config.max_allocation_pct)
        return self.config.max_allocation_pct
    
    def _execute_single_batch_trade(self, ticker: str, signal_date_str: str, entry_date_str: str, exit_date_str: str,
                                    signal_date_price: float, entry_price: float, exit_price: float, shares: int,
                                    trade_direction: str, confidence: float, pred_direction: str):
        """
        Execute a single batch trade and update equity.
        Helper method to avoid code duplication.
        """
        # Calculate P&L
        if trade_direction == 'long':
            pnl = (exit_price - entry_price) * shares
        else:  # short
            pnl = (entry_price - exit_price) * shares
        
        pnl_pct = (pnl / (entry_price * shares)) * 100
        
        # Create trade record
        trade = Trade(
            ticker=ticker,
            signalDate=signal_date_str,
            entryDate=entry_date_str,
            exitDate=exit_date_str,
            signalDatePrice=signal_date_price,
            entryPrice=entry_price,
            exitPrice=exit_price,
            shares=shares,
            direction=trade_direction,
            pnl=pnl,
            pnlPct=pnl_pct,
            confidence=confidence,
            prediction=pred_direction,
            batchNumber=1
        )
        
        self.trades.append(trade)
        self.current_equity += pnl
        
        position_value = shares * entry_price
        print(f"Trade executed: {ticker} {trade_direction} {shares} shares @ ${entry_price:.2f} -> ${exit_price:.2f} (${position_value:,.2f}), P&L: ${pnl:.2f} ({pnl_pct:.2f}%)", file=sys.stderr)
    
    def _get_current_allocation_for_ticker(self, ticker: str) -> float:
        """
        Calculate current capital allocation for a specific ticker (from active positions)
        
        Args:
            ticker: Ticker symbol
            
        Returns:
            Current dollar amount allocated to this ticker
        """
        total_allocated = 0.0
        for position in self.active_positions:
            if position['ticker'] == ticker:
                total_allocated += position['shares'] * position['entry_price']
        return total_allocated
    
    def _is_allocation_full_for_ticker(self, ticker: str, available_budget: float) -> bool:
        """
        Check if allocation is already full for a ticker
        
        Args:
            ticker: Ticker symbol
            available_budget: Current available budget
            
        Returns:
            True if allocation is full, False otherwise
        """
        if not self.config.prevent_overlapping_positions:
            return False
        
        # Get max allocation for this ticker
        if self.config.allocation_mode == "absolute":
            # Use fixed dollar amount calculated from initial capital
            max_position_value = self.fixed_allocations.get(ticker, 0)
        else:
            # Use percentage of available budget (relative mode)
            allocation_pct = self._get_allocation_pct_for_ticker(ticker)
            max_position_value = available_budget * (allocation_pct / 100.0)
        
        # Get current allocation for this ticker
        current_allocation = self._get_current_allocation_for_ticker(ticker)
        
        # If current allocation is already at or above max, it's full
        return current_allocation >= max_position_value
    
    def _parallel_prefetch_prices(self, trading_dates: List, tickers: List[str]) -> Dict[Tuple[str, str], Optional[float]]:
        """
        Phase 1: Pre-fetch all required prices in parallel
        
        Args:
            trading_dates: List of datetime objects or (entry_date, exit_date) tuples
            tickers: List of ticker symbols
            
        Returns:
            Dict mapping (ticker, date) -> close price
        """
        if not self.config.enable_parallel_prices:
            return {}
        
        print(f"DEBUG: Starting parallel price pre-fetch for {len(tickers)} tickers × {len(trading_dates)} dates", file=sys.stderr)
        start_time = time.time()
        
        # Collect all (ticker, date) pairs needed
        price_requests = []
        for date_item in trading_dates:
            # Handle both monthly alignment mode (tuples) and regular mode (single dates)
            if isinstance(date_item, tuple):
                entry_date, exit_date = date_item
                dates = [entry_date, exit_date]
            else:
                # Regular mode: entry date and calculated exit date
                entry_date = date_item
                exit_date = entry_date + timedelta(days=self.config.holding_period_days)
                dates = [entry_date, exit_date]
            
            for date in dates:
                date_str = date.strftime('%Y-%m-%d')
                for ticker in tickers:
                    price_requests.append((ticker, date_str))
        
        # Batch check cache
        cached_prices = self.fmp_client.batch_check_price_cache(price_requests)
        
        # Identify cache misses
        cache_misses = [(ticker, date) for (ticker, date), price in cached_prices.items() if price is None]
        self.price_cache_hits = sum(1 for price in cached_prices.values() if price is not None)
        self.price_cache_misses = len(cache_misses)
        
        print(f"DEBUG: Price cache: {self.price_cache_hits} hits, {self.price_cache_misses} misses", file=sys.stderr)
        
        # Group misses by ticker with date ranges
        ticker_ranges = {}
        for ticker, date in cache_misses:
            if ticker not in ticker_ranges:
                ticker_ranges[ticker] = []
            ticker_ranges[ticker].append(date)
        
        # Create fetch requests (ticker, min_date, max_date)
        fetch_requests = []
        for ticker, dates in ticker_ranges.items():
            min_date = min(dates)
            max_date = max(dates)
            # Expand range slightly to ensure we get all needed dates
            start_date = (pd.to_datetime(min_date) - timedelta(days=7)).strftime('%Y-%m-%d')
            end_date = (pd.to_datetime(max_date) + timedelta(days=7)).strftime('%Y-%m-%d')
            fetch_requests.append((ticker, start_date, end_date))
        
        # Fetch missing prices in parallel
        if fetch_requests:
            fetched_prices = self.fmp_client.parallel_fetch_prices(fetch_requests, self.config.price_workers)
            # Merge fetched prices with cached
            cached_prices.update(fetched_prices)
        
        self.parallel_price_time = time.time() - start_time
        print(f"DEBUG: Parallel price pre-fetch completed in {self.parallel_price_time:.2f}s", file=sys.stderr)
        
        return cached_prices
    
    def _generate_predictions_parallel_warm(self, ticker_date_pairs: List[Tuple[str, str]]) -> Dict[Tuple[str, str], Dict]:
        """
        Generate predictions in parallel using persistent warm worker pool
        Workers load model ONCE and keep it in memory across ALL predictions throughout backtest
        
        Uses batch cache checking to avoid database connection saturation:
        1. Batch check cache for ALL predictions in ONE query (avoids 50 simultaneous connections)
        2. Return cached results immediately
        3. Only run workers for cache misses
        
        Args:
            ticker_date_pairs: List of (ticker, date) tuples needing predictions
            
        Returns:
            Dict mapping (ticker, date) -> prediction result
        """
        print(f"DEBUG: Starting parallel predictions (warm workers) for {len(ticker_date_pairs)} ticker/date pairs", file=sys.stderr)
        start_time = time.time()
        
        predictions = {}
        db_url = os.environ.get('DATABASE_URL', '')
        
        if not self._worker_pool:
            print(f"ERROR: Worker pool not initialized!", file=sys.stderr)
            return {}
        
        # STEP 1: Batch check cache for ALL predictions (single DB query) - unless bypassed
        cached_results = {}
        if not self.config.bypass_prediction_cache:
            cached_results = _batch_check_prediction_cache(ticker_date_pairs, self.model_id, db_url)
            
            if cached_results:
                print(f"DEBUG: Batch cache check found {len(cached_results)}/{len(ticker_date_pairs)} cached predictions", file=sys.stderr)
                for (ticker, date), result in cached_results.items():
                    predictions[(ticker, date)] = result
                    predictions[(ticker, date)]['_from_cache'] = True
                    self.cache_hits += 1
        else:
            print(f"DEBUG: Prediction cache BYPASSED - forcing fresh predictions", file=sys.stderr)
        
        # STEP 2: Identify cache misses that need workers
        cache_misses = [(ticker, date) for ticker, date in ticker_date_pairs if (ticker, date) not in predictions]
        
        if not cache_misses:
            print(f"DEBUG: All predictions served from cache! No workers needed.", file=sys.stderr)
            self.sequential_prediction_time = time.time() - start_time
            return predictions
        
        print(f"DEBUG: Running workers for {len(cache_misses)} cache misses", file=sys.stderr)
        
        # STEP 2.5: Batch check chart cache for cache misses (reuse charts across models) - unless bypassed
        cached_charts = {}
        if not self.config.bypass_chart_cache:
            cached_charts = _batch_check_chart_cache(cache_misses, self.config.lookback_days, db_url)
            if cached_charts:
                print(f"DEBUG: Chart cache: Found {len(cached_charts)}/{len(cache_misses)} cached charts", file=sys.stderr)
        else:
            print(f"DEBUG: Chart cache BYPASSED - forcing fresh chart generation", file=sys.stderr)
        
        try:
            # STEP 3: Submit prediction tasks ONLY for cache misses (with cached chart paths if available)
            future_to_ticker_date = {
                self._worker_pool.submit(
                    _predict_with_routing,
                    ticker, date, self.config.lookback_days, self.config.model_path, self.model_id, db_url, 
                    self.config.external_api_url, cached_charts.get((ticker, date)), self.model_name
                ): (ticker, date)
                for ticker, date in cache_misses
            }
            
            # Collect results as they complete with timeout to prevent infinite hangs
            # Since workers run in PARALLEL, timeout is based on slowest single prediction, not sum
            # External API: Can take 20-40s per prediction with network latency
            # Local model: Can take 60-90s per batch due to chart generation + ML inference
            # Use generous timeout to avoid false positives, but still prevent infinite hangs
            if self.config.external_api_url:
                batch_timeout = 240  # 4 minutes for external API (generous for network issues)
            else:
                batch_timeout = 240  # 4 minutes for local models (chart gen + inference)
            print(f"DEBUG: Batch timeout set to {batch_timeout}s (parallel workers)", file=sys.stderr)
            
            try:
                for future in as_completed(future_to_ticker_date, timeout=batch_timeout):
                    ticker, date = future_to_ticker_date[future]
                    try:
                        # Get result with additional timeout
                        result_dict = future.result(timeout=30)
                        predictions[(ticker, date)] = result_dict['result']
                        
                        # Track misses and external API calls (cache hits already tracked in batch check)
                        self.cache_misses += 1
                        # Track if this was an external API call
                        if 'job_id' in result_dict:
                            self.external_api_calls += 1
                            
                    except Exception as e:
                        print(f"ERROR in warm worker for {ticker} on {date}: {e}", file=sys.stderr)
                        predictions[(ticker, date)] = {'success': False, 'error': str(e)}
            
            except TimeoutError:
                print(f"\n{'='*60}", file=sys.stderr)
                print(f"!!! WORKER POOL TIMEOUT - Some predictions did not complete in time !!!", file=sys.stderr)
                print(f"{'='*60}", file=sys.stderr)
                total_completed = len([p for p in predictions.values() if p.get('success', False)])
                print(f"Completed {total_completed}/{len(ticker_date_pairs)} predictions before timeout", file=sys.stderr)
                # Cancel any remaining futures
                for future in future_to_ticker_date:
                    if not future.done():
                        future.cancel()
                print(f"{'='*60}\n", file=sys.stderr)
                # Return partial results rather than failing completely
        
        except Exception as e:
            print(f"\n{'='*60}", file=sys.stderr)
            print(f"!!! WARM WORKER POOL FAILED - FALLING BACK TO SEQUENTIAL !!!", file=sys.stderr)
            print(f"{'='*60}", file=sys.stderr)
            print(f"Error: {e}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
            print(f"{'='*60}\n", file=sys.stderr)
            return {}
        
        self.sequential_prediction_time = time.time() - start_time
        rate = len(ticker_date_pairs) / self.sequential_prediction_time if self.sequential_prediction_time > 0 else 0
        
        # Calculate cache statistics for this batch
        batch_cache_hits = sum(1 for result in predictions.values() if result.get('_from_cache', False))
        batch_cache_misses = len(predictions) - batch_cache_hits
        cache_hit_rate = (batch_cache_hits / len(predictions) * 100) if predictions else 0
        
        print(f"DEBUG: Parallel warm predictions completed in {self.sequential_prediction_time:.2f}s ({rate:.1f} predictions/sec)", file=sys.stderr)
        print(f"DEBUG: Prediction cache: {batch_cache_hits}/{len(predictions)} hits ({cache_hit_rate:.1f}%)", file=sys.stderr)
        
        return predictions
    
    def _generate_equity_chart(self, backtest_id: int, performance: Dict, ticker_list: List[str]) -> Optional[str]:
        """
        Generate equity curve chart and return the relative path
        
        Args:
            backtest_id: Backtest ID for naming the chart file
            performance: Performance dictionary containing equity history and benchmarks
            ticker_list: List of tickers for the chart title
            
        Returns:
            Relative chart path (e.g., 'charts/backtest_123_equity.png') or None if generation fails
        """
        try:
            import subprocess
            import tempfile
            
            # Ensure charts directory exists
            charts_dir = os.path.join(os.getcwd(), 'uploads/charts')
            os.makedirs(charts_dir, exist_ok=True)
            
            # Construct output path
            output_path = os.path.join(charts_dir, f'backtest_{backtest_id}_equity.png')
            
            # Prepare chart data
            ticker_list_str = ', '.join(ticker_list)
            chart_data = {
                'equity_history': performance.get('equityHistory', []),
                'output_path': output_path,
                'ticker_list_str': ticker_list_str,
                'spy_benchmark': performance.get('spyBenchmark'),
                'qqq_benchmark': performance.get('qqqBenchmark')
            }
            
            # Write data to temp file to avoid E2BIG error
            with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as temp_file:
                json.dump(chart_data, temp_file)
                temp_file_path = temp_file.name
            
            print(f"Generating equity chart for backtest {backtest_id}...", file=sys.stderr)
            
            # Call generate_equity_chart.py with temp file path
            script_path = os.path.join(os.path.dirname(__file__), 'generate_equity_chart.py')
            result = subprocess.run(
                ['python3', script_path, temp_file_path],
                capture_output=True,
                text=True,
                timeout=60
            )
            
            if result.returncode == 0:
                try:
                    chart_result = json.loads(result.stdout.strip())
                    if chart_result.get('success') and chart_result.get('chart_path'):
                        # Convert absolute path to relative path
                        relative_path = chart_result['chart_path'].replace(os.getcwd() + '/', '')
                        relative_path = relative_path.replace('uploads/', '')  # Remove 'uploads/' prefix
                        print(f"✓ Chart generated successfully: {relative_path}", file=sys.stderr)
                        return relative_path
                    else:
                        print(f"✗ Chart generation failed: {chart_result.get('error', 'Unknown error')}", file=sys.stderr)
                        return None
                except json.JSONDecodeError as e:
                    print(f"✗ Failed to parse chart generation output: {e}", file=sys.stderr)
                    print(f"Stdout: {result.stdout}", file=sys.stderr)
                    return None
            else:
                print(f"✗ Chart generation process failed with code {result.returncode}", file=sys.stderr)
                print(f"Stderr: {result.stderr}", file=sys.stderr)
                return None
                
        except Exception as e:
            print(f"✗ Exception during chart generation: {e}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
            return None
        
    def run_backtest(self) -> Dict:
        """
        Execute the backtest simulation
        
        Returns:
            Dictionary with trades and performance metrics
        """
        # Log processing configuration at startup
        print(f"\n{'='*60}", file=sys.stderr)
        print(f"=== BACKTEST CONFIGURATION ===", file=sys.stderr)
        print(f"{'='*60}", file=sys.stderr)
        
        # PREDICTION MODE - CRITICAL INFO
        if self.config.external_api_url:
            print(f"🌐 PREDICTION MODE: EXTERNAL API", file=sys.stderr)
            print(f"   URL: {self.config.external_api_url}", file=sys.stderr)
            print(f"   ⚠️  Local model will NOT be used", file=sys.stderr)
        else:
            print(f"🤖 PREDICTION MODE: LOCAL MODEL", file=sys.stderr)
            print(f"   Path: {self.config.model_path}", file=sys.stderr)
            print(f"   ⚠️  External API is NOT configured", file=sys.stderr)
        
        print(f"\nParallel Price Fetching: {'ENABLED' if self.config.enable_parallel_prices else 'DISABLED'}", file=sys.stderr)
        print(f"  - Workers: {self.config.price_workers if self.config.enable_parallel_prices else 'N/A'}", file=sys.stderr)
        print(f"Parallel Predictions (Warm Workers): {'ENABLED' if self.config.enable_parallel_predictions else 'DISABLED'}", file=sys.stderr)
        if self.config.enable_parallel_predictions:
            print(f"  - Workers: {self.config.prediction_workers}", file=sys.stderr)
            print(f"  - Batch Size: {self.config.prediction_batch_size}", file=sys.stderr)
            print(f"  - Strategy: FRESH worker pool per period (prevents resource accumulation across periods)", file=sys.stderr)
        
        print(f"\n🛡️  EARNINGS FILTER: {'ENABLED' if self.config.filter_earnings_events else 'DISABLED'}", file=sys.stderr)
        if self.config.filter_earnings_events:
            if self.earnings_filter:
                print(f"   ✅ Filter initialized successfully", file=sys.stderr)
                print(f"   ⚠️  Trades overlapping with earnings will be BLOCKED", file=sys.stderr)
            else:
                print(f"   ❌ Filter initialization FAILED", file=sys.stderr)
                print(f"   ⚠️  Earnings filtering is NOT active despite being enabled", file=sys.stderr)
        else:
            print(f"   ℹ️  All trades will be executed regardless of earnings dates", file=sys.stderr)
        
        print(f"{'='*60}\n", file=sys.stderr)
        
        try:
            # Run the backtest
            if self.config.multiple_batch:
                result = self._run_multiple_batch_backtest()
            else:
                result = self._run_single_batch_backtest()
            
            return result
                
        except Exception as e:
            return {
                'success': False,
                'error': str(e),
                'trades': [],
                'performance': {}
            }
    
    def _run_single_batch_backtest(self) -> Dict:
        """
        Execute single batch backtest (original behavior)
        Creates one batch of positions at intervals of holding_period_days
        """
        # Parse dates
        start_date = pd.to_datetime(self.config.from_date)
        end_date = pd.to_datetime(self.config.to_date)
        
        # Initialize equity tracking (no predictions made yet at start)
        self.equity_history.append({
            'date': start_date.strftime('%Y-%m-%d'),
            'equity': self.current_equity,
            'aumDeployedPct': self._calculate_current_aum_deployed_pct(),
            'upPredictionPct': 0.0  # No predictions made yet
        })
        
        # Generate trading dates
        trading_dates = []
        
        if self.config.monthly_alignment:
            # Reset to 1st of each month (or first trading day)
            current_month_start = start_date.replace(day=1)
            
            while current_month_start <= end_date:
                # Start from 1st of this month (or first trading day if weekend)
                month_date = current_month_start
                while month_date.weekday() >= 5:  # Skip weekends
                    month_date += timedelta(days=1)
                
                # Clamp to start_date if this is the first month and we're before the start
                if month_date < start_date:
                    month_date = start_date
                    # Re-apply weekend skip after clamping
                    while month_date.weekday() >= 5:  # Skip weekends
                        month_date += timedelta(days=1)
                
                # Generate dates within this month
                while month_date <= end_date:
                    # Check if we're still in the same month
                    if month_date.month != current_month_start.month or month_date.year != current_month_start.year:
                        break
                    
                    trading_dates.append(month_date)
                    month_date += timedelta(days=self.config.holding_period_days)
                
                # Move to next month
                if current_month_start.month == 12:
                    current_month_start = current_month_start.replace(year=current_month_start.year + 1, month=1, day=1)
                else:
                    current_month_start = current_month_start.replace(month=current_month_start.month + 1, day=1)
        else:
            # Regular mode: continuous stepping by holding_period_days
            current_date = start_date
            while current_date <= end_date:
                trading_dates.append(current_date)
                current_date += timedelta(days=self.config.holding_period_days)
        
        print(f"Backtesting {len(self.config.tickers)} tickers over {len(trading_dates)} periods", file=sys.stderr)
        
        # Initialize progress
        self._update_progress(0)
        
        # Phase 1: Parallel price pre-fetching (if enabled)
        prefetched_prices = {}
        if self.config.enable_parallel_prices:
            try:
                prefetched_prices = self._parallel_prefetch_prices(trading_dates, self.config.tickers)
                self._update_progress(15)  # Price pre-fetching complete
            except Exception as e:
                print(f"WARNING: Parallel price fetching failed, falling back to sequential: {e}", file=sys.stderr)
                self.config.enable_parallel_prices = False
        
        # Process each trading date
        for date_idx, date_item in enumerate(trading_dates):
            # Check for interruption signal
            if self._interrupted:
                print(f"\n[INTERRUPTED] Stopping backtest at period {date_idx + 1}/{len(trading_dates)}", file=sys.stderr)
                self._mark_interrupted(self._interrupted_message or "Interrupted during execution")
                # Gracefully shutdown worker pool if exists
                if self._worker_pool:
                    print(f"[INTERRUPTED] Shutting down worker pool", file=sys.stderr)
                    self._worker_pool.shutdown(wait=False, cancel_futures=True)
                    self._worker_pool = None
                return {
                    'success': False,
                    'error': self._interrupted_message or "Backtest interrupted",
                    'trades': self.trades,
                    'performance': self._calculate_performance()
                }
            
            # Update progress (15% to 90% based on dates processed)
            progress = 15 + int(75 * (date_idx / len(trading_dates)))
            self._update_progress(progress)
            
            # Signal date is the current trading date
            signal_date = date_item
            signal_date_str = signal_date.strftime('%Y-%m-%d')
            
            # Calculate actual entry and exit dates based on entry_timing setting
            if self.config.entry_timing == "same_day":
                # Traditional: Entry on signal day, exit = entry + holding period
                entry_date = signal_date
                exit_date = entry_date + timedelta(days=self.config.holding_period_days)
            elif self.config.entry_timing == "next_day_standard":
                # Realistic: Entry day after signal, exit = entry + holding period
                entry_date = signal_date + timedelta(days=1)
                exit_date = entry_date + timedelta(days=self.config.holding_period_days)
            elif self.config.entry_timing == "next_day_signal_based":
                # Alternative: Entry day after signal, exit = signal + holding period (shorter actual hold)
                entry_date = signal_date + timedelta(days=1)
                exit_date = signal_date + timedelta(days=self.config.holding_period_days)
            else:
                # Fallback to same_day if invalid value
                entry_date = signal_date
                exit_date = entry_date + timedelta(days=self.config.holding_period_days)
            
            entry_date_str = entry_date.strftime('%Y-%m-%d')
            exit_date_str = exit_date.strftime('%Y-%m-%d')
            
            # Skip if exit date is beyond backtest range
            if exit_date > end_date:
                print(f"Skipping {entry_date_str} - exit date {exit_date_str} beyond backtest range", file=sys.stderr)
                break
            
            # Skip if monthly alignment is enabled and exit crosses into different month
            if self.config.monthly_alignment:
                if exit_date.month != entry_date.month or exit_date.year != entry_date.year:
                    print(f"Skipping {entry_date_str} - exit date {exit_date_str} crosses into different month (monthly alignment enabled)", file=sys.stderr)
                    continue
            
            print(f"\nProcessing period {date_idx + 1}/{len(trading_dates)}: Signal={signal_date_str}, Entry={entry_date_str}, Exit={exit_date_str} (timing: {self.config.entry_timing})", file=sys.stderr)
            
            # Create fresh worker pool for this period
            if self.config.enable_parallel_predictions:
                # Reduce workers in production to avoid IO errors
                is_production = os.environ.get('REPL_DEPLOYMENT') == '1'
                actual_workers = 1 if is_production else self.config.prediction_workers
                
                print(f"DEBUG: Creating fresh worker pool for period {date_idx + 1} with {actual_workers} workers (production: {is_production})", file=sys.stderr)
                
                # Retry logic for production environments
                max_retries = 3 if is_production else 1
                for attempt in range(max_retries):
                    try:
                        if self.config.external_api_url:
                            print(f"DEBUG: Using external API - no model loading needed", file=sys.stderr)
                            self._worker_pool = ProcessPoolExecutor(
                                max_workers=actual_workers
                            )
                        else:
                            print(f"DEBUG: Using local model - initializing warm workers (attempt {attempt + 1}/{max_retries})", file=sys.stderr)
                            self._worker_pool = ProcessPoolExecutor(
                                max_workers=actual_workers,
                                initializer=_initialize_worker,
                                initargs=(self.config.model_path, self.config.lookback_days)
                            )
                        break  # Success, exit retry loop
                    except OSError as e:
                        if attempt < max_retries - 1:
                            wait_time = 2 ** attempt  # Exponential backoff: 1s, 2s, 4s
                            print(f"WARNING: Worker pool creation failed (attempt {attempt + 1}): {e}", file=sys.stderr)
                            print(f"Retrying in {wait_time} seconds...", file=sys.stderr)
                            time.sleep(wait_time)
                        else:
                            print(f"ERROR: Failed to create worker pool after {max_retries} attempts: {e}", file=sys.stderr)
                            print(f"Falling back to SEQUENTIAL processing (slower but more reliable)", file=sys.stderr)
                            self.config.enable_parallel_predictions = False
                            self._worker_pool = None
                    except Exception as e:
                        print(f"ERROR: Failed to create worker pool: {e}", file=sys.stderr)
                        self.config.enable_parallel_predictions = False
                        self._worker_pool = None
                        break
            
            # Generate predictions in parallel (if enabled), otherwise sequential
            predictions_dict = {}
            if self.config.enable_parallel_predictions:
                # Collect all ticker/date pairs for this period
                # IMPORTANT: Use signal_date for predictions (the day the signal was generated)
                ticker_date_pairs = [(ticker, signal_date_str) for ticker in self.config.tickers]
                
                # Generate all predictions in parallel with warm workers
                try:
                    predictions_dict = self._generate_predictions_parallel_warm(ticker_date_pairs)
                    # Check if generation actually returned results
                    if not predictions_dict and len(ticker_date_pairs) > 0:
                        print(f"\n>>> WARNING: Warm worker prediction returned EMPTY results", file=sys.stderr)
                        print(f">>> Disabling parallel predictions and using SEQUENTIAL mode", file=sys.stderr)
                        print(f">>> This will be MUCH slower - expect ~90 seconds per prediction\n", file=sys.stderr)
                        self.config.enable_parallel_predictions = False
                except Exception as e:
                    print(f"\n>>> WARNING: Parallel predictions EXCEPTION caught in caller: {e}", file=sys.stderr)
                    print(f">>> Disabling parallel predictions\n", file=sys.stderr)
                    self.config.enable_parallel_predictions = False
            
            # Phase 1: Collect all qualifying trades for this date
            qualifying_trades = []
            all_period_predictions = []  # Track ALL predictions made for universe
            
            for ticker in self.config.tickers:
                try:
                    # Get prediction from parallel batch or generate sequentially
                    # IMPORTANT: Use signal_date_str for predictions (the day the signal was generated)
                    if (ticker, signal_date_str) in predictions_dict:
                        prediction_result = predictions_dict[(ticker, signal_date_str)]
                        cache_hit = False  # Already tracked in parallel processing
                    else:
                        # Fallback to sequential if parallel didn't run
                        prediction_result, cache_hit = get_or_create_prediction(
                            ticker=ticker,
                            as_of_date=signal_date_str,
                            lookback_days=self.config.lookback_days,
                            model_file_path=self.config.model_path,
                            model_id=self.model_id,
                            bypass_cache=self.config.bypass_prediction_cache
                        )
                        
                        # Track cache performance
                        if cache_hit:
                            self.cache_hits += 1
                        else:
                            self.cache_misses += 1
                    
                    # If external API failed, fallback to local model
                    if not prediction_result.get('success') and self.config.external_api_url:
                        print(f"⚠️  External API failed for {ticker} on {signal_date_str}, falling back to local model", file=sys.stderr)
                        prediction_result, cache_hit = get_or_create_prediction(
                            ticker=ticker,
                            as_of_date=signal_date_str,
                            lookback_days=self.config.lookback_days,
                            model_file_path=self.config.model_path,
                            model_id=self.model_id,
                            bypass_cache=self.config.bypass_prediction_cache
                        )
                        # Track cache performance for fallback
                        if cache_hit:
                            self.cache_hits += 1
                        else:
                            self.cache_misses += 1
                    
                    if not prediction_result.get('success'):
                        error_msg = prediction_result.get('error', 'Unknown error')
                        print(f"Prediction failed for {ticker} on {signal_date_str}: {error_msg}", file=sys.stderr)
                        # Track failed prediction
                        self.failed_predictions.append({
                            'ticker': ticker,
                            'date': signal_date_str,
                            'error': error_msg,
                            'strategy': 'entry_only'
                        })
                        continue
                    
                    # Extract prediction details
                    prediction = prediction_result['prediction']
                    confidence = prediction.get('confidence', 0)
                    pred_direction = prediction.get('prediction', 'Unknown')
                    
                    # Track this prediction for universe statistics
                    all_period_predictions.append(pred_direction)
                    
                    print(f"{ticker}: Prediction={pred_direction}, Confidence={confidence:.4f}", file=sys.stderr)
                    
                    # Check if prediction meets confidence threshold
                    if confidence < self.config.confidence_threshold:
                        print(f"Skipping {ticker} - confidence {confidence:.4f} below threshold {self.config.confidence_threshold}", file=sys.stderr)
                        continue
                    
                    # Determine trade direction based on strategy and prediction
                    should_trade, trade_direction = self._should_trade(pred_direction)
                    
                    if not should_trade:
                        print(f"Skipping {ticker} - prediction {pred_direction} doesn't match strategy {self.config.strategy_type}", file=sys.stderr)
                        continue
                    
                    # Signal date is ALWAYS populated (shows when prediction was made)
                    # Signal date price is only populated for next-day timing modes (shows overnight gap)
                    stored_signal_date_str = signal_date_str
                    signal_date_price = None
                    if self.config.entry_timing != "same_day":
                        signal_date_price = self._get_price_on_date(ticker, signal_date_str)
                        if signal_date_price is None:
                            print(f"Warning: Could not fetch signal date price for {ticker} on {signal_date_str}, will be stored as NULL", file=sys.stderr)
                    
                    # Get entry and exit prices
                    entry_price = self._get_price_on_date(ticker, entry_date_str)
                    exit_price = self._get_price_on_date(ticker, exit_date_str)
                    
                    if entry_price is None or exit_price is None:
                        print(f"Skipping {ticker} - missing price data", file=sys.stderr)
                        continue
                    
                    # Check for earnings overlap if filter is enabled
                    if self.config.filter_earnings_events and self.earnings_filter:
                        allow_trade, block_reason = self.earnings_filter.check_earnings_overlap(
                            ticker, entry_date_str, exit_date_str
                        )
                        if not allow_trade:
                            # Create blocked trade record
                            # signalDate is always populated; signalDatePrice is NULL for same_day mode
                            self.earnings_blocked_count += 1
                            blocked_trade = Trade(
                                ticker=ticker,
                                signalDate=stored_signal_date_str,
                                entryDate=entry_date_str,
                                exitDate=exit_date_str,
                                signalDatePrice=signal_date_price,
                                entryPrice=entry_price,
                                exitPrice=exit_price,
                                shares=0,
                                direction=trade_direction,
                                pnl=0.0,
                                pnlPct=0.0,
                                confidence=confidence,
                                prediction=pred_direction,
                                batchNumber=1,
                                isBlocked=True,
                                blockReason=block_reason
                            )
                            self.trades.append(blocked_trade)
                            print(f"🛡️  BLOCKED by earnings filter: {ticker} - {block_reason}", file=sys.stderr)
                            continue
                    
                    # Add to qualifying trades list
                    qualifying_trades.append({
                        'ticker': ticker,
                        'signal_date_str': stored_signal_date_str,
                        'signal_date_price': signal_date_price,
                        'entry_price': entry_price,
                        'exit_price': exit_price,
                        'confidence': confidence,
                        'pred_direction': pred_direction,
                        'trade_direction': trade_direction
                    })
                    
                except Exception as e:
                    print(f"Error processing {ticker} on {entry_date_str}: {str(e)}", file=sys.stderr)
                    continue
            
            # Phase 2: Execute trades with proper budget allocation
            # Track total deployed capital for AUM% calculation
            total_deployed_in_period = 0.0
            
            if qualifying_trades:
                print(f"\nFound {len(qualifying_trades)} qualifying trades on {entry_date_str}", file=sys.stderr)
                print(f"Tickers: {[t['ticker'] for t in qualifying_trades]}", file=sys.stderr)
                
                # Calculate available budget (100% of current equity in single batch)
                available_budget = self.current_equity
                print(f"Available budget: ${available_budget:,.2f}", file=sys.stderr)
                
                if self.config.allocation_mode == "absolute":
                    # In absolute mode, each ticker gets its fixed allocation
                    print(f"Using ABSOLUTE allocation mode", file=sys.stderr)
                    for trade_info in qualifying_trades:
                        ticker = trade_info['ticker']
                        max_position_value = self.fixed_allocations.get(ticker, 0)
                        
                        # Cap at available budget
                        max_position_value = min(max_position_value, available_budget)
                        shares = int(max_position_value / trade_info['entry_price'])
                        
                        if shares <= 0:
                            print(f"Skipping {ticker} - insufficient budget", file=sys.stderr)
                            continue
                        
                        # Execute trade
                        self._execute_single_batch_trade(
                            ticker, trade_info['signal_date_str'], entry_date_str, exit_date_str,
                            trade_info['signal_date_price'], trade_info['entry_price'], trade_info['exit_price'],
                            shares, trade_info['trade_direction'],
                            trade_info['confidence'], trade_info['pred_direction']
                        )
                        
                        # Update available budget and track deployed capital
                        position_value = shares * trade_info['entry_price']
                        available_budget -= position_value
                        total_deployed_in_period += position_value
                else:
                    # Relative mode: divide budget equally among all qualifying trades
                    print(f"Using RELATIVE allocation mode", file=sys.stderr)
                    budget_per_trade = available_budget / len(qualifying_trades)
                    print(f"Equal allocation: ${budget_per_trade:,.2f} per trade (${available_budget:,.2f} / {len(qualifying_trades)} trades)", file=sys.stderr)
                    
                    for trade_info in qualifying_trades:
                        ticker = trade_info['ticker']
                        
                        # Calculate max allocation for this ticker
                        allocation_pct = self._get_allocation_pct_for_ticker(ticker)
                        max_allocation_per_ticker = self.current_equity * (allocation_pct / 100.0)
                        
                        # Use minimum of: equal share, ticker max, and available budget
                        position_value = min(budget_per_trade, max_allocation_per_ticker, available_budget)
                        shares = int(position_value / trade_info['entry_price'])
                        
                        if shares <= 0:
                            print(f"Skipping {ticker} - cannot buy shares: calculated position ${position_value:,.2f}, entry price: ${trade_info['entry_price']:.2f}", file=sys.stderr)
                            continue
                        
                        # Execute trade
                        self._execute_single_batch_trade(
                            ticker, trade_info['signal_date_str'], entry_date_str, exit_date_str,
                            trade_info['signal_date_price'], trade_info['entry_price'], trade_info['exit_price'],
                            shares, trade_info['trade_direction'],
                            trade_info['confidence'], trade_info['pred_direction']
                        )
                        
                        # Update available budget and track deployed capital
                        actual_position_value = shares * trade_info['entry_price']
                        available_budget -= actual_position_value
                        total_deployed_in_period += actual_position_value
            
            # Calculate period AUM% and update max
            # In single-batch mode, we track deployed capital manually since positions
            # are not held in active_positions
            # Use current_equity (not starting_capital) so 100% = fully invested at this point in time
            period_aum_pct = (total_deployed_in_period / self.current_equity * 100) if self.current_equity > 0 else 0.0
            self.max_aum_deployed_pct = max(self.max_aum_deployed_pct, period_aum_pct)
            
            # Record equity after this trading period
            self.equity_history.append({
                'date': exit_date_str,
                'equity': self.current_equity,
                'aumDeployedPct': round(period_aum_pct, 2),
                'upPredictionPct': round(self._calculate_up_prediction_pct(all_period_predictions), 2)
            })
            
            # Cleanup worker pool after this period
            if self._worker_pool:
                print(f"DEBUG: Shutting down worker pool for period {date_idx + 1}", file=sys.stderr)
                try:
                    self._worker_pool.shutdown(wait=True, cancel_futures=True)
                except Exception as e:
                    print(f"WARNING: Error shutting down worker pool: {e}", file=sys.stderr)
                finally:
                    self._worker_pool = None
        
        # Calculate performance metrics
        performance = self._calculate_performance()
        
        # Print earnings filter summary if it was requested (regardless of initialization success)
        if self.earnings_filter_requested:
            print(f"\n{'='*60}", file=sys.stderr)
            print(f"🛡️  EARNINGS FILTER SUMMARY", file=sys.stderr)
            print(f"{'='*60}", file=sys.stderr)
            if self.earnings_filter:
                print(f"Trades blocked: {self.earnings_blocked_count}", file=sys.stderr)
                if self.earnings_filter.api_success_count > 0 or self.earnings_filter.api_failure_count > 0:
                    total_api_calls = self.earnings_filter.api_success_count + self.earnings_filter.api_failure_count
                    success_rate = (self.earnings_filter.api_success_count / total_api_calls * 100) if total_api_calls > 0 else 0
                    print(f"API calls: {total_api_calls} total ({self.earnings_filter.api_success_count} success, {self.earnings_filter.api_failure_count} failures)", file=sys.stderr)
                    print(f"API success rate: {success_rate:.1f}%", file=sys.stderr)
                else:
                    print(f"API calls: No earnings data fetched (cache used or no qualifying trades)", file=sys.stderr)
                cache_stats = self.earnings_filter.get_cache_stats()
                print(f"Earnings cache: {cache_stats['cached_tickers']} tickers, {cache_stats['total_earnings_dates']} total earnings dates", file=sys.stderr)
                if self.earnings_filter.api_failure_count > 0:
                    print(f"\n⚠️  WARNING: {self.earnings_filter.api_failure_count} API failures occurred", file=sys.stderr)
                    print(f"   Trades for affected tickers were ALLOWED despite filter being enabled", file=sys.stderr)
            else:
                print(f"❌ Filter was NOT active (initialization failed)", file=sys.stderr)
                print(f"   All trades were allowed regardless of earnings dates", file=sys.stderr)
            print(f"{'='*60}\n", file=sys.stderr)
        
        # Generate equity chart before returning results
        chart_path = None
        if self.backtest_id:
            chart_path = self._generate_equity_chart(self.backtest_id, performance, self.config.tickers)
        
        # Format results with cache statistics
        total_predictions = self.cache_hits + self.cache_misses
        cache_hit_rate = (self.cache_hits / total_predictions * 100) if total_predictions > 0 else 0
        
        # Calculate parallel speedup if applicable
        total_parallel_time = self.parallel_price_time + self.sequential_prediction_time
        parallel_enabled = self.config.enable_parallel_prices or self.config.enable_parallel_predictions
        
        results = {
            'success': True,
            'trades': [asdict(trade) for trade in self.trades],
            'performance': performance,
            'chart_path': chart_path,
            'failed_predictions': {
                'count': len(self.failed_predictions),
                'details': self.failed_predictions
            },
            'cache_stats': {
                'prediction_cache_hits': self.cache_hits,
                'prediction_cache_misses': self.cache_misses,
                'total_predictions': total_predictions,
                'prediction_cache_hit_rate': round(cache_hit_rate, 2),
                'external_api_calls': self.external_api_calls,
                'price_cache_hits': self.price_cache_hits,
                'price_cache_misses': self.price_cache_misses,
                'total_price_fetches': self.price_cache_hits + self.price_cache_misses,
                'price_cache_hit_rate': round((self.price_cache_hits / (self.price_cache_hits + self.price_cache_misses) * 100) if (self.price_cache_hits + self.price_cache_misses) > 0 else 0, 2)
            },
            'parallel_stats': {
                'enabled': parallel_enabled,
                'price_parallel_enabled': self.config.enable_parallel_prices,
                'prediction_parallel_enabled': self.config.enable_parallel_predictions,
                'price_fetch_time': round(self.parallel_price_time, 2) if self.config.enable_parallel_prices else None,
                'prediction_time': round(self.sequential_prediction_time, 2) if self.config.enable_parallel_predictions else None,
                'total_parallel_time': round(total_parallel_time, 2) if parallel_enabled else None,
                'price_workers': self.config.price_workers if self.config.enable_parallel_prices else None,
                'prediction_workers': self.config.prediction_workers if self.config.enable_parallel_predictions else None,
                'prediction_batch_size': self.config.prediction_batch_size if self.config.enable_parallel_predictions else None
            },
            'config': {
                'model_path': self.config.model_path,
                'tickers': self.config.tickers,
                'from_date': self.config.from_date,
                'to_date': self.config.to_date,
                'holding_period_days': self.config.holding_period_days,
                'strategy_type': self.config.strategy_type,
                'confidence_threshold': self.config.confidence_threshold,
                'starting_capital': self.config.starting_capital,
                'max_allocation_pct': self.config.max_allocation_pct,
                'lookback_days': self.config.lookback_days,
                'multiple_batch': False,
                'parallel_enabled': parallel_enabled
            }
        }
        
        return results
    
    def _run_multiple_batch_backtest(self) -> Dict:
        """
        Execute multiple batch backtest
        Opens new positions every trading day while managing active positions
        """
        # Parse dates
        start_date = pd.to_datetime(self.config.from_date)
        end_date = pd.to_datetime(self.config.to_date)
        
        # Generate ALL trading days from start_date to end_date
        all_trading_days = pd.bdate_range(start=start_date, end=end_date)
        
        print(f"Multiple batch backtesting {len(self.config.tickers)} tickers over {len(all_trading_days)} trading days", file=sys.stderr)
        
        # Initialize progress
        self._update_progress(0)
        
        # Phase 1: Parallel price pre-fetching (if enabled)
        prefetched_prices = {}
        if self.config.enable_parallel_prices:
            try:
                prefetched_prices = self._parallel_prefetch_prices(list(all_trading_days), self.config.tickers)
                self._update_progress(15)  # Price pre-fetching complete
            except Exception as e:
                print(f"WARNING: Parallel price fetching failed, falling back to sequential: {e}", file=sys.stderr)
                self.config.enable_parallel_prices = False
        
        batch_number = 1
        
        # Process each trading day
        for day_idx, current_date in enumerate(all_trading_days):
            # Check for interruption signal
            if self._interrupted:
                print(f"\n[INTERRUPTED] Stopping backtest at day {day_idx + 1}/{len(all_trading_days)}", file=sys.stderr)
                self._mark_interrupted(self._interrupted_message or "Interrupted during execution")
                # Gracefully shutdown worker pool if exists
                if self._worker_pool:
                    print(f"[INTERRUPTED] Shutting down worker pool", file=sys.stderr)
                    self._worker_pool.shutdown(wait=False, cancel_futures=True)
                    self._worker_pool = None
                return {
                    'success': False,
                    'error': self._interrupted_message or "Backtest interrupted",
                    'trades': self.trades,
                    'performance': self._calculate_performance()
                }
            
            # Update progress (15% to 90% based on days processed)
            progress = 15 + int(75 * (day_idx / len(all_trading_days)))
            self._update_progress(progress)
            current_date_str = current_date.strftime('%Y-%m-%d')
            
            print(f"\nProcessing day {day_idx + 1}/{len(all_trading_days)}: {current_date_str} (Batch {batch_number})", file=sys.stderr)
            
            # Create fresh worker pool for this day
            if self.config.enable_parallel_predictions:
                # Reduce workers in production to avoid IO errors
                is_production = os.environ.get('REPL_DEPLOYMENT') == '1'
                actual_workers = 1 if is_production else self.config.prediction_workers
                
                print(f"DEBUG: Creating fresh worker pool for day {day_idx + 1} with {actual_workers} workers (production: {is_production})", file=sys.stderr)
                
                # Retry logic for production environments
                max_retries = 3 if is_production else 1
                for attempt in range(max_retries):
                    try:
                        if self.config.external_api_url:
                            print(f"DEBUG: Using external API - no model loading needed", file=sys.stderr)
                            self._worker_pool = ProcessPoolExecutor(
                                max_workers=actual_workers
                            )
                        else:
                            print(f"DEBUG: Using local model - initializing warm workers (attempt {attempt + 1}/{max_retries})", file=sys.stderr)
                            self._worker_pool = ProcessPoolExecutor(
                                max_workers=actual_workers,
                                initializer=_initialize_worker,
                                initargs=(self.config.model_path, self.config.lookback_days)
                            )
                        break  # Success, exit retry loop
                    except OSError as e:
                        if attempt < max_retries - 1:
                            wait_time = 2 ** attempt  # Exponential backoff: 1s, 2s, 4s
                            print(f"WARNING: Worker pool creation failed (attempt {attempt + 1}): {e}", file=sys.stderr)
                            print(f"Retrying in {wait_time} seconds...", file=sys.stderr)
                            time.sleep(wait_time)
                        else:
                            print(f"ERROR: Failed to create worker pool after {max_retries} attempts: {e}", file=sys.stderr)
                            print(f"Falling back to SEQUENTIAL processing (slower but more reliable)", file=sys.stderr)
                            self.config.enable_parallel_predictions = False
                            self._worker_pool = None
                    except Exception as e:
                        print(f"ERROR: Failed to create worker pool: {e}", file=sys.stderr)
                        self.config.enable_parallel_predictions = False
                        self._worker_pool = None
                        break
            
            # Step 1: Close positions that have reached their exit date
            positions_to_close = []
            for position in self.active_positions:
                if pd.to_datetime(position['exit_date']) <= current_date:
                    positions_to_close.append(position)
            
            # Close the positions
            for position in positions_to_close:
                exit_price = self._get_price_on_date(position['ticker'], current_date_str)
                
                if exit_price is None:
                    print(f"Warning: Could not get exit price for {position['ticker']} on {current_date_str}, skipping close", file=sys.stderr)
                    continue
                
                # Calculate P&L
                if position['direction'] == 'long':
                    pnl = (exit_price - position['entry_price']) * position['shares']
                else:  # short
                    pnl = (position['entry_price'] - exit_price) * position['shares']
                
                pnl_pct = (pnl / (position['entry_price'] * position['shares'])) * 100
                
                # Create completed trade record
                trade = Trade(
                    ticker=position['ticker'],
                    signalDate=position.get('signal_date'),  # May be None for old positions
                    entryDate=position['entry_date'],
                    exitDate=current_date_str,
                    signalDatePrice=position.get('signal_date_price'),  # May be None for old positions
                    entryPrice=position['entry_price'],
                    exitPrice=exit_price,
                    shares=position['shares'],
                    direction=position['direction'],
                    pnl=pnl,
                    pnlPct=pnl_pct,
                    confidence=position['confidence'],
                    prediction=position['prediction'],
                    batchNumber=position['batch_number']
                )
                
                self.trades.append(trade)
                self.current_equity += pnl
                
                print(f"Closed position: {position['ticker']} {position['direction']} {position['shares']} shares @ ${position['entry_price']:.2f} -> ${exit_price:.2f}, P&L: ${pnl:.2f} ({pnl_pct:.2f}%)", file=sys.stderr)
                
                # Remove from active positions
                self.active_positions.remove(position)
            
            # Update max AUM deployed after closing positions
            self._update_max_aum_deployed()
            
            # Step 2: Calculate available budget
            available_budget = self._get_available_budget()
            
            print(f"Current equity: ${self.current_equity:.2f}, Available budget: ${available_budget:.2f}, Active positions: {len(self.active_positions)}", file=sys.stderr)
            
            # Step 3: Generate predictions in parallel (if enabled), otherwise sequential
            predictions_dict = {}
            if self.config.enable_parallel_predictions:
                # Collect all ticker/date pairs for this day
                ticker_date_pairs = [(ticker, current_date_str) for ticker in self.config.tickers]
                
                # Generate all predictions in parallel with warm workers
                try:
                    predictions_dict = self._generate_predictions_parallel_warm(ticker_date_pairs)
                    # Check if generation actually returned results
                    if not predictions_dict and len(ticker_date_pairs) > 0:
                        print(f"\n>>> WARNING: Warm worker prediction returned EMPTY results", file=sys.stderr)
                        print(f">>> Disabling parallel predictions and using SEQUENTIAL mode", file=sys.stderr)
                        print(f">>> This will be MUCH slower - expect ~90 seconds per prediction\n", file=sys.stderr)
                        self.config.enable_parallel_predictions = False
                except Exception as e:
                    print(f"\n>>> WARNING: Parallel predictions EXCEPTION caught in caller: {e}", file=sys.stderr)
                    print(f">>> Disabling parallel predictions\n", file=sys.stderr)
                    self.config.enable_parallel_predictions = False
            
            # Step 4: Two-phase position opening for equal allocation on same-date trades
            # Phase 1: Collect all qualifying trades for current date
            qualifying_trades = []
            all_daily_predictions = []  # Track ALL predictions made for universe
            
            for ticker in self.config.tickers:
                try:
                    # Get prediction from parallel batch or generate sequentially
                    if (ticker, current_date_str) in predictions_dict:
                        prediction_result = predictions_dict[(ticker, current_date_str)]
                        cache_hit = False  # Already tracked in parallel processing
                    else:
                        # Fallback to sequential if parallel didn't run
                        prediction_result, cache_hit = get_or_create_prediction(
                            ticker=ticker,
                            as_of_date=current_date_str,
                            lookback_days=self.config.lookback_days,
                            model_file_path=self.config.model_path,
                            model_id=self.model_id,
                            bypass_cache=self.config.bypass_prediction_cache
                        )
                        
                        # Track cache performance
                        if cache_hit:
                            self.cache_hits += 1
                        else:
                            self.cache_misses += 1
                    
                    # If external API failed, fallback to local model
                    if not prediction_result.get('success') and self.config.external_api_url:
                        print(f"⚠️  External API failed for {ticker} on {current_date_str}, falling back to local model", file=sys.stderr)
                        prediction_result, cache_hit = get_or_create_prediction(
                            ticker=ticker,
                            as_of_date=current_date_str,
                            lookback_days=self.config.lookback_days,
                            model_file_path=self.config.model_path,
                            model_id=self.model_id,
                            bypass_cache=self.config.bypass_prediction_cache
                        )
                        # Track cache performance for fallback
                        if cache_hit:
                            self.cache_hits += 1
                        else:
                            self.cache_misses += 1
                    
                    if not prediction_result.get('success'):
                        error_msg = prediction_result.get('error', 'Unknown error')
                        print(f"Prediction failed for {ticker} on {current_date_str}: {error_msg}", file=sys.stderr)
                        # Track failed prediction
                        self.failed_predictions.append({
                            'ticker': ticker,
                            'date': current_date_str,
                            'error': error_msg,
                            'strategy': 'recurring'
                        })
                        continue
                    
                    # Extract prediction details
                    prediction = prediction_result['prediction']
                    confidence = prediction.get('confidence', 0)
                    pred_direction = prediction.get('prediction', 'Unknown')
                    
                    # Track this prediction for universe statistics
                    all_daily_predictions.append(pred_direction)
                    
                    print(f"{ticker}: Prediction={pred_direction}, Confidence={confidence:.4f}", file=sys.stderr)
                    
                    # Check if prediction meets confidence threshold
                    if confidence < self.config.confidence_threshold:
                        print(f"Skipping {ticker} - confidence {confidence:.4f} below threshold {self.config.confidence_threshold}", file=sys.stderr)
                        continue
                    
                    # Determine trade direction based on strategy and prediction
                    should_trade, trade_direction = self._should_trade(pred_direction)
                    
                    if not should_trade:
                        print(f"Skipping {ticker} - prediction {pred_direction} doesn't match strategy {self.config.strategy_type}", file=sys.stderr)
                        continue
                    
                    # Check if allocation is already full for this ticker
                    if self._is_allocation_full_for_ticker(ticker, available_budget):
                        current_alloc = self._get_current_allocation_for_ticker(ticker)
                        print(f"Skipping {ticker} - allocation already full (${current_alloc:.2f} invested)", file=sys.stderr)
                        continue
                    
                    # Signal date is the current trading date (when prediction is generated)
                    signal_date = current_date
                    signal_date_str_internal = current_date_str
                    
                    # Calculate actual entry and exit dates based on entry_timing setting
                    if self.config.entry_timing == "same_day":
                        # Traditional: Entry on signal day, exit = entry + holding period
                        entry_date = signal_date
                        exit_date = entry_date + timedelta(days=self.config.holding_period_days)
                    elif self.config.entry_timing == "next_day_standard":
                        # Realistic: Entry day after signal, exit = entry + holding period
                        entry_date = signal_date + timedelta(days=1)
                        exit_date = entry_date + timedelta(days=self.config.holding_period_days)
                    elif self.config.entry_timing == "next_day_signal_based":
                        # Alternative: Entry day after signal, exit = signal + holding period (shorter actual hold)
                        entry_date = signal_date + timedelta(days=1)
                        exit_date = signal_date + timedelta(days=self.config.holding_period_days)
                    else:
                        # Fallback to same_day if invalid value
                        entry_date = signal_date
                        exit_date = entry_date + timedelta(days=self.config.holding_period_days)
                    
                    entry_date_str = entry_date.strftime('%Y-%m-%d')
                    exit_date_str = exit_date.strftime('%Y-%m-%d')
                    
                    # Signal date is ALWAYS populated (shows when prediction was made)
                    # Signal date price is only populated for next-day timing modes (shows overnight gap)
                    signal_date_str = signal_date_str_internal
                    signal_date_price = None
                    if self.config.entry_timing != "same_day":
                        signal_date_price = self._get_price_on_date(ticker, signal_date_str_internal)
                        if signal_date_price is None:
                            print(f"Warning: Could not fetch signal date price for {ticker} on {signal_date_str_internal}, will be stored as NULL", file=sys.stderr)
                    
                    # Get entry price
                    entry_price = self._get_price_on_date(ticker, entry_date_str)
                    
                    if entry_price is None:
                        print(f"Skipping {ticker} - missing price data", file=sys.stderr)
                        continue
                    
                    # Skip if monthly alignment is enabled and exit crosses into next month
                    if self.config.monthly_alignment:
                        if exit_date.month != current_date.month or exit_date.year != current_date.year:
                            print(f"Skipping {ticker} - exit date {exit_date_str} crosses into different month (monthly alignment enabled)", file=sys.stderr)
                            continue
                    
                    # Skip if exit date is beyond backtest range
                    if exit_date > end_date:
                        print(f"Skipping {ticker} - exit date {exit_date_str} beyond backtest range", file=sys.stderr)
                        continue
                    
                    # Check for earnings overlap if filter is enabled
                    if self.config.filter_earnings_events and self.earnings_filter:
                        allow_trade, block_reason = self.earnings_filter.check_earnings_overlap(
                            ticker, entry_date_str, exit_date_str
                        )
                        if not allow_trade:
                            # Create blocked trade record
                            # signalDate is always populated; signalDatePrice is NULL for same_day mode
                            self.earnings_blocked_count += 1
                            blocked_trade = Trade(
                                ticker=ticker,
                                signalDate=signal_date_str,
                                entryDate=entry_date_str,
                                exitDate=exit_date_str,
                                signalDatePrice=signal_date_price,
                                entryPrice=entry_price,
                                exitPrice=0.0,
                                shares=0,
                                direction=trade_direction,
                                pnl=0.0,
                                pnlPct=0.0,
                                confidence=confidence,
                                prediction=pred_direction,
                                batchNumber=batch_number,
                                isBlocked=True,
                                blockReason=block_reason
                            )
                            self.trades.append(blocked_trade)
                            print(f"🛡️  BLOCKED by earnings filter: {ticker} - {block_reason}", file=sys.stderr)
                            continue
                    
                    # Add to qualifying trades list
                    qualifying_trades.append({
                        'ticker': ticker,
                        'signal_date_str': signal_date_str,
                        'entry_date_str': entry_date_str,
                        'signal_date_price': signal_date_price,
                        'entry_price': entry_price,
                        'exit_date_str': exit_date_str,
                        'trade_direction': trade_direction,
                        'confidence': confidence,
                        'pred_direction': pred_direction
                    })
                    
                except Exception as e:
                    print(f"Error processing {ticker} on {current_date_str}: {str(e)}", file=sys.stderr)
                    continue
            
            # Phase 2: Open positions with equal allocation for qualifying trades
            if qualifying_trades:
                print(f"\nFound {len(qualifying_trades)} qualifying trades on {current_date_str}", file=sys.stderr)
                print(f"Tickers: {[t['ticker'] for t in qualifying_trades]}", file=sys.stderr)
                
                # Calculate equal allocation per trade
                if self.config.allocation_mode == "absolute":
                    # In absolute mode, calculate per-ticker based on fixed allocation
                    # Each ticker gets its own fixed allocation amount
                    for trade_info in qualifying_trades:
                        ticker = trade_info['ticker']
                        max_allocation_for_ticker = self.fixed_allocations.get(ticker, 0)
                        current_allocation = self._get_current_allocation_for_ticker(ticker)
                        remaining_allocation = max(0, max_allocation_for_ticker - current_allocation)
                        # Cap at available budget
                        max_position_value = min(remaining_allocation, available_budget)
                        shares = int(max_position_value / trade_info['entry_price'])
                        
                        if shares <= 0:
                            print(f"Skipping {ticker} - cannot buy shares: remaining allocation ${remaining_allocation:,.2f} (current: ${current_allocation:,.2f} / max: ${max_allocation_for_ticker:,.2f}), entry price: ${trade_info['entry_price']:.2f}", file=sys.stderr)
                            continue
                        
                        # Create and add position
                        position = {
                            'signal_date': trade_info['signal_date_str'],
                            'entry_date': trade_info['entry_date_str'],
                            'exit_date': trade_info['exit_date_str'],
                            'ticker': ticker,
                            'shares': shares,
                            'signal_date_price': trade_info['signal_date_price'],
                            'entry_price': trade_info['entry_price'],
                            'direction': trade_info['trade_direction'],
                            'confidence': trade_info['confidence'],
                            'prediction': trade_info['pred_direction'],
                            'batch_number': batch_number
                        }
                        self.active_positions.append(position)
                        
                        position_value = shares * trade_info['entry_price']
                        available_budget -= position_value
                        
                        print(f"Opened position: {ticker} {trade_info['trade_direction']} {shares} shares @ ${trade_info['entry_price']:.2f} (${position_value:,.2f}), exit planned for {trade_info['exit_date_str']}", file=sys.stderr)
                else:
                    # Relative mode: divide available budget equally among all qualifying trades
                    budget_per_trade = available_budget / len(qualifying_trades)
                    print(f"Equal allocation: ${budget_per_trade:,.2f} per trade (${available_budget:,.2f} / {len(qualifying_trades)} trades)", file=sys.stderr)
                    
                    for trade_info in qualifying_trades:
                        ticker = trade_info['ticker']
                        
                        # Calculate max allocation for this ticker accounting for existing positions
                        allocation_pct = self._get_allocation_pct_for_ticker(ticker)
                        max_allocation_per_ticker = self.current_equity * (allocation_pct / 100.0)
                        
                        # Subtract existing positions to get remaining allocation
                        current_allocation = self._get_current_allocation_for_ticker(ticker)
                        remaining_allocation = max(0, max_allocation_per_ticker - current_allocation)
                        
                        # Use minimum of: equal share, remaining ticker allocation, and available budget
                        position_value = min(budget_per_trade, remaining_allocation, available_budget)
                        shares = int(position_value / trade_info['entry_price'])
                        
                        if shares <= 0:
                            print(f"Skipping {ticker} - cannot buy shares: remaining allocation ${remaining_allocation:,.2f} (current: ${current_allocation:,.2f} / max: ${max_allocation_per_ticker:,.2f}), entry price: ${trade_info['entry_price']:.2f}", file=sys.stderr)
                            continue
                        
                        # Create and add position
                        position = {
                            'signal_date': trade_info['signal_date_str'],
                            'entry_date': trade_info['entry_date_str'],
                            'exit_date': trade_info['exit_date_str'],
                            'ticker': ticker,
                            'shares': shares,
                            'signal_date_price': trade_info['signal_date_price'],
                            'entry_price': trade_info['entry_price'],
                            'direction': trade_info['trade_direction'],
                            'confidence': trade_info['confidence'],
                            'prediction': trade_info['pred_direction'],
                            'batch_number': batch_number
                        }
                        self.active_positions.append(position)
                        
                        actual_position_value = shares * trade_info['entry_price']
                        print(f"Opened position: {ticker} {trade_info['trade_direction']} {shares} shares @ ${trade_info['entry_price']:.2f} (${actual_position_value:,.2f}), exit planned for {trade_info['exit_date_str']}", file=sys.stderr)
                
                # Update max AUM deployed after opening positions
                self._update_max_aum_deployed()
            
            # Step 4: Track equity history daily
            self.equity_history.append({
                'date': current_date_str,
                'equity': self.current_equity,
                'aumDeployedPct': self._calculate_current_aum_deployed_pct(),
                'upPredictionPct': round(self._calculate_up_prediction_pct(all_daily_predictions), 2)
            })
            
            # Cleanup worker pool after this day
            if self._worker_pool:
                print(f"DEBUG: Shutting down worker pool for day {day_idx + 1}", file=sys.stderr)
                try:
                    self._worker_pool.shutdown(wait=True, cancel_futures=True)
                except Exception as e:
                    print(f"WARNING: Error shutting down worker pool: {e}", file=sys.stderr)
                finally:
                    self._worker_pool = None
            
            # Increment batch number for next day
            batch_number += 1
        
        # Close any remaining active positions at end of backtest
        print(f"\nClosing {len(self.active_positions)} remaining positions at end of backtest", file=sys.stderr)
        for position in self.active_positions[:]:
            exit_price = self._get_price_on_date(position['ticker'], end_date.strftime('%Y-%m-%d'))
            
            if exit_price is None:
                print(f"Warning: Could not get exit price for {position['ticker']}, using entry price", file=sys.stderr)
                exit_price = position['entry_price']
            
            # Calculate P&L
            if position['direction'] == 'long':
                pnl = (exit_price - position['entry_price']) * position['shares']
            else:  # short
                pnl = (position['entry_price'] - exit_price) * position['shares']
            
            pnl_pct = (pnl / (position['entry_price'] * position['shares'])) * 100
            
            # Create completed trade record
            trade = Trade(
                ticker=position['ticker'],
                entryDate=position['entry_date'],
                exitDate=end_date.strftime('%Y-%m-%d'),
                entryPrice=position['entry_price'],
                exitPrice=exit_price,
                shares=position['shares'],
                direction=position['direction'],
                pnl=pnl,
                pnlPct=pnl_pct,
                confidence=position['confidence'],
                prediction=position['prediction'],
                batchNumber=position['batch_number']
            )
            
            self.trades.append(trade)
            self.current_equity += pnl
        
        self.active_positions = []
        
        # Calculate performance metrics
        performance = self._calculate_performance()
        
        # Print earnings filter summary if it was requested (regardless of initialization success)
        if self.earnings_filter_requested:
            print(f"\n{'='*60}", file=sys.stderr)
            print(f"🛡️  EARNINGS FILTER SUMMARY", file=sys.stderr)
            print(f"{'='*60}", file=sys.stderr)
            if self.earnings_filter:
                print(f"Trades blocked: {self.earnings_blocked_count}", file=sys.stderr)
                if self.earnings_filter.api_success_count > 0 or self.earnings_filter.api_failure_count > 0:
                    total_api_calls = self.earnings_filter.api_success_count + self.earnings_filter.api_failure_count
                    success_rate = (self.earnings_filter.api_success_count / total_api_calls * 100) if total_api_calls > 0 else 0
                    print(f"API calls: {total_api_calls} total ({self.earnings_filter.api_success_count} success, {self.earnings_filter.api_failure_count} failures)", file=sys.stderr)
                    print(f"API success rate: {success_rate:.1f}%", file=sys.stderr)
                else:
                    print(f"API calls: No earnings data fetched (cache used or no qualifying trades)", file=sys.stderr)
                cache_stats = self.earnings_filter.get_cache_stats()
                print(f"Earnings cache: {cache_stats['cached_tickers']} tickers, {cache_stats['total_earnings_dates']} total earnings dates", file=sys.stderr)
                if self.earnings_filter.api_failure_count > 0:
                    print(f"\n⚠️  WARNING: {self.earnings_filter.api_failure_count} API failures occurred", file=sys.stderr)
                    print(f"   Trades for affected tickers were ALLOWED despite filter being enabled", file=sys.stderr)
            else:
                print(f"❌ Filter was NOT active (initialization failed)", file=sys.stderr)
                print(f"   All trades were allowed regardless of earnings dates", file=sys.stderr)
            print(f"{'='*60}\n", file=sys.stderr)
        
        # Generate equity chart before returning results
        chart_path = None
        if self.backtest_id:
            chart_path = self._generate_equity_chart(self.backtest_id, performance, self.config.tickers)
        
        # Format results with cache statistics
        total_predictions = self.cache_hits + self.cache_misses
        cache_hit_rate = (self.cache_hits / total_predictions * 100) if total_predictions > 0 else 0
        
        # Calculate parallel speedup if applicable
        total_parallel_time = self.parallel_price_time + self.sequential_prediction_time
        parallel_enabled = self.config.enable_parallel_prices or self.config.enable_parallel_predictions
        
        results = {
            'success': True,
            'trades': [asdict(trade) for trade in self.trades],
            'performance': performance,
            'chart_path': chart_path,
            'failed_predictions': {
                'count': len(self.failed_predictions),
                'details': self.failed_predictions
            },
            'cache_stats': {
                'prediction_cache_hits': self.cache_hits,
                'prediction_cache_misses': self.cache_misses,
                'total_predictions': total_predictions,
                'prediction_cache_hit_rate': round(cache_hit_rate, 2),
                'external_api_calls': self.external_api_calls,
                'price_cache_hits': self.price_cache_hits,
                'price_cache_misses': self.price_cache_misses,
                'total_price_fetches': self.price_cache_hits + self.price_cache_misses,
                'price_cache_hit_rate': round((self.price_cache_hits / (self.price_cache_hits + self.price_cache_misses) * 100) if (self.price_cache_hits + self.price_cache_misses) > 0 else 0, 2)
            },
            'parallel_stats': {
                'enabled': parallel_enabled,
                'price_parallel_enabled': self.config.enable_parallel_prices,
                'prediction_parallel_enabled': self.config.enable_parallel_predictions,
                'price_fetch_time': round(self.parallel_price_time, 2) if self.config.enable_parallel_prices else None,
                'prediction_time': round(self.sequential_prediction_time, 2) if self.config.enable_parallel_predictions else None,
                'total_parallel_time': round(total_parallel_time, 2) if parallel_enabled else None,
                'price_workers': self.config.price_workers if self.config.enable_parallel_prices else None,
                'prediction_workers': self.config.prediction_workers if self.config.enable_parallel_predictions else None,
                'prediction_batch_size': self.config.prediction_batch_size if self.config.enable_parallel_predictions else None
            },
            'config': {
                'model_path': self.config.model_path,
                'tickers': self.config.tickers,
                'from_date': self.config.from_date,
                'to_date': self.config.to_date,
                'holding_period_days': self.config.holding_period_days,
                'strategy_type': self.config.strategy_type,
                'confidence_threshold': self.config.confidence_threshold,
                'starting_capital': self.config.starting_capital,
                'max_allocation_pct': self.config.max_allocation_pct,
                'lookback_days': self.config.lookback_days,
                'multiple_batch': True,
                'parallel_enabled': parallel_enabled
            }
        }
        
        return results
    
    def _get_available_budget(self) -> float:
        """
        Calculate available CASH budget for new positions.
        
        In multi-batch mode, current_equity represents total portfolio value
        (cash + unrealized P&L from active positions). To get available CASH,
        we must subtract the capital tied up in active positions.
        
        Formula: available_cash = current_equity - Σ(active_position_principal)
        
        Returns:
            Available cash budget for new positions
        """
        # Calculate capital tied up in active positions (principal, not market value)
        tied_up_capital = sum(
            position['shares'] * position['entry_price'] 
            for position in self.active_positions
        )
        
        # Available cash = total portfolio value - capital tied up
        available_cash = self.current_equity - tied_up_capital
        
        return max(0.0, available_cash)
    
    def _update_max_aum_deployed(self):
        """
        Calculate current AUM deployed percentage and update maximum if higher.
        Uses the same calculation as _calculate_current_aum_deployed_pct() for consistency.
        """
        current_aum_pct = self._calculate_current_aum_deployed_pct()
        self.max_aum_deployed_pct = max(self.max_aum_deployed_pct, current_aum_pct)
    
    def _should_trade(self, prediction: str) -> tuple[bool, str]:
        """
        Determine if we should trade based on prediction and strategy type
        
        Returns:
            (should_trade, direction) tuple
        """
        prediction_lower = prediction.lower()
        
        if self.config.strategy_type == 'long':
            if 'up' in prediction_lower:
                return (True, 'long')
        elif self.config.strategy_type == 'short':
            if 'down' in prediction_lower:
                return (True, 'short')
        elif self.config.strategy_type == 'long_short':
            if 'up' in prediction_lower:
                return (True, 'long')
            elif 'down' in prediction_lower:
                return (True, 'short')
        
        return (False, '')
    
    def _get_price_on_date(self, ticker: str, date_str: str) -> Optional[float]:
        """
        Get closing price for a ticker on a specific date
        Handles weekends/holidays by using the next available trading day
        """
        try:
            # Fetch a range of dates to handle weekends/holidays
            target_date = pd.to_datetime(date_str)
            start_date = (target_date - timedelta(days=7)).strftime('%Y-%m-%d')
            end_date = (target_date + timedelta(days=7)).strftime('%Y-%m-%d')
            
            price_data = self.fmp_client.getTickerHistoricalPrices(ticker, start_date, end_date)
            
            if not price_data:
                return None
            
            # Find the closest date on or after the target date
            for price in price_data:
                price_date = pd.to_datetime(price.date)
                if price_date >= target_date:
                    return price.close
            
            # If no future date found, use the last available price
            return price_data[-1].close if price_data else None
            
        except Exception as e:
            print(f"Error getting price for {ticker} on {date_str}: {e}", file=sys.stderr)
            return None
    
    def _calculate_benchmark_equity(self, benchmark_ticker: str) -> List[Dict]:
        """
        Calculate buy-and-hold equity curve for a benchmark (SPY or QQQ)
        
        Args:
            benchmark_ticker: Ticker symbol for the benchmark (e.g., 'SPY', 'QQQ')
            
        Returns:
            List of {date, equity} dictionaries showing benchmark performance
        """
        if not self.equity_history or len(self.equity_history) < 2:
            return []
        
        try:
            # Get start and end dates from equity history
            start_date = self.equity_history[0]['date']
            end_date = self.equity_history[-1]['date']
            starting_capital = self.config.starting_capital
            
            print(f"DEBUG: Calculating {benchmark_ticker} benchmark from {start_date} to {end_date}", file=sys.stderr)
            
            # Fetch benchmark prices
            prices = self.fmp_client.getTickerHistoricalPrices(benchmark_ticker, start_date, end_date)
            
            if not prices or len(prices) < 2:
                print(f"WARNING: Insufficient {benchmark_ticker} price data", file=sys.stderr)
                return []
            
            # Get initial price (first trading day)
            initial_price = prices[0].close
            shares = starting_capital / initial_price
            
            # Build equity curve
            benchmark_equity = []
            for price_point in prices:
                equity = shares * price_point.close
                benchmark_equity.append({
                    'date': price_point.date,
                    'equity': round(equity, 2)
                })
            
            print(f"DEBUG: {benchmark_ticker} benchmark calculated: {len(benchmark_equity)} points", file=sys.stderr)
            print(f"DEBUG: {benchmark_ticker} return: ${benchmark_equity[0]['equity']:.2f} -> ${benchmark_equity[-1]['equity']:.2f} ({((benchmark_equity[-1]['equity'] / benchmark_equity[0]['equity'] - 1) * 100):.2f}%)", file=sys.stderr)
            
            return benchmark_equity
            
        except Exception as e:
            print(f"ERROR: Failed to calculate {benchmark_ticker} benchmark: {e}", file=sys.stderr)
            import traceback
            traceback.print_exc(file=sys.stderr)
            return []
    
    def _calculate_performance(self) -> Dict:
        """Calculate performance metrics from completed trades"""
        if not self.trades:
            return {
                'totalReturn': 0,
                'totalReturnPct': 0,
                'winRate': 0,
                'totalTrades': 0,
                'winningTrades': 0,
                'losingTrades': 0,
                'sharpeRatio': None,
                'maxDrawdown': None,
                'equityHistory': self.equity_history,
                'spyBenchmark': [],
                'qqqBenchmark': []
            }
        
        # Filter out blocked trades from performance calculations
        executed_trades = [trade for trade in self.trades if not getattr(trade, 'isBlocked', False)]
        
        total_return = self.current_equity - self.config.starting_capital
        total_return_pct = (total_return / self.config.starting_capital) * 100
        
        winning_trades = sum(1 for trade in executed_trades if trade.pnl > 0)
        losing_trades = sum(1 for trade in executed_trades if trade.pnl < 0)
        total_trades = len(executed_trades)
        
        win_rate = (winning_trades / total_trades * 100) if total_trades > 0 else 0
        
        # Calculate additional metrics
        winning_pnl = sum(trade.pnl for trade in executed_trades if trade.pnl > 0)
        losing_pnl = sum(trade.pnl for trade in executed_trades if trade.pnl < 0)
        
        avg_win = winning_pnl / winning_trades if winning_trades > 0 else 0
        avg_loss = losing_pnl / losing_trades if losing_trades > 0 else 0
        
        # Calculate Sharpe Ratio
        sharpe_ratio = self._calculate_sharpe_ratio()
        
        # Calculate Max Drawdown
        max_drawdown = self._calculate_max_drawdown()
        
        # Calculate per-ticker statistics
        ticker_stats = self._calculate_ticker_stats()
        
        # Calculate benchmark performance
        spy_benchmark = self._calculate_benchmark_equity('SPY')
        qqq_benchmark = self._calculate_benchmark_equity('QQQ')
        
        return {
            'totalReturn': round(total_return, 2),
            'totalReturnPct': round(total_return_pct, 2),
            'winRate': round(win_rate, 2),
            'totalTrades': total_trades,
            'winningTrades': winning_trades,
            'losingTrades': losing_trades,
            'avgWin': round(avg_win, 2),
            'avgLoss': round(avg_loss, 2),
            'sharpeRatio': round(sharpe_ratio, 2) if sharpe_ratio is not None else None,
            'maxDrawdown': round(max_drawdown, 2) if max_drawdown is not None else None,
            'maxAumDeployedPct': round(self.max_aum_deployed_pct, 2),
            'tickerStats': ticker_stats,
            'equityHistory': self.equity_history,
            'spyBenchmark': spy_benchmark,
            'qqqBenchmark': qqq_benchmark
        }
    
    def _calculate_sharpe_ratio(self) -> Optional[float]:
        """
        Calculate Sharpe Ratio from equity history based on actual date intervals
        Assumes risk-free rate of 0 for simplicity
        """
        if len(self.equity_history) < 2:
            return None
        
        # Calculate daily returns based on actual dates
        import numpy as np
        daily_returns = []
        
        for i in range(1, len(self.equity_history)):
            prev_point = self.equity_history[i - 1]
            curr_point = self.equity_history[i]
            
            prev_equity = prev_point['equity']
            curr_equity = curr_point['equity']
            
            if prev_equity <= 0:
                continue
            
            # Parse dates to calculate actual days elapsed
            prev_date = pd.to_datetime(prev_point['date'])
            curr_date = pd.to_datetime(curr_point['date'])
            days_elapsed = (curr_date - prev_date).days
            
            if days_elapsed <= 0:
                continue
            
            # Calculate total return for this period
            period_return = (curr_equity - prev_equity) / prev_equity
            
            # Convert to daily return (geometric)
            daily_return = (1 + period_return) ** (1 / days_elapsed) - 1
            
            # Add one daily return for each day in the period
            daily_returns.extend([daily_return] * days_elapsed)
        
        if not daily_returns or len(daily_returns) < 2:
            return None
        
        # Calculate mean and standard deviation of daily returns
        returns_array = np.array(daily_returns)
        mean_daily_return = np.mean(returns_array)
        std_daily_return = np.std(returns_array, ddof=1)
        
        # Avoid division by zero
        if std_daily_return == 0:
            return None
        
        # Daily Sharpe ratio (assuming risk-free rate = 0)
        daily_sharpe = mean_daily_return / std_daily_return
        
        # Annualize the Sharpe ratio (252 trading days per year)
        annualized_sharpe = daily_sharpe * (252 ** 0.5)
        
        return annualized_sharpe
    
    def _calculate_max_drawdown(self) -> Optional[float]:
        """
        Calculate maximum drawdown from equity history
        Returns as a percentage (negative value)
        """
        if len(self.equity_history) < 2:
            return None
        
        max_drawdown = 0.0
        peak_equity = self.equity_history[0]['equity']
        
        for point in self.equity_history:
            equity = point['equity']
            
            # Update peak if new high
            if equity > peak_equity:
                peak_equity = equity
            
            # Calculate drawdown from peak
            if peak_equity > 0:
                drawdown = ((equity - peak_equity) / peak_equity) * 100
                max_drawdown = min(max_drawdown, drawdown)
        
        return max_drawdown if max_drawdown < 0 else None
    
    def _calculate_ticker_stats(self) -> Dict[str, Dict]:
        """
        Calculate per-ticker performance statistics
        
        Returns:
            Dict mapping ticker -> stats dict with:
            - totalTrades: number of trades
            - winningTrades: number of winning trades
            - losingTrades: number of losing trades
            - winRate: win rate percentage
            - totalPnL: total profit/loss
            - totalPnLPct: total P&L as percentage
            - avgPnL: average profit/loss per trade
            - bestTrade: best single trade P&L
            - worstTrade: worst single trade P&L
        """
        ticker_stats = {}
        
        # Group trades by ticker
        from collections import defaultdict
        trades_by_ticker = defaultdict(list)
        for trade in self.trades:
            trades_by_ticker[trade.ticker].append(trade)
        
        # Calculate stats for each ticker
        for ticker, trades in trades_by_ticker.items():
            total_trades = len(trades)
            winning_trades = sum(1 for t in trades if t.pnl > 0)
            losing_trades = sum(1 for t in trades if t.pnl <= 0)
            win_rate = (winning_trades / total_trades * 100) if total_trades > 0 else 0
            
            total_pnl = sum(t.pnl for t in trades)
            total_pnl_pct = sum(t.pnlPct for t in trades)
            avg_pnl = total_pnl / total_trades if total_trades > 0 else 0
            
            best_trade = max((t.pnl for t in trades), default=0)
            worst_trade = min((t.pnl for t in trades), default=0)
            
            ticker_stats[ticker] = {
                'totalTrades': total_trades,
                'winningTrades': winning_trades,
                'losingTrades': losing_trades,
                'winRate': round(win_rate, 2),
                'totalPnL': round(total_pnl, 2),
                'totalPnLPct': round(total_pnl_pct, 2),
                'avgPnL': round(avg_pnl, 2),
                'bestTrade': round(best_trade, 2),
                'worstTrade': round(worst_trade, 2)
            }
        
        return ticker_stats


# Note: _batch_predict function removed - no longer needed
# Sequential predictions with warm model are faster than ProcessPoolExecutor workers


def _batch_check_prediction_cache(ticker_date_pairs: List[Tuple[str, str]], model_id: Optional[int], db_url: str) -> Dict[Tuple[str, str], Dict]:
    """
    Batch check prediction cache for multiple ticker/date pairs in a single query
    
    Args:
        ticker_date_pairs: List of (ticker, date) tuples to check
        model_id: Model ID to filter by
        db_url: Database connection string
        
    Returns:
        Dict mapping (ticker, date) -> prediction result (only cached items)
    """
    if not model_id or not db_url or not ticker_date_pairs:
        return {}
    
    cached_predictions = {}
    conn = None
    
    try:
        conn = psycopg2.connect(db_url)
        cursor = conn.cursor()
        
        # Build query with IN clause for efficient batch lookup
        placeholders = ','.join(['(%s, %s)' for _ in ticker_date_pairs])
        query = f"""
            SELECT ticker, as_of_date, prediction, confidence, up_probability, down_probability
            FROM predictions
            WHERE model_id = %s
            AND (ticker, as_of_date) IN ({placeholders})
        """
        
        # Flatten ticker_date_pairs for query parameters
        params = [model_id]
        for ticker, date in ticker_date_pairs:
            params.extend([ticker, date])
        
        cursor.execute(query, params)
        results = cursor.fetchall()
        cursor.close()
        
        # Map results back to (ticker, date) tuples
        for row in results:
            ticker, date, prediction, confidence, up_prob, down_prob = row
            cached_predictions[(ticker, date)] = {
                'success': True,
                'prediction': {
                    'prediction': prediction,
                    'confidence': float(confidence) if confidence else 0.0,
                    'up_probability': float(up_prob) if up_prob else 0.0,
                    'down_probability': float(down_prob) if down_prob else 0.0,
                    'is_high_confidence': float(confidence) >= 0.7 if confidence else False
                }
            }
        
    except Exception as e:
        print(f"Batch cache check failed: {str(e)}", file=sys.stderr)
    finally:
        if conn:
            conn.close()
    
    return cached_predictions


def _check_prediction_cache(ticker: str, as_of_date: str, model_id: Optional[int], db_url: str) -> Optional[Dict]:
    """Check if prediction exists in cache (single query - used in sequential mode)"""
    if not model_id or not db_url:
        return None
    
    conn = None
    try:
        conn = psycopg2.connect(db_url)
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT prediction, confidence, up_probability, down_probability
            FROM predictions
            WHERE ticker = %s AND as_of_date = %s AND model_id = %s
            LIMIT 1
        """, (ticker, as_of_date, model_id))
        
        cached = cursor.fetchone()
        cursor.close()
        
        if cached:
            prediction, confidence, up_prob, down_prob = cached
            return {
                'success': True,
                'prediction': {
                    'prediction': prediction,
                    'confidence': float(confidence) if confidence else 0.0,
                    'up_probability': float(up_prob) if up_prob else 0.0,
                    'down_probability': float(down_prob) if down_prob else 0.0,
                    'is_high_confidence': float(confidence) >= 0.7 if confidence else False
                }
            }
    except Exception:
        pass
    finally:
        if conn:
            conn.close()
    
    return None


def _save_prediction_to_cache(ticker: str, as_of_date: str, model_id: int, prediction_result: Dict, db_url: str) -> None:
    """Save prediction to cache"""
    if not db_url:
        return
    
    conn = None
    try:
        conn = psycopg2.connect(db_url)
        cursor = conn.cursor()
        
        prediction_data = prediction_result['prediction']
        
        # Check if prediction already exists first
        cursor.execute("""
            SELECT id FROM predictions 
            WHERE ticker = %s AND as_of_date = %s AND model_id = %s
            LIMIT 1
        """, (ticker, as_of_date, model_id))
        
        if cursor.fetchone():
            # Already cached, skip insert
            cursor.close()
            return
        
        cursor.execute("""
            INSERT INTO predictions 
            (model_id, ticker, as_of_date, prediction, confidence, up_probability, down_probability)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (
            model_id,
            ticker,
            as_of_date,
            prediction_data.get('prediction'),
            str(prediction_data.get('confidence', 0.0)),
            str(prediction_data.get('up_probability', 0.0)),
            str(prediction_data.get('down_probability', 0.0))
        ))
        
        conn.commit()
        cursor.close()
    except Exception as e:
        print(f"Failed to save prediction to cache: {str(e)}", file=sys.stderr)
    finally:
        if conn:
            conn.close()


def _batch_check_chart_cache(ticker_date_pairs: List[Tuple[str, str]], lookback_days: int, db_url: str) -> Dict[Tuple[str, str], str]:
    """
    Batch check chart cache for multiple ticker/date pairs in a single query
    
    Args:
        ticker_date_pairs: List of (ticker, date) tuples to check
        lookback_days: Lookback period (5, 20, or 60)
        db_url: Database connection string
        
    Returns:
        Dictionary mapping (ticker, date) -> image_path for cached charts
    """
    if not db_url or not ticker_date_pairs:
        return {}
    
    conn = None
    cached_charts = {}
    
    try:
        conn = psycopg2.connect(db_url)
        cursor = conn.cursor()
        
        # Build values list for IN query
        values = [(ticker, date, lookback_days) for ticker, date in ticker_date_pairs]
        
        # Single query to check all charts at once
        query = """
            SELECT ticker, as_of_date, image_path
            FROM chart_cache
            WHERE (ticker, as_of_date, lookback_days) IN %s
        """
        
        cursor.execute(query, (tuple(values),))
        results = cursor.fetchall()
        cursor.close()
        
        # Build dictionary of cached results
        for ticker, as_of_date, image_path in results:
            cached_charts[(ticker, as_of_date)] = image_path
        
        if results:
            print(f"Chart cache: Found {len(results)}/{len(ticker_date_pairs)} cached charts for {lookback_days}-day lookback", file=sys.stderr)
        
    except Exception as e:
        print(f"Error checking chart cache: {str(e)}", file=sys.stderr)
    finally:
        if conn:
            conn.close()
    
    return cached_charts


def _save_chart_to_cache(ticker: str, as_of_date: str, lookback_days: int, image_path: str, db_url: str) -> None:
    """
    Save chart to cache
    
    Args:
        ticker: Stock ticker symbol
        as_of_date: Date string (YYYY-MM-DD)
        lookback_days: Lookback period (5, 20, or 60)
        image_path: Path to saved chart image
        db_url: Database connection string
    """
    if not db_url:
        return
    
    conn = None
    try:
        import os
        
        # Get image metadata
        image_size = os.path.getsize(image_path) if os.path.exists(image_path) else None
        
        conn = psycopg2.connect(db_url)
        cursor = conn.cursor()
        
        # Check if chart already exists
        cursor.execute("""
            SELECT id FROM chart_cache 
            WHERE ticker = %s AND as_of_date = %s AND lookback_days = %s
            LIMIT 1
        """, (ticker, as_of_date, lookback_days))
        
        if cursor.fetchone():
            # Already cached, skip insert
            cursor.close()
            return
        
        # Insert new chart cache entry
        cursor.execute("""
            INSERT INTO chart_cache 
            (ticker, as_of_date, lookback_days, image_path, image_size)
            VALUES (%s, %s, %s, %s, %s)
        """, (
            ticker,
            as_of_date,
            lookback_days,
            image_path,
            image_size
        ))
        
        conn.commit()
        cursor.close()
        
        print(f"Chart cache: Saved {ticker} @ {as_of_date} ({lookback_days}-day) to cache", file=sys.stderr)
        
    except Exception as e:
        print(f"Failed to save chart to cache: {str(e)}", file=sys.stderr)
    finally:
        if conn:
            conn.close()


def main():
    """Command line interface"""
    try:
        if len(sys.argv) != 2:
            print(json.dumps({
                "success": False,
                "error": "Usage: python3 server/ml/backtest_engine.py '<args_json>'"
            }))
            sys.exit(1)
        
        # Parse JSON arguments
        args = json.loads(sys.argv[1])
        
        # Validate required fields
        required_fields = [
            'model_path', 'tickers', 'from_date', 'to_date',
            'holding_period_days', 'strategy_type', 'confidence_threshold',
            'starting_capital', 'max_allocation_pct'
        ]
        
        for field in required_fields:
            if field not in args:
                raise ValueError(f"Missing required field: {field}")
        
        # Validate and clamp parallel processing parameters
        price_workers = max(1, min(50, int(args.get('price_workers', 4))))
        prediction_workers = max(1, min(50, int(args.get('prediction_workers', 4))))
        prediction_batch_size = max(1, min(100, int(args.get('prediction_batch_size', 5))))
        
        # Create config
        config = BacktestConfig(
            model_path=args['model_path'],
            tickers=args['tickers'],
            from_date=args['from_date'],
            to_date=args['to_date'],
            holding_period_days=int(args['holding_period_days']),
            strategy_type=args['strategy_type'],
            confidence_threshold=float(args['confidence_threshold']),
            starting_capital=float(args['starting_capital']),
            max_allocation_pct=float(args['max_allocation_pct']),
            lookback_days=int(args.get('lookback_days', 20)),
            multiple_batch=bool(args.get('multiple_batch', False)),
            prevent_overlapping_positions=bool(args.get('prevent_overlapping_positions', False)),
            allocation_type=args.get('allocation_type', 'fixed'),
            allocation_mode=args.get('allocation_mode', 'relative'),
            monthly_alignment=bool(args.get('monthly_alignment', False)),
            filter_earnings_events=bool(args.get('filter_earnings_events', False)),
            entry_timing=args.get('entry_timing', 'same_day'),
            custom_allocations=args.get('custom_allocations', {}),
            external_api_url=args.get('external_api_url', None),
            # Parallel processing configuration (validated and clamped)
            enable_parallel_prices=bool(args.get('enable_parallel_prices', False)),
            enable_parallel_predictions=bool(args.get('enable_parallel_predictions', False)),
            price_workers=price_workers,
            prediction_workers=prediction_workers,
            prediction_batch_size=prediction_batch_size,
            # Cache bypass configuration
            bypass_prediction_cache=bool(args.get('bypass_prediction_cache', False)),
            bypass_chart_cache=bool(args.get('bypass_chart_cache', False))
        )
        
        # Validate strategy type
        if config.strategy_type not in ['long', 'short', 'long_short']:
            raise ValueError(f"Invalid strategy_type: {config.strategy_type}. Must be 'long', 'short', or 'long_short'")
        
        # Get model_id for cache lookup (optional)
        model_id = args.get('model_id', None)
        
        # Get model_name for external API ID mapping (optional)
        model_name = args.get('model_name', None)
        
        # Get backtest_id for progress tracking (optional)
        backtest_id = args.get('backtest_id', None)
        
        # Run backtest
        engine = BacktestEngine(config, model_id=model_id, backtest_id=backtest_id, model_name=model_name)
        
        # Register signal handlers for graceful shutdown
        signal.signal(signal.SIGTERM, engine._handle_signal)
        signal.signal(signal.SIGINT, engine._handle_signal)  # Also handle Ctrl+C
        
        result = engine.run_backtest()
        
        # Mark as 100% complete if backtest succeeded
        if result.get('success') and backtest_id:
            engine._update_progress(100)
        
        # Output results as JSON
        print(json.dumps(result, indent=2))
        
    except json.JSONDecodeError as e:
        error_result = {
            "success": False,
            "error": f"Invalid JSON input: {str(e)}"
        }
        print(json.dumps(error_result))
        sys.exit(1)
    except Exception as e:
        error_result = {
            "success": False,
            "error": f"Backtest error: {str(e)}"
        }
        print(json.dumps(error_result))
        sys.exit(1)


if __name__ == "__main__":
    main()
