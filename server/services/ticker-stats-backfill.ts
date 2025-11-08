import { db } from "../storage";
import { backtests, backtestTrades, adminJobs } from "@shared/schema";
import { eq, and, isNull } from "drizzle-orm";

interface TickerStats {
  totalTrades: number;
  winningTrades: number;
  losingTrades: number;
  winRate: number;
  totalPnL: number;
  totalPnLPct: number;
  avgPnL: number;
  bestTrade: number | null;
  worstTrade: number | null;
}

export async function backfillTickerStats(jobId: number) {
  try {
    // Update job status to running
    await db
      .update(adminJobs)
      .set({
        status: "running",
        startedAt: new Date(),
      })
      .where(eq(adminJobs.id, jobId));

    // Find all completed backtests with NULL ticker_stats
    const backtestsToUpdate = await db
      .select()
      .from(backtests)
      .where(
        and(
          eq(backtests.status, "completed"),
          isNull(backtests.tickerStats)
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
          result: { message: "No backtests need updating", updatedCount: 0 },
        })
        .where(eq(adminJobs.id, jobId));

      return { success: true, updatedCount: 0 };
    }

    let updatedCount = 0;

    // Process each backtest
    for (let i = 0; i < backtestsToUpdate.length; i++) {
      const backtest = backtestsToUpdate[i];

      try {
        // Get all trades for this backtest
        const trades = await db
          .select()
          .from(backtestTrades)
          .where(eq(backtestTrades.backtestId, backtest.id));

        if (trades.length === 0) {
          // No trades, set empty ticker stats
          await db
            .update(backtests)
            .set({ tickerStats: {} })
            .where(eq(backtests.id, backtest.id));
          updatedCount++;
          continue;
        }

        // Calculate ticker stats
        const tickerStatsMap: Record<string, TickerStats> = {};

        for (const trade of trades) {
          if (!tickerStatsMap[trade.ticker]) {
            tickerStatsMap[trade.ticker] = {
              totalTrades: 0,
              winningTrades: 0,
              losingTrades: 0,
              winRate: 0,
              totalPnL: 0,
              totalPnLPct: 0,
              avgPnL: 0,
              bestTrade: null,
              worstTrade: null,
            };
          }

          const stats = tickerStatsMap[trade.ticker];
          const tradePnL = parseFloat(trade.pnl.toString());

          stats.totalTrades++;
          if (tradePnL > 0) {
            stats.winningTrades++;
          } else if (tradePnL < 0) {
            stats.losingTrades++;
          }

          stats.totalPnL += tradePnL;
          stats.totalPnLPct += parseFloat(trade.pnlPct.toString());

          if (stats.bestTrade === null || tradePnL > stats.bestTrade) {
            stats.bestTrade = tradePnL;
          }
          if (stats.worstTrade === null || tradePnL < stats.worstTrade) {
            stats.worstTrade = tradePnL;
          }
        }

        // Calculate averages and win rates
        for (const ticker in tickerStatsMap) {
          const stats = tickerStatsMap[ticker];
          stats.avgPnL = stats.totalTrades > 0 ? stats.totalPnL / stats.totalTrades : 0;
          stats.winRate = stats.totalTrades > 0 
            ? (stats.winningTrades / stats.totalTrades) * 100 
            : 0;
        }

        // Update backtest with ticker stats
        await db
          .update(backtests)
          .set({ tickerStats: tickerStatsMap })
          .where(eq(backtests.id, backtest.id));

        updatedCount++;

        // Update progress
        const progress = Math.round(((i + 1) / totalBacktests) * 100);
        await db
          .update(adminJobs)
          .set({ progress })
          .where(eq(adminJobs.id, jobId));
      } catch (error) {
        console.error(`Error processing backtest ${backtest.id}:`, error);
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
          message: `Successfully updated ${updatedCount} backtests`, 
          updatedCount,
          totalBacktests,
        },
      })
      .where(eq(adminJobs.id, jobId));

    return { success: true, updatedCount, totalBacktests };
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
