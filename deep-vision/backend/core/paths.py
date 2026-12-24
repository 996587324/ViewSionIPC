"""Validate all user-supplied paths before touching storage."""
import os
import re
import stat
import zipfile
from pathlib import Path
from fastapi import HTTPException

BASE = Path(os.getenv("STORAGE_ROOT", ".")).resolve()


def within(value, roots, must_exist=True):
    path = Path(value)
    path = (BASE / path).resolve() if not path.is_absolute() else path.resolve()
    allowed = [(BASE / root).resolve() for root in roots]
    if not any(path.is_relative_to(root) and path != root for root in allowed):
        raise HTTPException(400, "路径超出允许的资源目录")
    if must_exist and not path.exists():
        raise HTTPException(404, "资源不存在")
    return path


def filename(value):
    if not value or value in (".", "..") or "/" in value or "\\" in value or ":" in value or "\x00" in value:
        raise HTTPException(400, "文件名不合法")
    return value


def model_path(value):
    # Registered pretrained identifiers may download from Ultralytics on first use.
    if re.fullmatch(r"(?:yolov8|yolo11)[nslmx]\.pt", value):
        return str(BASE / value) if (BASE / value).exists() else value
    # Queue payloads already contain canonical paths. Accept only known base models
    # directly under BASE so a second resolution in the worker remains valid.
    absolute = Path(value).resolve()
    if absolute.parent == BASE and re.fullmatch(r"(?:yolov8|yolo11)[nslmx]\.pt", absolute.name) and absolute.is_file():
        return str(absolute)
    candidates = [value, f"models/{value}"]
    if len(value.split("/")) == 2:
        experiment, weight = value.split("/")
        candidates.append(f"runs/train/{experiment}/weights/{weight}")
    for candidate in candidates:
        try:
            path = within(candidate, ("models", "runs/train"))
            if path.suffix not in (".pt", ".onnx", ".torchscript"):
                raise HTTPException(400, "不支持的模型格式")
            return str(path)
        except HTTPException:
            continue
    raise HTTPException(400, "模型未注册或路径不合法")


def extract_zip(archive, destination):
    maximum = int(os.getenv("MAX_EXTRACT_BYTES", str(20 * 1024**3)))
    with zipfile.ZipFile(archive) as source:
        entries = source.infolist()
        maximum_entries = int(os.getenv('MAX_EXTRACT_ENTRIES', '200000'))
        if len(entries) > maximum_entries:
            raise HTTPException(413, f'压缩包条目超过限制（{maximum_entries} 个，包含目录）')
        if sum(item.file_size for item in entries) > maximum:
            raise HTTPException(413, f'压缩包解压后超过大小限制（{maximum / 1024**3:g} GiB）')
        target = Path(destination).resolve()
        for item in entries:
            if "\\" in item.filename or ":" in item.filename:
                raise HTTPException(400, "压缩包路径不合法")
            path = (target / item.filename).resolve()
            if not path.is_relative_to(target) or stat.S_ISLNK(item.external_attr >> 16):
                raise HTTPException(400, "压缩包包含不安全路径")
        source.extractall(target)
