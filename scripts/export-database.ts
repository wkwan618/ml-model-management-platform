import { 
  models, 
  predictions, 
  backtests, 
  backtestTrades,
  priceCache 
} from '@shared/schema';
import { drizzle } from "drizzle-orm/postgres-js";
import postgres from "postgres";
import { writeFileSync } from 'fs';

async function exportDatabase() {
  console.log('Starting database export...');
  
  // Connect to database
  const connectionString = process.env.DATABASE_URL!;
  const client = postgres(connectionString);
  const db = drizzle(client);
  
  const timestamp = new Date().toISOString().replace(/[:.]/g, '-');
  const outputFile = `database-export-${timestamp}.json`;
  
  // Export all tables
  console.log('Exporting models...');
  const modelsData = await db.select().from(models);
  console.log(`  Found ${modelsData.length} models`);
  
  console.log('Exporting predictions...');
  const predictionsData = await db.select().from(predictions);
  console.log(`  Found ${predictionsData.length} predictions`);
  
  console.log('Exporting backtests...');
  const backtestsData = await db.select().from(backtests);
  console.log(`  Found ${backtestsData.length} backtests`);
  
  console.log('Exporting backtest trades...');
  const tradesData = await db.select().from(backtestTrades);
  console.log(`  Found ${tradesData.length} backtest trades`);
  
  console.log('Exporting price cache...');
  const priceCacheData = await db.select().from(priceCache);
  console.log(`  Found ${priceCacheData.length} price cache entries`);
  
  // Create export object
  const exportData = {
    exportedAt: new Date().toISOString(),
    totalRecords: modelsData.length + predictionsData.length + backtestsData.length + tradesData.length + priceCacheData.length,
    tables: {
      models: modelsData,
      predictions: predictionsData,
      backtests: backtestsData,
      backtestTrades: tradesData,
      priceCache: priceCacheData,
    }
  };
  
  // Write to file
  writeFileSync(outputFile, JSON.stringify(exportData, null, 2));
  
  console.log(`\n✅ Export complete!`);
  console.log(`📄 File: ${outputFile}`);
  console.log(`\nSummary:`);
  console.log(`  - Models: ${modelsData.length}`);
  console.log(`  - Predictions: ${predictionsData.length}`);
  console.log(`  - Backtests: ${backtestsData.length}`);
  console.log(`  - Backtest Trades: ${tradesData.length}`);
  console.log(`  - Price Cache: ${priceCacheData.length}`);
  console.log(`  - Total: ${exportData.totalRecords} records`);
  
  // Close connection
  await client.end();
}

exportDatabase().catch((error) => {
  console.error('Export failed:', error);
  process.exit(1);
});
