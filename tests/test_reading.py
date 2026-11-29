from james_partner.reading import ReadingTracker


def test_answer_hides_after_five_seconds_without_speech() -> None:
    tracker = ReadingTracker(silence_seconds=5.0)
    tracker.show("Uma API conecta sistemas por meio de contratos.", now=10.0)

    assert tracker.should_hide(now=14.9) is False
    assert tracker.should_hide(now=15.0) is True


def test_speech_keeps_answer_visible_and_updates_progress() -> None:
    tracker = ReadingTracker(silence_seconds=5.0)
    tracker.show("Uma API conecta sistemas por meio de contratos claros.", now=10.0)

    progress = tracker.observe_speech(
        "Uma API conecta sistemas por meio de contratos claros.", now=14.0
    )

    assert progress >= 0.85
    assert tracker.should_hide(now=14.5) is False
    assert tracker.should_hide(now=15.1) is True
