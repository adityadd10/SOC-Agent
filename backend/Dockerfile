# SOC Intelligence Platform — backend image.
#
# One image, multiple entrypoints (docs/architecture/02-folder-structure.md §3):
# the default CMD here runs the API. The normalization-worker and generator
# containers (added in Modules M16/M17 and M12-M15) reuse this same image with
# `command:` overridden in docker-compose, rather than each maintaining a
# separate Dockerfile for what's fundamentally the same dependency set.

FROM python:3.12-slim

WORKDIR /app

# Dependencies installed from pyproject.toml BEFORE `COPY src` (Module M21):
# once sentence-transformers/torch (a genuinely heavy layer — hundreds of MB)
# land in `dependencies`, installing them *after* copying src would mean
# every single src change invalidates that layer and forces a full
# reinstall on every rebuild. Reading `dependencies` straight out of
# pyproject.toml (via stdlib tomllib, not a duplicated requirements.txt) into
# a plain requirements file keeps pyproject.toml the one source of truth
# while still letting Docker cache the expensive layer independently of src.
COPY pyproject.toml ./
# torch installed from PyPI's default index pulls in NVIDIA CUDA libraries
# (multiple GB) even on this CPU-only image — confirmed live: a first build
# without this step came out to 8.68GB. Installing the CPU-only wheel from
# PyTorch's own index *first* means sentence-transformers' later dependency
# resolution finds an already-satisfied torch and never touches the GPU
# build at all.
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu
RUN python3 -c "\
import tomllib; \
deps = tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']; \
open('/tmp/requirements.txt', 'w').write('\n'.join(deps))" \
    && pip install --no-cache-dir -r /tmp/requirements.txt

COPY src ./src
COPY alembic.ini ./
COPY alembic ./alembic

# --no-deps: dependencies are already installed above; this just registers
# the editable package link, so it stays fast even though `COPY src` (and
# therefore this layer) is invalidated on every code change.
RUN pip install --no-cache-dir -e . --no-deps

EXPOSE 8000

CMD ["uvicorn", "soc_platform.platform_core.app:app", "--host", "0.0.0.0", "--port", "8000"]
