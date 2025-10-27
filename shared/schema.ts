import { pgTable, text, serial, integer, boolean, timestamp, real } from "drizzle-orm/pg-core";
import { createInsertSchema } from "drizzle-zod";
import { z } from "zod";

export const models = pgTable("models", {
  id: serial("id").primaryKey(),
  name: text("name").notNull(),
  filename: text("filename").notNull(),
  description: text("description"),
  status: text("status").notNull().default("uploading"), // uploading, loading, ready, error
  inputSize: text("input_size"), // e.g., "64x60"
  fileSize: integer("file_size"), // in bytes
  modelType: text("model_type").default("cnn"),
  lookbackDays: integer("lookback_days").notNull(), // 5, 20, or 60
  isMainModel: boolean("is_main_model").default(false), // Only one main model per lookbackDays
  confidence: real("confidence"),
  apiCalls: integer("api_calls").default(0),
  errorMessage: text("error_message"),
  createdAt: timestamp("created_at").defaultNow().notNull(),
  updatedAt: timestamp("updated_at").defaultNow().notNull(),
  isActive: boolean("is_active").default(true),
});

export const predictions = pgTable("predictions", {
  id: serial("id").primaryKey(),
  modelId: integer("model_id").references(() => models.id).notNull(),
  ticker: text("ticker").notNull(),
  asOfDate: text("as_of_date").notNull(),
  prediction: text("prediction").notNull(), // "up" or "down"
  confidence: real("confidence").notNull(),
  upProbability: real("up_probability"),
  downProbability: real("down_probability"),
  processingTime: real("processing_time"), // in seconds
  createdAt: timestamp("created_at").defaultNow().notNull(),
});

export const insertModelSchema = createInsertSchema(models).omit({
  id: true,
  createdAt: true,
  updatedAt: true,
});

export const insertPredictionSchema = createInsertSchema(predictions).omit({
  id: true,
  createdAt: true,
  processingTime: true,
});

export type InsertModel = z.infer<typeof insertModelSchema>;
export type Model = typeof models.$inferSelect;
export type InsertPrediction = z.infer<typeof insertPredictionSchema>;
export type Prediction = typeof predictions.$inferSelect;

// API schemas for file upload and prediction
export const uploadModelSchema = z.object({
  name: z.string().min(1),
  description: z.string().optional(),
  lookbackDays: z.enum(["5", "20", "60"], {
    errorMap: () => ({ message: "Lookback days must be 5, 20, or 60" })
  }).transform(val => parseInt(val)),
  replaceExisting: z.boolean().optional().default(false),
});

export const predictSchema = z.object({
  ticker: z.string().min(1, "Ticker symbol is required").max(10, "Ticker symbol too long"),
  asOfDate: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "Date must be in YYYY-MM-DD format"),
  lookbackDays: z.string().regex(/^(5|20|60)$/, "Must be 5, 20, or 60"),
});

export type UploadModel = z.infer<typeof uploadModelSchema>;
export type PredictRequest = z.infer<typeof predictSchema>;

// Backtesting tables
export const backtests = pgTable("backtests", {
  id: serial("id").primaryKey(),
  modelId: integer("model_id").references(() => models.id).notNull(),
  name: text("name").notNull(),
  tickers: text("tickers").notNull(), // Comma-separated list
  fromDate: text("from_date").notNull(),
  toDate: text("to_date").notNull(),
  holdingPeriodDays: integer("holding_period_days").notNull().default(7),
  strategyType: text("strategy_type").notNull().default("long"), // long, short, long_short
  confidenceThreshold: real("confidence_threshold").notNull().default(0.58),
  startingCapital: real("starting_capital").notNull().default(10000),
  maxAllocationPct: real("max_allocation_pct").notNull().default(100),
  multipleBatch: boolean("multiple_batch").notNull().default(false),
  status: text("status").notNull().default("pending"), // pending, running, completed, failed
  totalReturn: real("total_return"),
  totalReturnPct: real("total_return_pct"),
  winRate: real("win_rate"),
  totalTrades: integer("total_trades"),
  winningTrades: integer("winning_trades"),
  losingTrades: integer("losing_trades"),
  sharpeRatio: real("sharpe_ratio"),
  maxDrawdown: real("max_drawdown"),
  equityChartPath: text("equity_chart_path"),
  errorMessage: text("error_message"),
  createdAt: timestamp("created_at").defaultNow().notNull(),
  completedAt: timestamp("completed_at"),
});

export const backtestTrades = pgTable("backtest_trades", {
  id: serial("id").primaryKey(),
  backtestId: integer("backtest_id").references(() => backtests.id).notNull(),
  ticker: text("ticker").notNull(),
  entryDate: text("entry_date").notNull(),
  exitDate: text("exit_date").notNull(),
  entryPrice: real("entry_price").notNull(),
  exitPrice: real("exit_price").notNull(),
  shares: real("shares").notNull(),
  direction: text("direction").notNull(), // long or short
  pnl: real("pnl").notNull(),
  pnlPct: real("pnl_pct").notNull(),
  confidence: real("confidence").notNull(),
  prediction: text("prediction").notNull(), // up or down
  batchNumber: integer("batch_number").notNull().default(1),
});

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
  multipleBatch: z.boolean().default(false)
}).refine(
  (data) => !data.multipleBatch || data.maxAllocationPct < 100,
  {
    message: "Multiple Batch Mode requires Max Allocation to be less than 100% to create multiple batches",
    path: ["maxAllocationPct"]
  }
});

export type CreateBacktestRequest = z.infer<typeof createBacktestSchema>;
