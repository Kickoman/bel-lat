_APOSTROPHES = ("’", "‘", "'", "ʼ")
_SEPARATORS = ("ь", *_APOSTROPHES)
_VOWELS = ("а", "е", "ё", "і", "о", "у", "ы", "э", "ю", "я")
_J_PREDECESSORS = {*_VOWELS, "ў", *_SEPARATORS}

_BASE_REPLACEMENTS = (
    ("а", ["a"]),
    ("б", ["b"]),
    ("в", ["v"]),
    ("г", ["h", "g"]),
    ("ґ", ["g"]),
    ("д", ["d"]),
    ("е", ["ie", "je", "e"]),
    ("ё", ["io", "jo", "o"]),
    ("ж", ["z", "ž", "zh"]),
    ("з", ["z", "ź"]),
    ("і", ["i"]),
    ("й", ["j"]),
    ("к", ["k"]),
    ("л", ["l", "ł", "ĺ"]),
    ("м", ["m"]),
    ("н", ["n", "ń"]),
    ("о", ["o"]),
    ("п", ["p"]),
    ("р", ["r"]),
    ("с", ["s", "ś"]),
    ("т", ["t"]),
    ("у", ["u"]),
    ("ў", ["u", "ŭ", "w"]),
    ("ф", ["f"]),
    ("х", ["ch", "h"]),
    ("ц", ["c", "ć"]),
    ("ч", ["c", "č", "ch"]),
    ("ш", ["s", "š", "sh"]),
    ("ь", "_omitted"),
    ("ы", ["y"]),
    ("э", ["e"]),
    ("ю", ["iu", "ju", "u"]),
    ("я", ["ia", "ja", "a"]),
    *((apostrophe, "_omitted") for apostrophe in _APOSTROPHES),
)

_SPECIAL_CASES = {"е", "ё", "ж", "з", "л", "н", "с", "ў", "ц", "ч", "ш", "ю", "я"}


def _is_cased(char):
    return char.lower() != char.upper()


def _is_caps_word(word):
    cased = [c for c in word if _is_cased(c)]

    if len(cased) < 2:
        return None

    return all(c.isupper() for c in cased)


def _caps_context(words):
    # A lone capital letter takes its case from the nearest word with 2+ cased letters, preferring the next one
    caps = [_is_caps_word(word) for word in words]
    next_caps = [None] * len(words)
    nearest = None

    for k in range(len(words) - 1, -1, -1):
        next_caps[k] = nearest

        if caps[k] is not None:
            nearest = caps[k]

    context = []
    nearest = None

    for k in range(len(words)):
        context.append(next_caps[k] if next_caps[k] is not None else bool(nearest))

        if caps[k] is not None:
            nearest = caps[k]

    return context


def _is_caps(word, i, context_caps):
    for j in range(i + 1, len(word)):
        if _is_cased(word[j]):
            return word[j].isupper()

    for j in range(i - 1, -1, -1):
        if _is_cased(word[j]):
            return word[j].isupper()

    return context_caps


def _apply_case(value, word, i, context_caps):
    char = word[i]

    if not value or not (char.isupper() and _is_cased(char)):
        return value

    if len(value) > 1 and _is_caps(word, i, context_caps):
        return value.upper()

    return value[0].upper() + value[1:]


def _process_special_case(char, next_char, prev_char, style, replacement):
    index = 0
    lower = char.lower()
    next_lower = next_char.lower()
    prev_lower = prev_char.lower()

    if lower == "ў":
        index = 1

        if style == "geo-2023":
            index = 2
    elif lower == "л":
        if style == "geo-2000":
            if next_lower in ("ь",):
                index = 2
            else:
                index = 0
        elif style == "lacinka":
            if next_lower in ("е", "ё", "і", "л", "ю", "я", "ь"):
                index = 0
            else:
                index = 1
    elif lower in ("е", "ё", "ю", "я"):
        if prev_lower in _J_PREDECESSORS or not prev_char.isalpha():
            index = 1
        elif prev_lower == "л" and style == "lacinka":
            index = 2
    elif lower in ("з", "н", "с", "ц"):
        if next_lower == "ь":
            index = 1
        if style == "geo-2023":
            index = 0
    elif lower in ("ж", "ч", "ш"):
        index = 1

        if style == "geo-2023":
            index = 2

    return replacement[index] if index < len(replacement) else replacement[0]


def _process_char(char, next_char, prev_char, style, replacement):
    if replacement == "_omitted":
        return ""

    if char.lower() in _SPECIAL_CASES:
        return _process_special_case(char, next_char, prev_char, style, replacement)

    replacement_value = replacement[0]

    if style == "geo-2023" and len(replacement) > 1 and replacement[1]:
        replacement_value = replacement[1]

    return replacement_value


def translate(text, style="lacinka", custom_replacements=None):
    if not isinstance(text, str):
        raise TypeError("Needs a string")

    custom_replacements = dict(custom_replacements or ())

    replacements = dict(_BASE_REPLACEMENTS)
    replacements.update(custom_replacements)

    iotated_i_predecessors = ()
    if "і" not in custom_replacements:
        if style == "lacinka":
            iotated_i_predecessors = ("ў", *_SEPARATORS)
        elif style in ("geo-2000", "geo-2023"):
            iotated_i_predecessors = _SEPARATORS

    source_words = text.split(" ")
    caps_context = _caps_context(source_words)
    words = []

    for w, word in enumerate(source_words):
        if word == "":
            words.append("")
            continue

        result_for_word = []

        for i, char in enumerate(word):
            lower = char.lower()
            replacement = replacements.get(lower)

            if not replacement:
                result_for_word.append(char)
                continue

            next_char = word[i + 1] if i + 1 < len(word) else ""
            prev_char = word[i - 1] if i > 0 else ""

            if lower == "і" and prev_char.lower() in iotated_i_predecessors:
                value = "ji"
            else:
                value = _process_char(char, next_char, prev_char, style, replacement)
            result_for_word.append(_apply_case(value, word, i, caps_context[w]))

        words.append("".join(result_for_word))

    return " ".join(words)
