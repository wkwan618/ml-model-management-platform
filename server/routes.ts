import type { Express } from "express";
import express from "express";
import { createServer, type Server } from "http";
import { storage } from "./storage";
import { insertModelSchema, uploadModelSchema, predictSchema } from "@shared/schema";
import multer from "multer";
import path from "path";
import fs from "fs/promises";
import { z } from "zod";
import { spawn } from "child_process";

// Configure multer for file uploads
const upload = multer({
  dest: "uploads/",
  fileFilter: (req, file, cb) => {
    if (file.originalname.endsWith('.pth')) {
      cb(null, true);
    } else {
      cb(new Error('Only .pth files are allowed'));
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
        description: req.body.description,
        lookbackDays: req.body.lookbackDays,
        replaceExisting: req.body.replaceExisting === 'true',
      });

      if (!validation.success) {
        return res.status(400).json({ 
          error: validation.error.errors.map(e => e.message).join(", ") 
        });
      }

      const { name, description, lookbackDays, replaceExisting } = validation.data;

      // Check if there's already a main model for this lookback period
      const existingMainModel = await storage.getMainModelByLookbackDays(lookbackDays);
      
      if (existingMainModel && !replaceExisting) {
        return res.status(409).json({ 
          error: `A main model already exists for ${lookbackDays}-day lookback period. Set replaceExisting=true to replace it.`,
          existingModel: {
            id: existingMainModel.id,
            name: existingMainModel.name,
            status: existingMainModel.status
          }
        });
      }
      
      // Get file stats
      const stats = await fs.stat(req.file.path);
      
      // Create model record
      const model = await storage.createModel({
        name,
        filename: req.file.originalname,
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

      // Simulate model loading process
      setTimeout(async () => {
        try {
          // Simulate model validation and loading
          const inputSizes = ["32x15", "64x60", "96x180"];
          const randomInputSize = inputSizes[Math.floor(Math.random() * inputSizes.length)];
          
          await storage.updateModel(model.id, {
            status: "ready",
            inputSize: randomInputSize,
            confidence: 0.8 + Math.random() * 0.2, // Random confidence between 0.8-1.0
          });
          
          // Set as main model for this lookback period
          await storage.setMainModel(model.id, lookbackDays);
        } catch (error) {
          await storage.updateModel(model.id, {
            status: "error",
            errorMessage: "Failed to load model",
          });
        }
      }, 2000 + Math.random() * 3000); // 2-5 seconds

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

      const deleted = await storage.deleteModel(id);
      if (!deleted) {
        return res.status(404).json({ error: "Model not found" });
      }

      res.json({ success: true });
    } catch (error) {
      console.error("Error deleting model:", error);
      res.status(500).json({ error: "Failed to delete model" });
    }
  });

  // Predict endpoint - uses ticker and asOfDate to generate chart, then runs prediction
  app.post("/api/predict", async (req, res) => {
    try {
      const { ticker, asOfDate, lookbackDays } = req.body;

      const validation = predictSchema.safeParse({ ticker, asOfDate, lookbackDays });
      if (!validation.success) {
        return res.status(400).json({ 
          error: "Invalid request", 
          details: validation.error.errors 
        });
      }

      const lookbackDaysNum = parseInt(lookbackDays);
      
      // Get the main model for this lookback period
      const mainModel = await storage.getMainModelByLookbackDays(lookbackDaysNum);
      if (!mainModel) {
        return res.status(404).json({ 
          error: `No main model found for ${lookbackDaysNum}-day predictions. Please upload and set a main model for this timeframe.` 
        });
      }

      if (mainModel.status !== "ready") {
        return res.status(400).json({ 
          error: `Main model for ${lookbackDaysNum}-day predictions is not ready. Status: ${mainModel.status}` 
        });
      }

      // Calculate start date (lookbackDays + buffer for weekends/holidays)
      const endDate = new Date(asOfDate);
      const startDate = new Date(endDate);
      startDate.setDate(startDate.getDate() - (lookbackDaysNum + 30)); // Add buffer for weekends
      
      const startDateStr = startDate.toISOString().split('T')[0];
      const endDateStr = asOfDate;

      console.log(`Generating chart for ${ticker} from ${startDateStr} to ${endDateStr} (${lookbackDaysNum} days)`);

      // Generate chart using Python script
      const startTime = Date.now();
      let chartPath = null;
      let prediction = "up";
      let confidence = 0.75;
      let processingTime = 0;
      
      try {
        // Call Python chart generation script
        const chartResult = await new Promise<string>((resolve, reject) => {
          const python = spawn('python3', [
            'server/ml/chart_generator.py',
            ticker,
            startDateStr,
            endDateStr,
            lookbackDaysNum.toString()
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
              resolve(output.trim());
            } else {
              reject(new Error(`Chart generation failed with code ${code}: ${errorOutput}`));
            }
          });

          python.on('error', (error) => {
            reject(new Error(`Failed to spawn Python process: ${error.message}`));
          });
        });

        processingTime = (Date.now() - startTime) / 1000;
        console.log("Chart generation result:", chartResult);

        // Parse chart generation result
        try {
          // Extract JSON from the output (in case there are debug prints)
          const lines = chartResult.split('\n');
          const jsonLine = lines.find(line => line.trim().startsWith('{'));
          
          if (!jsonLine) {
            throw new Error("No JSON found in chart generation output");
          }
          
          const result = JSON.parse(jsonLine);
          if (result.success) {
            // Make chart path relative to serve from /charts route
            chartPath = result.chart_path.replace('temp_charts/', '');
            console.log("Chart generated successfully:", chartPath);
            
            // Chart generated successfully, now we need to run ML model prediction
            // For now, without actual ML model integration, we cannot make predictions
            return res.status(501).json({ 
              error: "ML model prediction not yet integrated. Chart generated successfully but prediction requires actual ML model processing.",
              chart_path: chartPath
            });
          } else {
            console.warn("Chart generation failed:", result.error);
            throw new Error(`Chart generation failed: ${result.error}`);
          }
        } catch (parseError) {
          console.error("Could not parse chart generation result:", parseError);
          console.error("Raw output:", chartResult);
          throw new Error("Chart generation and parsing failed");
        }
      } catch (chartError) {
        console.error("Chart generation error:", chartError);
        processingTime = (Date.now() - startTime) / 1000;
        return res.status(500).json({ 
          error: `Chart generation failed: ${chartError.message}. Cannot make prediction without proper chart.` 
        });
      }

      // Increment API call counter
      await storage.incrementApiCalls(mainModel.id);

      // Create prediction record
      const predictionRecord = await storage.createPrediction({
        modelId: mainModel.id,
        inputData: `Ticker: ${ticker}, AsOf: ${asOfDate}, Lookback: ${lookbackDays}`,
        prediction: prediction,
        confidence: confidence,
        processingTime: processingTime,
      });

      res.json({
        prediction: prediction,
        confidence: confidence,
        model_id: mainModel.id,
        model_name: mainModel.name,
        processing_time: processingTime,
        lookback_days: lookbackDaysNum,
        ticker: ticker,
        as_of_date: asOfDate,
        prediction_id: predictionRecord.id,
        chart_path: chartPath,
      });

    } catch (error) {
      console.error("Prediction error:", error);
      res.status(500).json({ error: "Internal server error during prediction" });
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

  const httpServer = createServer(app);
  return httpServer;
}
