# Machine Learning Model Management Platform

## Overview
This full-stack web application provides a comprehensive platform for hosting, serving, and managing PyTorch machine learning models for financial chart analysis. It supports multiple model types with automatic routing and includes a robust backtesting system for simulating historical trading strategies. The platform offers configurable parameters, detailed performance metrics, visual equity curves, and intelligent caching for both predictions and price data, streamlining the development, evaluation, and deployment of financial ML models.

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
- **ML Infrastructure**: Python-based PyTorch for model management and inference, with lazy loading optimizations.
- **Model Storage**: PyTorch models stored in Replit App Storage (Google Cloud Storage) with local filesystem as an ephemeral cache.
- **Prediction System**: Real-time serving of predictions for financial chart images with confidence scores, supported by a database-backed cache with intelligent bypass controls. Includes database index for sub-millisecond lookups.
- **Chart Caching System**: Model-agnostic chart cache keyed by (ticker, asOfDate, lookbackDays) with file system storage and database metadata, reducing chart generation overhead.
- **Backtesting System**: Python engine for simulating trades with configurable strategies, capital management, and batch processing. Features real-time visualization of equity curves, automatic AUM calculation, and benchmark comparison against SPY and QQQ. Includes optional earnings protection logic using external API data to block trades.
- **Parallel Processing**: Two-phase parallelization for price fetching and ML predictions using `ProcessPoolExecutor`, with retry logic and exponential backoff for production environments.
- **API Design**: RESTful endpoints for model management, predictions, and backtesting.
- **Data Flow**: Supports model uploads, validation, ML pipeline registration, database persistence, and API serving.
- **Image Processing**: Financial chart preprocessing pipeline with binarization and user-defined transformations.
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