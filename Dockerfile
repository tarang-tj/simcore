# simcore in a container. NOT YET BUILT OR RUN: Docker was not installed on the machine this was
# written on, so treat this file as unverified until `docker build` succeeds once (see README, Limits).
#
#   docker build -t simcore .
#   docker run --rm -v "$PWD/runs:/runs" simcore                      # runs the example scenario
#   docker run --rm --entrypoint bash simcore scripts/gate.sh         # lint, types, tests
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
