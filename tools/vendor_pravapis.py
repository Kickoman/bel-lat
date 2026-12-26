"""Refresh the reviewed Pravapis subset from a clean, pinned Git checkout."""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib

REVISION = "3a45284bda9d60da8ba2e7a34f23e8b5daeb8ed6"
DEST = Path(__file__).resolve().parents[1] / "src/bel_lat/_pravapis"
MODULES = (
    "casing", "config", "dataversion", "morphology", "normalize", "pipeline",
    "stress", "tokenize", "types", "lexicon/__init__", "lexicon/builder",
    "lexicon/case_forms", "lexicon/stems", "lexicon/store", "rules/__init__",
    "rules/engine", "rules/function_words", "rules/loanwords",
    "rules/morphology", "rules/palatalization",
)


def adapt(name, source):
    source = re.sub(r"(?m)^(\s*from )pravapis\b", r"\1bel_lat._pravapis", source)
    if name == "config":
        # Never read arbitrary rules or Python callbacks from cwd or an environment variable.
        start = source.index("def find_data_dir()")
        end = source.index("class Config(")
        source = (source[:start] + 'def find_data_dir() -> Path:\n'
                  '    return Path(__file__).resolve().parent / "data"\n\n\n' + source[end:])
        source = source.replace("import os\n", "").replace('ENV_DATA_DIR: Final[str] = "PRAVAPIS_DATA_DIR"\n', "")
    if name == "pipeline":
        # bel-lat supplies its own transliteration and only uses the rule-based path.
        source = re.sub(r"(?m)^from bel_lat\._pravapis\.translit.*\n", "", source)
        source = source.replace("    Script,\n", "")
        source = source[:source.index("    # --- script")] + source[source.index("    @classmethod\n    def from_config"):]
        start = source.index("        if config.model is not None:")
        end = source.index("        function_words = FunctionWords.load", start)
        source = source[:start] + source[end:]
        source = source.replace("TYPE_CHECKING, ", "Any, ")
        source = re.sub(r"if TYPE_CHECKING:\n    from .* import Disambiguator", "Disambiguator = Any", source)
        # Avoid scanning every word and copying the full output for each Ў/У.
        source = source.replace("        for ti, new in self._optional_conjunctions",
                                "        by_token = dict(words)\n        for ti, new in self._optional_conjunctions")
        source = source.replace("next(c for t, c in words if t == ti)", "by_token[ti]")
        source = source.replace("        changes: list[tuple[int, str]] = []",
                                "        out = list(out)\n        changes: list[tuple[int, str]] = []")
        source = source.replace("out = [*out[:i], new, *out[i + 1 :]]", "out[i] = new")
    return source


def main(repo):
    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()

    if git("rev-parse", "HEAD") != REVISION or git("status", "--porcelain"):
        raise SystemExit(f"Use a clean checkout of sewstie/pravapis at {REVISION}")
    version = tomllib.loads((repo / "pyproject.toml").read_text())["project"]["version"]
    DEST.mkdir(exist_ok=True)
    (DEST / "__init__.py").write_text(
        f'"""Private subset of sewstie/pravapis at {REVISION}. See LICENSE and data/LICENSE."""\n\n'
        f'__version__ = "{version}"\n'
    )
    for name in MODULES:
        path = DEST / f"{name}.py"
        path.parent.mkdir(exist_ok=True)
        path.write_text(adapt(name, (repo / "src/pravapis" / f"{name}.py").read_text(encoding="utf-8")), encoding="utf-8")

    manifest = (repo / "data/MANIFEST").read_text().splitlines()
    paths = [p for p in manifest if p.startswith(("lexicon/", "rules/", "stress/", "morphology/"))]
    for name in ["LICENSE", "VERSION", "stress/README.md", "stress/SOURCE",
                 "morphology/README.md", "morphology/SOURCE", *paths]:
        dest = DEST / "data" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not name.endswith(".marisa"):
            text = (repo / "data" / name).read_text(encoding="utf-8")
            dest.write_text(text.replace('"pravapis.rules.', '"bel_lat._pravapis.rules.'), encoding="utf-8")
        else:
            shutil.copyfile(repo / "data" / name, dest)
    (DEST / "data/MANIFEST").write_text("\n".join(paths) + "\n")
    shutil.copyfile(repo / "LICENSE", DEST / "LICENSE")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
