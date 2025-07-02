import pandas as pd
import mplfinance as mpf
import matplotlib.pyplot as plt
import gc
import psutil
import os
import tracemalloc
import sys
import matplotlib
matplotlib.use('Agg')  # Use non-interactive backend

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
            fig.savefig(
                f"{folderPath}/{fileName}.png",
                dpi=200,
                bbox_inches="tight",
                pad_inches=0.1,
                facecolor='black',
                edgecolor='none'
            )
            save_memory_after = get_memory_usage()
        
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