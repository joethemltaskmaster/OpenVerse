
import re

from .models import ContentItem, ManualPresentation, ManualSlide


MAX_WORDS_PER_SLIDE = 45


def _split_long_sentence(sentence: str, max_words: int) -> list[str]:
    """Split an exceptionally long sentence without losing its words."""
    words = sentence.split()

    return [
        " ".join(words[index:index + max_words])
        for index in range(0, len(words), max_words)
    ]


def _build_slide_bodies(
    text: str,
    max_words: int = MAX_WORDS_PER_SLIDE,
) -> list[str]:

    paragraphs = [
        paragraph.strip()
        for paragraph in re.split(r"\n\s*\n", text.strip())
        if paragraph.strip()
    ]

    slides = []

    for paragraph in paragraphs:

        # Split paragraph into sentences.
        sentences = re.split(
            r'(?<=[.!?])\s+',
            paragraph
        )

        current_sentences = []
        current_word_count = 0

        for sentence in sentences:

            sentence = sentence.strip()

            if not sentence:
                continue

            sentence_words = sentence.split()
            sentence_count = len(sentence_words)

            # Break exceptionally long sentences.
            if sentence_count > max_words:

                if current_sentences:
                    slides.append(
                        " ".join(current_sentences)
                    )
                    current_sentences = []
                    current_word_count = 0

                slides.extend(
                    _split_long_sentence(sentence, max_words)
                )
                continue

            # Start a new slide if the next sentence exceeds the limit.
            if (
                current_word_count + sentence_count > max_words
                and current_sentences
            ):
                slides.append(
                    " ".join(current_sentences)
                )

                current_sentences = []
                current_word_count = 0

            current_sentences.append(sentence)
            current_word_count += sentence_count

        if current_sentences:
            slides.append(
                " ".join(current_sentences)
            )

    return slides


def build_presentation(
    item: ContentItem,
    max_words: int = MAX_WORDS_PER_SLIDE,
) -> ManualPresentation:

    if not item.text or not item.text.strip():
        raise ValueError(
            "Presentation content cannot be empty."
        )

    if max_words < 1:
        raise ValueError(
            "max_words must be greater than zero."
        )

    slide_bodies = _build_slide_bodies(
        item.text,
        max_words=max_words,
    )

    total = len(slide_bodies)

    slides = tuple(
        ManualSlide(
            slide_id=f"{item.id}-{index}",
            title=item.title,
            body=body,
            slide_number=index,
            total_slides=total,
        )
        for index, body in enumerate(
            slide_bodies,
            start=1,
        )
    )

    return ManualPresentation(
        id=item.id,
        title=item.title,
        content_type=item.content_type,
        slides=slides,
    )
