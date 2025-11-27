// Object Storage service for storing ML model files
// Referenced from blueprint:javascript_object_storage integration
import { Storage, File } from "@google-cloud/storage";
import { Response } from "express";
import { createReadStream, createWriteStream } from "fs";
import { promises as fs } from "fs";
import path from "path";

const REPLIT_SIDECAR_ENDPOINT = "http://127.0.0.1:1106";

// The object storage client configured for Replit
export const objectStorageClient = new Storage({
  credentials: {
    audience: "replit",
    subject_token_type: "access_token",
    token_url: `${REPLIT_SIDECAR_ENDPOINT}/token`,
    type: "external_account",
    credential_source: {
      url: `${REPLIT_SIDECAR_ENDPOINT}/credential`,
      format: {
        type: "json",
        subject_token_field_name: "access_token",
      },
    },
    universe_domain: "googleapis.com",
  },
  projectId: "",
});

export class ObjectNotFoundError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ObjectNotFoundError";
    Object.setPrototypeOf(this, ObjectNotFoundError.prototype);
  }
}

// Helper function to parse object storage paths like "/bucketName/objectPath"
function parseObjectPath(path: string): { bucketName: string; objectName: string } {
  if (!path.startsWith("/")) {
    path = `/${path}`;
  }
  const pathParts = path.split("/");
  if (pathParts.length < 3) {
    throw new Error("Invalid path: must contain at least a bucket name");
  }

  const bucketName = pathParts[1];
  const objectName = pathParts.slice(2).join("/");

  return { bucketName, objectName };
}

// Service for managing ML model files in object storage
export class ModelStorageService {
  private privateObjectDir: string;

  constructor() {
    const dir = process.env.PRIVATE_OBJECT_DIR || "";
    if (!dir) {
      throw new Error(
        "PRIVATE_OBJECT_DIR not set. Object storage is not configured."
      );
    }
    this.privateObjectDir = dir;
  }

  // Upload a model file to object storage
  async uploadModelFile(localFilePath: string, filename: string): Promise<string> {
    const objectPath = `${this.privateObjectDir}/models/${filename}`;
    const { bucketName, objectName } = parseObjectPath(objectPath);

    const bucket = objectStorageClient.bucket(bucketName);
    const file = bucket.file(objectName);

    // Upload the file
    await bucket.upload(localFilePath, {
      destination: objectName,
      metadata: {
        contentType: "application/octet-stream",
        metadata: {
          originalFilename: filename,
        },
      },
    });

    console.log(`Uploaded model ${filename} to object storage: ${objectPath}`);
    return objectPath;
  }

  // Download a model file from object storage to a local temporary path
  async downloadModelFile(filename: string, localPath: string): Promise<void> {
    const objectPath = `${this.privateObjectDir}/models/${filename}`;
    const { bucketName, objectName } = parseObjectPath(objectPath);

    const bucket = objectStorageClient.bucket(bucketName);
    const file = bucket.file(objectName);

    // Check if file exists
    const [exists] = await file.exists();
    if (!exists) {
      throw new ObjectNotFoundError(`Model file not found: ${filename}`);
    }

    // Download to local path
    await file.download({ destination: localPath });
  }

  // Get a File object for a model (for streaming, etc.)
  async getModelFile(filename: string): Promise<File> {
    const objectPath = `${this.privateObjectDir}/models/${filename}`;
    const { bucketName, objectName } = parseObjectPath(objectPath);

    const bucket = objectStorageClient.bucket(bucketName);
    const file = bucket.file(objectName);

    const [exists] = await file.exists();
    if (!exists) {
      throw new ObjectNotFoundError(`Model file not found: ${filename}`);
    }

    return file;
  }

  // Check if a model exists in object storage
  async modelExists(filename: string): Promise<boolean> {
    try {
      const objectPath = `${this.privateObjectDir}/models/${filename}`;
      const { bucketName, objectName } = parseObjectPath(objectPath);

      const bucket = objectStorageClient.bucket(bucketName);
      const file = bucket.file(objectName);

      const [exists] = await file.exists();
      return exists;
    } catch (error) {
      return false;
    }
  }

  // Delete a model file from object storage
  async deleteModelFile(filename: string): Promise<void> {
    const objectPath = `${this.privateObjectDir}/models/${filename}`;
    const { bucketName, objectName } = parseObjectPath(objectPath);

    const bucket = objectStorageClient.bucket(bucketName);
    const file = bucket.file(objectName);

    await file.delete();
    console.log(`Deleted model ${filename} from object storage`);
  }

  // List all model files in object storage
  async listModelFiles(): Promise<Array<{ name: string; size: number; updated: Date }>> {
    const objectPath = `${this.privateObjectDir}/models/`;
    const { bucketName, objectName: prefix } = parseObjectPath(objectPath);

    const bucket = objectStorageClient.bucket(bucketName);
    
    const [files] = await bucket.getFiles({ prefix });
    
    const modelFiles = files
      .filter(file => {
        const name = file.name.replace(prefix, '');
        return name && (name.endsWith('.pt') || name.endsWith('.pth'));
      })
      .map(file => ({
        name: file.name.replace(prefix, ''),
        size: parseInt(file.metadata.size as string) || 0,
        updated: new Date(file.metadata.updated as string),
      }));

    console.log(`Found ${modelFiles.length} model files in object storage`);
    return modelFiles;
  }
}
