#!/usr/bin/env python3
"""
Find 40 additional relevant tickers with data from 2010-01-01 to present
"""
import sys
import os
sys.path.append('./server/ml')

from fmp_client import FMPClient
from datetime import datetime, timedelta

def find_additional_tickers():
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
    
    # Comprehensive list of major US stocks across sectors
    candidate_tickers = [
        # Technology - Large Cap
        "CRM", "ADBE", "NOW", "SNOW", "DDOG", "NET", "ZM", "DOCU", "OKTA", "TWLO",
        "SHOP", "SQ", "PYPL", "V", "MA", "INTU", "CSCO", "IBM", "QCOM", "INTC",
        
        # Healthcare & Biotech
        "UNH", "PFE", "ABBV", "TMO", "DHR", "ABT", "BMY", "MRK", "GILD", "AMGN",
        "BIIB", "REGN", "VRTX", "ILMN", "ISRG", "ZTS", "CVS", "CI", "HUM", "ANTM",
        
        # Financial Services
        "BRK-B", "BAC", "WFC", "GS", "C", "AXP", "BLK", "SPGI", "ICE", "CME",
        "SCHW", "TFC", "USB", "PNC", "COF", "DFS", "SYF", "AMAT", "KLAC", "LRCX",
        
        # Consumer & Retail
        "AMZN", "HD", "LOW", "TGT", "SBUX", "NKE", "LULU", "ROST", "TJX", "COST",
        "BKNG", "MAR", "HLT", "MGM", "WYNN", "LVS", "CZR", "NCLH", "RCL", "CCL",
        
        # Industrial & Manufacturing
        "CAT", "DE", "HON", "MMM", "GE", "RTX", "LMT", "NOC", "GD", "BA",
        "UPS", "FDX", "DAL", "UAL", "AAL", "LUV", "JBLU", "ALK", "HA", "SAVE",
        
        # Energy & Utilities
        "XOM", "CVX", "COP", "EOG", "PXD", "OXY", "SLB", "HAL", "BKR", "VLO",
        "MPC", "PSX", "NEE", "SO", "DUK", "EXC", "XEL", "WEC", "ES", "AEP",
        
        # Communication & Media
        "DIS", "NFLX", "CMCSA", "VZ", "T", "TMUS", "CHTR", "DISH", "FOXA", "PARA",
        "WBD", "ROKU", "SPOT", "PINS", "SNAP", "TWTR", "MTCH", "BMBL", "ZG", "YELP",
        
        # Real Estate & REITs
        "AMT", "CCI", "EQIX", "PLD", "WELL", "O", "STAG", "FRT", "BXP", "VTR",
        "EXR", "PSA", "EQR", "AVB", "UDR", "CPT", "MAA", "ESS", "AIV", "BRG",
        
        # Materials & Chemicals
        "LIN", "APD", "ECL", "SHW", "DD", "DOW", "LYB", "CF", "MOS", "FMC",
        "PPG", "RPM", "VMC", "MLM", "NUE", "STLD", "X", "CLF", "MT", "TX",
        
        # Semiconductors
        "TSM", "ASML", "NVDA", "AMD", "INTC", "QCOM", "AVGO", "TXN", "ADI", "MRVL",
        "MU", "WDC", "STX", "NXPI", "MCHP", "KLAC", "LRCX", "AMAT", "ENTG", "MPWR",
        
        # ETFs & Index Funds
        "SPY", "IWM", "EFA", "EEM", "VTI", "VOO", "IVV", "VEA", "VWO", "AGG",
        "TLT", "GLD", "SLV", "USO", "XLF", "XLK", "XLE", "XLV", "XLI", "XLU"
    ]
    
    # Remove duplicates and existing tickers
    candidates = list(set(candidate_tickers) - existing_tickers)
    
    start_date = "2010-01-01"
    end_date = "2025-01-01"
    
    print(f"Checking {len(candidates)} candidate tickers for data from 2010-2025")
    print("=" * 60)
    
    fmp_client = FMPClient()
    valid_tickers = []
    
    for ticker in candidates:
        try:
            print(f"Checking {ticker}...", end=" ")
            price_data = fmp_client.getTickerHistoricalPrices(ticker, start_date, end_date)
            
            if price_data:
                data_count = len(price_data)
                first_date = price_data[0].date if price_data else None
                
                # Check if data starts from 2010 or early 2011 (allow some flexibility)
                first_year = int(first_date.split('-')[0]) if first_date else 9999
                has_long_history = first_year <= 2011 and data_count >= 3500  # ~14 years of data
                
                if has_long_history:
                    valid_tickers.append(ticker)
                    print(f"✓ {data_count} data points (from {first_date})")
                else:
                    print(f"⚠ {data_count} data points (from {first_date}) - too recent")
                    
            else:
                print("✗ No data available")
                
        except Exception as e:
            print(f"✗ Error: {e}")
        
        # Stop when we have 40 valid tickers
        if len(valid_tickers) >= 40:
            break
    
    print("\n" + "=" * 60)
    print(f"FOUND {len(valid_tickers)} RELEVANT TICKERS WITH LONG HISTORY:")
    print("=" * 60)
    
    # Group by sector for better presentation
    tech_tickers = [t for t in valid_tickers if t in ["CRM", "ADBE", "NOW", "SNOW", "DDOG", "NET", "ZM", "DOCU", "OKTA", "TWLO", "SHOP", "SQ", "PYPL", "V", "MA", "INTU", "CSCO", "QCOM", "INTC", "TSM", "ASML", "TXN", "ADI", "MRVL", "MU", "WDC", "STX", "NXPI", "MCHP", "AMAT", "ENTG", "MPWR"]]
    finance_tickers = [t for t in valid_tickers if t in ["BRK-B", "BAC", "WFC", "GS", "C", "AXP", "BLK", "SPGI", "ICE", "CME", "SCHW", "TFC", "USB", "PNC", "COF", "DFS", "SYF"]]
    healthcare_tickers = [t for t in valid_tickers if t in ["UNH", "PFE", "ABBV", "TMO", "DHR", "ABT", "BMY", "MRK", "GILD", "AMGN", "BIIB", "REGN", "VRTX", "ILMN", "ISRG", "ZTS", "CVS", "CI", "HUM", "ANTM"]]
    consumer_tickers = [t for t in valid_tickers if t in ["HD", "LOW", "TGT", "SBUX", "NKE", "LULU", "ROST", "TJX", "BKNG", "MAR", "HLT", "MGM", "WYNN", "LVS", "CZR"]]
    industrial_tickers = [t for t in valid_tickers if t in ["CAT", "DE", "HON", "MMM", "GE", "RTX", "LMT", "NOC", "GD", "UPS", "FDX", "DAL", "UAL", "AAL", "LUV", "JBLU"]]
    energy_tickers = [t for t in valid_tickers if t in ["XOM", "CVX", "COP", "EOG", "PXD", "OXY", "SLB", "HAL", "BKR", "VLO", "MPC", "PSX", "NEE", "SO", "DUK", "EXC"]]
    etf_tickers = [t for t in valid_tickers if t in ["SPY", "IWM", "EFA", "EEM", "VTI", "VOO", "IVV", "VEA", "VWO", "AGG", "TLT", "GLD", "SLV", "USO", "XLF", "XLK", "XLE", "XLV", "XLI", "XLU"]]
    
    if tech_tickers:
        print(f"Technology ({len(tech_tickers)}): {', '.join(tech_tickers[:15])}")
    if finance_tickers:
        print(f"Financial ({len(finance_tickers)}): {', '.join(finance_tickers[:15])}")
    if healthcare_tickers:
        print(f"Healthcare ({len(healthcare_tickers)}): {', '.join(healthcare_tickers[:15])}")
    if consumer_tickers:
        print(f"Consumer ({len(consumer_tickers)}): {', '.join(consumer_tickers[:15])}")
    if industrial_tickers:
        print(f"Industrial ({len(industrial_tickers)}): {', '.join(industrial_tickers[:15])}")
    if energy_tickers:
        print(f"Energy ({len(energy_tickers)}): {', '.join(energy_tickers[:15])}")
    if etf_tickers:
        print(f"ETFs ({len(etf_tickers)}): {', '.join(etf_tickers[:15])}")
    
    print(f"\nFINAL LIST (first 40):")
    print('["' + '", "'.join(valid_tickers[:40]) + '"]')
    
    return valid_tickers[:40]

if __name__ == "__main__":
    find_additional_tickers()