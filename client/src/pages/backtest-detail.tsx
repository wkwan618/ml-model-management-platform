import { useState, useEffect, useMemo } from "react";
import { useParams, useLocation } from "wouter";
import { useQuery } from "@tanstack/react-query";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Badge } from "@/components/ui/badge";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Loader2, ArrowLeft, TrendingUp, TrendingDown, DollarSign, Trash2, Download } from "lucide-react";
import { Link } from "wouter";
import { apiRequest, queryClient } from "@/lib/queryClient";
import { useToast } from "@/hooks/use-toast";
import type { Backtest, BacktestTrade } from "@shared/schema";
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from "recharts";

export default function BacktestDetailPage() {
  const params = useParams<{ id: string }>();
  const backtestId = parseInt(params.id || "0");
  const [, setLocation] = useLocation();
  const { toast } = useToast();
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);

  const { data, isLoading } = useQuery<{ 
    backtest: Backtest; 
    trades: BacktestTrade[];
    model: any;
  }>({
    queryKey: [`/api/backtests/${backtestId}`],
    enabled: !!backtestId,
    refetchInterval: (query) => {
      const backtest = query.state.data?.backtest;
      return backtest?.status === "running" ? 300000 : false; // 5 minutes
    }
  });

  // Fetch progress with live data when backtest is running
  const { data: progressData } = useQuery<{
    id: number;
    status: string;
    progress: number;
    liveData: {
      currentEquity: number;
      equityPoints: Array<{ date: string; equity: number }>;
      recentTrades: Array<{
        ticker: string;
        entryDate: string;
        exitDate: string;
        pnl: number;
        pnlPct: number;
        direction: string;
      }>;
      totalTrades: number;
      activePositions: number;
    } | null;
  }>({
    queryKey: [`/api/backtests/${backtestId}/progress`],
    enabled: !!backtestId,
    refetchInterval: (query) => {
      const status = query.state.data?.status || data?.backtest?.status;
      return status === "running" ? 5000 : false;
    }
  });

  // When backtest completes, immediately refresh the main backtest query
  useEffect(() => {
    if (progressData?.status && progressData.status !== "running") {
      // Backtest completed or failed - refresh main query to show final results
      queryClient.invalidateQueries({ queryKey: [`/api/backtests/${backtestId}`] });
    }
  }, [progressData?.status, backtestId]);

  // Sort trades by entry date (ascending - earliest first) and separate executed from blocked
  // Must be called before conditional returns (Rules of Hooks)
  const { executedTrades, blockedTrades } = useMemo(() => {
    if (!data?.trades) return { executedTrades: [], blockedTrades: [] };
    
    const executed: any[] = [];
    const blocked: any[] = [];
    
    data.trades.forEach(trade => {
      if (trade.isBlocked) {
        blocked.push(trade);
      } else {
        executed.push(trade);
      }
    });
    
    // Sort both arrays by entry date
    const sortByDate = (a: any, b: any) => {
      const dateA = new Date(a.entryDate);
      const dateB = new Date(b.entryDate);
      return dateA.getTime() - dateB.getTime();
    };
    
    return {
      executedTrades: executed.sort(sortByDate),
      blockedTrades: blocked.sort(sortByDate)
    };
  }, [data?.trades]);
  
  // Keep sortedTrades for backward compatibility with existing code
  const sortedTrades = executedTrades;

  // Calculate monthly performance for tear sheet
  const monthlyPerformance = useMemo(() => {
    if (!data?.backtest || !data.backtest.equityHistory || !data.backtest.startingCapital) {
      return { years: [], data: {}, ytdData: {} };
    }

    const equityHistory = data.backtest.equityHistory as Array<{ date: string; equity: number }>;
    if (equityHistory.length === 0) {
      return { years: [], data: {}, ytdData: {} };
    }

    // Sort equity history by date
    const sortedHistory = [...equityHistory].sort((a, b) => 
      new Date(a.date).getTime() - new Date(b.date).getTime()
    );

    // Group equity points by year-month and track last value of each month
    const monthlyEquity: { [yearMonth: string]: number } = {};

    sortedHistory.forEach(point => {
      const date = new Date(point.date);
      const yearMonth = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`;
      monthlyEquity[yearMonth] = point.equity;
    });

    // Calculate monthly returns and organize by year
    const yearData: { [year: number]: { [month: number]: number } } = {};
    const years = new Set<number>();
    const sortedMonths = Object.keys(monthlyEquity).sort();

    sortedMonths.forEach((yearMonth, index) => {
      const [year, month] = yearMonth.split('-').map(Number);
      const monthEndEquity = monthlyEquity[yearMonth];
      
      // Month start equity is the previous month's end equity, or starting capital if first month
      const monthStartEquity = index > 0 
        ? monthlyEquity[sortedMonths[index - 1]]
        : data.backtest.startingCapital as number;
      
      // Monthly return = (end equity - start equity) / start equity
      const monthReturn = ((monthEndEquity - monthStartEquity) / monthStartEquity) * 100;
      
      years.add(year);
      if (!yearData[year]) yearData[year] = {};
      yearData[year][month] = monthReturn;
    });

    // Calculate YTD for each year
    const ytdData: { [year: number]: number } = {};
    Array.from(years).forEach(year => {
      const currentYearMonths = Object.keys(yearData[year] || {}).map(Number).sort((a, b) => a - b);
      
      if (currentYearMonths.length > 0) {
        const firstMonth = currentYearMonths[0];
        const lastMonth = currentYearMonths[currentYearMonths.length - 1];
        
        const lastMonthKey = `${year}-${String(lastMonth).padStart(2, '0')}`;
        const yearEndEquity = monthlyEquity[lastMonthKey];
        
        // Year start equity is either previous year's end or starting capital
        const firstMonthKey = `${year}-${String(firstMonth).padStart(2, '0')}`;
        const firstMonthIndex = sortedMonths.indexOf(firstMonthKey);
        const yearStartEquity = firstMonthIndex > 0
          ? monthlyEquity[sortedMonths[firstMonthIndex - 1]]
          : data.backtest.startingCapital as number;
        
        ytdData[year] = ((yearEndEquity - yearStartEquity) / yearStartEquity) * 100;
      }
    });

    return {
      years: Array.from(years).sort((a, b) => b - a),
      data: yearData,
      ytdData
    };
  }, [data?.backtest]);

  const handleDelete = async () => {
    try {
      await apiRequest("DELETE", `/api/backtests/${backtestId}`, undefined);
      
      toast({
        title: "Backtest Deleted",
        description: "The backtest has been successfully deleted"
      });

      // Invalidate cache and navigate back to list
      queryClient.invalidateQueries({ queryKey: ["/api/backtests"] });
      setLocation("/backtesting");
    } catch (error: any) {
      toast({
        title: "Error",
        description: error.message || "Failed to delete backtest",
        variant: "destructive"
      });
    } finally {
      setDeleteDialogOpen(false);
    }
  };

  const handleExportCSV = () => {
    if (!data?.backtest || !data?.trades) return;

    const backtest = data.backtest;
    const allTrades = data.trades;

    // Build CSV headers based on entry timing mode
    const headers = [
      backtest.multipleBatch ? "Batch" : null,
      "Ticker",
      "Direction",
      "Confidence (%)",
      "Allocation ($)",
      "Allocation (%)",
      backtest.entryTiming !== "same_day" ? "Signal Date" : null,
      backtest.entryTiming !== "same_day" ? "Signal Price" : null,
      "Entry Date",
      "Exit Date",
      "Entry Price",
      "Exit Price",
      "Shares",
      "P&L ($)",
      "Return (%)",
      "Status"
    ].filter(Boolean).join(",");

    // Build CSV rows
    const rows = allTrades.map(trade => {
      const allocationAmount = Number(trade.shares || 0) * Number(trade.entryPrice || 0);
      // Guard against missing or zero starting capital to prevent inflated percentages
      const startingCapital = Number(backtest.startingCapital);
      const allocationPct = startingCapital > 0 
        ? ((allocationAmount / startingCapital) * 100).toFixed(1)
        : "N/A";

      const row = [
        backtest.multipleBatch ? trade.batchNumber || "" : null,
        trade.ticker,
        trade.direction?.toUpperCase() || "",
        trade.confidence ? (Number(trade.confidence) * 100).toFixed(1) : "",
        allocationAmount.toFixed(2),
        allocationPct,
        backtest.entryTiming !== "same_day" ? (trade.signalDate || "") : null,
        backtest.entryTiming !== "same_day" ? (trade.signalDatePrice ? Number(trade.signalDatePrice).toFixed(2) : "") : null,
        trade.entryDate || "",
        trade.exitDate || "",
        trade.entryPrice ? Number(trade.entryPrice).toFixed(2) : "",
        trade.exitPrice ? Number(trade.exitPrice).toFixed(2) : "",
        trade.shares || "0",
        trade.pnl ? Number(trade.pnl).toFixed(2) : "0.00",
        trade.pnlPct ? Number(trade.pnlPct).toFixed(2) : "0.00",
        trade.isBlocked ? "Blocked" : "Executed"
      ].filter(val => val !== null).join(",");

      return row;
    });

    const csv = [headers, ...rows].join("\n");

    // Create download link
    const blob = new Blob([csv], { type: "text/csv" });
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `backtest_${backtestId}_trades.csv`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    window.URL.revokeObjectURL(url);

    toast({
      title: "CSV Exported",
      description: `Downloaded ${allTrades.length} trades to CSV`
    });
  };

  if (isLoading) {
    return (
      <div className="flex justify-center items-center min-h-screen">
        <Loader2 className="w-8 h-8 animate-spin text-gray-400" />
      </div>
    );
  }

  if (!data?.backtest) {
    return (
      <div className="container mx-auto px-4 py-8">
        <div className="text-center">
          <h2 className="text-2xl font-bold text-gray-900 dark:text-white mb-2">
            Backtest not found
          </h2>
          <Link href="/backtesting">
            <Button variant="outline" className="mt-4">
              <ArrowLeft className="w-4 h-4 mr-2" />
              Back to Backtests
            </Button>
          </Link>
        </div>
      </div>
    );
  }

  const { backtest, trades, model } = data;

  return (
    <div className="container mx-auto px-4 py-8">
      <div className="mb-6">
        <Link href="/backtesting">
          <Button variant="outline" size="sm" className="mb-4" data-testid="button-back">
            <ArrowLeft className="w-4 h-4 mr-2" />
            Back
          </Button>
        </Link>
        
        <div className="flex items-start justify-between">
          <div>
            <h1 className="text-3xl font-bold text-gray-900 dark:text-white" data-testid="text-backtest-name">
              {backtest.name}
            </h1>
            <p className="text-gray-600 dark:text-gray-400 mt-2">
              {model ? `${model.name} (${model.lookbackDays}-day)` : 'Model not found'} • {backtest.fromDate} to {backtest.toDate}
            </p>
          </div>
          <div className="flex items-center gap-2">
            {backtest.status === "running" && (
              <span className="px-4 py-2 bg-blue-100 dark:bg-blue-900 text-blue-700 dark:text-blue-300 rounded-full flex items-center gap-2">
                <Loader2 className="w-4 h-4 animate-spin" />
                Running...
              </span>
            )}
            {backtest.status === "failed" && (
              <span className="px-4 py-2 bg-red-100 dark:bg-red-900 text-red-700 dark:text-red-300 rounded-full">
                Failed
              </span>
            )}
            <Button
              variant="outline"
              size="icon"
              className="text-red-600 hover:bg-red-50 dark:hover:bg-red-900/20 hover:text-red-700"
              onClick={() => setDeleteDialogOpen(true)}
              data-testid="button-delete-backtest"
            >
              <Trash2 className="w-4 h-4" />
            </Button>
          </div>
        </div>
      </div>

      {backtest.status === "running" && (
        <Card className="mb-6 border-blue-200 dark:border-blue-800">
          <CardHeader>
            <div className="flex items-center justify-between">
              <div>
                <CardTitle className="flex items-center gap-2">
                  <Loader2 className="w-5 h-5 animate-spin text-blue-600 dark:text-blue-400" />
                  Backtest Running...
                </CardTitle>
                <CardDescription>Live preview updates every 5 seconds</CardDescription>
              </div>
              <div className="text-right">
                {progressData?.liveData && (
                  <div className="text-sm">
                    <div className="font-semibold text-gray-900 dark:text-white">
                      ${progressData.liveData.currentEquity.toFixed(2)}
                    </div>
                    <div className="text-gray-600 dark:text-gray-400">
                      {progressData.liveData.totalTrades} trades • {progressData.liveData.activePositions} active
                    </div>
                  </div>
                )}
              </div>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            {progressData?.liveData?.equityPoints && progressData.liveData.equityPoints.length > 0 ? (
              <div className="space-y-4">
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={progressData.liveData.equityPoints}>
                      <CartesianGrid strokeDasharray="3 3" className="stroke-gray-200 dark:stroke-gray-700" />
                      <XAxis 
                        dataKey="date" 
                        tick={{ fontSize: 12 }}
                        className="text-gray-600 dark:text-gray-400"
                      />
                      <YAxis 
                        tick={{ fontSize: 12 }}
                        className="text-gray-600 dark:text-gray-400"
                        domain={['auto', 'auto']}
                      />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: 'rgba(255, 255, 255, 0.95)',
                          border: '1px solid #e5e7eb',
                          borderRadius: '6px'
                        }}
                        formatter={(value: number) => [`$${value.toFixed(2)}`, 'Equity']}
                      />
                      <Line 
                        type="monotone" 
                        dataKey="equity" 
                        stroke="#3b82f6" 
                        strokeWidth={2}
                        dot={false}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>

                {progressData.liveData.recentTrades && progressData.liveData.recentTrades.length > 0 && (
                  <div>
                    <h4 className="font-semibold text-gray-900 dark:text-white mb-2">Recent Trades</h4>
                    <div className="max-h-48 overflow-y-auto">
                      <table className="w-full text-sm">
                        <thead className="border-b border-gray-200 dark:border-gray-700">
                          <tr className="text-left">
                            <th className="pb-2 font-semibold text-gray-900 dark:text-white">Ticker</th>
                            <th className="pb-2 font-semibold text-gray-900 dark:text-white">Entry</th>
                            <th className="pb-2 font-semibold text-gray-900 dark:text-white">Exit</th>
                            <th className="pb-2 font-semibold text-gray-900 dark:text-white">P&L</th>
                            <th className="pb-2 font-semibold text-gray-900 dark:text-white">Return</th>
                          </tr>
                        </thead>
                        <tbody>
                          {progressData.liveData.recentTrades.map((trade, idx) => (
                            <tr key={idx} className="border-b border-gray-100 dark:border-gray-800">
                              <td className="py-2 font-medium text-gray-900 dark:text-white">{trade.ticker}</td>
                              <td className="py-2 text-gray-600 dark:text-gray-400">{trade.entryDate}</td>
                              <td className="py-2 text-gray-600 dark:text-gray-400">{trade.exitDate}</td>
                              <td className={`py-2 font-semibold ${trade.pnl >= 0 ? 'text-green-600 dark:text-green-400' : 'text-red-600 dark:text-red-400'}`}>
                                {trade.pnl >= 0 ? '+' : ''}${trade.pnl.toFixed(2)}
                              </td>
                              <td className={`py-2 font-semibold ${trade.pnlPct >= 0 ? 'text-green-600 dark:text-green-400' : 'text-red-600 dark:text-red-400'}`}>
                                {trade.pnlPct >= 0 ? '+' : ''}{trade.pnlPct.toFixed(2)}%
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div className="text-center py-8 text-gray-600 dark:text-gray-400">
                <Loader2 className="w-8 h-8 animate-spin mx-auto mb-2" />
                <p>Processing initial data...</p>
              </div>
            )}

            {(progressData?.progress !== null && progressData?.progress !== undefined) && (
              <div className="space-y-2">
                <div className="flex justify-between text-sm text-gray-600 dark:text-gray-400">
                  <span>Progress</span>
                  <span className="font-semibold">{progressData.progress}%</span>
                </div>
                <Progress value={progressData.progress} className="h-2" />
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {backtest.status === "failed" && backtest.errorMessage && (
        <Card className="mb-6 border-red-200 dark:border-red-800">
          <CardHeader>
            <CardTitle className="text-red-600 dark:text-red-400">Error</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-gray-700 dark:text-gray-300">{backtest.errorMessage}</p>
          </CardContent>
        </Card>
      )}

      {/* Configuration Summary - Always visible */}
      <Card className="mb-6">
        <CardHeader>
          <CardTitle>Configuration</CardTitle>
          <CardDescription>Backtest settings and parameters</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                {/* Batch Mode */}
                <div className="flex justify-between items-center">
                  <span className="text-sm font-medium text-gray-700 dark:text-gray-300">Batch Mode</span>
                  <Badge variant={backtest.multipleBatch ? "default" : "secondary"} data-testid="badge-batch-mode">
                    {backtest.multipleBatch ? "Multi-Batch" : "Single Batch"}
                  </Badge>
                </div>

                {/* Strategy Type */}
                <div className="flex justify-between items-center">
                  <span className="text-sm font-medium text-gray-700 dark:text-gray-300">Strategy</span>
                  <Badge variant="outline" data-testid="badge-strategy">
                    {backtest.strategyType?.replace('_', ' / ').toUpperCase()}
                  </Badge>
                </div>

                {/* Earnings Filter */}
                <div className="flex justify-between items-center">
                  <span className="text-sm font-medium text-gray-700 dark:text-gray-300">Earnings Filter</span>
                  <Badge 
                    variant={backtest.filterEarningsEvents ? "default" : "secondary"} 
                    data-testid="badge-earnings-filter"
                  >
                    {backtest.filterEarningsEvents ? "Enabled" : "Disabled"}
                  </Badge>
                </div>

                {/* Allocation Mode */}
                <div className="flex justify-between items-center">
                  <span className="text-sm font-medium text-gray-700 dark:text-gray-300">Allocation Mode</span>
                  <Badge variant="outline" data-testid="badge-allocation-mode">
                    {backtest.allocationMode === "absolute" ? "Absolute" : "Relative"}
                    {backtest.allocationType && ` (${backtest.allocationType})`}
                  </Badge>
                </div>

                {/* Monthly Alignment */}
                <div className="flex justify-between items-center">
                  <span className="text-sm font-medium text-gray-700 dark:text-gray-300">Monthly Alignment</span>
                  <Badge 
                    variant={backtest.monthlyAlignment ? "default" : "secondary"} 
                    data-testid="badge-monthly-alignment"
                  >
                    {backtest.monthlyAlignment ? "Enabled" : "Disabled"}
                  </Badge>
                </div>

                {/* Prevent Overlapping Positions */}
                <div className="flex justify-between items-center">
                  <span className="text-sm font-medium text-gray-700 dark:text-gray-300">Overlapping Positions</span>
                  <Badge 
                    variant={backtest.preventOverlappingPositions ? "default" : "secondary"} 
                    data-testid="badge-prevent-overlap"
                  >
                    {backtest.preventOverlappingPositions ? "Prevented" : "Allowed"}
                  </Badge>
                </div>

                {/* Holding Period */}
                <div className="flex justify-between items-center">
                  <span className="text-sm font-medium text-gray-700 dark:text-gray-300">Holding Period</span>
                  <span className="text-sm font-semibold text-gray-900 dark:text-white" data-testid="text-holding-period">
                    {backtest.holdingPeriodDays} days
                  </span>
                </div>

                {/* Confidence Threshold */}
                <div className="flex justify-between items-center">
                  <span className="text-sm font-medium text-gray-700 dark:text-gray-300">Confidence Threshold</span>
                  <span className="text-sm font-semibold text-gray-900 dark:text-white" data-testid="text-confidence-threshold">
                    {backtest.confidenceThreshold ? (Number(backtest.confidenceThreshold) * 100).toFixed(0) : 0}%
                  </span>
                </div>

                {/* Max Allocation */}
                <div className="flex justify-between items-center">
                  <span className="text-sm font-medium text-gray-700 dark:text-gray-300">Max Allocation per Ticker</span>
                  <span className="text-sm font-semibold text-gray-900 dark:text-white" data-testid="text-max-allocation">
                    {backtest.maxAllocationPct}%
                  </span>
                </div>

                {/* Universe Size */}
                <div className="flex justify-between items-center">
                  <span className="text-sm font-medium text-gray-700 dark:text-gray-300">Universe Size</span>
                  <span className="text-sm font-semibold text-gray-900 dark:text-white" data-testid="text-universe-size">
                    {Array.isArray(backtest.tickers) ? backtest.tickers.length : 0} tickers
                  </span>
                </div>
              </div>

              {/* Custom Allocations (if applicable) */}
              {backtest.allocationMode === "absolute" && backtest.allocationType === "custom" && backtest.customAllocations && (
                <div className="mt-4 pt-4 border-t border-gray-200 dark:border-gray-700">
                  <h4 className="text-sm font-semibold text-gray-900 dark:text-white mb-2">Custom Allocations</h4>
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-2 text-xs">
                    {Object.entries(backtest.customAllocations as Record<string, number>).map(([ticker, amount]) => (
                      <div 
                        key={ticker} 
                        className="flex justify-between px-2 py-1 bg-gray-50 dark:bg-gray-800 rounded"
                        data-testid={`allocation-${ticker.toLowerCase()}`}
                      >
                        <span className="font-medium text-gray-700 dark:text-gray-300" data-testid={`ticker-${ticker.toLowerCase()}`}>
                          {ticker}
                        </span>
                        <span className="text-gray-900 dark:text-white" data-testid={`amount-${ticker.toLowerCase()}`}>
                          ${amount.toLocaleString()}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

      {backtest.status === "completed" && (
        <>
          {/* Performance Summary */}
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-6">
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Total Return</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="flex items-baseline gap-2">
                  <span className={`text-2xl font-bold ${
                    Number(backtest.totalReturn || 0) >= 0 
                      ? "text-green-600 dark:text-green-400" 
                      : "text-red-600 dark:text-red-400"
                  }`} data-testid="text-total-return">
                    {backtest.totalReturn !== null && backtest.totalReturn !== undefined ? (
                      <>
                        {Number(backtest.totalReturn) >= 0 ? "+" : ""}
                        ${Number(backtest.totalReturn).toFixed(2)}
                      </>
                    ) : (
                      <span className="text-gray-400">Calculating...</span>
                    )}
                  </span>
                  {backtest.totalReturnPct !== null && backtest.totalReturnPct !== undefined && (
                    <span className={`text-sm ${
                      Number(backtest.totalReturnPct) >= 0 
                        ? "text-green-600 dark:text-green-400" 
                        : "text-red-600 dark:text-red-400"
                    }`}>
                      ({Number(backtest.totalReturnPct) >= 0 ? "+" : ""}
                      {Number(backtest.totalReturnPct).toFixed(2)}%)
                    </span>
                  )}
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Win Rate</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold text-gray-900 dark:text-white" data-testid="text-win-rate">
                  {backtest.winRate !== null && backtest.winRate !== undefined 
                    ? `${Number(backtest.winRate).toFixed(1)}%` 
                    : <span className="text-gray-400">Calculating...</span>
                  }
                </div>
                <div className="text-sm text-gray-600 dark:text-gray-400">
                  {backtest.winningTrades !== null && backtest.losingTrades !== null
                    ? `${backtest.winningTrades} wins / ${backtest.losingTrades} losses`
                    : "Processing..."
                  }
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Total Trades</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold text-gray-900 dark:text-white" data-testid="text-total-trades">
                  {backtest.totalTrades}
                </div>
                <div className="text-sm text-gray-600 dark:text-gray-400">
                  {backtest.strategyType?.replace('_', '/')} strategy
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Starting Capital</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold text-gray-900 dark:text-white">
                  ${backtest.startingCapital?.toLocaleString()}
                </div>
                <div className="text-sm text-gray-600 dark:text-gray-400">
                  {backtest.holdingPeriodDays}-day holding period
                </div>
              </CardContent>
            </Card>
          </div>

          {/* Equity Curve */}
          {backtest.equityChartPath && (
            <Card className="mb-6">
              <CardHeader>
                <CardTitle>Equity Curve</CardTitle>
                <CardDescription>Portfolio value over time</CardDescription>
              </CardHeader>
              <CardContent>
                <img 
                  src={backtest.equityChartPath}
                  alt="Equity Curve"
                  className="w-full rounded-lg"
                  data-testid="img-equity-chart"
                />
              </CardContent>
            </Card>
          )}

          {/* Monthly Performance Tear Sheet */}
          {monthlyPerformance.years.length > 0 && (
            <Card className="mb-6">
              <CardHeader>
                <CardTitle>Monthly Performance Tear Sheet</CardTitle>
                <CardDescription>Returns by month and year (%)</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b border-gray-200 dark:border-gray-700">
                        <th className="text-left py-2 px-3 font-semibold text-gray-700 dark:text-gray-300">Year</th>
                        <th className="text-right py-2 px-3 font-semibold text-gray-700 dark:text-gray-300">Jan</th>
                        <th className="text-right py-2 px-3 font-semibold text-gray-700 dark:text-gray-300">Feb</th>
                        <th className="text-right py-2 px-3 font-semibold text-gray-700 dark:text-gray-300">Mar</th>
                        <th className="text-right py-2 px-3 font-semibold text-gray-700 dark:text-gray-300">Apr</th>
                        <th className="text-right py-2 px-3 font-semibold text-gray-700 dark:text-gray-300">May</th>
                        <th className="text-right py-2 px-3 font-semibold text-gray-700 dark:text-gray-300">Jun</th>
                        <th className="text-right py-2 px-3 font-semibold text-gray-700 dark:text-gray-300">Jul</th>
                        <th className="text-right py-2 px-3 font-semibold text-gray-700 dark:text-gray-300">Aug</th>
                        <th className="text-right py-2 px-3 font-semibold text-gray-700 dark:text-gray-300">Sep</th>
                        <th className="text-right py-2 px-3 font-semibold text-gray-700 dark:text-gray-300">Oct</th>
                        <th className="text-right py-2 px-3 font-semibold text-gray-700 dark:text-gray-300">Nov</th>
                        <th className="text-right py-2 px-3 font-semibold text-gray-700 dark:text-gray-300">Dec</th>
                        <th className="text-right py-2 px-3 font-semibold text-gray-700 dark:text-gray-300 bg-gray-50 dark:bg-gray-800">YTD</th>
                      </tr>
                    </thead>
                    <tbody>
                      {monthlyPerformance.years.map(year => {
                        const yearDataObj = monthlyPerformance.data[year] || {};
                        const ytd = monthlyPerformance.ytdData[year] || 0;
                        
                        return (
                          <tr key={year} className="border-b border-gray-100 dark:border-gray-800 hover:bg-gray-50 dark:hover:bg-gray-800/50">
                            <td className="py-2 px-3 font-semibold text-gray-900 dark:text-white">{year}</td>
                            {[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].map(month => {
                              const value = yearDataObj[month];
                              return (
                                <td 
                                  key={month} 
                                  className={`text-right py-2 px-3 font-medium ${
                                    value !== undefined
                                      ? value >= 0 
                                        ? 'text-green-600 dark:text-green-400' 
                                        : 'text-red-600 dark:text-red-400'
                                      : 'text-gray-400 dark:text-gray-600'
                                  }`}
                                  data-testid={`cell-${year}-${month}`}
                                >
                                  {value !== undefined ? `${value >= 0 ? '+' : ''}${value.toFixed(2)}%` : '-'}
                                </td>
                              );
                            })}
                            <td 
                              className={`text-right py-2 px-3 font-bold bg-gray-50 dark:bg-gray-800 ${
                                ytd >= 0 
                                  ? 'text-green-600 dark:text-green-400' 
                                  : 'text-red-600 dark:text-red-400'
                              }`}
                              data-testid={`cell-${year}-ytd`}
                            >
                              {ytd >= 0 ? '+' : ''}{ytd.toFixed(2)}%
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>
          )}

          {/* Ticker Performance */}
          {backtest.tickerStats && Object.keys(backtest.tickerStats as any).length > 0 && (
            <Card className="mb-6">
              <CardHeader>
                <CardTitle>Ticker Performance</CardTitle>
                <CardDescription>Performance breakdown by ticker symbol</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="border-b border-gray-200 dark:border-gray-700">
                      <tr className="text-left">
                        <th className="pb-2 px-3 font-semibold text-gray-900 dark:text-white">Ticker</th>
                        <th className="pb-2 px-3 font-semibold text-gray-900 dark:text-white text-right">Trades</th>
                        <th className="pb-2 px-3 font-semibold text-gray-900 dark:text-white text-right">Win Rate</th>
                        <th className="pb-2 px-3 font-semibold text-gray-900 dark:text-white text-right">Total P&L</th>
                        <th className="pb-2 px-3 font-semibold text-gray-900 dark:text-white text-right">Total P&L %</th>
                        <th className="pb-2 px-3 font-semibold text-gray-900 dark:text-white text-right">Avg P&L</th>
                        <th className="pb-2 px-3 font-semibold text-gray-900 dark:text-white text-right">Best Trade</th>
                        <th className="pb-2 px-3 font-semibold text-gray-900 dark:text-white text-right">Worst Trade</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(backtest.tickerStats as any)
                        .sort(([, a]: [string, any], [, b]: [string, any]) => {
                          return (b.totalPnL || 0) - (a.totalPnL || 0);
                        })
                        .map(([ticker, stats]: [string, any]) => (
                          <tr key={ticker} className="border-b border-gray-100 dark:border-gray-800 hover:bg-gray-50 dark:hover:bg-gray-800/50" data-testid={`row-ticker-${ticker}`}>
                            <td className="py-2 px-3 font-semibold text-gray-900 dark:text-white">{ticker}</td>
                            <td className="py-2 px-3 text-right text-gray-700 dark:text-gray-300">{stats.totalTrades || 0}</td>
                            <td className="py-2 px-3 text-right">
                              <span className={`font-medium ${
                                (stats.winRate || 0) >= 50
                                  ? 'text-green-600 dark:text-green-400'
                                  : 'text-red-600 dark:text-red-400'
                              }`}>
                                {(stats.winRate || 0).toFixed(1)}%
                              </span>
                            </td>
                            <td className="py-2 px-3 text-right">
                              <span className={`font-semibold ${
                                (stats.totalPnL || 0) >= 0
                                  ? 'text-green-600 dark:text-green-400'
                                  : 'text-red-600 dark:text-red-400'
                              }`}>
                                {(stats.totalPnL || 0) >= 0 ? '+' : ''}${(stats.totalPnL || 0).toFixed(2)}
                              </span>
                            </td>
                            <td className="py-2 px-3 text-right">
                              <span className={`font-semibold ${
                                (stats.totalPnLPct || 0) >= 0
                                  ? 'text-green-600 dark:text-green-400'
                                  : 'text-red-600 dark:text-red-400'
                              }`}>
                                {(stats.totalPnLPct || 0) >= 0 ? '+' : ''}{(stats.totalPnLPct || 0).toFixed(2)}%
                              </span>
                            </td>
                            <td className="py-2 px-3 text-right">
                              <span className={`font-medium ${
                                (stats.avgPnL || 0) >= 0
                                  ? 'text-green-600 dark:text-green-400'
                                  : 'text-red-600 dark:text-red-400'
                              }`}>
                                {(stats.avgPnL || 0) >= 0 ? '+' : ''}${(stats.avgPnL || 0).toFixed(2)}
                              </span>
                            </td>
                            <td className="py-2 px-3 text-right">
                              <span className="font-medium text-green-600 dark:text-green-400">
                                {stats.bestTrade !== null && stats.bestTrade !== undefined ? `+$${stats.bestTrade.toFixed(2)}` : '-'}
                              </span>
                            </td>
                            <td className="py-2 px-3 text-right">
                              <span className="font-medium text-red-600 dark:text-red-400">
                                {stats.worstTrade !== null && stats.worstTrade !== undefined ? `$${stats.worstTrade.toFixed(2)}` : '-'}
                              </span>
                            </td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>
          )}

          {/* Configuration Details */}
          <Card className="mb-6">
            <CardHeader>
              <CardTitle>Configuration</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-sm">
                <div>
                  <p className="text-gray-600 dark:text-gray-400">Confidence Threshold</p>
                  <p className="font-semibold text-gray-900 dark:text-white">
                    {(Number(backtest.confidenceThreshold) * 100).toFixed(0)}%
                  </p>
                </div>
                <div>
                  <p className="text-gray-600 dark:text-gray-400">Max Allocation</p>
                  <p className="font-semibold text-gray-900 dark:text-white">
                    {Number(backtest.maxAllocationPct)}%
                  </p>
                </div>
                <div>
                  <p className="text-gray-600 dark:text-gray-400">Trading Mode</p>
                  <p className="font-semibold text-gray-900 dark:text-white">
                    {backtest.multipleBatch ? "Multiple Batch" : "Single Batch"}
                  </p>
                </div>
                {backtest.multipleBatch && sortedTrades.length > 0 && (
                  <div>
                    <p className="text-gray-600 dark:text-gray-400">Batches Created</p>
                    <p className="font-semibold text-gray-900 dark:text-white">
                      {Math.max(...sortedTrades.map(t => t.batchNumber || 1))}
                    </p>
                  </div>
                )}
                <div>
                  <p className="text-gray-600 dark:text-gray-400">Sharpe Ratio</p>
                  <p className="font-semibold text-gray-900 dark:text-white">
                    {backtest.sharpeRatio ? Number(backtest.sharpeRatio).toFixed(2) : "N/A"}
                  </p>
                </div>
                <div>
                  <p className="text-gray-600 dark:text-gray-400">Max Drawdown</p>
                  <p className="font-semibold text-gray-900 dark:text-white">
                    {backtest.maxDrawdown ? Number(backtest.maxDrawdown).toFixed(2) : "N/A"}%
                  </p>
                </div>
                <div>
                  <p className="text-gray-600 dark:text-gray-400">Max AUM Deployed</p>
                  <p className="font-semibold text-gray-900 dark:text-white">
                    {backtest.aumDeployedPct ? Number(backtest.aumDeployedPct).toFixed(2) : "N/A"}%
                  </p>
                </div>
              </div>
            </CardContent>
          </Card>

          {/* Trade History */}
          <Card>
            <CardHeader>
              <div className="flex justify-between items-start">
                <div>
                  <CardTitle>Trade History</CardTitle>
                  <CardDescription>
                    {executedTrades.length} trades executed
                    {blockedTrades.length > 0 && ` • ${blockedTrades.length} trades blocked by filters`}
                    {" (sorted by entry date)"}
                  </CardDescription>
                </div>
                <Button
                  onClick={handleExportCSV}
                  variant="outline"
                  size="sm"
                  data-testid="button-export-csv"
                >
                  <Download className="w-4 h-4 mr-2" />
                  Export CSV
                </Button>
              </div>
            </CardHeader>
            <CardContent>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="border-b border-gray-200 dark:border-gray-700">
                    <tr className="text-left">
                      {backtest.multipleBatch && (
                        <th className="pb-2 font-semibold text-gray-900 dark:text-white">Batch</th>
                      )}
                      <th className="pb-2 font-semibold text-gray-900 dark:text-white">Ticker</th>
                      <th className="pb-2 font-semibold text-gray-900 dark:text-white">Direction</th>
                      <th className="pb-2 font-semibold text-gray-900 dark:text-white">Confidence</th>
                      <th className="pb-2 font-semibold text-gray-900 dark:text-white">Allocation $</th>
                      <th className="pb-2 font-semibold text-gray-900 dark:text-white">Allocation %</th>
                      {backtest.entryTiming !== "same_day" && (
                        <>
                          <th className="pb-2 font-semibold text-gray-900 dark:text-white">Signal Date</th>
                          <th className="pb-2 font-semibold text-gray-900 dark:text-white">Signal Price</th>
                        </>
                      )}
                      <th className="pb-2 font-semibold text-gray-900 dark:text-white">Entry Date</th>
                      <th className="pb-2 font-semibold text-gray-900 dark:text-white">Exit Date</th>
                      <th className="pb-2 font-semibold text-gray-900 dark:text-white">Entry Price</th>
                      <th className="pb-2 font-semibold text-gray-900 dark:text-white">Exit Price</th>
                      <th className="pb-2 font-semibold text-gray-900 dark:text-white">Shares</th>
                      <th className="pb-2 font-semibold text-gray-900 dark:text-white">P&L</th>
                      <th className="pb-2 font-semibold text-gray-900 dark:text-white">Return %</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sortedTrades.map((trade, idx) => (
                      <tr 
                        key={trade.id}
                        className="border-b border-gray-100 dark:border-gray-800"
                        data-testid={`row-trade-${idx}`}
                      >
                        {backtest.multipleBatch && (
                          <td className="py-2 text-gray-700 dark:text-gray-300">
                            <span className="px-2 py-1 bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 rounded text-xs font-medium">
                              #{trade.batchNumber}
                            </span>
                          </td>
                        )}
                        <td className="py-2 font-medium text-gray-900 dark:text-white">
                          {trade.ticker}
                        </td>
                        <td className="py-2">
                          <span className={`px-2 py-1 rounded text-xs font-semibold ${
                            trade.direction === "long" 
                              ? "bg-green-100 dark:bg-green-900 text-green-700 dark:text-green-300"
                              : "bg-red-100 dark:bg-red-900 text-red-700 dark:text-red-300"
                          }`}>
                            {trade.direction?.toUpperCase()}
                          </span>
                        </td>
                        <td className="py-2 text-gray-700 dark:text-gray-300">
                          <span className="font-medium">
                            {trade.confidence ? (Number(trade.confidence) * 100).toFixed(1) : "N/A"}%
                          </span>
                        </td>
                        <td className="py-2 text-gray-700 dark:text-gray-300">
                          {(() => {
                            const allocationAmount = Number(trade.shares || 0) * Number(trade.entryPrice || 0);
                            return <span className="font-medium">${allocationAmount.toFixed(2)}</span>;
                          })()}
                        </td>
                        <td className="py-2 text-gray-700 dark:text-gray-300">
                          {(() => {
                            const allocationAmount = Number(trade.shares || 0) * Number(trade.entryPrice || 0);
                            const allocationPct = (allocationAmount / Number(backtest.startingCapital || 1)) * 100;
                            return <span className="font-medium">{allocationPct.toFixed(1)}%</span>;
                          })()}
                        </td>
                        {backtest.entryTiming !== "same_day" && (
                          <>
                            <td className="py-2 text-gray-700 dark:text-gray-300">
                              {trade.signalDate || "N/A"}
                            </td>
                            <td className="py-2 text-gray-700 dark:text-gray-300">
                              {trade.signalDatePrice ? `$${Number(trade.signalDatePrice).toFixed(2)}` : "N/A"}
                            </td>
                          </>
                        )}
                        <td className="py-2 text-gray-700 dark:text-gray-300">
                          {trade.entryDate}
                        </td>
                        <td className="py-2 text-gray-700 dark:text-gray-300">
                          {trade.exitDate}
                        </td>
                        <td className="py-2 text-gray-700 dark:text-gray-300">
                          ${trade.entryPrice ? Number(trade.entryPrice).toFixed(2) : "N/A"}
                        </td>
                        <td className="py-2 text-gray-700 dark:text-gray-300">
                          ${trade.exitPrice ? Number(trade.exitPrice).toFixed(2) : "N/A"}
                        </td>
                        <td className="py-2 text-gray-700 dark:text-gray-300">
                          {trade.shares ? Number(trade.shares) : 0}
                        </td>
                        <td className={`py-2 font-semibold ${
                          Number(trade.pnl || 0) >= 0 
                            ? "text-green-600 dark:text-green-400" 
                            : "text-red-600 dark:text-red-400"
                        }`}>
                          {trade.pnl && Number(trade.pnl) >= 0 ? "+" : ""}${trade.pnl ? Number(trade.pnl).toFixed(2) : "0.00"}
                        </td>
                        <td className={`py-2 font-semibold ${
                          Number(trade.pnlPct || 0) >= 0 
                            ? "text-green-600 dark:text-green-400" 
                            : "text-red-600 dark:text-red-400"
                        }`}>
                          {trade.pnlPct && Number(trade.pnlPct) >= 0 ? "+" : ""}{trade.pnlPct ? Number(trade.pnlPct).toFixed(2) : "0.00"}%
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>

          {/* Blocked Trades (Earnings Filter) */}
          {blockedTrades.length > 0 && (
            <Card className="border-orange-200 dark:border-orange-800">
              <CardHeader>
                <CardTitle className="text-orange-700 dark:text-orange-400">Blocked Trades</CardTitle>
                <CardDescription>
                  {blockedTrades.length} trades blocked by earnings filter (not executed)
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="border-b border-gray-200 dark:border-gray-700">
                      <tr className="text-left">
                        <th className="pb-2 font-semibold text-gray-900 dark:text-white">Ticker</th>
                        <th className="pb-2 font-semibold text-gray-900 dark:text-white">Direction</th>
                        <th className="pb-2 font-semibold text-gray-900 dark:text-white">Confidence</th>
                        {backtest.entryTiming !== "same_day" && (
                          <>
                            <th className="pb-2 font-semibold text-gray-900 dark:text-white">Signal Date</th>
                            <th className="pb-2 font-semibold text-gray-900 dark:text-white">Signal Price</th>
                          </>
                        )}
                        <th className="pb-2 font-semibold text-gray-900 dark:text-white">Entry Date</th>
                        <th className="pb-2 font-semibold text-gray-900 dark:text-white">Exit Date</th>
                        <th className="pb-2 font-semibold text-gray-900 dark:text-white">Entry Price</th>
                        <th className="pb-2 font-semibold text-gray-900 dark:text-white">Reason Blocked</th>
                      </tr>
                    </thead>
                    <tbody>
                      {blockedTrades.map((trade, idx) => (
                        <tr 
                          key={trade.id}
                          className="border-b border-gray-100 dark:border-gray-800"
                          data-testid={`row-blocked-trade-${idx}`}
                        >
                          <td className="py-2 font-medium text-gray-900 dark:text-white">
                            {trade.ticker}
                          </td>
                          <td className="py-2">
                            <span className={`px-2 py-1 rounded text-xs font-semibold ${
                              trade.direction === "long" 
                                ? "bg-green-100 dark:bg-green-900 text-green-700 dark:text-green-300"
                                : "bg-red-100 dark:bg-red-900 text-red-700 dark:text-red-300"
                            }`}>
                              {trade.direction?.toUpperCase()}
                            </span>
                          </td>
                          <td className="py-2 text-gray-700 dark:text-gray-300">
                            <span className="font-medium">
                              {trade.confidence ? (Number(trade.confidence) * 100).toFixed(1) : "N/A"}%
                            </span>
                          </td>
                          {backtest.entryTiming !== "same_day" && (
                            <>
                              <td className="py-2 text-gray-700 dark:text-gray-300">
                                {trade.signalDate || "N/A"}
                              </td>
                              <td className="py-2 text-gray-700 dark:text-gray-300">
                                {trade.signalDatePrice ? `$${Number(trade.signalDatePrice).toFixed(2)}` : "N/A"}
                              </td>
                            </>
                          )}
                          <td className="py-2 text-gray-700 dark:text-gray-300">
                            {trade.entryDate}
                          </td>
                          <td className="py-2 text-gray-700 dark:text-gray-300">
                            {trade.exitDate}
                          </td>
                          <td className="py-2 text-gray-700 dark:text-gray-300">
                            ${trade.entryPrice ? Number(trade.entryPrice).toFixed(2) : "N/A"}
                          </td>
                          <td className="py-2 text-orange-700 dark:text-orange-400 font-medium">
                            {trade.blockReason || "Filtered by strategy rules"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>
          )}
        </>
      )}

      {backtest.status === "running" && (
        <Card>
          <CardContent className="py-12 text-center">
            <Loader2 className="w-12 h-12 mx-auto text-blue-500 animate-spin mb-4" />
            <h3 className="text-lg font-semibold text-gray-900 dark:text-white mb-2">
              Backtest is running...
            </h3>
            <p className="text-gray-600 dark:text-gray-400">
              This may take a few minutes depending on the date range and number of tickers.
              You can leave this page and come back later.
            </p>
          </CardContent>
        </Card>
      )}

      <AlertDialog open={deleteDialogOpen} onOpenChange={setDeleteDialogOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete Backtest?</AlertDialogTitle>
            <AlertDialogDescription>
              This action cannot be undone. This will permanently delete the backtest
              and all associated trade history.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel data-testid="button-cancel-delete">Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={handleDelete}
              className="bg-red-600 hover:bg-red-700"
              data-testid="button-confirm-delete"
            >
              Delete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
