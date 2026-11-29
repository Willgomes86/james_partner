from __future__ import annotations

import argparse
import hashlib
import urllib.request
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class FaceModelFile:
    filename: str
    url: str
    sha256: str


FACE_MODELS = (
    FaceModelFile(
        filename="face_detection_yunet_2026may.onnx",
        url=(
            "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/"
            "models/face_detection_yunet/face_detection_yunet_2026may.onnx"
        ),
        sha256="ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0",
    ),
    FaceModelFile(
        filename="face_recognition_sface_2021dec.onnx",
        url=(
            "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/"
            "models/face_recognition_sface/face_recognition_sface_2021dec.onnx"
        ),
        sha256="0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    ),
)


def model_paths(data_dir: Path) -> tuple[Path, Path]:
    directory = Path(data_dir) / "models"
    return tuple(directory / model.filename for model in FACE_MODELS)  # type: ignore[return-value]


def download_face_models(data_dir: Path) -> tuple[Path, Path]:
    directory = Path(data_dir) / "models"
    directory.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for model in FACE_MODELS:
        target = directory / model.filename
        if target.exists() and _sha256(target) == model.sha256:
            paths.append(target)
            continue
        temporary = directory / f"{model.filename}.part"
        try:
            urllib.request.urlretrieve(model.url, temporary)
            digest = _sha256(temporary)
            if digest != model.sha256:
                raise RuntimeError(
                    f"Hash inválido para {model.filename}: {digest}"
                )
            temporary.replace(target)
        finally:
            if temporary.exists():
                temporary.unlink()
        paths.append(target)
    return paths[0], paths[1]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Baixa modelos faciais locais do James")
    parser.add_argument("data_dir", type=Path)
    arguments = parser.parse_args()
    for path in download_face_models(arguments.data_dir):
        print(f"Modelo facial pronto: {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
