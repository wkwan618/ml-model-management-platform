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

def generate_equity_chart(equity_history, output_path, ticker_list_str="Portfolio"):
    """
    Generate an equity curve chart from backtest results
    
    Args:
        equity_history: List of {date: str, equity: float}
        output_path: Path to save the chart image
        ticker_list_str: String description of tickers for title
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
    
    # Create figure
    fig, ax = plt.subplots(figsize=(12, 6))
    
    # Plot equity curve
    ax.plot(dates, equity_values, linewidth=2, color='#2563eb', label='Portfolio Value')
    ax.fill_between(dates, equity_values, starting_equity, alpha=0.1, color='#2563eb')
    
    # Add horizontal line at starting equity
    ax.axhline(y=starting_equity, color='gray', linestyle='--', alpha=0.5, label='Starting Capital')
    
    # Formatting
    ax.set_xlabel('Date', fontsize=12)
    ax.set_ylabel('Portfolio Value ($)', fontsize=12)
    ax.set_title(f'Backtest Equity Curve - {ticker_list_str}\nTotal Return: ${ending_equity - starting_equity:,.2f} ({total_return_pct:+.2f}%)', 
                fontsize=14, fontweight='bold')
    
    # Format y-axis as currency
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'${x:,.0f}'))
    
    # Format x-axis dates
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d'))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    
    # Rotate date labels
    plt.xticks(rotation=45, ha='right')
    
    # Grid
    ax.grid(True, alpha=0.3, linestyle='--')
    
    # Legend
    ax.legend(loc='best')
    
    # Tight layout to prevent label cutoff
    plt.tight_layout()
    
    # Save figure
    plt.savefig(output_path, dpi=100, bbox_inches='tight')
    plt.close()
    
    print(f"Equity chart saved to: {output_path}", file=sys.stderr)
    return output_path

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 generate_equity_chart.py '<json_args>'", file=sys.stderr)
        print("JSON args: {equity_history: [{date, equity}], output_path: str, ticker_list_str: str}", file=sys.stderr)
        sys.exit(1)
    
    try:
        args = json.loads(sys.argv[1])
        equity_history = args.get('equity_history', [])
        output_path = args.get('output_path')
        ticker_list_str = args.get('ticker_list_str', 'Portfolio')
        
        if not output_path:
            print(json.dumps({"success": False, "error": "output_path is required"}))
            sys.exit(1)
        
        result_path = generate_equity_chart(equity_history, output_path, ticker_list_str)
        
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
