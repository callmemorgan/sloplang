import Lean

/-!
# An audit of the finished files

Lean checks every proof. That leaves two ways to be fooled. A proof can rest on
an axiom that says too much, and a file can tell the compiler to run other code
than the one that the proof is about.

This program loads the finished files of `Kernel` as data. Nothing in them can
change what it does or prints. `tools/check_kernel_proof.py` runs it.
-/

open Lean

def axioms := [`propext, `Classical.choice, `Quot.sound]

/-- The kinds of notes that a file may keep besides its declarations. The first
line describes the text, the next two describe declarations, then come hints for
proofs. The compiler derives the rest from the definitions.

Everything else is refused, because it could give the compiler other code or the
text of `Kernel.lean` and `Main.lean` another meaning. Among them are `extern`,
`csimp`, `export`, `init`, macros, notation and aliases. -/
def allowed := "declRangeExt docStringExt moduleDocExt modPkgExt deprecatedModuleExt extraModUses exportedAxiomsExt
  namespacesExt protectedExt structureExt projectionFnInfoExt auxRecExt recExt noConfusionExt sparseCasesOnExt
  noncomputableExt reducibilityCore Elab.Structural.eqnInfoExt Elab.WF.eqnInfoExt Meta.structuralRecArgPosExt
  Meta.simpExtension Meta.simpExtension.moduleSummary Meta.Grind.grindExt Meta.congrKindsExt defeqAttr backwardDefeqAttr
  Meta.instanceExtension Meta.instanceExtension.moduleSummary Elab.Term.elabAsElim Meta.completionBlackListExt
  Meta.Match.Extension.extension Meta.matcherLikeExt Meta.sparseCasesOnInfoExt
  Compiler.inlineAttrs Compiler.LCNF.baseExt Compiler.LCNF.monoExt Compiler.LCNF.monoTypeExt Compiler.LCNF.impureSigExt
  Compiler.LCNF.impureTypeExt Compiler.LCNF.ctorLayoutExt Compiler.LCNF.trivialStructureInfoExt
  Compiler.LCNF.impureTrivialStructureInfoExt Compiler.LCNF.specExtension Compiler.LCNF.Specialize.specCacheExt
  Compiler.LCNF.UnreachableBranches.functionSummariesExt IR.declMapExt".split Char.isWhitespace |>.toStringList

/-- Two shorthands for proofs, `bounds` and `comparisons`. Look at a new macro before you count it here. -/
def macros := [("metaExt", 4), ("Parser.parserExtension", 4), ("Elab.macroAttribute", 2)]

/-- Find the axioms behind a declaration. The first part of the state holds what has been visited. -/
partial def visit (env : Environment) (c : Name) : StateM (NameSet × Array Name) Unit := do
  if (← get).1.contains c then return
  modify fun (seen, found) => (seen.insert c, found)
  let some info := env.find? c | modify fun (seen, found) => (seen, found.push c)
  if info.isAxiom then modify fun (seen, found) => (seen, found.push c)
  info.type.getUsedConstants.forM (visit env)
  if let some value := info.value? (allowOpaque := true) then value.getUsedConstants.forM (visit env)
  if let .inductInfo type := info then type.ctors.forM (visit env)

def main : IO UInt32 := do
  initSearchPath (← findSysroot)
  let env ← importModules #[{ module := `Kernel }] {}
  let mut wrong := #[]
  let mut count := 0
  let mut state := ({}, #[])
  for goal in [`Slop.checkRefutation_sound, `Slop.checkWitness_sound] do
    unless env.contains goal do wrong := wrong.push s!"{goal} is missing"
  for (file, data) in env.header.moduleNames.zip env.header.moduleData do
    unless `Kernel |>.isPrefixOf file do continue
    count := count + data.constants.size
    for info in data.constants do
      state := ((visit env info.name).run state).2
      if let some other := Compiler.getImplementedBy? env info.name then
        -- Lean writes a faster version of the function that numbers the constructors of a type.
        unless info.name.getString! == "ctorIdx" && other == info.name ++ `_impl do
          wrong := wrong.push s!"{info.name} in {file} runs the code of {other}"
    for (kind, entries) in data.entries do
      let kind := (privateToUserName kind).replacePrefix `Lean .anonymous |>.toString
      unless entries.isEmpty || kind == "Compiler.implementedByAttr" || allowed.contains kind
          || file == `Kernel.ProblemSound && macros.contains (kind, entries.size) do
        wrong := wrong.push s!"{file} has {entries.size} notes in {kind}, which this audit does not allow"
  for c in state.2 do
    unless axioms.contains c do wrong := wrong.push s!"{c} is not one of Lean's own axioms"
  if wrong.isEmpty then
    IO.println s!"Lean has checked all {count} declarations. Their axioms are {", ".intercalate (axioms.map toString)}."
  wrong.forM fun line => IO.println line
  return if wrong.isEmpty then 0 else 1
