FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1
RUN useradd --create-home --uid 1000 analyst
WORKDIR /home/analyst/ledgerline
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY --chown=analyst:analyst app app
COPY --chown=analyst:analyst src src
COPY --chown=analyst:analyst data data
COPY --chown=analyst:analyst tests tests
RUN mkdir .local docs && chown analyst:analyst .local docs
USER analyst
RUN python -m src.build && python -m unittest discover -s tests
EXPOSE 7860
CMD ["python", "-m", "uvicorn", "app.app:app", "--host", "0.0.0.0", "--port", "7860"]
