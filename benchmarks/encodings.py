"""Count source locally. Optional tokenizer data is revision- and checksum-pinned."""

from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

import tiktoken


ENCODINGS = ("o200k_base", "cl100k_base")
BPE = {
    "mistralai/Mistral-7B-v0.1": (
        "27d67f1b5f57dc0953326b2601d68371d40ea8da",
        "11c08db21487c885d8c792180f0be237f6a261b89a46f128a6a80a3aa4bd1720"),
    "Qwen/Qwen2.5-Coder-7B": (
        "0396a76181e127dfc13e5c5ec48a8cee09938b02",
        "c0382117ea329cdf097041132f6d735924b697924d6f6fc3945713e96ce87539"),
    "deepseek-ai/deepseek-coder-1.3b-base": (
        "c919139c3a9b4070729c8b2cca4847ab29ca8d94",
        "ef48ebdc8546c2d8092349d321f1d162de804a1c8900df2b615c7dc8b02ce141"),
    "bigcode/starcoder2-3b": (
        "733247c55e3f73af49ce8e9c7949bf14af205928",
        "6190a6649d90a7fe35bfed8bff990c3e7aafc3cfa5beea185045f03f0890402b"),
}

# Use the exported JSON tokenizers as-is, including their whitespace
# normalization. These are separate controls, not code-generation models.
UNIGRAM = {
    "google/mt5-small": (
        "73fb5dbe4756edadc8fbe8c769b0a109493acf7a",
        "93c3578052e1605d8332eb961bc08d72e246071974e4cc54aa6991826b802aa5"),
    "FacebookAI/xlm-roberta-base": (
        "e73636d4f797dec63c3081bb6ed5c7b0bb3f2089",
        "a898ea75433890f6610f4e470b8ebeb0c21dce5c8dd61f892eb09eb5919d2e2c"),
}


def tokenizer_options(parser):
    parser.add_argument("--extended", action="store_true", help="add four pinned BPE tokenizers")
    parser.add_argument("--unigram", action="store_true", help="add two pinned Unigram tokenizers")


def extra_counter(repo):
    try:
        from tokenizers import Tokenizer
    except ImportError:
        raise SystemExit("For --extended or --unigram, install tokenizers==0.22.2 in the benchmark environment.")
    revision, checksum = (UNIGRAM if repo in UNIGRAM else BPE)[repo]
    path = Path(__file__).resolve().parents[1] / "build/tokenizers" / (checksum + ".json")
    if path.exists():
        data = path.read_bytes()
    else:
        filename = "onnx/tokenizer.json" if repo == "google/mt5-small" else "tokenizer.json"
        with urlopen(f"https://huggingface.co/{repo}/resolve/{revision}/{filename}", timeout=30) as f:
            data = f.read()
    if sha256(data).hexdigest() != checksum:
        raise ValueError(f"wrong tokenizer checksum for {repo}")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    tokenizer = Tokenizer.from_str(data.decode())
    return lambda text: len(tokenizer.encode(text, add_special_tokens=False).ids)


def counters(extended=False, *, unigram=False):
    result = {}
    for name in ENCODINGS:
        encode = tiktoken.get_encoding(name).encode_ordinary
        result[name] = lambda text, encode=encode: len(encode(text))
    for enabled, models in ((extended, BPE), (unigram, UNIGRAM)):
        if enabled:
            for repo in models:
                result[repo.split("/")[1]] = extra_counter(repo)
    return result
