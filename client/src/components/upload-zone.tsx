import { useState, useCallback } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useDropzone } from "react-dropzone";
import { CloudUpload, AlertCircle, CheckCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Card, CardContent } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useToast } from "@/hooks/use-toast";
import { apiRequest } from "@/lib/queryClient";

interface UploadState {
  file: File | null;
  name: string;
  description: string;
  lookbackDays: string;
  replaceExisting: boolean;
  uploading: boolean;
  progress: number;
  error: string | null;
}

export default function UploadZone() {
  const [uploadState, setUploadState] = useState<UploadState>({
    file: null,
    name: "",
    description: "",
    lookbackDays: "20",
    replaceExisting: false,
    uploading: false,
    progress: 0,
    error: null,
  });

  const { toast } = useToast();
  const queryClient = useQueryClient();

  const uploadMutation = useMutation({
    mutationFn: async (data: { file: File; name: string; description: string; lookbackDays: string; replaceExisting: boolean }) => {
      const formData = new FormData();
      formData.append("model", data.file);
      formData.append("name", data.name);
      formData.append("description", data.description);
      formData.append("lookbackDays", data.lookbackDays);
      formData.append("replaceExisting", data.replaceExisting.toString());

      // Start progress simulation
      const progressInterval = setInterval(() => {
        setUploadState(prev => {
          if (prev.progress < 90) {
            return { ...prev, progress: prev.progress + 10 };
          }
          return prev;
        });
      }, 200);

      try {
        const response = await fetch("/api/upload-model", {
          method: "POST",
          body: formData,
        });

        clearInterval(progressInterval);

        if (!response.ok) {
          const errorData = await response.json();
          throw new Error(errorData.error || "Upload failed");
        }

        // Complete progress
        setUploadState(prev => ({ ...prev, progress: 100 }));
        
        return response.json();
      } catch (error) {
        clearInterval(progressInterval);
        throw error;
      }
    },
    onSuccess: () => {
      // Small delay to show 100% progress before resetting
      setTimeout(() => {
        toast({
          title: "Model uploaded successfully",
          description: "Your model is being processed and will be available shortly.",
        });
        
        // Reset form
        setUploadState({
          file: null,
          name: "",
          description: "",
          lookbackDays: "20",
          replaceExisting: false,
          uploading: false,
          progress: 0,
          error: null,
        });
        
        // Invalidate and refetch models
        queryClient.invalidateQueries({ queryKey: ["/api/models"] });
        queryClient.invalidateQueries({ queryKey: ["/api/stats"] });
      }, 500);
    },
    onError: (error: Error) => {
      setUploadState(prev => ({ ...prev, uploading: false, progress: 0, error: error.message }));
      toast({
        title: "Upload failed",
        description: error.message,
        variant: "destructive",
      });
    },
  });

  const onDrop = useCallback((acceptedFiles: File[]) => {
    const file = acceptedFiles[0];
    if (file) {
      setUploadState(prev => ({
        ...prev,
        file,
        name: file.name.replace(/\.(pth|pt)$/, ''),
        error: null,
      }));
    }
  }, []);

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      'application/octet-stream': ['.pth', '.pt'],
    },
    maxFiles: 1,
    maxSize: 50 * 1024 * 1024, // 50MB
    onDropRejected: (rejectedFiles) => {
      const file = rejectedFiles[0];
      if (file.errors[0]?.code === 'file-too-large') {
        setUploadState(prev => ({ ...prev, error: 'File is too large. Maximum size is 50MB.' }));
      } else if (file.errors[0]?.code === 'file-invalid-type') {
        setUploadState(prev => ({ ...prev, error: 'Invalid file type. Only .pth and .pt files are supported.' }));
      } else {
        setUploadState(prev => ({ ...prev, error: 'File upload failed. Please try again.' }));
      }
    },
  });

  const handleUpload = async () => {
    if (!uploadState.file || !uploadState.name.trim()) {
      setUploadState(prev => ({ ...prev, error: 'Please select a file and provide a name.' }));
      return;
    }

    setUploadState(prev => ({ ...prev, uploading: true, progress: 0, error: null }));
    
    uploadMutation.mutate({
      file: uploadState.file,
      name: uploadState.name,
      description: uploadState.description,
      lookbackDays: uploadState.lookbackDays,
      replaceExisting: uploadState.replaceExisting,
    });
  };

  return (
    <Card>
      <CardContent className="p-8">
        {!uploadState.file ? (
          <div
            {...getRootProps()}
            className={`border-2 border-dashed rounded-xl p-8 text-center cursor-pointer transition-colors ${
              isDragActive
                ? "border-primary bg-blue-50"
                : "border-gray-300 hover:border-primary"
            }`}
          >
            <input {...getInputProps()} />
            <div className="mx-auto w-16 h-16 bg-gray-100 rounded-full flex items-center justify-center mb-4">
              <CloudUpload className="text-2xl text-gray-400" />
            </div>
            <h4 className="text-lg font-medium text-gray-900 mb-2">Drop your PyTorch model here</h4>
            <p className="text-gray-500 mb-4">
              or <span className="text-primary hover:underline font-medium">browse files</span>
            </p>
            <p className="text-sm text-gray-400">Supports .pth and .pt files up to 50MB</p>
          </div>
        ) : (
          <div className="space-y-6">
            {/* File Info */}
            <div className="flex items-center space-x-3 p-4 bg-gray-50 rounded-lg">
              <CheckCircle className="text-green-500" />
              <div className="flex-1">
                <p className="font-medium text-gray-900">{uploadState.file.name}</p>
                <p className="text-sm text-gray-500">
                  {(uploadState.file.size / 1024 / 1024).toFixed(2)} MB
                </p>
              </div>
              <Button
                variant="outline"
                size="sm"
                onClick={() => setUploadState(prev => ({ 
                  ...prev, 
                  file: null, 
                  name: "", 
                  description: "", 
                  lookbackDays: "20",
                  replaceExisting: false,
                  error: null 
                }))}
              >
                Remove
              </Button>
            </div>

            {/* Form Fields */}
            <div className="space-y-4">
              <div>
                <Label htmlFor="model-name">Model Name *</Label>
                <Input
                  id="model-name"
                  value={uploadState.name}
                  onChange={(e) => setUploadState(prev => ({ ...prev, name: e.target.value }))}
                  placeholder="Enter model name"
                  disabled={uploadState.uploading}
                />
              </div>
              
              <div>
                <Label htmlFor="model-description">Description</Label>
                <Textarea
                  id="model-description"
                  value={uploadState.description}
                  onChange={(e) => setUploadState(prev => ({ ...prev, description: e.target.value }))}
                  placeholder="Describe your model's purpose and capabilities"
                  disabled={uploadState.uploading}
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="lookbackDays" className="text-sm font-medium">
                  Model Type (Lookback Days) *
                </Label>
                <Select 
                  value={uploadState.lookbackDays} 
                  onValueChange={(value) => setUploadState(prev => ({ ...prev, lookbackDays: value }))}
                  disabled={uploadState.uploading}
                >
                  <SelectTrigger>
                    <SelectValue placeholder="Select lookback period" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="5">5-Day Model</SelectItem>
                    <SelectItem value="20">20-Day Model</SelectItem>
                    <SelectItem value="60">60-Day Model</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="flex items-center space-x-2">
                <input
                  type="checkbox"
                  id="replaceExisting"
                  checked={uploadState.replaceExisting}
                  onChange={(e) => setUploadState(prev => ({ ...prev, replaceExisting: e.target.checked }))}
                  className="w-4 h-4 text-blue-600 bg-gray-100 border-gray-300 rounded focus:ring-blue-500"
                  disabled={uploadState.uploading}
                />
                <Label htmlFor="replaceExisting" className="text-sm">
                  Replace existing main model for this type
                </Label>
              </div>
            </div>

            {/* Upload Progress */}
            {uploadState.uploading && (
              <div className="space-y-2">
                <div className="flex justify-between text-sm">
                  <span className="text-gray-600">Uploading model...</span>
                  <span className="text-gray-600">{uploadState.progress}%</span>
                </div>
                <Progress value={uploadState.progress} className="h-2" />
              </div>
            )}

            {/* Error */}
            {uploadState.error && (
              <div className="flex items-center space-x-2 text-error bg-red-50 p-3 rounded-lg">
                <AlertCircle className="w-5 h-5" />
                <span className="text-sm">{uploadState.error}</span>
              </div>
            )}

            {/* Upload Button */}
            <Button
              onClick={handleUpload}
              disabled={uploadState.uploading || !uploadState.name.trim()}
              className="w-full"
            >
              {uploadState.uploading ? "Uploading..." : "Upload Model"}
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
