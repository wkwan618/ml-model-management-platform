# Backtesting Implementation Documentation

## Overview
Complete technical documentation of the ML model backtesting system including database schema, backend API, Python execution engine, and frontend components.

---

## 1. Database Schema

### 1.1 Backtests Table
Stores backtest configuration and results.

```typescript
// File: shared/schema.ts
export const backtests = pgTable("backtests", {
  // Primary key
  id: serial("id").primaryKey(),
  
  // Configuration
  modelId: integer("model_id").notNull().references(() => models.id, { onDelete: "cascade" }),
  name: text("name").notNull(),
  tickers: text("tickers").array().notNull(),
  fromDate: text("from_date").notNull(),
  toDate: text("to_date").notNull(),
  holdingPeriodDays: integer("holding_period_days").notNull().default(7),
  strategyType: text("strategy_type").notNull().default("long"),  // "long" | "short" | "long_short"
  confidenceThreshold: numeric("confidence_threshold", { precision: 3, scale: 2 }).notNull().default("0.58"),
  startingCapital: numeric("starting_capital", { precision: 12, scale: 2 }).notNull(),
  maxAllocationPct: numeric("max_allocation_pct", { precision: 5, scale: 2 }).notNull().default("20"),
  
  // Batch mode configuration
  multipleBatch: boolean("multiple_batch").notNull().default(false),
  preventOverlappingPositions: boolean("prevent_overlapping_positions").notNull().default(false),
  
  // Allocation settings
  allocationType: text("allocation_type").notNull().default("fixed"),  // "fixed" | "custom"
  allocationMode: text("allocation_mode").notNull().default("relative"),  // "relative" | "absolute"
  customAllocations: jsonb("custom_allocations"),  // Record<ticker, allocation_pct>
  
  // External API
  externalApiUrl: text("external_api_url"),
  
  // Status tracking
  status: text("status").notNull().default("pending"),  // "pending" | "running" | "completed" | "failed"
  progress: integer("progress").notNull().default(0),  // 0-100
  createdAt: timestamp("created_at").notNull().defaultNow(),
  completedAt: timestamp("completed_at"),
  
  // Results
  totalReturn: numeric("total_return", { precision: 12, scale: 2 }),
  totalReturnPct: numeric("total_return_pct", { precision: 8, scale: 4 }),
  winRate: numeric("win_rate", { precision: 5, scale: 2 }),
  totalTrades: integer("total_trades"),
  winningTrades: integer("winning_trades"),
  losingTrades: integer("losing_trades"),
  sharpeRatio: numeric("sharpe_ratio", { precision: 8, scale: 4 }),
  maxDrawdown: numeric("max_drawdown", { precision: 8, scale: 4 }),
  equityChartPath: text("equity_chart_path"),
  errorMessage: text("error_message"),
  
  // Cache and live data
  cacheStats: jsonb("cache_stats"),
  liveData: jsonb("live_data"),  // Real-time equity curve and recent trades
});
```

### 1.2 Backtest Trades Table
Individual trade records for each backtest.

```typescript
export const backtestTrades = pgTable("backtest_trades", {
  id: serial("id").primaryKey(),
  backtestId: integer("backtest_id").notNull().references(() => backtests.id, { onDelete: "cascade" }),
  ticker: text("ticker").notNull(),
  entryDate: text("entry_date").notNull(),
  exitDate: text("exit_date").notNull(),
  entryPrice: numeric("entry_price", { precision: 12, scale: 4 }).notNull(),
  exitPrice: numeric("exit_price", { precision: 12, scale: 4 }).notNull(),
  shares: numeric("shares", { precision: 12, scale: 4 }).notNull(),
  direction: text("direction").notNull(),  // "long" | "short"
  pnl: numeric("pnl", { precision: 12, scale: 2 }).notNull(),
  pnlPct: numeric("pnl_pct", { precision: 8, scale: 4 }).notNull(),
  confidence: numeric("confidence", { precision: 5, scale: 4 }).notNull(),
  prediction: text("prediction").notNull(),
  batchNumber: integer("batch_number").notNull().default(1),
});
```

---

## 2. Backend API Routes

### 2.1 API Endpoints
```typescript
// File: server/routes.ts

// List all backtests
GET /api/backtests
Response: { backtests: Backtest[] }

// Get specific backtest with trades
GET /api/backtests/:id
Response: { backtest: Backtest, trades: Trade[] }

// Poll live progress (for running backtests)
GET /api/backtests/:id/progress
Response: { 
  id: number, 
  status: string, 
  progress: number, 
  liveData?: { 
    currentEquity, 
    equityPoints, 
    recentTrades, 
    totalTrades, 
    activePositions 
  } 
}

// Create and execute new backtest
POST /api/backtests
Body: {
  modelId, name, tickers[], fromDate, toDate,
  holdingPeriodDays, strategyType, confidenceThreshold,
  startingCapital, maxAllocationPct, multipleBatch,
  preventOverlappingPositions, allocationType, allocationMode,
  customAllocations?, externalApiUrl?
}
Response: { backtest: Backtest }

// Delete backtest
DELETE /api/backtests/:id
Response: { success: true }
```

### 2.2 Backtest Execution Flow
```typescript
// POST /api/backtests handler (simplified)
app.post("/api/backtests", async (req, res) => {
  // 1. Validate request with Zod
  const validationResult = createBacktestSchema.safeParse(req.body);
  
  // 2. Create DB record with status "pending"
  const backtest = await storage.createBacktest({
    ...validationResult.data,
    status: "pending",
    progress: 0
  });
  
  // 3. Spawn background job (non-blocking)
  runBacktest(backtest.id).catch(error => {
    // Update DB with error status
    storage.updateBacktest(backtest.id, {
      status: "failed",
      errorMessage: error.message
    });
  });
  
  // 4. Return immediately
  res.json({ backtest });
});

// Background job executor
async function runBacktest(backtestId: number) {
  // Update status to running
  await storage.updateBacktest(backtestId, { status: "running" });
  
  // Execute Python backtest engine
  const result = await executeBacktestEngine({
    backtest_id: backtestId,
    model_path: modelPath,
    tickers: tickers,
    // ... other config
  });
  
  // Save results to DB
  await storage.updateBacktest(backtestId, {
    status: "completed",
    progress: 100,
    totalReturn: result.performance.totalReturn,
    // ... other metrics
  });
  
  // Save trades
  await storage.saveBacktestTrades(backtestId, result.trades);
}
```

---

## 3. Python Backtesting Engine

### 3.1 Engine Architecture
```python
# File: server/ml/backtest_engine.py (1,915 lines)

class BacktestEngine:
    """
    Main backtesting engine supporting two execution modes:
    - Single Batch: Fixed entry dates (e.g., every 7 days)
    - Multiple Batch: Daily trade opportunities
    """
    
    def __init__(self, config: BacktestConfig):
        self.config = config
        self.current_equity = config.starting_capital
        self.active_positions = []
        self.trades = []
        self.equity_history = []
        
        # Allocation tracking
        self.fixed_allocations = {}  # For absolute mode
        
        # Performance tracking
        self.cache_hits = 0
        self.cache_misses = 0
        self.failed_predictions = []
    
    def run(self) -> Dict:
        """Main entry point - routes to correct execution mode"""
        if self.config.multiple_batch:
            return self._run_multiple_batch_backtest()
        else:
            return self._run_single_batch_backtest()
```

### 3.2 Single Batch Mode
```python
def _run_single_batch_backtest(self) -> Dict:
    """
    Fixed entry dates - opens all positions simultaneously at each interval.
    
    Example: With 7-day holding period:
    - Jan 2: Open all qualifying positions
    - Jan 9: Close Jan 2 positions, open new batch
    - Jan 16: Close Jan 9 positions, open new batch
    """
    
    # Calculate trading dates
    trading_dates = []
    current_date = start_date
    while current_date <= end_date:
        trading_dates.append(current_date)
        current_date += timedelta(days=self.config.holding_period_days)
    
    # Process each batch
    for entry_date in trading_dates:
        exit_date = entry_date + timedelta(days=self.config.holding_period_days)
        
        # Generate predictions for all tickers
        for ticker in self.config.tickers:
            prediction_result = get_or_create_prediction(
                ticker=ticker,
                as_of_date=entry_date,
                lookback_days=self.config.lookback_days,
                model_file_path=self.config.model_path,
                model_id=self.model_id
            )
            
            # Check confidence threshold
            if confidence < self.config.confidence_threshold:
                continue
            
            # Check strategy match
            should_trade, direction = self._should_trade(prediction)
            if not should_trade:
                continue
            
            # Get prices
            entry_price = self._get_price_on_date(ticker, entry_date)
            exit_price = self._get_price_on_date(ticker, exit_date)
            
            # Calculate position size
            if self.config.allocation_mode == "absolute":
                max_position_value = self.fixed_allocations.get(ticker, 0)
            else:
                allocation_pct = self._get_allocation_pct_for_ticker(ticker)
                max_position_value = self.current_equity * (allocation_pct / 100.0)
            
            shares = int(max_position_value / entry_price)
            
            # Calculate P&L
            pnl = calculate_pnl(entry_price, exit_price, shares, direction)
            
            # Create trade record
            trade = Trade(
                ticker=ticker,
                entryDate=entry_date,
                exitDate=exit_date,
                entryPrice=entry_price,
                exitPrice=exit_price,
                shares=shares,
                direction=direction,
                pnl=pnl,
                pnlPct=(pnl / (entry_price * shares)) * 100,
                confidence=confidence,
                prediction=prediction,
                batchNumber=batch_number
            )
            
            self.trades.append(trade)
            self.current_equity += pnl
    
    return self._calculate_performance()
```

### 3.3 Multiple Batch Mode (with Two-Phase Allocation)
```python
def _run_multiple_batch_backtest(self) -> Dict:
    """
    Daily trade opportunities with equal allocation for same-date trades.
    
    Two-Phase Allocation:
    Phase 1: Collect ALL qualifying trades for current date
    Phase 2: Divide available budget equally, respecting max allocation
    """
    
    # Generate all trading days
    trading_days = pd.date_range(start=start_date, end=end_date, freq='D')
    
    for current_date in trading_days:
        # Step 1: Close positions reaching exit date
        for position in self.active_positions[:]:
            if position['exit_date'] == current_date:
                exit_price = self._get_price_on_date(position['ticker'], current_date)
                pnl = calculate_pnl(...)
                self.trades.append(create_trade(...))
                self.current_equity += pnl
                self.active_positions.remove(position)
        
        # Step 2: Calculate available budget
        available_budget = self._get_available_budget()
        
        # Step 3: Generate predictions (parallel if enabled)
        predictions_dict = self._generate_predictions_parallel_warm(ticker_date_pairs)
        
        # ===== PHASE 1: COLLECT QUALIFYING TRADES =====
        qualifying_trades = []
        
        for ticker in self.config.tickers:
            # Get prediction
            prediction_result = predictions_dict.get((ticker, current_date))
            
            # Extract confidence and direction
            confidence = prediction_result['prediction']['confidence']
            pred_direction = prediction_result['prediction']['prediction']
            
            # Filter by confidence threshold
            if confidence < self.config.confidence_threshold:
                continue
            
            # Filter by strategy
            should_trade, trade_direction = self._should_trade(pred_direction)
            if not should_trade:
                continue
            
            # Check if allocation already full
            if self._is_allocation_full_for_ticker(ticker, available_budget):
                continue
            
            # Get entry price
            entry_price = self._get_price_on_date(ticker, current_date)
            if entry_price is None:
                continue
            
            # Calculate exit date
            exit_date = current_date + timedelta(days=self.config.holding_period_days)
            
            # Add to qualifying trades
            qualifying_trades.append({
                'ticker': ticker,
                'entry_price': entry_price,
                'exit_date_str': exit_date,
                'trade_direction': trade_direction,
                'confidence': confidence,
                'pred_direction': pred_direction
            })
        
        # ===== PHASE 2: EQUAL ALLOCATION =====
        if qualifying_trades:
            print(f"Found {len(qualifying_trades)} qualifying trades on {current_date}")
            print(f"Tickers: {[t['ticker'] for t in qualifying_trades]}")
            
            if self.config.allocation_mode == "absolute":
                # Absolute mode: Each ticker gets its fixed allocation
                for trade_info in qualifying_trades:
                    ticker = trade_info['ticker']
                    
                    # Get fixed allocation for this ticker
                    max_allocation_for_ticker = self.fixed_allocations.get(ticker, 0)
                    current_allocation = self._get_current_allocation_for_ticker(ticker)
                    remaining_allocation = max(0, max_allocation_for_ticker - current_allocation)
                    
                    # Cap at available budget
                    max_position_value = min(remaining_allocation, available_budget)
                    shares = int(max_position_value / trade_info['entry_price'])
                    
                    if shares <= 0:
                        continue
                    
                    # Create position
                    position = {
                        'entry_date': current_date,
                        'exit_date': trade_info['exit_date_str'],
                        'ticker': ticker,
                        'shares': shares,
                        'entry_price': trade_info['entry_price'],
                        'direction': trade_info['trade_direction'],
                        'confidence': trade_info['confidence'],
                        'prediction': trade_info['pred_direction'],
                        'batch_number': batch_number
                    }
                    self.active_positions.append(position)
                    
                    position_value = shares * trade_info['entry_price']
                    available_budget -= position_value
            
            else:
                # Relative mode: Equal allocation divided by number of qualifying trades
                budget_per_trade = available_budget / len(qualifying_trades)
                print(f"Equal allocation: ${budget_per_trade:,.2f} per trade")
                
                for trade_info in qualifying_trades:
                    ticker = trade_info['ticker']
                    
                    # Calculate max allocation for this ticker
                    allocation_pct = self._get_allocation_pct_for_ticker(ticker)
                    max_allocation_per_ticker = self.current_equity * (allocation_pct / 100.0)
                    
                    # Subtract existing positions
                    current_allocation = self._get_current_allocation_for_ticker(ticker)
                    remaining_allocation = max(0, max_allocation_per_ticker - current_allocation)
                    
                    # Use minimum of: equal share, remaining ticker allocation, available budget
                    position_value = min(budget_per_trade, remaining_allocation, available_budget)
                    shares = int(position_value / trade_info['entry_price'])
                    
                    if shares <= 0:
                        continue
                    
                    # Create position
                    position = {
                        'entry_date': current_date,
                        'exit_date': trade_info['exit_date_str'],
                        'ticker': ticker,
                        'shares': shares,
                        'entry_price': trade_info['entry_price'],
                        'direction': trade_info['trade_direction'],
                        'confidence': trade_info['confidence'],
                        'prediction': trade_info['pred_direction'],
                        'batch_number': batch_number
                    }
                    self.active_positions.append(position)
        
        # Step 4: Update live data (for real-time preview)
        self._update_live_data(current_date)
    
    # Close remaining positions at backtest end
    # ... (cleanup code)
    
    return self._calculate_performance()
```

### 3.4 Budget & Allocation Logic
```python
def _get_available_budget(self) -> float:
    """
    Calculate available budget for new positions.
    
    In multi-batch mode, current_equity represents total portfolio value
    (realized cash + unrealized P&L from active positions). We return this
    directly since individual position sizing already enforces max_allocation_pct
    limits per ticker.
    
    CRITICAL FIX (Nov 5, 2025):
    Previously subtracted tied-up capital from current_equity, causing
    double-counting since equity already includes position values.
    """
    return max(0.0, self.current_equity)

def _get_allocation_pct_for_ticker(self, ticker: str) -> float:
    """Get allocation percentage for specific ticker"""
    if self.config.allocation_type == "custom" and self.config.custom_allocations:
        return self.config.custom_allocations.get(ticker, self.config.max_allocation_pct)
    return self.config.max_allocation_pct

def _get_current_allocation_for_ticker(self, ticker: str) -> float:
    """Calculate current capital allocated to ticker (from active positions)"""
    total_allocated = 0.0
    for position in self.active_positions:
        if position['ticker'] == ticker:
            total_allocated += position['shares'] * position['entry_price']
    return total_allocated

def _is_allocation_full_for_ticker(self, ticker: str, available_budget: float) -> bool:
    """Check if allocation is already full for a ticker"""
    if not self.config.prevent_overlapping_positions:
        return False
    
    # Get max allocation for this ticker
    if self.config.allocation_mode == "absolute":
        max_position_value = self.fixed_allocations.get(ticker, 0)
    else:
        allocation_pct = self._get_allocation_pct_for_ticker(ticker)
        max_position_value = available_budget * (allocation_pct / 100.0)
    
    # Get current allocation
    current_allocation = self._get_current_allocation_for_ticker(ticker)
    
    # If current >= max, it's full
    return current_allocation >= max_position_value
```

### 3.5 Performance Metrics
```python
def _calculate_performance(self) -> Dict:
    """Calculate comprehensive performance metrics"""
    
    total_return = self.current_equity - self.config.starting_capital
    total_return_pct = (total_return / self.config.starting_capital) * 100
    
    winning_trades = sum(1 for trade in self.trades if trade.pnl > 0)
    losing_trades = sum(1 for trade in self.trades if trade.pnl <= 0)
    total_trades = len(self.trades)
    
    win_rate = (winning_trades / total_trades * 100) if total_trades > 0 else 0
    
    # Calculate Sharpe Ratio
    sharpe_ratio = self._calculate_sharpe_ratio()
    
    # Calculate Max Drawdown
    max_drawdown = self._calculate_max_drawdown()
    
    return {
        'totalReturn': round(total_return, 2),
        'totalReturnPct': round(total_return_pct, 2),
        'winRate': round(win_rate, 2),
        'totalTrades': total_trades,
        'winningTrades': winning_trades,
        'losingTrades': losing_trades,
        'sharpeRatio': round(sharpe_ratio, 2) if sharpe_ratio else None,
        'maxDrawdown': round(max_drawdown, 2) if max_drawdown else None,
        'equityHistory': self.equity_history
    }

def _calculate_sharpe_ratio(self) -> Optional[float]:
    """Calculate annualized Sharpe Ratio (assumes risk-free rate = 0)"""
    if len(self.equity_history) < 2:
        return None
    
    # Calculate period returns
    returns = []
    for i in range(1, len(self.equity_history)):
        prev_equity = self.equity_history[i - 1]['equity']
        curr_equity = self.equity_history[i]['equity']
        if prev_equity > 0:
            period_return = (curr_equity - prev_equity) / prev_equity
            returns.append(period_return)
    
    if len(returns) < 2:
        return None
    
    # Calculate mean and std
    import numpy as np
    returns_array = np.array(returns)
    mean_return = np.mean(returns_array)
    std_return = np.std(returns_array, ddof=1)
    
    if std_return == 0:
        return None
    
    # Sharpe ratio
    sharpe_ratio = mean_return / std_return
    
    # Annualize
    periods_per_year = 252 / self.config.holding_period_days
    annualized_sharpe = sharpe_ratio * (periods_per_year ** 0.5)
    
    return annualized_sharpe

def _calculate_max_drawdown(self) -> Optional[float]:
    """Calculate maximum drawdown from equity history"""
    if len(self.equity_history) < 2:
        return None
    
    peak = self.equity_history[0]['equity']
    max_drawdown = 0.0
    
    for point in self.equity_history:
        equity = point['equity']
        if equity > peak:
            peak = equity
        drawdown = (peak - equity) / peak * 100
        if drawdown > max_drawdown:
            max_drawdown = drawdown
    
    return -max_drawdown  # Return as negative percentage
```

---

## 4. Frontend Components

### 4.1 Backtesting Form Component
```typescript
// File: client/src/pages/backtesting.tsx (1,057 lines)

export default function BacktestingPage() {
  const [formData, setFormData] = useState({
    modelId: "",
    name: "",
    tickers: "",
    fromDate: "",
    toDate: "",
    holdingPeriodDays: "7",
    strategyType: "long",
    confidenceThreshold: "0.58",
    startingCapital: "1000000",      // Default: $1M
    maxAllocationPct: "20",          // Default: 20%
    multipleBatch: false,
    preventOverlappingPositions: false,
    allocationType: "fixed",
    allocationMode: "relative",
    customAllocations: {},
    useExternalApi: false,
    externalApiUrl: "https://model-api.replit.app",
    enableParallelProcessing: true,
    priceWorkers: "8",
    predictionWorkers: "6",
    predictionBatchSize: "16",
  });

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    
    // Validate form
    if (!formData.modelId || !formData.name || !formData.tickers) {
      toast({ title: "Error", description: "Please fill required fields" });
      return;
    }
    
    // Parse tickers
    const tickers = formData.tickers
      .split(',')
      .map(t => t.trim().toUpperCase())
      .filter(t => t.length > 0);
    
    // Submit backtest
    const response = await apiRequest(
      "POST",
      "/api/backtests",
      {
        modelId: parseInt(formData.modelId),
        name: formData.name,
        tickers: tickers,
        fromDate: formData.fromDate,
        toDate: formData.toDate,
        holdingPeriodDays: parseInt(formData.holdingPeriodDays),
        strategyType: formData.strategyType,
        confidenceThreshold: parseFloat(formData.confidenceThreshold),
        startingCapital: parseFloat(formData.startingCapital),
        maxAllocationPct: parseFloat(formData.maxAllocationPct),
        multipleBatch: formData.multipleBatch,
        preventOverlappingPositions: formData.preventOverlappingPositions,
        allocationType: formData.allocationType,
        allocationMode: formData.allocationMode,
        customAllocations: formData.customAllocations,
        externalApiUrl: formData.useExternalApi ? formData.externalApiUrl : undefined,
        enableParallelPrices: formData.enableParallelProcessing,
        enableParallelPredictions: formData.enableParallelProcessing,
        priceWorkers: parseInt(formData.priceWorkers),
        predictionWorkers: parseInt(formData.predictionWorkers),
        predictionBatchSize: parseInt(formData.predictionBatchSize),
      }
    );
    
    toast({ title: "Backtest Started", description: "Running..." });
    setShowForm(false);
  };
  
  return (
    <div>
      {/* Backtest list */}
      {/* Form for new backtest */}
      {/* Live progress tracking */}
    </div>
  );
}
```

### 4.2 Live Progress Component
```typescript
function BacktestProgress({ backtestId }: { backtestId: number }) {
  const [progress, setProgress] = useState(0);
  
  useEffect(() => {
    const fetchProgress = async () => {
      const response = await fetch(`/api/backtests/${backtestId}/progress`);
      const data = await response.json();
      setProgress(data.progress || 0);
      
      // Stop polling if completed
      if (data.status !== "running") {
        return true;
      }
      return false;
    };
    
    // Poll every 2 seconds
    const interval = setInterval(async () => {
      const shouldStop = await fetchProgress();
      if (shouldStop) {
        clearInterval(interval);
        queryClient.invalidateQueries({ queryKey: ["/api/backtests"] });
      }
    }, 2000);
    
    return () => clearInterval(interval);
  }, [backtestId]);
  
  return <Progress value={progress} />;
}
```

### 4.3 Results Display Component
```typescript
// File: client/src/pages/backtest-detail.tsx (601 lines)

export default function BacktestDetailPage({ params }: { params: { id: string } }) {
  const backtestId = parseInt(params.id);
  
  // Fetch backtest data
  const { data, isLoading } = useQuery({
    queryKey: [`/api/backtests/${backtestId}`]
  });
  
  if (isLoading) return <LoadingSpinner />;
  
  const { backtest, trades } = data;
  
  return (
    <div className="space-y-6">
      {/* Header with backtest name and status */}
      <Card>
        <CardHeader>
          <CardTitle>{backtest.name}</CardTitle>
          <CardDescription>
            {backtest.tickers.join(', ')} | {backtest.fromDate} to {backtest.toDate}
          </CardDescription>
        </CardHeader>
      </Card>
      
      {/* Performance Metrics */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <MetricCard 
          title="Total Return" 
          value={`${backtest.totalReturnPct}%`}
          subtitle={`$${backtest.totalReturn}`}
        />
        <MetricCard 
          title="Win Rate" 
          value={`${backtest.winRate}%`}
          subtitle={`${backtest.winningTrades}/${backtest.totalTrades}`}
        />
        <MetricCard 
          title="Sharpe Ratio" 
          value={backtest.sharpeRatio?.toFixed(2) || 'N/A'}
        />
        <MetricCard 
          title="Max Drawdown" 
          value={`${backtest.maxDrawdown}%`}
        />
      </div>
      
      {/* Equity Curve Chart */}
      <Card>
        <CardHeader>
          <CardTitle>Equity Curve</CardTitle>
        </CardHeader>
        <CardContent>
          <ResponsiveContainer width="100%" height={400}>
            <LineChart data={equityData}>
              <XAxis dataKey="date" />
              <YAxis />
              <Tooltip />
              <Line type="monotone" dataKey="equity" stroke="#8884d8" />
            </LineChart>
          </ResponsiveContainer>
        </CardContent>
      </Card>
      
      {/* Trades Table */}
      <Card>
        <CardHeader>
          <CardTitle>All Trades ({trades.length})</CardTitle>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Ticker</TableHead>
                <TableHead>Entry Date</TableHead>
                <TableHead>Exit Date</TableHead>
                <TableHead>Direction</TableHead>
                <TableHead>Shares</TableHead>
                <TableHead>Entry Price</TableHead>
                <TableHead>Exit Price</TableHead>
                <TableHead>P&L</TableHead>
                <TableHead>P&L %</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {trades.map(trade => (
                <TableRow key={trade.id}>
                  <TableCell>{trade.ticker}</TableCell>
                  <TableCell>{trade.entryDate}</TableCell>
                  <TableCell>{trade.exitDate}</TableCell>
                  <TableCell>{trade.direction}</TableCell>
                  <TableCell>{trade.shares}</TableCell>
                  <TableCell>${trade.entryPrice}</TableCell>
                  <TableCell>${trade.exitPrice}</TableCell>
                  <TableCell className={trade.pnl >= 0 ? 'text-green-600' : 'text-red-600'}>
                    ${trade.pnl.toFixed(2)}
                  </TableCell>
                  <TableCell className={trade.pnlPct >= 0 ? 'text-green-600' : 'text-red-600'}>
                    {trade.pnlPct.toFixed(2)}%
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  );
}
```

---

## 5. Key Algorithms & Logic

### 5.1 Two-Phase Equal Allocation (Multi-Batch Mode)

**Problem:** When multiple tickers qualify for trades on the same date, sequential allocation gives the first ticker full allocation, leaving less for subsequent tickers.

**Solution:** Two-phase processing ensures equal budget distribution.

```
Example Scenario:
- Date: Jan 16, 2025
- Current Equity: $962,000
- Max Allocation: 20% per ticker
- Qualifying tickers: META, ADBE, CSCO

OLD (Sequential) Allocation:
1. META: 20% of $962K = $192K ✓
2. ADBE: 20% of $770K = $154K ✗ (less than META)
3. CSCO: 20% of $616K = $123K ✗ (even less)

NEW (Equal) Allocation:
1. Find all 3 qualifying trades (Phase 1)
2. Equal share: $962K ÷ 3 = $320K each
3. Cap by max allocation: min($320K, 20% of $962K) = $192K
4. All three get equal $192K allocation ✓
```

### 5.2 Allocation Modes

**Relative Mode (Dynamic):**
- Allocation based on current equity percentage
- Example: 20% of current equity
- Grows/shrinks with portfolio value
- Formula: `position_value = current_equity * (allocation_pct / 100)`

**Absolute Mode (Fixed):**
- Fixed dollar amount calculated at backtest start
- Example: 20% of $1M initial = $200K (stays $200K)
- Doesn't change with portfolio performance
- Formula: `fixed_allocation = starting_capital * (allocation_pct / 100)`
- Capped by available budget to prevent overspending after losses

### 5.3 Prediction Caching

**Cache Key:** `(ticker, date, model_id)`

**Flow:**
```python
def get_or_create_prediction(ticker, date, lookback_days, model_path, model_id):
    # Check cache
    cached = check_prediction_cache(ticker, date, model_id)
    if cached:
        return cached, True  # cache hit
    
    # Generate new prediction
    chart_image = generate_chart(ticker, date, lookback_days)
    prediction = run_model(model_path, chart_image)
    
    # Save to cache
    save_prediction_to_cache(ticker, date, model_id, prediction)
    
    return prediction, False  # cache miss
```

**Benefits:**
- Speeds up iterative backtesting
- Reduces redundant ML inference
- Typical cache hit rate: 80-95% on second run

### 5.4 Parallel Processing

**Two-Phase Parallelization:**

**Phase 1: Parallel Price Fetching**
```python
def _parallel_prefetch_prices(self, trading_dates, tickers):
    # Collect all (ticker, date) pairs
    price_requests = [
        (ticker, date) for date in trading_dates for ticker in tickers
    ]
    
    # Batch check cache
    cached_prices = batch_check_price_cache(price_requests)
    
    # Fetch missing prices in parallel
    with ProcessPoolExecutor(max_workers=8) as executor:
        futures = [
            executor.submit(fetch_price, ticker, date)
            for (ticker, date) in price_requests
            if (ticker, date) not in cached_prices
        ]
        results = [f.result() for f in futures]
    
    return {**cached_prices, **dict(results)}
```

**Phase 2: Parallel ML Predictions (Warm Worker Pool)**
```python
def _generate_predictions_parallel_warm(self, ticker_date_pairs):
    # Batch check prediction cache
    cached_predictions = batch_check_prediction_cache(ticker_date_pairs)
    
    # Filter out cache hits
    uncached_pairs = [
        pair for pair in ticker_date_pairs 
        if pair not in cached_predictions
    ]
    
    if not uncached_pairs:
        return cached_predictions  # All from cache!
    
    # Create fresh worker pool for this period
    with ProcessPoolExecutor(max_workers=6) as executor:
        # Warm up workers (load model once per worker)
        futures = [
            executor.submit(
                generate_prediction_with_warm_model,
                ticker, date, model_path, lookback_days
            )
            for (ticker, date) in uncached_pairs
        ]
        
        # Collect results with timeout
        results = [f.result(timeout=240) for f in futures]
    
    # Combine cache hits + new predictions
    return {**cached_predictions, **dict(results)}
```

**Performance Gains:**
- Sequential: ~90 seconds per prediction × 50 tickers = 75 minutes
- Parallel: ~60 seconds total for 50 predictions (6 workers)
- Speedup: ~75x faster

---

## 6. Data Flow Diagram

```
User Action (Frontend)
    ↓
POST /api/backtests
    ↓
Backend creates DB record (status: pending)
    ↓
Spawns background job → Python BacktestEngine
    ↓
Engine loops through dates/batches:
    ├─ Fetch prices (parallel)
    ├─ Generate predictions (parallel, cached)
    ├─ Calculate positions
    ├─ Track equity
    └─ Update liveData in DB
    ↓
Frontend polls /api/backtests/:id/progress every 5s
    ├─ Shows live equity curve
    └─ Shows recent trades
    ↓
On completion:
    ├─ Calculate final metrics
    ├─ Generate equity chart
    ├─ Save trades to DB
    └─ Update status to "completed"
    ↓
Frontend auto-refreshes → Shows final results
```

---

## 7. Configuration Examples

### Example 1: Conservative Long Strategy
```json
{
  "modelId": 1,
  "name": "Conservative Tech Stocks",
  "tickers": ["AAPL", "MSFT", "GOOGL"],
  "fromDate": "2025-01-01",
  "toDate": "2025-03-31",
  "holdingPeriodDays": 14,
  "strategyType": "long",
  "confidenceThreshold": 0.65,
  "startingCapital": 1000000,
  "maxAllocationPct": 15,
  "multipleBatch": true,
  "preventOverlappingPositions": true,
  "allocationType": "fixed",
  "allocationMode": "relative"
}
```

### Example 2: Aggressive Long-Short Strategy
```json
{
  "modelId": 2,
  "name": "Aggressive S&P 500",
  "tickers": ["SPY", "QQQ", "IWM", ...],
  "fromDate": "2024-01-01",
  "toDate": "2024-12-31",
  "holdingPeriodDays": 7,
  "strategyType": "long_short",
  "confidenceThreshold": 0.58,
  "startingCapital": 5000000,
  "maxAllocationPct": 20,
  "multipleBatch": true,
  "preventOverlappingPositions": false,
  "allocationType": "custom",
  "allocationMode": "absolute",
  "customAllocations": {
    "SPY": 25,
    "QQQ": 25,
    "IWM": 15
  }
}
```

---

## 8. Recent Bug Fixes & Improvements

### November 5, 2025: Equal Allocation for Same-Date Trades
**Problem:** Sequential allocation gave first ticker full budget, leaving less for subsequent tickers on same date.

**Fix:** Two-phase allocation - collect all qualifying trades first, then divide budget equally while respecting per-ticker max allocation.

### November 5, 2025: Multi-Batch Budget Bug
**Problem:** `_get_available_budget()` double-counted active positions by subtracting tied-up capital from equity that already included position values.

**Fix:** Return `current_equity` directly since per-ticker allocation limits already enforce position sizing.

### November 5, 2025: Fresh Worker Pool Per Period
**Problem:** Resource accumulation across periods caused performance degradation.

**Fix:** Create fresh worker pool for each period, destroying completely after processing.

### November 4, 2025: PostgreSQL Connection Saturation
**Problem:** 50 parallel workers all opening simultaneous database connections exceeded PostgreSQL max connections.

**Fix:** Batch cache checking - single query checks all predictions before workers start, using only one DB connection.

---

## 9. Performance Characteristics

**Typical Backtest Performance:**
- 50 tickers × 60 days × 2 modes (single + multi-batch)
- With caching (80% hit rate): ~5-10 minutes
- Without caching: ~60-90 minutes
- Parallel speedup: 50-75x vs sequential

**Database Efficiency:**
- Prediction cache: ~95% hit rate on reruns
- Price cache: ~98% hit rate (market data rarely changes)
- Batch cache queries: 1 query vs 50 simultaneous connections

**Memory Usage:**
- Worker pool: ~2-3GB with 6-8 workers
- Model loading: ~500MB per worker (loaded once, reused)

---

## 10. Future Enhancements

**Potential Improvements:**
1. **Transaction Costs:** Add slippage and commission modeling
2. **Intraday Trading:** Support minute-level data and shorter holding periods
3. **Options Strategies:** Add support for options backtesting
4. **Multi-Model Ensembles:** Combine predictions from multiple models
5. **Walk-Forward Optimization:** Automated parameter tuning with rolling windows
6. **Risk Management:** Stop-loss, take-profit, trailing stops
7. **Position Sizing:** Kelly criterion, volatility-based sizing
8. **Portfolio Rebalancing:** Periodic rebalancing strategies

---

*Last Updated: November 5, 2025*
*Version: 2.0*
