"""Export service for query results."""

import csv
import io
import json
from typing import List, Dict, Any

def to_csv(data: List[Dict[str, Any]], columns: List[str]) -> str:
    """
    Convert list of dictionaries to CSV string.

    Args:
        data: List of dictionaries (rows)
        columns: List of column names (headers)

    Returns:
        CSV string
    """
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=columns)
    
    writer.writeheader()
    writer.writerows(data)
    
    return output.getvalue()

def to_json(data: List[Dict[str, Any]]) -> str:
    """
    Convert list of dictionaries to JSON string.
    
    Args:
        data: List of dictionaries (rows)
        
    Returns:
        JSON string
    """
    # Use ensure_ascii=False to support non-ASCII characters (e.g., Chinese)
    # Use indent=2 for better readability
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)
