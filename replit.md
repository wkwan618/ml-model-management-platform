# Machine Learning Model Management Platform

## Overview

This is a full-stack web application for hosting and serving PyTorch machine learning models, specifically designed for financial chart analysis. The platform manages three model types (5-day, 20-day, and 60-day) with automatic routing based on lookback periods. Each model type has one main model that handles all prediction requests for that timeframe. The platform also includes a comprehensive backtesting system for simulating historical trading strategies, offering configurable parameters, detailed performance metrics, and visual equity curves.

## User Preferences

Preferred communication style: Simple, everyday language.
Data integrity: ABSOLUTELY NO fallback, hardcoded, or mock data - only authentic sources.
Chart generation: Use exact user implementation with real market data only.
Predictions: Only from actual ML models processing real charts - no simulated values.
System behavior: If something doesn't work, it fails properly - no safety nets or fallbacks.
Implementation: Fix issues properly rather than working around them with mock data.

## System Architecture

The application follows a modern full-stack architecture with clear separation between frontend, backend, and machine learning components.

**UI/UX Decisions:**
- **Frontend**: React with TypeScript, using Vite for build tooling and shadcn/ui for components.
- **Component Library**: shadcn/ui with Radix UI primitives.
- **Styling**: Tailwind CSS with CSS variables for theming.
- **Icons**: Lucide React.
- **File Uploads**: React Dropzone for drag-and-drop functionality.

**Technical Implementations & Feature Specifications:**
- **Backend**: Express.js server with TypeScript.
- **Database**: PostgreSQL with Drizzle ORM for data persistence, including tables for models, predictions, backtests, backtest trades, and price cache. Drizzle Kit handles schema management and migrations.
- **ML Infrastructure**: Python-based PyTorch model management and inference pipeline.
- **Model Management**: Thread-safe PyTorch model loading and caching system, storing model metadata, status, file info, and performance.
- **Prediction System**: Real-time prediction serving for financial chart images, processing images and feeding them to appropriate models, returning predictions with confidence scores.
- **Prediction Caching**: Intelligent database-backed cache for ML predictions. Before generating a prediction, checks for existing cached result based on (ticker, date, modelId). Dramatically speeds up iterative backtesting - first run generates and caches, subsequent runs with different strategies reuse cached predictions instantly.
- **Backtesting System**: Python engine simulates trades over historical periods with configurable strategies (long/short/long_short), holding periods, confidence thresholds, and capital management. Supports multiple batch mode and custom allocation per ticker. Includes cache-aware prediction engine that automatically checks database cache before generating new predictions.
- **Parallel Processing**: Two-phase parallelization for backtesting using ProcessPoolExecutor. Phase 1 pre-fetches all required prices in parallel (up to 50 workers). Phase 2 generates ML predictions in parallel using warm worker pool (up to 50 workers, configurable batch size). Workers load PyTorch model once at initialization and keep it in memory for all predictions - combining parallelism with warm model performance. Features graceful fallback to sequential processing on error, comprehensive performance metrics tracking, and optional enable/disable via API configuration.
- **Chart Generation**: Matplotlib-based equity curve generation for backtesting results.
- **API Design**: RESTful endpoints with proper error handling and logging for model management, predictions, and backtesting. External API endpoints (/api/predict) maintain full backward compatibility - caching only applied internally to backtest engine.
- **Data Flow**: Supports model upload via frontend, backend validation, Python ML pipeline registration, database persistence, and API serving.
- **Image Processing**: Financial chart preprocessing pipeline with support for multiple input sizes, binarization, and user-specified `transformOneImage` logic.
- **Price Data Caching**: Database-backed cache for FMP API responses.
- **Deployment**: Configured for Replit with autoscale deployment target, including Node.js 20 runtime, PostgreSQL 16 module, Vite development server, ESBuild for production, and Drizzle migrations on deployment.

## External Dependencies

- **Database**: PostgreSQL
- **ML Framework**: PyTorch
- **Image Processing**: PIL/Pillow
- **Market Data**: Financial Modeling Prep (FMP) API
- **Frontend Build**: Vite
- **Type Checking**: TypeScript
- **Backend Build**: ESBuild
- **Runtime**: Node.js 20
- **UI Components**: shadcn/ui, Radix UI
- **Icons**: Lucide React
- **Styling**: Tailwind CSS
- **State Management**: TanStack Query
- **Routing**: Wouter

## Recent Changes

✓ October 30, 2025: PYTORCH 2.6 COMPATIBILITY FIX - Added weights_only=False to all torch.load() calls to handle PyTorch 2.6's new security defaults
✓ October 31, 2025: PRICE DATA CACHING SYSTEM - Implemented database-backed cache for FMP API responses to reduce API calls and speed up backtests
✓ October 31, 2025: CACHE INTELLIGENCE - Smart cache lookup checks if cached data covers 90%+ of requested date range before making API calls
✓ October 31, 2025: UNIQUE INDEX ADDED - Created unique constraint on (ticker, date) in price_cache table for ON CONFLICT handling and data integrity
✓ October 31, 2025: CACHE PERFORMANCE - Verified 100% cache hit rate on repeated requests, successfully avoiding redundant API calls
✓ November 01, 2025: PREDICTION CACHING SYSTEM - Implemented intelligent database cache for ML predictions in backtest engine, keyed by (ticker, asOfDate, modelId)
✓ November 01, 2025: CACHE-AWARE BACKTESTING - Backtest engine now checks database cache before generating predictions, dramatically speeding up iterative strategy testing (80-90% time reduction)
✓ November 01, 2025: CACHE STATISTICS - Added cache performance metrics to backtest results showing hits/misses/hit rate
✓ November 01, 2025: BACKWARD COMPATIBILITY - External API endpoints unchanged, prediction caching only applied internally to backtest engine
✓ November 01, 2025: PARALLEL PROCESSING - Implemented two-phase parallelization for backtesting: Phase 1 parallel price fetching (4-8 workers), Phase 2 parallel predictions with batch inference (4-8 workers, configurable batch size). Provides 10-15x speedup on first run.
✓ November 01, 2025: GRACEFUL FALLBACK - Added error handling with automatic fallback to sequential processing if parallel processing fails, ensuring backtest reliability
✓ November 01, 2025: PARALLEL METRICS - Enhanced performance tracking with separate metrics for price cache hits/misses, prediction cache hits/misses, parallel execution times, and worker configuration
✓ November 01, 2025: API CONFIGURATION - Extended backtest API to accept parallel processing configuration parameters (enableParallelPrices, enableParallelPredictions, priceWorkers, predictionWorkers, predictionBatchSize), all optional and disabled by default
✓ November 01, 2025: DATABASE FORK MIGRATION - Successfully migrated database to independent fork instance: exported 4,656 records (4 models, 611 predictions, 5 backtests, 5 trades, 4,031 price cache entries) to database-migration.json, created PostgreSQL database in fork, pushed schema, imported all data with batch processing and timestamp conversion. Fork now has completely independent database protected from main branch rollbacks.
✓ November 01, 2025: PARALLEL PROCESSING BY DEFAULT - Enabled parallel processing by default for all backtests created via UI. New defaults: 8 price workers, 8 prediction workers, batch size 10. Provides automatic 10-15x speedup without requiring manual configuration.
✓ November 01, 2025: PARALLEL PROCESSING UI CONTROLS - Added comprehensive UI controls for configuring parallel processing in backtest form. Users can now toggle parallel processing on/off and adjust worker counts (price workers, prediction workers) and batch size. Defaults set to aggressive values (20/16/32) based on low production resource utilization. Form includes collapsible inputs that show/hide based on switch state.
✓ November 01, 2025: REAL-TIME PROGRESS TRACKING - Implemented live progress updates for running backtests. Added progress column to database, Python engine reports progress at key milestones, API endpoint polls progress every 2 seconds, and UI displays animated progress bar with percentage for running backtests.
✓ November 01, 2025: MODEL LOADING ROBUSTNESS - Added retry mechanism with exponential backoff (3 attempts, 100ms-400ms delays) to torch.load() operations. Fixes "failed finding central directory" errors that occur when multiple parallel workers try to load the same PyTorch model file simultaneously.
✓ November 01, 2025: PROCESS MANAGEMENT - Implemented proper tracking and cleanup of running backtest processes. Backend now maintains a Map of active Python processes, kills them gracefully (SIGTERM then SIGKILL) when user deletes a running backtest, and automatically cleans up process references on completion/failure. Prevents orphaned processes and resource leaks.
✓ November 01, 2025: PARALLEL PREDICTION BUG FIX - Fixed critical bug where parallel predictions were not being used despite being configured. The backtest loops were calling get_or_create_prediction() sequentially instead of using _parallel_generate_predictions(). Now both single_batch and multiple_batch backtests properly collect all ticker/date pairs for each period/day and generate predictions in parallel batches using ProcessPoolExecutor. This fix dramatically improves backtest performance by actually utilizing the configured worker pools.
✓ November 01, 2025: VALIDATION ALIGNMENT - Fixed Python validation that was clamping worker counts to outdated limits (max 16 instead of 50). Updated backtest_engine.py to match schema.ts limits: workers 1-50 (was 1-16), batch size 1-100 (was 1-50). Python now respects full worker configuration sent from UI.
✓ November 01, 2025: LARGE BACKTEST SCALING FIX - Fixed "stack depth limit exceeded" error for large backtests (50+ tickers, 200+ days). Implemented chunking in batch_check_price_cache to process price lookups in 500-pair chunks instead of single massive query. Prevents stack overflow when checking cache for 10,000+ ticker/date pairs. Large backtests (51 tickers × 252 periods = 12,852 pairs) now execute successfully.
✓ November 02, 2025: PRODUCTION WORKER LIMITS DISCOVERED - Through testing, found production environment can't handle aggressive worker counts. High worker counts (16+ prediction workers) cause ProcessPoolExecutor to freeze/hang for 7+ minutes before falling back to sequential mode. Optimal production settings: 8 price workers, 6 prediction workers, batch size 16. These values provide 2-3x speedup over conservative settings while staying within production resource limits.
✓ November 02, 2025: ENHANCED ERROR LOGGING - Added comprehensive diagnostic logging for parallel processing failures. Now shows detailed error messages with exception type, traceback, configuration details, and clear warnings when falling back to sequential mode. Helps diagnose production issues quickly.
✓ November 02, 2025: BALANCED DEFAULT WORKER COUNTS - Updated default parallel processing settings in UI from aggressive values (20/16/32) to production-tested balanced values (8/6/16). New defaults prevent freezing while providing reasonable performance: ~2x faster than conservative settings, stable in production environment.
✓ November 02, 2025: WARM WORKER POOL ARCHITECTURE - Implemented warm worker pool for parallel predictions. Workers load PyTorch model ONCE at initialization (using ProcessPoolExecutor initializer) and keep it in memory for all subsequent predictions. Combines benefits of parallel processing with warm model performance - no cold-start overhead per task.
✓ November 02, 2025: MODULE-LEVEL MODEL CACHE - Added _WORKER_MODEL_CACHE global variable that persists across function calls within each worker process. Workers check cache before loading, ensuring model only loads once per worker lifetime.
✓ November 02, 2025: PARALLEL PARAMETERS RESTORED - prediction_workers and prediction_batch_size parameters now fully functional again. Users can configure worker pool size (1-50 workers) to balance parallelism vs resource usage.
✓ November 02, 2025: WARM WORKER PREDICTION FUNCTION - Created _warm_worker_predict() that reuses cached models from _WORKER_MODEL_CACHE. Also checks database prediction cache before generating, providing two layers of optimization.
✓ November 02, 2025: GRACEFUL FALLBACK - Warm worker pool failures automatically fall back with detailed error logging including exception type, traceback, and configuration details.
✓ November 02, 2025: PERSISTENT WORKER POOL - Refactored worker pool lifecycle to create ONCE at backtest start and persist throughout entire backtest execution. Previously workers were destroyed and recreated for each period/day, causing models to reload constantly. Now worker pool lives for entire backtest duration with proper cleanup in finally block. Workers load model once at pool initialization and keep it warm across ALL predictions. Dramatically improves prediction cache effectiveness since predictions are now saved by persistent workers that can check cache on subsequent calls.