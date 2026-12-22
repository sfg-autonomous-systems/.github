# Code Style & Tooling Guidelines

General style guidelines and the shared tooling and editor configuration. It also links to the language-specific style guidelines.

## General Style Guidelines

These guidelines apply to all languages. The language-specific style guidelines are linked in the table under [Editor & Repository Setup](#editor--repository-setup).

### Comments and Logs

- Write comments, log messages, etc. either as full sentences with punctuation, or as Title Case headings without punctuation, such as a comment that labels the code that follows.
- Enclose variable names, options, filenames, paths and other code in comments and log messages in single quotes instead of backticks or double quotes.
- Where a tool has a well-established convention that clashes with ours, follow the tool's convention instead. For example, `argparse` help texts are lowercase without punctuation.

#### Example

```python
parser.add_argument("--output-directory", help="directory to write the package to")

# Validate Inputs
if not pins:
    # 'pins' is empty, so there is no package to build.
    print(
        "Error: No tools are pinned in 'src/sfg-contribution-tooling-tools.toml'.",
        file=sys.stderr,
    )
    sys.exit(1)
```

## Tooling & Editor Configuration

We use **[Visual Studio Code](https://code.visualstudio.com/)** as our primary IDE. To ensure everyone's code is formatted identically and automatically upon saving, you must set up the tools and editor as described below.

### Tools

<!-- docs: omit -->

[![Version][version-badge]][control] [![Build][build-badge]][build] [![Ubuntu][ubuntu-badge]][apt-repo] [![Architectures][architectures-badge]][workflow]

[![actionlint-py][actionlint-py-badge]][tools] [![clang-format][clang-format-badge]][tools] [![dprint-py][dprint-py-badge]][tools] [![gersemi][gersemi-badge]][tools] [![ruff][ruff-badge]][tools] [![rumdl][rumdl-badge]][tools] [![shellcheck-py][shellcheck-py-badge]][tools] [![shfmt-py][shfmt-py-badge]][tools] [![ty][ty-badge]][tools]

<!-- docs: end -->

[version-badge]: https://img.shields.io/badge/dynamic/yaml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fsfg-autonomous-systems%2F.github%2Fmain%2Fsrc%2Fsfg-contribution-tooling%2FDEBIAN%2Fcontrol&query=%24.Version&label=sfg-contribution-tooling&color=A81D33&logo=debian&logoColor=white
[build-badge]: https://img.shields.io/github/actions/workflow/status/sfg-autonomous-systems/.github/build_and_submit_packages.yaml?branch=main&label=build&logo=githubactions&logoColor=white
[ubuntu-badge]: https://img.shields.io/badge/dynamic/yaml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fsfg-autonomous-systems%2F.github%2Fmain%2F.github%2Fworkflows%2Fbuild_and_submit_packages.yaml&query=%24.jobs.submit.strategy.matrix.distribution%5B*%5D&label=Ubuntu&color=E95420&logo=ubuntu&logoColor=white
[architectures-badge]: https://img.shields.io/badge/dynamic/yaml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fsfg-autonomous-systems%2F.github%2Fmain%2F.github%2Fworkflows%2Fbuild_and_submit_packages.yaml&query=%24.jobs.build.strategy.matrix.include%5B*%5D.architecture&label=architectures&color=blue
[actionlint-py-badge]: https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fsfg-autonomous-systems%2F.github%2Fmain%2Fsrc%2Fsfg-contribution-tooling-tools.toml&query=%24%5B%27pypi-packages%27%5D%5B%27actionlint-py%27%5D.version&label=actionlint-py&color=informational
[clang-format-badge]: https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fsfg-autonomous-systems%2F.github%2Fmain%2Fsrc%2Fsfg-contribution-tooling-tools.toml&query=%24%5B%27pypi-packages%27%5D%5B%27clang-format%27%5D.version&label=clang-format&color=informational
[dprint-py-badge]: https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fsfg-autonomous-systems%2F.github%2Fmain%2Fsrc%2Fsfg-contribution-tooling-tools.toml&query=%24%5B%27pypi-packages%27%5D%5B%27dprint-py%27%5D.version&label=dprint-py&color=informational
[gersemi-badge]: https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fsfg-autonomous-systems%2F.github%2Fmain%2Fsrc%2Fsfg-contribution-tooling-tools.toml&query=%24%5B%27github-release-binaries%27%5D.gersemi.version&label=gersemi&color=informational
[ruff-badge]: https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fsfg-autonomous-systems%2F.github%2Fmain%2Fsrc%2Fsfg-contribution-tooling-tools.toml&query=%24%5B%27pypi-packages%27%5D.ruff.version&label=ruff&color=informational
[rumdl-badge]: https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fsfg-autonomous-systems%2F.github%2Fmain%2Fsrc%2Fsfg-contribution-tooling-tools.toml&query=%24%5B%27pypi-packages%27%5D.rumdl.version&label=rumdl&color=informational
[shellcheck-py-badge]: https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fsfg-autonomous-systems%2F.github%2Fmain%2Fsrc%2Fsfg-contribution-tooling-tools.toml&query=%24%5B%27pypi-packages%27%5D%5B%27shellcheck-py%27%5D.version&label=shellcheck-py&color=informational
[shfmt-py-badge]: https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fsfg-autonomous-systems%2F.github%2Fmain%2Fsrc%2Fsfg-contribution-tooling-tools.toml&query=%24%5B%27pypi-packages%27%5D%5B%27shfmt-py%27%5D.version&label=shfmt-py&color=informational
[ty-badge]: https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fsfg-autonomous-systems%2F.github%2Fmain%2Fsrc%2Fsfg-contribution-tooling-tools.toml&query=%24%5B%27pypi-packages%27%5D.ty.version&label=ty&color=informational
[control]: ../src/sfg-contribution-tooling/DEBIAN/control
[build]: https://github.com/sfg-autonomous-systems/.github/actions/workflows/build_and_submit_packages.yaml?query=branch%3Amain
[apt-repo]: https://github.com/sfg-autonomous-systems/sfg_apt_repo
[workflow]: ../.github/workflows/build_and_submit_packages.yaml
[tools]: ../src/sfg-contribution-tooling-tools.toml

All formatters and linters come in the `sfg-contribution-tooling` package. [Add the SFG APT repository](https://github.com/sfg-autonomous-systems/sfg_apt_repo#add-the-apt-repository), then install the package:

```bash
sudo apt install sfg-contribution-tooling
```

### Editor & Repository Setup

In the repository root, run:

```bash
sfg-contribution-tooling init
```

See `sfg-contribution-tooling init --help` for what it does and its options.

| Language                      | Tools                      | Extensions                                                                                            | Configuration Files                                                              | Language-Specific Style Guidelines |
| ----------------------------- | -------------------------- | ----------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- | ---------------------------------- |
| C/C++                         | `clang-format`             | [`ms-vscode.cpptools`][cpptools]                                                                      | [`.clang-format`](config/.clang-format)                                          | [C/C++](style/c_cpp.md)            |
| CMake                         | `gersemi`                  | [`ms-vscode.cmake-tools`][cmake-tools], [`jkillian.custom-local-formatters`][custom-local-formatters] |                                                                                  | [CMake](style/cmake.md)            |
| Dockerfile/JSON/TOML/XML/YAML | `dprint`                   | [`jkillian.custom-local-formatters`][custom-local-formatters]                                         | [`dprint.jsonc`](config/dprint.jsonc)                                            |                                    |
| GitHub Actions                | `actionlint`, `shellcheck` | [`jimeh.actionlint`][actionlint]                                                                      |                                                                                  |                                    |
| Markdown                      | `rumdl`                    | [`rvben.rumdl`][rumdl]                                                                                | [`.rumdl.toml`](config/.rumdl.toml)                                              |                                    |
| Python                        | `ruff`, `ty`               | [`ms-python.python`][python], [`charliermarsh.ruff`][ruff], [`astral-sh.ty`][ty]                      | [`ruff.toml`](config/ruff.toml), [`ty.toml`](config/ty.toml)                     | [Python](style/python.md)          |
| Shell                         | `shellcheck`, `shfmt`      | [`mads-hartmann.bash-ide-vscode`][bash-ide]                                                           | [`.editorconfig`](config/.editorconfig), [`.shellcheckrc`](config/.shellcheckrc) | [Shell](style/shell.md)            |

[cpptools]: https://marketplace.visualstudio.com/items?itemName=ms-vscode.cpptools
[cmake-tools]: https://marketplace.visualstudio.com/items?itemName=ms-vscode.cmake-tools
[custom-local-formatters]: https://marketplace.visualstudio.com/items?itemName=jkillian.custom-local-formatters
[actionlint]: https://marketplace.visualstudio.com/items?itemName=jimeh.actionlint
[rumdl]: https://marketplace.visualstudio.com/items?itemName=rvben.rumdl
[python]: https://marketplace.visualstudio.com/items?itemName=ms-python.python
[ruff]: https://marketplace.visualstudio.com/items?itemName=charliermarsh.ruff
[ty]: https://marketplace.visualstudio.com/items?itemName=astral-sh.ty
[bash-ide]: https://marketplace.visualstudio.com/items?itemName=mads-hartmann.bash-ide-vscode

The settings and extensions of each language are in [`language-setups.jsonc`](../src/sfg-contribution-tooling/opt/sfg-contribution-tooling/share/language-setups.jsonc), for reference only.

> [!warning]
> ty and Bash IDE look for `ty.toml` and `.shellcheckrc` only in the VS Code workspace directory and its parent directories. Open the repository root as the workspace.

> [!warning]
> Configure each tool in exactly one place. Do not additionally add `[tool.ruff]`, `[tool.rumdl]`, or `[tool.ty]` sections to a `pyproject.toml`: `ruff.toml`, `.rumdl.toml`, and `ty.toml` take precedence and such sections are ignored.

### Check & Fix a Repository

The editor only applies the tools to the files you open. To run them on a whole repository, use:

```bash
sfg-contribution-tooling check # Report findings without changing files.
sfg-contribution-tooling fix   # Format files and apply safe fixes.
```

Both also take files and directories, such as the changed files in a pre-commit hook. See `sfg-contribution-tooling check --help` and `sfg-contribution-tooling fix --help` for their options and exit statuses.

The results are the same as when running the tools directly, with the configuration files of the repository. A configuration file is required if the repository contains files of its language, e.g. `dprint.jsonc` for any JSON file.

#### Exclude Files

To exclude files, such as vendored or generated code, use the mechanism of each tool. `check` and `fix` also apply it to files passed to them:

| Tool                  | Exclusion                                                                                           |
| --------------------- | --------------------------------------------------------------------------------------------------- |
| `clang-format`        | [`.clang-format-ignore`](https://clang.llvm.org/docs/ClangFormat.html#clang-format-ignore)          |
| `dprint`              | [`excludes`](https://dprint.dev/config/#excludes) in `dprint.jsonc`                                 |
| `gersemi`             | [`.ignore`](https://github.com/BlankSpruce/gersemi#usage)                                           |
| `ruff`                | [`extend-exclude`](https://docs.astral.sh/ruff/settings/#extend-exclude) in `ruff.toml`             |
| `rumdl`               | [`exclude`](https://rumdl.dev/global-settings/#exclude) in `.rumdl.toml`                            |
| `shellcheck`, `shfmt` | [`ignore = true`](https://github.com/mvdan/sh/blob/master/cmd/shfmt/shfmt.1.scd) in `.editorconfig` |
| `ty`                  | [`src.exclude`](https://docs.astral.sh/ty/reference/configuration/#exclude_1) in `ty.toml`          |

`check` and `fix` differ from the tools in the following:

- Submodules and other repositories inside the repository are skipped unless a path inside one is passed.
- `shellcheck` has no exclusions of its own, so it follows `.editorconfig` like `shfmt`.
- `clang-format`, `shellcheck` and `shfmt` skip files that git ignores.
- `gersemi` also applies `.ignore` and `.gitignore` to passed files.
