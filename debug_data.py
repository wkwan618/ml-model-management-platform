#!/usr/bin/env python3

import yfinance as yf
import pandas as pd
from datetime import datetime, timedelta

# Test different tickers for the same date range
end_date = datetime.strptime('2025-07-02', '%Y-%m-%d')
start_date = end_date - timedelta(days=30)

tickers = ['AAPL', 'NVDA', 'TSLA', 'MSFT']
for ticker in tickers:
    try:
        data = yf.download(ticker, start=start_date.strftime('%Y-%m-%d'), end=end_date.strftime('%Y-%m-%d'), progress=False)
        latest_20 = data.tail(20)
        if len(latest_20) >= 20:
            close_min = latest_20["Close"].min()
            close_max = latest_20["Close"].max()
            vol_min = latest_20["Volume"].min()
            vol_max = latest_20["Volume"].max()
            print(f'{ticker}: Close range ${close_min:.2f}-${close_max:.2f}, Volume {vol_min:.0f}-{vol_max:.0f}')
        else:
            print(f'{ticker}: Only {len(latest_20)} days available')
    except Exception as e:
        print(f'{ticker}: Error - {e}')