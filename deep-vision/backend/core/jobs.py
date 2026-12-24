"""Compute job implementations, loaded only inside a worker process."""
import hashlib
import json
import shutil
from pathlib import Path
from core import store
from core.paths import within, model_path


def dataset_snapshot(source, task_id):
    import yaml
    source = within(source, ("datasets",))
    root = source.parent if source.is_file() else source
    destination = Path("runs/datasets") / task_id
    shutil.copytree(root, destination)
    digest = hashlib.sha256()
    for path in sorted(destination.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(destination).as_posix().encode())
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
    for config in destination.glob("*.y*ml"):
        data = yaml.safe_load(config.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("数据集 YAML 格式无效")
        if data.get("names"):
            data["nc"] = len(data["names"])
        data["path"] = str(destination.resolve())
        for split in ("train", "val", "test"):
            if split not in data:
                continue
            values = data[split] if isinstance(data[split], list) else [data[split]]
            mapped = []
            for value in values:
                candidate = Path(str(value))
                if candidate.is_absolute():
                    try:
                        candidate = candidate.relative_to(root.resolve())
                    except ValueError:
                        raise ValueError("数据集配置引用了数据集目录以外的文件")
                resolved = (destination / candidate).resolve()
                if not resolved.is_relative_to(destination.resolve()):
                    raise ValueError("数据集配置包含越界路径")
                mapped.append(str(resolved))
            data[split] = mapped if isinstance(data[split], list) else mapped[0]
        config.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    version = {"dataset_path": str(root), "snapshot": str(destination), "sha256": digest.hexdigest(), "created_at": store.now()}
    store.save_resource(f"dataset-version:{task_id}", "dataset_version", version)
    return str(destination), version


def export_job(payload, task_id):
    from ultralytics import YOLO
    source = Path(model_path(payload["model_path"]))
    directory = Path("exports") / task_id
    directory.mkdir(parents=True, exist_ok=True)
    # Export beside an isolated copy: never mutate the registered model directory.
    from core.training_artifacts import model_title, model_stem
    title = model_title(source)
    # 某些Windows原生导出器无法直接写中文路径；内部用固定英文名，完成后再改业务文件名。
    target = directory / ('source' + source.suffix)
    shutil.copy2(source, target)
    config = payload["config"]
    from ultralytics.engine.exporter import export_formats
    formats = export_formats()
    fmt = config['format']
    if fmt == 'tflite' and fmt not in formats['Argument']:
        fmt = 'litert'
    if fmt not in formats['Argument']:
        raise ValueError('当前 Ultralytics 版本不支持此导出格式')
    accepted = formats['Arguments'][list(formats['Argument']).index(fmt)]
    options = {'format': fmt, 'imgsz': config.get('img_size', 640)}
    # Honor the switch explicitly: Ultralytics may otherwise enable simplification
    # by default and require extra packages even when optimize=False was requested.
    if 'simplify' in accepted:
        options['simplify'] = bool(config.get('optimize'))
    elif 'optimize' in accepted:
        options['optimize'] = bool(config.get('optimize'))
    if config.get('half_precision'):
        options['quantize' if 'quantize' in accepted else 'half'] = 16 if 'quantize' in accepted else True
    if (payload.get('training_task_id') or payload.get('device_export')) and fmt == 'onnx':
        # 上位机执行合同固定为静态 batch=1 FP32，NMS 由本机执行；opset 17 保持运行时兼容。
        options.update(batch=1, dynamic=False, half=False, nms=False, opset=17)
    result = YOLO(str(target)).export(**options)
    artifact = Path(result)
    if not artifact.exists():
        raise RuntimeError("导出产物不存在")
    if artifact.is_dir():
        artifact = Path(shutil.make_archive(str(directory/'artifact'), 'zip', artifact))
    named_artifact = directory / (model_stem(title) + artifact.suffix)
    if artifact.resolve() != named_artifact.resolve():
        artifact.replace(named_artifact)
        artifact = named_artifact
    store.save_resource(f"export:{task_id}", "export", {"source": str(source), "path": str(artifact), "config": config, "model_name": title})
    from core.training_delivery import publish_training_onnx
    release = publish_training_onnx(payload, task_id, artifact)
    return {"export_id": task_id, "format": config["format"], "exported_files": [str(artifact)],
            "download_url": f"/api/download/export/{task_id}", "release_id": release['id'] if release else None}


def frames_job(payload, task_id):
    import cv2
    source = within(payload["video_path"], ("temp", "static/videos"))
    cap = cv2.VideoCapture(str(source))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not cap.isOpened() or fps <= 0 or count <= 0:
            raise ValueError("视频无法解码或帧率无效")
        interval = max(1, int(fps / payload["frame_interval"]))
        directory = Path("static/frames") / task_id
        directory.mkdir(parents=True, exist_ok=True)
        frames = []
        for index in range(0, count, interval):
            if len(frames) >= payload["max_frames"]:
                break
            cap.set(cv2.CAP_PROP_POS_FRAMES, index)
            ok, frame = cap.read()
            if not ok:
                break
            image = directory / f"{index}.jpg"
            if not cv2.imwrite(str(image), frame):
                raise RuntimeError("无法保存视频帧")
            frames.append({"frame_index": index, "timestamp": round(index/fps, 2), "data": f"/api/static/frames/{task_id}/{index}.jpg", "width": frame.shape[1], "height": frame.shape[0]})
            store.update_task(task_id, "running", min(95, len(frames)/min(payload["max_frames"], max(1, count//interval))*100), "提取视频帧")
        return {"video_id": payload["video_id"], "total_frames": count, "extracted_frames": len(frames), "fps": fps, "frames": frames}
    finally:
        cap.release()
