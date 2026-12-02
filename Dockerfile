# simcore in a container. Built and run on 2026-12-02 with Colima 0.10.3 on an Apple M3 (linux/arm64):
# the image is about 526 MB, both examples run, and scripts/gate.sh passes all eight steps inside it.
# Results differ from macOS in the last digits (different maths library), so results hashes differ too.
#
#   docker build -t simcore .
#   docker run --rm -v "$PWD/runs:/runs" simcore                                  # the core example
#   docker run --rm -v "$PWD/runs:/runs" simcore run orbital/examples/pnw-walker.yaml --out /runs
#   docker run --rm --entrypoint bash simcore scripts/gate.sh                     # lint, types, tests
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 SIMCORE_PY=python
WORKDIR /app
COPY core/requirements-dev.lock core/requirements-dev.lock
COPY orbital/requirements.lock orbital/requirements.lock
RUN pip install -r core/requirements-dev.lock -r orbital/requirements.lock
COPY core/ core/
COPY orbital/ orbital/
RUN pip install --no-deps -e core -e orbital
COPY scripts/ scripts/
ENTRYPOINT ["simcore"]
CMD ["run", "core/examples/help-desk.yaml", "--out", "/runs"]
