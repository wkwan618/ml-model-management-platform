import { models, predictions, type Model, type InsertModel, type Prediction, type InsertPrediction } from "@shared/schema";

export interface IStorage {
  // Model management
  createModel(model: InsertModel): Promise<Model>;
  getModel(id: number): Promise<Model | undefined>;
  getAllModels(): Promise<Model[]>;
  updateModel(id: number, updates: Partial<InsertModel>): Promise<Model | undefined>;
  deleteModel(id: number): Promise<boolean>;
  
  // Prediction management
  createPrediction(prediction: InsertPrediction): Promise<Prediction>;
  getPredictionsByModel(modelId: number): Promise<Prediction[]>;
  incrementApiCalls(modelId: number): Promise<void>;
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
    const demoModels: Model[] = [
      {
        id: 1,
        name: "SPY_CNN_v2.pth",
        filename: "spy_cnn_v2.pth",
        description: "Financial CNN Model",
        status: "ready",
        inputSize: "64x60",
        fileSize: 15900000,
        modelType: "cnn",
        confidence: 0.847,
        apiCalls: 324,
        errorMessage: null,
        isActive: true,
        createdAt: new Date(Date.now() - 2 * 24 * 60 * 60 * 1000),
        updatedAt: new Date()
      },
      {
        id: 2,
        name: "AAPL_ResNet_v1.pth",
        filename: "aapl_resnet_v1.pth",
        description: "Stock Pattern Recognition",
        status: "loading",
        inputSize: "32x15",
        fileSize: 9100000,
        modelType: "resnet",
        confidence: null,
        apiCalls: 0,
        errorMessage: null,
        isActive: true,
        createdAt: new Date(Date.now() - 60 * 60 * 1000),
        updatedAt: new Date()
      },
      {
        id: 3,
        name: "BTC_Prediction_v3.pth",
        filename: "btc_prediction_v3.pth",
        description: "Crypto Analysis Model",
        status: "error",
        inputSize: "96x180",
        fileSize: 23200000,
        modelType: "cnn",
        confidence: null,
        apiCalls: 156,
        errorMessage: "Model validation failed",
        isActive: false,
        createdAt: new Date(Date.now() - 5 * 24 * 60 * 60 * 1000),
        updatedAt: new Date()
      }
    ];

    demoModels.forEach(model => {
      this.models.set(model.id, model);
    });
    this.currentModelId = 4;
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

  async createPrediction(insertPrediction: InsertPrediction): Promise<Prediction> {
    const id = this.currentPredictionId++;
    const prediction: Prediction = {
      ...insertPrediction,
      id,
      createdAt: new Date(),
    };
    this.predictions.set(id, prediction);
    return prediction;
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
}

export const storage = new MemStorage();
