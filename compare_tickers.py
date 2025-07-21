#!/usr/bin/env python3
"""
Compare QQQ/SPY constituents with existing ticker list
"""

def compare_tickers():
    # Your existing ticker list
    existing_tickers = {
        "AAPL", "TSLA", "BABA", "NVDA", "UPST", "MSTR", "ARM", "QQQ",
        "AMD", "PDD", "CRWD", "PLTR", "Z", "SYM", "SOFI", "U",
        "MSFT", "HP", "GTLB", "MS", "WMT", 
        "AVGO", "AMZN", "META", "GOOG",
        "SPOT", "JPM", "LLY", "NFLX",
        "COST", "ORCL", "JNJ",
        "KO", "IBM", "DIS",
        "MCD", "PEP", "UBER", "BA",
        "BRK-B", "UNH", "HD", "CVX", "XOM", "PFE", "TMO", "ABT", "DHR", "BAC",
        "WFC", "GS", "C", "AXP", "V", "MA", "CSCO", "INTC", "CRM", "ADBE", 
        "QCOM", "TXN", "HON", "CAT", "DE", "MMM", "GE", "RTX", "LMT", "NOC",
        "UPS", "FDX", "LOW", "TGT", "SBUX", "NKE", "BMY", "MRK", "SPY", "IWM"
    }
    
    # Combined QQQ/SPY constituents
    qqq_spy_tickers = [
        "NVDA", "MSFT", "AAPL", "AMZN", "AVGO", "META", "NFLX", "TSLA", "GOOGL", "COST",
        "GOOG", "PLTR", "CSCO", "TMUS", "AMD", "LIN", "INTU", "TXN", "BKNG", "ISRG",
        "PEP", "QCOM", "AMAT", "AMGN", "ADBE", "ADP", "MRVL", "MU", "REGN", "PANW",
        "CHTR", "LRCX", "MELI", "GILD", "MRNA", "KDP", "IDXX", "FISV", "PDD", "CRM",
        "CDNS", "ASML", "ZS", "SNPS", "WBA", "ROST", "ALGN", "AEP", "VRTX", "DXCM",
        "BRK.B", "JPM", "LLY", "V", "XOM", "MA", "WMT", "JNJ", "ORCL", "PG",
        "HD", "ABBV", "BAC", "MRK", "DIS", "MCD", "CVX", "ABT", "DHR", "CME",
        "TMO", "CAT", "MDT", "RTX", "UNH", "HON", "SBUX", "LMT", "C", "BLK"
    ]
    
    # Convert to set and normalize BRK.B to BRK-B, GOOGL to GOOG for comparison
    normalized_qqq_spy = set()
    for ticker in qqq_spy_tickers:
        if ticker == "BRK.B":
            normalized_qqq_spy.add("BRK-B")
        elif ticker == "GOOGL":
            normalized_qqq_spy.add("GOOG")  # You already have GOOG
        else:
            normalized_qqq_spy.add(ticker)
    
    # Find tickers in QQQ/SPY but NOT in your existing list
    missing_tickers = sorted(list(normalized_qqq_spy - existing_tickers))
    
    print("TICKERS IN QQQ/SPY BUT NOT IN YOUR LIST:")
    print("=" * 50)
    print(f"Found {len(missing_tickers)} missing tickers:")
    print()
    
    for ticker in missing_tickers:
        print(f"  {ticker}")
    
    print(f"\nAs array:")
    print('["' + '", "'.join(missing_tickers) + '"]')
    
    # Group by likely sector
    tech = [t for t in missing_tickers if t in ["TMUS", "LIN", "INTU", "BKNG", "ISRG", "AMAT", "ADP", "MRVL", "MU", "REGN", "PANW", "CHTR", "LRCX", "MELI", "GILD", "MRNA", "KDP", "IDXX", "FISV", "CDNS", "ASML", "ZS", "SNPS", "ALGN", "VRTX", "DXCM"]]
    finance_healthcare = [t for t in missing_tickers if t in ["ABBV", "CME", "MDT", "BLK"]]
    consumer = [t for t in missing_tickers if t in ["PG", "WBA", "ROST", "AEP"]]
    
    print(f"\nBy Category:")
    if tech:
        print(f"Technology/Biotech: {', '.join(tech)}")
    if finance_healthcare:
        print(f"Finance/Healthcare: {', '.join(finance_healthcare)}")
    if consumer:
        print(f"Consumer/Utilities: {', '.join(consumer)}")
    
    return missing_tickers

if __name__ == "__main__":
    compare_tickers()