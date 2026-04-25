# This file serves as the entry point for the Sandbox App API.
# It initializes the FastAPI application, configures CORS middleware,
# includes the API routes, and sets up a global exception handler.

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.routes import router
from models.schemas import ErrorResponse

# Initialize FastAPI application with basic metadata
app = FastAPI(
    title="Sandbox App API",
    version="1.0.0",
    description="AI-powered LaTeX document review service"
)

# CORS middleware configuration to allow requests from any origin.
# In a production environment, allow_origins should be restricted to trusted domains.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register the API routes with a versioned prefix
app.include_router(router, prefix="/api/v1")

# Global exception handler to catch any unhandled exceptions and return a standardized 500 ErrorResponse.
# It takes the 'request' (FastAPI Request) and 'exc' (the Exception object) as arguments.
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content=ErrorResponse(message=str(exc)).model_dump(),
    )

if __name__ == "__main__":
    import uvicorn
    # Start the server using uvicorn on all interfaces at port 8000
    uvicorn.run(app, host="0.0.0.0", port=8000)
