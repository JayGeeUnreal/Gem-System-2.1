import asyncio
import websockets
import json

async def test_social_stream_ws():
    SESSION_ID = "xxxxxxxxxxx" # Replace with your real session ID
    ws_url = "wss://io.socialstream.ninja:443"
    
    # 1. The Join Payload (knocking on the door)
    join_payload = {
        "join": SESSION_ID, 
        "out": 1, 
        "in": 2
    }
    
    # 2. The Chat Payload (delivering the message)
    # Target is left out entirely, as the developer suggested for the basic test
    chat_payload = {
        "action": "sendChat",
        "apiid": SESSION_ID,
        "value": "testing wss after join!"
    }
    
    print(f"Connecting to {ws_url}...")
    
    try:
        async with websockets.connect(ws_url) as ws:
            print("Connected! Joining session room...")
            
            # Send the join command first
            await ws.send(json.dumps(join_payload))
            
            # Tiny pause to let the server process the join
            await asyncio.sleep(0.1) 
            
            print("Joined! Sending chat message...")
            # Now send the actual chat message
            await ws.send(json.dumps(chat_payload))
            
            # Wait 1 second before hanging up so it safely travels over the network
            await asyncio.sleep(1)
            
            print("Successfully finished!")
            
    except Exception as e:
        print(f"Failed to send message. Error: {e}")

if __name__ == "__main__":
    asyncio.run(test_social_stream_ws())