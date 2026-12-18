"""Run Getfit locally against a throw-away SYNTHETIC database.

    uv run python scripts/local_demo.py            # http://127.0.0.1:8099/
    uv run python scripts/local_demo.py --port 8123

The database lives in a temporary directory and is deleted on exit. Identity is a fixed
synthetic person injected through StaticPrincipalProvider: this is a development
convenience and is never used by the production runtime (run.sh / hwa.runtime).
No production data, Home Assistant, Pep-Site or Menu-Nutrition access is involved.
"""

import argparse
import tempfile
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session

from hwa.auth.principal import StaticPrincipalProvider
from hwa.db.engine import DatabaseSettings, create_engine
from hwa.main import create_app
from hwa.runtime import build_installation_equipment_profile
from hwa.services.production_bootstrap import ProductionBootstrapConfig, bootstrap_production

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "programme_seed" / "home-workout-12m-v1"
DEMO_SUBJECT = "synthetic-demo-user"
OTHER_SUBJECT = "synthetic-other-user"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8099)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="getfit-demo-") as tmp:
        database_url = f"sqlite:///{Path(tmp) / 'demo.db'}"
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "migrations"))
        config.set_main_option("sqlalchemy.url", database_url)
        command.upgrade(config, "head")
        engine = create_engine(DatabaseSettings(database_url=database_url))
        with Session(engine) as session:
            bootstrap_production(
                session,
                ProductionBootstrapConfig.from_raw(DEMO_SUBJECT, OTHER_SUBJECT),
                SEED / "programme.json",
                SEED / "week-01.json",
            )
        app = create_app(
            principal_provider=StaticPrincipalProvider(DEMO_SUBJECT, "Demo"),
            engine=engine,
            equipment_profile=build_installation_equipment_profile(),
        )
        print(f"Getfit synthetic demo: http://{args.host}:{args.port}/  (Ctrl+C to stop)")
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
        engine.dispose()


if __name__ == "__main__":
    main()
