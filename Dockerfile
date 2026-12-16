# Application image: agent, gateway, tools, test bench and Streamlit frontend. MongoDB runs in its own container.
FROM python:3.14-slim

WORKDIR /app

# Dependencies first, so a code change does not reinstall packages.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Only the project sources: secrets, logs and results stay out of the image.
COPY .streamlit/ .streamlit/
COPY agent/ agent/
COPY bench/ bench/
COPY frontend/ frontend/
COPY gateway/ gateway/
COPY tests/ tests/
COPY tools/ tools/

EXPOSE 8501
CMD ["python", "-m", "streamlit", "run", "frontend/app.py", "--server.address=0.0.0.0", "--server.port=8501"]
