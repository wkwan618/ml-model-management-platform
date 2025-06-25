# API Documentation for Model Hosting Platform

## Overview
This platform hosts exactly three types of PyTorch models for financial chart analysis:
- **5-Day Models**: Short-term prediction models
- **20-Day Models**: Medium-term prediction models  
- **60-Day Models**: Long-term prediction models

Each model type has one "main" model that handles all prediction requests for that timeframe.

## Base URL
When deployed on Replit, your API will be available at:
```
https://your-repl-name.your-username.replit.app
```

## Authentication
Currently no authentication required. All endpoints are publicly accessible.

## Main Endpoints

### 1. Make Prediction (Primary Endpoint)
**POST** `/api/predict`

Make a prediction by specifying the lookback days. The system automatically routes to the appropriate main model.

**Request Format:**
- Content-Type: `multipart/form-data`
- Required: `image` (file) - PNG/JPEG financial chart image
- Required: `lookbackDays` (string) - Must be "5", "20", or "60"

**Example Request:**
```bash
curl -X POST "https://your-app.replit.app/api/predict" \
  -F "image=@/path/to/your/chart.png" \
  -F "lookbackDays=20"
```

**Python Example:**
```python
import requests

with open("chart.png", "rb") as image_file:
    files = {"image": image_file}
    data = {"lookbackDays": "20"}
    
    response = requests.post(
        "https://your-app.replit.app/api/predict",
        files=files,
        data=data
    )
    
result = response.json()
print(f"Prediction: {result['prediction']}")
print(f"Confidence: {result['confidence']}")
```

**JavaScript Example:**
```javascript
const formData = new FormData();
formData.append('image', fileInput.files[0]);
formData.append('lookbackDays', '20');

fetch('https://your-app.replit.app/api/predict', {
  method: 'POST',
  body: formData
})
.then(response => response.json())
.then(data => {
  console.log('Prediction:', data.prediction);
  console.log('Confidence:', data.confidence);
});
```

**Response:**
```json
{
  "prediction": "up",
  "confidence": 0.925,
  "model_id": "cnn20250618_5_5_mix-prod",
  "model_name": "SPY 20-Day CNN v2",
  "processing_time": 0.295,
  "timestamp": "2025-01-25T12:46:17.123Z",
  "input_size": "64x60",
  "preprocessed": true,
  "lookback_days": 20
}
```

### 2. Upload New Model
**POST** `/api/upload-model`

Upload a new model for a specific lookback period. Only one main model per type is allowed.

**Request Format:**
- Content-Type: `multipart/form-data`
- Required: `model` (file) - .pth file
- Required: `name` (string) - Model name
- Required: `lookbackDays` (string) - "5", "20", or "60"
- Optional: `description` (string) - Model description
- Optional: `replaceExisting` (boolean) - Set to true to replace existing main model

**Example Request:**
```bash
curl -X POST "https://your-app.replit.app/api/upload-model" \
  -F "model=@/path/to/your/model.pth" \
  -F "name=SPY 20-Day CNN v3" \
  -F "description=Improved CNN model for 20-day predictions" \
  -F "lookbackDays=20" \
  -F "replaceExisting=true"
```

### 3. Get All Models
**GET** `/api/models`

Returns all models grouped by type, showing which is the main model for each lookback period.

**Example Response:**
```json
{
  "models": [
    {
      "id": 1,
      "name": "SPY 5-Day CNN v1",
      "lookbackDays": 5,
      "isMainModel": true,
      "status": "ready",
      "confidence": 0.847,
      "apiCalls": 324
    },
    {
      "id": 2,
      "name": "SPY 20-Day ResNet v2", 
      "lookbackDays": 20,
      "isMainModel": true,
      "status": "ready",
      "confidence": 0.912,
      "apiCalls": 156
    }
  ]
}
```

### 4. Get Statistics
**GET** `/api/stats`

Get comprehensive statistics including breakdown by model type.

**Example Response:**
```json
{
  "stats": {
    "totalModels": 3,
    "activeModels": 3,
    "apiCalls": 480,
    "storageUsed": 47600000,
    "modelsByType": {
      "5-day": [{"id": 1, "name": "SPY 5-Day CNN v1", "isMainModel": true}],
      "20-day": [{"id": 2, "name": "SPY 20-Day ResNet v2", "isMainModel": true}],
      "60-day": [{"id": 3, "name": "SPY 60-Day LSTM v1", "isMainModel": true}]
    },
    "mainModels": {
      "5-day": {"id": 1, "name": "SPY 5-Day CNN v1", "status": "ready"},
      "20-day": {"id": 2, "name": "SPY 20-Day ResNet v2", "status": "ready"},
      "60-day": {"id": 3, "name": "SPY 60-Day LSTM v1", "status": "ready"}
    }
  }
}
```

## Legacy Endpoints (Backward Compatibility)

### Prediction by Model ID
**POST** `/api/predict/{model_id}`

Still supported for backward compatibility, but new integrations should use `/api/predict`.

## Error Responses

**Standard HTTP Status Codes:**
- `200` - Success
- `400` - Bad Request (invalid lookbackDays, missing image, etc.)
- `404` - Not Found (no main model for specified lookback period)
- `409` - Conflict (main model already exists, set replaceExisting=true)
- `500` - Internal Server Error

**Error Examples:**
```json
{
  "error": "lookbackDays must be 5, 20, or 60"
}
```

```json
{
  "error": "No main model found for 5-day lookback period"
}
```

```json
{
  "error": "A main model already exists for 20-day lookback period. Set replaceExisting=true to replace it.",
  "existingModel": {
    "id": 2,
    "name": "SPY 20-Day ResNet v2",
    "status": "ready"
  }
}
```

## Technical Specifications

**File Limits:**
- Model files: 50MB maximum
- Image files: 10MB maximum

**Supported Image Formats:**
- PNG, JPEG/JPG

**Model Input Sizes:**
- 32x15, 64x60, 96x180 pixels (auto-detected and preprocessed)

**Model Types Supported:**
- 5-Day: Short-term financial predictions
- 20-Day: Medium-term financial predictions
- 60-Day: Long-term financial predictions