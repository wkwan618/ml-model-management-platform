#!/usr/bin/env python3
"""
Compare predictions from local API vs external API using the same model ID
"""
import requests
import json
import sys

def compare_predictions(local_url, external_url, model_id, ticker, as_of_date):
    """Compare predictions from both APIs"""
    
    print(f"Comparing predictions for:")
    print(f"  Model ID: {model_id}")
    print(f"  Ticker: {ticker}")
    print(f"  Date: {as_of_date}")
    print("="*70)
    
    payload = {
        "ticker": ticker,
        "asOfDate": as_of_date,
        "lookbackDays": "5",
        "modelId": model_id,
        "bypassCache": True  # Force fresh predictions
    }
    
    # Test Local API
    print("\n1. LOCAL API (This System)")
    print(f"   URL: {local_url}/api/predict")
    try:
        local_response = requests.post(
            f"{local_url}/api/predict",
            json=payload,
            timeout=90
        )
        print(f"   Status: {local_response.status_code}")
        
        if local_response.status_code == 200:
            local_data = local_response.json()
            print(f"   ✓ SUCCESS")
            print(f"   Prediction: {local_data.get('prediction')}")
            print(f"   Confidence: {local_data.get('confidence'):.4f}")
            print(f"   Up Probability: {local_data.get('up_probability'):.4f}")
            print(f"   Down Probability: {local_data.get('down_probability'):.4f}")
            print(f"   Model: {local_data.get('model_name')} (ID: {local_data.get('model_id')})")
            print(f"   Processing Time: {local_data.get('processing_time'):.2f}s")
        else:
            print(f"   ✗ FAILED: {local_response.text[:200]}")
            local_data = None
    except Exception as e:
        print(f"   ✗ ERROR: {str(e)}")
        local_data = None
    
    # Test External API
    print("\n2. EXTERNAL API (model-api.replit.app)")
    print(f"   URL: {external_url}/api/predict")
    try:
        external_response = requests.post(
            f"{external_url}/api/predict",
            json=payload,
            timeout=90,
            verify=False
        )
        print(f"   Status: {external_response.status_code}")
        
        if external_response.status_code == 200:
            external_data = external_response.json()
            print(f"   ✓ SUCCESS")
            print(f"   Prediction: {external_data.get('prediction')}")
            print(f"   Confidence: {external_data.get('confidence'):.4f}")
            print(f"   Up Probability: {external_data.get('up_probability'):.4f}")
            print(f"   Down Probability: {external_data.get('down_probability'):.4f}")
            print(f"   Model: {external_data.get('model_name')} (ID: {external_data.get('model_id')})")
            print(f"   Processing Time: {external_data.get('processing_time'):.2f}s")
        else:
            print(f"   ✗ FAILED: {external_response.text[:200]}")
            external_data = None
    except Exception as e:
        print(f"   ✗ ERROR: {str(e)}")
        external_data = None
    
    # Compare Results
    print("\n" + "="*70)
    print("COMPARISON")
    print("="*70)
    
    if local_data and external_data:
        prediction_match = local_data.get('prediction') == external_data.get('prediction')
        conf_diff = abs(local_data.get('confidence', 0) - external_data.get('confidence', 0))
        up_prob_diff = abs(local_data.get('up_probability', 0) - external_data.get('up_probability', 0))
        down_prob_diff = abs(local_data.get('down_probability', 0) - external_data.get('down_probability', 0))
        
        print(f"Prediction Match: {prediction_match} {'✓' if prediction_match else '✗'}")
        print(f"  Local: {local_data.get('prediction')}")
        print(f"  External: {external_data.get('prediction')}")
        print()
        print(f"Confidence Difference: {conf_diff:.6f}")
        print(f"  Local: {local_data.get('confidence'):.6f}")
        print(f"  External: {external_data.get('confidence'):.6f}")
        print()
        print(f"Up Probability Difference: {up_prob_diff:.6f}")
        print(f"  Local: {local_data.get('up_probability'):.6f}")
        print(f"  External: {external_data.get('up_probability'):.6f}")
        print()
        print(f"Down Probability Difference: {down_prob_diff:.6f}")
        print(f"  Local: {local_data.get('down_probability'):.6f}")
        print(f"  External: {external_data.get('down_probability'):.6f}")
        print()
        
        # Overall assessment
        if prediction_match and conf_diff < 0.0001 and up_prob_diff < 0.0001 and down_prob_diff < 0.0001:
            print("✓✓✓ IDENTICAL: Both APIs return the same values!")
        elif prediction_match and conf_diff < 0.01:
            print("✓ SIMILAR: Same prediction with minor numerical differences")
        else:
            print("✗ DIFFERENT: Significant differences detected")
    else:
        print("Cannot compare - one or both API calls failed")

if __name__ == "__main__":
    local_url = "http://localhost:5000"
    external_url = "https://model-api.replit.app"
    
    # Use model ID 44 (latest), SPY ticker, recent date
    model_id = 44
    ticker = "SPY"
    as_of_date = "2025-06-11"  # Historical date to avoid cache issues
    
    compare_predictions(local_url, external_url, model_id, ticker, as_of_date)
