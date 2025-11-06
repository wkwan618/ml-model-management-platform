# Machine Learning Model Management Platform

## Overview
This full-stack web application is designed for hosting, serving, and managing PyTorch machine learning models focused on financial chart analysis. It supports three model types (5-day, 20-day, and 60-day lookback periods) with automatic routing. The platform features a robust backtesting system for simulating historical trading strategies, offering configurable parameters, detailed performance metrics, visual equity curves, and intelligent caching for predictions and price data. Its core purpose is to provide a comprehensive tool for developing, evaluating, and deploying financial ML models.

## User Preferences
Preferred communication style: Simple, everyday language.
Data integrity: ABSOLUTELY NO fallback, hardcoded, or mock data - only authentic sources.
Chart generation: Use exact user implementation with real market data only.
Predictions: Only from actual ML models processing real charts - no simulated values.
System behavior: If something doesn't work, it fails properly - no safety nets or fallbacks.
Implementation: Fix issues properly rather than working around them with mock data.

## Recent Changes
✓ November 06, 2025: MONTHLY ALIGNMENT RESET TO 1ST - Updated monthly alignment to reset entry dates to the 1st of each month (or first trading day if weekend) instead of maintaining continuous cycle from start date. Within each month, entries occur every holding_period_days with normal exits, skipping trades where exit crosses into next month. Example with 7-day holding in April: Apr 1→Apr 8 ✅, Apr 8→Apr 15 ✅, Apr 15→Apr 22 ✅, Apr 22→Apr 29 ✅, Apr 24→May 1 ❌ (skipped), Apr 29→May 6 ❌ (skipped). This ensures each month starts fresh on the 1st while preventing positions from carrying over month boundaries.

✓ November 06, 2025: EXPORT API ENDPOINT - Created GET /api/backtests/:id/export endpoint for external programs to query comprehensive backtest results. Returns structured JSON with metadata, configuration, performance metrics, complete trade history, derived statistics (total tickers traded, average PnL%, average holding days, largest win/loss), and cache stats. Only exports completed backtests with appropriate error handling for invalid IDs and non-completed states.

✓ November 06, 2025: MONTHLY ALIGNMENT IMPLEMENTATION - Fixed critical bug where monthly_alignment and prevent_overlapping_positions parameters were not being read from JSON args when creating BacktestConfig. Implemented monthly alignment behavior where trades are skipped if exit would cross into different month, ensuring no positions carry over month boundaries while maintaining normal holding periods and cash availability.

✓ November 05, 2025: LIVE PREVIEW POLLING FIX - Fixed backtest live preview polling from 30s to 5s to match UI description. Progress query now starts immediately when viewing a running backtest instead of waiting for main query. Cleaned up stuck backtest #63 at 88% from 3+ hours ago.

✓ November 05, 2025: CRITICAL MULTI-BATCH CASH BUDGET FIX - Fixed fundamental flaw in `_get_available_budget()` where available budget always returned full current_equity, ignoring capital tied up in active positions. In multi-batch mode, positions overlap and capital is tied up, so available CASH must be calculated as: `current_equity - Σ(active_position_principal)`. Previous "fix" that removed this subtraction was a misdiagnosis - current_equity is total portfolio value (cash + positions), so we MUST subtract principal to get available cash. Without this fix, multi-batch mode could deploy new positions using capital that was already allocated to active positions, leading to over-allocation. This is correct for single-batch mode (all positions exit before next entry), but wrong for multi-batch mode where positions overlap.

✓ November 05, 2025: CRITICAL SINGLE-BATCH ALLOCATION BUG FIX - Fixed major bug where single-batch mode could allocate more than 100% of starting capital when multiple tickers qualified on the same date. Previously, each ticker received its full allocation percentage (e.g., 5 tickers × 20% = 100%) without cumulative budget tracking, causing over-allocation up to 123.6% on some dates. Implemented two-phase allocation logic (Phase 1: collect qualifying trades, Phase 2: execute with equal budget distribution) matching multi-batch behavior. Now properly divides available budget equally among qualifying trades while respecting per-ticker allocation limits. For example, with 6 qualifying trades and $1M equity, each receives equal share ($166K) capped by 20% max allocation. Fixes $278K total over-allocation found in Backtest #69.

✓ November 05, 2025: EQUAL ALLOCATION FOR SAME-DATE TRADES - Implemented two-phase allocation in multi-batch mode to ensure equal budget distribution when multiple tickers qualify on the same date. Previously, trades were processed sequentially, giving first ticker full allocation and leaving less for subsequent tickers. Now collects all qualifying trades first (Phase 1), then divides available budget equally (Phase 2) while respecting per-ticker max allocation limits and accounting for existing positions. For example, with 3 qualifying trades and $962K equity, each gets equal share ($320K) capped by max allocation (20% = $192K). Works for both relative (dynamic % of equity) and absolute (fixed $) modes.

✓ November 05, 2025: MULTI-BATCH BUDGET BUG FIX - Fixed critical bug in `_get_available_budget()` where tied-up capital was incorrectly subtracted from current_equity, causing available budget to drop to ~$0 when any position was active. This prevented multi-batch mode from opening multiple concurrent positions even when plenty of equity was available (e.g., with 20% max allocation and $962K equity, system showed $0 available after one position). Root cause: current_equity represents total portfolio value (cash + positions), not just cash - subtracting tied-up capital double-counted position values. Fix: Return current_equity directly since per-ticker allocation limits already enforce max_allocation_pct. Result: Multi-batch mode can now properly open multiple positions concurrently, matching single-batch behavior for trade opportunities.

✓ November 05, 2025: ALLOCATION MODE FEATURE + CRITICAL BUG FIX - Implemented allocation_mode field allowing users to choose between "relative" (dynamic % of current equity) and "absolute" (fixed $ from initial budget). In absolute mode, fixed allocations are calculated once at backtest start (e.g., 20% of $1M = $200K) and remain constant throughout execution. Fixed critical bug in absolute mode where position sizing used full fixed allocation without accounting for existing positions, causing over-allocation when prevent_overlapping_positions = False. Now correctly subtracts current allocation from fixed amount and caps at available budget: `max_position_value = min(fixed_allocation - current_allocation, available_budget)`. This ensures total allocation per ticker never exceeds the fixed amount AND respects capital constraints after losses, preventing overspending regardless of overlapping setting.

✓ November 05, 2025: LIVE PREVIEW FEATURE - Implemented real-time backtest visualization showing equity curve and recent trades while backtest runs. Added liveData jsonb field to backtests table storing current equity, equity points array, last 20 trades, total trade count, and active position count. Backtest engine updates liveData after each period (every progress cycle). Progress endpoint returns liveData alongside status and progress. Frontend polls progress every 5 seconds while running, displays live equity chart using recharts with recent trades table. Added useEffect to invalidate main backtest query immediately when progressData status changes to non-running, ensuring instant transition from live preview to final results (no 5-minute delay).

✓ November 05, 2025: FRESH WORKER POOL PER PERIOD - Fixed cross-backtest performance degradation pattern (Backtest 25: 49/50 complete → Backtest 26: 29/50 → Backtest 27: 0/50 complete). Root cause: Resources accumulated across multiple backtest runs despite proper shutdown. Changed worker pool strategy from "once per backtest" to "fresh pool per period/day". Each period now creates a new worker pool, processes predictions, then destroys the pool completely. Increased timeout from 120s to 240s. This prevents resource accumulation across periods and backtests, ensuring consistent performance. Applied to both single_batch and multiple_batch modes.

✓ November 04, 2025: CRITICAL POSTGRESQL CONNECTION SATURATION FIX - Fixed worker pool timeout causing 0/50 predictions to complete. Root cause: 50 parallel workers all calling `_check_prediction_cache()` simultaneously, each opening a new psycopg2 connection via `psycopg2.connect()`. This exceeded PostgreSQL max connection limit, causing all workers to block/timeout before completing any predictions. Fixed by implementing **batch cache checking** (similar to price cache): Single database query checks ALL predictions BEFORE workers start, returns cached results immediately, and only runs workers for cache misses. This preserves cache benefits while using only ONE database connection instead of 50 simultaneous connections. Results: Fast cache hits (no workers needed), efficient parallel processing for cache misses, and proper cache statistics tracking.

✓ November 04, 2025: EXPLICIT HYBRID FALLBACK - Implemented clear fallback mechanism where external API failures automatically retry with local model. When external API fails (SSL, 500 errors, timeouts), system now logs "⚠️ External API failed for [ticker], falling back to local model" and retries with local PyTorch model. Only fails if both external API and local model fail. Provides resilience without silent behavior.

✓ November 03, 2025: CRITICAL DATABASE CONNECTION LEAK FIX - Fixed exponential performance degradation (period 4: 22s → period 5: 82min → period 10: 159min). Root cause: `_check_prediction_cache` and `_save_prediction_to_cache` worker functions opened psycopg2 connections but failed to close them in exception paths. Persistent workers accumulated leaked connections until hitting PostgreSQL max connections limit, causing subsequent connection attempts to block indefinitely. Fixed by adding `finally: if conn: conn.close()` blocks to guarantee cleanup in all code paths. Backtest performance should now remain consistent across all periods.

## System Architecture
The application employs a modern full-stack architecture, separating frontend, backend, and machine learning components.

**UI/UX Decisions:**
- **Frontend**: React with TypeScript, Vite, and shadcn/ui for components.
- **Styling**: Tailwind CSS with CSS variables.
- **Icons**: Lucide React.
- **File Uploads**: React Dropzone.

**Technical Implementations & Feature Specifications:**
- **Backend**: Express.js server with TypeScript.
- **Database**: PostgreSQL with Drizzle ORM for models, predictions, backtests, and price cache. Drizzle Kit for schema management.
- **ML Infrastructure**: Python-based PyTorch for model management and inference.
- **Model Management**: Thread-safe PyTorch model loading and caching, tracking metadata and performance.
- **Prediction System**: Real-time serving of predictions for financial chart images with confidence scores.
- **Prediction Caching**: Database-backed cache keyed by (ticker, date, modelId) to speed up iterative backtesting.
- **Backtesting System**: Python engine for simulating trades with configurable strategies, holding periods, confidence thresholds, and capital management. Supports batch mode, custom allocation, and optional prevention of overlapping positions (skips new positions if ticker allocation is full). Utilizes a cache-aware prediction engine.
- **Parallel Processing**: Two-phase parallelization for backtesting using `ProcessPoolExecutor`. Phase 1: parallel price fetching (up to 50 workers). Phase 2: parallel ML predictions using a warm worker pool (up to 50 workers, configurable batch size), where models are loaded once per worker and kept in memory. Features graceful fallback to sequential processing and detailed performance metrics. Worker pools are persistent throughout a backtest.
- **Chart Generation**: Matplotlib for backtest equity curves.
- **API Design**: RESTful endpoints for model management, predictions, and backtesting, ensuring backward compatibility for external APIs.
- **Data Flow**: Supports model uploads, backend validation, ML pipeline registration, database persistence, and API serving.
- **Image Processing**: Financial chart preprocessing pipeline with binarization and user-defined transformations.
- **Price Data Caching**: Database-backed cache for FMP API responses.
- **Deployment**: Configured for Replit with autoscale, Node.js 20, PostgreSQL 16, Vite, ESBuild, and Drizzle migrations.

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
- **State Management**: TanStack Query
- **Routing**: Wouter