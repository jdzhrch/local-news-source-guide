FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

RUN addgroup --system guide && adduser --system --ingroup guide guide

COPY requirements.txt ./
RUN pip install --no-cache-dir --no-deps --require-hashes -r requirements.txt

COPY app ./app
COPY templates ./templates
COPY static ./static
COPY prompts ./prompts
COPY knowledge ./knowledge

# Both guide files are copied from the data repo, so check that they are
# there before the image is built. The same goes for the walkthrough.
RUN test -s static/data/guide-data.json && test -s knowledge/knowledge.md \
 || (echo "Missing guide files: run scripts/copy_guide.py first" && exit 1)
RUN test -s templates/walkthrough.html \
 || (echo "Missing walkthrough: run scripts/copy_walkthrough.py first" && exit 1)

USER guide

CMD ["python", "-m", "app.main"]
