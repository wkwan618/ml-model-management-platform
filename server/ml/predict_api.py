#!/usr/bin/env python3
"""
Combined chart generation and ML prediction API
Uses authentic data and user's exact model architectures
"""
import pandas as pd
import mplfinance as mpf
import matplotlib.pyplot as plt
import gc
import psutil
import os
import tracemalloc
import sys
import json
import matplotlib
matplotlib.use('Agg')  # Use non-interactive backend

# Import chart generation function and FMP client
import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from chart_generator import createOneChart
from fmp_client import FMPClient

def get_memory_usage():
    process = psutil.Process(os.getpid())
    return process.memory_info().rss / 1024 / 1024  # Convert to MB

def predict_with_chart(ticker: str, as_of_date: str, lookback_days: int, model_file_path: str):
    """
    Generate chart and make ML prediction using user's actual models
    """
    try:
        # Fetch authentic market data using FMP
        end_date = pd.to_datetime(as_of_date)
        start_date = end_date - pd.Timedelta(days=lookback_days + 30)  # Extra buffer for data
        
        # Get real market data from FMP
        fmp_client = FMPClient()
        price_data = fmp_client.getTickerHistoricalPrices(
            ticker, 
            start_date.strftime('%Y-%m-%d'), 
            end_date.strftime('%Y-%m-%d')
        )
        
        if not price_data:
            raise Exception(f"No market data available for {ticker}")
        
        # Convert FMP data to pandas DataFrame
        hist_data = pd.DataFrame([{
            'Date': pd.to_datetime(p.date),
            'Open': p.open,
            'High': p.high, 
            'Low': p.low,
            'Close': p.close,
            'Volume': p.volume,
            'Date_str': p.date
        } for p in price_data])
        
        # Get the required number of trading days
        latest_data = hist_data.tail(lookback_days)
        if len(latest_data) < lookback_days:
            raise Exception(f"Insufficient data: only {len(latest_data)} days available, need {lookback_days}")
        
        # Extract data for chart generation
        trading_dates = latest_data['Date_str'].tolist()
        closes = latest_data['Close'].tolist()
        volumes = latest_data['Volume'].tolist()
        opens = latest_data['Open'].tolist()
        highs = latest_data['High'].tolist()
        lows = latest_data['Low'].tolist()
        
        # Calculate moving averages
        latest_data['MA'] = latest_data['Close'].rolling(window=min(5, len(latest_data))).mean()
        moving_averages = latest_data['MA'].fillna(latest_data['Close']).tolist()
        
        # Generate chart using user's exact createOneChart function
        folder_path = "temp_charts"
        file_name = f"{ticker}_{as_of_date}_{lookback_days}day"
        
        chart_result = createOneChart(
            tradingDates=trading_dates,
            closes=closes,
            volumes=volumes,
            opens=opens,
            highs=highs,
            lows=lows,
            movingAverages=moving_averages,
            lookbackDays=lookback_days,
            folderPath=folder_path,
            fileName=file_name,
            forceClean=True
        )
        
        chart_path = f"{folder_path}/{file_name}.png"
        
        # Convert chart to base64 for direct inclusion in response
        chart_image_base64 = None
        if os.path.exists(chart_path):
            try:
                import base64
                with open(chart_path, 'rb') as img_file:
                    chart_image_base64 = base64.b64encode(img_file.read()).decode('utf-8')
            except Exception as e:
                print(f"Error encoding chart to base64: {e}")
        
        # Check if ML models are available and model file exists
        prediction_result = None
        if model_file_path and os.path.exists(model_file_path):
            try:
                # Import ML prediction functionality
                from predictor import predict_with_model
                prediction_result = predict_with_model(chart_path, lookback_days, model_file_path)
            except ImportError:
                # PyTorch not available
                prediction_result = {
                    "error": "PyTorch not installed - ML prediction unavailable",
                    "chart_generated": True
                }
            except Exception as e:
                prediction_result = {
                    "error": f"ML prediction failed: {str(e)}",
                    "chart_generated": True
                }
        else:
            prediction_result = {
                "error": "No trained model available for this lookback period",
                "chart_generated": True,
                "model_required": f"Upload a .pth model file for {lookback_days}-day predictions"
            }
        
        # Combine results
        result = {
            "success": True,
            "chart_path": chart_path,
            "chart_image": chart_image_base64,
            "ticker": ticker,
            "as_of_date": as_of_date,
            "lookback_days": lookback_days,
            "data_points": len(latest_data),
            "prediction": prediction_result
        }
        
        return result
        
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "ticker": ticker,
            "as_of_date": as_of_date,
            "lookback_days": lookback_days
        }
    finally:
        # Clean up memory
        plt.close('all')
        gc.collect()

def main():
    """Command line interface"""
    if len(sys.argv) != 5:
        print(json.dumps({
            "success": False,
            "error": "Usage: python predict_api.py <ticker> <as_of_date> <lookback_days> <model_path>"
        }))
        sys.exit(1)
    
    ticker = sys.argv[1]
    as_of_date = sys.argv[2]
    lookback_days = int(sys.argv[3])
    model_path = sys.argv[4] if sys.argv[4] != "null" else None
    
    result = predict_with_chart(ticker, as_of_date, lookback_days, model_path)
    print(json.dumps(result))

if __name__ == "__main__":
    main()