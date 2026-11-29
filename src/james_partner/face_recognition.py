from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

import numpy as np

from james_partner.face_models import model_paths
from james_partner.personal_memory import PersonIdentity, PersonalVault


@dataclass(frozen=True, slots=True)
class FaceMatch:
    person_id: str
    name: str
    role: str
    confidence: float


class FaceEngine:
    """CPU-only OpenCV YuNet + SFace engine. Frames never leave this process."""

    def __init__(self, data_dir: Path, *, camera_index: int = 0) -> None:
        self.data_dir = Path(data_dir)
        self.camera_index = camera_index
        self.detector_path, self.recognizer_path = model_paths(self.data_dir)
        self._detector = None
        self._recognizer = None
        self._model_lock = threading.RLock()

    @property
    def available(self) -> bool:
        return self.detector_path.exists() and self.recognizer_path.exists()

    def capture_embeddings(
        self,
        *,
        samples: int = 6,
        timeout_seconds: float = 9.0,
    ) -> list[list[float]]:
        if not self.available:
            raise RuntimeError("Modelos faciais ausentes. Execute setup.ps1 novamente.")
        embeddings: list[list[float]] = []
        with self._camera() as capture:
            deadline = time.monotonic() + timeout_seconds
            last_sample = 0.0
            while time.monotonic() < deadline and len(embeddings) < samples:
                ok, frame = capture.read()
                if not ok:
                    continue
                now = time.monotonic()
                if now - last_sample < 0.35:
                    continue
                embedding = self.embedding_from_frame(frame)
                if embedding is not None:
                    embeddings.append(embedding.tolist())
                    last_sample = now
        if len(embeddings) < 3:
            raise RuntimeError(
                "Não consegui capturar o rosto com qualidade. Melhore a iluminação e olhe para a câmera."
            )
        return embeddings

    def identify_from_camera(
        self,
        identities: Iterable[PersonIdentity],
        *,
        timeout_seconds: float = 3.0,
        threshold: float = 0.45,
    ) -> FaceMatch | None:
        known = [identity for identity in identities if identity.face_embeddings]
        if not known or not self.available:
            return None
        best: FaceMatch | None = None
        with self._camera() as capture:
            deadline = time.monotonic() + timeout_seconds
            while time.monotonic() < deadline:
                ok, frame = capture.read()
                if not ok:
                    continue
                embedding = self.embedding_from_frame(frame)
                if embedding is None:
                    continue
                match = self.match_embedding(embedding, known)
                if match and (best is None or match.confidence > best.confidence):
                    best = match
                if best and best.confidence >= max(0.55, threshold):
                    break
        return best if best and best.confidence >= threshold else None

    def embedding_from_frame(self, frame) -> np.ndarray | None:
        import cv2 as cv

        with self._model_lock:
            self._load_models()
            height, width = frame.shape[:2]
            self._detector.setInputSize((width, height))
            _, faces = self._detector.detect(frame)
            if faces is None or len(faces) == 0:
                return None
            face = max(faces, key=lambda row: float(row[2] * row[3]))
            aligned = self._recognizer.alignCrop(frame, face)
            feature = self._recognizer.feature(aligned).reshape(-1).astype(np.float32)
        norm = float(np.linalg.norm(feature))
        if norm <= 1e-8 or feature.size != 128:
            return None
        return feature / norm

    @staticmethod
    def match_embedding(
        embedding: np.ndarray, identities: Iterable[PersonIdentity]
    ) -> FaceMatch | None:
        best: FaceMatch | None = None
        for identity in identities:
            references = np.asarray(identity.face_embeddings, dtype=np.float32)
            if references.ndim != 2 or references.shape[1] != embedding.size:
                continue
            scores = references @ embedding
            confidence = float(np.max(scores))
            if best is None or confidence > best.confidence:
                best = FaceMatch(
                    person_id=identity.id,
                    name=identity.name,
                    role=identity.role,
                    confidence=confidence,
                )
        return best

    def _load_models(self) -> None:
        if self._detector is not None and self._recognizer is not None:
            return
        import cv2 as cv

        self._detector = cv.FaceDetectorYN.create(
            str(self.detector_path), "", (320, 320), 0.85, 0.3, 500
        )
        self._recognizer = cv.FaceRecognizerSF.create(str(self.recognizer_path), "")

    def _camera(self):
        return _Camera(self.camera_index)


class _Camera:
    def __init__(self, index: int) -> None:
        self.index = index
        self.capture = None

    def __enter__(self):
        import cv2 as cv

        capture = cv.VideoCapture(self.index, cv.CAP_DSHOW)
        if not capture.isOpened():
            capture.release()
            capture = cv.VideoCapture(self.index)
        if not capture.isOpened():
            capture.release()
            raise RuntimeError("Não consegui abrir a webcam configurada.")
        capture.set(cv.CAP_PROP_FRAME_WIDTH, 640)
        capture.set(cv.CAP_PROP_FRAME_HEIGHT, 480)
        self.capture = capture
        for _ in range(4):
            capture.read()
        return capture

    def __exit__(self, *_args) -> None:
        if self.capture is not None:
            self.capture.release()
            self.capture = None


class FaceRecognitionService:
    def __init__(
        self,
        vault: PersonalVault,
        data_dir: Path,
        *,
        camera_index: int,
        on_result: Callable[[FaceMatch | None], None],
        on_status: Callable[[str], None],
        on_error: Callable[[str], None],
    ) -> None:
        self.vault = vault
        self.engine = FaceEngine(data_dir, camera_index=camera_index)
        self.on_result = on_result
        self.on_status = on_status
        self.on_error = on_error
        self._busy = threading.Lock()
        self._last_request = 0.0
        self._closed = threading.Event()

    @property
    def available(self) -> bool:
        return self.engine.available

    def request_identification(
        self, *, on_started: Callable[[], None] | None = None
    ) -> bool:
        now = time.monotonic()
        if self._closed.is_set() or now - self._last_request < 4.0:
            return False
        if not self._busy.acquire(blocking=False):
            return False
        self._last_request = now
        if on_started:
            on_started()
        threading.Thread(
            target=self._identify_worker,
            name="james-face-identify",
            daemon=True,
        ).start()
        return True

    def enroll(self, name: str, *, role: str) -> PersonIdentity:
        if not self._busy.acquire(blocking=False):
            raise RuntimeError("A câmera está ocupada identificando uma pessoa.")
        try:
            embeddings = self.engine.capture_embeddings()
            return self.vault.add_identity(
                name, role=role, face_embeddings=embeddings
            )
        finally:
            self._busy.release()

    def reenroll(self, identity_id: str) -> PersonIdentity:
        if not self._busy.acquire(blocking=False):
            raise RuntimeError("A câmera está ocupada identificando uma pessoa.")
        try:
            embeddings = self.engine.capture_embeddings()
            return self.vault.update_identity_face(identity_id, embeddings)
        finally:
            self._busy.release()

    def close(self) -> None:
        self._closed.set()

    def _identify_worker(self) -> None:
        try:
            if not self.vault.identities:
                return
            self.on_status("Câmera local ativa: identificando a pessoa...")
            match = self.engine.identify_from_camera(self.vault.identities)
            if match:
                self.vault.mark_identity_seen(match.person_id)
            self.on_result(match)
        except Exception as exc:
            self.on_error(f"Reconhecimento facial local: {exc}")
            # Fail closed: a camera/model error must never preserve owner access.
            self.on_result(None)
        finally:
            self._busy.release()
