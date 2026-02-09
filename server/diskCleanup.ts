import fs from "fs/promises";
import path from "path";
import { log } from "./vite";

const TEMP_CHARTS_DIR = "temp_charts";
const CHART_CACHE_DIR = "uploads/charts/cache";
const EQUITY_CHARTS_DIR = "uploads/charts";
const TEMP_IMAGES_DIR = "uploads/images";

const ONE_HOUR_MS = 60 * 60 * 1000;
const ONE_DAY_MS = 24 * ONE_HOUR_MS;
const SEVEN_DAYS_MS = 7 * ONE_DAY_MS;

const CLEANUP_INTERVAL_MS = 30 * 60 * 1000;

async function cleanDirectory(dirPath: string, maxAgeMs: number): Promise<number> {
  let removed = 0;
  try {
    const entries = await fs.readdir(dirPath, { withFileTypes: true });
    const now = Date.now();

    for (const entry of entries) {
      if (!entry.isFile()) continue;
      const filePath = path.join(dirPath, entry.name);
      try {
        const stat = await fs.stat(filePath);
        if (now - stat.mtimeMs > maxAgeMs) {
          await fs.unlink(filePath);
          removed++;
        }
      } catch {
      }
    }
  } catch {
  }
  return removed;
}

async function getDirSize(dirPath: string): Promise<{ files: number; bytes: number }> {
  let files = 0;
  let bytes = 0;
  try {
    const entries = await fs.readdir(dirPath, { withFileTypes: true });
    for (const entry of entries) {
      if (!entry.isFile()) continue;
      try {
        const stat = await fs.stat(path.join(dirPath, entry.name));
        files++;
        bytes += stat.size;
      } catch {
      }
    }
  } catch {
  }
  return { files, bytes };
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes}B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)}KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)}MB`;
}

export async function runDiskCleanup(): Promise<void> {
  const tempRemoved = await cleanDirectory(TEMP_CHARTS_DIR, ONE_HOUR_MS);
  const cacheRemoved = await cleanDirectory(CHART_CACHE_DIR, ONE_DAY_MS);
  const equityRemoved = await cleanDirectory(EQUITY_CHARTS_DIR, SEVEN_DAYS_MS);
  const imagesRemoved = await cleanDirectory(TEMP_IMAGES_DIR, ONE_HOUR_MS);

  const totalRemoved = tempRemoved + cacheRemoved + equityRemoved + imagesRemoved;

  if (totalRemoved > 0) {
    log(`Disk cleanup: removed ${totalRemoved} files (temp:${tempRemoved} cache:${cacheRemoved} equity:${equityRemoved} images:${imagesRemoved})`);
  }
}

export async function logDiskUsage(): Promise<void> {
  const dirs = [TEMP_CHARTS_DIR, CHART_CACHE_DIR, EQUITY_CHARTS_DIR];
  const results: string[] = [];

  for (const dir of dirs) {
    const { files, bytes } = await getDirSize(dir);
    if (files > 0) {
      results.push(`${dir}: ${files} files (${formatBytes(bytes)})`);
    }
  }

  if (results.length > 0) {
    log(`Disk usage: ${results.join(", ")}`);
  }
}

export function startPeriodicCleanup(): void {
  runDiskCleanup().then(() => logDiskUsage());

  setInterval(async () => {
    await runDiskCleanup();
    await logDiskUsage();
  }, CLEANUP_INTERVAL_MS);

  log(`Disk cleanup scheduled every ${CLEANUP_INTERVAL_MS / 60000} minutes`);
}
