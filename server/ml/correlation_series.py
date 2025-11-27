#!/usr/bin/env python3
"""
Correlation Series Analysis Engine
Iterates through dates, generates predictions for each ticker in a portfolio,
and stores daily UP/DOWN ratios with market index returns for correlation analysis.
"""
import sys
import os
import json
import psycopg2
from datetime import datetime, timedelta
from typing import List, Dict, Optional
import time
import traceback

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from fmp_client import FMPClient
from predict_api import predict_with_chart


def get_trading_days(from_date: str, to_date: str, fmp_client: FMPClient) -> List[str]:
    """Get list of trading days between two dates using SPY price data"""
    try:
        prices = fmp_client.getTickerHistoricalPrices("SPY", from_date, to_date)
        if prices:
            dates = [p['date'] for p in prices if from_date <= p['date'] <= to_date]
            return sorted(dates)
    except Exception as e:
        print(f"Error getting trading days: {e}", file=sys.stderr)
    
    dates = []
    current = datetime.strptime(from_date, "%Y-%m-%d")
    end = datetime.strptime(to_date, "%Y-%m-%d")
    while current <= end:
        if current.weekday() < 5:
            dates.append(current.strftime("%Y-%m-%d"))
        current += timedelta(days=1)
    return dates


def get_index_return(fmp_client: FMPClient, ticker: str, date: str, next_date: str) -> Optional[float]:
    """Get daily return for an index between date and next_date"""
    try:
        from_dt = datetime.strptime(date, "%Y-%m-%d") - timedelta(days=10)
        prices = fmp_client.getTickerHistoricalPrices(ticker, from_dt.strftime("%Y-%m-%d"), next_date)
        
        if not prices:
            return None
        
        prices_by_date = {p['date']: p for p in prices}
        
        today_price = prices_by_date.get(date)
        next_price = prices_by_date.get(next_date)
        
        if today_price and next_price:
            today_close = float(today_price['close'])
            next_close = float(next_price['close'])
            if today_close > 0:
                return ((next_close - today_close) / today_close) * 100
        
        return None
    except Exception as e:
        print(f"Error getting {ticker} return for {date}: {e}", file=sys.stderr)
        return None


def get_prediction_cached(ticker: str, as_of_date: str, model_id: int, lookback_days: int, 
                         db_url: str, model_path: Optional[str]) -> Optional[Dict]:
    """Get prediction from cache or generate new one"""
    try:
        conn = psycopg2.connect(db_url)
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT prediction, confidence, up_probability, down_probability
            FROM predictions
            WHERE ticker = %s AND as_of_date = %s AND model_id = %s
        """, (ticker, as_of_date, model_id))
        
        cached = cursor.fetchone()
        cursor.close()
        conn.close()
        
        if cached:
            return {
                'prediction': cached[0],
                'confidence': float(cached[1]) if cached[1] else 0.5,
                'up_probability': float(cached[2]) if cached[2] else 0.5,
                'down_probability': float(cached[3]) if cached[3] else 0.5,
                'cached': True
            }
        
        if model_path and os.path.exists(model_path):
            result = predict_with_chart(
                ticker=ticker,
                as_of_date=as_of_date,
                lookback_days=lookback_days,
                model_path=model_path
            )
            
            if result and result.get('success'):
                pred_data = result.get('prediction', {})
                save_prediction_to_cache(
                    ticker, as_of_date, model_id, pred_data, db_url
                )
                return {
                    'prediction': pred_data.get('prediction', 'Down'),
                    'confidence': float(pred_data.get('confidence', 0.5)),
                    'up_probability': float(pred_data.get('up_probability', 0.5)),
                    'down_probability': float(pred_data.get('down_probability', 0.5)),
                    'cached': False
                }
        
        return None
        
    except Exception as e:
        print(f"Error getting prediction for {ticker} on {as_of_date}: {e}", file=sys.stderr)
        return None


def save_prediction_to_cache(ticker: str, as_of_date: str, model_id: int, 
                            pred_data: Dict, db_url: str):
    """Save prediction to cache"""
    try:
        conn = psycopg2.connect(db_url)
        cursor = conn.cursor()
        
        cursor.execute("""
            INSERT INTO predictions (
                model_id, ticker, as_of_date, prediction, confidence, 
                up_probability, down_probability, processing_time_ms
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
        """, (
            model_id,
            ticker,
            as_of_date,
            pred_data.get('prediction', 'Down'),
            str(pred_data.get('confidence', 0.5)),
            str(pred_data.get('up_probability', 0.5)),
            str(pred_data.get('down_probability', 0.5)),
            pred_data.get('processing_time_ms', 0)
        ))
        
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Error saving prediction to cache: {e}", file=sys.stderr)


def save_day_stats(job_id: int, model_id: int, portfolio_id: int, date: str,
                   up_count: int, down_count: int, total_count: int,
                   avg_up_conf: Optional[float], avg_down_conf: Optional[float],
                   spy_return: Optional[float], ndx_return: Optional[float],
                   db_url: str):
    """Save daily prediction stats to database"""
    try:
        conn = psycopg2.connect(db_url)
        cursor = conn.cursor()
        
        up_ratio = (up_count / total_count) if total_count > 0 else 0.0
        
        cursor.execute("""
            INSERT INTO prediction_day_stats (
                job_id, model_id, portfolio_id, date,
                up_count, down_count, total_count, up_ratio,
                avg_up_confidence, avg_down_confidence,
                spy_return, ndx_return
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (job_id, date) 
            DO UPDATE SET
                up_count = EXCLUDED.up_count,
                down_count = EXCLUDED.down_count,
                total_count = EXCLUDED.total_count,
                up_ratio = EXCLUDED.up_ratio,
                avg_up_confidence = EXCLUDED.avg_up_confidence,
                avg_down_confidence = EXCLUDED.avg_down_confidence,
                spy_return = EXCLUDED.spy_return,
                ndx_return = EXCLUDED.ndx_return
        """, (
            job_id, model_id, portfolio_id, date,
            up_count, down_count, total_count, str(up_ratio),
            str(avg_up_conf) if avg_up_conf is not None else None,
            str(avg_down_conf) if avg_down_conf is not None else None,
            str(spy_return) if spy_return is not None else None,
            str(ndx_return) if ndx_return is not None else None
        ))
        
        conn.commit()
        cursor.close()
        conn.close()
        
        print(f"[Day Stats] Saved {date}: {up_count}/{total_count} UP ({up_ratio*100:.1f}%), SPY: {spy_return:.3f}%" if spy_return else f"[Day Stats] Saved {date}: {up_count}/{total_count} UP", file=sys.stderr)
        
    except Exception as e:
        print(f"Error saving day stats for {date}: {e}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)


def update_job_progress(job_id: int, progress: int, status: str, db_url: str, 
                        result: Optional[Dict] = None, error_message: Optional[str] = None):
    """Update job progress in database"""
    try:
        conn = psycopg2.connect(db_url)
        cursor = conn.cursor()
        
        if status == 'completed':
            cursor.execute("""
                UPDATE admin_jobs
                SET progress = %s, status = %s, completed_at = NOW(), result = %s
                WHERE id = %s
            """, (progress, status, json.dumps(result) if result else None, job_id))
        elif status == 'failed':
            cursor.execute("""
                UPDATE admin_jobs
                SET progress = %s, status = %s, completed_at = NOW(), error_message = %s
                WHERE id = %s
            """, (progress, status, error_message, job_id))
        else:
            cursor.execute("""
                UPDATE admin_jobs
                SET progress = %s, status = %s
                WHERE id = %s
            """, (progress, status, job_id))
        
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Error updating job progress: {e}", file=sys.stderr)


def get_model_path(model_id: int, db_url: str) -> Optional[str]:
    """Get model file path from database"""
    try:
        conn = psycopg2.connect(db_url)
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT filename FROM models WHERE id = %s AND status = 'ready'
        """, (model_id,))
        
        result = cursor.fetchone()
        cursor.close()
        conn.close()
        
        if result:
            return result[0]
        return None
    except Exception as e:
        print(f"Error getting model path: {e}", file=sys.stderr)
        return None


def get_portfolio_tickers(portfolio_id: int, db_url: str) -> List[str]:
    """Get tickers from portfolio"""
    try:
        conn = psycopg2.connect(db_url)
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT tickers FROM portfolios WHERE id = %s
        """, (portfolio_id,))
        
        result = cursor.fetchone()
        cursor.close()
        conn.close()
        
        if result and result[0]:
            return result[0]
        return []
    except Exception as e:
        print(f"Error getting portfolio tickers: {e}", file=sys.stderr)
        return []


def run_correlation_series(args: Dict) -> Dict:
    """Main entry point for correlation series analysis"""
    job_id = args['job_id']
    model_id = args['model_id']
    portfolio_id = args['portfolio_id']
    from_date = args['from_date']
    to_date = args['to_date']
    lookback_days = args['lookback_days']
    db_url = os.environ.get('DATABASE_URL', '')
    
    print(f"\n{'='*60}", file=sys.stderr)
    print(f"CORRELATION SERIES ANALYSIS", file=sys.stderr)
    print(f"Job ID: {job_id}", file=sys.stderr)
    print(f"Model ID: {model_id}", file=sys.stderr)
    print(f"Portfolio ID: {portfolio_id}", file=sys.stderr)
    print(f"Date Range: {from_date} to {to_date}", file=sys.stderr)
    print(f"Lookback Days: {lookback_days}", file=sys.stderr)
    print(f"{'='*60}\n", file=sys.stderr)
    
    try:
        update_job_progress(job_id, 0, 'running', db_url)
        
        model_path = get_model_path(model_id, db_url)
        print(f"Model path: {model_path}", file=sys.stderr)
        
        tickers = get_portfolio_tickers(portfolio_id, db_url)
        if not tickers:
            raise Exception(f"No tickers found for portfolio {portfolio_id}")
        print(f"Tickers ({len(tickers)}): {', '.join(tickers[:10])}{'...' if len(tickers) > 10 else ''}", file=sys.stderr)
        
        fmp_client = FMPClient()
        trading_days = get_trading_days(from_date, to_date, fmp_client)
        if not trading_days:
            raise Exception("No trading days found in date range")
        print(f"Trading days: {len(trading_days)}", file=sys.stderr)
        
        total_predictions = len(trading_days) * len(tickers)
        predictions_made = 0
        cache_hits = 0
        cache_misses = 0
        
        for day_idx, date in enumerate(trading_days):
            print(f"\n[Day {day_idx + 1}/{len(trading_days)}] Processing {date}", file=sys.stderr)
            
            up_count = 0
            down_count = 0
            up_confidences = []
            down_confidences = []
            
            for ticker in tickers:
                pred = get_prediction_cached(
                    ticker=ticker,
                    as_of_date=date,
                    model_id=model_id,
                    lookback_days=lookback_days,
                    db_url=db_url,
                    model_path=model_path
                )
                
                if pred:
                    predictions_made += 1
                    if pred.get('cached'):
                        cache_hits += 1
                    else:
                        cache_misses += 1
                    
                    if pred['prediction'].lower() == 'up':
                        up_count += 1
                        up_confidences.append(pred['confidence'])
                    else:
                        down_count += 1
                        down_confidences.append(pred['confidence'])
            
            total_count = up_count + down_count
            avg_up_conf = sum(up_confidences) / len(up_confidences) if up_confidences else None
            avg_down_conf = sum(down_confidences) / len(down_confidences) if down_confidences else None
            
            next_date_idx = day_idx + 1
            next_date = trading_days[next_date_idx] if next_date_idx < len(trading_days) else None
            
            spy_return = None
            ndx_return = None
            
            if next_date:
                spy_return = get_index_return(fmp_client, "SPY", date, next_date)
                ndx_return = get_index_return(fmp_client, "QQQ", date, next_date)
            
            save_day_stats(
                job_id=job_id,
                model_id=model_id,
                portfolio_id=portfolio_id,
                date=date,
                up_count=up_count,
                down_count=down_count,
                total_count=total_count,
                avg_up_conf=avg_up_conf,
                avg_down_conf=avg_down_conf,
                spy_return=spy_return,
                ndx_return=ndx_return,
                db_url=db_url
            )
            
            progress = int(((day_idx + 1) / len(trading_days)) * 100)
            update_job_progress(job_id, progress, 'running', db_url)
        
        result = {
            'success': True,
            'total_days': len(trading_days),
            'total_predictions': predictions_made,
            'cache_hits': cache_hits,
            'cache_misses': cache_misses,
            'ticker_count': len(tickers)
        }
        
        update_job_progress(job_id, 100, 'completed', db_url, result=result)
        
        print(f"\n{'='*60}", file=sys.stderr)
        print(f"CORRELATION SERIES COMPLETE", file=sys.stderr)
        print(f"Days Processed: {len(trading_days)}", file=sys.stderr)
        print(f"Total Predictions: {predictions_made}", file=sys.stderr)
        print(f"Cache Hits: {cache_hits}", file=sys.stderr)
        print(f"Cache Misses: {cache_misses}", file=sys.stderr)
        print(f"{'='*60}\n", file=sys.stderr)
        
        return result
        
    except Exception as e:
        error_msg = f"Correlation series failed: {str(e)}"
        traceback.print_exc(file=sys.stderr)
        update_job_progress(job_id, 0, 'failed', db_url, error_message=error_msg)
        return {
            'success': False,
            'error': error_msg
        }


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(json.dumps({
            'success': False,
            'error': "Usage: python3 server/ml/correlation_series.py '<args_json>'"
        }))
        sys.exit(1)
    
    try:
        args = json.loads(sys.argv[1])
        result = run_correlation_series(args)
        print(json.dumps(result))
        sys.exit(0 if result.get('success') else 1)
    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        print(json.dumps({
            'success': False,
            'error': str(e)
        }))
        sys.exit(1)
