# file: main.py
"""
FastAPI application entry point.

This module creates a FastAPI instance, defines a health check endpoint,
and provides a conditional block to run the application with Uvicorn
when executed directly.

Author: OpenAI ChatGPT
"""

from __future__ import annotations

import logging
from typing import Any, Dict

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response, status

# Configure basic logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)
logger = logging.getLogger(__name__)

def create_app() -> FastAPI:
    """
    Factory function to create and configure a FastAPI application.

    Returns
    -------
    FastAPI
        Configured FastAPI instance.
    """
    app = FastAPI(title="Health Check Service", version="1.0.0")

    @app.get(
        "/health",
        response_model=Dict[str, str],
        status_code=status.HTTP_200_OK,
        summary="Health check endpoint",
        tags=["Health"],
    )
    async def health_check() -> Dict[str, str]:
        """
        Simple health check endpoint.

        Returns
        -------
        dict
            JSON payload indicating the service status.
        """
        logger.info("Health check requested")
        return {"status": "ok"}

    @app.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception) -> Response:
        """
        Global exception handler to capture unexpected errors.

        Parameters
        ----------
        request : Request
            The incoming request that caused the exception.
        exc : Exception
            The exception raised.

        Returns
        -------
        Response
            JSON response with error details and a 500 status code.
        """
        logger.error("Unhandled exception: %s", exc, exc_info=True)
        return Response(
            content='{"detail":"Internal server error"}',
            media_type="application/json",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    return app

# Create the FastAPI app instance
app: FastAPI = create_app()

if __name__ == "__main__":
    # When executed directly, run the application with Uvicorn.
    # The host and port can be overridden via environment variables if needed.
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
        log_level="info",
    )