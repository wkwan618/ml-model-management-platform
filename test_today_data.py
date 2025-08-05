#!/usr/bin/env python3
"""
Test what FMP returns for today's date when market hasn't closed
"""
import sys
import os
import json
from datetime import datetime, timedelta
sys.path.append('./server/ml')

from fmp_client import FMPClient

def test_today_data():
    print("FMP Today's Data Test")
    print("=" * 40)
    
    fmp_client = FMPClient()
    
    # Get today's date and yesterday
    today = datetime.now().strftime('%Y-%m-%d')
    yesterday = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
    
    print(f"Today: {today}")
    print(f"Yesterday: {yesterday}")
    print()
    
    ticker = "AAPL"
    
    # Test 1: Request just today's data
    print("TEST 1: Requesting today's data only")
    print("-" * 30)
    
    url = f"{fmp_client.base_url}/historical-price-full/{ticker.upper()}"
    params = {
        'from': today,
        'to': today,
        'apikey': fmp_client.api_key
    }
    
    import requests
    try:
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        today_data = response.json()
        
        print("Raw response for today:")
        print(json.dumps(today_data, indent=2))
        
        if 'historical' in today_data and today_data['historical']:
            print(f"\nFound {len(today_data['historical'])} data points for today")
            for item in today_data['historical']:
                print(f"Date: {item['date']}")
                print(f"Open: {item.get('open', 'N/A')}")
                print(f"High: {item.get('high', 'N/A')}")
                print(f"Low: {item.get('low', 'N/A')}")
                print(f"Close: {item.get('close', 'N/A')}")
                print(f"Volume: {item.get('volume', 'N/A')}")
        else:
            print("No data returned for today")
            
    except Exception as e:
        print(f"Error fetching today's data: {e}")
    
    print()
    
    # Test 2: Request last 3 days including today
    print("TEST 2: Requesting last 3 days (including today)")
    print("-" * 30)
    
    three_days_ago = (datetime.now() - timedelta(days=3)).strftime('%Y-%m-%d')
    
    params = {
        'from': three_days_ago,
        'to': today,
        'apikey': fmp_client.api_key
    }
    
    try:
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        recent_data = response.json()
        
        print(f"Requesting data from {three_days_ago} to {today}")
        
        if 'historical' in recent_data and recent_data['historical']:
            print(f"\nFound {len(recent_data['historical'])} data points:")
            for item in recent_data['historical']:
                print(f"  {item['date']}: Open:{item.get('open', 'N/A')}, Close:{item.get('close', 'N/A')}, Volume:{item.get('volume', 'N/A')}")
        else:
            print("No recent data returned")
            
    except Exception as e:
        print(f"Error fetching recent data: {e}")
    
    print()
    
    # Test 3: Check current market hours
    now = datetime.now()
    print("TEST 3: Market Status Check")
    print("-" * 30)
    print(f"Current time: {now.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Day of week: {now.strftime('%A')}")
    
    # US market hours: 9:30 AM - 4:00 PM ET (approximate)
    if now.weekday() < 5:  # Monday = 0, Friday = 4
        print("Weekday - market could be open")
    else:
        print("Weekend - market is closed")

if __name__ == "__main__":
    test_today_data()