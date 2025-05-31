from langchain_groq import ChatGroq
from langchain_core.prompts import PromptTemplate
from langchain.output_parsers import PydanticOutputParser
from pydantic import BaseModel, Field
from typing import Literal
from services.chromadb_client import ChromaDBClient
from services.postgre_client import DBClient
from services.minio_client import MinioClient
import os
from dotenv import load_dotenv
# Load environment variables
load_dotenv()

class DocumentClassification(BaseModel):
    category: Literal["PGM", "Statistics"] = Field(description="The category of the document")
    sub_type: Literal["Lecture", "Exercise", "Reference", "Syllabus", "Lecture Notes"] = Field(
        description="The sub-type of the document"
    )


class LLMClient:
    def __init__(self):
        self.llm = ChatGroq(
            api_key=os.getenv("GROQ_API_KEY"), 
            model=os.getenv("GROQ_MODEL")
        )
        self.chromadb = ChromaDBClient()
        self.postgres = DBClient()
        self.minio = MinioClient()

    def detect_intent_agent(self, query: str) -> str:
        prompt_template = PromptTemplate(
            input_variables=["query"],
            template="""
            Determine the user's intent based on the following query:
            User query: "{query}"

            Classify the query into one of the following categories:
            - General Information
            - Document Request

            Answer with only the category name.
            """
        )
        prompt = prompt_template.format(query=query)
        response = self.llm.invoke(prompt)
        return response.content.strip()

    def document_agent(self, query: str) -> str:
        # Step 1: Classify document type with a simpler approach
        classification_prompt = PromptTemplate(
            template="""
            Classify the user's query into the appropriate category and sub-type.

            Categories: PGM, Statistics  
            Sub-types: Lecture, Exercise, Reference, Syllabus, Lecture Notes

            User query: {query}

            Respond with ONLY a JSON object in this exact format:
            {{"category": "PGM", "sub_type": "Exercise"}}

            No explanations, no additional text, just the JSON.
            """,
            input_variables=["query"]
        )

        prompt = classification_prompt.format(query=query)
        classification_response = self.llm.invoke(prompt)
        
        try:
            import json
            import re
            
            response_text = classification_response.content.strip()
            
            # Extract JSON using regex
            json_match = re.search(r'\{.*?\}', response_text, re.DOTALL)
            if json_match:
                json_str = json_match.group(0)
                data = json.loads(json_str)
                classification = DocumentClassification(**data)
            else:
                raise ValueError("No JSON found in response")
                
        except Exception as e:
            print(f"Classification parsing error: {e}")
            print(f"Raw response: {response_text}")
            # Default fallback
            classification = DocumentClassification(category="PGM", sub_type="Exercise")

        # Step 2: Query DB and retrieve file paths
        documents = self.postgres.get_documents_by_category_and_subtype(
            category=classification.category,
            sub_type=classification.sub_type
        )

        # Step 3: Convert file paths to links
        links = []
        for doc in documents:
            link = self.minio.get_presigned_url(doc["file_path"])
            if link:
                links.append(f"{doc['file_name']}: {link}")

        # Step 4: Compose final response
        if not links:
            return "Sorry, I couldn't find any documents matching your request."
        
        response_prompt = PromptTemplate(
            input_variables=["links"],
            template="""
        Return only the following text format, with no greeting or extra message.

        You have requested the following files:

        {links}

        Please click on the links to download the files.
        """
        )


        formatted_links = "\n".join(links)
        final_prompt = response_prompt.format(links=formatted_links)
        final_response = self.llm.invoke(final_prompt)
        return final_response.content.strip()

    def context_agent(self, query: str) -> str:
        # Step 1: Retrieve context from ChromaDB
        context = self.chromadb.get_context(query)
        prompt_template = PromptTemplate(
            input_variables=["query", "context"],
            template="""
        Use the following context to answer the question at the end.
        If the answer is not contained in the context, say "I don't know."

        Context:
        {context}

        Question: {query}

        Answer:
        """
        )
        formatted_prompt = prompt_template.format(query=query, context=context)
        response = self.llm.invoke(formatted_prompt)
        return response.content.strip()
