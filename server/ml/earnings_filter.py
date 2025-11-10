#!/usr/bin/env python3
"""
Earnings filter for preventing trade execution during earnings events.
Uses Financial Modeling Prep (FMP) API to check if earnings dates overlap with trade periods.
"""

import os
import sys
import requests
from datetime import datetime
from typing import Dict, List, Tuple, Optional


class EarningsFilter:
    """
    Filter trades based on earnings calendar events.
    Caches earnings dates per ticker to minimize API calls.
    """
    
    def __init__(self, api_key: Optional[str] = None):
        """
        Initialize the earnings filter with FMP API key.
        
        Args:
            api_key: FMP API key (if None, reads from FMP_API_KEY env var)
        """
        self.api_key = api_key or os.getenv('FMP_API_KEY')
        if not self.api_key:
            error_msg = (
                "FMP_API_KEY not found in environment variables. "
                "Earnings filter requires a valid Financial Modeling Prep API key. "
                "Please set the FMP_API_KEY environment variable."
            )
            print(f"[Earnings Filter] ERROR: {error_msg}", file=sys.stderr)
            raise ValueError(error_msg)
        
        # Verify API key format (basic validation)
        if len(self.api_key) < 10:
            error_msg = f"FMP_API_KEY appears invalid (length: {len(self.api_key)}). Expected a longer key."
            print(f"[Earnings Filter] WARNING: {error_msg}", file=sys.stderr)
        
        self.earnings_cache: Dict[str, List[datetime.date]] = {}
        self.api_failure_count = 0  # Track how many API calls failed
        self.api_success_count = 0  # Track successful API calls
        print(f"[Earnings Filter] API key loaded: {self.api_key[:8]}... (length: {len(self.api_key)})", file=sys.stderr)
    
    def _fetch_earnings_dates(self, ticker: str) -> List[datetime.date]:
        """
        Fetch earnings dates for a ticker from FMP API.
        Caches the results to avoid redundant API calls.
        
        Args:
            ticker: Stock ticker symbol
            
        Returns:
            List of earnings dates as datetime.date objects
        """
        if ticker in self.earnings_cache:
            return self.earnings_cache[ticker]
        
        try:
            url = f"https://financialmodelingprep.com/api/v3/earning_calendar/{ticker}?apikey={self.api_key}"
            response = requests.get(url, timeout=10)
            response.raise_for_status()
            earnings_data = response.json()
            
            # Extract dates from earnings events
            earnings_dates = []
            if isinstance(earnings_data, list):
                for item in earnings_data:
                    if 'date' in item:
                        try:
                            date_obj = datetime.strptime(item['date'], "%Y-%m-%d").date()
                            earnings_dates.append(date_obj)
                        except (ValueError, TypeError):
                            continue
            
            # Cache the results
            self.earnings_cache[ticker] = earnings_dates
            self.api_success_count += 1
            print(f"[Earnings Filter] Fetched {len(earnings_dates)} earnings dates for {ticker}", file=sys.stderr)
            return earnings_dates
            
        except requests.exceptions.HTTPError as e:
            self.api_failure_count += 1
            status_code = e.response.status_code if e.response else 'unknown'
            print(f"\n{'='*60}", file=sys.stderr)
            print(f"[Earnings Filter] ⚠️  API CALL FAILED for {ticker}", file=sys.stderr)
            print(f"HTTP Error {status_code}: {str(e)}", file=sys.stderr)
            print(f"⚠️  WARNING: Trades for {ticker} will be ALLOWED despite filter being enabled", file=sys.stderr)
            print(f"{'='*60}\n", file=sys.stderr)
            # Cache empty list to avoid repeated failed requests
            self.earnings_cache[ticker] = []
            return []
        except Exception as e:
            self.api_failure_count += 1
            print(f"\n{'='*60}", file=sys.stderr)
            print(f"[Earnings Filter] ⚠️  API CALL FAILED for {ticker}", file=sys.stderr)
            print(f"Error: {str(e)}", file=sys.stderr)
            print(f"⚠️  WARNING: Trades for {ticker} will be ALLOWED despite filter being enabled", file=sys.stderr)
            print(f"{'='*60}\n", file=sys.stderr)
            # Cache empty list to avoid repeated failed requests
            self.earnings_cache[ticker] = []
            return []
    
    def check_earnings_overlap(
        self, 
        ticker: str, 
        entry_date: str, 
        exit_date: str
    ) -> Tuple[bool, Optional[str]]:
        """
        Check if a trade period overlaps with any earnings events.
        
        Args:
            ticker: Stock ticker symbol
            entry_date: Trade entry date (YYYY-MM-DD format)
            exit_date: Trade exit date (YYYY-MM-DD format)
            
        Returns:
            Tuple of (allow_trade, block_reason):
                - allow_trade: True if trade is allowed (no earnings), False if blocked
                - block_reason: String explaining why trade was blocked, or None if allowed
        """
        try:
            # Parse entry and exit dates
            entry = datetime.strptime(entry_date, "%Y-%m-%d").date()
            exit = datetime.strptime(exit_date, "%Y-%m-%d").date()
            
            # Fetch earnings dates for this ticker
            earnings_dates = self._fetch_earnings_dates(ticker)
            
            # Check if any earnings date falls within the trade period (inclusive)
            for earn_date in earnings_dates:
                if entry <= earn_date <= exit:
                    reason = f"Blocked: Earnings on {earn_date.strftime('%Y-%m-%d')}"
                    print(f"[Earnings Filter] {ticker} trade blocked - {reason}", file=sys.stderr)
                    return False, reason
            
            # No earnings overlap found
            return True, None
            
        except Exception as e:
            # If there's an error parsing dates or checking, allow the trade by default
            print(f"[Earnings Filter] Error checking {ticker}: {e}. Allowing trade by default.", file=sys.stderr)
            return True, None
    
    def clear_cache(self):
        """Clear the earnings date cache."""
        self.earnings_cache.clear()
        print("[Earnings Filter] Cache cleared", file=sys.stderr)
    
    def get_cache_stats(self) -> Dict[str, int]:
        """
        Get statistics about the earnings cache.
        
        Returns:
            Dict with cache statistics
        """
        return {
            'cached_tickers': len(self.earnings_cache),
            'total_earnings_dates': sum(len(dates) for dates in self.earnings_cache.values())
        }


def check_trade_earnings(
    ticker: str,
    entry_date: str,
    exit_date: str,
    earnings_filter: Optional[EarningsFilter] = None
) -> Tuple[bool, Optional[str]]:
    """
    Convenience function to check if a trade should be blocked due to earnings.
    
    Args:
        ticker: Stock ticker symbol
        entry_date: Trade entry date (YYYY-MM-DD)
        exit_date: Trade exit date (YYYY-MM-DD)
        earnings_filter: Optional EarningsFilter instance (creates new one if None)
        
    Returns:
        Tuple of (allow_trade, block_reason)
    """
    if earnings_filter is None:
        earnings_filter = EarningsFilter()
    
    return earnings_filter.check_earnings_overlap(ticker, entry_date, exit_date)
