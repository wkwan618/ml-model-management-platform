"""
Financial Modeling Prep (FMP) API client for historical price data
"""
import sys
import os
import requests
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass
import psycopg2
from psycopg2.extras import RealDictCursor
from concurrent.futures import ProcessPoolExecutor, as_completed
import time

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
    
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv('FMP_API_KEY') or "demo"
        self.base_url = "https://financialmodelingprep.com/api/v3"
        self.database_url = os.getenv('DATABASE_URL')
        
        # Debug API key status
        if self.api_key == "demo":
            print(f"WARNING: Using demo FMP API key - limited functionality", file=sys.stderr)
        else:
            print(f"INFO: Using FMP API key: {self.api_key[:8]}...", file=sys.stderr)
    
    def _get_db_connection(self):
        """Get database connection"""
        if not self.database_url:
            return None
        return psycopg2.connect(self.database_url)
    
    def _get_cached_prices(self, ticker: str, start_date: str, end_date: str) -> List[PriceData]:
        """
        Get cached price data from database
        
        Args:
            ticker: Stock symbol
            start_date: Start date in YYYY-MM-DD format
            end_date: End date in YYYY-MM-DD format
            
        Returns:
            List of PriceData objects from cache, empty list if not cached
        """
        try:
            conn = self._get_db_connection()
            if not conn:
                return []
            
            with conn.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    """
                    SELECT ticker, date, open, high, low, close, volume
                    FROM price_cache
                    WHERE ticker = %s AND date >= %s AND date <= %s
                    ORDER BY date ASC
                    """,
                    (ticker.upper(), start_date, end_date)
                )
                rows = cursor.fetchall()
                
                prices = []
                for row in rows:
                    prices.append(PriceData(
                        date=row['date'],
                        open=float(row['open']),
                        high=float(row['high']),
                        low=float(row['low']),
                        close=float(row['close']),
                        volume=int(row['volume'])
                    ))
                
                conn.close()
                return prices
        except Exception as e:
            print(f"Error reading from price cache: {e}", file=sys.stderr)
            return []
    
    def _store_prices_in_cache(self, ticker: str, prices: List[PriceData]) -> None:
        """
        Store price data in cache
        
        Args:
            ticker: Stock symbol
            prices: List of PriceData objects to cache
        """
        try:
            conn = self._get_db_connection()
            if not conn:
                return
            
            # Define today once outside the loop
            today = datetime.now().strftime('%Y-%m-%d')
            
            with conn.cursor() as cursor:
                for price in prices:
                    # Only cache historical data, not today's intraday data
                    if price.date >= today:
                        continue
                    
                    cursor.execute(
                        """
                        INSERT INTO price_cache (ticker, date, open, high, low, close, volume)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (ticker, date) DO NOTHING
                        """,
                        (ticker.upper(), price.date, price.open, price.high, price.low, price.close, price.volume)
                    )
                
                conn.commit()
                conn.close()
                print(f"DEBUG: Cached {len([p for p in prices if p.date < today])} price records for {ticker}", file=sys.stderr)
        except Exception as e:
            print(f"Error storing prices in cache: {e}", file=sys.stderr)
    
    def batch_check_price_cache(self, price_requests: List[Tuple[str, str]]) -> Dict[Tuple[str, str], Optional[float]]:
        """
        Batch check cache for multiple (ticker, date) pairs using CHUNKED SQL queries
        
        Args:
            price_requests: List of (ticker, date) tuples
            
        Returns:
            Dict mapping (ticker, date) -> close price (or None if not cached)
        """
        try:
            conn = self._get_db_connection()
            if not conn:
                return {}
            
            if not price_requests:
                return {}
            
            results = {}
            
            # Initialize all requests as cache misses
            for ticker, date in price_requests:
                results[(ticker, date)] = None
            
            # Process in chunks to avoid stack depth errors with large batches
            CHUNK_SIZE = 500
            total_hits = 0
            
            # Debug: Log first few requests
            if price_requests:
                print(f"DEBUG: Sample price requests: {price_requests[:3]}", file=sys.stderr)
            
            with conn.cursor(cursor_factory=RealDictCursor) as cursor:
                for i in range(0, len(price_requests), CHUNK_SIZE):
                    chunk = price_requests[i:i + CHUNK_SIZE]
                    values_list = [(ticker.upper(), date) for ticker, date in chunk]
                    
                    # Create the VALUES clause for this chunk
                    values_clause = ','.join(
                        cursor.mogrify("(%s, %s)", (ticker, date)).decode('utf-8')
                        for ticker, date in values_list
                    )
                    
                    query = f"""
                        SELECT ticker, date, close
                        FROM price_cache
                        WHERE (ticker, date) IN ({values_clause})
                    """
                    
                    # Debug: Log first query only
                    if i == 0:
                        print(f"DEBUG: First chunk query (first 200 chars): {query[:200]}", file=sys.stderr)
                    
                    cursor.execute(query)
                    rows = cursor.fetchall()
                    
                    # Debug: Log first chunk results
                    if i == 0:
                        print(f"DEBUG: First chunk returned {len(rows)} rows", file=sys.stderr)
                    
                    # Update results with cached values
                    for row in rows:
                        ticker = row['ticker']
                        date = row['date']
                        # Find the original ticker case from price_requests
                        for orig_ticker, orig_date in chunk:
                            if orig_ticker.upper() == ticker and orig_date == date:
                                results[(orig_ticker, orig_date)] = float(row['close'])
                                total_hits += 1
                                break
            
            conn.close()
            
            num_chunks = (len(price_requests) + CHUNK_SIZE - 1) // CHUNK_SIZE
            print(f"DEBUG: Batch price cache check: {total_hits}/{len(price_requests)} hits ({num_chunks} chunks of {CHUNK_SIZE})", file=sys.stderr)
            
            return results
            
        except Exception as e:
            print(f"Error in batch price cache check: {e}", file=sys.stderr)
            return {}
    
    def bulk_insert_prices(self, prices_by_ticker: Dict[str, List[PriceData]]) -> None:
        """
        Bulk insert prices for multiple tickers
        
        Args:
            prices_by_ticker: Dict mapping ticker -> List[PriceData]
        """
        try:
            conn = self._get_db_connection()
            if not conn:
                return
            
            today = datetime.now().strftime('%Y-%m-%d')
            total_inserted = 0
            
            with conn.cursor() as cursor:
                for ticker, prices in prices_by_ticker.items():
                    for price in prices:
                        # Only cache historical data
                        if price.date >= today:
                            continue
                        
                        cursor.execute(
                            """
                            INSERT INTO price_cache (ticker, date, open, high, low, close, volume)
                            VALUES (%s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (ticker, date) DO NOTHING
                            """,
                            (ticker.upper(), price.date, price.open, price.high, price.low, price.close, price.volume)
                        )
                        total_inserted += 1
                
                conn.commit()
            
            conn.close()
            print(f"DEBUG: Bulk inserted {total_inserted} price records for {len(prices_by_ticker)} tickers", file=sys.stderr)
            
        except Exception as e:
            print(f"Error in bulk price insertion: {e}", file=sys.stderr)
    
    def parallel_fetch_prices(self, ticker_date_pairs: List[Tuple[str, str, str]], max_workers: int = 4) -> Dict[Tuple[str, str], Optional[float]]:
        """
        Fetch prices for multiple (ticker, date) pairs in parallel
        
        Args:
            ticker_date_pairs: List of (ticker, start_date, end_date) tuples
            max_workers: Number of parallel workers (default: 4)
            
        Returns:
            Dict mapping (ticker, date) -> close price
        """
        results = {}
        all_prices = {}
        
        try:
            print(f"DEBUG: Starting parallel price fetch for {len(ticker_date_pairs)} ticker/date pairs with {max_workers} workers", file=sys.stderr)
            start_time = time.time()
            
            # Use ProcessPoolExecutor for true parallelism
            with ProcessPoolExecutor(max_workers=max_workers) as executor:
                # Submit all fetch tasks
                future_to_request = {
                    executor.submit(_fetch_single_price_range, ticker, start_date, end_date, self.api_key): (ticker, start_date, end_date)
                    for ticker, start_date, end_date in ticker_date_pairs
                }
                
                # Collect ALL results first (don't insert yet)
                for future in as_completed(future_to_request):
                    ticker, start_date, end_date = future_to_request[future]
                    try:
                        prices = future.result()
                        if prices:
                            # Collect prices for batch insert
                            all_prices[ticker] = prices
                            # Map each price to results
                            for price in prices:
                                results[(ticker, price.date)] = price.close
                    except Exception as e:
                        print(f"Error fetching prices for {ticker}: {e}", file=sys.stderr)
            
            # Bulk insert ALL prices at once
            if all_prices:
                self.bulk_insert_prices(all_prices)
            
            elapsed = time.time() - start_time
            print(f"DEBUG: Parallel price fetch completed in {elapsed:.2f}s", file=sys.stderr)
            
        except Exception as e:
            print(f"Error in parallel price fetch: {e}", file=sys.stderr)
        
        return results
    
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
                    'changesPercentage': quote.get('changesPercentage'),
                    'timestamp': quote.get('timestamp')
                }
            
            return None
            
        except Exception as e:
            print(f"Error fetching real-time quote for {ticker}: {e}", file=sys.stderr)
            return None
    
    def _isCrypto(self, ticker: str) -> bool:
        """Check if ticker is a cryptocurrency pair"""
        crypto_suffixes = ['USD', 'USDT', 'EUR', 'BTC', 'ETH']
        ticker_upper = ticker.upper()
        return any(ticker_upper.endswith(suffix) for suffix in crypto_suffixes) and len(ticker_upper) > 3
    
    def getTickerHistoricalPrices(self, ticker: str, start_date: str, end_date: str, bypass_cache: bool = False) -> List[PriceData]:
        """
        Get historical price data for a ticker between start and end dates
        Enhanced to include intraday data for current trading day
        
        Args:
            ticker: Stock symbol (e.g., 'AAPL', 'SPY') or crypto pair (e.g., 'BTCUSD')
            start_date: Start date in YYYY-MM-DD format
            end_date: End date in YYYY-MM-DD format
            bypass_cache: If True, skip price cache and always fetch from API
            
        Returns:
            List of PriceData objects sorted by date (oldest first)
        """
        today = datetime.now().strftime('%Y-%m-%d')
        cache_end_date = end_date if end_date < today else (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
        
        use_cache = False
        cached_prices = []
        
        if not bypass_cache:
            cached_prices = self._get_cached_prices(ticker, start_date, cache_end_date)
            
            start_dt = datetime.strptime(start_date, '%Y-%m-%d')
            end_dt = datetime.strptime(cache_end_date, '%Y-%m-%d')
            days_diff = (end_dt - start_dt).days
            expected_trading_days = int(days_diff * 5 / 7)
            
            recent_days_ok = True
            if cached_prices:
                recent_cutoff = (datetime.now() - timedelta(days=10)).strftime('%Y-%m-%d')
                recent_cached = [p for p in cached_prices if p.date >= recent_cutoff]
                recent_expected = min(7, expected_trading_days)
                if len(recent_cached) < recent_expected * 0.85:
                    recent_days_ok = False
                    print(f"DEBUG: Recent price data incomplete for {ticker}: {len(recent_cached)} cached vs {recent_expected} expected in last 10 days", file=sys.stderr)
            
            if len(cached_prices) >= expected_trading_days * 0.9 and len(cached_prices) > 0 and recent_days_ok:
                use_cache = True
                print(f"DEBUG: Using {len(cached_prices)} cached price records for {ticker} (API call avoided)", file=sys.stderr)
        else:
            print(f"DEBUG: Price cache bypassed for {ticker} - fetching fresh from API", file=sys.stderr)
        
        if use_cache:
            prices = cached_prices
        else:
            # Fetch from API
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
                
                # Store fetched prices in cache
                self._store_prices_in_cache(ticker, prices)
                    
            except requests.exceptions.RequestException as e:
                print(f"Error fetching data from FMP for {ticker}: {e}", file=sys.stderr)
                return []
            except Exception as e:
                print(f"Unexpected error fetching {ticker} data: {e}", file=sys.stderr)
                return []
        
        # Handle intraday data for today (both cached and fresh data)
        today = datetime.now().strftime('%Y-%m-%d')
        is_crypto = self._isCrypto(ticker)
        
        if end_date >= today and not is_crypto:
            if self._isMarketActive(ticker, today, prices):
                intraday_data = self._getIntradayDataForToday(ticker, today, prices)
                if intraday_data:
                    prices.append(intraday_data)
                    print(f"DEBUG: Added real-time data for {ticker} on {today}", file=sys.stderr)
        
        return prices
    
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
        
        # Defense-in-depth: only build a "today" bar if the quote's last trade is
        # actually from today. On weekends/holidays/pre-open FMP returns the previous
        # session's quote, which would otherwise duplicate the prior trading day.
        quote_ts = quote.get('timestamp')
        if not quote_ts:
            print(f"DEBUG: No timestamp on quote for {ticker} - cannot verify trading day, skipping intraday data", file=sys.stderr)
            return None
        quote_date = datetime.fromtimestamp(int(quote_ts)).strftime('%Y-%m-%d')
        if quote_date != today:
            print(f"DEBUG: Quote for {ticker} is from {quote_date}, not today ({today}) - skipping intraday data", file=sys.stderr)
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
    
    def _isMarketActive(self, ticker: str, today: str, existing_prices: List[PriceData]) -> bool:
        """
        Check if market is active by comparing current price to previous day's close.
        This approach works for any market (US, HK, etc.) without timezone logic.
        
        Logic:
        - If current price is different from yesterday's close -> Market is active
        - If current price equals yesterday's close -> Market is closed or price is stale
        
        Args:
            ticker: Stock symbol
            today: Today's date in YYYY-MM-DD format  
            existing_prices: Historical price data
            
        Returns:
            True if market appears active (price changed), False otherwise
        """
        try:
            # Get current real-time quote
            quote = self.getRealTimeQuote(ticker)
            if not quote or not quote.get('price'):
                print(f"DEBUG: No real-time quote available for {ticker}", file=sys.stderr)
                return False
            
            # AUTHORITATIVE CHECK: The market is only active if the quote's last trade
            # actually happened today. On weekends/holidays/pre-open, FMP returns the
            # previous session's quote (its timestamp reflects the last real trade), so
            # injecting a "today" bar would just duplicate the prior trading day's data.
            quote_ts = quote.get('timestamp')
            if quote_ts:
                quote_date = datetime.fromtimestamp(int(quote_ts)).strftime('%Y-%m-%d')
                if quote_date != today:
                    print(f"DEBUG: Quote for {ticker} is from {quote_date}, not today ({today}) - market closed, no intraday data", file=sys.stderr)
                    return False
            else:
                # No timestamp means we cannot verify the trade happened today; do not
                # fabricate a bar from an unverifiable quote.
                print(f"DEBUG: No timestamp on quote for {ticker} - cannot verify trading day, no intraday data", file=sys.stderr)
                return False
            
            current_price = float(quote['price'])
            
            # Find the most recent trading day's close price
            if not existing_prices:
                print(f"DEBUG: No historical data to compare for {ticker}", file=sys.stderr)
                return True  # Assume active if no history to compare
            
            # Get the latest historical price (should be previous trading day)
            latest_historical = max(existing_prices, key=lambda x: x.date)
            previous_close = latest_historical.close
            
            # Calculate price difference percentage
            price_diff_pct = abs(current_price - previous_close) / previous_close if previous_close > 0 else 0
            
            # Threshold: If current price differs by more than 0.01% from previous close, consider market active
            activity_threshold = 0.0001  # 0.01% minimum change to indicate market activity
            
            is_active = price_diff_pct > activity_threshold
            
            print(f"DEBUG: Price activity check for {ticker}: Current={current_price:.4f}, Previous close={previous_close:.4f}, Diff={price_diff_pct:.6f} ({price_diff_pct*100:.4f}%), Active={is_active}", file=sys.stderr)
            
            return is_active
            
        except Exception as e:
            print(f"DEBUG: Error checking market activity for {ticker}: {e}, defaulting to inactive", file=sys.stderr)
            return False


def _fetch_single_price_range(ticker: str, start_date: str, end_date: str, api_key: str) -> List[PriceData]:
    """
    Module-level function to fetch price data for a single ticker (used in parallel processing)
    
    Args:
        ticker: Stock symbol
        start_date: Start date in YYYY-MM-DD format
        end_date: End date in YYYY-MM-DD format
        api_key: FMP API key
        
    Returns:
        List of PriceData objects
    """
    base_url = "https://financialmodelingprep.com/api/v3"
    url = f"{base_url}/historical-price-full/{ticker.upper()}"
    params = {
        'from': start_date,
        'to': end_date,
        'apikey': api_key
    }
    
    try:
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        
        data = response.json()
        
        if 'Error Message' in data:
            print(f"FMP API ERROR for {ticker}: {data['Error Message']}", file=sys.stderr)
            return []
        
        historical_data = data.get('historical', [])
        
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
        
        prices.sort(key=lambda x: x.date)
        return prices
        
    except Exception as e:
        print(f"Error fetching {ticker} in parallel worker: {e}", file=sys.stderr)
        return []


# Global instance
FMP = FMPClient()