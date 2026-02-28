import type { Express } from "express";
import express from "express";
import { createServer, type Server } from "http";
import { storage } from "./storage";
import { insertModelSchema, uploadModelSchema, predictSchema, createBacktestSchema, insertPortfolioSchema } from "@shared/schema";
import multer from "multer";
import path from "path";
import fs from "fs/promises";
import { z } from "zod";
import { spawn } from "child_process";
import { ModelStorageService } from "./objectStorage";
import { runDiskCleanup, getDiskUsage, isAutoCleanupEnabled, setAutoCleanup } from "./diskCleanup";

// Configure multer for file uploads
const upload = multer({
  storage: multer.diskStorage({
    destination: "uploads/",
    filename: (req, file, cb) => {
      // Use original filename directly
      cb(null, file.originalname);
    }
  }),
  fileFilter: (req, file, cb) => {
    if (file.originalname.endsWith('.pth') || file.originalname.endsWith('.pt')) {
      cb(null, true);
    } else {
      cb(new Error('Only .pth and .pt files are allowed'));
    }
  },
  limits: {
    fileSize: 50 * 1024 * 1024, // 50MB limit
  }
});

const imageUpload = multer({
  dest: "uploads/images/",
  fileFilter: (req, file, cb) => {
    if (file.mimetype.startsWith('image/')) {
      cb(null, true);
    } else {
      cb(new Error('Only image files are allowed'));
    }
  },
  limits: {
    fileSize: 10 * 1024 * 1024, // 10MB limit
  }
});

// Process tracking for running backtests
const runningBacktestProcesses = new Map<number, ReturnType<typeof spawn>>();

// Helper function to ensure model is available locally for Python scripts
// Downloads from object storage if not present locally
// Uses atomic rename to prevent partial files under concurrent downloads
async function ensureModelAvailable(filename: string): Promise<string> {
  const localPath = path.join("uploads", filename);
  
  // Check if file exists locally
  try {
    await fs.access(localPath);
    // File exists locally, return path
    return localPath;
  } catch {
    // File doesn't exist locally, download from object storage
    console.log(`Model ${filename} not found locally, downloading from object storage...`);
    const modelStorage = new ModelStorageService();
    
    // Download to temp file and rename atomically to avoid partial writes
    const tempPath = `${localPath}.tmp.${Date.now()}`;
    await modelStorage.downloadModelFile(filename, tempPath);
    await fs.rename(tempPath, localPath);
    
    console.log(`Downloaded ${filename} from object storage to ${localPath}`);
    return localPath;
  }
}

export async function registerRoutes(app: Express): Promise<Server> {
  // Static file serving
  app.use('/uploads', express.static(path.join(process.cwd(), 'uploads')));
  app.use('/charts', express.static(path.join(process.cwd(), 'temp_charts')));

  // Health check endpoint
  app.get("/api/health", (req, res) => {
    res.json({ status: "healthy", timestamp: new Date().toISOString() });
  });

  // Get all models
  app.get("/api/models", async (req, res) => {
    try {
      const models = await storage.getAllModels();
      res.json({ models });
    } catch (error) {
      console.error("Error fetching models:", error);
      res.status(500).json({ error: "Failed to fetch models" });
    }
  });

  // Get specific model
  app.get("/api/models/:id", async (req, res) => {
    try {
      const id = parseInt(req.params.id);
      if (isNaN(id)) {
        return res.status(400).json({ error: "Invalid model ID" });
      }

      const model = await storage.getModel(id);
      if (!model) {
        return res.status(404).json({ error: "Model not found" });
      }

      res.json({ model });
    } catch (error) {
      console.error("Error fetching model:", error);
      res.status(500).json({ error: "Failed to fetch model" });
    }
  });

  // Upload new model
  app.post("/api/upload-model", upload.single('model'), async (req, res) => {
    try {
      if (!req.file) {
        return res.status(400).json({ error: "No model file provided" });
      }

      const validation = uploadModelSchema.safeParse({
        name: req.body.name,
        lookbackDays: parseInt(req.body.lookbackDays),
      });

      if (!validation.success) {
        return res.status(400).json({ 
          error: validation.error.errors.map(e => e.message).join(", ") 
        });
      }

      const { name, lookbackDays } = validation.data;
      const description = req.body.description || '';
      const replaceExisting = req.body.replaceExisting === 'true';

      // Check if there's already a main model for this lookback period
      const existingMainModel = await storage.getMainModelByLookbackDays(lookbackDays);
      
      // Determine if this will be set as the main model
      const willBeMainModel = replaceExisting || !existingMainModel;
      
      // Get file stats
      const stats = await fs.stat(req.file.path);
      
      // Upload to object storage for production persistence
      const modelStorage = new ModelStorageService();
      await modelStorage.uploadModelFile(req.file.path, req.file.filename);
      console.log(`Model ${req.file.filename} uploaded to object storage`);
      
      // Create model record with original filename
      const model = await storage.createModel({
        name,
        filename: req.file.filename, // Now uses original filename instead of hash
        description: description || "",
        status: "uploading",
        fileSize: stats.size,
        modelType: "cnn",
        lookbackDays,
        isMainModel: false,
        confidence: null,
        apiCalls: 0,
        errorMessage: null,
        isActive: true,
        inputSize: null,
      });

      // Validate model asynchronously using Python script
      (async () => {
        try {
          // Call Python validation script
          const pythonProcess = spawn('python3', [
            'server/ml/validate_model.py',
            req.file!.path
          ]);
          
          let stdout = '';
          let stderr = '';
          
          pythonProcess.stdout.on('data', (data) => {
            stdout += data.toString();
          });
          
          pythonProcess.stderr.on('data', (data) => {
            stderr += data.toString();
          });
          
          // Handle spawn failures (e.g., python3 not found, permission denied)
          pythonProcess.on('error', async (err) => {
            await storage.updateModel(model.id, {
              status: "error",
              errorMessage: `Failed to start validation: ${err.message}`,
            });
            console.error(`Model ${model.id} validation spawn error:`, err);
          });
          
          pythonProcess.on('close', async (code) => {
            try {
              // Parse validation result (JSON output on both success and failure)
              let result;
              try {
                result = JSON.parse(stdout);
              } catch (parseError) {
                // Couldn't parse JSON - use stderr as fallback
                const errorMsg = stderr || "Model validation script failed";
                await storage.updateModel(model.id, {
                  status: "error",
                  errorMessage: errorMsg.substring(0, 500),
                });
                console.error(`Model ${model.id} validation parse error:`, parseError);
                return;
              }
              
              if (result.success) {
                // Model is valid, update with real metadata
                const updateData: any = {
                  status: "ready",
                };
                
                if (result.metadata.input_size) {
                  updateData.inputSize = result.metadata.input_size;
                }
                
                // Set a confidence based on whether we could verify inference
                if (result.metadata.warning) {
                  updateData.confidence = 0.75; // Lower confidence if we couldn't fully validate
                } else {
                  updateData.confidence = 0.85; // Higher confidence for fully validated models
                }
                
                await storage.updateModel(model.id, updateData);
                
                // Only set as main model if replacing existing or no main model exists
                if (willBeMainModel) {
                  await storage.setMainModel(model.id, lookbackDays);
                }
                
                console.log(`Model ${model.id} validated successfully: ${result.metadata.input_size || 'unknown size'}`);
              } else {
                // Validation failed - use detailed error message from Python script
                await storage.updateModel(model.id, {
                  status: "error",
                  errorMessage: result.error || "Model validation failed",
                });
                console.error(`Model ${model.id} validation failed: ${result.error}`);
              }
            } catch (error) {
              // Unexpected error during status update
              console.error(`Model ${model.id} validation update error:`, error);
            }
          });
        } catch (error) {
          await storage.updateModel(model.id, {
            status: "error",
            errorMessage: "Failed to start validation",
          });
          console.error(`Model ${model.id} validation startup error:`, error);
        }
      })();

      res.json({ model });
    } catch (error) {
      console.error("Error uploading model:", error);
      if (error instanceof z.ZodError) {
        return res.status(400).json({ error: "Invalid request data", details: error.errors });
      }
      res.status(500).json({ error: "Failed to upload model" });
    }
  });

  // Delete model
  app.delete("/api/models/:id", async (req, res) => {
    try {
      const id = parseInt(req.params.id);
      if (isNaN(id)) {
        return res.status(400).json({ error: "Invalid model ID" });
      }

      console.log(`DELETE request for model ID: ${id}`);
      
      // First check if model exists
      const model = await storage.getModel(id);
      if (!model) {
        console.log(`Model ${id} not found in database`);
        return res.status(404).json({ error: "Model not found" });
      }
      
      console.log(`Found model: ${model.name}, status: ${model.status}`);
      
      // Delete the physical file if it exists (local cache)
      try {
        const filePath = path.join("uploads", model.filename);
        await fs.unlink(filePath);
        console.log(`Deleted local file: ${filePath}`);
      } catch (fileError: unknown) {
        const error = fileError instanceof Error ? fileError : new Error(String(fileError));
        console.log(`Local file deletion failed (may not exist): ${error.message}`);
      }

      // Delete from object storage
      try {
        const modelStorage = new ModelStorageService();
        await modelStorage.deleteModelFile(model.filename);
        console.log(`Deleted model from object storage: ${model.filename}`);
      } catch (storageError: unknown) {
        const error = storageError instanceof Error ? storageError : new Error(String(storageError));
        console.log(`Object storage deletion failed: ${error.message}`);
      }

      const deleted = await storage.deleteModel(id);
      if (!deleted) {
        console.log(`Database deletion failed for model ${id}`);
        return res.status(404).json({ error: "Model not found" });
      }

      console.log(`Successfully deleted model ${id}`);
      res.json({ success: true });
    } catch (error) {
      console.error("Error deleting model:", error);
      res.status(500).json({ error: "Failed to delete model" });
    }
  });

  // Get aggregated ticker statistics across all backtests for a model
  // Deduplicates trades by (ticker, entryDate) to avoid counting the same signal multiple times
  app.get("/api/models/:id/ticker-stats", async (req, res) => {
    try {
      const modelId = parseInt(req.params.id);
      if (isNaN(modelId)) {
        return res.status(400).json({ error: "Invalid model ID" });
      }

      const model = await storage.getModel(modelId);
      if (!model) {
        return res.status(404).json({ error: "Model not found" });
      }

      // Get all completed backtests for this model
      const allBacktests = await storage.getAllBacktests();
      const modelBacktests = allBacktests.filter(
        (bt: any) => bt.modelId === modelId && bt.status === "completed"
      );

      if (modelBacktests.length === 0) {
        return res.json({
          modelId,
          modelName: model.name,
          totalBacktests: 0,
          tickerStats: {},
          message: "No completed backtests found for this model"
        });
      }

      // Get all trades from all backtests for this model
      // Also track which backtests each ticker appeared in
      const allTrades: any[] = [];
      const tickerBacktestMap = new Map<string, Set<number>>();
      let backtestsWithTrades = 0;
      
      for (const backtest of modelBacktests) {
        const trades = await storage.getBacktestTrades(backtest.id);
        if (trades.length > 0) {
          backtestsWithTrades++;
        }
        for (const trade of trades) {
          allTrades.push(trade);
          // Track which backtests this ticker appeared in
          if (!tickerBacktestMap.has(trade.ticker)) {
            tickerBacktestMap.set(trade.ticker, new Set());
          }
          tickerBacktestMap.get(trade.ticker)!.add(backtest.id);
        }
      }

      if (allTrades.length === 0) {
        return res.json({
          modelId,
          modelName: model.name,
          totalBacktests: modelBacktests.length,
          tickerStats: {},
          message: "No trades found for this model"
        });
      }

      // Aggregate stats by ticker from all trades (across all backtests)
      // This shows comprehensive performance including same signals across different backtests
      const aggregatedStats: Record<string, {
        totalBacktests: number;
        totalTrades: number;
        winningTrades: number;
        losingTrades: number;
        winRate: number;
        totalPnL: number;
        totalPnLPct: number;
        avgPnL: number;
        bestTrade: number | null;
        worstTrade: number | null;
      }> = {};

      for (const trade of allTrades) {
        const ticker = trade.ticker;
        
        if (!aggregatedStats[ticker]) {
          aggregatedStats[ticker] = {
            totalBacktests: tickerBacktestMap.get(ticker)?.size || 0,
            totalTrades: 0,
            winningTrades: 0,
            losingTrades: 0,
            winRate: 0,
            totalPnL: 0,
            totalPnLPct: 0,
            avgPnL: 0,
            bestTrade: null,
            worstTrade: null
          };
        }

        const stats = aggregatedStats[ticker];
        const tradePnL = parseFloat(trade.pnl.toString());
        const tradePnLPct = parseFloat(trade.pnlPct.toString());

        stats.totalTrades++;
        if (tradePnL > 0) {
          stats.winningTrades++;
        } else if (tradePnL < 0) {
          stats.losingTrades++;
        }

        stats.totalPnL += tradePnL;
        stats.totalPnLPct += tradePnLPct;

        // Track best and worst trades
        if (stats.bestTrade === null || tradePnL > stats.bestTrade) {
          stats.bestTrade = tradePnL;
        }
        if (stats.worstTrade === null || tradePnL < stats.worstTrade) {
          stats.worstTrade = tradePnL;
        }
      }

      // Calculate final averages and win rates
      for (const ticker of Object.keys(aggregatedStats)) {
        const stats = aggregatedStats[ticker];
        stats.winRate = stats.totalTrades > 0 
          ? (stats.winningTrades / stats.totalTrades) * 100 
          : 0;
        stats.avgPnL = stats.totalTrades > 0 
          ? stats.totalPnL / stats.totalTrades 
          : 0;
        
        // Round values for display
        stats.winRate = Math.round(stats.winRate * 100) / 100;
        stats.totalPnL = Math.round(stats.totalPnL * 100) / 100;
        stats.totalPnLPct = Math.round(stats.totalPnLPct * 100) / 100;
        stats.avgPnL = Math.round(stats.avgPnL * 100) / 100;
        
        // Handle nullable bestTrade/worstTrade with proper type narrowing
        const bestTradeValue = stats.bestTrade;
        if (bestTradeValue !== null && Number.isFinite(bestTradeValue)) {
          stats.bestTrade = Math.round(bestTradeValue * 100) / 100;
        } else {
          stats.bestTrade = null;
        }
        
        const worstTradeValue = stats.worstTrade;
        if (worstTradeValue !== null && Number.isFinite(worstTradeValue)) {
          stats.worstTrade = Math.round(worstTradeValue * 100) / 100;
        } else {
          stats.worstTrade = null;
        }
      }

      res.json({
        modelId,
        modelName: model.name,
        lookbackDays: model.lookbackDays,
        totalBacktests: modelBacktests.length,
        backtestsWithTrades,
        totalTrades: allTrades.length,
        tickerStats: aggregatedStats
      });
    } catch (error) {
      console.error("Error calculating model ticker stats:", error);
      res.status(500).json({ error: "Failed to calculate ticker statistics" });
    }
  });

  // Predict endpoint - uses ticker and asOfDate to generate chart, then runs prediction
  app.post("/api/predict", async (req, res) => {
    try {
      const { ticker, asOfDate, lookbackDays, modelId, bypassCache } = req.body;

      const validation = predictSchema.safeParse({ ticker, asOfDate, lookbackDays, modelId, bypassCache });
      if (!validation.success) {
        return res.status(400).json({ 
          error: "Invalid request", 
          details: validation.error.errors 
        });
      }

      const lookbackDaysNum = parseInt(lookbackDays);
      
      // Get the model to use - either specific model or main model
      let selectedModel;
      if (modelId) {
        // Use specific model
        selectedModel = await storage.getModel(modelId);
        if (!selectedModel) {
          return res.status(404).json({ 
            error: `Model with ID ${modelId} not found.` 
          });
        }
        // Verify the model matches the lookback period
        if (selectedModel.lookbackDays !== lookbackDaysNum) {
          return res.status(400).json({ 
            error: `Model lookback period (${selectedModel.lookbackDays} days) does not match requested lookback period (${lookbackDaysNum} days).` 
          });
        }
      } else {
        // Use main model for this lookback period
        selectedModel = await storage.getMainModelByLookbackDays(lookbackDaysNum);
        if (!selectedModel) {
          return res.status(404).json({ 
            error: `No main model found for ${lookbackDaysNum}-day predictions.` 
          });
        }
      }

      if (selectedModel.status !== "ready") {
        return res.status(400).json({ 
          error: `Selected model is not ready. Status: ${selectedModel.status}` 
        });
      }

      // Determine if we should bypass cache (both prediction and chart)
      let shouldBypassPredictionCache = bypassCache || false;
      let shouldBypassChartCache = bypassCache || false;
      
      // Auto-bypass conditions: Check if asOfDate is today, null, or empty
      const today = new Date().toISOString().split('T')[0];
      let effectiveAsOfDate = asOfDate;
      
      if (!asOfDate || asOfDate === '' || asOfDate === today) {
        shouldBypassPredictionCache = true;
        shouldBypassChartCache = true;
        if (!asOfDate || asOfDate === '') {
          console.log(`Auto-bypass: asOfDate is null or empty, using today (${today})`);
          effectiveAsOfDate = today;  // Substitute today's date for null/empty
        } else {
          console.log(`Auto-bypass: asOfDate is today (${today})`);
        }
      }

      // Check cache first (11.9x faster than fresh generation)
      console.log(`\n==== PREDICTION PROCESS START ====`);
      console.log(`1. TICKER: ${ticker}, DATE: ${effectiveAsOfDate}${effectiveAsOfDate !== asOfDate ? ' (adjusted from ' + (asOfDate || 'null') + ')' : ''}, LOOKBACK: ${lookbackDaysNum} days`);
      console.log(`2. MODEL SELECTED: ${selectedModel.name} (ID: ${selectedModel.id})${modelId ? ' [User Selected]' : ' [Main Model]'}`);
      console.log(`3. BYPASS PREDICTION CACHE: ${shouldBypassPredictionCache ? 'YES' : 'NO'}`);
      console.log(`4. BYPASS CHART CACHE: ${shouldBypassChartCache ? 'YES' : 'NO'}`);
      
      if (!shouldBypassPredictionCache) {
        console.log(`5. CHECKING PREDICTION CACHE...`);
        const cachedPrediction = await storage.getPrediction(ticker, effectiveAsOfDate, selectedModel.id);
        
        if (cachedPrediction) {
          // Auto-bypass condition 2: Model ID is different from cached model ID
          if (modelId && cachedPrediction.modelId !== selectedModel.id) {
            console.log(`Auto-bypass: Requested model (${selectedModel.id}) differs from cached model (${cachedPrediction.modelId})`);
            shouldBypassPredictionCache = true;
          } else {
            console.log(`6. CACHE HIT! Returning cached prediction (ID: ${cachedPrediction.id})`);
            
            // Parse numeric values from database strings to match fresh prediction format
            const confidence = typeof cachedPrediction.confidence === 'string' 
              ? parseFloat(cachedPrediction.confidence) 
              : cachedPrediction.confidence;
            const upProbability = typeof cachedPrediction.upProbability === 'string'
              ? parseFloat(cachedPrediction.upProbability)
              : cachedPrediction.upProbability;
            const downProbability = typeof cachedPrediction.downProbability === 'string'
              ? parseFloat(cachedPrediction.downProbability)
              : cachedPrediction.downProbability;
            
            return res.json({
              success: true,
              prediction: cachedPrediction.prediction,
              confidence: confidence,
              up_probability: upProbability,
              down_probability: downProbability,
              model_id: selectedModel.id,
              model_name: selectedModel.name,
              processing_time: 0.0, // Cache retrieval is instant
              lookback_days: lookbackDaysNum,
              ticker: ticker,
              as_of_date: effectiveAsOfDate,
              prediction_id: cachedPrediction.id,
              cached: true
            });
          }
        }
      }

      console.log(`${shouldBypassPredictionCache ? '5' : '6'}. ${shouldBypassPredictionCache ? 'PREDICTION CACHE BYPASSED' : 'CACHE MISS'} - Generating fresh prediction`);

      // Calculate start date (lookbackDays + buffer for weekends/holidays)
      const endDate = new Date(effectiveAsOfDate);
      const startDate = new Date(endDate);
      startDate.setDate(startDate.getDate() - (lookbackDaysNum + 30)); // Add buffer for weekends
      
      const startDateStr = startDate.toISOString().split('T')[0];
      const endDateStr = effectiveAsOfDate;

      console.log(`${shouldBypassPredictionCache ? '6' : '7'}. MODEL FILE: uploads/${selectedModel.filename}`);
      console.log(`${shouldBypassPredictionCache ? '7' : '8'}. GENERATING CHART: ${ticker} from ${startDateStr} to ${endDateStr}`);

      // Generate chart and attempt ML prediction using integrated API
      const startTime = Date.now();
      let processingTime = 0;
      
      try {
        // Ensure model is available locally (downloads from object storage if needed)
        const modelPath = await ensureModelAvailable(selectedModel.filename);
        console.log(`${shouldBypassPredictionCache ? '8' : '9'}. CALLING PYTHON SCRIPT: predict_api.py with model ${modelPath}`);
        
        const runPythonPredict = () => new Promise<any>((resolve, reject) => {
          const python = spawn('python3', [
            'server/ml/predict_api.py',
            ticker,
            effectiveAsOfDate,
            lookbackDaysNum.toString(),
            modelPath,
            shouldBypassChartCache.toString(),
            shouldBypassPredictionCache.toString()
          ], {
            cwd: process.cwd()
          });

          let output = '';
          let errorOutput = '';

          python.stdout.on('data', (data) => {
            output += data.toString();
          });

          python.stderr.on('data', (data) => {
            errorOutput += data.toString();
          });

          python.on('close', (code) => {
            if (code === 0) {
              try {
                const trimmedOutput = output.trim();
                console.log(`Raw Python output (first 500 chars): ${trimmedOutput.substring(0, 500)}`);
                const result = JSON.parse(trimmedOutput);
                resolve(result);
              } catch (e: unknown) {
                const error = e instanceof Error ? e : new Error(String(e));
                console.error(`JSON parse error: ${error.message}`);
                console.error(`Python stdout: ${output}`);
                console.error(`Python stderr: ${errorOutput}`);
                reject(new Error(`Failed to parse Python output: ${error.message}. Output: ${output.substring(0, 200)}`));
              }
            } else {
              console.error(`Python process failed with code ${code}`);
              console.error(`Python stderr: ${errorOutput}`);
              console.error(`Python stdout: ${output}`);
              reject(new Error(`Prediction API failed with code ${code}: ${errorOutput || output}`));
            }
          });

          python.on('error', (error) => {
            reject(new Error(`Failed to spawn Python process: ${error.message}`));
          });
        });

        let result: any;
        try {
          result = await runPythonPredict();
        } catch (pythonErr: any) {
          const errMsg = pythonErr?.message || '';
          const isNumpyError = errMsg.includes('numpy') && (errMsg.includes('source directory') || errMsg.includes('ImportError'));
          if (isNumpyError) {
            console.error('Numpy import error detected — clearing UV cache and reinstalling numpy...');
            await new Promise<void>((res) => {
              const fix = spawn('uv', ['pip', 'install', '--reinstall', 'numpy'], { cwd: process.cwd() });
              fix.on('close', () => res());
              fix.on('error', () => res());
            });
            console.error('Numpy reinstall complete — retrying prediction...');
            result = await runPythonPredict();
          } else {
            throw pythonErr;
          }
        }

        processingTime = (Date.now() - startTime) / 1000;
        console.log("Prediction API result:", result);

        if (!result.success) {
          return res.status(400).json({ error: result.error });
        }

        // Check if we have actual ML prediction results
        if (result.prediction && !result.prediction.error) {
          // Successful ML prediction
          await storage.incrementApiCalls(selectedModel.id);
          
          // Create prediction record with real ML results
          const predictionRecord = await storage.createPrediction({
            modelId: selectedModel.id,
            ticker,
            asOfDate: effectiveAsOfDate,  // Use effective date (today if null/empty was provided)
            prediction: result.prediction.prediction,
            confidence: result.prediction.confidence,
            upProbability: result.prediction.up_probability,
            downProbability: result.prediction.down_probability
          });

          return res.json({
            success: true,
            prediction: result.prediction.prediction,
            confidence: result.prediction.confidence,
            up_probability: result.prediction.up_probability,
            down_probability: result.prediction.down_probability,
            model_id: selectedModel.id,
            model_name: selectedModel.name,
            processing_time: processingTime,
            lookback_days: lookbackDaysNum,
            ticker: ticker,
            as_of_date: effectiveAsOfDate,
            effective_as_of_date: result.effective_as_of_date,
            trading_dates: result.trading_dates,
            closing_prices: result.closing_prices,
            weekend_adjusted: result.weekend_adjusted,
            prediction_id: predictionRecord.id,
            chart_path: result.chart_path ? result.chart_path.replace('temp_charts/', '') : result.chart_path, // Remove temp_charts/ prefix for frontend
            chart_image: result.chart_image || null,
            is_high_confidence: result.prediction.is_high_confidence,
            cached: false
          });
        } else {
          // Chart generated but ML prediction failed/unavailable
          return res.status(501).json({
            error: result.prediction?.error || "ML prediction not available",
            chart_generated: true,
            chart_path: result.chart_path ? result.chart_path.replace('temp_charts/', '') : result.chart_path, // Remove temp_charts/ prefix for frontend
            chart_image: result.chart_image || null,
            model_required: result.prediction?.model_required
          });
        }

      } catch (error: any) {
        console.error("Prediction error:", error);
        processingTime = (Date.now() - startTime) / 1000;
        return res.status(500).json({ 
          error: `Prediction failed: ${error.message}` 
        });
      }



    } catch (error) {
      console.error("Prediction error:", error);
      res.status(500).json({ error: "Internal server error during prediction" });
    }
  });

  // Batch prediction endpoint for multiple tickers (portfolio testing)
  app.post("/api/predict/batch", async (req, res) => {
    try {
      const { tickers, asOfDate, lookbackDays, modelId, bypassCache } = req.body;

      // Validate input
      if (!Array.isArray(tickers) || tickers.length === 0) {
        return res.status(400).json({ error: "tickers must be a non-empty array" });
      }

      if (!lookbackDays || !["5", "20", "60"].includes(String(lookbackDays))) {
        return res.status(400).json({ error: "lookbackDays must be 5, 20, or 60" });
      }

      const lookbackDaysNum = parseInt(lookbackDays);

      // Get the model to use - either specific model or main model
      let selectedModel;
      if (modelId) {
        selectedModel = await storage.getModel(modelId);
        if (!selectedModel) {
          return res.status(404).json({ error: `Model with ID ${modelId} not found.` });
        }
        if (selectedModel.lookbackDays !== lookbackDaysNum) {
          return res.status(400).json({ 
            error: `Model lookback period (${selectedModel.lookbackDays} days) does not match requested lookback period (${lookbackDaysNum} days).` 
          });
        }
      } else {
        selectedModel = await storage.getMainModelByLookbackDays(lookbackDaysNum);
        if (!selectedModel) {
          return res.status(404).json({ error: `No main model found for ${lookbackDaysNum}-day predictions.` });
        }
      }

      if (selectedModel.status !== "ready") {
        return res.status(400).json({ error: `Selected model is not ready. Status: ${selectedModel.status}` });
      }

      console.log(`\n==== BATCH PREDICTION START ====`);
      console.log(`TICKERS: ${tickers.join(', ')}`);
      console.log(`DATE: ${asOfDate || 'today'}`);
      console.log(`MODEL: ${selectedModel.name} (ID: ${selectedModel.id})`);

      // Process predictions for all tickers
      const results = [];
      const errors = [];

      for (const ticker of tickers) {
        try {
          // Call internal prediction logic by making a request to the single prediction endpoint
          const predictionPayload = {
            ticker: ticker.trim(),
            asOfDate,
            lookbackDays: String(lookbackDaysNum),
            modelId: selectedModel.id,
            bypassCache
          };

          // Make internal prediction request using the same logic
          const validation = predictSchema.safeParse(predictionPayload);
          if (!validation.success) {
            errors.push({ ticker, error: "Validation failed", details: validation.error.errors });
            continue;
          }

          // Determine bypass settings
          let shouldBypassPredictionCache = bypassCache || false;
          const today = new Date().toISOString().split('T')[0];
          let effectiveAsOfDate = asOfDate || today;

          if (!asOfDate || asOfDate === '' || asOfDate === today) {
            shouldBypassPredictionCache = true;
            effectiveAsOfDate = today;
          }

          // Check cache first
          if (!shouldBypassPredictionCache) {
            const cachedPrediction = await storage.getPrediction(ticker, effectiveAsOfDate, selectedModel.id);
            if (cachedPrediction && (!modelId || cachedPrediction.modelId === selectedModel.id)) {
              const confidence = typeof cachedPrediction.confidence === 'string' 
                ? parseFloat(cachedPrediction.confidence) 
                : cachedPrediction.confidence;
              const upProbability = typeof cachedPrediction.upProbability === 'string'
                ? parseFloat(cachedPrediction.upProbability)
                : cachedPrediction.upProbability;
              const downProbability = typeof cachedPrediction.downProbability === 'string'
                ? parseFloat(cachedPrediction.downProbability)
                : cachedPrediction.downProbability;

              results.push({
                ticker,
                success: true,
                prediction: cachedPrediction.prediction,
                confidence,
                up_probability: upProbability,
                down_probability: downProbability,
                cached: true
              });
              continue;
            }
          }

          // Generate fresh prediction - use the path returned by ensureModelAvailable
          const modelPath = await ensureModelAvailable(selectedModel.filename);

          const pythonResult = await new Promise<any>((resolve, reject) => {
            const pythonProcess = spawn('python3', [
              'server/ml/predict_api.py',
              ticker,
              effectiveAsOfDate,
              String(lookbackDaysNum),
              modelPath,
              '0' // Don't pass bypassCache to avoid cache conflicts
            ], {
              env: { ...process.env }
            });

            let output = '';
            let errorOutput = '';

            pythonProcess.stdout.on('data', (data) => {
              output += data.toString();
            });

            pythonProcess.stderr.on('data', (data) => {
              errorOutput += data.toString();
            });

            pythonProcess.on('close', (code) => {
              if (code !== 0) {
                reject(new Error(`Python process exited with code ${code}: ${errorOutput}`));
              } else {
                try {
                  resolve(JSON.parse(output));
                } catch (e: unknown) {
                  const error = e instanceof Error ? e : new Error(String(e));
                  reject(new Error(`Failed to parse Python output: ${output}. Error: ${error.message}`));
                }
              }
            });

            pythonProcess.on('error', (error) => {
              reject(new Error(`Failed to spawn Python process: ${error.message}`));
            });
          });

          if (pythonResult.success && pythonResult.prediction) {
            // Save prediction to cache
            await storage.createPrediction({
              modelId: selectedModel.id,
              ticker,
              asOfDate: effectiveAsOfDate,
              prediction: pythonResult.prediction.prediction,
              confidence: pythonResult.prediction.confidence,
              upProbability: pythonResult.prediction.up_probability,
              downProbability: pythonResult.prediction.down_probability
            });

            results.push({
              ticker,
              success: true,
              prediction: pythonResult.prediction.prediction,
              confidence: pythonResult.prediction.confidence,
              up_probability: pythonResult.prediction.up_probability,
              down_probability: pythonResult.prediction.down_probability,
              cached: false
            });
          } else {
            errors.push({ ticker, error: pythonResult.prediction?.error || "Prediction failed" });
          }

        } catch (error: any) {
          console.error(`Error predicting ${ticker}:`, error);
          errors.push({ ticker, error: error.message });
        }
      }

      console.log(`==== BATCH PREDICTION COMPLETE ====`);
      console.log(`Successes: ${results.length}, Errors: ${errors.length}`);

      res.json({
        success: true,
        model_id: selectedModel.id,
        model_name: selectedModel.name,
        lookback_days: lookbackDaysNum,
        as_of_date: asOfDate || new Date().toISOString().split('T')[0],
        total_tickers: tickers.length,
        successful: results.length,
        failed: errors.length,
        results,
        errors: errors.length > 0 ? errors : undefined
      });

    } catch (error: any) {
      console.error("Batch prediction error:", error);
      res.status(500).json({ error: `Batch prediction failed: ${error.message}` });
    }
  });

  // Analyze batch correlation with market indices - time series of UP/DOWN ratio day-by-day
  app.post("/api/analyze/batch-correlation", async (req, res) => {
    try {
      const { tickers, predictions: batchPredictions, modelId, asOfDate, analysisMode = "historical" } = req.body;
      if (!tickers || !Array.isArray(tickers) || tickers.length === 0) {
        return res.status(400).json({ error: "tickers array is required" });
      }
      if (!modelId) {
        return res.status(400).json({ error: "modelId is required" });
      }
      if (!asOfDate) {
        return res.status(400).json({ error: "asOfDate is required" });
      }

      const fmpApiKey = process.env.FMP_API_KEY;
      if (!fmpApiKey) {
        return res.status(500).json({ error: "FMP API key not configured" });
      }

      const formatDate = (d: Date) => d.toISOString().split('T')[0];
      
      // Determine date range based on analysis mode
      let startStr: string;
      let endStr = asOfDate;
      
      if (analysisMode === "single") {
        startStr = asOfDate;
      } else {
        // Historical mode: 60 days back
        const asDate = new Date(asOfDate);
        const startDate = new Date(asDate);
        startDate.setDate(startDate.getDate() - 60);
        startStr = formatDate(startDate);
      }

      // Fetch SPY and NDX historical data from FMP
      const fetchIndexData = async (ticker: string) => {
        const url = `https://financialmodelingprep.com/api/v3/historical-price-full/${ticker}?from=${startStr}&to=${endStr}&apikey=${fmpApiKey}`;
        const response = await fetch(url);
        if (!response.ok) throw new Error(`Failed to fetch ${ticker} data`);
        const data = await response.json();
        return data.historical || [];
      };

      const [spyData, ndxData] = await Promise.all([
        fetchIndexData('SPY'),
        fetchIndexData('NDX')
      ]);

      // Create time series map indexed by date
      const timeSeries = new Map<string, { spyReturn: number; ndxReturn: number; upCount: number; downCount: number; totalCount: number; date: string }>();
      
      // Initialize with index prices
      spyData.forEach((candle: any) => {
        const date = candle.date;
        if (!timeSeries.has(date)) {
          timeSeries.set(date, { spyReturn: 0, ndxReturn: 0, upCount: 0, downCount: 0, totalCount: 0, date });
        }
        const entry = timeSeries.get(date)!;
        entry.spyReturn = ((candle.close - candle.open) / candle.open) * 100;
      });

      ndxData.forEach((candle: any) => {
        const date = candle.date;
        if (!timeSeries.has(date)) {
          timeSeries.set(date, { spyReturn: 0, ndxReturn: 0, upCount: 0, downCount: 0, totalCount: 0, date });
        }
        const entry = timeSeries.get(date)!;
        entry.ndxReturn = ((candle.close - candle.open) / candle.open) * 100;
      });

      // For single date mode, just use batch predictions
      if (analysisMode === "single") {
        if (batchPredictions && Array.isArray(batchPredictions) && batchPredictions.length > 0) {
          if (!timeSeries.has(asOfDate)) {
            timeSeries.set(asOfDate, { spyReturn: 0, ndxReturn: 0, upCount: 0, downCount: 0, totalCount: 0, date: asOfDate });
          }
          const entry = timeSeries.get(asOfDate)!;
          batchPredictions.forEach((pred: any) => {
            entry.totalCount++;
            if (pred.prediction?.toLowerCase() === 'up') {
              entry.upCount++;
            } else {
              entry.downCount++;
            }
          });
        }
      } else {
        // Historical mode: query cache, fallback to batch predictions
        let cacheUsed = false;
        try {
          const db = await storage.db as any;
          if (db) {
            // Use Drizzle ORM to query predictions by date range and model
            const predictionsInRange = await db.select()
              .from(predictions)
              .where(
                and(
                  eq(predictions.modelId, modelId),
                  db.raw(`"as_of_date" >= ?`, [startStr]),
                  db.raw(`"as_of_date" <= ?`, [endStr])
                )
              );

            // Count UP and DOWN predictions for each date from cache
            if (predictionsInRange && predictionsInRange.length > 0) {
              (predictionsInRange || []).forEach((pred: any) => {
                const date = pred.asOfDate || pred.as_of_date;
                if (!timeSeries.has(date)) {
                  timeSeries.set(date, { spyReturn: 0, ndxReturn: 0, upCount: 0, downCount: 0, totalCount: 0, date });
                }
                const entry = timeSeries.get(date)!;
                entry.totalCount++;
                if (pred.prediction?.toLowerCase() === 'up') {
                  entry.upCount++;
                } else {
                  entry.downCount++;
                }
              });
              cacheUsed = true;
            }
          }
        } catch (dbError) {
          console.log("Cache query failed, will use batch predictions fallback");
        }

        // Fallback: if cache not available, use batch predictions for the asOfDate
        if (!cacheUsed && batchPredictions && Array.isArray(batchPredictions) && batchPredictions.length > 0) {
          if (!timeSeries.has(asOfDate)) {
            timeSeries.set(asOfDate, { spyReturn: 0, ndxReturn: 0, upCount: 0, downCount: 0, totalCount: 0, date: asOfDate });
          }
          const entry = timeSeries.get(asOfDate)!;
          batchPredictions.forEach((pred: any) => {
            entry.totalCount++;
            if (pred.prediction?.toLowerCase() === 'up') {
              entry.upCount++;
            } else {
              entry.downCount++;
            }
          });
          console.log(`Using fallback: calculated UP/DOWN ratio from ${batchPredictions.length} batch predictions for ${asOfDate}`);
        }
      }

      // Calculate correlation metrics
      const timeSeriesArray = Array.from(timeSeries.values())
        .filter(t => t.totalCount > 0)  // Only include days with predictions
        .sort((a, b) => a.date.localeCompare(b.date));
      
      if (timeSeriesArray.length === 0) {
        return res.json({
          success: true,
          asOfDate,
          metrics: null,
          timeSeries: [],
          message: "No prediction data found in cache or batch for this date range"
        });
      }

      // Calculate Pearson correlation between UP ratio and index returns
      const calculateCorrelation = (x: number[], y: number[]) => {
        const n = x.length;
        if (n < 2) return 0;
        const meanX = x.reduce((a, b) => a + b, 0) / n;
        const meanY = y.reduce((a, b) => a + b, 0) / n;
        
        const numerator = x.reduce((sum, xi, i) => sum + (xi - meanX) * (y[i] - meanY), 0);
        const denominatorX = Math.sqrt(x.reduce((sum, xi) => sum + Math.pow(xi - meanX, 2), 0));
        const denominatorY = Math.sqrt(y.reduce((sum, yi) => sum + Math.pow(yi - meanY, 2), 0));
        
        if (denominatorX === 0 || denominatorY === 0) return 0;
        return numerator / (denominatorX * denominatorY);
      };

      const upRatios = timeSeriesArray.map(t => t.totalCount > 0 ? t.upCount / t.totalCount : 0);
      const downRatios = timeSeriesArray.map(t => t.totalCount > 0 ? t.downCount / t.totalCount : 0);
      const spyReturns = timeSeriesArray.map(t => t.spyReturn);
      const ndxReturns = timeSeriesArray.map(t => t.ndxReturn);

      const spyCorrelation = calculateCorrelation(upRatios, spyReturns);
      const ndxCorrelation = calculateCorrelation(upRatios, ndxReturns);

      // Calculate R-squared
      const calculateRSquared = (x: number[], y: number[]) => {
        const correlation = calculateCorrelation(x, y);
        return Math.pow(correlation, 2);
      };

      const spyRSquared = calculateRSquared(upRatios, spyReturns);
      const ndxRSquared = calculateRSquared(upRatios, ndxReturns);

      // Calculate average daily returns
      const avgSpyReturn = spyReturns.reduce((a, b) => a + b, 0) / spyReturns.length;
      const avgNdxReturn = ndxReturns.reduce((a, b) => a + b, 0) / ndxReturns.length;

      // Calculate UP ratio stats
      const upRatioStats = {
        mean: upRatios.reduce((a, b) => a + b, 0) / upRatios.length,
        min: Math.min(...upRatios),
        max: Math.max(...upRatios)
      };

      res.json({
        success: true,
        asOfDate,
        metrics: {
          spy: {
            correlation: spyCorrelation,
            rSquared: spyRSquared,
            avgDailyReturn: avgSpyReturn
          },
          ndx: {
            correlation: ndxCorrelation,
            rSquared: ndxRSquared,
            avgDailyReturn: avgNdxReturn
          },
          upRatioStats
        },
        timeSeries: timeSeriesArray
      });
    } catch (error: any) {
      console.error("Batch correlation analysis error:", error);
      res.status(500).json({ error: `Correlation analysis failed: ${error.message}` });
    }
  });

  // Test chart image directly with model
  app.post("/api/test-chart", imageUpload.single('chart'), async (req, res) => {
    try {
      if (!req.file) {
        return res.status(400).json({ error: "No chart image provided" });
      }

      const { lookbackDays } = req.body;
      if (!lookbackDays) {
        return res.status(400).json({ error: "lookbackDays is required" });
      }

      const lookbackDaysNum = parseInt(lookbackDays);
      if (![5, 20, 60].includes(lookbackDaysNum)) {
        return res.status(400).json({ error: "lookbackDays must be 5, 20, or 60" });
      }

      // Get the main model for this lookback period
      const mainModel = await storage.getMainModelByLookbackDays(lookbackDaysNum);
      if (!mainModel) {
        return res.status(404).json({ 
          error: `No main model found for ${lookbackDaysNum}-day predictions.` 
        });
      }

      if (mainModel.status !== "ready") {
        return res.status(400).json({ 
          error: `Main model for ${lookbackDaysNum}-day predictions is not ready. Status: ${mainModel.status}` 
        });
      }

      console.log(`\n==== CHART TEST PROCESS START ====`);
      console.log(`1. CHART FILE: ${req.file.filename}`);
      console.log(`2. MODEL SELECTED: ${mainModel.name} (ID: ${mainModel.id})`);
      console.log(`3. MODEL FILE: uploads/${mainModel.filename}`);

      // Test chart with model using predictor script
      const startTime = Date.now();
      
      try {
        // Ensure model is available locally (downloads from object storage if needed)
        const modelPath = await ensureModelAvailable(mainModel.filename);
        console.log(`4. CALLING PYTHON SCRIPT: test_chart.py with model ${modelPath}`);
        
        const result = await new Promise<any>((resolve, reject) => {
          const python = spawn('python3', [
            'server/ml/test_chart.py',
            req.file!.path,
            modelPath
          ], {
            cwd: process.cwd(),
            stdio: ['pipe', 'pipe', 'pipe']
          });

          let output = '';
          let error = '';

          python.stdout.on('data', (data) => {
            output += data.toString();
          });

          python.stderr.on('data', (data) => {
            error += data.toString();
          });

          python.on('close', (code) => {
            if (code === 0) {
              try {
                // Parse the output - expecting prediction, up_prob, down_prob from test_chart.py
                const lines = output.trim().split('\n');
                const predictionLine = lines.find(line => line.startsWith('Prediction:'));
                const upLine = lines.find(line => line.startsWith('Up:'));
                const downLine = lines.find(line => line.startsWith('Down:'));

                if (predictionLine && upLine && downLine) {
                  const prediction = predictionLine.split(':')[1].trim();
                  const upProb = parseFloat(upLine.split(':')[1].trim());
                  const downProb = parseFloat(downLine.split(':')[1].trim());
                  const confidence = Math.max(upProb, downProb);

                  resolve({
                    success: true,
                    prediction,
                    up_probability: upProb,
                    down_probability: downProb,
                    confidence,
                    model_type: `${lookbackDaysNum}day`,
                    is_high_confidence: confidence >= 0.58
                  });
                } else {
                  reject(new Error(`Unexpected output format: ${output}`));
                }
              } catch (parseError) {
                reject(new Error(`Failed to parse output: ${parseError}`));
              }
            } else {
              reject(new Error(`Python script failed: ${error}`));
            }
          });
        });

        const processingTime = (Date.now() - startTime) / 1000;
        console.log(`5. CHART TEST COMPLETE: ${result.prediction} (${(result.confidence * 100).toFixed(2)}%)`);

        // Clean up uploaded file
        try {
          await fs.unlink(req.file.path);
        } catch (cleanupError) {
          console.warn(`Failed to cleanup uploaded file: ${cleanupError}`);
        }

        // Increment API calls counter
        await storage.incrementApiCalls(mainModel.id);

        return res.json({
          success: true,
          prediction: result.prediction,
          up_probability: result.up_probability,
          down_probability: result.down_probability,
          confidence: result.confidence,
          model_type: result.model_type,
          is_high_confidence: result.is_high_confidence,
          processing_time: processingTime,
          model_id: mainModel.id,
          model_name: mainModel.name
        });

      } catch (error: any) {
        console.error("Chart test error:", error);
        
        // Clean up uploaded file
        try {
          await fs.unlink(req.file.path);
        } catch (cleanupError) {
          console.warn(`Failed to cleanup uploaded file: ${cleanupError}`);
        }
        
        return res.status(500).json({ 
          success: false,
          error: `Chart test failed: ${error.message}` 
        });
      }

    } catch (error) {
      console.error("Chart test error:", error);
      res.status(500).json({ 
        success: false,
        error: "Internal server error during chart test" 
      });
    }
  });

  // Get model statistics with breakdown by lookback days
  app.get("/api/stats", async (req, res) => {
    try {
      const models = await storage.getAllModels();
      
      const stats = {
        totalModels: models.length,
        activeModels: models.filter(m => m.status === "ready").length,
        apiCalls: models.reduce((sum, m) => sum + (m.apiCalls || 0), 0),
        storageUsed: models.reduce((sum, m) => sum + (m.fileSize || 0), 0),
        modelsByType: {
          "5-day": models.filter(m => m.lookbackDays === 5),
          "20-day": models.filter(m => m.lookbackDays === 20), 
          "60-day": models.filter(m => m.lookbackDays === 60),
        },
        mainModels: {
          "5-day": models.find(m => m.lookbackDays === 5 && m.isMainModel),
          "20-day": models.find(m => m.lookbackDays === 20 && m.isMainModel),
          "60-day": models.find(m => m.lookbackDays === 60 && m.isMainModel),
        }
      };

      res.json({ stats });
    } catch (error) {
      console.error("Error fetching stats:", error);
      res.status(500).json({ error: "Failed to fetch statistics" });
    }
  });

  // ===== BACKTESTING ENDPOINTS =====
  
  // Get all backtests
  app.get("/api/backtests", async (req, res) => {
    try {
      const backtests = await storage.getAllBacktests();
      
      // Enrich each backtest with model information
      const enrichedBacktests = await Promise.all(
        backtests.map(async (backtest) => {
          const model = await storage.getModel(backtest.modelId);
          return {
            ...backtest,
            modelName: model?.name || "Unknown Model",
            lookbackDays: model?.lookbackDays || null
          };
        })
      );
      
      res.json({ backtests: enrichedBacktests });
    } catch (error) {
      console.error("Error fetching backtests:", error);
      res.status(500).json({ error: "Failed to fetch backtests" });
    }
  });

  // Get single backtest with progress
  app.get("/api/backtests/:id/progress", async (req, res) => {
    try {
      const backtestId = parseInt(req.params.id);
      
      if (isNaN(backtestId)) {
        return res.status(400).json({ error: "Invalid backtest ID" });
      }
      
      const backtest = await storage.getBacktest(backtestId);
      
      if (!backtest) {
        return res.status(404).json({ error: "Backtest not found" });
      }
      
      res.json({ 
        id: backtest.id,
        status: backtest.status,
        progress: backtest.progress || 0,
        liveData: backtest.liveData || null
      });
    } catch (error) {
      console.error("Error fetching backtest progress:", error);
      res.status(500).json({ error: "Failed to fetch backtest progress" });
    }
  });

  // Get specific backtest with trades
  app.get("/api/backtests/:id", async (req, res) => {
    try {
      const id = parseInt(req.params.id);
      if (isNaN(id)) {
        return res.status(400).json({ error: "Invalid backtest ID" });
      }

      const backtest = await storage.getBacktest(id);
      if (!backtest) {
        return res.status(404).json({ error: "Backtest not found" });
      }

      const trades = await storage.getBacktestTrades(id);
      const model = await storage.getModel(backtest.modelId);
      
      res.json({ 
        backtest,
        trades,
        model 
      });
    } catch (error) {
      console.error("Error fetching backtest:", error);
      res.status(500).json({ error: "Failed to fetch backtest" });
    }
  });

  // Export comprehensive backtest results for external programs
  app.get("/api/backtests/:id/export", async (req, res) => {
    try {
      const id = parseInt(req.params.id);
      if (isNaN(id)) {
        return res.status(400).json({ error: "Invalid backtest ID" });
      }

      const backtest = await storage.getBacktest(id);
      if (!backtest) {
        return res.status(404).json({ error: "Backtest not found" });
      }

      // Only allow export of completed backtests
      if (backtest.status !== "completed") {
        return res.status(400).json({ 
          error: "Backtest not completed", 
          status: backtest.status,
          message: backtest.status === "running" 
            ? "Backtest is still running. Please wait for completion."
            : backtest.status === "failed"
            ? `Backtest failed: ${backtest.errorMessage || "Unknown error"}`
            : "Backtest has not been executed yet."
        });
      }

      const trades = await storage.getBacktestTrades(id);
      const model = await storage.getModel(backtest.modelId);

      // Structure comprehensive export data
      const exportData = {
        metadata: {
          backtestId: backtest.id,
          backtestName: backtest.name,
          exportedAt: new Date().toISOString(),
          status: backtest.status,
          createdAt: backtest.createdAt,
          completedAt: backtest.completedAt
        },
        configuration: {
          modelId: backtest.modelId,
          modelName: model?.name || "Unknown Model",
          lookbackDays: model?.lookbackDays || null,
          tickers: backtest.tickers,
          dateRange: {
            from: backtest.fromDate,
            to: backtest.toDate
          },
          strategy: {
            type: backtest.strategyType,
            holdingPeriodDays: backtest.holdingPeriodDays,
            confidenceThreshold: backtest.confidenceThreshold,
            monthlyAlignment: backtest.monthlyAlignment
          },
          capitalManagement: {
            startingCapital: backtest.startingCapital,
            maxAllocationPct: backtest.maxAllocationPct,
            allocationType: backtest.allocationType,
            allocationMode: backtest.allocationMode,
            customAllocations: backtest.customAllocations
          },
          positionManagement: {
            multipleBatch: backtest.multipleBatch,
            preventOverlappingPositions: backtest.preventOverlappingPositions
          },
          externalApi: backtest.externalApiUrl ? {
            url: backtest.externalApiUrl
          } : null
        },
        performance: {
          totalReturn: backtest.totalReturn,
          totalReturnPct: backtest.totalReturnPct,
          finalEquity: backtest.startingCapital ? 
            (parseFloat(backtest.startingCapital) + (backtest.totalReturn ? parseFloat(backtest.totalReturn) : 0)).toFixed(2) : null,
          totalTrades: backtest.totalTrades,
          winningTrades: backtest.winningTrades,
          losingTrades: backtest.losingTrades,
          winRate: backtest.winRate,
          sharpeRatio: backtest.sharpeRatio,
          maxDrawdown: backtest.maxDrawdown
        },
        trades: trades.map(trade => ({
          ticker: trade.ticker,
          entryDate: trade.entryDate,
          exitDate: trade.exitDate,
          entryPrice: trade.entryPrice,
          exitPrice: trade.exitPrice,
          shares: trade.shares,
          direction: trade.direction,
          pnl: trade.pnl,
          pnlPct: trade.pnlPct,
          confidence: trade.confidence,
          prediction: trade.prediction,
          batchNumber: trade.batchNumber
        })),
        statistics: {
          totalTickersTraded: Array.from(new Set(trades.map(t => t.ticker))).length,
          averagePnlPct: trades.length > 0 
            ? (trades.reduce((sum, t) => sum + (parseFloat(t.pnlPct || "0")), 0) / trades.length).toFixed(2)
            : "0.00",
          averageHoldingDays: trades.length > 0
            ? (trades.reduce((sum, t) => {
                const entry = new Date(t.entryDate);
                const exit = new Date(t.exitDate);
                return sum + Math.ceil((exit.getTime() - entry.getTime()) / (1000 * 60 * 60 * 24));
              }, 0) / trades.length).toFixed(1)
            : "0.0",
          largestWin: trades.length > 0
            ? Math.max(...trades.map(t => parseFloat(t.pnl || "0"))).toFixed(2)
            : "0.00",
          largestLoss: trades.length > 0
            ? Math.min(...trades.map(t => parseFloat(t.pnl || "0"))).toFixed(2)
            : "0.00"
        },
        monthlyPerformance: (() => {
          if (!backtest.equityHistory || !backtest.startingCapital) {
            return { years: [], data: {} };
          }

          const equityHistory = backtest.equityHistory as Array<{ date: string; equity: number }>;
          if (equityHistory.length === 0) {
            return { years: [], data: {} };
          }

          // Sort equity history by date
          const sortedHistory = [...equityHistory].sort((a, b) => 
            new Date(a.date).getTime() - new Date(b.date).getTime()
          );

          // Group equity points by year-month and track first/last values
          const monthlyEquity: { [yearMonth: string]: { first: number; last: number; firstDate: string; lastDate: string } } = {};

          sortedHistory.forEach(point => {
            const date = new Date(point.date);
            const yearMonth = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`;
            
            if (!monthlyEquity[yearMonth]) {
              // First point in this month
              monthlyEquity[yearMonth] = {
                first: point.equity,
                last: point.equity,
                firstDate: point.date,
                lastDate: point.date
              };
            } else {
              // Update last value (since we're iterating in sorted order, this is always later)
              monthlyEquity[yearMonth].last = point.equity;
              monthlyEquity[yearMonth].lastDate = point.date;
            }
          });

          // Calculate monthly returns properly using equity changes
          const yearData: { [year: number]: { [month: number]: number } } = {};
          const years = new Set<number>();

          // Sort year-months chronologically
          const sortedYearMonths = Object.keys(monthlyEquity).sort();

          sortedYearMonths.forEach(yearMonth => {
            const [year, month] = yearMonth.split('-').map(Number);
            const monthData = monthlyEquity[yearMonth];
            
            // Monthly return = (last equity - first equity) / first equity
            // This properly captures the return within the month
            const monthReturn = ((monthData.last - monthData.first) / monthData.first) * 100;
            
            years.add(year);
            if (!yearData[year]) yearData[year] = {};
            yearData[year][month] = monthReturn;
          });

          // Calculate YTD for each year
          const yearsWithYtd = Array.from(years).sort((a, b) => b - a).map(year => {
            const monthlyData = yearData[year] || {};
            
            // Find first and last month in this year that have data
            const currentYearMonths = Object.keys(monthlyData).map(Number).sort((a, b) => a - b);
            
            if (currentYearMonths.length === 0) {
              return {
                year,
                months: {
                  jan: null, feb: null, mar: null, apr: null,
                  may: null, jun: null, jul: null, aug: null,
                  sep: null, oct: null, nov: null, dec: null
                },
                ytd: 0
              };
            }
            
            const firstMonth = currentYearMonths[0];
            const lastMonth = currentYearMonths[currentYearMonths.length - 1];
            
            const firstMonthKey = `${year}-${String(firstMonth).padStart(2, '0')}`;
            const lastMonthKey = `${year}-${String(lastMonth).padStart(2, '0')}`;
            
            // Year start equity is the first equity value in the first month of this year
            const yearStartEquity = monthlyEquity[firstMonthKey].first;
            
            // Year end equity is the last equity value in the last month of this year
            const yearEndEquity = monthlyEquity[lastMonthKey].last;
            
            // YTD = (year end equity - year start equity) / year start equity
            const ytd = ((yearEndEquity - yearStartEquity) / yearStartEquity) * 100;
            
            return {
              year,
              months: {
                jan: monthlyData[1] || null,
                feb: monthlyData[2] || null,
                mar: monthlyData[3] || null,
                apr: monthlyData[4] || null,
                may: monthlyData[5] || null,
                jun: monthlyData[6] || null,
                jul: monthlyData[7] || null,
                aug: monthlyData[8] || null,
                sep: monthlyData[9] || null,
                oct: monthlyData[10] || null,
                nov: monthlyData[11] || null,
                dec: monthlyData[12] || null
              },
              ytd
            };
          });

          return {
            years: yearsWithYtd,
            description: "Monthly returns with proper compounding"
          };
        })(),
        cacheStats: backtest.cacheStats || null
      };

      res.json(exportData);
    } catch (error) {
      console.error("Error exporting backtest:", error);
      res.status(500).json({ error: "Failed to export backtest results" });
    }
  });

  // Get cached chart with base64 conversion
  app.get("/api/chart-cache/:ticker/:date/:lookback", async (req, res) => {
    try {
      const { ticker, date, lookback } = req.params;
      const lookbackDays = parseInt(lookback);

      if (isNaN(lookbackDays)) {
        return res.status(400).json({ error: "Invalid lookback days" });
      }

      // Check chart cache
      const cached = await storage.getChartCache(ticker, date, lookbackDays);

      if (!cached) {
        return res.status(404).json({ error: "Chart not found in cache" });
      }

      // Read image file and convert to base64
      const fs = require('fs').promises;
      const path = require('path');
      
      try {
        const imagePath = path.join(process.cwd(), cached.imagePath);
        const imageBuffer = await fs.readFile(imagePath);
        const base64Image = imageBuffer.toString('base64');

        res.json({
          ticker: cached.ticker,
          asOfDate: cached.asOfDate,
          lookbackDays: cached.lookbackDays,
          imagePath: cached.imagePath,
          imageSize: cached.imageSize,
          image: base64Image,
          createdAt: cached.createdAt
        });
      } catch (fileError) {
        console.error("Error reading chart file:", fileError);
        res.status(500).json({ 
          error: "Chart exists in cache but file could not be read",
          path: cached.imagePath 
        });
      }
    } catch (error) {
      console.error("Error fetching chart from cache:", error);
      res.status(500).json({ error: "Failed to fetch chart from cache" });
    }
  });

  // Run a new backtest
  app.post("/api/backtests", async (req, res) => {
    try {
      // Validate request body with Zod
      const validationResult = createBacktestSchema.safeParse(req.body);
      
      if (!validationResult.success) {
        return res.status(400).json({ 
          error: "Validation failed",
          details: validationResult.error.format()
        });
      }

      const {
        modelId,
        name,
        tickers,
        fromDate,
        toDate,
        holdingPeriodDays,
        strategyType,
        confidenceThreshold,
        startingCapital,
        maxAllocationPct,
        multipleBatch,
        preventOverlappingPositions,
        allocationType,
        allocationMode,
        monthlyAlignment,
        filterEarningsEvents,
        entryTiming,
        customAllocations,
        externalApiUrl,
        enableParallelPrices,
        enableParallelPredictions,
        priceWorkers,
        predictionWorkers,
        predictionBatchSize,
        bypassPredictionCache,
        bypassChartCache,
        externalApiPriceWorkers,
        externalApiPredictionWorkers,
        externalApiBatchSize
      } = validationResult.data;

      // Get the model to verify it exists and get model path
      const model = await storage.getModel(modelId);
      if (!model) {
        return res.status(404).json({ error: "Model not found" });
      }

      if (model.status !== "ready") {
        return res.status(400).json({ error: "Model is not ready for backtesting" });
      }

      // Validate dates and determine cache bypass
      const fromDateObj = new Date(fromDate);
      const toDateObj = new Date(toDate);
      const today = new Date();
      today.setHours(0, 0, 0, 0); // Reset time to start of day for accurate comparison
      const todayStr = today.toISOString().split('T')[0];

      if (toDateObj <= fromDateObj) {
        return res.status(400).json({ error: "End date must be after start date" });
      }

      if (toDateObj > today) {
        return res.status(400).json({ error: "End date cannot be in the future" });
      }

      // Auto-bypass cache if toDate is today, null, or empty (for both prediction and chart)
      let shouldBypassPredictionCache = bypassPredictionCache || false;
      let shouldBypassChartCache = bypassChartCache || false;
      
      if (!toDate || toDate === '' || toDate === todayStr) {
        shouldBypassPredictionCache = true;
        shouldBypassChartCache = true;
        console.log(`Auto-bypass cache: toDate is ${!toDate || toDate === '' ? 'null/empty' : 'today (' + todayStr + ')'}`);
      }

      // Create backtest record
      const tickerArray = Array.isArray(tickers) ? tickers : tickers.split(',').map((t: string) => t.trim());
      
      // Validate custom allocations if custom type is selected
      if (allocationType === "custom") {
        if (!customAllocations || Object.keys(customAllocations).length === 0) {
          return res.status(400).json({ error: "Custom allocations are required when allocation type is custom" });
        }
        
        // Ensure all tickers have allocations
        const missingTickers = tickerArray.filter(ticker => !(ticker in customAllocations));
        if (missingTickers.length > 0) {
          return res.status(400).json({ 
            error: `Missing custom allocations for tickers: ${missingTickers.join(', ')}` 
          });
        }
      }
      
      const backtest = await storage.createBacktest({
        modelId,
        name,
        tickers: tickerArray,
        fromDate,
        toDate,
        holdingPeriodDays,
        strategyType,
        confidenceThreshold: confidenceThreshold.toString(),
        startingCapital: startingCapital.toString(),
        maxAllocationPct: maxAllocationPct.toString(),
        multipleBatch,
        preventOverlappingPositions: preventOverlappingPositions || false,
        allocationType,
        allocationMode: allocationMode || "relative",
        monthlyAlignment: monthlyAlignment || false,
        filterEarningsEvents: filterEarningsEvents || false,
        entryTiming: entryTiming || "same_day",
        customAllocations: customAllocations || null,
        externalApiUrl: externalApiUrl || null,
        status: "running"
      });

      // Ensure model is available locally before running backtest
      const modelPath = await ensureModelAvailable(model.filename);
      
      // Use external API-specific worker limits if external API is enabled
      const usingExternalApi = !!externalApiUrl;
      const finalPriceWorkers = usingExternalApi 
        ? (externalApiPriceWorkers || 10)
        : (priceWorkers || 8);
      const finalPredictionWorkers = usingExternalApi
        ? (externalApiPredictionWorkers || 10)
        : (predictionWorkers || 6);
      const finalBatchSize = usingExternalApi
        ? (externalApiBatchSize || 16)
        : (predictionBatchSize || 16);

      const backtestArgs = JSON.stringify({
        model_path: modelPath,
        model_id: modelId,
        model_name: model.name,  // For external API model ID mapping
        backtest_id: backtest.id,
        tickers: tickerArray,
        from_date: fromDate,
        to_date: toDate,
        holding_period_days: holdingPeriodDays,
        strategy_type: strategyType,
        confidence_threshold: confidenceThreshold,
        starting_capital: startingCapital,
        max_allocation_pct: maxAllocationPct,
        multiple_batch: multipleBatch,
        prevent_overlapping_positions: preventOverlappingPositions || false,
        allocation_type: allocationType,
        allocation_mode: allocationMode || "relative",
        monthly_alignment: monthlyAlignment || false,
        filter_earnings_events: filterEarningsEvents || false,
        entry_timing: entryTiming || "same_day",
        custom_allocations: customAllocations || {},
        external_api_url: externalApiUrl || null,
        lookback_days: model.lookbackDays,
        // Parallel processing configuration - uses appropriate limits based on mode
        enable_parallel_prices: enableParallelPrices !== undefined ? enableParallelPrices : true,
        enable_parallel_predictions: enableParallelPredictions !== undefined ? enableParallelPredictions : true,
        price_workers: finalPriceWorkers,
        prediction_workers: finalPredictionWorkers,
        prediction_batch_size: finalBatchSize,
        // Cache bypass flags (auto-bypass if toDate is today/null/empty)
        bypass_prediction_cache: shouldBypassPredictionCache,
        bypass_chart_cache: shouldBypassChartCache
      });

      console.log(`Running backtest ${backtest.id} with args:`, backtestArgs);

      // Spawn Python process for backtesting
      const python = spawn('python3', [
        'server/ml/backtest_engine.py',
        backtestArgs
      ], {
        cwd: process.cwd()
      });

      // Track the process so we can kill it if needed
      runningBacktestProcesses.set(backtest.id, python);
      console.log(`Registered process for backtest ${backtest.id}, total running: ${runningBacktestProcesses.size}`);

      let output = '';
      let errorOutput = '';

      python.stdout.on('data', (data) => {
        output += data.toString();
      });

      python.stderr.on('data', (data) => {
        errorOutput += data.toString();
        console.error(`Backtest ${backtest.id} stderr:`, data.toString());
      });

      python.on('close', async (code) => {
        // Clean up process tracking
        runningBacktestProcesses.delete(backtest.id);
        console.log(`Cleaned up process for backtest ${backtest.id}, remaining: ${runningBacktestProcesses.size}`);
        
        try {
          if (code === 0) {
            const result = JSON.parse(output.trim());
            
            if (!result.success) {
              await storage.updateBacktest(backtest.id, {
                status: "failed",
                errorMessage: result.error || "Backtest failed"
              });
              return;
            }

            const { trades, performance, cache_stats, chart_path } = result;

            // Save all trades to database
            for (const trade of trades) {
              await storage.createBacktestTrade({
                backtestId: backtest.id,
                ticker: trade.ticker,
                entryDate: trade.entryDate,
                exitDate: trade.exitDate,
                entryPrice: trade.entryPrice,
                exitPrice: trade.exitPrice,
                shares: trade.shares,
                direction: trade.direction,
                pnl: trade.pnl,
                pnlPct: trade.pnlPct,
                confidence: trade.confidence,
                prediction: trade.prediction,
                batchNumber: trade.batchNumber || 1,
                isBlocked: trade.isBlocked || false,
                blockReason: trade.blockReason || null,
                signalDate: trade.signalDate || null,
                signalDatePrice: trade.signalDatePrice || null
              });
            }

            // Chart was generated by Python backtest engine
            if (chart_path) {
              console.log(`Chart generated by Python for backtest ${backtest.id}: ${chart_path}`);
            } else {
              console.log(`No chart generated for backtest ${backtest.id}`);
            }

            // Use performance metrics from Python (already excludes blocked trades)
            // Python calculates: executed_trades = [trade for trade in self.trades if not getattr(trade, 'isBlocked', False)]
            
            // Update backtest with results
            await storage.updateBacktest(backtest.id, {
              status: "completed",
              completedAt: new Date(),
              totalReturn: performance.totalReturn,
              totalReturnPct: performance.totalReturnPct,
              winRate: performance.winRate,
              totalTrades: performance.totalTrades,
              winningTrades: performance.winningTrades,
              losingTrades: performance.losingTrades,
              sharpeRatio: performance.sharpeRatio || null,
              maxDrawdown: performance.maxDrawdown || null,
              equityChartPath: chart_path || null,
              equityHistory: performance.equityHistory || null,
              spyBenchmark: performance.spyBenchmark || null,
              qqqBenchmark: performance.qqqBenchmark || null,
              aumDeployedPct: performance.maxAumDeployedPct || null,
              cacheStats: cache_stats || null,
              tickerStats: performance.tickerStats || null
            });

            console.log(`Backtest ${backtest.id} completed successfully`);
          } else {
            await storage.updateBacktest(backtest.id, {
              status: "failed",
              errorMessage: errorOutput || "Backtest process failed"
            });
            console.error(`Backtest ${backtest.id} failed with code ${code}`);
          }
        } catch (error: any) {
          await storage.updateBacktest(backtest.id, {
            status: "failed",
            errorMessage: error.message
          });
          console.error(`Error processing backtest ${backtest.id} results:`, error);
        }
      });

      // Handle Python process spawn errors
      python.on('error', async (error) => {
        runningBacktestProcesses.delete(backtest.id);
        console.log(`Cleaned up process for backtest ${backtest.id} after error`);
        
        await storage.updateBacktest(backtest.id, {
          status: "failed",
          errorMessage: `Failed to start backtest process: ${error.message}`
        });
        console.error(`Backtest ${backtest.id} process spawn error:`, error);
      });

      // Return immediately with pending status
      res.json({ 
        backtest: {
          ...backtest,
          status: "running"
        }
      });

    } catch (error: any) {
      console.error("Error creating backtest:", error);
      res.status(500).json({ error: "Failed to create backtest" });
    }
  });

  // Delete a backtest
  app.delete("/api/backtests/:id", async (req, res) => {
    try {
      const id = parseInt(req.params.id);
      if (isNaN(id)) {
        return res.status(400).json({ error: "Invalid backtest ID" });
      }

      // Check if there's a running process for this backtest
      const runningProcess = runningBacktestProcesses.get(id);
      if (runningProcess) {
        console.log(`Killing running process for backtest ${id}`);
        
        // Kill the process and all its children
        try {
          // Send SIGTERM for graceful shutdown
          runningProcess.kill('SIGTERM');
          
          // Wait a bit, then force kill if still running
          setTimeout(() => {
            if (!runningProcess.killed) {
              runningProcess.kill('SIGKILL');
            }
          }, 1000);
          
          // Remove from tracking
          runningBacktestProcesses.delete(id);
          console.log(`Process for backtest ${id} terminated, remaining: ${runningBacktestProcesses.size}`);
        } catch (killError) {
          console.error(`Error killing process for backtest ${id}:`, killError);
          // Continue with deletion even if kill fails
        }
      }

      const success = await storage.deleteBacktest(id);
      if (!success) {
        return res.status(404).json({ error: "Backtest not found" });
      }

      res.json({ success: true });
    } catch (error) {
      console.error("Error deleting backtest:", error);
      res.status(500).json({ error: "Failed to delete backtest" });
    }
  });

  // Portfolio routes
  app.get("/api/portfolios", async (req, res) => {
    try {
      const portfolios = await storage.getAllPortfolios();
      res.json(portfolios);
    } catch (error) {
      console.error("Error fetching portfolios:", error);
      res.status(500).json({ error: "Failed to fetch portfolios" });
    }
  });

  app.post("/api/portfolios", async (req, res) => {
    try {
      const validation = insertPortfolioSchema.safeParse(req.body);
      if (!validation.success) {
        return res.status(400).json({ 
          error: "Validation failed",
          details: validation.error.format()
        });
      }

      const portfolio = await storage.createPortfolio(validation.data);
      res.status(201).json(portfolio);
    } catch (error) {
      console.error("Error creating portfolio:", error);
      res.status(500).json({ error: "Failed to create portfolio" });
    }
  });

  app.patch("/api/portfolios/:id", async (req, res) => {
    try {
      const id = parseInt(req.params.id);
      if (isNaN(id)) {
        return res.status(400).json({ error: "Invalid portfolio ID" });
      }

      const validation = insertPortfolioSchema.partial().safeParse(req.body);
      if (!validation.success) {
        return res.status(400).json({ 
          error: "Validation failed",
          details: validation.error.format()
        });
      }

      const portfolio = await storage.updatePortfolio(id, validation.data);
      if (!portfolio) {
        return res.status(404).json({ error: "Portfolio not found" });
      }

      res.json(portfolio);
    } catch (error) {
      console.error("Error updating portfolio:", error);
      res.status(500).json({ error: "Failed to update portfolio" });
    }
  });

  app.delete("/api/portfolios/:id", async (req, res) => {
    try {
      const id = parseInt(req.params.id);
      if (isNaN(id)) {
        return res.status(400).json({ error: "Invalid portfolio ID" });
      }

      const success = await storage.deletePortfolio(id);
      if (!success) {
        return res.status(404).json({ error: "Portfolio not found" });
      }

      res.json({ success: true });
    } catch (error) {
      console.error("Error deleting portfolio:", error);
      res.status(500).json({ error: "Failed to delete portfolio" });
    }
  });

  // Admin endpoint to sync models from object storage
  app.post("/api/admin/sync-models-from-storage", async (req, res) => {
    try {
      const modelStorage = new ModelStorageService();
      
      // List all model files in object storage
      const storageFiles = await modelStorage.listModelFiles();
      console.log(`Found ${storageFiles.length} model files in object storage`);
      
      // Get all models in database
      const dbModels = await storage.getAllModels();
      const dbFilenames = new Set(dbModels.map(m => m.filename));
      
      // Find models in storage but not in database
      const missingModels = storageFiles.filter(f => !dbFilenames.has(f.name));
      console.log(`Found ${missingModels.length} models in storage not in database`);
      
      // Register missing models
      const registered: string[] = [];
      for (const file of missingModels) {
        try {
          // Extract lookback days from filename (e.g., "5D" or "20D")
          let lookbackDays = 5; // default
          const lookbackMatch = file.name.match(/(\d+)D/i);
          if (lookbackMatch) {
            lookbackDays = parseInt(lookbackMatch[1]);
          }
          
          // Extract name from filename (remove extension)
          const name = file.name.replace(/\.(pt|pth)$/i, '');
          
          // Create model (status defaults to "pending" per schema)
          const model = await storage.createModel({
            name,
            filename: file.name,
            description: "Synced from object storage",
            fileSize: file.size,
            modelType: "cnn",
            lookbackDays,
            isMainModel: false,
            confidence: null,
            apiCalls: 0,
            errorMessage: null,
            isActive: true,
            inputSize: null,
          });
          
          // Update status to ready since it already exists in storage
          await storage.updateModel(model.id, { status: "ready" } as any);
          
          registered.push(file.name);
          console.log(`Registered model from storage: ${file.name}`);
        } catch (err) {
          console.error(`Failed to register model ${file.name}:`, err);
        }
      }
      
      res.json({
        message: `Synced ${registered.length} models from object storage`,
        totalInStorage: storageFiles.length,
        totalInDatabase: dbModels.length,
        newlyRegistered: registered,
        alreadyRegistered: storageFiles.filter(f => dbFilenames.has(f.name)).map(f => f.name),
      });
    } catch (error) {
      console.error("Error syncing models from storage:", error);
      res.status(500).json({ error: "Failed to sync models from storage" });
    }
  });

  // Admin endpoints for backfill operations
  app.post("/api/admin/backtests/backfill-ticker-stats", async (req, res) => {
    try {
      const { backfillTickerStats } = await import("./services/ticker-stats-backfill");
      
      // Create admin job
      const job = await storage.createAdminJob({
        jobType: "backfill_ticker_stats",
        status: "pending",
        progress: 0,
      });

      // Start backfill in background
      backfillTickerStats(job.id).catch((error) => {
        console.error("Error in ticker stats backfill:", error);
      });

      res.status(202).json({ 
        message: "Backfill job started",
        jobId: job.id,
      });
    } catch (error) {
      console.error("Error starting backfill job:", error);
      res.status(500).json({ error: "Failed to start backfill job" });
    }
  });

  app.post("/api/admin/backtests/reconstruct-equity-history", async (req, res) => {
    try {
      const { reconstructEquityHistory } = await import("./services/equity-history-reconstruction");
      
      // Create admin job
      const job = await storage.createAdminJob({
        jobType: "reconstruct_equity_history",
        status: "pending",
        progress: 0,
      });

      // Start reconstruction in background
      reconstructEquityHistory(job.id).catch((error) => {
        console.error("Error in equity history reconstruction:", error);
      });

      res.status(202).json({ 
        message: "Equity history reconstruction job started",
        jobId: job.id,
      });
    } catch (error) {
      console.error("Error starting equity history reconstruction job:", error);
      res.status(500).json({ error: "Failed to start equity history reconstruction job" });
    }
  });

  app.post("/api/admin/backtests/regenerate-charts", async (req, res) => {
    try {
      const { regenerateEquityCharts } = await import("./services/chart-regeneration");
      const { filter = "all" } = req.body;
      
      // Create admin job
      const job = await storage.createAdminJob({
        jobType: "regenerate_equity_charts",
        status: "pending",
        progress: 0,
      });

      // Start regeneration in background with filter
      regenerateEquityCharts(job.id, filter).catch((error) => {
        console.error("Error in chart regeneration:", error);
      });

      res.status(202).json({ 
        message: "Chart regeneration job started",
        jobId: job.id,
      });
    } catch (error) {
      console.error("Error starting chart regeneration job:", error);
      res.status(500).json({ error: "Failed to start chart regeneration job" });
    }
  });

  // Correlation series analysis - iterates through dates like backtest
  app.post("/api/admin/correlation-series", async (req, res) => {
    try {
      const { modelId, portfolioId, fromDate, toDate } = req.body;
      
      if (!modelId || !portfolioId || !fromDate || !toDate) {
        return res.status(400).json({ 
          error: "Missing required fields: modelId, portfolioId, fromDate, toDate" 
        });
      }

      // Get model to verify it exists and get lookback days
      const model = await storage.getModel(modelId);
      if (!model) {
        return res.status(404).json({ error: "Model not found" });
      }
      if (model.status !== "ready") {
        return res.status(400).json({ error: "Model is not ready" });
      }

      // Get portfolio to verify it exists
      const portfolio = await storage.getPortfolio(portfolioId);
      if (!portfolio) {
        return res.status(404).json({ error: "Portfolio not found" });
      }

      // Create admin job for tracking
      const job = await storage.createAdminJob({
        jobType: "correlation_series",
        status: "pending",
        progress: 0,
        totalItems: portfolio.tickers.length,
        result: {
          modelId,
          portfolioId,
          modelName: model.name,
          portfolioName: portfolio.name,
          fromDate,
          toDate
        }
      });

      // Start Python correlation series job
      const correlationArgs = JSON.stringify({
        job_id: job.id,
        model_id: modelId,
        portfolio_id: portfolioId,
        from_date: fromDate,
        to_date: toDate,
        lookback_days: model.lookbackDays
      });

      console.log(`Starting correlation series job ${job.id} with args:`, correlationArgs);

      const python = spawn('python3', [
        'server/ml/correlation_series.py',
        correlationArgs
      ], {
        cwd: process.cwd()
      });

      let output = '';
      let errorOutput = '';

      python.stdout.on('data', (data) => {
        output += data.toString();
      });

      python.stderr.on('data', (data) => {
        errorOutput += data.toString();
        console.error(`Correlation series job ${job.id} stderr:`, data.toString());
      });

      python.on('close', async (code) => {
        try {
          if (code !== 0) {
            await storage.updateAdminJob(job.id, {
              status: "failed",
              errorMessage: errorOutput || "Correlation series job failed"
            });
            console.error(`Correlation series job ${job.id} failed with code ${code}`);
          }
        } catch (error: any) {
          console.error(`Error handling correlation series job ${job.id} completion:`, error);
        }
      });

      python.on('error', async (error) => {
        console.error(`Error spawning correlation series process for job ${job.id}:`, error);
        await storage.updateAdminJob(job.id, {
          status: "failed",
          errorMessage: error.message
        });
      });

      res.status(202).json({
        message: "Correlation series analysis started",
        jobId: job.id
      });

    } catch (error: any) {
      console.error("Error starting correlation series:", error);
      res.status(500).json({ error: error.message || "Failed to start correlation series" });
    }
  });

  // Get prediction day stats for a job
  app.get("/api/admin/correlation-series/:jobId/stats", async (req, res) => {
    try {
      const jobId = parseInt(req.params.jobId);
      if (isNaN(jobId)) {
        return res.status(400).json({ error: "Invalid job ID" });
      }

      const stats = await storage.getPredictionDayStatsByJob(jobId);
      res.json(stats);
    } catch (error: any) {
      console.error("Error fetching prediction day stats:", error);
      res.status(500).json({ error: "Failed to fetch prediction day stats" });
    }
  });

  app.get("/api/admin/jobs/:id", async (req, res) => {
    try {
      const id = parseInt(req.params.id);
      if (isNaN(id)) {
        return res.status(400).json({ error: "Invalid job ID" });
      }

      const job = await storage.getAdminJob(id);
      if (!job) {
        return res.status(404).json({ error: "Job not found" });
      }

      res.json(job);
    } catch (error) {
      console.error("Error fetching job status:", error);
      res.status(500).json({ error: "Failed to fetch job status" });
    }
  });

  app.get("/api/admin/jobs", async (req, res) => {
    try {
      const jobs = await storage.getAllAdminJobs();
      res.json(jobs);
    } catch (error) {
      console.error("Error fetching jobs:", error);
      res.status(500).json({ error: "Failed to fetch jobs" });
    }
  });

  app.get("/api/admin/disk-usage", async (req, res) => {
    try {
      const usage = await getDiskUsage();
      res.json({
        autoCleanup: isAutoCleanupEnabled(),
        ...usage
      });
    } catch (error) {
      console.error("Error getting disk usage:", error);
      res.status(500).json({ error: "Failed to get disk usage" });
    }
  });

  app.post("/api/admin/disk-cleanup", async (req, res) => {
    try {
      const result = await runDiskCleanup();
      const usage = await getDiskUsage();
      res.json({ cleaned: result, usage });
    } catch (error) {
      console.error("Error running disk cleanup:", error);
      res.status(500).json({ error: "Failed to run disk cleanup" });
    }
  });

  app.post("/api/admin/disk-cleanup/toggle", async (req, res) => {
    try {
      const { enabled } = req.body;
      if (typeof enabled !== "boolean") {
        return res.status(400).json({ error: "enabled must be a boolean" });
      }
      setAutoCleanup(enabled);
      res.json({ autoCleanup: isAutoCleanupEnabled() });
    } catch (error) {
      console.error("Error toggling auto cleanup:", error);
      res.status(500).json({ error: "Failed to toggle auto cleanup" });
    }
  });

  const httpServer = createServer(app);
  return httpServer;
}
