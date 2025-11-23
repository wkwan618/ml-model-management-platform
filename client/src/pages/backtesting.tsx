import { useState, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Progress } from "@/components/ui/progress";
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
import { Loader2, Plus, TrendingUp, TrendingDown, Activity, Trash2 } from "lucide-react";
import { apiRequest, queryClient } from "@/lib/queryClient";
import { useToast } from "@/hooks/use-toast";
import { Link } from "wouter";
import type { Backtest, Portfolio } from "@shared/schema";

// Component to track progress for running backtests
function BacktestProgress({ backtestId }: { backtestId: number }) {
  const [progress, setProgress] = useState(0);
  
  useEffect(() => {
    const fetchProgress = async () => {
      try {
        const response = await fetch(`/api/backtests/${backtestId}/progress`);
        if (response.ok) {
          const data = await response.json();
          setProgress(data.progress || 0);
          
          // Stop polling if completed or failed
          if (data.status !== "running") {
            return true; // Signal to stop
          }
        }
      } catch (error) {
        console.error("Error fetching progress:", error);
      }
      return false;
    };
    
    // Initial fetch
    fetchProgress();
    
    // Poll every 2 seconds
    const interval = setInterval(async () => {
      const shouldStop = await fetchProgress();
      if (shouldStop) {
        clearInterval(interval);
        // Refresh the backtest list after completion
        queryClient.invalidateQueries({ queryKey: ["/api/backtests"] });
      }
    }, 2000);
    
    return () => clearInterval(interval);
  }, [backtestId]);
  
  return (
    <div className="space-y-1">
      <div className="flex justify-between text-xs text-gray-600 dark:text-gray-400">
        <span>Processing...</span>
        <span>{progress}%</span>
      </div>
      <Progress value={progress} className="h-2" data-testid={`progress-backtest-${backtestId}`} />
    </div>
  );
}

export default function BacktestingPage() {
  const { toast } = useToast();
  const [showForm, setShowForm] = useState(false);
  const [isRunning, setIsRunning] = useState(false);
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [backtestToDelete, setBacktestToDelete] = useState<number | null>(null);

  // Form state
  const [formData, setFormData] = useState({
    modelId: "",
    name: "",
    tickers: "",
    fromDate: "",
    toDate: "",
    holdingPeriodDays: "7",
    strategyType: "long",
    confidenceThreshold: "0.58",
    startingCapital: "1000000",
    maxAllocationPct: "20",
    multipleBatch: false,
    preventOverlappingPositions: false,
    allocationType: "fixed" as "fixed" | "custom",
    allocationMode: "relative" as "relative" | "absolute",
    monthlyAlignment: false,
    filterEarningsEvents: false,
    entryTiming: "same_day" as "same_day" | "next_day_standard" | "next_day_signal_based",
    customAllocations: {} as Record<string, string>,
    useExternalApi: false,
    externalApiUrl: "https://model-api.replit.app",
    // Parallel processing configuration
    enableParallelProcessing: true,
    priceWorkers: "8",
    predictionWorkers: "6",
    predictionBatchSize: "16",
    // External API-specific worker limits
    externalApiPriceWorkers: "10",
    externalApiPredictionWorkers: "10",
    externalApiBatchSize: "16"
  });

  // Fetch models for dropdown
  const { data: modelsData } = useQuery<{ models: any[] }>({
    queryKey: ["/api/models"]
  });

  // Fetch all backtests
  const { data: backtestsData, isLoading } = useQuery<{ backtests: Backtest[] }>({
    queryKey: ["/api/backtests"]
  });

  // Fetch portfolios for quick selection
  const { data: portfolios = [] } = useQuery<Portfolio[]>({
    queryKey: ["/api/portfolios"]
  });

  // Update custom allocations when tickers change
  useEffect(() => {
    if (formData.allocationType === "custom" && formData.tickers) {
      const tickerArray = formData.tickers.split(',').map(t => t.trim()).filter(Boolean);
      const newAllocations: Record<string, string> = {};
      
      // Keep existing allocations for tickers that are still in the list
      tickerArray.forEach(ticker => {
        newAllocations[ticker] = formData.customAllocations[ticker] || "";
      });
      
      setFormData(prev => ({ ...prev, customAllocations: newAllocations }));
    }
  }, [formData.tickers, formData.allocationType]);

  const handleRunBacktest = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsRunning(true);

    try {
      // Client-side validation
      const tickerArray = formData.tickers.split(',').map(t => t.trim()).filter(Boolean);
      if (tickerArray.length === 0) {
        toast({
          title: "Validation Error",
          description: "Please enter at least one ticker symbol",
          variant: "destructive"
        });
        setIsRunning(false);
        return;
      }

      const fromDateObj = new Date(formData.fromDate);
      const toDateObj = new Date(formData.toDate);
      const today = new Date();
      today.setHours(0, 0, 0, 0); // Reset time to start of day for accurate comparison
      
      if (toDateObj <= fromDateObj) {
        toast({
          title: "Validation Error",
          description: "End date must be after start date",
          variant: "destructive"
        });
        setIsRunning(false);
        return;
      }
      
      if (toDateObj > today) {
        toast({
          title: "Validation Error",
          description: "End date cannot be in the future",
          variant: "destructive"
        });
        setIsRunning(false);
        return;
      }

      // Validate custom allocations if custom type is selected
      if (formData.allocationType === "custom") {
        const missingAllocations: string[] = [];
        const invalidAllocations: string[] = [];
        
        tickerArray.forEach(ticker => {
          const allocation = formData.customAllocations[ticker];
          if (!allocation || allocation.trim() === "") {
            missingAllocations.push(ticker);
          } else {
            const allocValue = parseFloat(allocation);
            if (isNaN(allocValue) || allocValue < 0.1 || allocValue > 100) {
              invalidAllocations.push(ticker);
            }
          }
        });

        if (missingAllocations.length > 0) {
          toast({
            title: "Validation Error",
            description: `Please set allocation percentages for: ${missingAllocations.join(', ')}`,
            variant: "destructive"
          });
          setIsRunning(false);
          return;
        }

        if (invalidAllocations.length > 0) {
          toast({
            title: "Validation Error",
            description: `Allocation must be between 0.1% and 100% for: ${invalidAllocations.join(', ')}`,
            variant: "destructive"
          });
          setIsRunning(false);
          return;
        }
      }

      // Convert custom allocations to numbers
      const customAllocations = formData.allocationType === "custom"
        ? Object.fromEntries(
            Object.entries(formData.customAllocations).map(([ticker, value]) => [
              ticker,
              parseFloat(value) || 0
            ])
          )
        : undefined;

      const response = await apiRequest(
        "POST",
        "/api/backtests",
        {
          modelId: parseInt(formData.modelId),
          name: formData.name,
          tickers: tickerArray,
          fromDate: formData.fromDate,
          toDate: formData.toDate,
          holdingPeriodDays: parseInt(formData.holdingPeriodDays),
          strategyType: formData.strategyType,
          confidenceThreshold: parseFloat(formData.confidenceThreshold),
          startingCapital: parseFloat(formData.startingCapital),
          maxAllocationPct: parseFloat(formData.maxAllocationPct),
          multipleBatch: formData.multipleBatch,
          preventOverlappingPositions: formData.preventOverlappingPositions,
          allocationType: formData.allocationType,
          allocationMode: formData.allocationMode,
          monthlyAlignment: formData.monthlyAlignment,
          filterEarningsEvents: formData.filterEarningsEvents,
          entryTiming: formData.entryTiming,
          customAllocations,
          externalApiUrl: formData.useExternalApi && formData.externalApiUrl ? formData.externalApiUrl : undefined,
          // Parallel processing configuration
          enableParallelPrices: formData.enableParallelProcessing,
          enableParallelPredictions: formData.enableParallelProcessing,
          priceWorkers: formData.enableParallelProcessing ? parseInt(formData.priceWorkers) : undefined,
          predictionWorkers: formData.enableParallelProcessing ? parseInt(formData.predictionWorkers) : undefined,
          predictionBatchSize: formData.enableParallelProcessing ? parseInt(formData.predictionBatchSize) : undefined,
          // External API-specific worker limits
          externalApiPriceWorkers: formData.useExternalApi ? parseInt(formData.externalApiPriceWorkers) : undefined,
          externalApiPredictionWorkers: formData.useExternalApi ? parseInt(formData.externalApiPredictionWorkers) : undefined,
          externalApiBatchSize: formData.useExternalApi ? parseInt(formData.externalApiBatchSize) : undefined
        }
      );

      toast({
        title: "Backtest Started",
        description: `Backtest "${response.backtest.name}" is now running. This may take a few moments.`
      });

      // Reset form and close
      setFormData({
        modelId: "",
        name: "",
        tickers: "",
        fromDate: "",
        toDate: "",
        holdingPeriodDays: "7",
        strategyType: "long",
        confidenceThreshold: "0.58",
        startingCapital: "1000000",
        maxAllocationPct: "20",
        multipleBatch: false,
        preventOverlappingPositions: false,
        allocationType: "fixed",
        allocationMode: "relative",
        monthlyAlignment: false,
        filterEarningsEvents: false,
        entryTiming: "same_day",
        customAllocations: {},
        useExternalApi: false,
        externalApiUrl: "https://model-api.replit.app",
        // Parallel processing configuration
        enableParallelProcessing: true,
        priceWorkers: "8",
        predictionWorkers: "6",
        predictionBatchSize: "16",
        // External API-specific worker limits
        externalApiPriceWorkers: "10",
        externalApiPredictionWorkers: "10",
        externalApiBatchSize: "16"
      });
      setShowForm(false);

      // Refetch backtests after a short delay
      setTimeout(() => {
        queryClient.invalidateQueries({ queryKey: ["/api/backtests"] });
      }, 1000);

    } catch (error: any) {
      toast({
        title: "Error",
        description: error.message || "Failed to start backtest",
        variant: "destructive"
      });
    } finally {
      setIsRunning(false);
    }
  };

  const handleDeleteClick = (e: React.MouseEvent, backtestId: number) => {
    e.preventDefault();
    e.stopPropagation();
    setBacktestToDelete(backtestId);
    setDeleteDialogOpen(true);
  };

  const handleDeleteConfirm = async () => {
    if (!backtestToDelete) return;

    try {
      await apiRequest("DELETE", `/api/backtests/${backtestToDelete}`, undefined);
      
      toast({
        title: "Backtest Deleted",
        description: "The backtest has been successfully deleted"
      });

      // Refresh the list
      queryClient.invalidateQueries({ queryKey: ["/api/backtests"] });
    } catch (error: any) {
      toast({
        title: "Error",
        description: error.message || "Failed to delete backtest",
        variant: "destructive"
      });
    } finally {
      setDeleteDialogOpen(false);
      setBacktestToDelete(null);
    }
  };

  const backtests = backtestsData?.backtests || [];
  const readyModels = modelsData?.models.filter(m => m.status === "ready") || [];

  return (
    <div className="container mx-auto px-4 py-8">
      <div className="flex items-center justify-between mb-8">
        <div>
          <h1 className="text-3xl font-bold text-gray-900 dark:text-white">Portfolio Backtesting</h1>
          <p className="text-gray-600 dark:text-gray-400 mt-2">
            Test your ML models on historical data to evaluate trading strategies
          </p>
        </div>
        <Button 
          onClick={() => setShowForm(!showForm)} 
          data-testid="button-new-backtest"
          className="gap-2"
        >
          <Plus className="w-4 h-4" />
          New Backtest
        </Button>
      </div>

      {showForm && (
        <Card className="mb-8 border-2 border-blue-200 dark:border-blue-800">
          <CardHeader>
            <CardTitle>Configure New Backtest</CardTitle>
            <CardDescription>
              Set parameters for your backtesting simulation
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleRunBacktest} className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="space-y-2">
                  <Label htmlFor="name">Backtest Name</Label>
                  <Input
                    id="name"
                    data-testid="input-backtest-name"
                    value={formData.name}
                    onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                    placeholder="Q4 2024 Strategy Test"
                    required
                  />
                </div>

                <div className="space-y-2">
                  <Label htmlFor="model">Model</Label>
                  <Select
                    value={formData.modelId}
                    onValueChange={(value) => setFormData({ ...formData, modelId: value })}
                    required
                  >
                    <SelectTrigger id="model" data-testid="select-model">
                      <SelectValue placeholder="Select a model" />
                    </SelectTrigger>
                    <SelectContent>
                      {readyModels.map((model) => (
                        <SelectItem key={model.id} value={model.id.toString()}>
                          {model.name} ({model.lookbackDays}-day)
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              </div>

              {/* External API Section */}
              <div className="border rounded-lg p-4 space-y-4 bg-gray-50 dark:bg-gray-800/50">
                <div className="flex items-center space-x-2">
                  <Switch
                    id="useExternalApi"
                    checked={formData.useExternalApi}
                    onCheckedChange={(checked) => setFormData({ ...formData, useExternalApi: checked })}
                    data-testid="switch-external-api"
                  />
                  <div className="flex-1">
                    <Label htmlFor="useExternalApi" className="cursor-pointer font-semibold">
                      Use External Prediction API
                    </Label>
                    <p className="text-sm text-gray-600 dark:text-gray-300 mt-1">
                      Use an external API service for predictions instead of loading the local model. Enables better concurrency.
                    </p>
                  </div>
                </div>

                {formData.useExternalApi && (
                  <div className="space-y-4 pt-2 border-t border-gray-300 dark:border-gray-600">
                    <div className="space-y-2">
                      <Label htmlFor="externalApiUrl">External API URL</Label>
                      <Input
                        id="externalApiUrl"
                        data-testid="input-external-api-url"
                        value={formData.externalApiUrl}
                        onChange={(e) => setFormData({ ...formData, externalApiUrl: e.target.value })}
                        placeholder="https://model-api.replit.app"
                        required={formData.useExternalApi}
                      />
                      <p className="text-xs text-gray-500 dark:text-gray-400">
                        Example: https://model-api.replit.app
                      </p>
                    </div>

                    <div className="space-y-2">
                      <Label className="font-semibold">External API Worker Limits</Label>
                      <p className="text-xs text-gray-500 dark:text-gray-400">
                        Configure parallel processing specifically for external API mode
                      </p>
                      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mt-2">
                        <div className="space-y-2">
                          <Label htmlFor="externalApiPriceWorkers">Price Workers</Label>
                          <Input
                            id="externalApiPriceWorkers"
                            data-testid="input-external-api-price-workers"
                            type="number"
                            min="1"
                            max="50"
                            value={formData.externalApiPriceWorkers}
                            onChange={(e) => setFormData({ ...formData, externalApiPriceWorkers: e.target.value })}
                          />
                          <p className="text-xs text-gray-500 dark:text-gray-400">
                            Recommended: 8-10
                          </p>
                        </div>

                        <div className="space-y-2">
                          <Label htmlFor="externalApiPredictionWorkers">Prediction Workers</Label>
                          <Input
                            id="externalApiPredictionWorkers"
                            data-testid="input-external-api-prediction-workers"
                            type="number"
                            min="1"
                            max="50"
                            value={formData.externalApiPredictionWorkers}
                            onChange={(e) => setFormData({ ...formData, externalApiPredictionWorkers: e.target.value })}
                          />
                          <p className="text-xs text-gray-500 dark:text-gray-400">
                            Recommended: 10-15
                          </p>
                        </div>

                        <div className="space-y-2">
                          <Label htmlFor="externalApiBatchSize">Batch Size</Label>
                          <Input
                            id="externalApiBatchSize"
                            data-testid="input-external-api-batch-size"
                            type="number"
                            min="1"
                            max="100"
                            value={formData.externalApiBatchSize}
                            onChange={(e) => setFormData({ ...formData, externalApiBatchSize: e.target.value })}
                          />
                          <p className="text-xs text-gray-500 dark:text-gray-400">
                            Recommended: 16
                          </p>
                        </div>
                      </div>
                    </div>
                  </div>
                )}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="space-y-2 md:col-span-2">
                  <Label htmlFor="tickers">Tickers (comma-separated)</Label>
                  <Input
                    id="tickers"
                    data-testid="input-tickers"
                    value={formData.tickers}
                    onChange={(e) => setFormData({ ...formData, tickers: e.target.value })}
                    placeholder="AAPL, MSFT, GOOGL, TSLA"
                    required
                  />
                  <div className="space-y-2 mt-2">
                    {portfolios.length > 0 && (
                      <div className="space-y-2">
                        <Label htmlFor="portfolio">Or select from your portfolios:</Label>
                        <Select
                          value=""
                          onValueChange={(value) => {
                            const selectedPortfolio = portfolios.find(p => p.id.toString() === value);
                            if (selectedPortfolio) {
                              setFormData({ ...formData, tickers: selectedPortfolio.tickers.join(', ') });
                            }
                          }}
                        >
                          <SelectTrigger id="portfolio" data-testid="select-portfolio">
                            <SelectValue placeholder="Load from portfolio..." />
                          </SelectTrigger>
                          <SelectContent>
                            {portfolios.map((portfolio) => (
                              <SelectItem key={portfolio.id} value={portfolio.id.toString()}>
                                {portfolio.name} ({portfolio.tickers.length} tickers)
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </div>
                    )}
                    {backtests.length > 0 && (
                      <div className="space-y-2">
                        <Label htmlFor="previous-backtest">Or load universe from previous backtest:</Label>
                        <Select
                          value=""
                          onValueChange={(value) => {
                            const selectedBacktest = backtests.find(b => b.id.toString() === value);
                            if (selectedBacktest) {
                              setFormData({ ...formData, tickers: selectedBacktest.tickers.join(', ') });
                            }
                          }}
                        >
                          <SelectTrigger id="previous-backtest" data-testid="select-previous-backtest">
                            <SelectValue placeholder="Load from previous backtest..." />
                          </SelectTrigger>
                          <SelectContent>
                            {backtests
                              .slice()
                              .sort((a, b) => new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime())
                              .map((backtest) => (
                              <SelectItem key={backtest.id} value={backtest.id.toString()}>
                                {backtest.name} ({backtest.tickers.length} tickers) - {new Date(backtest.createdAt).toLocaleDateString()}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </div>
                    )}
                    <div className="flex flex-wrap gap-2">
                      <span className="text-sm text-gray-600 dark:text-gray-400 self-center">Quick Select:</span>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => setFormData({ ...formData, tickers: "AAPL, MSFT, GOOGL, AMZN, META, TSLA, NVDA, NFLX" })}
                        data-testid="button-mag8"
                        className="text-xs"
                      >
                        MAG 8
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => setFormData({ ...formData, tickers: "AAPL, MSFT, GOOGL, AMZN, NVDA, META, TSLA, BRK.B, LLY, V, UNH, WMT, JPM, XOM, MA, AVGO, JNJ, PG, ORCL, HD, COST, ABBV, CVX, MRK, NFLX, KO, BAC, CRM, ADBE, PEP, AMD, TMO, ACN, CSCO, LIN, MCD, WFC, ABT, QCOM, TXN, DIS, GE, INTU, CMCSA, DHR, VZ, PM, NEE, IBM, AMGN, CAT" })}
                        data-testid="button-sp500-top50"
                        className="text-xs"
                      >
                        Top 50 S&P 500
                      </Button>
                    </div>
                  </div>
                </div>

                <div className="space-y-2">
                  <Label htmlFor="strategy">Strategy Type</Label>
                  <Select
                    value={formData.strategyType}
                    onValueChange={(value) => setFormData({ ...formData, strategyType: value })}
                  >
                    <SelectTrigger id="strategy" data-testid="select-strategy">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="long">Long Only</SelectItem>
                      <SelectItem value="short">Short Only</SelectItem>
                      <SelectItem value="long_short">Long/Short</SelectItem>
                    </SelectContent>
                  </Select>
                </div>

                <div className="space-y-2">
                  <Label htmlFor="fromDate">From Date</Label>
                  <Input
                    id="fromDate"
                    data-testid="input-from-date"
                    type="date"
                    value={formData.fromDate}
                    onChange={(e) => setFormData({ ...formData, fromDate: e.target.value })}
                    required
                  />
                </div>

                <div className="space-y-2">
                  <Label htmlFor="toDate">To Date</Label>
                  <Input
                    id="toDate"
                    data-testid="input-to-date"
                    type="date"
                    value={formData.toDate}
                    onChange={(e) => setFormData({ ...formData, toDate: e.target.value })}
                    required
                  />
                </div>

                <div className="space-y-2">
                  <Label htmlFor="holdingPeriod">Holding Period (days)</Label>
                  <Input
                    id="holdingPeriod"
                    data-testid="input-holding-period"
                    type="number"
                    min="1"
                    value={formData.holdingPeriodDays}
                    onChange={(e) => setFormData({ ...formData, holdingPeriodDays: e.target.value })}
                    required
                    disabled={formData.monthlyAlignment}
                  />
                  {formData.monthlyAlignment && (
                    <p className="text-xs text-gray-500 dark:text-gray-400">
                      Monthly alignment enabled - trades use first to last trading day of each month
                    </p>
                  )}
                </div>

                <div className="flex items-center space-x-2 pt-2 pb-2">
                  <Switch
                    id="monthlyAlignment"
                    checked={formData.monthlyAlignment}
                    onCheckedChange={(checked) => setFormData({ ...formData, monthlyAlignment: checked })}
                    data-testid="switch-monthly-alignment"
                  />
                  <div className="flex-1">
                    <Label htmlFor="monthlyAlignment" className="cursor-pointer">
                      Monthly Alignment
                    </Label>
                    <p className="text-xs text-gray-500 dark:text-gray-400">
                      Align trades to calendar months (first to last trading day)
                    </p>
                  </div>
                </div>

                <div className="flex items-center space-x-2 pt-2 pb-2">
                  <Switch
                    id="filterEarningsEvents"
                    checked={formData.filterEarningsEvents}
                    onCheckedChange={(checked) => setFormData({ ...formData, filterEarningsEvents: checked })}
                    data-testid="switch-filter-earnings"
                  />
                  <div className="flex-1">
                    <Label htmlFor="filterEarningsEvents" className="cursor-pointer">
                      Filter Earnings Events
                    </Label>
                    <p className="text-xs text-gray-500 dark:text-gray-400">
                      Block trades that overlap with earnings announcement dates
                    </p>
                  </div>
                </div>

                <div className="space-y-2">
                  <Label htmlFor="entryTiming">Entry Timing</Label>
                  <Select
                    value={formData.entryTiming}
                    onValueChange={(value: "same_day" | "next_day_standard" | "next_day_signal_based") => 
                      setFormData({ ...formData, entryTiming: value })
                    }
                  >
                    <SelectTrigger id="entryTiming" data-testid="select-entry-timing">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="same_day">Same Day (Signal → T+0, Exit → T+{formData.holdingPeriodDays || '7'})</SelectItem>
                      <SelectItem value="next_day_standard">Next Day Standard (Signal → T+1, Exit → T+{parseInt(formData.holdingPeriodDays || '7') + 1})</SelectItem>
                      <SelectItem value="next_day_signal_based">Next Day Signal-Based (Signal → T+1, Exit → T+{formData.holdingPeriodDays || '7'})</SelectItem>
                    </SelectContent>
                  </Select>
                  <p className="text-xs text-gray-500 dark:text-gray-400">
                    {formData.entryTiming === "same_day" && "Entry and exit both on signal day (traditional)"}
                    {formData.entryTiming === "next_day_standard" && "Enter next day, exit after holding period from entry (realistic trading)"}
                    {formData.entryTiming === "next_day_signal_based" && "Enter next day, exit after holding period from signal (6-day actual hold)"}
                  </p>
                </div>

                <div className="space-y-2">
                  <Label htmlFor="confidence">Confidence Threshold</Label>
                  <Input
                    id="confidence"
                    data-testid="input-confidence"
                    type="number"
                    step="0.01"
                    min="0"
                    max="1"
                    value={formData.confidenceThreshold}
                    onChange={(e) => setFormData({ ...formData, confidenceThreshold: e.target.value })}
                    required
                  />
                </div>

                <div className="space-y-2">
                  <Label htmlFor="capital">Starting Capital ($)</Label>
                  <Input
                    id="capital"
                    data-testid="input-capital"
                    type="number"
                    min="1"
                    value={formData.startingCapital}
                    onChange={(e) => setFormData({ ...formData, startingCapital: e.target.value })}
                    required
                  />
                </div>

                <div className="space-y-3 border border-gray-200 dark:border-gray-700 rounded-lg p-4">
                  <Label className="text-base font-semibold">Position Sizing</Label>
                  
                  <RadioGroup
                    value={formData.allocationType}
                    onValueChange={(value: "fixed" | "custom") => 
                      setFormData({ ...formData, allocationType: value })
                    }
                  >
                    <div className="flex items-center space-x-2">
                      <RadioGroupItem value="fixed" id="allocation-fixed" data-testid="radio-allocation-fixed" />
                      <Label htmlFor="allocation-fixed" className="cursor-pointer font-normal">
                        Fixed Allocation (same % for all tickers)
                      </Label>
                    </div>
                    <div className="flex items-center space-x-2">
                      <RadioGroupItem value="custom" id="allocation-custom" data-testid="radio-allocation-custom" />
                      <Label htmlFor="allocation-custom" className="cursor-pointer font-normal">
                        Custom Allocation (set % for each ticker)
                      </Label>
                    </div>
                  </RadioGroup>

                  {formData.allocationType === "fixed" ? (
                    <div className="space-y-2 mt-3">
                      <Label htmlFor="allocation">Max Allocation per Position (%)</Label>
                      <Input
                        id="allocation"
                        data-testid="input-allocation"
                        type="number"
                        min="1"
                        max="100"
                        value={formData.maxAllocationPct}
                        onChange={(e) => setFormData({ ...formData, maxAllocationPct: e.target.value })}
                        required
                      />
                      <p className="text-xs text-gray-500 dark:text-gray-400">
                        Maximum percentage of available capital to allocate per position
                      </p>
                    </div>
                  ) : (
                    <div className="space-y-3 mt-3">
                      <p className="text-sm text-gray-600 dark:text-gray-400">
                        Set the maximum allocation percentage for each ticker symbol:
                      </p>
                      {formData.tickers.split(',').map(t => t.trim()).filter(Boolean).map((ticker) => (
                        <div key={ticker} className="flex items-center gap-2">
                          <Label className="w-20 font-mono font-semibold">{ticker}</Label>
                          <Input
                            type="number"
                            min="0.1"
                            max="100"
                            step="0.1"
                            placeholder="Allocation %"
                            value={formData.customAllocations[ticker] || ""}
                            onChange={(e) => setFormData({
                              ...formData,
                              customAllocations: {
                                ...formData.customAllocations,
                                [ticker]: e.target.value
                              }
                            })}
                            data-testid={`input-allocation-${ticker}`}
                            required
                          />
                          <span className="text-sm text-gray-500">%</span>
                        </div>
                      ))}
                      {formData.tickers.split(',').map(t => t.trim()).filter(Boolean).length === 0 && (
                        <p className="text-sm text-gray-500 dark:text-gray-400 italic">
                          Enter ticker symbols above to set custom allocations
                        </p>
                      )}
                    </div>
                  )}
                  
                  <div className="pt-3 mt-3 border-t border-gray-200 dark:border-gray-700">
                    <Label className="text-sm font-semibold mb-2 block">Allocation Mode</Label>
                    <RadioGroup
                      value={formData.allocationMode}
                      onValueChange={(value: "relative" | "absolute") => 
                        setFormData({ ...formData, allocationMode: value })
                      }
                    >
                      <div className="flex items-center space-x-2">
                        <RadioGroupItem value="relative" id="mode-relative" data-testid="radio-mode-relative" />
                        <div>
                          <Label htmlFor="mode-relative" className="cursor-pointer font-normal">
                            Relative (% recalculates based on current equity)
                          </Label>
                          <p className="text-xs text-gray-500 dark:text-gray-400 mt-0.5">
                            If equity drops to $500K, 20% = $100K per position
                          </p>
                        </div>
                      </div>
                      <div className="flex items-center space-x-2 mt-2">
                        <RadioGroupItem value="absolute" id="mode-absolute" data-testid="radio-mode-absolute" />
                        <div>
                          <Label htmlFor="mode-absolute" className="cursor-pointer font-normal">
                            Absolute (fixed $ from initial capital)
                          </Label>
                          <p className="text-xs text-gray-500 dark:text-gray-400 mt-0.5">
                            20% of initial $1M = $200K quota stays fixed forever
                          </p>
                        </div>
                      </div>
                    </RadioGroup>
                  </div>
                </div>
              </div>

              <div className="flex items-center space-x-2 pt-4 pb-2 border-t border-gray-200 dark:border-gray-700">
                <Switch
                  id="multipleBatch"
                  checked={formData.multipleBatch}
                  onCheckedChange={(checked) => setFormData({ ...formData, multipleBatch: checked })}
                  data-testid="switch-multiple-batch"
                />
                <div className="flex-1">
                  <Label htmlFor="multipleBatch" className="cursor-pointer font-semibold">
                    Multiple Batch Mode
                  </Label>
                  <p className="text-sm text-gray-600 dark:text-gray-300 mt-1">
                    When enabled, the system creates new positions every trading day (instead of waiting for holding periods to complete). 
                    Available capital is recalculated daily by subtracting funds tied up in active positions.
                  </p>
                  <p className="text-sm text-gray-500 dark:text-gray-400 mt-1">
                    <strong>Example:</strong> With 10% allocation per position, the system will create approximately 10 batches over 10 days, 
                    each following its own {formData.holdingPeriodDays || "N"}-day holding period. This creates overlapping positions.
                  </p>
                  {formData.multipleBatch && formData.maxAllocationPct === "100" && (
                    <p className="text-sm text-amber-600 dark:text-amber-400 mt-2 font-medium">
                      ⚠️ 100% allocation with Multiple Batch will use all capital on day 1 (same as single batch). 
                      Use a lower allocation (e.g., 10-25%) to create multiple batches.
                    </p>
                  )}
                </div>
              </div>

              {formData.multipleBatch && (
                <div className="flex items-center space-x-2 pt-4 pb-2 border-t border-gray-200 dark:border-gray-700">
                  <Switch
                    id="preventOverlappingPositions"
                    checked={formData.preventOverlappingPositions}
                    onCheckedChange={(checked) => setFormData({ ...formData, preventOverlappingPositions: checked })}
                    data-testid="switch-prevent-overlapping"
                  />
                  <div className="flex-1">
                    <Label htmlFor="preventOverlappingPositions" className="cursor-pointer font-semibold">
                      Prevent Overlapping Positions
                    </Label>
                    <p className="text-sm text-gray-600 dark:text-gray-300 mt-1">
                      Skip opening new positions for a ticker if you've already reached the maximum allocation for that ticker.
                    </p>
                    <p className="text-sm text-gray-500 dark:text-gray-400 mt-1">
                      <strong>Example:</strong> With 20% allocation, if AAPL already has $200,000 invested (out of $1,000,000 capital), 
                      skip buying more AAPL until the existing position closes, even if confidence is high on day 2.
                    </p>
                  </div>
                </div>
              )}

              <div className="pt-4 pb-2 border-t border-gray-200 dark:border-gray-700 space-y-4">
                <div className="flex items-center space-x-2">
                  <Switch
                    id="enableParallelProcessing"
                    checked={formData.enableParallelProcessing}
                    onCheckedChange={(checked) => setFormData({ ...formData, enableParallelProcessing: checked })}
                    data-testid="switch-parallel-processing"
                  />
                  <div className="flex-1">
                    <Label htmlFor="enableParallelProcessing" className="cursor-pointer font-semibold">
                      Parallel Processing (10-15x faster)
                    </Label>
                    <p className="text-sm text-gray-600 dark:text-gray-300 mt-1">
                      Enable multi-threaded processing for price fetching and predictions. Dramatically speeds up backtests.
                    </p>
                  </div>
                </div>

                {formData.enableParallelProcessing && (
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-4 ml-9 pl-4 border-l-2 border-blue-200 dark:border-blue-800">
                    <div className="space-y-2">
                      <Label htmlFor="priceWorkers">Price Workers</Label>
                      <Input
                        id="priceWorkers"
                        data-testid="input-price-workers"
                        type="number"
                        min="1"
                        max="50"
                        value={formData.priceWorkers}
                        onChange={(e) => setFormData({ ...formData, priceWorkers: e.target.value })}
                      />
                      <p className="text-xs text-gray-500 dark:text-gray-400">
                        Parallel threads for fetching price data (1-50)
                      </p>
                    </div>

                    <div className="space-y-2">
                      <Label htmlFor="predictionWorkers">Prediction Workers</Label>
                      <Input
                        id="predictionWorkers"
                        data-testid="input-prediction-workers"
                        type="number"
                        min="1"
                        max="50"
                        value={formData.predictionWorkers}
                        onChange={(e) => setFormData({ ...formData, predictionWorkers: e.target.value })}
                      />
                      <p className="text-xs text-gray-500 dark:text-gray-400">
                        Parallel threads for ML predictions (1-50)
                      </p>
                    </div>

                    <div className="space-y-2">
                      <Label htmlFor="predictionBatchSize">Batch Size</Label>
                      <Input
                        id="predictionBatchSize"
                        data-testid="input-prediction-batch-size"
                        type="number"
                        min="1"
                        max="100"
                        value={formData.predictionBatchSize}
                        onChange={(e) => setFormData({ ...formData, predictionBatchSize: e.target.value })}
                      />
                      <p className="text-xs text-gray-500 dark:text-gray-400">
                        Predictions per batch (1-100)
                      </p>
                    </div>
                  </div>
                )}
              </div>

              <div className="flex gap-2 justify-end pt-4">
                <Button 
                  type="button" 
                  variant="outline" 
                  onClick={() => setShowForm(false)}
                  data-testid="button-cancel"
                >
                  Cancel
                </Button>
                <Button 
                  type="submit" 
                  disabled={isRunning}
                  data-testid="button-run-backtest"
                >
                  {isRunning && <Loader2 className="w-4 h-4 mr-2 animate-spin" />}
                  Run Backtest
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      {isLoading ? (
        <div className="flex justify-center py-12">
          <Loader2 className="w-8 h-8 animate-spin text-gray-400" />
        </div>
      ) : backtests.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center">
            <Activity className="w-12 h-12 mx-auto text-gray-400 mb-4" />
            <h3 className="text-lg font-semibold text-gray-900 dark:text-white mb-2">
              No backtests yet
            </h3>
            <p className="text-gray-600 dark:text-gray-400 mb-4">
              Start your first backtest to evaluate model performance on historical data
            </p>
            <Button onClick={() => setShowForm(true)} data-testid="button-create-first">
              Create First Backtest
            </Button>
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-4">
          {backtests.map((backtest) => (
            <div key={backtest.id} className="relative">
              <Link href={`/backtests/${backtest.id}`}>
                <Card className="hover:shadow-md transition-shadow cursor-pointer" data-testid={`card-backtest-${backtest.id}`}>
                  <CardHeader>
                    <div className="flex items-start justify-between">
                      <div className="flex-1">
                        <CardTitle className="text-xl">{backtest.name}</CardTitle>
                        <CardDescription className="mt-1">
                          {(backtest as any).modelName} ({(backtest as any).lookbackDays}-day) • {backtest.fromDate} to {backtest.toDate}
                        </CardDescription>
                      </div>
                      <div className="flex items-center gap-2">
                        <div className="flex flex-col items-end gap-2">
                          {backtest.status === "running" && (
                            <span className="px-3 py-1 bg-blue-100 dark:bg-blue-900 text-blue-700 dark:text-blue-300 text-sm rounded-full flex items-center gap-1">
                              <Loader2 className="w-3 h-3 animate-spin" />
                              Running
                            </span>
                          )}
                          {backtest.status === "completed" && backtest.totalReturnPct !== null && (
                            <span 
                              className={`px-3 py-1 text-sm font-semibold rounded-full flex items-center gap-1 ${
                                Number(backtest.totalReturnPct) >= 0 
                                  ? "bg-green-100 dark:bg-green-900 text-green-700 dark:text-green-300" 
                                  : "bg-red-100 dark:bg-red-900 text-red-700 dark:text-red-300"
                              }`}
                            >
                              {Number(backtest.totalReturnPct) >= 0 ? (
                                <TrendingUp className="w-3 h-3" />
                              ) : (
                                <TrendingDown className="w-3 h-3" />
                              )}
                              {Number(backtest.totalReturnPct) >= 0 ? "+" : ""}{Number(backtest.totalReturnPct).toFixed(2)}%
                            </span>
                          )}
                          {backtest.status === "failed" && (
                            <span className="px-3 py-1 bg-red-100 dark:bg-red-900 text-red-700 dark:text-red-300 text-sm rounded-full">
                              Failed
                            </span>
                          )}
                        </div>
                        <Button
                          variant="ghost"
                          size="icon"
                          className="h-8 w-8 text-gray-500 hover:text-red-600 hover:bg-red-50 dark:hover:bg-red-900/20"
                          onClick={(e) => handleDeleteClick(e, backtest.id)}
                          data-testid={`button-delete-backtest-${backtest.id}`}
                        >
                          <Trash2 className="w-4 h-4" />
                        </Button>
                      </div>
                    </div>
                </CardHeader>
                {backtest.status === "running" && (
                  <CardContent className="pt-0">
                    <BacktestProgress backtestId={backtest.id} />
                  </CardContent>
                )}
                {backtest.status === "completed" && (
                  <CardContent>
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-sm">
                      <div>
                        <p className="text-gray-600 dark:text-gray-400">Total Return</p>
                        <p className={`font-semibold ${
                          Number(backtest.totalReturn || 0) >= 0 
                            ? "text-green-600 dark:text-green-400" 
                            : "text-red-600 dark:text-red-400"
                        }`}>
                          ${Number(backtest.totalReturn).toFixed(2)}
                        </p>
                      </div>
                      <div>
                        <p className="text-gray-600 dark:text-gray-400">Win Rate</p>
                        <p className="font-semibold text-gray-900 dark:text-white">
                          {Number(backtest.winRate).toFixed(1)}%
                        </p>
                      </div>
                      <div>
                        <p className="text-gray-600 dark:text-gray-400">Total Trades</p>
                        <p className="font-semibold text-gray-900 dark:text-white">
                          {backtest.totalTrades}
                        </p>
                      </div>
                      <div>
                        <p className="text-gray-600 dark:text-gray-400">Strategy</p>
                        <p className="font-semibold text-gray-900 dark:text-white capitalize">
                          {backtest.strategyType?.replace('_', '/')}
                        </p>
                      </div>
                    </div>
                  </CardContent>
                )}
              </Card>
            </Link>
            </div>
          ))}
        </div>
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
              onClick={handleDeleteConfirm}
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
