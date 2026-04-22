import asyncio
import httpx

# ==========================================
# 1. CONFIGURATION (FILL THESE IN)
# ==========================================
config = {
    'social_stream_enabled': True,
    
    # List the platforms you want to test sending to (e.g., 'youtube', 'twitch', 'all')
    'social_stream_targets': ['all'], 
    
    # The base URL of your Social Stream Ninja instance. 
    # Usually something like 'http://127.0.0.1:8080' or a remote URL
    'social_stream_api_url': 'https://io.socialstream.ninja', 
    
    # Your Social Stream Ninja Session ID (found in your SSN extension/dock)
    'social_stream_session_id': 'xxxxxxxxxxx' 
}

# ==========================================
# 2. THE FUNCTION (Adapted from your code)
# ==========================================
async def send_to_social_stream(text_to_send: str):
    if not config.get('social_stream_enabled', False) or not text_to_send: 
        print("Skipped: Social stream is disabled or text is empty.")
        return
        
    targets = config.get('social_stream_targets', [])
    api_url = config.get('social_stream_api_url')
    session_id = config.get('social_stream_session_id')
    
    async def send_one(target):
        # Constructing the URL based on your snippet
        url = f"{api_url}/{session_id}"
        payload = {"action": "sendChat", "value": text_to_send, "target": target}
        
        print(f"  -> Attempting to send to '{url}' with payload: {payload}")
        
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.post(url, json=payload)
                
                # Check if the request was actually successful (HTTP 200-299)
                if response.is_success:
                    print(f"  [SUCCESS] -> Social sent to '{target}'. (Status Code: {response.status_code})")
                else:
                    print(f"  [WARNING] -> Sent to '{target}', but got bad status code: {response.status_code}")
                    print(f"  Response text: {response.text}")
                    
        except httpx.ConnectError:
            print(f"  [ERROR] -> Failed to connect to {api_url}. Is Social Stream Ninja running?")
        except Exception as e: 
            print(f"  [ERROR] -> Social failed '{target}': {type(e).__name__} - {e}")
    
    print(f"\nMCP INFO: Broadcasting to Social Stream: {targets}")
    # Async gather to run requests concurrently
    await asyncio.gather(*(send_one(t) for t in targets))
    print("MCP INFO: Social broadcast done.\n")

# ==========================================
# 3. TEST EXECUTION
# ==========================================
async def main():
    test_message = "🤖 Hello! This is a test message from the standalone Python script."
    print("Starting Social Stream Ninja connection test...")
    await send_to_social_stream(test_message)

if __name__ == "__main__":
    # This runs the async main function
    asyncio.run(main())