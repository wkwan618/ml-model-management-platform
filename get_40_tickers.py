#!/usr/bin/env python3
"""
Get 40 additional relevant tickers with data from 2010 to present
"""
import sys
import os
sys.path.append('./server/ml')

from fmp_client import FMPClient

def get_40_tickers():
    # Your existing ticker list
    existing_tickers = {
        "AAPL", "TSLA", "BABA", "NVDA", "UPST", "MSTR", "ARM", "QQQ",
        "AMD", "PDD", "CRWD", "PLTR", "Z", "SYM", "SOFI", "U",
        "MSFT", "HP", "GTLB", "MS", "WMT", 
        "AVGO", "AMZN", "META", "GOOG",
        "JPM", "LLY", "NFLX",
        "COST", "ORCL", "JNJ",
        "KO", "IBM", "DIS",
        "MCD", "PEP", "UBER", "BA"
    }
    
    # Curated list of established companies (likely to have 2010+ data)
    candidates = [
        # Major Blue Chips & S&P 500 stalwarts
        "BRK-B", "UNH", "HD", "CVX", "XOM", "PFE", "TMO", "ABBV", "ABT", "DHR",
        "BAC", "WFC", "GS", "C", "AXP", "V", "MA", "PYPL", "CSCO", "INTC",
        "CRM", "ADBE", "QCOM", "TXN", "HON", "CAT", "DE", "MMM", "GE", "RTX",
        "LMT", "NOC", "UPS", "FDX", "LOW", "TGT", "SBUX", "NKE", "BMY", "MRK",
        
        # ETFs and Index Funds
        "SPY", "IWM", "EFA", "EEM", "VTI", "VOO", "IVV", "AGG", "TLT", "GLD",
        "XLF", "XLK", "XLE", "XLV", "XLI", "XLU", "XLY", "XLP", "XLB", "XLRE",
        
        # Additional solid companies
        "SCHW", "BLK", "SPGI", "ICE", "CME", "USB", "PNC", "TFC", "COF", "SO",
        "NEE", "DUK", "EXC", "SRE", "AEP", "XEL", "WEC", "ES", "ETR", "CNP"
    ]
    
    # Remove existing tickers
    candidates = [t for t in candidates if t not in existing_tickers]
    
    start_date = "2010-01-01"
    end_date = "2025-01-01"
    
    print(f"Checking top {len(candidates)} established tickers for 2010+ data")
    print("=" * 50)
    
    fmp_client = FMPClient()
    valid_tickers = []
    
    for ticker in candidates:
        if len(valid_tickers) >= 40:
            break
            
        try:
            price_data = fmp_client.getTickerHistoricalPrices(ticker, start_date, end_date)
            
            if price_data and len(price_data) >= 3500:  # ~14 years
                first_date = price_data[0].date
                first_year = int(first_date.split('-')[0])
                
                if first_year <= 2011:  # Allow some flexibility
                    valid_tickers.append(ticker)
                    print(f"✓ {ticker}: {len(price_data)} data points (from {first_date})")
                else:
                    print(f"⚠ {ticker}: Too recent ({first_date})")
            else:
                print(f"✗ {ticker}: Insufficient data")
                
        except Exception as e:
            print(f"✗ {ticker}: Error - {e}")
    
    print(f"\n40 ADDITIONAL RELEVANT TICKERS:")
    print('["' + '", "'.join(valid_tickers[:40]) + '"]')
    
    # Group by category
    tech = [t for t in valid_tickers if t in ["CRM", "ADBE", "CSCO", "INTC", "QCOM", "TXN", "V", "MA", "PYPL"]]
    finance = [t for t in valid_tickers if t in ["BRK-B", "BAC", "WFC", "GS", "C", "AXP", "SCHW", "BLK", "SPGI", "ICE", "CME", "USB", "PNC", "TFC", "COF"]]
    healthcare = [t for t in valid_tickers if t in ["UNH", "PFE", "TMO", "ABBV", "ABT", "DHR", "BMY", "MRK"]]
    industrial = [t for t in valid_tickers if t in ["HON", "CAT", "DE", "MMM", "GE", "RTX", "LMT", "NOC", "UPS", "FDX"]]
    consumer = [t for t in valid_tickers if t in ["HD", "LOW", "TGT", "SBUX", "NKE"]]
    energy = [t for t in valid_tickers if t in ["CVX", "XOM", "SO", "NEE", "DUK", "EXC", "SRE", "AEP", "XEL", "WEC", "ES", "ETR", "CNP"]]
    etfs = [t for t in valid_tickers if t in ["SPY", "IWM", "EFA", "EEM", "VTI", "VOO", "IVV", "AGG", "TLT", "GLD", "XLF", "XLK", "XLE", "XLV", "XLI", "XLU", "XLY", "XLP", "XLB", "XLRE"]]
    
    print(f"\nBy Sector:")
    if tech: print(f"Technology: {', '.join(tech)}")
    if finance: print(f"Financial: {', '.join(finance)}")
    if healthcare: print(f"Healthcare: {', '.join(healthcare)}")
    if industrial: print(f"Industrial: {', '.join(industrial)}")
    if consumer: print(f"Consumer: {', '.join(consumer)}")
    if energy: print(f"Energy/Utilities: {', '.join(energy)}")
    if etfs: print(f"ETFs: {', '.join(etfs)}")
    
    return valid_tickers[:40]

if __name__ == "__main__":
    get_40_tickers()