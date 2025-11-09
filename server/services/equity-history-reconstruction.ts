import { db } from "../storage";
import { backtests, backtestTrades, adminJobs } from "@shared/schema";
import { eq, and, isNull } from "drizzle-orm";

interface EquityHistoryPoint {
  date: string;
  equity: number;
}

// Helper function to normalize dates to ISO YYYY-MM-DD format
function formatDateToISO(date: Date | string | null): string | null {
  if (!date) return null;
  const d = typeof date === 'string' ? new Date(date) : date;
  if (isNaN(d.getTime())) return null;
  return d.toISOString().split('T')[0];
}

export async function reconstructEquityHistory(jobId: number) {
  try {
    // Update job status to running
    await db
      .update(adminJobs)
      .set({
        status: "running",
        startedAt: new Date(),
      })
      .where(eq(adminJobs.id, jobId));

    // Find all completed backtests WITHOUT equity history
    const backtestsToUpdate = await db
      .select()
      .from(backtests)
      .where(
        and(
          eq(backtests.status, "completed"),
          isNull(backtests.equityHistory)
        )
      );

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
          result: { message: "No backtests need equity history reconstruction", updatedCount: 0 },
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
        // Get all trades for this backtest, sorted by exit date
        const trades = await db
          .select()
          .from(backtestTrades)
          .where(eq(backtestTrades.backtestId, backtest.id));

        if (trades.length === 0) {
          console.log(`Backtest ${backtest.id} has no trades, skipping`);
          skippedCount++;
          continue;
        }

        // Reconstruct equity history from trades
        const startingCapital = parseFloat(backtest.startingCapital?.toString() || "10000");
        const equityHistory = reconstructEquityFromTrades(
          trades,
          startingCapital,
          backtest.startDate?.toString() || null,
          backtest.endDate?.toString() || null
        );

        if (!equityHistory || equityHistory.length === 0) {
          console.log(`Failed to reconstruct equity history for backtest ${backtest.id}`);
          skippedCount++;
          continue;
        }

        // Calculate max AUM deployed from trades
        const maxAumDeployed = calculateMaxAumDeployed(trades, startingCapital);

        // Update backtest with reconstructed equity history and AUM
        await db
          .update(backtests)
          .set({ 
            equityHistory: equityHistory,
            aumDeployedPct: maxAumDeployed
          })
          .where(eq(backtests.id, backtest.id));

        updatedCount++;
        console.log(`Reconstructed equity history for backtest ${backtest.id}: ${equityHistory.length} points`);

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
          message: `Successfully reconstructed equity history for ${updatedCount} backtests, skipped ${skippedCount}`, 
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

function reconstructEquityFromTrades(
  trades: any[],
  startingCapital: number,
  startDate: string | null,
  endDate: string | null
): EquityHistoryPoint[] {
  if (trades.length === 0) return [];

  // Filter out trades with missing exit dates and normalize to ISO format
  const validTrades: Array<any & { exitDateISO: string }> = [];
  
  trades.forEach(trade => {
    const exitDateISO = formatDateToISO(trade.exitDate);
    if (!exitDateISO) {
      console.warn(`Trade for ${trade.ticker} has invalid exit date, skipping in reconstruction`);
      return;
    }
    validTrades.push({ ...trade, exitDateISO });
  });

  if (validTrades.length === 0) {
    console.warn('No valid trades with exit dates found');
    return [];
  }

  // Sort trades by exit date
  const sortedTrades = [...validTrades].sort((a, b) => {
    return a.exitDateISO.localeCompare(b.exitDateISO);
  });

  const equityHistory: EquityHistoryPoint[] = [];
  let currentEquity = startingCapital;

  // Add starting point with normalized date
  const startDateISO = formatDateToISO(startDate);
  if (startDateISO) {
    equityHistory.push({
      date: startDateISO,
      equity: startingCapital
    });
  }

  // Build equity curve from trades
  // Group trades by exit date (ISO format) to handle multiple trades closing on same day
  const tradesByDate: { [date: string]: any[] } = {};
  sortedTrades.forEach(trade => {
    const date = trade.exitDateISO;
    if (!tradesByDate[date]) {
      tradesByDate[date] = [];
    }
    tradesByDate[date].push(trade);
  });

  // Process each date
  const dates = Object.keys(tradesByDate).sort();
  dates.forEach(date => {
    const dayTrades = tradesByDate[date];
    const dayPnL = dayTrades.reduce((sum, trade) => sum + parseFloat(trade.pnl?.toString() || "0"), 0);
    currentEquity += dayPnL;

    equityHistory.push({
      date: date,
      equity: currentEquity
    });
  });

  return equityHistory;
}

function calculateMaxAumDeployed(trades: any[], startingCapital: number): number {
  if (trades.length === 0 || startingCapital === 0) return 0;

  // Filter out trades with missing dates and normalize to ISO
  const validTrades: Array<any & { entryDateISO: string; exitDateISO: string }> = [];
  
  trades.forEach(trade => {
    const entryDateISO = formatDateToISO(trade.entryDate);
    const exitDateISO = formatDateToISO(trade.exitDate);
    if (!entryDateISO || !exitDateISO) {
      return;
    }
    validTrades.push({ ...trade, entryDateISO, exitDateISO });
  });

  if (validTrades.length === 0) return 0;

  // Group trades by date to find max concurrent positions
  const positionsByDate: { [date: string]: any[] } = {};
  
  validTrades.forEach(trade => {
    const entryDate = new Date(trade.entryDateISO);
    const exitDate = new Date(trade.exitDateISO);
    
    // For each day this position was open, track it
    let currentDate = new Date(entryDate);
    while (currentDate <= exitDate) {
      const dateStr = formatDateToISO(currentDate) || '';
      if (dateStr && !positionsByDate[dateStr]) {
        positionsByDate[dateStr] = [];
      }
      if (dateStr) {
        positionsByDate[dateStr].push(trade);
      }
      currentDate.setDate(currentDate.getDate() + 1);
    }
  });

  // Find max capital deployed across all days
  let maxDeployed = 0;
  Object.values(positionsByDate).forEach(dayPositions => {
    const deployed = dayPositions.reduce((sum, trade) => {
      // Use Math.abs() for shares to properly count short positions
      const entryPrice = parseFloat(trade.entryPrice?.toString() || "0");
      const shares = Math.abs(parseInt(trade.shares?.toString() || "0"));
      const positionValue = entryPrice * shares;
      return sum + positionValue;
    }, 0);
    maxDeployed = Math.max(maxDeployed, deployed);
  });

  // Calculate as percentage of starting capital
  return (maxDeployed / startingCapital) * 100;
}
