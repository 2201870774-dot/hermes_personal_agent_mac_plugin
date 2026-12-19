"""First-run auto-installer, instance manager, and Hermes Desktop/CLI detector."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import yaml

APP_SUPPORT_CONFIG = Path.home() / "Library/Application Support/Peliane Growth/config.json"
CORE_PLUGINS = ("partner-style", "peliane-memory", "peliane-contact", "peliane-growth")
OPTIONAL_ROUTER = "deepseek-astra"
RUNTIME_SCRIPTS = ("peliane_learn.py", "peliane_tick.py", "qq_delivery.py")
DEFAULT_VERSION = "2.0.0"


def _read_app_config(config_path=APP_SUPPORT_CONFIG):
    try:
        data = json.loads(Path(config_path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_app_config(data, config_path=APP_SUPPORT_CONFIG):
    p = Path(config_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(p)


def resolve_active_home(config_path=APP_SUPPORT_CONFIG):
    env_home = os.environ.get("HERMES_HOME", "").strip()
    if env_home:
        return Path(env_home).expanduser()
    saved = _read_app_config(config_path).get("hermes_home", "")
    if isinstance(saved, str) and saved.strip():
        return Path(saved.strip()).expanduser()
    return Path.home() / ".hermes"


def detect_hermes_runtimes():
    """Detect installed Hermes Desktop App and Hermes CLI executables."""
    found = []
    seen = set()

    def add(kind, path_like):
        if not path_like:
            return
        p = Path(path_like).expanduser()
        key = str(p)
        if key in seen:
            return
        if p.is_file() and os.access(p, os.X_OK):
            seen.add(key)
            found.append({"kind": kind, "path": str(p)})

    # 1. Explicit env override
    env_bin = os.environ.get("HERMES_BIN", "").strip()
    if env_bin:
        add("custom", env_bin)
    env_payload = os.environ.get("HERMES_APP_PAYLOAD", "").strip()
    if env_payload:
        add("desktop", Path(env_payload).expanduser() / "bin/hermes")

    # 2. macOS Hermes Desktop App bundles
    for app_root in (
        Path("/Applications/Hermes Agent.app/Contents/Resources/agent-payload/bin/hermes"),
        Path.home() / "Applications/Hermes Agent.app/Contents/Resources/agent-payload/bin/hermes",
    ):
        add("desktop", app_root)

    # 3. Hermes CLI (PATH + common macOS user/Homebrew/pipx/uv locations)
    which_bin = shutil.which("hermes")
    if which_bin:
        add("cli", which_bin)
    for cli_candidate in (
        Path.home() / ".local/bin/hermes",
        Path("/opt/homebrew/bin/hermes"),
        Path("/usr/local/bin/hermes"),
        Path.home() / ".hermes/venv/bin/hermes",
        Path.home() / ".cargo/bin/hermes",
    ):
        add("cli", cli_candidate)

    return found


def detect_hermes_bin(config_path=APP_SUPPORT_CONFIG):
    saved = _read_app_config(config_path).get("hermes_bin", "")
    if isinstance(saved, str) and saved.strip():
        p = Path(saved.strip()).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return p
    runtimes = detect_hermes_runtimes()
    if runtimes:
        return Path(runtimes[0]["path"])
    return Path("/Applications/Hermes Agent.app/Contents/Resources/agent-payload/bin/hermes")


def detect_payload_dir():
    """Locate bundled payload inside .app/Contents/Resources/payload or repo root."""
    here = Path(__file__).resolve().parent
    bundled = here / "payload"
    if (bundled / "plugins").is_dir():
        return bundled
    repo_root = here.parent
    if (repo_root / "plugins").is_dir():
        return repo_root
    return None


def payload_version(payload_dir=None):
    pdir = payload_dir or detect_payload_dir()
    if not pdir:
        return DEFAULT_VERSION
    vf = pdir / "version.json"
    if vf.is_file():
        try:
            data = json.loads(vf.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("version"):
                return str(data["version"])
        except (OSError, ValueError):
            pass
    return DEFAULT_VERSION


def _read_dotenv_lines(path):
    try:
        return path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return []


def _parse_dotenv(path):
    out = {}
    for line in _read_dotenv_lines(path):
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k = k.strip()
        if k.startswith("export "):
            k = k[7:].strip()
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
            v = v[1:-1]
        if k:
            out[k] = v
    return out


def _update_dotenv(path, updates):
    """Idempotently update/add keys in .env while preserving all unrelated entries."""
    lines = _read_dotenv_lines(path)
    remaining = dict(updates)
    new_lines = []
    for line in lines:
        s = line.strip()
        matched_key = None
        if s and not s.startswith("#") and "=" in s:
            k = s.split("=", 1)[0].strip()
            if k.startswith("export "):
                k = k[7:].strip()
            if k in remaining:
                matched_key = k
        if matched_key is not None:
            val = remaining.pop(matched_key)
            if val is not None:
                safe_val = str(val).replace("\n", "").replace("\r", "")
                new_lines.append(f'{matched_key}="{safe_val}"')
        else:
            new_lines.append(line)
    for k, val in remaining.items():
        if val is not None:
            safe_val = str(val).replace("\n", "").replace("\r", "")
            new_lines.append(f'{k}="{safe_val}"')
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".env.tmp")
    tmp.write_text("\n".join(new_lines).rstrip("\n") + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def install_status(home=None, *, payload_dir=None, config_path=APP_SUPPORT_CONFIG):
    active_home = Path(home).expanduser() if home else resolve_active_home(config_path)
    pdir = payload_dir or detect_payload_dir()
    pver = payload_version(pdir)

    installed_ver = None
    release_file = active_home / "peliane-release.json"
    if release_file.is_file():
        try:
            installed_ver = str(json.loads(release_file.read_text(encoding="utf-8")).get("version") or "")
        except (OSError, ValueError):
            installed_ver = None

    has_growth = (active_home / "plugins/peliane-growth/__init__.py").is_file()
    has_learn = (active_home / "scripts/peliane_learn.py").is_file()
    needs_install = not (has_growth and has_learn)
    needs_upgrade = (not needs_install) and bool(installed_ver) and (installed_ver != pver)

    default_existing = Path.home() / ".hermes"
    default_isolated = Path.home() / ".hermes-peliane"
    existing_found = (default_existing / "config.yaml").is_file() or (default_existing / "SOUL.md").is_file()

    runtimes = detect_hermes_runtimes()
    selected_bin = str(detect_hermes_bin(config_path)) if runtimes else ""

    env_map = _parse_dotenv(active_home / ".env")
    bg_mode = "local" if env_map.get("PELIANE_BG_MODE", "").lower() in ("local", "off", "disabled") else (
        "custom" if (env_map.get("PELIANE_BG_API_BASE") or env_map.get("PELIANE_BG_MODEL")) else "auto"
    )
    dual_brain_enabled = False
    cfg_file = active_home / "config.yaml"
    if cfg_file.is_file():
        try:
            cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {}
            enabled = ((cfg.get("plugins") or {}).get("enabled") or [])
            dual_brain_enabled = OPTIONAL_ROUTER in enabled
        except (OSError, yaml.YAMLError):
            pass

    return {
        "needs_install": needs_install,
        "needs_upgrade": needs_upgrade,
        "payload_available": pdir is not None,
        "payload_version": pver,
        "installed_version": installed_ver,
        "active_home": str(active_home),
        "default_existing_home": str(default_existing),
        "default_isolated_home": str(default_isolated),
        "existing_hermes_found": existing_found,
        "runtimes": runtimes,
        "selected_bin": selected_bin,
        "dual_brain_enabled": dual_brain_enabled,
        "bg_llm": {
            "mode": bg_mode,
            "api_base": env_map.get("PELIANE_BG_API_BASE", ""),
            "model": env_map.get("PELIANE_BG_MODEL", ""),
            "has_key": bool(env_map.get("PELIANE_BG_API_KEY") or env_map.get("DEEPSEEK_API_KEY")),
        },
    }


def install_apply(req, *, payload_dir=None, config_path=APP_SUPPORT_CONFIG, persist_app_config=True):
    """Idempotently install or upgrade Péliane plugins and scripts into target Hermes home.

    Never modifies or deletes existing plugin-data/ databases or an existing SOUL.md.
    """
    pdir = Path(payload_dir) if payload_dir else detect_payload_dir()
    if not pdir or not (pdir / "plugins").is_dir():
        return {"ok": False, "error": "payload_missing"}

    mode = str(req.get("mode") or "attach").strip().lower()
    raw_home = str(req.get("target_home") or "").strip()
    if raw_home:
        target = Path(raw_home).expanduser()
    elif mode == "isolated":
        target = Path.home() / ".hermes-peliane"
    else:
        target = Path.home() / ".hermes"

    steps = []
    target.mkdir(parents=True, exist_ok=True)
    for sub in ("plugins", "scripts", "plugin-data", "backups", "assets/avatar/animations"):
        (target / sub).mkdir(parents=True, exist_ok=True)

    enable_dual_brain = bool(req.get("enable_dual_brain", False))
    plugins_to_install = list(CORE_PLUGINS) + ([OPTIONAL_ROUTER] if enable_dual_brain else [])

    # 1. Backup existing installed Péliane plugins before replacing code
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    backup_dir = target / "backups" / f"pre-install-{stamp}"
    backed_up = False
    for name in list(CORE_PLUGINS) + [OPTIONAL_ROUTER]:
        existing = target / "plugins" / name
        if existing.is_dir():
            shutil.copytree(existing, backup_dir / "plugins" / name, dirs_exist_ok=True)
            backed_up = True
    if backed_up:
        steps.append(f"已备份旧版插件至 {backup_dir.name}")

    # 2. Copy plugins (code only; plugin-data/ databases remain completely untouched)
    for name in plugins_to_install:
        src_p = pdir / "plugins" / name
        if not src_p.is_dir():
            continue
        dst_p = target / "plugins" / name
        if dst_p.exists():
            shutil.rmtree(dst_p)
        shutil.copytree(src_p, dst_p, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
    steps.append(f"已安装 {len(plugins_to_install)} 个 Hermes 插件（未改动任何现有数据库）")

    # 3. Copy runtime scripts
    src_scripts = pdir / "scripts"
    copied_scripts = 0
    for sname in RUNTIME_SCRIPTS:
        sp = src_scripts / sname
        if sp.is_file():
            shutil.copy2(sp, target / "scripts" / sname)
            copied_scripts += 1
    steps.append(f"已同步 {copied_scripts} 个运行期脚本")

    # 4. Optional PelianeCalendar.app helper
    if req.get("install_calendar", True):
        cal_src = pdir / "helpers" / "PelianeCalendar.app"
        if cal_src.is_dir():
            cal_dst = target / "helpers" / "PelianeCalendar.app"
            cal_dst.parent.mkdir(parents=True, exist_ok=True)
            if cal_dst.exists():
                shutil.rmtree(cal_dst)
            shutil.copytree(cal_src, cal_dst)
            steps.append("已安装 Apple 日历只读助手")

    # 5. Initialize SOUL.md only if absent (never overwrite user persona)
    soul_dst = target / "SOUL.md"
    soul_src = pdir / "config" / "SOUL.baseline.md"
    if req.get("init_soul", True) and not soul_dst.exists() and soul_src.is_file():
        shutil.copy2(soul_src, soul_dst)
        steps.append("已初始化默认人格模板 SOUL.md")

    # 6. Isolated mode: optionally inherit .env keys from ~/.hermes/.env if target .env absent
    env_dst = target / ".env"
    default_env = Path.home() / ".hermes/.env"
    if mode == "isolated" and req.get("inherit_env", False) and not env_dst.exists() and default_env.is_file():
        shutil.copy2(default_env, env_dst)
        os.chmod(env_dst, 0o600)
        steps.append("已从 ~/.hermes/.env 继承 API 密钥")

    # 7. Background LLM configuration (user-decided model / local-only / preserve)
    bg_mode = str(req.get("bg_mode") or "keep").strip().lower()
    env_updates = {}
    if bg_mode == "local":
        env_updates["PELIANE_BG_MODE"] = "local"
        steps.append("后台反思与阅读已设为纯本地模式（零额外 API 消耗）")
    elif bg_mode == "custom":
        env_updates["PELIANE_BG_MODE"] = "auto"
        if str(req.get("bg_api_base") or "").strip():
            env_updates["PELIANE_BG_API_BASE"] = str(req["bg_api_base"]).strip()
        if str(req.get("bg_model") or "").strip():
            env_updates["PELIANE_BG_MODEL"] = str(req["bg_model"]).strip()
        if str(req.get("bg_api_key") or "").strip():
            env_updates["PELIANE_BG_API_KEY"] = str(req["bg_api_key"]).strip()
        steps.append("已保存自定义后台模型配置（OpenAI 兼容接口）")
    if env_updates:
        _update_dotenv(env_dst, env_updates)

    # 8. Merge plugins into <target>/config.yaml (preserving user's model/provider settings)
    cfg_path = target / "config.yaml"
    cfg = {}
    if cfg_path.is_file():
        try:
            loaded = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cfg = loaded
        except (OSError, yaml.YAMLError):
            cfg = {}
    plugins_cfg = cfg.setdefault("plugins", {})
    enabled = list(plugins_cfg.get("enabled") or [])
    entries = dict(plugins_cfg.get("entries") or {})
    for name in CORE_PLUGINS:
        if name not in enabled:
            enabled.append(name)
        entries.setdefault(name, {"settings": {}})
    if enable_dual_brain:
        if OPTIONAL_ROUTER not in enabled:
            enabled.append(OPTIONAL_ROUTER)
        router_settings = dict((entries.get(OPTIONAL_ROUTER) or {}).get("settings") or {})
        if str(req.get("front_model") or "").strip():
            router_settings["front_model"] = str(req["front_model"]).strip()
        if str(req.get("expert_model") or "").strip():
            router_settings["expert_model"] = str(req["expert_model"]).strip()
        if str(req.get("expert_provider") or "").strip():
            router_settings["expert_provider"] = str(req["expert_provider"]).strip()
        entries[OPTIONAL_ROUTER] = {"settings": router_settings}
    else:
        enabled = [x for x in enabled if x != OPTIONAL_ROUTER]
    plugins_cfg["enabled"] = enabled
    plugins_cfg["entries"] = entries

    tmp_cfg = cfg_path.with_suffix(".yaml.tmp")
    tmp_cfg.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    tmp_cfg.replace(cfg_path)
    steps.append("已更新 config.yaml 插件注册（保留原有主模型配置）")

    # 9. Record installed release metadata
    ver = payload_version(pdir)
    release_meta = {
        "version": ver,
        "mode": mode,
        "installed_at": datetime.now(timezone.utc).isoformat(),
        "plugins": plugins_to_install,
    }
    (target / "peliane-release.json").write_text(
        json.dumps(release_meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    # 10. Persist selected instance path for Launchpad startup
    if persist_app_config:
        app_cfg = _read_app_config(config_path)
        app_cfg["hermes_home"] = str(target)
        app_cfg["mode"] = mode
        if str(req.get("hermes_bin") or "").strip():
            app_cfg["hermes_bin"] = str(req["hermes_bin"]).strip()
        _write_app_config(app_cfg, config_path)

    return {
        "ok": True,
        "home": str(target),
        "version": ver,
        "mode": mode,
        "backup": str(backup_dir) if backed_up else None,
        "steps": steps,
    }
