# FastAPI Schema for Dify Integration

This directory contains the complete FastAPI schema and integration code for your Financial ML Prediction Platform, ready for use with Dify.

## Files Overview

1. **`fastapi_schema.py`** - Complete FastAPI application with all your API endpoints
2. **`dify_integration_example.py`** - Example implementation showing how to integrate with Dify workflows
3. **`fastapi_requirements.txt`** - Required Python packages
4. **`README_FastAPI_Dify.md`** - This documentation file

## Quick Start

### 1. Install Dependencies
```bash
pip install -r fastapi_requirements.txt
```

### 2. Run the FastAPI Server
```bash
# Run the main schema (you'll need to implement the endpoint logic)
python fastapi_schema.py

# Or run the dify integration example
python dify_integration_example.py
```

## Key Features

### Core Endpoints
- **`POST /api/predict`** - Make financial predictions
- **`POST /api/upload-model`** - Upload ML models
- **`GET /api/models`** - List all models
- **`GET /api/stats`** - Get platform statistics
- **`GET /api/health`** - Health check

### Dify-Specific Endpoints
- **`POST /dify/predict`** - Simplified prediction for Dify workflows
- **`POST /dify/analyze`** - Natural language analysis for chatbots

## Integration with Dify

### Option 1: Direct API Calls
Use the main FastAPI endpoints directly in your Dify workflows:

```python
# Example Dify workflow node
import requests

response = requests.post("http://your-server:8000/api/predict", json={
    "ticker": "SPY",
    "asOfDate": "2025-01-15",
    "lookbackDays": "20"
})
```

### Option 2: Simplified Dify Integration
Use the specialized dify endpoints for easier integration:

```python
# Simplified for Dify
response = requests.post("http://your-server:8001/dify/predict", params={
    "ticker": "SPY",
    "date": "2025-01-15",
    "lookback_period": "20"
})
```

### Option 3: Natural Language Analysis
For chatbot workflows, use the analyze endpoint:

```python
# Get natural language analysis
response = requests.post("http://your-server:8001/dify/analyze", params={
    "ticker": "AAPL",
    "date": "2025-01-15"
})

print(response.json()["analysis"])
# Output: "Here's my analysis for AAPL on 2025-01-15: ..."
```

## Data Models

### Prediction Request
```json
{
    "ticker": "SPY",
    "asOfDate": "2025-01-15",
    "lookbackDays": "20"
}
```

### Prediction Response
```json
{
    "success": true,
    "prediction": "Up",
    "confidence": 0.85,
    "up_probability": 0.85,
    "down_probability": 0.15,
    "model_name": "SPY 20-Day CNN v2",
    "processing_time": 2.5,
    "is_high_confidence": true,
    "chart_available": true
}
```

## Implementation Notes

### For Your Existing API
The `fastapi_schema.py` file provides the complete Pydantic models and endpoint definitions. You'll need to:

1. Replace the `# Implementation would go here` comments with your actual logic
2. Connect to your existing Express.js backend or reimplement the logic in Python
3. Update the base URL in the integration example

### For Dify Workflows
The `dify_integration_example.py` shows how to:

- Make requests to your existing API
- Format responses for Dify consumption
- Handle errors gracefully
- Provide natural language responses for chatbots

## Error Handling

All endpoints include proper error responses:

```json
{
    "error": "No main model found for 5-day predictions",
    "details": [...],
    "status": "error"
}
```

## Configuration

Update the base URL in `dify_integration_example.py`:

```python
service = FinancialMLService(base_url="https://your-actual-replit-url.replit.app")
```

## Usage in Dify Workflows

### Chatbot Integration
Use the analyze endpoint to get natural language responses:

```
User: "What do you think about SPY for tomorrow?"
Bot: Uses /dify/analyze with ticker="SPY" and date="2025-01-16"
Response: "Here's my analysis for SPY on 2025-01-16: 20-day model predicts upward movement with high confidence (87.5%)..."
```

### Workflow Automation
Use the predict endpoint for automated decision making:

```
1. User provides ticker and date
2. Call /dify/predict endpoint
3. Based on confidence and direction, trigger different workflow paths
4. High confidence + Up = Send buy signal
5. High confidence + Down = Send sell signal
6. Low confidence = Request more data or manual review
```

## Testing

Test the endpoints using curl:

```bash
# Health check
curl http://localhost:8000/api/health

# Make prediction
curl -X POST http://localhost:8001/dify/predict \
  -H "Content-Type: application/json" \
  -d '{"ticker": "SPY", "date": "2025-01-15", "lookback_period": "20"}'

# Get analysis
curl -X POST http://localhost:8001/dify/analyze \
  -H "Content-Type: application/json" \
  -d '{"ticker": "AAPL", "date": "2025-01-15"}'
```

## Next Steps

1. Implement the endpoint logic in `fastapi_schema.py`
2. Deploy your FastAPI service
3. Configure Dify to use your endpoints
4. Test the integration thoroughly
5. Add authentication and rate limiting as needed

Your FastAPI schema is now ready for Dify integration!