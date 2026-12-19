"""Build standalone plugin packages from shared local policies."""
from layout import ROOT, PLUGINS
from restore import write

NAMES = ("partner-style", "peliane-memory", "peliane-contact", "peliane-growth")


def package(check=True):
    # The router shares the wire parser only. Keep its standalone gate untouched.
    router = PLUGINS / "deepseek-astra" / "_owner.py"
    if router.is_symlink():
        raise ValueError("Linked router policy")
    marker = b"class OwnerGate:"
    header, sep, _ = (ROOT / "shared/owner.py").read_bytes().partition(marker)
    current, existing, gate = router.read_bytes().partition(marker)
    if not sep or not existing:
        raise ValueError("Missing owner policy boundary")
    if header != current:
        if check:
            raise ValueError("Router wire parser differs from shared policy")
        write(router, header + existing + gate)
    for module, targets in (
        ("owner", NAMES),
        ("tone", ("partner-style", "peliane-growth")),
        ("llm", ("peliane-contact", "peliane-growth")),
    ):
        data = (ROOT/"shared"/(module+".py")).read_bytes()
        for name in targets:
            dest = PLUGINS/name/("_"+module+".py")
            if check:
                if dest.is_symlink() or dest.read_bytes() != data:
                    raise ValueError("Rebuild plugin packages with scripts/package_owner.py")
            else:
                write(dest, data)


if __name__ == "__main__":
    package(check=False)
