import ast

MAX_LARGO_SCRIPT = 5000
MAX_RANGE = 1000


def range_limitado(*args):
    r = range(*args)
    if len(r) > MAX_RANGE:
        raise ValueError("range demasiado grande")
    return r

NATIVAS_PERMITIDAS = {
    "abs": abs, "min": min, "max": max, "round": round, "sum": sum,
    "len": len, "range": range_limitado, "enumerate": enumerate, "zip": zip,
    "sorted": sorted, "reversed": reversed, "isinstance": isinstance,
    "int": int, "float": float, "bool": bool, "str": str,
    "list": list, "dict": dict, "tuple": tuple, "set": set,
}

NOMBRES_PROHIBIDOS = {
    "__import__", "eval", "exec", "compile", "open", "getattr", "setattr",
    "delattr", "globals", "locals", "vars", "dir", "type", "object",
    "breakpoint", "input", "help", "memoryview", "super",
}

# None si el script esta bien, sino el motivo
def validar_script(codigo: str) -> str | None:
    if len(codigo) > MAX_LARGO_SCRIPT:
        return f"el script no puede tener más de {MAX_LARGO_SCRIPT} caracteres"
    try:
        arbol = ast.parse(codigo)
    except SyntaxError as e:
        return f"error de sintaxis en la línea {e.lineno}"
    except ValueError:
        return "el script tiene caracteres inválidos"

    for nodo in ast.walk(arbol):
        if isinstance(nodo, (ast.Import, ast.ImportFrom)):
            return f"no se permiten imports (linea {nodo.lineno})"
        if isinstance(nodo, ast.Attribute) and nodo.attr.startswith("_"):
            return f"no se permite acceder a '{nodo.attr}' (linea {nodo.lineno})"
        if isinstance(nodo, ast.Name) and (nodo.id in NOMBRES_PROHIBIDOS or nodo.id.startswith("__")):
            return f"no se permite usar '{nodo.id}' (linea {nodo.lineno})"
        if isinstance(nodo, ast.While):
            return f"no se permite while, el script ya se repite en cada tick (linea {nodo.lineno})"
        if isinstance(nodo, ast.BinOp) and isinstance(nodo.op, ast.Pow):
            return f"no se permite el operador ** (linea {nodo.lineno})"
        if isinstance(nodo, ast.Constant) and isinstance(nodo.value, int) and not isinstance(nodo.value, bool) and abs(nodo.value) > 100000:
            return f"número demasiado grande (linea {nodo.lineno})"
        if isinstance(nodo, (ast.Global, ast.Nonlocal)):
            return f"no se permite global/nonlocal (linea {nodo.lineno})"
    return None