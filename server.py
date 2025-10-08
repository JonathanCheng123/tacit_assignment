# server.py: FastAPI based server for serving text passages to the client

import asyncio
import json
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, BackgroundTasks
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
import uvicorn


# Data Models

# to create a new reading session
class SessionCreate(BaseModel):
    user_id: Optional[str] = Field(default=None, description="Optional user ID")
    book_id: Optional[str] = Field(default="default", description="Book/content ID to read")

# data structure for session response
class SessionResponse(BaseModel):
    session_id: str
    user_id: Optional[str]
    book_id: str
    created_at: str
    current_position: int
    total_prompts: int

# data structure fo text/prompt response
class PromptResponse(BaseModel):
    prompt_id: str
    session_id: str
    position: int
    text: str
    is_last: bool
    metadata: Optional[Dict] = None

# data structure for session stats
class SessionStats(BaseModel):
    session_id: str
    prompts_served: int
    duration_seconds: float
    completion_percentage: float
    last_accessed: str


# Storage manager for sessions and prompts (in-memory for simplicity, could be replaced with database)
class StorageManager:
    def __init__(self):
        self.sessions: Dict[str, Dict] = {}
        self.prompts: Dict[str, List[Dict]] = {}
        self.session_locks: Dict[str, asyncio.Lock] = {}
        self._load_prompts()
    
    # load prompts from files or generate sample data
    def _load_prompts(self):
        # Sample book content for demonstration
        self.prompts["default"] = [
            {
                "id": f"prompt_{i}",
                "text": f"Chapter {i//10 + 1}, Passage {i + 1}: {self._generate_sample_text(i)}",
                "metadata": {"chapter": i // 10 + 1, "difficulty": "medium"}
            }
            for i in range(50)
        ]
        
        # Load from file if exists
        prompts_file = Path("prompts.json")
        if prompts_file.exists():
            with open(prompts_file, "r") as f:
                data = json.load(f)
                for book_id, prompts in data.items():
                    self.prompts[book_id] = prompts
    
    # generate sample text for demo
    # thanks claude
    def _generate_sample_text(self, index: int) -> str:
        samples = [
            "The journey of a thousand miles begins with a single step. In the realm of technology, this step often involves understanding the fundamentals before diving into complex implementations.",
            "As the sun set over the digital landscape, the servers hummed quietly in their data centers, processing millions of requests per second with remarkable efficiency.",
            "Innovation doesn't happen in isolation. It emerges from the collaboration of diverse minds, each bringing their unique perspective to solve complex challenges.",
            "The architecture of modern applications has evolved significantly. From monolithic structures to microservices, each paradigm shift brings new opportunities and challenges.",
            "Data flows through the networks like water through rivers, finding the path of least resistance while maintaining the integrity of its payload.",
        ]
        return samples[index % len(samples)]
    
    def create_session(self, user_id: Optional[str], book_id: str) -> str:
        # create a reading session
        session_id = str(uuid.uuid4())
        
        if book_id not in self.prompts:
            raise ValueError(f"Book ID '{book_id}' not found")
        
        self.sessions[session_id] = {
            "id": session_id,
            "user_id": user_id or f"anonymous_{session_id[:8]}",
            "book_id": book_id,
            "created_at": datetime.utcnow().isoformat(),
            "last_accessed": datetime.utcnow().isoformat(),
            "current_position": 0,
            "prompts_served": 0,
            "total_prompts": len(self.prompts[book_id])
        }
        
        self.session_locks[session_id] = asyncio.Lock()
        return session_id
    
    # get the next prompt for a session
    async def get_next_prompt(self, session_id: str) -> Optional[Dict]:
        if session_id not in self.sessions:
            return None
        
        async with self.session_locks[session_id]:
            session = self.sessions[session_id]
            book_id = session["book_id"]
            position = session["current_position"]
            
            if position >= len(self.prompts[book_id]):
                return None
            
            prompt = self.prompts[book_id][position].copy()
            prompt["position"] = position
            prompt["session_id"] = session_id
            prompt["is_last"] = position == len(self.prompts[book_id]) - 1
            
            # Update session
            session["current_position"] = position + 1
            session["prompts_served"] += 1
            session["last_accessed"] = datetime.utcnow().isoformat()
            
            return prompt
    
    # getter for session info
    def get_session(self, session_id: str) -> Optional[Dict]:
        return self.sessions.get(session_id)
    
    # returns session stats
    def get_session_stats(self, session_id: str) -> Optional[Dict]:
        session = self.sessions.get(session_id)
        if not session:
            return None
        
        created_at = datetime.fromisoformat(session["created_at"])
        last_accessed = datetime.fromisoformat(session["last_accessed"])
        duration = (last_accessed - created_at).total_seconds()
        
        return {
            "session_id": session_id,
            "prompts_served": session["prompts_served"],
            "duration_seconds": duration,
            "completion_percentage": (session["current_position"] / session["total_prompts"]) * 100,
            "last_accessed": session["last_accessed"]
        }
    
    #  removes sessions older than max_age_hours
    async def cleanup_old_sessions(self, max_age_hours: int = 24):
        cutoff_time = datetime.utcnow() - timedelta(hours=max_age_hours)
        sessions_to_remove = []
        
        for session_id, session in self.sessions.items():
            last_accessed = datetime.fromisoformat(session["last_accessed"])
            if last_accessed < cutoff_time:
                sessions_to_remove.append(session_id)
        
        for session_id in sessions_to_remove:
            del self.sessions[session_id]
            if session_id in self.session_locks:
                del self.session_locks[session_id]
        
        return len(sessions_to_remove)


# periodicaly cleans up old sessions - occurs hourly in the background
async def periodic_cleanup(storage: StorageManager):
    while True:
        await asyncio.sleep(3600)  # Run every hour
        removed = await storage.cleanup_old_sessions(24)
        if removed > 0:
            print(f"Cleaned up {removed} old sessions")


# Lifespan context manager
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifespan"""
    # Startup
    cleanup_task = asyncio.create_task(periodic_cleanup(app.state.storage))
    yield
    # Shutdown
    cleanup_task.cancel()
    try:
        await cleanup_task
    except asyncio.CancelledError:
        pass


# Create FastAPI app
app = FastAPI(
    title="Text Prompt Server",
    description="A server for serving text prompts/passages to clients",
    version="1.0.0",
    lifespan=lifespan
)

# Initialize storage
storage = StorageManager()
app.state.storage = storage


# API Endpoints
@app.get("/")
async def root():
    """Root endpoint with API information"""
    return {
        "message": "Text Prompt Server API",
        "version": "1.0.0",
        "endpoints": {
            "POST /sessions": "Create a new reading session",
            "GET /sessions/{session_id}": "Get session information",
            "GET /prompts/next": "Get next prompt for a session",
            "GET /prompts/batch": "Get batch of prompts",
            "GET /stats/{session_id}": "Get session statistics",
            "GET /books": "List available books",
            "GET /health": "Health check"
        }
    }


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "active_sessions": len(storage.sessions)
    }


@app.post("/sessions", response_model=SessionResponse)
async def create_session(session_data: SessionCreate):
    """Create a new reading session"""
    try:
        session_id = storage.create_session(
            session_data.user_id,
            session_data.book_id
        )
        session = storage.get_session(session_id)
        
        return SessionResponse(
            session_id=session_id,
            user_id=session["user_id"],
            book_id=session["book_id"],
            created_at=session["created_at"],
            current_position=session["current_position"],
            total_prompts=session["total_prompts"]
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create session: {str(e)}")


@app.get("/sessions/{session_id}", response_model=SessionResponse)
async def get_session(session_id: str):
    """Get information about a specific session"""
    session = storage.get_session(session_id)
    
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    return SessionResponse(
        session_id=session_id,
        user_id=session["user_id"],
        book_id=session["book_id"],
        created_at=session["created_at"],
        current_position=session["current_position"],
        total_prompts=session["total_prompts"]
    )


@app.get("/prompts/next", response_model=PromptResponse)
async def get_next_prompt(session_id: str = Query(..., description="Session ID")):
    """Get the next prompt/passage for a reading session"""
    prompt = await storage.get_next_prompt(session_id)
    
    if prompt is None:
        session = storage.get_session(session_id)
        if session is None:
            raise HTTPException(status_code=404, detail="Session not found")
        else:
            raise HTTPException(status_code=204, detail="No more prompts available")
    
    return PromptResponse(
        prompt_id=prompt["id"],
        session_id=prompt["session_id"],
        position=prompt["position"],
        text=prompt["text"],
        is_last=prompt["is_last"],
        metadata=prompt.get("metadata")
    )


@app.get("/prompts/batch")
async def get_batch_prompts(
    session_id: str = Query(..., description="Session ID"),
    count: int = Query(5, ge=1, le=20, description="Number of prompts to fetch")
):
    """Get a batch of prompts for prefetching"""
    session = storage.get_session(session_id)
    
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    prompts = []
    for _ in range(count):
        prompt = await storage.get_next_prompt(session_id)
        if prompt is None:
            break
        prompts.append(PromptResponse(
            prompt_id=prompt["id"],
            session_id=prompt["session_id"],
            position=prompt["position"],
            text=prompt["text"],
            is_last=prompt["is_last"],
            metadata=prompt.get("metadata")
        ))
    
    return {"prompts": prompts, "fetched": len(prompts)}


@app.get("/stats/{session_id}", response_model=SessionStats)
async def get_session_stats(session_id: str):
    """Get detailed statistics for a session"""
    stats = storage.get_session_stats(session_id)
    
    if not stats:
        raise HTTPException(status_code=404, detail="Session not found")
    
    return SessionStats(**stats)


@app.get("/books")
async def list_books():
    """List available books/content"""
    books = []
    for book_id, prompts in storage.prompts.items():
        books.append({
            "book_id": book_id,
            "title": f"Book: {book_id.title()}",
            "total_prompts": len(prompts),
            "description": f"A collection of {len(prompts)} passages"
        })
    
    return {"books": books}


@app.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    """Delete a session"""
    if session_id not in storage.sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    
    del storage.sessions[session_id]
    if session_id in storage.session_locks:
        del storage.session_locks[session_id]
    
    return {"message": "Session deleted successfully", "session_id": session_id}


# Error handlers
@app.exception_handler(404)
async def not_found_handler(request, exc):
    return JSONResponse(
        status_code=404,
        content={"detail": "Resource not found"}
    )


@app.exception_handler(500)
async def internal_error_handler(request, exc):
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"}
    )


if __name__ == "__main__":
    uvicorn.run(
        "server:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )