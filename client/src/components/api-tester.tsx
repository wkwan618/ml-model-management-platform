import React, { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useToast } from "@/hooks/use-toast";
import { TrendingUp, CheckCircle, XCircle } from "lucide-react";
import { Model } from "@shared/schema";
import { apiRequest } from "@/lib/queryClient";

interface ApiTesterProps {
  models: Model[];
}

interface TestState {
  ticker: string;
  asOfDate: string;
  lookbackDays: string;
  testing: boolean;
  response: any;
  error: string | null;
}

export default function ApiTester({ models }: ApiTesterProps) {
  const [testState, setTestState] = useState<TestState>({
    ticker: "SPY",
    asOfDate: new Date().toISOString().split('T')[0], // Today's date
    lookbackDays: "20",
    testing: false,
    response: null,
    error: null,
  });

  const { toast } = useToast();

  const testMutation = useMutation({
    mutationFn: async (data: { ticker: string; asOfDate: string; lookbackDays: string }) => {
      return await apiRequest("POST", `/api/predict`, {
        ticker: data.ticker,
        asOfDate: data.asOfDate,
        lookbackDays: data.lookbackDays,
      });
    },
    onSuccess: (data) => {
      setTestState(prev => ({ ...prev, response: data, error: null, testing: false }));
      toast({
        title: "Prediction successful",
        description: `Model predicted: ${data.prediction} (${(data.confidence * 100).toFixed(1)}% confidence)`,
      });
    },
    onError: (error: Error) => {
      setTestState(prev => ({ ...prev, error: error.message, response: null, testing: false }));
      toast({
        title: "Prediction failed",
        description: error.message,
        variant: "destructive",
      });
    },
  });

  const handleTest = async () => {
    if (!testState.ticker.trim()) {
      setTestState(prev => ({ ...prev, error: 'Please enter a ticker symbol.' }));
      return;
    }

    if (!testState.asOfDate) {
      setTestState(prev => ({ ...prev, error: 'Please select a date.' }));
      return;
    }

    setTestState(prev => ({ ...prev, testing: true, error: null, response: null }));
    
    testMutation.mutate({
      ticker: testState.ticker.toUpperCase(),
      asOfDate: testState.asOfDate,
      lookbackDays: testState.lookbackDays,
    });
  };

  return (
    <Card>
      <div className="px-6 py-4 border-b border-gray-200">
        <h3 className="text-lg font-semibold text-gray-900">API Testing Interface</h3>
        <p className="text-sm text-gray-500">Test predictions using stock ticker symbols and dates</p>
      </div>
      
      <CardContent className="p-6">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
          {/* Request Configuration */}
          <div>
            <h4 className="font-medium text-gray-900 mb-4">Request Configuration</h4>
            
            <div className="space-y-4">
              <div>
                <Label className="text-sm font-medium text-gray-700 mb-2">Stock Ticker</Label>
                <Input
                  type="text"
                  placeholder="e.g., SPY, AAPL, TSLA"
                  value={testState.ticker}
                  onChange={(e) => setTestState(prev => ({ ...prev, ticker: e.target.value.toUpperCase() }))}
                  className="uppercase"
                />
                <p className="text-xs text-gray-500 mt-1">Enter the stock symbol you want to analyze</p>
              </div>
              
              <div>
                <Label className="text-sm font-medium text-gray-700 mb-2">As Of Date</Label>
                <Input
                  type="date"
                  value={testState.asOfDate}
                  onChange={(e) => setTestState(prev => ({ ...prev, asOfDate: e.target.value }))}
                  max={new Date().toISOString().split('T')[0]} // Can't select future dates
                />
                <p className="text-xs text-gray-500 mt-1">Date for which to make the prediction</p>
              </div>
              
              <div>
                <Label className="text-sm font-medium text-gray-700 mb-2">Model Type (Lookback Days)</Label>
                <Select 
                  value={testState.lookbackDays} 
                  onValueChange={(value) => setTestState(prev => ({ ...prev, lookbackDays: value }))}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="5">5-Day Model</SelectItem>
                    <SelectItem value="20">20-Day Model</SelectItem>
                    <SelectItem value="60">60-Day Model</SelectItem>
                  </SelectContent>
                </Select>
                <p className="text-xs text-gray-500 mt-1">System automatically routes to the main model for the selected type</p>
              </div>
              
              <Button
                onClick={handleTest}
                disabled={testState.testing || !testState.ticker.trim() || !testState.asOfDate}
                className="w-full"
              >
                {testState.testing ? "Generating Chart & Running Prediction..." : "Run Prediction"}
              </Button>
            </div>
          </div>

          {/* Results Display */}
          <div>
            <h4 className="font-medium text-gray-900 mb-4">Test Results</h4>
            
            {testState.testing ? (
              <div className="flex items-center justify-center py-12 bg-gray-50 rounded-lg">
                <div className="text-center">
                  <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary mx-auto mb-4"></div>
                  <p className="text-sm text-gray-500">Fetching price data and generating chart...</p>
                  <p className="text-xs text-gray-400 mt-1">This may take a few seconds</p>
                </div>
              </div>
            ) : testState.error ? (
              <div className="bg-red-50 border border-red-200 rounded-lg p-4">
                <div className="flex items-start space-x-3">
                  <XCircle className="text-red-500 mt-0.5" />
                  <div>
                    <h5 className="font-medium text-red-800">Prediction Failed</h5>
                    <p className="text-sm text-red-600 mt-1">{testState.error}</p>
                  </div>
                </div>
              </div>
            ) : testState.response ? (
              <div className="bg-green-50 border border-green-200 rounded-lg p-4">
                <div className="flex items-start space-x-3">
                  <CheckCircle className="text-green-500 mt-0.5" />
                  <div className="flex-1">
                    <h5 className="font-medium text-green-800">Prediction Successful</h5>
                    <div className="mt-3 space-y-2">
                      <div className="flex justify-between text-sm">
                        <span className="text-gray-600">Ticker:</span>
                        <span className="font-medium text-gray-900">
                          {testState.response.ticker || 'N/A'}
                        </span>
                      </div>
                      <div className="flex justify-between text-sm">
                        <span className="text-gray-600">As Of Date:</span>
                        <span className="font-medium text-gray-900">
                          {testState.response.as_of_date || 'N/A'}
                        </span>
                      </div>
                      <div className="flex justify-between text-sm">
                        <span className="text-gray-600">Prediction:</span>
                        <span className={`font-medium capitalize ${testState.response.prediction === 'up' ? 'text-green-600' : 'text-red-600'}`}>
                          {testState.response.prediction || 'N/A'}
                        </span>
                      </div>
                      <div className="flex justify-between text-sm">
                        <span className="text-gray-600">Confidence:</span>
                        <span className="font-medium text-gray-900">
                          {testState.response.confidence ? `${(testState.response.confidence * 100).toFixed(1)}%` : 'N/A'}
                        </span>
                      </div>
                      <div className="flex justify-between text-sm">
                        <span className="text-gray-600">Processing Time:</span>
                        <span className="font-medium text-gray-900">
                          {testState.response.processing_time ? `${testState.response.processing_time.toFixed(2)}s` : 'N/A'}
                        </span>
                      </div>
                      <div className="flex justify-between text-sm">
                        <span className="text-gray-600">Model:</span>
                        <span className="font-medium text-gray-900">
                          {testState.response.model_name || `ID: ${testState.response.model_id}` || 'N/A'}
                        </span>
                      </div>
                      <div className="flex justify-between text-sm">
                        <span className="text-gray-600">Lookback Period:</span>
                        <span className="font-medium text-gray-900">
                          {testState.response.lookback_days ? `${testState.response.lookback_days} days` : 'N/A'}
                        </span>
                      </div>
                      <div className="flex justify-between text-sm">
                        <span className="text-gray-600">Closing Prices:</span>
                        <span className="font-medium text-gray-900 font-mono text-xs">
                          {testState.response.closing_prices ? 
                            testState.response.closing_prices.map((price: number) => `$${price.toFixed(2)}`).join(', ') : 
                            'N/A'
                          }
                        </span>
                      </div>
                    </div>
                    
                    {/* Trading Dates and Closing Prices */}
                    {testState.response.trading_dates && testState.response.closing_prices && (
                      <div className="mt-4">
                        <h6 className="text-sm font-medium text-gray-700 mb-3">Trading Data</h6>
                        <div className="bg-white border rounded-lg p-3">
                          <div className="space-y-2">
                            {testState.response.trading_dates.map((date: string, index: number) => (
                              <div key={date} className="flex justify-between items-center py-1 px-2 bg-gray-50 rounded">
                                <span className="text-sm text-gray-600 font-mono">{date}</span>
                                <span className="text-sm font-medium text-gray-900">
                                  ${testState.response.closing_prices[index]?.toFixed(2) || 'N/A'}
                                </span>
                              </div>
                            ))}
                          </div>
                          {testState.response.weekend_adjusted && (
                            <div className="mt-2 pt-2 border-t border-gray-200">
                              <div className="flex items-center text-xs text-amber-600">
                                <span className="mr-1">⚠️</span>
                                Weekend/holiday adjusted - using last trading day
                              </div>
                            </div>
                          )}
                        </div>
                      </div>
                    )}
                    
                    {/* Generated Chart Display */}
                    {(testState.response.chart_image || testState.response.chart_path) && (
                      <div className="mt-4">
                        <h6 className="text-sm font-medium text-gray-700 mb-2">Generated Financial Chart:</h6>
                        <div className="border rounded-lg overflow-hidden bg-white p-2">
                          <img 
                            src={testState.response.chart_image ? `data:image/png;base64,${testState.response.chart_image}` : `/charts/${testState.response.chart_path}`}
                            alt={`Financial chart for ${testState.response.ticker}`}
                            className="w-full h-auto rounded"
                            style={{ maxHeight: '500px', objectFit: 'contain' }}
                            onError={(e) => {
                              console.error('Chart image failed to load:', testState.response.chart_image ? 'base64 data' : `/charts/${testState.response.chart_path}`);
                              e.currentTarget.style.display = 'none';
                            }}
                            onLoad={() => console.log('Chart image loaded successfully from:', testState.response.chart_image ? 'base64 data' : `/charts/${testState.response.chart_path}`)}
                          />
                        </div>
                        <p className="text-xs text-gray-500 mt-1">
                          Chart source: {testState.response.chart_image ? 'Base64 embedded data' : `Path: ${testState.response.chart_path}`}
                        </p>
                      </div>
                    )}
                    
                    {/* Debug: Show if chart data is missing */}
                    {!testState.response.chart_path && !testState.response.chart_image && (
                      <div className="mt-4 p-3 bg-yellow-50 border border-yellow-200 rounded">
                        <p className="text-sm text-yellow-800">
                          No chart generated - neither chart_path nor chart_image in response
                        </p>
                      </div>
                    )}
                    
                    {/* Raw Response Debug */}
                    <details className="mt-4">
                      <summary className="text-sm text-gray-600 cursor-pointer hover:text-gray-800">
                        View Raw Response
                      </summary>
                      <div className="mt-2 p-3 bg-gray-100 rounded">
                        <pre className="text-xs overflow-auto max-h-40 text-gray-800">
                          {JSON.stringify({...testState.response, chart_image: testState.response.chart_image ? '[BASE64_IMAGE_DATA]' : null}, null, 2)}
                        </pre>
                      </div>
                    </details>
                  </div>
                </div>
              </div>
            ) : (
              <div className="bg-gray-50 border border-gray-200 rounded-lg p-8">
                <div className="text-center">
                  <div className="w-16 h-16 bg-gray-100 rounded-full flex items-center justify-center mx-auto mb-4">
                    <TrendingUp className="text-gray-400 text-2xl" />
                  </div>
                  <p className="text-sm text-gray-500">
                    Enter ticker symbol and date above to test the prediction API
                  </p>
                  <p className="text-xs text-gray-400 mt-1">
                    System will fetch historical data and generate chart automatically
                  </p>
                </div>
              </div>
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}