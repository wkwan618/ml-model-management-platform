#!/usr/bin/env python3
"""
Test the weekend date logic to see current behavior
"""
import sys
import os
sys.path.append(os.path.join(os.path.dirname(__file__), 'server/ml'))

from fmp_client import FMPClient
from datetime import datetime, timedelta
import pandas as pd

def test_weekend_data_logic():
    """Test what happens when we request data as of a weekend"""
    print("Testing Weekend Data Logic")
    print("=" * 50)
    
    # Test with a Saturday date
    saturday_date = "2025-08-09"  # This should be a Saturday
    friday_date = "2025-08-08"   # This should be Friday
    
    print(f"Saturday date: {saturday_date}")
    print(f"Friday date: {friday_date}")
    
    # Check what day of week these actually are
    saturday_datetime = datetime.strptime(saturday_date, '%Y-%m-%d')
    friday_datetime = datetime.strptime(friday_date, '%Y-%m-%d')
    
    print(f"Saturday is weekday: {saturday_datetime.weekday()} (6=Sunday, 0=Monday)")
    print(f"Friday is weekday: {friday_datetime.weekday()}")
    print()
    
    fmp_client = FMPClient()
    
    print("TEST 1: Request data as of Saturday")
    print("-" * 40)
    start_date = (saturday_datetime - timedelta(days=20)).strftime('%Y-%m-%d')
    saturday_data = fmp_client.getTickerHistoricalPrices("AAPL", start_date, saturday_date)
    
    print(f"Data points returned: {len(saturday_data)}")
    if saturday_data:
        print("Last 5 dates returned:")
        for i, item in enumerate(saturday_data[-5:]):
            print(f"  {i+1}: {item.date} (Close: ${item.close:.2f})")
    print()
    
    print("TEST 2: Request data as of Friday")
    print("-" * 40)
    start_date = (friday_datetime - timedelta(days=20)).strftime('%Y-%m-%d')
    friday_data = fmp_client.getTickerHistoricalPrices("AAPL", start_date, friday_date)
    
    print(f"Data points returned: {len(friday_data)}")
    if friday_data:
        print("Last 5 dates returned:")
        for i, item in enumerate(friday_data[-5:]):
            print(f"  {i+1}: {item.date} (Close: ${item.close:.2f})")
    print()
    
    print("COMPARISON:")
    print("-" * 40)
    if saturday_data and friday_data:
        print(f"Saturday request returned {len(saturday_data)} data points")
        print(f"Friday request returned {len(friday_data)} data points")
        
        # Check if last 5 are the same
        saturday_last_5 = [item.date for item in saturday_data[-5:]]
        friday_last_5 = [item.date for item in friday_data[-5:]]
        
        print(f"Saturday last 5 dates: {saturday_last_5}")
        print(f"Friday last 5 dates: {friday_last_5}")
        
        if saturday_last_5 == friday_last_5:
            print("✓ Both requests return the same last 5 trading days")
        else:
            print("✗ Different data returned")

if __name__ == "__main__":
    test_weekend_data_logic()