# API Documentation for Model Hosting Platform

## Base URL
When deployed on Replit, your API will be available at:
```
https://your-repl-name.your-username.replit.app
```

## Authentication
Currently no authentication required. All endpoints are publicly accessible.

## Endpoints

### 1. Get All Models
**GET** `/api/models`

Returns a list of all uploaded models with their metadata.

**Example Request:**
```bash
curl -X GET "https://your-app.replit.app/api/models"
```

**Example Response:**
```json
{
  "models": [
    {
      "id": 1,
      "name": "SPY_CNN_v2.pth",
      "filename": "spy_cnn_v2.pth", 
      "description": "Financial CNN Model",
      "status": "ready",
      "inputSize": "64x60",
      "fileSize": 15900000,
      "modelType": "cnn",
      "confidence": 0.847,
      "apiCalls": 324,
      "isActive": true,
      "createdAt": "2025-01-25T10:30:00.000Z",
      "updatedAt": "2025-01-25T10:35:00.000Z"
    }
  ]
}
```

### 2. Get Specific Model
**GET** `/api/models/{model_id}`

Returns details for a specific model.

**Example Request:**
```bash
curl -X GET "https://your-app.replit.app/api/models/1"
```

### 3. Make Prediction (Main API Endpoint)
**POST** `/api/predict/{model_id}`

Make a prediction using a specific model with a financial chart image.

**Request Format:**
- Content-Type: `multipart/form-data`
- Required: `image` (file) - PNG/JPEG financial chart image
- Optional: `lookbackPeriod` (string) - "5", "20", or "60" (default: "20")

**Example Request:**
```bash
curl -X POST "https://your-app.replit.app/api/predict/1" \
  -F "image=@/path/to/your/chart.png" \
  -F "lookbackPeriod=20"
```

**Example Response:**
```json
{
  "prediction": "up",
  "confidence": 0.925,
  "model_id": "cnn20250618_5_5_mix-prod",
  "processing_time": 0.295,
  "timestamp": "2025-01-25T12:46:17.123Z",
  "input_size": "64x60",
  "preprocessed": true,
  "lookback_period": 20
}
```

### 4. Upload New Model
**POST** `/api/upload-model`

Upload a new PyTorch model file (.pth).

**Request Format:**
- Content-Type: `multipart/form-data`
- Required: `model` (file) - .pth file
- Required: `name` (string) - Model name
- Optional: `description` (string) - Model description

**Example Request:**
```bash
curl -X POST "https://your-app.replit.app/api/upload-model" \
  -F "model=@/path/to/your/model.pth" \
  -F "name=My Financial Model" \
  -F "description=CNN model for stock prediction"
```

### 5. Delete Model
**DELETE** `/api/models/{model_id}`

Delete a specific model.

**Example Request:**
```bash
curl -X DELETE "https://your-app.replit.app/api/models/1"
```

### 6. Get Statistics
**GET** `/api/stats`

Get platform statistics.

**Example Request:**
```bash
curl -X GET "https://your-app.replit.app/api/stats"
```

**Example Response:**
```json
{
  "stats": {
    "totalModels": 1,
    "activeModels": 1,
    "apiCalls": 1,
    "storageUsed": 15900000
  }
}
```

### 7. Health Check
**GET** `/api/health`

Check if the API is running.

**Example Request:**
```bash
curl -X GET "https://your-app.replit.app/api/health"
```

**Example Response:**
```json
{
  "status": "healthy",
  "timestamp": "2025-01-25T12:46:17.123Z"
}
```

## Error Responses

All endpoints return standard HTTP status codes:
- `200` - Success
- `400` - Bad Request (invalid input)
- `404` - Not Found (model doesn't exist)
- `500` - Internal Server Error

**Error Response Format:**
```json
{
  "error": "Error message description"
}
```

## Rate Limits
Currently no rate limits implemented.

## File Size Limits
- Model files: 50MB maximum
- Image files: 10MB maximum

## Supported Image Formats
- PNG
- JPEG/JPG

## Model Input Sizes
The platform supports models trained on these input dimensions:
- 32x15 pixels
- 64x60 pixels  
- 96x180 pixels

Images are automatically preprocessed to match your model's expected input size.