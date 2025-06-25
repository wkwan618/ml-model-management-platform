import { models, predictions, type Model, type InsertModel, type Prediction, type InsertPrediction } from "@shared/schema";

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
      processingTime: null,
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
