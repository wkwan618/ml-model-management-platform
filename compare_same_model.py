#!/usr/bin/env python3
"""
Compare predictions from local API vs external API using the SAME MODEL (different IDs)
"""
import requests
import json

def compare_same_model():
    """Compare predictions from both APIs using the same model name"""
    
    local_model_id = 44
    external_model_id = 45
    model_name = "Model-basic5D-5-18_Nov_2025_checkpoint"
    ticker = "SPY"
    as_of_date = "2025-06-11"
    
    print(f"Comparing predictions for SAME MODEL:")
    print(f"  Model Name: {model_name}")
    print(f"  Local Model ID: {local_model_id}")
    print(f"  External Model ID: {external_model_id}")
    print(f"  Ticker: {ticker}")
    print(f"  Date: {as_of_date}")
    print("="*70)
    
    # Test Local API
    print("\n1. LOCAL API")
    local_payload = {
        "ticker": ticker,
        "asOfDate": as_of_date,
        "lookbackDays": "5",
        "modelId": local_model_id,
        "bypassCache": True
    }
    
    try:
        local_response = requests.post(
            "http://localhost:5000/api/predict",
            json=local_payload,
            timeout=90
        )
        
        if local_response.status_code == 200:
            local_data = local_response.json()
            print(f"   ✓ SUCCESS")
            print(f"   Prediction: {local_data.get('prediction')}")
            print(f"   Confidence: {local_data.get('confidence'):.6f}")
            print(f"   Up Probability: {local_data.get('up_probability'):.6f}")
            print(f"   Down Probability: {local_data.get('down_probability'):.6f}")
            print(f"   Processing Time: {local_data.get('processing_time'):.2f}s")
        else:
            print(f"   ✗ FAILED: {local_response.text[:200]}")
            local_data = None
    except Exception as e:
        print(f"   ✗ ERROR: {str(e)}")
        local_data = None
    
    # Test External API
    print("\n2. EXTERNAL API")
    external_payload = {
        "ticker": ticker,
        "asOfDate": as_of_date,
        "lookbackDays": "5",
        "modelId": external_model_id,
        "bypassCache": True
    }
    
    try:
        external_response = requests.post(
            "https://model-api.replit.app/api/predict",
            json=external_payload,
            timeout=90,
            verify=False
        )
        
        if external_response.status_code == 200:
            external_data = external_response.json()
            print(f"   ✓ SUCCESS")
            print(f"   Prediction: {external_data.get('prediction')}")
            print(f"   Confidence: {external_data.get('confidence'):.6f}")
            print(f"   Up Probability: {external_data.get('up_probability'):.6f}")
            print(f"   Down Probability: {external_data.get('down_probability'):.6f}")
            print(f"   Processing Time: {external_data.get('processing_time'):.2f}s")
        else:
            print(f"   ✗ FAILED: {external_response.text[:200]}")
            external_data = None
    except Exception as e:
        print(f"   ✗ ERROR: {str(e)}")
        external_data = None
    
    # Compare Results
    print("\n" + "="*70)
    print("COMPARISON RESULTS")
    print("="*70)
    
    if local_data and external_data:
        prediction_match = local_data.get('prediction') == external_data.get('prediction')
        conf_diff = abs(local_data.get('confidence', 0) - external_data.get('confidence', 0))
        up_prob_diff = abs(local_data.get('up_probability', 0) - external_data.get('up_probability', 0))
        down_prob_diff = abs(local_data.get('down_probability', 0) - external_data.get('down_probability', 0))
        
        print(f"\nPrediction Match: {'✓ YES' if prediction_match else '✗ NO'}")
        print(f"  Local:    {local_data.get('prediction')}")
        print(f"  External: {external_data.get('prediction')}")
        
        print(f"\nConfidence Difference: {conf_diff:.6f}")
        print(f"  Local:    {local_data.get('confidence'):.6f}")
        print(f"  External: {external_data.get('confidence'):.6f}")
        
        print(f"\nUp Probability Difference: {up_prob_diff:.6f}")
        print(f"  Local:    {local_data.get('up_probability'):.6f}")
        print(f"  External: {external_data.get('up_probability'):.6f}")
        
        print(f"\nDown Probability Difference: {down_prob_diff:.6f}")
        print(f"  Local:    {local_data.get('down_probability'):.6f}")
        print(f"  External: {external_data.get('down_probability'):.6f}")
        
        print("\n" + "="*70)
        # Overall assessment
        if prediction_match and conf_diff < 0.00001:
            print("✓✓✓ IDENTICAL: Both APIs return exactly the same values!")
        elif prediction_match and conf_diff < 0.001:
            print("✓✓ NEARLY IDENTICAL: Same prediction, tiny numerical differences")
        elif prediction_match:
            print("✓ SIMILAR: Same prediction but noticeable numerical differences")
        else:
            print("✗ DIFFERENT: Different predictions - models may not be the same")
    else:
        print("Cannot compare - one or both API calls failed")

if __name__ == "__main__":
    compare_same_model()
