import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Input } from "@/components/ui/input";
import { Database, RefreshCw, CheckCircle, XCircle, Clock, Loader2, Play, TrendingUp, TrendingDown, ArrowUpDown, LineChart as LineChartIcon } from "lucide-react";
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from "recharts";
import { apiRequest } from "@/lib/queryClient";
import { useToast } from "@/hooks/use-toast";
import type { AdminJob, Portfolio, Model } from "@shared/schema";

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
      setBatchResults(data.results || []);
      toast({
        title: "Batch Prediction Complete",
        description: `Processed ${data.total_tickers} tickers: ${data.successful} successful, ${data.failed} failed`,
      });
    },
    onError: (error) => {
      toast({
        title: "Error",
        description: error instanceof Error ? error.message : "Batch prediction failed",
        variant: "destructive",
      });
    },
  });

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
