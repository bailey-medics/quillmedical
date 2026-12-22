"""The backend never uses Pillow's ImageMath.

``backend/.pip-audit-ignore`` excuses GHSA-rr9w-vmjp-9cg9 on that
ground: ImageMath's integer divide and modulo crash the process on a
crafted image, and nothing here calls them. This keeps the excuse true.
If ImageMath is ever needed, that line has to come out of the ignore file
first, and the advisory be fixed by a Pillow release.

Reads the syntax tree, so a mention in a comment or a docstring, such as
this one, is not an import.
"""

import ast
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent

#: The folders of code that runs: the app and its scripts.
_SOURCE_DIRS = (BACKEND / "app", BACKEND / "scripts")


def _python_files() -> list[Path]:
    return sorted(
        path
        for folder in _SOURCE_DIRS
        for path in folder.rglob("*.py")
        if not path.name.endswith("_test.py")
    )


def imagemath_imports(tree: ast.AST) -> list[int]:
    """The line of each import that reaches ``PIL.ImageMath``.

    Covers ``import PIL.ImageMath``, ``from PIL import ImageMath`` and
    ``from PIL.ImageMath import ...``.
    """
    found: list[int] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(
                alias.name == "PIL.ImageMath"
                or alias.name.startswith("PIL.ImageMath.")
                for alias in node.names
            ):
                found.append(node.lineno)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module == "PIL.ImageMath" or (
                module == "PIL"
                and any(alias.name == "ImageMath" for alias in node.names)
            ):
                found.append(node.lineno)

    return found


def test_no_backend_code_imports_imagemath() -> None:
    offending: list[str] = []

    for path in _python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for line in imagemath_imports(tree):
            offending.append(f"{path.relative_to(BACKEND)}:{line}")

    assert offending == [], (
        "ImageMath is imported, so the GHSA-rr9w-vmjp-9cg9 excuse in "
        f"backend/.pip-audit-ignore no longer holds: {offending}"
    )


def test_finds_each_way_of_importing_imagemath() -> None:
    source = (
        "import PIL.ImageMath\n"
        "from PIL import Image, ImageMath\n"
        "from PIL.ImageMath import lambda_eval\n"
        "from PIL import Image\n"
        "import PIL\n"
    )

    found = imagemath_imports(ast.parse(source))

    assert found == [1, 2, 3]
