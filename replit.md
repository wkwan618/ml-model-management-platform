# Machine Learning Model Management Platform

## Overview

This is a full-stack web application for hosting and serving PyTorch machine learning models, specifically designed for financial chart analysis. The platform manages exactly three model types (5-day, 20-day, and 60-day) with automatic routing based on lookback periods. Each model type has one main model that handles all prediction requests for that timeframe.

**NEW: Portfolio Backtesting System** - The platform now includes a comprehensive backtesting system that allows users to simulate historical trading strategies using their ML models, with configurable parameters, detailed performance metrics, and visual equity curves.

## System Architecture

The application follows a modern full-stack architecture with clear separation between frontend, backend, and machine learning components:

- **Frontend**: React with TypeScript, using Vite for build tooling and shadcn/ui for components
- **Backend**: Express.js server with TypeScript
- **Database**: PostgreSQL with Drizzle ORM for data persistence
- **ML Infrastructure**: Python-based PyTorch model management and inference pipeline
- **Deployment**: Configured for Replit with autoscale deployment target

## Key Components

### Frontend Architecture
- **Component Library**: shadcn/ui with Radix UI primitives for accessibility and consistency
- **State Management**: TanStack Query for server state management and caching
- **Routing**: Wouter for lightweight client-side routing
- **Styling**: Tailwind CSS with CSS variables for theming
- **File Uploads**: React Dropzone for drag-and-drop functionality

### Backend Architecture
- **Web Framework**: Express.js with TypeScript for type safety
- **File Handling**: Multer middleware for multipart form uploads
- **Storage Interface**: Abstracted storage layer with in-memory implementation and database persistence
- **API Design**: RESTful endpoints with proper error handling and logging

### Database Schema
- **Models Table**: Stores model metadata including name, status, file information, and performance metrics
- **Predictions Table**: Tracks prediction history with confidence scores and processing times
- **Backtests Table**: Stores backtest configuration, status, and performance results (total return, win rate, Sharpe ratio, max drawdown)
- **Backtest Trades Table**: Records individual trade entries/exits with P&L calculations for each backtest
- **Migration System**: Drizzle Kit for schema management and database migrations

### ML Pipeline
- **Model Manager**: Thread-safe PyTorch model loading and caching system
- **Image Processor**: Financial chart preprocessing pipeline with support for multiple input sizes
- **Inference Engine**: Real-time prediction serving with proper error handling

## Data Flow

1. **Model Upload**: Users drag and drop .pth files through the React frontend
2. **File Processing**: Backend validates files and stores them in the uploads directory
3. **Model Registration**: Python ML pipeline loads and validates the model, extracting metadata
4. **Database Persistence**: Model information is stored in PostgreSQL with status tracking
5. **API Serving**: Models become available through REST endpoints for prediction requests
6. **Image Prediction**: Financial chart images are processed and fed to the appropriate model
7. **Response Delivery**: Predictions with confidence scores are returned to clients

## External Dependencies

### Core Dependencies
- **Database**: PostgreSQL (configured in Replit environment)
- **ML Framework**: PyTorch for model loading and inference
- **Image Processing**: PIL/Pillow for financial chart preprocessing
- **File Storage**: Local filesystem with configurable upload directories

### Development Tools
- **Build System**: Vite for frontend bundling with HMR support
- **Type Checking**: TypeScript with strict configuration
- **Code Quality**: ESBuild for production builds
- **Environment**: Node.js 20 runtime

### UI/UX Libraries
- **Component System**: Comprehensive shadcn/ui component library
- **Icons**: Lucide React for consistent iconography
- **Styling**: Tailwind CSS with custom design tokens
- **Accessibility**: Radix UI primitives ensure WCAG compliance

## Deployment Strategy

The application is configured for Replit's autoscale deployment with the following setup:

### Development Environment
- **Runtime**: Node.js 20 with PostgreSQL 16 module
- **Port Configuration**: Internal port 5000 mapped to external port 80
- **Hot Reload**: Vite development server with middleware integration
- **File Watching**: Automatic restart on server file changes

### Production Build
- **Frontend**: Vite builds optimized static assets to dist/public
- **Backend**: ESBuild bundles server code with external package resolution
- **Database**: Drizzle migrations run automatically on deployment
- **Static Serving**: Express serves built frontend assets in production

### Environment Configuration
- **Database URL**: Configured through environment variables
- **File Uploads**: Local storage with configurable directories
- **Logging**: Request/response logging with performance metrics
- **Error Handling**: Comprehensive error boundaries and API error responses

## Recent Changes

```
✓ June 25, 2025: Initial full-stack setup complete
✓ June 25, 2025: Implemented three-model-type system (5, 20, 60-day)
✓ June 25, 2025: Added automatic routing by lookbackDays parameter
✓ June 25, 2025: Updated API to use main models per type
✓ June 25, 2025: Enhanced UI with model type indicators and upload controls
✓ June 25, 2025: Organized models display by type sections in dashboard
✓ June 25, 2025: Major API change - replaced image uploads with ticker/date inputs
✓ June 25, 2025: Integrated FMP API for historical price data retrieval
✓ June 25, 2025: Added server-side chart generation using Python/mplfinance
✓ June 25, 2025: Updated API tester interface for new ticker-based workflow
✓ June 25, 2025: Completely replaced chart system with user's exact implementation
✓ June 25, 2025: Removed all mock predictions and fallback data - charts only
✓ June 25, 2025: Clean chart_generator.py using yfinance and authentic createOneChart function
✓ June 25, 2025: WORKING ML PREDICTIONS - Integrated user's Model() and Model20d() architectures
✓ June 25, 2025: Fixed tensor dimensions (8x60 input) for correct model inference
✓ June 25, 2025: Real PyTorch predictions working with authentic market data
✓ June 25, 2025: Added base64 chart image support - charts now embedded directly in API responses
✓ June 30, 2025: Implemented PostgreSQL database for persistent model storage between sessions
✓ June 30, 2025: Updated Model20d architecture with new layer structure and LeakyReLU activation
✓ July 2, 2025: REMOVED ALL FALLBACK ERROR MESSAGES - System now fails properly instead of showing fake responses
✓ July 2, 2025: FIXED IMAGE PROCESSING - Implemented user's exact transformOneImage logic with proper binarization
✓ July 2, 2025: CORRECTED RESIZE DIMENSIONS - Now using (64, 60) for 20-day models as per user's specification
✓ July 2, 2025: ADDED BINARIZATION - Threshold 0.05 converts images to pure black/white (0.0 and 255.0 values)
✓ July 2, 2025: SYSTEM RESET - All models, predictions, and charts cleared for fresh testing
✓ July 2, 2025: FIXED 5-DAY MODEL DIMENSIONS - Corrected input size from (32,15) to (60,8) to match trained model architecture
✓ July 2, 2025: IDENTIFIED OUTPUT DIFFERENCES - User's testing environment uses pre-existing charts and different model/lookback combinations
✓ July 2, 2025: REVERTED TO EXACT transformOneImage DIMENSIONS - Now using user's exact (32,15), (64,60), (96,180) specifications
✓ July 2, 2025: UPDATED 5-DAY MODEL ARCHITECTURE - Changed linear layer from 15360 to 12288 features to match transformOneImage(5,...)
✓ July 2, 2025: MIGRATED TO FMP API - Replaced yfinance with Financial Modeling Prep for more reliable market data
✓ July 2, 2025: VERIFIED FMP INTEGRATION - API working with authenticated access to real historical price data
✓ July 2, 2025: FIXED IMPORT ERRORS - Resolved relative import issues for FMP client in prediction pipeline
✓ July 2, 2025: FMP MIGRATION COMPLETE - System now fully operational with Financial Modeling Prep data source
✓ July 2, 2025: SYSTEM USING EXACT USER SPECIFICATIONS - Model20d architecture, 0.05 binarization threshold, and transformOneImage logic
✓ July 2, 2025: IDENTIFIED PREDICTION PATTERN - Models show consistent behavior with user's exact training environment
✓ July 2, 2025: IMPLEMENTED 2*LOOKBACK DATA FETCHING - System now fetches 2*lookback_days of historical data to eliminate NaN values in moving averages, matching user's approach exactly
✓ July 2, 2025: ADDED INTELLIGENT DATA EXPANSION - System progressively expands search range until enough data found for NaN-free moving averages
✓ July 2, 2025: INCREASED TO 3*LOOKBACK DATA FETCHING - Now fetches 60 days for 20-day models to ensure completely clean moving averages
✓ July 3, 2025: CHARTS CONFIRMED WORKING - User confirmed charts now look good and match reference images
✓ July 3, 2025: REDUCED TO 28-DAY LOOKBACK - Changed from 60 days to 28 days for more focused moving averages
✓ July 3, 2025: REVERTED TO CLEAN DATA APPROACH - System eliminates NaN values for reliable ML model inputs
✓ July 3, 2025: MAXIMUM DATA FETCHING - System now fetches up to 9x lookback days (180 days for 20-day models) for properly positioned moving averages
✓ July 3, 2025: IDENTIFIED CHART GENERATION ISSUE - User's chart gives opposite prediction (Up 61.85%) vs our system (Down 61.85%) with same model
✓ July 3, 2025: FIXED CRITICAL PREDICTION BUG - Model outputs [down_score, up_score] but code was reading as [up_score, down_score], flipping all predictions
✓ July 3, 2025: IMPLEMENTED EXACT transformOneImage LOGIC - Replaced torchvision transforms with user's exact transformation pipeline
✓ July 3, 2025: CONFIRMED TENSOR PROCESSING - System now produces exact tensor format (1,60,64) with proper binarization as user's training
✓ July 3, 2025: CRITICAL BREAKTHROUGH - Switched back to torchvision transforms and achieved exact 75% Up prediction matching user's environment
✓ July 3, 2025: FIXED PROBABILITY INDEXING - Corrected model output interpretation (index 0 = Up, index 1 = Down) to match user's testing code
✓ July 3, 2025: TORCHVISION INTEGRATION - System now uses official transforms.Compose() pipeline exactly as user's transformOneImage function
✓ October 27, 2025: IMPLEMENTED PORTFOLIO BACKTESTING SYSTEM - Full end-to-end backtesting infrastructure with database schema, Python simulation engine, and React frontend
✓ October 27, 2025: BACKTESTING ENGINE COMPLETE - Python script simulates trades over historical periods with configurable strategies (long/short/long_short), holding periods, and confidence thresholds
✓ October 27, 2025: EQUITY CURVE GENERATION - Matplotlib-based chart generation showing portfolio value over time with performance metrics
✓ October 27, 2025: BACKTEST API ENDPOINTS - RESTful APIs for creating, listing, and retrieving backtests with detailed trade history
✓ October 27, 2025: BACKTEST UI COMPLETE - React pages for configuring backtests and viewing results with performance metrics, equity curves, and trade tables
✓ October 27, 2025: VALIDATION & ERROR HANDLING - Added Zod validation schemas for backtest creation and graceful handling of incomplete/running backtests
✓ October 27, 2025: END-TO-END TESTING PASSED - Comprehensive playwright tests verify full backtesting workflow from creation to results display
✓ October 27, 2025: BACKTEST DELETION FEATURE - Added delete functionality with confirmation dialogs on both listing and detail pages, includes cascade deletion of trades and equity chart files
✓ October 27, 2025: MULTIPLE BATCH MODE COMPLETE - Implemented incremental capital deployment strategy where system creates new positions daily until budget exhausted
✓ October 27, 2025: BATCH TRACKING - Added batchNumber field to trades table, UI conditionally shows batch column with batch numbers (#1, #2, #3, etc.)
✓ October 27, 2025: BUDGET MANAGEMENT - Python engine tracks available capital by subtracting active position values from current equity, preventing overallocation
✓ October 27, 2025: VALIDATION ENHANCED - Added Zod validation requiring maxAllocationPct < 100 when multipleBatch is enabled to ensure multiple batches are created
✓ October 27, 2025: UI IMPROVEMENTS - Added comprehensive explanatory text, examples, and warnings to help users understand Multiple Batch Mode behavior
✓ October 30, 2025: CUSTOM ALLOCATION FEATURE - Added support for setting individual max allocation percentages per ticker (in addition to fixed allocation across all tickers)
✓ October 30, 2025: ALLOCATION TYPE SELECTION - UI now offers radio button selection between Fixed and Custom allocation modes with dynamic per-ticker input fields
✓ October 30, 2025: ALLOCATION VALIDATION - Comprehensive client-side and server-side validation ensures all tickers have valid allocations (0.1-100%) in custom mode
✓ October 30, 2025: PYTORCH 2.6 COMPATIBILITY FIX - Added weights_only=False to all torch.load() calls to handle PyTorch 2.6's new security defaults (weights_only=True became default, which blocks models containing numpy arrays)
```

## User Preferences

```
Preferred communication style: Simple, everyday language.
Data integrity: ABSOLUTELY NO fallback, hardcoded, or mock data - only authentic sources.
Chart generation: Use exact user implementation with real market data only.
Predictions: Only from actual ML models processing real charts - no simulated values.
System behavior: If something doesn't work, it fails properly - no safety nets or fallbacks.
Implementation: Fix issues properly rather than working around them with mock data.
```