# Multi-stage build for Python trip-planner application
FROM python:3.12-slim AS base

# Install UV package manager
ENV UV_VERSION=0.9.13
RUN pip install --no-cache-dir uv==${UV_VERSION}

# Set working directory
WORKDIR /app

# Copy dependency files first for layer caching
COPY pyproject.toml uv.lock ./

# Install dependencies (no dev dependencies in production)
RUN uv sync --frozen --no-dev

# Copy application source
COPY src/ ./src/

# Create non-root user for security
RUN groupadd -r appuser && useradd -r -g appuser -d /home/appuser appuser

# Create directories with proper permissions
RUN mkdir -p /app/data /home/appuser/.cache/uv && \
    chown -R appuser:appuser /app /home/appuser

# Set UV cache directory
ENV UV_CACHE_DIR=/home/appuser/.cache/uv

# Switch to non-root user
USER appuser

# Health check for REST API service
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health').read()" || exit 1

# Expose REST API port
EXPOSE 8000

# Default command: run REST API
CMD ["uv", "run", "uvicorn", "src.rest.main:app", "--host", "0.0.0.0", "--port", "8000"]
