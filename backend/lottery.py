"""Lógica del sorteo del Angelito.

Modelo: grafo bipartito donde cada participante (quien regala) puede regalar a
un subconjunto de participantes (quienes reciben). Un sorteo válido es un
*emparejamiento perfecto* de ese grafo:

* nadie se regala a sí mismo,
* se respetan los grupos familiares y las exclusiones individuales,
* cada persona regala exactamente a una y recibe exactamente de una.

Pasos:
1. ``analyze`` comprueba (con un algoritmo de emparejamiento máximo) que exista
   al menos una solución y, si no, explica por qué (violación de la condición
   de Hall).
2. ``draw`` construye la asignación de forma aleatoria con ``secrets``
   (criptográficamente segura), eligiendo para cada persona un destinatario al
   azar *solo si* el resto del problema sigue teniendo solución. Así nunca se
   llega a un callejón sin salida y el resultado siempre es válido.
3. ``validate_assignment`` verifica de forma independiente todas las reglas.
"""
import secrets
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

Pair = Tuple[int, int]


class DrawError(Exception):
    """El sorteo no es posible con las restricciones actuales."""

    def __init__(self, message: str, issues: Optional[List[str]] = None):
        super().__init__(message)
        self.message = message
        self.issues = issues or []


def build_allowed(
    participants: Sequence[dict],
    exclusions: Iterable[Pair] = (),
) -> Dict[int, Set[int]]:
    """Devuelve {quien_regala: {posibles_destinatarios}} aplicando las reglas."""
    excluded = set(exclusions)
    allowed: Dict[int, Set[int]] = {}
    for giver in participants:
        gid = giver["id"]
        options = set()
        for receiver in participants:
            rid = receiver["id"]
            if rid == gid:
                continue
            same_group = giver.get("group_id") is not None and giver.get("group_id") == receiver.get("group_id")
            if same_group or (gid, rid) in excluded:
                continue
            options.add(rid)
        allowed[gid] = options
    return allowed


def _max_matching(
    givers: Sequence[int],
    allowed: Dict[int, Set[int]],
    receivers: Optional[Set[int]] = None,
) -> Dict[int, int]:
    """Emparejamiento máximo (algoritmo de Kuhn, iterativo). Devuelve {receptor: donante}."""
    match_r: Dict[int, int] = {}

    def candidates(g: int) -> List[int]:
        opts = allowed[g] if receivers is None else (allowed[g] & receivers)
        return sorted(opts)

    for start in givers:
        # DFS iterativo buscando un camino aumentante desde `start`.
        visited: Set[int] = set()
        stack = [(start, iter(candidates(start)))]
        path: List[Tuple[int, int]] = []  # (donante, receptor elegido)
        found = False
        while stack:
            giver, it = stack[-1]
            advanced = False
            for r in it:
                if r in visited:
                    continue
                visited.add(r)
                path.append((giver, r))
                if r not in match_r:
                    found = True
                else:
                    stack.append((match_r[r], iter(candidates(match_r[r]))))
                advanced = True
                break
            if found:
                break
            if not advanced:
                stack.pop()
                if path:
                    path.pop()
        if found:
            for g, r in path:
                match_r[r] = g
    return match_r


def analyze(participants: Sequence[dict], exclusions: Iterable[Pair] = ()) -> dict:
    """Comprueba si existe un sorteo válido y, si no, explica el motivo."""
    names = {p["id"]: p["name"] for p in participants}
    ids = [p["id"] for p in participants]
    allowed = build_allowed(participants, exclusions)
    issues: List[str] = []

    if len(ids) < 3:
        return {
            "feasible": False,
            "issues": ["Se necesitan al menos 3 participantes para realizar el sorteo."],
        }

    for pid in ids:
        if not allowed[pid]:
            issues.append(f"{names[pid]} no tiene ninguna persona a la que pueda regalarle.")
    chosen = set().union(*allowed.values()) if allowed else set()
    for pid in ids:
        if pid not in chosen:
            issues.append(f"Nadie puede regalarle a {names[pid]}.")

    match_r = _max_matching(ids, allowed)
    feasible = len(match_r) == len(ids)

    if not feasible and not issues:
        # Condición de Hall: buscar un conjunto de donantes con menos destinatarios posibles.
        matched_givers = set(match_r.values())
        free = next(g for g in ids if g not in matched_givers)
        reach_g: Set[int] = {free}
        reach_r: Set[int] = set()
        queue = [free]
        while queue:
            g = queue.pop()
            for r in allowed[g]:
                if r not in reach_r:
                    reach_r.add(r)
                    nxt = match_r.get(r)
                    if nxt is not None and nxt not in reach_g:
                        reach_g.add(nxt)
                        queue.append(nxt)
        giver_names = ", ".join(sorted(names[g] for g in reach_g))
        recv_names = ", ".join(sorted(names[r] for r in reach_r))
        issues.append(
            f"Estas {len(reach_g)} personas ({giver_names}) solo pueden regalarle a "
            f"{len(reach_r)} ({recv_names}). No hay suficientes destinatarios posibles."
        )
    return {"feasible": feasible, "issues": issues}


def draw(
    participants: Sequence[dict],
    exclusions: Iterable[Pair] = (),
    rng: Optional[secrets.SystemRandom] = None,
    avoid_swaps: bool = True,
) -> Dict[int, int]:
    """Genera un sorteo válido aleatorio. Devuelve {quien_regala: quien_recibe}."""
    rng = rng or secrets.SystemRandom()
    exclusions = list(exclusions)
    report = analyze(participants, exclusions)
    if not report["feasible"]:
        raise DrawError(
            "No existe ninguna combinación válida con las exclusiones actuales.",
            report["issues"],
        )

    allowed = build_allowed(participants, exclusions)
    givers = [p["id"] for p in participants]
    rng.shuffle(givers)

    assignment: Dict[int, int] = {}
    remaining_receivers: Set[int] = set(givers)

    for idx, giver in enumerate(givers):
        pending = givers[idx + 1:]
        options = list(allowed[giver] & remaining_receivers)
        rng.shuffle(options)
        if avoid_swaps:
            # Preferir destinatarios que no nos hayan elegido a nosotros (evita A↔B).
            options.sort(key=lambda r: assignment.get(r) == giver)
        chosen = None
        for candidate in options:
            rest = remaining_receivers - {candidate}
            if len(_max_matching(pending, allowed, rest)) == len(pending):
                chosen = candidate
                break
        if chosen is None:  # no debería ocurrir si analyze() fue correcto
            raise DrawError("No se pudo completar el sorteo.", ["Error interno del algoritmo."])
        assignment[giver] = chosen
        remaining_receivers.discard(chosen)

    if not validate_assignment(participants, exclusions, assignment):
        raise DrawError("El resultado del sorteo no superó la verificación final.")
    return assignment


def validate_assignment(
    participants: Sequence[dict],
    exclusions: Iterable[Pair],
    assignment: Dict[int, int],
) -> bool:
    """Verificación independiente de todas las reglas del sorteo."""
    ids = {p["id"] for p in participants}
    allowed = build_allowed(participants, exclusions)
    if set(assignment.keys()) != ids:          # todos regalan
        return False
    if set(assignment.values()) != ids:        # todos reciben
        return False
    if len(set(assignment.values())) != len(ids):  # sin destinatarios repetidos
        return False
    return all(r in allowed[g] for g, r in assignment.items())  # no a sí mismo + exclusiones
