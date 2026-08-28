#!/usr/bin/env python3
"""Le metadados de um GGUF sem carregar o modelo.

    _gguf.py <caminho.gguf>

Imprime, uma por linha:  arch=<nome>  ctx_train=<n>  mtp=<sim|nao>  params=<n>

Existe para o serve.sh decidir as flags sozinho em vez de eu manter lista:
  - mtp=sim  -> vale --spec-type draft-mtp --spec-draft-n-max 3 (1,85x medido)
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
        raise ValueError("nao e GGUF")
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
        # As tabelas de tokenizer tem 150k+ strings e dominam o tempo de parse.
        # Nenhum campo que interessa mora nelas -- pular sem materializar.
        if k.startswith("tokenizer."):
            _pular(b, t)
            continue
        out[k] = rval(t)
        if ("general.architecture" in out
                and any(x.endswith(".context_length") for x in out)
                and any(("nextn" in x or "mtp" in x.lower()) for x in out)):
            break                      # ja temos tudo; nao ler o resto
    return out


def _pular(b, t):
    """Avanca o offset sem construir o valor."""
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


def em_cache(path: str) -> dict | None:
    """Cache por caminho+mtime+tamanho: parsear GGUF le dezenas de MB do /mnt/c."""
    try:
        st = os.stat(path)
        chave = f"{path}|{int(st.st_mtime)}|{st.st_size}"
        with open(CACHE, encoding="utf-8") as fh:
            return json.load(fh).get(chave)
    except Exception:
        return None


def gravar_cache(path: str, valor: dict) -> None:
    try:
        st = os.stat(path)
        chave = f"{path}|{int(st.st_mtime)}|{st.st_size}"
        d = {}
        if os.path.exists(CACHE):
            with open(CACHE, encoding="utf-8") as fh:
                d = json.load(fh)
        d[chave] = valor
        with open(CACHE, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
    except Exception:
        pass


def main() -> int:
    c = em_cache(sys.argv[1])
    if c:
        print(f"arch={c['arch']} ctx_train={c['ctx']} mtp={c['mtp']} nome={c['nome']}")
        return 0
    try:
        md = ler(sys.argv[1])
    except Exception as e:
        print(f"arch=? ctx_train=0 mtp=nao erro={type(e).__name__}")
        return 1
    arch = md.get("general.architecture", "?")
    ctx = 0
    for k, v in md.items():
        if k.endswith(".context_length") and isinstance(v, int):
            ctx = v; break
    mtp = any(("nextn" in k or "mtp" in k.lower()) for k in md)
    nome = md.get("general.name", "?")
    gravar_cache(sys.argv[1], {"arch": arch, "ctx": ctx,
                               "mtp": "sim" if mtp else "nao", "nome": nome})
    print(f"arch={arch} ctx_train={ctx} mtp={'sim' if mtp else 'nao'} nome={nome}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
