"""A quick code check (about 30 seconds) that runs before every release and on every pull request.

It finds names that don't exist: a function that was renamed, a module that was never imported, a variable from
another function. Those break a feature without any error you'd see, because the app catches the failure and shows
an empty list instead (Settings → Events lost its show switches that way in 2.2.0).

  Python (app/): pyflakes, only the messages that are always bugs (undefined names, misplaced statements, broken
  % or .format() strings).
  Page scripts: ESLint on the window's scripts joined in the order index.html loads them (they share one global
  scope, so a name defined in one file is fine in another), and on the phone app. Only rules that catch real bugs.

Usage: python dev/check_code.py            (needs `pip install pyflakes` and Node.js; ESLint installs itself once)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ESLINT, GLOBALS = "eslint@9.39.5", "globals@15.15.0"
CACHE = os.environ.get("MASTERLOG_LINT_DIR") or os.path.join(os.path.expanduser("~"), ".cache", "masterlog-lint")

# ESLint rules that only fire on real mistakes. Features in the page scripts replace each other's functions on
# purpose (renderView, showSettingsTab…), so no-func-assign stays off.
RULES = {r: "error" for r in (
    "no-undef", "no-dupe-keys", "no-dupe-args", "no-dupe-class-members", "no-dupe-else-if", "no-duplicate-case",
    "no-unreachable", "no-self-compare", "no-self-assign", "no-constant-binary-expression", "no-unsafe-negation",
    "no-unsafe-optional-chaining", "no-unsafe-finally", "use-isnan", "valid-typeof", "no-cond-assign",
    "no-redeclare", "no-import-assign", "no-sparse-arrays", "no-compare-neg-zero", "no-const-assign",
    "no-class-assign", "no-loss-of-precision", "no-obj-calls", "no-setter-return", "no-unexpected-multiline",
    "getter-return", "for-direction", "no-async-promise-executor", "no-invalid-regexp", "no-empty-character-class")}


def check_python():
    try:
        from pyflakes import api, messages, reporter
    except ImportError:
        return ["pyflakes isn't installed: pip install pyflakes==4.1.0"]
    bugs = (messages.UndefinedName, messages.UndefinedLocal, messages.UndefinedExport, messages.DuplicateArgument,
            messages.ReturnOutsideFunction, messages.YieldOutsideFunction, messages.ContinueOutsideLoop,
            messages.BreakOutsideLoop, messages.DefaultExceptNotLast, messages.TwoStarredExpressions,
            messages.TooManyExpressionsInStarredAssignment, messages.IfTuple, messages.AssertTuple, messages.IsLiteral,
            messages.ForwardAnnotationSyntaxError, messages.PercentFormatInvalidFormat,
            messages.PercentFormatMixedPositionalAndNamed, messages.PercentFormatUnsupportedFormatCharacter,
            messages.PercentFormatPositionalCountMismatch, messages.PercentFormatExtraNamedArguments,
            messages.PercentFormatMissingArgument, messages.PercentFormatExpectedMapping,
            messages.PercentFormatExpectedSequence, messages.PercentFormatStarRequiresSequence,
            messages.StringDotFormatExtraPositionalArguments, messages.StringDotFormatExtraNamedArguments,
            messages.StringDotFormatMissingArgument, messages.StringDotFormatMixingAutomatic,
            messages.StringDotFormatInvalidFormat)

    class Collect(reporter.Reporter):
        def __init__(self):
            super().__init__(sys.stdout, sys.stderr)
            self.found = []

        def flake(self, m):
            if isinstance(m, bugs):
                self.found.append(f"{os.path.relpath(m.filename, ROOT)}:{m.lineno}  {m.message % m.message_args}")

        def syntaxError(self, filename, msg, lineno, offset, text):
            self.found.append(f"{os.path.relpath(filename, ROOT)}:{lineno}  syntax error: {msg}")

        def unexpectedError(self, filename, msg):
            self.found.append(f"{os.path.relpath(filename, ROOT)}  {msg}")

    r = Collect()
    for folder in ("app", "dev"):
        for name in sorted(os.listdir(os.path.join(ROOT, folder))):
            if name.endswith(".py"):
                api.checkPath(os.path.join(ROOT, folder, name), r)
    return r.found


def eslint_dir():
    """ESLint and its list of browser names, installed once into a cache folder (pinned versions)."""
    bin_ = os.path.join(CACHE, "node_modules", "eslint", "bin", "eslint.js")
    if not os.path.exists(bin_):
        npm = shutil.which("npm")
        if not npm:
            raise RuntimeError("Node.js isn't installed (it runs ESLint for the page scripts)")
        os.makedirs(CACHE, exist_ok=True)
        subprocess.run([npm, "install", "--prefix", CACHE, "--no-save", "--no-audit", "--no-fund", "--silent", ESLINT, GLOBALS], check=True)
    return CACHE


def bundle(html, base, out):
    """The scripts index.html loads, joined in its order; returns [(first line in the bundle, original file)]."""
    srcs = re.findall(r'<script\s+src="([^"]+)"', open(html, encoding="utf-8").read())
    parts, starts, line = [], [], 1
    for src in srcs:
        text = open(os.path.join(base, src), encoding="utf-8").read()   # its own "use strict" stays: harmless mid-file
        starts.append((line + 1, src))
        parts.append(f"/* {src} */\n{text}\n")
        line += 1 + text.count("\n") + 1
    open(out, "w", encoding="utf-8").write('"use strict";\n' + "".join(parts))   # strict, like each file on its own
    return [(a + 1, f) for a, f in starts]        # where each file's own first line sits in the bundle


def check_scripts():
    try:
        lint = eslint_dir()
    except Exception as e:
        return [f"page scripts not checked: {e}"]
    tmp = tempfile.mkdtemp(prefix="masterlog-lint-")
    try:
        ui = os.path.join(ROOT, "app", "ui")
        maps = {"window.js": bundle(os.path.join(ui, "index.html"), ui, os.path.join(tmp, "window.js"))}
        web = os.path.join(ROOT, "web")
        maps["phone.js"] = bundle(os.path.join(web, "index.html"), web, os.path.join(tmp, "phone.js"))
        shutil.copy(os.path.join(web, "sw.js"), os.path.join(tmp, "sw.js"))
        maps["sw.js"] = [(1, "sw.js")]
        globals_js = "file://" + os.path.join(lint, "node_modules", "globals", "index.js").replace("\\", "/")
        config = f"""import globals from {json.dumps(globals_js)};
const rules = {json.dumps(RULES)};
const base = {{ ecmaVersion: 2024, sourceType: "script" }};
export default [
  {{ files: ["window.js", "phone.js"], languageOptions: {{ ...base, globals: {{ ...globals.browser, pywebview: "readonly" }} }}, rules }},
  {{ files: ["sw.js"], languageOptions: {{ ...base, globals: {{ ...globals.serviceworker }} }}, rules }},
];
"""
        open(os.path.join(tmp, "eslint.config.mjs"), "w").write(config)
        node = shutil.which("node")
        run = subprocess.run([node, os.path.join(lint, "node_modules", "eslint", "bin", "eslint.js"), "-f", "json", "window.js", "phone.js", "sw.js"],
                             cwd=tmp, capture_output=True, text=True)
        try:
            results = json.loads(run.stdout)
        except ValueError:
            return [f"ESLint didn't run: {(run.stderr or run.stdout).strip()[:400]}"]
        found = []
        for res in results:
            starts = maps[os.path.basename(res["filePath"])]
            for m in res["messages"]:
                ln = m.get("line") or 0
                first, src = max((s for s in starts if s[0] <= ln), default=(1, "?"))
                found.append(f"{src}:{ln - first + 1}  {m.get('ruleId') or 'syntax'}: {m['message']}")
        return found
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    problems = [("Python", p) for p in check_python()] + [("Page", p) for p in check_scripts()]
    for kind, p in problems:
        print(f"{kind}: {p}")
    print("Code check: " + (f"{len(problems)} problem(s)" if problems else "clean"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
