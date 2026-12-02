import signal


def _exit_quietly(signum: int, frame: object) -> None:
    raise SystemExit(0)


# Set before the imports below (they take a moment), so stopping during startup is quiet too.
# app.main() sets the same handler again for the server itself.
for _sig in (signal.SIGINT, signal.SIGTERM):
    signal.signal(_sig, _exit_quietly)

from .app import main  # noqa: E402

main()
