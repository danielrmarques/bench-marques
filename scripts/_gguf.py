#!/usr/bin/env python3
"""Read GGUF metadata without loading the model.

    _gguf.py <path.gguf>

Prints, one per line:  arch=<name>  ctx_train=<n>  mtp=<yes|no>  params=<n>

Exists so the launcher can decide flags on its own instead of hand-keeping a list:
  - mtp=yes  -> worth --spec-type draft-mtp --spec-draft-n-max 3 (1.85x measured)
  - ctx_train -> teto de -c; pedir mais que isso e pedir extrapolacao
"""
import io, json, os, struct, sys

SZ = {0:1, 1:1, 2:2, 3:2, 4:4, 5:4, 6:4, 7:1, 10:8, 11:8, 12:8}
FM = {0:"<B",1:"<b",2:"<H",3:"<h",4:"<I",5:"<i",6:"<f",7:"<?",10:"<Q",11:"<q",12:"<d"}


def ler(path: str, limite: int = 96 * 1024 * 1024) -> dict:
    with open(path, "rb") as fh:
        buf = fh.read(limite)
    b = io.BytesIO(buf)
    if b.read(4) != b"GGUF":
        raise ValueError("not a GGUF")
    struct.unpack("<I", b.read(4))
    _, n_kv = struct.unpack("<QQ", b.read(16))

    def rd(f): return struct.unpack(f, b.read(struct.calcsize(f)))[0]
    def rstr(): return b.read(rd("<Q")).decode("utf-8", "replace")

    def rval(t):
        if t == 8:
            return rstr()
        if t == 9:
            et, n = rd("<I"), rd("<Q")
            if et == 8:
                for _ in range(n):
                    rstr()                      # consumir TODAS: senao o offset quebra
                return f"<{n} strings>"
            if et == 9:
                return [rval(9) for _ in range(n)]
            b.seek(SZ[et] * n, 1)
            return f"<{n} itens>"
        return rd(FM[t])

    out = {}
    for _ in range(n_kv):
        k = rstr(); t = rd("<I")
        # Tokenizer tables hold 150k+ strings and dominate parse time.
        # No field we care about lives in them -- skip without materializing.
        if k.startswith("tokenizer."):
            _pular(b, t)
            continue
        out[k] = rval(t)
        if ("general.architecture" in out
                and any(x.endswith(".context_length") for x in out)
                and any(("nextn" in x or "mtp" in x.lower()) for x in out)):
            break                      # we have everything; do not read the rest
    return out


def _pular(b, t):
    """Advance the offset without building the value."""
    def rd(f): return struct.unpack(f, b.read(struct.calcsize(f)))[0]
    if t == 8:
        b.seek(rd("<Q"), 1); return
    if t == 9:
        et, n = rd("<I"), rd("<Q")
        if et == 8:
            for _ in range(n):
                b.seek(rd("<Q"), 1)
        elif et == 9:
            for _ in range(n):
                _pular(b, 9)
        else:
            b.seek(SZ[et] * n, 1)
        return
    b.seek(SZ[t], 1)


CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".gguf-cache.json")


def read_cache(path: str) -> dict | None:
    """Cache by path+mtime+size: parsing a GGUF reads tens of MB off the disk."""
    try:
        st = os.stat(path)
        key = f"{path}|{int(st.st_mtime)}|{st.st_size}"
        with open(CACHE, encoding="utf-8") as fh:
            hit = json.load(fh).get(key)
        # an entry written by an older version lacks 'name'; recompute instead
        # of raising KeyError on it
        return hit if hit and {"arch", "ctx", "mtp", "name"} <= hit.keys() else None
    except Exception:
        return None


def write_cache(path: str, value: dict) -> None:
    try:
        st = os.stat(path)
        key = f"{path}|{int(st.st_mtime)}|{st.st_size}"
        d = {}
        if os.path.exists(CACHE):
            with open(CACHE, encoding="utf-8") as fh:
                d = json.load(fh)
        d[key] = value
        with open(CACHE, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
    except Exception:
        pass


def main() -> int:
    c = read_cache(sys.argv[1])
    if c:
        print(f"arch={c['arch']} ctx_train={c['ctx']} mtp={c['mtp']} name={c['name']}")
        return 0
    try:
        md = ler(sys.argv[1])
    except Exception as e:
        print(f"arch=? ctx_train=0 mtp=no error={type(e).__name__}")
        return 1
    arch = md.get("general.architecture", "?")
    ctx = 0
    for k, v in md.items():
        if k.endswith(".context_length") and isinstance(v, int):
            ctx = v; break
    mtp = any(("nextn" in k or "mtp" in k.lower()) for k in md)
    name = md.get("general.name", "?")
    write_cache(sys.argv[1], {"arch": arch, "ctx": ctx,
                               "mtp": "yes" if mtp else "no", "name": name})
    print(f"arch={arch} ctx_train={ctx} mtp={'yes' if mtp else 'no'} name={name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
