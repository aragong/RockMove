# RockMove
Rock movement detection in laboratory tests of rubble mound breakwaters.

## Quick Start
### Prerequisites
- **uv** (Modern Python package manager)

### Setup
```bash
git clone https://github.com/aragong/RockMove.git
cd RockMove

# Install dependencies and create .venv
uv sync --all-packages

# Run development server
uv run uvicorn src.main:app --reload

# Run tests
uv run pytest
```

## Environment Variables
```bash
APP_ENV=local
OTEL_SERVICE_NAME=RockMove
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317
```

## License / Credits
Author: German Aragon <aragong@unican.es>
Repository: https://github.com/aragong/RockMove.git
