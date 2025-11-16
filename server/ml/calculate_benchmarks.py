#!/usr/bin/env python3
"""
Script to calculate SPY and QQQ benchmark equity curves for a given date range.
Used for backfilling benchmark data for historical backtests.

Usage: python3 calculate_benchmarks.py <start_date> <end_date> <starting_capital>
Output: JSON with spyBenchmark and qqqBenchmark arrays
"""

import sys
import json
import os
from datetime import datetime, timedelta
import requests

def fetch_price_data(ticker: str, start_date: str, end_date: str) -> dict:
    """
    Fetch historical price data from FMP API.
    
    Args:
        ticker: Stock ticker symbol
        start_date: Start date in YYYY-MM-DD format
        end_date: End date in YYYY-MM-DD format
        
    Returns:
        Dictionary mapping date strings to closing prices
    """
    api_key = os.environ.get('FMP_API_KEY')
    if not api_key:
        raise ValueError("FMP_API_KEY environment variable not set")
    
    url = f"https://financialmodelingprep.com/api/v3/historical-price-full/{ticker}"
    params = {
        'from': start_date,
        'to': end_date,
        'apikey': api_key
    }
    
    response = requests.get(url, params=params, timeout=30)
    response.raise_for_status()
    
    data = response.json()
    if 'historical' not in data:
        raise ValueError(f"No historical data found for {ticker}")
    
    # Create date -> price mapping
    price_map = {}
    for point in data['historical']:
        price_map[point['date']] = point['close']
    
    return price_map

def calculate_benchmark_equity(ticker: str, start_date: str, end_date: str, starting_capital: float) -> list | None:
    """
    Calculate buy-and-hold equity curve for a benchmark ticker.
    
    Args:
        ticker: Benchmark ticker (SPY or QQQ)
        start_date: Start date in YYYY-MM-DD format
        end_date: End date in YYYY-MM-DD format
        starting_capital: Starting capital amount
        
    Returns:
        List of {date, equity} points or None if calculation fails
    """
    try:
        price_data = fetch_price_data(ticker, start_date, end_date)
        
        if not price_data:
            print(f"Warning: No price data for {ticker}", file=sys.stderr)
            return None
        
        # Get prices in chronological order
        sorted_dates = sorted(price_data.keys())
        if not sorted_dates:
            return None
        
        # Calculate shares purchased on first day
        initial_price = price_data[sorted_dates[0]]
        shares = starting_capital / initial_price
        
        # Build equity curve
        equity_curve = []
        for date_str in sorted_dates:
            price = price_data[date_str]
            equity = shares * price
            equity_curve.append({
                'date': date_str,
                'equity': round(equity, 2)
            })
        
        return equity_curve
        
    except Exception as e:
        print(f"Error calculating {ticker} benchmark: {e}", file=sys.stderr)
        return None

def main():
    if len(sys.argv) != 4:
        print("Usage: python3 calculate_benchmarks.py <start_date> <end_date> <starting_capital>", file=sys.stderr)
        sys.exit(1)
    
    try:
        start_date = sys.argv[1]
        end_date = sys.argv[2]
        starting_capital = float(sys.argv[3])
        
        # Validate date format
        datetime.strptime(start_date, '%Y-%m-%d')
        datetime.strptime(end_date, '%Y-%m-%d')
        
        # Calculate SPY benchmark
        spy_benchmark = calculate_benchmark_equity('SPY', start_date, end_date, starting_capital)
        
        # Calculate QQQ benchmark
        qqq_benchmark = calculate_benchmark_equity('QQQ', start_date, end_date, starting_capital)
        
        # If both benchmarks failed, exit with error
        if spy_benchmark is None and qqq_benchmark is None:
            print("Failed to calculate both SPY and QQQ benchmarks", file=sys.stderr)
            sys.exit(1)
        
        # Output JSON (may contain null for failed benchmarks)
        result = {
            'spyBenchmark': spy_benchmark,
            'qqqBenchmark': qqq_benchmark
        }
        
        print(json.dumps(result))
        
    except Exception as e:
        print(f"Error calculating benchmarks: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
