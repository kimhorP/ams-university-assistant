from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from llm.llm import LLMClient

app = FastAPI(title="University Chatbot API", description="RAG-based chatbot for university documents")

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
llm_client = LLMClient()

class QueryRequest(BaseModel):
    query: str

@app.get("/")
def health_check():
    return {"status": "healthy", "message": "University Chatbot API is running"}

@app.post("/ask")
def ask(request: QueryRequest):
    query = request.query
    intent = llm_client.detect_intent_agent(query).strip()

    if "Document Request" in intent:
        response = llm_client.document_agent(query)  
    elif "General Information" in intent:
        response = llm_client.context_agent(query)   
    else:
        response = "Sorry, I couldn't understand your request."

    return {"intent": intent, "response": response}
