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
from fmp_client import FMPClient
import matplotlib
matplotlib.use('Agg')  # Use non-interactive backend

# Import chart generation function
import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from chart_generator import createOneChart

def get_memory_usage():
    process = psutil.Process(os.getpid())
    return process.memory_info().rss / 1024 / 1024  # Convert to MB

def predict_with_chart(ticker: str, as_of_date: str, lookback_days: int, model_file_path: str = None):
    """
    Generate chart and make ML prediction using user's actual models
    """
    try:
        print(f"==== PYTHON PREDICTION SCRIPT START ====", file=sys.stderr)
        print(f"6. INPUTS: ticker={ticker}, date={as_of_date}, days={lookback_days}", file=sys.stderr)
        print(f"7. MODEL PATH: {model_file_path}", file=sys.stderr)
        # Fetch authentic market data
        end_date = pd.to_datetime(as_of_date)
        # CRITICAL: Get extensive data for properly positioned moving average line
        min_required_days = lookback_days * 4  # Fetch 4x lookback days for well-positioned moving average
        max_attempts = 7
        extra_days_multiplier = 3
        
        for attempt in range(max_attempts):
            # Start with 3*lookback, then expand aggressively if needed
            total_days_to_fetch = lookback_days * (extra_days_multiplier + attempt)
            start_date = end_date - pd.Timedelta(days=total_days_to_fetch)
            
            print(f"8. ATTEMPT {attempt + 1}: FETCHING DATA from {start_date.strftime('%Y-%m-%d')} to {end_date.strftime('%Y-%m-%d')} (requesting {total_days_to_fetch} days)", file=sys.stderr)
            
            fmp_client = FMPClient()
            price_data = fmp_client.getTickerHistoricalPrices(ticker, start_date.strftime('%Y-%m-%d'), end_date.strftime('%Y-%m-%d'))
            
            if not price_data:
                raise Exception(f"No market data available for {ticker} from FMP")
            
            print(f"9. DATA RECEIVED: {len(price_data)} trading days", file=sys.stderr)
            
            # Check if we have enough data
            if len(price_data) >= min_required_days:
                print(f"SUCCESS: Got {len(price_data)} days (need {min_required_days})", file=sys.stderr)
                break
            elif len(price_data) >= lookback_days:
                print(f"ACCEPTABLE: Got {len(price_data)} days (prefer {min_required_days}, minimum {lookback_days})", file=sys.stderr)
                break
            else:
                print(f"INSUFFICIENT: Got {len(price_data)} days, need at least {lookback_days}. Expanding search...", file=sys.stderr)
                extra_days_multiplier += 1  # Expand search range
                
                if attempt == max_attempts - 1:
                    raise Exception(f"Could not find enough data after {max_attempts} attempts. Only {len(price_data)} days available, need at least {lookback_days}")
        
        # Convert ALL fetched data to DataFrame for moving average calculation
        # This ensures no NaN values in moving averages (matching user's approach)
        full_df = pd.DataFrame([
            {
                'tradingDate': item.date,
                'open': item.open,
                'high': item.high,
                'low': item.low,
                'close': item.close,
                'volume': float(item.volume)
            }
            for item in price_data
        ])
        
        # Calculate moving average using pandas rolling on FULL dataset
        full_df['movingAverage'] = full_df['close'].rolling(window=lookback_days).mean()
        
        # Extract ONLY the final lookback_days window (with NaN-free moving averages)
        df = full_df.tail(lookback_days).reset_index(drop=True)
        
        # Extract ONLY the lookback window (stack) - exactly like processDataToGraphData
        # Use the as_of_date to find the correct stack
        data_length = len(df)
        # Find position where as_of_date would be (last day of lookback window)
        stack_ending_index = data_length - 1  # Most recent data is as_of_date
        stack_starting_index = stack_ending_index - lookback_days + 1
        
        # Extract the stack (lookback window only)
        stack = df[stack_starting_index:stack_ending_index + 1].copy()
        stack.reset_index(drop=True, inplace=True)
        
        # Extract data from stack only (not full dataset)
        trading_dates = stack['tradingDate'].tolist()
        opens = stack['open'].tolist()
        highs = stack['high'].tolist()
        lows = stack['low'].tolist()
        closes = stack['close'].tolist()
        volumes = stack['volume'].tolist()
        moving_averages = stack['movingAverage'].tolist()
        
        # DEBUG: Print moving average values
        print(f"DEBUG Moving averages: {moving_averages}", file=sys.stderr)
        print(f"DEBUG NaN count in moving averages: {sum(1 for x in moving_averages if pd.isna(x))}", file=sys.stderr)
        print(f"DEBUG Stack shape: {stack.shape}", file=sys.stderr)
        print(f"DEBUG First 5 moving averages: {moving_averages[:5]}", file=sys.stderr)
        print(f"DEBUG Last 5 moving averages: {moving_averages[-5:]}", file=sys.stderr)
        
        # Generate chart using user's exact createOneChart function
        folder_path = "temp_charts"
        file_name = f"{ticker}_{as_of_date}_{lookback_days}day"
        
        # Ensure the temp_charts directory exists
        if not os.path.exists(folder_path):
            os.makedirs(folder_path)
        
        print(f"8. GENERATING NEW CHART: {folder_path}/{file_name}.png", file=sys.stderr)
        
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
        
        # Verify chart was created
        if not os.path.exists(chart_path):
            raise Exception(f"Chart generation failed - file not found: {chart_path}")
        
        # Convert chart to base64 for direct inclusion in response
        chart_image_base64 = None
        try:
            import base64
            with open(chart_path, 'rb') as img_file:
                chart_image_base64 = base64.b64encode(img_file.read()).decode('utf-8')
        except Exception as e:
            print(f"Error encoding chart to base64: {e}", file=sys.stderr)
        
        # Check if ML models are available and model file exists
        if not model_file_path or not os.path.exists(model_file_path):
            raise Exception(f"Model file not found: {model_file_path}")
        
        print(f"9. LOADING MODEL: {model_file_path}", file=sys.stderr)
        print(f"10. FEEDING CHART TO MODEL: {chart_path}", file=sys.stderr)
        
        # Import ML prediction functionality
        from predictor import predict_with_model
        prediction_result = predict_with_model(chart_path, lookback_days, model_file_path)
        
        print(f"11. MODEL PREDICTION COMPLETE: {prediction_result['prediction']} ({prediction_result['confidence']:.4f})", file=sys.stderr)
        
        # Combine results
        result = {
            "success": True,
            "chart_path": chart_path,
            "chart_image": chart_image_base64,
            "ticker": ticker,
            "as_of_date": as_of_date,
            "lookback_days": lookback_days,
            "data_points": len(trading_dates),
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
    try:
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
    except Exception as e:
        # Ensure we always output valid JSON even on unexpected errors
        error_result = {
            "success": False,
            "error": f"Unexpected error in main: {str(e)}",
            "ticker": sys.argv[1] if len(sys.argv) > 1 else "unknown",
            "as_of_date": sys.argv[2] if len(sys.argv) > 2 else "unknown",
            "lookback_days": sys.argv[3] if len(sys.argv) > 3 else "unknown"
        }
        print(json.dumps(error_result))
        sys.exit(1)

if __name__ == "__main__":
    main()