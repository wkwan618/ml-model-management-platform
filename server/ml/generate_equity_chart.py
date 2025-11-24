#!/usr/bin/env python3
"""
Generate equity curve chart from backtest results
"""
import sys
import json
import os
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.ticker import FuncFormatter
from datetime import datetime
import numpy as np
from scipy.interpolate import make_interp_spline

def generate_equity_chart(equity_history, output_path, ticker_list_str="Portfolio", spy_benchmark=None, qqq_benchmark=None):
    """
    Generate an equity curve chart from backtest results with optional benchmark comparison
    
    Args:
        equity_history: List of {date: str, equity: float, aumDeployedPct: float, upPredictionPct: float}
        output_path: Path to save the chart image
        ticker_list_str: String description of tickers for title
        spy_benchmark: Optional list of {date: str, equity: float} for SPY benchmark
        qqq_benchmark: Optional list of {date: str, equity: float} for QQQ benchmark
    """
    if not equity_history or len(equity_history) == 0:
        raise ValueError("No equity history data provided")
    
    # Ensure output directory exists
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    # Extract dates, equity values, AUM percentages, and Up prediction percentages
    dates = [datetime.strptime(point['date'], '%Y-%m-%d') for point in equity_history]
    equity_values = [point['equity'] for point in equity_history]
    aum_pct_values = [point.get('aumDeployedPct', 0) for point in equity_history]
    up_pred_pct_values = [point.get('upPredictionPct', 0) for point in equity_history]
    
    # Calculate returns
    starting_equity = equity_values[0]
    ending_equity = equity_values[-1]
    total_return_pct = ((ending_equity - starting_equity) / starting_equity) * 100
    
    # Count tickers if ticker_list_str contains comma-separated tickers
    ticker_count = len(ticker_list_str.split(',')) if ',' in ticker_list_str else 1
    ticker_display = f"{ticker_count} Tickers" if ticker_count > 3 else ticker_list_str
    
    # Create figure with larger size for better readability
    fig, ax1 = plt.subplots(figsize=(14, 7))
    
    # Plot equity curve on primary y-axis
    ax1.plot(dates, equity_values, linewidth=2.5, color='#2563eb', label='Strategy')
    ax1.fill_between(dates, equity_values, starting_equity, alpha=0.15, color='#2563eb')
    
    # Plot SPY benchmark if provided
    if spy_benchmark and len(spy_benchmark) > 0:
        spy_dates = [datetime.strptime(point['date'], '%Y-%m-%d') for point in spy_benchmark]
        spy_values = [point['equity'] for point in spy_benchmark]
        ax1.plot(spy_dates, spy_values, linewidth=2, color='#16a34a', label='SPY', linestyle='--', alpha=0.8)
    
    # Plot QQQ benchmark if provided
    if qqq_benchmark and len(qqq_benchmark) > 0:
        qqq_dates = [datetime.strptime(point['date'], '%Y-%m-%d') for point in qqq_benchmark]
        qqq_values = [point['equity'] for point in qqq_benchmark]
        ax1.plot(qqq_dates, qqq_values, linewidth=2, color='#dc2626', label='QQQ', linestyle='--', alpha=0.8)
    
    # Add horizontal line at starting equity
    ax1.axhline(y=starting_equity, color='gray', linestyle='--', alpha=0.5, linewidth=1.5, label='Starting Capital')
    
    # Formatting primary y-axis
    ax1.set_xlabel('Date', fontsize=13, fontweight='semibold')
    ax1.set_ylabel('Portfolio Value', fontsize=13, fontweight='semibold')
    
    # Improved title - shorter and cleaner
    ax1.set_title(f'Backtest Equity Curve — {ticker_display}\n'
                f'Return: ${ending_equity - starting_equity:,.2f} ({total_return_pct:+.2f}%) • '
                f'Starting: ${starting_equity:,.2f} • Ending: ${ending_equity:,.2f}', 
                fontsize=15, fontweight='bold', pad=20)
    
    # Format y-axis as currency with better formatting
    def currency_formatter(x, p):
        if abs(x) >= 1_000_000:
            return f'${x/1_000_000:.1f}M'
        elif abs(x) >= 1_000:
            return f'${x/1_000:.0f}K'
        else:
            return f'${x:,.0f}'
    
    ax1.yaxis.set_major_formatter(FuncFormatter(currency_formatter))
    
    # Create secondary y-axis for AUM deployment % and Up prediction %
    ax2 = ax1.twinx()
    color_aum = '#9333ea'
    color_up_pred = '#ea580c'
    ax2.set_ylabel('AUM Deployed (%) / Up Prediction (%)', fontsize=11, fontweight='semibold')
    ax2.plot(dates, aum_pct_values, linewidth=1.5, color=color_aum, label='AUM Deployed %', alpha=0.6, linestyle=':')
    
    # Plot Up Prediction % line with gaps at zero values (no data)
    # Replace zeros with NaN so the line breaks instead of connecting through zero
    up_pred_pct_clean = [np.nan if val == 0 else val for val in up_pred_pct_values]
    
    # Smooth the Up Prediction % line using spline interpolation (only non-zero segments)
    if len([v for v in up_pred_pct_clean if not np.isnan(v)]) > 3:  # Need at least 4 non-NaN points for spline
        # Find continuous segments (non-zero groups)
        segments = []
        current_segment_dates = []
        current_segment_values = []
        
        for i, (date, val) in enumerate(zip(dates, up_pred_pct_clean)):
            if not np.isnan(val):
                current_segment_dates.append(date)
                current_segment_values.append(val)
            else:
                if len(current_segment_values) > 0:
                    segments.append((current_segment_dates.copy(), current_segment_values.copy()))
                    current_segment_dates = []
                    current_segment_values = []
        
        # Don't forget the last segment
        if len(current_segment_values) > 0:
            segments.append((current_segment_dates, current_segment_values))
        
        # Plot each segment with smoothing
        for seg_dates, seg_values in segments:
            if len(seg_values) > 3:  # Smooth if enough points
                dates_numeric = mdates.date2num(seg_dates)
                dates_smooth = np.linspace(dates_numeric[0], dates_numeric[-1], len(seg_dates) * 3)
                spl = make_interp_spline(dates_numeric, seg_values, k=3)
                values_smooth = spl(dates_smooth)
                values_smooth = np.clip(values_smooth, 0, 100)
                dates_smooth_converted = mdates.num2date(dates_smooth)
                ax2.plot(dates_smooth_converted, values_smooth, linewidth=0.8, color=color_up_pred, alpha=0.6, linestyle=':')
            else:  # Not enough points, plot as-is
                ax2.plot(seg_dates, seg_values, linewidth=0.8, color=color_up_pred, alpha=0.6, linestyle=':')
        
        # Add label only once (to first segment or standalone)
        ax2.plot([], [], linewidth=0.8, color=color_up_pred, label='Up Prediction %', alpha=0.6, linestyle=':')
    else:
        # Not enough points for spline, use regular plot with NaN gaps
        ax2.plot(dates, up_pred_pct_clean, linewidth=0.8, color=color_up_pred, label='Up Prediction %', alpha=0.6, linestyle=':')
    
    # Set y-axis limits for both percentage metrics (0-100%)
    max_pct = max(max(aum_pct_values) if aum_pct_values else 0, max(up_pred_pct_values) if up_pred_pct_values else 0)
    if max_pct > 0:
        ax2.set_ylim(0, min(110, max_pct * 1.1))  # Cap at 110% with 10% padding
    else:
        ax2.set_ylim(0, 100)
    
    # Format right y-axis as percentage
    ax2.yaxis.set_major_formatter(FuncFormatter(lambda x, p: f'{x:.0f}%'))
    
    # Format x-axis dates - show fewer labels for clarity
    date_range = (dates[-1] - dates[0]).days
    if date_range > 365:
        ax1.xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
        ax1.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    elif date_range > 90:
        ax1.xaxis.set_major_formatter(mdates.DateFormatter('%b %d'))
        ax1.xaxis.set_major_locator(mdates.WeekdayLocator(interval=2))
    else:
        ax1.xaxis.set_major_formatter(mdates.DateFormatter('%m/%d'))
        ax1.xaxis.set_major_locator(mdates.DayLocator(interval=max(1, date_range // 10)))
    
    # Rotate date labels less aggressively
    plt.xticks(rotation=30, ha='right')
    
    # Grid - more subtle and professional
    ax1.grid(True, alpha=0.25, linestyle='--', linewidth=0.8, color='gray')
    ax1.set_axisbelow(True)  # Grid behind the plot
    
    # Combined legend with both axes
    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc='upper left', framealpha=0.95, fontsize=11, edgecolor='gray')
    
    # Add subtle background color
    ax1.set_facecolor('#fafafa')
    fig.patch.set_facecolor('white')
    
    # Tight layout to prevent label cutoff
    plt.tight_layout()
    
    # Save figure with higher DPI for better quality
    plt.savefig(output_path, dpi=120, bbox_inches='tight', facecolor='white')
    plt.close()
    
    print(f"Equity chart saved to: {output_path}", file=sys.stderr)
    return output_path

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 generate_equity_chart.py '<json_args_or_file_path>'", file=sys.stderr)
        print("JSON args: {equity_history: [{date, equity}], output_path: str, ticker_list_str: str, spy_benchmark: [{date, equity}], qqq_benchmark: [{date, equity}]}", file=sys.stderr)
        print("Or pass a file path to a JSON file containing the args", file=sys.stderr)
        sys.exit(1)
    
    try:
        # Check if argument is a file path or JSON string
        arg = sys.argv[1]
        if arg.endswith('.json') and os.path.exists(arg):
            # File mode: read JSON from file
            print(f"Reading chart data from file: {arg}", file=sys.stderr)
            with open(arg, 'r') as f:
                args = json.load(f)
            # Clean up temp file after reading
            try:
                os.remove(arg)
                print(f"Cleaned up temp file: {arg}", file=sys.stderr)
            except Exception as cleanup_err:
                print(f"Warning: Failed to clean up temp file {arg}: {cleanup_err}", file=sys.stderr)
        else:
            # Legacy mode: parse JSON string from command-line
            args = json.loads(arg)
        
        equity_history = args.get('equity_history', [])
        output_path = args.get('output_path')
        ticker_list_str = args.get('ticker_list_str', 'Portfolio')
        spy_benchmark = args.get('spy_benchmark')
        qqq_benchmark = args.get('qqq_benchmark')
        
        if not output_path:
            print(json.dumps({"success": False, "error": "output_path is required"}))
            sys.exit(1)
        
        result_path = generate_equity_chart(equity_history, output_path, ticker_list_str, spy_benchmark, qqq_benchmark)
        
        print(json.dumps({
            "success": True,
            "chart_path": result_path
        }))
        
    except Exception as e:
        print(json.dumps({
            "success": False,
            "error": str(e)
        }))
        sys.exit(1)
