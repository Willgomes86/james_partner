from pathlib import Path

import numpy as np

from james_partner.face_recognition import FaceEngine
from james_partner.personal_memory import PersonIdentity


def test_face_match_selects_highest_cosine_similarity(tmp_path: Path) -> None:
    query = np.zeros(128, dtype=np.float32)
    query[0] = 1.0
    owner = PersonIdentity(
        id="owner-1",
        name="Willyan",
        role="owner",
        face_embeddings=[[1.0] + [0.0] * 127],
    )
    guest = PersonIdentity(
        id="guest-1",
        name="Clara",
        role="guest",
        face_embeddings=[[0.0, 1.0] + [0.0] * 126],
    )

    match = FaceEngine.match_embedding(query, [guest, owner])

    assert match is not None
    assert match.person_id == "owner-1"
    assert match.confidence == 1.0


def test_face_engine_reports_missing_models(tmp_path: Path) -> None:
    assert not FaceEngine(tmp_path).available
