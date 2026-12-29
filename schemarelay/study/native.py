"""Isolated ABI binding to the Windows x64 b13731 grammar sampler, no weight tensors."""

import ctypes as c
import hashlib
import json
import os
import sys
from pathlib import Path

LIBRARIES = {
    "llama.dll": "0997c78fe85e9a6fdc6368347f04b753f783e19a440387d19d2543d1c3f24e2c",
    "llama-common.dll": "527915275e0ec0db2d9161c32c24bebc27bf16cd54f09c8af5e98f9130f98cb6",
    "llama-server-impl.dll": "3296520b77759d4cdd5f36482cb5a10950fde9a4afb37dde1660a25d9172d0be",
}
Ptr, Int, Text = c.c_void_p, c.c_int32, c.c_char_p


class ModelParams(c.Structure):
    # include/llama.h @ 3c13a6e, lines 332–372. No other build is accepted.
    _fields_ = (
        [(k, Ptr) for k in ("devices", "overrides")]
        + [(k, Int) for k in ("layers", "split_mode", "load_mode", "lazy_mode", "main_gpu")]
        + [(k, Ptr) for k in ("split", "progress", "context", "kv")]
        + [(k, c.c_bool) for k in ("vocab_only", "check", "extra", "no_host", "no_alloc", "mtp")]
    )


class Token(c.Structure):
    _fields_ = [("id", Int), ("logit", c.c_float), ("p", c.c_float)]


class Candidates(c.Structure):
    _fields_ = [
        ("data", c.POINTER(Token)),
        ("size", c.c_size_t),
        ("selected", c.c_int64),
        ("sorted", c.c_bool),
    ]


def verify(directory):
    if os.name != "nt" or c.sizeof(ModelParams) != 80 or ModelParams.vocab_only.offset != 72:
        raise ValueError("native measurement requires Windows x64 b13731")
    for filename, sha in LIBRARIES.items():
        if hashlib.sha256((directory / filename).read_bytes()).hexdigest() != sha:
            raise ValueError("pinned native binary mismatch: " + filename)


def bind(directory):
    verify(directory)
    dll = c.CDLL(str(directory / "llama.dll"))
    signatures = {
        "backend_init": (None,),
        "backend_free": (None,),
        "model_default_params": (ModelParams,),
        "model_load_from_file": (Ptr, Text, ModelParams),
        "model_free": (None, Ptr),
        "model_get_vocab": (Ptr, Ptr),
        "vocab_eos": (Int, Ptr),
        "vocab_is_eog": (c.c_bool, Ptr, Int),
        "tokenize": (Int, Ptr, Text, Int, c.POINTER(Int), Int, c.c_bool, c.c_bool),
        "sampler_init_grammar": (Ptr, Ptr, Text, Text),
        "sampler_apply": (None, Ptr, c.POINTER(Candidates)),
        "sampler_accept": (None, Ptr, Int),
        "sampler_free": (None, Ptr),
    }
    for name, (restype, *args) in signatures.items():
        fn = getattr(dll, "llama_" + name)
        fn.restype, fn.argtypes = restype, args
    return dll


def path_mask(dll, vocab, grammar, ids, eos):
    sampler = dll.llama_sampler_init_grammar(vocab, grammar.encode(), b"root")
    if not sampler:
        return {"error": "native_parse_error"}
    measured = []
    try:
        for index, token in enumerate([*ids, eos]):
            obj = Token(token, 0.0, 0.0)
            candidates = Candidates(c.pointer(obj), 1, -1, False)
            dll.llama_sampler_apply(sampler, c.byref(candidates))
            if candidates.size != 1 or obj.id != token or obj.logit not in (0.0, -float("inf")):
                return {"error": "unexpected_logit"}
            masked = obj.logit < 0
            measured.append("-inf" if masked else 0)
            if masked or index == len(ids):
                break
            # Never advance the automaton past a rejected candidate.
            dll.llama_sampler_accept(sampler, token)
        return {"ids": ids, "eog": eos, "logits": measured}
    finally:
        dll.llama_sampler_free(sampler)


def measure(directory, weights, work):
    dll = bind(directory)
    os.chdir(weights.parent)
    dll.llama_backend_init()
    params = dll.llama_model_default_params()
    params.vocab_only = True
    params.layers = 0
    model = dll.llama_model_load_from_file(weights.name.encode(), params)
    if not model:
        raise ValueError("vocabulary load failed")
    try:
        vocab = dll.llama_model_get_vocab(model)
        eos = dll.llama_vocab_eos(vocab)
        if eos < 0 or not dll.llama_vocab_is_eog(vocab, eos):
            raise ValueError("no native end token")

        def encode(text):
            raw = text.encode()
            buf = (Int * (len(raw) + 4))()
            n = dll.llama_tokenize(vocab, raw, len(raw), buf, len(buf), False, False)
            if n <= 0:
                raise ValueError("tokenization failed")
            return list(buf[:n])

        results = {}
        for item in work:
            txt = item["text"]
            paths = {"bpe": encode(txt), "character": [i for ch in txt for i in encode(ch)]}
            results[item["key"]] = {
                k: path_mask(dll, vocab, item["grammar"], v, eos) for k, v in paths.items()
            }
        return results
    finally:
        dll.llama_model_free(model)
        dll.llama_backend_free()


if __name__ == "__main__":
    result = measure(
        Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), json.load(sys.stdin.buffer)
    )
    print(json.dumps(result))
