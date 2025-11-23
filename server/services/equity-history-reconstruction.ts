import { db } from "../storage";
import { backtests, backtestTrades, adminJobs } from "@shared/schema";
import { eq, and, isNull, inArray } from "drizzle-orm";

interface EquityHistoryPoint {
  date: string;
  equity: number;
  aumDeployedPct?: number;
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

    // Find all completed or failed backtests with trade data
    // (Failed backtests may have trades if simulation succeeded but results processing failed, e.g., E2BIG error)
    const backtestsToUpdate = await db
      .select()
      .from(backtests)
      .where(inArray(backtests.status, ["completed", "failed"]));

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
          backtest.fromDate || null,
          backtest.toDate || null
        );

        if (!equityHistory || equityHistory.length === 0) {
          console.log(`Failed to reconstruct equity history for backtest ${backtest.id}`);
          skippedCount++;
          continue;
        }

        // Calculate max AUM deployed from trades
        const maxAumDeployed = calculateMaxAumDeployed(trades, startingCapital);

        // Calculate performance metrics from trades
        const totalPnL = trades.reduce((sum, trade) => sum + parseFloat(trade.pnl?.toString() || "0"), 0);
        const totalReturnPct = (totalPnL / startingCapital) * 100;
        const winningTrades = trades.filter(t => parseFloat(t.pnl?.toString() || "0") > 0).length;
        const losingTrades = trades.filter(t => parseFloat(t.pnl?.toString() || "0") < 0).length;
        const winRate = trades.length > 0 ? (winningTrades / trades.length) * 100 : 0;

        // Update backtest with reconstructed equity history, AUM, and performance metrics
        // If backtest was "failed" but has valid trades, mark it as "completed" now
        const updateData: any = { 
          equityHistory: equityHistory,
          aumDeployedPct: maxAumDeployed.toString(),
          totalReturn: totalPnL,
          totalReturnPct: totalReturnPct,
          totalTrades: trades.length,
          winningTrades,
          losingTrades,
          winRate
        };

        // If this was a failed backtest with valid trades, mark it as completed
        if (backtest.status === "failed") {
          updateData.status = "completed";
          updateData.completedAt = new Date();
          updateData.errorMessage = null;
          console.log(`Backtest ${backtest.id} was marked as failed but has ${trades.length} valid trades - marking as completed`);
        }

        await db
          .update(backtests)
          .set(updateData)
          .where(eq(backtests.id, backtest.id));

        updatedCount++;
        console.log(`Reconstructed equity history for backtest ${backtest.id}: ${equityHistory.length} points, ${trades.length} trades`);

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

  // Normalize and validate all trades with entry and exit dates
  const validTrades: Array<any & { entryDateISO: string; exitDateISO: string; tradeId: string }> = [];
  
  trades.forEach((trade, index) => {
    const entryDateISO = formatDateToISO(trade.entryDate);
    const exitDateISO = formatDateToISO(trade.exitDate);
    if (!entryDateISO || !exitDateISO) {
      console.warn(`Trade for ${trade.ticker} has invalid dates, skipping in reconstruction`);
      return;
    }
    // Use trade ID if available, otherwise create unique key
    const tradeId = trade.id?.toString() || `${trade.ticker}_${entryDateISO}_${index}`;
    validTrades.push({ ...trade, entryDateISO, exitDateISO, tradeId });
  });

  if (validTrades.length === 0) {
    console.warn('No valid trades found');
    return [];
  }

  // Build event map for efficient lookup
  interface DayEvents {
    entries: Array<any>;
    exits: Array<any>;
  }
  
  const eventsByDate = new Map<string, DayEvents>();
  validTrades.forEach(trade => {
    // Entry events
    if (!eventsByDate.has(trade.entryDateISO)) {
      eventsByDate.set(trade.entryDateISO, { entries: [], exits: [] });
    }
    eventsByDate.get(trade.entryDateISO)!.entries.push(trade);
    
    // Exit events
    if (!eventsByDate.has(trade.exitDateISO)) {
      eventsByDate.set(trade.exitDateISO, { entries: [], exits: [] });
    }
    eventsByDate.get(trade.exitDateISO)!.exits.push(trade);
  });

  // Determine date range
  const startDateISO = formatDateToISO(startDate);
  const endDateISO = formatDateToISO(endDate);
  if (!startDateISO || !endDateISO) {
    console.warn('Invalid start or end date');
    return [];
  }

  // Iterate day-by-day from start to end
  const equityHistory: EquityHistoryPoint[] = [];
  let currentEquity = startingCapital;
  const activePositions = new Map<string, any>();
  
  let currentDate = new Date(startDateISO);
  const lastDate = new Date(endDateISO);
  
  while (currentDate <= lastDate) {
    const dateStr = formatDateToISO(currentDate)!;
    const dayEvents = eventsByDate.get(dateStr);
    
    let dayPnL = 0;
    
    // Process day's events if any
    if (dayEvents) {
      // Process entries first
      dayEvents.entries.forEach(trade => {
        activePositions.set(trade.tradeId, trade);
      });
      
      // Add exit P&L but don't remove positions yet (they're still deployed until end of day)
      dayEvents.exits.forEach(trade => {
        dayPnL += parseFloat(trade.pnl?.toString() || "0");
      });
    }
    
    // Update equity
    currentEquity += dayPnL;
    
    // Calculate AUM deployed BEFORE removing exited positions
    // (positions are still deployed until end of day when they exit)
    const aumDeployed = Array.from(activePositions.values()).reduce((sum, trade) => {
      const entryPrice = parseFloat(trade.entryPrice?.toString() || "0");
      const shares = Math.abs(parseFloat(trade.shares?.toString() || "0"));
      return sum + (entryPrice * shares);
    }, 0);
    
    const aumDeployedPct = startingCapital > 0 ? (aumDeployed / startingCapital) * 100 : 0;
    
    // Now remove exited positions after AUM calculation
    if (dayEvents && dayEvents.exits) {
      dayEvents.exits.forEach(trade => {
        activePositions.delete(trade.tradeId);
      });
    }
    
    // Add snapshot for this day
    equityHistory.push({
      date: dateStr,
      equity: currentEquity,
      aumDeployedPct
    });
    
    // Move to next day
    currentDate.setDate(currentDate.getDate() + 1);
  }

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
