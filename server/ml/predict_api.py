#!/usr/bin/env python3
"""
Combined chart generation and ML prediction API
Uses authentic data and user's exact model architectures
"""

# Global variable for warm worker pool - set by backtest_engine's worker initializer
_PRELOADED_MODEL = None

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

def predict_with_chart(ticker: str, as_of_date: str, lookback_days: int, model_file_path: str = None, chart_path: str = None, db_url: str = None, bypass_chart_cache: bool = False, bypass_price_cache: bool = False):
    """
    Generate chart and make ML prediction using user's actual models
    Enhanced to handle non-trading days properly
    
    Args:
        ticker: Stock ticker symbol
        as_of_date: Date string (YYYY-MM-DD)
        lookback_days: Number of days to look back
        model_file_path: Path to model file
        chart_path: Optional pre-cached chart path (skips generation if provided)
        db_url: Database URL for saving charts to cache
        bypass_chart_cache: If True, skip chart cache and force fresh generation
        bypass_price_cache: If True, skip price cache and force fresh API fetch
    """
    try:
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
            
            fmp_client = FMPClient()
            price_data = fmp_client.getTickerHistoricalPrices(ticker, start_date.strftime('%Y-%m-%d'), end_date.strftime('%Y-%m-%d'), bypass_cache=bypass_price_cache)
            
            if not price_data:
                raise Exception(f"No market data available for {ticker} from FMP")
            
            # Check if we have enough data
            if len(price_data) >= min_required_days:
                break
            elif len(price_data) >= lookback_days:
                break
            else:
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
        
        # Sort by date to ensure proper order
        full_df['tradingDate'] = pd.to_datetime(full_df['tradingDate'])
        full_df = full_df.sort_values('tradingDate').reset_index(drop=True)
        
        # Calculate moving average using pandas rolling on FULL dataset
        full_df['movingAverage'] = full_df['close'].rolling(window=lookback_days).mean()
        
        # NEW LOGIC: For non-trading days, use the previous N trading days
        # Find the last N trading days available in our dataset
        # This handles weekends/holidays properly
        if len(full_df) >= lookback_days:
            df = full_df.tail(lookback_days).reset_index(drop=True)
        else:
            # Use all available data if we don't have enough
            df = full_df.reset_index(drop=True)
        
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
        
        # Add retry logic for chart generation and filesystem operations
        import time
        max_retries = 5
        retry_delay = 0.5
        
        # Check if chart is provided from cache (unless bypassing cache)
        if not bypass_chart_cache and chart_path and os.path.exists(chart_path):
            # Use cached chart
            print(f"Using cached chart: {chart_path}", file=sys.stderr)
        else:
            if bypass_chart_cache:
                print(f"Chart cache bypassed - generating fresh chart", file=sys.stderr)
            # Generate chart with retry logic for IO errors
            for attempt in range(max_retries):
                try:
                    # Generate chart using user's exact createOneChart function
                    folder_path = "uploads/charts/cache"
                    file_name = f"{ticker}_{as_of_date}_{lookback_days}day"
                    
                    # Ensure the cache directory exists
                    if not os.path.exists(folder_path):
                        os.makedirs(folder_path, exist_ok=True)
                    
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
                    
                    # Save to cache if db_url is provided
                    if db_url:
                        from backtest_engine import _save_chart_to_cache
                        _save_chart_to_cache(ticker, as_of_date, lookback_days, chart_path, db_url)
                    
                    break  # Success, exit retry loop
                    
                except OSError as e:
                    # IO errors (including Errno 5) can happen under heavy load during chart generation
                    if attempt < max_retries - 1:
                        print(f"Chart generation attempt {attempt + 1} failed with {e}, retrying in {retry_delay}s", file=sys.stderr)
                        time.sleep(retry_delay)
                        retry_delay *= 2
                    else:
                        raise  # Final attempt failed, re-raise the exception
        
        # Convert chart to base64 for direct inclusion in response with retry logic
        chart_image_base64 = None
        retry_delay = 0.5
        for attempt in range(max_retries):
            try:
                import base64
                with open(chart_path, 'rb') as img_file:
                    chart_image_base64 = base64.b64encode(img_file.read()).decode('utf-8')
                break  # Success, exit retry loop
            except OSError as e:
                if attempt < max_retries - 1:
                    print(f"Base64 encoding attempt {attempt + 1} failed with {e}, retrying in {retry_delay}s", file=sys.stderr)
                    time.sleep(retry_delay)
                    retry_delay *= 2
                else:
                    # Log error but don't fail the entire prediction
                    print(f"Error encoding chart to base64 after {max_retries} attempts: {e}", file=sys.stderr)
        
        # Check if ML models are available and model file exists
        # Import ML prediction functionality (outside retry loop to avoid PyTorch re-registration)
        from predictor import predict_with_model, predict_with_loaded_model
        
        # Add retry logic for ML prediction operations that can fail under heavy load
        retry_delay = 0.5
        
        for attempt in range(max_retries):
            try:
                if not model_file_path or not os.path.exists(model_file_path):
                    raise Exception(f"Model file not found: {model_file_path}")
                
                # Check if we have a preloaded model in the warm worker cache
                # This is set by the backtest engine's warm worker pool
                global _PRELOADED_MODEL
                if '_PRELOADED_MODEL' in globals() and _PRELOADED_MODEL is not None:
                    prediction_result = predict_with_loaded_model(chart_path, lookback_days, _PRELOADED_MODEL)
                else:
                    prediction_result = predict_with_model(chart_path, lookback_days, model_file_path)
                
                break  # Success, exit retry loop
                
            except OSError as e:
                # IO errors (including Errno 5) can happen under heavy load
                if attempt < max_retries - 1:
                    print(f"ML prediction attempt {attempt + 1} failed with {e}, retrying in {retry_delay}s", file=sys.stderr)
                    time.sleep(retry_delay)
                    retry_delay *= 2
                else:
                    raise  # Final attempt failed, re-raise the exception
        
        # Get the actual trading dates used (convert datetime objects to strings)
        actual_trading_dates = [date.strftime('%Y-%m-%d') if hasattr(date, 'strftime') else str(date).split()[0] for date in trading_dates]
        effective_as_of_date = actual_trading_dates[-1]  # Last trading date used
        weekend_adjusted = effective_as_of_date != as_of_date
        
        # Combine results
        result = {
            "success": True,
            "chart_path": chart_path,
            "chart_image": chart_image_base64,
            "ticker": ticker,
            "as_of_date": as_of_date,  # Original requested date
            "effective_as_of_date": effective_as_of_date,  # Actual last trading date used
            "trading_dates": actual_trading_dates,  # All trading dates used in the chart
            "closing_prices": closes,  # Closing prices corresponding to trading_dates
            "weekend_adjusted": weekend_adjusted,  # True if requested date was not a trading day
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
        if len(sys.argv) < 5 or len(sys.argv) > 7:
            print(json.dumps({
                "success": False,
                "error": "Usage: python predict_api.py <ticker> <as_of_date> <lookback_days> <model_path> [bypass_chart_cache] [bypass_price_cache]"
            }))
            sys.exit(1)
        
        ticker = sys.argv[1]
        as_of_date = sys.argv[2]
        lookback_days = int(sys.argv[3])
        model_path = sys.argv[4] if sys.argv[4] != "null" else None
        bypass_chart_cache = sys.argv[5].lower() == "true" if len(sys.argv) > 5 else False
        bypass_price_cache = sys.argv[6].lower() == "true" if len(sys.argv) > 6 else False
        
        result = predict_with_chart(ticker, as_of_date, lookback_days, model_path, bypass_chart_cache=bypass_chart_cache, bypass_price_cache=bypass_price_cache)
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