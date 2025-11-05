#!/usr/bin/env python3
"""
Analyze high-confidence early exit strategy:
- Exit if DOWN prediction confidence > threshold (regardless of current P&L)
"""

import sys
import os
import psycopg2
from collections import defaultdict

def analyze(backtest_id: int, model_id: int, min_confidence: float = 0.60):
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
        
        print(f"\n{'='*80}")
        print(f"HIGH-CONFIDENCE EARLY EXIT - Backtest #{backtest_id}")
        print(f"Exit Rule: DOWN confidence >{min_confidence} (regardless of P&L)")
        print(f"{'='*80}\n")
        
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
        
        improvements, worsened, neutral = [], [], []
        
        for trade in trades:
            ticker, entry_date, exit_date = trade['ticker'], trade['entry_date'], trade['exit_date']
            entry_price, actual_pnl = trade['entry_price'], trade['pnl_pct']
            
            # Find first high-confidence DOWN
            early_exit = None
            for date in sorted(preds[ticker].keys()):
                if date > entry_date and date <= exit_date:
                    pred, conf = preds[ticker][date]
                    if pred.lower() == 'down' and conf > min_confidence:
                        price = prices[ticker].get(date)
                        if price:
                            early_exit = {
                                'date': date,
                                'price': price,
                                'pnl': ((price - entry_price) / entry_price) * 100,
                                'conf': conf
                            }
                            break
            
            if early_exit:
                improvement = early_exit['pnl'] - actual_pnl
                if improvement > 0.01:
                    improvements.append({**trade, 'early': early_exit, 'improvement': improvement})
                elif improvement < -0.01:
                    worsened.append({**trade, 'early': early_exit, 'improvement': improvement})
                else:
                    neutral.append(trade)
        
        total = len(trades)
        print(f"Total trades: {total}")
        print(f"✅ Would IMPROVE: {len(improvements)} ({len(improvements)/total*100:.1f}%)")
        print(f"❌ Would HURT: {len(worsened)} ({len(worsened)/total*100:.1f}%)")
        print(f"➖ Not triggered: {total - len(improvements) - len(worsened) - len(neutral)} ({(total-len(improvements)-len(worsened)-len(neutral))/total*100:.1f}%)\n")
        
        if improvements:
            total_imp = sum(t['improvement'] for t in improvements)
            print(f"📈 IMPROVEMENTS: {len(improvements)} trades, +{total_imp:.2f}% total")
            for t in improvements[:5]:
                print(f"   {t['ticker']:6} {t['entry_date']}: {t['pnl_pct']:+6.2f}% → {t['early']['pnl']:+6.2f}% (+{t['improvement']:.2f}%)")
        
        if worsened:
            total_worse = sum(t['improvement'] for t in worsened)
            print(f"\n📉 WORSENED: {len(worsened)} trades, {total_worse:.2f}% total")
            for t in worsened[:5]:
                print(f"   {t['ticker']:6} {t['entry_date']}: {t['pnl_pct']:+6.2f}% → {t['early']['pnl']:+6.2f}% ({t['improvement']:.2f}%)")
        
        if improvements or worsened:
            net = sum(t['improvement'] for t in improvements) + sum(t['improvement'] for t in worsened)
            print(f"\n{'='*80}")
            print(f"NET IMPACT: {net:+.2f}%")
            print(f"{'='*80}")
            if net > 0:
                print(f"✅ HIGH-CONFIDENCE strategy would IMPROVE by {net:+.2f}%\n")
            else:
                print(f"❌ HIGH-CONFIDENCE strategy would hurt by {net:.2f}%\n")
    
    finally:
        cursor.close()
        conn.close()

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python analyze_high_confidence_exit.py <backtest_id> <model_id> [min_confidence]")
        sys.exit(1)
    
    analyze(int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3]) if len(sys.argv) > 3 else 0.60)
