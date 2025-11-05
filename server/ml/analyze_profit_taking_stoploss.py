#!/usr/bin/env python3
"""
Analyze profit-taking + stop-loss strategy:
1. Exit early if P&L is POSITIVE (+ve) AND DOWN prediction appears
2. Cut losses at -3.5% stop-loss
"""

import sys
import os
import psycopg2
from collections import defaultdict

def analyze(backtest_id: int, model_id: int, stop_loss_pct: float = -3.5):
    db_url = os.environ.get('DATABASE_URL')
    conn = psycopg2.connect(db_url)
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT ticker, entry_date, exit_date, entry_price, exit_price, pnl_pct
            FROM backtest_trades WHERE backtest_id = %s ORDER BY entry_date, ticker
        """, (backtest_id,))
        
        trades = []
        for row in cursor.fetchall():
            trades.append({'ticker': row[0], 'entry_date': row[1], 'exit_date': row[2],
                          'entry_price': float(row[3]), 'exit_price': float(row[4]), 'pnl_pct': float(row[5])})
        
        print(f"\n{'='*90}")
        print(f"PROFIT-TAKING + STOP-LOSS STRATEGY - Backtest #{backtest_id}")
        print(f"{'='*90}")
        print(f"Rule 1: Exit if P&L is POSITIVE and DOWN prediction appears")
        print(f"Rule 2: Stop-loss at {stop_loss_pct}% loss")
        print(f"{'='*90}\n")
        
        # Load predictions and prices
        all_tickers = list(set(t['ticker'] for t in trades))
        min_date = min(t['entry_date'] for t in trades)
        max_date = max(t['exit_date'] for t in trades)
        
        cursor.execute("""
            SELECT ticker, as_of_date, prediction, confidence
            FROM predictions WHERE model_id = %s AND ticker = ANY(%s) 
            AND as_of_date >= %s AND as_of_date <= %s
        """, (model_id, all_tickers, min_date, max_date))
        
        preds = defaultdict(dict)
        for row in cursor.fetchall():
            preds[row[0]][row[1]] = (row[2], float(row[3]))
        
        cursor.execute("""
            SELECT ticker, date, close FROM price_cache
            WHERE ticker = ANY(%s) AND date >= %s AND date <= %s
        """, (all_tickers, min_date, max_date))
        
        prices = defaultdict(dict)
        for row in cursor.fetchall():
            prices[row[0]][row[1]] = float(row[2])
        
        improvements, worsened, neutral, no_trigger = [], [], [], []
        
        for i, trade in enumerate(trades, 1):
            ticker, entry_date, exit_date = trade['ticker'], trade['entry_date'], trade['exit_date']
            entry_price, actual_pnl = trade['entry_price'], trade['pnl_pct']
            
            print(f"{i:2}. {ticker:6} {entry_date} → {exit_date}: Actual P&L {actual_pnl:+6.2f}%", end="")
            
            # Check each day for exit conditions
            early_exit = None
            exit_reason = None
            
            for date in sorted(prices[ticker].keys()):
                if date > entry_date and date <= exit_date:
                    price = prices[ticker][date]
                    current_pnl = ((price - entry_price) / entry_price) * 100
                    
                    # Check stop-loss first
                    if current_pnl <= stop_loss_pct:
                        early_exit = {'date': date, 'price': price, 'pnl': current_pnl}
                        exit_reason = f"STOP-LOSS ({current_pnl:.2f}%)"
                        break
                    
                    # Check profit-taking (positive P&L + DOWN prediction)
                    if current_pnl > 0 and date in preds[ticker]:
                        pred, conf = preds[ticker][date]
                        if pred.lower() == 'down':
                            early_exit = {'date': date, 'price': price, 'pnl': current_pnl, 'conf': conf}
                            exit_reason = f"PROFIT-TAKE (+{current_pnl:.2f}%, DOWN conf {conf:.3f})"
                            break
            
            if early_exit:
                improvement = early_exit['pnl'] - actual_pnl
                
                result = {**trade, 'early': early_exit, 'improvement': improvement, 'reason': exit_reason}
                
                if improvement > 0.01:
                    improvements.append(result)
                    print(f" → ✅ {exit_reason}: Exit at {early_exit['pnl']:+.2f}%, gain +{improvement:.2f}%")
                elif improvement < -0.01:
                    worsened.append(result)
                    print(f" → ❌ {exit_reason}: Exit at {early_exit['pnl']:+.2f}%, lose {improvement:.2f}%")
                else:
                    neutral.append(result)
                    print(f" → ➖ {exit_reason}: Similar outcome")
            else:
                no_trigger.append(trade)
                print(f" → ⏭️  Hold to scheduled exit")
        
        # Summary
        total = len(trades)
        print(f"\n{'='*90}")
        print("SUMMARY")
        print(f"{'='*90}\n")
        
        print(f"Total trades: {total}")
        print(f"✅ Would IMPROVE: {len(improvements)} ({len(improvements)/total*100:.1f}%)")
        print(f"❌ Would HURT: {len(worsened)} ({len(worsened)/total*100:.1f}%)")
        print(f"➖ Neutral: {len(neutral)} ({len(neutral)/total*100:.1f}%)")
        print(f"⏭️  No trigger: {len(no_trigger)} ({len(no_trigger)/total*100:.1f}%)")
        
        if improvements:
            total_imp = sum(t['improvement'] for t in improvements)
            profit_takes = [t for t in improvements if 'PROFIT' in t['reason']]
            stop_losses = [t for t in improvements if 'STOP' in t['reason']]
            
            print(f"\n📈 IMPROVEMENTS: {len(improvements)} trades, +{total_imp:.2f}% total gain")
            print(f"   - Profit-taking exits: {len(profit_takes)} trades")
            print(f"   - Stop-loss exits: {len(stop_losses)} trades")
            print(f"\n   Top 5 improvements:")
            for t in sorted(improvements, key=lambda x: x['improvement'], reverse=True)[:5]:
                print(f"      {t['ticker']:6} {t['entry_date']}: {t['pnl_pct']:+6.2f}% → {t['early']['pnl']:+6.2f}% (+{t['improvement']:.2f}%) [{t['reason'].split('(')[0].strip()}]")
        
        if worsened:
            total_worse = sum(t['improvement'] for t in worsened)
            profit_takes = [t for t in worsened if 'PROFIT' in t['reason']]
            stop_losses = [t for t in worsened if 'STOP' in t['reason']]
            
            print(f"\n📉 WORSENED: {len(worsened)} trades, {total_worse:.2f}% total loss")
            print(f"   - Profit-taking exits: {len(profit_takes)} trades (exited winners too early)")
            print(f"   - Stop-loss exits: {len(stop_losses)} trades (cut losses that would recover)")
            print(f"\n   Worst 5 cases:")
            for t in sorted(worsened, key=lambda x: x['improvement'])[:5]:
                print(f"      {t['ticker']:6} {t['entry_date']}: {t['pnl_pct']:+6.2f}% → {t['early']['pnl']:+6.2f}% ({t['improvement']:.2f}%) [{t['reason'].split('(')[0].strip()}]")
        
        affected = len(improvements) + len(worsened) + len(neutral)
        if affected > 0:
            net = sum(t['improvement'] for t in improvements) + sum(t['improvement'] for t in worsened)
            
            print(f"\n{'='*90}")
            print(f"NET IMPACT: {net:+.2f}% across {affected} affected trades")
            print(f"Average per affected trade: {net/affected:+.2f}%")
            print(f"{'='*90}\n")
            
            if net > 0:
                print(f"✅ PROFIT-TAKING + STOP-LOSS strategy would IMPROVE by {net:+.2f}%!")
                print(f"   This strategy combines:")
                print(f"   • Locking in gains when model predicts reversal")
                print(f"   • Cutting losses before they get too large")
            elif net < 0:
                print(f"❌ Strategy would hurt performance by {net:.2f}%")
            else:
                print(f"➖ Strategy would have neutral impact")
        
        print()
    
    finally:
        cursor.close()
        conn.close()

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python analyze_profit_taking_stoploss.py <backtest_id> <model_id> [stop_loss_pct]")
        print("Example: python analyze_profit_taking_stoploss.py 69 42 -3.5")
        sys.exit(1)
    
    analyze(int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3]) if len(sys.argv) > 3 else -3.5)
