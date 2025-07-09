#!/usr/bin/env python3
"""
Check data availability for all tickers from 2015-01-01 to 2025-01-01
"""
import sys
import os
sys.path.append('./server/ml')

from fmp_client import FMPClient
from datetime import datetime, timedelta

def check_ticker_data():
    allTickers = [
        "AAPL", "TSLA", "BABA", "NVDA", "KO", "MSTR", "NFLX", "QQQ", "AMD", "JPM",
        "CRWD", "SPOT", "LLY", "MCD", "IBM", "PEP", "GOOG", "AMZN", "META", "UBER", "WMT"
    ]
    
    start_date = "2015-01-01"
    end_date = "2025-01-01"
    
    print(f"Checking data availability for {len(allTickers)} tickers")
    print(f"Date range: {start_date} to {end_date}")
    print("=" * 50)
    
    fmp_client = FMPClient()
    results = {}
    
    for ticker in allTickers:
        try:
            print(f"Checking {ticker}...", end=" ")
            price_data = fmp_client.getTickerHistoricalPrices(ticker, start_date, end_date)
            
            if price_data:
                data_count = len(price_data)
                first_date = price_data[0].date if price_data else None
                last_date = price_data[-1].date if price_data else None
                
                # Check if we have reasonable amount of data (expect ~2500 trading days in 10 years)
                has_sufficient_data = data_count >= 2000
                
                results[ticker] = {
                    'available': True,
                    'data_points': data_count,
                    'first_date': first_date,
                    'last_date': last_date,
                    'sufficient': has_sufficient_data
                }
                
                status = "✓" if has_sufficient_data else "⚠"
                print(f"{status} {data_count} data points ({first_date} to {last_date})")
                
            else:
                results[ticker] = {
                    'available': False,
                    'data_points': 0,
                    'first_date': None,
                    'last_date': None,
                    'sufficient': False
                }
                print("✗ No data available")
                
        except Exception as e:
            results[ticker] = {
                'available': False,
                'error': str(e),
                'data_points': 0,
                'sufficient': False
            }
            print(f"✗ Error: {e}")
    
    # Summary
    print("\n" + "=" * 50)
    print("SUMMARY:")
    
    available_count = sum(1 for r in results.values() if r['available'])
    sufficient_count = sum(1 for r in results.values() if r.get('sufficient', False))
    
    print(f"Total tickers: {len(allTickers)}")
    print(f"Available: {available_count}/{len(allTickers)}")
    print(f"Sufficient data: {sufficient_count}/{len(allTickers)}")
    
    # Problem tickers
    problem_tickers = [ticker for ticker, result in results.items() if not result.get('sufficient', False)]
    if problem_tickers:
        print(f"\nTickers with issues: {', '.join(problem_tickers)}")
    
    # Good tickers
    good_tickers = [ticker for ticker, result in results.items() if result.get('sufficient', False)]
    if good_tickers:
        print(f"\nReady for use: {', '.join(good_tickers)}")
    
    return results

if __name__ == "__main__":
    check_ticker_data()