"""Entry point for the RockMove package.

Run with:
    python -m src
"""

import logging
from src.__version__ import __api_name__, __version__
from src.config.env import env
from src.core.telemetry import setup_opentelemetry
from src.ui.app import build_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def main() -> None:
    """Bootstrap the application: telemetry → env validation → launch Gradio UI."""
    setup_opentelemetry()
    env.validate()

    logger.info("Starting %s v%s (env: %s)", __api_name__, __version__, env.APP_ENVIRONMENT)

    demo = build_app()
    demo.launch(
        server_name="0.0.0.0",
        show_error=True,
    )


if __name__ == "__main__":
    main()
