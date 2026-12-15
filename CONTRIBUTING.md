# Working on Autonomous Flow

The desktop and optional browser UI submit commands to the engine. Controllers coordinate instruments, fluidics and storage. Keep the engine independent of Qt. Declare the target, operation and admission policy in `engine/commands.py` before exposing a command. Test allowed and rejected cases, including interrupted operations.

An uncertain reply can follow a completed movement. Preserve the unknown state until reconciled and avoid automatic motion retries. Keep requested volume, nominal step conversion and physical readings distinct. Tests here use simulation or fake transports. Document actual instrument validation separately.

## Development checks

```sh
python -m pip install -e '.[dev]'
QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -q
ruff check --select E9,F,B $(git ls-files '*.py')
ruff format --check $(git ls-files '*.py')
python scripts/generate_database_erd.py --check
python -m pyright --pythonpath .venv/bin/python engine adapters ui app.py
```

Tests include an isolated simulated engine, Qt planning/run/results, pause/resume, exclusive ownership, reconnect, command deduplication, interrupted motion, and step rounding. They use local loopback IPC, not external services. Without the optional `[web]` extra, only the legacy NiceGUI panel tests are skipped; backend, persistence and Qt tests still run. Install `python -m pip install -e '.[web]'` to include the legacy browser tests.

See [migration and architecture](docs/migration/README.md) and [physical validation](docs/migration/hardware-validation.md). Software checks do not establish physical delivery accuracy.

## Legacy browser UI

```sh
python -m pip install -e '.[web]'
python app.py --ui nicegui --simulate
```

NiceGUI remains available for transition and sends workflow commands through the same engine. The Qt UI is the default. NiceGUI is an optional dependency.
