#!/bin/bash

# Test cache bypass functionality

BASE_URL="http://localhost:5000"

echo "=== TEST 1: Normal prediction (cache enabled) ==="
curl -X POST "$BASE_URL/api/predict" \
  -H "Content-Type: application/json" \
  -d '{
    "ticker": "SPY",
    "asOfDate": "2024-06-11",
    "lookbackDays": "5"
  }' | jq '.timing'

echo -e "\n\n=== TEST 2: Same prediction with bypassCache=true ==="
curl -X POST "$BASE_URL/api/predict" \
  -H "Content-Type: application/json" \
  -d '{
    "ticker": "SPY",
    "asOfDate": "2024-06-11",
    "lookbackDays": "5",
    "bypassCache": true
  }' | jq '.timing'

echo -e "\n\n=== TEST 3: Prediction for today (should auto-bypass) ==="
TODAY=$(date +%Y-%m-%d)
curl -X POST "$BASE_URL/api/predict" \
  -H "Content-Type: application/json" \
  -d "{
    \"ticker\": \"SPY\",
    \"asOfDate\": \"$TODAY\",
    \"lookbackDays\": \"5\"
  }" | jq '.timing'

echo -e "\n\nTests complete!"
