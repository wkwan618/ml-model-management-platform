import { 
  models, 
  predictions, 
  backtests, 
  backtestTrades,
  portfolios,
  chartCache,
  adminJobs,
  predictionDayStats,
  type Model, 
  type InsertModel, 
  type Prediction, 
  type InsertPrediction,
  type Backtest,
  type InsertBacktest,
  type BacktestTrade,
  type InsertBacktestTrade,
  type Portfolio,
  type InsertPortfolio,
  type ChartCache,
  type InsertChartCache,
  type AdminJob,
  type InsertAdminJob,
  type PredictionDayStats,
  type InsertPredictionDayStats
} from "@shared/schema";
import { drizzle } from "drizzle-orm/postgres-js";
import { eq, and, desc } from "drizzle-orm";
import postgres from "postgres";

export interface IStorage {
  // Model management
  createModel(model: InsertModel): Promise<Model>;
  getModel(id: number): Promise<Model | undefined>;
  getAllModels(): Promise<Model[]>;
  getMainModelByLookbackDays(lookbackDays: number): Promise<Model | undefined>;
  updateModel(id: number, updates: Partial<InsertModel>): Promise<Model | undefined>;
  deleteModel(id: number): Promise<boolean>;
  setMainModel(id: number, lookbackDays: number): Promise<void>;
  
  // Prediction management
  createPrediction(prediction: InsertPrediction): Promise<Prediction>;
  getPrediction(ticker: string, asOfDate: string, modelId: number): Promise<Prediction | undefined>;
  getPredictionsByModel(modelId: number): Promise<Prediction[]>;
  incrementApiCalls(modelId: number): Promise<void>;
  
  // Backtest management
  createBacktest(backtest: InsertBacktest): Promise<Backtest>;
  getBacktest(id: number): Promise<Backtest | undefined>;
  getAllBacktests(): Promise<Backtest[]>;
  updateBacktest(id: number, updates: Partial<Backtest>): Promise<Backtest | undefined>;
  deleteBacktest(id: number): Promise<boolean>;
  createBacktestTrade(trade: InsertBacktestTrade): Promise<BacktestTrade>;
  getBacktestTrades(backtestId: number): Promise<BacktestTrade[]>;
  
  // Portfolio management
  createPortfolio(portfolio: InsertPortfolio): Promise<Portfolio>;
  getPortfolio(id: number): Promise<Portfolio | undefined>;
  getAllPortfolios(): Promise<Portfolio[]>;
  updatePortfolio(id: number, updates: Partial<InsertPortfolio>): Promise<Portfolio | undefined>;
  deletePortfolio(id: number): Promise<boolean>;
  
  // Chart cache management
  getChartCache(ticker: string, asOfDate: string, lookbackDays: number): Promise<ChartCache | undefined>;
  createChartCache(chart: InsertChartCache): Promise<ChartCache>;
  batchGetChartCache(keys: Array<{ticker: string, asOfDate: string, lookbackDays: number}>): Promise<Map<string, ChartCache>>;
  
  // Admin job management
  createAdminJob(job: InsertAdminJob): Promise<AdminJob>;
  getAdminJob(id: number): Promise<AdminJob | undefined>;
  getAllAdminJobs(): Promise<AdminJob[]>;
  updateAdminJob(id: number, updates: Partial<AdminJob>): Promise<AdminJob | undefined>;
  
  // Prediction day stats management (for correlation analysis)
  createPredictionDayStats(stats: InsertPredictionDayStats): Promise<PredictionDayStats>;
  getPredictionDayStatsByJob(jobId: number): Promise<PredictionDayStats[]>;
  deletePredictionDayStatsByJob(jobId: number): Promise<boolean>;
}

export class MemStorage implements IStorage {
  private models: Map<number, Model>;
  private predictions: Map<number, Prediction>;
  private currentModelId: number;
  private currentPredictionId: number;

  constructor() {
    this.models = new Map();
    this.predictions = new Map();
    this.currentModelId = 1;
    this.currentPredictionId = 1;
    
    // Add some initial demo models
    this.seedData();
  }

  private seedData() {
    // No demo models - start with empty state
    this.currentModelId = 1;
  }

  async createModel(insertModel: InsertModel): Promise<Model> {
    const id = this.currentModelId++;
    const now = new Date();
    const model: Model = {
      ...insertModel,
      id,
      createdAt: now,
      updatedAt: now,
    };
    this.models.set(id, model);
    return model;
  }

  async getModel(id: number): Promise<Model | undefined> {
    return this.models.get(id);
  }

  async getAllModels(): Promise<Model[]> {
    return Array.from(this.models.values()).sort((a, b) => b.createdAt.getTime() - a.createdAt.getTime());
  }

  async updateModel(id: number, updates: Partial<InsertModel>): Promise<Model | undefined> {
    const model = this.models.get(id);
    if (!model) return undefined;
    
    const updatedModel: Model = {
      ...model,
      ...updates,
      updatedAt: new Date(),
    };
    this.models.set(id, updatedModel);
    return updatedModel;
  }

  async deleteModel(id: number): Promise<boolean> {
    return this.models.delete(id);
  }

  async getMainModelByLookbackDays(lookbackDays: number): Promise<Model | undefined> {
    for (const model of this.models.values()) {
      if (model.lookbackDays === lookbackDays && model.isMainModel && model.status === "ready") {
        return model;
      }
    }
    return undefined;
  }

  async setMainModel(id: number, lookbackDays: number): Promise<void> {
    // First, unset any existing main model for this lookback period
    for (const model of this.models.values()) {
      if (model.lookbackDays === lookbackDays && model.isMainModel) {
        const updated = { ...model, isMainModel: false, updatedAt: new Date() };
        this.models.set(model.id, updated);
      }
    }
    
    // Set the new main model
    const model = this.models.get(id);
    if (model) {
      const updated = { ...model, isMainModel: true, updatedAt: new Date() };
      this.models.set(id, updated);
    }
  }

  async createPrediction(insertPrediction: InsertPrediction): Promise<Prediction> {
    const id = this.currentPredictionId++;
    const prediction: Prediction = {
      ...insertPrediction,
      id,
      processingTimeMs: null,
      createdAt: new Date(),
    };
    this.predictions.set(id, prediction);
    return prediction;
  }

  async getPrediction(ticker: string, asOfDate: string, modelId: number): Promise<Prediction | undefined> {
    for (const prediction of this.predictions.values()) {
      if (prediction.ticker === ticker && prediction.asOfDate === asOfDate && prediction.modelId === modelId) {
        return prediction;
      }
    }
    return undefined;
  }

  async getPredictionsByModel(modelId: number): Promise<Prediction[]> {
    return Array.from(this.predictions.values())
      .filter(p => p.modelId === modelId)
      .sort((a, b) => b.createdAt.getTime() - a.createdAt.getTime());
  }

  async incrementApiCalls(modelId: number): Promise<void> {
    const model = this.models.get(modelId);
    if (model) {
      model.apiCalls = (model.apiCalls || 0) + 1;
      model.updatedAt = new Date();
      this.models.set(modelId, model);
    }
  }

  async createBacktest(insertBacktest: InsertBacktest): Promise<Backtest> {
    throw new Error("Backtesting not supported in memory storage");
  }

  async getBacktest(id: number): Promise<Backtest | undefined> {
    throw new Error("Backtesting not supported in memory storage");
  }

  async getAllBacktests(): Promise<Backtest[]> {
    throw new Error("Backtesting not supported in memory storage");
  }

  async updateBacktest(id: number, updates: Partial<Backtest>): Promise<Backtest | undefined> {
    throw new Error("Backtesting not supported in memory storage");
  }

  async deleteBacktest(id: number): Promise<boolean> {
    throw new Error("Backtesting not supported in memory storage");
  }

  async createBacktestTrade(trade: InsertBacktestTrade): Promise<BacktestTrade> {
    throw new Error("Backtesting not supported in memory storage");
  }

  async getBacktestTrades(backtestId: number): Promise<BacktestTrade[]> {
    throw new Error("Backtesting not supported in memory storage");
  }

  async createPortfolio(portfolio: InsertPortfolio): Promise<Portfolio> {
    throw new Error("Portfolios not supported in memory storage");
  }

  async getPortfolio(id: number): Promise<Portfolio | undefined> {
    throw new Error("Portfolios not supported in memory storage");
  }

  async getAllPortfolios(): Promise<Portfolio[]> {
    throw new Error("Portfolios not supported in memory storage");
  }

  async updatePortfolio(id: number, updates: Partial<InsertPortfolio>): Promise<Portfolio | undefined> {
    throw new Error("Portfolios not supported in memory storage");
  }

  async deletePortfolio(id: number): Promise<boolean> {
    throw new Error("Portfolios not supported in memory storage");
  }

  async getChartCache(ticker: string, asOfDate: string, lookbackDays: number): Promise<ChartCache | undefined> {
    throw new Error("Chart cache not supported in memory storage");
  }

  async createChartCache(chart: InsertChartCache): Promise<ChartCache> {
    throw new Error("Chart cache not supported in memory storage");
  }

  async batchGetChartCache(keys: Array<{ticker: string, asOfDate: string, lookbackDays: number}>): Promise<Map<string, ChartCache>> {
    throw new Error("Chart cache not supported in memory storage");
  }
}

// Database implementation using PostgreSQL
export class DatabaseStorage implements IStorage {
  public db;

  constructor() {
    const connectionString = process.env.DATABASE_URL!;
    const client = postgres(connectionString);
    this.db = drizzle(client);
  }

  async createModel(insertModel: InsertModel): Promise<Model> {
    const [model] = await this.db.insert(models).values(insertModel).returning();
    return model;
  }

  async getModel(id: number): Promise<Model | undefined> {
    const [model] = await this.db.select().from(models).where(eq(models.id, id));
    return model;
  }

  async getAllModels(): Promise<Model[]> {
    return await this.db.select().from(models).orderBy(models.createdAt);
  }

  async getMainModelByLookbackDays(lookbackDays: number): Promise<Model | undefined> {
    const [model] = await this.db
      .select()
      .from(models)
      .where(and(eq(models.lookbackDays, lookbackDays), eq(models.isMainModel, true)));
    return model;
  }

  async updateModel(id: number, updates: Partial<InsertModel>): Promise<Model | undefined> {
    const [model] = await this.db
      .update(models)
      .set({ ...updates, updatedAt: new Date() })
      .where(eq(models.id, id))
      .returning();
    return model;
  }

  async deleteModel(id: number): Promise<boolean> {
    console.log(`Storage.deleteModel called for ID: ${id}`);
    
    // First check if model exists
    const existingModel = await this.getModel(id);
    if (!existingModel) {
      console.log(`Model ${id} does not exist in database`);
      return false;
    }
    
    console.log(`Found model to delete: ${existingModel.name}`);
    
    try {
      await this.db.delete(models).where(eq(models.id, id));
      console.log(`Delete operation completed`);
      
      // Check if model was actually deleted by trying to find it again
      const checkDeleted = await this.getModel(id);
      const wasDeleted = !checkDeleted;
      console.log(`Model deletion confirmed: ${wasDeleted}`);
      
      return wasDeleted;
    } catch (error) {
      console.log(`Delete operation failed:`, error);
      return false;
    }
  }

  async setMainModel(id: number, lookbackDays: number): Promise<void> {
    // First, unset any existing main model for this lookback period
    await this.db
      .update(models)
      .set({ isMainModel: false })
      .where(eq(models.lookbackDays, lookbackDays));
    
    // Then set the new main model
    await this.db
      .update(models)
      .set({ isMainModel: true })
      .where(eq(models.id, id));
  }

  async createPrediction(insertPrediction: InsertPrediction): Promise<Prediction> {
    const [prediction] = await this.db.insert(predictions).values(insertPrediction).returning();
    return prediction;
  }

  async getPrediction(ticker: string, asOfDate: string, modelId: number): Promise<Prediction | undefined> {
    const [prediction] = await this.db
      .select()
      .from(predictions)
      .where(and(
        eq(predictions.ticker, ticker),
        eq(predictions.asOfDate, asOfDate),
        eq(predictions.modelId, modelId)
      ));
    return prediction;
  }

  async getPredictionsByModel(modelId: number): Promise<Prediction[]> {
    return await this.db
      .select()
      .from(predictions)
      .where(eq(predictions.modelId, modelId))
      .orderBy(predictions.createdAt);
  }

  async incrementApiCalls(modelId: number): Promise<void> {
    // Get current model to increment API calls
    const model = await this.getModel(modelId);
    if (model) {
      await this.db
        .update(models)
        .set({ 
          apiCalls: (model.apiCalls || 0) + 1,
          updatedAt: new Date()
        })
        .where(eq(models.id, modelId));
    }
  }

  async createBacktest(insertBacktest: InsertBacktest): Promise<Backtest> {
    const [backtest] = await this.db.insert(backtests).values(insertBacktest).returning();
    return backtest;
  }

  async getBacktest(id: number): Promise<Backtest | undefined> {
    const [backtest] = await this.db.select().from(backtests).where(eq(backtests.id, id));
    return backtest;
  }

  async getAllBacktests(): Promise<Backtest[]> {
    return await this.db.select().from(backtests).orderBy(desc(backtests.createdAt));
  }

  async updateBacktest(id: number, updates: Partial<Backtest>): Promise<Backtest | undefined> {
    const [backtest] = await this.db
      .update(backtests)
      .set(updates)
      .where(eq(backtests.id, id))
      .returning();
    return backtest;
  }

  async deleteBacktest(id: number): Promise<boolean> {
    try {
      // First delete associated trades (cascade delete)
      await this.db.delete(backtestTrades).where(eq(backtestTrades.backtestId, id));
      
      // Then delete the backtest
      await this.db.delete(backtests).where(eq(backtests.id, id));
      
      return true;
    } catch (error) {
      console.error(`Error deleting backtest ${id}:`, error);
      return false;
    }
  }

  async createBacktestTrade(trade: InsertBacktestTrade): Promise<BacktestTrade> {
    const [backtestTrade] = await this.db.insert(backtestTrades).values(trade).returning();
    return backtestTrade;
  }

  async getBacktestTrades(backtestId: number): Promise<BacktestTrade[]> {
    return await this.db
      .select()
      .from(backtestTrades)
      .where(eq(backtestTrades.backtestId, backtestId));
  }

  async createPortfolio(portfolio: InsertPortfolio): Promise<Portfolio> {
    const [created] = await this.db.insert(portfolios).values(portfolio).returning();
    return created;
  }

  async getPortfolio(id: number): Promise<Portfolio | undefined> {
    const [portfolio] = await this.db.select().from(portfolios).where(eq(portfolios.id, id));
    return portfolio;
  }

  async getAllPortfolios(): Promise<Portfolio[]> {
    return await this.db.select().from(portfolios).orderBy(portfolios.name);
  }

  async updatePortfolio(id: number, updates: Partial<InsertPortfolio>): Promise<Portfolio | undefined> {
    const [portfolio] = await this.db
      .update(portfolios)
      .set({ ...updates, updatedAt: new Date() })
      .where(eq(portfolios.id, id))
      .returning();
    return portfolio;
  }

  async deletePortfolio(id: number): Promise<boolean> {
    try {
      await this.db.delete(portfolios).where(eq(portfolios.id, id));
      return true;
    } catch (error) {
      console.error(`Error deleting portfolio ${id}:`, error);
      return false;
    }
  }

  async getChartCache(ticker: string, asOfDate: string, lookbackDays: number): Promise<ChartCache | undefined> {
    const [cached] = await this.db
      .select()
      .from(chartCache)
      .where(
        and(
          eq(chartCache.ticker, ticker),
          eq(chartCache.asOfDate, asOfDate),
          eq(chartCache.lookbackDays, lookbackDays)
        )
      );
    return cached;
  }

  async createChartCache(chart: InsertChartCache): Promise<ChartCache> {
    const [created] = await this.db.insert(chartCache).values(chart).returning();
    return created;
  }

  async batchGetChartCache(keys: Array<{ticker: string, asOfDate: string, lookbackDays: number}>): Promise<Map<string, ChartCache>> {
    if (keys.length === 0) {
      return new Map();
    }

    // Build array of conditions for each key
    const conditions = keys.map(key =>
      and(
        eq(chartCache.ticker, key.ticker),
        eq(chartCache.asOfDate, key.asOfDate),
        eq(chartCache.lookbackDays, key.lookbackDays)
      )
    );

    // Query all matching cache entries
    const results = await this.db
      .select()
      .from(chartCache)
      .where(
        // @ts-ignore - drizzle-orm type issue with array of conditions
        sql`${chartCache.ticker} || '|' || ${chartCache.asOfDate} || '|' || ${chartCache.lookbackDays} IN (${sql.join(
          keys.map(k => sql`${k.ticker} || '|' || ${k.asOfDate} || '|' || ${k.lookbackDays}`),
          sql`, `
        )})`
      );

    // Build map keyed by "ticker|asOfDate|lookbackDays"
    const cacheMap = new Map<string, ChartCache>();
    for (const result of results) {
      const key = `${result.ticker}|${result.asOfDate}|${result.lookbackDays}`;
      cacheMap.set(key, result);
    }

    return cacheMap;
  }

  // Admin job management
  async createAdminJob(job: InsertAdminJob): Promise<AdminJob> {
    const [newJob] = await this.db.insert(adminJobs).values(job).returning();
    return newJob;
  }

  async getAdminJob(id: number): Promise<AdminJob | undefined> {
    const [job] = await this.db.select().from(adminJobs).where(eq(adminJobs.id, id));
    return job;
  }

  async getAllAdminJobs(): Promise<AdminJob[]> {
    return await this.db.select().from(adminJobs).orderBy(desc(adminJobs.createdAt));
  }

  async updateAdminJob(id: number, updates: Partial<AdminJob>): Promise<AdminJob | undefined> {
    const [updated] = await this.db
      .update(adminJobs)
      .set(updates)
      .where(eq(adminJobs.id, id))
      .returning();
    return updated;
  }
  
  // Prediction day stats management (for correlation analysis)
  async createPredictionDayStats(stats: InsertPredictionDayStats): Promise<PredictionDayStats> {
    const [created] = await this.db.insert(predictionDayStats).values(stats).returning();
    return created;
  }
  
  async getPredictionDayStatsByJob(jobId: number): Promise<PredictionDayStats[]> {
    return await this.db
      .select()
      .from(predictionDayStats)
      .where(eq(predictionDayStats.jobId, jobId))
      .orderBy(predictionDayStats.date);
  }
  
  async deletePredictionDayStatsByJob(jobId: number): Promise<boolean> {
    const result = await this.db
      .delete(predictionDayStats)
      .where(eq(predictionDayStats.jobId, jobId));
    return true;
  }
}

// Use database storage instead of memory storage
export const storage = new DatabaseStorage();

// Export database client for internal use by maintenance services
// Note: This is for internal use only (e.g., backfill scripts). Use storage interface for normal operations.
export const db = storage.db;
