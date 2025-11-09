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
    Regenerate equity curve chart from stored equity history with dual y-axes.
    
    Args:
        backtest_id: The backtest ID
        equity_history: List of {date, equity, aumDeployedPct} objects
        starting_capital: Starting capital for the backtest
        
    Returns:
        Path to the generated chart (relative to project root)
    """
    if not equity_history:
        raise ValueError("Equity history is empty")
    
    # Extract dates, equity values, and AUM percentages
    dates = [datetime.strptime(point['date'], '%Y-%m-%d') for point in equity_history]
    equity_values = [point['equity'] for point in equity_history]
    aum_pct_values = [point.get('aumDeployedPct', 0) for point in equity_history]
    
    # Create figure and primary axis for equity
    fig, ax1 = plt.subplots(figsize=(12, 6))
    
    # Plot equity on left y-axis
    color_equity = '#2563eb'
    ax1.set_xlabel('Date', fontsize=12)
    ax1.set_ylabel('Equity ($)', fontsize=12, color=color_equity)
    ax1.plot(dates, equity_values, linewidth=2, color=color_equity, label='Equity')
    ax1.tick_params(axis='y', labelcolor=color_equity)
    
    # Set equity y-axis limits for better scaling
    min_equity = min(equity_values)
    max_equity = max(equity_values)
    range_equity = max_equity - min_equity
    y1_min = min_equity - (range_equity * 0.05)
    y1_max = max_equity + (range_equity * 0.05)
    ax1.set_ylim(y1_min, y1_max)
    
    # Format left y-axis as currency
    ax1.yaxis.set_major_formatter(FuncFormatter(lambda x, p: f'${x:,.0f}'))
    
    # Create secondary y-axis for AUM deployment %
    ax2 = ax1.twinx()
    color_aum = '#dc2626'
    ax2.set_ylabel('AUM Deployed (%)', fontsize=12, color=color_aum)
    ax2.plot(dates, aum_pct_values, linewidth=2, color=color_aum, label='AUM Deployed %', alpha=0.7)
    ax2.tick_params(axis='y', labelcolor=color_aum)
    
    # Set AUM y-axis limits
    if max(aum_pct_values) > 0:
        ax2.set_ylim(0, max(aum_pct_values) * 1.1)  # 10% padding above max
    
    # Format right y-axis as percentage
    ax2.yaxis.set_major_formatter(FuncFormatter(lambda x, p: f'{x:.0f}%'))
    
    # Format the chart
    plt.title(f'Equity Curve & AUM Deployment - Backtest #{backtest_id}', fontsize=14, fontweight='bold')
    ax1.grid(True, alpha=0.3)
    
    # Format x-axis dates
    ax1.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d'))
    ax1.xaxis.set_major_locator(mdates.AutoDateLocator())
    plt.xticks(rotation=45, ha='right')
    
    # Add combined legend
    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc='upper left')
    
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
