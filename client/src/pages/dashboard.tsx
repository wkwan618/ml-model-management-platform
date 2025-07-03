import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Sidebar from "@/components/sidebar";
import UploadZone from "@/components/upload-zone";
import ModelCard from "@/components/model-card";
import ApiTester from "@/components/api-tester";
import ChartTester from "@/components/chart-tester";
import { Card, CardContent } from "@/components/ui/card";
import { Brain, Box, CheckCircle, TrendingUp, HardDrive } from "lucide-react";
import type { Model } from "@shared/schema";

interface Stats {
  totalModels: number;
  activeModels: number;
  apiCalls: number;
  storageUsed: number;
}

function formatFileSize(bytes: number): string {
  if (bytes === 0) return '0 B';
  const k = 1024;
  const sizes = ['B', 'KB', 'MB', 'GB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
}

export default function Dashboard() {
  const [activeTab, setActiveTab] = useState("dashboard");

  const { data: modelsData, isLoading: modelsLoading } = useQuery<{ models: Model[] }>({
    queryKey: ["/api/models"],
  });

  const { data: statsData, isLoading: statsLoading } = useQuery<{ stats: Stats }>({
    queryKey: ["/api/stats"],
    refetchInterval: 5000, // Refresh every 5 seconds
  });

  const models = modelsData?.models || [];
  const stats = statsData?.stats || { totalModels: 0, activeModels: 0, apiCalls: 0, storageUsed: 0 };

  return (
    <div className="min-h-screen flex bg-gray-50">
      <Sidebar activeTab={activeTab} onTabChange={setActiveTab} />
      
      <div className="flex-1 flex flex-col">
        {/* Header */}
        <header className="bg-white border-b border-gray-200 px-6 py-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-2xl font-bold text-gray-900">Model Management Dashboard</h2>
              <p className="text-sm text-gray-500">Upload and manage your financial analysis models</p>
            </div>
            <div className="flex items-center space-x-4">
              <div className="flex items-center space-x-2 bg-green-50 text-green-700 px-3 py-1 rounded-full">
                <div className="w-2 h-2 bg-green-400 rounded-full"></div>
                <span className="text-sm font-medium">System Healthy</span>
              </div>
            </div>
          </div>
        </header>

        {/* Main Content */}
        <main className="flex-1 p-6 overflow-auto">
          {activeTab === "dashboard" && (
            <>
              {/* Upload Section */}
              <div className="mb-8">
                <h3 className="text-lg font-semibold text-gray-900 mb-4">Upload New Model</h3>
                <UploadZone />
              </div>

              {/* Stats */}
              <div className="grid grid-cols-1 md:grid-cols-4 gap-6 mb-8">
                <Card>
                  <CardContent className="p-6">
                    <div className="flex items-center justify-between">
                      <div>
                        <p className="text-sm font-medium text-gray-500">Total Models</p>
                        <p className="text-2xl font-bold text-gray-900">
                          {statsLoading ? "..." : stats.totalModels}
                        </p>
                      </div>
                      <div className="w-12 h-12 bg-blue-50 rounded-lg flex items-center justify-center">
                        <Box className="text-primary text-xl" />
                      </div>
                    </div>
                  </CardContent>
                </Card>

                <Card>
                  <CardContent className="p-6">
                    <div className="flex items-center justify-between">
                      <div>
                        <p className="text-sm font-medium text-gray-500">Active Models</p>
                        <p className="text-2xl font-bold text-success">
                          {statsLoading ? "..." : stats.activeModels}
                        </p>
                      </div>
                      <div className="w-12 h-12 bg-green-50 rounded-lg flex items-center justify-center">
                        <CheckCircle className="text-success text-xl" />
                      </div>
                    </div>
                  </CardContent>
                </Card>

                <Card>
                  <CardContent className="p-6">
                    <div className="flex items-center justify-between">
                      <div>
                        <p className="text-sm font-medium text-gray-500">API Calls Today</p>
                        <p className="text-2xl font-bold text-gray-900">
                          {statsLoading ? "..." : stats.apiCalls.toLocaleString()}
                        </p>
                      </div>
                      <div className="w-12 h-12 bg-purple-50 rounded-lg flex items-center justify-center">
                        <TrendingUp className="text-purple-500 text-xl" />
                      </div>
                    </div>
                  </CardContent>
                </Card>

                <Card>
                  <CardContent className="p-6">
                    <div className="flex items-center justify-between">
                      <div>
                        <p className="text-sm font-medium text-gray-500">Storage Used</p>
                        <p className="text-2xl font-bold text-gray-900">
                          {statsLoading ? "..." : formatFileSize(stats.storageUsed)}
                        </p>
                      </div>
                      <div className="w-12 h-12 bg-orange-50 rounded-lg flex items-center justify-center">
                        <HardDrive className="text-orange-500 text-xl" />
                      </div>
                    </div>
                  </CardContent>
                </Card>
              </div>

              {/* Models Grid */}
              <Card>
                <div className="px-6 py-4 border-b border-gray-200">
                  <h3 className="text-lg font-semibold text-gray-900">Your Models</h3>
                  <p className="text-sm text-gray-500 mt-1">Models organized by type (5-day, 20-day, 60-day)</p>
                </div>
                <CardContent className="p-6">
                  {modelsLoading ? (
                    <div className="flex items-center justify-center py-12">
                      <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary"></div>
                    </div>
                  ) : models.length === 0 ? (
                    <div className="text-center py-12">
                      <Brain className="mx-auto h-12 w-12 text-gray-400 mb-4" />
                      <h3 className="text-lg font-medium text-gray-900 mb-2">No models uploaded yet</h3>
                      <p className="text-gray-500">Upload your first PyTorch model to get started</p>
                    </div>
                  ) : (
                    <div className="space-y-8">
                      {/* Group models by lookback days */}
                      {[5, 20, 60].map((lookbackDays) => {
                        const typeModels = models.filter(m => m.lookbackDays === lookbackDays);
                        if (typeModels.length === 0) return null;
                        
                        return (
                          <div key={lookbackDays} className="space-y-4">
                            <div className="flex items-center space-x-3">
                              <h4 className="text-lg font-semibold text-gray-900">
                                {lookbackDays}-Day Models
                              </h4>
                              <span className="bg-gray-100 text-gray-700 px-2 py-1 rounded-md text-sm">
                                {typeModels.length} model{typeModels.length !== 1 ? 's' : ''}
                              </span>
                              {typeModels.some(m => m.isMainModel) && (
                                <span className="bg-blue-100 text-blue-800 px-2 py-1 rounded-md text-xs font-medium">
                                  Main Active
                                </span>
                              )}
                            </div>
                            <div className="grid grid-cols-1 lg:grid-cols-2 xl:grid-cols-3 gap-6">
                              {typeModels.map((model) => (
                                <ModelCard key={model.id} model={model} />
                              ))}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </CardContent>
              </Card>
            </>
          )}

          {activeTab === "api-testing" && <ApiTester models={models} />}
          
          {activeTab === "chart-testing" && <ChartTester />}

          {activeTab === "models" && (
            <Card>
              <div className="px-6 py-4 border-b border-gray-200">
                <h3 className="text-lg font-semibold text-gray-900">All Models</h3>
              </div>
              <CardContent className="p-6">
                {modelsLoading ? (
                  <div className="flex items-center justify-center py-12">
                    <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary"></div>
                  </div>
                ) : models.length === 0 ? (
                  <div className="text-center py-12">
                    <Brain className="mx-auto h-12 w-12 text-gray-400 mb-4" />
                    <h3 className="text-lg font-medium text-gray-900 mb-2">No models available</h3>
                    <p className="text-gray-500">Upload your first PyTorch model to get started</p>
                  </div>
                ) : (
                  <div className="grid grid-cols-1 lg:grid-cols-2 xl:grid-cols-3 gap-6">
                    {models.map((model) => (
                      <ModelCard key={model.id} model={model} />
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          )}

          {activeTab === "documentation" && (
            <Card>
              <div className="px-6 py-4 border-b border-gray-200">
                <h3 className="text-lg font-semibold text-gray-900">API Documentation</h3>
                <p className="text-sm text-gray-500">RESTful API endpoints for model management and inference</p>
              </div>
              <CardContent className="p-6">
                <div className="space-y-6">
                  <div className="border border-gray-200 rounded-lg">
                    <div className="px-4 py-3 bg-gray-50 border-b border-gray-200 flex items-center justify-between">
                      <div className="flex items-center space-x-3">
                        <span className="bg-green-100 text-green-800 px-2 py-1 rounded text-xs font-medium">POST</span>
                        <code className="text-gray-900 font-mono">/api/predict/{model_id}</code>
                      </div>
                      <span className="text-sm text-gray-500">Make prediction</span>
                    </div>
                    <div className="p-4">
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                        <div>
                          <h5 className="font-medium text-gray-900 mb-2">Request Example</h5>
                          <div className="bg-gray-50 border border-gray-200 rounded p-3 font-mono text-sm">
                            <pre>{`curl -X POST \\
  "/api/predict" \\
  -H "Content-Type: application/json" \\
  -d '{
    "ticker": "SPY",
    "asOfDate": "2024-01-15",
    "lookbackDays": "20"
  }'`}</pre>
                          </div>
                        </div>
                        <div>
                          <h5 className="font-medium text-gray-900 mb-2">Response Example</h5>
                          <div className="bg-gray-50 border border-gray-200 rounded p-3 font-mono text-sm">
                            <pre>{`{
  "prediction": "up",
  "confidence": 0.847,
  "model_id": 1,
  "model_name": "SPY 20-Day CNN v2",
  "processing_time": 0.234,
  "lookback_days": 20,
  "ticker": "SPY",
  "as_of_date": "2024-01-15",
  "prediction_id": 42
}`}</pre>
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="border border-gray-200 rounded-lg">
                    <div className="px-4 py-3 bg-gray-50 border-b border-gray-200 flex items-center justify-between">
                      <div className="flex items-center space-x-3">
                        <span className="bg-blue-100 text-blue-800 px-2 py-1 rounded text-xs font-medium">GET</span>
                        <code className="text-gray-900 font-mono">/api/models</code>
                      </div>
                      <span className="text-sm text-gray-500">List all models</span>
                    </div>
                    <div className="p-4">
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                        <div>
                          <h5 className="font-medium text-gray-900 mb-2">Request Example</h5>
                          <div className="bg-gray-50 border border-gray-200 rounded p-3 font-mono text-sm">
                            <pre>{`curl -X GET "/api/models"`}</pre>
                          </div>
                        </div>
                        <div>
                          <h5 className="font-medium text-gray-900 mb-2">Response Example</h5>
                          <div className="bg-gray-50 border border-gray-200 rounded p-3 font-mono text-sm">
                            <pre>{`{
  "models": [
    {
      "id": 1,
      "name": "SPY_CNN_v2.pth",
      "status": "ready",
      "inputSize": "64x60"
    }
  ]
}`}</pre>
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </CardContent>
            </Card>
          )}
        </main>
      </div>
    </div>
  );
}
