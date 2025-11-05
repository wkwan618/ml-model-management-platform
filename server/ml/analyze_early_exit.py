#!/usr/bin/env python3
"""
Analyze whether early exit strategy would improve backtest results.
For each trade, check if there were DOWN predictions during the holding period
and calculate if early exit would have improved P&L.
"""

import sys
import os
import psycopg2
from datetime import datetime, timedelta
from typing import List, Dict, Optional
import json

def get_db_connection():
    """Get database connection"""
    db_url = os.environ.get('DATABASE_URL')
    if not db_url:
        raise ValueError("DATABASE_URL not found")
    return psycopg2.connect(db_url)

def get_backtest_trades(backtest_id: int) -> List[Dict]:
    """Get all trades for a backtest"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT 
                ticker, entry_date, exit_date, entry_price, exit_price,
                pnl_pct, confidence, prediction, shares, pnl
            FROM backtest_trades
            WHERE backtest_id = %s
            ORDER BY entry_date, ticker
        """, (backtest_id,))
        
        trades = []
        for row in cursor.fetchall():
            trades.append({
                'ticker': row[0],
                'entry_date': row[1],
                'exit_date': row[2],
                'entry_price': float(row[3]),
                'exit_price': float(row[4]),
                'pnl_pct': float(row[5]),
                'confidence': float(row[6]),
                'entry_prediction': row[7],
                'shares': float(row[8]),
                'pnl': float(row[9])
            })
        
        cursor.close()
        return trades
    finally:
        conn.close()

def get_predictions_during_period(ticker: str, start_date: str, end_date: str, model_id: int) -> List[Dict]:
    """Get all predictions for a ticker between two dates"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT as_of_date, prediction, confidence
            FROM predictions
            WHERE ticker = %s 
              AND model_id = %s
              AND as_of_date > %s 
              AND as_of_date <= %s
            ORDER BY as_of_date
        """, (ticker, model_id, start_date, end_date))
        
        predictions = []
        for row in cursor.fetchall():
            predictions.append({
                'date': row[0],
                'prediction': row[1],
                'confidence': float(row[2])
            })
        
        cursor.close()
        return predictions
    finally:
        conn.close()

def get_price_on_date(ticker: str, date_str: str) -> Optional[float]:
    """Get closing price for a ticker on a specific date"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT close
            FROM price_cache
            WHERE ticker = %s AND date = %s
        """, (ticker, date_str))
        
        result = cursor.fetchone()
        cursor.close()
        
        if result:
            return float(result[0])
        return None
    finally:
        conn.close()

def analyze_early_exit_opportunity(trade: Dict, model_id: int) -> Dict:
    """
    Analyze if early exit would have been beneficial for this trade.
    Returns analysis including:
    - Whether DOWN prediction occurred during holding period
    - When it occurred
    - What the P&L would have been if exited early
    """
    ticker = trade['ticker']
    entry_date = trade['entry_date']
    exit_date = trade['exit_date']
    entry_price = trade['entry_price']
    actual_pnl_pct = trade['pnl_pct']
    
    # Get predictions during holding period (excluding entry date)
    predictions = get_predictions_during_period(ticker, entry_date, exit_date, model_id)
    
    analysis = {
        'ticker': ticker,
        'entry_date': entry_date,
        'scheduled_exit_date': exit_date,
        'actual_pnl_pct': actual_pnl_pct,
        'predictions_during_hold': len(predictions),
        'down_prediction_found': False,
        'early_exit_date': None,
        'early_exit_price': None,
        'early_exit_pnl_pct': None,
        'improvement': None,
        'predictions': predictions
    }
    
    # Look for first DOWN prediction
    for pred in predictions:
        if pred['prediction'].lower() == 'down':
            analysis['down_prediction_found'] = True
            analysis['early_exit_date'] = pred['date']
            
            # Get price on that date
            early_exit_price = get_price_on_date(ticker, pred['date'])
            
            if early_exit_price:
                analysis['early_exit_price'] = early_exit_price
                # Calculate P&L if exited early
                early_pnl_pct = ((early_exit_price - entry_price) / entry_price) * 100
                analysis['early_exit_pnl_pct'] = early_pnl_pct
                analysis['improvement'] = early_pnl_pct - actual_pnl_pct
            
            break  # Only need first DOWN prediction
    
    return analysis

def main():
    if len(sys.argv) < 3:
        print("Usage: python analyze_early_exit.py <backtest_id> <model_id>")
        sys.exit(1)
    
    backtest_id = int(sys.argv[1])
    model_id = int(sys.argv[2])
    
    print(f"\n{'='*80}")
    print(f"EARLY EXIT ANALYSIS - Backtest #{backtest_id}")
    print(f"{'='*80}\n")
    
    # Get all trades
    trades = get_backtest_trades(backtest_id)
    print(f"Total trades: {len(trades)}\n")
    
    # Analyze each trade
    improvements = []
    no_change = []
    made_worse = []
    no_predictions = []
    
    for i, trade in enumerate(trades, 1):
        print(f"Analyzing trade {i}/{len(trades)}: {trade['ticker']} ({trade['entry_date']} → {trade['exit_date']})")
        
        analysis = analyze_early_exit_opportunity(trade, model_id)
        
        if analysis['predictions_during_hold'] == 0:
            no_predictions.append(analysis)
            print(f"  ⚠️  No predictions found during holding period")
        elif analysis['down_prediction_found']:
            if analysis['improvement'] is not None:
                if analysis['improvement'] > 0:
                    improvements.append(analysis)
                    print(f"  ✅ WOULD IMPROVE: Exit on {analysis['early_exit_date']}")
                    print(f"     Actual P&L: {analysis['actual_pnl_pct']:.2f}%")
                    print(f"     Early Exit: {analysis['early_exit_pnl_pct']:.2f}%")
                    print(f"     Improvement: +{analysis['improvement']:.2f}%")
                elif analysis['improvement'] < -0.01:  # Small threshold for rounding
                    made_worse.append(analysis)
                    print(f"  ❌ WOULD HURT: Exit on {analysis['early_exit_date']}")
                    print(f"     Actual P&L: {analysis['actual_pnl_pct']:.2f}%")
                    print(f"     Early Exit: {analysis['early_exit_pnl_pct']:.2f}%")
                    print(f"     Loss: {analysis['improvement']:.2f}%")
                else:
                    no_change.append(analysis)
                    print(f"  ➖ NO CHANGE: Similar outcome")
        else:
            no_change.append(analysis)
            print(f"  ➖ No DOWN predictions during hold")
        
        print()
    
    # Summary
    print(f"\n{'='*80}")
    print("SUMMARY")
    print(f"{'='*80}\n")
    
    total_with_data = len(improvements) + len(made_worse) + len(no_change)
    
    print(f"Total trades analyzed: {len(trades)}")
    print(f"Trades with prediction data: {total_with_data}")
    print(f"Trades without predictions: {len(no_predictions)}")
    print()
    print(f"Early exit would IMPROVE: {len(improvements)} trades ({len(improvements)/len(trades)*100:.1f}%)")
    print(f"Early exit would HURT: {len(made_worse)} trades ({len(made_worse)/len(trades)*100:.1f}%)")
    print(f"No change (no DOWN signal): {len(no_change)} trades ({len(no_change)/len(trades)*100:.1f}%)")
    
    if improvements:
        total_improvement = sum(a['improvement'] for a in improvements)
        avg_improvement = total_improvement / len(improvements)
        print(f"\nAverage improvement per improved trade: {avg_improvement:.2f}%")
        print(f"Total P&L improvement: {total_improvement:.2f}%")
    
    if made_worse:
        total_worse = sum(a['improvement'] for a in made_worse)
        avg_worse = total_worse / len(made_worse)
        print(f"\nAverage loss per worsened trade: {avg_worse:.2f}%")
        print(f"Total P&L loss from early exits: {total_worse:.2f}%")
    
    # Net impact
    if improvements or made_worse:
        net_improvement = sum(a['improvement'] for a in improvements) + sum(a.get('improvement', 0) for a in made_worse)
        print(f"\n{'='*80}")
        print(f"NET IMPACT: {net_improvement:+.2f}% across {len(improvements) + len(made_worse)} affected trades")
        print(f"{'='*80}\n")
        
        if net_improvement > 0:
            print("✅ Early exit strategy would have IMPROVED overall performance!")
        elif net_improvement < 0:
            print("❌ Early exit strategy would have HURT overall performance.")
        else:
            print("➖ Early exit strategy would have had neutral impact.")

if __name__ == "__main__":
    main()
