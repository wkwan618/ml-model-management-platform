#!/usr/bin/env python3
"""
Fast version: Analyze whether early exit strategy would improve backtest results.
Uses single DB connection and caches all data upfront.
"""

import sys
import os
import psycopg2
from typing import List, Dict, Optional
from collections import defaultdict

def analyze_backtest(backtest_id: int, model_id: int):
    """Main analysis function using single DB connection"""
    db_url = os.environ.get('DATABASE_URL')
    if not db_url:
        raise ValueError("DATABASE_URL not found")
    
    conn = psycopg2.connect(db_url)
    cursor = conn.cursor()
    
    try:
        # Step 1: Get all trades
        cursor.execute("""
            SELECT 
                ticker, entry_date, exit_date, entry_price, exit_price,
                pnl_pct, confidence, prediction
            FROM backtest_trades
            WHERE backtest_id = %s
            ORDER BY entry_date, ticker
        """, (backtest_id,))
        
        trades = []
        all_dates = set()
        all_tickers = set()
        
        for row in cursor.fetchall():
            trade = {
                'ticker': row[0],
                'entry_date': row[1],
                'exit_date': row[2],
                'entry_price': float(row[3]),
                'exit_price': float(row[4]),
                'pnl_pct': float(row[5]),
                'confidence': float(row[6]),
                'entry_prediction': row[7]
            }
            trades.append(trade)
            all_tickers.add(row[0])
            all_dates.add(row[1])
            all_dates.add(row[2])
        
        print(f"\n{'='*80}")
        print(f"EARLY EXIT ANALYSIS - Backtest #{backtest_id}")
        print(f"{'='*80}\n")
        print(f"Total trades: {len(trades)}\n")
        
        # Step 2: Pre-load ALL predictions for these tickers
        print("Loading predictions...", flush=True)
        min_date = min(all_dates)
        max_date = max(all_dates)
        
        cursor.execute("""
            SELECT ticker, as_of_date, prediction, confidence
            FROM predictions
            WHERE model_id = %s
              AND ticker = ANY(%s)
              AND as_of_date >= %s
              AND as_of_date <= %s
            ORDER BY ticker, as_of_date
        """, (model_id, list(all_tickers), min_date, max_date))
        
        # Build prediction index: ticker -> {date -> (prediction, confidence)}
        predictions_by_ticker = defaultdict(dict)
        for row in cursor.fetchall():
            ticker, date, pred, conf = row[0], row[1], row[2], float(row[3])
            predictions_by_ticker[ticker][date] = (pred, conf)
        
        print(f"Loaded {sum(len(v) for v in predictions_by_ticker.values())} predictions")
        
        # Step 3: Pre-load ALL prices for these tickers/dates
        print("Loading prices...", flush=True)
        cursor.execute("""
            SELECT ticker, date, close
            FROM price_cache
            WHERE ticker = ANY(%s)
              AND date >= %s
              AND date <= %s
        """, (list(all_tickers), min_date, max_date))
        
        # Build price index: ticker -> {date -> close}
        prices_by_ticker = defaultdict(dict)
        for row in cursor.fetchall():
            ticker, date, close_price = row[0], row[1], float(row[2])
            prices_by_ticker[ticker][date] = close_price
        
        print(f"Loaded {sum(len(v) for v in prices_by_ticker.values())} price points\n")
        
        # Step 4: Analyze each trade
        improvements = []
        made_worse = []
        no_change = []
        no_predictions = []
        
        for i, trade in enumerate(trades, 1):
            ticker = trade['ticker']
            entry_date = trade['entry_date']
            exit_date = trade['exit_date']
            entry_price = trade['entry_price']
            actual_pnl_pct = trade['pnl_pct']
            
            print(f"Analyzing trade {i}/{len(trades)}: {ticker} ({entry_date} → {exit_date})")
            
            # Get predictions between entry and exit (exclusive of entry, inclusive of exit)
            ticker_preds = predictions_by_ticker[ticker]
            
            # Find first DOWN prediction during holding period
            down_found = False
            early_exit_date = None
            early_exit_price = None
            
            for pred_date in sorted(ticker_preds.keys()):
                if pred_date > entry_date and pred_date <= exit_date:
                    pred, conf = ticker_preds[pred_date]
                    if pred.lower() == 'down':
                        down_found = True
                        early_exit_date = pred_date
                        early_exit_price = prices_by_ticker[ticker].get(pred_date)
                        break
            
            if not down_found:
                no_change.append(trade)
                print(f"  ➖ No DOWN predictions during hold")
            else:
                if early_exit_price:
                    early_pnl_pct = ((early_exit_price - entry_price) / entry_price) * 100
                    improvement = early_pnl_pct - actual_pnl_pct
                    
                    analysis = {
                        'ticker': ticker,
                        'entry_date': entry_date,
                        'exit_date': exit_date,
                        'actual_pnl_pct': actual_pnl_pct,
                        'early_exit_date': early_exit_date,
                        'early_exit_pnl_pct': early_pnl_pct,
                        'improvement': improvement
                    }
                    
                    if improvement > 0.01:
                        improvements.append(analysis)
                        print(f"  ✅ WOULD IMPROVE: Exit on {early_exit_date}")
                        print(f"     Actual P&L: {actual_pnl_pct:.2f}%")
                        print(f"     Early Exit: {early_pnl_pct:.2f}%")
                        print(f"     Improvement: +{improvement:.2f}%")
                    elif improvement < -0.01:
                        made_worse.append(analysis)
                        print(f"  ❌ WOULD HURT: Exit on {early_exit_date}")
                        print(f"     Actual P&L: {actual_pnl_pct:.2f}%")
                        print(f"     Early Exit: {early_pnl_pct:.2f}%")
                        print(f"     Loss: {improvement:.2f}%")
                    else:
                        no_change.append(trade)
                        print(f"  ➖ NO CHANGE: Similar outcome")
                else:
                    no_predictions.append(trade)
                    print(f"  ⚠️  DOWN signal but no price data for {early_exit_date}")
            
            print()
        
        # Summary
        print(f"\n{'='*80}")
        print("SUMMARY")
        print(f"{'='*80}\n")
        
        total_with_data = len(improvements) + len(made_worse) + len(no_change)
        
        print(f"Total trades analyzed: {len(trades)}")
        print(f"Trades with complete data: {total_with_data}")
        print()
        print(f"✅ Early exit would IMPROVE: {len(improvements)} trades ({len(improvements)/len(trades)*100:.1f}%)")
        print(f"❌ Early exit would HURT: {len(made_worse)} trades ({len(made_worse)/len(trades)*100:.1f}%)")
        print(f"➖ No change (no DOWN signal): {len(no_change)} trades ({len(no_change)/len(trades)*100:.1f}%)")
        
        if improvements:
            total_improvement = sum(a['improvement'] for a in improvements)
            avg_improvement = total_improvement / len(improvements)
            best = max(improvements, key=lambda x: x['improvement'])
            print(f"\n📈 IMPROVEMENTS:")
            print(f"   Average gain per improved trade: {avg_improvement:.2f}%")
            print(f"   Total P&L improvement: {total_improvement:.2f}%")
            print(f"   Best improvement: {best['ticker']} on {best['entry_date']} (+{best['improvement']:.2f}%)")
        
        if made_worse:
            total_worse = sum(a['improvement'] for a in made_worse)
            avg_worse = total_worse / len(made_worse)
            worst = min(made_worse, key=lambda x: x['improvement'])
            print(f"\n📉 LOSSES:")
            print(f"   Average loss per worsened trade: {avg_worse:.2f}%")
            print(f"   Total P&L loss: {total_worse:.2f}%")
            print(f"   Worst loss: {worst['ticker']} on {worst['entry_date']} ({worst['improvement']:.2f}%)")
        
        # Net impact
        if improvements or made_worse:
            net_improvement = sum(a['improvement'] for a in improvements) + sum(a.get('improvement', 0) for a in made_worse)
            affected_trades = len(improvements) + len(made_worse)
            
            print(f"\n{'='*80}")
            print(f"NET IMPACT: {net_improvement:+.2f}% across {affected_trades} affected trades")
            print(f"Average per affected trade: {net_improvement/affected_trades:+.2f}%")
            print(f"{'='*80}\n")
            
            if net_improvement > 0:
                print("✅ Early exit strategy would have IMPROVED overall performance!")
                print(f"   The strategy correctly cut {len(improvements)} losing/underperforming positions")
                print(f"   But also exited {len(made_worse)} positions too early")
            elif net_improvement < 0:
                print("❌ Early exit strategy would have HURT overall performance.")
                print(f"   The strategy was too trigger-happy, exiting {len(made_worse)} positions prematurely")
            else:
                print("➖ Early exit strategy would have had neutral impact.")
    
    finally:
        cursor.close()
        conn.close()

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python analyze_early_exit_fast.py <backtest_id> <model_id>")
        sys.exit(1)
    
    backtest_id = int(sys.argv[1])
    model_id = int(sys.argv[2])
    
    analyze_backtest(backtest_id, model_id)
