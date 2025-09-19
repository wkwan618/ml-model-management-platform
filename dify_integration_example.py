"""
Example implementation for integrating your Financial ML Prediction Platform with Dify.

This example shows how to implement the actual endpoint logic that you can use
in your dify workflow.
"""

import requests
import base64
from typing import Dict, Any
from fastapi_schema import PredictionRequest, PredictionResponse

class FinancialMLService:
    """Service class for integrating with your existing Financial ML API"""
    
    def __init__(self, base_url: str = "https://your-replit-project.replit.app"):
        self.base_url = base_url.rstrip("/")
    
    async def make_prediction(self, ticker: str, as_of_date: str, lookback_days: str) -> Dict[str, Any]:
        """
        Make a financial prediction using your existing API.
        
        This is the main function you would call from dify workflows.
        """
        try:
            # Validate input using Pydantic model
            request_data = PredictionRequest(
                ticker=ticker,
                asOfDate=as_of_date,
                lookbackDays=lookback_days
            )
            
            # Make request to your existing API
            response = requests.post(
                f"{self.base_url}/api/predict",
                json=request_data.model_dump(),
                headers={"Content-Type": "application/json"},
                timeout=30
            )
            
            if response.status_code == 200:
                data = response.json()
                # Return structured response for dify
                return {
                    "success": True,
                    "prediction": data["prediction"],
                    "confidence": data["confidence"],
                    "up_probability": data["up_probability"],
                    "down_probability": data["down_probability"],
                    "model_name": data["model_name"],
                    "processing_time": data["processing_time"],
                    "ticker": data["ticker"],
                    "date": data["as_of_date"],
                    "lookback_days": data["lookback_days"],
                    "is_high_confidence": data["is_high_confidence"],
                    "chart_available": bool(data.get("chart_image")),
                    "chart_data": data.get("chart_image")  # Base64 image data
                }
            else:
                return {
                    "success": False,
                    "error": f"API request failed: {response.status_code}",
                    "details": response.json() if response.content else None
                }
                
        except Exception as e:
            return {
                "success": False,
                "error": f"Request failed: {str(e)}",
                "details": None
            }
    
    async def get_models(self) -> Dict[str, Any]:
        """Get available models for reference in dify workflows"""
        try:
            response = requests.get(f"{self.base_url}/api/models")
            if response.status_code == 200:
                return response.json()
            else:
                return {"error": f"Failed to fetch models: {response.status_code}"}
        except Exception as e:
            return {"error": f"Failed to fetch models: {str(e)}"}
    
    async def get_stats(self) -> Dict[str, Any]:
        """Get platform statistics for monitoring in dify"""
        try:
            response = requests.get(f"{self.base_url}/api/stats")
            if response.status_code == 200:
                return response.json()
            else:
                return {"error": f"Failed to fetch stats: {response.status_code}"}
        except Exception as e:
            return {"error": f"Failed to fetch stats: {str(e)}"}

# Example usage in a dify-compatible format
async def dify_financial_prediction_tool(
    ticker: str,
    date: str,
    lookback_period: str = "20"
) -> Dict[str, Any]:
    """
    Main function for dify integration.
    
    Args:
        ticker: Stock ticker symbol (e.g., "SPY", "AAPL")
        date: Date for prediction in YYYY-MM-DD format
        lookback_period: Lookback period ("5", "20", or "60")
    
    Returns:
        Dictionary with prediction results and metadata
    """
    
    service = FinancialMLService()
    result = await service.make_prediction(ticker, date, lookback_period)
    
    # Format for dify output
    if result["success"]:
        return {
            "prediction_direction": result["prediction"],
            "confidence_score": round(result["confidence"], 4),
            "up_probability": round(result["up_probability"], 4),
            "down_probability": round(result["down_probability"], 4),
            "model_used": result["model_name"],
            "processing_time_seconds": result["processing_time"],
            "ticker_symbol": result["ticker"],
            "prediction_date": result["date"],
            "lookback_days": result["lookback_days"],
            "high_confidence": result["is_high_confidence"],
            "chart_available": result["chart_available"],
            "status": "success"
        }
    else:
        return {
            "status": "error",
            "error_message": result["error"],
            "error_details": result.get("details", "No additional details available")
        }

# Example dify workflow function
async def analyze_stock_sentiment(ticker: str, date: str) -> str:
    """
    Example function that could be used in a dify chatbot workflow
    to provide natural language responses about stock predictions.
    """
    
    # Try different lookback periods for comprehensive analysis
    predictions = {}
    for period in ["5", "20", "60"]:
        result = await dify_financial_prediction_tool(ticker, date, period)
        if result["status"] == "success":
            predictions[f"{period}_day"] = result
    
    if not predictions:
        return f"I apologize, but I couldn't generate predictions for {ticker} on {date}. The ML models may not be available or there might be an issue with the data."
    
    # Generate natural language response
    response_parts = [f"Here's my analysis for {ticker} on {date}:"]
    
    for period, pred in predictions.items():
        confidence = pred["confidence_score"]
        direction = pred["prediction_direction"]
        period_days = pred["lookback_days"]
        
        confidence_level = "high" if pred["high_confidence"] else "moderate"
        
        response_parts.append(
            f"\n• {period_days}-day model: Predicting {direction.lower()} movement "
            f"with {confidence_level} confidence ({confidence:.1%})"
        )
    
    # Add summary
    up_predictions = sum(1 for p in predictions.values() if p["prediction_direction"] == "Up")
    total_predictions = len(predictions)
    
    if up_predictions > total_predictions / 2:
        overall = "upward"
    elif up_predictions < total_predictions / 2:
        overall = "downward"
    else:
        overall = "mixed"
    
    response_parts.append(f"\nOverall sentiment: {overall} ({up_predictions}/{total_predictions} models predict up)")
    
    return " ".join(response_parts)

# FastAPI endpoints for dify integration
from fastapi import FastAPI

dify_app = FastAPI(title="Financial ML Dify Integration")

@dify_app.post("/dify/predict")
async def dify_predict_endpoint(ticker: str, date: str, lookback_period: str = "20"):
    """Dify-compatible prediction endpoint"""
    return await dify_financial_prediction_tool(ticker, date, lookback_period)

@dify_app.post("/dify/analyze")
async def dify_analyze_endpoint(ticker: str, date: str):
    """Dify-compatible analysis endpoint with natural language response"""
    analysis = await analyze_stock_sentiment(ticker, date)
    return {"analysis": analysis}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(dify_app, host="0.0.0.0", port=8001)