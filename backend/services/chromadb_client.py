from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings
import os
from dotenv import load_dotenv
load_dotenv()

class ChromaDBClient:
    def __init__(self, collection_name: str = None, persist_directory: str = None):
        self.collection_name = collection_name or os.getenv("CHROMA_COLLECTION")
        self.persist_directory = persist_directory or os.getenv("CHROMA_PATH")
        
        embedding_model = HuggingFaceEmbeddings(
            model_name=f"{os.getenv('EMBEDDING_MODEL')}"
        )
        
        self.client = Chroma(
            collection_name=self.collection_name,
            persist_directory=self.persist_directory,
            embedding_function=embedding_model,
        )

    
    def get_context(self, query: str):
        retriever = self.client.similarity_search(query=query, k=8)
        return "\n\n".join([doc.page_content for doc in retriever])
