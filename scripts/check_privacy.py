"""Scan active repository files for leaked local user paths or secret literals."""
import os
import re
import sys

ACTIVE_ROOTS = [
    "README.md",
    "CHANGELOG.md",
    ".env.example",
    "Makefile",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "config",
    "dashboard",
    "plugins",
    "scripts",
    "shared",
    "integrations",
    "calendar",
    "tests",
    "docs",
]

SKIP_DIRS = {"node_modules", "dist", "__pycache__", ".git"}
TEXT_EXTS = (
    ".py", ".sh", ".swift", ".js", ".jsx", ".ts", ".tsx",
    ".json", ".yaml", ".yml", ".md", ".plist", ".example",
)

PATTERNS = [
    ("local_user_path", re.compile(r"/Users/(?!(?:example|user|alice|bob|yourname)/)[A-Za-z0-9._-]+/")),
    ("secret_literal", re.compile(r"(sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|BEGIN (RSA |OPENSSH )?PRIVATE KEY)")),
]


def iter_files():
    for root in ACTIVE_ROOTS:
        if os.path.isfile(root):
            yield root
        elif os.path.isdir(root):
            for dp, dns, fns in os.walk(root):
                dns[:] = [d for d in dns if d not in SKIP_DIRS]
                for fn in fns:
                    if fn.endswith(TEXT_EXTS):
                        yield os.path.join(dp, fn)


def main():
    issues = []
    for fp in iter_files():
        if os.path.normpath(fp) == os.path.normpath("scripts/check_privacy.py"):
            continue
        try:
            txt = open(fp, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        for name, rx in PATTERNS:
            if rx.search(txt):
                issues.append((name, fp))
    if issues:
        for name, fp in issues:
            print(f"FAIL [{name}] {fp}")
        return 1
    print("Privacy check passed (0 issues).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
