# Echo all-in-one image: builds the web app, then serves it and the API from one process.
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000
WORKDIR /srv
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app backend/app
COPY backend/run_app.py backend/
COPY data/sample data/sample
COPY eval/*.json eval/
COPY --from=web /web/dist frontend/dist
RUN useradd -m echo && chown -R echo /srv
USER echo
EXPOSE 8000
CMD ["python", "backend/run_app.py"]
