"""Reverse an installation delta while preserving later, unrelated profile edits."""
import os
import tempfile
from hashlib import sha256
from copy import deepcopy
import yaml

ORDER = ("deepseek-astra","partner-style","peliane-memory","peliane-contact","peliane-growth")
MEMBERS = {("plugins","enabled"), ("plugins","disabled"), ("agent","disabled_toolsets")}
MISSING = object()


def require_reverse_order(current, name):
    later = ORDER[ORDER.index(name)+1:]
    plugins = current.get("plugins", {})
    if set(later).intersection(plugins.get("enabled", []) + list(plugins.get("entries", {}))):
        raise ValueError("Roll back dependent plugins first")


def reverse(before, after, current, path=()):
    if before == after:
        return current
    if current == after:
        return before
    if path in MEMBERS and all(isinstance(v, list) or v is MISSING for v in (before,after,current)):
        old, new, now = ([] if v is MISSING else v for v in (before,after,current))
        changed = set(old) ^ set(new)
        if changed and all(new.count(x)==now.count(x) for x in changed):
            result = [x for x in now if x not in changed]
            for i, x in enumerate(old):
                if x in changed:
                    result.insert(min(i,len(result)), x)
            return result if result or before is not MISSING else MISSING
    if (isinstance(after,dict) and isinstance(current,dict)
            and (isinstance(before,dict) or before is MISSING)
            and not (len(path)==3 and path[:2]==("plugins","entries"))):
        old = {} if before is MISSING else before
        result = deepcopy(current)
        for k in old.keys() | after.keys():
            value = reverse(old.get(k,MISSING),after.get(k,MISSING),current.get(k,MISSING),path+(k,))
            if value is MISSING:
                result.pop(k,None)
            else:
                result[k]=value
        return result if result or before is not MISSING else MISSING
    raise ValueError("Conflicting edit in " + ".".join(path))


def code_only(state):
    return {k:v for k,v in state.items() if k!="config.yaml"}


def restored(backup, expected, actual, current, name):
    require_reverse_order(current,name)
    if code_only(expected)!=code_only(actual):
        raise ValueError("Installed files changed")
    before=yaml.safe_load((backup/"config.yaml").read_bytes())
    if expected==actual:
        return before
    data=(backup/"after.yaml").read_bytes()
    if sha256(data).hexdigest()!=expected["config.yaml"]:
        raise ValueError("Deployment baseline mismatch")
    return reverse(before,yaml.safe_load(data),current)


def stamp(path):
    paths=[path] if path.is_file() else sorted(f for f in path.rglob("*") if f.is_file()
            and "__pycache__" not in f.parts and f.name!=".DS_Store")
    return {str(f.relative_to(path.parent)):sha256(f.read_bytes()).hexdigest() for f in paths}


def write(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name,path)


