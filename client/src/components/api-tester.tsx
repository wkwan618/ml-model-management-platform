import { useState, useCallback } from "react";
import { useMutation } from "@tanstack/react-query";
import { useDropzone } from "react-dropzone";
import { Play, Image as ImageIcon, Upload } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Badge } from "@/components/ui/badge";
import { useToast } from "@/hooks/use-toast";
import type { Model } from "@shared/schema";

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
    mutationFn: async (data: { modelId: string; image: File; lookbackPeriod: string }) => {
      const formData = new FormData();
      formData.append("image", data.image);
      formData.append("lookbackPeriod", data.lookbackPeriod);

      const response = await fetch(`/api/predict/${data.modelId}`, {
        method: "POST",
        body: formData,
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.error || "Prediction failed");
      }

      return response.json();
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

  const onDrop = useCallback((acceptedFiles: File[]) => {
    const file = acceptedFiles[0];
    if (file) {
      setTestState(prev => ({ ...prev, image: file, error: null }));
    }
  }, []);

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      'image/*': ['.png', '.jpg', '.jpeg'],
    },
    maxFiles: 1,
    maxSize: 10 * 1024 * 1024, // 10MB
    onDropRejected: (rejectedFiles) => {
      const file = rejectedFiles[0];
      if (file.errors[0]?.code === 'file-too-large') {
        setTestState(prev => ({ ...prev, error: 'Image is too large. Maximum size is 10MB.' }));
      } else if (file.errors[0]?.code === 'file-invalid-type') {
        setTestState(prev => ({ ...prev, error: 'Invalid file type. Only image files are supported.' }));
      } else {
        setTestState(prev => ({ ...prev, error: 'File upload failed. Please try again.' }));
      }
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

  const readyModels = models.filter(m => m.status === "ready");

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
                <Label className="text-sm font-medium text-gray-700 mb-2">Select Model</Label>
                <Select 
                  value={testState.selectedModelId} 
                  onValueChange={(value) => setTestState(prev => ({ ...prev, selectedModelId: value }))}
                >
                  <SelectTrigger>
                    <SelectValue placeholder="Choose a model..." />
                  </SelectTrigger>
                  <SelectContent>
                    {readyModels.length === 0 ? (
                      <SelectItem value="none" disabled>No ready models available</SelectItem>
                    ) : (
                      readyModels.map((model) => (
                        <SelectItem key={model.id} value={model.id.toString()}>
                          {model.name}
                        </SelectItem>
                      ))
                    )}
                  </SelectContent>
                </Select>
              </div>
              
              <div>
                <Label className="text-sm font-medium text-gray-700 mb-2">Upload Chart Image</Label>
                {!testState.image ? (
                  <div
                    {...getRootProps()}
                    className={`border-2 border-dashed rounded-lg p-4 text-center cursor-pointer transition-colors ${
                      isDragActive
                        ? "border-primary bg-blue-50"
                        : "border-gray-300 hover:border-primary"
                    }`}
                  >
                    <input {...getInputProps()} />
                    <ImageIcon className="mx-auto text-gray-400 text-2xl mb-2" />
                    <p className="text-sm text-gray-500">
                      Drop PNG image here or <span className="text-primary hover:underline">browse</span>
                    </p>
                  </div>
                ) : (
                  <div className="flex items-center space-x-3 p-3 bg-gray-50 rounded-lg">
                    <ImageIcon className="text-green-500" />
                    <div className="flex-1">
                      <p className="font-medium text-gray-900">{testState.image.name}</p>
                      <p className="text-sm text-gray-500">
                        {(testState.image.size / 1024).toFixed(1)} KB
                      </p>
                    </div>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setTestState(prev => ({ ...prev, image: null }))}
                    >
                      Remove
                    </Button>
                  </div>
                )}
              </div>
              
              <div>
                <Label className="text-sm font-medium text-gray-700 mb-2">Lookback Period</Label>
                <Select 
                  value={testState.lookbackPeriod} 
                  onValueChange={(value) => setTestState(prev => ({ ...prev, lookbackPeriod: value }))}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="5">5 days</SelectItem>
                    <SelectItem value="20">20 days</SelectItem>
                    <SelectItem value="60">60 days</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              
              <Button 
                onClick={handleTest}
                disabled={testState.testing || !testState.selectedModelId || !testState.image}
                className="w-full"
              >
                <Play className="w-4 h-4 mr-2" />
                {testState.testing ? "Testing..." : "Test API Call"}
              </Button>
              
              {testState.error && (
                <div className="text-error bg-red-50 p-3 rounded-lg">
                  <p className="text-sm">{testState.error}</p>
                </div>
              )}
            </div>
          </div>
          
          {/* Response Display */}
          <div>
            <h4 className="font-medium text-gray-900 mb-4">API Response</h4>
            
            {testState.testing ? (
              <div className="flex items-center justify-center py-12">
                <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary"></div>
              </div>
            ) : testState.response ? (
              <div className="space-y-4">
                <div>
                  <div className="flex items-center justify-between mb-2">
                    <span className="text-sm font-medium text-gray-700">Status</span>
                    <Badge className="bg-success text-white">200 OK</Badge>
                  </div>
                </div>
                
                <div>
                  <Label className="text-sm font-medium text-gray-700 mb-2">Response Body</Label>
                  <div className="bg-gray-50 border border-gray-200 rounded-lg p-4 font-mono text-sm">
                    <pre className="text-gray-800 whitespace-pre-wrap">
                      {JSON.stringify(testState.response, null, 2)}
                    </pre>
                  </div>
                </div>
                
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <span className="text-sm text-gray-500">Response Time</span>
                    <p className="font-medium text-gray-900">
                      {testState.response.processing_time ? `${(testState.response.processing_time * 1000).toFixed(0)}ms` : "N/A"}
                    </p>
                  </div>
                  <div>
                    <span className="text-sm text-gray-500">Confidence</span>
                    <p className="font-medium text-gray-900">
                      {testState.response.confidence ? `${(testState.response.confidence * 100).toFixed(1)}%` : "N/A"}
                    </p>
                  </div>
                </div>
              </div>
            ) : (
              <div className="flex items-center justify-center py-12 text-gray-500">
                <div className="text-center">
                  <Upload className="mx-auto h-12 w-12 text-gray-300 mb-4" />
                  <p>Make an API call to see the response</p>
                </div>
              </div>
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
