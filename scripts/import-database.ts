import { 
  models, 
  predictions, 
  backtests, 
  backtestTrades,
  priceCache 
} from '@shared/schema';
import { drizzle } from "drizzle-orm/postgres-js";
import postgres from "postgres";
import { readFileSync } from 'fs';
import { sql } from 'drizzle-orm';

// Helper function to convert ISO string timestamps to Date objects
function convertTimestamps(obj: any, fields: string[]): any {
  const result = { ...obj };
  for (const field of fields) {
    if (result[field] && typeof result[field] === 'string') {
      result[field] = new Date(result[field]);
    }
  }
  return result;
}

async function importDatabase() {
  console.log('Starting database import...');
  
  // Read the export file
  const exportFile = 'database-migration.json';
  console.log(`Reading from ${exportFile}...`);
  
  const exportData = JSON.parse(readFileSync(exportFile, 'utf-8'));
  
  console.log(`\nExport file info:`);
  console.log(`  Created: ${exportData.exportedAt}`);
  console.log(`  Total records: ${exportData.totalRecords}`);
  
  // Connect to the NEW database
  const connectionString = process.env.DATABASE_URL!;
  if (!connectionString) {
    throw new Error('DATABASE_URL environment variable is not set!');
  }
  
  console.log(`\nConnecting to database...`);
  console.log(`  URL: ${connectionString.substring(0, 30)}...`);
  
  const client = postgres(connectionString);
  const db = drizzle(client);
  
  // Check if tables are empty (safety check)
  console.log('\nChecking current database state...');
  const existingModels = await db.select().from(models);
  const existingPredictions = await db.select().from(predictions);
  const existingBacktests = await db.select().from(backtests);
  const existingTrades = await db.select().from(backtestTrades);
  const existingPrices = await db.select().from(priceCache);
  
  console.log(`  Current counts:`);
  console.log(`    Models: ${existingModels.length}`);
  console.log(`    Predictions: ${existingPredictions.length}`);
  console.log(`    Backtests: ${existingBacktests.length}`);
  console.log(`    Trades: ${existingTrades.length}`);
  console.log(`    Price cache: ${existingPrices.length}`);
  
  if (existingModels.length > 0 || existingPredictions.length > 0 || 
      existingBacktests.length > 0 || existingTrades.length > 0 || 
      existingPrices.length > 0) {
    console.log('\n⚠️  WARNING: Database is not empty!');
    console.log('This import will ADD to existing data, not replace it.');
    console.log('To proceed anyway, set FORCE_IMPORT=true environment variable.');
    
    if (process.env.FORCE_IMPORT !== 'true') {
      console.log('\n❌ Import aborted. Database must be empty.');
      await client.end();
      process.exit(1);
    }
    
    console.log('\n⚠️  FORCE_IMPORT=true detected. Proceeding with import...');
  }
  
  // Import models
  console.log(`\nImporting ${exportData.tables.models.length} models...`);
  const convertedModels = exportData.tables.models.map((m: any) => 
    convertTimestamps(m, ['createdAt', 'updatedAt'])
  );
  if (convertedModels.length > 0) {
    await db.insert(models).values(convertedModels).onConflictDoNothing();
  }
  console.log('  ✓ Models imported');
  
  // Import predictions in batches
  console.log(`\nImporting ${exportData.tables.predictions.length} predictions...`);
  const batchSize = 100;
  for (let i = 0; i < exportData.tables.predictions.length; i += batchSize) {
    const batch = exportData.tables.predictions.slice(i, i + batchSize);
    const convertedBatch = batch.map((p: any) => 
      convertTimestamps(p, ['createdAt'])
    );
    await db.insert(predictions).values(convertedBatch).onConflictDoNothing();
    if ((i + batchSize) % 200 === 0 || i + batchSize >= exportData.tables.predictions.length) {
      console.log(`  Progress: ${Math.min(i + batchSize, exportData.tables.predictions.length)}/${exportData.tables.predictions.length}`);
    }
  }
  console.log('  ✓ Predictions imported');
  
  // Import backtests
  console.log(`\nImporting ${exportData.tables.backtests.length} backtests...`);
  const convertedBacktests = exportData.tables.backtests.map((b: any) => 
    convertTimestamps(b, ['createdAt', 'completedAt'])
  );
  if (convertedBacktests.length > 0) {
    await db.insert(backtests).values(convertedBacktests).onConflictDoNothing();
  }
  console.log('  ✓ Backtests imported');
  
  // Import backtest trades (no timestamp conversion - dates are text fields)
  console.log(`\nImporting ${exportData.tables.backtestTrades.length} backtest trades...`);
  if (exportData.tables.backtestTrades.length > 0) {
    await db.insert(backtestTrades).values(exportData.tables.backtestTrades).onConflictDoNothing();
  }
  console.log('  ✓ Backtest trades imported');
  
  // Import price cache in batches (convert createdAt timestamp, but date is text)
  console.log(`\nImporting ${exportData.tables.priceCache.length} price cache entries...`);
  for (let i = 0; i < exportData.tables.priceCache.length; i += batchSize) {
    const batch = exportData.tables.priceCache.slice(i, i + batchSize);
    const convertedBatch = batch.map((p: any) => 
      convertTimestamps(p, ['createdAt'])
    );
    await db.insert(priceCache).values(convertedBatch).onConflictDoNothing();
    if ((i + batchSize) % 500 === 0 || i + batchSize >= exportData.tables.priceCache.length) {
      console.log(`  Progress: ${Math.min(i + batchSize, exportData.tables.priceCache.length)}/${exportData.tables.priceCache.length}`);
    }
  }
  console.log('  ✓ Price cache imported');
  
  // Reset sequences to prevent ID conflicts
  console.log('\nResetting ID sequences...');
  await db.execute(sql`SELECT setval('models_id_seq', (SELECT COALESCE(MAX(id), 1) FROM models))`);
  await db.execute(sql`SELECT setval('predictions_id_seq', (SELECT COALESCE(MAX(id), 1) FROM predictions))`);
  await db.execute(sql`SELECT setval('backtests_id_seq', (SELECT COALESCE(MAX(id), 1) FROM backtests))`);
  await db.execute(sql`SELECT setval('backtest_trades_id_seq', (SELECT COALESCE(MAX(id), 1) FROM backtest_trades))`);
  await db.execute(sql`SELECT setval('price_cache_id_seq', (SELECT COALESCE(MAX(id), 1) FROM price_cache))`);
  console.log('  ✓ Sequences reset');
  
  // Verify counts
  console.log('\nVerifying import...');
  const finalModels = await db.select().from(models);
  const finalPredictions = await db.select().from(predictions);
  const finalBacktests = await db.select().from(backtests);
  const finalTrades = await db.select().from(backtestTrades);
  const finalPrices = await db.select().from(priceCache);
  
  console.log(`  Final counts:`);
  console.log(`    Models: ${finalModels.length} (expected: ${existingModels.length + exportData.tables.models.length})`);
  console.log(`    Predictions: ${finalPredictions.length} (expected: ${existingPredictions.length + exportData.tables.predictions.length})`);
  console.log(`    Backtests: ${finalBacktests.length} (expected: ${existingBacktests.length + exportData.tables.backtests.length})`);
  console.log(`    Trades: ${finalTrades.length} (expected: ${existingTrades.length + exportData.tables.backtestTrades.length})`);
  console.log(`    Price cache: ${finalPrices.length} (expected: ${existingPrices.length + exportData.tables.priceCache.length})`);
  
  // Close connection
  await client.end();
  
  console.log('\n✅ Import complete!');
  console.log(`\nTotal records imported: ${
    exportData.tables.models.length +
    exportData.tables.predictions.length +
    exportData.tables.backtests.length +
    exportData.tables.backtestTrades.length +
    exportData.tables.priceCache.length
  }`);
}

importDatabase().catch((error) => {
  console.error('❌ Import failed:', error);
  process.exit(1);
});
