#!/usr/bin/env python3
"""
Test if external API accepts modelId parameter
"""
import requests
import json
import sys

def test_external_api(base_url):
    """Test if the external API accepts modelId parameter"""
    
    # Ensure URL has proper scheme
    if not base_url.startswith('http'):
        base_url = f'https://{base_url}'
    
    # Remove trailing slash
    base_url = base_url.rstrip('/')
    
    endpoint = f"{base_url}/api/predict"
    
    print(f"Testing external API at: {endpoint}")
    print("="*60)
    
    # Test 1: With modelId
    print("\n1. Testing WITH modelId parameter...")
    payload_with_model = {
        "ticker": "SPY",
        "asOfDate": "2025-06-11",
        "lookbackDays": "5",
        "modelId": 41  # Example model ID
    }
    
    try:
        print(f"   Request: {json.dumps(payload_with_model, indent=2)}")
        response = requests.post(endpoint, json=payload_with_model, timeout=30, verify=False)
        print(f"   Status Code: {response.status_code}")
        
        if response.status_code == 200:
            result = response.json()
            print(f"   ✓ SUCCESS - API accepts modelId")
            print(f"   Response preview: {json.dumps({k: v for k, v in list(result.items())[:5]}, indent=2)}")
            if 'model_id' in result:
                print(f"   Returned model_id: {result['model_id']}")
        else:
            print(f"   ✗ FAILED")
            print(f"   Response: {response.text[:200]}")
    except Exception as e:
        print(f"   ✗ ERROR: {str(e)}")
    
    # Test 2: Without modelId (baseline)
    print("\n2. Testing WITHOUT modelId parameter (baseline)...")
    payload_without_model = {
        "ticker": "SPY",
        "asOfDate": "2025-06-11",
        "lookbackDays": "5"
    }
    
    try:
        print(f"   Request: {json.dumps(payload_without_model, indent=2)}")
        response = requests.post(endpoint, json=payload_without_model, timeout=30, verify=False)
        print(f"   Status Code: {response.status_code}")
        
        if response.status_code == 200:
            result = response.json()
            print(f"   ✓ SUCCESS - API works without modelId (uses default)")
            if 'model_id' in result:
                print(f"   Default model_id: {result['model_id']}")
        else:
            print(f"   ✗ FAILED")
            print(f"   Response: {response.text[:200]}")
    except Exception as e:
        print(f"   ✗ ERROR: {str(e)}")
    
    print("\n" + "="*60)
    print("Test complete!")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 test_external_api.py <base_url>")
        print("Example: python3 test_external_api.py model-api-username.replit.app")
        sys.exit(1)
    
    test_external_api(sys.argv[1])
