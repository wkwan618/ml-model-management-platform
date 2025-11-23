CREATE TABLE "admin_jobs" (
	"id" serial PRIMARY KEY NOT NULL,
	"job_type" text NOT NULL,
	"status" text DEFAULT 'pending' NOT NULL,
	"started_at" timestamp,
	"completed_at" timestamp,
	"progress" integer DEFAULT 0,
	"total_items" integer,
	"error_message" text,
	"result" jsonb,
	"created_at" timestamp DEFAULT now() NOT NULL
);
--> statement-breakpoint
CREATE TABLE "backtest_trades" (
	"id" serial PRIMARY KEY NOT NULL,
	"backtest_id" integer NOT NULL,
	"ticker" text NOT NULL,
	"entry_date" text NOT NULL,
	"exit_date" text NOT NULL,
	"entry_price" numeric(12, 4) NOT NULL,
	"exit_price" numeric(12, 4) NOT NULL,
	"shares" numeric(12, 4) NOT NULL,
	"direction" text NOT NULL,
	"pnl" numeric(12, 2) NOT NULL,
	"pnl_pct" numeric(8, 4) NOT NULL,
	"confidence" numeric(5, 4) NOT NULL,
	"prediction" text NOT NULL,
	"batch_number" integer DEFAULT 1 NOT NULL,
	"is_blocked" boolean DEFAULT false NOT NULL,
	"block_reason" text
);
--> statement-breakpoint
CREATE TABLE "backtests" (
	"id" serial PRIMARY KEY NOT NULL,
	"model_id" integer NOT NULL,
	"name" text NOT NULL,
	"tickers" text[] NOT NULL,
	"from_date" text NOT NULL,
	"to_date" text NOT NULL,
	"holding_period_days" integer DEFAULT 7 NOT NULL,
	"strategy_type" text DEFAULT 'long' NOT NULL,
	"confidence_threshold" numeric(3, 2) DEFAULT '0.58' NOT NULL,
	"starting_capital" numeric(12, 2) NOT NULL,
	"max_allocation_pct" numeric(5, 2) DEFAULT '20' NOT NULL,
	"multiple_batch" boolean DEFAULT false NOT NULL,
	"prevent_overlapping_positions" boolean DEFAULT false NOT NULL,
	"allocation_type" text DEFAULT 'fixed' NOT NULL,
	"allocation_mode" text DEFAULT 'relative' NOT NULL,
	"custom_allocations" jsonb,
	"monthly_alignment" boolean DEFAULT false NOT NULL,
	"filter_earnings_events" boolean DEFAULT false NOT NULL,
	"entry_timing" text DEFAULT 'same_day' NOT NULL,
	"external_api_url" text,
	"status" text DEFAULT 'pending' NOT NULL,
	"progress" integer DEFAULT 0 NOT NULL,
	"created_at" timestamp DEFAULT now() NOT NULL,
	"completed_at" timestamp,
	"total_return" numeric(12, 2),
	"total_return_pct" numeric(8, 4),
	"win_rate" numeric(5, 2),
	"total_trades" integer,
	"winning_trades" integer,
	"losing_trades" integer,
	"sharpe_ratio" numeric(8, 4),
	"max_drawdown" numeric(8, 4),
	"equity_chart_path" text,
	"equity_history" jsonb,
	"spy_benchmark" jsonb,
	"qqq_benchmark" jsonb,
	"aum_deployed_pct" numeric(5, 2),
	"error_message" text,
	"cache_stats" jsonb,
	"live_data" jsonb,
	"ticker_stats" jsonb
);
--> statement-breakpoint
CREATE TABLE "chart_cache" (
	"id" serial PRIMARY KEY NOT NULL,
	"ticker" text NOT NULL,
	"as_of_date" text NOT NULL,
	"lookback_days" integer NOT NULL,
	"image_path" text NOT NULL,
	"image_size" integer,
	"width" integer,
	"height" integer,
	"created_at" timestamp DEFAULT now() NOT NULL
);
--> statement-breakpoint
CREATE TABLE "models" (
	"id" serial PRIMARY KEY NOT NULL,
	"name" text NOT NULL,
	"filename" text NOT NULL,
	"description" text,
	"status" text DEFAULT 'pending' NOT NULL,
	"input_size" text,
	"file_size" integer,
	"model_type" text,
	"confidence" numeric(5, 4),
	"api_calls" integer DEFAULT 0 NOT NULL,
	"error_message" text,
	"created_at" timestamp DEFAULT now() NOT NULL,
	"updated_at" timestamp DEFAULT now() NOT NULL,
	"is_active" boolean DEFAULT true NOT NULL,
	"lookback_days" integer NOT NULL,
	"is_main_model" boolean DEFAULT false NOT NULL
);
--> statement-breakpoint
CREATE TABLE "portfolios" (
	"id" serial PRIMARY KEY NOT NULL,
	"name" text NOT NULL,
	"tickers" text[] NOT NULL,
	"description" text,
	"created_at" timestamp DEFAULT now() NOT NULL,
	"updated_at" timestamp DEFAULT now() NOT NULL
);
--> statement-breakpoint
CREATE TABLE "predictions" (
	"id" serial PRIMARY KEY NOT NULL,
	"model_id" integer NOT NULL,
	"ticker" text NOT NULL,
	"as_of_date" text NOT NULL,
	"prediction" text NOT NULL,
	"confidence" numeric(5, 4),
	"up_probability" numeric(10, 9),
	"down_probability" numeric(10, 9),
	"processing_time_ms" integer,
	"created_at" timestamp DEFAULT now() NOT NULL,
	"chart_image" text
);
--> statement-breakpoint
CREATE TABLE "price_cache" (
	"id" serial PRIMARY KEY NOT NULL,
	"ticker" text NOT NULL,
	"date" text NOT NULL,
	"open" numeric(12, 4) NOT NULL,
	"high" numeric(12, 4) NOT NULL,
	"low" numeric(12, 4) NOT NULL,
	"close" numeric(12, 4) NOT NULL,
	"volume" integer NOT NULL,
	"created_at" timestamp DEFAULT now() NOT NULL
);
--> statement-breakpoint
ALTER TABLE "backtest_trades" ADD CONSTRAINT "backtest_trades_backtest_id_backtests_id_fk" FOREIGN KEY ("backtest_id") REFERENCES "public"."backtests"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "backtests" ADD CONSTRAINT "backtests_model_id_models_id_fk" FOREIGN KEY ("model_id") REFERENCES "public"."models"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "predictions" ADD CONSTRAINT "predictions_model_id_models_id_fk" FOREIGN KEY ("model_id") REFERENCES "public"."models"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
CREATE UNIQUE INDEX "chart_cache_unique_idx" ON "chart_cache" USING btree ("ticker","as_of_date","lookback_days");--> statement-breakpoint
CREATE UNIQUE INDEX "price_cache_ticker_date_idx" ON "price_cache" USING btree ("ticker","date");