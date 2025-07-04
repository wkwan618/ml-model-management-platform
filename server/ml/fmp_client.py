"""
Financial Modeling Prep (FMP) API client for historical price data
"""
import sys
import requests
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from dataclasses import dataclass

@dataclass
class PriceData:
    """Price data structure for a single trading day"""
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: int

class FMPClient:
    """Client for Financial Modeling Prep API"""
    
    def __init__(self, api_key: str = None):
        import os
        self.api_key = api_key or os.getenv('FMP_API_KEY') or "demo"
        self.base_url = "https://financialmodelingprep.com/api/v3"
        
        # Debug API key status
        if self.api_key == "demo":
            print(f"WARNING: Using demo FMP API key - limited functionality", file=sys.stderr)
        else:
            print(f"INFO: Using FMP API key: {self.api_key[:8]}...", file=sys.stderr)
    
    def getTickerHistoricalPrices(self, ticker: str, start_date: str, end_date: str) -> List[PriceData]:
        """
        Get historical price data for a ticker between start and end dates
        
        Args:
            ticker: Stock symbol (e.g., 'AAPL', 'SPY')
            start_date: Start date in YYYY-MM-DD format
            end_date: End date in YYYY-MM-DD format
            
        Returns:
            List of PriceData objects sorted by date (oldest first)
        """
        url = f"{self.base_url}/historical-price-full/{ticker.upper()}"
        params = {
            'from': start_date,
            'to': end_date,
            'apikey': self.api_key
        }
        
        try:
            print(f"DEBUG: Making FMP API request to {url} with key: {self.api_key[:8]}...", file=sys.stderr)
            response = requests.get(url, params=params, timeout=30)
            response.raise_for_status()
            
            data = response.json()
            
            # Check for API key errors
            if 'Error Message' in data:
                print(f"FMP API ERROR: {data['Error Message']}", file=sys.stderr)
                if 'API key' in data['Error Message'] or 'Invalid API' in data['Error Message']:
                    raise Exception(f"FMP API Key Error: {data['Error Message']}")
                return []
            
            if 'historical' not in data:
                print(f"No historical data found for {ticker}", file=sys.stderr)
                return []
            
            historical_data = data['historical']
            
            # Convert to PriceData objects and sort by date (oldest first)
            prices = []
            for item in historical_data:
                try:
                    price_data = PriceData(
                        date=item['date'],
                        open=float(item['open']),
                        high=float(item['high']),
                        low=float(item['low']),
                        close=float(item['close']),
                        volume=int(item['volume']) if item['volume'] else 0
                    )
                    prices.append(price_data)
                except (ValueError, KeyError) as e:
                    print(f"Error parsing price data for {ticker} on {item.get('date', 'unknown')}: {e}", file=sys.stderr)
                    continue
            
            # Sort by date (oldest first)
            prices.sort(key=lambda x: x.date)
            
            return prices
            
        except requests.exceptions.RequestException as e:
            print(f"Error fetching data from FMP for {ticker}: {e}", file=sys.stderr)
            return []
        except Exception as e:
            print(f"Unexpected error fetching {ticker} data: {e}", file=sys.stderr)
            return []

# Global instance
FMP = FMPClient()