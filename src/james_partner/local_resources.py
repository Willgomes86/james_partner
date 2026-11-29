from __future__ import annotations

import argparse
import hashlib
import shutil
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Download:
    filename: str
    url: str
    sha256: str


WHISPER_RUNTIME = Download(
    "whisper-bin-x64-b4938.zip",
    "https://github.com/ggml-org/whisper.cpp/releases/download/b4938/whisper-bin-x64.zip",
    "c2a4b60edb11f7e11a9191ffb50929535527d4d91c9903dbe3e554583bbbc63d",
)
WHISPER_MODEL = Download(
    "ggml-base-q5_1.bin",
    "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base-q5_1.bin",
    "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898",
)
WHISPER_FAST_MODEL = Download(
    "ggml-tiny-q5_1.bin",
    "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny-q5_1.bin",
    "818710568da3ca15689e31a743197b520007872ff9576237bda97bd1b469c3d7",
)
LLM_MODEL = Download(
    "qwen2.5-0.5b-instruct-q4_k_m.gguf",
    "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/"
    "qwen2.5-0.5b-instruct-q4_k_m.gguf",
    "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db",
)
LLAMA_RUNTIME = Download(
    "llama-b10618-bin-win-cpu-x64.zip",
    "https://github.com/ggml-org/llama.cpp/releases/download/b10618/"
    "llama-b10618-bin-win-cpu-x64.zip",
    "ce26f4e06c737b41693e55a9fbda24d06301a1c7b55995847ed980a29e38f66a",
)


def install_local_resources(data_dir: Path) -> dict[str, Path]:
    data_dir = Path(data_dir)
    downloads = data_dir / "downloads"
    models = data_dir / "models"
    runtime = data_dir / "runtimes" / "whisper"
    llama_runtime = data_dir / "runtimes" / "llama"
    downloads.mkdir(parents=True, exist_ok=True)
    models.mkdir(parents=True, exist_ok=True)
    runtime.mkdir(parents=True, exist_ok=True)
    llama_runtime.mkdir(parents=True, exist_ok=True)

    whisper_archive = _download_verified(WHISPER_RUNTIME, downloads)
    whisper_executable = runtime / "whisper-cli.exe"
    if not whisper_executable.exists():
        _extract_whisper(whisper_archive, runtime)
    whisper_model = _download_verified(WHISPER_MODEL, models)
    whisper_fast_model = _download_verified(WHISPER_FAST_MODEL, models)
    llm_model = _download_verified(LLM_MODEL, models)
    llama_archive = _download_verified(LLAMA_RUNTIME, downloads)
    llama = llama_runtime / "llama-server.exe"
    if not llama.exists():
        _extract_llama(llama_archive, llama_runtime)
    return {
        "whisper": whisper_executable,
        "whisper_model": whisper_model,
        "whisper_fast_model": whisper_fast_model,
        "llm_model": llm_model,
        "llama": llama,
    }


def _download_verified(spec: Download, directory: Path) -> Path:
    target = directory / spec.filename
    if target.exists() and _sha256(target) == spec.sha256:
        print(f"Pronto: {spec.filename}")
        return target
    partial = target.with_suffix(target.suffix + ".part")
    resume_at = partial.stat().st_size if partial.exists() else 0
    action = "Retomando" if resume_at else "Baixando"
    print(f"{action} {spec.filename}...")
    headers = {"User-Agent": "James-Partner"}
    if resume_at:
        headers["Range"] = f"bytes={resume_at}-"
    request = urllib.request.Request(spec.url, headers=headers)
    with urllib.request.urlopen(request, timeout=180) as response:
        resumed = resume_at > 0 and getattr(response, "status", 200) == 206
        if resume_at and not resumed:
            partial.unlink(missing_ok=True)
            resume_at = 0
        remaining = int(response.headers.get("Content-Length", "0"))
        total = resume_at + remaining if resumed else remaining
        downloaded = resume_at
        mode = "ab" if resumed else "wb"
        with partial.open(mode) as output:
            next_report = 10
            if total:
                next_report = max(10, (downloaded * 100 // total // 10 + 1) * 10)
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                output.write(chunk)
                downloaded += len(chunk)
                if total:
                    percentage = downloaded * 100 // total
                    if percentage >= next_report:
                        print(f"  {min(percentage, 100)}%")
                        next_report += 10
    digest = _sha256(partial)
    if digest != spec.sha256:
        partial.unlink(missing_ok=True)
        raise RuntimeError(f"Hash inválido para {spec.filename}: {digest}")
    partial.replace(target)
    return target


def _extract_whisper(archive: Path, target: Path) -> None:
    resolved_target = target.resolve()
    with zipfile.ZipFile(archive) as package:
        for member in package.infolist():
            destination = (target / member.filename).resolve()
            if resolved_target not in destination.parents and destination != resolved_target:
                raise RuntimeError("Arquivo inválido no pacote do whisper.cpp.")
        package.extractall(target)
    candidates = list(target.rglob("whisper-cli.exe")) + list(target.rglob("main.exe"))
    if not candidates:
        raise RuntimeError("O pacote do whisper.cpp não contém whisper-cli.exe.")
    executable = target / "whisper-cli.exe"
    if candidates[0] != executable:
        shutil.copy2(candidates[0], executable)
    # Keep the runtime DLLs beside the copied executable.
    for dll in candidates[0].parent.glob("*.dll"):
        destination = target / dll.name
        if not destination.exists():
            shutil.copy2(dll, destination)


def _extract_llama(archive: Path, target: Path) -> None:
    resolved_target = target.resolve()
    with zipfile.ZipFile(archive) as package:
        for member in package.infolist():
            destination = (target / member.filename).resolve()
            if resolved_target not in destination.parents and destination != resolved_target:
                raise RuntimeError("Arquivo inválido no pacote do llama.cpp.")
        package.extractall(target)
    candidates = list(target.rglob("llama-server.exe"))
    if not candidates:
        raise RuntimeError("O pacote do llama.cpp não contém llama-server.exe.")
    executable = target / "llama-server.exe"
    if candidates[0] != executable:
        for item in candidates[0].parent.iterdir():
            if item.is_file():
                shutil.copy2(item, target / item.name)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Instala os modelos locais do James")
    parser.add_argument("data_dir", type=Path)
    args = parser.parse_args()
    resources = install_local_resources(args.data_dir)
    for name, path in resources.items():
        print(f"{name}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
