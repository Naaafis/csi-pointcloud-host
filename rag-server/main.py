import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
import httpx

logger = logging.getLogger(__name__)

app = FastAPI()

OLLAMA_BASE = "http://localhost:11434"


def _get_chroma_collection():
    import chromadb

    client = chromadb.PersistentClient(path="./chroma_db")
    return client.get_collection("csi_docs")


@app.get("/v1/models")
async def get_models():
    async with httpx.AsyncClient(timeout=None) as c:
        resp = await c.get(f"{OLLAMA_BASE}/v1/models")
        return resp.json()


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    body = await request.json()
    messages = body.get("messages", [])

    query = None
    for msg in reversed(messages):
        if msg.get("role") == "user":
            query = msg["content"]
            break

    if query:
        try:
            collection = _get_chroma_collection()
            results = collection.query(query_texts=[query], n_results=10)
            documents = results.get("documents")
            chunks = documents[0] if documents and documents[0] else []
            if chunks:
                context = "\n---\n".join(chunks)
                if messages and messages[0].get("role") == "system":
                    messages[0]["content"] = (
                        "Relevant context from the project documentation:\n\n"
                        + context
                        + "\n\n---\n\nOriginal system prompt:\n"
                        + messages[0]["content"]
                    )
                else:
                    messages.insert(
                        0,
                        {
                            "role": "system",
                            "content": f"Relevant context from the project documentation:\n\n{context}",
                        },
                    )
                body["messages"] = messages
        except Exception:
            logger.warning("ChromaDB query failed, forwarding without context", exc_info=True)

    forward_url = f"{OLLAMA_BASE}/v1/chat/completions"

    if body.get("stream", False):

        async def stream_body():
            async with httpx.AsyncClient(timeout=None) as c:
                async with c.stream("POST", forward_url, json=body) as resp:
                    async for chunk in resp.aiter_bytes():
                        yield chunk

        return StreamingResponse(stream_body(), media_type="text/event-stream")

    try:
        async with httpx.AsyncClient(timeout=None) as c:
            resp = await c.post(forward_url, json=body)
            return resp.json()
    except httpx.ConnectError:
        return JSONResponse(status_code=502, content={"error": "Ollama is unreachable"})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=11435)
