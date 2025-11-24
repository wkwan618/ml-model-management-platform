import { db } from "../storage";
import { backtests, adminJobs, backtestTrades, predictions } from "@shared/schema";
import { eq, and, isNotNull, isNull, inArray, desc } from "drizzle-orm";
import { spawn } from "child_process";
import path from "path";
import fs from "fs";

interface EquityHistoryPoint {
  date: string;
  equity: number;
  aumDeployedPct?: number;
  upPredictionPct?: number;
}

export async function regenerateEquityCharts(jobId: number, filter: "all" | "latest" | "missing" = "all") {
  try {
    // Update job status to running
    await db
      .update(adminJobs)
      .set({
        status: "running",
        startedAt: new Date(),
      })
      .where(eq(adminJobs.id, jobId));

    // Find backtests based on filter
    let backtestsToUpdate;
    if (filter === "latest") {
      // Get only the latest backtest with equity history (highest ID)
      backtestsToUpdate = await db
        .select()
        .from(backtests)
        .where(isNotNull(backtests.equityHistory))
        .orderBy(desc(backtests.id))
        .limit(1);
    } else if (filter === "missing") {
      // Get backtests with equity history but no chart
      backtestsToUpdate = await db
        .select()
        .from(backtests)
        .where(
          and(
            isNotNull(backtests.equityHistory),
            isNull(backtests.equityChartPath)
          )
        );
    } else {
      // Get all backtests with equity history
      backtestsToUpdate = await db
        .select()
        .from(backtests)
        .where(isNotNull(backtests.equityHistory));
    }

    const totalBacktests = backtestsToUpdate.length;

    // Update total items
    await db
      .update(adminJobs)
      .set({ totalItems: totalBacktests })
      .where(eq(adminJobs.id, jobId));

    if (totalBacktests === 0) {
      await db
        .update(adminJobs)
        .set({
          status: "completed",
          completedAt: new Date(),
          progress: 100,
          result: { message: "No backtests with equity history found", updatedCount: 0 },
        })
        .where(eq(adminJobs.id, jobId));

      return { success: true, updatedCount: 0 };
    }

    let updatedCount = 0;
    let skippedCount = 0;

    // Process each backtest
    for (let i = 0; i < backtestsToUpdate.length; i++) {
      const backtest = backtestsToUpdate[i];

      try {
        // Parse equity history
        let equityHistory = backtest.equityHistory as EquityHistoryPoint[];
        let spyBenchmark = backtest.spyBenchmark as EquityHistoryPoint[] | null;
        let qqqBenchmark = backtest.qqqBenchmark as EquityHistoryPoint[] | null;
        
        if (!equityHistory || equityHistory.length === 0) {
          console.log(`Backtest ${backtest.id} has no equity history data, skipping`);
          skippedCount++;
          continue;
        }
        
        // Always recalculate upPredictionPct from predictions cache to get true universe percentage
        console.log(`Backtest ${backtest.id}: Recalculating upPredictionPct from predictions cache...`);
        equityHistory = await enrichEquityHistoryWithUpPredictionPct(backtest.id, equityHistory);
        
        // Save updated equity history back to database
        await db
          .update(backtests)
          .set({ equityHistory })
          .where(eq(backtests.id, backtest.id));
        
        console.log(`Updated equity history with upPredictionPct for backtest ${backtest.id}`);


        // If benchmarks are missing, calculate them
        if (!spyBenchmark || !qqqBenchmark) {
          console.log(`Backtest ${backtest.id} missing benchmarks, calculating...`);
          const benchmarks = await calculateMissingBenchmarks(
            equityHistory,
            backtest.startingCapital?.toString() || "10000"
          );
          
          if (benchmarks) {
            // Only update benchmarks that were successfully calculated (non-null)
            // This preserves existing data if calculation fails for one benchmark
            const updateData: any = {};
            
            if (!spyBenchmark && benchmarks.spyBenchmark) {
              spyBenchmark = benchmarks.spyBenchmark;
              updateData.spyBenchmark = benchmarks.spyBenchmark;
            }
            
            if (!qqqBenchmark && benchmarks.qqqBenchmark) {
              qqqBenchmark = benchmarks.qqqBenchmark;
              updateData.qqqBenchmark = benchmarks.qqqBenchmark;
            }
            
            // Only update database if we have at least one new benchmark
            if (Object.keys(updateData).length > 0) {
              await db
                .update(backtests)
                .set(updateData)
                .where(eq(backtests.id, backtest.id));
              
              console.log(`Saved benchmark data for backtest ${backtest.id}: ${Object.keys(updateData).join(', ')}`);
            } else {
              console.log(`Benchmark calculation returned no new data for backtest ${backtest.id}`);
            }
          } else {
            console.log(`Benchmark calculation failed for backtest ${backtest.id}, preserving existing data`);
          }
        }

        // Generate chart using Python
        const chartPath = await generateChartFromEquityHistory(
          backtest.id,
          equityHistory,
          backtest.startingCapital?.toString() || "10000",
          spyBenchmark,
          qqqBenchmark
        );

        if (chartPath) {
          // Update backtest with new chart path
          await db
            .update(backtests)
            .set({ equityChartPath: chartPath })
            .where(eq(backtests.id, backtest.id));

          updatedCount++;
          console.log(`Regenerated chart for backtest ${backtest.id}: ${chartPath}`);
        } else {
          console.error(`Failed to generate chart for backtest ${backtest.id}`);
          skippedCount++;
        }

        // Update progress
        const progress = Math.round(((i + 1) / totalBacktests) * 100);
        await db
          .update(adminJobs)
          .set({ progress })
          .where(eq(adminJobs.id, jobId));
      } catch (error) {
        console.error(`Error processing backtest ${backtest.id}:`, error);
        skippedCount++;
        // Continue with next backtest
      }
    }

    // Mark job as completed
    await db
      .update(adminJobs)
      .set({
        status: "completed",
        completedAt: new Date(),
        progress: 100,
        result: { 
          message: `Successfully regenerated ${updatedCount} charts, skipped ${skippedCount}`, 
          updatedCount,
          skippedCount,
          totalBacktests,
        },
      })
      .where(eq(adminJobs.id, jobId));

    return { success: true, updatedCount, skippedCount, totalBacktests };
  } catch (error) {
    // Mark job as failed
    await db
      .update(adminJobs)
      .set({
        status: "failed",
        completedAt: new Date(),
        errorMessage: error instanceof Error ? error.message : "Unknown error",
      })
      .where(eq(adminJobs.id, jobId));

    throw error;
  }
}

async function generateChartFromEquityHistory(
  backtestId: number,
  equityHistory: EquityHistoryPoint[],
  startingCapital: string,
  spyBenchmark: EquityHistoryPoint[] | null = null,
  qqqBenchmark: EquityHistoryPoint[] | null = null
): Promise<string | null> {
  return new Promise((resolve, reject) => {
    const scriptPath = path.join(process.cwd(), "server/ml/generate_equity_chart.py");
    
    // Ensure charts directory exists
    const chartsDir = path.join(process.cwd(), "uploads/charts");
    if (!fs.existsSync(chartsDir)) {
      fs.mkdirSync(chartsDir, { recursive: true });
    }
    
    // Construct output path
    const outputPath = path.join(process.cwd(), "uploads/charts", `equity_backtest_${backtestId}.png`);
    
    // Build chart data
    const chartData = {
      equity_history: equityHistory,
      output_path: outputPath,
      ticker_list_str: `Backtest #${backtestId}`,
      spy_benchmark: spyBenchmark,
      qqq_benchmark: qqqBenchmark
    };

    // Write data to temp file to avoid E2BIG error
    const tempDir = path.join(process.cwd(), 'tmp');
    if (!fs.existsSync(tempDir)) {
      fs.mkdirSync(tempDir, { recursive: true });
    }
    
    const tempFilePath = path.join(tempDir, `chart_data_${backtestId}_${Date.now()}.json`);
    
    try {
      fs.writeFileSync(tempFilePath, JSON.stringify(chartData));
    } catch (error) {
      console.error(`Failed to write temp file for chart generation:`, error);
      reject(error);
      return;
    }

    // Call generate_equity_chart.py with temp file path
    const pythonProcess = spawn("python3", [scriptPath, tempFilePath]);

    let output = "";
    let errorOutput = "";

    pythonProcess.stdout.on("data", (data) => {
      output += data.toString();
    });

    pythonProcess.stderr.on("data", (data) => {
      errorOutput += data.toString();
      console.error(`Chart regeneration stderr: ${data}`);
    });

    pythonProcess.on("close", (code) => {
      if (code === 0) {
        try {
          const result = JSON.parse(output.trim());
          if (result.success && result.chart_path) {
            // Convert absolute path to relative path starting with /uploads/
            const relativePath = result.chart_path.replace(process.cwd(), '');
            resolve(relativePath);
          } else {
            console.error(`Chart generation failed: ${result.error || 'Unknown error'}`);
            resolve(null);
          }
        } catch (error) {
          console.error(`Failed to parse chart generation output: ${error}`);
          resolve(null);
        }
      } else {
        console.error(`Chart regeneration failed with code ${code}: ${errorOutput}`);
        resolve(null);
      }
    });

    pythonProcess.on("error", (error) => {
      console.error(`Failed to start chart regeneration process:`, error);
      reject(error);
    });
  });
}

async function calculateMissingBenchmarks(
  equityHistory: EquityHistoryPoint[],
  startingCapital: string
): Promise<{ spyBenchmark: EquityHistoryPoint[] | null; qqqBenchmark: EquityHistoryPoint[] | null } | null> {
  return new Promise((resolve) => {
    const scriptPath = path.join(process.cwd(), "server/ml/calculate_benchmarks.py");
    
    // Extract start and end dates from equity history
    const dates = equityHistory.map(point => point.date).sort();
    const startDate = dates[0];
    const endDate = dates[dates.length - 1];
    
    const args = [
      scriptPath,
      startDate,
      endDate,
      startingCapital
    ];

    const pythonProcess = spawn("python3", args);

    let output = "";
    let errorOutput = "";

    pythonProcess.stdout.on("data", (data) => {
      output += data.toString();
    });

    pythonProcess.stderr.on("data", (data) => {
      errorOutput += data.toString();
      console.error(`Benchmark calculation stderr: ${data}`);
    });

    pythonProcess.on("close", (code) => {
      if (code === 0) {
        try {
          const result = JSON.parse(output.trim());
          resolve(result);
        } catch (error) {
          console.error(`Failed to parse benchmark calculation output: ${error}`);
          resolve(null);
        }
      } else {
        console.error(`Benchmark calculation failed with code ${code}: ${errorOutput}`);
        resolve(null);
      }
    });

    pythonProcess.on("error", (error) => {
      console.error(`Failed to start benchmark calculation process:`, error);
      resolve(null);
    });
  });
}

async function enrichEquityHistoryWithUpPredictionPct(
  backtestId: number,
  equityHistory: EquityHistoryPoint[]
): Promise<EquityHistoryPoint[]> {
  // Fetch backtest details to get model_id and tickers
  const backtest = await db
    .select()
    .from(backtests)
    .where(eq(backtests.id, backtestId))
    .limit(1);
  
  if (!backtest || backtest.length === 0) {
    console.error(`Backtest ${backtestId} not found`);
    return equityHistory.map(point => ({ ...point, upPredictionPct: 0 }));
  }
  
  const modelId = backtest[0].modelId;
  const tickers = backtest[0].tickers as string[];
  
  if (!modelId || !tickers || tickers.length === 0) {
    console.log(`Backtest ${backtestId} missing modelId or tickers`);
    return equityHistory.map(point => ({ ...point, upPredictionPct: 0 }));
  }
  
  // For each date in equity history, query predictions table for all tickers
  const enrichedHistory = await Promise.all(
    equityHistory.map(async (point) => {
      const currentDate = point.date;
      
      // Fetch all predictions for this date across all tickers in universe
      const allPredictions = await db
        .select({
          ticker: predictions.ticker,
          prediction: predictions.prediction
        })
        .from(predictions)
        .where(
          and(
            eq(predictions.modelId, modelId),
            eq(predictions.asOfDate, currentDate),
            inArray(predictions.ticker, tickers)
          )
        );
      
      if (allPredictions.length === 0) {
        // No predictions found for this date
        return {
          ...point,
          upPredictionPct: 0
        };
      }
      
      // Count how many predictions were "Up"
      const upCount = allPredictions.filter(
        pred => pred.prediction?.toLowerCase() === 'up'
      ).length;
      
      const upPredictionPct = (upCount / allPredictions.length) * 100;
      
      return {
        ...point,
        upPredictionPct: Math.round(upPredictionPct * 100) / 100 // Round to 2 decimals
      };
    })
  );
  
  return enrichedHistory;
}
