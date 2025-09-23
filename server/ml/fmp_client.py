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
    
    def getRealTimeQuote(self, ticker: str) -> Optional[Dict]:
        """
        Get real-time quote data for a ticker
        
        Args:
            ticker: Stock symbol (e.g., 'AAPL', 'SPY')
            
        Returns:
            Dict with current price data or None if not available
        """
        url = f"{self.base_url}/quote/{ticker.upper()}"
        params = {'apikey': self.api_key}
        
        try:
            print(f"DEBUG: Getting real-time quote for {ticker}", file=sys.stderr)
            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            
            data = response.json()
            
            if isinstance(data, list) and len(data) > 0:
                quote = data[0]  # FMP returns array with single quote
                return {
                    'symbol': quote.get('symbol'),
                    'price': quote.get('price'),
                    'open': quote.get('open'),
                    'high': quote.get('dayHigh'),
                    'low': quote.get('dayLow'),
                    'volume': quote.get('volume'),
                    'previousClose': quote.get('previousClose'),
                    'change': quote.get('change'),
                    'changesPercentage': quote.get('changesPercentage')
                }
            
            return None
            
        except Exception as e:
            print(f"Error fetching real-time quote for {ticker}: {e}", file=sys.stderr)
            return None
    
    def getTickerHistoricalPrices(self, ticker: str, start_date: str, end_date: str) -> List[PriceData]:
        """
        Get historical price data for a ticker between start and end dates
        Enhanced to include intraday data for current trading day
        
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
            
            historical_data = data.get('historical', [])
            
            # Convert to PriceData objects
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
            
            # NEW APPROACH: Market hours based logic
            today = datetime.now().strftime('%Y-%m-%d')
            if end_date >= today:
                # Check if market is open for trading
                if self._isMarketOpen():
                    # Market is open - try to add intraday data
                    intraday_data = self._getIntradayDataForToday(ticker, today, prices)
                    if intraday_data:
                        prices.append(intraday_data)
                        print(f"DEBUG: Market is open - Added intraday data for {ticker} on {today}", file=sys.stderr)
                    else:
                        print(f"DEBUG: Market is open but no valid intraday data for {ticker} on {today}", file=sys.stderr)
                else:
                    # Market is NOT open - remove any today data that FMP might have included
                    prices = [p for p in prices if p.date < today]
                    print(f"DEBUG: Market is closed - Excluded today ({today}) for {ticker}", file=sys.stderr)
            
            return prices
            
        except requests.exceptions.RequestException as e:
            print(f"Error fetching data from FMP for {ticker}: {e}", file=sys.stderr)
            return []
        except Exception as e:
            print(f"Unexpected error fetching {ticker} data: {e}", file=sys.stderr)
            return []
    
    def _getIntradayDataForToday(self, ticker: str, today: str, existing_prices: List[PriceData]) -> Optional[PriceData]:
        """
        Get intraday data for today if available
        
        Scenarios:
        1. No opening yet: Return None (keep as is)
        2. Has opening but no close: Use open, high so far, low so far, current price as close
        3. Has opening and close: Include completed data
        
        Args:
            ticker: Stock symbol
            today: Today's date in YYYY-MM-DD format
            existing_prices: List of existing price data to check for today's completed data
            
        Returns:
            PriceData object for today or None
        """
        # Check if we already have completed data for today
        for price in existing_prices:
            if price.date == today:
                print(f"DEBUG: Already have completed data for {ticker} on {today}", file=sys.stderr)
                return None
        
        # Try to get real-time quote
        quote = self.getRealTimeQuote(ticker)
        if not quote:
            return None
        
        # Check if market has opened (has opening price)
        if not quote.get('open') or quote.get('open') == 0:
            print(f"DEBUG: No opening price yet for {ticker} on {today}", file=sys.stderr)
            return None
        
        # We have an opening price, create intraday data
        open_price = float(quote['open'])
        high_price = float(quote.get('high', quote.get('price', open_price)))
        low_price = float(quote.get('low', quote.get('price', open_price)))
        current_price = float(quote.get('price', open_price))
        volume = int(quote.get('volume', 0))
        
        # CRITICAL: Only include intraday data if current price is meaningfully different from open
        # This prevents repetition issues when current price is stale/unchanged
        price_change_threshold = 0.001  # 0.1% minimum change required
        price_change_pct = abs(current_price - open_price) / open_price if open_price > 0 else 0
        
        if price_change_pct < price_change_threshold and existing_prices:
            # Current price looks stale, check if it matches yesterday's close
            latest_price = max(existing_prices, key=lambda x: x.date)
            if abs(current_price - latest_price.close) < (latest_price.close * 0.001):
                print(f"DEBUG: Current price {current_price} appears stale (matches yesterday's close {latest_price.close}), skipping intraday data for {ticker} on {today}", file=sys.stderr)
                return None
        
        # Use current price as closing price for intraday data
        intraday_price = PriceData(
            date=today,
            open=open_price,
            high=high_price,
            low=low_price,
            close=current_price,  # Current price as "close" for intraday
            volume=volume
        )
        
        print(f"DEBUG: Created intraday data for {ticker}: O:{open_price:.2f}, H:{high_price:.2f}, L:{low_price:.2f}, C:{current_price:.2f}", file=sys.stderr)
        return intraday_price
    
    def _isMarketOpen(self) -> bool:
        """
        Check if US stock market is currently open
        
        Market hours: Monday-Friday 9:30 AM - 4:00 PM ET
        
        Returns:
            True if market is open, False otherwise
        """
        try:
            import pytz
            from datetime import datetime
            
            # Get current time in ET
            et_tz = pytz.timezone('US/Eastern')
            now_et = datetime.now(et_tz)
            
            # Check if it's a weekday (0=Monday, 6=Sunday)
            if now_et.weekday() >= 5:  # Saturday or Sunday
                return False
            
            # Check if it's during market hours (9:30 AM - 4:00 PM ET)
            market_open = now_et.replace(hour=9, minute=30, second=0, microsecond=0)
            market_close = now_et.replace(hour=16, minute=0, second=0, microsecond=0)
            
            is_open = market_open <= now_et <= market_close
            print(f"DEBUG: Market hours check - Current ET time: {now_et.strftime('%Y-%m-%d %H:%M:%S')}, Market open: {is_open}", file=sys.stderr)
            
            return is_open
            
        except ImportError:
            # Fallback: If pytz not available, use simple UTC-based check
            # Assume market is open Mon-Fri 13:30-20:00 UTC (approximation)
            now_utc = datetime.utcnow()
            
            if now_utc.weekday() >= 5:  # Weekend
                return False
            
            # Simple UTC approximation (may not account for DST)
            hour = now_utc.hour
            is_open = 13 <= hour < 20  # Rough approximation
            print(f"DEBUG: Fallback market check - UTC hour: {hour}, Market open: {is_open}", file=sys.stderr)
            
            return is_open
        except Exception as e:
            print(f"DEBUG: Error checking market hours: {e}, defaulting to closed", file=sys.stderr)
            return False

# Global instance
FMP = FMPClient()