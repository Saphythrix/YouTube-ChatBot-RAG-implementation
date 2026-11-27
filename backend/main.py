import os
import time
from dotenv import load_dotenv
from fastapi import FastAPI,HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from youtube_transcript_api import YouTubeTranscriptApi, TranscriptsDisabled
from langchain_google_genai import GoogleGenerativeAIEmbeddings, ChatGoogleGenerativeAI
from langchain_community.vectorstores import FAISS
from langchain_core.prompts import PromptTemplate
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.runnables import RunnableParallel, RunnablePassthrough, RunnableLambda
from langchain_core.output_parsers import StrOutputParser

load_dotenv()

app=FastAPI()

@app.get("/")
def home():
    return {"message": "YouTube Chatbot API is running"}

# Allow the Chrome extension to call this local server
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=['*'],

)

# In-memory cache: { "video_id": vector_store }
vector_stores={}

# embeddings = GoogleGenerativeAIEmbeddings(
#     model="models/gemini-embedding-001",
#     google_api_key=os.environ["GEMINI_API_KEY"],
#     transport="rest"
# )
from langchain_huggingface import HuggingFaceEmbeddings

embeddings = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2",
    model_kwargs={"device": "cpu"},
    encode_kwargs={"normalize_embeddings": True}
)

llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash",
    google_api_key=os.environ["GEMINI_API_KEY"],
    temperature=0.3
)

prompt=PromptTemplate(
    template="""
    You are a helpful YouTube video assistant.
    Answer ONLY from the provided transcript context.
    If the context is insufficient, just say you don't know.

    Context:
    {context}

    Question: {question}
    """,
    input_variables=["context", "question"]
)

class IngestionRequest(BaseModel):
    video_id:str

class ChatRequest(BaseModel):
    video_id:str
    question:str

def format_docs(retrieved_docs):
    return "\n\n".join(docs.page_content for docs in retrieved_docs)

@app.post("/ingest")
def ingest_video(req:IngestionRequest):
    video_id=req.video_id

    # Skip re-indexing if already loaded in memory
    if video_id in vector_stores:
        return {"status":"ready","message":"Transcript already indexed"}

    try:
        ytt_api=YouTubeTranscriptApi()
        fetched_transcript=ytt_api.fetch(video_id,languages=["en"])
        transcript=" ".join(chunk.text for chunk in fetched_transcript.snippets)

    except TranscriptsDisabled:
        raise HTTPException(status_code=400, detail="Captions are disabled for this video.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not fetch transcript: {str(e)}")


    # Split text (Step 1b from your notebook)
    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
    chunks = splitter.create_documents([transcript])

    batch_size=50
    store=None
    for i in range(0,len(chunks),batch_size):
        batch=chunks[i:i+batch_size]
        if store is None:
            store=FAISS.from_documents(batch,embeddings)

        else:
            store.add_documents(batch)
        if i+batch_size<len(chunks):
            time.sleep(15)

    vector_stores[video_id]=store
    return {"status": "ready", "chunks": len(chunks)}

@app.post("/chat")
def chat_with_video(req:ChatRequest):
    if req.video_id not in vector_stores:
        raise HTTPException(status_code=404, detail="Video not indexed yet.")

    retriever = vector_stores[req.video_id].as_retriever(
        search_type="similarity",
        search_kwargs={"k": 4}
    )

    parallel_chain = RunnableParallel({
        "context": retriever | RunnableLambda(format_docs),
        "question": RunnablePassthrough()
    })

    main_chain = parallel_chain | prompt | llm | StrOutputParser()
    answer = main_chain.invoke(req.question)

    return {"answer": answer}