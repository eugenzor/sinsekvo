"""Files bundled with the package, read without access to a source checkout."""

from importlib.resources import files
from importlib.resources.abc import Traversable

DEFAULT_CONFIG_TEMPLATE = "templates/config.yaml"


def resource_root() -> Traversable:
    """The root of the bundled resources inside the installed package."""
    return files(__name__)


def read_resource_bytes(relative_path: str) -> bytes:
    """Return the bytes of a bundled resource given its path inside ``resources``."""
    resource = resource_root()
    for part in relative_path.split("/"):
        resource = resource.joinpath(part)
    return resource.read_bytes()
