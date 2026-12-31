#!/usr/bin/env python3
"""Build the sfg-contribution-tooling Debian package from its pinned tools."""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import importlib
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

import tomllib

PACKAGE_NAME = "sfg-contribution-tooling"
REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
PACKAGE_SOURCE = REPOSITORY_ROOT / "src" / PACKAGE_NAME
CONTRIBUTING_DIRECTORY = REPOSITORY_ROOT / "contributing"
CONFIG_DIRECTORY = CONTRIBUTING_DIRECTORY / "config"
TOOLS_FILE = REPOSITORY_ROOT / "src" / f"{PACKAGE_NAME}-tools.toml"
INSTALL_PREFIX = Path("opt") / PACKAGE_NAME
DOC_DIRECTORY = Path("usr") / "share" / "doc" / PACKAGE_NAME
LIBRARY_DIRECTORY = INSTALL_PREFIX / "lib"
CONSTANTS_FILE = LIBRARY_DIRECTORY / "sfg_contribution_tooling" / "constants.py"

# The package source mirrors the installed layout, so the constants of the CLI tell
# where it looks for its files. Imported from here, its paths are absolute paths within
# the package source.
sys.path.insert(0, str(PACKAGE_SOURCE / LIBRARY_DIRECTORY))
constants = importlib.import_module("sfg_contribution_tooling.constants")

BINARY_DIRECTORY: Path = constants.BINARY_DIRECTORY.relative_to(PACKAGE_SOURCE)
INSTALLED_CONFIG_DIRECTORY: Path = constants.CONFIG_DIRECTORY.relative_to(
    PACKAGE_SOURCE
)
INSTALLED_DOCS_DIRECTORY: Path = constants.DOCS_DIRECTORY.relative_to(PACKAGE_SOURCE)
VERSION_PLACEHOLDER = f'VERSION = "{constants.VERSION}"'


@dataclass
class PyPiPackage:
    """A tool from PyPI.

    Pinned by version only, as PyPI does not allow replacing an uploaded file.
    """

    # The name of the package on PyPI.
    name: str
    version: str
    # The binary the wheel ships, as a glob within the wheel.
    binary: str
    # Whether the package may be built from its source distribution. Otherwise, it must
    # come as a wheel.
    source_build: bool = False

    @property
    def requirement(self) -> str:
        return f"{self.name}=={self.version}"


@dataclass
class GitHubReleaseAsset:
    """A file of a GitHub release."""

    name: str
    # The checksum of the file. Unlike PyPI, GitHub allows replacing the assets of a
    # release.
    sha256: str


@dataclass
class GitHubReleaseBinary:
    """A tool from a GitHub release that ships it as a standalone binary."""

    # The name of the installed file in '/opt/sfg-contribution-tooling/bin'.
    name: str
    version: str
    # The download URL, with '{version}' replaced by the version and '{asset}' by the
    # name of the asset.
    url: str
    # The release asset for each Debian architecture.
    assets: dict[str, GitHubReleaseAsset]


@dataclass
class DprintPlugin:
    """A dprint plugin.

    The plugins are WebAssembly, so the same files are installed on every architecture.
    """

    # The name of the installed file in '/opt/sfg-contribution-tooling/share/dprint',
    # without its extension.
    name: str
    version: str
    # The download URL, with '{version}' replaced by the version.
    url: str
    # The checksum of the file. Unlike PyPI, the plugin URLs do not guarantee that their
    # content never changes.
    sha256: str


def read_pins() -> tuple[
    list[PyPiPackage], list[GitHubReleaseBinary], list[DprintPlugin]
]:
    """Read the pins of the packaged tools and dprint plugins.

    Returns:
        The pins of the PyPI packages, those of the GitHub release binaries, and those
        of the dprint plugins, each in the order of the tools file.
    """
    with TOOLS_FILE.open("rb") as file:
        pins = tomllib.load(file)

    return (
        [
            PyPiPackage(name, **package)
            for name, package in pins["pypi-packages"].items()
        ],
        [
            GitHubReleaseBinary(
                name,
                binary["version"],
                binary["url"],
                {
                    architecture: GitHubReleaseAsset(**asset)
                    for architecture, asset in binary["assets"].items()
                },
            )
            for name, binary in pins["github-release-binaries"].items()
        ],
        [
            DprintPlugin(name, **plugin)
            for name, plugin in pins["dprint-plugins"].items()
        ],
    )


def fetch_wheels(packages: list[PyPiPackage], wheel_directory: Path) -> None:
    """Download the wheels of the PyPI packages, or build them where the pin allows it.

    The wheels are those for the current architecture.

    Args:
        packages: Pins of the PyPI packages.
        wheel_directory: Directory to write the wheels to.
    """
    binary_only = [package.name for package in packages if not package.source_build]

    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "wheel",
            "--no-deps",
            "--only-binary",
            ",".join(binary_only),
            "--wheel-dir",
            str(wheel_directory),
            *[package.requirement for package in packages],
        ],
        check=True,
    )


def extract_wheel(
    package: PyPiPackage, wheel_directory: Path, staging_directory: Path
) -> None:
    """Extract the binary and the license files of a wheel into the staging directory.

    Args:
        package: Pin of the PyPI package, whose binary pattern selects the file in the
            wheel.
        wheel_directory: Directory holding the wheel.
        staging_directory: Root of the package being built.
    """
    normalized_name = package.name.replace("-", "_")
    (wheel,) = wheel_directory.glob(f"{normalized_name}-{package.version}-*.whl")

    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        (binary,) = fnmatch.filter(names, package.binary)
        target = staging_directory / BINARY_DIRECTORY / Path(binary).name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(archive.read(binary))
        target.chmod(0o755)

        for license_file in fnmatch.filter(names, "*.dist-info/licenses/?*"):
            target = (
                staging_directory
                / DOC_DIRECTORY
                / package.name
                / Path(license_file).name
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(license_file))


def download_file(url: str, sha256: str) -> bytes:
    """Download a file and verify its checksum.

    Exits with an error if the checksum differs from the pinned one.

    Args:
        url: URL of the file.
        sha256: The pinned checksum.

    Returns:
        The content of the file.
    """
    # The plugin server rejects the default User-Agent of urllib.
    request = urllib.request.Request(url, headers={"User-Agent": PACKAGE_NAME})

    with urllib.request.urlopen(request) as response:
        content: bytes = response.read()

    checksum = hashlib.sha256(content).hexdigest()

    if checksum != sha256:
        sys.exit(
            f"Error: The checksum of '{url}' is '{checksum}', but '{sha256}' is pinned."
        )

    return content


def download_github_release_binary(
    binary: GitHubReleaseBinary, architecture: str, staging_directory: Path
) -> None:
    """Download the binary of a GitHub release into the staging directory.

    Exits with an error if no asset is pinned for the architecture.

    Args:
        binary: Pin of the GitHub release binary.
        architecture: Debian architecture of the package.
        staging_directory: Root of the package being built.
    """
    asset = binary.assets.get(architecture)

    if asset is None:
        sys.exit(f"Error: No asset of '{binary.name}' is pinned for '{architecture}'.")

    url = binary.url.format(version=binary.version, asset=asset.name)
    target = staging_directory / BINARY_DIRECTORY / binary.name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(download_file(url, asset.sha256))
    target.chmod(0o755)


def download_plugin(plugin: DprintPlugin, staging_directory: Path) -> None:
    """Download a dprint plugin into the staging directory.

    Args:
        plugin: Pin of the plugin.
        staging_directory: Root of the package being built.
    """
    url = plugin.url.format(version=plugin.version)
    target = (
        staging_directory / INSTALL_PREFIX / "share" / "dprint" / f"{plugin.name}.wasm"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(download_file(url, plugin.sha256))


def copy_docs(staging_directory: Path) -> None:
    """Copy the guides of the contribution guidelines, keeping their directories.

    The configuration files are installed on their own, so the guides are all Markdown
    files of the contributing directory outside its config directory.

    Args:
        staging_directory: Root of the package being built.
    """
    docs_directory = staging_directory / INSTALLED_DOCS_DIRECTORY

    for filepath in sorted(CONTRIBUTING_DIRECTORY.rglob("*.md")):
        if filepath.is_relative_to(CONFIG_DIRECTORY):
            continue

        destination = docs_directory / filepath.relative_to(CONTRIBUTING_DIRECTORY)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(filepath, destination)


def write_control(
    pypi_packages: list[PyPiPackage],
    github_release_binaries: list[GitHubReleaseBinary],
    plugins: list[DprintPlugin],
    architecture: str,
    staging_directory: Path,
) -> None:
    """Add the architecture and the tool versions to the static control file.

    Args:
        pypi_packages: Pins of the PyPI packages.
        github_release_binaries: Pins of the GitHub release binaries.
        plugins: Pins of the dprint plugins.
        architecture: Debian architecture of the package.
        staging_directory: Root of the package being built.
    """
    control_file = staging_directory / "DEBIAN" / "control"
    lines = control_file.read_text().splitlines()
    tools = ", ".join(
        sorted(
            f"{tool.name} {tool.version}"
            for tool in [*pypi_packages, *github_release_binaries]
        )
    )
    dprint_plugins = ", ".join(f"{plugin.name} {plugin.version}" for plugin in plugins)
    # 'Package' stays the first field, the extended description follows the synopsis.
    lines.insert(1, f"Architecture: {architecture}")
    lines.append(f" Installs {tools} to /{BINARY_DIRECTORY}")
    lines.append(
        f" and the dprint plugins {dprint_plugins} to /{INSTALL_PREFIX}/share/dprint."
    )
    control_file.write_text("\n".join(lines) + "\n")


def write_version(staging_directory: Path) -> None:
    """Replace the placeholder version of the CLI with the package version.

    Takes the version from the control file. Exits with an error if the control file
    has no version or the placeholder is missing.

    Args:
        staging_directory: Root of the package being built.
    """
    control = (staging_directory / "DEBIAN" / "control").read_text()
    match = re.search(r"^Version: (\S+)$", control, re.MULTILINE)

    if match is None:
        sys.exit("Error: The control file has no 'Version' field.")

    constants_file = staging_directory / CONSTANTS_FILE
    content = constants_file.read_text()

    if VERSION_PLACEHOLDER not in content:
        sys.exit(f"Error: '{VERSION_PLACEHOLDER}' is missing in '{CONSTANTS_FILE}'.")

    constants_file.write_text(
        content.replace(VERSION_PLACEHOLDER, f'VERSION = "{match[1]}"')
    )


def normalize_permissions(staging_directory: Path) -> None:
    """Make the package independent of the umask of the build machine.

    Args:
        staging_directory: Root of the package being built.
    """
    for path in [staging_directory, *staging_directory.rglob("*")]:
        # 'is_dir()' and 'chmod()' follow symlinks, which would change their targets on
        # this machine.
        if path.is_symlink():
            continue

        if path.is_dir() or path.parent.name == "bin":
            path.chmod(0o755)
        else:
            path.chmod(0o644)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-directory",
        type=Path,
        default=Path(),
        help="directory to write the package to",
    )
    args = parser.parse_args()

    pypi_packages, github_release_binaries, plugins = read_pins()
    architecture = subprocess.run(
        ["dpkg", "--print-architecture"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    with tempfile.TemporaryDirectory() as temporary_directory:
        wheel_directory = Path(temporary_directory) / "wheels"
        staging_directory = Path(temporary_directory) / PACKAGE_NAME

        fetch_wheels(pypi_packages, wheel_directory)
        # Running the package from the checkout leaves '__pycache__' directories in it.
        shutil.copytree(
            PACKAGE_SOURCE,
            staging_directory,
            symlinks=True,
            ignore=shutil.ignore_patterns("__pycache__"),
        )

        for package in pypi_packages:
            extract_wheel(package, wheel_directory, staging_directory)

        for binary in github_release_binaries:
            download_github_release_binary(binary, architecture, staging_directory)

        for plugin in plugins:
            download_plugin(plugin, staging_directory)

        shutil.copytree(
            CONFIG_DIRECTORY, staging_directory / INSTALLED_CONFIG_DIRECTORY
        )
        copy_docs(staging_directory)
        write_version(staging_directory)
        write_control(
            pypi_packages,
            github_release_binaries,
            plugins,
            architecture,
            staging_directory,
        )
        normalize_permissions(staging_directory)

        args.output_directory.mkdir(parents=True, exist_ok=True)
        # Given a directory, dpkg-deb names the package
        # <package>_<version>_<architecture>.deb.
        # Set the compression explicitly, as the default differs between dpkg versions.
        subprocess.run(
            [
                "dpkg-deb",
                "--build",
                "--root-owner-group",
                "-Zxz",
                "-z9",
                str(staging_directory),
                str(args.output_directory),
            ],
            check=True,
        )


if __name__ == "__main__":
    main()
