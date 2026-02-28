import fs from "fs/promises";
import path from "path";
import { log } from "./vite";

const TEMP_CHARTS_DIR = "temp_charts";
const CHART_CACHE_DIR = "uploads/charts/cache";
const EQUITY_CHARTS_DIR = "uploads/charts";
const TEMP_IMAGES_DIR = "uploads/images";
const UV_CACHE_DIR = ".cache/uv";

const ONE_HOUR_MS = 60 * 60 * 1000;
const ONE_DAY_MS = 24 * ONE_HOUR_MS;
const SEVEN_DAYS_MS = 7 * ONE_DAY_MS;

const CLEANUP_INTERVAL_MS = 30 * 60 * 1000;

let autoCleanupEnabled = true;
let cleanupTimer: ReturnType<typeof setInterval> | null = null;

async function removeDirectoryRecursive(dirPath: string): Promise<{ files: number; bytes: number }> {
  let files = 0;
  let bytes = 0;
  try {
    const stat = await fs.stat(dirPath);
    bytes = stat.size;
    await fs.rm(dirPath, { recursive: true, force: true });
    files = 1;
  } catch {
  }
  return { files, bytes };
}

async function getDirSizeRecursive(dirPath: string): Promise<{ files: number; bytes: number }> {
  let files = 0;
  let bytes = 0;
  try {
    const entries = await fs.readdir(dirPath, { withFileTypes: true });
    for (const entry of entries) {
      const fullPath = path.join(dirPath, entry.name);
      if (entry.isDirectory()) {
        const sub = await getDirSizeRecursive(fullPath);
        files += sub.files;
        bytes += sub.bytes;
      } else {
        try {
          const stat = await fs.stat(fullPath);
          files++;
          bytes += stat.size;
        } catch {}
      }
    }
  } catch {}
  return { files, bytes };
}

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

export async function runDiskCleanup(): Promise<{
  tempRemoved: number;
  cacheRemoved: number;
  equityRemoved: number;
  imagesRemoved: number;
  uvCacheCleared: boolean;
  totalRemoved: number;
}> {
  const tempRemoved = await cleanDirectory(TEMP_CHARTS_DIR, ONE_HOUR_MS);
  const cacheRemoved = await cleanDirectory(CHART_CACHE_DIR, ONE_DAY_MS);
  const equityRemoved = await cleanDirectory(EQUITY_CHARTS_DIR, SEVEN_DAYS_MS);
  const imagesRemoved = await cleanDirectory(TEMP_IMAGES_DIR, ONE_HOUR_MS);

  let uvCacheCleared = false;
  try {
    const uvSize = await getDirSizeRecursive(UV_CACHE_DIR);
    if (uvSize.bytes > 100 * 1024 * 1024) {
      await removeDirectoryRecursive(UV_CACHE_DIR);
      uvCacheCleared = true;
      log(`Disk cleanup: cleared uv cache (${formatBytes(uvSize.bytes)})`);
    }
  } catch {}

  const totalRemoved = tempRemoved + cacheRemoved + equityRemoved + imagesRemoved;

  if (totalRemoved > 0) {
    log(`Disk cleanup: removed ${totalRemoved} files (temp:${tempRemoved} cache:${cacheRemoved} equity:${equityRemoved} images:${imagesRemoved})`);
  }

  return { tempRemoved, cacheRemoved, equityRemoved, imagesRemoved, uvCacheCleared, totalRemoved };
}

export async function getDiskUsage(): Promise<{
  directories: Array<{ path: string; files: number; bytes: number; display: string }>;
  totalFiles: number;
  totalBytes: number;
  totalDisplay: string;
}> {
  const dirs = [TEMP_CHARTS_DIR, CHART_CACHE_DIR, EQUITY_CHARTS_DIR, TEMP_IMAGES_DIR];
  const directories: Array<{ path: string; files: number; bytes: number; display: string }> = [];
  let totalFiles = 0;
  let totalBytes = 0;

  for (const dir of dirs) {
    const { files, bytes } = await getDirSize(dir);
    directories.push({ path: dir, files, bytes, display: formatBytes(bytes) });
    totalFiles += files;
    totalBytes += bytes;
  }

  const uvCache = await getDirSizeRecursive(UV_CACHE_DIR);
  if (uvCache.bytes > 0) {
    directories.push({ path: UV_CACHE_DIR, files: uvCache.files, bytes: uvCache.bytes, display: formatBytes(uvCache.bytes) });
    totalFiles += uvCache.files;
    totalBytes += uvCache.bytes;
  }

  return { directories, totalFiles, totalBytes, totalDisplay: formatBytes(totalBytes) };
}

export function isAutoCleanupEnabled(): boolean {
  return autoCleanupEnabled;
}

function startTimer(): void {
  if (cleanupTimer) return;
  cleanupTimer = setInterval(async () => {
    await runDiskCleanup();
  }, CLEANUP_INTERVAL_MS);
}

function stopTimer(): void {
  if (!cleanupTimer) return;
  clearInterval(cleanupTimer);
  cleanupTimer = null;
}

export function setAutoCleanup(enabled: boolean): void {
  autoCleanupEnabled = enabled;
  if (enabled) {
    startTimer();
    log("Auto disk cleanup enabled");
  } else {
    stopTimer();
    log("Auto disk cleanup disabled (manual mode)");
  }
}

export async function clearUvCacheNow(): Promise<void> {
  try {
    const { execSync } = await import('child_process');
    execSync('uv cache clean', { stdio: 'ignore', timeout: 30000 });
    log('UV cache cleared at startup');
  } catch {
    try {
      await removeDirectoryRecursive(UV_CACHE_DIR);
      log('UV cache directory removed at startup');
    } catch {}
  }
}

export function startPeriodicCleanup(): void {
  clearUvCacheNow().then(() => runDiskCleanup());
  startTimer();
  log(`Disk cleanup scheduled every ${CLEANUP_INTERVAL_MS / 60000} minutes (auto mode)`);
}
