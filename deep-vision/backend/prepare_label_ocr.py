"""安装阶段运行：下载官方 OCR 模型并记录校验清单，生产请求不下载。"""

import hashlib
import importlib.metadata
import json
from core.label_ocr import ROOT


def main():
    from rapidocr import RapidOCR

    ROOT.mkdir(parents=True, exist_ok=True)
    RapidOCR(
        params={
            "Global.model_root_dir": str(ROOT),
            "Global.log_level": "warning",
            "EngineConfig.onnxruntime.intra_op_num_threads": 1,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        }
    )
    models = {
        "Det": "PP-OCRv6_det_small.onnx",
        "Cls": "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
        "Rec": "PP-OCRv6_rec_small.onnx",
    }
    manifest = {
        "version": importlib.metadata.version("rapidocr"),
        "models": models,
        "files": [
            {
                "path": name,
                "sha256": hashlib.sha256((ROOT / name).read_bytes()).hexdigest(),
            }
            for name in models.values()
        ],
    }
    (ROOT / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print("Local ONNX OCR models ready")


if __name__ == "__main__":
    main()
