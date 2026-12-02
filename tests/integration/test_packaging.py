"""The built distributions carry the bundled resources."""

import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

from sinsekvo.config import default_config_bytes

REPOSITORY = Path(__file__).parents[2]
TEMPLATE = "sinsekvo/resources/templates/config.yaml"


@pytest.fixture(scope="module")
def distributions(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build the sdist and, from it, the wheel into a temporary directory."""
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not on the search path")
    output = tmp_path_factory.mktemp("dist")
    completed = subprocess.run(
        [uv, "build", "--out-dir", str(output), str(REPOSITORY)],
        capture_output=True,
        encoding="utf-8",
        timeout=600,
        check=False,
    )
    assert completed.returncode == 0, f"uv build failed:\n{completed.stdout}\n{completed.stderr}"
    return output


def _wheel(distributions: Path) -> zipfile.ZipFile:
    (wheel,) = distributions.glob("sinsekvo-*.whl")
    return zipfile.ZipFile(wheel)


@pytest.mark.packaging
def test_wheel_contains_the_default_configuration_template(distributions: Path) -> None:
    with _wheel(distributions) as wheel:
        assert wheel.read(TEMPLATE) == default_config_bytes()


@pytest.mark.packaging
def test_wheel_metadata_declares_python_floor_license_and_entry_point(
    distributions: Path,
) -> None:
    with _wheel(distributions) as wheel:
        names = wheel.namelist()
        (metadata_name,) = [name for name in names if name.endswith(".dist-info/METADATA")]
        (entry_points_name,) = [name for name in names if name.endswith("entry_points.txt")]
        metadata = wheel.read(metadata_name).decode("utf-8")
        entry_points = wheel.read(entry_points_name).decode("utf-8")

    assert "Requires-Python: >=3.12" in metadata.splitlines()
    assert "License-Expression: MIT" in metadata.splitlines()
    assert "sinsekvo = sinsekvo.cli:app" in entry_points.splitlines()
    assert any(name.endswith(".dist-info/licenses/LICENSE") for name in names)
    assert "sinsekvo/__main__.py" in names


@pytest.mark.packaging
def test_wheel_contains_no_tests_or_repository_files(distributions: Path) -> None:
    with _wheel(distributions) as wheel:
        top_level = {name.split("/")[0] for name in wheel.namelist()}

    assert top_level == {"sinsekvo", "sinsekvo-0.1.0.dist-info"}


@pytest.mark.packaging
def test_sdist_contains_the_default_configuration_template(distributions: Path) -> None:
    (sdist,) = distributions.glob("sinsekvo-*.tar.gz")
    with tarfile.open(sdist) as archive:
        names = archive.getnames()
        (template_name,) = [name for name in names if name.endswith("src/" + TEMPLATE)]
        template = archive.extractfile(template_name)
        assert template is not None
        content = template.read()
        (info_name,) = [name for name in names if name.endswith("/PKG-INFO")]
        info = archive.extractfile(info_name)
        assert info is not None
        package_info = info.read().decode("utf-8")

    assert content == default_config_bytes()
    assert "Requires-Python: >=3.12" in package_info.splitlines()


def test_resources_are_read_from_outside_the_source_tree(tmp_path: Path) -> None:
    script = (
        "import sys; from sinsekvo.config import default_config_bytes; "
        "sys.stdout.buffer.write(default_config_bytes())"
    )

    completed = subprocess.run(
        [sys.executable, "-c", script], cwd=tmp_path, capture_output=True, check=True
    )

    assert not tmp_path.is_relative_to(REPOSITORY)
    assert completed.stdout == default_config_bytes()
