import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Input } from "@/components/ui/input";
import { Database, RefreshCw, CheckCircle, XCircle, Clock, Loader2, Play, TrendingUp, TrendingDown, ArrowUpDown, LineChart as LineChartIcon, HardDrive, Trash2 } from "lucide-react";
import { Switch } from "@/components/ui/switch";
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from "recharts";
import { apiRequest } from "@/lib/queryClient";
import { useToast } from "@/hooks/use-toast";
import type { AdminJob, Portfolio, Model, PredictionDayStats } from "@shared/schema";

type BatchResult = {
  ticker: string;
  success: boolean;
  prediction: string;
  confidence: number;
  up_probability: number;
  down_probability: number;
  cached: boolean;
};

type SortField = "ticker" | "prediction" | "confidence" | "up_probability" | "down_probability";
type SortDirection = "asc" | "desc";

type CorrelationMetrics = {
  spy: { correlation: number; rSquared: number; avgDailyReturn: number };
  ndx: { correlation: number; rSquared: number; avgDailyReturn: number };
  upRatioStats: { mean: number; min: number; max: number };
};

type CorrelationData = {
  date: string;
  spyReturn: number;
  ndxReturn: number;
  upCount: number;
  totalCount: number;
};

export default function AdminPage() {
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [activeJobId, setActiveJobId] = useState<number | null>(null);
  const [chartRegenFilter, setChartRegenFilter] = useState<"all" | "latest" | "missing">("all");
  
  // Batch API testing state
  const [selectedPortfolioId, setSelectedPortfolioId] = useState<string>("");
  const [selectedModelId, setSelectedModelId] = useState<string>("");
  const [batchDate, setBatchDate] = useState<string>("");
  const [batchResults, setBatchResults] = useState<BatchResult[] | null>(null);
  const [sortField, setSortField] = useState<SortField>("ticker");
  const [sortDirection, setSortDirection] = useState<SortDirection>("asc");
  const [correlationMetrics, setCorrelationMetrics] = useState<CorrelationMetrics | null>(null);
  const [correlationTimeSeries, setCorrelationTimeSeries] = useState<CorrelationData[] | null>(null);
  const [selectedIndex, setSelectedIndex] = useState<"spy" | "ndx">("spy");
  const [analysisMode, setAnalysisMode] = useState<"single" | "historical">("single");
  const [correlationProgress, setCorrelationProgress] = useState<{ step: string; percentage: number } | null>(null);
  const [correlationJobId, setCorrelationJobId] = useState<number | null>(null);
  const [correlationFromDate, setCorrelationFromDate] = useState<string>("");
  const [correlationToDate, setCorrelationToDate] = useState<string>("");

  // Fetch all jobs
  const { data: jobs, isLoading } = useQuery<AdminJob[]>({
    queryKey: ["/api/admin/jobs"],
    refetchInterval: activeJobId ? 2000 : false, // Poll every 2s if there's an active job
  });

  // Fetch specific job status
  const { data: activeJob } = useQuery<AdminJob>({
    queryKey: [`/api/admin/jobs/${activeJobId}`],
    enabled: !!activeJobId,
    refetchInterval: activeJobId ? 2000 : false,
  });
  
  // Fetch correlation job status
  const { data: correlationJob } = useQuery<AdminJob>({
    queryKey: [`/api/admin/jobs/${correlationJobId}`],
    enabled: !!correlationJobId,
    refetchInterval: correlationJobId ? 2000 : false,
  });
  
  // Fetch correlation stats when job completes
  const { data: correlationStats } = useQuery<PredictionDayStats[]>({
    queryKey: [`/api/admin/correlation-series/${correlationJobId}/stats`],
    enabled: !!correlationJobId && correlationJob?.status === 'completed',
  });

  // Fetch portfolios
  const { data: portfolios } = useQuery<Portfolio[]>({
    queryKey: ["/api/portfolios"],
  });

  // Fetch models
  const { data: models } = useQuery<{ models: Model[] }>({
    queryKey: ["/api/models"],
  });

  // Trigger backfill mutation
  const backfillMutation = useMutation({
    mutationFn: async () => {
      return await apiRequest("POST", "/api/admin/backtests/backfill-ticker-stats");
    },
    onSuccess: (data) => {
      setActiveJobId(data.jobId);
      toast({
        title: "Backfill Started",
        description: "Ticker statistics backfill job has been started.",
      });
      queryClient.invalidateQueries({ queryKey: ["/api/admin/jobs"] });
    },
    onError: (error) => {
      toast({
        title: "Error",
        description: error instanceof Error ? error.message : "Failed to start backfill job",
        variant: "destructive",
      });
    },
  });

  // Trigger equity history reconstruction mutation
  const reconstructEquityMutation = useMutation({
    mutationFn: async () => {
      return await apiRequest("POST", "/api/admin/backtests/reconstruct-equity-history");
    },
    onSuccess: (data) => {
      setActiveJobId(data.jobId);
      toast({
        title: "Equity History Reconstruction Started",
        description: "Reconstructing equity history from trades.",
      });
      queryClient.invalidateQueries({ queryKey: ["/api/admin/jobs"] });
    },
    onError: (error) => {
      toast({
        title: "Error",
        description: error instanceof Error ? error.message : "Failed to start equity history reconstruction",
        variant: "destructive",
      });
    },
  });

  // Trigger chart regeneration mutation
  const regenerateChartsMutation = useMutation({
    mutationFn: async () => {
      return await apiRequest("POST", "/api/admin/backtests/regenerate-charts", { filter: chartRegenFilter });
    },
    onSuccess: (data) => {
      setActiveJobId(data.jobId);
      const filterDescription = chartRegenFilter === "latest" 
        ? "latest backtest" 
        : chartRegenFilter === "missing" 
          ? "backtests with missing charts" 
          : "all charts";
      toast({
        title: "Chart Regeneration Started",
        description: `Regenerating ${filterDescription}...`,
      });
      queryClient.invalidateQueries({ queryKey: ["/api/admin/jobs"] });
    },
    onError: (error) => {
      toast({
        title: "Error",
        description: error instanceof Error ? error.message : "Failed to start chart regeneration job",
        variant: "destructive",
      });
    },
  });

  // Sync models from object storage mutation
  const [syncResult, setSyncResult] = useState<{
    message: string;
    totalInStorage: number;
    totalInDatabase: number;
    newlyRegistered: string[];
    alreadyRegistered: string[];
  } | null>(null);
  
  const syncModelsMutation = useMutation({
    mutationFn: async () => {
      return await apiRequest("POST", "/api/admin/sync-models-from-storage");
    },
    onSuccess: (data) => {
      setSyncResult(data);
      toast({
        title: "Models Synced",
        description: data.message,
      });
      queryClient.invalidateQueries({ queryKey: ["/api/models"] });
    },
    onError: (error) => {
      toast({
        title: "Error",
        description: error instanceof Error ? error.message : "Failed to sync models",
        variant: "destructive",
      });
    },
  });

  type DiskUsageData = {
    autoCleanup: boolean;
    directories: Array<{ path: string; files: number; bytes: number; display: string }>;
    totalFiles: number;
    totalBytes: number;
    totalDisplay: string;
  };

  const { data: diskUsage, refetch: refetchDiskUsage } = useQuery<DiskUsageData>({
    queryKey: ["/api/admin/disk-usage"],
    refetchInterval: 60000,
  });

  const cleanupMutation = useMutation({
    mutationFn: async () => {
      return await apiRequest("POST", "/api/admin/disk-cleanup");
    },
    onSuccess: (data: any) => {
      refetchDiskUsage();
      toast({
        title: "Cleanup Complete",
        description: `Removed ${data.cleaned.totalRemoved} files`,
      });
    },
    onError: (error) => {
      toast({
        title: "Error",
        description: error instanceof Error ? error.message : "Cleanup failed",
        variant: "destructive",
      });
    },
  });

  const toggleAutoCleanupMutation = useMutation({
    mutationFn: async (enabled: boolean) => {
      return await apiRequest("POST", "/api/admin/disk-cleanup/toggle", { enabled });
    },
    onSuccess: () => {
      refetchDiskUsage();
    },
    onError: (error) => {
      toast({
        title: "Error",
        description: error instanceof Error ? error.message : "Failed to toggle auto cleanup",
        variant: "destructive",
      });
    },
  });

  // Correlation analysis mutation (for single date mode)
  const correlationMutation = useMutation({
    mutationFn: async (data: { tickers: string[]; predictions: BatchResult[]; modelId: number; asOfDate: string; analysisMode?: "single" | "historical" }) => {
      return await apiRequest("POST", "/api/analyze/batch-correlation", {
        tickers: data.tickers,
        predictions: data.predictions,
        modelId: data.modelId,
        asOfDate: data.asOfDate,
        analysisMode: data.analysisMode || "single"
      });
    },
    onSuccess: (data) => {
      setCorrelationMetrics(data.metrics);
      setCorrelationTimeSeries(data.timeSeries || []);
      setCorrelationProgress(null);
      toast({
        title: "Correlation Analysis Complete",
        description: `${analysisMode === "single" ? "Single date" : "60-day historical"} analysis completed`,
      });
    },
    onError: (error) => {
      console.error("Correlation analysis error:", error);
      toast({
        title: "Correlation Analysis Failed",
        description: error instanceof Error ? error.message : "Failed to analyze correlation",
        variant: "destructive",
      });
    },
  });
  
  // Correlation series job mutation (for historical mode)
  const correlationSeriesMutation = useMutation({
    mutationFn: async () => {
      if (!selectedModelId || !selectedPortfolioId) {
        throw new Error("Please select a model and portfolio");
      }
      
      const today = new Date().toISOString().split('T')[0];
      const sixtyDaysAgo = new Date(Date.now() - 60 * 24 * 60 * 60 * 1000).toISOString().split('T')[0];
      
      const fromDate = correlationFromDate || sixtyDaysAgo;
      const toDate = correlationToDate || today;
      
      return await apiRequest("POST", "/api/admin/correlation-series", {
        modelId: parseInt(selectedModelId),
        portfolioId: parseInt(selectedPortfolioId),
        fromDate,
        toDate
      });
    },
    onSuccess: (data) => {
      setCorrelationJobId(data.jobId);
      toast({
        title: "Correlation Series Started",
        description: "Analyzing predictions across date range. This may take a few minutes...",
      });
      queryClient.invalidateQueries({ queryKey: ["/api/admin/jobs"] });
    },
    onError: (error) => {
      console.error("Correlation series error:", error);
      toast({
        title: "Correlation Series Failed",
        description: error instanceof Error ? error.message : "Failed to start correlation series",
        variant: "destructive",
      });
    },
  });

  // Batch prediction mutation
  const batchPredictionMutation = useMutation({
    mutationFn: async () => {
      const portfolio = portfolios?.find(p => p.id === parseInt(selectedPortfolioId));
      if (!portfolio) throw new Error("Portfolio not found");
      
      const model = models?.models.find(m => m.id === parseInt(selectedModelId));
      if (!model) throw new Error("Model not found");

      return await apiRequest("POST", "/api/predict/batch", {
        tickers: portfolio.tickers,
        asOfDate: batchDate || undefined,
        lookbackDays: String(model.lookbackDays),
        modelId: model.id,
        bypassCache: false
      });
    },
    onSuccess: (data) => {
      const portfolio = portfolios?.find(p => p.id === parseInt(selectedPortfolioId));
      const model = models?.models.find(m => m.id === parseInt(selectedModelId));
      
      setBatchResults(data.results || []);
      toast({
        title: "Batch Prediction Complete",
        description: `Processed ${data.total_tickers} tickers: ${data.successful} successful, ${data.failed} failed`,
      });
      // Auto-trigger correlation analysis
      if (data.results && data.results.length > 0 && portfolio && model) {
        correlationMutation.mutate({
          tickers: portfolio.tickers,
          predictions: data.results,
          modelId: model.id,
          asOfDate: batchDate || new Date().toISOString().split('T')[0],
          analysisMode
        });
      }
    },
    onError: (error) => {
      toast({
        title: "Error",
        description: error instanceof Error ? error.message : "Batch prediction failed",
        variant: "destructive",
      });
    },
  });

  // Process correlation stats when job completes
  const processedCorrelationData = correlationStats && correlationStats.length > 0 ? (() => {
    const timeSeries: CorrelationData[] = correlationStats
      .filter((stat: PredictionDayStats) => stat.totalCount > 0)
      .map((stat: PredictionDayStats) => ({
        date: stat.date,
        spyReturn: stat.spyReturn !== null ? parseFloat(String(stat.spyReturn)) : 0,
        ndxReturn: stat.ndxReturn !== null ? parseFloat(String(stat.ndxReturn)) : 0,
        upCount: stat.upCount,
        totalCount: stat.totalCount
      }));
    
    if (timeSeries.length < 2) return null;
    
    const upRatios = timeSeries.map(d => d.totalCount > 0 ? d.upCount / d.totalCount : 0);
    
    const timeSeriesWithMarket = correlationStats
      .filter((stat: PredictionDayStats) => stat.spyReturn !== null && stat.ndxReturn !== null && stat.totalCount > 0);
    
    const hasMarketData = timeSeriesWithMarket.length >= 2;
    
    const calculateCorrelation = (x: number[], y: number[]) => {
      const n = x.length;
      if (n < 2) return 0;
      const sumX = x.reduce((a, b) => a + b, 0);
      const sumY = y.reduce((a, b) => a + b, 0);
      const sumXY = x.reduce((acc, xi, i) => acc + xi * y[i], 0);
      const sumX2 = x.reduce((acc, xi) => acc + xi * xi, 0);
      const sumY2 = y.reduce((acc, yi) => acc + yi * yi, 0);
      
      const numerator = n * sumXY - sumX * sumY;
      const denominator = Math.sqrt((n * sumX2 - sumX * sumX) * (n * sumY2 - sumY * sumY));
      
      return denominator === 0 ? 0 : numerator / denominator;
    };
    
    let spyCorr = 0, ndxCorr = 0, avgSpyReturn = 0, avgNdxReturn = 0;
    if (hasMarketData) {
      const marketUpRatios = timeSeriesWithMarket.map((d: PredictionDayStats) => d.totalCount > 0 ? d.upCount / d.totalCount : 0);
      const spyReturns = timeSeriesWithMarket.map((d: PredictionDayStats) => parseFloat(String(d.spyReturn)));
      const ndxReturns = timeSeriesWithMarket.map((d: PredictionDayStats) => parseFloat(String(d.ndxReturn)));
      
      spyCorr = calculateCorrelation(marketUpRatios, spyReturns);
      ndxCorr = calculateCorrelation(marketUpRatios, ndxReturns);
      avgSpyReturn = spyReturns.reduce((a: number, b: number) => a + b, 0) / spyReturns.length;
      avgNdxReturn = ndxReturns.reduce((a: number, b: number) => a + b, 0) / ndxReturns.length;
    }
    
    const metrics: CorrelationMetrics = {
      spy: {
        correlation: spyCorr,
        rSquared: spyCorr * spyCorr,
        avgDailyReturn: avgSpyReturn
      },
      ndx: {
        correlation: ndxCorr,
        rSquared: ndxCorr * ndxCorr,
        avgDailyReturn: avgNdxReturn
      },
      upRatioStats: {
        mean: upRatios.reduce((a, b) => a + b, 0) / upRatios.length,
        min: Math.min(...upRatios),
        max: Math.max(...upRatios)
      }
    };
    
    return { timeSeries, metrics };
  })() : null;
  
  // Compute which data source to use for correlation display (processed job data takes priority)
  const activeCorrelationMetrics = processedCorrelationData?.metrics || correlationMetrics;
  const activeCorrelationTimeSeries = processedCorrelationData?.timeSeries || correlationTimeSeries;

  // Sort results
  const sortedResults = batchResults ? [...batchResults].sort((a, b) => {
    let aVal: string | number = a[sortField];
    let bVal: string | number = b[sortField];
    
    if (sortField === "prediction") {
      aVal = a.prediction?.toLowerCase() === "up" ? 1 : 0;
      bVal = b.prediction?.toLowerCase() === "up" ? 1 : 0;
    }
    
    if (aVal < bVal) return sortDirection === "asc" ? -1 : 1;
    if (aVal > bVal) return sortDirection === "asc" ? 1 : -1;
    return 0;
  }) : [];

  const toggleSort = (field: SortField) => {
    if (sortField === field) {
      setSortDirection(sortDirection === "asc" ? "desc" : "asc");
    } else {
      setSortField(field);
      setSortDirection("asc");
    }
  };

  // Calculate summary stats
  const upCount = batchResults?.filter(r => r.prediction?.toLowerCase() === "up").length || 0;
  const downCount = batchResults?.filter(r => r.prediction?.toLowerCase() === "down").length || 0;

  const getStatusIcon = (status: string) => {
    switch (status) {
      case "completed":
        return <CheckCircle className="w-5 h-5 text-green-600 dark:text-green-400" />;
      case "failed":
        return <XCircle className="w-5 h-5 text-red-600 dark:text-red-400" />;
      case "running":
        return <Loader2 className="w-5 h-5 text-blue-600 dark:text-blue-400 animate-spin" />;
      default:
        return <Clock className="w-5 h-5 text-gray-600 dark:text-gray-400" />;
    }
  };

  const getStatusBadge = (status: string) => {
    const colors = {
      completed: "bg-green-100 text-green-800 dark:bg-green-900 dark:text-green-200",
      failed: "bg-red-100 text-red-800 dark:bg-red-900 dark:text-red-200",
      running: "bg-blue-100 text-blue-800 dark:bg-blue-900 dark:text-blue-200",
      pending: "bg-gray-100 text-gray-800 dark:bg-gray-900 dark:text-gray-200",
    };

    return (
      <span className={`px-2 py-1 rounded-full text-xs font-semibold ${colors[status as keyof typeof colors] || colors.pending}`}>
        {status.toUpperCase()}
      </span>
    );
  };

  return (
    <div className="container mx-auto p-6">
      <div className="mb-6">
        <h1 className="text-3xl font-bold text-gray-900 dark:text-white mb-2">
          Admin Panel
        </h1>
        <p className="text-gray-600 dark:text-gray-400">
          Manage system maintenance and database operations
        </p>
      </div>

      {/* Sync Models from Object Storage Section */}
      <Card className="mb-6">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <RefreshCw className="w-5 h-5" />
            Sync Models from Object Storage
          </CardTitle>
          <CardDescription>
            Register models from object storage that are not yet in the database (useful after deploying to production)
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="space-y-4">
            <div className="flex items-center gap-4">
              <Button
                onClick={() => syncModelsMutation.mutate()}
                disabled={syncModelsMutation.isPending}
                data-testid="button-sync-models"
              >
                {syncModelsMutation.isPending ? (
                  <>
                    <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                    Syncing...
                  </>
                ) : (
                  <>
                    <RefreshCw className="w-4 h-4 mr-2" />
                    Sync Models
                  </>
                )}
              </Button>
            </div>

            {syncResult && (
              <div className="p-4 bg-green-50 dark:bg-green-900/20 border border-green-200 dark:border-green-800 rounded-lg">
                <p className="text-sm font-medium text-green-900 dark:text-green-100">
                  {syncResult.message}
                </p>
                <div className="text-xs text-green-700 dark:text-green-300 mt-2 space-y-1">
                  <p>Total in storage: {syncResult.totalInStorage}</p>
                  <p>Total in database: {syncResult.totalInDatabase + syncResult.newlyRegistered.length}</p>
                  {syncResult.newlyRegistered.length > 0 && (
                    <div className="mt-2">
                      <p className="font-medium">Newly registered:</p>
                      <ul className="list-disc list-inside ml-2">
                        {syncResult.newlyRegistered.map((name, i) => (
                          <li key={i}>{name}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Disk Cleanup Section */}
      <Card className="mb-6">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <HardDrive className="w-5 h-5" />
            Disk Cleanup
          </CardTitle>
          <CardDescription>
            Manage temporary chart files and cached data to prevent disk from filling up
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-4">
                <Button
                  onClick={() => cleanupMutation.mutate()}
                  disabled={cleanupMutation.isPending}
                  variant="outline"
                >
                  {cleanupMutation.isPending ? (
                    <>
                      <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                      Cleaning...
                    </>
                  ) : (
                    <>
                      <Trash2 className="w-4 h-4 mr-2" />
                      Run Cleanup Now
                    </>
                  )}
                </Button>
                <Button
                  onClick={() => refetchDiskUsage()}
                  variant="ghost"
                  size="sm"
                >
                  <RefreshCw className="w-4 h-4" />
                </Button>
              </div>
              <div className="flex items-center gap-3">
                <Label htmlFor="auto-cleanup" className="text-sm text-gray-600 dark:text-gray-400">
                  Auto Cleanup
                </Label>
                <Switch
                  id="auto-cleanup"
                  checked={diskUsage?.autoCleanup ?? true}
                  onCheckedChange={(checked) => toggleAutoCleanupMutation.mutate(checked)}
                />
              </div>
            </div>

            {diskUsage && (
              <div className="rounded-lg border border-gray-200 dark:border-gray-700 p-4">
                <div className="flex items-center justify-between mb-3">
                  <span className="text-sm font-medium text-gray-900 dark:text-white">
                    Temp Files: {diskUsage.totalFiles} files ({diskUsage.totalDisplay})
                  </span>
                  <span className={`text-xs px-2 py-1 rounded-full ${diskUsage.autoCleanup ? 'bg-green-100 text-green-800 dark:bg-green-900 dark:text-green-200' : 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900 dark:text-yellow-200'}`}>
                    {diskUsage.autoCleanup ? 'Auto (every 30 min)' : 'Manual'}
                  </span>
                </div>
                <div className="space-y-1">
                  {diskUsage.directories.filter(d => d.files > 0).map((dir) => (
                    <div key={dir.path} className="flex items-center justify-between text-xs text-gray-500 dark:text-gray-400">
                      <span className="font-mono">{dir.path}</span>
                      <span>{dir.files} files ({dir.display})</span>
                    </div>
                  ))}
                  {diskUsage.totalFiles === 0 && (
                    <p className="text-xs text-gray-400 dark:text-gray-500">No temporary files found</p>
                  )}
                </div>
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Backfill Ticker Stats Section */}
      <Card className="mb-6">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Database className="w-5 h-5" />
            Ticker Statistics Backfill
          </CardTitle>
          <CardDescription>
            Recalculate ticker performance statistics for existing backtests
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="space-y-4">
            <div className="flex items-center gap-4">
              <Button
                onClick={() => backfillMutation.mutate()}
                disabled={backfillMutation.isPending || (activeJob?.status === "running")}
                data-testid="button-backfill-ticker-stats"
              >
                {backfillMutation.isPending ? (
                  <>
                    <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                    Starting...
                  </>
                ) : (
                  <>
                    <RefreshCw className="w-4 h-4 mr-2" />
                    Run Backfill
                  </>
                )}
              </Button>

              {activeJob && activeJob.status === "running" && (
                <div className="flex items-center gap-3">
                  <Loader2 className="w-4 h-4 animate-spin text-blue-600 dark:text-blue-400" />
                  <div>
                    <p className="text-sm font-medium text-gray-900 dark:text-white">
                      Processing... {activeJob.progress}%
                    </p>
                    {activeJob.totalItems && (
                      <p className="text-xs text-gray-600 dark:text-gray-400">
                        {Math.round((activeJob.progress || 0) * (activeJob.totalItems || 0) / 100)} / {activeJob.totalItems} backtests
                      </p>
                    )}
                  </div>
                </div>
              )}
            </div>

            {activeJob && activeJob.status === "completed" && activeJob.result && (
              <div className="p-4 bg-green-50 dark:bg-green-900/20 border border-green-200 dark:border-green-800 rounded-lg">
                <p className="text-sm font-medium text-green-900 dark:text-green-100">
                  ✓ {(activeJob.result as any)?.message || "Backfill completed successfully"}
                </p>
                {(activeJob.result as any)?.updatedCount !== undefined && (
                  <p className="text-xs text-green-700 dark:text-green-300 mt-1">
                    Updated {(activeJob.result as any).updatedCount} backtests
                  </p>
                )}
              </div>
            )}

            {activeJob && activeJob.status === "failed" && (
              <div className="p-4 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg">
                <p className="text-sm font-medium text-red-900 dark:text-red-100">
                  ✗ Backfill failed
                </p>
                {activeJob.errorMessage && (
                  <p className="text-xs text-red-700 dark:text-red-300 mt-1">
                    {activeJob.errorMessage}
                  </p>
                )}
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Equity History Reconstruction Section */}
      <Card className="mb-6">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Database className="w-5 h-5" />
            Equity History Reconstruction
          </CardTitle>
          <CardDescription>
            Reconstruct equity history from trades for backtests created before equity tracking was added
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="space-y-4">
            <div className="flex items-center gap-4">
              <Button
                onClick={() => reconstructEquityMutation.mutate()}
                disabled={reconstructEquityMutation.isPending || (activeJob?.status === "running")}
                data-testid="button-reconstruct-equity-history"
              >
                {reconstructEquityMutation.isPending ? (
                  <>
                    <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                    Starting...
                  </>
                ) : (
                  <>
                    <Database className="w-4 h-4 mr-2" />
                    Reconstruct History
                  </>
                )}
              </Button>

              {activeJob && activeJob.status === "running" && activeJob.jobType === "reconstruct_equity_history" && (
                <div className="flex items-center gap-3">
                  <Loader2 className="w-4 h-4 animate-spin text-blue-600 dark:text-blue-400" />
                  <div>
                    <p className="text-sm font-medium text-gray-900 dark:text-white">
                      Processing... {activeJob.progress}%
                    </p>
                    {activeJob.totalItems && (
                      <p className="text-xs text-gray-600 dark:text-gray-400">
                        {Math.round((activeJob.progress || 0) * (activeJob.totalItems || 0) / 100)} / {activeJob.totalItems} backtests
                      </p>
                    )}
                  </div>
                </div>
              )}
            </div>

            {activeJob && activeJob.status === "completed" && activeJob.jobType === "reconstruct_equity_history" && activeJob.result && (
              <div className="p-4 bg-green-50 dark:bg-green-900/20 border border-green-200 dark:border-green-800 rounded-lg">
                <p className="text-sm font-medium text-green-900 dark:text-green-100">
                  ✓ {(activeJob.result as any)?.message || "Equity history reconstruction completed successfully"}
                </p>
                {(activeJob.result as any)?.updatedCount !== undefined && (
                  <p className="text-xs text-green-700 dark:text-green-300 mt-1">
                    Reconstructed {(activeJob.result as any).updatedCount} backtests
                  </p>
                )}
              </div>
            )}

            {activeJob && activeJob.status === "failed" && activeJob.jobType === "reconstruct_equity_history" && (
              <div className="p-4 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg">
                <p className="text-sm font-medium text-red-900 dark:text-red-100">
                  ✗ Equity history reconstruction failed
                </p>
                {activeJob.errorMessage && (
                  <p className="text-xs text-red-700 dark:text-red-300 mt-1">
                    {activeJob.errorMessage}
                  </p>
                )}
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Chart Regeneration Section */}
      <Card className="mb-6">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <RefreshCw className="w-5 h-5" />
            Equity Chart Regeneration
          </CardTitle>
          <CardDescription>
            Regenerate equity curve charts from stored equity history data
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="space-y-4">
            {/* Filter selection */}
            <div className="space-y-2">
              <Label className="text-sm font-medium text-gray-900 dark:text-white">Regeneration Scope</Label>
              <RadioGroup value={chartRegenFilter} onValueChange={(value) => setChartRegenFilter(value as "all" | "latest" | "missing")}>
                <div className="flex items-center space-x-2">
                  <RadioGroupItem value="all" id="filter-all" data-testid="radio-chart-filter-all" />
                  <Label htmlFor="filter-all" className="text-sm font-normal cursor-pointer">All backtests with equity history</Label>
                </div>
                <div className="flex items-center space-x-2">
                  <RadioGroupItem value="latest" id="filter-latest" data-testid="radio-chart-filter-latest" />
                  <Label htmlFor="filter-latest" className="text-sm font-normal cursor-pointer">Latest backtest only</Label>
                </div>
                <div className="flex items-center space-x-2">
                  <RadioGroupItem value="missing" id="filter-missing" data-testid="radio-chart-filter-missing" />
                  <Label htmlFor="filter-missing" className="text-sm font-normal cursor-pointer">Backtests with missing charts</Label>
                </div>
              </RadioGroup>
            </div>

            <div className="flex items-center gap-4">
              <Button
                onClick={() => regenerateChartsMutation.mutate()}
                disabled={regenerateChartsMutation.isPending || (activeJob?.status === "running")}
                data-testid="button-regenerate-charts"
              >
                {regenerateChartsMutation.isPending ? (
                  <>
                    <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                    Starting...
                  </>
                ) : (
                  <>
                    <RefreshCw className="w-4 h-4 mr-2" />
                    Regenerate Charts
                  </>
                )}
              </Button>

              {activeJob && activeJob.status === "running" && activeJob.jobType === "regenerate_equity_charts" && (
                <div className="flex items-center gap-3">
                  <Loader2 className="w-4 h-4 animate-spin text-blue-600 dark:text-blue-400" />
                  <div>
                    <p className="text-sm font-medium text-gray-900 dark:text-white">
                      Processing... {activeJob.progress}%
                    </p>
                    {activeJob.totalItems && (
                      <p className="text-xs text-gray-600 dark:text-gray-400">
                        {Math.round((activeJob.progress || 0) * (activeJob.totalItems || 0) / 100)} / {activeJob.totalItems} charts
                      </p>
                    )}
                  </div>
                </div>
              )}
            </div>

            {activeJob && activeJob.status === "completed" && activeJob.jobType === "regenerate_equity_charts" && activeJob.result && (
              <div className="p-4 bg-green-50 dark:bg-green-900/20 border border-green-200 dark:border-green-800 rounded-lg">
                <p className="text-sm font-medium text-green-900 dark:text-green-100">
                  ✓ {(activeJob.result as any)?.message || "Chart regeneration completed successfully"}
                </p>
                {(activeJob.result as any)?.updatedCount !== undefined && (
                  <p className="text-xs text-green-700 dark:text-green-300 mt-1">
                    Regenerated {(activeJob.result as any).updatedCount} charts
                  </p>
                )}
              </div>
            )}

            {activeJob && activeJob.status === "failed" && activeJob.jobType === "regenerate_equity_charts" && (
              <div className="p-4 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg">
                <p className="text-sm font-medium text-red-900 dark:text-red-100">
                  ✗ Chart regeneration failed
                </p>
                {activeJob.errorMessage && (
                  <p className="text-xs text-red-700 dark:text-red-300 mt-1">
                    {activeJob.errorMessage}
                  </p>
                )}
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Batch API Testing Section */}
      <Card className="mb-6">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Play className="w-5 h-5" />
            Batch API Testing
          </CardTitle>
          <CardDescription>
            Test predictions on multiple tickers from a portfolio
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="space-y-4">
            {/* Configuration */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div className="space-y-2">
                <Label htmlFor="portfolio-select">Portfolio</Label>
                <Select value={selectedPortfolioId} onValueChange={setSelectedPortfolioId}>
                  <SelectTrigger id="portfolio-select" data-testid="select-portfolio">
                    <SelectValue placeholder="Select portfolio" />
                  </SelectTrigger>
                  <SelectContent>
                    {portfolios?.map(p => (
                      <SelectItem key={p.id} value={String(p.id)}>
                        {p.name} ({p.tickers.length} tickers)
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-2">
                <Label htmlFor="model-select">Model</Label>
                <Select value={selectedModelId} onValueChange={setSelectedModelId}>
                  <SelectTrigger id="model-select" data-testid="select-model">
                    <SelectValue placeholder="Select model" />
                  </SelectTrigger>
                  <SelectContent>
                    {models?.models.filter(m => m.status === "ready").map(m => (
                      <SelectItem key={m.id} value={String(m.id)}>
                        {m.name} ({m.lookbackDays}d)
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-2">
                <Label htmlFor="batch-date">Date (optional)</Label>
                <Input
                  id="batch-date"
                  type="date"
                  value={batchDate}
                  onChange={(e) => setBatchDate(e.target.value)}
                  data-testid="input-batch-date"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-6">
              <Button
                onClick={() => batchPredictionMutation.mutate()}
                disabled={!selectedPortfolioId || !selectedModelId || batchPredictionMutation.isPending}
                data-testid="button-run-batch-test"
              >
                {batchPredictionMutation.isPending ? (
                  <>
                    <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                    Processing...
                  </>
                ) : (
                  <>
                    <Play className="w-4 h-4 mr-2" />
                    Run Batch Test
                  </>
                )}
              </Button>

              {/* Analysis Mode Selection */}
              <div className="flex items-center gap-4">
                <Label className="text-sm font-medium text-gray-700 dark:text-gray-300">Analysis Mode:</Label>
                <RadioGroup value={analysisMode} onValueChange={(v) => setAnalysisMode(v as "single" | "historical")} className="flex gap-4">
                  <div className="flex items-center space-x-2">
                    <RadioGroupItem value="single" id="mode-single" data-testid="radio-mode-single" />
                    <Label htmlFor="mode-single" className="text-sm cursor-pointer font-normal">Single Date</Label>
                  </div>
                  <div className="flex items-center space-x-2">
                    <RadioGroupItem value="historical" id="mode-historical" data-testid="radio-mode-historical" />
                    <Label htmlFor="mode-historical" className="text-sm cursor-pointer font-normal">Historical (Job)</Label>
                  </div>
                </RadioGroup>
              </div>
            </div>
            
            {/* Historical Correlation Series Controls */}
            {analysisMode === "historical" && (
              <div className="mt-4 p-4 bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800 rounded-lg">
                <h4 className="text-sm font-semibold text-blue-900 dark:text-blue-100 mb-3">Historical Correlation Series</h4>
                <p className="text-xs text-blue-700 dark:text-blue-300 mb-3">
                  This runs a background job to iterate through each trading day, generate predictions for all tickers, and calculate daily UP/DOWN ratios.
                </p>
                
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-4">
                  <div className="space-y-1">
                    <Label htmlFor="corr-from-date" className="text-xs">From Date</Label>
                    <Input
                      id="corr-from-date"
                      type="date"
                      value={correlationFromDate}
                      onChange={(e) => setCorrelationFromDate(e.target.value)}
                      placeholder="Default: 60 days ago"
                      data-testid="input-correlation-from-date"
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="corr-to-date" className="text-xs">To Date</Label>
                    <Input
                      id="corr-to-date"
                      type="date"
                      value={correlationToDate}
                      onChange={(e) => setCorrelationToDate(e.target.value)}
                      placeholder="Default: today"
                      data-testid="input-correlation-to-date"
                    />
                  </div>
                  <div className="flex items-end">
                    <Button
                      onClick={() => correlationSeriesMutation.mutate()}
                      disabled={!selectedPortfolioId || !selectedModelId || correlationSeriesMutation.isPending || (correlationJob?.status === 'running')}
                      variant="default"
                      className="w-full"
                      data-testid="button-run-correlation-series"
                    >
                      {correlationSeriesMutation.isPending || correlationJob?.status === 'running' ? (
                        <>
                          <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                          Running...
                        </>
                      ) : (
                        <>
                          <LineChartIcon className="w-4 h-4 mr-2" />
                          Run Correlation Series
                        </>
                      )}
                    </Button>
                  </div>
                </div>
                
                {/* Job Progress */}
                {correlationJob && correlationJob.status === 'running' && (
                  <div className="p-3 bg-blue-100 dark:bg-blue-800/40 rounded-lg">
                    <div className="flex items-center justify-between mb-2">
                      <span className="text-sm font-medium text-blue-900 dark:text-blue-100">Processing...</span>
                      <span className="text-sm text-blue-700 dark:text-blue-300">{correlationJob.progress}%</span>
                    </div>
                    <div className="w-full bg-blue-200 dark:bg-blue-700 rounded-full h-2">
                      <div 
                        className="bg-blue-600 dark:bg-blue-400 h-2 rounded-full transition-all duration-300"
                        style={{ width: `${correlationJob.progress || 0}%` }}
                      />
                    </div>
                    <p className="text-xs text-blue-600 dark:text-blue-400 mt-2">
                      Iterating through trading days, generating predictions, and calculating daily ratios...
                    </p>
                  </div>
                )}
                
                {/* Job Completed */}
                {correlationJob && correlationJob.status === 'completed' && (
                  <div className="p-3 bg-green-50 dark:bg-green-900/20 border border-green-200 dark:border-green-800 rounded-lg">
                    <p className="text-sm font-medium text-green-900 dark:text-green-100 flex items-center gap-2">
                      <CheckCircle className="w-4 h-4" />
                      Correlation series completed
                    </p>
                    {correlationJob.result && (
                      <p className="text-xs text-green-700 dark:text-green-300 mt-1">
                        Processed {(correlationJob.result as any).total_days} days, {(correlationJob.result as any).total_predictions} predictions
                        (Cache: {(correlationJob.result as any).cache_hits} hits, {(correlationJob.result as any).cache_misses} misses)
                      </p>
                    )}
                  </div>
                )}
                
                {/* Job Failed */}
                {correlationJob && correlationJob.status === 'failed' && (
                  <div className="p-3 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg">
                    <p className="text-sm font-medium text-red-900 dark:text-red-100 flex items-center gap-2">
                      <XCircle className="w-4 h-4" />
                      Correlation series failed
                    </p>
                    {correlationJob.errorMessage && (
                      <p className="text-xs text-red-700 dark:text-red-300 mt-1">{correlationJob.errorMessage}</p>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* Summary Stats */}
            {batchResults && batchResults.length > 0 && (
              <div className="grid grid-cols-3 gap-4 p-4 bg-gray-50 dark:bg-gray-800 rounded-lg">
                <div className="text-center">
                  <div className="flex items-center justify-center gap-2 mb-1">
                    <TrendingUp className="w-5 h-5 text-green-600 dark:text-green-400" />
                    <p className="text-2xl font-bold text-gray-900 dark:text-white">{upCount}</p>
                  </div>
                  <p className="text-sm text-gray-600 dark:text-gray-400">Up Predictions</p>
                  <p className="text-lg font-semibold text-green-600 dark:text-green-400">
                    {batchResults.length > 0 ? ((upCount / batchResults.length) * 100).toFixed(1) : 0}%
                  </p>
                </div>
                <div className="text-center">
                  <div className="flex items-center justify-center gap-2 mb-1">
                    <TrendingDown className="w-5 h-5 text-red-600 dark:text-red-400" />
                    <p className="text-2xl font-bold text-gray-900 dark:text-white">{downCount}</p>
                  </div>
                  <p className="text-sm text-gray-600 dark:text-gray-400">Down Predictions</p>
                  <p className="text-lg font-semibold text-red-600 dark:text-red-400">
                    {batchResults.length > 0 ? ((downCount / batchResults.length) * 100).toFixed(1) : 0}%
                  </p>
                </div>
                <div className="text-center">
                  <p className="text-2xl font-bold text-gray-900 dark:text-white mb-1">{batchResults.length}</p>
                  <p className="text-sm text-gray-600 dark:text-gray-400">Total Tickers</p>
                </div>
              </div>
            )}

            {/* Results Table */}
            {sortedResults.length > 0 && (
              <div className="border border-gray-200 dark:border-gray-700 rounded-lg overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="bg-gray-100 dark:bg-gray-800">
                      <tr>
                        <th className="py-3 px-4 text-left">
                          <button
                            onClick={() => toggleSort("ticker")}
                            className="flex items-center gap-1 font-semibold text-gray-900 dark:text-white hover:text-blue-600 dark:hover:text-blue-400"
                            data-testid="sort-ticker"
                          >
                            Ticker
                            {sortField === "ticker" && <ArrowUpDown className="w-4 h-4" />}
                          </button>
                        </th>
                        <th className="py-3 px-4 text-left">
                          <button
                            onClick={() => toggleSort("prediction")}
                            className="flex items-center gap-1 font-semibold text-gray-900 dark:text-white hover:text-blue-600 dark:hover:text-blue-400"
                            data-testid="sort-prediction"
                          >
                            Prediction
                            {sortField === "prediction" && <ArrowUpDown className="w-4 h-4" />}
                          </button>
                        </th>
                        <th className="py-3 px-4 text-right">
                          <button
                            onClick={() => toggleSort("up_probability")}
                            className="flex items-center justify-end gap-1 font-semibold text-gray-900 dark:text-white hover:text-blue-600 dark:hover:text-blue-400 ml-auto"
                            data-testid="sort-up"
                          >
                            Up %
                            {sortField === "up_probability" && <ArrowUpDown className="w-4 h-4" />}
                          </button>
                        </th>
                        <th className="py-3 px-4 text-right">
                          <button
                            onClick={() => toggleSort("down_probability")}
                            className="flex items-center justify-end gap-1 font-semibold text-gray-900 dark:text-white hover:text-blue-600 dark:hover:text-blue-400 ml-auto"
                            data-testid="sort-down"
                          >
                            Down %
                            {sortField === "down_probability" && <ArrowUpDown className="w-4 h-4" />}
                          </button>
                        </th>
                        <th className="py-3 px-4 text-right">
                          <button
                            onClick={() => toggleSort("confidence")}
                            className="flex items-center justify-end gap-1 font-semibold text-gray-900 dark:text-white hover:text-blue-600 dark:hover:text-blue-400 ml-auto"
                            data-testid="sort-confidence"
                          >
                            Confidence
                            {sortField === "confidence" && <ArrowUpDown className="w-4 h-4" />}
                          </button>
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-200 dark:divide-gray-700">
                      {sortedResults.map((result) => (
                        <tr key={result.ticker} className="hover:bg-gray-50 dark:hover:bg-gray-800/50" data-testid={`result-row-${result.ticker}`}>
                          <td className="py-2 px-4 font-medium text-gray-900 dark:text-white">
                            {result.ticker}
                          </td>
                          <td className="py-2 px-4">
                            <span className={`inline-flex items-center gap-1 px-2 py-1 rounded text-xs font-semibold ${
                              result.prediction?.toLowerCase() === "up" 
                                ? "bg-green-100 text-green-800 dark:bg-green-900 dark:text-green-200" 
                                : "bg-red-100 text-red-800 dark:bg-red-900 dark:text-red-200"
                            }`}>
                              {result.prediction?.toLowerCase() === "up" ? <TrendingUp className="w-3 h-3" /> : <TrendingDown className="w-3 h-3" />}
                              {result.prediction?.toUpperCase() || "N/A"}
                            </span>
                          </td>
                          <td className="py-2 px-4 text-right text-gray-700 dark:text-gray-300">
                            {(result.up_probability * 100).toFixed(1)}%
                          </td>
                          <td className="py-2 px-4 text-right text-gray-700 dark:text-gray-300">
                            {(result.down_probability * 100).toFixed(1)}%
                          </td>
                          <td className="py-2 px-4 text-right text-gray-700 dark:text-gray-300">
                            {(result.confidence * 100).toFixed(1)}%
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Correlation Analysis Section - shows from either single date analysis or historical job */}
            {activeCorrelationMetrics && activeCorrelationTimeSeries && activeCorrelationTimeSeries.length > 0 && (
              <div className="space-y-6 mt-8">
                <div className="border-t border-gray-200 dark:border-gray-700 pt-6">
                  <h3 className="flex items-center gap-2 text-lg font-semibold text-gray-900 dark:text-white mb-4">
                    <LineChartIcon className="w-5 h-5" />
                    Time Series Correlation Analysis
                  </h3>

                  {/* Correlation Metrics */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-6">
                    {/* SPY Metrics */}
                    <Card className={`${selectedIndex === "spy" ? "ring-2 ring-blue-500" : ""}`}>
                      <CardHeader className="pb-3">
                        <CardTitle className="text-sm flex items-center justify-between cursor-pointer" onClick={() => setSelectedIndex("spy")}>
                          <span>SPY Correlation</span>
                          <input type="radio" checked={selectedIndex === "spy"} onChange={() => setSelectedIndex("spy")} className="cursor-pointer" />
                        </CardTitle>
                      </CardHeader>
                      <CardContent className="space-y-2">
                        <div>
                          <p className="text-xs text-gray-600 dark:text-gray-400">Pearson Correlation</p>
                          <p className="text-xl font-bold text-gray-900 dark:text-white">
                            {(activeCorrelationMetrics.spy.correlation).toFixed(3)}
                          </p>
                        </div>
                        <div>
                          <p className="text-xs text-gray-600 dark:text-gray-400">R-Squared</p>
                          <p className="text-lg font-semibold text-gray-900 dark:text-white">
                            {(activeCorrelationMetrics.spy.rSquared * 100).toFixed(1)}%
                          </p>
                        </div>
                        <div>
                          <p className="text-xs text-gray-600 dark:text-gray-400">Avg Daily Return</p>
                          <p className={`text-sm font-semibold ${activeCorrelationMetrics.spy.avgDailyReturn >= 0 ? "text-green-600 dark:text-green-400" : "text-red-600 dark:text-red-400"}`}>
                            {(activeCorrelationMetrics.spy.avgDailyReturn).toFixed(3)}%
                          </p>
                        </div>
                      </CardContent>
                    </Card>

                    {/* NDX Metrics */}
                    <Card className={`${selectedIndex === "ndx" ? "ring-2 ring-orange-500" : ""}`}>
                      <CardHeader className="pb-3">
                        <CardTitle className="text-sm flex items-center justify-between cursor-pointer" onClick={() => setSelectedIndex("ndx")}>
                          <span>NDX Correlation</span>
                          <input type="radio" checked={selectedIndex === "ndx"} onChange={() => setSelectedIndex("ndx")} className="cursor-pointer" />
                        </CardTitle>
                      </CardHeader>
                      <CardContent className="space-y-2">
                        <div>
                          <p className="text-xs text-gray-600 dark:text-gray-400">Pearson Correlation</p>
                          <p className="text-xl font-bold text-gray-900 dark:text-white">
                            {(activeCorrelationMetrics.ndx.correlation).toFixed(3)}
                          </p>
                        </div>
                        <div>
                          <p className="text-xs text-gray-600 dark:text-gray-400">R-Squared</p>
                          <p className="text-lg font-semibold text-gray-900 dark:text-white">
                            {(activeCorrelationMetrics.ndx.rSquared * 100).toFixed(1)}%
                          </p>
                        </div>
                        <div>
                          <p className="text-xs text-gray-600 dark:text-gray-400">Avg Daily Return</p>
                          <p className={`text-sm font-semibold ${activeCorrelationMetrics.ndx.avgDailyReturn >= 0 ? "text-green-600 dark:text-green-400" : "text-red-600 dark:text-red-400"}`}>
                            {(activeCorrelationMetrics.ndx.avgDailyReturn).toFixed(3)}%
                          </p>
                        </div>
                      </CardContent>
                    </Card>
                  </div>

                  {/* UP Prediction Ratio Stats */}
                  <Card className="mb-6">
                    <CardHeader className="pb-3">
                      <CardTitle className="text-sm">UP Prediction Clustering Statistics</CardTitle>
                    </CardHeader>
                    <CardContent>
                      <div className="grid grid-cols-3 gap-4">
                        <div>
                          <p className="text-xs text-gray-600 dark:text-gray-400">Mean Ratio</p>
                          <p className="text-lg font-semibold text-gray-900 dark:text-white">
                            {(activeCorrelationMetrics.upRatioStats.mean * 100).toFixed(1)}%
                          </p>
                        </div>
                        <div>
                          <p className="text-xs text-gray-600 dark:text-gray-400">Min Ratio</p>
                          <p className="text-lg font-semibold text-gray-900 dark:text-white">
                            {(activeCorrelationMetrics.upRatioStats.min * 100).toFixed(1)}%
                          </p>
                        </div>
                        <div>
                          <p className="text-xs text-gray-600 dark:text-gray-400">Max Ratio</p>
                          <p className="text-lg font-semibold text-gray-900 dark:text-white">
                            {(activeCorrelationMetrics.upRatioStats.max * 100).toFixed(1)}%
                          </p>
                        </div>
                      </div>
                    </CardContent>
                  </Card>

                  {/* Time Series Chart */}
                  {correlationMutation.isPending ? (
                    <Card>
                      <CardHeader className="pb-3">
                        <CardTitle className="text-sm">Analysis Progress</CardTitle>
                      </CardHeader>
                      <CardContent className="space-y-4">
                        <div className="space-y-2">
                          <div className="flex items-center justify-between">
                            <div className="flex items-center gap-3">
                              <Loader2 className="w-5 h-5 animate-spin text-blue-600 dark:text-blue-400" />
                              <span className="text-sm font-medium text-gray-900 dark:text-white">
                                {analysisMode === "single" ? "Processing single date analysis..." : "Analyzing 60-day correlation..."}
                              </span>
                            </div>
                          </div>
                          <div className="space-y-2 ml-8 text-xs text-gray-600 dark:text-gray-400">
                            <div className="flex items-center gap-2">
                              <div className="w-2 h-2 rounded-full bg-blue-600 dark:bg-blue-400"></div>
                              <span>Fetching SPY and NDX historical data</span>
                            </div>
                            {analysisMode === "historical" && (
                              <div className="flex items-center gap-2">
                                <div className="w-2 h-2 rounded-full bg-blue-600 dark:bg-blue-400"></div>
                                <span>Querying prediction cache for {analysisMode === "historical" ? "60 days" : "today"}</span>
                              </div>
                            )}
                            <div className="flex items-center gap-2">
                              <div className="w-2 h-2 rounded-full bg-blue-600 dark:bg-blue-400"></div>
                              <span>Calculating Pearson correlation coefficients</span>
                            </div>
                            <div className="flex items-center gap-2">
                              <div className="w-2 h-2 rounded-full bg-blue-600 dark:bg-blue-400"></div>
                              <span>Computing R-squared and clustering ratios</span>
                            </div>
                          </div>
                        </div>
                      </CardContent>
                    </Card>
                  ) : (
                    <Card>
                      <CardHeader className="pb-3">
                        <CardTitle className="text-sm">
                          {selectedIndex === "spy" ? "SPY Daily Returns vs UP Clustering" : "NDX Daily Returns vs UP Clustering"}
                        </CardTitle>
                      </CardHeader>
                      <CardContent>
                        <ResponsiveContainer width="100%" height={300}>
                          <LineChart data={activeCorrelationTimeSeries} margin={{ top: 5, right: 30, left: 0, bottom: 5 }}>
                            <CartesianGrid strokeDasharray="3 3" className="stroke-gray-300 dark:stroke-gray-700" />
                            <XAxis 
                              dataKey="date" 
                              tick={{ fill: "currentColor" }}
                              className="text-gray-600 dark:text-gray-400 text-xs"
                            />
                            <YAxis 
                              yAxisId="left"
                              tick={{ fill: "currentColor" }}
                              className="text-gray-600 dark:text-gray-400 text-xs"
                            />
                            <YAxis 
                              yAxisId="right"
                              orientation="right"
                              tick={{ fill: "currentColor" }}
                              className="text-gray-600 dark:text-gray-400 text-xs"
                            />
                            <Tooltip 
                              contentStyle={{ 
                                backgroundColor: "rgb(31, 41, 55)",
                                border: "1px solid rgb(107, 114, 128)",
                                borderRadius: "8px",
                                color: "white"
                              }}
                              formatter={(value: any, name: string) => {
                                if (name === "upRatio") {
                                  return [(value * 100).toFixed(1) + "%", "UP Ratio"];
                                }
                                return [value.toFixed(3) + "%", name === "spyReturn" ? "SPY Return" : "NDX Return"];
                              }}
                              labelFormatter={(label) => `Date: ${label}`}
                            />
                            <Legend 
                              wrapperStyle={{ color: "currentColor" }}
                              className="text-gray-700 dark:text-gray-300 text-sm"
                            />
                            <Line 
                              yAxisId="left"
                              type="monotone" 
                              dataKey={selectedIndex === "spy" ? "spyReturn" : "ndxReturn"} 
                              stroke={selectedIndex === "spy" ? "#3b82f6" : "#f97316"} 
                              dot={false}
                              strokeWidth={2}
                              name={selectedIndex === "spy" ? "SPY Return %" : "NDX Return %"}
                            />
                            <Line 
                              yAxisId="right"
                              type="monotone" 
                              dataKey={(dataPoint: any) => dataPoint.totalCount > 0 ? dataPoint.upCount / dataPoint.totalCount : 0} 
                              stroke="#10b981" 
                              dot={false}
                              strokeWidth={2}
                              strokeDasharray="5 5"
                              name="UP Ratio"
                            />
                          </LineChart>
                        </ResponsiveContainer>
                      </CardContent>
                    </Card>
                  )}
                </div>
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Job History */}
      <Card>
        <CardHeader>
          <CardTitle>Job History</CardTitle>
          <CardDescription>
            Recent maintenance and backfill operations
          </CardDescription>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <div className="flex items-center justify-center py-12">
              <Loader2 className="w-8 h-8 animate-spin text-gray-400" />
            </div>
          ) : !jobs || jobs.length === 0 ? (
            <div className="text-center py-12 text-gray-600 dark:text-gray-400">
              <Database className="mx-auto h-12 w-12 text-gray-400 mb-4" />
              <p>No jobs have been run yet.</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b border-gray-200 dark:border-gray-700">
                  <tr className="text-left">
                    <th className="pb-2 px-3 font-semibold text-gray-900 dark:text-white">Job ID</th>
                    <th className="pb-2 px-3 font-semibold text-gray-900 dark:text-white">Type</th>
                    <th className="pb-2 px-3 font-semibold text-gray-900 dark:text-white">Status</th>
                    <th className="pb-2 px-3 font-semibold text-gray-900 dark:text-white">Progress</th>
                    <th className="pb-2 px-3 font-semibold text-gray-900 dark:text-white">Started</th>
                    <th className="pb-2 px-3 font-semibold text-gray-900 dark:text-white">Completed</th>
                  </tr>
                </thead>
                <tbody>
                  {jobs.map((job) => (
                    <tr
                      key={job.id}
                      className="border-b border-gray-100 dark:border-gray-800 hover:bg-gray-50 dark:hover:bg-gray-800/50"
                      data-testid={`row-job-${job.id}`}
                    >
                      <td className="py-2 px-3 text-gray-900 dark:text-white font-mono">#{job.id}</td>
                      <td className="py-2 px-3 text-gray-700 dark:text-gray-300">
                        {job.jobType.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase())}
                      </td>
                      <td className="py-2 px-3">
                        <div className="flex items-center gap-2">
                          {getStatusIcon(job.status)}
                          {getStatusBadge(job.status)}
                        </div>
                      </td>
                      <td className="py-2 px-3 text-gray-700 dark:text-gray-300">
                        {job.totalItems ? `${job.progress || 0}% (${Math.round((job.progress || 0) * job.totalItems / 100)}/${job.totalItems})` : `${job.progress || 0}%`}
                      </td>
                      <td className="py-2 px-3 text-gray-700 dark:text-gray-300">
                        {job.startedAt ? new Date(job.startedAt).toLocaleString() : "-"}
                      </td>
                      <td className="py-2 px-3 text-gray-700 dark:text-gray-300">
                        {job.completedAt ? new Date(job.completedAt).toLocaleString() : "-"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
