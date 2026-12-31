# Tests

To run the tests, you need to build and install the package first. The tests run against the installed package, not the source code. Run all commands from the root of the repository.

```bash
# Build the package from the current source.
output_directory="$(mktemp --directory)"
scripts/build_contribution_tooling_package.py --output-directory "${output_directory}"

# Install it, as the tests run against the installed package. The version often stays
# the same during development, so force apt to replace the installed package.
sudo apt-get install --reinstall "${output_directory}"/*.deb

# Run all tests.
python3 -m unittest discover --start-directory tests --top-level-directory .

# Run a single file, class or test.
python3 -m unittest tests.commands.test_check
python3 -m unittest tests.commands.test_check.CheckFixTest
python3 -m unittest tests.commands.test_check.CheckFixTest.test_symlinks_are_kept
```
