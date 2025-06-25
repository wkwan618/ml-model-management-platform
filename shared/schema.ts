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
  prediction: text("prediction").notNull(), // "up" or "down"
  confidence: real("confidence").notNull(),
  processingTime: real("processing_time"), // in seconds
  inputSize: text("input_size"),
  lookbackPeriod: integer("lookback_period"),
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
});

export type InsertModel = z.infer<typeof insertModelSchema>;
export type Model = typeof models.$inferSelect;
export type InsertPrediction = z.infer<typeof insertPredictionSchema>;
export type Prediction = typeof predictions.$inferSelect;

// API schemas for file upload and prediction
export const uploadModelSchema = z.object({
  name: z.string().min(1),
  description: z.string().optional(),
});

export const predictSchema = z.object({
  modelId: z.number(),
  lookbackPeriod: z.number().optional().default(20),
});

export type UploadModel = z.infer<typeof uploadModelSchema>;
export type PredictRequest = z.infer<typeof predictSchema>;
