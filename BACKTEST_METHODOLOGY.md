# Backtest Methodology

## Overview
The backtesting system simulates a systematic trading strategy that uses machine learning predictions on financial chart patterns to make buy/sell decisions across a portfolio of stocks over a historical time period.

## Signal Generation

### Prediction Process
1. For each trading day, generate a visual price chart for each ticker using the specified lookback period (e.g., 5, 10, or 20 days of historical price data)
2. Feed the chart image into a trained PyTorch neural network model
3. Model outputs a directional prediction (Up/Down) with confidence score (0-1)

### Entry Criteria
A trade signal is generated when:
- The model's confidence score exceeds the configured threshold (default: 0.58)
- For long strategies: prediction = "Up"
- For short strategies: prediction = "Down"
- For long/short strategies: both directions are eligible

## Position Management

### Entry Execution
- **Entry Date**: The signal date (prediction made on close of this day)
- **Entry Price**: Opening price of the next trading day
- **Position Size**: Determined by allocation strategy (see Capital Allocation)

### Exit Execution
- **Exit Date**: Entry date + holding period (e.g., 7 days)
- **Exit Price**: Opening price on the exit date
- **No Intraday Management**: Positions are held for the full holding period regardless of interim price movement

### Overlapping Position Control
- **Prevent Overlapping**: When enabled, blocks new signals for a ticker if an existing position is still open
- **Multiple Batch Mode**: When enabled, allows multiple concurrent positions in the same ticker

## Capital Allocation

### Fixed Allocation (Default)
- Each position receives an equal percentage of current equity
- Example: With 20% max allocation, each trade uses 20% of available capital at entry time

### Dynamic Allocation
- **Relative Mode**: Position size as percentage of current equity (adjusts with account growth/decline)
- **Absolute Mode**: Position size as percentage of starting capital (fixed dollar amount)

### Custom Allocation
- Assign different allocation percentages to individual tickers
- Example: AAPL gets 25%, MSFT gets 15%, others get 10%

## Risk Management Features

### Earnings Event Filter
- **Purpose**: Avoid the unpredictable volatility around earnings announcements
- **Mechanism**: Queries FMP API for confirmed earnings dates
- **Rule**: Blocks any trade where the holding period overlaps with an earnings announcement
- **Example**: If earnings fall on the exit date, the trade is blocked entirely

### Capital Constraints
- Never opens positions if insufficient capital available
- Tracks deployed capital vs total equity in real-time
- Prevents over-leveraging beyond specified allocation limits

### Position Overlap Prevention
- Ensures no more than one position per ticker at any time (when enabled)
- Prevents concentration risk and improves portfolio diversification

## Monthly Alignment (Optional)
When enabled, entry dates align to a monthly schedule:
- Processes signals on the first trading day of each month
- Holds positions for the specified period from that monthly anchor
- Useful for testing monthly rebalancing strategies

## Performance Calculation

### Trade-Level Metrics
- **P&L**: (Exit Price - Entry Price) × Shares × Direction
- **P&L %**: (Exit Price / Entry Price - 1) × 100 × Direction
- **Direction**: +1 for long, -1 for short

### Portfolio-Level Metrics
- **Total Return**: Final equity - starting capital
- **Total Return %**: (Final equity / Starting capital - 1) × 100
- **Win Rate**: Winning trades / Total executed trades (excludes blocked trades)
- **Sharpe Ratio**: Risk-adjusted return metric
- **Max Drawdown**: Largest peak-to-trough equity decline

### Equity Curve
- Tracks account equity after each trade settlement
- Visualizes portfolio growth/decline over time
- Shows % of capital deployed (AUM utilization)

## Execution Workflow

1. **Initialization**: Set starting capital, load model, configure parameters
2. **Time Loop**: Iterate through each trading day in the backtest period
3. **Signal Generation**: For each ticker, check if a signal exists for today
4. **Position Entry**: If signal meets criteria and capital available, open position
5. **Position Tracking**: Monitor all open positions for exit timing
6. **Position Exit**: Close positions at holding period expiration
7. **Equity Update**: Update account equity with realized P&L
8. **Repeat**: Continue until end date reached
9. **Results**: Calculate final performance metrics and generate equity chart

## Key Assumptions

- **Execution**: All trades execute at next day's open price (no slippage modeling)
- **Liquidity**: Assumes sufficient liquidity to enter/exit at market prices
- **Costs**: No transaction costs or commissions modeled
- **Data**: Uses authentic historical price data from Financial Modeling Prep API
- **Market Hours**: Trading occurs on valid market trading days only
- **Model Consistency**: Same model used throughout entire backtest period
