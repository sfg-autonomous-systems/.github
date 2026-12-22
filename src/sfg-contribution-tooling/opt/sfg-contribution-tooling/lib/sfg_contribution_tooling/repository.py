from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling import files
from sfg_contribution_tooling.errors import Error

if TYPE_CHECKING:
    from collections.abc import Iterable


@dataclass
class Repository:
    """The part of a repository that 'check' or 'fix' runs on.

    A directory that is not in a git repository counts as one without submodules and
    ignored files.
    """

    root: Path
    # The passed directories and files, relative to the root.
    directories: list[Path]
    explicit_files: list[Path]
    is_recursive: bool
    # The files in the passed paths, relative to the root and without symlinks, those
    # that git ignores and those of submodules.
    files: list[Path] = field(default_factory=list)
    # The absolute paths that tools searching directories themselves have to leave out.
    excluded_paths: list[Path] = field(default_factory=list)
    # The absolute paths of the symlinks in the passed directories, which some of those
    # tools follow.
    symlinks: list[Path] = field(default_factory=list)

    # Set by git when it runs a hook, where they would redirect every git command to the
    # repository of the hook.
    _GIT_VARIABLES: ClassVar[tuple[str, ...]] = (
        "GIT_COMMON_DIR",
        "GIT_DIR",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_PREFIX",
        "GIT_WORK_TREE",
    )

    @classmethod
    def find_all(cls, paths: list[Path], *, is_recursive: bool) -> list[Repository]:
        """Find the repositories the paths are in.

        A path in a submodule belongs to the submodule, as it is a repository of its
        own. Symlinks are skipped, except for those to directories.

        Args:
            paths: The passed files and directories.
            is_recursive: Whether to search the directories recursively.

        Returns:
            The repositories, in the order of the paths.

        Raises:
            Error: If a path does not exist or git fails.
        """
        repositories: dict[Path, Repository] = {}
        git_roots: set[Path] = set()

        for path in paths:
            # Skipped like those found in directories, as the target can be in a
            # submodule. A broken link is not an error, as the submodule may not be
            # checked out.
            if path.is_symlink() and not path.is_dir():
                continue

            if not path.exists():
                raise Error(f"{path}: no such file or directory")

            resolved_path = path.resolve()
            is_directory = resolved_path.is_dir()
            directory = resolved_path if is_directory else resolved_path.parent
            root = cls._find_git_root(directory)

            if root is not None:
                git_roots.add(root)
            elif directory.is_relative_to(Path.cwd()):
                root = Path.cwd()
            else:
                root = directory

            repository = repositories.setdefault(
                root, cls(root, [], [], is_recursive=is_recursive)
            )
            passed_paths = (
                repository.directories if is_directory else repository.explicit_files
            )
            relative_path = resolved_path.relative_to(root)

            if relative_path not in passed_paths:
                passed_paths.append(relative_path)

        for root, repository in repositories.items():
            if root in git_roots:
                repository._find_files_with_git()
            else:
                repository._find_files_without_git()

            if not is_recursive:
                repository._exclude_subdirectories()

        return list(repositories.values())

    def contains(self, path: Path) -> bool:
        """Check whether a file found in a passed directory belongs to the run.

        Args:
            path: The file, relative to the root.

        Returns:
            Whether the file is neither a symlink, nor excluded, nor in a subdirectory
            if the directories are not searched recursively.
        """
        absolute_path = self.root / path

        return (
            (
                self.is_recursive
                or path in self.explicit_files
                or path.parent in self.directories
            )
            # The target of the link is checked itself if it is in the repository, and
            # tools that write a new file would replace the link.
            and not absolute_path.is_symlink()
            and absolute_path.is_file()
            and not any(
                absolute_path.is_relative_to(excluded_path)
                for excluded_path in self.excluded_paths
            )
        )

    def _find_files_with_git(self) -> None:
        paths = [str(path) for path in (*self.directories, *self.explicit_files)]
        staged_entries = self._list_with_git(["--stage"], paths)
        # Lists another repository that is not a submodule as a directory. Its files do
        # not belong to this repository either.
        found_paths = self._list_with_git(
            ["--cached", "--others", "--exclude-standard"], paths
        )
        self.excluded_paths = [
            self.root / path
            for path in dict.fromkeys(
                [
                    *(
                        entry.partition("\t")[2]
                        for entry in staged_entries
                        if entry.startswith("160000 ")
                    ),
                    *(path for path in found_paths if path.endswith("/")),
                ]
            )
        ]
        self._add_files(map(Path, found_paths))

    def _find_files_without_git(self) -> None:
        found_paths = list(self.explicit_files)

        for directory in self.directories:
            for parent, subdirectory_names, names in os.walk(self.root / directory):
                subdirectory_names[:] = sorted(
                    name for name in subdirectory_names if name != ".git"
                )
                found_paths += [
                    (Path(parent) / name).relative_to(self.root)
                    for name in sorted(names)
                ]

                if not self.is_recursive:
                    break

        self._add_files(found_paths)

    def _add_files(self, found_paths: Iterable[Path]) -> None:
        # Git lists a file with merge conflicts several times.
        for path in dict.fromkeys(found_paths):
            if self.contains(path):
                self.files.append(path)
            elif (self.root / path).is_symlink():
                self.symlinks.append(self.root / path)

    def _exclude_subdirectories(self) -> None:
        """Exclude everything below the passed directories that is not passed itself."""
        passed_paths = {
            self.root / path for path in (*self.directories, *self.explicit_files)
        }

        def exclude_children(directory: Path, *, only_directories: bool) -> None:
            for child in sorted(directory.iterdir()):
                if child in passed_paths or (only_directories and not child.is_dir()):
                    continue

                if any(path.is_relative_to(child) for path in passed_paths):
                    exclude_children(child, only_directories=False)
                elif child not in self.excluded_paths:
                    self.excluded_paths.append(child)

        for directory in self.directories:
            exclude_children(self.root / directory, only_directories=True)

    def _list_with_git(self, options: list[str], paths: list[str]) -> list[str]:
        result = self._run_git(
            self.root,
            ["--literal-pathspecs", "ls-files", "-z", *options, "--", *paths],
        )

        if result.returncode != 0:
            raise Error(f"git failed: {os.fsdecode(result.stderr).strip()}")

        return [entry for entry in os.fsdecode(result.stdout).split("\0") if entry]

    @classmethod
    def _find_git_root(cls, directory: Path) -> Path | None:
        """Find the root of the git repository the directory is in.

        Args:
            directory: The directory.

        Returns:
            The root, or None if the directory is not in a git repository.

        Raises:
            Error: If git fails for any other reason, such as a repository owned by
                another user. Continuing without git would include ignored files and
                submodules.
        """
        result = cls._run_git(directory, ["rev-parse", "--show-toplevel"])

        if result.returncode == 0:
            return Path(os.fsdecode(result.stdout).removesuffix("\n"))

        message = os.fsdecode(result.stderr).strip()

        # Without the parenthesis, the message is about a broken link to a repository.
        if re.search(r"not a git repository \(or any", message):
            return None

        raise Error(f"git failed: {message}")

    @classmethod
    def _run_git(
        cls, directory: Path, args: list[str]
    ) -> subprocess.CompletedProcess[bytes]:
        environment = {
            name: value
            for name, value in os.environ.items()
            if name not in cls._GIT_VARIABLES
        }
        # The messages are only recognized in English.
        environment["LC_ALL"] = "C"

        try:
            return subprocess.run(
                ["git", "-C", str(directory), *args],
                env=environment,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                check=False,
            )
        except OSError as error:
            raise Error(f"git: {files.describe_error(error)}") from None
