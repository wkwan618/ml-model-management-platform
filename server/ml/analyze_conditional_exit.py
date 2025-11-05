#!/usr/bin/env python3
"""
Analyze conditional early exit strategy:
- Only exit early if position is losing more than 3%
- AND DOWN prediction confidence > 57%
"""

import sys
import os
import psycopg2
from typing import List, Dict
from collections import defaultdict

def analyze_backtest(backtest_id: int, model_id: int, loss_threshold_pct: float = -3.0, min_confidence: float = 0.57):
    """Analyze conditional early exit strategy"""
    db_url = os.environ.get('DATABASE_URL')
    if not db_url:
        raise ValueError("DATABASE_URL not found")
    
    conn = psycopg2.connect(db_url)
    cursor = conn.cursor()
    
    try:
        # Get all trades
        cursor.execute("""
            SELECT 
                ticker, entry_date, exit_date, entry_price, exit_price, pnl_pct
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
                'pnl_pct': float(row[5])
            }
            trades.append(trade)
            all_tickers.add(row[0])
            all_dates.add(row[1])
            all_dates.add(row[2])
        
        print(f"\n{'='*100}")
        print(f"CONDITIONAL EARLY EXIT ANALYSIS - Backtest #{backtest_id}")
        print(f"{'='*100}")
        print(f"Exit Rule: Position losing >{loss_threshold_pct}% AND DOWN confidence >{min_confidence}")
        print(f"{'='*100}\n")
        print(f"Total trades: {len(trades)}\n")
        
        # Pre-load predictions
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
        
        predictions_by_ticker = defaultdict(dict)
        for row in cursor.fetchall():
            ticker, date, pred, conf = row[0], row[1], row[2], float(row[3])
            predictions_by_ticker[ticker][date] = (pred, conf)
        
        print(f"Loaded {sum(len(v) for v in predictions_by_ticker.values())} predictions")
        
        # Pre-load prices
        print("Loading prices...", flush=True)
        cursor.execute("""
            SELECT ticker, date, close
            FROM price_cache
            WHERE ticker = ANY(%s)
              AND date >= %s
              AND date <= %s
        """, (list(all_tickers), min_date, max_date))
        
        prices_by_ticker = defaultdict(dict)
        for row in cursor.fetchall():
            ticker, date, close_price = row[0], row[1], float(row[2])
            prices_by_ticker[ticker][date] = close_price
        
        print(f"Loaded {sum(len(v) for v in prices_by_ticker.values())} price points\n")
        
        # Analyze each trade
        improvements = []
        made_worse = []
        no_change = []
        conditions_not_met = []
        
        for i, trade in enumerate(trades, 1):
            ticker = trade['ticker']
            entry_date = trade['entry_date']
            exit_date = trade['exit_date']
            entry_price = trade['entry_price']
            actual_pnl_pct = trade['pnl_pct']
            
            print(f"Analyzing {i}/{len(trades)}: {ticker} ({entry_date} → {exit_date}), Actual P&L: {actual_pnl_pct:+.2f}%")
            
            ticker_preds = predictions_by_ticker[ticker]
            
            # Check each day during holding period for conditional exit
            early_exit_triggered = False
            early_exit_date = None
            early_exit_price = None
            trigger_details = None
            
            for pred_date in sorted(ticker_preds.keys()):
                if pred_date > entry_date and pred_date <= exit_date:
                    pred, conf = ticker_preds[pred_date]
                    
                    # Get current price on prediction date
                    current_price = prices_by_ticker[ticker].get(pred_date)
                    
                    if current_price and pred.lower() == 'down':
                        # Calculate current P&L
                        current_pnl_pct = ((current_price - entry_price) / entry_price) * 100
                        
                        # Check if BOTH conditions are met
                        if current_pnl_pct < loss_threshold_pct and conf > min_confidence:
                            early_exit_triggered = True
                            early_exit_date = pred_date
                            early_exit_price = current_price
                            trigger_details = {
                                'date': pred_date,
                                'price': current_price,
                                'pnl_at_signal': current_pnl_pct,
                                'confidence': conf
                            }
                            break
            
            if early_exit_triggered:
                early_pnl_pct = ((early_exit_price - entry_price) / entry_price) * 100
                improvement = early_pnl_pct - actual_pnl_pct
                
                analysis = {
                    'ticker': ticker,
                    'entry_date': entry_date,
                    'exit_date': exit_date,
                    'actual_pnl_pct': actual_pnl_pct,
                    'early_exit_date': early_exit_date,
                    'early_exit_pnl_pct': early_pnl_pct,
                    'improvement': improvement,
                    'trigger': trigger_details
                }
                
                if improvement > 0.01:
                    improvements.append(analysis)
                    print(f"  ✅ WOULD IMPROVE: Exit on {early_exit_date}")
                    print(f"     Loss at signal: {trigger_details['pnl_at_signal']:.2f}% (conf: {trigger_details['confidence']:.3f})")
                    print(f"     Early exit P&L: {early_pnl_pct:.2f}%")
                    print(f"     Actual P&L: {actual_pnl_pct:.2f}%")
                    print(f"     Improvement: +{improvement:.2f}%")
                elif improvement < -0.01:
                    made_worse.append(analysis)
                    print(f"  ❌ WOULD HURT: Exit on {early_exit_date}")
                    print(f"     Loss at signal: {trigger_details['pnl_at_signal']:.2f}% (conf: {trigger_details['confidence']:.3f})")
                    print(f"     Early exit P&L: {early_pnl_pct:.2f}%")
                    print(f"     Actual P&L: {actual_pnl_pct:.2f}%")
                    print(f"     Loss: {improvement:.2f}%")
                else:
                    no_change.append(analysis)
                    print(f"  ➖ NEUTRAL: Similar outcome")
            else:
                conditions_not_met.append(trade)
                print(f"  ⏭️  No early exit (conditions not met)")
            
            print()
        
        # Summary
        print(f"\n{'='*100}")
        print("SUMMARY")
        print(f"{'='*100}\n")
        
        print(f"Total trades analyzed: {len(trades)}")
        print(f"Conditions met (early exit triggered): {len(improvements) + len(made_worse) + len(no_change)}")
        print(f"Conditions NOT met (hold to scheduled exit): {len(conditions_not_met)}")
        print()
        print(f"✅ Early exit would IMPROVE: {len(improvements)} trades ({len(improvements)/len(trades)*100:.1f}%)")
        print(f"❌ Early exit would HURT: {len(made_worse)} trades ({len(made_worse)/len(trades)*100:.1f}%)")
        print(f"➖ Neutral (minimal change): {len(no_change)} trades ({len(no_change)/len(trades)*100:.1f}%)")
        print(f"⏭️  Hold (no exit signal): {len(conditions_not_met)} trades ({len(conditions_not_met)/len(trades)*100:.1f}%)")
        
        if improvements:
            total_improvement = sum(a['improvement'] for a in improvements)
            avg_improvement = total_improvement / len(improvements)
            best = max(improvements, key=lambda x: x['improvement'])
            print(f"\n📈 IMPROVEMENTS:")
            print(f"   Trades improved: {len(improvements)}")
            print(f"   Average gain per improved trade: {avg_improvement:.2f}%")
            print(f"   Total P&L improvement: {total_improvement:.2f}%")
            print(f"   Best save: {best['ticker']} on {best['entry_date']} (+{best['improvement']:.2f}%)")
        
        if made_worse:
            total_worse = sum(a['improvement'] for a in made_worse)
            avg_worse = total_worse / len(made_worse)
            worst = min(made_worse, key=lambda x: x['improvement'])
            print(f"\n📉 WORSENED:")
            print(f"   Trades worsened: {len(made_worse)}")
            print(f"   Average loss per worsened trade: {avg_worse:.2f}%")
            print(f"   Total P&L loss: {total_worse:.2f}%")
            print(f"   Worst case: {worst['ticker']} on {worst['entry_date']} ({worst['improvement']:.2f}%)")
        
        # Net impact
        affected_trades = len(improvements) + len(made_worse)
        if affected_trades > 0:
            net_improvement = sum(a['improvement'] for a in improvements) + sum(a.get('improvement', 0) for a in made_worse)
            
            print(f"\n{'='*100}")
            print(f"NET IMPACT FROM CONDITIONAL EXITS")
            print(f"{'='*100}")
            print(f"Trades affected: {affected_trades} out of {len(trades)} ({affected_trades/len(trades)*100:.1f}%)")
            print(f"Net P&L change: {net_improvement:+.2f}%")
            print(f"Average per affected trade: {net_improvement/affected_trades:+.2f}%")
            print(f"{'='*100}\n")
            
            if net_improvement > 0:
                print(f"✅ CONDITIONAL early exit strategy would IMPROVE performance by {net_improvement:+.2f}%!")
                print(f"   This is a significant improvement over unconditional exits (-25.11%)")
            elif net_improvement < 0:
                print(f"❌ CONDITIONAL early exit strategy would still hurt performance by {net_improvement:.2f}%")
            else:
                print(f"➖ CONDITIONAL early exit strategy would have neutral impact")
        else:
            print(f"\n⚠️  No trades met the exit conditions!")
            print(f"   Try adjusting thresholds (loss: {loss_threshold_pct}%, confidence: {min_confidence})")
    
    finally:
        cursor.close()
        conn.close()

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python analyze_conditional_exit.py <backtest_id> <model_id> [loss_threshold] [min_confidence]")
        print("Example: python analyze_conditional_exit.py 69 42 -3.0 0.57")
        sys.exit(1)
    
    backtest_id = int(sys.argv[1])
    model_id = int(sys.argv[2])
    loss_threshold = float(sys.argv[3]) if len(sys.argv) > 3 else -3.0
    min_conf = float(sys.argv[4]) if len(sys.argv) > 4 else 0.57
    
    analyze_backtest(backtest_id, model_id, loss_threshold, min_conf)
