"""Compare two local output samples by length or preloaded tokenizer."""

from core import Path, cli, json, raw


def measure(before, after, exact=False):
    def count(s):
        return (len(s) + 3) // 4

    if exact:
        from unittest.mock import patch

        import tiktoken

        with patch("tiktoken.load.read_file", side_effect=ValueError("Offline vocabulary required")):
            enc = tiktoken.get_encoding("o200k_base")

        def count(s):
            return len(enc.encode_ordinary(s))

    a, b = [count(raw(Path(p).absolute(), 4 << 20).decode()) for p in (before, after)]
    return dict(
        before=a,
        after=b,
        method="o200k_base" if exact else "characters/4 rounded up (estimate)",
        reduction_percent=round(100 * (a - b) / a, 1) if a else None,
    )


def main():
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("--exact", action="store_true")
    print(json.dumps(measure(**vars(p.parse_args()))))


if __name__ == "__main__":
    cli(main)
