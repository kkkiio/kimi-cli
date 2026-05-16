Find files using glob patterns. Uses ripgrep under the hood for fast matching with `.gitignore` awareness.
{% if WINDOWS_PATH_HINT %}

${WINDOWS_PATH_HINT}
{% endif %}

**When to use:**

- Find files matching specific patterns (e.g., all Python files: `*.py`)
- Search for files recursively in subdirectories (e.g., `src/**/*.js`, `**/*.cs`)
- Locate configuration files (e.g., `*.config.*`, `*.json`)
- Find test files (e.g., `test_*.py`, `*_test.go`)

**Example patterns:**

- `*.py` - All Python files (recursively)
- `**/*.cs` - All C# files in the entire project
- `src/**/*.js` - All JavaScript files under `src/`
- `test_*.py` - Python test files starting with "test\_"
- `*.config.{js,ts}` - Config files with .js or .ts extension

Results are sorted by modification time (newest first) and limited to ${MAX_MATCHES} matches.
Use more specific patterns when you expect many results.
