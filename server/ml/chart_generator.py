"""
Chart generation utilities for financial data
"""
import pandas as pd
import matplotlib.pyplot as plt
import mplfinance as mpf
import tracemalloc
import gc
import os
import tempfile
import json
import sys
from typing import List
try:
    import psutil
except ImportError:
    psutil = None
import yfinance as yf

def get_memory_usage():
    """Get current memory usage in MB"""
    if psutil:
        process = psutil.Process(os.getpid())
        return process.memory_info().rss / 1024 / 1024
    return 0  # Fallback if psutil not available

def createOneChart(
        tradingDates: List[str], 
        closes: List[float], 
        volumes: List[float],
        opens: List[float],
        highs: List[float],
        lows: List[float],
        movingAverages: List[float],
        lookbackDays: int, 
        folderPath: str, 
        fileName: str,
        forceClean: bool = False
    ):
    """
    Create a financial chart with OHLCV data and moving averages
    
    Args:
        tradingDates: List of trading dates as strings
        closes: List of closing prices
        volumes: List of trading volumes
        opens: List of opening prices
        highs: List of high prices
        lows: List of low prices
        movingAverages: List of moving average values
        lookbackDays: Number of lookback days (affects chart size)
        folderPath: Directory to save the chart
        fileName: Name of the chart file (without extension)
        forceClean: Whether to force aggressive memory cleanup
    """
    # Start memory tracking
    try:
        tracemalloc.start()
        initial_memory = get_memory_usage()
        
        fig = None
        try:
            # Track DataFrame memory
            df_memory_before = get_memory_usage()
            dfChart = pd.DataFrame({
                "tradingDate": tradingDates,
                "close": closes,
                "volume": volumes,
                "open": opens,
                "high": highs,
                "low": lows,
                "movingAverage": movingAverages
            })
            df_memory_after = get_memory_usage()
            
            # Track datetime conversion
            dt_memory_before = get_memory_usage()
            dfChart["tradingDate"] = pd.to_datetime(dfChart["tradingDate"])
            dt_memory_after = get_memory_usage()
           
            # Track index setting
            index_memory_before = get_memory_usage()
            dfChart = dfChart.set_index("tradingDate")
            index_memory_after = get_memory_usage()
        
            # Track matplotlib memory
            mpl_memory_before = get_memory_usage()
            if lookbackDays == 20:
                figsize = (6, 6.4)
            else:
                figsize = (2, 4)

            # Track style creation
            style_memory_before = get_memory_usage()
            style = mpf.make_mpf_style(
                base_mpf_style = "nightclouds", 
                marketcolors = mpf.make_marketcolors(up = "w", down = "w", inherit = True,)
            )
            style_memory_after = get_memory_usage()
        
            # Track plot creation
            plot_memory_before = get_memory_usage()
            fig, axlist = mpf.plot(
                dfChart,
                volume = True,
                style = style,
                axisoff = True,
                update_width_config = dict(
                    line_width = 0.8,
                    volume_width = 0.2,
                    volume_linewidth = 0,
                    ohlc_linewidth = 3,
                    ohlc_ticksize = 0.5,
                ),
                addplot = mpf.make_addplot(movingAverages, color = "w", linestyle="-"),
                figsize=figsize,
                returnfig=True
            )
            plot_memory_after = get_memory_usage()

            axlist[0].set_xlim(-0.5, len(dfChart)-0.5)
            
            # Ensure directory exists
            os.makedirs(folderPath, exist_ok=True)
            
            # Track savefig memory
            save_memory_before = get_memory_usage()
            chart_path = f"{folderPath}/{fileName}.png"
            fig.savefig(
                chart_path,
                dpi=200,
                bbox_inches="tight",
                pad_inches=0.1,
                facecolor='black',
                edgecolor='none'
            )
            save_memory_after = get_memory_usage()
            
            return chart_path
        
        finally:
            # Track cleanup memory
            cleanup_memory_before = get_memory_usage()
            
            # Aggressive cleanup
            if fig is not None:
                # Clear all axes
                for ax in axlist:
                    ax.clear()
                # Remove all axes
                for ax in axlist:
                    ax.remove()
                # Clear the figure
                fig.clear()
                # Close the figure
                plt.close(fig)
                # Close all figures
                plt.close('all')
                
            if forceClean:
                # Clear all figures
                plt.clf()
                # Clear all axes
                plt.cla()
                # Close all figures
                plt.close('all')
                # Clear the current figure
                if plt.get_fignums():
                    plt.close('all')
                # Force garbage collection
                gc.collect()
                # Clear all variables
                fig = None
                dfChart = None
                axlist = None
                style = None
                # Force garbage collection again
                gc.collect()
                
            cleanup_memory_after = get_memory_usage()
        
            # Get memory snapshot
            try:
                snapshot = tracemalloc.take_snapshot()
                top_stats = snapshot.statistics('lineno')

            except Exception as e:
                print(f"[Memory] Could not take memory snapshot: {str(e)}")
            finally:
                tracemalloc.stop()
    except Exception as e:
        print(f"[Memory] Error in memory tracking: {str(e)}")
        if tracemalloc.is_tracing():
            tracemalloc.stop()

def processDataToGraphData(ticker: str, csv_path: str, lookbackDays: int, futureDays: int = 0, isDebug: bool = False):
    """
    Process CSV data to extract graph data for chart generation
    
    Args:
        ticker: Stock ticker symbol
        csv_path: Path to CSV file with price data
        lookbackDays: Number of days to look back
        futureDays: Number of future days (not used in this implementation)
        isDebug: Whether to print debug information
        
    Returns:
        Dictionary with processed graph data
    """
    try:
        # Read the CSV file
        df = pd.read_csv(csv_path)
        
        # Ensure we have the required columns
        required_columns = ['tradingDate', 'open', 'high', 'low', 'close', 'volume']
        missing_columns = [col for col in required_columns if col not in df.columns]
        if missing_columns:
            raise ValueError(f"Missing required columns: {missing_columns}")
        
        # Sort by date and take the last lookbackDays
        df['tradingDate'] = pd.to_datetime(df['tradingDate'])
        df = df.sort_values('tradingDate').tail(lookbackDays)
        
        # Calculate moving average (simple 10-day moving average)
        df['movingAverage'] = df['close'].rolling(window=min(10, len(df))).mean()
        
        # Fill NaN values in moving average with close price
        df['movingAverage'] = df['movingAverage'].fillna(df['close'])
        
        # Convert to lists
        trading_dates = df['tradingDate'].dt.strftime('%Y-%m-%d').tolist()
        opens = df['open'].tolist()
        highs = df['high'].tolist()
        lows = df['low'].tolist()
        closes = df['close'].tolist()
        volumes = df['volume'].tolist()
        moving_averages = df['movingAverage'].tolist()
        
        if isDebug:
            print(f"Processed {len(trading_dates)} days of data for {ticker}")
            print(f"Date range: {trading_dates[0]} to {trading_dates[-1]}")
        
        return {
            ticker: {
                'tradingDates': trading_dates,
                'opens': opens,
                'highs': highs,
                'lows': lows,
                'closes': closes,
                'volumes': volumes,
                'movingAverages': moving_averages,
                'lookbackDays': lookbackDays
            }
        }
        
    except Exception as e:
        print(f"Error processing data for {ticker}: {str(e)}")
        return {}

def generate_chart_from_ticker_data(ticker: str, start_date: str, end_date: str, lookbackDays: int, output_dir: str = "temp_charts"):
    """
    Generate a chart from ticker data using FMP API
    
    Args:
        ticker: Stock symbol
        start_date: Start date in YYYY-MM-DD format
        end_date: End date in YYYY-MM-DD format  
        lookbackDays: Number of lookback days for the model
        output_dir: Directory to save the generated chart
        
    Returns:
        Path to the generated chart file or None if failed
    """
    from .fmp_client import FMP
    
    try:
        # Get historical prices from FMP
        prices = FMP.getTickerHistoricalPrices(ticker, start_date, end_date)
        if len(prices) < lookbackDays:
            print(f"Not enough data for {ticker}. Got {len(prices)}, need {lookbackDays}")
            return None
            
        print(f"Retrieved {len(prices)} price records for {ticker}")
        
        # Convert prices to DataFrame
        df = pd.DataFrame([{
            'tradingDate': p.date,
            'open': p.open,
            'high': p.high,
            'low': p.low,
            'close': p.close,
            'volume': p.volume
        } for p in prices])
        
        # Create temporary directory and CSV file
        os.makedirs(output_dir, exist_ok=True)
        temp_csv_path = f"{output_dir}/{ticker}_temp.csv"
        df.to_csv(temp_csv_path, index=False)

        # Process using the file path
        tickerGraphData = processDataToGraphData(ticker, temp_csv_path, lookbackDays, 0, isDebug=True)
        
        if not tickerGraphData or ticker not in tickerGraphData:
            print(f"Failed to process graph data for {ticker}")
            return None
            
        data = tickerGraphData[ticker]
        
        # Generate the chart
        chart_filename = f"{ticker}_{lookbackDays}day_chart"
        chart_path = createOneChart(
            tradingDates=data['tradingDates'],
            closes=data['closes'],
            volumes=data['volumes'],
            opens=data['opens'],
            highs=data['highs'],
            lows=data['lows'],
            movingAverages=data['movingAverages'],
            lookbackDays=lookbackDays,
            folderPath=output_dir,
            fileName=chart_filename,
            forceClean=True
        )
        
        # Clean up the temporary CSV file
        try:
            os.remove(temp_csv_path)
        except:
            pass
            
        return chart_path
        
    except Exception as e:
        print(f"Error generating chart for {ticker}: {str(e)}")
        return None

def main():
    """Command line interface for chart generation"""
    if len(sys.argv) != 5:
        print('{"success": false, "error": "Usage: python3 chart_generator.py <ticker> <start_date> <end_date> <lookback_days>"}')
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
            result = {
                "success": True,
                "chart_path": chart_path,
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