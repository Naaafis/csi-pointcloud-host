Open WebUI is running in its own conda env... had a pytorch version fight earlier so i just spun up a fresh `openwebui` env to isolate it. python 3.11, pip install open-webui, open-webui serve. thats whats hosting the chat interface at localhost:8080 in my browser. all the chat, knowledge bases, embeddings.. running here on my machine. - terminal window to my right current tab

This other terminal is ollama serving granite4.1 30b. look at the model load logs.. all 65 layers offloaded to my M5 Max GPU through Apple Metal. 32 gigs of KV cache, 17 gigs of model weights, all on the GPU. the inference is happening fully on this laptop - no api calls, no cloud, no anthropic, no openai. those POST /v1/chat/completions lines down at the bottom are real requests landing on the local model.. 11 seconds for a small response, over a minute for the longer ones. thats the cost of running a 30b model on a laptop instead of someone elses datacenter.

I'm gonna be working with claude on this demo to show you how to setup RAG and what its significance is...

Claude is aware that I'm using this document to narrate the demo. You will see me ask the Open WebUI instance and OpenCode instance of the Granite 4.1 30B model a very specific question about the repo on the window above this window. You will see both instances fail to answer the question. Then you will see the question answered properly after we provide the instances of the model the proper context of the repo through the help of a vector database and Retreival Augmented Generation (RAG). 

As you see, Open WebUI failed to actually retreive the actual input tensor shape... I rejected access for OpenCode to try to deduce the shape by searching the file system, i want it to be able to do so from its context - which will be enriched with the RAG setup. 

I'm allowing claude to help control the flow of the demo, so we have mini-pauses in between "acts" as claude helps make sure the environment is not diverging from the planned path of the demo

The next stage should be to setup the RAG server using OpenCode itself. I will spin up an opencode instance with access to the filetree to my left.

the csi-pointcloud-host is a repo that will be accessible from my GitHub. That is where the rag-server will live. 

I'm gonna have claude write up the prompt to OpenCode to generate the RAG server and indexer (the file that walks the cloned repo above and uploads it to chromadb. The RAG server accesses the chromadb and augments relevent code snippets to prompts when requested.)

Asking claude to generate the prompt as I clone the repo in a new terminal...

Claude prompt to opencode to create the rag server:

```
Create a new Python file at exactly this path:

~/wifi-sensing-demo/csi-pointcloud-host/rag-server/main.py

This is a FastAPI server that wraps Ollama with RAG. It listens on port 11435 and forwards to Ollama at port 11434, injecting retrieved context from a ChromaDB index into the system prompt.

DO NOT search the codebase. DO NOT read other files. DO NOT ask questions. Just create the file with the contents specified below.

REQUIREMENTS:

1. OpenAI-compatible endpoints:
   - POST /v1/chat/completions (the main endpoint)
   - GET /v1/models (proxy through to Ollama at http://localhost:11434/v1/models — OpenCode needs this for model discovery)

2. For every /v1/chat/completions request:
   a. Parse the JSON body.
   b. Extract the last message with role="user" — this is the retrieval query.
   c. Query a ChromaDB collection named "csi_docs" using chromadb.PersistentClient(path="./chroma_db") for the top 5 most relevant chunks. IMPORTANT: fetch the collection lazily per request (so indexing AFTER startup is picked up), not at module import time.
   d. Build a context string by joining the chunks with "\n---\n" separators.
   e. Modify the messages array:
      - If the first message has role="system", prepend the context to its content using the prefix "Relevant context from the project documentation:\n\n" and the suffix "\n\n---\n\nOriginal system prompt:\n".
      - If there is no system message, insert one at index 0 with role="system" and content "Relevant context from the project documentation:\n\n{context}".
   f. Forward the modified request to http://localhost:11434/v1/chat/completions, preserving EVERY other field (model, temperature, tools, tool_choice, stream, etc).
   g. If stream=true, stream the upstream response back to the client byte-for-byte unchanged using FastAPI StreamingResponse + httpx async streaming. Otherwise return the JSON response unchanged.

3. CRITICAL — Tool-call passthrough:
   - If the request includes a "tools" field, it MUST be forwarded to Ollama untouched.
   - If the response includes "tool_calls" in any choice, they MUST be returned to the client untouched.
   - Do NOT parse, modify, or filter tool call payloads.
   - This is required so OpenCode keeps working through this proxy.

4. Error handling:
   - If the ChromaDB collection doesn't exist or the query returns 0 results, skip context injection and forward the original request unchanged. Log a warning, do not raise.
   - If Ollama is unreachable, return HTTP 502 with a JSON error body.

5. IMPORTANT: All httpx.AsyncClient() instances must use timeout=None so long LLM responses don't get cut off (default httpx timeout is 5s, which is too short).

6. CRITICAL — Streaming response lifecycle:
   - When stream=true, create the httpx client INSIDE an async generator function, not inside an `async with` block that wraps the return statement. The client must stay alive for the duration of streaming, which happens AFTER the handler returns. Correct pattern:
```
     if stream:
         async def stream_body():
             async with httpx.AsyncClient(timeout=None) as c:
                 async with c.stream("POST", forward_url, json=body) as resp:
                     async for chunk in resp.aiter_bytes():
                         yield chunk
         return StreamingResponse(stream_body(), media_type="text/event-stream")
```

7. Use these dependencies and ONLY these:
   - fastapi
   - uvicorn[standard]
   - httpx
   - chromadb

8. At the bottom of the file, add:
   if __name__ == "__main__":
       import uvicorn
       uvicorn.run(app, host="0.0.0.0", port=11435)

9. After creating the file, print exactly these two shell commands (do not run them):
   pip install fastapi "uvicorn[standard]" httpx chromadb
   python ~/wifi-sensing-demo/csi-pointcloud-host/rag-server/main.py

Write the file now. Target around 120 lines of Python. Be concise.
```

I'm gonna make sure the opencode settings afterwards are setup so that openCode directly hits the server when trying to reach the LLM (granite 4.1 30b)

This was the settings required to make sure opencode actually hits the server when its running:

```
cat > ~/.config/opencode/opencode.json <<'EOF'
{
  "$schema": "https://opencode.ai/config.json",
  "enabled_providers": ["rag-proxy"],
  "model": "rag-proxy/granite4.1:30b",
  "small_model": "rag-proxy/granite4.1:30b",
  "agent": {
    "build": {
      "model": "rag-proxy/granite4.1:30b"
    },
    "plan": {
      "model": "rag-proxy/granite4.1:30b"
    }
  },
  "provider": {
    "rag-proxy": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "RAG Proxy",
      "options": {
        "baseURL": "http://localhost:11435/v1"
      },
      "models": {
        "granite4.1:30b": {
          "tools": true,
          "name": "Granite via RAG"
        }
      }
    }
  }
}
EOF
```

btw you just saw the server show up in real time as opencode wrote it into the appropriate location as requested

we're about to start the proxy

the proxy is now running, you will see opencode requests hit the proxy whenever we make requests to opencode.

we need to create/setup an indexer... claude is just doing that himself right now - you see it just showed up under rag-server... pretty cool right...

We're going to run the indexer to update our chromadb

okay we have a proxy running, and we have chromadb setup with context of the csi2pointcloud repo... now lets open a new instance of opencode in a location that has no access to the repo and ask the question from the beginning again...

You see the proxy was hit as I requested OpenCode for the question again... it should be able to answer the question this time without trying to search my filepaths for clues on where the repo is... 

In the meantime, you can see that OpenWebUI originally did not know how to answer the question, and it generalized. Im not gonna setup the knowledge base in Open WebUI, and ask the question again using a model that has access to the knowledge base, and it should be able to answer the question correcly...

OpenCode is missing the 2 from the input shape, i wonder what thats about. I bet Open WebUI's knowledge base setup would be more robust against something like this... 

I'm gonna complain to claude about the OpenCode response:

Input shape: [batch_size, num_antennas, num_subcarriers, num_time_slices]  
- batch_size: Number of CSI samples processed together.  
- num_antennas: Spatial antenna count (the number of receive antennas).  
- num_subcarriers: Frequency‑domain dimension – how many OFDM subcarriers are captured for each antenna.  
- num_time_slices: Temporal dimension – successive time snapshots of the CSI data.  
So, if batch_size=16, num_antennas=3, num_subcarriers=114, and num_time_slices=10, the tensor shape is [16, 3, 114, 10].

Claude is suggesting providing additional retreivals for OpenCode when we ask the question.. lets try that:


... regardless, the RAG proxy and the Open WebUI knowledge base setup is complete as we can clearly see both instances of the LLM gained context.

So there you have it RAG!!! 

Perfecting it is a different matter, usually it takes a few iterations, and having a subject matter expert on the kinds of bugs we see (Claude) helps us setup a proper knowledge base...

Later!!

p.s. i'm personally also not sure what that last input dimension is supposed to represent, gotta go study bye!!

Turns out that 2 stands for amplitude and phase...