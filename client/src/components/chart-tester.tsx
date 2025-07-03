import { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Badge } from '@/components/ui/badge';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Progress } from '@/components/ui/progress';
import { Upload, FileImage, TrendingUp, TrendingDown, Activity } from 'lucide-react';
import { useDropzone } from 'react-dropzone';
import { useToast } from '@/hooks/use-toast';

interface ChartTestResult {
  success: boolean;
  prediction?: string;
  up_probability?: number;
  down_probability?: number;
  confidence?: number;
  model_type?: string;
  is_high_confidence?: boolean;
  error?: string;
}

interface Model {
  id: number;
  name: string;
  lookbackDays: number;
  status: string;
  isMain: boolean;
}

export default function ChartTester() {
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [selectedLookbackDays, setSelectedLookbackDays] = useState<string>('');
  const [imagePreview, setImagePreview] = useState<string | null>(null);
  const { toast } = useToast();

  // Get available models
  const { data: modelsData } = useQuery<{ models: Model[] }>({
    queryKey: ['/api/models'],
  });
  
  const models = modelsData?.models || [];

  // Get main models for each lookback period
  const mainModels = (models || []).filter(model => model.isMainModel);
  const availableLookbackDays = Array.from(new Set(mainModels.map(m => m.lookbackDays))).sort();

  const testChartMutation = useMutation({
    mutationFn: async (data: { file: File; lookbackDays: number }) => {
      const formData = new FormData();
      formData.append('chart', data.file);
      formData.append('lookbackDays', data.lookbackDays.toString());

      const response = await fetch('/api/test-chart', {
        method: 'POST',
        body: formData,
      });

      if (!response.ok) {
        throw new Error('Failed to test chart');
      }

      return response.json() as Promise<ChartTestResult>;
    },
    onSuccess: (result) => {
      if (result.success) {
        toast({
          title: "Chart tested successfully",
          description: `Prediction: ${result.prediction} (${(result.confidence! * 100).toFixed(2)}% confidence)`,
        });
      } else {
        toast({
          title: "Test failed",
          description: result.error || "Unknown error occurred",
          variant: "destructive",
        });
      }
    },
    onError: (error) => {
      toast({
        title: "Test failed",
        description: error.message,
        variant: "destructive",
      });
    },
  });

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    accept: {
      'image/*': ['.png', '.jpg', '.jpeg']
    },
    multiple: false,
    onDrop: (acceptedFiles) => {
      const file = acceptedFiles[0];
      if (file) {
        setSelectedFile(file);
        
        // Create preview
        const reader = new FileReader();
        reader.onload = (e) => {
          setImagePreview(e.target?.result as string);
        };
        reader.readAsDataURL(file);
      }
    },
  });

  const handleTest = () => {
    if (!selectedFile || !selectedLookbackDays) {
      toast({
        title: "Missing information",
        description: "Please select a chart image and model type",
        variant: "destructive",
      });
      return;
    }

    testChartMutation.mutate({
      file: selectedFile,
      lookbackDays: parseInt(selectedLookbackDays),
    });
  };

  const result = testChartMutation.data;

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <FileImage className="h-5 w-5" />
            Chart Model Tester
          </CardTitle>
          <CardDescription>
            Upload a chart image and test it with your trained models
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-6">
          {/* File Upload */}
          <div className="space-y-4">
            <div>
              <label className="text-sm font-medium mb-2 block">
                Upload Chart Image
              </label>
              <div
                {...getRootProps()}
                className={`border-2 border-dashed rounded-lg p-8 text-center cursor-pointer transition-colors ${
                  isDragActive
                    ? 'border-primary bg-primary/10'
                    : 'border-gray-300 hover:border-gray-400'
                }`}
              >
                <input {...getInputProps()} />
                <Upload className="mx-auto h-12 w-12 text-gray-400 mb-4" />
                {isDragActive ? (
                  <p className="text-sm text-gray-600">Drop the chart here...</p>
                ) : (
                  <div>
                    <p className="text-sm text-gray-600 mb-2">
                      Drag & drop a chart image here, or click to select
                    </p>
                    <p className="text-xs text-gray-500">
                      Supports PNG, JPG, JPEG formats
                    </p>
                  </div>
                )}
              </div>
              {selectedFile && (
                <p className="text-sm text-gray-600 mt-2">
                  Selected: {selectedFile.name}
                </p>
              )}
            </div>

            {/* Image Preview */}
            {imagePreview && (
              <div className="space-y-2">
                <label className="text-sm font-medium">Preview</label>
                <div className="border rounded-lg p-4 bg-gray-50">
                  <img
                    src={imagePreview}
                    alt="Chart preview"
                    className="max-w-full h-auto max-h-64 mx-auto"
                  />
                </div>
              </div>
            )}

            {/* Model Selection */}
            <div className="space-y-2">
              <label className="text-sm font-medium">Model Type (Lookback Days)</label>
              <Select value={selectedLookbackDays} onValueChange={setSelectedLookbackDays}>
                <SelectTrigger>
                  <SelectValue placeholder="Select model type" />
                </SelectTrigger>
                <SelectContent>
                  {availableLookbackDays.map((days) => (
                    <SelectItem key={days} value={days.toString()}>
                      {days}-day model
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            {/* Test Button */}
            <Button 
              onClick={handleTest}
              disabled={!selectedFile || !selectedLookbackDays || testChartMutation.isPending}
              className="w-full"
            >
              {testChartMutation.isPending ? (
                <>
                  <Activity className="mr-2 h-4 w-4 animate-spin" />
                  Testing Chart...
                </>
              ) : (
                <>
                  <FileImage className="mr-2 h-4 w-4" />
                  Test Chart
                </>
              )}
            </Button>
          </div>

          {/* Results */}
          {testChartMutation.isPending && (
            <Alert>
              <Activity className="h-4 w-4" />
              <AlertDescription>
                Processing chart image and making prediction...
              </AlertDescription>
            </Alert>
          )}

          {result && (
            <div className="space-y-4">
              {result.success ? (
                <Card className="border-green-200 bg-green-50">
                  <CardContent className="pt-6">
                    <div className="space-y-4">
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          {result.prediction === 'Up' ? (
                            <TrendingUp className="h-5 w-5 text-green-600" />
                          ) : (
                            <TrendingDown className="h-5 w-5 text-red-600" />
                          )}
                          <span className="text-lg font-semibold">
                            Prediction: {result.prediction}
                          </span>
                        </div>
                        <Badge variant={result.is_high_confidence ? "default" : "secondary"}>
                          {result.is_high_confidence ? "High Confidence" : "Low Confidence"}
                        </Badge>
                      </div>

                      <div className="space-y-3">
                        <div className="space-y-2">
                          <div className="flex justify-between text-sm">
                            <span>Up Probability</span>
                            <span className="font-medium">
                              {(result.up_probability! * 100).toFixed(2)}%
                            </span>
                          </div>
                          <Progress 
                            value={result.up_probability! * 100} 
                            className="h-2"
                          />
                        </div>

                        <div className="space-y-2">
                          <div className="flex justify-between text-sm">
                            <span>Down Probability</span>
                            <span className="font-medium">
                              {(result.down_probability! * 100).toFixed(2)}%
                            </span>
                          </div>
                          <Progress 
                            value={result.down_probability! * 100} 
                            className="h-2"
                          />
                        </div>

                        <div className="pt-2 border-t">
                          <div className="flex justify-between items-center">
                            <span className="text-sm text-gray-600">
                              Model: {result.model_type}
                            </span>
                            <span className="text-sm font-medium">
                              Confidence: {(result.confidence! * 100).toFixed(2)}%
                            </span>
                          </div>
                        </div>
                      </div>
                    </div>
                  </CardContent>
                </Card>
              ) : (
                <Alert variant="destructive">
                  <AlertDescription>
                    {result.error || "Unknown error occurred"}
                  </AlertDescription>
                </Alert>
              )}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}