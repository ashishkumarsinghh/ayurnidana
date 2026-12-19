FROM python:3.12-slim

WORKDIR /app

# Copy requirements and install
COPY pyproject.toml README.md ./
COPY ayurnidana ./ayurnidana
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the rest of the application
COPY . .

# Hugging Face Spaces routes traffic to port 7860 by default
EXPOSE 7860

# Start the FastAPI server
CMD ["uvicorn", "ayurnidana.api.main:app", "--host", "0.0.0.0", "--port", "7860"]
