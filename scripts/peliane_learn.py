import subprocess
import os, sys, importlib.util, time
from pathlib import Path


def load(folder):
    spec = importlib.util.spec_from_file_location("peliane_growth", folder / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def observe_community(mode="--community-only"):
    # Bound DNS, TLS and slow streams without changing the daily job's outcome.
    try:
        subprocess.run([sys.executable, "-IB", str(Path(__file__).resolve()), mode],
                       timeout=40, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        print("Community check incomplete")


if __name__ == "__main__":
    os.umask(0o077)
    sys.dont_write_bytecode = True
    home = Path.home() / ".hermes"
    try:
        if Path(os.getenv("HERMES_HOME") or home).resolve() != home.resolve():
            raise ValueError("profile")
        mod = load(home / "plugins/peliane-growth")
        ts = time.time()
        if sys.argv[1:] == ["--community-only"]:
            print(mod.community.run(home, ts))
            sys.exit(0)
        if sys.argv[1:] == ["--meyo-only"]:
            mod.community.meyo.run(home,ts)
            sys.exit(0)
        if sys.argv[1:] == ["--community-visit"]:
            with mod.exchange.locked(home) as (db,rev,on):
                if on:
                    mod.community.lab.run(db,ts)
            mod.exchange.revisit(home,ts)
            sys.exit(0)
        archive_failed = False
        try:
            mod.qq_day.archive(home, ts)
        except Exception:
            archive_failed = True
            print("QQ archive incomplete")
        with mod.core.dbopen(home) as db:
            mod.core.reflect(home, db, ts)
        try:
            if mod.reading.run(home, ts) == "unavailable":
                raise RuntimeError("RSS")
        finally:
            observe_community()
            observe_community("--community-visit")
            observe_community("--meyo-only")
            try:
                maint = mod.storage.run(home, ts)
                for w in maint.get("host_warnings") or ():
                    print("Storage watermark:", w)
            except Exception:
                print("Storage maintenance incomplete")
        if archive_failed:
            sys.exit(1)
    except Exception:
        print("Péliane growth check incomplete")
        sys.exit(1)
