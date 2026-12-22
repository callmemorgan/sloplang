"""Discharge a linked-code obligation with independently checked integer steps."""

from . import integer_kernel as kernel, integer_search, replay_terms
from .codeproof import fail


def value(term, environment):
    nodes = replay_terms.encode_value(term)
    witness = [environment[node[1]] for node in nodes if node[0] in ("Int", "Bool")]
    return kernel.value_of(nodes, witness)


def require(proof, condition, message, observed):
    # The ABI domain introduces every raw input, in order, before any
    # auxiliary variables for division, wrapping or conditional results.
    try:
        question = replay_terms.encode([*proof.domain, replay_terms.Not(condition)])
        names = [row[1] for row in question if row[0] == "Int"]
        if names != [arg.args[0] for arg in proof.raw] or any(row[0] == "Bool" for row in question):
            raise kernel.Unsupported("expected only the raw input words")
        problem = kernel.Problem(question)
        try:
            steps = integer_search.refutation(problem, kernel.Budget())
        except kernel.Unsupported as error:
            for suggestion in integer_search.assignments(problem, kernel.Budget()):
                words = [suggestion.get(i+1, 0) for i in range(len(names))]
                # Check candidate counterexamples in the original question,
                # before the conversion to Boolean clauses and inequalities.
                if kernel.matches(question, words):
                    environment = dict(zip(names, words, strict=True))
                    fail("code_mismatch", f"{proof.name} {message}", function=proof.name,
                         witness="executable", abi_inputs=words,
                         inputs={k: value(v, environment) for k, v in proof.inputs.items()},
                         outcome={k: value(v, environment) for k, v in observed.items()})
            raise error
        # Construct the checker's clauses afresh. No state from search
        # other than the steps themselves can support a successful check.
        kernel.Problem(question).refute(steps, kernel.Budget())
    except kernel.Invalid as exc:
        fail("code_unknown", f"could not decide the code proof for {proof.name}",
             function=proof.name, detail=str(exc))
