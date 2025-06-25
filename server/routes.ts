import type { Express } from "express";
import { createServer, type Server } from "http";
import { storage } from "./storage";
import { insertModelSchema, uploadModelSchema, predictSchema } from "@shared/schema";
import multer from "multer";
import path from "path";
import fs from "fs/promises";
import { z } from "zod";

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

  // Make prediction
  app.post("/api/predict/:id", imageUpload.single('image'), async (req, res) => {
    try {
      const modelId = parseInt(req.params.id);
      if (isNaN(modelId)) {
        return res.status(400).json({ error: "Invalid model ID" });
      }

      if (!req.file) {
        return res.status(400).json({ error: "No image file provided" });
      }

      const model = await storage.getModel(modelId);
      if (!model) {
        return res.status(404).json({ error: "Model not found" });
      }

      if (model.status !== "ready") {
        return res.status(400).json({ error: `Model is not ready (status: ${model.status})` });
      }

      const lookbackPeriod = parseInt(req.body.lookbackPeriod) || 20;
      
      // Simulate prediction processing
      const startTime = Date.now();
      await new Promise(resolve => setTimeout(resolve, 100 + Math.random() * 300)); // 100-400ms
      const processingTime = (Date.now() - startTime) / 1000;

      // Generate prediction
      const prediction = Math.random() > 0.5 ? "up" : "down";
      const confidence = 0.6 + Math.random() * 0.4; // Random confidence between 0.6-1.0

      // Save prediction record
      await storage.createPrediction({
        modelId,
        prediction,
        confidence,
        processingTime,
        inputSize: model.inputSize,
        lookbackPeriod,
      });

      // Increment API call counter
      await storage.incrementApiCalls(modelId);

      res.json({
        prediction,
        confidence: Math.round(confidence * 1000) / 1000,
        model_id: model.filename.replace('.pth', ''),
        processing_time: Math.round(processingTime * 1000) / 1000,
        timestamp: new Date().toISOString(),
        input_size: model.inputSize,
        preprocessed: true,
        lookback_period: lookbackPeriod,
      });
    } catch (error) {
      console.error("Error making prediction:", error);
      res.status(500).json({ error: "Failed to make prediction" });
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
