"""Files bundled with the package, read without access to a source checkout."""

from importlib.resources import files

DEFAULT_CONFIG_TEMPLATE = "templates/config.yaml"


def read_resource_bytes(relative_path: str) -> bytes:
    """Return the bytes of a bundled resource given its path inside ``resources``."""
    resource = files(__name__)
    for part in relative_path.split("/"):
        resource = resource.joinpath(part)
    return resource.read_bytes()
