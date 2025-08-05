#!/usr/bin/env python3
"""
Test the enhanced FMP client with intraday data support
"""
import sys
import os
import json
from datetime import datetime, timedelta
sys.path.append('./server/ml')

from fmp_client import FMPClient

def test_intraday_functionality():
    print("Enhanced FMP Intraday Data Test")
    print("=" * 50)
    
    fmp_client = FMPClient()
    
    today = datetime.now().strftime('%Y-%m-%d')
    yesterday = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
    
    print(f"Today: {today}")
    print(f"Yesterday: {yesterday}")
    print()
    
    ticker = "AAPL"
    
    # Test 1: Real-time quote
    print("TEST 1: Real-time Quote Data")
    print("-" * 30)
    
    quote = fmp_client.getRealTimeQuote(ticker)
    if quote:
        print("Real-time quote structure:")
        for key, value in quote.items():
            print(f"  {key}: {value}")
    else:
        print("No real-time quote data available")
    
    print()
    
    # Test 2: Enhanced historical data including today
    print("TEST 2: Enhanced Historical Data (including today)")
    print("-" * 30)
    
    # Request data from yesterday to today
    price_data = fmp_client.getTickerHistoricalPrices(ticker, yesterday, today)
    
    print(f"Retrieved {len(price_data)} data points:")
    for price in price_data:
        # Mark today's data specially
        marker = " (INTRADAY)" if price.date == today else " (COMPLETED)"
        print(f"  {price.date}{marker}: O:{price.open:.2f}, H:{price.high:.2f}, L:{price.low:.2f}, C:{price.close:.2f}, V:{price.volume:,}")
    
    print()
    
    # Test 3: Compare with original method behavior
    print("TEST 3: Scenario Analysis")
    print("-" * 30)
    
    if quote:
        has_open = quote.get('open') and quote.get('open') != 0
        has_current_price = quote.get('price') and quote.get('price') != 0
        
        print(f"Market Status for {ticker}:")
        print(f"  Has opening price: {has_open}")
        print(f"  Has current price: {has_current_price}")
        
        if has_open:
            if has_current_price:
                print(f"  Scenario: Market is open with intraday data")
                print(f"  Open: ${quote.get('open', 0):.2f}")
                print(f"  Current High: ${quote.get('high', 0):.2f}")
                print(f"  Current Low: ${quote.get('low', 0):.2f}")
                print(f"  Current Price: ${quote.get('price', 0):.2f}")
            else:
                print(f"  Scenario: Market opened but no current price data")
        else:
            print(f"  Scenario: Market not open yet or no opening data")
    
    print()
    
    # Test 4: Weekend/After-hours behavior
    now = datetime.now()
    print("TEST 4: Market Hours Context")
    print("-" * 30)
    print(f"Current time: {now.strftime('%Y-%m-%d %H:%M:%S %A')}")
    
    if now.weekday() >= 5:  # Saturday = 5, Sunday = 6
        print("Weekend: Market is closed")
    elif now.hour < 9 or (now.hour == 9 and now.minute < 30):
        print("Pre-market: Regular trading hasn't started")
    elif now.hour >= 16:
        print("After-hours: Regular trading has ended")
    else:
        print("Market hours: Regular trading session")

if __name__ == "__main__":
    test_intraday_functionality()