from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings
import os
import re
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
        docs = self.client.similarity_search(query=query, k=8)

        # "year 5" style questions often rank poorly on embeddings alone, so
        # also pull chunks tagged with that year and put them first.
        for year in self._years_in(query):
            try:
                tagged = self.client.similarity_search(
                    query=query, k=4, filter={f"year_{year}": True}
                )
            except Exception:
                continue
            seen = {d.page_content for d in docs}
            docs = [*[d for d in tagged if d.page_content not in seen], *docs]

        return "\n\n".join(self._labelled(doc) for doc in docs)

    @staticmethod
    def _labelled(doc) -> str:
        title = (doc.metadata or {}).get("title")
        return f"[{title}]\n{doc.page_content}" if title else doc.page_content

    @staticmethod
    def _years_in(query: str) -> list[int]:
        years = {int(y) for y in re.findall(r"\b(?:year|yr)\s*(\d)\b", query, re.IGNORECASE)}
        return sorted(y for y in years if 1 <= y <= 7)
