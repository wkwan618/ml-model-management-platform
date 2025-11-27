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
from typing import List, Dict, Optional, Tuple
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
            dates = [p.date for p in prices if from_date <= p.date <= to_date]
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
        
        prices_by_date = {p.date: p for p in prices}
        
        today_price = prices_by_date.get(date)
        next_price = prices_by_date.get(next_date)
        
        if today_price and next_price:
            today_close = float(today_price.close)
            next_close = float(next_price.close)
            if today_close > 0:
                return ((next_close - today_close) / today_close) * 100
        
        return None
    except Exception as e:
        print(f"Error getting {ticker} return for {date}: {e}", file=sys.stderr)
        return None


def batch_get_predictions(model_id: int, tickers: List[str], from_date: str, to_date: str, 
                          db_url: str) -> Tuple[Dict[str, Dict[str, Dict]], List[Tuple[str, str]]]:
    """Batch fetch all predictions from cache for given model, tickers, and date range.
    Returns: 
        - predictions: {date: {ticker: prediction_dict}}
        - missing: List of (ticker, date) pairs not in cache
    """
    predictions = {}
    missing = []
    
    try:
        conn = psycopg2.connect(db_url)
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT ticker, as_of_date, prediction, confidence, up_probability, down_probability
            FROM predictions
            WHERE model_id = %s 
              AND ticker = ANY(%s)
              AND as_of_date >= %s 
              AND as_of_date <= %s
        """, (model_id, tickers, from_date, to_date))
        
        rows = cursor.fetchall()
        cursor.close()
        conn.close()
        
        cached_set = set()
        for row in rows:
            ticker, as_of_date, prediction, confidence, up_prob, down_prob = row
            date_str = as_of_date.strftime('%Y-%m-%d') if hasattr(as_of_date, 'strftime') else str(as_of_date)
            
            if date_str not in predictions:
                predictions[date_str] = {}
            
            predictions[date_str][ticker] = {
                'prediction': prediction,
                'confidence': float(confidence) if confidence else 0.5,
                'up_probability': float(up_prob) if up_prob else 0.5,
                'down_probability': float(down_prob) if down_prob else 0.5,
            }
            cached_set.add((ticker, date_str))
        
        print(f"[Cache] Loaded {len(rows)} predictions from database", file=sys.stderr)
        return predictions, missing
        
    except Exception as e:
        print(f"Error batch fetching predictions: {e}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        return {}, []


def batch_check_chart_cache(missing_pairs: List[Tuple[str, str]], lookback_days: int, 
                            db_url: str) -> Dict[Tuple[str, str], str]:
    """Batch check chart cache for multiple ticker/date pairs.
    Returns: {(ticker, date): chart_path}
    """
    if not db_url or not missing_pairs:
        return {}
    
    cached_charts = {}
    try:
        conn = psycopg2.connect(db_url)
        cursor = conn.cursor()
        
        values = [(ticker, date, lookback_days) for ticker, date in missing_pairs]
        
        cursor.execute("""
            SELECT ticker, as_of_date, image_path
            FROM chart_cache
            WHERE (ticker, as_of_date, lookback_days) IN %s
        """, (tuple(values),))
        
        results = cursor.fetchall()
        cursor.close()
        conn.close()
        
        for ticker, as_of_date, image_path in results:
            date_str = as_of_date.strftime('%Y-%m-%d') if hasattr(as_of_date, 'strftime') else str(as_of_date)
            cached_charts[(ticker, date_str)] = image_path
        
        if results:
            print(f"[Chart Cache] Found {len(results)}/{len(missing_pairs)} cached charts", file=sys.stderr)
        
        return cached_charts
        
    except Exception as e:
        print(f"Error checking chart cache: {e}", file=sys.stderr)
        return {}


def generate_missing_predictions(missing: List[Tuple[str, str]], model_id: int, model_path: str,
                                 lookback_days: int, db_url: str, 
                                 progress_callback=None) -> Dict[str, Dict[str, Dict]]:
    """Generate predictions for cache misses using actual ML model.
    Uses chart cache when available to speed up generation.
    Returns: {date: {ticker: prediction_dict}}
    """
    from predict_api import predict_with_chart
    
    predictions = {}
    total = len(missing)
    
    cached_charts = batch_check_chart_cache(missing, lookback_days, db_url)
    chart_hits = len(cached_charts)
    print(f"[Generate] Using {chart_hits} cached charts, generating {total - chart_hits} fresh charts", file=sys.stderr)
    
    for idx, (ticker, date) in enumerate(missing):
        try:
            chart_path = cached_charts.get((ticker, date))
            
            result = predict_with_chart(
                ticker=ticker,
                as_of_date=date,
                lookback_days=lookback_days,
                model_file_path=model_path,
                chart_path=chart_path,
                db_url=db_url
            )
            
            if result and result.get('success'):
                pred_data = result.get('prediction', {})
                
                if date not in predictions:
                    predictions[date] = {}
                
                predictions[date][ticker] = {
                    'prediction': pred_data.get('prediction', 'Down'),
                    'confidence': float(pred_data.get('confidence', 0.5)),
                    'up_probability': float(pred_data.get('up_probability', 0.5)),
                    'down_probability': float(pred_data.get('down_probability', 0.5)),
                }
                
                save_prediction_to_cache(ticker, date, model_id, pred_data, db_url)
                
                if (idx + 1) % 10 == 0:
                    print(f"[Generate] {idx + 1}/{total} predictions generated", file=sys.stderr)
                    
        except Exception as e:
            print(f"[Generate] Failed for {ticker} on {date}: {e}", file=sys.stderr)
            
        if progress_callback and (idx + 1) % 5 == 0:
            progress_callback(idx + 1, total)
    
    print(f"[Generate] Completed {len([p for d in predictions.values() for p in d])} new predictions", file=sys.stderr)
    return predictions


def batch_get_market_returns(fmp_client: FMPClient, from_date: str, to_date: str, 
                             trading_days: List[str], week_shift: int = 5) -> Dict[str, Dict[str, float]]:
    """Pre-fetch all market returns for SPY and QQQ.
    Compares each date to the date `week_shift` trading days later (default 5 = 1 week).
    Returns: {date: {'spy': return_pct, 'ndx': return_pct}}
    """
    returns = {}
    
    extended_to = datetime.strptime(to_date, "%Y-%m-%d") + timedelta(days=20)
    extended_to_str = extended_to.strftime("%Y-%m-%d")
    
    try:
        spy_prices = fmp_client.getTickerHistoricalPrices("SPY", from_date, extended_to_str)
        qqq_prices = fmp_client.getTickerHistoricalPrices("QQQ", from_date, extended_to_str)
        
        spy_by_date = {p.date: p.close for p in (spy_prices or [])}
        qqq_by_date = {p.date: p.close for p in (qqq_prices or [])}
        
        all_market_dates = sorted(set(spy_by_date.keys()) | set(qqq_by_date.keys()))
        
        for i, date in enumerate(trading_days):
            future_idx = i + week_shift
            
            if future_idx < len(trading_days):
                future_date = trading_days[future_idx]
            else:
                date_idx = all_market_dates.index(date) if date in all_market_dates else -1
                if date_idx >= 0 and date_idx + week_shift < len(all_market_dates):
                    future_date = all_market_dates[date_idx + week_shift]
                else:
                    future_date = None
            
            spy_return = None
            ndx_return = None
            
            if future_date:
                if date in spy_by_date and future_date in spy_by_date:
                    spy_return = ((spy_by_date[future_date] - spy_by_date[date]) / spy_by_date[date]) * 100
                if date in qqq_by_date and future_date in qqq_by_date:
                    ndx_return = ((qqq_by_date[future_date] - qqq_by_date[date]) / qqq_by_date[date]) * 100
            
            returns[date] = {'spy': spy_return, 'ndx': ndx_return}
        
        valid_spy = sum(1 for d in returns.values() if d['spy'] is not None)
        valid_ndx = sum(1 for d in returns.values() if d['ndx'] is not None)
        print(f"[Market] Loaded {valid_spy} SPY returns, {valid_ndx} NDX returns (1-week shifted)", file=sys.stderr)
        
        return returns
        
    except Exception as e:
        print(f"Error batch fetching market returns: {e}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        return {}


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
    lookback_days = args.get('lookback_days', 60)
    db_url = os.environ.get('DATABASE_URL', '')
    
    print(f"\n{'='*60}", file=sys.stderr)
    print(f"CORRELATION SERIES ANALYSIS", file=sys.stderr)
    print(f"Job ID: {job_id}", file=sys.stderr)
    print(f"Model ID: {model_id}", file=sys.stderr)
    print(f"Portfolio ID: {portfolio_id}", file=sys.stderr)
    print(f"Date Range: {from_date} to {to_date}", file=sys.stderr)
    print(f"Return Shift: 5 trading days (1 week)", file=sys.stderr)
    print(f"{'='*60}\n", file=sys.stderr)
    
    try:
        update_job_progress(job_id, 0, 'running', db_url)
        
        model_path = get_model_path(model_id, db_url)
        if not model_path:
            raise Exception(f"Model {model_id} not found")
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
        
        update_job_progress(job_id, 5, 'running', db_url)
        
        print(f"\n[Step 1/4] Batch fetching predictions from cache...", file=sys.stderr)
        predictions_cache, _ = batch_get_predictions(model_id, tickers, from_date, to_date, db_url)
        
        cached_count = sum(len(preds) for preds in predictions_cache.values())
        expected_count = len(trading_days) * len(tickers)
        missing_pairs = []
        for date in trading_days:
            day_preds = predictions_cache.get(date, {})
            for ticker in tickers:
                if ticker not in day_preds:
                    missing_pairs.append((ticker, date))
        
        print(f"[Cache] Found {cached_count}/{expected_count} predictions, {len(missing_pairs)} missing", file=sys.stderr)
        
        update_job_progress(job_id, 10, 'running', db_url)
        
        if missing_pairs:
            print(f"\n[Step 2/4] Generating {len(missing_pairs)} missing predictions...", file=sys.stderr)
            
            def progress_cb(done, total):
                pct = 10 + int((done / total) * 40)
                update_job_progress(job_id, pct, 'running', db_url)
            
            new_predictions = generate_missing_predictions(
                missing_pairs, model_id, model_path, lookback_days, db_url, progress_cb
            )
            
            for date, preds in new_predictions.items():
                if date not in predictions_cache:
                    predictions_cache[date] = {}
                predictions_cache[date].update(preds)
        else:
            print(f"\n[Step 2/4] No missing predictions (all cached)", file=sys.stderr)
        
        update_job_progress(job_id, 50, 'running', db_url)
        
        print(f"\n[Step 3/4] Batch fetching market returns (1-week shifted)...", file=sys.stderr)
        market_returns = batch_get_market_returns(fmp_client, from_date, to_date, trading_days, week_shift=5)
        
        update_job_progress(job_id, 55, 'running', db_url)
        
        print(f"\n[Step 4/4] Processing daily statistics...", file=sys.stderr)
        total_predictions = 0
        days_with_data = 0
        
        for day_idx, date in enumerate(trading_days):
            day_predictions = predictions_cache.get(date, {})
            
            up_count = 0
            down_count = 0
            up_confidences = []
            down_confidences = []
            
            for ticker in tickers:
                pred = day_predictions.get(ticker)
                if pred:
                    total_predictions += 1
                    if pred['prediction'].lower() == 'up':
                        up_count += 1
                        up_confidences.append(pred['confidence'])
                    else:
                        down_count += 1
                        down_confidences.append(pred['confidence'])
            
            total_count = up_count + down_count
            avg_up_conf = sum(up_confidences) / len(up_confidences) if up_confidences else None
            avg_down_conf = sum(down_confidences) / len(down_confidences) if down_confidences else None
            
            market_data = market_returns.get(date, {})
            spy_return = market_data.get('spy')
            ndx_return = market_data.get('ndx')
            
            if total_count > 0:
                days_with_data += 1
            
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
            
            progress = 55 + int(((day_idx + 1) / len(trading_days)) * 45)
            if day_idx % 10 == 0:
                update_job_progress(job_id, progress, 'running', db_url)
        
        generated_count = len(missing_pairs) if missing_pairs else 0
        result = {
            'success': True,
            'total_days': len(trading_days),
            'days_with_predictions': days_with_data,
            'total_predictions': total_predictions,
            'cache_hits': cached_count,
            'cache_misses': generated_count,
            'ticker_count': len(tickers),
            'return_shift_days': 5
        }
        
        update_job_progress(job_id, 100, 'completed', db_url, result=result)
        
        print(f"\n{'='*60}", file=sys.stderr)
        print(f"CORRELATION SERIES COMPLETE", file=sys.stderr)
        print(f"Days Processed: {len(trading_days)}", file=sys.stderr)
        print(f"Days with Predictions: {days_with_data}", file=sys.stderr)
        print(f"Total Predictions: {total_predictions}", file=sys.stderr)
        print(f"Return Shift: 5 trading days", file=sys.stderr)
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
