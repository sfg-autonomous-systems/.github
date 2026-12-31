from __future__ import annotations

import os
import shlex
import sys
import textwrap
from pathlib import Path
from typing import TYPE_CHECKING

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.commands.command import Command
from sfg_contribution_tooling.compatibility import override
from sfg_contribution_tooling.configuration_files import ConfigurationFiles
from sfg_contribution_tooling.errors import Error
from sfg_contribution_tooling.vscode.extension_installer import ExtensionInstaller
from sfg_contribution_tooling.vscode.file_kind import FileKind
from sfg_contribution_tooling.vscode.vscode_file import VsCodeFile
from sfg_contribution_tooling.vscode.vscode_setup import VsCodeSetup

if TYPE_CHECKING:
    import argparse

    from sfg_contribution_tooling.language_setups import LanguageSetups


class InitCommand(Command):
    """Sets up the configuration and VS Code files, never changing existing ones."""

    NAME = "init"
    HELP = (
        "create the missing configuration and VS Code files and check the existing ones"
    )
    DESCRIPTION = textwrap.dedent("""\
        Copies the configuration files of the chosen languages into the directory and
        creates '.vscode/settings.json' and '.vscode/extensions.json'. Sets up all
        languages unless '--languages' is given.

        Never changes existing files, only checks them. For a configuration file that
        differs, prints a warning naming the reference to compare it with. For VS Code
        files that differ, prints the update command to run and exits with status 1.

        After creating '.vscode/extensions.json', offers to install the extensions.
    """)

    def __init__(self, language_setups: LanguageSetups) -> None:
        self._language_setups = language_setups

    @override
    def run(self, args: argparse.Namespace) -> int:
        directory = Path(args.directory)

        if not directory.is_dir():
            raise Error(f"'{os.path.relpath(directory)}' is not a directory.")

        selected_language_setups = self._language_setups.select(args.languages)
        configuration_files = ConfigurationFiles.combine(selected_language_setups)

        if args.agents_md:
            configuration_files = ConfigurationFiles(
                [*configuration_files.names, "AGENTS.md"]
            )

        vscode_setup = VsCodeSetup.combine(selected_language_setups)
        created_vscode_files: list[VsCodeFile] = []
        differing_vscode_files: list[tuple[VsCodeFile, list[str]]] = []

        # Loads and renders the VS Code files before writing any file, so a failure
        # leaves all unchanged.
        for name in ("settings.json", "extensions.json"):
            filepath = directory / ".vscode" / name

            if not filepath.exists():
                created_vscode_files.append(VsCodeFile.create(filepath, vscode_setup))
                continue

            vscode_file = VsCodeFile.load(filepath)
            differences = vscode_file.find_differences(vscode_setup)

            if differences:
                differing_vscode_files.append((vscode_file, differences))

        configuration_files.install(directory)

        for vscode_file, differences in differing_vscode_files:
            vscode_file.report(differences)

        for vscode_file in created_vscode_files:
            vscode_file.write()

        if any(
            vscode_file.kind is FileKind.Extensions
            for vscode_file in created_vscode_files
        ):
            ExtensionInstaller(vscode_setup).offer()

        if not differing_vscode_files:
            return 0

        command = shlex.join(
            [
                constants.PROGRAM_NAME,
                "update",
                *[
                    os.path.relpath(vscode_file.filepath)
                    for vscode_file, _ in differing_vscode_files
                ],
            ]
        )

        if args.languages:
            # Not quoted by 'shlex.join', whose single quotes would be nested in those
            # around the command.
            command += f' --languages "{" ".join(args.languages)}"'

        print(
            f"To merge the settings and extensions, run '{command}'.",
            file=sys.stderr,
        )

        return 1

    @override
    def _add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "directory",
            nargs="?",
            default=".",
            help="repository root (default: current directory)",
        )
        self._add_languages_argument(
            parser, self._language_setups.get_selectable_keys(), "languages to set up"
        )
        parser.add_argument(
            "--agents-md",
            action="store_true",
            help=(
                "also create an 'AGENTS.md' file that points agents to the docs command, "
                "handled like the configuration files"
            ),
        )
