#!/usr/bin/env python3
"""
Show detailed timeline of what happened during a trade.
Displays day-by-day prices and predictions.
"""

import sys
import os
import psycopg2
from datetime import datetime, timedelta
from typing import List, Dict

def get_db_connection():
    """Get database connection"""
    db_url = os.environ.get('DATABASE_URL')
    if not db_url:
        raise ValueError("DATABASE_URL not found")
    return psycopg2.connect(db_url)

def get_trade_timeline(ticker: str, entry_date: str, exit_date: str, model_id: int):
    """Get complete timeline of prices and predictions"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Get daily prices
        cursor.execute("""
            SELECT date, open, high, low, close, volume
            FROM price_cache
            WHERE ticker = %s
              AND date >= %s
              AND date <= %s
            ORDER BY date
        """, (ticker, entry_date, exit_date))
        
        prices = {}
        for row in cursor.fetchall():
            prices[row[0]] = {
                'date': row[0],
                'open': float(row[1]),
                'high': float(row[2]),
                'low': float(row[3]),
                'close': float(row[4]),
                'volume': int(row[5])
            }
        
        # Get predictions
        cursor.execute("""
            SELECT as_of_date, prediction, confidence, up_probability, down_probability
            FROM predictions
            WHERE ticker = %s
              AND model_id = %s
              AND as_of_date >= %s
              AND as_of_date <= %s
            ORDER BY as_of_date
        """, (ticker, model_id, entry_date, exit_date))
        
        predictions = {}
        for row in cursor.fetchall():
            predictions[row[0]] = {
                'prediction': row[1],
                'confidence': float(row[2]),
                'up_prob': float(row[3]) if row[3] else None,
                'down_prob': float(row[4]) if row[4] else None
            }
        
        return prices, predictions
    
    finally:
        cursor.close()
        conn.close()

def show_trade_timeline(ticker: str, entry_date: str, exit_date: str, entry_price: float, exit_price: float, model_id: int):
    """Display complete trade timeline"""
    
    print(f"\n{'='*100}")
    print(f"TRADE TIMELINE: {ticker}")
    print(f"{'='*100}")
    print(f"Entry Date: {entry_date} @ ${entry_price:.2f}")
    print(f"Exit Date:  {exit_date} @ ${exit_price:.2f}")
    print(f"Actual P&L: {((exit_price - entry_price) / entry_price * 100):+.2f}%")
    print(f"{'='*100}\n")
    
    prices, predictions = get_trade_timeline(ticker, entry_date, exit_date, model_id)
    
    # Get all dates in range
    start = datetime.strptime(entry_date, '%Y-%m-%d')
    end = datetime.strptime(exit_date, '%Y-%m-%d')
    
    current = start
    day_num = 0
    first_down_date = None
    first_down_price = None
    
    print(f"{'Day':<4} {'Date':<12} {'Close':<10} {'Change':<10} {'P&L':<10} {'Prediction':<12} {'Conf':<8} {'Notes'}")
    print(f"{'-'*100}")
    
    while current <= end:
        date_str = current.strftime('%Y-%m-%d')
        
        # Get price data
        if date_str in prices:
            price_data = prices[date_str]
            close = price_data['close']
            
            # Calculate change from previous day
            prev_date = (current - timedelta(days=1)).strftime('%Y-%m-%d')
            if prev_date in prices:
                prev_close = prices[prev_date]['close']
                daily_change = ((close - prev_close) / prev_close * 100)
                change_str = f"{daily_change:+.2f}%"
            else:
                change_str = "N/A"
            
            # Calculate P&L from entry
            pnl = ((close - entry_price) / entry_price * 100)
            pnl_str = f"{pnl:+.2f}%"
            
            # Get prediction
            pred_str = ""
            conf_str = ""
            notes = ""
            
            if date_str in predictions:
                pred = predictions[date_str]
                pred_str = f"{pred['prediction']:>4}"
                conf_str = f"{pred['confidence']:.3f}"
                
                # Highlight DOWN predictions
                if pred['prediction'].lower() == 'down':
                    pred_str = f"⚠️  {pred_str}"
                    if first_down_date is None:
                        first_down_date = date_str
                        first_down_price = close
                        notes = "← FIRST DOWN SIGNAL (early exit here)"
            
            # Mark entry and exit
            if date_str == entry_date:
                notes = "🔵 ENTRY"
            elif date_str == exit_date:
                notes = "🔴 SCHEDULED EXIT"
            
            print(f"{day_num:<4} {date_str:<12} ${close:<9.2f} {change_str:<10} {pnl_str:<10} {pred_str:<12} {conf_str:<8} {notes}")
            
            day_num += 1
        
        current += timedelta(days=1)
    
    # Summary
    print(f"\n{'-'*100}")
    if first_down_date:
        early_exit_pnl = ((first_down_price - entry_price) / entry_price * 100)
        actual_pnl = ((exit_price - entry_price) / entry_price * 100)
        improvement = early_exit_pnl - actual_pnl
        
        print(f"\n📊 EARLY EXIT ANALYSIS:")
        print(f"   First DOWN signal: {first_down_date} @ ${first_down_price:.2f}")
        print(f"   Early exit P&L:    {early_exit_pnl:+.2f}%")
        print(f"   Actual exit P&L:   {actual_pnl:+.2f}%")
        print(f"   Improvement:       {improvement:+.2f}%")
        
        print(f"\n💡 WHAT HAPPENED:")
        if improvement > 0:
            print(f"   ✅ The DOWN signal on {first_down_date} correctly predicted decline.")
            print(f"   ✅ Exiting at ${first_down_price:.2f} avoided further losses.")
            print(f"   ✅ Stock fell to ${exit_price:.2f} by scheduled exit.")
        else:
            print(f"   ❌ The DOWN signal was a false alarm.")
            print(f"   ❌ Stock recovered after the signal.")
    else:
        print("\nNo DOWN predictions during holding period.")
    
    print()

if __name__ == "__main__":
    if len(sys.argv) < 6:
        print("Usage: python show_trade_timeline.py <ticker> <entry_date> <exit_date> <entry_price> <exit_price> <model_id>")
        sys.exit(1)
    
    ticker = sys.argv[1]
    entry_date = sys.argv[2]
    exit_date = sys.argv[3]
    entry_price = float(sys.argv[4])
    exit_price = float(sys.argv[5])
    model_id = int(sys.argv[6])
    
    show_trade_timeline(ticker, entry_date, exit_date, entry_price, exit_price, model_id)
