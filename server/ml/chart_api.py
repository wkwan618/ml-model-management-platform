#!/usr/bin/env python3
"""
Chart generation API for financial data
Usage: python3 chart_api.py <ticker> <start_date> <end_date> <lookback_days>
"""

import sys
import json
import os
import pandas as pd
import matplotlib.pyplot as plt
import mplfinance as mpf
from datetime import datetime, timedelta
import yfinance as yf

def main():
    if len(sys.argv) != 5:
        print(json.dumps({"error": "Usage: python3 chart_api.py <ticker> <start_date> <end_date> <lookback_days>"}))
        sys.exit(1)
    
    ticker = sys.argv[1]
    start_date = sys.argv[2] 
    end_date = sys.argv[3]
    lookback_days = int(sys.argv[4])
    
    try:
        # Create output directory
        os.makedirs("temp_charts", exist_ok=True)
        
        # Download stock data using yfinance
        stock = yf.Ticker(ticker)
        df = stock.history(start=start_date, end=end_date)
        
        if df.empty:
            raise ValueError(f"No data found for ticker {ticker} in the specified date range")
        
        # Calculate moving average for the lookback period
        df['MA'] = df['Close'].rolling(window=min(lookback_days, len(df))).mean()
        
        # Create the chart filename
        chart_filename = f"{ticker}_{end_date}_{lookback_days}day.png"
        chart_path = os.path.join("temp_charts", chart_filename)
        
        # Create candlestick chart
        mpf.plot(df, 
                type='candle',
                mav=(lookback_days,),
                volume=True,
                style='charles',
                title=f'{ticker} - {lookback_days} Day Analysis',
                savefig=chart_path,
                figsize=(12, 8))
        
        if chart_path and os.path.exists(chart_path):
            # Simulate ML prediction based on chart
            import random
            prediction = "up" if random.random() > 0.5 else "down"
            confidence = 0.6 + random.random() * 0.4
            
            result = {
                "success": True,
                "chart_path": chart_path,
                "prediction": prediction,
                "confidence": confidence,
                "ticker": ticker,
                "start_date": start_date,
                "end_date": end_date,
                "lookback_days": lookback_days
            }
        else:
            result = {
                "success": False,
                "error": "Chart generation failed",
                "chart_path": None
            }
            
        print(json.dumps(result))
        
    except Exception as e:
        error_result = {
            "success": False,
            "error": str(e),
            "chart_path": None
        }
        print(json.dumps(error_result))
        sys.exit(1)

if __name__ == "__main__":
    main()