#!/usr/bin/env python3
"""
Performance test: Compare cached prediction retrieval vs fresh prediction generation
"""

import sys
import time
import json
import psycopg2
from psycopg2.extras import RealDictCursor
import os

def get_db_connection():
    """Get database connection"""
    db_url = os.environ.get('DATABASE_URL')
    if not db_url:
        raise Exception("DATABASE_URL not set")
    return psycopg2.connect(db_url)

def get_cached_prediction(ticker, as_of_date, model_id, conn=None):
    """Retrieve prediction from database cache"""
    close_conn = False
    if conn is None:
        conn = get_db_connection()
        close_conn = True
    
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    try:
        # Measure only query execution time (not connection time)
        start_time = time.time()
        cursor.execute("""
            SELECT * FROM predictions 
            WHERE ticker = %s AND as_of_date = %s AND model_id = %s
            LIMIT 1
        """, (ticker, as_of_date, model_id))
        
        result = cursor.fetchone()
        elapsed_ms = (time.time() - start_time) * 1000
        
        return {
            'success': True,
            'method': 'cache_retrieval',
            'elapsed_ms': round(elapsed_ms, 2),
            'found': result is not None,
            'data': dict(result) if result else None
        }
    finally:
        cursor.close()
        if close_conn:
            conn.close()

def generate_fresh_prediction(ticker, as_of_date, lookback_days, model_path):
    """Generate fresh prediction using ML model"""
    start_time = time.time()
    
    # Import here to measure actual runtime
    from predict_api import predict_with_chart
    
    result = predict_with_chart(ticker, as_of_date, lookback_days, model_path)
    elapsed_ms = (time.time() - start_time) * 1000
    
    return {
        'success': result.get('success', False),
        'method': 'fresh_generation',
        'elapsed_ms': round(elapsed_ms, 2),
        'prediction': result.get('prediction') if result.get('success') else None,
        'error': result.get('error')
    }

def main():
    """Run performance comparison test"""
    if len(sys.argv) != 5:
        print(json.dumps({
            'success': False,
            'error': 'Usage: python test_cache_performance.py <ticker> <as_of_date> <lookback_days> <model_id>'
        }))
        sys.exit(1)
    
    ticker = sys.argv[1]
    as_of_date = sys.argv[2]
    lookback_days = int(sys.argv[3])
    model_id = int(sys.argv[4])
    
    print(f"\n{'='*60}", file=sys.stderr)
    print(f"CACHE PERFORMANCE TEST", file=sys.stderr)
    print(f"{'='*60}", file=sys.stderr)
    print(f"Ticker: {ticker}", file=sys.stderr)
    print(f"Date: {as_of_date}", file=sys.stderr)
    print(f"Lookback: {lookback_days} days", file=sys.stderr)
    print(f"Model ID: {model_id}", file=sys.stderr)
    print(f"{'='*60}\n", file=sys.stderr)
    
    # Establish persistent connection (simulates Node.js connection pool)
    print("Establishing database connection...", file=sys.stderr)
    conn = get_db_connection()
    print("✓ Connected\n", file=sys.stderr)
    
    # Test 1: Cache retrieval (with persistent connection)
    print("TEST 1: Retrieving from database cache...", file=sys.stderr)
    cache_result = get_cached_prediction(ticker, as_of_date, model_id, conn)
    print(f"✓ Cache retrieval: {cache_result['elapsed_ms']}ms", file=sys.stderr)
    
    if not cache_result['found']:
        print("⚠ No cached prediction found. Will generate one first...", file=sys.stderr)
        
        # Get model path from database
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        cursor.execute("SELECT filename FROM models WHERE id = %s", (model_id,))
        model_row = cursor.fetchone()
        cursor.close()
        
        if not model_row:
            print(json.dumps({
                'success': False,
                'error': f'Model {model_id} not found'
            }))
            sys.exit(1)
        
        model_path = f"uploads/{model_row['filename']}"
        
        # Generate fresh prediction to populate cache
        print(f"\nGenerating initial prediction with model: {model_path}...", file=sys.stderr)
        fresh_result = generate_fresh_prediction(ticker, as_of_date, lookback_days, model_path)
        print(f"✓ Fresh generation: {fresh_result['elapsed_ms']}ms\n", file=sys.stderr)
        
        # Now retrieve from cache (with persistent connection)
        print("TEST 1 (retry): Retrieving from database cache...", file=sys.stderr)
        cache_result = get_cached_prediction(ticker, as_of_date, model_id, conn)
        print(f"✓ Cache retrieval: {cache_result['elapsed_ms']}ms\n", file=sys.stderr)
    
    # Test 2: Fresh generation (with cached chart)
    print("TEST 2: Generating fresh prediction (cached chart expected)...", file=sys.stderr)
    
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    cursor.execute("SELECT filename FROM models WHERE id = %s", (model_id,))
    model_row = cursor.fetchone()
    cursor.close()
    
    if not model_row:
        print(json.dumps({
            'success': False,
            'error': f'Model {model_id} not found'
        }))
        sys.exit(1)
    
    model_path = f"uploads/{model_row['filename']}"
    fresh_result = generate_fresh_prediction(ticker, as_of_date, lookback_days, model_path)
    print(f"✓ Fresh generation: {fresh_result['elapsed_ms']}ms\n", file=sys.stderr)
    
    # Calculate speedup
    speedup = fresh_result['elapsed_ms'] / cache_result['elapsed_ms'] if cache_result['elapsed_ms'] > 0 else 0
    
    print(f"{'='*60}", file=sys.stderr)
    print(f"RESULTS", file=sys.stderr)
    print(f"{'='*60}", file=sys.stderr)
    print(f"Cache retrieval:     {cache_result['elapsed_ms']:>8.2f}ms", file=sys.stderr)
    print(f"Fresh generation:    {fresh_result['elapsed_ms']:>8.2f}ms", file=sys.stderr)
    print(f"Speedup:             {speedup:>8.1f}x faster", file=sys.stderr)
    print(f"Time saved:          {fresh_result['elapsed_ms'] - cache_result['elapsed_ms']:>8.2f}ms", file=sys.stderr)
    print(f"{'='*60}\n", file=sys.stderr)
    
    # Close connection
    conn.close()
    
    # Output JSON result
    print(json.dumps({
        'success': True,
        'cache_retrieval_ms': cache_result['elapsed_ms'],
        'fresh_generation_ms': fresh_result['elapsed_ms'],
        'speedup': round(speedup, 1),
        'time_saved_ms': round(fresh_result['elapsed_ms'] - cache_result['elapsed_ms'], 2),
        'recommendation': 'IMPLEMENT_CACHE' if speedup > 5 else 'CACHE_NOT_WORTH_IT'
    }))

if __name__ == "__main__":
    main()
