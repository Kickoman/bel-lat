"""Measure both naming settings against the pinned upstream Wikipedia test split."""
import argparse
from pathlib import Path
import sys

from bel_lat import convert_orthography


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path, help="Local sewstie/pravapis source checkout")
    root = parser.parse_args().checkout.resolve()
    sys.path.insert(0, str(root / "src"))
    from pravapis import Orthography, TokenKind, tokenize
    from pravapis.normalize import normalize_apostrophes
    from pravapis.recall import diff_pair, read_parallel

    def words(text):
        return [t.text.lower() for t in tokenize(normalize_apostrophes(text))
                if t.kind == TokenKind.WORD]

    pairs = read_parallel(root / "data/corpora/parallel.tsv", "test")
    print(f"{len(pairs)} pairs")
    for to in (Orthography.TARASKIEVICA, Orthography.NARKAMAUKA):
        for names in (False, True):
            hits = needed = edits = extra = 0
            for pair in pairs:
                source = pair.narkamauka if to == Orthography.TARASKIEVICA else pair.taraskievica
                out = convert_orthography(source, to=to.value, proper_names=names)
                count, changes = diff_pair(pair, to)
                expected = {c.index: c for c in changes}
                before, after = words(source), words(out.text)
                assert len(before) == len(after) == count
                for i, (x, y) in enumerate(zip(before, after)):
                    change = expected.get(i)
                    if change and not change.in_scope:
                        continue
                    edits += x != y
                    if change:
                        needed += 1
                        hits += y == change.expected.lower()
                    else:
                        extra += x != y
            print(f"{to.value} names={names} {hits}/{needed} recall={hits/needed:.2%} "
                  f"precision={hits/edits:.2%} extra={extra}")


if __name__ == "__main__":
    main()
