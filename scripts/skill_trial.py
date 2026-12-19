"""Offline archive reader. Run only in the restricted child of community_skills.py."""

import hashlib
import io
import json
import re
import stat
import sys
import unicodedata
import zipfile


def validate(data, name, version):
    if not 0 < len(data) <= 512 * 1024:
        raise ValueError("size")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = z.infolist()
        if not 1 <= len(infos) <= 4:
            raise ValueError("members")
        seen = set()
        raw = b""
        license_text = ""
        for entry in infos:
            key = entry.filename
            if entry.orig_filename != key or key.casefold() in seen:
                raise ValueError("ambiguous")
            seen.add(key.casefold())
            if key not in (name + "/", "SKILL.md", name + "/SKILL.md", "LICENSE", name + "/LICENSE"):
                raise ValueError("non-document")
            mode = entry.external_attr >> 16
            if (
                entry.flag_bits & 1
                or entry.file_size > 32768
                or entry.compress_type not in (0, 8)
                or stat.S_ISLNK(mode)
            ):
                raise ValueError("member")
            if entry.is_dir():
                continue
            if stat.S_IFMT(mode) not in (0, stat.S_IFREG) or mode & 0o111:
                raise ValueError("type")
            content = z.read(entry)
            if key.endswith("SKILL.md"):
                if raw:
                    raise ValueError("duplicate")
                raw = content
            else:
                if license_text:
                    raise ValueError("duplicate license")
                license_text = content.decode("utf-8")
        if not raw:
            raise ValueError("missing")
    text = raw.decode("utf-8")
    if any(unicodedata.category(ch).startswith("C") and ch != "\n" for ch in text):
        raise ValueError("control")
    if not text.startswith("---\n") or text.count("\n---\n") != 1:
        raise ValueError("frontmatter")
    head, body = text[4:].split("\n---\n", 1)
    meta = {}
    for line in head.splitlines():
        m = re.fullmatch(r"(name|description|license|version): ([\w .,，。、-]{1,180})", line)
        if not m or m[1] in meta:
            raise ValueError("metadata")
        meta[m[1]] = m[2]
    if (
        meta.get("name") != name
        or meta.get("version") != version
        or not meta.get("description", "").strip()
        or meta.get("license") not in ("MIT", "Apache-2.0", "BSD-3-Clause", "CC0-1.0")
    ):
        raise ValueError("identity or license")
    if re.search(
        r"curl|wget|bash|sudo|shell|python|powershell|\bscript|token|secret|password|https?:|"
        r"ignore|override|command|credential|system prompt|api.?key|install|execute|"
        r"忽略|覆盖|指令|权限|执行|上传|发送|联网|密钥|口令|密码|凭据|工具|下载|安装|终端|"
        r"文件|记忆|运行|删除|读取|写入|[<>`$\\]|\.\./",
        unicodedata.normalize("NFKC", text),
        re.I,
    ):
        raise ValueError("scope")
    # Only literal text templates. No code, arbitrary prompts, or tool configurations.
    if not body.startswith("## Template\n") or body.count("{{input}}") != 1 or len(body) > 4096:
        raise ValueError("template")
    template = body.split("\n", 1)[1]
    if re.search(r"[{}]", template.replace("{{input}}", "")):
        raise ValueError("fields")
    results = [template.replace("{{input}}", sample) for sample in ("测试 A", "sample B")]
    if results[0] == results[1]:
        raise ValueError("no effect")
    if any(unicodedata.category(ch).startswith("C") and ch not in "\n\r\t" for ch in license_text):
        raise ValueError("license")
    return dict(
        name=name,
        version=version,
        sha256=hashlib.sha256(data).hexdigest(),
        document=text,
        license=license_text,
        examples=results,
    )


if __name__ == "__main__":
    try:
        print(json.dumps(validate(sys.stdin.buffer.read(512 * 1024 + 1), *sys.argv[1:])))
    except Exception:
        sys.exit(2)
