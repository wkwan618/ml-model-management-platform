#!/usr/bin/env python3
"""
Test to demonstrate allocation bug in single batch mode.
Shows that total allocation can exceed starting capital.
"""

import sys
import os
import psycopg2
from datetime import datetime

def analyze_backtest_allocations(backtest_id: int):
    """Analyze if any date had total allocations exceeding budget"""
    db_url = os.environ.get('DATABASE_URL')
    conn = psycopg2.connect(db_url)
    cursor = conn.cursor()
    
    try:
        # Get backtest details
        cursor.execute("""
            SELECT starting_capital, multiple_batch, max_allocation_pct, allocation_mode
            FROM backtests
            WHERE id = %s
        """, (backtest_id,))
        
        result = cursor.fetchone()
        if not result:
            print(f"Backtest {backtest_id} not found")
            return
        
        starting_capital = float(result[0])
        is_multi_batch = result[1]
        max_allocation_pct = float(result[2])
        allocation_mode = result[3]
        
        print(f"\n{'='*90}")
        print(f"ALLOCATION ANALYSIS - Backtest #{backtest_id}")
        print(f"{'='*90}")
        print(f"Starting Capital: ${starting_capital:,.2f}")
        print(f"Mode: {'Multi-batch' if is_multi_batch else 'Single-batch'}")
        print(f"Max Allocation: {max_allocation_pct}%")
        print(f"Allocation Mode: {allocation_mode}")
        print(f"{'='*90}\n")
        
        # Get all trades grouped by entry date
        cursor.execute("""
            SELECT entry_date, ticker, shares, entry_price
            FROM backtest_trades
            WHERE backtest_id = %s
            ORDER BY entry_date, ticker
        """, (backtest_id,))
        
        trades_by_date = {}
        for row in cursor.fetchall():
            entry_date = row[0]
            ticker = row[1]
            shares = float(row[2])
            entry_price = float(row[3])
            position_value = shares * entry_price
            
            if entry_date not in trades_by_date:
                trades_by_date[entry_date] = []
            
            trades_by_date[entry_date].append({
                'ticker': ticker,
                'shares': shares,
                'entry_price': entry_price,
                'position_value': position_value
            })
        
        # Analyze each date
        violations = []
        
        for entry_date in sorted(trades_by_date.keys()):
            trades = trades_by_date[entry_date]
            total_allocation = sum(t['position_value'] for t in trades)
            allocation_pct_of_capital = (total_allocation / starting_capital) * 100
            
            print(f"Date: {entry_date}")
            print(f"  Trades: {len(trades)}")
            
            for trade in trades:
                pct_of_capital = (trade['position_value'] / starting_capital) * 100
                print(f"    {trade['ticker']:6} {trade['shares']:>8.0f} shares @ ${trade['entry_price']:>8.2f} = ${trade['position_value']:>12,.2f} ({pct_of_capital:>5.1f}%)")
            
            print(f"  TOTAL: ${total_allocation:,.2f} ({allocation_pct_of_capital:.1f}% of starting capital)")
            
            # Check for violations
            if total_allocation > starting_capital:
                excess = total_allocation - starting_capital
                print(f"  ⚠️  VIOLATION: Exceeds starting capital by ${excess:,.2f}!")
                violations.append({
                    'date': entry_date,
                    'total': total_allocation,
                    'excess': excess,
                    'count': len(trades)
                })
            elif allocation_pct_of_capital > 100:
                print(f"  ⚠️  WARNING: Over 100% allocation!")
            
            print()
        
        # Summary
        if violations:
            print(f"\n{'='*90}")
            print(f"🚨 ALLOCATION VIOLATIONS FOUND: {len(violations)} dates")
            print(f"{'='*90}\n")
            
            for v in violations:
                excess_pct = (v['excess'] / starting_capital) * 100
                print(f"{v['date']}: ${v['total']:,.2f} total ({v['count']} trades)")
                print(f"  Exceeds budget by ${v['excess']:,.2f} ({excess_pct:.1f}%)\n")
            
            total_excess = sum(v['excess'] for v in violations)
            print(f"Total over-allocation: ${total_excess:,.2f}\n")
        else:
            print(f"✅ No allocation violations found - all dates within budget\n")
    
    finally:
        cursor.close()
        conn.close()

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python test_allocation_bug.py <backtest_id>")
        sys.exit(1)
    
    analyze_backtest_allocations(int(sys.argv[1]))
