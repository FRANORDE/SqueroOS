#!/usr/bin/env python3
"""Validate the ZrinkOS starter store and build a deterministic store.zip.

The archive uses the v1 CasaOS / ReCasaOS store layout:

    Apps/<app-id>/docker-compose.yml
    category-list.json
    recommend-list.json
    README.md
    LICENSE
    NOTICE

Usage:
    python store/build.py                  validate, write dist/store.zip
    python store/build.py --check-images   also HEAD every image on its registry
    python store/build.py --out PATH       write somewhere else
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import yaml

STORE_DIR = Path(__file__).resolve().parent
ROOT_DIR = STORE_DIR.parent
APPS_DIR = STORE_DIR / "Apps"
DEFAULT_OUT = ROOT_DIR / "dist" / "store.zip"

TEXT_SUFFIXES = {".yml", ".yaml", ".json", ".md", ".txt"}
ZIP_EPOCH = (1980, 1, 1, 0, 0, 0)
MANIFEST_ACCEPT = ", ".join(
    [
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    ]
)
USER_AGENT = "zrinkos-store-build/0.1"


class ImageMissing(Exception):
    """The registry answered and said the image does not exist."""


class ImageUnknown(Exception):
    """The registry could not be asked (network error, rate limit)."""


def _open(url: str, method: str = "GET", headers: dict[str, str] | None = None):
    req = urllib.request.Request(
        url, method=method, headers={"User-Agent": USER_AGENT, **(headers or {})}
    )
    return urllib.request.urlopen(req, timeout=20)


def parse_image(ref: str) -> tuple[str, str, str]:
    """Split an image reference into (registry host, repository, reference)."""
    name, _, digest = ref.partition("@")
    # A tag is a ':' after the last '/', so registry ports stay intact; strip it
    # even when a digest is present (repo:tag@sha256:...).
    slash, colon = name.rfind("/"), name.rfind(":")
    tag = ""
    if colon > slash:
        name, tag = name[:colon], name[colon + 1 :]
    reference = digest or tag or "latest"

    parts = name.split("/")
    if len(parts) > 1 and ("." in parts[0] or ":" in parts[0] or parts[0] == "localhost"):
        registry, repo = parts[0], "/".join(parts[1:])
    else:
        registry, repo = "docker.io", name
    if registry in ("docker.io", "index.docker.io"):
        repo = repo if "/" in repo else "library/" + repo
        registry = "registry-1.docker.io"
    return registry, repo, reference


def _authorization(challenge: str) -> str | None:
    """Resolve a WWW-Authenticate: Bearer challenge to an Authorization value."""
    fields = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
    realm = fields.get("realm")
    if not realm:
        return None
    params = {k: fields[k] for k in ("service", "scope") if fields.get(k)}
    sep = "&" if "?" in realm else "?"
    with _open(f"{realm}{sep}{urllib.parse.urlencode(params)}") as resp:
        body = json.load(resp)
    token = body.get("token") or body.get("access_token")
    return f"Bearer {token}" if token else None


def check_image(ref: str) -> None:
    """Check that `ref` exists on its registry via a manifest HEAD request.

    Raises ImageMissing when the registry says the image does not exist and
    ImageUnknown when the registry could not be asked; callers keep the app
    on ImageUnknown (a network error must not drop an entry).
    """
    registry, repo, reference = parse_image(ref)
    url = f"https://{registry}/v2/{repo}/manifests/{reference}"
    accept = {"Accept": MANIFEST_ACCEPT}

    def head(extra: dict[str, str]) -> urllib.error.HTTPError | None:
        try:
            with _open(url, method="HEAD", headers={**accept, **extra}):
                return None
        except urllib.error.HTTPError as exc:
            return exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ImageUnknown(str(exc)) from exc

    exc = head({})
    if exc is None:
        return
    if exc.code == 401:
        try:
            auth = _authorization(exc.headers.get("WWW-Authenticate", ""))
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError) as tok_exc:
            raise ImageUnknown(f"token request failed: {tok_exc}") from tok_exc
        if auth:
            exc = head({"Authorization": auth})
            if exc is None:
                return
    if exc.code == 429:
        raise ImageUnknown("rate limited (429)")
    if exc.code in (401, 403, 404):
        raise ImageMissing(f"registry returned {exc.code} for {ref}")
    raise ImageUnknown(f"registry returned {exc.code} for {ref}")


def validate_card(path: Path, categories: set[str]) -> tuple[list[str], list[str]]:
    """Return (errors, warnings) for one Apps/<id>/docker-compose.yml."""
    errors: list[str] = []
    warnings: list[str] = []
    app_id = path.parent.name
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        return [f"cannot parse YAML: {exc}"], warnings
    if not isinstance(doc, dict):
        return ["top level must be a mapping"], warnings

    name = doc.get("name")
    if not name:
        errors.append("missing top-level 'name'")
    elif name != app_id:
        errors.append(f"top-level 'name' ({name!r}) must match folder name ({app_id!r})")

    services = doc.get("services")
    if not isinstance(services, dict) or not services:
        errors.append("missing or empty 'services'")
        services = {}
    for svc_name, svc in services.items():
        if not isinstance(svc, dict):
            errors.append(f"service {svc_name!r} must be a mapping")
            continue
        image = svc.get("image")
        if not isinstance(image, str) or not image.strip():
            errors.append(f"service {svc_name!r} has no image")

    x = doc.get("x-casaos")
    if not isinstance(x, dict):
        errors.append("missing 'x-casaos' block")
        return errors, warnings

    archs = x.get("architectures")
    if not isinstance(archs, list) or not archs:
        errors.append("x-casaos.architectures is missing or empty")
    main = x.get("main")
    if not main:
        errors.append("x-casaos.main is missing")
    elif main not in services:
        errors.append(f"x-casaos.main ({main!r}) is not a service")
    icon = x.get("icon")
    if not icon:
        errors.append("x-casaos.icon is missing")
    elif not str(icon).startswith(("http://", "https://")):
        errors.append(f"x-casaos.icon must be a hotlinked URL, got {icon!r}")
    title = x.get("title")
    if not isinstance(title, dict) or not title.get("en_US"):
        errors.append("x-casaos.title.en_US is missing")
    category = x.get("category")
    if not category:
        errors.append("x-casaos.category is missing")
    elif category not in categories:
        errors.append(f"x-casaos.category {category!r} is not in category-list.json")
    if not x.get("port_map"):
        warnings.append("x-casaos.port_map is not set")
    if not x.get("scheme"):
        warnings.append("x-casaos.scheme is not set")
    return errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--out", type=Path, default=DEFAULT_OUT, help="output zip path (default: dist/store.zip)"
    )
    parser.add_argument(
        "--check-images",
        action="store_true",
        help="HEAD every image on its registry (network; missing image fails the build)",
    )
    args = parser.parse_args()

    try:
        category_list = json.loads((STORE_DIR / "category-list.json").read_text(encoding="utf-8"))
        categories = {c["name"] for c in category_list if isinstance(c, dict) and "name" in c}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"error: cannot read category-list.json: {exc}", file=sys.stderr)
        return 1

    app_dirs = sorted(p for p in APPS_DIR.iterdir() if p.is_dir()) if APPS_DIR.is_dir() else []
    if not app_dirs:
        print(f"error: no apps found under {APPS_DIR}", file=sys.stderr)
        return 1

    errors_total = 0
    warnings_total = 0
    entries: dict[str, bytes] = {}
    images: list[tuple[str, str]] = []

    for app_dir in app_dirs:
        compose = app_dir / "docker-compose.yml"
        if not compose.is_file():
            print(f"error: {app_dir.name}: missing docker-compose.yml")
            errors_total += 1
            continue
        errors, warnings = validate_card(compose, categories)
        for w in warnings:
            print(f"warning: {app_dir.name}: {w}")
        for e in errors:
            print(f"error: {app_dir.name}: {e}")
        errors_total += len(errors)
        warnings_total += len(warnings)
        if errors:
            continue

        doc = yaml.safe_load(compose.read_text(encoding="utf-8"))
        for svc in doc["services"].values():
            if isinstance(svc, dict) and isinstance(svc.get("image"), str):
                images.append((app_dir.name, svc["image"]))

        for file in sorted(app_dir.rglob("*")):
            if not file.is_file():
                continue
            data = file.read_bytes()
            if file.suffix.lower() in TEXT_SUFFIXES:
                data = data.replace(b"\r\n", b"\n")
            entries[file.relative_to(STORE_DIR).as_posix()] = data

    recommend_path = STORE_DIR / "recommend-list.json"
    recommend: list = []
    if recommend_path.is_file():
        try:
            recommend = json.loads(recommend_path.read_text(encoding="utf-8"))
            if not isinstance(recommend, list):
                raise ValueError("must be a JSON array")
        except ValueError as exc:
            print(f"error: recommend-list.json: {exc}")
            errors_total += 1
            recommend = []
        app_ids = {d.name for d in app_dirs}
        for item in recommend:
            appid = item.get("appid") if isinstance(item, dict) else None
            if appid not in app_ids:
                print(f"error: recommend-list.json: unknown appid {appid!r}")
                errors_total += 1

    if errors_total == 0 and args.check_images:
        checked: set[str] = set()
        for app_id, image in images:
            if image in checked:
                continue
            checked.add(image)
            try:
                check_image(image)
                print(f"image ok: {image}")
            except ImageMissing as exc:
                print(f"error: {app_id}: {exc}")
                errors_total += 1
            except ImageUnknown as exc:
                print(f"warning: {app_id}: could not check {image}: {exc}")
                warnings_total += 1

    if errors_total:
        print(f"\n{errors_total} error(s), build aborted.", file=sys.stderr)
        return 1

    def canonical_json(rel: str) -> bytes:
        data = json.loads((STORE_DIR / rel).read_text(encoding="utf-8"))
        return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    entries["category-list.json"] = canonical_json("category-list.json")
    if recommend_path.is_file():
        entries["recommend-list.json"] = canonical_json("recommend-list.json")
    app_names = ", ".join(d.name for d in app_dirs)
    entries["README.md"] = (
        "# ZrinkOS app store\n\n"
        f"Generated by `store/build.py` from the ZrinkOS repository. Apps: {app_names}.\n\n"
        "App names and logos are trademarks of their respective owners; listings are unofficial.\n\n"
        "Container images are distributed by their own projects under their own licenses.\n\n"
        "Licensed under the Apache License, Version 2.0. See LICENSE and NOTICE.\n"
    ).encode("utf-8")
    for name in ("LICENSE", "NOTICE"):
        file = ROOT_DIR / name
        if not file.is_file():
            print(f"error: missing {name} at the repository root", file=sys.stderr)
            return 1
        entries[name] = file.read_bytes().replace(b"\r\n", b"\n")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for name in sorted(entries):
            info = zipfile.ZipInfo(name, date_time=ZIP_EPOCH)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3  # Unix, so external_attr is read as a file mode
            info.external_attr = 0o644 << 16
            zf.writestr(info, entries[name])
    payload = buf.getvalue()

    out: Path = args.out
    old = out.read_bytes() if out.is_file() else None
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    state = "unchanged" if old == payload else "wrote"
    print(f"\n{state} {out} ({len(payload)} bytes, sha256 {digest[:16]}...)")
    print(f"{len(app_dirs)} app(s), {warnings_total} warning(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
