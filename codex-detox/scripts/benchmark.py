"""Compare two local UTF-8 result samples without importing or printing their contents."""
import argparse
import json
from pathlib import Path
from unittest.mock import patch

from core import guarded, read_bytes


def measure(before, after, exact=False):
    count = lambda text: (len(text)+3)//4
    if exact:
        import tiktoken
        with patch('tiktoken.load.read_file', side_effect=ValueError('Preload o200k_base locally first')):
            encoding = tiktoken.get_encoding('o200k_base')
        count = lambda text: len(encoding.encode_ordinary(text))
    def size(path):
        path = guarded(path)
        if not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError('Select ordinary single-link samples.')
        return count(read_bytes(path, 4194304).decode('utf-8'))
    a, b = size(before), size(after)
    return dict(method='o200k_base' if exact else 'characters/4 rounded up (estimate)',
                before=a, after=b, reduction_percent=round(100*(a-b)/a, 1) if a else None)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('--exact', action='store_true', help='Use installed tiktoken with a cached vocabulary.')
    options = parser.parse_args()
    try:
        print(json.dumps(measure(options.before, options.after, options.exact)))
    except (ValueError, OSError, ImportError) as error:
        parser.error(str(error))
