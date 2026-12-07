FROM python:3.12-slim

WORKDIR /workspace

COPY apps/api/requirements.txt /workspace/requirements.txt
RUN pip install --no-cache-dir -r /workspace/requirements.txt

COPY apps/api/app /workspace/app
COPY packages/diff_parser /workspace/diff_parser
COPY packages/code_intelligence /workspace/code_intelligence
COPY benchmarks /workspace/benchmarks
COPY datasets /workspace/datasets
COPY apps/api/tests /workspace/apps/api/tests
COPY pytest.ini /workspace/pytest.ini

ENV PYTHONPATH=/workspace
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
