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
    """The part of a repository that the check command runs on.

    A directory that is not in a git repository, such as a workspace, counts as one too.
    The files that the repositories in it ignore are left out, and their submodules.
    """

    root: Path
    # The passed directories and files, relative to the root.
    directories: list[Path] = field(default_factory=list)
    explicit_files: list[Path] = field(default_factory=list)
    # The files in the passed paths, relative to the root. Leaves out symlinks, files
    # that git ignores unless they are passed themselves, and files in submodules.
    files: list[Path] = field(default_factory=list)
    # The passed files that git ignores, relative to the root, even if committed.
    ignored_files: list[Path] = field(default_factory=list)
    # The absolute paths of the submodules and other repositories in this one.
    excluded_paths: list[Path] = field(default_factory=list)

    # Set by git when it runs a hook, where they would redirect every git command to the
    # repository of the hook. For example, 'git commit' sets
    # 'GIT_INDEX_FILE=.git/index' for a pre-commit hook, so git fails in a submodule,
    # where '.git' is a file. In a linked worktree, it also sets 'GIT_DIR', so a passed
    # subdirectory is taken for the root of the repository.
    _GIT_VARIABLES: ClassVar[tuple[str, ...]] = (
        "GIT_COMMON_DIR",
        "GIT_DIR",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_PREFIX",
        "GIT_WORK_TREE",
    )

    @classmethod
    def find_all(cls, paths: list[Path]) -> list[Repository]:
        """Find the repositories the paths are in.

        A path in a submodule belongs to the submodule, as it is a repository of its
        own. Symlinks are skipped, except for those to directories.

        Args:
            paths: The passed files and directories.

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

            repository = repositories.setdefault(root, cls(root))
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

        return list(repositories.values())

    def _find_files_with_git(self) -> None:
        # Not limited to the passed paths, as some tools always search the whole
        # repository, so they need all excluded paths.
        staged_entries = self._list_with_git("--stage")
        # Lists another repository that is not a submodule as a directory. Its files do
        # not belong to this repository either.
        found_paths = self._list_with_git("--cached", "--others", "--exclude-standard")
        excluded_paths = [
            *(
                entry.partition("\t")[2]
                for entry in staged_entries
                if entry.startswith("160000 ")
            ),
            *(path for path in found_paths if path.endswith("/")),
        ]
        self.excluded_paths = [
            self.root / path for path in dict.fromkeys(excluded_paths)
        ]
        self.ignored_files = self._find_ignored_files()
        self._add_files(
            [
                *(
                    path
                    for path in map(Path, found_paths)
                    if path in self.explicit_files
                    or any(
                        path.is_relative_to(directory) for directory in self.directories
                    )
                ),
                *self.ignored_files,
            ]
        )

    def _find_ignored_files(self) -> list[Path]:
        if not self.explicit_files:
            return []

        # Without '--no-index', it leaves out committed files.
        result = self._run_git(
            self.root,
            ["check-ignore", "--no-index", "-z", "--stdin"],
            b"".join(os.fsencode(path) + b"\0" for path in self.explicit_files),
        )

        # Status 1 means that no file is ignored.
        if result.returncode not in (0, 1):
            raise Error(f"git failed: {os.fsdecode(result.stderr).strip()}")

        return [Path(path) for path in os.fsdecode(result.stdout).split("\0") if path]

    def _find_files_without_git(self) -> None:
        found_paths = list(self.explicit_files)

        for directory in self.directories:
            for parent, subdirectory_names, names in os.walk(self.root / directory):
                if ".git" in (*subdirectory_names, *names) and self._find_git_root(
                    Path(parent)
                ) == Path(parent):
                    repository = Repository(Path(parent), [Path()])
                    repository._find_files_with_git()
                    self.excluded_paths += repository.excluded_paths
                    found_paths += [
                        (repository.root / path).relative_to(self.root)
                        for path in repository.files
                    ]
                    subdirectory_names.clear()
                    continue

                subdirectory_names[:] = sorted(
                    name for name in subdirectory_names if name != ".git"
                )
                found_paths += [
                    (Path(parent) / name).relative_to(self.root)
                    for name in sorted(names)
                ]

        self._add_files(found_paths)

    def _add_files(self, found_paths: Iterable[Path]) -> None:
        # Git lists a file with merge conflicts several times.
        for path in dict.fromkeys(found_paths):
            absolute_path = self.root / path

            # The target of a link is checked itself if it is in the repository, and
            # tools that write a new file would replace the link.
            if absolute_path.is_file() and not absolute_path.is_symlink():
                self.files.append(path)

    def _list_with_git(self, *options: str) -> list[str]:
        result = self._run_git(self.root, ["ls-files", "-z", *options])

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
        cls, directory: Path, args: list[str], stdin: bytes = b""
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
                input=stdin,
                capture_output=True,
                check=False,
            )
        except OSError as error:
            raise Error(f"git: {files.describe_error(error)}") from None
