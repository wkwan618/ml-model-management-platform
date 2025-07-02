#!/usr/bin/env python3
"""
Clean chart generation using only authentic data and your createOneChart function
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
from .fmp_client import FMP
import matplotlib
matplotlib.use('Agg')  # Use non-interactive backend

try:
    from .predictor import predict_with_model
    ML_AVAILABLE = True
except ImportError:
    ML_AVAILABLE = False

def get_memory_usage():
    process = psutil.Process(os.getpid())
    return process.memory_info().rss / 1024 / 1024  # Convert to MB

def get_object_size(obj):
    """Get the size of an object in MB"""
    return sys.getsizeof(obj) / 1024 / 1024

def createOneChart(
        tradingDates: list[str], 
        closes: list[float], 
        volumes: list[float],
        opens: list[float],
        highs: list[float],
        lows: list[float],
        movingAverages: list[float],
        lookbackDays: int, folderPath: str, fileName: str,
        forceClean: bool = False
    ):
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
        
            # DEBUG: Print data statistics for debugging
            print(f"DEBUG Chart Data for {fileName}:", file=sys.stderr)
            print(f"  Trading dates range: {tradingDates[0]} to {tradingDates[-1]}", file=sys.stderr)
            print(f"  Close prices: min={min(closes):.2f}, max={max(closes):.2f}, mean={sum(closes)/len(closes):.2f}", file=sys.stderr)
            print(f"  Volume: min={min(volumes):.0f}, max={max(volumes):.0f}", file=sys.stderr)
            print(f"  Opens: min={min(opens):.2f}, max={max(opens):.2f}", file=sys.stderr)
            print(f"  Highs: min={min(highs):.2f}, max={max(highs):.2f}", file=sys.stderr)
            print(f"  Lows: min={min(lows):.2f}, max={max(lows):.2f}", file=sys.stderr)
            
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
        return None

def main():
    """Command line interface for chart generation"""
    if len(sys.argv) != 5:
        print('{"success": false, "error": "Usage: python3 chart_generator_clean.py <ticker> <start_date> <end_date> <lookback_days>"}')
        sys.exit(1)
    
    ticker = sys.argv[1]
    start_date = sys.argv[2] 
    end_date = sys.argv[3]
    lookback_days = int(sys.argv[4])
    
    try:
        # Create output directory
        os.makedirs("temp_charts", exist_ok=True)
        
        # Download stock data using FMP
        price_data = FMP.getTickerHistoricalPrices(ticker, start_date, end_date)
        
        if not price_data:
            raise ValueError(f"No data found for ticker {ticker} in the specified date range")
        
        # Prepare data for chart generation
        trading_dates = [item.date for item in price_data]
        closes = [item.close for item in price_data]
        volumes = [float(item.volume) for item in price_data]
        opens = [item.open for item in price_data]
        highs = [item.high for item in price_data]
        lows = [item.low for item in price_data]
        
        # Calculate moving average for the lookback period
        ma_window = min(lookback_days, len(closes))
        moving_averages = []
        for i in range(len(closes)):
            if i < ma_window - 1:
                moving_averages.append(closes[i])  # Use actual close for insufficient data
            else:
                ma = sum(closes[i-ma_window+1:i+1]) / ma_window
                moving_averages.append(ma)
        
        # Create the chart filename
        chart_filename = f"{ticker}_{end_date}_{lookback_days}day"
        
        # Generate chart using your custom function
        chart_path = createOneChart(
            tradingDates=trading_dates,
            closes=closes,
            volumes=volumes,
            opens=opens,
            highs=highs,
            lows=lows,
            movingAverages=moving_averages,
            lookbackDays=lookback_days,
            folderPath="temp_charts",
            fileName=chart_filename,
            forceClean=True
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