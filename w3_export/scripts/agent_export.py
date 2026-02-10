import os
import argparse
import json
import httpx
from openai import OpenAI

# API Configuration
API_BASE_URL = "http://127.0.0.1:8000/api/v1"
DB_NAME = "test_db"  # Default database for demo

def export_query(sql: str, format: str = "csv") -> str:
    """
    Execute SQL query and export results to a file.
    """
    print(f"Calling export API with SQL: {sql}, Format: {format}")
    
    url = f"{API_BASE_URL}/dbs/{DB_NAME}/export"
    try:
        response = httpx.post(
            url,
            json={"sql": sql, "format": format},
            timeout=30.0
        )
        response.raise_for_status()
        
        # Get filename from headers or default
        content_disposition = response.headers.get("content-disposition", "")
        filename = "export.dat"
        if "filename=" in content_disposition:
            filename = content_disposition.split("filename=")[1].strip('"')
            
        # Save file
        with open(filename, "wb") as f:
            f.write(response.content)
            
        return f"Successfully exported data to {filename}"
        
    except httpx.HTTPStatusError as e:
        return f"API Error: {e.response.text}"
    except Exception as e:
        return f"Export failed: {str(e)}"

def run_agent(query: str):
    client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
    
    tools = [
        {
            "type": "function",
            "function": {
                "name": "export_query",
                "description": "Execute a SQL query and export the results to a file (CSV or JSON).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "sql": {
                            "type": "string",
                            "description": "The SQL query to execute, e.g., 'SELECT * FROM users LIMIT 10'"
                        },
                        "format": {
                            "type": "string",
                            "enum": ["csv", "json"],
                            "description": "The output format of the file."
                        }
                    },
                    "required": ["sql", "format"]
                }
            }
        }
    ]
    
    messages = [
        {"role": "system", "content": f"You are a helpful database assistant. You can query the database '{DB_NAME}' and export data. Table schema: users(id, name, email)."},
        {"role": "user", "content": query}
    ]
    
    print(f"User Query: {query}")
    
    completion = client.chat.completions.create(
        model="gpt-4",
        messages=messages,
        tools=tools,
        tool_choice="auto"
    )
    
    response_message = completion.choices[0].message
    tool_calls = response_message.tool_calls
    
    if tool_calls:
        for tool_call in tool_calls:
            function_name = tool_call.function.name
            function_args = json.loads(tool_call.function.arguments)
            
            if function_name == "export_query":
                result = export_query(
                    sql=function_args.get("sql"),
                    format=function_args.get("format")
                )
                print(f"Tool Result: {result}")
                
                # Add tool result to conversation
                messages.append(response_message)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "name": function_name,
                    "content": result
                })
                
                # Get final response
                second_response = client.chat.completions.create(
                    model="gpt-4",
                    messages=messages
                )
                print(f"Agent Response: {second_response.choices[0].message.content}")
    else:
        print(f"Agent Response: {response_message.content}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AI Agent for Database Export")
    parser.add_argument("--query", type=str, required=True, help="Natural language query")
    parser.add_argument("--db", type=str, default="test_db", help="Database name")
    
    args = parser.parse_args()
    DB_NAME = args.db
    
    if not os.environ.get("OPENAI_API_KEY"):
        print("Error: OPENAI_API_KEY environment variable not set.")
        exit(1)
        
    run_agent(args.query)
