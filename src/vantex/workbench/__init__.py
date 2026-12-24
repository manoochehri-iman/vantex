"""Optional local workbench layer declared by ADR 0002.

Core analysis never imports this package; it is loaded only when the user
explicitly invokes a workbench command.
"""

from vantex.extensions import PageExtension
from vantex.workbench.pages import (
    BUILTIN_PAGES,
    PageDescriptor,
    PageRegistry,
    PageView,
    default_page_registry,
)
from vantex.workbench.settings import (
    CONSENTS_FILENAME,
    DEFAULT_SETTINGS,
    SETTINGS_FILENAME,
    SETTINGS_VERSION,
    ConsentLedger,
    ConsentRecord,
    SettingsError,
    SettingsMigrationError,
    SettingsStore,
    default_settings,
    validate_settings,
)

__all__ = [
    "BUILTIN_PAGES",
    "CONSENTS_FILENAME",
    "DEFAULT_SETTINGS",
    "SETTINGS_FILENAME",
    "SETTINGS_VERSION",
    "ConsentLedger",
    "ConsentRecord",
    "PageDescriptor",
    "PageExtension",
    "PageRegistry",
    "PageView",
    "SettingsError",
    "SettingsMigrationError",
    "SettingsStore",
    "default_page_registry",
    "default_settings",
    "validate_settings",
]
