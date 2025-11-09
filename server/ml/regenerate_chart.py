#!/usr/bin/env python3
"""
Script to regenerate equity curve charts from stored equity history.
Usage: python3 regenerate_chart.py <backtest_id> <equity_history_json> <starting_capital>
"""

import sys
import json
import os
from datetime import datetime
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.ticker import FuncFormatter

def regenerate_equity_chart(backtest_id: int, equity_history: list, starting_capital: float) -> str:
    """
    Regenerate equity curve chart from stored equity history.
    
    Args:
        backtest_id: The backtest ID
        equity_history: List of {date, equity} objects
        starting_capital: Starting capital for the backtest
        
    Returns:
        Path to the generated chart (relative to project root)
    """
    if not equity_history:
        raise ValueError("Equity history is empty")
    
    # Extract dates and equity values
    dates = [datetime.strptime(point['date'], '%Y-%m-%d') for point in equity_history]
    equity_values = [point['equity'] for point in equity_history]
    
    # Create the chart
    plt.figure(figsize=(12, 6))
    plt.plot(dates, equity_values, linewidth=2, color='#2563eb')
    
    # Add starting capital reference line
    plt.axhline(y=starting_capital, color='gray', linestyle='--', alpha=0.5, label='Starting Capital')
    
    # Format the chart
    plt.title(f'Equity Curve - Backtest #{backtest_id}', fontsize=14, fontweight='bold')
    plt.xlabel('Date', fontsize=12)
    plt.ylabel('Equity ($)', fontsize=12)
    plt.grid(True, alpha=0.3)
    plt.legend()
    
    # Set y-axis limits to show variation clearly
    # Use the min/max of equity values and starting capital for better scaling
    all_values = equity_values + [starting_capital]
    min_equity = min(all_values)
    max_equity = max(all_values)
    range_equity = max_equity - min_equity
    
    # Add 5% padding above and below for better visualization
    y_min = min_equity - (range_equity * 0.05)
    y_max = max_equity + (range_equity * 0.05)
    plt.ylim(y_min, y_max)
    
    # Format x-axis dates
    ax = plt.gca()
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d'))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    plt.xticks(rotation=45, ha='right')
    
    # Format y-axis as currency
    ax.yaxis.set_major_formatter(FuncFormatter(lambda x, p: f'${x:,.0f}'))
    
    plt.tight_layout()
    
    # Save the chart
    charts_dir = os.path.join(os.getcwd(), "uploads/charts")
    os.makedirs(charts_dir, exist_ok=True)
    
    chart_filename = f"equity_backtest_{backtest_id}.png"
    chart_path = os.path.join(charts_dir, chart_filename)
    
    plt.savefig(chart_path, dpi=150, bbox_inches='tight')
    plt.close()
    
    # Return path relative to project root with /uploads/ prefix for serving
    return f"/uploads/charts/{chart_filename}"

def main():
    if len(sys.argv) != 4:
        print("Usage: python3 regenerate_chart.py <backtest_id> <equity_history_json> <starting_capital>", file=sys.stderr)
        sys.exit(1)
    
    try:
        backtest_id = int(sys.argv[1])
        equity_history = json.loads(sys.argv[2])
        starting_capital = float(sys.argv[3])
        
        chart_path = regenerate_equity_chart(backtest_id, equity_history, starting_capital)
        
        # Print the chart path to stdout for the Node.js process to capture
        print(chart_path)
        
    except Exception as e:
        print(f"Error regenerating chart: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
