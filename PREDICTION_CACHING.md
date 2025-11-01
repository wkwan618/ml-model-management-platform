# Prediction Caching System

## Overview

The backtesting engine now includes intelligent prediction caching that dramatically speeds up iterative strategy testing. When running backtests, predictions are automatically cached in the database and reused when testing different strategies on the same tickers and dates.

## How It Works

### Cache Lookup
1. Before generating a prediction, the system checks the database for an existing prediction matching:
   - **Ticker**: Stock symbol (e.g., AAPL)
   - **Date**: As-of date for prediction
   - **Model ID**: The specific model used

2. If a cached prediction exists, it's returned instantly
3. If not cached, the system generates a new prediction and saves it for future use

### Key Benefits

**Massive Time Savings:**
- **First backtest**: Generates all predictions normally (~1-2 seconds per ticker/date)
- **Subsequent backtests**: Reuses cached predictions (instant!)

**Example Scenario:**
Testing 5 different strategies on 20 tickers over 100 days:
- **Without caching**: 5 × 2,000 = 10,000 predictions (~5+ hours)
- **With caching**: 2,000 predictions (first run) + instant cache hits (~1 hour total)
- **Speedup**: 80-90% reduction for iterative testing!

### Cache Statistics

Every backtest result now includes cache performance metrics:

```json
{
  "cache_stats": {
    "cache_hits": 1850,
    "cache_misses": 150,
    "total_predictions": 2000,
    "cache_hit_rate": 92.5
  }
}
```

## Usage

### Automatic Caching
Caching is **completely automatic** - no code changes needed. Simply run backtests as usual:

1. **First backtest** on new data:
   - Predictions are generated and cached
   - Cache hit rate: 0%

2. **Second backtest** with different strategy parameters:
   - Same tickers/dates reuse cached predictions
   - Cache hit rate: ~100%

3. **Testing multiple strategies**:
   - Change confidence threshold, allocation, or strategy type
   - All predictions come from cache (instant results!)

### Cache Persistence

- Predictions are stored in the PostgreSQL `predictions` table
- Cached data persists across server restarts
- Cache automatically used whenever matching ticker/date/model combination is found

## API Behavior

### External API Calls (`/api/predict`)
- **NOT affected** - External programs calling the prediction API work exactly as before
- No caching applied to API endpoints
- Maintains full backward compatibility

### Internal Backtest Engine
- **Cache-aware** - Automatically checks cache before generating predictions
- Falls back to normal prediction if cache lookup fails
- Transparent to users - no configuration required

## Performance Impact

### Cache Hit (Instant)
- Database query: ~1-5ms
- Prediction generation: 0ms (skipped)
- **Total**: ~5ms per prediction

### Cache Miss (Normal Speed)
- Database query: ~1-5ms
- Prediction generation: ~1000-2000ms
- Database save: ~5-10ms
- **Total**: ~1000-2000ms per prediction

### Real-World Example
Running backtest with 20 tickers × 100 dates = 2,000 predictions:
- **First run (0% cache)**: ~40 minutes
- **Second run (100% cache)**: ~10 seconds
- **Speedup**: 240x faster!

## Implementation Details

### Database Schema
Predictions are uniquely identified by:
- `ticker` (text)
- `asOfDate` (date string)
- `modelId` (integer)

### Cache Invalidation
Cache entries are **never automatically invalidated**. Predictions are deterministic - same inputs always produce same outputs.

**Manual cache clearing** (if model is retrained):
```sql
DELETE FROM predictions WHERE "modelId" = <model_id>;
```

### Fallback Behavior
If cache lookup fails for any reason:
- System falls back to generating new prediction
- Error is logged but doesn't stop backtest
- Ensures backtests always complete successfully

## Future Enhancements

Potential optimizations planned:
1. **Parallel Processing**: Generate cache misses in parallel using ProcessPoolExecutor
2. **Batch Predictions**: Process multiple tickers simultaneously
3. **Pre-warming**: Generate predictions for common ticker/date ranges
4. **Cache Analytics**: Dashboard showing cache performance over time
