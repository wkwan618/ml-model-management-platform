ALTER TABLE "backtest_trades" ADD COLUMN "signal_date" text;--> statement-breakpoint
ALTER TABLE "backtest_trades" ADD COLUMN "signal_date_price" numeric(12, 4);