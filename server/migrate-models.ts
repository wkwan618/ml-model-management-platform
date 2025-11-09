// One-time migration script to upload existing model files to object storage
import { ModelStorageService } from "./objectStorage";
import { promises as fs } from "fs";
import path from "path";

async function migrateModels() {
  console.log("Starting model migration to object storage...");
  
  const modelStorage = new ModelStorageService();
  const uploadsDir = "uploads";
  
  try {
    // Get all .pt and .pth files from uploads directory
    const files = await fs.readdir(uploadsDir);
    const modelFiles = files.filter(f => f.endsWith(".pt") || f.endsWith(".pth"));
    
    console.log(`Found ${modelFiles.length} model files to migrate`);
    
    for (const filename of modelFiles) {
      const localPath = path.join(uploadsDir, filename);
      
      // Check if already exists in object storage
      const exists = await modelStorage.modelExists(filename);
      if (exists) {
        console.log(`✓ ${filename} already in object storage, skipping`);
        continue;
      }
      
      // Upload to object storage
      console.log(`Uploading ${filename}...`);
      await modelStorage.uploadModelFile(localPath, filename);
      console.log(`✓ Uploaded ${filename} to object storage`);
    }
    
    console.log("Migration complete!");
  } catch (error) {
    console.error("Migration failed:", error);
    process.exit(1);
  }
}

migrateModels();
