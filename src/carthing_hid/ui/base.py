"""Base UIAdapter interface and headless fallback adapter."""


class UIAdapter:
    """Abstract interface implemented by all display/IPC frontends."""

    def start(self):
        return True

    def update_state(self, **kwargs):
        pass

    def close(self):
        pass


class HeadlessUI(UIAdapter):
    """No-op UI adapter when running without an on-device screen renderer."""

    def start(self):
        print("      • Headless UI mode active.", flush=True)
        return True
