# AMS RAG - University AI Assistant

A Retrieval-Augmented Generation (RAG) system designed for university assistance, providing intelligent responses about documents, courses, and general university information.


## ✨ Features

- **Course Information**: Get information about curriculum and courses
- **File Download**: Direct access to relevant documents
- **Real-time Chat**: Interactive chat interface with typing indicators


## 🔧 Configuration

The system uses several storage and processing services:

- **ChromaDB**: Vector database for document embeddings
- **MinIO**: Object storage for document files
- **PostgreSQL**: Metadata of documents
- **LLM Integration**: Language model for generating responses

## 💬 Usage

1. Open the web interface in your browser
2. Type your question in the chat input
3. The system will:
   - Search relevant documents using vector similarity
   - Generate contextual responses
   - Provide download links for relevant files

### Example Queries

- "Give me the statistics courses."
- "Tell me about the AMS curriculum in year 5"
- "Show me regulations about..."

## 🎯 Key Components

### Backend Services

- [`main.py`](backend/main.py) - FastAPI application server
- [`llm/llm.py`](backend/llm/llm.py) - Language model integration
- [`services/chromadb_client.py`](backend/services/chromadb_client.py) - Vector database operations
- [`services/minio_client.py`](backend/services/minio_client.py) - File storage operations

### Frontend Features

- [`script.js`](web-v2/script.js) - Chat functionality and API integration
- [`index.html`](web-v2/index.html) - User interface
- [`style.css`](web-v2/style.css) - Visual styling

