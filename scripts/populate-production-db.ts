import { models } from '@shared/schema';
import { drizzle } from "drizzle-orm/postgres-js";
import postgres from "postgres";

/**
 * This script populates the production database with model records
 * that match the actual model files in the uploads/ directory.
 * 
 * Run this script manually when you need to sync production database:
 * tsx scripts/populate-production-db.ts
 */

async function populateProductionDatabase() {
  console.log('🚀 Starting production database population...\n');
  
  // Connect to production database
  const connectionString = process.env.DATABASE_URL;
  if (!connectionString) {
    throw new Error('DATABASE_URL environment variable is not set!');
  }
  
  console.log('📦 Connecting to production database...');
  const client = postgres(connectionString);
  const db = drizzle(client);
  
  // Define the models that exist in uploads/ directory
  const modelsToInsert = [
    {
      id: 42,
      name: '5D (28 Oct 2025)',
      filename: '5D (28 Oct 2025).pt',
      description: '',
      status: 'ready',
      inputSize: '96x180',
      fileSize: 1883662,
      modelType: 'cnn',
      confidence: '0.8800',
      apiCalls: 0,
      errorMessage: null,
      createdAt: new Date('2025-10-31T06:24:26.447Z'),
      updatedAt: new Date('2025-10-31T06:24:26.447Z'),
      isActive: true,
      lookbackDays: 5,
      isMainModel: true,
    },
    {
      id: 41,
      name: 'CNN 20-day Mix Model 12',
      filename: 'cnn20250728_20_5_mix-12.pth',
      description: '20-day prediction model',
      status: 'ready',
      inputSize: null,
      fileSize: 261966,
      modelType: 'cnn',
      confidence: '0.8200',
      apiCalls: 0,
      errorMessage: null,
      createdAt: new Date('2025-10-31T06:24:26.447Z'),
      updatedAt: new Date('2025-10-31T06:24:26.447Z'),
      isActive: true,
      lookbackDays: 20,
      isMainModel: true,
    },
  ];
  
  console.log(`\n📝 Inserting ${modelsToInsert.length} models...\n`);
  
  for (const model of modelsToInsert) {
    try {
      await db.insert(models).values(model).onConflictDoNothing();
      console.log(`  ✓ Model ${model.id}: ${model.name}`);
      console.log(`    - File: ${model.filename}`);
      console.log(`    - Lookback: ${model.lookbackDays} days`);
      console.log(`    - Confidence: ${model.confidence}`);
      console.log('');
    } catch (error) {
      console.error(`  ✗ Failed to insert model ${model.id}:`, error);
    }
  }
  
  // Verify insertion
  console.log('🔍 Verifying production database...\n');
  const allModels = await db.select().from(models);
  
  console.log(`Total models in production: ${allModels.length}`);
  for (const model of allModels) {
    console.log(`  - ID ${model.id}: ${model.name} (${model.lookbackDays}-day, ${model.status})`);
  }
  
  // Close connection
  await client.end();
  
  console.log('\n✅ Production database population complete!');
  console.log('\n📌 Next steps:');
  console.log('   1. The deployed app should now show 2 models');
  console.log('   2. Model files are already in the deployment (tracked by Git)');
  console.log('   3. You can now use predictions and backtesting in production');
}

populateProductionDatabase().catch((error) => {
  console.error('❌ Failed to populate production database:', error);
  process.exit(1);
});
