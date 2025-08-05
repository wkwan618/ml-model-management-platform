#!/usr/bin/env python3
"""
Test script to show FMP API data format
"""
import sys
import os
import json
sys.path.append('./server/ml')

from fmp_client import FMPClient

def test_fmp_data():
    print("FMP API Data Format Test")
    print("=" * 50)
    
    fmp_client = FMPClient()
    
    # Test with a single ticker for a short period
    ticker = "AAPL"
    start_date = "2024-07-01"
    end_date = "2024-07-05"
    
    print(f"Fetching {ticker} data from {start_date} to {end_date}")
    print()
    
    # Get the raw data to show what FMP returns
    url = f"{fmp_client.base_url}/historical-price-full/{ticker.upper()}"
    params = {
        'from': start_date,
        'to': end_date,
        'apikey': fmp_client.api_key
    }
    
    import requests
    try:
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        raw_data = response.json()
        
        print("RAW FMP API RESPONSE:")
        print("-" * 30)
        print(json.dumps(raw_data, indent=2))
        print()
        
        print("PARSED DATA STRUCTURE:")
        print("-" * 30)
        
        if 'historical' in raw_data:
            historical = raw_data['historical']
            print(f"Number of data points: {len(historical)}")
            print()
            
            print("Sample data point structure:")
            if historical:
                sample = historical[0]
                for key, value in sample.items():
                    print(f"  {key}: {value} ({type(value).__name__})")
            print()
            
            print("First 3 data points:")
            for i, item in enumerate(historical[:3]):
                print(f"  Day {i+1}: {item['date']} - Open:{item['open']}, High:{item['high']}, Low:{item['low']}, Close:{item['close']}, Volume:{item['volume']}")
        
        print()
        print("CONVERTED TO OUR PriceData OBJECTS:")
        print("-" * 30)
        
        price_data = fmp_client.getTickerHistoricalPrices(ticker, start_date, end_date)
        
        print(f"Number of PriceData objects: {len(price_data)}")
        print()
        
        if price_data:
            print("PriceData object structure:")
            sample = price_data[0]
            print(f"  date: {sample.date} ({type(sample.date).__name__})")
            print(f"  open: {sample.open} ({type(sample.open).__name__})")
            print(f"  high: {sample.high} ({type(sample.high).__name__})")
            print(f"  low: {sample.low} ({type(sample.low).__name__})")
            print(f"  close: {sample.close} ({type(sample.close).__name__})")
            print(f"  volume: {sample.volume} ({type(sample.volume).__name__})")
            print()
            
            print("All data points (sorted by date):")
            for price in price_data:
                print(f"  {price.date}: O:{price.open:.2f}, H:{price.high:.2f}, L:{price.low:.2f}, C:{price.close:.2f}, V:{price.volume:,}")
    
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    test_fmp_data()