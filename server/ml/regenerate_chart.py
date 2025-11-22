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

def regenerate_equity_chart(backtest_id: int, equity_history: list, starting_capital: float, spy_history: list | None = None, qqq_history: list | None = None) -> str:
    """
    Regenerate equity curve chart from stored equity history with dual y-axes and benchmark comparison.
    
    Args:
        backtest_id: The backtest ID
        equity_history: List of {date, equity, aumDeployedPct, upPredictionPct} objects
        starting_capital: Starting capital for the backtest
        spy_history: Optional list of {date, equity} objects for SPY benchmark
        qqq_history: Optional list of {date, equity} objects for QQQ benchmark
        
    Returns:
        Path to the generated chart (relative to project root)
    """
    if not equity_history:
        raise ValueError("Equity history is empty")
    
    # Extract dates, equity values, AUM percentages, and Up prediction percentages
    dates = [datetime.strptime(point['date'], '%Y-%m-%d') for point in equity_history]
    equity_values = [point['equity'] for point in equity_history]
    aum_pct_values = [point.get('aumDeployedPct', 0) for point in equity_history]
    up_pred_pct_values = [point.get('upPredictionPct', 0) for point in equity_history]
    
    # Create figure and primary axis for equity
    fig, ax1 = plt.subplots(figsize=(12, 6))
    
    # Plot equity on left y-axis
    color_equity = '#2563eb'
    ax1.set_xlabel('Date', fontsize=12)
    ax1.set_ylabel('Equity ($)', fontsize=12, color='black')
    ax1.plot(dates, equity_values, linewidth=2.5, color=color_equity, label='Strategy')
    ax1.tick_params(axis='y', labelcolor='black')
    
    # Plot SPY benchmark if provided
    all_values = equity_values.copy()
    if spy_history:
        spy_dates = [datetime.strptime(point['date'], '%Y-%m-%d') for point in spy_history]
        spy_values = [point['equity'] for point in spy_history]
        ax1.plot(spy_dates, spy_values, linewidth=2, color='#16a34a', label='SPY', linestyle='--', alpha=0.8)
        all_values.extend(spy_values)
    
    # Plot QQQ benchmark if provided
    if qqq_history:
        qqq_dates = [datetime.strptime(point['date'], '%Y-%m-%d') for point in qqq_history]
        qqq_values = [point['equity'] for point in qqq_history]
        ax1.plot(qqq_dates, qqq_values, linewidth=2, color='#dc2626', label='QQQ', linestyle='--', alpha=0.8)
        all_values.extend(qqq_values)
    
    # Set equity y-axis limits for better scaling (include all curves)
    min_equity = min(all_values)
    max_equity = max(all_values)
    range_equity = max_equity - min_equity
    y1_min = min_equity - (range_equity * 0.05)
    y1_max = max_equity + (range_equity * 0.05)
    ax1.set_ylim(y1_min, y1_max)
    
    # Format left y-axis as currency
    ax1.yaxis.set_major_formatter(FuncFormatter(lambda x, p: f'${x:,.0f}'))
    
    # Create secondary y-axis for AUM deployment % and Up prediction %
    ax2 = ax1.twinx()
    color_aum = '#9333ea'
    color_up_pred = '#ea580c'
    ax2.set_ylabel('AUM Deployed (%) / Up Prediction (%)', fontsize=12, color='black')
    ax2.plot(dates, aum_pct_values, linewidth=1.5, color=color_aum, label='AUM Deployed %', alpha=0.6, linestyle=':')
    ax2.plot(dates, up_pred_pct_values, linewidth=1.5, color=color_up_pred, label='Up Prediction %', alpha=0.7, linestyle='-.')
    ax2.tick_params(axis='y', labelcolor='black')
    
    # Set y-axis limits for both percentage metrics (0-100%)
    max_pct = max(max(aum_pct_values) if aum_pct_values else 0, max(up_pred_pct_values) if up_pred_pct_values else 0)
    if max_pct > 0:
        ax2.set_ylim(0, min(110, max_pct * 1.1))  # Cap at 110% with 10% padding
    else:
        ax2.set_ylim(0, 100)
    
    # Format right y-axis as percentage
    ax2.yaxis.set_major_formatter(FuncFormatter(lambda x, p: f'{x:.0f}%'))
    
    # Format the chart
    title = f'Equity Curve'
    if spy_history or qqq_history:
        title += ' vs Benchmarks'
    title += f' - Backtest #{backtest_id}'
    plt.title(title, fontsize=14, fontweight='bold')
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
    if len(sys.argv) < 4 or len(sys.argv) > 6:
        print("Usage: python3 regenerate_chart.py <backtest_id> <equity_history_json> <starting_capital> [spy_history_json] [qqq_history_json]", file=sys.stderr)
        sys.exit(1)
    
    try:
        backtest_id = int(sys.argv[1])
        equity_history = json.loads(sys.argv[2])
        starting_capital = float(sys.argv[3])
        
        # Optional benchmark data
        spy_history = json.loads(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] != 'null' else None
        qqq_history = json.loads(sys.argv[5]) if len(sys.argv) > 5 and sys.argv[5] != 'null' else None
        
        chart_path = regenerate_equity_chart(backtest_id, equity_history, starting_capital, spy_history, qqq_history)
        
        # Print the chart path to stdout for the Node.js process to capture
        print(chart_path)
        
    except Exception as e:
        print(f"Error regenerating chart: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
