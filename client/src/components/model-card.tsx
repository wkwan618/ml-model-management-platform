import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { format } from "date-fns";
import { 
  TrendingUp, 
  Eye, 
  Trash2, 
  Play, 
  Clock, 
  AlertTriangle,
  RotateCcw,
  BarChart3
} from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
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
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { useToast } from "@/hooks/use-toast";
import { apiRequest } from "@/lib/queryClient";
import type { Model } from "@shared/schema";

interface ModelCardProps {
  model: Model;
}

function formatFileSize(bytes: number): string {
  if (bytes === 0) return '0 B';
  const k = 1024;
  const sizes = ['B', 'KB', 'MB', 'GB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
}

function getStatusIcon(status: string) {
  switch (status) {
    case "ready":
      return <TrendingUp className="text-success text-lg" />;
    case "loading":
      return <Clock className="text-warning text-lg animate-spin" />;
    case "error":
      return <AlertTriangle className="text-error text-lg" />;
    default:
      return <Clock className="text-gray-400 text-lg" />;
  }
}

function getStatusBadge(status: string) {
  switch (status) {
    case "ready":
      return <Badge className="bg-success text-white">Ready</Badge>;
    case "loading":
      return <Badge className="bg-warning text-white">Loading</Badge>;
    case "error":
      return <Badge className="bg-error text-white">Error</Badge>;
    default:
      return <Badge variant="secondary">{status}</Badge>;
  }
}

export default function ModelCard({ model }: ModelCardProps) {
  const [showDeleteDialog, setShowDeleteDialog] = useState(false);
  const [showTickerStatsDialog, setShowTickerStatsDialog] = useState(false);
  const { toast } = useToast();
  const queryClient = useQueryClient();

  // Fetch aggregated ticker stats when dialog is open
  const { data: tickerStatsData, isLoading: tickerStatsLoading } = useQuery<{
    modelId: number;
    modelName: string;
    totalBacktests: number;
    backtestsWithTrades: number;
    tickerStats: Record<string, {
      totalBacktests: number;
      totalTrades: number;
      winningTrades: number;
      losingTrades: number;
      winRate: number;
      totalPnL: number;
      totalPnLPct: number;
      avgPnL: number;
      bestTrade: number | null;
      worstTrade: number | null;
    }>;
  }>({
    queryKey: [`/api/models/${model.id}/ticker-stats`],
    enabled: showTickerStatsDialog,
  });

  const getLookbackDaysLabel = (days?: number) => {
    if (!days) return "Unknown";
    return `${days}-Day Model`;
  };

  const deleteMutation = useMutation({
    mutationFn: async (id: number) => {
      await apiRequest("DELETE", `/api/models/${id}`);
    },
    onSuccess: () => {
      toast({
        title: "Model deleted",
        description: "The model has been successfully deleted.",
      });
      queryClient.invalidateQueries({ queryKey: ["/api/models"] });
      queryClient.invalidateQueries({ queryKey: ["/api/stats"] });
    },
    onError: (error: Error) => {
      toast({
        title: "Delete failed",
        description: error.message,
        variant: "destructive",
      });
    },
  });

  const handleDelete = () => {
    deleteMutation.mutate(model.id);
    setShowDeleteDialog(false);
  };

  const handleTest = () => {
    // This would typically open a testing modal or navigate to the API testing page
    toast({
      title: "Testing feature",
      description: "Model testing interface would open here.",
    });
  };

  const handleView = () => {
    // This would typically show model details in a modal or separate page
    toast({
      title: "Model details",
      description: "Model details view would open here.",
    });
  };

  const isReady = model.status === "ready";
  const isLoading = model.status === "loading";
  const isError = model.status === "error";

  return (
    <Card className="hover:shadow-md transition-shadow">
      <CardContent className="p-6">
        <div className="flex items-start justify-between mb-4">
          <div className="flex items-center space-x-3">
            <div className={`w-10 h-10 rounded-lg flex items-center justify-center ${
              isReady ? "bg-green-100" : 
              isLoading ? "bg-orange-100" : 
              isError ? "bg-red-100" : "bg-gray-100"
            }`}>
              {getStatusIcon(model.status)}
            </div>
            <div className="flex-1 min-w-0">
              <div className="flex items-center space-x-2">
                <h4 className="font-semibold text-gray-900 truncate">{model.name}</h4>
                {model.isMainModel && (
                  <Badge className="bg-blue-100 text-blue-800 text-xs">Main</Badge>
                )}
              </div>
              <p className="text-sm text-gray-500 truncate">{model.description || "No description"}</p>
              <p className="text-xs text-gray-400 mt-1">{getLookbackDaysLabel(model.lookbackDays)}</p>
            </div>
          </div>
          {getStatusBadge(model.status)}
        </div>
        
        <div className="space-y-2 mb-4">
          <div className="flex justify-between text-sm">
            <span className="text-gray-500">Input Size:</span>
            <span className="text-gray-900">{model.inputSize || "Unknown"}</span>
          </div>
          <div className="flex justify-between text-sm">
            <span className="text-gray-500">Model Size:</span>
            <span className="text-gray-900">{formatFileSize(model.fileSize || 0)}</span>
          </div>
          <div className="flex justify-between text-sm">
            <span className="text-gray-500">Created:</span>
            <span className="text-gray-900">{format(new Date(model.createdAt), "MMM d, yyyy")}</span>
          </div>
          <div className="flex justify-between text-sm">
            <span className="text-gray-500">API Calls:</span>
            <span className="text-gray-900">{model.apiCalls || 0}</span>
          </div>
          {isError && model.errorMessage && (
            <div className="flex justify-between text-sm">
              <span className="text-gray-500">Error:</span>
              <span className="text-error text-xs truncate">{model.errorMessage}</span>
            </div>
          )}
        </div>
        
        <div className="flex space-x-2">
          {isReady && (
            <Button 
              onClick={handleTest}
              className="flex-1 bg-primary text-white hover:bg-blue-700"
              size="sm"
            >
              <Play className="w-4 h-4 mr-1" />
              Test
            </Button>
          )}
          
          {isLoading && (
            <Button 
              disabled
              className="flex-1 bg-gray-300 text-gray-500 cursor-not-allowed"
              size="sm"
            >
              <Clock className="w-4 h-4 mr-1" />
              Loading...
            </Button>
          )}
          
          {isError && (
            <Button 
              onClick={handleTest}
              variant="outline"
              className="flex-1"
              size="sm"
            >
              <RotateCcw className="w-4 h-4 mr-1" />
              Retry
            </Button>
          )}

          <Button 
            onClick={handleView}
            variant="outline"
            size="sm"
            title="View details"
          >
            <Eye className="w-4 h-4" />
          </Button>

          <Dialog open={showTickerStatsDialog} onOpenChange={setShowTickerStatsDialog}>
            <DialogTrigger asChild>
              <Button 
                variant="outline"
                size="sm"
                title="View ticker statistics"
                data-testid={`button-ticker-stats-${model.id}`}
              >
                <BarChart3 className="w-4 h-4" />
              </Button>
            </DialogTrigger>
            <DialogContent className="max-w-4xl max-h-[80vh] overflow-y-auto">
              <DialogHeader>
                <DialogTitle>Ticker Performance Statistics</DialogTitle>
                <DialogDescription>
                  Aggregated performance across all backtests for {model.name}
                </DialogDescription>
              </DialogHeader>
              {tickerStatsLoading ? (
                <div className="flex items-center justify-center py-12">
                  <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary"></div>
                </div>
              ) : !tickerStatsData || Object.keys(tickerStatsData.tickerStats).length === 0 ? (
                <div className="text-center py-12 text-gray-600 dark:text-gray-400">
                  <BarChart3 className="mx-auto h-12 w-12 text-gray-400 mb-4" />
                  <p>No ticker statistics available yet.</p>
                  <p className="text-sm">Run backtests with this model to see ticker performance.</p>
                </div>
              ) : (
                <div>
                  <div className="mb-4 p-3 bg-blue-50 dark:bg-blue-900/30 rounded text-sm text-blue-800 dark:text-blue-200">
                    Showing stats from {tickerStatsData.backtestsWithTrades} of {tickerStatsData.totalBacktests} completed backtests ({tickerStatsData.totalBacktests - tickerStatsData.backtestsWithTrades} backtests have no trades)
                  </div>
                  <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="border-b border-gray-200 dark:border-gray-700">
                      <tr className="text-left">
                        <th className="pb-2 px-3 font-semibold text-gray-900 dark:text-white">Ticker</th>
                        <th className="pb-2 px-3 font-semibold text-gray-900 dark:text-white text-right">Backtests</th>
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
                      {Object.entries(tickerStatsData.tickerStats)
                        .sort(([, a], [, b]) => (b.totalPnL || 0) - (a.totalPnL || 0))
                        .map(([ticker, stats]) => (
                          <tr key={ticker} className="border-b border-gray-100 dark:border-gray-800 hover:bg-gray-50 dark:hover:bg-gray-800/50" data-testid={`row-model-ticker-${ticker}`}>
                            <td className="py-2 px-3 font-semibold text-gray-900 dark:text-white">{ticker}</td>
                            <td className="py-2 px-3 text-right text-gray-700 dark:text-gray-300">{stats.totalBacktests}</td>
                            <td className="py-2 px-3 text-right text-gray-700 dark:text-gray-300">{stats.totalTrades}</td>
                            <td className="py-2 px-3 text-right">
                              <span className={`font-medium ${
                                stats.winRate >= 50
                                  ? 'text-green-600 dark:text-green-400'
                                  : 'text-red-600 dark:text-red-400'
                              }`}>
                                {stats.winRate.toFixed(1)}%
                              </span>
                            </td>
                            <td className="py-2 px-3 text-right">
                              <span className={`font-semibold ${
                                stats.totalPnL >= 0
                                  ? 'text-green-600 dark:text-green-400'
                                  : 'text-red-600 dark:text-red-400'
                              }`}>
                                {stats.totalPnL >= 0 ? '+' : ''}${stats.totalPnL.toFixed(2)}
                              </span>
                            </td>
                            <td className="py-2 px-3 text-right">
                              <span className={`font-semibold ${
                                stats.totalPnLPct >= 0
                                  ? 'text-green-600 dark:text-green-400'
                                  : 'text-red-600 dark:text-red-400'
                              }`}>
                                {stats.totalPnLPct >= 0 ? '+' : ''}{stats.totalPnLPct.toFixed(2)}%
                              </span>
                            </td>
                            <td className="py-2 px-3 text-right">
                              <span className={`font-medium ${
                                stats.avgPnL >= 0
                                  ? 'text-green-600 dark:text-green-400'
                                  : 'text-red-600 dark:text-red-400'
                              }`}>
                                {stats.avgPnL >= 0 ? '+' : ''}${stats.avgPnL.toFixed(2)}
                              </span>
                            </td>
                            <td className="py-2 px-3 text-right">
                              <span className="font-medium text-green-600 dark:text-green-400">
                                {stats.bestTrade !== null ? `+$${stats.bestTrade.toFixed(2)}` : '-'}
                              </span>
                            </td>
                            <td className="py-2 px-3 text-right">
                              <span className="font-medium text-red-600 dark:text-red-400">
                                {stats.worstTrade !== null ? `$${stats.worstTrade.toFixed(2)}` : '-'}
                              </span>
                            </td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                  </div>
                </div>
              )}
            </DialogContent>
          </Dialog>

          <AlertDialog open={showDeleteDialog} onOpenChange={setShowDeleteDialog}>
            <AlertDialogTrigger asChild>
              <Button 
                variant="outline"
                size="sm"
                className="hover:bg-red-50 hover:border-red-300"
                title="Delete model"
              >
                <Trash2 className="w-4 h-4 text-error" />
              </Button>
            </AlertDialogTrigger>
            <AlertDialogContent className="sm:max-w-[425px]">
              <AlertDialogHeader>
                <AlertDialogTitle className="text-lg font-semibold text-gray-900">
                  Delete Model
                </AlertDialogTitle>
                <AlertDialogDescription className="text-gray-600">
                  Are you sure you want to delete <span className="font-medium">"{model.name}"</span>? 
                  This action cannot be undone and will permanently remove the model from your account.
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter className="flex space-x-2">
                <AlertDialogCancel className="flex-1">
                  Cancel
                </AlertDialogCancel>
                <AlertDialogAction 
                  onClick={handleDelete}
                  className="flex-1 bg-red-600 text-white hover:bg-red-700 focus:ring-red-500"
                  disabled={deleteMutation.isPending}
                >
                  {deleteMutation.isPending ? (
                    <>
                      <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-white mr-2"></div>
                      Deleting...
                    </>
                  ) : (
                    "Delete Model"
                  )}
                </AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
        </div>
      </CardContent>
    </Card>
  );
}
