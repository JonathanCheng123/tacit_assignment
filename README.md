# Text Prompt Server

An API server for serving text prompts/passages to clients, built with FastAPI and Python. 
Most of the code is a vibe coded abomination.

## Setup

### Prerequisites

- Python 3.8+ (tested with Python 3.12.3)
- pip or conda for package management

### Installation

1. Clone the repository:
```bash
git clone https://github.com/JonathanCheng123/tacit_assignment
cd text-prompt-server
```

2. Create a virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

4. (Optional) Add custom content:
   - Place your prompts in `prompts.json`
   - Follow the existing JSON structure

## Usage

### Starting the Server

```bash
# Basic startup
python server.py

# With custom host and port
uvicorn server:app --host 0.0.0.0 --port 8000 --reload

# Production mode with multiple workers
uvicorn server:app --host 0.0.0.0 --port 8000 --workers 4
```

The server will start on `http://localhost:8000` by default.

### API Documentation

Once the server is running, visit:
- Interactive API docs: `http://localhost:8000/docs`
- Alternative API docs: `http://localhost:8000/redoc`

### Running the Client

```bash
# Run the test client
python client.py
```

The client will:
1. Test all server endpoints
2. Create a reading session
3. Simulate continuous reading with prefetching
4. Display statistics

### API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/` | API information and endpoints list |
| GET | `/health` | Server health check |
| POST | `/sessions` | Create a new reading session |
| GET | `/sessions/{session_id}` | Get session information |
| DELETE | `/sessions/{session_id}` | Delete a session |
| GET | `/prompts/next` | Get next prompt for a session |
| GET | `/prompts/batch` | Get multiple prompts at once |
| GET | `/stats/{session_id}` | Get detailed session statistics |
| GET | `/books` | List available content sources |

### Example API Calls

#### Create a Session
```python
import httpx

response = httpx.post("http://localhost:8000/sessions", 
    json={"user_id": "alice", "book_id": "default"})
session_data = response.json()
session_id = session_data["session_id"]
```

#### Get Next Prompt
```python
response = httpx.get(f"http://localhost:8000/prompts/next?session_id={session_id}")
prompt = response.json()
print(prompt["text"])
```

#### Get Batch of Prompts
```python
response = httpx.get(f"http://localhost:8000/prompts/batch?session_id={session_id}&count=5")
prompts = response.json()["prompts"]
```

## Implementation Details

### Code Structure

```
text-prompt-server/
├── server.py           # FastAPI server implementation
├── client.py           # Test client and reading simulator
├── prompts.json        # Sample content data if you so desire
├── requirements.txt    # Python dependencies
└── README.md           # This file
```