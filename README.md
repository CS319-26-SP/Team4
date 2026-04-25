# Overleaf AI Reviewer

An AI-powered LaTeX document review service that integrates with Overleaf to provide automated academic paper reviews with inline commenting capabilities.

## Features

- 🤖 **AI-Powered Reviews**: Uses local Ollama models or Google Gemini for intelligent document analysis
- 📝 **Inline Comments**: Automatically adds review comments directly to Overleaf documents
- 🔒 **Authentication Support**: Handles both public and private Overleaf documents
- ⚡ **Async Processing**: Background task processing for scalable performance
- 🌐 **REST API**: Clean API interface for integration with other tools

## Quick Start

### 1. Clone and Setup

```bash
git clone <your-repo-url>
cd sandbox_app
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Install Playwright Dependencies

```bash
playwright install chromium
```

### 3. Configure Environment

```bash
cp .env.example .env
# Edit .env with your configuration
```

### 4. Run the Server

```bash
uvicorn main:app --reload
```

## API Usage

### Submit a Review Request

```bash
curl -X POST http://localhost:8000/api/v1/submissions \
  -H "Content-Type: application/json" \
  -d '{"overleaf_url": "https://www.overleaf.com/read/...", "add_comments": true}'
```

### Check Status

```bash
curl http://localhost:8000/api/v1/submissions/{submission_id}
```

## Configuration

See `.env.example` for all available configuration options.

### AI Providers

- **Gemini (default)**: Google Gemini API using `gemini-2.5-pro`
- **Ollama (optional)**: Local models for offline/privacy-focused runs

### Authentication

For private Overleaf documents, set `OVERLEAF_EMAIL` and `OVERLEAF_PASSWORD` in your `.env` file.

## Deployment

See `MCP_DEPLOYMENT.md` for Oracle Cloud deployment instructions.

## Architecture

- **FastAPI**: Web framework with async support
- **Playwright**: Browser automation for Overleaf interaction
- **Pydantic**: Data validation and type safety
- **Background Tasks**: Non-blocking request processing

## Documentation

- `CLAUDE.md`: Development guide for Claude Code
- `MCP_DEPLOYMENT.md`: Production deployment guide