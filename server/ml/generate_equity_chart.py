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
from datetime import datetime

def generate_equity_chart(equity_history, output_path, ticker_list_str="Portfolio", spy_benchmark=None, qqq_benchmark=None):
    """
    Generate an equity curve chart from backtest results with optional benchmark comparison
    
    Args:
        equity_history: List of {date: str, equity: float}
        output_path: Path to save the chart image
        ticker_list_str: String description of tickers for title
        spy_benchmark: Optional list of {date: str, equity: float} for SPY benchmark
        qqq_benchmark: Optional list of {date: str, equity: float} for QQQ benchmark
    """
    if not equity_history or len(equity_history) == 0:
        raise ValueError("No equity history data provided")
    
    # Ensure output directory exists
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    # Extract dates and equity values
    dates = [datetime.strptime(point['date'], '%Y-%m-%d') for point in equity_history]
    equity_values = [point['equity'] for point in equity_history]
    
    # Calculate returns
    starting_equity = equity_values[0]
    ending_equity = equity_values[-1]
    total_return_pct = ((ending_equity - starting_equity) / starting_equity) * 100
    
    # Count tickers if ticker_list_str contains comma-separated tickers
    ticker_count = len(ticker_list_str.split(',')) if ',' in ticker_list_str else 1
    ticker_display = f"{ticker_count} Tickers" if ticker_count > 3 else ticker_list_str
    
    # Create figure with larger size for better readability
    fig, ax = plt.subplots(figsize=(14, 7))
    
    # Plot equity curve
    ax.plot(dates, equity_values, linewidth=2.5, color='#2563eb', label='Strategy')
    ax.fill_between(dates, equity_values, starting_equity, alpha=0.15, color='#2563eb')
    
    # Plot SPY benchmark if provided
    if spy_benchmark and len(spy_benchmark) > 0:
        spy_dates = [datetime.strptime(point['date'], '%Y-%m-%d') for point in spy_benchmark]
        spy_values = [point['equity'] for point in spy_benchmark]
        ax.plot(spy_dates, spy_values, linewidth=2, color='#16a34a', label='SPY', linestyle='--', alpha=0.8)
    
    # Plot QQQ benchmark if provided
    if qqq_benchmark and len(qqq_benchmark) > 0:
        qqq_dates = [datetime.strptime(point['date'], '%Y-%m-%d') for point in qqq_benchmark]
        qqq_values = [point['equity'] for point in qqq_benchmark]
        ax.plot(qqq_dates, qqq_values, linewidth=2, color='#dc2626', label='QQQ', linestyle='--', alpha=0.8)
    
    # Add horizontal line at starting equity
    ax.axhline(y=starting_equity, color='gray', linestyle='--', alpha=0.5, linewidth=1.5, label='Starting Capital')
    
    # Formatting
    ax.set_xlabel('Date', fontsize=13, fontweight='semibold')
    ax.set_ylabel('Portfolio Value', fontsize=13, fontweight='semibold')
    
    # Improved title - shorter and cleaner
    ax.set_title(f'Backtest Equity Curve — {ticker_display}\n'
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
    
    ax.yaxis.set_major_formatter(plt.FuncFormatter(currency_formatter))
    
    # Format x-axis dates - show fewer labels for clarity
    date_range = (dates[-1] - dates[0]).days
    if date_range > 365:
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    elif date_range > 90:
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %d'))
        ax.xaxis.set_major_locator(mdates.WeekdayLocator(interval=2))
    else:
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%m/%d'))
        ax.xaxis.set_major_locator(mdates.DayLocator(interval=max(1, date_range // 10)))
    
    # Rotate date labels less aggressively
    plt.xticks(rotation=30, ha='right')
    
    # Grid - more subtle and professional
    ax.grid(True, alpha=0.25, linestyle='--', linewidth=0.8, color='gray')
    ax.set_axisbelow(True)  # Grid behind the plot
    
    # Legend with better styling
    ax.legend(loc='upper left', framealpha=0.95, fontsize=11, edgecolor='gray')
    
    # Add subtle background color
    ax.set_facecolor('#fafafa')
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
        print("Usage: python3 generate_equity_chart.py '<json_args>'", file=sys.stderr)
        print("JSON args: {equity_history: [{date, equity}], output_path: str, ticker_list_str: str, spy_benchmark: [{date, equity}], qqq_benchmark: [{date, equity}]}", file=sys.stderr)
        sys.exit(1)
    
    try:
        args = json.loads(sys.argv[1])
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
