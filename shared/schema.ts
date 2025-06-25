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
