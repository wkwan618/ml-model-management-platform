import { pgTable, serial, text, timestamp, integer, numeric, boolean, varchar, jsonb, uniqueIndex } from "drizzle-orm/pg-core";
import { createInsertSchema } from "drizzle-zod";
import { z } from "zod";
import { sql } from "drizzle-orm";

// Models table
export const models = pgTable("models", {
  id: serial("id").primaryKey(),
  name: text("name").notNull(),
  filename: text("filename").notNull(),
  description: text("description"),
  status: text("status").notNull().default("pending"),
  inputSize: text("input_size"),
  fileSize: integer("file_size"),
  modelType: text("model_type"),
  confidence: numeric("confidence", { precision: 5, scale: 4 }),
  apiCalls: integer("api_calls").default(0).notNull(),
  errorMessage: text("error_message"),
  createdAt: timestamp("created_at").notNull().defaultNow(),
  updatedAt: timestamp("updated_at").notNull().defaultNow(),
  isActive: boolean("is_active").default(true).notNull(),
  lookbackDays: integer("lookback_days").notNull(),
  isMainModel: boolean("is_main_model").default(false).notNull(),
});

// Predictions table
export const predictions = pgTable("predictions", {
  id: serial("id").primaryKey(),
  modelId: integer("model_id").notNull().references(() => models.id, { onDelete: "cascade" }),
  ticker: text("ticker").notNull(),
  asOfDate: text("as_of_date").notNull(),
  prediction: text("prediction").notNull(),
  confidence: numeric("confidence", { precision: 5, scale: 4 }),
  upProbability: numeric("up_probability", { precision: 10, scale: 9 }),
  downProbability: numeric("down_probability", { precision: 10, scale: 9 }),
  processingTimeMs: integer("processing_time_ms"),
  createdAt: timestamp("created_at").notNull().defaultNow(),
  chartImage: text("chart_image"),
});

// Backtesting tables
export const backtests = pgTable("backtests", {
  id: serial("id").primaryKey(),
  modelId: integer("model_id").notNull().references(() => models.id, { onDelete: "cascade" }),
  name: text("name").notNull(),
  tickers: text("tickers").array().notNull(),
  fromDate: text("from_date").notNull(),
  toDate: text("to_date").notNull(),
  holdingPeriodDays: integer("holding_period_days").notNull().default(7),
  strategyType: text("strategy_type").notNull().default("long"),
  confidenceThreshold: numeric("confidence_threshold", { precision: 3, scale: 2 }).notNull().default("0.58"),
  startingCapital: numeric("starting_capital", { precision: 12, scale: 2 }).notNull(),
  maxAllocationPct: numeric("max_allocation_pct", { precision: 5, scale: 2 }).notNull().default("20"),
  multipleBatch: boolean("multiple_batch").notNull().default(false),
  preventOverlappingPositions: boolean("prevent_overlapping_positions").notNull().default(false),
  allocationType: text("allocation_type").notNull().default("fixed"),
  allocationMode: text("allocation_mode").notNull().default("relative"),
  customAllocations: jsonb("custom_allocations"),
  monthlyAlignment: boolean("monthly_alignment").notNull().default(false),
  filterEarningsEvents: boolean("filter_earnings_events").notNull().default(false),
  entryTiming: text("entry_timing").notNull().default("same_day"),
  externalApiUrl: text("external_api_url"),
  status: text("status").notNull().default("pending"),
  progress: integer("progress").notNull().default(0),
  createdAt: timestamp("created_at").notNull().defaultNow(),
  completedAt: timestamp("completed_at"),
  totalReturn: numeric("total_return", { precision: 12, scale: 2 }),
  totalReturnPct: numeric("total_return_pct", { precision: 8, scale: 4 }),
  winRate: numeric("win_rate", { precision: 5, scale: 2 }),
  totalTrades: integer("total_trades"),
  winningTrades: integer("winning_trades"),
  losingTrades: integer("losing_trades"),
  sharpeRatio: numeric("sharpe_ratio", { precision: 8, scale: 4 }),
  maxDrawdown: numeric("max_drawdown", { precision: 8, scale: 4 }),
  equityChartPath: text("equity_chart_path"),
  equityHistory: jsonb("equity_history"),
  spyBenchmark: jsonb("spy_benchmark"),
  qqqBenchmark: jsonb("qqq_benchmark"),
  aumDeployedPct: numeric("aum_deployed_pct", { precision: 5, scale: 2 }),
  errorMessage: text("error_message"),
  cacheStats: jsonb("cache_stats"),
  liveData: jsonb("live_data"),
  tickerStats: jsonb("ticker_stats"),
});

export const backtestTrades = pgTable("backtest_trades", {
  id: serial("id").primaryKey(),
  backtestId: integer("backtest_id").notNull().references(() => backtests.id, { onDelete: "cascade" }),
  ticker: text("ticker").notNull(),
  signalDate: text("signal_date"),
  entryDate: text("entry_date").notNull(),
  exitDate: text("exit_date").notNull(),
  signalDatePrice: numeric("signal_date_price", { precision: 12, scale: 4 }),
  entryPrice: numeric("entry_price", { precision: 12, scale: 4 }).notNull(),
  exitPrice: numeric("exit_price", { precision: 12, scale: 4 }).notNull(),
  shares: numeric("shares", { precision: 12, scale: 4 }).notNull(),
  direction: text("direction").notNull(),
  pnl: numeric("pnl", { precision: 12, scale: 2 }).notNull(),
  pnlPct: numeric("pnl_pct", { precision: 8, scale: 4 }).notNull(),
  confidence: numeric("confidence", { precision: 5, scale: 4 }).notNull(),
  prediction: text("prediction").notNull(),
  batchNumber: integer("batch_number").notNull().default(1),
  isBlocked: boolean("is_blocked").notNull().default(false),
  blockReason: text("block_reason"),
});

// Price cache table for FMP API responses
export const priceCache = pgTable("price_cache", {
  id: serial("id").primaryKey(),
  ticker: text("ticker").notNull(),
  date: text("date").notNull(),
  open: numeric("open", { precision: 12, scale: 4 }).notNull(),
  high: numeric("high", { precision: 12, scale: 4 }).notNull(),
  low: numeric("low", { precision: 12, scale: 4 }).notNull(),
  close: numeric("close", { precision: 12, scale: 4 }).notNull(),
  volume: integer("volume").notNull(),
  createdAt: timestamp("created_at").notNull().defaultNow(),
}, (table) => ({
  tickerDateIdx: uniqueIndex("price_cache_ticker_date_idx").on(table.ticker, table.date),
}));

// Chart cache table for reusable chart images (model-agnostic)
export const chartCache = pgTable("chart_cache", {
  id: serial("id").primaryKey(),
  ticker: text("ticker").notNull(),
  asOfDate: text("as_of_date").notNull(),
  lookbackDays: integer("lookback_days").notNull(),
  imagePath: text("image_path").notNull(),
  imageSize: integer("image_size"),
  width: integer("width"),
  height: integer("height"),
  createdAt: timestamp("created_at").notNull().defaultNow(),
}, (table) => ({
  uniqueChartIdx: uniqueIndex("chart_cache_unique_idx").on(table.ticker, table.asOfDate, table.lookbackDays),
}));

// Admin jobs table for tracking background operations
export const adminJobs = pgTable("admin_jobs", {
  id: serial("id").primaryKey(),
  jobType: text("job_type").notNull(),
  status: text("status").notNull().default("pending"),
  startedAt: timestamp("started_at"),
  completedAt: timestamp("completed_at"),
  progress: integer("progress").default(0),
  totalItems: integer("total_items"),
  errorMessage: text("error_message"),
  result: jsonb("result"),
  createdAt: timestamp("created_at").notNull().defaultNow(),
});

// Portfolios table for saved ticker lists
export const portfolios = pgTable("portfolios", {
  id: serial("id").primaryKey(),
  name: text("name").notNull(),
  tickers: text("tickers").array().notNull(),
  description: text("description"),
  createdAt: timestamp("created_at").notNull().defaultNow(),
  updatedAt: timestamp("updated_at").notNull().defaultNow(),
});

// Prediction day stats table for correlation analysis (stores daily UP/DOWN ratios)
export const predictionDayStats = pgTable("prediction_day_stats", {
  id: serial("id").primaryKey(),
  jobId: integer("job_id").notNull().references(() => adminJobs.id, { onDelete: "cascade" }),
  modelId: integer("model_id").notNull().references(() => models.id, { onDelete: "cascade" }),
  portfolioId: integer("portfolio_id").notNull().references(() => portfolios.id, { onDelete: "cascade" }),
  date: text("date").notNull(),
  upCount: integer("up_count").notNull().default(0),
  downCount: integer("down_count").notNull().default(0),
  totalCount: integer("total_count").notNull().default(0),
  upRatio: numeric("up_ratio", { precision: 5, scale: 4 }),
  avgUpConfidence: numeric("avg_up_confidence", { precision: 5, scale: 4 }),
  avgDownConfidence: numeric("avg_down_confidence", { precision: 5, scale: 4 }),
  spyReturn: numeric("spy_return", { precision: 10, scale: 6 }),
  ndxReturn: numeric("ndx_return", { precision: 10, scale: 6 }),
  createdAt: timestamp("created_at").notNull().defaultNow(),
}, (table) => ({
  uniqueJobDateIdx: uniqueIndex("prediction_day_stats_job_date_idx").on(table.jobId, table.date),
}));

export const insertPredictionDayStatsSchema = createInsertSchema(predictionDayStats).omit({
  id: true,
  createdAt: true,
});

export type InsertPredictionDayStats = z.infer<typeof insertPredictionDayStatsSchema>;
export type PredictionDayStats = typeof predictionDayStats.$inferSelect;

export const insertPortfolioSchema = createInsertSchema(portfolios).omit({
  id: true,
  createdAt: true,
  updatedAt: true,
});

export type InsertPortfolio = z.infer<typeof insertPortfolioSchema>;
export type Portfolio = typeof portfolios.$inferSelect;

export const insertAdminJobSchema = createInsertSchema(adminJobs).omit({
  id: true,
  createdAt: true,
});

export type InsertAdminJob = z.infer<typeof insertAdminJobSchema>;
export type AdminJob = typeof adminJobs.$inferSelect;

export const insertChartCacheSchema = createInsertSchema(chartCache).omit({
  id: true,
  createdAt: true,
});

export type InsertChartCache = z.infer<typeof insertChartCacheSchema>;
export type ChartCache = typeof chartCache.$inferSelect;

export const insertModelSchema = createInsertSchema(models).omit({
  id: true,
  uploadedAt: true,
  status: true,
});

export type InsertModel = z.infer<typeof insertModelSchema>;
export type Model = typeof models.$inferSelect;

export const uploadModelSchema = z.object({
  name: z.string().min(1, "Model name is required").max(200, "Name is too long"),
  lookbackDays: z.number().int().positive("Lookback days must be a positive integer"),
});

export const predictSchema = z.object({
  ticker: z.string().min(1, "Ticker symbol is required").max(10, "Ticker symbol too long"),
  asOfDate: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "Date must be in YYYY-MM-DD format"),
  lookbackDays: z.string().regex(/^(5|20|60)$/, "Must be 5, 20, or 60"),
  modelId: z.number().int().positive().optional(),
  bypassCache: z.boolean().default(false).optional(),
});

export type UploadModel = z.infer<typeof uploadModelSchema>;
export type PredictRequest = z.infer<typeof predictSchema>;

export type Prediction = typeof predictions.$inferSelect;

export const insertPredictionSchema = createInsertSchema(predictions).omit({
  id: true,
  createdAt: true,
});

export type InsertPrediction = z.infer<typeof insertPredictionSchema>;

export const insertBacktestSchema = createInsertSchema(backtests).omit({
  id: true,
  createdAt: true,
  completedAt: true,
  totalReturn: true,
  totalReturnPct: true,
  winRate: true,
  totalTrades: true,
  winningTrades: true,
  losingTrades: true,
  sharpeRatio: true,
  maxDrawdown: true,
  equityChartPath: true,
  errorMessage: true,
});

export const insertBacktestTradeSchema = createInsertSchema(backtestTrades).omit({
  id: true,
});

export type InsertBacktest = z.infer<typeof insertBacktestSchema>;
export type Backtest = typeof backtests.$inferSelect;
export type InsertBacktestTrade = z.infer<typeof insertBacktestTradeSchema>;
export type BacktestTrade = typeof backtestTrades.$inferSelect;

// API schema for creating backtests
export const createBacktestSchema = z.object({
  modelId: z.number().int().positive("Model ID must be a positive integer"),
  name: z.string().min(1, "Backtest name is required").max(200, "Name is too long"),
  tickers: z.union([
    z.string().min(1, "At least one ticker is required"),
    z.array(z.string().min(1, "Ticker cannot be empty")).min(1, "At least one ticker is required")
  ]),
  fromDate: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "From date must be in YYYY-MM-DD format"),
  toDate: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "To date must be in YYYY-MM-DD format"),
  holdingPeriodDays: z.number().int().min(1, "Holding period must be at least 1 day").max(365, "Holding period cannot exceed 365 days").default(7),
  strategyType: z.enum(["long", "short", "long_short"], {
    errorMap: () => ({ message: "Strategy must be long, short, or long_short" })
  }).default("long"),
  confidenceThreshold: z.number().min(0, "Confidence threshold must be between 0 and 1").max(1, "Confidence threshold must be between 0 and 1").default(0.58),
  startingCapital: z.number().positive("Starting capital must be positive").default(10000),
  maxAllocationPct: z.number().min(0.1, "Allocation must be at least 0.1%").max(100, "Allocation cannot exceed 100%").default(100),
  multipleBatch: z.boolean().default(false),
  preventOverlappingPositions: z.boolean().default(false),
  allocationType: z.enum(["fixed", "custom"]).default("fixed"),
  allocationMode: z.enum(["relative", "absolute"]).default("relative"),
  monthlyAlignment: z.boolean().default(false),
  filterEarningsEvents: z.boolean().default(false),
  entryTiming: z.enum(["same_day", "next_day_standard", "next_day_signal_based"]).default("same_day"),
  customAllocations: z.record(z.string(), z.number().min(0.1).max(100)).optional(),
  externalApiUrl: z.string().url("Must be a valid URL").optional(),
  // Parallel processing configuration (optional, defaults to disabled)
  enableParallelPrices: z.boolean().default(false).optional(),
  enableParallelPredictions: z.boolean().default(false).optional(),
  priceWorkers: z.number().int().min(1).max(50).default(4).optional(),
  predictionWorkers: z.number().int().min(1).max(50).default(4).optional(),
  predictionBatchSize: z.number().int().min(1).max(100).default(5).optional(),
  // Cache bypass flags (optional, defaults to false)
  bypassPredictionCache: z.boolean().default(false).optional(),
  bypassChartCache: z.boolean().default(false).optional(),
  // External API-specific parallel processing limits (when using external API)
  externalApiPriceWorkers: z.number().int().min(1).max(50).default(10).optional(),
  externalApiPredictionWorkers: z.number().int().min(1).max(50).default(10).optional(),
  externalApiBatchSize: z.number().int().min(1).max(100).default(16).optional(),
}).refine(
  (data) => {
    if (data.allocationType === "custom") {
      return data.customAllocations !== undefined && Object.keys(data.customAllocations).length > 0;
    }
    return true;
  },
  {
    message: "Custom allocations are required when allocation type is custom",
    path: ["customAllocations"],
  }
);

export type CreateBacktestRequest = z.infer<typeof createBacktestSchema>;
