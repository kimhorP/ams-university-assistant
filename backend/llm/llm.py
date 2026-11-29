from collections.abc import Iterator

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openrouter import ChatOpenRouter
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    trim_messages,
)
from langchain_core.messages.utils import count_tokens_approximately
from langchain_core.prompts import PromptTemplate
from pydantic import BaseModel, Field
from typing import Literal
from services.chromadb_client import ChromaDBClient
from services.postgre_client import DBClient
from services.silo_client import SiloClient
import os
import re
from dotenv import load_dotenv

load_dotenv()

# Short-term memory budget: older turns beyond this are dropped from the prompt.
HISTORY_MAX_TOKENS = 1200

CONDENSE_TEMPLATE = """Given the conversation below and a follow-up question, rewrite the follow-up as a standalone question that names every subject it refers to. Return only the rewritten question.

Conversation:
{conversation}

Follow-up question: {query}

Standalone question:"""

ANSWER_SYSTEM_TEMPLATE = """Answer the user's question using only the context below.

Each passage starts with its document title in brackets. A passage titled with the AMS curriculum lists courses by "Year N, Semester M"; those lists are the AMS curriculum for that year.

If the context covers the question, answer it directly and completely. Only say "I don't know." when nothing in the context is relevant to the question.

Context:
{context}"""


# Words that mean the user wants a file. Checked before the LLM classifier.
DOCUMENT_KEYWORDS = re.compile(
    r"\b(exercises?|td\d*|tp\d*|pdfs?|files?|downloads?|documents?|lecture notes?)\b",
    re.IGNORECASE,
)

INTENT_TEMPLATE = """Classify the user's latest message into exactly one category.

- Document Request: the user wants a file (exercise sheets, TD/TP, lecture notes, syllabus file, a PDF or download).
- General Information: the user asks a question about courses, curriculum, schedules, regulations, or the institute, and wants an answer in text.

Recent conversation (for follow-ups such as "what about year 5?"):
{recent}

Latest message: "{query}"

Answer with only the category name."""


class DocumentClassification(BaseModel):
    category: Literal["PGM", "Statistics"] = Field(description="The category of the document")
    sub_type: Literal["Lecture", "Exercise", "Reference", "Syllabus", "Lecture Notes"] = Field(
        description="The sub-type of the document"
    )


def _content_text(message) -> str:
    """Plain text of a model message. Gemini returns content as a list of parts."""
    content = message.content
    if isinstance(content, str):
        return content
    return "".join(
        part.get("text", "") if isinstance(part, dict) else str(part)
        for part in content
    )


def build_chat_model():
    """Gemini when GEMINI_API_KEY is set, otherwise OpenRouter."""
    gemini_key = os.getenv("GEMINI_API_KEY")
    if gemini_key:
        return ChatGoogleGenerativeAI(
            model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            google_api_key=gemini_key,
            timeout=60,
            max_retries=1,
        )
    return ChatOpenRouter(
        api_key=os.getenv("OPENROUTER_API_KEY"),
        model=os.getenv("OPENROUTER_MODEL"),
    )


class LLMClient:
    def __init__(self):
        self.llm = build_chat_model()
        self.chromadb = ChromaDBClient()
        self.postgres = DBClient()
        self.silo = SiloClient()

    def detect_intent_agent(self, query: str, history: list[tuple[str, str]] | None = None) -> str:
        if DOCUMENT_KEYWORDS.search(query):
            return "Document Request"

        recent = "\n".join(
            f"{'User' if role == 'user' else 'Assistant'}: {content[:300]}"
            for role, content in (history or [])[-4:]
        ) or "(none)"
        prompt = INTENT_TEMPLATE.format(recent=recent, query=query)
        response = self.llm.invoke(prompt)
        return _content_text(response).strip()

    def document_agent(self, query: str) -> str:
        # Step 1: Classify document type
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
            
            response_text = _content_text(classification_response).strip()
            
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
            link = self.silo.get_presigned_url(doc["file_path"])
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
        return _content_text(final_response).strip()

    def _history_messages(self, history: list[tuple[str, str]]) -> list[BaseMessage]:
        """Convert stored (role, content) rows into messages, trimmed to the memory budget."""
        messages: list[BaseMessage] = [
            HumanMessage(content=content) if role == "user" else AIMessage(content=content)
            for role, content in history
        ]
        return trim_messages(
            messages,
            max_tokens=HISTORY_MAX_TOKENS,
            token_counter=count_tokens_approximately,
            strategy="last",
            start_on="human",
            include_system=False,
        )

    def condense_question(self, query: str, history: list[BaseMessage]) -> str:
        """Rewrite a follow-up into a standalone question so retrieval can find its subject."""
        if not history:
            return query
        conversation = "\n".join(
            f"{'User' if message.type == 'human' else 'Assistant'}: {message.content}"
            for message in history
        )
        prompt = CONDENSE_TEMPLATE.format(conversation=conversation, query=query)
        standalone = _content_text(self.llm.invoke(prompt)).strip()
        return standalone or query

    def _answer_messages(self, query: str, history: list[tuple[str, str]]) -> list[BaseMessage]:
        past = self._history_messages(history)
        standalone = self.condense_question(query, past)
        context = self.chromadb.get_context(standalone)
        return [
            SystemMessage(content=ANSWER_SYSTEM_TEMPLATE.format(context=context)),
            *past,
            HumanMessage(content=query),
        ]

    def context_agent(self, query: str, history: list[tuple[str, str]] | None = None) -> str:
        messages = self._answer_messages(query, history or [])
        response = self.llm.invoke(messages)
        return _content_text(response).strip()

    def stream_answer(self, query: str, history: list[tuple[str, str]] | None = None) -> Iterator[str]:
        """Yield answer text as the model produces it."""
        messages = self._answer_messages(query, history or [])
        for chunk in self.llm.stream(messages):
            text = _content_text(chunk)
            if text:
                yield text
