#!/bin/bash

# Configuration
API_URL="http://localhost:8000/api/v1/dbs"
DB_NAME="test_db" # You might need to change this to an existing connection name

# Colors for output
GREEN='\033[0;32m'
RED='\033[0;31m'
NC='\033[0m' # No Color

echo "Testing Export API..."

# 1. Test CSV Export
echo -e "\n${GREEN}[1] Testing CSV Export...${NC}"
curl -X POST "${API_URL}/${DB_NAME}/export" \
  -H "Content-Type: application/json" \
  -d '{
    "sql": "SELECT 1 as id, '\''test'\'' as name",
    "format": "csv"
  }' \
  --output export_test.csv

if [ -f export_test.csv ]; then
    echo -e "CSV Content:"
    cat export_test.csv
    echo -e "\n${GREEN}CSV Export Test Passed${NC}"
    rm export_test.csv
else
    echo -e "${RED}CSV Export Test Failed${NC}"
fi

# 2. Test JSON Export
echo -e "\n${GREEN}[2] Testing JSON Export...${NC}"
curl -X POST "${API_URL}/${DB_NAME}/export" \
  -H "Content-Type: application/json" \
  -d '{
    "sql": "SELECT 1 as id, '\''test'\'' as name",
    "format": "json"
  }' \
  --output export_test.json

if [ -f export_test.json ]; then
    echo -e "JSON Content:"
    cat export_test.json
    echo -e "\n${GREEN}JSON Export Test Passed${NC}"
    rm export_test.json
else
    echo -e "${RED}JSON Export Test Failed${NC}"
fi
