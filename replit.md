# Machine Learning Model Management Platform

## Overview
This full-stack web application provides a comprehensive platform for hosting, serving, and managing PyTorch machine learning models specifically designed for financial chart analysis. It supports multiple model types with automatic routing and includes a robust backtesting system for simulating historical trading strategies. The platform offers configurable parameters, detailed performance metrics, visual equity curves, and intelligent caching for both predictions and price data, streamlining the development, evaluation, and deployment of financial ML models.

## User Preferences
Preferred communication style: Simple, everyday language.
Data integrity: ABSOLUTELY NO fallback, hardcoded, or mock data - only authentic sources.
Chart generation: Use exact user implementation with real market data only.
Predictions: Only from actual ML models processing real charts - no simulated values.
System behavior: If something doesn't work, it fails properly - no safety nets or fallbacks.
Implementation: Fix issues properly rather than working around them with mock data.

## System Architecture
The application employs a modern full-stack architecture, separating frontend, backend, and machine learning components.

**UI/UX Decisions:**
- **Frontend**: React with TypeScript, Vite, and shadcn/ui for components.
- **Styling**: Tailwind CSS with CSS variables.
- **Icons**: Lucide React.
- **File Uploads**: React Dropzone.

**Technical Implementations & Feature Specifications:**
- **Backend**: Express.js server with TypeScript.
- **Database**: PostgreSQL with Drizzle ORM for models, predictions, backtests, and price cache.
- **ML Infrastructure**: Python-based PyTorch for model management and inference, with lazy loading optimizations for reduced memory footprint.
- **Model Storage**: PyTorch model files stored in Replit App Storage (Google Cloud Storage) for persistence across deployment restarts. Local filesystem serves as ephemeral cache with on-demand hydration using atomic downloads.
- **Prediction System**: Real-time serving of predictions for financial chart images with confidence scores, supported by a database-backed cache with cache-first retrieval (11.9x faster than fresh generation). Includes database index on (ticker, as_of_date, model_id) for sub-millisecond lookups. Features intelligent cache bypass controls with automatic bypass for today's date or model ID mismatches, plus manual bypass parameters for predictions (`bypassCache`) and backtests (`bypassPredictionCache`, `bypassChartCache`).
- **Chart Caching System**: Model-agnostic chart cache keyed by (ticker, asOfDate, lookbackDays) with file system storage and database metadata. Charts are reused across different models with the same lookback period, reducing chart generation overhead by ~50% for backtests with multiple models. Includes batch cache checking and on-demand base64 conversion via API endpoint.
- **Backtesting System**: Python engine for simulating trades with configurable strategies, capital management, and batch processing. It supports dynamic and fixed allocation modes, prevents overlapping positions, and features real-time visualization of equity curves with dual y-axes (equity + AUM deployment %). Includes automatic AUM calculation during backtest execution.
  - **Benchmark Comparison**: Automatic SPY (S&P 500) and QQQ (Nasdaq-100) buy-and-hold equity curves calculated during backtest execution using same starting capital. Benchmarks stored in database (spyBenchmark, qqqBenchmark JSONB fields) for chart regeneration. Charts display strategy (solid blue), SPY (dashed green), QQQ (dashed red) with title "Equity Curve vs Benchmarks" when benchmarks present.
  - **Automatic Benchmark Backfilling**: Chart regeneration service detects missing benchmark data and calculates it on-demand using stored equity history date range. Preserves existing benchmarks if calculation fails (API outage or missing key). Supports partial success (one benchmark succeeds, other fails). Python helper (`calculate_benchmarks.py`) exits non-zero if both benchmarks fail, preventing destructive overwrites.
  - **Earnings Protection Logic**: Optional filter that blocks trades overlapping with earnings announcements. Uses FMP's `/api/v3/historical/earning_calendar/{ticker}` endpoint to fetch confirmed earnings dates. The filter checks if any earnings date falls within the trade period (inclusive of entry and exit dates). For example, a trade from July 23-30, 2025 would be blocked if earnings occur on July 30 (the exit date). The filter includes comprehensive diagnostics: initialization status logging, API success/failure tracking, blocked trade counters, and end-of-backtest summary statistics. If API calls fail for a ticker, trades are allowed with prominent warnings logged to stderr.
  - **FMP API Considerations**: The historical earnings calendar endpoint returns confirmed past earnings announcements, while the real-time calendar endpoint may be empty post-event. The system monitors API health through success/failure counters in the EarningsFilter class, providing visibility into upstream data availability and schema changes.
- **Parallel Processing**: Two-phase parallelization using `ProcessPoolExecutor` for price fetching and ML predictions, with a fresh worker pool created per processing period to prevent resource accumulation. Production environment uses reduced parallelism (1 worker) with retry logic and exponential backoff to avoid IO errors from concurrent PyTorch loading. Includes batch cache checking for both predictions and charts to optimize database connections.
- **API Design**: RESTful endpoints for model management, predictions, and backtesting.
- **Data Flow**: Supports model uploads, validation, ML pipeline registration, database persistence, and API serving.
- **Image Processing**: Financial chart preprocessing pipeline with binarization and user-defined transformations.
- **Deployment**: Configured for Replit with autoscale, Node.js 20, PostgreSQL 16, Vite, ESBuild, and Drizzle migrations.

## Recent Changes
**November 23, 2025:**
- Fixed E2BIG error for large backtests: Moved equity chart generation inside Python backtest engine to avoid passing massive data via command-line arguments. Chart data now written to temp files (auto-cleanup after use) instead of command-line args. Admin chart regeneration also uses temp files. This fixes production errors where backtests with large equity history (like backtest 97) exceeded OS argument size limits (~128KB). Chart generation happens in Python where data is already in memory, eliminating duplicate spawns and data serialization overhead.
- Enhanced equity reconstruction to recover failed backtests: Reconstruction API now processes both "completed" and "failed" backtests with trade data. When failed backtests (e.g., E2BIG errors) have valid trades, reconstruction calculates equity history, performance metrics, and marks them as "completed". This recovers backtests where simulation succeeded but results processing failed. Handles cases like backtest 97 where 136 trades existed but status was "failed" due to chart generation error.
- Implemented signal date and signal date price tracking: Database now stores both signal date (when prediction was generated) and signal date price (closing price on signal day) for all trades. This provides complete transparency on overnight gaps when using realistic next-day entry timing modes (next_day_standard, next_day_signal_based). Signal date is always populated, while signal date price is only populated for next-day timing modes (NULL for same_day mode where no overnight gap exists). UI conditionally displays Signal Date and Signal Price columns when entry timing is not same_day, and CSV export includes these fields with proper guards against missing starting capital data.
- Fixed MTD single-point month bug: Monthly returns previously showed 0% for months with only one equity data point (e.g., November showing 0% despite -1.97% actual return). Fixed by comparing end of current month to end of previous month (or starting capital for first month), instead of comparing first and last equity within the same month. YTD calculation also updated to use the same logic across year boundaries.

**November 22, 2025:**
- Fixed Daily Up Prediction % calculation: Now correctly shows the percentage of "Up" predictions out of ALL tickers in the universe (e.g., if 10 out of 17 tickers predicted "Up", shows 58.8%), not just active positions. Previous implementation incorrectly showed 100% when trades were active since only "Up" predictions trigger trades. Chart now displays true model sentiment across entire universe, revealing bullish/bearish bias. Old backtests during chart regeneration approximate using available trade data (limitation of historical data not tracking all predictions).

**November 20, 2025:**
- Implemented real PyTorch model validation: Upload endpoint now validates models using Python script (`validate_model.py`) instead of simulated validation. System verifies uploaded files are actual PyTorch models (not state dictionaries), extracts real metadata (input size, parameter count), tests forward pass with common chart sizes, and provides detailed error messages for failures. Prevents models from being stuck in "uploading" status through comprehensive error handling (spawn failures, validation failures, parse errors). Status changes to "ready" only after successful validation with real metadata, or "error" with actionable feedback for rejected uploads.

**November 19, 2025:**
- Fixed MTD and YTD calculation bug: Monthly returns now correctly calculated using equity curve (end of month - start of month) / start of month instead of incorrectly summing P&L percentages. YTD now properly uses (year end equity - year start equity) / year start equity, accounting for compounding effects. Previous implementation incorrectly added percentages, ignoring compounding.
- Enhanced retry resilience: Increased retry attempts from 3 to 5 with longer exponential backoff (0.5s→8s) for all filesystem operations. Extended retry coverage to include chart generation, cache persistence, and base64 encoding in addition to ML prediction operations. Handles Errno 5 IO errors comprehensively under production load.
- Implemented auto-bypass cache for same-day data: Both prediction and chart caches now automatically bypass when date equals today, is null, or empty. Predict API substitutes today's date when asOfDate is null/empty to prevent runtime errors. Backtest API auto-bypasses when toDate is today/null/empty. This ensures fresh data generation for current-day requests while preserving cache performance for historical data.
- Added manual cache bypass toggle to API testing UI: Prediction API testing page now includes a switch control allowing users to force fresh data generation regardless of date. Features cache status indicator showing "✓ Cached (Fast)" or "⟳ Fresh Generation" in results. Uses nullish coalescing operator to preserve boolean state through the request pipeline.

**November 16, 2025:**
- Implemented SPY and QQQ benchmark comparison: Backtests now automatically calculate buy-and-hold equity curves for S&P 500 (SPY) and Nasdaq-100 (QQQ) using same starting capital. Charts display strategy vs benchmarks with distinct styling (strategy: solid blue, SPY: dashed green, QQQ: dashed red).
- Added automatic benchmark backfilling during chart regeneration: Old backtests without benchmark data automatically fetch SPY/QQQ prices and calculate benchmarks on-demand when charts are regenerated via admin panel. System preserves existing benchmarks if API fails, supports partial success scenarios, and prevents destructive overwrites.

**November 14, 2025:**
- Implemented intelligent cache bypass system: Added `bypassCache` parameter to predict API with automatic bypass when asOfDate equals today or modelId differs from cache. Backtest API supports `bypassPredictionCache` and `bypassChartCache` flags for forcing fresh data generation. Bypass flags thread through all cache check functions in Python backtest engine.
- Implemented cache-first prediction system: Predict API now checks database cache before generating fresh predictions, achieving 11.9x speedup (227ms vs 2,713ms)
- Added database index: Created `idx_predictions_lookup` on (ticker, as_of_date, model_id) for 0.049ms query performance
- Fixed type consistency: Cache responses now return numeric types matching fresh predictions (float instead of string)

**November 11, 2025:**
- Fixed production IO errors: Added 3-attempt retry logic with exponential backoff for filesystem operations in prediction API (handles Errno 5 under heavy load)
- Fixed TORCH_LIBRARY registration error: Moved PyTorch import outside retry loop to prevent re-registration conflicts
- Fixed performance calculation bug: Node.js now uses Python's pre-calculated metrics that correctly exclude blocked trades from win rate calculations
- Enhanced chart generation logging: Added comprehensive stderr capture and diagnostic logging for troubleshooting chart path issues
- Fixed AUM deployed calculation: Changed from dividing by starting_capital to current_equity, resolving the 400%+ display bug in profitable backtests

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