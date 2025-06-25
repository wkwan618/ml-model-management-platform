#!/usr/bin/env python3
"""
Chart generation API for financial data
Usage: python3 chart_api.py <ticker> <start_date> <end_date> <lookback_days>
"""

import sys
import json
import os
from chart_generator import generate_chart_from_ticker_data

def main():
    if len(sys.argv) != 5:
        print(json.dumps({"error": "Usage: python3 chart_api.py <ticker> <start_date> <end_date> <lookback_days>"}))
        sys.exit(1)
    
    ticker = sys.argv[1]
    start_date = sys.argv[2] 
    end_date = sys.argv[3]
    lookback_days = int(sys.argv[4])
    
    try:
        # Generate the chart
        chart_path = generate_chart_from_ticker_data(
            ticker=ticker,
            start_date=start_date,
            end_date=end_date,
            lookbackDays=lookback_days,
            output_dir="temp_charts"
        )
        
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