#!/usr/bin/env python3
"""How a streamed answer is cut into sentences for speech. `python3 sentences_test.py` — no test framework needed."""
import os
import sys

os.environ.setdefault("INFER_BASE_URL", "unused")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import take_sentences  # noqa: E402


def a_short_first_sentence_folds_into_the_next_because_a_clipped_clip_sounds_odd():
    out, rest = take_sentences("Sure. I can explain how the tides work today. Then")
    assert out == ["Sure. I can explain how the tides work today."], out


def a_full_stop_before_a_lowercase_word_does_not_end_the_sentence():
    out, rest = take_sentences("Pick something, e.g. a small one for the trip. Then")
    assert out == ["Pick something, e.g. a small one for the trip."], out


def a_closing_quote_after_a_question_mark_stays_in_the_sentence():
    out, rest = take_sentences('"Really?" she asked me quietly. And')
    assert out == ['"Really?" she asked me quietly.'], out


def the_last_sentence_waits_for_the_next_word_unless_the_answer_is_final():
    out, rest = take_sentences("The tides follow the moon around the earth. ")
    assert out == [] and rest, (out, rest)
    out, rest = take_sentences("The tides follow the moon around the earth. ", final=True)
    assert out == ["The tides follow the moon around the earth."] and not rest, (out, rest)


def a_run_on_sentence_is_cut_at_a_comma_rather_than_waiting_for_its_full_stop():
    run_on = ("The harbour sits low between two headlands, " + "and the water inside it never quite settles " * 4
              + ", so boats rock all night long without any wind at all")
    out, rest = take_sentences(run_on)
    assert out and len(out[0]) <= 160 and out[0].endswith(","), out


def an_eager_first_clause_is_long_enough_to_carry_intonation():
    text = "Well, " + "this is a fairly long opening clause that goes on, and then the sentence ends. Next"
    out, rest = take_sentences(text, eager=True)
    assert out[0].endswith(",") and len(out[0]) >= 24, out


if __name__ == "__main__":
    cases = [f for n, f in sorted(globals().items()) if callable(f) and n.startswith(("a_", "an_", "the_"))]
    for f in cases:
        f()
        print("ok ", f.__name__.replace("_", " "))
    print(f"{len(cases)}/{len(cases)} as expected")
