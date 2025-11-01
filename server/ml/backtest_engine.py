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
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from dataclasses import dataclass, asdict

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from fmp_client import FMPClient
from predict_api import predict_with_chart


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
    batchNumber: int = 1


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
    allocation_type: str = "fixed"  # 'fixed' or 'custom'
    lookback_days: int = 20  # Default lookback period for model
    custom_allocations: Optional[Dict[str, float]] = None  # Ticker -> allocation percentage mapping


def get_or_create_prediction(ticker: str, as_of_date: str, lookback_days: int, model_file_path: str, model_id: Optional[int] = None) -> tuple[Dict, bool]:
    """
    Check cache for existing prediction, or generate new one if not found.
    
    Args:
        ticker: Stock ticker symbol
        as_of_date: Date for prediction (YYYY-MM-DD)
        lookback_days: Lookback period for model
        model_file_path: Path to model file
        model_id: Optional model ID for cache lookup
        
    Returns:
        tuple: (prediction_result, cache_hit)
            - prediction_result: Dict with prediction data
            - cache_hit: True if from cache, False if newly generated
    """
    # If no model_id provided, we can't check cache - generate new prediction
    if not model_id:
        result = predict_with_chart(ticker, as_of_date, lookback_days, model_file_path)
        return result, False
    
    try:
        # Try to get cached prediction from database
        db_url = os.environ.get('DATABASE_URL')
        if not db_url:
            # No database configured, generate new prediction
            result = predict_with_chart(ticker, as_of_date, lookback_days, model_file_path)
            return result, False
        
        conn = psycopg2.connect(db_url)
        cursor = conn.cursor()
        
        # Check for existing prediction
        cursor.execute("""
            SELECT prediction, confidence, "upProbability", "downProbability"
            FROM predictions
            WHERE ticker = %s AND "asOfDate" = %s AND "modelId" = %s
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
    
    # Cache miss or error - generate new prediction
    result = predict_with_chart(ticker, as_of_date, lookback_days, model_file_path)
    
    # Save the new prediction to cache for future use
    if result.get('success') and result.get('prediction') and model_id:
        try:
            conn = psycopg2.connect(db_url)
            cursor = conn.cursor()
            
            prediction_data = result['prediction']
            cursor.execute("""
                INSERT INTO predictions 
                ("modelId", ticker, "asOfDate", prediction, confidence, "upProbability", "downProbability")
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
    
    def __init__(self, config: BacktestConfig, model_id: Optional[int] = None):
        self.config = config
        self.model_id = model_id  # For cache lookup
        self.fmp_client = FMPClient()
        self.trades: List[Trade] = []
        self.equity_history: List[Dict] = []
        self.current_equity = config.starting_capital
        self.active_positions: List[Dict] = []  # Track active positions with their exit dates
        self.cache_hits = 0  # Track cache performance
        self.cache_misses = 0
    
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
        
    def run_backtest(self) -> Dict:
        """
        Execute the backtest simulation
        
        Returns:
            Dictionary with trades and performance metrics
        """
        try:
            if self.config.multiple_batch:
                return self._run_multiple_batch_backtest()
            else:
                return self._run_single_batch_backtest()
                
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
        
        # Initialize equity tracking
        self.equity_history.append({
            'date': start_date.strftime('%Y-%m-%d'),
            'equity': self.current_equity
        })
        
        # Generate trading dates (step by holding_period_days)
        current_date = start_date
        trading_dates = []
        
        while current_date <= end_date:
            trading_dates.append(current_date)
            current_date += timedelta(days=self.config.holding_period_days)
        
        print(f"Backtesting {len(self.config.tickers)} tickers over {len(trading_dates)} periods", file=sys.stderr)
        
        # Process each trading date
        for date_idx, entry_date in enumerate(trading_dates):
            entry_date_str = entry_date.strftime('%Y-%m-%d')
            
            # Calculate exit date (holding_period_days later)
            exit_date = entry_date + timedelta(days=self.config.holding_period_days)
            exit_date_str = exit_date.strftime('%Y-%m-%d')
            
            # Skip if exit date is beyond backtest range
            if exit_date > end_date:
                print(f"Skipping {entry_date_str} - exit date {exit_date_str} beyond backtest range", file=sys.stderr)
                break
            
            print(f"\nProcessing period {date_idx + 1}/{len(trading_dates)}: {entry_date_str} -> {exit_date_str}", file=sys.stderr)
            
            # Process each ticker for this date
            for ticker in self.config.tickers:
                try:
                    # Check cache first, then generate prediction if needed
                    prediction_result, cache_hit = get_or_create_prediction(
                        ticker=ticker,
                        as_of_date=entry_date_str,
                        lookback_days=self.config.lookback_days,
                        model_file_path=self.config.model_path,
                        model_id=self.model_id
                    )
                    
                    # Track cache performance
                    if cache_hit:
                        self.cache_hits += 1
                    else:
                        self.cache_misses += 1
                    
                    if not prediction_result.get('success'):
                        print(f"Prediction failed for {ticker} on {entry_date_str}: {prediction_result.get('error')}", file=sys.stderr)
                        continue
                    
                    # Extract prediction details
                    prediction = prediction_result['prediction']
                    confidence = prediction.get('confidence', 0)
                    pred_direction = prediction.get('prediction', 'Unknown')
                    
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
                    
                    # Get entry and exit prices
                    entry_price = self._get_price_on_date(ticker, entry_date_str)
                    exit_price = self._get_price_on_date(ticker, exit_date_str)
                    
                    if entry_price is None or exit_price is None:
                        print(f"Skipping {ticker} - missing price data", file=sys.stderr)
                        continue
                    
                    # Calculate position size using allocation for this ticker
                    allocation_pct = self._get_allocation_pct_for_ticker(ticker)
                    max_position_value = self.current_equity * (allocation_pct / 100.0)
                    shares = int(max_position_value / entry_price)
                    
                    if shares <= 0:
                        print(f"Skipping {ticker} - insufficient capital for trade", file=sys.stderr)
                        continue
                    
                    # Calculate P&L
                    if trade_direction == 'long':
                        pnl = (exit_price - entry_price) * shares
                    else:  # short
                        pnl = (entry_price - exit_price) * shares
                    
                    pnl_pct = (pnl / (entry_price * shares)) * 100
                    
                    # Create trade record
                    trade = Trade(
                        ticker=ticker,
                        entryDate=entry_date_str,
                        exitDate=exit_date_str,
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
                    
                    print(f"Trade executed: {ticker} {trade_direction} {shares} shares @ ${entry_price:.2f} -> ${exit_price:.2f}, P&L: ${pnl:.2f} ({pnl_pct:.2f}%)", file=sys.stderr)
                    
                except Exception as e:
                    print(f"Error processing {ticker} on {entry_date_str}: {str(e)}", file=sys.stderr)
                    continue
            
            # Record equity after this trading period
            self.equity_history.append({
                'date': exit_date_str,
                'equity': self.current_equity
            })
        
        # Calculate performance metrics
        performance = self._calculate_performance()
        
        # Format results with cache statistics
        total_predictions = self.cache_hits + self.cache_misses
        cache_hit_rate = (self.cache_hits / total_predictions * 100) if total_predictions > 0 else 0
        
        results = {
            'success': True,
            'trades': [asdict(trade) for trade in self.trades],
            'performance': performance,
            'cache_stats': {
                'cache_hits': self.cache_hits,
                'cache_misses': self.cache_misses,
                'total_predictions': total_predictions,
                'cache_hit_rate': round(cache_hit_rate, 2)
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
                'multiple_batch': False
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
        
        batch_number = 1
        
        # Process each trading day
        for day_idx, current_date in enumerate(all_trading_days):
            current_date_str = current_date.strftime('%Y-%m-%d')
            
            print(f"\nProcessing day {day_idx + 1}/{len(all_trading_days)}: {current_date_str} (Batch {batch_number})", file=sys.stderr)
            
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
                    entryDate=position['entry_date'],
                    exitDate=current_date_str,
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
            
            # Step 2: Calculate available budget
            available_budget = self._get_available_budget()
            
            print(f"Current equity: ${self.current_equity:.2f}, Available budget: ${available_budget:.2f}, Active positions: {len(self.active_positions)}", file=sys.stderr)
            
            # Step 3: Run predictions for all tickers and open new positions
            for ticker in self.config.tickers:
                try:
                    # Check cache first, then generate prediction if needed
                    prediction_result, cache_hit = get_or_create_prediction(
                        ticker=ticker,
                        as_of_date=current_date_str,
                        lookback_days=self.config.lookback_days,
                        model_file_path=self.config.model_path,
                        model_id=self.model_id
                    )
                    
                    # Track cache performance
                    if cache_hit:
                        self.cache_hits += 1
                    else:
                        self.cache_misses += 1
                    
                    if not prediction_result.get('success'):
                        print(f"Prediction failed for {ticker} on {current_date_str}: {prediction_result.get('error')}", file=sys.stderr)
                        continue
                    
                    # Extract prediction details
                    prediction = prediction_result['prediction']
                    confidence = prediction.get('confidence', 0)
                    pred_direction = prediction.get('prediction', 'Unknown')
                    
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
                    
                    # Get entry price
                    entry_price = self._get_price_on_date(ticker, current_date_str)
                    
                    if entry_price is None:
                        print(f"Skipping {ticker} - missing price data", file=sys.stderr)
                        continue
                    
                    # Calculate position size using available budget and allocation for this ticker
                    allocation_pct = self._get_allocation_pct_for_ticker(ticker)
                    max_position_value = available_budget * (allocation_pct / 100.0)
                    shares = int(max_position_value / entry_price)
                    
                    if shares <= 0:
                        print(f"Skipping {ticker} - insufficient available budget for trade", file=sys.stderr)
                        continue
                    
                    # Calculate exit date
                    exit_date = current_date + timedelta(days=self.config.holding_period_days)
                    exit_date_str = exit_date.strftime('%Y-%m-%d')
                    
                    # Skip if exit date is beyond backtest range
                    if exit_date > end_date:
                        print(f"Skipping {ticker} - exit date {exit_date_str} beyond backtest range", file=sys.stderr)
                        continue
                    
                    # Create active position
                    position = {
                        'entry_date': current_date_str,
                        'exit_date': exit_date_str,
                        'ticker': ticker,
                        'shares': shares,
                        'entry_price': entry_price,
                        'direction': trade_direction,
                        'confidence': confidence,
                        'prediction': pred_direction,
                        'batch_number': batch_number
                    }
                    
                    self.active_positions.append(position)
                    
                    # Update available budget (capital is now tied up)
                    available_budget -= (shares * entry_price)
                    
                    print(f"Opened position: {ticker} {trade_direction} {shares} shares @ ${entry_price:.2f}, exit planned for {exit_date_str}", file=sys.stderr)
                    
                except Exception as e:
                    print(f"Error processing {ticker} on {current_date_str}: {str(e)}", file=sys.stderr)
                    continue
            
            # Step 4: Track equity history daily
            self.equity_history.append({
                'date': current_date_str,
                'equity': self.current_equity
            })
            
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
        
        # Format results with cache statistics
        total_predictions = self.cache_hits + self.cache_misses
        cache_hit_rate = (self.cache_hits / total_predictions * 100) if total_predictions > 0 else 0
        
        results = {
            'success': True,
            'trades': [asdict(trade) for trade in self.trades],
            'performance': performance,
            'cache_stats': {
                'cache_hits': self.cache_hits,
                'cache_misses': self.cache_misses,
                'total_predictions': total_predictions,
                'cache_hit_rate': round(cache_hit_rate, 2)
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
                'multiple_batch': True
            }
        }
        
        return results
    
    def _get_available_budget(self) -> float:
        """
        Calculate available budget by subtracting capital tied up in active positions
        from current equity
        
        Returns:
            Available budget for new positions
        """
        tied_up_capital = 0.0
        
        for position in self.active_positions:
            tied_up_capital += position['shares'] * position['entry_price']
        
        available = self.current_equity - tied_up_capital
        
        return max(0.0, available)  # Ensure non-negative
    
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
                'equityHistory': self.equity_history
            }
        
        total_return = self.current_equity - self.config.starting_capital
        total_return_pct = (total_return / self.config.starting_capital) * 100
        
        winning_trades = sum(1 for trade in self.trades if trade.pnl > 0)
        losing_trades = sum(1 for trade in self.trades if trade.pnl <= 0)
        total_trades = len(self.trades)
        
        win_rate = (winning_trades / total_trades * 100) if total_trades > 0 else 0
        
        # Calculate additional metrics
        winning_pnl = sum(trade.pnl for trade in self.trades if trade.pnl > 0)
        losing_pnl = sum(trade.pnl for trade in self.trades if trade.pnl <= 0)
        
        avg_win = winning_pnl / winning_trades if winning_trades > 0 else 0
        avg_loss = losing_pnl / losing_trades if losing_trades > 0 else 0
        
        # Calculate Sharpe Ratio
        sharpe_ratio = self._calculate_sharpe_ratio()
        
        # Calculate Max Drawdown
        max_drawdown = self._calculate_max_drawdown()
        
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
            'equityHistory': self.equity_history
        }
    
    def _calculate_sharpe_ratio(self) -> Optional[float]:
        """
        Calculate Sharpe Ratio from equity history
        Assumes risk-free rate of 0 for simplicity
        """
        if len(self.equity_history) < 2:
            return None
        
        # Calculate period returns
        returns = []
        for i in range(1, len(self.equity_history)):
            prev_equity = self.equity_history[i - 1]['equity']
            curr_equity = self.equity_history[i]['equity']
            
            if prev_equity > 0:
                period_return = (curr_equity - prev_equity) / prev_equity
                returns.append(period_return)
        
        if not returns or len(returns) < 2:
            return None
        
        # Calculate mean and standard deviation of returns
        import numpy as np
        returns_array = np.array(returns)
        mean_return = np.mean(returns_array)
        std_return = np.std(returns_array, ddof=1)
        
        # Avoid division by zero
        if std_return == 0:
            return None
        
        # Sharpe ratio (assuming risk-free rate = 0)
        sharpe_ratio = mean_return / std_return
        
        # Annualize the Sharpe ratio
        # Approximate periods per year based on holding period
        periods_per_year = 252 / self.config.holding_period_days  # 252 trading days per year
        annualized_sharpe = sharpe_ratio * (periods_per_year ** 0.5)
        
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
            allocation_type=args.get('allocation_type', 'fixed'),
            custom_allocations=args.get('custom_allocations', {})
        )
        
        # Validate strategy type
        if config.strategy_type not in ['long', 'short', 'long_short']:
            raise ValueError(f"Invalid strategy_type: {config.strategy_type}. Must be 'long', 'short', or 'long_short'")
        
        # Get model_id for cache lookup (optional)
        model_id = args.get('model_id', None)
        
        # Run backtest
        engine = BacktestEngine(config, model_id=model_id)
        result = engine.run_backtest()
        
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
