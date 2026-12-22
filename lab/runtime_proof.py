"""Reconstruct the arithmetic questions for a source-pinned runtime model."""


class ModelProof:
    def __init__(self, name, evidence):
        self.name = name
        self.evidence = evidence
        self.goals = []

    def prove(self, name, path, claim):
        from . import replay_terms as terms

        # Require a concrete example satisfying the premises, then rule
        # out every violation. The file can supply neither of the formulas.
        self.evidence.model(self.name, name, [path], reachable=True)
        self.evidence.model(self.name, name, [path, terms.Not(claim)], reachable=False)
        self.goals.append(name)


def model(name, logic, evidence):
    if evidence is not None:
        from . import replay_terms
        return replay_terms, ModelProof(name, evidence)
    import z3
    if __package__:
        from .prove_range import Proof
    else:
        from prove_range import Proof
    return z3, Proof(logic)
