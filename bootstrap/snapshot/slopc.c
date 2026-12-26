#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#ifndef _FILE_OFFSET_BITS
#define _FILE_OFFSET_BITS 64
#endif
#include "runtime.h"
#include "integers.h"
#include "system.h"
static Token sl_next_token(Bytes, size_t);
#define SL_BYTES(s) ((Bytes){(const uint8_t *)(s), sizeof(s)-1})
typedef struct { size_t tag; union { bool empty;
} data; } ty_CallForm;
SL_LOCAL ty_CallForm sl_FullArgs(void) { return (ty_CallForm){.tag=1}; }
SL_LOCAL ty_CallForm sl_InsertSelf(void) { return (ty_CallForm){.tag=2}; }
SL_LOCAL ty_CallForm sl_BadArity(void) { return (ty_CallForm){.tag=3}; }
typedef struct {
size_t f_line;
size_t f_column;
} ty_SourcePosition;
SL_LOCAL ty_SourcePosition sl_SourcePosition(size_t v_line, size_t v_column) { return (ty_SourcePosition){v_line, v_column}; }
typedef struct {
size_t f_a;
size_t f_b;
size_t f_c;
size_t f_d;
} ty_DigestColumn;
SL_LOCAL ty_DigestColumn sl_DigestColumn(size_t v_a, size_t v_b, size_t v_c, size_t v_d) { return (ty_DigestColumn){v_a, v_b, v_c, v_d}; }
typedef struct {
size_t f_site;
size_t f_target;
size_t f_via;
} ty_EffectWitness;
SL_LOCAL ty_EffectWitness sl_EffectWitness(size_t v_site, size_t v_target, size_t v_via) { return (ty_EffectWitness){v_site, v_target, v_via}; }
typedef struct {
size_t f_formal;
size_t f_invoked;
size_t f_fixed;
} ty_EffectInfo;
SL_LOCAL ty_EffectInfo sl_EffectInfo(size_t v_formal, size_t v_invoked, size_t v_fixed) { return (ty_EffectInfo){v_formal, v_invoked, v_fixed}; }
typedef struct {
Bytes f_start;
Bytes f_end;
Bytes f_text;
} ty_RangeChange;
SL_LOCAL ty_RangeChange sl_RangeChange(Bytes v_start, Bytes v_end, Bytes v_text) { return (ty_RangeChange){v_start, v_end, v_text}; }
SL_LOCAL bool eq_RangeChange(ty_RangeChange a, ty_RangeChange b) {
return equal(a.f_start, b.f_start) && equal(a.f_end, b.f_end) && equal(a.f_text, b.f_text);
}
typedef struct {
Bytes f_variant;
Bytes f_binding;
Bytes f_arm;
size_t f_overrides;
Bytes f_call;
} ty_CaseOptions;
SL_LOCAL ty_CaseOptions sl_CaseOptions(Bytes v_variant, Bytes v_binding, Bytes v_arm, size_t v_overrides, Bytes v_call) { return (ty_CaseOptions){v_variant, v_binding, v_arm, v_overrides, v_call}; }
typedef struct {
WordMap f_functions;
WordMap f_types;
WordMap f_imports;
WordMap f_cases;
WordMap f_tokens;
WordMap f_fields;
bool f_ambiguous;
} ty_FocusIndex;
SL_LOCAL ty_FocusIndex sl_FocusIndex(WordMap v_functions, WordMap v_types, WordMap v_imports, WordMap v_cases, WordMap v_tokens, WordMap v_fields, bool v_ambiguous) { return (ty_FocusIndex){v_functions, v_types, v_imports, v_cases, v_tokens, v_fields, v_ambiguous}; }
typedef struct {
WordMap f_calls;
WordMap f_types;
WordMap f_members;
WordMap f_fields;
WordMap f_flags;
Words f_sites;
} ty_FocusUses;
SL_LOCAL ty_FocusUses sl_FocusUses(WordMap v_calls, WordMap v_types, WordMap v_members, WordMap v_fields, WordMap v_flags, Words v_sites) { return (ty_FocusUses){v_calls, v_types, v_members, v_fields, v_flags, v_sites}; }
typedef struct {
WordMap f_changes;
WordMap f_before;
WordMap f_after;
} ty_CasePlan;
SL_LOCAL ty_CasePlan sl_CasePlan(WordMap v_changes, WordMap v_before, WordMap v_after) { return (ty_CasePlan){v_changes, v_before, v_after}; }
typedef struct {
WordMap f_names;
size_t f_signatures;
size_t f_parameters;
} ty_CaseBuiltins;
SL_LOCAL ty_CaseBuiltins sl_CaseBuiltins(WordMap v_names, size_t v_signatures, size_t v_parameters) { return (ty_CaseBuiltins){v_names, v_signatures, v_parameters}; }
typedef struct {
WordMap f_heads;
WordMap f_found;
Buffer f_sites;
} ty_CallerGraph;
SL_LOCAL ty_CallerGraph sl_CallerGraph(WordMap v_heads, WordMap v_found, Buffer v_sites) { return (ty_CallerGraph){v_heads, v_found, v_sites}; }
typedef struct {
Bytes f_before;
Bytes f_after;
} ty_TextPair;
SL_LOCAL ty_TextPair sl_TextPair(Bytes v_before, Bytes v_after) { return (ty_TextPair){v_before, v_after}; }
SL_LOCAL bool eq_TextPair(ty_TextPair a, ty_TextPair b) {
return equal(a.f_before, b.f_before) && equal(a.f_after, b.f_after);
}
typedef struct {
Bytes f_text;
size_t f_next;
} ty_PatchString;
SL_LOCAL ty_PatchString sl_PatchString(Bytes v_text, size_t v_next) { return (ty_PatchString){v_text, v_next}; }
typedef struct {
WordMap f_heads;
Words f_links;
} ty_SymbolCalls;
SL_LOCAL ty_SymbolCalls sl_SymbolCalls(WordMap v_heads, Words v_links) { return (ty_SymbolCalls){v_heads, v_links}; }
typedef struct {
ty_FocusUses f_uses;
WordMap f_bodies;
WordMap f_remote;
WordMap f_selected;
} ty_FocusView;
SL_LOCAL ty_FocusView sl_FocusView(ty_FocusUses v_uses, WordMap v_bodies, WordMap v_remote, WordMap v_selected) { return (ty_FocusView){v_uses, v_bodies, v_remote, v_selected}; }
typedef struct {
size_t f_prior;
size_t f_ordinal;
} ty_ResultSlot;
SL_LOCAL ty_ResultSlot sl_ResultSlot(size_t v_prior, size_t v_ordinal) { return (ty_ResultSlot){v_prior, v_ordinal}; }
typedef struct {
Words f_heads;
Words f_links;
Words f_targets;
} ty_CallEdges;
SL_LOCAL ty_CallEdges sl_CallEdges(Words v_heads, Words v_links, Words v_targets) { return (ty_CallEdges){v_heads, v_links, v_targets}; }
typedef struct {
size_t f_raw;
} ty_ChildOffset;
SL_LOCAL ty_ChildOffset sl_ChildOffset(size_t v_raw) { return (ty_ChildOffset){v_raw}; }
typedef struct {
size_t f_raw;
} ty_OutputOffset;
SL_LOCAL ty_OutputOffset sl_OutputOffset(size_t v_raw) { return (ty_OutputOffset){v_raw}; }
typedef struct {
size_t f_start;
Bytes f_kind;
size_t f_end;
bool f_newline;
} ty_Lookahead;
SL_LOCAL ty_Lookahead sl_Lookahead(size_t v_start, Bytes v_kind, size_t v_end, bool v_newline) { return (ty_Lookahead){v_start, v_kind, v_end, v_newline}; }
typedef struct {
Bytes f_data;
size_t f_fault;
} ty_SourceRead;
SL_LOCAL ty_SourceRead sl_SourceRead(Bytes v_data, size_t v_fault) { return (ty_SourceRead){v_data, v_fault}; }
typedef struct {
Bytes f_positive;
Bytes f_negative;
} ty_IntegerSpec;
SL_LOCAL ty_IntegerSpec sl_IntegerSpec(Bytes v_positive, Bytes v_negative) { return (ty_IntegerSpec){v_positive, v_negative}; }
typedef struct {
size_t f_raw;
} ty_NodeId;
SL_LOCAL ty_NodeId sl_NodeId(size_t v_raw) { return (ty_NodeId){v_raw}; }
SL_LOCAL bool eq_NodeId(ty_NodeId a, ty_NodeId b) {
return a.f_raw==b.f_raw;
}
typedef struct {
size_t f_raw;
} ty_ChildIndex;
SL_LOCAL ty_ChildIndex sl_ChildIndex(size_t v_raw) { return (ty_ChildIndex){v_raw}; }
typedef struct { size_t tag; union { bool empty;
} data; } ty_NodeKind;
SL_LOCAL ty_NodeKind sl_KName(void) { return (ty_NodeKind){.tag=1}; }
SL_LOCAL ty_NodeKind sl_KNumberToken(void) { return (ty_NodeKind){.tag=2}; }
SL_LOCAL ty_NodeKind sl_KRealToken(void) { return (ty_NodeKind){.tag=3}; }
SL_LOCAL ty_NodeKind sl_KStringToken(void) { return (ty_NodeKind){.tag=4}; }
SL_LOCAL ty_NodeKind sl_KCmp(void) { return (ty_NodeKind){.tag=5}; }
SL_LOCAL ty_NodeKind sl_KOp(void) { return (ty_NodeKind){.tag=6}; }
SL_LOCAL ty_NodeKind sl_KStart(void) { return (ty_NodeKind){.tag=7}; }
SL_LOCAL ty_NodeKind sl_KPublic(void) { return (ty_NodeKind){.tag=8}; }
SL_LOCAL ty_NodeKind sl_KPath(void) { return (ty_NodeKind){.tag=9}; }
SL_LOCAL ty_NodeKind sl_KUse(void) { return (ty_NodeKind){.tag=10}; }
SL_LOCAL ty_NodeKind sl_KFunction(void) { return (ty_NodeKind){.tag=11}; }
SL_LOCAL ty_NodeKind sl_KParams(void) { return (ty_NodeKind){.tag=12}; }
SL_LOCAL ty_NodeKind sl_KValues(void) { return (ty_NodeKind){.tag=13}; }
SL_LOCAL ty_NodeKind sl_KBorrowed(void) { return (ty_NodeKind){.tag=14}; }
SL_LOCAL ty_NodeKind sl_KShared(void) { return (ty_NodeKind){.tag=15}; }
SL_LOCAL ty_NodeKind sl_KExclusive(void) { return (ty_NodeKind){.tag=16}; }
SL_LOCAL ty_NodeKind sl_KExclusiveSlice(void) { return (ty_NodeKind){.tag=17}; }
SL_LOCAL ty_NodeKind sl_KRecord(void) { return (ty_NodeKind){.tag=18}; }
SL_LOCAL ty_NodeKind sl_KFieldDecl(void) { return (ty_NodeKind){.tag=19}; }
SL_LOCAL ty_NodeKind sl_KTags(void) { return (ty_NodeKind){.tag=20}; }
SL_LOCAL ty_NodeKind sl_KVariant(void) { return (ty_NodeKind){.tag=21}; }
SL_LOCAL ty_NodeKind sl_KCallback(void) { return (ty_NodeKind){.tag=22}; }
SL_LOCAL ty_NodeKind sl_KCallbackArgs(void) { return (ty_NodeKind){.tag=23}; }
SL_LOCAL ty_NodeKind sl_KEffects(void) { return (ty_NodeKind){.tag=24}; }
SL_LOCAL ty_NodeKind sl_KGenerics(void) { return (ty_NodeKind){.tag=25}; }
SL_LOCAL ty_NodeKind sl_KGeneric(void) { return (ty_NodeKind){.tag=26}; }
SL_LOCAL ty_NodeKind sl_KTypeApply(void) { return (ty_NodeKind){.tag=27}; }
SL_LOCAL ty_NodeKind sl_KWhere(void) { return (ty_NodeKind){.tag=28}; }
SL_LOCAL ty_NodeKind sl_KRequires(void) { return (ty_NodeKind){.tag=29}; }
SL_LOCAL ty_NodeKind sl_KEnsures(void) { return (ty_NodeKind){.tag=30}; }
SL_LOCAL ty_NodeKind sl_KDecreases(void) { return (ty_NodeKind){.tag=31}; }
SL_LOCAL ty_NodeKind sl_KInvariant(void) { return (ty_NodeKind){.tag=32}; }
SL_LOCAL ty_NodeKind sl_KBlock(void) { return (ty_NodeKind){.tag=33}; }
SL_LOCAL ty_NodeKind sl_KBind(void) { return (ty_NodeKind){.tag=34}; }
SL_LOCAL ty_NodeKind sl_KMutable(void) { return (ty_NodeKind){.tag=35}; }
SL_LOCAL ty_NodeKind sl_KTypedBind(void) { return (ty_NodeKind){.tag=36}; }
SL_LOCAL ty_NodeKind sl_KTypedMutable(void) { return (ty_NodeKind){.tag=37}; }
SL_LOCAL ty_NodeKind sl_KAssign(void) { return (ty_NodeKind){.tag=38}; }
SL_LOCAL ty_NodeKind sl_KStore(void) { return (ty_NodeKind){.tag=39}; }
SL_LOCAL ty_NodeKind sl_KReturn(void) { return (ty_NodeKind){.tag=40}; }
SL_LOCAL ty_NodeKind sl_KBreak(void) { return (ty_NodeKind){.tag=41}; }
SL_LOCAL ty_NodeKind sl_KContinue(void) { return (ty_NodeKind){.tag=42}; }
SL_LOCAL ty_NodeKind sl_KScratch(void) { return (ty_NodeKind){.tag=43}; }
SL_LOCAL ty_NodeKind sl_KRangeLoop(void) { return (ty_NodeKind){.tag=44}; }
SL_LOCAL ty_NodeKind sl_KLoop(void) { return (ty_NodeKind){.tag=45}; }
SL_LOCAL ty_NodeKind sl_KBranch(void) { return (ty_NodeKind){.tag=46}; }
SL_LOCAL ty_NodeKind sl_KMatch(void) { return (ty_NodeKind){.tag=47}; }
SL_LOCAL ty_NodeKind sl_KArm(void) { return (ty_NodeKind){.tag=48}; }
SL_LOCAL ty_NodeKind sl_KLambda(void) { return (ty_NodeKind){.tag=49}; }
SL_LOCAL ty_NodeKind sl_KUnit(void) { return (ty_NodeKind){.tag=50}; }
SL_LOCAL ty_NodeKind sl_KNumber(void) { return (ty_NodeKind){.tag=51}; }
SL_LOCAL ty_NodeKind sl_KReal(void) { return (ty_NodeKind){.tag=52}; }
SL_LOCAL ty_NodeKind sl_KString(void) { return (ty_NodeKind){.tag=53}; }
SL_LOCAL ty_NodeKind sl_KYes(void) { return (ty_NodeKind){.tag=54}; }
SL_LOCAL ty_NodeKind sl_KNo(void) { return (ty_NodeKind){.tag=55}; }
SL_LOCAL ty_NodeKind sl_KVariable(void) { return (ty_NodeKind){.tag=56}; }
SL_LOCAL ty_NodeKind sl_KBorrowMut(void) { return (ty_NodeKind){.tag=57}; }
SL_LOCAL ty_NodeKind sl_KIndex(void) { return (ty_NodeKind){.tag=58}; }
SL_LOCAL ty_NodeKind sl_KSlice(void) { return (ty_NodeKind){.tag=59}; }
SL_LOCAL ty_NodeKind sl_KField(void) { return (ty_NodeKind){.tag=60}; }
SL_LOCAL ty_NodeKind sl_KLength(void) { return (ty_NodeKind){.tag=61}; }
SL_LOCAL ty_NodeKind sl_KProject(void) { return (ty_NodeKind){.tag=62}; }
SL_LOCAL ty_NodeKind sl_KSlotIndex(void) { return (ty_NodeKind){.tag=63}; }
SL_LOCAL ty_NodeKind sl_KCall(void) { return (ty_NodeKind){.tag=64}; }
SL_LOCAL ty_NodeKind sl_KMethod(void) { return (ty_NodeKind){.tag=65}; }
SL_LOCAL ty_NodeKind sl_KTry(void) { return (ty_NodeKind){.tag=66}; }
SL_LOCAL ty_NodeKind sl_KNegate(void) { return (ty_NodeKind){.tag=67}; }
SL_LOCAL ty_NodeKind sl_KMinus(void) { return (ty_NodeKind){.tag=68}; }
SL_LOCAL ty_NodeKind sl_KAdd(void) { return (ty_NodeKind){.tag=69}; }
SL_LOCAL ty_NodeKind sl_KSub(void) { return (ty_NodeKind){.tag=70}; }
SL_LOCAL ty_NodeKind sl_KBoth(void) { return (ty_NodeKind){.tag=71}; }
SL_LOCAL ty_NodeKind sl_KEither(void) { return (ty_NodeKind){.tag=72}; }
SL_LOCAL ty_NodeKind sl_KBinary(void) { return (ty_NodeKind){.tag=73}; }
SL_LOCAL ty_NodeKind sl_KCompare(void) { return (ty_NodeKind){.tag=74}; }
SL_LOCAL ty_NodeKind sl_KInvalid(void) { return (ty_NodeKind){.tag=75}; }
SL_LOCAL ty_NodeKind sl_KAlternatives(void) { return (ty_NodeKind){.tag=76}; }
SL_LOCAL ty_NodeKind sl_KProve(void) { return (ty_NodeKind){.tag=77}; }
SL_LOCAL ty_NodeKind sl_KGhost(void) { return (ty_NodeKind){.tag=78}; }
SL_LOCAL ty_NodeKind sl_KComplement(void) { return (ty_NodeKind){.tag=79}; }
SL_LOCAL bool eq_NodeKind(ty_NodeKind a, ty_NodeKind b) {
if (a.tag != b.tag) return false;
switch (a.tag) {
default: return true;
}}
typedef struct {
ty_NodeId f_binding;
ty_NodeId f_last;
bool f_again;
} ty_ViewOrigin;
SL_LOCAL ty_ViewOrigin sl_ViewOrigin(ty_NodeId v_binding, ty_NodeId v_last, bool v_again) { return (ty_ViewOrigin){v_binding, v_last, v_again}; }
typedef struct { size_t tag; union { bool empty;
ty_ViewOrigin p_DuringView;
} data; } ty_AccessGuard;
SL_LOCAL ty_AccessGuard sl_AfterMove(void) { return (ty_AccessGuard){.tag=1}; }
SL_LOCAL ty_AccessGuard sl_DuringCall(void) { return (ty_AccessGuard){.tag=2}; }
SL_LOCAL ty_AccessGuard sl_DuringView(ty_ViewOrigin x) { return (ty_AccessGuard){.tag=3,.data.p_DuringView=x}; }
typedef struct {
size_t f_raw;
} ty_FileId;
SL_LOCAL ty_FileId sl_FileId(size_t v_raw) { return (ty_FileId){v_raw}; }
typedef struct {
size_t f_raw;
} ty_ByteOffset;
SL_LOCAL ty_ByteOffset sl_ByteOffset(size_t v_raw) { return (ty_ByteOffset){v_raw}; }
typedef struct {
ty_FileId f_file;
ty_ByteOffset f_start;
ty_ByteOffset f_end;
} ty_Span;
SL_LOCAL ty_Span sl_Span(ty_FileId v_file, ty_ByteOffset v_start, ty_ByteOffset v_end) { return (ty_Span){v_file, v_start, v_end}; }
typedef struct {
size_t f_first;
size_t f_rank;
} ty_ArmOrder;
SL_LOCAL ty_ArmOrder sl_ArmOrder(size_t v_first, size_t v_rank) { return (ty_ArmOrder){v_first, v_rank}; }
typedef struct { size_t tag; union { bool empty;
Bytes p_TNamed;
Bytes p_TInstance;
Bytes p_TResult;
Bytes p_TVector;
Bytes p_TVectorView;
Bytes p_TVectorLoan;
Bytes p_TRecordLoan;
Bytes p_TSliceLoan;
} data; } ty_Type;
SL_LOCAL ty_Type sl_TUnknown(void) { return (ty_Type){.tag=1}; }
SL_LOCAL ty_Type sl_TUnit(void) { return (ty_Type){.tag=2}; }
SL_LOCAL ty_Type sl_TBool(void) { return (ty_Type){.tag=3}; }
SL_LOCAL ty_Type sl_TBytes(void) { return (ty_Type){.tag=4}; }
SL_LOCAL ty_Type sl_TUsize(void) { return (ty_Type){.tag=5}; }
SL_LOCAL ty_Type sl_TIsize(void) { return (ty_Type){.tag=6}; }
SL_LOCAL ty_Type sl_TU8(void) { return (ty_Type){.tag=7}; }
SL_LOCAL ty_Type sl_TU16(void) { return (ty_Type){.tag=8}; }
SL_LOCAL ty_Type sl_TU32(void) { return (ty_Type){.tag=9}; }
SL_LOCAL ty_Type sl_TU64(void) { return (ty_Type){.tag=10}; }
SL_LOCAL ty_Type sl_TI8(void) { return (ty_Type){.tag=11}; }
SL_LOCAL ty_Type sl_TI16(void) { return (ty_Type){.tag=12}; }
SL_LOCAL ty_Type sl_TI32(void) { return (ty_Type){.tag=13}; }
SL_LOCAL ty_Type sl_TI64(void) { return (ty_Type){.tag=14}; }
SL_LOCAL ty_Type sl_TF64(void) { return (ty_Type){.tag=15}; }
SL_LOCAL ty_Type sl_TByteVec(void) { return (ty_Type){.tag=16}; }
SL_LOCAL ty_Type sl_TByteView(void) { return (ty_Type){.tag=17}; }
SL_LOCAL ty_Type sl_TByteSlot(void) { return (ty_Type){.tag=18}; }
SL_LOCAL ty_Type sl_TByteLoan(void) { return (ty_Type){.tag=19}; }
SL_LOCAL ty_Type sl_TParserIn(void) { return (ty_Type){.tag=20}; }
SL_LOCAL ty_Type sl_TParserMut(void) { return (ty_Type){.tag=21}; }
SL_LOCAL ty_Type sl_TCompilerIn(void) { return (ty_Type){.tag=22}; }
SL_LOCAL ty_Type sl_TCompilerMut(void) { return (ty_Type){.tag=23}; }
SL_LOCAL ty_Type sl_TToken(void) { return (ty_Type){.tag=24}; }
SL_LOCAL ty_Type sl_TMark(void) { return (ty_Type){.tag=25}; }
SL_LOCAL ty_Type sl_TBuffer(void) { return (ty_Type){.tag=26}; }
SL_LOCAL ty_Type sl_TWords(void) { return (ty_Type){.tag=27}; }
SL_LOCAL ty_Type sl_TWordMap(void) { return (ty_Type){.tag=28}; }
SL_LOCAL ty_Type sl_TStrings(void) { return (ty_Type){.tag=29}; }
SL_LOCAL ty_Type sl_TInput(void) { return (ty_Type){.tag=30}; }
SL_LOCAL ty_Type sl_TPathTree(void) { return (ty_Type){.tag=31}; }
SL_LOCAL ty_Type sl_TPattern(void) { return (ty_Type){.tag=32}; }
SL_LOCAL ty_Type sl_TFileMapping(void) { return (ty_Type){.tag=33}; }
SL_LOCAL ty_Type sl_TNamed(Bytes x) { return (ty_Type){.tag=34,.data.p_TNamed=x}; }
SL_LOCAL ty_Type sl_TInstance(Bytes x) { return (ty_Type){.tag=35,.data.p_TInstance=x}; }
SL_LOCAL ty_Type sl_TResult(Bytes x) { return (ty_Type){.tag=36,.data.p_TResult=x}; }
SL_LOCAL ty_Type sl_TVector(Bytes x) { return (ty_Type){.tag=37,.data.p_TVector=x}; }
SL_LOCAL ty_Type sl_TVectorView(Bytes x) { return (ty_Type){.tag=38,.data.p_TVectorView=x}; }
SL_LOCAL ty_Type sl_TVectorLoan(Bytes x) { return (ty_Type){.tag=39,.data.p_TVectorLoan=x}; }
SL_LOCAL ty_Type sl_TRecordLoan(Bytes x) { return (ty_Type){.tag=40,.data.p_TRecordLoan=x}; }
SL_LOCAL ty_Type sl_TFileSink(void) { return (ty_Type){.tag=41}; }
SL_LOCAL ty_Type sl_TWordHeap(void) { return (ty_Type){.tag=42}; }
SL_LOCAL ty_Type sl_TSliceLoan(Bytes x) { return (ty_Type){.tag=43,.data.p_TSliceLoan=x}; }
SL_LOCAL bool eq_Type(ty_Type a, ty_Type b) {
if (a.tag != b.tag) return false;
switch (a.tag) {
case 34: return equal(a.data.p_TNamed, b.data.p_TNamed);
case 35: return equal(a.data.p_TInstance, b.data.p_TInstance);
case 36: return equal(a.data.p_TResult, b.data.p_TResult);
case 37: return equal(a.data.p_TVector, b.data.p_TVector);
case 38: return equal(a.data.p_TVectorView, b.data.p_TVectorView);
case 39: return equal(a.data.p_TVectorLoan, b.data.p_TVectorLoan);
case 40: return equal(a.data.p_TRecordLoan, b.data.p_TRecordLoan);
case 43: return equal(a.data.p_TSliceLoan, b.data.p_TSliceLoan);
default: return true;
}}
typedef struct {
Bytes f_key;
Bytes f_native;
} ty_TypeInfo;
SL_LOCAL ty_TypeInfo sl_TypeInfo(Bytes v_key, Bytes v_native) { return (ty_TypeInfo){v_key, v_native}; }
typedef struct { size_t tag; union { bool empty;
ty_Type p_HasType;
size_t p_NumberFact;
} data; } ty_NodeFact;
SL_LOCAL ty_NodeFact sl_NoFact(void) { return (ty_NodeFact){.tag=1}; }
SL_LOCAL ty_NodeFact sl_HasType(ty_Type x) { return (ty_NodeFact){.tag=2,.data.p_HasType=x}; }
SL_LOCAL ty_NodeFact sl_NumberFact(size_t x) { return (ty_NodeFact){.tag=3,.data.p_NumberFact=x}; }
SL_LOCAL ty_NodeFact sl_ResultCall(void) { return (ty_NodeFact){.tag=4}; }
SL_LOCAL ty_NodeFact sl_GenericCase(void) { return (ty_NodeFact){.tag=5}; }
SL_LOCAL ty_NodeFact sl_VectorCall(void) { return (ty_NodeFact){.tag=6}; }
SL_LOCAL ty_NodeFact sl_EmptyConstructor(void) { return (ty_NodeFact){.tag=7}; }
SL_LOCAL ty_NodeFact sl_OwningRecord(void) { return (ty_NodeFact){.tag=8}; }
typedef struct { size_t tag; union { bool empty;
Bytes p_Some;
} data; } ty_0G0;
typedef struct { size_t tag; union { bool empty;
ty_NodeId p_Some;
} data; } ty_0G1;
typedef struct {
ty_NodeId f_node;
ty_NodeId f_callee;
size_t f_given;
} ty_CallSite;
SL_LOCAL ty_CallSite sl_CallSite(ty_NodeId v_node, ty_NodeId v_callee, size_t v_given) { return (ty_CallSite){v_node, v_callee, v_given}; }
typedef struct {
ty_NodeId f_source;
ty_NodeId f_decl;
size_t f_index;
ty_Type f_actual;
} ty_CopyCheck;
SL_LOCAL ty_CopyCheck sl_CopyCheck(ty_NodeId v_source, ty_NodeId v_decl, size_t v_index, ty_Type v_actual) { return (ty_CopyCheck){v_source, v_decl, v_index, v_actual}; }
typedef struct { size_t tag; union { bool empty;
Bytes p_NewBody;
ty_TextPair p_LiteralEdit;
ty_RangeChange p_ByteEdit;
} data; } ty_FocusEdit;
SL_LOCAL ty_FocusEdit sl_NoEdit(void) { return (ty_FocusEdit){.tag=1}; }
SL_LOCAL ty_FocusEdit sl_NewBody(Bytes x) { return (ty_FocusEdit){.tag=2,.data.p_NewBody=x}; }
SL_LOCAL ty_FocusEdit sl_LiteralEdit(ty_TextPair x) { return (ty_FocusEdit){.tag=3,.data.p_LiteralEdit=x}; }
SL_LOCAL ty_FocusEdit sl_PatchInput(void) { return (ty_FocusEdit){.tag=4}; }
SL_LOCAL ty_FocusEdit sl_ByteEdit(ty_RangeChange x) { return (ty_FocusEdit){.tag=5,.data.p_ByteEdit=x}; }
SL_LOCAL bool eq_FocusEdit(ty_FocusEdit a, ty_FocusEdit b) {
if (a.tag != b.tag) return false;
switch (a.tag) {
case 2: return equal(a.data.p_NewBody, b.data.p_NewBody);
case 3: return eq_TextPair(a.data.p_LiteralEdit, b.data.p_LiteralEdit);
case 5: return eq_RangeChange(a.data.p_ByteEdit, b.data.p_ByteEdit);
default: return true;
}}
typedef struct {
Bytes f_name;
Bytes f_project;
bool f_callers;
bool f_group;
bool f_compact;
bool f_checked;
bool f_matches;
bool f_across;
bool f_transitive;
Bytes f_point;
ty_FocusEdit f_edit;
Bytes f_against;
bool f_emit;
Bytes f_add_import;
bool f_preview;
bool f_proof;
bool f_proof_unit;
ty_CaseOptions f_cases;
} ty_FocusOptions;
SL_LOCAL ty_FocusOptions sl_FocusOptions(Bytes v_name, Bytes v_project, bool v_callers, bool v_group, bool v_compact, bool v_checked, bool v_matches, bool v_across, bool v_transitive, Bytes v_point, ty_FocusEdit v_edit, Bytes v_against, bool v_emit, Bytes v_add_import, bool v_preview, bool v_proof, bool v_proof_unit, ty_CaseOptions v_cases) { return (ty_FocusOptions){v_name, v_project, v_callers, v_group, v_compact, v_checked, v_matches, v_across, v_transitive, v_point, v_edit, v_against, v_emit, v_add_import, v_preview, v_proof, v_proof_unit, v_cases}; }
typedef struct {
ty_NodeId f_fn_id;
WordMap f_bound;
Words f_bindings;
WordMap f_callbacks;
WordMap f_contexts;
} ty_FocusScope;
SL_LOCAL ty_FocusScope sl_FocusScope(ty_NodeId v_fn_id, WordMap v_bound, Words v_bindings, WordMap v_callbacks, WordMap v_contexts) { return (ty_FocusScope){v_fn_id, v_bound, v_bindings, v_callbacks, v_contexts}; }
typedef struct {
ty_Span f_span;
Bytes f_text;
Bytes f_added;
size_t f_site;
} ty_CaseEdit;
SL_LOCAL ty_CaseEdit sl_CaseEdit(ty_Span v_span, Bytes v_text, Bytes v_added, size_t v_site) { return (ty_CaseEdit){v_span, v_text, v_added, v_site}; }
typedef struct {
Bytes f_path;
ty_ByteOffset f_start;
ty_ByteOffset f_end;
} ty_SourcePart;
SL_LOCAL ty_SourcePart sl_SourcePart(Bytes v_path, ty_ByteOffset v_start, ty_ByteOffset v_end) { return (ty_SourcePart){v_path, v_start, v_end}; }
typedef struct {
ty_NodeId f_caller;
ty_NodeId f_site;
} ty_SourceCall;
SL_LOCAL ty_SourceCall sl_SourceCall(ty_NodeId v_caller, ty_NodeId v_site) { return (ty_SourceCall){v_caller, v_site}; }
typedef struct {
ty_SourceCall f_call;
size_t f_next;
} ty_FocusEdge;
SL_LOCAL ty_FocusEdge sl_FocusEdge(ty_SourceCall v_call, size_t v_next) { return (ty_FocusEdge){v_call, v_next}; }
typedef struct {
ty_NodeId f_site;
Bytes f_label;
} ty_MissingArm;
SL_LOCAL ty_MissingArm sl_MissingArm(ty_NodeId v_site, Bytes v_label) { return (ty_MissingArm){v_site, v_label}; }
typedef struct {
ty_NodeId f_function;
ty_NodeId f_site;
} ty_CheckedMatch;
SL_LOCAL ty_CheckedMatch sl_CheckedMatch(ty_NodeId v_function, ty_NodeId v_site) { return (ty_CheckedMatch){v_function, v_site}; }
typedef struct {
bool f_compiler;
bool f_core;
bool f_wasm;
bool f_index;
bool f_spans;
bool f_symbols;
bool f_tree;
bool f_json;
bool f_session;
bool f_overlay;
Bytes f_file;
Bytes f_root;
Bytes f_std_root;
bool f_has_file;
bool f_has_root;
Bytes f_cache_dir;
bool f_cache_stats;
bool f_erase;
bool f_module_map;
bool f_proof_tree;
ty_FocusOptions f_query;
} ty_Settings;
SL_LOCAL ty_Settings sl_Settings(bool v_compiler, bool v_core, bool v_wasm, bool v_index, bool v_spans, bool v_symbols, bool v_tree, bool v_json, bool v_session, bool v_overlay, Bytes v_file, Bytes v_root, Bytes v_std_root, bool v_has_file, bool v_has_root, Bytes v_cache_dir, bool v_cache_stats, bool v_erase, bool v_module_map, bool v_proof_tree, ty_FocusOptions v_query) { return (ty_Settings){v_compiler, v_core, v_wasm, v_index, v_spans, v_symbols, v_tree, v_json, v_session, v_overlay, v_file, v_root, v_std_root, v_has_file, v_has_root, v_cache_dir, v_cache_stats, v_erase, v_module_map, v_proof_tree, v_query}; }
typedef struct { size_t tag; union { bool empty;
ty_FileId p_ImportedFile;
ty_NodeId p_InstanceParent;
ty_NodeId p_LambdaPart;
size_t p_InlineArgs;
} data; } ty_NodeLink;
SL_LOCAL ty_NodeLink sl_NoLink(void) { return (ty_NodeLink){.tag=1}; }
SL_LOCAL ty_NodeLink sl_ImportedFile(ty_FileId x) { return (ty_NodeLink){.tag=2,.data.p_ImportedFile=x}; }
SL_LOCAL ty_NodeLink sl_InstanceParent(ty_NodeId x) { return (ty_NodeLink){.tag=3,.data.p_InstanceParent=x}; }
SL_LOCAL ty_NodeLink sl_LambdaPart(ty_NodeId x) { return (ty_NodeLink){.tag=4,.data.p_LambdaPart=x}; }
SL_LOCAL ty_NodeLink sl_InlineArgs(size_t x) { return (ty_NodeLink){.tag=5,.data.p_InlineArgs=x}; }
typedef struct {
ty_NodeKind f_kind;
ty_Span f_span;
ty_ChildOffset f_first;
size_t f_count;
size_t f_height;
ty_ByteOffset f_outer;
bool f_sealed;
bool f_hidden;
bool f_restricted;
ty_NodeFact f_fact;
size_t f_receiver;
ty_NodeLink f_link;
Bytes f_qualified;
size_t f_usage;
ty_NodeId f_enclosing;
} ty_SyntaxNode;
SL_LOCAL ty_SyntaxNode sl_SyntaxNode(ty_NodeKind v_kind, ty_Span v_span, ty_ChildOffset v_first, size_t v_count, size_t v_height, ty_ByteOffset v_outer, bool v_sealed, bool v_hidden, bool v_restricted, ty_NodeFact v_fact, size_t v_receiver, ty_NodeLink v_link, Bytes v_qualified, size_t v_usage, ty_NodeId v_enclosing) { return (ty_SyntaxNode){v_kind, v_span, v_first, v_count, v_height, v_outer, v_sealed, v_hidden, v_restricted, v_fact, v_receiver, v_link, v_qualified, v_usage, v_enclosing}; }
typedef struct {
Bytes f_name;
ty_Type f_ty;
bool f_writable;
} ty_Binding;
SL_LOCAL ty_Binding sl_Binding(Bytes v_name, ty_Type v_ty, bool v_writable) { return (ty_Binding){v_name, v_ty, v_writable}; }
typedef struct {
Bytes f_name;
bool f_types;
ty_NodeId f_decl;
size_t f_previous;
} ty_Symbol;
SL_LOCAL ty_Symbol sl_Symbol(Bytes v_name, bool v_types, ty_NodeId v_decl, size_t v_previous) { return (ty_Symbol){v_name, v_types, v_decl, v_previous}; }
typedef struct {
ty_Type f_result;
size_t f_first;
size_t f_count;
bool f_receiver;
size_t f_mask;
Bytes f_owner;
} ty_Signature;
SL_LOCAL ty_Signature sl_Signature(ty_Type v_result, size_t v_first, size_t v_count, bool v_receiver, size_t v_mask, Bytes v_owner) { return (ty_Signature){v_result, v_first, v_count, v_receiver, v_mask, v_owner}; }
typedef struct {
ty_NodeId f_node;
ty_OutputOffset f_start;
ty_OutputOffset f_end;
} ty_Definition;
SL_LOCAL ty_Definition sl_Definition(ty_NodeId v_node, ty_OutputOffset v_start, ty_OutputOffset v_end) { return (ty_Definition){v_node, v_start, v_end}; }
typedef struct {
Bytes f_path;
Bytes f_source;
Bytes f_disk;
ty_NodeId f_root;
ty_FileId f_parent;
size_t f_next;
bool f_complete;
size_t f_bindings;
bool f_standard;
} ty_SourceFile;
SL_LOCAL ty_SourceFile sl_SourceFile(Bytes v_path, Bytes v_source, Bytes v_disk, ty_NodeId v_root, ty_FileId v_parent, size_t v_next, bool v_complete, size_t v_bindings, bool v_standard) { return (ty_SourceFile){v_path, v_source, v_disk, v_root, v_parent, v_next, v_complete, v_bindings, v_standard}; }
typedef struct {
ty_NodeId f_decl;
size_t f_first;
ty_NodeId f_instance;
} ty_TypeUse;
SL_LOCAL ty_TypeUse sl_TypeUse(ty_NodeId v_decl, size_t v_first, ty_NodeId v_instance) { return (ty_TypeUse){v_decl, v_first, v_instance}; }
typedef struct {
ty_Settings f_config;
Bytes f_source;
Bytes f_root_dir;
Bytes f_std_dir;
ty_FileId f_current_file;
SlopVec f_nodes;
SlopVec f_children;
SlopVec f_stack;
bool f_editing;
ty_Span f_change;
ty_ByteOffset f_replacement_end;
ty_ByteOffset f_edit_outer;
Bytes f_boundary_issue;
ty_NodeId f_focus_unit_id;
ty_NodeId f_proof_instance;
SlopVec f_parts;
ty_NodeId f_match_subject;
SlopVec f_omissions;
SlopVec f_caller_edges;
SlopVec f_case_edits;
SlopVec f_filters;
bool f_disk_enabled;
bool f_disk_hit;
Bytes f_disk_reason;
Bytes f_disk_prior;
Bytes f_disk_tail;
Bytes f_disk_inputs;
Bytes f_disk_header;
Bytes f_disk_output;
SlopVec f_disk_keys;
Bytes f_disk_generated;
SlopVec f_disk_needs;
SlopVec f_modules;
SlopVec f_symbols;
SlopVec f_locals;
bool f_indexed;
WordMap f_types;
WordMap f_functions;
SlopVec f_signatures;
WordMap f_signature_ids;
SlopVec f_parameters;
SlopVec f_definitions;
size_t f_code_prefix;
size_t f_code_end;
SlopVec f_code_parts;
SlopVec f_templates;
SlopVec f_uses;
SlopVec f_arguments;
SlopVec f_instances;
SlopVec f_effects;
SlopVec f_via_path;
bool f_via_truncated;
SlopVec f_cache;
bool f_has_captures;
bool f_slot_result;
WordMap f_captured_callbacks;
bool f_copy_ready;
SlopVec f_pending_copy;
size_t f_root_capacity;
size_t f_cloned_nodes;
ty_NodeId f_copied_pattern;
ty_NodeId f_local_base;
size_t f_reused;
size_t f_header_count;
Buffer f_output;
Bytes f_saved_output;
Bytes f_input;
ty_Lookahead f_current;
ty_Lookahead f_following;
size_t f_last_end;
size_t f_events;
size_t f_depth;
bool f_wrapped;
Bytes f_last_node;
Bytes f_diag_path;
Bytes f_diag_source;
} ty_CompilerState;
typedef struct {
ty_NodeId f_call;
ty_ChildOffset f_first;
} ty_FilterSite;
SL_LOCAL ty_FilterSite sl_FilterSite(ty_NodeId v_call, ty_ChildOffset v_first) { return (ty_FilterSite){v_call, v_first}; }
#define SLOP_DISK_CACHE 1
#define SLOP_HOST 1
#include "host.h"
static void slop_release_state(Compiler *state) {
slop_vec_drop(&state->f_nodes);
slop_vec_drop(&state->f_children);
slop_vec_drop(&state->f_stack);
slop_vec_drop(&state->f_parts);
slop_vec_drop(&state->f_omissions);
slop_vec_drop(&state->f_caller_edges);
slop_vec_drop(&state->f_case_edits);
slop_vec_drop(&state->f_filters);
slop_vec_drop(&state->f_disk_keys);
slop_vec_drop(&state->f_disk_needs);
slop_vec_drop(&state->f_modules);
slop_vec_drop(&state->f_symbols);
slop_vec_drop(&state->f_locals);
slop_vec_drop(&state->f_signatures);
slop_vec_drop(&state->f_parameters);
slop_vec_drop(&state->f_definitions);
slop_vec_drop(&state->f_code_parts);
slop_vec_drop(&state->f_templates);
slop_vec_drop(&state->f_uses);
slop_vec_drop(&state->f_arguments);
slop_vec_drop(&state->f_instances);
slop_vec_drop(&state->f_effects);
slop_vec_drop(&state->f_via_path);
slop_vec_drop(&state->f_cache);
slop_vec_drop(&state->f_pending_copy);
}
static Token sl_Name(size_t end) { return (Token){"Name", end}; }
static Token sl_Keyword(size_t end) { return (Token){"Keyword", end}; }
static Token sl_Integer(size_t end) { return (Token){"Integer", end}; }
static Token sl_Real(size_t end) { return (Token){"Real", end}; }
static Token sl_StringLit(size_t end) { return (Token){"StringLit", end}; }
static Token sl_Operator(size_t end) { return (Token){"Operator", end}; }
static Token sl_Punct(size_t end) { return (Token){"Punct", end}; }
static Token sl_Space(size_t end) { return (Token){"Space", end}; }
static Token sl_Newline(size_t end) { return (Token){"Newline", end}; }
static Token sl_Comment(size_t end) { return (Token){"Comment", end}; }
static Token sl_Eof(size_t end) { return (Token){"Eof", end}; }
static Token sl_Invalid(size_t end) { return (Token){"Invalid", end}; }
static Token sl_BadEscape(size_t end) { return (Token){"BadEscape", end}; }
static Token sl_UnclosedString(size_t end) { return (Token){"UnclosedString", end}; }
static bool sl_letter(uint8_t v_c);
static bool sl_digit(uint8_t v_c);
static bool sl_keyword(Bytes v_w);
static Token sl_word(Bytes v_src, size_t v_i);
static bool sl_has_exponent(Bytes v_src, size_t v_i);
static Token sl_exponent(Bytes v_src, size_t v_i);
static Token sl_fraction(Bytes v_src, size_t v_i);
static Token sl_number(Bytes v_src, size_t v_i);
static Token sl_space(Bytes v_src, size_t v_i);
static Token sl_comment(Bytes v_src, size_t v_i);
static Token sl_quoted(Bytes v_src, size_t v_i);
static bool sl_pair(uint8_t v_a, uint8_t v_b);
static Token sl_invalid(Bytes v_src, size_t v_i);
static Token sl_symbol(Bytes v_src, size_t v_i);
static Token sl_scan(Bytes v_src, size_t v_i, uint8_t v_c);
static void sl_expect(Parser * v_self, Bytes v_text);
static void sl_identifier(Parser * v_self);
static void sl_parse(Parser * v_self);
static void sl_import_names(Parser * v_self, Mark v_m);
static void sl_declaration(Parser * v_self);
static void sl_list(Parser * v_self, Bytes v_item, Bytes v_sep);
static void sl_skip_empty(Parser * v_self);
static void sl_delimited(Parser * v_self, Bytes v_item, Bytes v_end);
static void sl_clause(Parser * v_self, Bytes v_tag);
static void sl_type_ref(Parser * v_self);
static void sl_effect_row(Parser * v_self);
static void sl_function(Parser * v_self, Mark v_m);
static void sl_names(Parser * v_self);
static void sl_group(Parser * v_self);
static void sl_statements(Parser * v_self);
static void sl_statement(Parser * v_self);
static void sl_expression(Parser * v_self);
static size_t sl_power(const Parser * v_self);
static void sl_infix(Parser * v_self, size_t v_limit);
static void sl_pipe_step(Parser * v_self, Mark v_m);
static void sl_grouped(Parser * v_self);
static void sl_atom(Parser * v_self, Mark v_m);
static void sl_slot_index(Parser * v_self, Mark v_m);
static void sl_named(Parser * v_self, Mark v_m);
static void sl_mark_range_reads(Compiler * v_self, size_t v_id, Bytes v_src, Bytes v_index);
static void sl_mark_range(Compiler * v_self, size_t v_id);
static void sl_mark_guarded(Compiler * v_self, size_t v_id);
static size_t sl_callback_id(const Compiler * v_self, ty_Type v_t);
static bool sl_static_callback(const Compiler * v_self, size_t v_d);
static bool sl_function_value(const Compiler * v_self, ty_Type v_t);
static bool sl_supplies_callback(const Compiler * v_self, size_t v_id, ty_Type v_want);
static void sl_callback_header(Compiler * v_self, size_t v_d);
static void sl_callback_binding(Compiler * v_self, size_t v_site);
static bool sl_callback_parameter(const Compiler * v_self, size_t v_params, Bytes v_name);
static void sl_check_callback(Compiler * v_self, size_t v_id, size_t v_d);
static void sl_supply_callback(Compiler * v_self, size_t v_id, ty_Type v_want);
static void sl_check_providers(Compiler * v_self, size_t v_id);
static void sl_emit_static_callbacks(Compiler * v_self, size_t v_file);
static void sl_emit_callback(Compiler * v_self, size_t v_d);
static void sl_bind(Compiler * v_self, size_t v_id, ty_Type v_ty, bool v_can_write, bool v_first);
static void sl_check_body(Compiler * v_self, size_t v_id, ty_Type v_result);
static void sl_check_tail(Compiler * v_self, size_t v_id, ty_Type v_result);
static void sl_statements_of(Compiler * v_self, size_t v_id, size_t v_start, size_t v_end);
static bool sl_typed_binding(ty_NodeKind v_k);
static bool sl_is_binding(ty_NodeKind v_k);
static size_t sl_initializer(const Compiler * v_self, size_t v_id);
static void sl_check_stmt(Compiler * v_self, size_t v_id);
static bool sl_fits(Bytes v_digits, Bytes v_bound);
static void sl_check_pair(Compiler * v_self, size_t v_a, size_t v_b, ty_Type v_want);
static ty_Type sl_read_type(ty_Type v_ty);
static ty_CallSite sl_call_site(const Compiler * v_self, ty_NodeId v_node);
static ty_CallForm sl_call_form(size_t v_expected, size_t v_given);
static void sl_check_call(Compiler * v_self, ty_CallSite v_site);
static void sl_check_local(Compiler * v_self, size_t v_id, ty_NodeKind v_k);
static void sl_check_op(Compiler * v_self, size_t v_id, ty_NodeKind v_k, ty_Type v_want);
static void sl_check_member(Compiler * v_self, size_t v_id, bool v_nested, Bytes v_callee, size_t v_argument);
static void sl_check_invocation(Compiler * v_self, size_t v_id, ty_Type v_want);
static void sl_bad_expr(Compiler * v_self, size_t v_id);
static void sl_check(Compiler * v_self, size_t v_id, ty_Type v_want);
static void sl_check_as(Compiler * v_self, size_t v_id, ty_Type v_want, Bytes v_callee, size_t v_argument);
static size_t sl_end_of(Bytes v_s, size_t v_start, Bytes v_stop);
static void sl_provide(Compiler * v_self, Bytes v_result, Bytes v_args, Bytes v_names);
static void sl_native(Compiler * v_self, size_t v_mask, Bytes v_result, Bytes v_args, Bytes v_names);
static void sl_prelude(Compiler * v_self);
static void sl_need(Compiler * v_self, bool v_ok, size_t v_id, Bytes v_message);
static Bytes sl_spelling(const Compiler * v_self, size_t v_id, size_t v_index);
static bool sl_value_type(const Compiler * v_self, ty_Type v_t);
static ty_Type sl_param_type(const Compiler * v_self, size_t v_g);
static void sl_register(Compiler * v_self, size_t v_id, ty_Type v_result, bool v_method);
static void sl_inspect(Compiler * v_self, size_t v_id, bool v_header);
static void sl_variants(Compiler * v_self, size_t v_id);
static bool sl_entry(const Compiler * v_self, Bytes v_name, ty_Type v_arg);
static void sl_entry_point(Compiler * v_self, size_t v_id);
static void sl_compile(Compiler * v_self);
static void sl_check_unit(Compiler * v_self);
static void sl_translate_unit(Compiler * v_self);
static Bytes sl_effect_name(size_t v_bit);
static bool sl_has_effect(size_t v_mask, size_t v_bit);
static bool sl_has_effect_row(const Compiler * v_self, size_t v_d);
static size_t sl_merge_effects(size_t v_a, size_t v_b);
static void sl_register_effects(Compiler * v_self, size_t v_row);
static size_t sl_builtin_effects(const Compiler * v_self, Bytes v_n);
static bool sl_program_effect(const Compiler * v_self, size_t v_program, size_t v_bit);
static void sl_unavailable(Compiler * v_self, size_t v_site);
static void sl_check_wasm(Compiler * v_self, size_t v_id);
static void sl_connect_calls(Compiler * v_self, size_t v_id);
static size_t sl_primitive_effects(const Compiler * v_self, size_t v_name);
static void sl_enforce_effects(Compiler * v_self, size_t v_d);
static void sl_check_effects(Compiler * v_self, size_t v_program);
static Bytes sl_c_type(ty_Type v_t);
static void sl_decimal(Compiler * v_self, Bytes v_s);
static void sl_digits(Compiler * v_self, size_t v_n, size_t v_base, size_t v_width);
static void sl_quoted_text(Compiler * v_self, Bytes v_s);
static bool sl_writes_name(const Compiler * v_self, size_t v_id, Bytes v_name);
static bool sl_read_before_write(const Compiler * v_self, size_t v_id, size_t v_i);
static bool sl_needs_temp(const Compiler * v_self, size_t v_id, size_t v_i);
static void sl_temp(Compiler * v_self, size_t v_id);
static void sl_lower(Compiler * v_self, size_t v_id, bool v_declare_only);
static void sl_operand(Compiler * v_self, size_t v_id, size_t v_i);
static void sl_render(Compiler * v_self, size_t v_id, Bytes v_fmt);
static Bytes sl_operation(const Compiler * v_self, size_t v_id, ty_NodeKind v_k);
static bool sl_arithmetic_op(ty_NodeKind v_k);
static Bytes sl_real_expr(const Compiler * v_self, size_t v_id, ty_NodeKind v_k);
static void sl_emit_call(Compiler * v_self, size_t v_id);
static void sl_bad_emit(Compiler * v_self, size_t v_id);
static void sl_write_expr(Compiler * v_self, size_t v_id);
static void sl_sequence(Compiler * v_self, size_t v_id, size_t v_first, size_t v_stop);
static void sl_write_stmt(Compiler * v_self, size_t v_id);
static void sl_leave_slots(Compiler * v_self);
static void sl_function_body(Compiler * v_self, size_t v_body, ty_Type v_result);
static void sl_emit_variants(Compiler * v_self, size_t v_id);
static void sl_emit_function(Compiler * v_self, size_t v_id, bool v_prototype);
static void sl_functions(Compiler * v_self, bool v_prototype);
static void sl_emit_program(Compiler * v_self);
static void sl_emit_translation(Compiler * v_self, bool v_driver);
static void sl_require_equality(Compiler * v_self, ty_Type v_t, size_t v_site);
static void sl_emit_equality(Compiler * v_self, size_t v_d, ty_Type v_t);
static size_t sl_after_invariants(const Compiler * v_self, size_t v_id, size_t v_first);
static size_t sl_statement_start(const Compiler * v_self, size_t v_id);
static void sl_locate_exits(Compiler * v_self, size_t v_id, size_t v_loop_id, size_t v_fn_id);
static bool sl_fixed(const Compiler * v_self, size_t v_id, size_t v_loop);
static bool sl_may_write(const Compiler * v_self, size_t v_id, Bytes v_name);
static bool sl_writes_part(const Compiler * v_self, size_t v_id, Bytes v_name);
static bool sl_nears_limit(const Compiler * v_self, size_t v_id, size_t v_measure);
static void sl_emit_loop(Compiler * v_self, size_t v_id, bool v_range);
static bool sl_generic(const Compiler * v_self, size_t v_d);
static size_t sl_formal(const Compiler * v_self, size_t v_d, Bytes v_name);
static size_t sl_template_type(const Compiler * v_self, Bytes v_name);
static size_t sl_generic_variant(const Compiler * v_self, size_t v_d, Bytes v_name);
static size_t sl_callable_template(const Compiler * v_self, Bytes v_name);
static void sl_validate_pattern(Compiler * v_self, size_t v_d, size_t v_n, bool v_unit, bool v_callback, bool v_storage);
static void sl_validate_template(Compiler * v_self, size_t v_d);
static void sl_separate_templates(Compiler * v_self, size_t v_program);
static bool sl_copy_bound(const Compiler * v_self, size_t v_d, size_t v_i);
static void sl_bind_type(Compiler * v_self, size_t v_site, size_t v_i, ty_Type v_t, size_t v_source);
static void sl_complete_instance(Compiler * v_self, size_t v_site);
static void sl_concrete_type(Compiler * v_self, size_t v_n);
static void sl_explicit_types(Compiler * v_self, size_t v_site, size_t v_list_id);
static void sl_prepare_header(Compiler * v_self, size_t v_d);
static bool sl_stores_formal(const Compiler * v_self, size_t v_d, size_t v_index);
static bool sl_layout_ready(const Compiler * v_self, size_t v_n);
static void sl_mark_storage(Compiler * v_self, size_t v_d, size_t v_n);
static void sl_validate_layouts(Compiler * v_self);
static bool sl_overflow_marker(const Compiler * v_self, size_t v_d);
static void sl_arithmetic_result(Compiler * v_self, size_t v_id, ty_Type v_t);
static void sl_infer_result(Compiler * v_self, size_t v_id, Bytes v_value, Bytes v_key);
static void sl_emit_supervised_result(Compiler * v_self);
static void sl_emit_arithmetic_result(Compiler * v_self, size_t v_d);
static Bytes sl_disk_field(Bytes v_data, Words v_pos);
static Bytes sl_disk_mode(const Compiler * v_self);
static void sl_import_graph(Compiler * v_self, Buffer v_dst);
static bool sl_disk_files(const Compiler * v_self, Bytes v_data, Bytes v_sources, Words v_cursor);
static void sl_disk_start(Compiler * v_self, bool v_early);
static bool sl_disk_complete(Bytes v_data, Words v_pos, size_t v_count, size_t v_bytes);
static void sl_disk_number(Buffer v_dst, size_t v_value);
static void sl_disk_shape(const Compiler * v_self, Buffer v_dst, size_t v_d, size_t v_start, size_t v_end);
static void sl_disk_declaration(const Compiler * v_self, Buffer v_dst, size_t v_d, bool v_signature);
static Bytes sl_disk_body(const Compiler * v_self, size_t v_d);
static void sl_disk_keys(Compiler * v_self);
static size_t sl_disk_offset(Bytes v_s);
static void sl_disk_equalities(Compiler * v_self, size_t v_d, Bytes v_keys);
static void sl_disk_reuse(Compiler * v_self);
static ty_0G0 sl_disk_requirements(const Compiler * v_self, size_t v_d, size_t v_i);
static ty_0G0 sl_disk_comparisons(const Compiler * v_self, size_t v_d);
static void sl_disk_finish(Compiler * v_self);
static void sl_disk_status(const Compiler * v_self, Bytes v_reason, bool v_stored);
static bool sl_has_environment(const Compiler * v_self, size_t v_cb);
static WordMap sl_captured_locals(const Compiler * v_self, size_t v_first, size_t v_id);
static size_t sl_closure_start(const Compiler * v_self, size_t v_cb);
static void sl_emit_adapter(Compiler * v_self, size_t v_d, size_t v_cb);
static void sl_emit_adapters(Compiler * v_self);
static void sl_emit_provider(Compiler * v_self, size_t v_id);
static bool sl_copyable_value(const Compiler * v_self, ty_Type v_t);
static void sl_check_copy(Compiler * v_self, ty_CopyCheck v_c);
static void sl_require_copy(Compiler * v_self, size_t v_d, size_t v_i, ty_Type v_t, size_t v_source);
static void sl_check_pending_copy(Compiler * v_self);
static bool sl_core_mode(const Compiler * v_self);
static void sl_core_services(Compiler * v_self);
static void sl_library_symbols(Compiler * v_self, bool v_define);
static void sl_emit_core(Compiler * v_self);
static Bytes sl_display_symbol(const Compiler * v_self, Bytes v_name);
static Bytes sl_module_label(const Compiler * v_self, ty_FileId v_file);
static Bytes sl_file_symbol(const Compiler * v_self, ty_FileId v_file, Bytes v_name);
static size_t sl_label_declaration(const Compiler * v_self, Bytes v_name);
static bool sl_label_part(Buffer v_dst, Bytes v_part);
static bool sl_describe_key(const Compiler * v_self, Buffer v_dst, Bytes v_name, size_t v_depth);
static Bytes sl_display_name(const Compiler * v_self, Bytes v_name);
static Bytes sl_diagnostic_type(const Compiler * v_self, ty_Type v_t);
static void sl_json_string(Buffer v_dst, Bytes v_s);
static void sl_json_detail(Buffer v_dst, Bytes v_key, Bytes v_value);
static void sl_select_source(Compiler * v_self, size_t v_file);
static ty_SourcePosition sl_line_column(Bytes v_src, ty_ByteOffset v_base, ty_ByteOffset v_start);
static Buffer sl_begin_diagnostic(const Compiler * v_self, Bytes v_category, size_t v_start, size_t v_end, Bytes v_code, Bytes v_message);
static void sl_finish_diagnostic(const Compiler * v_self, Buffer v_dst);
static bool sl_ends_with(Bytes v_s, Bytes v_tail);
static Bytes sl_sentence(Bytes v_a, Bytes v_b, Bytes v_c);
static Bytes sl_found_text(const Compiler * v_self, size_t v_start, size_t v_end, Bytes v_expected);
static uint8_t sl_first_byte(Bytes v_s);
static Bytes sl_last_word(Bytes v_s);
static bool sl_listed(Bytes v_words, Bytes v_word);
static Bytes sl_latest(Bytes v_s, Bytes v_words);
static Bytes sl_syntax_hint(Bytes v_before, Bytes v_gap, Bytes v_rest, Bytes v_expected, Bytes v_found);
static bool sl_ends_line(Bytes v_gap);
static bool sl_in_type(Bytes v_before);
static Bytes sl_nested_hint(Bytes v_before, Bytes v_word);
static Bytes sl_expression_hint(Bytes v_before, Bytes v_word, Bytes v_found, bool v_fresh, bool v_outer);
static bool sl_open_end(Bytes v_before);
static bool sl_operator(Bytes v_found);
static Bytes sl_line_hint(Bytes v_found);
static Bytes sl_leftover_hint(Bytes v_before, Bytes v_gap, Bytes v_word, Bytes v_found, bool v_fresh);
static Bytes sl_outside_hint(Bytes v_before, Bytes v_gap, Bytes v_word, Bytes v_found, bool v_fresh);
static Bytes sl_name_hint(Bytes v_before, Bytes v_word, Bytes v_found);
static Bytes sl_equals_hint(Bytes v_before, Bytes v_gap, Bytes v_word, Bytes v_found, bool v_fresh);
static Bytes sl_flow_hint(Bytes v_before, Bytes v_gap, Bytes v_word, Bytes v_expected, Bytes v_found, bool v_fresh);
static Bytes sl_arm_hint(Bytes v_found);
static Bytes sl_syntax_text(const Compiler * v_self, size_t v_start, size_t v_end, Bytes v_expected);
static Bytes sl_lexical_text(const Compiler * v_self, size_t v_start, size_t v_end, Bytes v_kind);
static Bytes sl_place_text(const Compiler * v_self, size_t v_start, Bytes v_message);
static void sl_syntax_issue(Compiler * v_self, Bytes v_category, size_t v_start, size_t v_end, Bytes v_message);
static void sl_module_issue(Compiler * v_self, size_t v_at, Bytes v_code, Bytes v_message);
static void sl_error_at(Compiler * v_self, size_t v_n, Bytes v_message);
static void sl_error_named(Compiler * v_self, size_t v_n, Bytes v_before, Bytes v_name, Bytes v_after);
static Bytes sl_library_home(Bytes v_name);
static void sl_unknown(Compiler * v_self, size_t v_node, Bytes v_what);
static Bytes sl_method_text(const Compiler * v_self, size_t v_id, ty_Type v_t, Bytes v_otherwise);
static void sl_taken(Compiler * v_self, size_t v_site, Bytes v_name, Bytes v_what);
static void sl_via(Compiler * v_self, Bytes v_name);
static void sl_effect_path(const Compiler * v_self, Buffer v_dst, Bytes v_label);
static void sl_problem(Compiler * v_self, size_t v_file, size_t v_start, size_t v_end, Bytes v_code, Bytes v_message, Bytes v_expected, Bytes v_actual, Bytes v_callee, size_t v_argument);
static Bytes sl_protected_place(const Compiler * v_self, size_t v_loan);
static void sl_note_position(Buffer v_dst, Bytes v_path, ty_SourcePosition v_pos);
static void sl_borrow_note(const Compiler * v_self, Buffer v_dst, ty_Span v_span, Bytes v_role, Bytes v_message);
static void sl_live_view_issue(Compiler * v_self, ty_Span v_here, size_t v_loan, ty_ViewOrigin v_origin, bool v_moving);
static void sl_payload_issue(Compiler * v_self, size_t v_name, size_t v_label, size_t v_owner);
static void sl_chain_issue(Compiler * v_self, size_t v_operand, Bytes v_op);
static void sl_implication_issue(Compiler * v_self, size_t v_id, Bytes v_op);
static void sl_grouping_issue(Compiler * v_self, size_t v_n, Bytes v_message);
static size_t sl_digest_add(size_t v_a, size_t v_b);
static size_t sl_digest_rotate(size_t v_x, size_t v_bits);
static ty_DigestColumn sl_digest_mix(ty_DigestColumn v_v, Words v_block, Bytes v_row, size_t v_i);
static Words sl_digest_iv(void);
static ty_DigestColumn sl_digest_column(Words v_h, Words v_iv, size_t v_i, size_t v_flag);
static void sl_digest_store(Words v_h, size_t v_i, ty_DigestColumn v_v);
static void sl_digest_block(Words v_h, Words v_iv, Words v_block, size_t v_low, size_t v_high, size_t v_last);
static void sl_digest_load(Words v_block, Bytes v_src);
static Bytes sl_digest_hex(Words v_state);
static Bytes sl_focus_digest(Bytes v_src);
static void sl_usage(void);
static void sl_check_option_value(size_t v_i);
static Bytes sl_option_value(size_t v_i);
static ty_Settings sl_read_options(void);
static void sl_driver_number(Buffer v_dst, Bytes v_prefix, size_t v_value);
static void sl_write_spans(const Compiler * v_self);
static void sl_index_effects(Buffer v_dst, size_t v_bits);
static void sl_write_index(const Compiler * v_self);
static void sl_session_header(const Compiler * v_self);
static void sl_dispatch_request(Compiler * v_self);
static void sl_run_request(Compiler * v_self);
static ty_EffectWitness sl_call_witness(const Compiler * v_self, size_t v_call, size_t v_bit, bool v_fixed);
static ty_EffectWitness sl_find_effect(const Compiler * v_self, size_t v_id, size_t v_bit, bool v_fixed);
static void sl_trace_effect(Compiler * v_self, size_t v_d, size_t v_bit);
static size_t sl_callback_slot(const Compiler * v_self, size_t v_params, size_t v_site);
static void sl_callback_links(Compiler * v_self, size_t v_params, size_t v_call, size_t v_target, ty_CallEdges v_links);
static void sl_mark_logical(const Compiler * v_self, size_t v_id, Words v_logical);
static bool sl_logical_node(Words v_logical, size_t v_id);
static void sl_callback_flow(Compiler * v_self, size_t v_program, Words v_logical);
static size_t sl_invoked_callback(const Compiler * v_self, size_t v_arg);
static size_t sl_fixed_effects(const Compiler * v_self, size_t v_d);
static size_t sl_bound_effects(const Compiler * v_self, size_t v_cb);
static size_t sl_provider_effects(const Compiler * v_self, size_t v_arg, size_t v_cb);
static size_t sl_applied_effects(const Compiler * v_self, size_t v_call);
static size_t sl_local_effects(const Compiler * v_self, size_t v_d, ty_CallEdges v_users, Words v_logical);
static void sl_infer_effects(Compiler * v_self, size_t v_program, bool v_callbacks);
static ty_FocusUses sl_focus_uses(void);
static void sl_focus_error(const Compiler * v_self, Bytes v_code, Bytes v_message);
static ty_NodeId sl_focus_unit(const Compiler * v_self, ty_FileId v_file);
static Bytes sl_focus_key(ty_FileId v_file, Bytes v_name);
static Bytes sl_focus_name(const Compiler * v_self, ty_NodeId v_id);
static ty_NodeId sl_focus_type(ty_FocusIndex v_index, ty_FileId v_file, Bytes v_name);
static ty_NodeId sl_focus_function(ty_FocusIndex v_index, Bytes v_name);
static bool sl_focus_has_contract(const Compiler * v_self, ty_NodeId v_id);
static void sl_focus_cases(const Compiler * v_self, WordMap v_cases, ty_NodeId v_decl, ty_FileId v_file);
static ty_FocusIndex sl_focus_index(const Compiler * v_self);
static void sl_focus_type_ref(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusUses v_uses, ty_NodeId v_owner, ty_NodeId v_ref);
static void sl_focus_proof_refs(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusUses v_uses, size_t v_id);
static void sl_focus_interface(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusUses v_uses, ty_NodeId v_d);
static bool sl_focus_callback(const Compiler * v_self, ty_FocusIndex v_index, ty_NodeId v_d, ty_NodeId v_group);
static void sl_focus_reference(const Compiler * v_self, ty_FocusUses v_uses, size_t v_site);
static void sl_focus_provider(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusUses v_uses, WordMap v_bound, size_t v_arg);
static void sl_focus_call(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusUses v_uses, ty_FocusScope v_scope, ty_NodeId v_call);
static void sl_focus_bind(const Compiler * v_self, ty_FocusScope v_scope, size_t v_id);
static void sl_focus_walk(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusUses v_uses, ty_FocusScope v_scope, ty_NodeId v_n);
static void sl_focus_references(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusUses v_uses, ty_NodeId v_d);
static ty_CaseBuiltins sl_case_builtins(const Compiler * v_self);
static void sl_check_case_request(const Compiler * v_self, ty_NodeId v_decl);
static Bytes sl_case_trim(Bytes v_s);
static Bytes sl_case_indent(Bytes v_src, size_t v_at);
static Bytes sl_case_newline(Bytes v_src, size_t v_at);
static void sl_case_change(Compiler * v_self, WordMap v_changes, size_t v_parent, size_t v_start, size_t v_end, Bytes v_text, Bytes v_added, size_t v_site);
static void sl_case_arm(Compiler * v_self, WordMap v_changes, size_t v_id, size_t v_site, Bytes v_value);
static void sl_case_main_block(Compiler * v_self, WordMap v_changes, size_t v_d, Bytes v_call);
static void sl_wrap_main(Compiler * v_self, WordMap v_changes, size_t v_d, Bytes v_call, bool v_opening);
static void sl_plan_case(Compiler * v_self, ty_CasePlan v_plan, Bytes v_shared);
static void sl_isolate_case(Compiler * v_self, ty_CasePlan v_plan, size_t v_before, size_t v_after);
static void sl_reparse_case(Compiler * v_self, ty_CasePlan v_plan, ty_CaseBuiltins v_base);
static void sl_case_output(Compiler * v_self, Bytes v_revision, WordMap v_sites);
static void sl_preview_case(Compiler * v_self, Bytes v_revision);
static void sl_focus_part(Compiler * v_self, Buffer v_dst, Bytes v_path);
static WordMap sl_focus_paths(const Compiler * v_self);
static void sl_focus_sources(Compiler * v_self);
static ty_SourcePart sl_focus_location(const Compiler * v_self, ty_Span v_span);
static ty_Span sl_focus_body(const Compiler * v_self, ty_NodeId v_d);
static void sl_focus_range(Buffer v_dst, Bytes v_key, ty_SourcePart v_part, ty_ByteOffset v_start, ty_ByteOffset v_end);
static ty_NodeId sl_focus_subject(const Compiler * v_self, ty_FocusIndex v_index, Bytes v_name);
static void sl_focus_describe(const Compiler * v_self, Buffer v_dst, ty_NodeId v_d);
static void sl_focus_output(const Compiler * v_self, ty_NodeId v_subject, Bytes v_context, Bytes v_revision, WordMap v_callers);
static void sl_focus_request(Compiler * v_self);
static void sl_focus_local(Compiler * v_self, ty_FocusIndex v_index, Bytes v_revision);
static void sl_focus_diagnostic(const Compiler * v_self, Buffer v_dst, Bytes v_category, ty_SourcePart v_part, size_t v_start, size_t v_end);
static void sl_focus_boundary_issue(Compiler * v_self, Bytes v_category, size_t v_start, size_t v_end, Bytes v_message, Bytes v_text);
static Bytes sl_replace_bytes(Bytes v_src, ty_ByteOffset v_start, ty_ByteOffset v_end, Bytes v_value);
static ty_ByteOffset sl_focus_offset(const Compiler * v_self, Bytes v_s);
static bool sl_focus_boundary(Bytes v_body, ty_ByteOffset v_pos);
static Bytes sl_replace_range(const Compiler * v_self, Bytes v_body, ty_RangeChange v_edit);
static void sl_focus_ambiguous(const Compiler * v_self, Bytes v_body, Bytes v_needle, Bytes v_revision, size_t v_start);
static Bytes sl_replace_text(const Compiler * v_self, Bytes v_body, ty_TextPair v_edit, Bytes v_revision);
static void sl_changed_body(Compiler * v_self, Bytes v_entry, ty_Span v_span, Bytes v_revision);
static size_t sl_shifted(const Compiler * v_self, size_t v_pos);
static void sl_isolate_edit(Compiler * v_self, ty_NodeId v_unit, ty_NodeId v_selected);
static void sl_focus_validate(Compiler * v_self);
static bool sl_edited_instance(const Compiler * v_self);
static void sl_focus_changes(const Compiler * v_self, Buffer v_dst);
static ty_NodeId sl_focus_edited(const Compiler * v_self);
static void sl_focus_edit(Compiler * v_self, ty_NodeId v_d, Bytes v_revision);
static void sl_focus_translate(Compiler * v_self, ty_NodeId v_d, Bytes v_revision, Bytes v_entry);
static Bytes sl_focus_value_type(const Compiler * v_self, ty_Type v_t);
static bool sl_inline_provider(const Compiler * v_self, size_t v_id);
static void sl_focus_captures(const Compiler * v_self, Buffer v_dst, size_t v_id);
static void sl_focus_providers(const Compiler * v_self, Buffer v_dst, size_t v_call);
static bool sl_filter_stage(const Compiler * v_self, size_t v_n);
static void sl_focus_expression(const Compiler * v_self, Buffer v_dst, ty_Span v_body, ty_NodeId v_id);
static void sl_focus_instance(const Compiler * v_self, Buffer v_dst, ty_NodeId v_d, ty_ByteOffset v_offset);
static void sl_focus_facts(const Compiler * v_self, Buffer v_dst, ty_NodeId v_d);
static SlopVec sl_graph_calls(const Compiler * v_self, ty_FocusIndex v_index);
static Bytes sl_graph_label(const Compiler * v_self, ty_NodeId v_d);
static Bytes sl_graph_compiler_label(const Compiler * v_self, ty_NodeId v_d);
static WordMap sl_graph_compiler_names(const Compiler * v_self);
static size_t sl_graph_lookup(const Compiler * v_self, WordMap v_names, size_t v_file, Bytes v_name);
static ty_NodeId sl_graph_subject(const Compiler * v_self, WordMap v_names, Bytes v_name, bool v_builtin);
static void sl_graph_bind(Compiler * v_self, ty_FocusIndex v_index, WordMap v_heads, WordMap v_names, bool v_builtin);
static void sl_graph_site(const Compiler * v_self, Buffer v_dst, ty_SourceCall v_call, ty_NodeId v_target, size_t v_depth);
static void sl_graph_walk(const Compiler * v_self, ty_CallerGraph v_graph, ty_NodeId v_subject);
static void sl_graph_definition(const Compiler * v_self, Buffer v_dst, ty_NodeId v_d);
static Bytes sl_graph_context(const Compiler * v_self, ty_FocusIndex v_index, WordMap v_found, ty_NodeId v_subject);
static void sl_focus_graph(Compiler * v_self, ty_FocusIndex v_index, Bytes v_revision);
static bool sl_selected_sum(const Compiler * v_self, ty_NodeId v_decl);
static void sl_missing_case(Compiler * v_self, ty_NodeId v_site, ty_NodeId v_decl, ty_ChildIndex v_index);
static void sl_focus_site(const Compiler * v_self, Buffer v_dst, WordMap v_first, ty_NodeId v_fn_id, ty_NodeId v_site, size_t v_number);
static Bytes sl_match_key(const Compiler * v_self, size_t v_n);
static SlopVec sl_checked_matches(const Compiler * v_self, WordMap v_sites);
static void sl_focus_sites(const Compiler * v_self, Buffer v_dst, WordMap v_sites);
static ty_NodeId sl_focus_union(const Compiler * v_self, ty_FocusIndex v_index, Bytes v_name);
static void sl_focus_matches(Compiler * v_self, ty_FocusIndex v_index, Bytes v_revision);
static void sl_match_report(Compiler * v_self, Bytes v_revision, WordMap v_sites);
static void sl_patch_error(const Compiler * v_self);
static size_t sl_patch_expect(const Compiler * v_self, Bytes v_s, size_t v_start, uint8_t v_c);
static size_t sl_patch_hex(const Compiler * v_self, Bytes v_s, size_t v_start);
static void sl_patch_scalar(Buffer v_dst, size_t v_n);
static ty_PatchString sl_patch_string(const Compiler * v_self, Bytes v_s, size_t v_start);
static ty_TextPair sl_focus_patch(const Compiler * v_self, Bytes v_s);
static bool sl_contracts_allowed(const Compiler * v_self);
static void sl_inspect_body(Compiler * v_self, size_t v_d);
static bool sl_proof_option(const Compiler * v_self, size_t v_d);
static void sl_proof_header(Compiler * v_self, size_t v_d);
static void sl_proof_uses(Compiler * v_self);
static bool sl_proof_clause(ty_NodeKind v_k);
static Bytes sl_proof_callee(const Compiler * v_self, size_t v_n);
static size_t sl_proof_target(const Compiler * v_self, size_t v_n);
static void sl_proof_node(const Compiler * v_self, Buffer v_dst, size_t v_n, bool v_logical);
static void sl_proof_types(Compiler * v_self, Buffer v_dst, size_t v_program, size_t v_count, bool v_options);
static void sl_proof_unions(const Compiler * v_self, Buffer v_dst, size_t v_file, bool v_templates);
static void sl_proof_names(const Compiler * v_self, Buffer v_dst, size_t v_file);
static void sl_proof_scope(const Compiler * v_self, Buffer v_dst, size_t v_file);
static void sl_write_modules(const Compiler * v_self, Buffer v_dst, bool v_scopes);
static void sl_proof_definition(const Compiler * v_self, Buffer v_dst, size_t v_d);
static void sl_proof_definitions(const Compiler * v_self, Buffer v_dst, size_t v_program, size_t v_count);
static void sl_focus_proof(Compiler * v_self, ty_NodeId v_subject, Bytes v_revision, Bytes v_entry);
static void sl_focus_frame(Buffer v_dst, Bytes v_data);
static Bytes sl_focus_revision(const Compiler * v_self);
static void sl_focus_stale(const Compiler * v_self);
static void sl_focus_check_file(const Compiler * v_self, Bytes v_path, Bytes v_before);
static void sl_focus_current(Compiler * v_self, Bytes v_entry);
static ty_SymbolCalls sl_symbol_calls(const Compiler * v_self, ty_NodeId v_unit, ty_FocusIndex v_index);
static void sl_symbol_row(const Compiler * v_self, Buffer v_dst, ty_NodeId v_d, ty_SymbolCalls v_calls);
static void sl_symbol_effects(const Compiler * v_self, Buffer v_dst);
static void sl_focus_symbols(Compiler * v_self);
static Words sl_focus_order(WordMap v_names);
static Bytes sl_focus_definition(const Compiler * v_self, ty_NodeId v_id);
static ty_ByteOffset sl_focus_separator(const Compiler * v_self, ty_NodeId v_id);
static Bytes sl_focus_signature(const Compiler * v_self, ty_NodeId v_id);
static void sl_focus_line(Buffer v_dst, Bytes v_s);
static void sl_focus_worker_signature(Buffer v_dst, Bytes v_name);
static bool sl_focus_builtin(const Compiler * v_self, Bytes v_name);
static void sl_focus_external(const Compiler * v_self, ty_FocusIndex v_index, Buffer v_dst, Bytes v_name);
static size_t sl_focus_characters(Bytes v_s);
static bool sl_focus_plain_fields(const Compiler * v_self, ty_FocusIndex v_index, size_t v_d, Words v_pending);
static bool sl_focus_plain(const Compiler * v_self, ty_FocusIndex v_index, ty_NodeId v_id);
static Bytes sl_focus_short_type(const Compiler * v_self, ty_FocusUses v_uses, ty_NodeId v_d, bool v_record);
static Bytes sl_opaque_header(const Compiler * v_self, ty_NodeId v_d);
static Bytes sl_focus_decl(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusUses v_uses, ty_NodeId v_d);
static void sl_focus_select(const Compiler * v_self, ty_FocusView v_view, ty_NodeId v_d);
static void sl_focus_expand(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusView v_view);
static void sl_focus_import(const Compiler * v_self, ty_FocusView v_view, Buffer v_dst, ty_NodeId v_site);
static void sl_focus_modules(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusView v_view, Buffer v_dst);
static Bytes sl_focus_render(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusView v_view);
static Bytes sl_focus_context(const Compiler * v_self, ty_FocusIndex v_index, Bytes v_name, WordMap v_callers);
static WordMap sl_focus_callers(const Compiler * v_self, ty_FocusIndex v_index, Bytes v_name);
static size_t sl_frame_size(void);
static void sl_append_declaration(Compiler * v_self, size_t v_d);
static void sl_detach_template(Compiler * v_self, size_t v_i);
static size_t sl_enclosing(const Compiler * v_self, size_t v_n);
static size_t sl_template_of(const Compiler * v_self, size_t v_n);
static ty_TypeUse sl_type_use(const Compiler * v_self, size_t v_site);
static size_t sl_parameter_count(const Compiler * v_self, size_t v_decl);
static void sl_begin_types(Compiler * v_self, size_t v_site, size_t v_decl);
static ty_Type sl_type_argument(const Compiler * v_self, size_t v_site, size_t v_i);
static void sl_set_type_arg(Compiler * v_self, size_t v_site, size_t v_i, ty_Type v_name);
static size_t sl_instance(const Compiler * v_self, size_t v_site);
static void sl_clone_tree(Compiler * v_self, size_t v_site, size_t v_decl, bool v_definition);
static void sl_copy_pattern(Compiler * v_self, size_t v_site, size_t v_n);
static size_t sl_copied_pattern(const Compiler * v_self);
static size_t sl_find_instance(const Compiler * v_self, ty_TypeUse v_binding);
static void sl_instantiate(Compiler * v_self, size_t v_site);
static void sl_resolve_storage(Compiler * v_self, size_t v_n);
static ty_Type sl_vector_element(Bytes v_key);
static ty_Type sl_slice_type(const Compiler * v_self, ty_Type v_t);
static ty_ResultSlot sl_result_slot(const Compiler * v_self, Bytes v_value, Bytes v_error);
static void sl_append_result(Compiler * v_self, size_t v_n, size_t v_ordinal);
static void sl_specialize(Compiler * v_self, size_t v_n);
static void sl_header_node(Compiler * v_self, ty_NodeKind v_kind, size_t v_site, size_t v_start, Bytes v_name);
static bool sl_lambda_function(const Compiler * v_self, size_t v_d);
static size_t sl_lambda_arity(const Compiler * v_self, size_t v_id);
static void sl_lambda_parameter(Compiler * v_self, size_t v_param, ty_Type v_t);
static void sl_lambda_body(Compiler * v_self, size_t v_site, size_t v_first);
static size_t sl_checked_node(const Compiler * v_self, size_t v_n);
static void sl_bind_lambda(Compiler * v_self, size_t v_id);
static void sl_restore_lambda(Compiler * v_self, size_t v_id);
static void sl_bind_inline_input(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_target, size_t v_ref, size_t v_param, bool v_first);
static void sl_infer_lambda(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_id);
static void sl_lift_lambda(Compiler * v_self, size_t v_id, ty_Type v_want);
static Bytes sl_library_key(Bytes v_name);
static void sl_library_native(Compiler * v_self, Bytes v_owner, size_t v_mask, Bytes v_result, Bytes v_args, Bytes v_name);
static void sl_library_service(Compiler * v_self, Bytes v_owner, size_t v_mask, Bytes v_result, Bytes v_args, Bytes v_name);
static void sl_library_services(Compiler * v_self);
static void sl_resolve_library_call(Compiler * v_self, size_t v_node);
static void sl_parse_source(Compiler * v_self, Bytes v_src);
static void sl_parse_stdin_unit(Compiler * v_self);
static void sl_no_imports(Compiler * v_self);
static Bytes sl_entry_directory(Bytes v_entry);
static Bytes sl_root_child(Bytes v_dir, Bytes v_name);
static Bytes sl_standard_directory(const Compiler * v_self);
static bool sl_standard_import(const Compiler * v_self, size_t v_item);
static void sl_read_module(Compiler * v_self, Bytes v_path, size_t v_site, bool v_standard);
static bool sl_under_root(Bytes v_dir, Bytes v_path);
static void sl_visit_module(Compiler * v_self, Bytes v_path, size_t v_item);
static void sl_import_path(Compiler * v_self, size_t v_item, Buffer v_name);
static void sl_collect_declarations(Compiler * v_self);
static void sl_load_entry(Compiler * v_self);
static void sl_load_core_file(Compiler * v_self);
static void sl_load_imports(Compiler * v_self);
static size_t sl_code_offset(const Compiler * v_self);
static void sl_code_preamble(Compiler * v_self);
static void sl_code_complete(Compiler * v_self);
static void sl_code_part(Compiler * v_self, size_t v_d, size_t v_start);
static void sl_write_module_map(const Compiler * v_self, Buffer v_dst);
static void sl_mapped_program(Compiler * v_self);
static ty_Lookahead sl_scan_one(Bytes v_src, size_t v_start, bool v_newline);
static ty_Lookahead sl_look(Bytes v_src, size_t v_start);
static void sl_set_current(Parser * v_self, ty_Lookahead v_t);
static void sl_start_parser(Parser * v_self);
static void sl_fail(Parser * v_self, Bytes v_expected);
static size_t sl_parser_limit(void);
static void sl_enter(Parser * v_self);
static void sl_leave(Parser * v_self);
static bool sl_at(const Parser * v_self, Bytes v_s);
static bool sl_follows(const Parser * v_self, ty_Lookahead v_t, Bytes v_s);
static bool sl_ahead(const Parser * v_self, Bytes v_s);
static bool sl_after_brackets(const Parser * v_self, Bytes v_s);
static bool sl_kind(const Parser * v_self, Bytes v_s);
static bool sl_last_is(const Parser * v_self, Bytes v_name);
static bool sl_line_break(const Parser * v_self);
static bool sl_wrapped(const Parser * v_self);
static void sl_set_wrap(Parser * v_self, bool v_value);
static size_t sl_remaining(const Parser * v_self);
static Mark sl_mark(const Parser * v_self);
static void sl_advance(Parser * v_self);
static void sl_record_node(Parser * v_self, Bytes v_event, Bytes v_name, size_t v_start, size_t v_end, size_t v_count);
static void sl_leaf(Parser * v_self, Bytes v_name);
static void sl_finish(Parser * v_self, Mark v_m, Bytes v_name);
static size_t sl_first_leaf(const Compiler * v_self, size_t v_id);
static size_t sl_signature_end(const Compiler * v_self, size_t v_id);
static bool sl_same_declaration(const Compiler * v_self, const Compiler * v_prior, size_t v_id, size_t v_previous, bool v_signature);
static bool sl_same_imports(const Compiler * v_self, const Compiler * v_prior);
static bool sl_template_signature(const Compiler * v_self, size_t v_d);
static bool sl_same_headers(const Compiler * v_self, const Compiler * v_prior);
static bool sl_plain_call(const Compiler * v_self, size_t v_n);
static bool sl_needs_binding_pass(const Compiler * v_self, size_t v_id);
static void sl_reuse_definitions(Compiler * v_self);
static void sl_prepare_bodies(Compiler * v_self, size_t v_program);
static void sl_begin_reuse(Compiler * v_self);
static Bytes sl_cached(const Compiler * v_self, size_t v_id);
static ty_CallEdges sl_call_edges(size_t v_n);
static void sl_add_edge(ty_CallEdges v_graph, size_t v_from, size_t v_to);
static void sl_finish_order(ty_CallEdges v_graph, Words v_seen, Words v_stack, Words v_order, size_t v_start);
static ty_CallEdges sl_copy_heads(ty_CallEdges v_graph);
static void sl_mark_cycles(ty_CallEdges v_graph, ty_CallEdges v_reverse, Words v_guarded);
static void sl_connect_providers(const Compiler * v_self, size_t v_file, Words v_indices, ty_CallEdges v_graph, ty_CallEdges v_reverse);
static Words sl_recursive_functions(const Compiler * v_self, size_t v_file, bool v_closed);
static void sl_recursion_wrapper(Compiler * v_self, size_t v_id);
static void sl_forward_args(Compiler * v_self, size_t v_params, bool v_declare_types);
static void sl_emit_guards(Compiler * v_self, size_t v_file, bool v_closed);
static bool sl_slot_result(const Compiler * v_self);
static void sl_set_slot_result(Compiler * v_self, bool v_on);
static bool sl_stream_consumer(const Compiler * v_self, size_t v_id, size_t v_params);
static void sl_fuse_filter(Compiler * v_self, size_t v_id);
static void sl_resolve_filter(Compiler * v_self, size_t v_id, size_t v_params);
static void sl_restore_filters(Compiler * v_self);
static void sl_index_declaration(Compiler * v_self, size_t v_d);
static void sl_index_declarations(Compiler * v_self, size_t v_program);
static size_t sl_declaration_id(const Compiler * v_self, Bytes v_name, bool v_types);
static void sl_declare(Compiler * v_self, Bytes v_name, Bytes v_result, bool v_receiver);
static void sl_parameter(Compiler * v_self, Bytes v_key);
static void sl_declare_function(Compiler * v_self, Bytes v_name, ty_Type v_result, bool v_receiver);
static void sl_add_parameter(Compiler * v_self, ty_Type v_ty);
static size_t sl_find_signature(const Compiler * v_self, Bytes v_name);
static void sl_service(Compiler * v_self, size_t v_mask, Bytes v_result, Bytes v_args, Bytes v_names);
static size_t sl_service_mask(const Compiler * v_self, Bytes v_name);
static ty_Type sl_return_type(const Compiler * v_self, Bytes v_name);
static bool sl_has_self(const Compiler * v_self, Bytes v_name);
static size_t sl_arg_count(const Compiler * v_self, Bytes v_name);
static ty_Type sl_argument_type(const Compiler * v_self, Bytes v_name, size_t v_i);
static size_t sl_local_count(const Compiler * v_self);
static Bytes sl_local_name(const Compiler * v_self, size_t v_i);
static void sl_bind_local(Compiler * v_self, Bytes v_name, ty_Type v_ty, bool v_can_write);
static void sl_rewind_locals(Compiler * v_self, size_t v_count);
static size_t sl_find_local(const Compiler * v_self, Bytes v_name);
static ty_Type sl_binding_type(const Compiler * v_self, Bytes v_name);
static bool sl_writable(const Compiler * v_self, Bytes v_name);
static size_t sl_lookup(const Compiler * v_self, size_t v_file, Bytes v_name, bool v_types);
static void sl_add_binding(Compiler * v_self, size_t v_file, Bytes v_name, bool v_types, size_t v_decl);
static void sl_qualify(Compiler * v_self, size_t v_n, size_t v_owner);
static WordMap sl_match_cases(const Compiler * v_self, size_t v_id, size_t v_d);
static size_t sl_claim_case(WordMap v_cases, Bytes v_name);
static size_t sl_case_index(const Compiler * v_self, size_t v_d, Bytes v_name);
static size_t sl_case_owner(const Compiler * v_self, size_t v_n);
static void sl_check_readings(Compiler * v_self, size_t v_program);
static void sl_check_reading(Compiler * v_self, size_t v_id, WordMap v_cases);
static void sl_check_payload_name(Compiler * v_self, size_t v_arm, WordMap v_cases);
static void sl_check_chain(Compiler * v_self, size_t v_id);
static void sl_check_implication(Compiler * v_self, size_t v_id);
static bool sl_parenthesized(const Compiler * v_self, size_t v_id, size_t v_index);
static void sl_check_payload(Compiler * v_self, size_t v_arm, ty_Type v_payload);
static void sl_store_node(Compiler * v_self, Bytes v_name, size_t v_start, size_t v_end, size_t v_count);
static void sl_pipe_arguments(Compiler * v_self, size_t v_count);
static void sl_append_node(Compiler * v_self, ty_NodeKind v_kind, size_t v_start, size_t v_end, size_t v_count);
static bool sl_compiler_mode(const Compiler * v_self);
static bool sl_wasm_mode(const Compiler * v_self);
static bool sl_index_mode(const Compiler * v_self);
static bool sl_small_target(const Compiler * v_self);
static size_t sl_record_limit(const Compiler * v_self);
static size_t sl_root(const Compiler * v_self);
static size_t sl_module_count(const Compiler * v_self);
static size_t sl_module_root(const Compiler * v_self, size_t v_file);
static Bytes sl_node_source(const Compiler * v_self, size_t v_file);
static void sl_check_node(const Compiler * v_self, size_t v_n);
static ty_NodeKind sl_node_kind(const Compiler * v_self, size_t v_n);
static bool sl_same_kind(ty_NodeKind v_a, ty_NodeKind v_b);
static bool sl_same_type(ty_Type v_a, ty_Type v_b);
static Bytes sl_tag(const Compiler * v_self, size_t v_n);
static size_t sl_arity(const Compiler * v_self, size_t v_n);
static size_t sl_child(const Compiler * v_self, size_t v_n, size_t v_i);
static size_t sl_module_of(const Compiler * v_self, size_t v_n);
static size_t sl_use_target(const Compiler * v_self, size_t v_n);
static size_t sl_outer_start(const Compiler * v_self, size_t v_n);
static bool sl_is_public(const Compiler * v_self, size_t v_n);
static bool sl_private_constructor(const Compiler * v_self, size_t v_n);
static bool sl_hidden_fields(const Compiler * v_self, size_t v_n);
static size_t sl_source_start(const Compiler * v_self, size_t v_n);
static size_t sl_source_end(const Compiler * v_self, size_t v_n);
static Bytes sl_original(const Compiler * v_self, size_t v_n);
static Bytes sl_text(const Compiler * v_self, size_t v_n);
static void sl_rename_node(Compiler * v_self, size_t v_n, Bytes v_name);
static size_t sl_generic_count(const Compiler * v_self);
static size_t sl_generic_at(const Compiler * v_self, size_t v_i);
static void sl_set_fact(Compiler * v_self, size_t v_n, ty_NodeFact v_fact);
static ty_NodeFact sl_node_fact(const Compiler * v_self, size_t v_n);
static void sl_note_number(Compiler * v_self, size_t v_n, size_t v_value);
static size_t sl_number_of(const Compiler * v_self, size_t v_n);
static void sl_set_receiver(Compiler * v_self, size_t v_n, bool v_implicit);
static bool sl_uses_receiver(const Compiler * v_self, size_t v_n);
static void sl_section(Compiler * v_self, size_t v_n);
static size_t sl_relative_id(const Compiler * v_self, size_t v_n);
static void sl_write(Compiler * v_self, Bytes v_text);
static void sl_write_real(Compiler * v_self, size_t v_id);
static Bytes sl_record_temp_name(size_t v_n);
static void sl_infer_pattern(Compiler * v_self, size_t v_site, size_t v_pattern, ty_Type v_actual, size_t v_source);
static void sl_infer_projected(Compiler * v_self, size_t v_site, size_t v_pattern, ty_Type v_actual, size_t v_source, size_t v_projection);
static bool sl_unbound(const Compiler * v_self, size_t v_site, size_t v_pattern);
static Bytes sl_call_name(const Compiler * v_self, size_t v_site);
static bool sl_mentions(const Compiler * v_self, size_t v_pattern, Bytes v_name);
static size_t sl_record_priority(const Compiler * v_self, size_t v_id, size_t v_d, size_t v_pattern, size_t v_result);
static size_t sl_function_priority(const Compiler * v_self, size_t v_id, size_t v_d);
static size_t sl_priority(const Compiler * v_self, size_t v_id);
static size_t sl_projected_priority(const Compiler * v_self, size_t v_id, size_t v_pattern, size_t v_result);
static void sl_guide_constructor(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_arg);
static size_t sl_record_template(const Compiler * v_self, size_t v_id);
static void sl_share_fields(Compiler * v_self, size_t v_first, size_t v_peer, size_t v_d, size_t v_pass);
static void sl_share_arguments(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_first);
static void sl_infer_provider(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_arg, size_t v_target);
static bool sl_copy_argument(const Compiler * v_self, size_t v_d, size_t v_pattern, size_t v_arg);
static void sl_infer_argument(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_arg, size_t v_pass, ty_NodeKind v_mode);
static void sl_infer_function(Compiler * v_self, size_t v_site, size_t v_d, ty_Type v_want);
static void sl_infer_data(Compiler * v_self, size_t v_site, size_t v_d, size_t v_variant, ty_Type v_want);
static void sl_concrete_argument(Compiler * v_self, size_t v_arg, ty_Type v_t, Bytes v_name, size_t v_index);
static void sl_check_generic(Compiler * v_self, size_t v_site, ty_Type v_want);
static void sl_emit_generic_case(Compiler * v_self, size_t v_id);
static ty_IntegerSpec sl_integer_spec(ty_Type v_t, bool v_small);
static bool sl_integer_type(ty_Type v_t);
static bool sl_signed_integer(ty_Type v_t);
static bool sl_integer_output(Bytes v_name);
static bool sl_integer_primitive(Bytes v_name);
static bool sl_arithmetic_type(const Compiler * v_self, ty_Type v_t);
static bool sl_whole_number(const Compiler * v_self, ty_Type v_t);
static void sl_check_literal(Compiler * v_self, size_t v_id, ty_Type v_t, bool v_negative);
static void sl_check_minus(Compiler * v_self, size_t v_id, ty_Type v_want);
static void sl_check_integer_argument(Compiler * v_self, size_t v_arg, Bytes v_name);
static void sl_check_conversion(Compiler * v_self, size_t v_id);
static void sl_emit_integer_literal(Compiler * v_self, size_t v_id, bool v_negative);
static bool sl_integer_mode(Bytes v_op);
static bool sl_fallible_integer(const Compiler * v_self, size_t v_id);
static void sl_check_integer_mode(Compiler * v_self, size_t v_id, ty_Type v_want);
static void sl_emit_integer_mode(Compiler * v_self, size_t v_id);
static bool sl_shift(Bytes v_op);
static bool sl_bitwise(Bytes v_op);
static bool sl_machine_op(Bytes v_op);
static bool sl_is_shift(const Compiler * v_self, size_t v_id);
static void sl_check_bitwise(Compiler * v_self, size_t v_id, ty_Type v_want);
static void sl_check_complement(Compiler * v_self, size_t v_id, ty_Type v_want);
static void sl_emit_bitwise(Compiler * v_self, size_t v_id);
static void sl_emit_integer_op(Compiler * v_self, size_t v_id);
static void sl_emit_integer_call(Compiler * v_self, size_t v_id);
static ty_NodeId sl_child_at(const Compiler * v_self, ty_NodeId v_parent, ty_ChildIndex v_index);
static ty_Span sl_source_span(const Compiler * v_self, ty_NodeId v_node);
static void sl_report(Compiler * v_self, ty_Span v_span, Bytes v_code, Bytes v_message, Bytes v_expected, Bytes v_actual, Bytes v_callee, size_t v_argument);
static size_t sl_first_declaration(const Compiler * v_self);
static size_t sl_scan_declarations(const Compiler * v_self, Bytes v_name, bool v_types);
static ty_0G1 sl_function_id(const Compiler * v_self, Bytes v_name);
static bool sl_core_type(ty_Type v_t);
static bool sl_core_callable(ty_Type v_t);
static void sl_bind_symbol(Compiler * v_self, size_t v_file, size_t v_d, size_t v_site, size_t v_parent);
static void sl_import_symbols(Compiler * v_self, size_t v_file, size_t v_id);
static void sl_resolve_type(Compiler * v_self, size_t v_d, size_t v_node, bool v_published);
static void sl_resolve_value(Compiler * v_self, size_t v_node, ty_NodeKind v_k);
static void sl_resolve_bare(Compiler * v_self, size_t v_id);
static bool sl_local_function(const Compiler * v_self, size_t v_d, size_t v_id);
static void sl_resolve_calls(Compiler * v_self, size_t v_d, size_t v_id, size_t v_params);
static size_t sl_claimed(const Compiler * v_self, size_t v_n, Bytes v_word, bool v_inside);
static size_t sl_introduced(const Compiler * v_self, size_t v_n, Bytes v_word);
static bool sl_visible(const Compiler * v_self, size_t v_file, Bytes v_name);
static void sl_check_claims(Compiler * v_self, size_t v_d);
static void sl_unclear(Compiler * v_self, size_t v_site, Bytes v_message);
static void sl_resolve_references(Compiler * v_self, size_t v_d);
static void sl_bind_modules(Compiler * v_self);
static void sl_resolve_modules(Compiler * v_self);
static Bytes sl_kind_name(ty_NodeKind v_k);
static bool sl_is_kind(const Compiler * v_self, size_t v_n, ty_NodeKind v_k);
static bool sl_proof_only(ty_NodeKind v_k);
static ty_NodeKind sl_parse_kind(Bytes v_name);
static bool sl_storage_type(ty_Type v_t);
static bool sl_scoped_type(const Compiler * v_self, ty_Type v_t);
static bool sl_named_call(const Compiler * v_self, size_t v_id, Bytes v_name);
static bool sl_owner_result(const Compiler * v_self, ty_Type v_t);
static void sl_take_owner(Compiler * v_self, size_t v_value, ty_Type v_want);
static bool sl_generic_call(const Compiler * v_self, size_t v_id);
static void sl_check_init(Compiler * v_self, size_t v_value, bool v_changing, ty_Type v_want);
static void sl_check_scoped_operand(Compiler * v_self, size_t v_id, ty_Type v_actual, ty_Type v_want);
static bool sl_mutating_method(const Compiler * v_self, size_t v_id);
static bool sl_guard_reads(ty_AccessGuard v_guard);
static void sl_forbid_access(Compiler * v_self, size_t v_id, size_t v_loan, ty_AccessGuard v_guard);
static bool sl_binds_name(const Compiler * v_self, size_t v_id, Bytes v_name);
static void sl_check_transfers(Compiler * v_self, size_t v_scope, size_t v_slot, size_t v_expr, bool v_binding);
static size_t sl_view_source(const Compiler * v_self, size_t v_id);
static size_t sl_last_read(const Compiler * v_self, size_t v_id, Bytes v_name);
static bool sl_read_in_body(const Compiler * v_self, size_t v_id, Bytes v_name);
static bool sl_reborrows(const Compiler * v_self, size_t v_id, Bytes v_name);
static bool sl_repeats(const Compiler * v_self, size_t v_id, Bytes v_name);
static void sl_protect_view(Compiler * v_self, size_t v_scope, size_t v_from, size_t v_view, size_t v_source);
static void sl_protect_last(Compiler * v_self, size_t v_id, size_t v_view, size_t v_source);
static void sl_check_lifetime(Compiler * v_self, size_t v_scope, size_t v_slot);
static bool sl_writes_receiver(const Compiler * v_self, size_t v_id);
static bool sl_borrowed_receiver(const Compiler * v_self, size_t v_id);
static void sl_check_owners(Compiler * v_self, size_t v_id);
static bool sl_independent(ty_Type v_t);
static bool sl_scratch_value(const Compiler * v_self, ty_Type v_t);
static void sl_check_scratch(Compiler * v_self, size_t v_id);
static void sl_drop_to(Compiler * v_self, size_t v_base, bool v_jump);
static void sl_emit_scoped_block(Compiler * v_self, size_t v_id);
static bool sl_shareable(const Compiler * v_self, ty_Type v_t, size_t v_d);
static bool sl_chunk_fold(Bytes v_n);
static bool sl_parallel_fold(Bytes v_n);
static size_t sl_fold_effects(Bytes v_n);
static void sl_check_worker(Compiler * v_self, size_t v_visitor, size_t v_site, bool v_filter);
static void sl_check_copies(Compiler * v_self, size_t v_id);
static void sl_check_fold(Compiler * v_self, size_t v_id);
static void sl_emit_visitors(Compiler * v_self, size_t v_program);
static void sl_emit_fold(Compiler * v_self, size_t v_id);
static bool sl_writable_group(const Compiler * v_self, size_t v_g);
static bool sl_writes_slots(const Compiler * v_self, size_t v_d);
static bool sl_copies_back(const Compiler * v_self, size_t v_params);
static bool sl_mutable_arg(const Compiler * v_self, ty_0G1 v_d, size_t v_index);
static void sl_check_place(Compiler * v_self, size_t v_id, ty_Type v_want, Bytes v_callee, size_t v_position);
static size_t sl_path_parts(const Compiler * v_self, size_t v_id);
static size_t sl_projection_parts(size_t v_base);
static Bytes sl_part(const Compiler * v_self, size_t v_id, size_t v_total, size_t v_index);
static bool sl_indexed_path(const Compiler * v_self, size_t v_id);
static size_t sl_loan_source(const Compiler * v_self, size_t v_id);
static Bytes sl_place_root(const Compiler * v_self, size_t v_id);
static bool sl_overlaps(const Compiler * v_self, size_t v_left, size_t v_right);
static void sl_check_disjoint(Compiler * v_self, size_t v_loan, size_t v_id);
static void sl_write_place(Compiler * v_self, size_t v_id);
static void sl_write_path(Compiler * v_self, size_t v_id);
static bool sl_has_return(const Compiler * v_self, size_t v_id);
static void sl_write_back(Compiler * v_self, size_t v_params);
static bool sl_unit_success(const Compiler * v_self, size_t v_id);
static bool sl_needs_steps(const Compiler * v_self, size_t v_id);
static void sl_prepared(Compiler * v_self, size_t v_id);
static void sl_prepare_operand(Compiler * v_self, size_t v_id, size_t v_i);
static void sl_choose_value(Compiler * v_self, size_t v_id, size_t v_index);
static void sl_prepare_choice(Compiler * v_self, size_t v_id, ty_NodeKind v_k);
static void sl_prepare_try(Compiler * v_self, size_t v_id);
static void sl_prepare(Compiler * v_self, size_t v_id);
static bool sl_owns_fields(const Compiler * v_self, size_t v_d);
static bool sl_record_owner(const Compiler * v_self, ty_Type v_t);
static bool sl_owner_pattern(const Compiler * v_self, size_t v_d, size_t v_ref);
static void sl_mark_owning_records(Compiler * v_self, size_t v_file);
static bool sl_owner_constructor(const Compiler * v_self, size_t v_id);
static bool sl_record_loan(ty_Type v_t);
static void sl_write_drop(Compiler * v_self, ty_Type v_t);
static void sl_emit_move(Compiler * v_self, size_t v_id);
static void sl_emit_record_owner(Compiler * v_self, size_t v_d);
static size_t sl_record_end(const Compiler * v_self, size_t v_d);
static size_t sl_layout_end(const Compiler * v_self, size_t v_d);
static void sl_record_header(Compiler * v_self, size_t v_d);
static void sl_field_access(Compiler * v_self, size_t v_d, size_t v_field, bool v_writing);
static void sl_check_named_path(Compiler * v_self, size_t v_id);
static void sl_check_field(Compiler * v_self, size_t v_id, bool v_nested);
static Bytes sl_field_format(const Compiler * v_self, size_t v_id, bool v_nested);
static void sl_open_layout(Compiler * v_self, ty_Type v_t, bool v_named);
static void sl_close_layout(Compiler * v_self, ty_Type v_t, bool v_named);
static void sl_emit_record(Compiler * v_self, size_t v_d, bool v_named);
static void sl_emit_record_constructor(Compiler * v_self, size_t v_d);
static size_t sl_dependency_of(const Compiler * v_self, size_t v_d, size_t v_i);
static size_t sl_blocked_by(const Compiler * v_self, size_t v_d);
static void sl_measure_layout(Compiler * v_self, size_t v_d);
static void sl_emit_layouts(Compiler * v_self, size_t v_file);
static bool sl_result_key(ty_Type v_t);
static bool sl_result_case(Bytes v_name);
static void sl_instance_header(Compiler * v_self, size_t v_d);
static bool sl_needs_context(const Compiler * v_self, size_t v_id);
static void sl_check_constructor(Compiler * v_self, size_t v_id, ty_Type v_t);
static void sl_guide_try(Compiler * v_self, size_t v_input, ty_Type v_want, ty_Type v_result);
static void sl_check_try(Compiler * v_self, size_t v_id, ty_Type v_want);
static void sl_emit_constructor(Compiler * v_self, size_t v_id);
static void sl_host_services(Compiler * v_self);
static bool sl_has_request(const Compiler * v_self);
static bool sl_state_type(const Compiler * v_self, ty_Type v_t);
static bool sl_hosted(const Compiler * v_self);
static bool sl_context_type(ty_Type v_t);
static bool sl_state_field(const Compiler * v_self, size_t v_n);
static void sl_host_member(Compiler * v_self, size_t v_id, Bytes v_record, Bytes v_field, ty_Type v_ty);
static bool sl_tree_entry(const Compiler * v_self, Bytes v_name, ty_Type v_context, ty_Type v_last);
static void sl_check_host(Compiler * v_self, size_t v_id);
static void sl_check_state_field(Compiler * v_self, size_t v_n, bool v_writing);
static void sl_check_table(Compiler * v_self, size_t v_n, bool v_writing);
static void sl_check_state_handle(Compiler * v_self, size_t v_id, Bytes v_callee, size_t v_argument);
static void sl_check_slot(Compiler * v_self, size_t v_id);
static void sl_check_table_index(Compiler * v_self, size_t v_table, size_t v_id);
static void sl_check_store(Compiler * v_self, size_t v_id);
static void sl_emit_store(Compiler * v_self, size_t v_id);
static void sl_emit_state(Compiler * v_self);
static bool sl_cursor_helper(Bytes v_name);
static void sl_mark_next_pair(Compiler * v_self, size_t v_cursor, size_t v_one, Bytes v_name);
static void sl_mark_next(Compiler * v_self, size_t v_id, Bytes v_name);
static void sl_mark_next_body(Compiler * v_self, size_t v_id, Bytes v_index);
static void sl_mark_successors(Compiler * v_self, size_t v_id);
static void sl_mark_counters(Compiler * v_self, size_t v_block, size_t v_loop);
static bool sl_starts_at_zero(const Compiler * v_self, size_t v_id);
static bool sl_zero(const Compiler * v_self, size_t v_id);
static void sl_mark_counter(Compiler * v_self, size_t v_block, size_t v_first, size_t v_loop, Bytes v_name);
static size_t sl_writes_of(const Compiler * v_self, size_t v_id, Bytes v_name);
static void sl_mark_step(Compiler * v_self, size_t v_id, Bytes v_name);
static bool sl_marked_one(const Compiler * v_self, size_t v_id);
static bool sl_proven_next(const Compiler * v_self, size_t v_id);
static bool sl_scalar(const Compiler * v_self, ty_Type v_t);
static bool sl_host_type(ty_Type v_t);
static bool sl_resource(ty_Type v_t);
static bool sl_nominal_name(const Compiler * v_self, ty_Type v_t);
static size_t sl_type_id(const Compiler * v_self, ty_Type v_t);
static size_t sl_sum_id(const Compiler * v_self, ty_Type v_t);
static Bytes sl_variant_name(const Compiler * v_self, size_t v_d, size_t v_i);
static size_t sl_label_count(const Compiler * v_self, size_t v_pattern);
static size_t sl_arm_label(const Compiler * v_self, size_t v_pattern, size_t v_i);
static Bytes sl_arm_name(const Compiler * v_self, size_t v_d, size_t v_label);
static ty_Type sl_member_type(const Compiler * v_self, size_t v_d, size_t v_i);
static size_t sl_variant_index(const Compiler * v_self, size_t v_d, Bytes v_name);
static void sl_sum_header(Compiler * v_self, size_t v_d);
static bool sl_empty_variant(const Compiler * v_self, Bytes v_name);
static size_t sl_arm_body(const Compiler * v_self, size_t v_arm);
static size_t sl_arm_tail(const Compiler * v_self, size_t v_body);
static bool sl_arm_exit(ty_NodeKind v_k);
static ty_ArmOrder sl_leading_arm(const Compiler * v_self, size_t v_id);
static void sl_check_local_arm(Compiler * v_self, size_t v_arm, ty_Type v_want);
static void sl_check_match(Compiler * v_self, size_t v_id, ty_Type v_result, bool v_local);
static void sl_write_type(Compiler * v_self, ty_Type v_t);
static void sl_emit_sum(Compiler * v_self, size_t v_d, bool v_named);
static void sl_emit_local_arm(Compiler * v_self, size_t v_arm, size_t v_target);
static void sl_emit_match(Compiler * v_self, size_t v_id, ty_Type v_result);
static SlopVec sl_collect_templates(const Compiler * v_self);
static size_t sl_type_code(ty_Type v_t);
static ty_TypeInfo sl_type_info(ty_Type v_t);
static Bytes sl_type_key(ty_Type v_t);
static bool sl_same_form(ty_Type v_a, ty_Type v_b);
static ty_Type sl_parse_type(Bytes v_key);
static ty_Type sl_named_type(Bytes v_key);
static ty_Type sl_type_at(const Compiler * v_self, size_t v_node);
static ty_Type sl_child_type(const Compiler * v_self, size_t v_d, size_t v_i);
static size_t sl_fact_code(ty_NodeFact v_f);
static bool sl_is_fact(const Compiler * v_self, size_t v_id, ty_NodeFact v_f);
static ty_Type sl_inferred_type(const Compiler * v_self, size_t v_id);
static void sl_annotate(Compiler * v_self, size_t v_id, ty_Type v_t);
static bool sl_vector(ty_Type v_t);
static bool sl_vector_view(ty_Type v_t);
static bool sl_vector_loan(ty_Type v_t);
static bool sl_slice_loan(ty_Type v_t);
static bool sl_owner(const Compiler * v_self, ty_Type v_t);
static bool sl_view_type(ty_Type v_t);
static ty_Type sl_element(ty_Type v_t);
static bool sl_vector_application(const Compiler * v_self, size_t v_n);
static bool sl_vector_new(const Compiler * v_self, size_t v_id);
static void sl_resolve_vector(Compiler * v_self, size_t v_n);
static void sl_note_vector_element(Compiler * v_self, ty_Type v_t, size_t v_item);
static void sl_check_vector_new(Compiler * v_self, size_t v_id);
static bool sl_function_field(const Compiler * v_self, ty_Type v_t, Bytes v_name);
static void sl_check_method(Compiler * v_self, size_t v_id);
static size_t sl_method_effects(const Compiler * v_self, size_t v_id);
static void sl_emit_vector_new(Compiler * v_self, size_t v_id);
static bool sl_slot_method(const Compiler * v_self, size_t v_id);
static void sl_write_slot_path(Compiler * v_self, size_t v_id);
static void sl_prepare_slot(Compiler * v_self, size_t v_id);
static void sl_emit_method(Compiler * v_self, size_t v_id);
static void sl_emit_vector_read(Compiler * v_self, size_t v_id);
static void sl_check_slice(Compiler * v_self, size_t v_id);
static void sl_check_slice_argument(Compiler * v_self, size_t v_id, ty_Type v_want, Bytes v_name, size_t v_index);
static ty_Type sl_writable_slice(const Compiler * v_self, ty_Type v_t);
static bool sl_lent_range(const Compiler * v_self, size_t v_id);
static void sl_check_slice_loan(Compiler * v_self, size_t v_id, ty_Type v_want, Bytes v_name, size_t v_index);
static bool sl_written_bytes(const Compiler * v_self, size_t v_id);
static bool sl_lends_bytes(ty_Type v_t);
static bool sl_keeps_no_bytes(const Compiler * v_self, ty_0G1 v_decl, Bytes v_name);
static void sl_check_written_bytes(Compiler * v_self, size_t v_id, ty_0G1 v_decl, Bytes v_name, size_t v_index);
static ty_Type sl_lent_type(ty_Type v_t);
static void sl_emit_slice_loan(Compiler * v_self, size_t v_id);
static void sl_emit_slice(Compiler * v_self, size_t v_id);
static bool sl_letter(uint8_t v_c) {
(void)v_c;
return sl_contains(SL_BYTES("_abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"), v_c);
}
static bool sl_digit(uint8_t v_c) {
(void)v_c;
return sl_contains(SL_BYTES("0123456789"), v_c);
}
static bool sl_keyword(Bytes v_w) {
(void)v_w;
return (((((((((((((((((((((((((equal(v_w, SL_BYTES("fn")) || equal(v_w, SL_BYTES("type"))) || equal(v_w, SL_BYTES("let"))) || equal(v_w, SL_BYTES("mut"))) || equal(v_w, SL_BYTES("in"))) || equal(v_w, SL_BYTES("if"))) || equal(v_w, SL_BYTES("then"))) || equal(v_w, SL_BYTES("else"))) || equal(v_w, SL_BYTES("match"))) || equal(v_w, SL_BYTES("while"))) || equal(v_w, SL_BYTES("for"))) || equal(v_w, SL_BYTES("true"))) || equal(v_w, SL_BYTES("false"))) || equal(v_w, SL_BYTES("requires"))) || equal(v_w, SL_BYTES("ensures"))) || equal(v_w, SL_BYTES("invariant"))) || equal(v_w, SL_BYTES("decreases"))) || equal(v_w, SL_BYTES("prove"))) || equal(v_w, SL_BYTES("ghost"))) || equal(v_w, SL_BYTES("where"))) || equal(v_w, SL_BYTES("pub"))) || equal(v_w, SL_BYTES("use"))) || equal(v_w, SL_BYTES("move"))) || equal(v_w, SL_BYTES("return"))) || equal(v_w, SL_BYTES("break"))) || equal(v_w, SL_BYTES("continue")));
}
static Token sl_word(Bytes v_src, size_t v_i) {
(void)v_src;
(void)v_i;
size_t v_j = add(v_i, ((size_t)1));
(void)v_j;
while (((v_j<v_src.len) && (sl_letter(at(v_src, v_j)) || sl_digit(at(v_src, v_j))))) {
size_t before = sub(v_src.len, v_j);
v_j = add(v_j, ((size_t)1));
progress(v_src.len, before, v_j);
}
return (sl_keyword(slice(v_src, v_i, v_j)) ? sl_Keyword(v_j) : sl_Name(v_j));
}
static bool sl_has_exponent(Bytes v_src, size_t v_i) {
(void)v_src;
(void)v_i;
size_t t_21;
size_t t_52;
return ((sl_contains(SL_BYTES("eE"), at(v_src, v_i)) && (t_21 = add(v_i, ((size_t)1)), (t_21<v_src.len))) && (sl_digit(at(v_src, add(v_i, ((size_t)1)))) || ((sl_contains(SL_BYTES("+-"), at(v_src, add(v_i, ((size_t)1)))) && (t_52 = add(v_i, ((size_t)2)), (t_52<v_src.len))) && sl_digit(at(v_src, add(v_i, ((size_t)2)))))));
}
static Token sl_exponent(Bytes v_src, size_t v_i) {
(void)v_src;
(void)v_i;
size_t t_14;
size_t v_j = (((t_14 = add(v_i, ((size_t)1)), (t_14<v_src.len)) && sl_contains(SL_BYTES("+-"), at(v_src, add(v_i, ((size_t)1))))) ? add(v_i, ((size_t)2)) : add(v_i, ((size_t)1)));
(void)v_j;
while (((v_j<v_src.len) && sl_digit(at(v_src, v_j)))) {
size_t before = sub(v_src.len, v_j);
v_j = add(v_j, ((size_t)1));
progress(v_src.len, before, v_j);
}
return sl_Real(v_j);
}
static Token sl_fraction(Bytes v_src, size_t v_i) {
(void)v_src;
(void)v_i;
size_t v_j = add(v_i, ((size_t)1));
(void)v_j;
while (((v_j<v_src.len) && sl_digit(at(v_src, v_j)))) {
size_t before = sub(v_src.len, v_j);
v_j = add(v_j, ((size_t)1));
progress(v_src.len, before, v_j);
}
return (((v_j<v_src.len) && sl_has_exponent(v_src, v_j)) ? sl_exponent(v_src, v_j) : sl_Real(v_j));
}
static Token sl_number(Bytes v_src, size_t v_i) {
(void)v_src;
(void)v_i;
size_t t_64;
size_t v_j = add(v_i, ((size_t)1));
(void)v_j;
while (((v_j<v_src.len) && sl_digit(at(v_src, v_j)))) {
size_t before = sub(v_src.len, v_j);
v_j = add(v_j, ((size_t)1));
progress(v_src.len, before, v_j);
}
return (((((v_j<v_src.len) && sl_contains(SL_BYTES("."), at(v_src, v_j))) && (t_64 = add(v_j, ((size_t)1)), (t_64<v_src.len))) && sl_digit(at(v_src, add(v_j, ((size_t)1))))) ? sl_fraction(v_src, add(v_j, ((size_t)1))) : (((v_j<v_src.len) && sl_has_exponent(v_src, v_j)) ? sl_exponent(v_src, v_j) : sl_Integer(v_j)));
}
static Token sl_space(Bytes v_src, size_t v_i) {
(void)v_src;
(void)v_i;
size_t v_j = add(v_i, ((size_t)1));
(void)v_j;
while (((v_j<v_src.len) && sl_contains(SL_BYTES(" \t"), at(v_src, v_j)))) {
size_t before = sub(v_src.len, v_j);
v_j = add(v_j, ((size_t)1));
progress(v_src.len, before, v_j);
}
return sl_Space(v_j);
}
static Token sl_comment(Bytes v_src, size_t v_i) {
(void)v_src;
(void)v_i;
size_t v_j = add(v_i, ((size_t)2));
(void)v_j;
while (((v_j<v_src.len) && (!sl_contains(SL_BYTES("\r\n"), at(v_src, v_j))))) {
size_t before = sub(v_src.len, v_j);
v_j = add(v_j, ((size_t)1));
progress(v_src.len, before, v_j);
}
return sl_Comment(v_j);
}
static Token sl_quoted(Bytes v_src, size_t v_i) {
(void)v_src;
(void)v_i;
size_t t_55;
size_t v_j = add(v_i, ((size_t)1));
(void)v_j;
bool v_bad = false;
(void)v_bad;
while (((v_j<v_src.len) && (!sl_contains(SL_BYTES("\"\r\n"), at(v_src, v_j))))) {
size_t before = sub(v_src.len, v_j);
bool v_escape = ((sl_contains(SL_BYTES("\\"), at(v_src, v_j)) && (t_55 = add(v_j, ((size_t)1)), (t_55<v_src.len))) && (!sl_contains(SL_BYTES("\r\n"), at(v_src, add(v_j, ((size_t)1))))));
(void)v_escape;
v_bad = (v_bad || (v_escape && (!sl_contains(SL_BYTES("\"\\nrt"), at(v_src, add(v_j, ((size_t)1)))))));
v_j = (v_escape ? add(v_j, ((size_t)2)) : add(v_j, ((size_t)1)));
progress(v_src.len, before, v_j);
}
return (((v_j==v_src.len) || (!sl_contains(SL_BYTES("\""), at(v_src, v_j)))) ? sl_UnclosedString(v_j) : (v_bad ? sl_BadEscape(add(v_j, ((size_t)1))) : sl_StringLit(add(v_j, ((size_t)1)))));
}
static bool sl_pair(uint8_t v_a, uint8_t v_b) {
(void)v_a;
(void)v_b;
return ((((sl_contains(SL_BYTES("=!<>"), v_a) && sl_contains(SL_BYTES("="), v_b)) || (sl_contains(SL_BYTES("=-|"), v_a) && sl_contains(SL_BYTES(">"), v_b))) || (sl_contains(SL_BYTES("+-*"), v_a) && sl_contains(SL_BYTES("\077%|"), v_b))) || ((v_a==v_b) && sl_contains(SL_BYTES("&|.<>"), v_a)));
}
static Token sl_invalid(Bytes v_src, size_t v_i) {
(void)v_src;
(void)v_i;
uint8_t t_26;
uint8_t t_35;
size_t v_j = add(v_i, ((size_t)1));
(void)v_j;
while ((((v_j<v_src.len) && (t_26 = at(v_src, v_j), (t_26>=((size_t)128)))) && (t_35 = at(v_src, v_j), (t_35<((size_t)192))))) {
size_t before = sub(v_src.len, v_j);
v_j = add(v_j, ((size_t)1));
progress(v_src.len, before, v_j);
}
return sl_Invalid(v_j);
}
static Token sl_symbol(Bytes v_src, size_t v_i) {
(void)v_src;
(void)v_i;
size_t t_28;
uint8_t t_38;
return (sl_starts_with(v_src, v_i, SL_BYTES("==>")) ? sl_Operator(add(v_i, ((size_t)3))) : (((t_28 = add(v_i, ((size_t)1)), (t_28<v_src.len)) && (t_38 = at(v_src, v_i), sl_pair(t_38, at(v_src, add(v_i, ((size_t)1)))))) ? sl_Operator(add(v_i, ((size_t)2))) : (sl_contains(SL_BYTES("(){}[],:."), at(v_src, v_i)) ? sl_Punct(add(v_i, ((size_t)1))) : (sl_contains(SL_BYTES("+-*/%=<>!\077|&^~"), at(v_src, v_i)) ? sl_Operator(add(v_i, ((size_t)1))) : sl_invalid(v_src, v_i)))));
}
static Token sl_scan(Bytes v_src, size_t v_i, uint8_t v_c) {
(void)v_src;
(void)v_i;
(void)v_c;
return (sl_letter(v_c) ? sl_word(v_src, v_i) : (sl_digit(v_c) ? sl_number(v_src, v_i) : (sl_contains(SL_BYTES(" \t"), v_c) ? sl_space(v_src, v_i) : (sl_starts_with(v_src, v_i, SL_BYTES("\r\n")) ? sl_Newline(add(v_i, ((size_t)2))) : (sl_contains(SL_BYTES("\r\n"), v_c) ? sl_Newline(add(v_i, ((size_t)1))) : (sl_starts_with(v_src, v_i, SL_BYTES("//")) ? sl_comment(v_src, v_i) : (sl_contains(SL_BYTES("\""), v_c) ? sl_quoted(v_src, v_i) : sl_symbol(v_src, v_i))))))));
}
static Token sl_next_token(Bytes v_src, size_t v_i) {
(void)v_src;
(void)v_i;
return ((v_i>=v_src.len) ? sl_Eof(v_src.len) : sl_scan(v_src, v_i, SL_AT_PROVEN(v_src, v_i)));
}
static void sl_expect(Parser * v_self, Bytes v_text) {
(void)v_self;
(void)v_text;
sl_enter(v_self);
if (sl_at(v_self, v_text)) {
sl_advance(v_self);
} else {
sl_fail(v_self, v_text);
}
sl_leave(v_self);
}
static void sl_identifier(Parser * v_self) {
(void)v_self;
sl_enter(v_self);
if (sl_kind(v_self, SL_BYTES("Name"))) {
sl_leaf(v_self, SL_BYTES("NAME"));
} else {
sl_fail(v_self, SL_BYTES("identifier"));
}
sl_leave(v_self);
}
static void sl_parse(Parser * v_self) {
(void)v_self;
sl_enter(v_self);
{
Mark v_m = sl_mark(v_self);
(void)v_m;
if (sl_kind(v_self, SL_BYTES("Eof"))) {
sl_fail(v_self, SL_BYTES("declaration"));
} else {
}
while ((!sl_kind(v_self, SL_BYTES("Eof")))) {
size_t before = sl_remaining(v_self);
Mark v_outer = sl_mark(v_self);
(void)v_outer;
bool v_exported = sl_at(v_self, SL_BYTES("pub"));
(void)v_exported;
if (v_exported) {
sl_advance(v_self);
} else {
}
if (((!v_exported) && sl_at(v_self, SL_BYTES("use")))) {
sl_import_names(v_self, v_outer);
} else {
{
sl_declaration(v_self);
if (v_exported) {
sl_finish(v_self, v_outer, SL_BYTES("public"));
} else {
}
}
}
require(sl_remaining(v_self) < before, "loop measure did not decrease");
}
sl_finish(v_self, v_m, SL_BYTES("start"));
}
sl_leave(v_self);
}
static void sl_import_names(Parser * v_self, Mark v_m) {
(void)v_self;
(void)v_m;
sl_enter(v_self);
{
sl_advance(v_self);
bool v_outer = sl_wrapped(v_self);
(void)v_outer;
sl_set_wrap(v_self, true);
Mark v_path = sl_mark(v_self);
(void)v_path;
sl_identifier(v_self);
while ((sl_at(v_self, SL_BYTES(".")) && (!sl_ahead(v_self, SL_BYTES("{"))))) {
size_t before = sl_remaining(v_self);
sl_advance(v_self);
sl_identifier(v_self);
require(sl_remaining(v_self) < before, "loop measure did not decrease");
}
sl_finish(v_self, v_path, SL_BYTES("path"));
sl_set_wrap(v_self, v_outer);
sl_expect(v_self, SL_BYTES("."));
sl_expect(v_self, SL_BYTES("{"));
sl_list(v_self, SL_BYTES("name"), SL_BYTES(","));
sl_expect(v_self, SL_BYTES("}"));
sl_finish(v_self, v_m, SL_BYTES("use"));
}
sl_leave(v_self);
}
static void sl_declaration(Parser * v_self) {
(void)v_self;
sl_enter(v_self);
{
Mark v_start = sl_mark(v_self);
(void)v_start;
bool v_is_type = sl_at(v_self, SL_BYTES("type"));
(void)v_is_type;
if (((!v_is_type) && (!sl_at(v_self, SL_BYTES("fn"))))) {
sl_fail(v_self, SL_BYTES("fn or type"));
} else {
}
sl_advance(v_self);
sl_identifier(v_self);
if (sl_at(v_self, SL_BYTES("["))) {
{
Mark v_args = sl_mark(v_self);
(void)v_args;
sl_delimited(v_self, SL_BYTES("generic"), SL_BYTES("]"));
sl_finish(v_self, v_args, SL_BYTES("generics"));
}
} else {
}
if ((!v_is_type)) {
sl_function(v_self, v_start);
} else {
{
sl_expect(v_self, SL_BYTES("="));
bool v_stored = (sl_at(v_self, SL_BYTES("static")) && sl_ahead(v_self, SL_BYTES("fn")));
(void)v_stored;
if (v_stored) {
sl_advance(v_self);
} else {
}
if (sl_at(v_self, SL_BYTES("fn"))) {
{
sl_advance(v_self);
sl_expect(v_self, SL_BYTES("("));
Mark v_params = sl_mark(v_self);
(void)v_params;
if ((!sl_at(v_self, SL_BYTES(")")))) {
sl_list(v_self, SL_BYTES("type"), SL_BYTES(","));
} else {
}
sl_finish(v_self, v_params, SL_BYTES("callback_args"));
sl_expect(v_self, SL_BYTES(")"));
sl_expect(v_self, SL_BYTES("->"));
sl_type_ref(v_self);
sl_effect_row(v_self);
sl_finish(v_self, v_start, (v_stored ? SL_BYTES("static_callback") : SL_BYTES("callback")));
}
} else {
if ((sl_at(v_self, SL_BYTES("{")) || ((sl_at(v_self, SL_BYTES("private")) || sl_at(v_self, SL_BYTES("opaque"))) && sl_ahead(v_self, SL_BYTES("{"))))) {
{
bool v_restricted = (sl_at(v_self, SL_BYTES("private")) || sl_at(v_self, SL_BYTES("opaque")));
(void)v_restricted;
bool v_hidden = sl_at(v_self, SL_BYTES("opaque"));
(void)v_hidden;
if (v_restricted) {
sl_advance(v_self);
} else {
}
sl_delimited(v_self, SL_BYTES("field_decl"), SL_BYTES("}"));
if (sl_at(v_self, SL_BYTES("where"))) {
sl_clause(v_self, SL_BYTES("where"));
} else {
}
sl_finish(v_self, v_start, (v_hidden ? SL_BYTES("opaque_record") : (v_restricted ? SL_BYTES("private_record") : SL_BYTES("record"))));
}
} else {
{
sl_list(v_self, SL_BYTES("variant"), SL_BYTES("|"));
sl_finish(v_self, v_start, SL_BYTES("tags"));
}
}
}
}
}
}
sl_leave(v_self);
}
static void sl_list(Parser * v_self, Bytes v_item, Bytes v_sep) {
(void)v_self;
(void)v_item;
(void)v_sep;
size_t t_220;
Bytes t_237;
sl_enter(v_self);
{
bool v_first = true;
(void)v_first;
while ((v_first || sl_at(v_self, v_sep))) {
size_t before = sl_remaining(v_self);
if ((!v_first)) {
sl_advance(v_self);
} else {
}
v_first = false;
if (equal(v_item, SL_BYTES("argument"))) {
{
if (sl_at(v_self, SL_BYTES("mut"))) {
{
Mark v_m = sl_mark(v_self);
(void)v_m;
sl_advance(v_self);
sl_identifier(v_self);
while (sl_at(v_self, SL_BYTES("."))) {
size_t before = sl_remaining(v_self);
sl_advance(v_self);
sl_identifier(v_self);
require(sl_remaining(v_self) < before, "loop measure did not decrease");
}
sl_finish(v_self, v_m, SL_BYTES("borrow_mut"));
if (sl_at(v_self, SL_BYTES("["))) {
{
sl_advance(v_self);
sl_grouped(v_self);
sl_expect(v_self, SL_BYTES(".."));
sl_grouped(v_self);
sl_expect(v_self, SL_BYTES("]"));
sl_finish(v_self, v_m, SL_BYTES("slice"));
}
} else {
}
}
} else {
sl_grouped(v_self);
}
}
} else {
if (equal(v_item, SL_BYTES("param"))) {
sl_group(v_self);
} else {
if (equal(v_item, SL_BYTES("name"))) {
sl_identifier(v_self);
} else {
if (equal(v_item, SL_BYTES("type"))) {
sl_type_ref(v_self);
} else {
if (equal(v_item, SL_BYTES("label"))) {
{
sl_identifier(v_self);
sl_skip_empty(v_self);
}
} else {
{
Mark v_m = sl_mark(v_self);
(void)v_m;
sl_identifier(v_self);
if (equal(v_item, SL_BYTES("field_decl"))) {
{
sl_expect(v_self, SL_BYTES(":"));
sl_type_ref(v_self);
}
} else {
if (equal(v_item, SL_BYTES("generic"))) {
{
if (sl_at(v_self, SL_BYTES(":"))) {
{
sl_advance(v_self);
sl_list(v_self, SL_BYTES("type"), SL_BYTES("+"));
}
} else {
}
}
} else {
{
size_t v_rest = sl_remaining(v_self);
(void)v_rest;
if (equal(v_item, SL_BYTES("arm"))) {
sl_skip_empty(v_self);
} else {
}
if ((equal(v_item, SL_BYTES("arm")) && sl_at(v_self, SL_BYTES("|")))) {
{
sl_advance(v_self);
sl_list(v_self, SL_BYTES("label"), SL_BYTES("|"));
sl_finish(v_self, v_m, SL_BYTES("alternatives"));
}
} else {
if ((sl_at(v_self, SL_BYTES("(")) && (t_220 = sl_remaining(v_self), (t_220==v_rest)))) {
(t_237 = (equal(v_item, SL_BYTES("arm")) ? SL_BYTES("name") : SL_BYTES("type")), sl_delimited(v_self, t_237, SL_BYTES(")")));
} else {
}
}
if (equal(v_item, SL_BYTES("arm"))) {
{
sl_expect(v_self, SL_BYTES("=>"));
sl_expression(v_self);
}
} else {
}
}
}
}
sl_finish(v_self, v_m, v_item);
}
}
}
}
}
}
require(sl_remaining(v_self) < before, "loop measure did not decrease");
}
}
sl_leave(v_self);
}
static void sl_skip_empty(Parser * v_self) {
(void)v_self;
sl_enter(v_self);
{
bool v_outer = sl_wrapped(v_self);
(void)v_outer;
sl_set_wrap(v_self, true);
if ((sl_at(v_self, SL_BYTES("(")) && sl_ahead(v_self, SL_BYTES(")")))) {
{
sl_advance(v_self);
sl_advance(v_self);
}
} else {
}
sl_set_wrap(v_self, v_outer);
}
sl_leave(v_self);
}
static void sl_delimited(Parser * v_self, Bytes v_item, Bytes v_end) {
(void)v_self;
(void)v_item;
(void)v_end;
sl_enter(v_self);
{
sl_advance(v_self);
sl_list(v_self, v_item, SL_BYTES(","));
sl_expect(v_self, v_end);
}
sl_leave(v_self);
}
static void sl_clause(Parser * v_self, Bytes v_tag) {
(void)v_self;
(void)v_tag;
sl_enter(v_self);
{
Mark v_m = sl_mark(v_self);
(void)v_m;
sl_advance(v_self);
sl_expression(v_self);
sl_finish(v_self, v_m, v_tag);
}
sl_leave(v_self);
}
static void sl_type_ref(Parser * v_self) {
(void)v_self;
sl_enter(v_self);
{
Mark v_m = sl_mark(v_self);
(void)v_m;
sl_identifier(v_self);
if (sl_at(v_self, SL_BYTES("["))) {
{
sl_delimited(v_self, SL_BYTES("type"), SL_BYTES("]"));
sl_finish(v_self, v_m, SL_BYTES("type_apply"));
}
} else {
}
}
sl_leave(v_self);
}
static void sl_effect_row(Parser * v_self) {
(void)v_self;
sl_enter(v_self);
{
Mark v_row = sl_mark(v_self);
(void)v_row;
sl_expect(v_self, SL_BYTES("!"));
sl_expect(v_self, SL_BYTES("{"));
if ((!sl_at(v_self, SL_BYTES("}")))) {
sl_list(v_self, SL_BYTES("name"), SL_BYTES(","));
} else {
}
sl_expect(v_self, SL_BYTES("}"));
sl_finish(v_self, v_row, SL_BYTES("effects"));
}
sl_leave(v_self);
}
static void sl_function(Parser * v_self, Mark v_m) {
(void)v_self;
(void)v_m;
sl_enter(v_self);
{
sl_expect(v_self, SL_BYTES("("));
Mark v_params = sl_mark(v_self);
(void)v_params;
if ((!sl_at(v_self, SL_BYTES(")")))) {
sl_list(v_self, SL_BYTES("param"), SL_BYTES(","));
} else {
}
sl_finish(v_self, v_params, SL_BYTES("params"));
sl_expect(v_self, SL_BYTES(")"));
sl_expect(v_self, SL_BYTES("->"));
sl_type_ref(v_self);
if (sl_at(v_self, SL_BYTES("!"))) {
sl_effect_row(v_self);
} else {
}
while (((sl_at(v_self, SL_BYTES("requires")) || sl_at(v_self, SL_BYTES("ensures"))) || sl_at(v_self, SL_BYTES("decreases")))) {
size_t before = sl_remaining(v_self);
Bytes v_tag = (sl_at(v_self, SL_BYTES("requires")) ? SL_BYTES("requires") : (sl_at(v_self, SL_BYTES("ensures")) ? SL_BYTES("ensures") : SL_BYTES("decreases")));
(void)v_tag;
sl_clause(v_self, v_tag);
require(sl_remaining(v_self) < before, "loop measure did not decrease");
}
sl_expect(v_self, SL_BYTES("="));
sl_expression(v_self);
sl_finish(v_self, v_m, SL_BYTES("function"));
}
sl_leave(v_self);
}
static void sl_names(Parser * v_self) {
(void)v_self;
sl_enter(v_self);
{
sl_identifier(v_self);
while (sl_kind(v_self, SL_BYTES("Name"))) {
size_t before = sl_remaining(v_self);
sl_identifier(v_self);
require(sl_remaining(v_self) < before, "loop measure did not decrease");
}
}
sl_leave(v_self);
}
static void sl_group(Parser * v_self) {
(void)v_self;
sl_enter(v_self);
{
Mark v_m = sl_mark(v_self);
(void)v_m;
bool v_shared = sl_at(v_self, SL_BYTES("in"));
(void)v_shared;
bool v_exclusive = sl_at(v_self, SL_BYTES("mut"));
(void)v_exclusive;
if ((v_shared || v_exclusive)) {
sl_advance(v_self);
} else {
}
sl_names(v_self);
sl_expect(v_self, SL_BYTES(":"));
bool v_view = ((v_shared || v_exclusive) && sl_at(v_self, SL_BYTES("[")));
(void)v_view;
if (v_view) {
sl_advance(v_self);
} else {
}
sl_type_ref(v_self);
if (v_view) {
sl_expect(v_self, SL_BYTES("]"));
} else {
}
Bytes v_tag = (v_shared ? (v_view ? SL_BYTES("borrowed") : SL_BYTES("shared")) : (v_exclusive ? (v_view ? SL_BYTES("exclusive_slice") : SL_BYTES("exclusive")) : SL_BYTES("values")));
(void)v_tag;
sl_finish(v_self, v_m, v_tag);
}
sl_leave(v_self);
}
static void sl_statements(Parser * v_self) {
(void)v_self;
sl_enter(v_self);
{
sl_expect(v_self, SL_BYTES("{"));
bool v_outer = sl_wrapped(v_self);
(void)v_outer;
sl_set_wrap(v_self, false);
while ((!sl_at(v_self, SL_BYTES("}")))) {
size_t before = sl_remaining(v_self);
if (sl_kind(v_self, SL_BYTES("Eof"))) {
sl_fail(v_self, SL_BYTES("}"));
} else {
}
sl_statement(v_self);
if ((((!sl_at(v_self, SL_BYTES("}"))) && (!sl_kind(v_self, SL_BYTES("Eof")))) && (!sl_line_break(v_self)))) {
sl_fail(v_self, SL_BYTES("newline or }"));
} else {
}
require(sl_remaining(v_self) < before, "loop measure did not decrease");
}
sl_advance(v_self);
sl_set_wrap(v_self, v_outer);
}
sl_leave(v_self);
}
static void sl_statement(Parser * v_self) {
(void)v_self;
sl_enter(v_self);
{
Mark v_m = sl_mark(v_self);
(void)v_m;
if (sl_at(v_self, SL_BYTES("prove"))) {
sl_clause(v_self, SL_BYTES("prove"));
} else {
if (sl_at(v_self, SL_BYTES("ghost"))) {
{
sl_advance(v_self);
sl_identifier(v_self);
sl_expect(v_self, SL_BYTES("="));
sl_expression(v_self);
sl_finish(v_self, v_m, SL_BYTES("ghost"));
}
} else {
if (sl_at(v_self, SL_BYTES("return"))) {
{
sl_advance(v_self);
sl_expression(v_self);
sl_finish(v_self, v_m, SL_BYTES("return"));
}
} else {
if ((sl_at(v_self, SL_BYTES("break")) || sl_at(v_self, SL_BYTES("continue")))) {
{
Bytes v_tag = (sl_at(v_self, SL_BYTES("break")) ? SL_BYTES("break") : SL_BYTES("continue"));
(void)v_tag;
sl_advance(v_self);
sl_finish(v_self, v_m, v_tag);
}
} else {
if ((sl_at(v_self, SL_BYTES("let")) || (sl_kind(v_self, SL_BYTES("Name")) && sl_ahead(v_self, SL_BYTES("="))))) {
{
bool v_bind = sl_at(v_self, SL_BYTES("let"));
(void)v_bind;
if (v_bind) {
sl_advance(v_self);
} else {
}
bool v_writable = sl_at(v_self, SL_BYTES("mut"));
(void)v_writable;
if (v_writable) {
sl_advance(v_self);
} else {
}
sl_identifier(v_self);
bool v_typed = (v_bind && sl_at(v_self, SL_BYTES(":")));
(void)v_typed;
if (v_typed) {
{
sl_advance(v_self);
sl_type_ref(v_self);
}
} else {
}
sl_expect(v_self, SL_BYTES("="));
sl_expression(v_self);
if (v_typed) {
sl_finish(v_self, v_m, (v_writable ? SL_BYTES("typed_mutable") : SL_BYTES("typed_bind")));
} else {
sl_finish(v_self, v_m, (v_writable ? SL_BYTES("mutable") : (v_bind ? SL_BYTES("bind") : SL_BYTES("assign"))));
}
}
} else {
if ((sl_at(v_self, SL_BYTES("scratch")) && sl_ahead(v_self, SL_BYTES("{")))) {
{
sl_advance(v_self);
sl_statements(v_self);
sl_finish(v_self, v_m, SL_BYTES("scratch"));
}
} else {
if (sl_at(v_self, SL_BYTES("for"))) {
{
sl_advance(v_self);
sl_identifier(v_self);
sl_expect(v_self, SL_BYTES("in"));
sl_expression(v_self);
sl_expect(v_self, SL_BYTES(".."));
sl_expression(v_self);
while (sl_at(v_self, SL_BYTES("invariant"))) {
size_t before = sl_remaining(v_self);
sl_clause(v_self, SL_BYTES("invariant"));
require(sl_remaining(v_self) < before, "loop measure did not decrease");
}
sl_statements(v_self);
sl_finish(v_self, v_m, SL_BYTES("range_loop"));
}
} else {
if (sl_at(v_self, SL_BYTES("while"))) {
{
sl_advance(v_self);
sl_expression(v_self);
while (sl_at(v_self, SL_BYTES("invariant"))) {
size_t before = sl_remaining(v_self);
sl_clause(v_self, SL_BYTES("invariant"));
require(sl_remaining(v_self) < before, "loop measure did not decrease");
}
sl_expect(v_self, SL_BYTES("decreases"));
sl_expression(v_self);
sl_statements(v_self);
sl_finish(v_self, v_m, SL_BYTES("loop"));
}
} else {
{
sl_expression(v_self);
if ((sl_at(v_self, SL_BYTES("=")) && (!sl_line_break(v_self)))) {
{
if (((((!sl_last_is(v_self, SL_BYTES("field"))) && (!sl_last_is(v_self, SL_BYTES("length")))) && (!sl_last_is(v_self, SL_BYTES("project")))) && (!sl_last_is(v_self, SL_BYTES("index"))))) {
sl_fail(v_self, SL_BYTES("writable place"));
} else {
}
sl_advance(v_self);
sl_expression(v_self);
sl_finish(v_self, v_m, SL_BYTES("store"));
}
} else {
}
}
}
}
}
}
}
}
}
}
}
sl_leave(v_self);
}
static void sl_expression(Parser * v_self) {
(void)v_self;
sl_enter(v_self);
{
Mark v_m = sl_mark(v_self);
(void)v_m;
if (sl_at(v_self, SL_BYTES("if"))) {
{
sl_advance(v_self);
sl_expression(v_self);
if (sl_at(v_self, SL_BYTES("{"))) {
{
Mark v_yes = sl_mark(v_self);
(void)v_yes;
sl_statements(v_self);
sl_finish(v_self, v_yes, SL_BYTES("block"));
if (sl_at(v_self, SL_BYTES("else"))) {
{
sl_advance(v_self);
if (((!sl_at(v_self, SL_BYTES("{"))) && (!sl_at(v_self, SL_BYTES("if"))))) {
sl_fail(v_self, SL_BYTES("block or if"));
} else {
}
sl_expression(v_self);
}
} else {
}
}
} else {
{
sl_expect(v_self, SL_BYTES("then"));
sl_expression(v_self);
sl_expect(v_self, SL_BYTES("else"));
sl_expression(v_self);
}
}
sl_finish(v_self, v_m, SL_BYTES("branch"));
}
} else {
if (sl_at(v_self, SL_BYTES("match"))) {
{
sl_advance(v_self);
sl_expression(v_self);
sl_expect(v_self, SL_BYTES("{"));
sl_list(v_self, SL_BYTES("arm"), SL_BYTES(","));
sl_expect(v_self, SL_BYTES("}"));
sl_finish(v_self, v_m, SL_BYTES("match"));
}
} else {
if (sl_at(v_self, SL_BYTES("||"))) {
{
sl_leaf(v_self, SL_BYTES("OP"));
sl_expression(v_self);
sl_finish(v_self, v_m, SL_BYTES("lambda"));
}
} else {
if (sl_at(v_self, SL_BYTES("|"))) {
{
sl_advance(v_self);
sl_names(v_self);
sl_expect(v_self, SL_BYTES("|"));
sl_expression(v_self);
sl_finish(v_self, v_m, SL_BYTES("lambda"));
}
} else {
sl_infix(v_self, ((size_t)0));
}
}
}
}
}
sl_leave(v_self);
}
static size_t sl_power(const Parser * v_self) {
(void)v_self;
return (sl_at(v_self, SL_BYTES("|>")) ? ((size_t)2) : (sl_line_break(v_self) ? ((size_t)0) : (sl_at(v_self, SL_BYTES("==>")) ? ((size_t)1) : (sl_at(v_self, SL_BYTES("||")) ? ((size_t)3) : (sl_at(v_self, SL_BYTES("&&")) ? ((size_t)4) : ((((((sl_at(v_self, SL_BYTES("<")) || sl_at(v_self, SL_BYTES("<="))) || sl_at(v_self, SL_BYTES("=="))) || sl_at(v_self, SL_BYTES("!="))) || sl_at(v_self, SL_BYTES(">="))) || sl_at(v_self, SL_BYTES(">"))) ? ((size_t)5) : (sl_at(v_self, SL_BYTES("|")) ? ((size_t)6) : (sl_at(v_self, SL_BYTES("^")) ? ((size_t)7) : (sl_at(v_self, SL_BYTES("&")) ? ((size_t)8) : ((sl_at(v_self, SL_BYTES("<<")) || sl_at(v_self, SL_BYTES(">>"))) ? ((size_t)9) : ((((((((sl_at(v_self, SL_BYTES("+")) || sl_at(v_self, SL_BYTES("-"))) || sl_at(v_self, SL_BYTES("+\077"))) || sl_at(v_self, SL_BYTES("-\077"))) || sl_at(v_self, SL_BYTES("+%"))) || sl_at(v_self, SL_BYTES("-%"))) || sl_at(v_self, SL_BYTES("+|"))) || sl_at(v_self, SL_BYTES("-|"))) ? ((size_t)10) : ((((((sl_at(v_self, SL_BYTES("*")) || sl_at(v_self, SL_BYTES("/"))) || sl_at(v_self, SL_BYTES("%"))) || sl_at(v_self, SL_BYTES("*\077"))) || sl_at(v_self, SL_BYTES("*%"))) || sl_at(v_self, SL_BYTES("*|"))) ? ((size_t)11) : ((size_t)0)))))))))))));
}
static void sl_infix(Parser * v_self, size_t v_limit) {
(void)v_self;
(void)v_limit;
sl_enter(v_self);
{
Mark v_m = sl_mark(v_self);
(void)v_m;
if (((sl_at(v_self, SL_BYTES("!")) || sl_at(v_self, SL_BYTES("-"))) || sl_at(v_self, SL_BYTES("~")))) {
{
Bytes v_tag = (sl_at(v_self, SL_BYTES("!")) ? SL_BYTES("negate") : (sl_at(v_self, SL_BYTES("-")) ? SL_BYTES("minus") : SL_BYTES("complement")));
(void)v_tag;
sl_advance(v_self);
sl_infix(v_self, ((size_t)11));
sl_finish(v_self, v_m, v_tag);
}
} else {
{
sl_atom(v_self, v_m);
while ((((sl_at(v_self, SL_BYTES("\077")) || sl_at(v_self, SL_BYTES("."))) || (sl_at(v_self, SL_BYTES("[")) && ((sl_last_is(v_self, SL_BYTES("index")) || sl_last_is(v_self, SL_BYTES("slot_index"))) || sl_last_is(v_self, SL_BYTES("slice"))))) && (!sl_line_break(v_self)))) {
size_t before = sl_remaining(v_self);
if (sl_at(v_self, SL_BYTES("["))) {
sl_slot_index(v_self, v_m);
} else {
if (sl_at(v_self, SL_BYTES("."))) {
{
sl_advance(v_self);
bool v_call = (((((sl_last_is(v_self, SL_BYTES("field")) || sl_last_is(v_self, SL_BYTES("length"))) || sl_last_is(v_self, SL_BYTES("project"))) || sl_last_is(v_self, SL_BYTES("index"))) || sl_last_is(v_self, SL_BYTES("slot_index"))) && sl_ahead(v_self, SL_BYTES("(")));
(void)v_call;
sl_identifier(v_self);
if ((v_call && (!sl_line_break(v_self)))) {
{
sl_advance(v_self);
if ((!sl_at(v_self, SL_BYTES(")")))) {
sl_list(v_self, SL_BYTES("argument"), SL_BYTES(","));
} else {
}
sl_expect(v_self, SL_BYTES(")"));
sl_finish(v_self, v_m, SL_BYTES("method"));
}
} else {
{
sl_finish(v_self, v_m, SL_BYTES("project"));
if (((!sl_line_break(v_self)) && sl_at(v_self, SL_BYTES("[")))) {
sl_slot_index(v_self, v_m);
} else {
}
}
}
}
} else {
{
sl_advance(v_self);
sl_finish(v_self, v_m, SL_BYTES("try"));
}
}
}
require(sl_remaining(v_self) < before, "loop measure did not decrease");
}
}
}
size_t v_level = sl_power(v_self);
(void)v_level;
size_t v_last = ((size_t)0);
(void)v_last;
while (v_level>v_limit) {
size_t before = sl_remaining(v_self);
if (v_level==((size_t)2)) {
{
if (((v_last>=((size_t)3)) && (v_last<=((size_t)5)))) {
sl_fail(v_self, SL_BYTES("parentheses around a comparison, && or || before |>"));
} else {
}
sl_pipe_step(v_self, v_m);
v_level = sl_power(v_self);
if (v_level>((size_t)2)) {
sl_fail(v_self, SL_BYTES("parentheses around a pipeline before another operator"));
} else {
}
}
} else {
{
bool v_compare = (v_level==((size_t)5));
(void)v_compare;
Bytes v_tag = (v_compare ? SL_BYTES("compare") : (sl_at(v_self, SL_BYTES("+")) ? SL_BYTES("add") : (sl_at(v_self, SL_BYTES("-")) ? SL_BYTES("sub") : (sl_at(v_self, SL_BYTES("&&")) ? SL_BYTES("both") : (sl_at(v_self, SL_BYTES("||")) ? SL_BYTES("either") : SL_BYTES("binary"))))));
(void)v_tag;
if (v_compare) {
sl_leaf(v_self, SL_BYTES("CMP"));
} else {
if (equal(v_tag, SL_BYTES("binary"))) {
sl_leaf(v_self, SL_BYTES("OP"));
} else {
sl_advance(v_self);
}
}
sl_infix(v_self, ((v_level==((size_t)1)) ? ((size_t)0) : v_level));
v_last = v_level;
v_level = sl_power(v_self);
if (((!v_compare) || (v_level!=((size_t)5)))) {
sl_finish(v_self, v_m, v_tag);
} else {
}
}
}
require(sl_remaining(v_self) < before, "loop measure did not decrease");
}
}
sl_leave(v_self);
}
static void sl_pipe_step(Parser * v_self, Mark v_m) {
(void)v_self;
(void)v_m;
sl_enter(v_self);
{
sl_advance(v_self);
Mark v_site = sl_mark(v_self);
(void)v_site;
sl_identifier(v_self);
if (((!sl_line_break(v_self)) && sl_at(v_self, SL_BYTES("[")))) {
{
sl_delimited(v_self, SL_BYTES("type"), SL_BYTES("]"));
sl_finish(v_self, v_site, SL_BYTES("type_apply"));
}
} else {
}
if (((!sl_line_break(v_self)) && sl_at(v_self, SL_BYTES("(")))) {
{
sl_advance(v_self);
if ((!sl_at(v_self, SL_BYTES(")")))) {
sl_list(v_self, SL_BYTES("argument"), SL_BYTES(","));
} else {
}
sl_expect(v_self, SL_BYTES(")"));
}
} else {
}
sl_finish(v_self, v_m, SL_BYTES("pipe"));
if (((!sl_line_break(v_self)) && sl_at(v_self, SL_BYTES("\077")))) {
{
sl_advance(v_self);
sl_finish(v_self, v_m, SL_BYTES("try"));
}
} else {
}
}
sl_leave(v_self);
}
static void sl_grouped(Parser * v_self) {
(void)v_self;
sl_enter(v_self);
{
bool v_outer = sl_wrapped(v_self);
(void)v_outer;
sl_set_wrap(v_self, true);
sl_expression(v_self);
sl_set_wrap(v_self, v_outer);
}
sl_leave(v_self);
}
static void sl_atom(Parser * v_self, Mark v_m) {
(void)v_self;
(void)v_m;
sl_enter(v_self);
{
if (sl_at(v_self, SL_BYTES("("))) {
{
sl_advance(v_self);
if (sl_at(v_self, SL_BYTES(")"))) {
{
sl_advance(v_self);
sl_finish(v_self, v_m, SL_BYTES("unit"));
}
} else {
{
sl_grouped(v_self);
sl_expect(v_self, SL_BYTES(")"));
}
}
}
} else {
if (sl_at(v_self, SL_BYTES("{"))) {
{
sl_statements(v_self);
sl_finish(v_self, v_m, SL_BYTES("block"));
}
} else {
if ((sl_kind(v_self, SL_BYTES("Name")) || (sl_at(v_self, SL_BYTES("move")) && sl_ahead(v_self, SL_BYTES("("))))) {
sl_named(v_self, v_m);
} else {
if (sl_kind(v_self, SL_BYTES("Integer"))) {
{
sl_leaf(v_self, SL_BYTES("NUMBER"));
sl_finish(v_self, v_m, SL_BYTES("number"));
}
} else {
if (sl_kind(v_self, SL_BYTES("Real"))) {
{
sl_leaf(v_self, SL_BYTES("REAL"));
sl_finish(v_self, v_m, SL_BYTES("real"));
}
} else {
if (sl_kind(v_self, SL_BYTES("StringLit"))) {
{
sl_leaf(v_self, SL_BYTES("STRING"));
sl_finish(v_self, v_m, SL_BYTES("string"));
}
} else {
if ((sl_at(v_self, SL_BYTES("true")) || sl_at(v_self, SL_BYTES("false")))) {
{
Bytes v_tag = (sl_at(v_self, SL_BYTES("true")) ? SL_BYTES("yes") : SL_BYTES("no"));
(void)v_tag;
sl_advance(v_self);
sl_finish(v_self, v_m, v_tag);
}
} else {
sl_fail(v_self, SL_BYTES("expression"));
}
}
}
}
}
}
}
}
sl_leave(v_self);
}
static void sl_slot_index(Parser * v_self, Mark v_m) {
(void)v_self;
(void)v_m;
sl_enter(v_self);
{
sl_advance(v_self);
sl_grouped(v_self);
bool v_range = sl_at(v_self, SL_BYTES(".."));
(void)v_range;
if (v_range) {
{
sl_advance(v_self);
sl_grouped(v_self);
}
} else {
}
sl_expect(v_self, SL_BYTES("]"));
sl_finish(v_self, v_m, (v_range ? SL_BYTES("slice") : SL_BYTES("slot_index")));
}
sl_leave(v_self);
}
static void sl_named(Parser * v_self, Mark v_m) {
(void)v_self;
(void)v_m;
sl_enter(v_self);
{
sl_leaf(v_self, SL_BYTES("NAME"));
bool v_same = (!sl_line_break(v_self));
(void)v_same;
if (((v_same && sl_at(v_self, SL_BYTES("["))) && sl_after_brackets(v_self, SL_BYTES("(")))) {
{
sl_delimited(v_self, SL_BYTES("type"), SL_BYTES("]"));
sl_finish(v_self, v_m, SL_BYTES("type_apply"));
}
} else {
}
bool v_member = (v_same && sl_at(v_self, SL_BYTES(".")));
(void)v_member;
if (v_member) {
sl_advance(v_self);
} else {
}
if ((v_member && (!sl_ahead(v_self, SL_BYTES("("))))) {
{
Bytes v_tag = (sl_at(v_self, SL_BYTES("len")) ? SL_BYTES("length") : SL_BYTES("field"));
(void)v_tag;
sl_identifier(v_self);
sl_finish(v_self, v_m, v_tag);
if (((!sl_line_break(v_self)) && sl_at(v_self, SL_BYTES("[")))) {
sl_slot_index(v_self, v_m);
} else {
}
}
} else {
if ((v_member || (v_same && sl_at(v_self, SL_BYTES("("))))) {
{
if (v_member) {
{
sl_finish(v_self, v_m, (sl_at(v_self, SL_BYTES("view")) ? SL_BYTES("variable") : SL_BYTES("borrow_mut")));
sl_identifier(v_self);
}
} else {
}
sl_advance(v_self);
if ((!sl_at(v_self, SL_BYTES(")")))) {
sl_list(v_self, SL_BYTES("argument"), SL_BYTES(","));
} else {
}
sl_expect(v_self, SL_BYTES(")"));
sl_finish(v_self, v_m, (v_member ? SL_BYTES("method") : SL_BYTES("call")));
}
} else {
if ((v_same && sl_at(v_self, SL_BYTES("[")))) {
{
sl_advance(v_self);
sl_grouped(v_self);
bool v_range = sl_at(v_self, SL_BYTES(".."));
(void)v_range;
if (v_range) {
{
sl_advance(v_self);
sl_grouped(v_self);
}
} else {
}
sl_expect(v_self, SL_BYTES("]"));
sl_finish(v_self, v_m, (v_range ? SL_BYTES("slice") : SL_BYTES("index")));
}
} else {
sl_finish(v_self, v_m, SL_BYTES("variable"));
}
}
}
}
sl_leave(v_self);
}
static void sl_mark_range_reads(Compiler * v_self, size_t v_id, Bytes v_src, Bytes v_index) {
(void)v_self;
(void)v_id;
(void)v_src;
(void)v_index;
Bytes t_24;
size_t t_36;
Bytes t_50;
size_t t_47;
size_t t_62;
size_t t_81;
{
if ((((sl_is_kind(v_self, v_id, sl_KIndex()) && (t_24 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_24, v_src))) && (t_36 = sl_child(v_self, v_id, ((size_t)1)), sl_is_kind(v_self, t_36, sl_KVariable()))) && (t_50 = (t_47 = sl_child(v_self, v_id, ((size_t)1)), sl_spelling(v_self, t_47, ((size_t)0))), equal(t_50, v_index)))) {
{
(t_62 = sl_child(v_self, v_id, ((size_t)0)), sl_note_number(v_self, t_62, ((size_t)1)));
}
}
{
size_t v_j = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
(t_81 = sl_child(v_self, v_id, v_j), sl_mark_range_reads(v_self, t_81, v_src, v_index));
}}
}
}
static void sl_mark_range(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_28;
ty_Type t_45;
size_t t_77;
{
size_t v_stop = sl_child(v_self, v_id, ((size_t)2));
(void)v_stop;
if ((sl_is_kind(v_self, v_stop, sl_KLength()) && (t_28 = sl_spelling(v_self, v_stop, ((size_t)1)), equal(t_28, SL_BYTES("len"))))) {
{
Bytes v_src = sl_spelling(v_self, v_stop, ((size_t)0));
(void)v_src;
if (((t_45 = sl_binding_type(v_self, v_src), (eq_Type(t_45, sl_TBytes()))) && (!sl_writable(v_self, v_src)))) {
{
Bytes v_index = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_index;
{
size_t v_j = ((size_t)3);
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
(t_77 = sl_child(v_self, v_id, v_j), sl_mark_range_reads(v_self, t_77, v_src, v_index));
}}
}
}
}
}
}
}
static void sl_mark_guarded(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_26;
size_t t_38;
size_t t_49;
Bytes t_63;
size_t t_60;
size_t t_76;
size_t t_88;
size_t t_142;
ty_Type t_160;
ty_Type t_175;
size_t t_213;
{
size_t v_test = sl_child(v_self, v_id, ((size_t)0));
(void)v_test;
if (((((sl_is_kind(v_self, v_test, sl_KCompare()) && (t_26 = sl_arity(v_self, v_test), (t_26==((size_t)3)))) && (t_38 = sl_child(v_self, v_test, ((size_t)0)), sl_is_kind(v_self, t_38, sl_KVariable()))) && (t_49 = sl_child(v_self, v_test, ((size_t)2)), sl_is_kind(v_self, t_49, sl_KLength()))) && (t_63 = (t_60 = sl_child(v_self, v_test, ((size_t)2)), sl_spelling(v_self, t_60, ((size_t)1))), equal(t_63, SL_BYTES("len"))))) {
{
Bytes v_index = (t_76 = sl_child(v_self, v_test, ((size_t)0)), sl_spelling(v_self, t_76, ((size_t)0)));
(void)v_index;
Bytes v_src = (t_88 = sl_child(v_self, v_test, ((size_t)2)), sl_spelling(v_self, t_88, ((size_t)0)));
(void)v_src;
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
Bytes v_op = sl_spelling(v_self, v_test, ((size_t)1));
(void)v_op;
if (((((((equal(v_op, SL_BYTES("<")) && ((eq_NodeKind(v_k, sl_KBranch())) || (eq_NodeKind(v_k, sl_KBoth())))) || (equal(v_op, SL_BYTES(">=")) && (((eq_NodeKind(v_k, sl_KBranch())) && (t_142 = sl_arity(v_self, v_id), (t_142==((size_t)3)))) || (eq_NodeKind(v_k, sl_KEither()))))) && (t_160 = sl_binding_type(v_self, v_index), (eq_Type(t_160, sl_TUsize())))) && (!sl_writable(v_self, v_index))) && (t_175 = sl_binding_type(v_self, v_src), (eq_Type(t_175, sl_TBytes())))) && (!sl_writable(v_self, v_src)))) {
{
size_t v_arm = (((eq_NodeKind(v_k, sl_KBranch())) && equal(v_op, SL_BYTES(">="))) ? ((size_t)2) : ((size_t)1));
(void)v_arm;
(t_213 = sl_child(v_self, v_id, v_arm), sl_mark_range_reads(v_self, t_213, v_src, v_index));
}
}
}
}
}
}
static size_t sl_callback_id(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
size_t v_d = (sl_compiler_mode(v_self) ? ((size_t)0) : sl_type_id(v_self, v_t));
(void)v_d;
return (((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KCallback())) ? v_d : ((size_t)0));
}
static bool sl_static_callback(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
return (((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KCallback())) && sl_private_constructor(v_self, v_d));
}
static bool sl_function_value(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
return sl_static_callback(v_self, sl_callback_id(v_self, v_t));
}
static bool sl_supplies_callback(const Compiler * v_self, size_t v_id, ty_Type v_want) {
(void)v_self;
(void)v_id;
(void)v_want;
size_t t_15;
ty_Type t_45;
return ((t_15 = sl_callback_id(v_self, v_want), (t_15!=((size_t)0))) && ((sl_is_kind(v_self, v_id, sl_KLambda()) || (!sl_function_value(v_self, v_want))) || (sl_is_kind(v_self, v_id, sl_KVariable()) && (t_45 = sl_binding_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))), (eq_Type(t_45, sl_TUnknown()))))));
}
static void sl_callback_header(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
bool t_29;
size_t t_24;
ty_Type t_50;
bool t_76;
size_t t_72;
bool t_126;
size_t t_132;
bool t_173;
size_t t_179;
{
Bytes v_name = sl_spelling(v_self, v_d, ((size_t)0));
(void)v_name;
(t_29 = ((!sl_compiler_mode(v_self)) && (t_24 = sl_arity(v_self, v_d), (t_24==((size_t)4)))), sl_need(v_self, t_29, v_d, SL_BYTES("expected a plain callback declaration")));
if ((((!sl_nominal_name(v_self, sl_parse_type(v_name))) || sl_parallel_fold(v_name)) || (t_50 = sl_return_type(v_self, v_name), (!eq_Type(t_50, sl_TUnknown()))))) {
{
sl_taken(v_self, v_d, v_name, SL_BYTES("name"));
}
}
(t_76 = (t_72 = sl_type_id(v_self, sl_parse_type(v_name)), (t_72==v_d)), sl_need(v_self, t_76, v_d, SL_BYTES("duplicate type")));
size_t v_args = sl_child(v_self, v_d, ((size_t)1));
(void)v_args;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_args);
for (; v_i < stop; ++v_i) {
ty_Type v_t = sl_child_type(v_self, v_args, v_i);
(void)v_t;
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
{
sl_unavailable(v_self, sl_child(v_self, v_args, v_i));
}
}
(t_126 = sl_value_type(v_self, v_t), t_132 = sl_child(v_self, v_args, v_i), sl_need(v_self, t_126, t_132, SL_BYTES("unsupported callback argument")));
}}
ty_Type v_result = sl_child_type(v_self, v_d, ((size_t)2));
(void)v_result;
if ((sl_wasm_mode(v_self) && sl_host_type(v_result))) {
{
sl_unavailable(v_self, sl_child(v_self, v_d, ((size_t)2)));
}
}
(t_173 = ((eq_Type(v_result, sl_TUnit())) || sl_value_type(v_self, v_result)), t_179 = sl_child(v_self, v_d, ((size_t)2)), sl_need(v_self, t_173, t_179, SL_BYTES("unsupported callback result")));
sl_register_effects(v_self, sl_child(v_self, v_d, ((size_t)3)));
}
}
static void sl_callback_binding(Compiler * v_self, size_t v_site) {
(void)v_self;
(void)v_site;
size_t t_17;
size_t t_30;
size_t t_26;
bool t_43;
bool t_90;
ty_Type t_64;
size_t t_73;
{
Bytes v_n = sl_text(v_self, v_site);
(void)v_n;
bool v_conflict = ((t_17 = sl_module_count(v_self), (t_17>((size_t)0))) && (t_30 = (t_26 = sl_module_of(v_self, v_site), sl_lookup(v_self, t_26, v_n, false)), (t_30!=((size_t)0))));
(void)v_conflict;
(t_43 = !equal(v_n, SL_BYTES("old")), sl_need(v_self, t_43, v_site, SL_BYTES("a function value cannot be called old, because old(...) is the value at entry in a contract")));
(t_90 = ((((((!v_conflict) && (!sl_integer_type(sl_parse_type(v_n)))) && (t_64 = sl_return_type(v_self, v_n), (eq_Type(t_64, sl_TUnknown())))) && (t_73 = sl_callable_template(v_self, v_n), (t_73==((size_t)0)))) && (!sl_result_case(v_n))) && (!sl_parallel_fold(v_n))), sl_need(v_self, t_90, v_site, SL_BYTES("callback parameter hides a callable name")));
}
}
static bool sl_callback_parameter(const Compiler * v_self, size_t v_params, Bytes v_name) {
(void)v_self;
(void)v_params;
(void)v_name;
size_t t_36;
Bytes t_45;
size_t t_57;
size_t t_74;
Bytes t_82;
size_t t_94;
bool v_found = false;
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_params, v_i);
(void)v_g;
{
size_t v_j = ((size_t)0);
size_t stop = (t_36 = sl_arity(v_self, v_g), sub(t_36, ((size_t)1)));
for (; v_j < stop; ++v_j) {
if ((t_45 = sl_spelling(v_self, v_g, v_j), equal(t_45, v_name))) {
{
size_t v_t = sl_child(v_self, v_g, (t_57 = sl_arity(v_self, v_g), sub(t_57, ((size_t)1))));
(void)v_t;
size_t v_target = (sl_is_kind(v_self, v_t, sl_KTypeApply()) ? (t_74 = sl_module_of(v_self, v_t), t_82 = sl_original(v_self, sl_child(v_self, v_t, ((size_t)0))), sl_lookup(v_self, t_74, t_82, true)) : ((size_t)0));
(void)v_target;
if (((t_94 = sl_callback_id(v_self, sl_type_at(v_self, v_t)), (t_94!=((size_t)0))) || ((v_target!=((size_t)0)) && sl_is_kind(v_self, v_target, sl_KCallback())))) {
{
v_found = true;
}
}
}
}
}}
}}
return v_found;
}
static void sl_check_callback(Compiler * v_self, size_t v_id, size_t v_d) {
(void)v_self;
(void)v_id;
(void)v_d;
bool t_39;
size_t t_30;
size_t t_35;
size_t t_61;
ty_Type t_67;
Bytes t_71;
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
(t_39 = (t_30 = sl_arity(v_self, v_id), (t_30==(t_35 = sl_arity(v_self, v_params), add(t_35, ((size_t)1))))), sl_need(v_self, t_39, v_id, SL_BYTES("wrong number of callback arguments")));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
(t_61 = sl_child(v_self, v_id, SL_NEXT_PROVEN(v_i, ((size_t)1))), t_67 = sl_child_type(v_self, v_params, v_i), t_71 = sl_text(v_self, v_site), sl_check_as(v_self, t_61, t_67, t_71, SL_NEXT_PROVEN(v_i, ((size_t)1))));
}}
sl_note_number(v_self, v_site, v_d);
sl_set_receiver(v_self, v_id, false);
sl_annotate(v_self, v_id, sl_child_type(v_self, v_d, ((size_t)2)));
}
}
static void sl_supply_callback(Compiler * v_self, size_t v_id, ty_Type v_want) {
(void)v_self;
(void)v_id;
(void)v_want;
bool t_18;
bool t_52;
size_t t_59;
bool t_116;
bool t_145;
ty_Type t_127;
size_t t_138;
bool t_172;
ty_Type t_165;
{
(t_18 = sl_is_kind(v_self, v_id, sl_KVariable()), sl_need(v_self, t_18, v_id, SL_BYTES("expected a named callback")));
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
ty_Type v_local = sl_binding_type(v_self, sl_text(v_self, v_site));
(void)v_local;
if (!eq_Type(v_local, sl_TUnknown())) {
(t_52 = sl_same_type(v_local, v_want), sl_need(v_self, t_52, v_id, SL_BYTES("callback types do not match")));
} else {
{
if (t_59 = sl_module_count(v_self), (t_59>((size_t)0))) {
{
sl_resolve_value(v_self, v_site, sl_KCall());
}
}
Bytes v_n = sl_text(v_self, v_site);
(void)v_n;
Bytes v_reason = SL_BYTES("expected a named function without writable arguments");
(void)v_reason;
{
ty_0G1 t_188 = sl_function_id(v_self, v_n);
switch (t_188.tag) {
case 1: {
sl_error_at(v_self, v_id, v_reason);
break;
}
case 2: {
ty_NodeId v_node = t_188.data.p_Some;
(void)v_node;
{
size_t v_d = sl_callback_id(v_self, v_want);
(void)v_d;
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
(t_116 = (!sl_writes_slots(v_self, v_node.f_raw)), sl_need(v_self, t_116, v_id, v_reason));
(t_145 = ((t_127 = sl_return_type(v_self, v_n), sl_same_type(t_127, sl_child_type(v_self, v_d, ((size_t)2)))) && (t_138 = sl_arg_count(v_self, v_n), (t_138==sl_arity(v_self, v_params)))), sl_need(v_self, t_145, v_id, SL_BYTES("callback signature mismatch")));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
(t_172 = (t_165 = sl_argument_type(v_self, v_n, v_i), sl_same_type(t_165, sl_child_type(v_self, v_params, v_i))), sl_need(v_self, t_172, v_id, SL_BYTES("callback parameter type mismatch")));
}}
sl_note_number(v_self, v_site, v_node.f_raw);
}
break;
}
default: abort();
}}
}
}
sl_annotate(v_self, v_id, v_want);
}
}
static void sl_check_providers(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_22;
size_t t_52;
size_t t_85;
ty_Span t_95;
Bytes t_105;
Bytes t_109;
Bytes t_113;
{
if ((sl_is_kind(v_self, v_id, sl_KVariable()) && (t_22 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), (t_22!=((size_t)0))))) {
{
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
size_t v_actual = sl_number_of(v_self, sl_number_of(v_self, v_site));
(void)v_actual;
size_t v_allowed = sl_number_of(v_self, (t_52 = sl_callback_id(v_self, sl_inferred_type(v_self, v_id)), sl_child(v_self, t_52, ((size_t)3))));
(void)v_allowed;
size_t v_bit = ((size_t)1);
(void)v_bit;
{
size_t v_i = ((size_t)0);
size_t stop = ((size_t)9);
for (; v_i < stop; ++v_i) {
if ((sl_has_effect(v_actual, v_bit) && (!sl_has_effect(v_allowed, v_bit)))) {
{
(t_85 = sl_number_of(v_self, v_site), sl_trace_effect(v_self, t_85, v_bit));
(t_95 = sl_source_span(v_self, sl_NodeId(v_site)), t_105 = sl_diagnostic_type(v_self, sl_inferred_type(v_self, v_id)), t_109 = sl_effect_name(v_bit), t_113 = sl_text(v_self, v_site), sl_report(v_self, t_95, SL_BYTES("callback_effect"), SL_BYTES("callback exceeds effect bound"), t_105, t_109, t_113, ((size_t)0)));
}
}
v_bit = sl_mul(v_bit, ((size_t)2));
}}
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
sl_check_providers(v_self, sl_child(v_self, v_id, v_i));
}}
}
}
static void sl_emit_static_callbacks(Compiler * v_self, size_t v_file) {
(void)v_self;
(void)v_file;
size_t t_148;
size_t t_167;
size_t t_197;
size_t t_213;
{
size_t v_left = ((size_t)0);
(void)v_left;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_file, v_i);
(void)v_d;
if (sl_static_callback(v_self, v_d)) {
{
v_left = SL_NEXT_PROVEN(v_left, ((size_t)1));
}
} else {
if (((!sl_is_kind(v_self, v_d, sl_KFunction())) && (!sl_is_kind(v_self, v_d, sl_KCallback())))) {
{
Bytes v_key = sl_type_key((sl_is_kind(v_self, v_d, sl_KTypeApply()) ? sl_type_at(v_self, v_d) : sl_child_type(v_self, v_d, ((size_t)0))));
(void)v_key;
size_t v_start = sl_code_offset(v_self);
(void)v_start;
sl_write(v_self, SL_BYTES("typedef struct s_"));
sl_write(v_self, v_key);
sl_write(v_self, SL_BYTES(" ty_"));
sl_write(v_self, v_key);
sl_write(v_self, SL_BYTES(";\n"));
sl_code_part(v_self, v_d, v_start);
}
}
}
}}
while (v_left>((size_t)0)) {
size_t before = v_left;
size_t v_before = v_left;
(void)v_before;
size_t v_blocked = v_file;
(void)v_blocked;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_file, v_i);
(void)v_d;
if ((sl_static_callback(v_self, v_d) && (t_148 = sl_number_of(v_self, v_d), (t_148==((size_t)0))))) {
{
bool v_ready = true;
(void)v_ready;
{
size_t v_j = ((size_t)0);
size_t stop = (t_167 = sl_arity(v_self, sl_child(v_self, v_d, ((size_t)1))), add(t_167, ((size_t)1)));
for (; v_j < stop; ++v_j) {
size_t v_used = sl_callback_id(v_self, ((v_j==sl_arity(v_self, sl_child(v_self, v_d, ((size_t)1)))) ? sl_child_type(v_self, v_d, ((size_t)2)) : (t_197 = sl_child(v_self, v_d, ((size_t)1)), sl_child_type(v_self, t_197, v_j))));
(void)v_used;
if (((v_used!=((size_t)0)) && (t_213 = sl_number_of(v_self, v_used), (t_213==((size_t)0))))) {
{
v_ready = false;
}
}
}}
if (v_ready) {
{
size_t v_start = sl_code_offset(v_self);
(void)v_start;
sl_emit_callback(v_self, v_d);
sl_code_part(v_self, v_d, v_start);
sl_note_number(v_self, v_d, ((size_t)1));
v_left = sub(v_left, ((size_t)1));
}
} else {
{
v_blocked = v_d;
}
}
}
}
}}
if (v_left==v_before) {
{
sl_error_at(v_self, v_blocked, SL_BYTES("recursive function type"));
}
}
require(v_left < before, "loop measure did not decrease");
}
}
}
static void sl_emit_callback(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_56;
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
bool v_captured = sl_has_environment(v_self, v_d);
(void)v_captured;
sl_write(v_self, (v_captured ? SL_BYTES("typedef struct { ") : SL_BYTES("typedef ")));
sl_write_type(v_self, sl_child_type(v_self, v_d, ((size_t)2)));
if (v_captured) {
sl_write(v_self, SL_BYTES(" (*call)(const void *"));
} else {
sl_render(v_self, v_d, SL_BYTES(" (*ty_$0)("));
}
if (((t_56 = sl_arity(v_self, v_params), (t_56==((size_t)0))) && (!v_captured))) {
{
sl_write(v_self, SL_BYTES("void"));
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
if ((v_captured || (v_i>((size_t)0)))) {
{
sl_write(v_self, SL_BYTES(", "));
}
}
sl_write_type(v_self, sl_child_type(v_self, v_params, v_i));
}}
if (v_captured) {
sl_render(v_self, v_d, SL_BYTES("); const void *scope; } ty_$0;\n"));
} else {
sl_write(v_self, SL_BYTES(");\n"));
}
}
}
static void sl_bind(Compiler * v_self, size_t v_id, ty_Type v_ty, bool v_can_write, bool v_first) {
(void)v_self;
(void)v_id;
(void)v_ty;
(void)v_can_write;
(void)v_first;
bool t_31;
bool t_45;
ty_Type t_41;
{
Bytes v_name = sl_text(v_self, v_id);
(void)v_name;
(t_31 = (v_first || !equal(v_name, SL_BYTES("self"))), sl_need(v_self, t_31, v_id, SL_BYTES("self must be the first parameter")));
(t_45 = (t_41 = sl_binding_type(v_self, v_name), (eq_Type(t_41, sl_TUnknown()))), sl_need(v_self, t_45, v_id, SL_BYTES("duplicate local or parameter")));
if (sl_function_value(v_self, v_ty)) {
{
sl_callback_binding(v_self, v_id);
}
}
sl_bind_local(v_self, v_name, v_ty, v_can_write);
}
}
static void sl_check_body(Compiler * v_self, size_t v_id, ty_Type v_result) {
(void)v_self;
(void)v_id;
(void)v_result;
bool t_40;
size_t t_66;
if (eq_Type(v_result, sl_TUnit())) {
sl_check_stmt(v_self, v_id);
} else {
if (sl_is_kind(v_self, v_id, sl_KBlock())) {
{
size_t v_count = sl_arity(v_self, v_id);
(void)v_count;
(t_40 = (v_count>((size_t)0)), sl_need(v_self, t_40, v_id, SL_BYTES("missing return value")));
sl_statements_of(v_self, v_id, ((size_t)0), sub(v_count, ((size_t)1)));
(t_66 = sl_child(v_self, v_id, sub(v_count, ((size_t)1))), sl_check_tail(v_self, t_66, v_result));
}
} else {
sl_check_tail(v_self, v_id, v_result);
}
}
}
static void sl_check_tail(Compiler * v_self, size_t v_id, ty_Type v_result) {
(void)v_self;
(void)v_id;
(void)v_result;
Bytes t_63;
bool t_77;
size_t t_73;
size_t t_89;
size_t t_94;
size_t t_105;
if (sl_is_kind(v_self, v_id, sl_KMatch())) {
sl_check_match(v_self, v_id, v_result, false);
} else {
if (sl_is_kind(v_self, v_id, sl_KReturn())) {
sl_check_stmt(v_self, v_id);
} else {
if (sl_owner(v_self, v_result)) {
sl_take_owner(v_self, v_id, v_result);
} else {
if (((sl_owner_result(v_self, v_result) && sl_is_kind(v_self, v_id, sl_KCall())) && (t_63 = sl_original(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_63, SL_BYTES("Ok"))))) {
{
(t_77 = (t_73 = sl_arity(v_self, v_id), (t_73==((size_t)2))), sl_need(v_self, t_77, v_id, SL_BYTES("expected one owner")));
(t_89 = sl_child(v_self, v_id, ((size_t)1)), sl_take_owner(v_self, t_89, (t_94 = sl_type_id(v_self, v_result), sl_child_type(v_self, t_94, ((size_t)1)))));
(t_105 = sl_child(v_self, v_id, ((size_t)0)), sl_set_fact(v_self, t_105, sl_ResultCall()));
sl_annotate(v_self, v_id, v_result);
}
} else {
sl_check(v_self, v_id, v_result);
}
}
}
}
}
static void sl_statements_of(Compiler * v_self, size_t v_id, size_t v_start, size_t v_end) {
(void)v_self;
(void)v_id;
(void)v_start;
(void)v_end;
{
{
size_t v_i = v_start;
size_t stop = v_end;
for (; v_i < stop; ++v_i) {
sl_check_stmt(v_self, sl_child(v_self, v_id, v_i));
}}
}
}
static bool sl_typed_binding(ty_NodeKind v_k) {
(void)v_k;
return ((eq_NodeKind(v_k, sl_KTypedBind())) || (eq_NodeKind(v_k, sl_KTypedMutable())));
}
static bool sl_is_binding(ty_NodeKind v_k) {
(void)v_k;
return (((eq_NodeKind(v_k, sl_KBind())) || (eq_NodeKind(v_k, sl_KMutable()))) || sl_typed_binding(v_k));
}
static size_t sl_initializer(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_15;
return sl_child(v_self, v_id, (t_15 = sl_arity(v_self, v_id), sub(t_15, ((size_t)1))));
}
static void sl_check_stmt(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_55;
size_t t_65;
size_t t_79;
size_t t_98;
size_t t_112;
size_t t_125;
bool t_145;
size_t t_186;
size_t t_205;
bool t_270;
bool t_280;
bool t_390;
bool t_467;
size_t t_507;
bool t_539;
size_t t_535;
bool t_602;
bool t_616;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if ((((eq_NodeKind(v_k, sl_KBlock())) || (eq_NodeKind(v_k, sl_KLoop()))) || (eq_NodeKind(v_k, sl_KRangeLoop())))) {
{
size_t v_base = sl_local_count(v_self);
(void)v_base;
bool v_range = (eq_NodeKind(v_k, sl_KRangeLoop()));
(void)v_range;
if (v_range) {
{
(t_55 = sl_child(v_self, v_id, ((size_t)1)), sl_check(v_self, t_55, sl_TUsize()));
(t_65 = sl_child(v_self, v_id, ((size_t)2)), sl_check(v_self, t_65, sl_TUsize()));
sl_mark_range(v_self, v_id);
(t_79 = sl_child(v_self, v_id, ((size_t)0)), sl_bind(v_self, t_79, sl_TUsize(), false, false));
}
} else {
if (eq_NodeKind(v_k, sl_KLoop())) {
{
(t_98 = sl_child(v_self, v_id, ((size_t)0)), sl_check(v_self, t_98, sl_TBool()));
(t_112 = sl_child(v_self, v_id, sl_after_invariants(v_self, v_id, ((size_t)1))), sl_check(v_self, t_112, sl_TUsize()));
}
}
}
(t_125 = sl_statement_start(v_self, v_id), sl_statements_of(v_self, v_id, t_125, sl_arity(v_self, v_id)));
sl_rewind_locals(v_self, v_base);
}
} else {
if (eq_NodeKind(v_k, sl_KScratch())) {
{
(t_145 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_145, v_id, SL_BYTES("scratch is unavailable in compiler mode")));
size_t v_base = sl_local_count(v_self);
(void)v_base;
sl_statements_of(v_self, v_id, ((size_t)0), sl_arity(v_self, v_id));
sl_rewind_locals(v_self, v_base);
sl_check_scratch(v_self, v_id);
}
} else {
if (eq_NodeKind(v_k, sl_KBranch())) {
{
(t_186 = sl_child(v_self, v_id, ((size_t)0)), sl_check(v_self, t_186, sl_TBool()));
sl_mark_guarded(v_self, v_id);
sl_check_stmt(v_self, sl_child(v_self, v_id, ((size_t)1)));
if (t_205 = sl_arity(v_self, v_id), (t_205==((size_t)3))) {
{
sl_check_stmt(v_self, sl_child(v_self, v_id, ((size_t)2)));
}
}
}
} else {
if (((eq_NodeKind(v_k, sl_KAssign())) || sl_is_binding(v_k))) {
{
size_t v_target = sl_child(v_self, v_id, ((size_t)0));
(void)v_target;
size_t v_value = sl_initializer(v_self, v_id);
(void)v_value;
if (eq_NodeKind(v_k, sl_KAssign())) {
{
Bytes v_name = sl_text(v_self, v_target);
(void)v_name;
ty_Type v_ty = sl_binding_type(v_self, v_name);
(void)v_ty;
(t_270 = (!eq_Type(v_ty, sl_TUnknown())), sl_need(v_self, t_270, v_target, SL_BYTES("unknown local")));
(t_280 = sl_writable(v_self, v_name), sl_need(v_self, t_280, v_target, SL_BYTES("cannot assign to immutable binding")));
if (sl_scoped_type(v_self, v_ty)) {
sl_error_at(v_self, v_target, SL_BYTES("cannot reassign scoped storage"));
} else {
if ((sl_is_kind(v_self, v_value, sl_KMatch()) && (!sl_compiler_mode(v_self)))) {
sl_check_match(v_self, v_value, v_ty, true);
} else {
sl_check(v_self, v_value, v_ty);
}
}
}
} else {
{
bool v_changing = ((eq_NodeKind(v_k, sl_KMutable())) || (eq_NodeKind(v_k, sl_KTypedMutable())));
(void)v_changing;
ty_Type v_want = sl_TUnknown();
(void)v_want;
if (sl_typed_binding(v_k)) {
{
size_t v_ref = sl_child(v_self, v_id, ((size_t)1));
(void)v_ref;
sl_concrete_type(v_self, v_ref);
v_want = sl_type_at(v_self, v_ref);
if ((sl_wasm_mode(v_self) && sl_host_type(v_want))) {
{
sl_unavailable(v_self, v_ref);
}
}
(t_390 = ((sl_value_type(v_self, v_want) || sl_owner(v_self, v_want)) || sl_view_type(v_want)), sl_need(v_self, t_390, v_ref, SL_BYTES("unknown or unsupported binding type")));
}
}
if ((sl_is_kind(v_self, v_value, sl_KMatch()) && (!sl_compiler_mode(v_self)))) {
sl_check_match(v_self, v_value, v_want, true);
} else {
sl_check_init(v_self, v_value, v_changing, v_want);
}
ty_Type v_ty = sl_inferred_type(v_self, v_value);
(void)v_ty;
bool v_prior = ((((eq_Type(v_ty, sl_TCompilerIn())) && (eq_NodeKind(v_k, sl_KBind()))) && sl_hosted(v_self)) && sl_named_call(v_self, v_value, SL_BYTES("baseline")));
(void)v_prior;
(t_467 = ((sl_value_type(v_self, v_ty) || sl_scoped_type(v_self, v_ty)) || v_prior), sl_need(v_self, t_467, v_value, SL_BYTES("cannot bind Unit or a loan")));
sl_bind(v_self, v_target, v_ty, v_changing, false);
sl_annotate(v_self, v_id, v_ty);
}
}
}
} else {
if (eq_NodeKind(v_k, sl_KReturn())) {
{
size_t v_base = sl_local_count(v_self);
(void)v_base;
(t_507 = sl_child(v_self, v_id, ((size_t)0)), sl_check_body(v_self, t_507, sl_inferred_type(v_self, v_id)));
sl_rewind_locals(v_self, v_base);
}
} else {
if (((eq_NodeKind(v_k, sl_KBreak())) || (eq_NodeKind(v_k, sl_KContinue())))) {
(t_539 = (t_535 = sl_number_of(v_self, v_id), (t_535!=((size_t)0))), sl_need(v_self, t_539, v_id, SL_BYTES("internal error: loop jump was not resolved")));
} else {
if (eq_NodeKind(v_k, sl_KStore())) {
sl_check_store(v_self, v_id);
} else {
if (eq_NodeKind(v_k, sl_KMatch())) {
sl_check_match(v_self, v_id, sl_TUnit(), false);
} else {
if ((((eq_NodeKind(v_k, sl_KCall())) || (eq_NodeKind(v_k, sl_KMethod()))) || (eq_NodeKind(v_k, sl_KTry())))) {
sl_check(v_self, v_id, sl_TUnit());
} else {
if (eq_NodeKind(v_k, sl_KProve())) {
(t_602 = sl_contracts_allowed(v_self), sl_need(v_self, t_602, v_id, SL_BYTES("prove needs verification or explicit --no-verify")));
} else {
if (eq_NodeKind(v_k, sl_KGhost())) {
(t_616 = sl_contracts_allowed(v_self), sl_need(v_self, t_616, v_id, SL_BYTES("ghost needs verification or explicit --no-verify")));
} else {
if (eq_NodeKind(v_k, sl_KUnit())) {
sl_annotate(v_self, v_id, sl_TUnit());
} else {
sl_error_at(v_self, v_id, SL_BYTES("unsupported statement"));
}
}
}
}
}
}
}
}
}
}
}
}
}
}
static bool sl_fits(Bytes v_digits, Bytes v_bound) {
(void)v_digits;
(void)v_bound;
size_t t_15;
uint8_t t_24;
uint8_t t_76;
uint8_t t_123;
size_t v_start = ((size_t)0);
(void)v_start;
while (((t_15 = add(v_start, ((size_t)1)), (t_15<v_digits.len)) && (t_24 = at(v_digits, v_start), (t_24==((size_t)48))))) {
size_t before = sub(v_digits.len, v_start);
v_start = add(v_start, ((size_t)1));
progress(v_digits.len, before, v_start);
}
size_t v_length = sub(v_digits.len, v_start);
(void)v_length;
size_t v_i = ((size_t)0);
(void)v_i;
while ((((v_i<v_length) && (v_i<v_bound.len)) && (t_76 = at(v_digits, add(v_start, v_i)), (t_76==at(v_bound, v_i))))) {
size_t before = sub(v_length, v_i);
v_i = add(v_i, ((size_t)1));
progress(v_length, before, v_i);
}
return ((v_length<v_bound.len) || ((v_length==v_bound.len) && ((v_i==v_length) || (t_123 = at(v_digits, add(v_start, v_i)), (t_123<at(v_bound, v_i))))));
}
static void sl_check_pair(Compiler * v_self, size_t v_a, size_t v_b, ty_Type v_want) {
(void)v_self;
(void)v_a;
(void)v_b;
(void)v_want;
size_t t_23;
size_t t_61;
size_t t_82;
{
bool v_reverse = ((eq_Type(v_want, sl_TUnknown())) && (t_23 = sl_priority(v_self, v_a), (t_23>sl_priority(v_self, v_b))));
(void)v_reverse;
size_t v_first = (v_reverse ? v_b : v_a);
(void)v_first;
size_t v_second = (v_reverse ? v_a : v_b);
(void)v_second;
if ((((!sl_compiler_mode(v_self)) && (eq_Type(v_want, sl_TUnknown()))) && (t_61 = sl_generic_count(v_self), (t_61>((size_t)0))))) {
{
size_t v_d = sl_record_template(v_self, v_first);
(void)v_d;
if (((v_d!=((size_t)0)) && (t_82 = sl_record_template(v_self, v_second), (t_82==v_d)))) {
{
{
size_t v_pass = ((size_t)0);
size_t stop = ((size_t)3);
for (; v_pass < stop; ++v_pass) {
sl_share_fields(v_self, v_first, v_second, v_d, v_pass);
}}
}
}
}
}
sl_check(v_self, v_first, v_want);
sl_check(v_self, v_second, sl_inferred_type(v_self, v_first));
}
}
static ty_Type sl_read_type(ty_Type v_ty) {
(void)v_ty;
return ((eq_Type(v_ty, sl_TParserMut())) ? sl_TParserIn() : ((eq_Type(v_ty, sl_TCompilerMut())) ? sl_TCompilerIn() : (((eq_Type(v_ty, sl_TByteSlot())) || (eq_Type(v_ty, sl_TByteLoan()))) ? sl_TByteVec() : (sl_vector_loan(v_ty) ? sl_TVector(sl_type_key(v_ty)) : (sl_slice_loan(v_ty) ? sl_TVectorView(sl_type_key(v_ty)) : (sl_record_loan(v_ty) ? sl_parse_type(sl_type_key(v_ty)) : v_ty))))));
}
static ty_CallSite sl_call_site(const Compiler * v_self, ty_NodeId v_node) {
(void)v_self;
(void)v_node;
ty_NodeId t_19;
size_t t_24;
return (t_19 = sl_child_at(v_self, v_node, sl_ChildIndex(((size_t)0))), sl_CallSite(v_node, t_19, (t_24 = sl_arity(v_self, v_node.f_raw), sub(t_24, ((size_t)1)))));
}
static ty_CallForm sl_call_form(size_t v_expected, size_t v_given) {
(void)v_expected;
(void)v_given;
return ((v_given==v_expected) ? sl_FullArgs() : (((v_expected>((size_t)0)) && (v_given==sub(v_expected, ((size_t)1)))) ? sl_InsertSelf() : sl_BadArity()));
}
static void sl_check_call(Compiler * v_self, ty_CallSite v_site) {
(void)v_self;
(void)v_site;
size_t t_38;
size_t t_64;
bool t_98;
size_t t_82;
ty_Type t_92;
size_t t_130;
bool t_163;
bool t_176;
bool t_190;
size_t t_186;
ty_Span t_217;
Bytes t_225;
Bytes t_229;
ty_Type t_257;
ty_NodeId t_276;
size_t t_304;
size_t t_327;
size_t t_345;
size_t t_375;
size_t t_397;
ty_Type t_412;
size_t t_420;
size_t t_427;
size_t t_449;
size_t t_461;
size_t t_475;
size_t t_483;
size_t t_497;
{
size_t v_id = (v_site.f_node).f_raw;
(void)v_id;
Bytes v_name = sl_text(v_self, (v_site.f_callee).f_raw);
(void)v_name;
ty_Type v_result = sl_return_type(v_self, v_name);
(void)v_result;
if (((eq_Type(v_result, sl_TUnknown())) && (t_38 = sl_module_count(v_self), (t_38==((size_t)0))))) {
{
sl_resolve_library_call(v_self, (v_site.f_callee).f_raw);
}
}
if (eq_Type(v_result, sl_TUnknown())) {
{
(t_64 = (v_site.f_callee).f_raw, sl_unknown(v_self, t_64, SL_BYTES("unknown function")));
}
}
if (sl_compiler_mode(v_self)) {
{
(t_98 = ((!eq_Type(v_result, sl_TF64())) && ((t_82 = sl_arg_count(v_self, v_name), (t_82==((size_t)0))) || (t_92 = sl_argument_type(v_self, v_name, ((size_t)0)), (!eq_Type(t_92, sl_TF64()))))), sl_need(v_self, t_98, v_id, SL_BYTES("f64 is unavailable in compiler mode")));
}
}
ty_0G1 v_decl = (sl_compiler_mode(v_self) ? ((ty_0G1){.tag=1}) : sl_function_id(v_self, v_name));
(void)v_decl;
size_t v_given = v_site.f_given;
(void)v_given;
size_t v_skip = ((size_t)0);
(void)v_skip;
{
ty_CallForm t_251 = (t_130 = sl_arg_count(v_self, v_name), sl_call_form(t_130, v_given));
switch (t_251.tag) {
case 1: {
break;
}
case 2: {
{
ty_Type v_receiver = sl_binding_type(v_self, SL_BYTES("self"));
(void)v_receiver;
ty_Type v_expected = sl_argument_type(v_self, v_name, ((size_t)0));
(void)v_expected;
(t_163 = ((!eq_Type(v_receiver, sl_TUnknown())) && sl_has_self(v_self, v_name)), sl_need(v_self, t_163, v_id, SL_BYTES("wrong number of arguments")));
(t_176 = (!sl_mutable_arg(v_self, v_decl, ((size_t)0))), sl_need(v_self, t_176, v_id, SL_BYTES("write mut self explicitly")));
(t_190 = (t_186 = sl_callback_id(v_self, v_expected), (t_186==((size_t)0))), sl_need(v_self, t_190, v_id, SL_BYTES("pass a callback explicitly")));
if ((!(sl_same_type(v_expected, v_receiver) || sl_same_type(v_expected, sl_read_type(v_receiver))))) {
{
(t_217 = sl_source_span(v_self, v_site.f_node), t_225 = sl_diagnostic_type(v_self, v_expected), t_229 = sl_diagnostic_type(v_self, v_receiver), sl_report(v_self, t_217, SL_BYTES("receiver_type"), SL_BYTES("receiver type mismatch"), t_225, t_229, v_name, ((size_t)0)));
}
}
v_skip = ((size_t)1);
}
break;
}
case 3: {
sl_error_at(v_self, v_id, SL_BYTES("wrong number of arguments"));
break;
}
default: abort();
}}
bool v_constructor = ((t_257 = sl_parse_type(v_name), sl_same_type(t_257, v_result)) && sl_record_owner(v_self, v_result));
(void)v_constructor;
{
size_t v_i = ((size_t)0);
size_t stop = v_given;
for (; v_i < stop; ++v_i) {
ty_NodeId v_arg = (t_276 = v_site.f_node, sl_child_at(v_self, t_276, sl_ChildIndex(SL_NEXT_PROVEN(v_i, ((size_t)1)))));
(void)v_arg;
ty_Type v_t = sl_argument_type(v_self, v_name, add(v_i, v_skip));
(void)v_t;
if (sl_slice_loan(v_t)) {
(t_304 = v_arg.f_raw, sl_check_slice_loan(v_self, t_304, v_t, v_name, SL_NEXT_PROVEN(v_i, ((size_t)1))));
} else {
if (sl_mutable_arg(v_self, v_decl, add(v_i, v_skip))) {
(t_327 = v_arg.f_raw, sl_check_place(v_self, t_327, v_t, v_name, SL_NEXT_PROVEN(v_i, ((size_t)1))));
} else {
if (sl_vector_view(v_t)) {
(t_345 = v_arg.f_raw, sl_check_slice_argument(v_self, t_345, v_t, v_name, SL_NEXT_PROVEN(v_i, ((size_t)1))));
} else {
if ((((eq_Type(v_t, sl_TBytes())) && (!sl_compiler_mode(v_self))) && sl_written_bytes(v_self, v_arg.f_raw))) {
(t_375 = v_arg.f_raw, sl_check_written_bytes(v_self, t_375, v_decl, v_name, SL_NEXT_PROVEN(v_i, ((size_t)1))));
} else {
if (((!sl_compiler_mode(v_self)) && sl_integer_output(v_name))) {
(t_397 = v_arg.f_raw, sl_check_integer_argument(v_self, t_397, v_name));
} else {
if ((v_constructor && sl_owner(v_self, v_t))) {
{
if (t_412 = sl_inferred_type(v_self, v_arg.f_raw), (eq_Type(t_412, sl_TUnknown()))) {
(t_420 = v_arg.f_raw, sl_take_owner(v_self, t_420, v_t));
} else {
(t_427 = v_arg.f_raw, sl_concrete_argument(v_self, t_427, v_t, v_name, SL_NEXT_PROVEN(v_i, ((size_t)1))));
}
}
} else {
if ((((eq_Type(v_t, sl_TByteSlot())) && (t_449 = v_arg.f_raw, sl_is_kind(v_self, t_449, sl_KBorrowMut()))) && (!sl_compiler_mode(v_self)))) {
(t_461 = v_arg.f_raw, sl_check_place(v_self, t_461, sl_TByteVec(), v_name, SL_NEXT_PROVEN(v_i, ((size_t)1))));
} else {
if (t_475 = sl_template_of(v_self, v_id), (t_475!=((size_t)0))) {
(t_483 = v_arg.f_raw, sl_concrete_argument(v_self, t_483, v_t, v_name, SL_NEXT_PROVEN(v_i, ((size_t)1))));
} else {
(t_497 = v_arg.f_raw, sl_check_as(v_self, t_497, v_t, v_name, SL_NEXT_PROVEN(v_i, ((size_t)1))));
}
}
}
}
}
}
}
}
}}
sl_set_receiver(v_self, v_id, (v_skip==((size_t)1)));
sl_annotate(v_self, v_id, v_result);
}
}
static void sl_check_local(Compiler * v_self, size_t v_id, ty_NodeKind v_k) {
(void)v_self;
(void)v_id;
(void)v_k;
size_t t_50;
bool t_106;
ty_Type t_101;
bool t_127;
size_t t_116;
bool t_141;
size_t t_137;
bool t_153;
size_t t_245;
size_t t_255;
bool t_288;
size_t t_300;
size_t t_316;
{
ty_Type v_ty = sl_binding_type(v_self, sl_spelling(v_self, v_id, ((size_t)0)));
(void)v_ty;
if ((((eq_NodeKind(v_k, sl_KVariable())) && (eq_Type(v_ty, sl_TUnknown()))) && sl_empty_variant(v_self, sl_spelling(v_self, v_id, ((size_t)0))))) {
{
(t_50 = sl_child(v_self, v_id, ((size_t)0)), sl_set_fact(v_self, t_50, sl_EmptyConstructor()));
sl_annotate(v_self, v_id, sl_return_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))));
}
} else {
if (((eq_NodeKind(v_k, sl_KVariable())) || (eq_NodeKind(v_k, sl_KBorrowMut())))) {
{
(t_106 = (((!eq_Type(v_ty, sl_TUnknown())) || (!eq_NodeKind(v_k, sl_KVariable()))) || (t_101 = sl_return_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))), (eq_Type(t_101, sl_TUnknown())))), sl_need(v_self, t_106, v_id, SL_BYTES("a function needs a type here, as in let f:Handler=name")));
(t_127 = ((t_116 = sl_arity(v_self, v_id), (t_116==((size_t)1))) || (!eq_NodeKind(v_k, sl_KBorrowMut()))), sl_need(v_self, t_127, v_id, SL_BYTES("a mut field argument requires a writable parameter")));
(t_141 = (t_137 = sl_arity(v_self, v_id), (t_137==((size_t)1))), sl_need(v_self, t_141, v_id, SL_BYTES("expected a writable field argument")));
(t_153 = (!eq_Type(v_ty, sl_TUnknown())), sl_need(v_self, t_153, v_id, SL_BYTES("unknown local")));
ty_Type v_read = sl_read_type(v_ty);
(void)v_read;
sl_annotate(v_self, v_id, ((eq_NodeKind(v_k, sl_KVariable())) ? v_read : (((eq_Type(v_read, sl_TByteVec())) && sl_writable(v_self, sl_spelling(v_self, v_id, ((size_t)0)))) ? sl_TByteSlot() : v_ty)));
}
} else {
if (((!sl_compiler_mode(v_self)) && (eq_NodeKind(v_k, sl_KSlice())))) {
sl_check_slice(v_self, v_id);
} else {
if (((eq_NodeKind(v_k, sl_KIndex())) && (sl_vector(sl_read_type(v_ty)) || sl_vector_view(sl_read_type(v_ty))))) {
{
ty_Type v_t = sl_read_type(v_ty);
(void)v_t;
(t_245 = sl_child(v_self, v_id, ((size_t)0)), sl_annotate(v_self, t_245, v_t));
(t_255 = sl_child(v_self, v_id, ((size_t)1)), sl_check(v_self, t_255, sl_TUsize()));
sl_annotate(v_self, v_id, sl_element(v_t));
}
} else {
{
(t_288 = ((eq_Type(v_ty, sl_TBytes())) || ((eq_Type(v_ty, sl_TByteView())) && (eq_NodeKind(v_k, sl_KIndex())))), sl_need(v_self, t_288, v_id, SL_BYTES("expected a byte slice or vector")));
(t_300 = sl_child(v_self, v_id, ((size_t)1)), sl_check(v_self, t_300, sl_TUsize()));
if (eq_NodeKind(v_k, sl_KSlice())) {
{
(t_316 = sl_child(v_self, v_id, ((size_t)2)), sl_check(v_self, t_316, sl_TUsize()));
}
}
sl_annotate(v_self, v_id, ((eq_NodeKind(v_k, sl_KIndex())) ? sl_TU8() : sl_TBytes()));
}
}
}
}
}
}
}
static void sl_check_op(Compiler * v_self, size_t v_id, ty_NodeKind v_k, ty_Type v_want) {
(void)v_self;
(void)v_id;
(void)v_k;
(void)v_want;
size_t t_30;
bool t_50;
size_t t_46;
bool t_121;
size_t t_196;
bool t_261;
bool t_306;
{
size_t v_first = sl_child(v_self, v_id, ((size_t)0));
(void)v_first;
size_t v_last = sl_child(v_self, v_id, (t_30 = sl_arity(v_self, v_id), sub(t_30, ((size_t)1))));
(void)v_last;
if (eq_NodeKind(v_k, sl_KCompare())) {
{
(t_50 = (t_46 = sl_arity(v_self, v_id), (t_46==((size_t)3))), sl_need(v_self, t_50, v_id, SL_BYTES("chained comparisons are unsupported")));
sl_check_pair(v_self, v_first, v_last, sl_TUnknown());
ty_Type v_ty = sl_inferred_type(v_self, v_first);
(void)v_ty;
Bytes v_op = sl_spelling(v_self, v_id, ((size_t)1));
(void)v_op;
bool v_eq = (equal(v_op, SL_BYTES("==")) || equal(v_op, SL_BYTES("!=")));
(void)v_eq;
if ((v_eq && (!sl_scalar(v_self, v_ty)))) {
sl_require_equality(v_self, v_ty, v_id);
} else {
(t_121 = ((v_eq || sl_arithmetic_type(v_self, v_ty)) || (eq_Type(v_ty, sl_TU8()))), sl_need(v_self, t_121, v_id, SL_BYTES("unsupported comparison")));
}
sl_annotate(v_self, v_id, sl_TBool());
}
} else {
if (((eq_NodeKind(v_k, sl_KBoth())) || (eq_NodeKind(v_k, sl_KEither())))) {
{
sl_check_pair(v_self, v_first, v_last, sl_TBool());
sl_mark_guarded(v_self, v_id);
sl_annotate(v_self, v_id, sl_TBool());
}
} else {
if (((eq_NodeKind(v_k, sl_KBinary())) && sl_integer_mode(sl_spelling(v_self, v_id, ((size_t)1))))) {
{
ty_Type v_t = ((sl_result_key(v_want) && sl_fallible_integer(v_self, v_id)) ? (t_196 = sl_type_id(v_self, v_want), sl_child_type(v_self, t_196, ((size_t)1))) : v_want);
(void)v_t;
sl_check_integer_mode(v_self, v_id, v_t);
}
} else {
if (((eq_NodeKind(v_k, sl_KBinary())) && sl_bitwise(sl_spelling(v_self, v_id, ((size_t)1))))) {
sl_check_bitwise(v_self, v_id, v_want);
} else {
{
sl_check_pair(v_self, v_first, v_last, (((!sl_compiler_mode(v_self)) && sl_arithmetic_type(v_self, v_want)) ? v_want : sl_TUnknown()));
ty_Type v_ty = sl_inferred_type(v_self, v_first);
(void)v_ty;
(t_261 = sl_arithmetic_type(v_self, v_ty), sl_need(v_self, t_261, v_id, SL_BYTES("arithmetic requires integers or f64")));
if (eq_NodeKind(v_k, sl_KBinary())) {
{
Bytes v_op = sl_spelling(v_self, v_id, ((size_t)1));
(void)v_op;
(t_306 = ((equal(v_op, SL_BYTES("*")) || equal(v_op, SL_BYTES("/"))) || (equal(v_op, SL_BYTES("%")) && sl_integer_type(v_ty))), sl_need(v_self, t_306, v_id, SL_BYTES("unsupported operator")));
}
}
sl_annotate(v_self, v_id, v_ty);
}
}
}
}
}
}
}
static void sl_check_member(Compiler * v_self, size_t v_id, bool v_nested, Bytes v_callee, size_t v_argument) {
(void)v_self;
(void)v_id;
(void)v_nested;
(void)v_callee;
(void)v_argument;
{
sl_check_field(v_self, v_id, v_nested);
if (((sl_compiler_mode(v_self) && sl_resource(sl_inferred_type(v_self, v_id))) && sl_context_type(sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0)))))) {
{
sl_check_state_handle(v_self, v_id, v_callee, v_argument);
}
}
}
}
static void sl_check_invocation(Compiler * v_self, size_t v_id, ty_Type v_want) {
(void)v_self;
(void)v_id;
(void)v_want;
size_t t_70;
if ((sl_result_key(v_want) && sl_result_case(sl_original(v_self, sl_child(v_self, v_id, ((size_t)0)))))) {
sl_check_constructor(v_self, v_id, v_want);
} else {
if (sl_vector_new(v_self, v_id)) {
sl_check_vector_new(v_self, v_id);
} else {
if (sl_generic_call(v_self, v_id)) {
sl_check_generic(v_self, v_id, v_want);
} else {
if (sl_needs_context(v_self, v_id)) {
sl_error_at(v_self, v_id, SL_BYTES("cannot infer Result type"));
} else {
if (t_70 = sl_callback_id(v_self, sl_binding_type(v_self, sl_spelling(v_self, v_id, ((size_t)0)))), (t_70!=((size_t)0))) {
sl_check_callback(v_self, v_id, sl_callback_id(v_self, sl_binding_type(v_self, sl_spelling(v_self, v_id, ((size_t)0)))));
} else {
if (sl_parallel_fold(sl_spelling(v_self, v_id, ((size_t)0)))) {
sl_check_fold(v_self, v_id);
} else {
if (((!sl_compiler_mode(v_self)) && sl_integer_type(sl_child_type(v_self, v_id, ((size_t)0))))) {
sl_check_conversion(v_self, v_id);
} else {
sl_check_call(v_self, sl_call_site(v_self, sl_NodeId(v_id)));
}
}
}
}
}
}
}
}
static void sl_bad_expr(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
sl_error_at(v_self, v_id, (sl_is_kind(v_self, v_id, sl_KBlock()) ? SL_BYTES("a block in braces gives no value here. Write if c then a else b, or put the value on the line below the if") : SL_BYTES("unsupported expression")));
}
static void sl_check(Compiler * v_self, size_t v_id, ty_Type v_want) {
(void)v_self;
(void)v_id;
(void)v_want;
sl_check_as(v_self, v_id, v_want, SL_BYTES(""), ((size_t)0));
}
static void sl_check_as(Compiler * v_self, size_t v_id, ty_Type v_want, Bytes v_callee, size_t v_argument) {
(void)v_self;
(void)v_id;
(void)v_want;
(void)v_callee;
(void)v_argument;
ty_Type t_37;
size_t t_46;
ty_Type t_164;
size_t t_176;
bool t_284;
size_t t_280;
size_t t_296;
size_t t_320;
size_t t_345;
size_t t_466;
bool t_497;
bool t_515;
ty_Type t_547;
Bytes t_558;
ty_Span t_597;
Bytes t_607;
ty_Span t_647;
Bytes t_655;
Bytes t_659;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if ((((eq_NodeKind(v_k, sl_KVariable())) && (t_37 = sl_binding_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))), (eq_Type(t_37, sl_TUnknown())))) && (t_46 = sl_callback_id(v_self, v_want), (t_46==((size_t)0))))) {
{
sl_resolve_bare(v_self, v_id);
}
}
if (sl_supplies_callback(v_self, v_id, v_want)) {
{
if (eq_NodeKind(v_k, sl_KLambda())) {
sl_lift_lambda(v_self, v_id, v_want);
} else {
sl_supply_callback(v_self, v_id, v_want);
}
}
} else {
{
ty_NodeKind t_455 = v_k;
switch (t_455.tag) {
case 51: {
{
bool v_byte = (eq_Type(v_want, sl_TU8()));
(void)v_byte;
ty_Type v_t = ((v_byte || ((!sl_compiler_mode(v_self)) && sl_integer_type(v_want))) ? v_want : sl_TUsize());
(void)v_t;
sl_check_literal(v_self, v_id, v_t, false);
}
break;
}
case 52: {
if ((!sl_compiler_mode(v_self))) {
sl_annotate(v_self, v_id, sl_TF64());
} else {
sl_bad_expr(v_self, v_id);
}
break;
}
case 53: {
sl_annotate(v_self, v_id, sl_TBytes());
break;
}
case 54: case 55: {
sl_annotate(v_self, v_id, sl_TBool());
break;
}
case 56: {
if (((t_164 = sl_binding_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))), (eq_Type(t_164, sl_TUnknown()))) && (t_176 = sl_callable_template(v_self, sl_spelling(v_self, v_id, ((size_t)0))), (t_176!=((size_t)0))))) {
sl_check_generic(v_self, v_id, v_want);
} else {
sl_check_local(v_self, v_id, v_k);
}
break;
}
case 57: case 58: case 59: {
sl_check_local(v_self, v_id, v_k);
break;
}
case 61: case 60: {
sl_check_member(v_self, v_id, false, v_callee, v_argument);
break;
}
case 62: {
sl_check_member(v_self, v_id, true, v_callee, v_argument);
break;
}
case 63: {
sl_check_slot(v_self, v_id);
break;
}
case 66: {
sl_check_try(v_self, v_id, v_want);
break;
}
case 47: {
if (sl_compiler_mode(v_self)) {
sl_bad_expr(v_self, v_id);
} else {
sl_check_match(v_self, v_id, v_want, true);
}
break;
}
case 64: {
sl_check_invocation(v_self, v_id, v_want);
break;
}
case 65: {
sl_check_method(v_self, v_id);
break;
}
case 46: {
{
(t_284 = (t_280 = sl_arity(v_self, v_id), (t_280==((size_t)3))), sl_need(v_self, t_284, v_id, SL_BYTES("guard needs an else branch to produce a value")));
(t_296 = sl_child(v_self, v_id, ((size_t)0)), sl_check(v_self, t_296, sl_TBool()));
sl_mark_guarded(v_self, v_id);
size_t v_yes = sl_child(v_self, v_id, ((size_t)1));
(void)v_yes;
(t_320 = sl_child(v_self, v_id, ((size_t)2)), sl_check_pair(v_self, v_yes, t_320, v_want));
ty_Type v_ty = sl_inferred_type(v_self, v_yes);
(void)v_ty;
sl_annotate(v_self, v_id, v_ty);
}
break;
}
case 67: {
{
(t_345 = sl_child(v_self, v_id, ((size_t)0)), sl_check(v_self, t_345, sl_TBool()));
sl_annotate(v_self, v_id, sl_TBool());
}
break;
}
case 68: {
if ((!sl_compiler_mode(v_self))) {
sl_check_minus(v_self, v_id, v_want);
} else {
sl_bad_expr(v_self, v_id);
}
break;
}
case 79: {
sl_check_complement(v_self, v_id, v_want);
break;
}
case 69: case 70: case 71: case 72: case 73: case 74: {
sl_check_op(v_self, v_id, v_k, v_want);
break;
}
case 1: case 2: case 3: case 4: case 5: case 6: case 7: case 8: case 9: case 10: case 11: case 12: case 13: case 14: case 15: case 16: case 17: case 18: case 19: case 20: case 21: case 22: case 23: case 24: case 25: case 26: case 27: case 28: case 29: case 30: case 31: case 32: case 77: case 78: case 33: case 34: case 35: case 36: case 37: case 38: case 39: case 40: case 41: case 42: case 43: case 44: case 45: case 48: case 49: case 76: case 50: case 75: {
sl_bad_expr(v_self, v_id);
break;
}
default: abort();
}}
}
ty_Type v_actual = sl_inferred_type(v_self, v_id);
(void)v_actual;
if (((t_466 = sl_callback_id(v_self, v_actual), (t_466!=((size_t)0))) && (!sl_function_value(v_self, v_actual)))) {
{
(t_497 = (sl_same_type(v_actual, v_want) && ((eq_NodeKind(v_k, sl_KVariable())) || (eq_NodeKind(v_k, sl_KLambda())))), sl_need(v_self, t_497, v_id, SL_BYTES("callback escapes its parameter")));
}
}
if (sl_owner_result(v_self, v_actual)) {
{
(t_515 = (eq_NodeKind(v_k, sl_KCall())), sl_need(v_self, t_515, v_id, SL_BYTES("an owned Result requires a direct call")));
}
}
if (sl_scoped_type(v_self, v_actual)) {
{
sl_check_scoped_operand(v_self, v_id, v_actual, v_want);
}
}
if (((eq_NodeKind(v_k, sl_KBorrowMut())) && (t_547 = sl_read_type(v_actual), sl_same_type(t_547, v_actual)))) {
{
Bytes v_code = ((t_558 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_558, SL_BYTES("self"))) ? SL_BYTES("receiver_type") : SL_BYTES("borrow_mode"));
(void)v_code;
Bytes v_mode = (((eq_Type(v_want, sl_TCompilerMut())) || (eq_Type(v_want, sl_TParserMut()))) ? sl_type_key(v_want) : SL_BYTES("mutable context"));
(void)v_mode;
(t_597 = sl_source_span(v_self, sl_NodeId(v_id)), t_607 = sl_diagnostic_type(v_self, v_actual), sl_report(v_self, t_597, v_code, SL_BYTES("cannot borrow mutably"), v_mode, t_607, v_callee, v_argument));
}
} else {
if (((!eq_Type(v_want, sl_TUnknown())) && (!sl_same_type(v_actual, v_want)))) {
{
Bytes v_code = ((v_argument>((size_t)0)) ? SL_BYTES("argument_type") : SL_BYTES("type_mismatch"));
(void)v_code;
(t_647 = sl_source_span(v_self, sl_NodeId(v_id)), t_655 = sl_diagnostic_type(v_self, v_want), t_659 = sl_diagnostic_type(v_self, v_actual), sl_report(v_self, t_647, v_code, SL_BYTES("type mismatch"), t_655, t_659, v_callee, v_argument));
}
}
}
}
}
static size_t sl_end_of(Bytes v_s, size_t v_start, Bytes v_stop) {
(void)v_s;
(void)v_start;
(void)v_stop;
size_t v_i = v_start;
(void)v_i;
while (((v_i<v_s.len) && (!sl_contains(v_stop, at(v_s, v_i))))) {
size_t before = sub(v_s.len, v_i);
v_i = add(v_i, ((size_t)1));
progress(v_s.len, before, v_i);
}
return v_i;
}
static void sl_provide(Compiler * v_self, Bytes v_result, Bytes v_args, Bytes v_names) {
(void)v_self;
(void)v_result;
(void)v_args;
(void)v_names;
size_t t_37;
Bytes t_57;
size_t t_84;
{
bool v_method = sl_starts_with(v_args, ((size_t)0), SL_BYTES("self "));
(void)v_method;
size_t v_i = ((size_t)0);
(void)v_i;
while (v_i<v_names.len) {
size_t before = (t_37 = add(v_names.len, ((size_t)1)), sub(t_37, v_i));
size_t v_end = sl_end_of(v_names, v_i, SL_BYTES(" "));
(void)v_end;
(t_57 = slice(v_names, v_i, v_end), sl_declare(v_self, t_57, v_result, v_method));
size_t v_j = (v_method ? ((size_t)5) : ((size_t)0));
(void)v_j;
while (v_j<v_args.len) {
size_t before = (t_84 = add(v_args.len, ((size_t)1)), sub(t_84, v_j));
size_t v_next = sl_end_of(v_args, v_j, SL_BYTES(","));
(void)v_next;
sl_parameter(v_self, slice(v_args, v_j, v_next));
v_j = add(v_next, ((size_t)1));
progress(t_84, before, v_j);
}
v_i = add(v_end, ((size_t)1));
progress(t_37, before, v_i);
}
}
}
static void sl_native(Compiler * v_self, size_t v_mask, Bytes v_result, Bytes v_args, Bytes v_names) {
(void)v_self;
(void)v_mask;
(void)v_result;
(void)v_args;
(void)v_names;
size_t t_19;
(t_19 = add(v_mask, ((size_t)1024)), sl_service(v_self, t_19, v_result, v_args, v_names));
}
static void sl_prelude(Compiler * v_self) {
(void)v_self;
size_t t_138;
size_t t_151;
size_t t_224;
size_t t_267;
size_t t_280;
size_t t_293;
size_t t_329;
size_t t_326;
size_t t_345;
size_t t_342;
size_t t_371;
size_t t_368;
size_t t_384;
size_t t_407;
size_t t_423;
size_t t_420;
size_t t_439;
size_t t_436;
size_t t_468;
size_t t_465;
size_t t_462;
size_t t_481;
size_t t_494;
size_t t_607;
size_t t_690;
size_t t_703;
size_t t_756;
size_t t_769;
size_t t_782;
size_t t_795;
size_t t_848;
size_t t_861;
size_t t_884;
size_t t_907;
size_t t_930;
size_t t_943;
size_t t_986;
size_t t_1009;
size_t t_1052;
size_t t_1065;
size_t t_1104;
size_t t_1101;
size_t t_1098;
size_t t_1123;
size_t t_1120;
size_t t_1117;
size_t t_1146;
size_t t_1159;
size_t t_1182;
size_t t_1195;
size_t t_1208;
size_t t_1221;
size_t t_1244;
size_t t_1287;
size_t t_1300;
size_t t_1326;
size_t t_1323;
size_t t_1342;
size_t t_1339;
size_t t_1358;
size_t t_1355;
size_t t_1421;
size_t t_1434;
size_t t_1447;
size_t t_1460;
size_t t_1473;
size_t t_1521;
{
size_t v_pure = ((size_t)0);
(void)v_pure;
size_t v_io = ((size_t)1);
(void)v_io;
size_t v_fs = ((size_t)2);
(void)v_fs;
size_t v_alloc = ((size_t)4);
(void)v_alloc;
size_t v_args = ((size_t)8);
(void)v_args;
size_t v_clock = ((size_t)16);
(void)v_clock;
size_t v_state = ((size_t)32);
(void)v_state;
size_t v_parallel = ((size_t)64);
(void)v_parallel;
size_t v_env = ((size_t)128);
(void)v_env;
size_t v_serial = ((size_t)512);
(void)v_serial;
size_t v_shared = add(v_serial, v_state);
(void)v_shared;
sl_service(v_self, v_pure, SL_BYTES("Bool"), SL_BYTES("self Bytes,u8"), SL_BYTES("contains"));
sl_service(v_self, v_pure, SL_BYTES("Bool"), SL_BYTES("self Bytes,usize,Bytes"), SL_BYTES("starts_with"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("u8"), SL_BYTES("widen"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("usize,usize"), SL_BYTES("mul div rem"));
sl_service(v_self, v_io, SL_BYTES("Unit"), SL_BYTES("usize"), SL_BYTES("print_num write_num"));
sl_service(v_self, v_io, SL_BYTES("Unit"), SL_BYTES("Bytes"), SL_BYTES("print_line print_bytes"));
sl_service(v_self, v_alloc, SL_BYTES("ByteVec"), SL_BYTES(""), SL_BYTES("byte_vec"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("ByteVec"), SL_BYTES("vec_len"));
(t_138 = add(v_alloc, v_state), sl_service(v_self, t_138, SL_BYTES("Unit"), SL_BYTES("mut ByteVec,u8"), SL_BYTES("vec_push")));
(t_151 = add(v_alloc, v_state), sl_service(v_self, t_151, SL_BYTES("Unit"), SL_BYTES("mut ByteVec,Bytes"), SL_BYTES("vec_extend")));
sl_service(v_self, v_state, SL_BYTES("Unit"), SL_BYTES("mut ByteVec"), SL_BYTES("vec_clear"));
sl_service(v_self, v_alloc, SL_BYTES("Bytes"), SL_BYTES("ByteVec"), SL_BYTES("vec_bytes"));
sl_service(v_self, v_pure, SL_BYTES("ByteView"), SL_BYTES("ByteVec"), SL_BYTES("vec_view"));
sl_service(v_self, v_alloc, SL_BYTES("Bytes"), SL_BYTES("ByteView"), SL_BYTES("view_bytes"));
sl_service(v_self, v_io, SL_BYTES("Unit"), SL_BYTES("ByteView"), SL_BYTES("print_view"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("Bytes"), SL_BYTES("utf8_error parse_num real_end"));
(t_224 = add(v_io, v_serial), sl_service(v_self, t_224, SL_BYTES("Unit"), SL_BYTES("Bytes,usize"), SL_BYTES("report_error")));
sl_service(v_self, v_args, SL_BYTES("usize"), SL_BYTES(""), SL_BYTES("argc"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES(""), SL_BYTES("usize_max"));
sl_service(v_self, v_clock, SL_BYTES("usize"), SL_BYTES(""), SL_BYTES("monotonic_ms unix_seconds"));
(t_267 = add(v_fs, v_alloc), sl_native(v_self, t_267, SL_BYTES("Bytes"), SL_BYTES("Bytes"), SL_BYTES("real_path")));
(t_280 = add(v_fs, v_state), sl_native(v_self, t_280, SL_BYTES("usize"), SL_BYTES("Bytes,Words"), SL_BYTES("stat_path")));
(t_293 = add(v_fs, v_alloc), sl_native(v_self, t_293, SL_BYTES("FileMapping"), SL_BYTES("Bytes"), SL_BYTES("try_mapping")));
sl_native(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("FileMapping"), SL_BYTES("mapping_error"));
sl_native(v_self, v_pure, SL_BYTES("Bytes"), SL_BYTES("FileMapping"), SL_BYTES("mapping_bytes"));
(t_329 = (t_326 = add(v_io, v_fs), add(t_326, v_alloc)), sl_native(v_self, t_329, SL_BYTES("Input"), SL_BYTES("Bytes"), SL_BYTES("open_input")));
(t_345 = (t_342 = add(v_io, v_fs), add(t_342, v_state)), sl_native(v_self, t_345, SL_BYTES("Unit"), SL_BYTES("Input,Bytes"), SL_BYTES("input_reopen")));
sl_native(v_self, v_shared, SL_BYTES("usize"), SL_BYTES("Input"), SL_BYTES("input_error"));
(t_371 = (t_368 = add(v_io, v_alloc), add(t_368, v_shared)), sl_native(v_self, t_371, SL_BYTES("Bytes"), SL_BYTES("Input,usize"), SL_BYTES("input_chunk")));
(t_384 = add(v_io, v_shared), sl_native(v_self, t_384, SL_BYTES("Unit"), SL_BYTES("Input"), SL_BYTES("input_close")));
sl_service(v_self, v_args, SL_BYTES("Bytes"), SL_BYTES("usize"), SL_BYTES("arg"));
(t_407 = add(v_alloc, v_serial), sl_service(v_self, t_407, SL_BYTES("Bytes"), SL_BYTES("usize"), SL_BYTES("number_text error_text")));
(t_423 = (t_420 = add(v_io, v_alloc), add(t_420, v_serial)), sl_service(v_self, t_423, SL_BYTES("Bytes"), SL_BYTES("usize"), SL_BYTES("stdin_chunk")));
(t_439 = (t_436 = add(v_io, v_fs), add(t_436, v_alloc)), sl_native(v_self, t_439, SL_BYTES("Bytes"), SL_BYTES("Bytes"), SL_BYTES("read_file map_file")));
sl_native(v_self, v_alloc, SL_BYTES("Bytes"), SL_BYTES("Bytes"), SL_BYTES("unpack"));
(t_468 = (t_465 = (t_462 = add(v_io, v_fs), add(t_462, v_alloc)), add(t_465, v_state)), sl_native(v_self, t_468, SL_BYTES("usize"), SL_BYTES("Buffer,Bytes"), SL_BYTES("read_into")));
(t_481 = add(v_fs, v_alloc), sl_native(v_self, t_481, SL_BYTES("Bytes"), SL_BYTES("Bytes,usize"), SL_BYTES("read_prefix")));
(t_494 = add(v_io, v_serial), sl_service(v_self, t_494, SL_BYTES("Unit"), SL_BYTES("Bytes"), SL_BYTES("err_line err_bytes")));
sl_service(v_self, v_io, SL_BYTES("Unit"), SL_BYTES("u8"), SL_BYTES("write_byte"));
sl_service(v_self, v_pure, SL_BYTES("u8"), SL_BYTES("usize"), SL_BYTES("narrow"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("Bytes,usize,u8"), SL_BYTES("find_byte rfind_byte"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("Bytes,u8"), SL_BYTES("count_byte"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("Bytes,usize,Bytes"), SL_BYTES("find_bytes find_any skip_any find_ascii_fold"));
sl_service(v_self, v_pure, SL_BYTES("u64"), SL_BYTES("Bytes,usize,u8"), SL_BYTES("mark_byte"));
sl_service(v_self, v_pure, SL_BYTES("u64"), SL_BYTES("Bytes,usize,Bytes"), SL_BYTES("mark_any"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("u64"), SL_BYTES("trailing_zeros"));
sl_service(v_self, v_pure, SL_BYTES("Bool"), SL_BYTES("Bytes,Bytes"), SL_BYTES("ascii_eq"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("Bytes,Bytes"), SL_BYTES("compare_bytes"));
(t_607 = add(v_alloc, v_serial), sl_service(v_self, t_607, SL_BYTES("Bytes"), SL_BYTES("Bytes,Bytes"), SL_BYTES("join_bytes")));
sl_service(v_self, v_pure, SL_BYTES("f64"), SL_BYTES("usize"), SL_BYTES("real"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("f64"), SL_BYTES("real_uint real_lo real_hi"));
sl_service(v_self, v_pure, SL_BYTES("Bool"), SL_BYTES("f64"), SL_BYTES("real_fits real_finite"));
sl_service(v_self, v_pure, SL_BYTES("f64"), SL_BYTES("f64"), SL_BYTES("real_trunc"));
sl_service(v_self, v_pure, SL_BYTES("f64"), SL_BYTES("f64,f64"), SL_BYTES("real_pow real_rem"));
sl_service(v_self, v_pure, SL_BYTES("f64"), SL_BYTES("usize,usize"), SL_BYTES("real_bits"));
sl_service(v_self, v_pure, SL_BYTES("f64"), SL_BYTES("Bytes"), SL_BYTES("parse_real"));
(t_690 = add(v_alloc, v_serial), sl_service(v_self, t_690, SL_BYTES("Bytes"), SL_BYTES("f64"), SL_BYTES("real_text")));
(t_703 = add(v_alloc, v_serial), sl_service(v_self, t_703, SL_BYTES("Bytes"), SL_BYTES("f64,Bytes,usize"), SL_BYTES("real_format")));
sl_native(v_self, v_serial, SL_BYTES("Bool"), SL_BYTES(""), SL_BYTES("pcre_available"));
sl_service(v_self, v_pure, SL_BYTES("Unit"), SL_BYTES("Bool,Bytes"), SL_BYTES("assert"));
sl_service(v_self, v_pure, SL_BYTES("Bool"), SL_BYTES("Bytes"), SL_BYTES("is_ascii"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("Bytes,usize"), SL_BYTES("find_non_ascii"));
(t_756 = add(v_alloc, v_serial), sl_service(v_self, t_756, SL_BYTES("Pattern"), SL_BYTES("Bytes,Bool"), SL_BYTES("regex_compile")));
(t_769 = add(v_alloc, v_serial), sl_native(v_self, t_769, SL_BYTES("Pattern"), SL_BYTES("Bytes,Bool"), SL_BYTES("pcre_compile pcre_bytes_compile")));
(t_782 = add(v_alloc, v_serial), sl_service(v_self, t_782, SL_BYTES("Bytes"), SL_BYTES("Bytes,Bool"), SL_BYTES("regex_error")));
(t_795 = add(v_alloc, v_serial), sl_native(v_self, t_795, SL_BYTES("Bytes"), SL_BYTES("Bytes,Bool"), SL_BYTES("pcre_error pcre_bytes_error")));
sl_service(v_self, v_pure, SL_BYTES("Bool"), SL_BYTES("Pattern,Bytes"), SL_BYTES("regex_test"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("Pattern,Bytes,usize"), SL_BYTES("regex_start regex_end"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("Pattern,Bytes,usize,usize"), SL_BYTES("regex_capture_start regex_capture_end"));
sl_service(v_self, v_serial, SL_BYTES("Bool"), SL_BYTES("Bytes,Bytes,Bool"), SL_BYTES("glob_test"));
(t_848 = add(v_alloc, v_serial), sl_service(v_self, t_848, SL_BYTES("Buffer"), SL_BYTES(""), SL_BYTES("buffer")));
(t_861 = add(v_alloc, v_shared), sl_service(v_self, t_861, SL_BYTES("Unit"), SL_BYTES("Buffer,u8"), SL_BYTES("buf_push")));
sl_service(v_self, v_shared, SL_BYTES("Unit"), SL_BYTES("Buffer,usize"), SL_BYTES("buf_truncate"));
(t_884 = add(v_alloc, v_shared), sl_service(v_self, t_884, SL_BYTES("Unit"), SL_BYTES("Buffer,Bytes"), SL_BYTES("buf_append")));
sl_service(v_self, v_shared, SL_BYTES("Unit"), SL_BYTES("Buffer"), SL_BYTES("buf_clear"));
(t_907 = add(v_io, v_shared), sl_service(v_self, t_907, SL_BYTES("Unit"), SL_BYTES("Buffer"), SL_BYTES("buf_write")));
sl_service(v_self, v_shared, SL_BYTES("usize"), SL_BYTES("Buffer"), SL_BYTES("buf_size"));
(t_930 = add(v_alloc, v_shared), sl_service(v_self, t_930, SL_BYTES("Bytes"), SL_BYTES("Buffer"), SL_BYTES("buf_bytes buf_take_bytes")));
(t_943 = add(v_alloc, v_serial), sl_service(v_self, t_943, SL_BYTES("Words"), SL_BYTES("usize"), SL_BYTES("words")));
sl_service(v_self, v_shared, SL_BYTES("usize"), SL_BYTES("Words"), SL_BYTES("word_len word_pop"));
sl_service(v_self, v_shared, SL_BYTES("usize"), SL_BYTES("Words,usize"), SL_BYTES("word_get"));
sl_service(v_self, v_shared, SL_BYTES("Unit"), SL_BYTES("Words,usize,usize"), SL_BYTES("word_set"));
(t_986 = add(v_alloc, v_shared), sl_service(v_self, t_986, SL_BYTES("Unit"), SL_BYTES("Words,usize"), SL_BYTES("word_push")));
sl_service(v_self, v_shared, SL_BYTES("Unit"), SL_BYTES("Words,usize"), SL_BYTES("word_truncate"));
(t_1009 = add(v_alloc, v_serial), sl_service(v_self, t_1009, SL_BYTES("WordHeap"), SL_BYTES("usize"), SL_BYTES("word_heap")));
sl_service(v_self, v_shared, SL_BYTES("usize"), SL_BYTES("WordHeap"), SL_BYTES("heap_len"));
sl_service(v_self, v_shared, SL_BYTES("usize"), SL_BYTES("WordHeap,usize"), SL_BYTES("heap_get"));
sl_service(v_self, v_shared, SL_BYTES("Unit"), SL_BYTES("WordHeap,usize,usize"), SL_BYTES("heap_set"));
(t_1052 = add(v_alloc, v_serial), sl_service(v_self, t_1052, SL_BYTES("Bool"), SL_BYTES("WordHeap,WordMap,usize"), SL_BYTES("heap_share")));
(t_1065 = add(v_alloc, v_shared), sl_service(v_self, t_1065, SL_BYTES("usize"), SL_BYTES("WordHeap,usize"), SL_BYTES("heap_part")));
sl_service(v_self, v_shared, SL_BYTES("usize"), SL_BYTES("WordHeap,usize,usize"), SL_BYTES("heap_add heap_wait"));
sl_service(v_self, v_shared, SL_BYTES("Bool"), SL_BYTES("WordHeap,usize,usize,usize"), SL_BYTES("heap_swap"));
(t_1104 = (t_1101 = (t_1098 = add(v_io, v_fs), add(t_1098, v_alloc)), add(t_1101, v_shared)), sl_native(v_self, t_1104, SL_BYTES("usize"), SL_BYTES("WordHeap,WordMap"), SL_BYTES("state_open")));
(t_1123 = (t_1120 = (t_1117 = add(v_io, v_fs), add(t_1117, v_alloc)), add(t_1120, v_shared)), sl_native(v_self, t_1123, SL_BYTES("Bool"), SL_BYTES("WordHeap,WordMap,Bytes,Bool,Bytes,usize"), SL_BYTES("state_save")));
sl_native(v_self, v_shared, SL_BYTES("Bool"), SL_BYTES(""), SL_BYTES("state_wanted"));
(t_1146 = add(v_alloc, v_shared), sl_native(v_self, t_1146, SL_BYTES("Bytes"), SL_BYTES(""), SL_BYTES("state_changes")));
(t_1159 = add(v_io, v_shared), sl_native(v_self, t_1159, SL_BYTES("Unit"), SL_BYTES(""), SL_BYTES("state_restart")));
sl_native(v_self, v_alloc, SL_BYTES("Bytes"), SL_BYTES("Bytes"), SL_BYTES("state_hash"));
(t_1182 = add(v_alloc, v_serial), sl_service(v_self, t_1182, SL_BYTES("Strings"), SL_BYTES(""), SL_BYTES("strings")));
(t_1195 = add(v_alloc, v_shared), sl_service(v_self, t_1195, SL_BYTES("Unit"), SL_BYTES("Strings,usize,Bytes"), SL_BYTES("text_set")));
(t_1208 = add(v_alloc, v_shared), sl_service(v_self, t_1208, SL_BYTES("Bytes"), SL_BYTES("Strings,usize"), SL_BYTES("text_get")));
(t_1221 = add(v_alloc, v_shared), sl_service(v_self, t_1221, SL_BYTES("Unit"), SL_BYTES("Buffer,Strings,usize"), SL_BYTES("text_append")));
sl_service(v_self, v_shared, SL_BYTES("usize"), SL_BYTES("Strings,usize"), SL_BYTES("text_length"));
(t_1244 = add(v_alloc, v_serial), sl_service(v_self, t_1244, SL_BYTES("WordMap"), SL_BYTES(""), SL_BYTES("word_map")));
sl_service(v_self, v_shared, SL_BYTES("usize"), SL_BYTES("WordMap"), SL_BYTES("map_len"));
sl_service(v_self, v_shared, SL_BYTES("usize"), SL_BYTES("WordMap,Bytes"), SL_BYTES("map_get"));
sl_service(v_self, v_shared, SL_BYTES("Bool"), SL_BYTES("WordMap,Bytes"), SL_BYTES("map_has"));
(t_1287 = add(v_alloc, v_shared), sl_service(v_self, t_1287, SL_BYTES("Unit"), SL_BYTES("WordMap,Bytes,usize"), SL_BYTES("map_put map_add")));
(t_1300 = add(v_alloc, v_shared), sl_service(v_self, t_1300, SL_BYTES("usize"), SL_BYTES("WordMap,Bytes"), SL_BYTES("map_number")));
sl_service(v_self, v_shared, SL_BYTES("Bytes"), SL_BYTES("WordMap,usize"), SL_BYTES("map_key"));
(t_1326 = (t_1323 = add(v_fs, v_alloc), add(t_1323, v_parallel)), sl_native(v_self, t_1326, SL_BYTES("PathTree"), SL_BYTES("Bytes,usize,usize"), SL_BYTES("scan_tree")));
(t_1342 = (t_1339 = add(v_fs, v_alloc), add(t_1339, v_parallel)), sl_native(v_self, t_1342, SL_BYTES("PathTree"), SL_BYTES("Bytes,usize,usize,usize"), SL_BYTES("scan_tree_limited")));
(t_1358 = (t_1355 = add(v_fs, v_alloc), add(t_1355, v_parallel)), sl_native(v_self, t_1358, SL_BYTES("PathTree"), SL_BYTES("Bytes,usize,usize,usize,usize,Bytes"), SL_BYTES("scan_tree_rules")));
sl_native(v_self, v_shared, SL_BYTES("usize"), SL_BYTES("PathTree"), SL_BYTES("tree_len"));
sl_native(v_self, v_shared, SL_BYTES("usize"), SL_BYTES("PathTree,usize"), SL_BYTES("tree_kind tree_parent tree_depth tree_error tree_size"));
sl_native(v_self, v_shared, SL_BYTES("usize"), SL_BYTES("PathTree,usize"), SL_BYTES("tree_blocks tree_dev tree_inode tree_links tree_mode"));
sl_native(v_self, v_shared, SL_BYTES("usize"), SL_BYTES("PathTree,usize"), SL_BYTES("tree_mtime tree_mtime_ns"));
sl_native(v_self, v_shared, SL_BYTES("Bytes"), SL_BYTES("PathTree,usize"), SL_BYTES("tree_path tree_name tree_bytes"));
(t_1421 = add(v_io, v_serial), sl_native(v_self, t_1421, SL_BYTES("Bool"), SL_BYTES(""), SL_BYTES("stdin_is_pipe stdout_is_tty")));
(t_1434 = add(v_io, v_serial), sl_service(v_self, t_1434, SL_BYTES("Unit"), SL_BYTES(""), SL_BYTES("flush_stdout")));
(t_1447 = add(v_io, v_serial), sl_service(v_self, t_1447, SL_BYTES("usize"), SL_BYTES(""), SL_BYTES("stdout_bytes")));
(t_1460 = add(v_alloc, v_env), sl_native(v_self, t_1460, SL_BYTES("Bytes"), SL_BYTES("Bytes"), SL_BYTES("env_value")));
(t_1473 = add(v_fs, v_alloc), sl_native(v_self, t_1473, SL_BYTES("Bytes"), SL_BYTES(""), SL_BYTES("working_dir")));
sl_native(v_self, v_shared, SL_BYTES("Bool"), SL_BYTES("PathTree,usize"), SL_BYTES("tree_empty"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("Bytes,usize,u8,u8"), SL_BYTES("find_control skip_range"));
sl_service(v_self, v_pure, SL_BYTES("Bool"), SL_BYTES("Pattern,Bytes,usize"), SL_BYTES("regex_found"));
if (((sl_compiler_mode(v_self) && sl_has_request(v_self)) && (t_1521 = sl_type_id(v_self, sl_TNamed(SL_BYTES("CompilerState"))), (t_1521!=((size_t)0))))) {
sl_host_services(v_self);
} else {
if (sl_compiler_mode(v_self)) {
{
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("self in Parser,Bytes"), SL_BYTES("at ahead kind last_is after_brackets"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("self in Parser"), SL_BYTES("line_break wrapped"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Parser,Bool"), SL_BYTES("set_wrap"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Parser"), SL_BYTES("remaining"));
sl_provide(v_self, SL_BYTES("Mark"), SL_BYTES("self in Parser"), SL_BYTES("mark"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Parser"), SL_BYTES("advance"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Parser,Bytes"), SL_BYTES("leaf fail"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Parser,Mark,Bytes"), SL_BYTES("finish"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Compiler"), SL_BYTES("root local_count module_count record_limit generic_count copied_pattern"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Compiler,usize"), SL_BYTES("number_of"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("self in Compiler,usize"), SL_BYTES("tag text type_of original local_name cached"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Compiler,usize"), SL_BYTES("arity module_of module_root use_target source_start source_end"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("self in Compiler,usize"), SL_BYTES("is_public uses_receiver"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Compiler,usize,Bytes,Bool"), SL_BYTES("lookup"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize,Bytes,Bool,usize"), SL_BYTES("add_binding"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize,usize"), SL_BYTES("qualify note_number begin_types copy_pattern"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Compiler,usize,usize"), SL_BYTES("child"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize,Bytes"), SL_BYTES("note error_at rename_node"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize,usize,usize,Bytes,Bytes,Bytes,Bytes,Bytes,usize"), SL_BYTES("problem"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize,Bool"), SL_BYTES("set_receiver"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,Bytes,Bytes,Bool"), SL_BYTES("declare push_local"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,Bytes"), SL_BYTES("parameter write"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,Bytes"), SL_BYTES("via"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler"), SL_BYTES("begin_reuse"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize"), SL_BYTES("write_real rewind_locals"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("self in Compiler,Bytes"), SL_BYTES("result_type local_type"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Compiler,Bytes"), SL_BYTES("arg_count"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("self in Compiler,Bytes,usize"), SL_BYTES("arg_type"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("self in Compiler,Bytes"), SL_BYTES("writable has_self"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("self in Compiler"), SL_BYTES("compiler_mode wasm_mode index_mode"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize"), SL_BYTES("section specialize detach_template instantiate"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Compiler,usize"), SL_BYTES("generic_at template_of enclosing instance relative_id"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("self in Compiler,usize,usize"), SL_BYTES("type_arg"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize,usize,Bytes"), SL_BYTES("assign_type"));
}
}
}
}
}
static void sl_need(Compiler * v_self, bool v_ok, size_t v_id, Bytes v_message) {
(void)v_self;
(void)v_ok;
(void)v_id;
(void)v_message;
if ((!v_ok)) {
{
sl_error_at(v_self, v_id, v_message);
}
}
}
static Bytes sl_spelling(const Compiler * v_self, size_t v_id, size_t v_index) {
(void)v_self;
(void)v_id;
(void)v_index;
return sl_text(v_self, sl_child(v_self, v_id, v_index));
}
static bool sl_value_type(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
size_t t_43;
size_t t_52;
return (((sl_scalar(v_self, v_t) || sl_resource(v_t)) || (sl_compiler_mode(v_self) && ((eq_Type(v_t, sl_TMark())) || (eq_Type(v_t, sl_TToken()))))) || (((((!sl_state_type(v_self, v_t)) && (t_43 = sl_type_id(v_self, v_t), (t_43!=((size_t)0)))) && ((t_52 = sl_callback_id(v_self, v_t), (t_52==((size_t)0))) || sl_function_value(v_self, v_t))) && (!sl_owner_result(v_self, v_t))) && (!sl_record_owner(v_self, v_t))));
}
static ty_Type sl_param_type(const Compiler * v_self, size_t v_g) {
(void)v_self;
(void)v_g;
size_t t_22;
size_t t_41;
Bytes t_75;
size_t t_70;
ty_NodeKind v_mode = sl_node_kind(v_self, v_g);
(void)v_mode;
ty_Type v_t = sl_child_type(v_self, v_g, (t_22 = sl_arity(v_self, v_g), sub(t_22, ((size_t)1))));
(void)v_t;
return (((eq_NodeKind(v_mode, sl_KValues())) && (sl_value_type(v_self, v_t) || (t_41 = sl_callback_id(v_self, v_t), (t_41!=((size_t)0))))) ? v_t : ((((eq_NodeKind(v_mode, sl_KBorrowed())) && (eq_Type(v_t, sl_TU8()))) && (t_75 = sl_original(v_self, sl_child(v_self, v_g, (t_70 = sl_arity(v_self, v_g), sub(t_70, ((size_t)1))))), equal(t_75, SL_BYTES("u8")))) ? sl_TBytes() : (((eq_NodeKind(v_mode, sl_KBorrowed())) && (!sl_compiler_mode(v_self))) ? sl_slice_type(v_self, v_t) : (((eq_NodeKind(v_mode, sl_KExclusiveSlice())) && (!sl_compiler_mode(v_self))) ? sl_writable_slice(v_self, v_t) : ((((!sl_compiler_mode(v_self)) && ((eq_NodeKind(v_mode, sl_KExclusive())) || (eq_NodeKind(v_mode, sl_KShared())))) && sl_owner(v_self, v_t)) ? v_t : (((((eq_NodeKind(v_mode, sl_KExclusive())) && (!sl_compiler_mode(v_self))) && sl_value_type(v_self, v_t)) && (!sl_resource(v_t))) ? v_t : ((!sl_compiler_mode(v_self)) ? sl_TUnknown() : (((eq_NodeKind(v_mode, sl_KShared())) && (eq_Type(v_t, sl_TNamed(SL_BYTES("Parser"))))) ? sl_TParserIn() : (((eq_NodeKind(v_mode, sl_KExclusive())) && (eq_Type(v_t, sl_TNamed(SL_BYTES("Parser"))))) ? sl_TParserMut() : (((eq_NodeKind(v_mode, sl_KShared())) && (eq_Type(v_t, sl_TNamed(SL_BYTES("Compiler"))))) ? sl_TCompilerIn() : (((eq_NodeKind(v_mode, sl_KExclusive())) && (eq_Type(v_t, sl_TNamed(SL_BYTES("Compiler"))))) ? sl_TCompilerMut() : sl_TUnknown())))))))))));
}
static void sl_register(Compiler * v_self, size_t v_id, ty_Type v_result, bool v_method) {
(void)v_self;
(void)v_id;
(void)v_result;
(void)v_method;
bool t_63;
size_t t_59;
ty_Type t_72;
size_t t_80;
size_t t_89;
{
Bytes v_name = sl_text(v_self, v_id);
(void)v_name;
if (((sl_parallel_fold(v_name) || equal(v_name, SL_BYTES("Vec"))) || ((!sl_compiler_mode(v_self)) && sl_integer_type(sl_parse_type(v_name))))) {
{
sl_taken(v_self, v_id, v_name, SL_BYTES("name"));
}
}
(t_63 = (t_59 = sl_callback_id(v_self, sl_parse_type(v_name)), (t_59==((size_t)0))), sl_need(v_self, t_63, v_id, SL_BYTES("duplicate callback type")));
if ((((t_72 = sl_return_type(v_self, v_name), (!eq_Type(t_72, sl_TUnknown()))) || (t_80 = sl_callable_template(v_self, v_name), (t_80!=((size_t)0)))) || (t_89 = sl_template_type(v_self, v_name), (t_89!=((size_t)0))))) {
{
sl_error_named(v_self, v_id, SL_BYTES("duplicate function or built-in name "), v_name, SL_BYTES(". Choose another name"));
}
}
sl_declare_function(v_self, v_name, v_result, v_method);
}
}
static void sl_inspect(Compiler * v_self, size_t v_id, bool v_header) {
(void)v_self;
(void)v_id;
(void)v_header;
size_t t_30;
size_t t_40;
bool t_60;
bool t_73;
bool t_134;
size_t t_140;
Bytes t_155;
size_t t_164;
bool t_211;
size_t t_182;
size_t t_197;
ty_Type t_206;
size_t t_227;
size_t t_233;
Bytes t_247;
size_t t_244;
size_t t_298;
bool t_312;
ty_Type t_334;
size_t t_341;
size_t t_353;
bool t_419;
size_t t_438;
size_t t_501;
size_t t_534;
{
size_t v_params = sl_child(v_self, v_id, ((size_t)1));
(void)v_params;
bool v_annotated = sl_has_effect_row(v_self, v_id);
(void)v_annotated;
bool v_plain = ((t_30 = sl_arity(v_self, v_id), (t_30==((size_t)4))) || (v_annotated && (t_40 = sl_arity(v_self, v_id), (t_40==((size_t)5)))));
(void)v_plain;
(t_60 = ((v_plain || sl_contracts_allowed(v_self)) && sl_is_kind(v_self, v_params, sl_KParams())), sl_need(v_self, t_60, v_id, SL_BYTES("contracts cannot be compiled by this backend")));
(t_73 = ((!v_annotated) || (!sl_compiler_mode(v_self))), sl_need(v_self, t_73, v_id, SL_BYTES("effect declarations are unavailable in compiler mode")));
ty_Type v_result = sl_child_type(v_self, v_id, ((size_t)2));
(void)v_result;
if ((sl_wasm_mode(v_self) && sl_host_type(v_result))) {
{
sl_unavailable(v_self, sl_child(v_self, v_id, ((size_t)2)));
}
}
(t_134 = ((((eq_Type(v_result, sl_TUnit())) || sl_value_type(v_self, v_result)) || sl_vector(v_result)) || ((!sl_compiler_mode(v_self)) && (sl_owner(v_self, v_result) || sl_owner_result(v_self, v_result)))), t_140 = sl_child(v_self, v_id, ((size_t)2)), sl_need(v_self, t_134, t_140, SL_BYTES("unsupported result type")));
if ((((v_header && (!sl_compiler_mode(v_self))) && (t_155 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_155, SL_BYTES("main")))) && (t_164 = sl_arity(v_self, v_params), (t_164>((size_t)0))))) {
{
size_t v_group = sl_child(v_self, v_params, ((size_t)0));
(void)v_group;
(t_211 = ((((t_182 = sl_arity(v_self, v_params), (t_182==((size_t)1))) && sl_is_kind(v_self, v_group, sl_KBorrowed())) && (t_197 = sl_arity(v_self, v_group), (t_197==((size_t)2)))) && (t_206 = sl_param_type(v_self, v_group), (eq_Type(t_206, sl_TBytes())))), sl_need(v_self, t_211, v_params, SL_BYTES("expected main(in src:[u8])")));
}
}
if (v_header) {
{
(t_227 = sl_child(v_self, v_id, ((size_t)0)), sl_register(v_self, t_227, v_result, ((t_233 = sl_arity(v_self, v_params), (t_233>((size_t)0))) && (t_247 = (t_244 = sl_child(v_self, v_params, ((size_t)0)), sl_spelling(v_self, t_244, ((size_t)0))), equal(t_247, SL_BYTES("self"))))));
}
}
size_t v_contexts = ((size_t)0);
(void)v_contexts;
bool v_writes = false;
(void)v_writes;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_params, v_i);
(void)v_g;
ty_Type v_t = sl_param_type(v_self, v_g);
(void)v_t;
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
{
sl_unavailable(v_self, sl_child(v_self, v_g, (t_298 = sl_arity(v_self, v_g), sub(t_298, ((size_t)1)))));
}
}
(t_312 = (!eq_Type(v_t, sl_TUnknown())), sl_need(v_self, t_312, v_g, SL_BYTES("unsupported parameter type or mode")));
if ((v_header && (sl_vector_view(v_t) || sl_slice_loan(v_t)))) {
{
(t_334 = sl_element(v_t), sl_note_vector_element(v_self, t_334, sl_child(v_self, v_g, (t_341 = sl_arity(v_self, v_g), sub(t_341, ((size_t)1))))));
}
}
size_t v_count = (t_353 = sl_arity(v_self, v_g), sub(t_353, ((size_t)1)));
(void)v_count;
bool v_slot = ((!sl_compiler_mode(v_self)) && sl_writable_group(v_self, v_g));
(void)v_slot;
if ((sl_compiler_mode(v_self) && (sl_is_kind(v_self, v_g, sl_KExclusive()) || sl_is_kind(v_self, v_g, sl_KShared())))) {
{
v_contexts = add(v_contexts, v_count);
v_writes = (v_writes || sl_is_kind(v_self, v_g, sl_KExclusive()));
(t_419 = ((!v_writes) || ((v_contexts==((size_t)1)) && (eq_Type(v_result, sl_TUnit())))), sl_need(v_self, t_419, v_g, SL_BYTES("expected a single mutable context and Unit result")));
}
}
{
size_t v_j = ((size_t)0);
size_t stop = v_count;
for (; v_j < stop; ++v_j) {
if (((!v_header) && (t_438 = sl_callback_id(v_self, v_t), (t_438!=((size_t)0))))) {
{
sl_callback_binding(v_self, sl_child(v_self, v_g, v_j));
}
}
if (v_header) {
sl_add_parameter(v_self, v_t);
} else {
{
ty_Type v_loan = (sl_vector(v_t) ? sl_TVectorLoan(sl_type_key(v_t)) : ((eq_Type(v_t, sl_TByteVec())) ? sl_TByteLoan() : (sl_record_owner(v_self, v_t) ? sl_TRecordLoan(sl_type_key(v_t)) : v_t)));
(void)v_loan;
(t_501 = sl_child(v_self, v_g, v_j), sl_bind(v_self, t_501, v_loan, v_slot, ((v_i==((size_t)0)) && (v_j==((size_t)0)))));
}
}
}}
}}
if ((!v_header)) {
{
size_t v_body = sl_child(v_self, v_id, (t_534 = sl_arity(v_self, v_id), sub(t_534, ((size_t)1))));
(void)v_body;
sl_locate_exits(v_self, v_body, ((size_t)0), v_id);
sl_check_body(v_self, v_body, v_result);
sl_check_owners(v_self, v_body);
sl_rewind_locals(v_self, ((size_t)0));
}
}
}
}
static void sl_variants(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_19;
Bytes t_15;
bool t_66;
size_t t_50;
Bytes t_61;
size_t t_78;
{
(t_19 = (t_15 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_15, SL_BYTES("Token"))), sl_need(v_self, t_19, v_id, SL_BYTES("expected Token declaration")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_v = sl_child(v_self, v_id, v_i);
(void)v_v;
(t_66 = ((sl_is_kind(v_self, v_v, sl_KVariant()) && (t_50 = sl_arity(v_self, v_v), (t_50==((size_t)2)))) && (t_61 = sl_spelling(v_self, v_v, ((size_t)1)), equal(t_61, SL_BYTES("usize")))), sl_need(v_self, t_66, v_v, SL_BYTES("token variant requires one usize")));
(t_78 = sl_child(v_self, v_v, ((size_t)0)), sl_register(v_self, t_78, sl_TToken(), false));
sl_add_parameter(v_self, sl_TUsize());
}}
}
}
static bool sl_entry(const Compiler * v_self, Bytes v_name, ty_Type v_arg) {
(void)v_self;
(void)v_name;
(void)v_arg;
ty_Type t_15;
size_t t_23;
ty_Type t_35;
return (((t_15 = sl_return_type(v_self, v_name), (eq_Type(t_15, sl_TUnit()))) && (t_23 = sl_arg_count(v_self, v_name), (t_23==((size_t)1)))) && (t_35 = sl_argument_type(v_self, v_name, ((size_t)0)), sl_same_type(t_35, v_arg)));
}
static void sl_entry_point(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_18;
ty_Type t_25;
size_t t_34;
ty_Type t_45;
ty_Type t_56;
ty_Type t_96;
bool t_203;
ty_Type t_123;
size_t t_148;
Bytes t_163;
size_t t_160;
Bytes t_178;
size_t t_175;
size_t t_187;
ty_Type t_198;
bool t_224;
bool t_243;
if (sl_compiler_mode(v_self)) {
{
bool v_valid = (((((((t_18 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_18, sl_KTags())) && (t_25 = sl_return_type(v_self, SL_BYTES("next_token")), (eq_Type(t_25, sl_TToken())))) && (t_34 = sl_arg_count(v_self, SL_BYTES("next_token")), (t_34==((size_t)2)))) && (t_45 = sl_argument_type(v_self, SL_BYTES("next_token"), ((size_t)0)), (eq_Type(t_45, sl_TBytes())))) && (t_56 = sl_argument_type(v_self, SL_BYTES("next_token"), ((size_t)1)), (eq_Type(t_56, sl_TUsize())))) && sl_entry(v_self, SL_BYTES("parse"), sl_TParserMut())) && sl_entry(v_self, SL_BYTES("compile"), sl_TCompilerMut()));
(void)v_valid;
sl_need(v_self, v_valid, v_id, SL_BYTES("invalid compiler entry points"));
if (sl_hosted(v_self)) {
{
sl_check_host(v_self, v_id);
}
}
if (t_96 = sl_return_type(v_self, SL_BYTES("collect_templates")), (!eq_Type(t_96, sl_TUnknown()))) {
{
ty_Type v_t = sl_return_type(v_self, SL_BYTES("collect_templates"));
(void)v_t;
size_t v_d = sl_type_id(v_self, sl_TNamed(SL_BYTES("NodeId")));
(void)v_d;
(t_203 = ((((((((sl_vector(v_t) && (t_123 = sl_element(v_t), (eq_Type(t_123, sl_TNamed(SL_BYTES("NodeId")))))) && (v_d!=((size_t)0))) && sl_is_kind(v_self, v_d, sl_KRecord())) && (t_148 = sl_arity(v_self, v_d), (t_148==((size_t)2)))) && (t_163 = (t_160 = sl_child(v_self, v_d, ((size_t)1)), sl_spelling(v_self, t_160, ((size_t)0))), equal(t_163, SL_BYTES("raw")))) && (t_178 = (t_175 = sl_child(v_self, v_d, ((size_t)1)), sl_spelling(v_self, t_175, ((size_t)1))), equal(t_178, SL_BYTES("usize")))) && (t_187 = sl_arg_count(v_self, SL_BYTES("collect_templates")), (t_187==((size_t)1)))) && (t_198 = sl_argument_type(v_self, SL_BYTES("collect_templates"), ((size_t)0)), (eq_Type(t_198, sl_TCompilerIn())))), sl_need(v_self, t_203, v_id, SL_BYTES("expected collect_templates(in self:Compiler)->Vec[NodeId] and a NodeId with raw:usize")));
}
}
}
} else {
{
ty_Type v_result = sl_return_type(v_self, SL_BYTES("main"));
(void)v_result;
(t_224 = (!eq_Type(v_result, sl_TUnknown())), sl_need(v_self, t_224, v_id, SL_BYTES("missing fn main")));
(t_243 = ((eq_Type(v_result, sl_TUnit())) || (eq_Type(v_result, sl_TUsize()))), sl_need(v_self, t_243, v_id, SL_BYTES("expected main returning Unit or usize")));
}
}
}
static void sl_compile(Compiler * v_self) {
(void)v_self;
{
if (sl_core_mode(v_self)) {
sl_core_services(v_self);
} else {
sl_prelude(v_self);
}
sl_dispatch_request(v_self);
}
}
static void sl_check_unit(Compiler * v_self) {
(void)v_self;
size_t t_7;
bool t_36;
size_t t_32;
size_t t_51;
bool t_129;
bool t_173;
Bytes t_214;
{
if (t_7 = sl_module_count(v_self), (t_7>((size_t)0))) {
{
sl_resolve_modules(v_self);
}
}
size_t v_program = sl_root(v_self);
(void)v_program;
sl_check_readings(v_self, v_program);
sl_separate_templates(v_self, v_program);
(t_36 = (t_32 = sl_arity(v_self, v_program), (t_32>((size_t)0))), sl_need(v_self, t_36, v_program, SL_BYTES("missing entry point")));
bool v_tokens = (sl_compiler_mode(v_self) && (t_51 = sl_child(v_self, v_program, ((size_t)0)), sl_is_kind(v_self, t_51, sl_KTags())));
(void)v_tokens;
if (v_tokens) {
{
sl_variants(v_self, sl_child(v_self, v_program, ((size_t)0)));
}
}
{
size_t v_i = (v_tokens ? ((size_t)1) : ((size_t)0));
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_id = sl_child(v_self, v_program, v_i);
(void)v_id;
sl_prepare_header(v_self, v_id);
if (sl_is_kind(v_self, v_id, sl_KTags())) {
sl_sum_header(v_self, v_id);
} else {
if (sl_is_kind(v_self, v_id, sl_KRecord())) {
sl_record_header(v_self, v_id);
} else {
if (sl_is_kind(v_self, v_id, sl_KCallback())) {
sl_callback_header(v_self, v_id);
} else {
{
(t_129 = sl_is_kind(v_self, v_id, sl_KFunction()), sl_need(v_self, t_129, v_id, SL_BYTES("unsupported declaration")));
sl_inspect(v_self, v_id, true);
}
}
}
}
}}
sl_prepare_bodies(v_self, v_program);
size_t v_first = ((size_t)0);
(void)v_first;
size_t v_fuel = ((size_t)66);
(void)v_fuel;
while (v_first<sl_arity(v_self, v_program)) {
size_t before = v_fuel;
(t_173 = (v_fuel>((size_t)0)), sl_need(v_self, t_173, v_program, SL_BYTES("generic specialization depth exceeded")));
v_fuel = sub(v_fuel, ((size_t)1));
size_t v_end = sl_arity(v_self, v_program);
(void)v_end;
{
size_t v_i = v_first;
size_t stop = v_end;
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if ((sl_is_kind(v_self, v_d, sl_KFunction()) && (t_214 = sl_cached(v_self, v_d), equal(t_214, SL_BYTES(""))))) {
{
sl_inspect_body(v_self, v_d);
}
}
}}
v_first = v_end;
require(v_fuel < before, "loop measure did not decrease");
}
if ((!sl_compiler_mode(v_self))) {
{
sl_check_effects(v_self, v_program);
}
}
}
}
static void sl_translate_unit(Compiler * v_self) {
(void)v_self;
{
sl_check_unit(v_self);
if (sl_core_mode(v_self)) {
sl_emit_core(v_self);
} else {
sl_emit_program(v_self);
}
}
}
static Bytes sl_effect_name(size_t v_bit) {
(void)v_bit;
return ((v_bit==((size_t)1)) ? SL_BYTES("io") : ((v_bit==((size_t)2)) ? SL_BYTES("fs") : ((v_bit==((size_t)4)) ? SL_BYTES("alloc") : ((v_bit==((size_t)8)) ? SL_BYTES("args") : ((v_bit==((size_t)16)) ? SL_BYTES("clock") : ((v_bit==((size_t)32)) ? SL_BYTES("state") : ((v_bit==((size_t)64)) ? SL_BYTES("parallel") : ((v_bit==((size_t)128)) ? SL_BYTES("env") : ((v_bit==((size_t)256)) ? SL_BYTES("process") : SL_BYTES(""))))))))));
}
static bool sl_has_effect(size_t v_mask, size_t v_bit) {
(void)v_mask;
(void)v_bit;
size_t t_16;
size_t t_13;
return (t_16 = (t_13 = sl_div(v_mask, v_bit), sl_rem(t_13, ((size_t)2))), (t_16==((size_t)1)));
}
static bool sl_has_effect_row(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_12;
size_t t_23;
return ((t_12 = sl_arity(v_self, v_d), (t_12>((size_t)4))) && (t_23 = sl_child(v_self, v_d, ((size_t)3)), sl_is_kind(v_self, t_23, sl_KEffects())));
}
static size_t sl_merge_effects(size_t v_a, size_t v_b) {
(void)v_a;
(void)v_b;
size_t v_bits = v_a;
(void)v_bits;
size_t v_bit = ((size_t)1);
(void)v_bit;
if (v_a==((size_t)0)) {
{
v_bits = v_b;
}
} else {
if (((v_b!=((size_t)0)) && (v_a!=v_b))) {
{
{
size_t v_i = ((size_t)0);
size_t stop = ((size_t)10);
for (; v_i < stop; ++v_i) {
if ((sl_has_effect(v_b, v_bit) && (!sl_has_effect(v_a, v_bit)))) {
{
v_bits = add(v_bits, v_bit);
}
}
v_bit = sl_mul(v_bit, ((size_t)2));
}}
}
}
}
return v_bits;
}
static void sl_register_effects(Compiler * v_self, size_t v_row) {
(void)v_self;
(void)v_row;
Bytes t_41;
bool t_69;
bool t_82;
{
size_t v_mask = ((size_t)0);
(void)v_mask;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_row);
for (; v_i < stop; ++v_i) {
size_t v_name = sl_child(v_self, v_row, v_i);
(void)v_name;
size_t v_bit = ((size_t)1);
(void)v_bit;
while (((v_bit<((size_t)512)) && (t_41 = sl_effect_name(v_bit), !equal(t_41, sl_text(v_self, v_name))))) {
size_t before = sub(((size_t)512), v_bit);
v_bit = sl_mul(v_bit, ((size_t)2));
progress(((size_t)512), before, v_bit);
}
(t_69 = (v_bit<((size_t)512)), sl_need(v_self, t_69, v_name, SL_BYTES("unknown effect")));
(t_82 = (!sl_has_effect(v_mask, v_bit)), sl_need(v_self, t_82, v_name, SL_BYTES("duplicate effect")));
v_mask = add(v_mask, v_bit);
}}
sl_note_number(v_self, v_row, v_mask);
}
}
static size_t sl_builtin_effects(const Compiler * v_self, Bytes v_n) {
(void)v_self;
(void)v_n;
size_t t_14;
size_t t_54;
return (((((t_14 = sl_type_id(v_self, sl_return_type(v_self, v_n)), (t_14!=((size_t)0))) || sl_integer_type(sl_parse_type(v_n))) || equal(v_n, SL_BYTES("move"))) || equal(v_n, SL_BYTES("0S_filter"))) ? ((size_t)0) : (sl_parallel_fold(v_n) ? sl_fold_effects(v_n) : (t_54 = sl_service_mask(v_self, v_n), sl_rem(t_54, ((size_t)1024)))));
}
static bool sl_program_effect(const Compiler * v_self, size_t v_program, size_t v_bit) {
(void)v_self;
(void)v_program;
(void)v_bit;
size_t t_38;
bool v_found = false;
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if ((sl_is_kind(v_self, v_d, sl_KFunction()) && (t_38 = sl_number_of(v_self, v_d), sl_has_effect(t_38, v_bit)))) {
{
v_found = true;
}
}
}}
return v_found;
}
static void sl_unavailable(Compiler * v_self, size_t v_site) {
(void)v_self;
(void)v_site;
ty_Span t_15;
Bytes t_25;
(t_15 = sl_source_span(v_self, sl_NodeId(v_site)), t_25 = sl_text(v_self, v_site), sl_report(v_self, t_15, SL_BYTES("unsupported_target"), SL_BYTES("unavailable on wasm32-wasi"), SL_BYTES("wasm32-wasi"), t_25, SL_BYTES(""), ((size_t)0)));
}
static void sl_check_wasm(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_42;
size_t t_51;
Bytes t_88;
Bytes t_96;
Bytes t_105;
Bytes t_114;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if (eq_NodeKind(v_k, sl_KCall())) {
{
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
Bytes v_n = sl_text(v_self, v_site);
(void)v_n;
if ((sl_parallel_fold(v_n) || ((t_42 = sl_number_of(v_self, v_site), (t_42==((size_t)0))) && (t_51 = sl_service_mask(v_self, v_n), sl_has_effect(t_51, ((size_t)1024)))))) {
{
sl_unavailable(v_self, v_site);
}
}
}
} else {
if (eq_NodeKind(v_k, sl_KEffects())) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_label = sl_child(v_self, v_id, v_i);
(void)v_label;
if (((((t_88 = sl_text(v_self, v_label), equal(t_88, SL_BYTES("fs"))) || (t_96 = sl_text(v_self, v_label), equal(t_96, SL_BYTES("env")))) || (t_105 = sl_text(v_self, v_label), equal(t_105, SL_BYTES("parallel")))) || (t_114 = sl_text(v_self, v_label), equal(t_114, SL_BYTES("process"))))) {
{
sl_unavailable(v_self, v_label);
}
}
}}
}
}
}
if ((!sl_proof_only(v_k))) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
sl_check_wasm(v_self, sl_child(v_self, v_id, v_i));
}}
}
}
}
}
static void sl_connect_calls(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_33;
if (sl_proof_only(sl_node_kind(v_self, v_id))) {
} else {
{
if (sl_is_kind(v_self, v_id, sl_KCall())) {
{
size_t v_name = sl_child(v_self, v_id, ((size_t)0));
(void)v_name;
if (((((t_33 = sl_number_of(v_self, v_name), (t_33==((size_t)0))) && (!sl_is_fact(v_self, v_name, sl_ResultCall()))) && (!sl_is_fact(v_self, v_name, sl_GenericCase()))) && (!sl_is_fact(v_self, v_name, sl_VectorCall())))) {
{
{
ty_0G1 t_86 = sl_function_id(v_self, sl_text(v_self, v_name));
switch (t_86.tag) {
case 2: {
ty_NodeId v_node = t_86.data.p_Some;
(void)v_node;
sl_note_number(v_self, v_name, v_node.f_raw);
break;
}
case 1: {
sl_note_number(v_self, v_name, ((size_t)0));
break;
}
default: abort();
}}
}
}
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
sl_connect_calls(v_self, sl_child(v_self, v_id, v_i));
}}
}
}
}
static size_t sl_primitive_effects(const Compiler * v_self, size_t v_name) {
(void)v_self;
(void)v_name;
return ((sl_is_fact(v_self, v_name, sl_ResultCall()) || sl_is_fact(v_self, v_name, sl_GenericCase())) ? ((size_t)0) : (sl_is_fact(v_self, v_name, sl_VectorCall()) ? ((size_t)4) : sl_builtin_effects(v_self, sl_text(v_self, v_name))));
}
static void sl_enforce_effects(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
ty_Span t_113;
Bytes t_121;
size_t t_149;
bool t_160;
size_t t_174;
bool t_185;
size_t t_199;
bool t_210;
size_t t_224;
bool t_235;
size_t t_249;
size_t t_263;
bool t_278;
size_t t_274;
{
size_t v_actual = sl_number_of(v_self, v_d);
(void)v_actual;
if (sl_has_effect_row(v_self, v_d)) {
{
size_t v_declared = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)3)));
(void)v_declared;
size_t v_bit = ((size_t)1);
(void)v_bit;
{
size_t v_i = ((size_t)0);
size_t stop = ((size_t)9);
for (; v_i < stop; ++v_i) {
if ((sl_has_effect(v_actual, v_bit) && (!sl_has_effect(v_declared, v_bit)))) {
{
sl_trace_effect(v_self, v_d, v_bit);
size_t v_site = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)1)));
(void)v_site;
size_t v_name = (((v_site==((size_t)0)) || (v_site==v_d)) ? sl_child(v_self, v_d, ((size_t)0)) : v_site);
(void)v_name;
Bytes v_source = (sl_is_kind(v_self, v_name, sl_KScratch()) ? SL_BYTES("scratch") : sl_text(v_self, v_name));
(void)v_source;
(t_113 = sl_source_span(v_self, sl_NodeId(v_name)), t_121 = sl_effect_name(v_bit), sl_report(v_self, t_113, SL_BYTES("missing_effect"), SL_BYTES("missing effect"), t_121, SL_BYTES("undeclared"), v_source, ((size_t)0)));
}
}
v_bit = sl_mul(v_bit, ((size_t)2));
}}
}
}
if (t_149 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_149==((size_t)2))) {
{
(t_160 = (v_actual==((size_t)0)), sl_need(v_self, t_160, v_d, SL_BYTES("scan_tree_if requires a pure visitor")));
}
} else {
if (t_174 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_174==((size_t)4))) {
{
(t_185 = (v_actual==((size_t)0)), sl_need(v_self, t_185, v_d, SL_BYTES("probe_files requires a pure predicate")));
}
} else {
if (t_199 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_199==((size_t)5))) {
{
(t_210 = (v_actual==((size_t)0)), sl_need(v_self, t_210, v_d, SL_BYTES("walk_files requires a pure predicate")));
}
} else {
if (t_224 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_224==((size_t)6))) {
{
(t_235 = (v_actual==((size_t)0)), sl_need(v_self, t_235, v_d, SL_BYTES("try_sum_chunks requires a pure visitor")));
}
} else {
if (t_249 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_249==((size_t)7))) {
{
}
} else {
if (t_263 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_263!=((size_t)0))) {
{
(t_278 = (t_274 = sl_merge_effects(v_actual, ((size_t)37)), (t_274==((size_t)37))), sl_need(v_self, t_278, v_d, SL_BYTES("unsupported operation in parallel visitor")));
}
}
}
}
}
}
}
}
}
static void sl_check_effects(Compiler * v_self, size_t v_program) {
(void)v_self;
(void)v_program;
size_t t_60;
size_t t_106;
size_t t_120;
Bytes t_162;
size_t t_174;
size_t t_187;
size_t t_239;
{
bool v_requested = (sl_wasm_mode(v_self) || sl_index_mode(v_self));
(void)v_requested;
bool v_callbacks = false;
(void)v_callbacks;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KCallback())) {
{
v_callbacks = true;
v_requested = true;
}
} else {
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
sl_connect_calls(v_self, sl_child(v_self, v_d, (t_60 = sl_arity(v_self, v_d), sub(t_60, ((size_t)1)))));
if (sl_has_effect_row(v_self, v_d)) {
{
size_t v_row = sl_child(v_self, v_d, ((size_t)3));
(void)v_row;
sl_register_effects(v_self, v_row);
sl_note_number(v_self, v_d, sl_number_of(v_self, v_row));
v_requested = true;
}
}
if (sl_writes_slots(v_self, v_d)) {
{
sl_note_number(v_self, v_d, (t_106 = sl_number_of(v_self, v_d), sl_merge_effects(t_106, ((size_t)32))));
}
}
if (t_120 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_120!=((size_t)0))) {
{
v_requested = true;
}
}
}
}
}
}}
if (v_requested) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
if (((t_162 = sl_spelling(v_self, v_d, ((size_t)0)), equal(t_162, SL_BYTES("main"))) && (t_174 = sl_arity(v_self, sl_child(v_self, v_d, ((size_t)1))), (t_174>((size_t)0))))) {
{
sl_note_number(v_self, v_d, (t_187 = sl_number_of(v_self, v_d), sl_merge_effects(t_187, ((size_t)5))));
}
}
}
}
}}
if (sl_wasm_mode(v_self)) {
{
sl_check_wasm(v_self, v_program);
}
}
sl_infer_effects(v_self, v_program, v_callbacks);
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
sl_check_providers(v_self, sl_child(v_self, v_d, (t_239 = sl_arity(v_self, v_d), sub(t_239, ((size_t)1)))));
sl_enforce_effects(v_self, v_d);
}
}
}}
}
}
}
}
static Bytes sl_c_type(ty_Type v_t) {
(void)v_t;
return (sl_type_info(v_t)).f_native;
}
static void sl_decimal(Compiler * v_self, Bytes v_s) {
(void)v_self;
(void)v_s;
size_t t_17;
uint8_t t_26;
{
size_t v_i = ((size_t)0);
(void)v_i;
while (((t_17 = add(v_i, ((size_t)1)), (t_17<v_s.len)) && (t_26 = at(v_s, v_i), (t_26==((size_t)48))))) {
size_t before = sub(v_s.len, v_i);
v_i = add(v_i, ((size_t)1));
progress(v_s.len, before, v_i);
}
sl_write(v_self, SL_BYTES("((size_t)"));
sl_write(v_self, slice(v_s, v_i, v_s.len));
sl_write(v_self, SL_BYTES(")"));
}
}
static void sl_digits(Compiler * v_self, size_t v_n, size_t v_base, size_t v_width) {
(void)v_self;
(void)v_n;
(void)v_base;
(void)v_width;
size_t t_30;
{
if (((v_width>((size_t)1)) || (v_n>=v_base))) {
{
(t_30 = sl_div(v_n, v_base), sl_digits(v_self, t_30, v_base, ((v_width>((size_t)1)) ? sub(v_width, ((size_t)1)) : ((size_t)1))));
}
}
Bytes v_alphabet = SL_BYTES("0123456789");
(void)v_alphabet;
size_t v_i = sl_rem(v_n, v_base);
(void)v_i;
sl_write(v_self, slice(v_alphabet, v_i, add(v_i, ((size_t)1))));
}
}
static void sl_quoted_text(Compiler * v_self, Bytes v_s) {
(void)v_self;
(void)v_s;
uint8_t t_22;
uint8_t t_30;
uint8_t t_39;
size_t t_55;
{
sl_write(v_self, SL_BYTES("SL_BYTES("));
{
size_t v_i = ((size_t)0);
size_t stop = v_s.len;
for (; v_i < stop; ++v_i) {
if ((((t_22 = SL_AT_PROVEN(v_s, v_i), (t_22<((size_t)32))) || (t_30 = SL_AT_PROVEN(v_s, v_i), (t_30>=((size_t)127)))) || (t_39 = SL_AT_PROVEN(v_s, v_i), (t_39==((size_t)63))))) {
{
sl_write(v_self, SL_BYTES("\\"));
(t_55 = sl_widen(SL_AT_PROVEN(v_s, v_i)), sl_digits(v_self, t_55, ((size_t)8), ((size_t)3)));
}
} else {
sl_write(v_self, slice(v_s, v_i, SL_NEXT_PROVEN(v_i, ((size_t)1))));
}
}}
sl_write(v_self, SL_BYTES(")"));
}
}
static bool sl_writes_name(const Compiler * v_self, size_t v_id, Bytes v_name) {
(void)v_self;
(void)v_id;
(void)v_name;
size_t t_17;
return (t_17 = sl_writes_of(v_self, v_id, v_name), (t_17>((size_t)0)));
}
static bool sl_read_before_write(const Compiler * v_self, size_t v_id, size_t v_i) {
(void)v_self;
(void)v_id;
(void)v_i;
bool v_save = false;
(void)v_save;
size_t v_n = sl_child(v_self, v_id, v_i);
(void)v_n;
if (((!sl_compiler_mode(v_self)) && sl_value_type(v_self, sl_inferred_type(v_self, v_n)))) {
{
{
size_t v_j = add(v_i, ((size_t)1));
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
size_t v_later = sl_child(v_self, v_id, v_j);
(void)v_later;
v_save = (v_save || sl_writes_name(v_self, v_later, sl_spelling(v_self, v_n, ((size_t)0))));
}}
}
}
return v_save;
}
static bool sl_needs_temp(const Compiler * v_self, size_t v_id, size_t v_i) {
(void)v_self;
(void)v_id;
(void)v_i;
size_t t_57;
size_t t_222;
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
bool v_left = ((v_i==((size_t)0)) && ((((eq_NodeKind(v_k, sl_KAdd())) || (eq_NodeKind(v_k, sl_KSub()))) || (eq_NodeKind(v_k, sl_KBinary()))) || (eq_NodeKind(v_k, sl_KCompare()))));
(void)v_left;
bool v_arg = ((t_57 = add(v_i, ((size_t)1)), (t_57<sl_arity(v_self, v_id))) && (((v_i>((size_t)0)) && ((eq_NodeKind(v_k, sl_KCall())) || (eq_NodeKind(v_k, sl_KSlice())))) || ((v_i>((size_t)1)) && (eq_NodeKind(v_k, sl_KMethod())))));
(void)v_arg;
bool v_bound = (((v_i==((size_t)1)) && (eq_NodeKind(v_k, sl_KRangeLoop()))) && sl_needs_steps(v_self, sl_child(v_self, v_id, ((size_t)2))));
(void)v_bound;
ty_NodeKind v_t = sl_node_kind(v_self, sl_child(v_self, v_id, v_i));
(void)v_t;
bool v_parent = (((((eq_NodeKind(v_k, sl_KSlotIndex())) || (eq_NodeKind(v_k, sl_KSlice()))) && (v_i==((size_t)0))) && (!sl_compiler_mode(v_self))) && (sl_indexed_path(v_self, sl_child(v_self, v_id, ((size_t)0))) || (eq_NodeKind(v_t, sl_KSlice()))));
(void)v_parent;
return (((((((((((v_left || v_arg) || v_bound) || v_parent) && ((!eq_NodeKind(v_t, sl_KVariable())) || sl_read_before_write(v_self, v_id, v_i))) && (!eq_NodeKind(v_t, sl_KBorrowMut()))) && (((!eq_NodeKind(v_t, sl_KLength())) || sl_owner(v_self, sl_inferred_type(v_self, (t_222 = sl_child(v_self, v_id, v_i), sl_child(v_self, t_222, ((size_t)0)))))) || sl_read_before_write(v_self, v_id, v_i))) && (!eq_NodeKind(v_t, sl_KNumber()))) && (!eq_NodeKind(v_t, sl_KReal()))) && (!eq_NodeKind(v_t, sl_KString()))) && (!eq_NodeKind(v_t, sl_KYes()))) && (!eq_NodeKind(v_t, sl_KNo())));
}
static void sl_temp(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_17;
{
sl_write(v_self, SL_BYTES("t_"));
(t_17 = sl_relative_id(v_self, v_id), sl_digits(v_self, t_17, ((size_t)10), ((size_t)1)));
}
}
static void sl_lower(Compiler * v_self, size_t v_id, bool v_declare_only) {
(void)v_self;
(void)v_id;
(void)v_declare_only;
{
bool v_saved = false;
(void)v_saved;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_n = sl_child(v_self, v_id, v_i);
(void)v_n;
if ((sl_needs_temp(v_self, v_id, v_i) && (!sl_needs_steps(v_self, v_n)))) {
{
if (v_declare_only) {
sl_render(v_self, v_n, SL_BYTES("$T $i;\n"));
} else {
{
if ((!v_saved)) {
{
sl_write(v_self, SL_BYTES("("));
}
}
v_saved = true;
sl_temp(v_self, v_n);
sl_write(v_self, SL_BYTES(" = "));
sl_lower(v_self, v_n, false);
sl_write(v_self, SL_BYTES(", "));
}
}
}
}
if ((v_declare_only && (!sl_proof_only(sl_node_kind(v_self, v_n))))) {
{
sl_lower(v_self, v_n, true);
}
}
}}
if ((!v_declare_only)) {
{
sl_write_expr(v_self, v_id);
if (v_saved) {
{
sl_write(v_self, SL_BYTES(")"));
}
}
}
}
}
}
static void sl_operand(Compiler * v_self, size_t v_id, size_t v_i) {
(void)v_self;
(void)v_id;
(void)v_i;
Bytes t_55;
{
size_t v_n = sl_child(v_self, v_id, v_i);
(void)v_n;
ty_NodeKind v_k = sl_node_kind(v_self, v_n);
(void)v_k;
ty_Type v_t = sl_inferred_type(v_self, v_n);
(void)v_t;
if ((((((v_i==((size_t)0)) && sl_is_kind(v_self, v_id, sl_KMethod())) && (!eq_NodeKind(v_k, sl_KBorrowMut()))) && (t_55 = sl_spelling(v_self, v_id, ((size_t)1)), !equal(t_55, SL_BYTES("view")))) && (!sl_slot_method(v_self, v_id)))) {
{
sl_write(v_self, SL_BYTES("&"));
}
}
if (((v_i==((size_t)0)) && sl_slot_method(v_self, v_id))) {
sl_render(v_self, v_id, SL_BYTES("slot_$i"));
} else {
if ((((eq_NodeKind(v_k, sl_KName())) || (eq_NodeKind(v_k, sl_KCmp()))) || (eq_NodeKind(v_k, sl_KTypeApply())))) {
{
Bytes v_spelling = sl_text(v_self, v_n);
(void)v_spelling;
sl_write(v_self, v_spelling);
}
} else {
if (((eq_Type(v_t, sl_TUnknown())) || (eq_Type(v_t, sl_TUnit())))) {
sl_write_stmt(v_self, v_n);
} else {
if ((sl_needs_temp(v_self, v_id, v_i) || sl_needs_steps(v_self, v_n))) {
sl_temp(v_self, v_n);
} else {
sl_lower(v_self, v_n, false);
}
}
}
}
}
}
static void sl_render(Compiler * v_self, size_t v_id, Bytes v_fmt) {
(void)v_self;
(void)v_id;
(void)v_fmt;
ty_Type t_146;
size_t t_219;
{
size_t v_start = ((size_t)0);
(void)v_start;
size_t v_i = ((size_t)0);
(void)v_i;
while (v_i<v_fmt.len) {
size_t before = sub(v_fmt.len, v_i);
if (sl_starts_with(v_fmt, v_i, SL_BYTES("$"))) {
{
sl_write(v_self, slice(v_fmt, v_start, v_i));
v_i = add(v_i, ((size_t)1));
Bytes v_key = slice(v_fmt, v_i, add(v_i, ((size_t)1)));
(void)v_key;
if (equal(v_key, SL_BYTES("*"))) {
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
size_t v_first = ((((eq_NodeKind(v_k, sl_KBlock())) || (eq_NodeKind(v_k, sl_KRangeLoop()))) || (eq_NodeKind(v_k, sl_KLoop()))) ? sl_statement_start(v_self, v_id) : ((size_t)1));
(void)v_first;
sl_sequence(v_self, v_id, v_first, sl_arity(v_self, v_id));
}
} else {
if (equal(v_key, SL_BYTES("\077"))) {
{
size_t v_test = sl_child(v_self, v_id, ((size_t)0));
(void)v_test;
if (((sl_is_kind(v_self, v_test, sl_KCompare()) && (t_146 = sl_inferred_type(v_self, sl_child(v_self, v_test, ((size_t)0))), (!eq_Type(t_146, sl_TBytes())))) && (!sl_needs_steps(v_self, v_test)))) {
sl_operand(v_self, v_id, ((size_t)0));
} else {
sl_render(v_self, v_id, SL_BYTES("($0)"));
}
}
} else {
if (equal(v_key, SL_BYTES("T"))) {
{
sl_write_type(v_self, sl_inferred_type(v_self, v_id));
}
} else {
if (equal(v_key, SL_BYTES("m"))) {
sl_operand(v_self, v_id, sl_after_invariants(v_self, v_id, ((size_t)1)));
} else {
if (equal(v_key, SL_BYTES("i"))) {
sl_temp(v_self, v_id);
} else {
sl_operand(v_self, v_id, (t_219 = sl_widen(at(v_fmt, v_i)), sub(t_219, ((size_t)48))));
}
}
}
}
}
v_start = add(v_i, ((size_t)1));
}
}
v_i = add(v_i, ((size_t)1));
progress(v_fmt.len, before, v_i);
}
sl_write(v_self, slice(v_fmt, v_start, v_i));
}
}
static Bytes sl_operation(const Compiler * v_self, size_t v_id, ty_NodeKind v_k) {
(void)v_self;
(void)v_id;
(void)v_k;
ty_Type t_55;
Bytes v_op = sl_text(v_self, sl_child(v_self, v_id, ((size_t)1)));
(void)v_op;
return ((eq_NodeKind(v_k, sl_KBinary())) ? (equal(v_op, SL_BYTES("*")) ? SL_BYTES("sl_mul($0, $2)") : (equal(v_op, SL_BYTES("/")) ? SL_BYTES("sl_div($0, $2)") : SL_BYTES("sl_rem($0, $2)"))) : ((t_55 = sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0))), (!eq_Type(t_55, sl_TBytes()))) ? SL_BYTES("($0$1$2)") : (equal(v_op, SL_BYTES("==")) ? SL_BYTES("equal($0, $2)") : SL_BYTES("!equal($0, $2)"))));
}
static bool sl_arithmetic_op(ty_NodeKind v_k) {
(void)v_k;
return (((((eq_NodeKind(v_k, sl_KAdd())) || (eq_NodeKind(v_k, sl_KSub()))) || (eq_NodeKind(v_k, sl_KBinary()))) || (eq_NodeKind(v_k, sl_KMinus()))) || (eq_NodeKind(v_k, sl_KComplement())));
}
static Bytes sl_real_expr(const Compiler * v_self, size_t v_id, ty_NodeKind v_k) {
(void)v_self;
(void)v_id;
(void)v_k;
Bytes t_41;
return ((eq_NodeKind(v_k, sl_KAdd())) ? SL_BYTES("(($0)+($1))") : ((eq_NodeKind(v_k, sl_KSub())) ? SL_BYTES("(($0)-($1))") : ((eq_NodeKind(v_k, sl_KMinus())) ? SL_BYTES("(-($0))") : ((t_41 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_41, SL_BYTES("*"))) ? SL_BYTES("(($0)*($2))") : SL_BYTES("slop_real_div($0, $2)")))));
}
static void sl_emit_call(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_14;
size_t t_29;
size_t t_43;
size_t t_57;
size_t t_100;
size_t t_113;
size_t t_137;
if ((t_14 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_14, SL_BYTES("move")))) {
sl_emit_move(v_self, v_id);
} else {
if ((t_29 = sl_child(v_self, v_id, ((size_t)0)), sl_is_fact(v_self, t_29, sl_VectorCall()))) {
sl_emit_vector_new(v_self, v_id);
} else {
if ((t_43 = sl_child(v_self, v_id, ((size_t)0)), sl_is_fact(v_self, t_43, sl_ResultCall()))) {
sl_emit_constructor(v_self, v_id);
} else {
if ((t_57 = sl_child(v_self, v_id, ((size_t)0)), sl_is_fact(v_self, t_57, sl_GenericCase()))) {
sl_emit_generic_case(v_self, v_id);
} else {
if (sl_parallel_fold(sl_spelling(v_self, v_id, ((size_t)0)))) {
sl_emit_fold(v_self, v_id);
} else {
if (((!sl_compiler_mode(v_self)) && sl_integer_primitive(sl_spelling(v_self, v_id, ((size_t)0))))) {
sl_emit_integer_call(v_self, v_id);
} else {
if (((t_100 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), (t_100!=((size_t)0))) && (t_113 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), sl_is_kind(v_self, t_113, sl_KCallback())))) {
sl_render(v_self, v_id, ((!sl_has_environment(v_self, sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))))) ? SL_BYTES("v_$0($*)") : ((t_137 = sl_arity(v_self, v_id), (t_137==((size_t)1))) ? SL_BYTES("v_$0.call(v_$0.scope)") : SL_BYTES("v_$0.call(v_$0.scope, $*)"))));
} else {
sl_render(v_self, v_id, SL_BYTES("sl_$0($*)"));
}
}
}
}
}
}
}
}
static void sl_bad_emit(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
sl_error_at(v_self, v_id, SL_BYTES("cannot emit expression"));
}
static void sl_write_expr(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
ty_Type t_22;
ty_Type t_54;
size_t t_123;
size_t t_137;
size_t t_154;
size_t t_232;
size_t t_364;
Bytes t_385;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if ((sl_arithmetic_op(v_k) && (((t_22 = sl_inferred_type(v_self, v_id), (!eq_Type(t_22, sl_TUsize()))) || (eq_NodeKind(v_k, sl_KComplement()))) || ((eq_NodeKind(v_k, sl_KBinary())) && sl_machine_op(sl_spelling(v_self, v_id, ((size_t)1))))))) {
{
if (t_54 = sl_inferred_type(v_self, v_id), (eq_Type(t_54, sl_TF64()))) {
sl_render(v_self, v_id, sl_real_expr(v_self, v_id, v_k));
} else {
sl_emit_integer_op(v_self, v_id);
}
}
} else {
{
ty_NodeKind t_486 = v_k;
switch (t_486.tag) {
case 51: {
sl_emit_integer_literal(v_self, v_id, false);
break;
}
case 52: {
sl_write_real(v_self, v_id);
break;
}
case 53: {
sl_quoted_text(v_self, sl_spelling(v_self, v_id, ((size_t)0)));
break;
}
case 54: {
sl_render(v_self, v_id, SL_BYTES("true"));
break;
}
case 55: {
sl_render(v_self, v_id, SL_BYTES("false"));
break;
}
case 56: {
if ((t_123 = sl_child(v_self, v_id, ((size_t)0)), sl_is_fact(v_self, t_123, sl_GenericCase()))) {
sl_emit_generic_case(v_self, v_id);
} else {
if ((t_137 = sl_child(v_self, v_id, ((size_t)0)), sl_is_fact(v_self, t_137, sl_EmptyConstructor()))) {
sl_render(v_self, v_id, SL_BYTES("sl_$0()"));
} else {
if (t_154 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), (t_154!=((size_t)0))) {
sl_emit_provider(v_self, v_id);
} else {
sl_render(v_self, v_id, SL_BYTES("v_$0"));
}
}
}
break;
}
case 57: {
if (((!sl_compiler_mode(v_self)) || sl_vector(sl_inferred_type(v_self, v_id)))) {
sl_write_place(v_self, v_id);
} else {
sl_render(v_self, v_id, SL_BYTES("v_$0"));
}
break;
}
case 58: {
if ((sl_vector(sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0)))) || sl_vector_view(sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0)))))) {
sl_emit_vector_read(v_self, v_id);
} else {
sl_render(v_self, v_id, ((t_232 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), (t_232==((size_t)1))) ? SL_BYTES("SL_AT_PROVEN(v_$0, $1)") : SL_BYTES("at(v_$0, $1)")));
}
break;
}
case 59: {
sl_emit_slice(v_self, v_id);
break;
}
case 61: case 60: {
sl_render(v_self, v_id, sl_field_format(v_self, v_id, false));
break;
}
case 62: {
sl_render(v_self, v_id, sl_field_format(v_self, v_id, true));
break;
}
case 63: {
sl_render(v_self, v_id, SL_BYTES("SL_VEC_AT($T, $0, ($1))"));
break;
}
case 64: {
sl_emit_call(v_self, v_id);
break;
}
case 65: {
sl_emit_method(v_self, v_id);
break;
}
case 46: {
sl_render(v_self, v_id, SL_BYTES("($0 \077 $1 : $2)"));
break;
}
case 67: {
sl_render(v_self, v_id, SL_BYTES("(!$0)"));
break;
}
case 71: {
sl_render(v_self, v_id, SL_BYTES("($0 && $1)"));
break;
}
case 72: {
sl_render(v_self, v_id, SL_BYTES("($0 || $1)"));
break;
}
case 69: {
sl_render(v_self, v_id, (sl_proven_next(v_self, v_id) ? SL_BYTES("SL_NEXT_PROVEN($0, $1)") : SL_BYTES("add($0, $1)")));
break;
}
case 70: {
sl_render(v_self, v_id, SL_BYTES("sub($0, $1)"));
break;
}
case 74: {
{
ty_Type v_t = sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0)));
(void)v_t;
if (t_364 = sl_type_id(v_self, v_t), (t_364==((size_t)0))) {
sl_render(v_self, v_id, sl_operation(v_self, v_id, v_k));
} else {
{
sl_write(v_self, ((t_385 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_385, SL_BYTES("=="))) ? SL_BYTES("(eq_") : SL_BYTES("(!eq_")));
sl_write(v_self, sl_type_key(v_t));
sl_render(v_self, v_id, SL_BYTES("($0, $2))"));
}
}
}
break;
}
case 73: {
sl_render(v_self, v_id, sl_operation(v_self, v_id, v_k));
break;
}
case 1: case 2: case 3: case 4: case 5: case 6: case 7: case 8: case 9: case 10: case 11: case 12: case 13: case 14: case 15: case 16: case 17: case 18: case 19: case 20: case 21: case 22: case 23: case 24: case 25: case 26: case 27: case 28: case 29: case 30: case 31: case 32: case 77: case 78: case 33: case 34: case 35: case 36: case 37: case 38: case 39: case 40: case 41: case 42: case 43: case 44: case 45: case 47: case 48: case 49: case 76: case 50: case 66: case 68: case 79: case 75: {
sl_bad_emit(v_self, v_id);
break;
}
default: abort();
}}
}
}
}
static void sl_sequence(Compiler * v_self, size_t v_id, size_t v_first, size_t v_stop) {
(void)v_self;
(void)v_id;
(void)v_first;
(void)v_stop;
Bytes t_133;
{
bool v_call = sl_is_kind(v_self, v_id, sl_KCall());
(void)v_call;
bool v_loop = (sl_is_kind(v_self, v_id, sl_KLoop()) || sl_is_kind(v_self, v_id, sl_KRangeLoop()));
(void)v_loop;
size_t v_base = sl_local_count(v_self);
(void)v_base;
if (v_loop) {
{
sl_bind_local(v_self, SL_BYTES(""), sl_TUnknown(), false);
}
}
bool v_receiver = (v_call && sl_uses_receiver(v_self, v_id));
(void)v_receiver;
if (v_receiver) {
{
sl_write(v_self, SL_BYTES("v_self"));
}
}
{
size_t v_i = v_first;
size_t stop = v_stop;
for (; v_i < stop; ++v_i) {
if (v_call) {
{
if (((v_i>v_first) || v_receiver)) {
{
sl_write(v_self, SL_BYTES(", "));
}
}
size_t v_arg = sl_child(v_self, v_id, v_i);
(void)v_arg;
ty_Type v_given = sl_inferred_type(v_self, v_arg);
(void)v_given;
bool v_lent = sl_is_kind(v_self, v_arg, sl_KBorrowMut());
(void)v_lent;
ty_Type v_want = (((!sl_compiler_mode(v_self)) && ((v_lent || sl_vector(v_given)) || sl_vector_view(v_given))) ? (t_133 = sl_spelling(v_self, v_id, ((size_t)0)), sl_argument_type(v_self, t_133, (v_receiver ? v_i : sub(v_i, ((size_t)1))))) : sl_TUnknown());
(void)v_want;
bool v_borrow = ((sl_vector(v_given) && sl_vector_view(v_want)) || (sl_vector_view(v_given) && (eq_Type(v_want, sl_TBytes()))));
(void)v_borrow;
if (v_borrow) {
{
sl_write(v_self, ((eq_Type(v_want, sl_TBytes())) ? SL_BYTES("slop_view_bytes(") : SL_BYTES("slop_vec_view(")));
}
}
if ((v_lent && sl_slice_loan(v_want))) {
sl_emit_slice_loan(v_self, v_arg);
} else {
sl_operand(v_self, v_id, v_i);
}
if (v_borrow) {
{
sl_write(v_self, SL_BYTES(")"));
}
}
}
} else {
{
size_t v_n = sl_child(v_self, v_id, v_i);
(void)v_n;
sl_write_stmt(v_self, v_n);
}
}
}}
if (v_loop) {
{
sl_drop_to(v_self, v_base, false);
sl_rewind_locals(v_self, v_base);
}
}
}
}
static void sl_write_stmt(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_116;
size_t t_172;
size_t t_208;
Bytes t_278;
ty_Type t_282;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if (((eq_NodeKind(v_k, sl_KAssign())) || sl_is_binding(v_k))) {
sl_prepare(v_self, sl_initializer(v_self, v_id));
} else {
if (((eq_NodeKind(v_k, sl_KBranch())) || (eq_NodeKind(v_k, sl_KMatch())))) {
sl_prepare(v_self, sl_child(v_self, v_id, ((size_t)0)));
} else {
if (eq_NodeKind(v_k, sl_KRangeLoop())) {
{
sl_prepare_operand(v_self, v_id, ((size_t)1));
sl_prepare_operand(v_self, v_id, ((size_t)2));
}
}
}
}
if (eq_NodeKind(v_k, sl_KMatch())) {
sl_emit_match(v_self, v_id, sl_TUnit());
} else {
if (((eq_NodeKind(v_k, sl_KBlock())) || (eq_NodeKind(v_k, sl_KScratch())))) {
sl_emit_scoped_block(v_self, v_id);
} else {
if (eq_NodeKind(v_k, sl_KBranch())) {
sl_render(v_self, v_id, ((t_116 = sl_arity(v_self, v_id), (t_116==((size_t)2))) ? SL_BYTES("if $\077 {\n$1}\n") : SL_BYTES("if $\077 {\n$1} else {\n$2}\n")));
} else {
if (((eq_NodeKind(v_k, sl_KRangeLoop())) || (eq_NodeKind(v_k, sl_KLoop())))) {
sl_emit_loop(v_self, v_id, (eq_NodeKind(v_k, sl_KRangeLoop())));
} else {
if (((eq_NodeKind(v_k, sl_KContinue())) || (eq_NodeKind(v_k, sl_KBreak())))) {
{
sl_drop_to(v_self, ((size_t)0), true);
(t_172 = sl_number_of(v_self, v_id), sl_render(v_self, t_172, ((eq_NodeKind(v_k, sl_KContinue())) ? SL_BYTES("goto next_$i;\n") : SL_BYTES("goto done_$i;\n"))));
}
} else {
if (eq_NodeKind(v_k, sl_KReturn())) {
{
ty_Type v_result = sl_inferred_type(v_self, v_id);
(void)v_result;
sl_write(v_self, SL_BYTES("{\n"));
(t_208 = sl_child(v_self, v_id, ((size_t)0)), sl_function_body(v_self, t_208, v_result));
if (eq_Type(v_result, sl_TUnit())) {
{
sl_leave_slots(v_self);
}
}
sl_write(v_self, SL_BYTES("}\n"));
}
} else {
if (eq_NodeKind(v_k, sl_KAssign())) {
sl_render(v_self, v_id, SL_BYTES("v_$0 = $1;\n"));
} else {
if (eq_NodeKind(v_k, sl_KStore())) {
sl_emit_store(v_self, v_id);
} else {
if (sl_is_binding(v_k)) {
{
sl_render(v_self, v_id, (sl_typed_binding(v_k) ? SL_BYTES("$T v_$0 = $2;\n") : SL_BYTES("$T v_$0 = $1;\n")));
if (sl_owner(v_self, sl_inferred_type(v_self, v_id))) {
{
(t_278 = sl_spelling(v_self, v_id, ((size_t)0)), t_282 = sl_inferred_type(v_self, v_id), sl_bind_local(v_self, t_278, t_282, false));
}
}
if (((!sl_compiler_mode(v_self)) || sl_hosted(v_self))) {
{
sl_render(v_self, v_id, SL_BYTES("(void)v_$0;\n"));
}
}
}
} else {
if (((eq_NodeKind(v_k, sl_KTry())) || (((eq_NodeKind(v_k, sl_KCall())) || (eq_NodeKind(v_k, sl_KMethod()))) && sl_needs_steps(v_self, v_id)))) {
sl_prepare(v_self, v_id);
} else {
if (((eq_NodeKind(v_k, sl_KCall())) || (eq_NodeKind(v_k, sl_KMethod())))) {
{
sl_lower(v_self, v_id, false);
sl_write(v_self, SL_BYTES(";\n"));
}
} else {
if ((((eq_NodeKind(v_k, sl_KUnit())) || (eq_NodeKind(v_k, sl_KProve()))) || (eq_NodeKind(v_k, sl_KGhost())))) {
} else {
sl_error_at(v_self, v_id, SL_BYTES("cannot emit statement"));
}
}
}
}
}
}
}
}
}
}
}
}
}
}
static void sl_leave_slots(Compiler * v_self) {
(void)v_self;
{
sl_drop_to(v_self, ((size_t)0), false);
sl_write(v_self, SL_BYTES("goto slop_exit;\n"));
}
}
static void sl_function_body(Compiler * v_self, size_t v_body, ty_Type v_result) {
(void)v_self;
(void)v_body;
(void)v_result;
size_t t_40;
size_t t_115;
size_t t_150;
if (eq_Type(v_result, sl_TUnit())) {
sl_write_stmt(v_self, v_body);
} else {
{
size_t v_base = sl_local_count(v_self);
(void)v_base;
bool v_block = sl_is_kind(v_self, v_body, sl_KBlock());
(void)v_block;
size_t v_last = (v_block ? (t_40 = sl_arity(v_self, v_body), sub(t_40, ((size_t)1))) : ((size_t)0));
(void)v_last;
if (v_block) {
{
sl_sequence(v_self, v_body, ((size_t)0), v_last);
}
}
size_t v_tail = (v_block ? sl_child(v_self, v_body, v_last) : v_body);
(void)v_tail;
if (sl_is_kind(v_self, v_tail, sl_KMatch())) {
{
sl_prepare(v_self, sl_child(v_self, v_tail, ((size_t)0)));
sl_emit_match(v_self, v_tail, v_result);
}
} else {
if (sl_is_kind(v_self, v_tail, sl_KReturn())) {
sl_write_stmt(v_self, v_tail);
} else {
{
sl_prepare(v_self, v_tail);
if (sl_slot_result(v_self)) {
sl_write(v_self, SL_BYTES("slop_result = "));
} else {
if (t_115 = sl_local_count(v_self), (t_115==((size_t)0))) {
sl_write(v_self, SL_BYTES("return "));
} else {
{
sl_write_type(v_self, v_result);
sl_render(v_self, v_tail, SL_BYTES(" out_$i = "));
}
}
}
sl_prepared(v_self, v_tail);
sl_write(v_self, SL_BYTES(";\n"));
if (sl_slot_result(v_self)) {
sl_leave_slots(v_self);
} else {
if (t_150 = sl_local_count(v_self), (t_150>((size_t)0))) {
{
sl_drop_to(v_self, ((size_t)0), false);
sl_render(v_self, v_tail, SL_BYTES("return out_$i;\n"));
}
}
}
}
}
}
sl_rewind_locals(v_self, v_base);
}
}
}
static void sl_emit_variants(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_v = sl_child(v_self, v_id, v_i);
(void)v_v;
sl_render(v_self, v_v, SL_BYTES("static Token sl_$0(size_t end) { return (Token){\"$0\", end}; }\n"));
}}
}
}
static void sl_emit_function(Compiler * v_self, size_t v_id, bool v_prototype) {
(void)v_self;
(void)v_id;
(void)v_prototype;
size_t t_46;
bool t_194;
size_t t_208;
{
if ((!v_prototype)) {
{
sl_section(v_self, v_id);
}
}
size_t v_params = sl_child(v_self, v_id, ((size_t)1));
(void)v_params;
ty_Type v_result = sl_type_at(v_self, sl_child(v_self, v_id, ((size_t)2)));
(void)v_result;
size_t v_body = sl_child(v_self, v_id, (t_46 = sl_arity(v_self, v_id), sub(t_46, ((size_t)1))));
(void)v_body;
size_t v_count = sl_arity(v_self, v_params);
(void)v_count;
Bytes v_cursor = SL_BYTES("");
(void)v_cursor;
bool v_compiler = sl_compiler_mode(v_self);
(void)v_compiler;
sl_write(v_self, (v_compiler ? SL_BYTES("static ") : SL_BYTES("SL_LOCAL ")));
sl_write_type(v_self, v_result);
sl_render(v_self, v_id, (((v_compiler || v_prototype) || sl_core_mode(v_self)) ? SL_BYTES(" sl_$0(") : SL_BYTES(" slop_body_$0(")));
if (v_count==((size_t)0)) {
{
sl_write(v_self, SL_BYTES("void"));
}
}
bool v_host = sl_hosted(v_self);
(void)v_host;
bool v_uses = (((!v_compiler) || v_host) && (!v_prototype));
(void)v_uses;
{
size_t v_pass = ((size_t)0);
size_t stop = (v_uses ? ((size_t)2) : ((size_t)1));
for (; v_pass < stop; ++v_pass) {
bool v_discard = (v_pass==((size_t)1));
(void)v_discard;
{
size_t v_i = ((size_t)0);
size_t stop = v_count;
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_params, v_i);
(void)v_g;
ty_Type v_t = sl_param_type(v_self, v_g);
(void)v_t;
bool v_slot = ((!v_compiler) && sl_is_kind(v_self, v_g, sl_KExclusive()));
(void)v_slot;
bool v_lent = sl_slice_loan(v_t);
(void)v_lent;
if (v_slot) {
{
(t_194 = (sl_owner(v_self, v_t) || sl_shareable(v_self, v_t, sl_type_id(v_self, v_t))), sl_need(v_self, t_194, v_g, SL_BYTES("mutable slot contains a shared resource")));
}
}
{
size_t v_j = ((size_t)0);
size_t stop = (t_208 = sl_arity(v_self, v_g), sub(t_208, ((size_t)1)));
for (; v_j < stop; ++v_j) {
Bytes v_arg = sl_text(v_self, sl_child(v_self, v_g, v_j));
(void)v_arg;
if (((eq_Type(v_t, sl_TParserMut())) && ((!v_host) || (!sl_cursor_helper(sl_spelling(v_self, v_id, ((size_t)0))))))) {
{
v_cursor = v_arg;
}
}
if ((v_discard && v_slot)) {
{
sl_write_type(v_self, v_t);
sl_write(v_self, SL_BYTES(" v_"));
sl_write(v_self, v_arg);
sl_write(v_self, SL_BYTES(" = *slot_"));
}
} else {
if ((v_discard && v_lent)) {
{
sl_write(v_self, SL_BYTES("SlopView v_"));
sl_write(v_self, v_arg);
sl_write(v_self, SL_BYTES(" = slop_slice_view(slot_"));
sl_write(v_self, v_arg);
sl_write(v_self, SL_BYTES(");\n(void)v_"));
}
} else {
if (v_discard) {
sl_write(v_self, SL_BYTES("(void)v_"));
} else {
{
if (((v_i>((size_t)0)) || (v_j>((size_t)0)))) {
{
sl_write(v_self, SL_BYTES(", "));
}
}
sl_write_type(v_self, v_t);
sl_write(v_self, (v_slot ? SL_BYTES(" *slot_") : (v_lent ? SL_BYTES(" slot_") : SL_BYTES(" v_"))));
}
}
}
}
sl_write(v_self, v_arg);
if (v_discard) {
{
sl_write(v_self, SL_BYTES(";\n"));
}
}
}}
}}
if ((!v_discard)) {
{
sl_write(v_self, (v_prototype ? SL_BYTES(");\n") : SL_BYTES(") {\n")));
}
}
}}
if (v_prototype) {
} else {
{
if (sl_result_key(v_result)) {
{
sl_write(v_self, SL_BYTES("typedef "));
sl_write_type(v_self, v_result);
sl_write(v_self, SL_BYTES(" slop_return_type;\n(void)sizeof(slop_return_type);\n"));
}
}
sl_set_slot_result(v_self, (((!v_compiler) && (!eq_Type(v_result, sl_TUnit()))) && sl_copies_back(v_self, v_params)));
if (sl_slot_result(v_self)) {
{
sl_write_type(v_self, v_result);
sl_write(v_self, SL_BYTES(" slop_result;\n"));
}
}
sl_lower(v_self, v_body, true);
if (!equal(v_cursor, SL_BYTES(""))) {
{
sl_write(v_self, (v_host ? SL_BYTES("sl_enter(v_") : SL_BYTES("enter(v_")));
sl_write(v_self, v_cursor);
sl_write(v_self, SL_BYTES(");\n"));
}
}
sl_function_body(v_self, v_body, v_result);
if (((!v_compiler) && ((eq_Type(v_result, sl_TUnit())) || sl_slot_result(v_self)))) {
{
if ((sl_slot_result(v_self) || sl_has_return(v_self, v_body))) {
{
sl_write(v_self, SL_BYTES("slop_exit: ;\n"));
}
}
sl_write_back(v_self, v_params);
}
}
if (sl_slot_result(v_self)) {
{
sl_write(v_self, SL_BYTES("return slop_result;\n"));
}
}
if (!equal(v_cursor, SL_BYTES(""))) {
{
sl_write(v_self, (v_host ? SL_BYTES("sl_leave(v_") : SL_BYTES("--v_")));
sl_write(v_self, v_cursor);
sl_write(v_self, (v_host ? SL_BYTES(");\n") : SL_BYTES("->depth;\n")));
}
}
sl_write(v_self, SL_BYTES("}\n"));
sl_section(v_self, ((size_t)0));
}
}
}
}
static void sl_functions(Compiler * v_self, bool v_prototype) {
(void)v_self;
(void)v_prototype;
Bytes t_88;
Bytes t_101;
{
size_t v_file = sl_root(v_self);
(void)v_file;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
size_t v_id = sl_child(v_self, v_file, v_i);
(void)v_id;
size_t v_start = sl_code_offset(v_self);
(void)v_start;
if (sl_is_kind(v_self, v_id, sl_KTags())) {
{
if (((v_prototype && sl_compiler_mode(v_self)) && (v_i==((size_t)0)))) {
{
sl_emit_variants(v_self, v_id);
}
}
}
} else {
if (((sl_is_kind(v_self, v_id, sl_KRecord()) || sl_is_kind(v_self, v_id, sl_KTypeApply())) || sl_is_kind(v_self, v_id, sl_KCallback()))) {
} else {
if (((v_prototype && sl_compiler_mode(v_self)) && (t_88 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_88, SL_BYTES("next_token"))))) {
} else {
if (((!v_prototype) && (t_101 = sl_cached(v_self, v_id), !equal(t_101, SL_BYTES(""))))) {
{
sl_section(v_self, v_id);
sl_write(v_self, sl_cached(v_self, v_id));
sl_section(v_self, ((size_t)0));
}
} else {
sl_emit_function(v_self, v_id, v_prototype);
}
}
}
}
sl_code_part(v_self, v_id, v_start);
}}
}
}
static void sl_emit_program(Compiler * v_self) {
(void)v_self;
sl_emit_translation(v_self, true);
}
static void sl_emit_translation(Compiler * v_self, bool v_driver) {
(void)v_self;
(void)v_driver;
size_t t_21;
ty_Type t_52;
size_t t_171;
ty_Type t_181;
{
bool v_compiler = sl_compiler_mode(v_self);
(void)v_compiler;
if (sl_wasm_mode(v_self)) {
{
sl_write(v_self, SL_BYTES("#define SLOP_WASM_TARGET 1\n"));
if ((t_21 = sl_root(v_self), sl_program_effect(v_self, t_21, ((size_t)16)))) {
{
sl_write(v_self, SL_BYTES("#define SLOP_USE_CLOCK 1\n"));
}
}
}
}
sl_write(v_self, SL_BYTES("#ifndef _GNU_SOURCE\n#define _GNU_SOURCE\n#endif\n#ifndef _FILE_OFFSET_BITS\n#define _FILE_OFFSET_BITS 64\n#endif\n"));
sl_write(v_self, SL_BYTES("#include \"runtime.h\"\n#include \"integers.h\"\n#include \"system.h\"\n"));
if (sl_hosted(v_self)) {
sl_write(v_self, SL_BYTES("static Token sl_next_token(Bytes, size_t);\n"));
} else {
if (v_compiler) {
{
if (t_52 = sl_return_type(v_self, SL_BYTES("collect_templates")), (!eq_Type(t_52, sl_TUnknown()))) {
{
sl_write(v_self, SL_BYTES("#define SLOP_TEMPLATE_TABLE 1\n"));
}
}
sl_write(v_self, SL_BYTES("static Token sl_next_token(Bytes, size_t);\n#include \"input.h\"\n#include \"parser_runtime.h\"\n#include \"compiler_runtime.h\"\n"));
}
}
}
sl_write(v_self, SL_BYTES("#define SL_BYTES(s) ((Bytes){(const uint8_t *)(s), sizeof(s)-1})\n"));
sl_code_preamble(v_self);
size_t v_file = sl_root(v_self);
(void)v_file;
sl_emit_layouts(v_self, v_file);
if (sl_hosted(v_self)) {
{
sl_emit_state(v_self);
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_file, v_i);
(void)v_d;
if ((sl_is_kind(v_self, v_d, sl_KCallback()) && (!sl_static_callback(v_self, v_d)))) {
{
size_t v_start = sl_code_offset(v_self);
(void)v_start;
sl_emit_callback(v_self, v_d);
sl_code_part(v_self, v_d, v_start);
}
}
}}
sl_functions(v_self, true);
if ((!v_compiler)) {
{
sl_emit_guards(v_self, v_file, v_driver);
sl_emit_adapters(v_self);
sl_emit_visitors(v_self, v_file);
}
}
sl_functions(v_self, false);
sl_code_complete(v_self);
if (v_compiler) {
sl_write(v_self, SL_BYTES("#include \"compile_driver.c\"\n"));
} else {
if (v_driver) {
{
bool v_input = (t_171 = sl_arg_count(v_self, SL_BYTES("main")), (t_171==((size_t)1)));
(void)v_input;
bool v_unit = (t_181 = sl_return_type(v_self, SL_BYTES("main")), (eq_Type(t_181, sl_TUnit())));
(void)v_unit;
if (v_input) {
{
sl_write(v_self, SL_BYTES("#include \"program_input.h\"\n"));
}
}
if ((sl_wasm_mode(v_self) && (!sl_program_effect(v_self, v_file, ((size_t)8))))) {
sl_write(v_self, SL_BYTES("int main(void) { slop_program_init(0,NULL); "));
} else {
sl_write(v_self, SL_BYTES("int main(int argc, char **argv) { slop_program_init(argc,argv); "));
}
if (v_input) {
sl_write(v_self, (v_unit ? SL_BYTES("return run_input_unit(sl_main);") : SL_BYTES("return run_input_status(sl_main);")));
} else {
sl_write(v_self, (v_unit ? SL_BYTES("sl_main(); return finish_program(0);") : SL_BYTES("return finish_program(sl_main());")));
}
sl_write(v_self, SL_BYTES(" }\n"));
}
}
}
}
}
static void sl_require_equality(Compiler * v_self, ty_Type v_t, size_t v_site) {
(void)v_self;
(void)v_t;
(void)v_site;
bool t_38;
size_t t_33;
ty_Type t_47;
size_t t_91;
bool t_170;
size_t t_165;
size_t t_179;
ty_Type t_187;
{
size_t v_d = sl_type_id(v_self, v_t);
(void)v_d;
(t_38 = (((v_d!=((size_t)0)) && sl_value_type(v_self, v_t)) && (t_33 = sl_callback_id(v_self, v_t), (t_33==((size_t)0)))), sl_need(v_self, t_38, v_site, SL_BYTES("unsupported comparison")));
if (t_47 = sl_inferred_type(v_self, v_d), (eq_Type(t_47, sl_TUnknown()))) {
{
size_t v_pending = v_d;
(void)v_pending;
sl_note_number(v_self, v_d, ((size_t)1));
size_t v_fuel = sl_arity(v_self, sl_root(v_self));
(void)v_fuel;
while (v_pending!=((size_t)0)) {
size_t before = v_fuel;
v_fuel = sub(v_fuel, ((size_t)1));
size_t v_n = v_pending;
(void)v_n;
v_pending = (t_91 = sl_number_of(v_self, v_n), sub(t_91, ((size_t)1)));
sl_annotate(v_self, v_n, (sl_is_kind(v_self, v_n, sl_KTypeApply()) ? sl_type_at(v_self, v_n) : sl_child_type(v_self, v_n, ((size_t)0))));
{
size_t v_i = ((size_t)1);
size_t stop = sl_layout_end(v_self, v_n);
for (; v_i < stop; ++v_i) {
ty_Type v_field = sl_member_type(v_self, v_n, v_i);
(void)v_field;
if (((!eq_Type(v_field, sl_TUnit())) && (!sl_scalar(v_self, v_field)))) {
{
size_t v_dep = sl_type_id(v_self, v_field);
(void)v_dep;
(t_170 = (((v_dep!=((size_t)0)) && sl_value_type(v_self, v_field)) && (t_165 = sl_callback_id(v_self, v_field), (t_165==((size_t)0)))), sl_need(v_self, t_170, v_site, SL_BYTES("unsupported comparison")));
if (((t_179 = sl_number_of(v_self, v_dep), (t_179==((size_t)0))) && (t_187 = sl_inferred_type(v_self, v_dep), (eq_Type(t_187, sl_TUnknown()))))) {
{
sl_note_number(v_self, v_dep, add(v_pending, ((size_t)1)));
v_pending = v_dep;
}
}
}
}
}}
require(v_fuel < before, "loop measure did not decrease");
}
}
}
}
}
static void sl_emit_equality(Compiler * v_self, size_t v_d, ty_Type v_t) {
(void)v_self;
(void)v_d;
(void)v_t;
{
bool v_record = sl_is_kind(v_self, v_d, sl_KRecord());
(void)v_record;
sl_write(v_self, SL_BYTES("SL_LOCAL bool eq_"));
sl_write(v_self, sl_type_key(v_t));
sl_write(v_self, SL_BYTES("("));
sl_write_type(v_self, v_t);
sl_write(v_self, SL_BYTES(" a, "));
sl_write_type(v_self, v_t);
sl_write(v_self, (v_record ? SL_BYTES(" b) {\n") : SL_BYTES(" b) {\nif (a.tag != b.tag) return false;\nswitch (a.tag) {\n")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_layout_end(v_self, v_d);
for (; v_i < stop; ++v_i) {
ty_Type v_field = sl_member_type(v_self, v_d, v_i);
(void)v_field;
if (!eq_Type(v_field, sl_TUnit())) {
{
if (v_record) {
sl_write(v_self, ((v_i==((size_t)1)) ? SL_BYTES("return ") : SL_BYTES(" && ")));
} else {
{
sl_write(v_self, SL_BYTES("case "));
sl_digits(v_self, v_i, ((size_t)10), ((size_t)1));
sl_write(v_self, SL_BYTES(": return "));
}
}
Bytes v_path = (v_record ? SL_BYTES(".f_") : SL_BYTES(".data.p_"));
(void)v_path;
Bytes v_name = sl_variant_name(v_self, v_d, v_i);
(void)v_name;
bool v_direct = (sl_scalar(v_self, v_field) && (!eq_Type(v_field, sl_TBytes())));
(void)v_direct;
if (eq_Type(v_field, sl_TBytes())) {
sl_write(v_self, SL_BYTES("equal("));
} else {
if ((!v_direct)) {
{
sl_write(v_self, SL_BYTES("eq_"));
sl_write(v_self, sl_type_key(v_field));
sl_write(v_self, SL_BYTES("("));
}
}
}
sl_write(v_self, SL_BYTES("a"));
sl_write(v_self, v_path);
sl_write(v_self, v_name);
sl_write(v_self, (v_direct ? SL_BYTES("==b") : SL_BYTES(", b")));
sl_write(v_self, v_path);
sl_write(v_self, v_name);
if ((!v_direct)) {
{
sl_write(v_self, SL_BYTES(")"));
}
}
if ((!v_record)) {
{
sl_write(v_self, SL_BYTES(";\n"));
}
}
}
}
}}
sl_write(v_self, (v_record ? SL_BYTES(";\n}\n") : SL_BYTES("default: return true;\n}}\n")));
}
}
static size_t sl_after_invariants(const Compiler * v_self, size_t v_id, size_t v_first) {
(void)v_self;
(void)v_id;
(void)v_first;
size_t t_30;
size_t t_38;
size_t v_i = v_first;
(void)v_i;
if (sl_contracts_allowed(v_self)) {
{
while (((v_i<sl_arity(v_self, v_id)) && (t_30 = sl_child(v_self, v_id, v_i), sl_is_kind(v_self, t_30, sl_KInvariant())))) {
size_t before = (t_38 = sl_arity(v_self, v_id), sub(t_38, v_i));
v_i = add(v_i, ((size_t)1));
require((t_38 = sl_arity(v_self, v_id), sub(t_38, v_i)) < before, "loop measure did not decrease");
}
}
}
return v_i;
}
static size_t sl_statement_start(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_38;
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
return ((eq_NodeKind(v_k, sl_KRangeLoop())) ? sl_after_invariants(v_self, v_id, ((size_t)3)) : ((eq_NodeKind(v_k, sl_KLoop())) ? (t_38 = sl_after_invariants(v_self, v_id, ((size_t)1)), add(t_38, ((size_t)1))) : ((size_t)0)));
}
static void sl_locate_exits(Compiler * v_self, size_t v_id, size_t v_loop_id, size_t v_fn_id) {
(void)v_self;
(void)v_id;
(void)v_loop_id;
(void)v_fn_id;
bool t_45;
bool t_57;
bool t_94;
size_t t_88;
size_t t_134;
size_t t_131;
bool t_160;
bool t_182;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if (((eq_NodeKind(v_k, sl_KLambda())) || sl_proof_only(v_k))) {
} else {
if (((eq_NodeKind(v_k, sl_KBreak())) || (eq_NodeKind(v_k, sl_KContinue())))) {
{
(t_45 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_45, v_id, SL_BYTES("loop jumps are unavailable in compiler mode")));
(t_57 = (v_loop_id!=((size_t)0)), sl_need(v_self, t_57, v_id, SL_BYTES("jump outside loop")));
size_t v_header = sl_child(v_self, v_loop_id, (sl_is_kind(v_self, v_loop_id, sl_KRangeLoop()) ? ((size_t)2) : sl_after_invariants(v_self, v_loop_id, ((size_t)1))));
(void)v_header;
(t_94 = (t_88 = sl_source_start(v_self, v_id), (t_88>=sl_source_end(v_self, v_header))), sl_need(v_self, t_94, v_id, SL_BYTES("cannot jump from a loop header")));
sl_note_number(v_self, v_id, v_loop_id);
size_t v_flags = sl_number_of(v_self, v_loop_id);
(void)v_flags;
size_t v_bit = ((eq_NodeKind(v_k, sl_KBreak())) ? ((size_t)1) : ((size_t)2));
(void)v_bit;
if (t_134 = (t_131 = sl_div(v_flags, v_bit), sl_rem(t_131, ((size_t)2))), (t_134==((size_t)0))) {
{
sl_note_number(v_self, v_loop_id, add(v_flags, v_bit));
}
}
}
} else {
{
if (eq_NodeKind(v_k, sl_KTry())) {
{
(t_160 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_160, v_id, SL_BYTES("\077 is unavailable in compiler mode")));
sl_note_number(v_self, v_id, v_fn_id);
}
} else {
if (eq_NodeKind(v_k, sl_KReturn())) {
{
(t_182 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_182, v_id, SL_BYTES("early return is unavailable in compiler mode")));
sl_annotate(v_self, v_id, sl_child_type(v_self, v_fn_id, ((size_t)2)));
}
}
}
if (eq_NodeKind(v_k, sl_KRangeLoop())) {
{
sl_mark_successors(v_self, v_id);
}
}
size_t v_nested = (((eq_NodeKind(v_k, sl_KRangeLoop())) || (eq_NodeKind(v_k, sl_KLoop()))) ? v_id : v_loop_id);
(void)v_nested;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_part = sl_child(v_self, v_id, v_i);
(void)v_part;
if (sl_is_kind(v_self, v_part, sl_KRangeLoop())) {
{
sl_mark_counters(v_self, v_id, v_i);
}
}
sl_locate_exits(v_self, v_part, v_nested, v_fn_id);
}}
}
}
}
}
}
static bool sl_fixed(const Compiler * v_self, size_t v_id, size_t v_loop) {
(void)v_self;
(void)v_id;
(void)v_loop;
size_t t_42;
size_t t_52;
size_t t_60;
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
return ((eq_NodeKind(v_k, sl_KNumber())) ? true : (((eq_NodeKind(v_k, sl_KAdd())) || (eq_NodeKind(v_k, sl_KSub()))) ? ((t_42 = sl_child(v_self, v_id, ((size_t)0)), sl_fixed(v_self, t_42, v_loop)) && (t_52 = sl_child(v_self, v_id, ((size_t)1)), sl_fixed(v_self, t_52, v_loop))) : ((t_60 = sl_path_parts(v_self, v_id), (t_60>((size_t)0))) && (!sl_may_write(v_self, v_loop, sl_place_root(v_self, v_id))))));
}
static bool sl_may_write(const Compiler * v_self, size_t v_id, Bytes v_name) {
(void)v_self;
(void)v_id;
(void)v_name;
return (((sl_compiler_mode(v_self) && equal(v_name, SL_BYTES("self"))) || sl_writes_name(v_self, v_id, v_name)) || sl_writes_part(v_self, v_id, v_name));
}
static bool sl_writes_part(const Compiler * v_self, size_t v_id, Bytes v_name) {
(void)v_self;
(void)v_id;
(void)v_name;
Bytes t_24;
size_t t_47;
bool v_found = (sl_mutating_method(v_self, v_id) && (t_24 = sl_place_root(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_24, v_name)));
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
v_found = (v_found || (t_47 = sl_child(v_self, v_id, v_i), sl_writes_part(v_self, t_47, v_name)));
}}
return v_found;
}
static bool sl_nears_limit(const Compiler * v_self, size_t v_id, size_t v_measure) {
(void)v_self;
(void)v_id;
(void)v_measure;
size_t t_22;
return (sl_is_kind(v_self, v_measure, sl_KSub()) && (t_22 = sl_child(v_self, v_measure, ((size_t)0)), sl_fixed(v_self, t_22, v_id)));
}
static void sl_emit_loop(Compiler * v_self, size_t v_id, bool v_range) {
(void)v_self;
(void)v_id;
(void)v_range;
size_t t_171;
size_t t_189;
{
if (v_range) {
sl_render(v_self, v_id, SL_BYTES("{\nsize_t v_$0 = $1;\nsize_t stop = $2;\nfor (; v_$0 < stop; ++v_$0) {\n$*"));
} else {
if ((sl_needs_steps(v_self, sl_child(v_self, v_id, ((size_t)0))) || sl_needs_steps(v_self, sl_child(v_self, v_id, sl_after_invariants(v_self, v_id, ((size_t)1)))))) {
{
sl_write(v_self, SL_BYTES("for (;;) {\n"));
sl_prepare(v_self, sl_child(v_self, v_id, ((size_t)0)));
sl_render(v_self, v_id, SL_BYTES("if (!($0)) break;\nsize_t before;\n{\n"));
sl_prepare(v_self, sl_child(v_self, v_id, sl_after_invariants(v_self, v_id, ((size_t)1))));
sl_render(v_self, v_id, SL_BYTES("before = $m;\n}\n$*"));
}
} else {
sl_render(v_self, v_id, SL_BYTES("while $\077 {\nsize_t before = $m;\n$*"));
}
}
size_t v_flags = sl_number_of(v_self, v_id);
(void)v_flags;
if (v_flags>=((size_t)2)) {
{
sl_render(v_self, v_id, SL_BYTES("next_$i: ;\n"));
}
}
if (v_range) {
sl_write(v_self, SL_BYTES("}}\n"));
} else {
if (sl_needs_steps(v_self, sl_child(v_self, v_id, sl_after_invariants(v_self, v_id, ((size_t)1))))) {
{
sl_write(v_self, SL_BYTES("{\n"));
sl_prepare(v_self, sl_child(v_self, v_id, sl_after_invariants(v_self, v_id, ((size_t)1))));
sl_render(v_self, v_id, SL_BYTES("require($m < before, \"loop measure did not decrease\");\n}\n}\n"));
}
} else {
if (sl_nears_limit(v_self, v_id, sl_child(v_self, v_id, sl_after_invariants(v_self, v_id, ((size_t)1))))) {
(t_171 = sl_child(v_self, v_id, sl_after_invariants(v_self, v_id, ((size_t)1))), sl_render(v_self, t_171, SL_BYTES("progress($0, before, $1);\n}\n")));
} else {
sl_render(v_self, v_id, SL_BYTES("require($m < before, \"loop measure did not decrease\");\n}\n"));
}
}
}
if (t_189 = sl_rem(v_flags, ((size_t)2)), (t_189==((size_t)1))) {
{
sl_render(v_self, v_id, SL_BYTES("done_$i: ;\n"));
}
}
}
}
static bool sl_generic(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_12;
size_t t_23;
return ((t_12 = sl_arity(v_self, v_d), (t_12>((size_t)1))) && (t_23 = sl_child(v_self, v_d, ((size_t)1)), sl_is_kind(v_self, t_23, sl_KGenerics())));
}
static size_t sl_formal(const Compiler * v_self, size_t v_d, Bytes v_name) {
(void)v_self;
(void)v_d;
(void)v_name;
Bytes t_51;
size_t t_48;
size_t v_found = ((size_t)0);
(void)v_found;
if (((v_d!=((size_t)0)) && sl_generic(v_self, v_d))) {
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
if ((t_51 = (t_48 = sl_child(v_self, v_params, v_i), sl_spelling(v_self, t_48, ((size_t)0))), equal(t_51, v_name))) {
{
v_found = SL_NEXT_PROVEN(v_i, ((size_t)1));
}
}
}}
}
}
return v_found;
}
static size_t sl_template_type(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
Bytes t_36;
size_t v_found = ((size_t)0);
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = sl_generic_count(v_self);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_generic_at(v_self, v_i);
(void)v_d;
if (((!sl_is_kind(v_self, v_d, sl_KFunction())) && (t_36 = sl_spelling(v_self, v_d, ((size_t)0)), equal(t_36, v_name)))) {
{
v_found = v_d;
}
}
}}
return v_found;
}
static size_t sl_generic_variant(const Compiler * v_self, size_t v_d, Bytes v_name) {
(void)v_self;
(void)v_d;
(void)v_name;
Bytes t_38;
size_t t_35;
size_t v_found = ((size_t)0);
(void)v_found;
if (sl_is_kind(v_self, v_d, sl_KTags())) {
{
{
size_t v_i = ((size_t)2);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
if ((t_38 = (t_35 = sl_child(v_self, v_d, v_i), sl_spelling(v_self, t_35, ((size_t)0))), equal(t_38, v_name))) {
{
v_found = sub(v_i, ((size_t)1));
}
}
}}
}
}
return v_found;
}
static size_t sl_callable_template(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
size_t t_35;
Bytes t_59;
size_t v_found = ((size_t)0);
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = sl_generic_count(v_self);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_generic_at(v_self, v_i);
(void)v_d;
if (((sl_is_kind(v_self, v_d, sl_KTags()) && (t_35 = sl_generic_variant(v_self, v_d, v_name), (t_35!=((size_t)0)))) || ((sl_is_kind(v_self, v_d, sl_KFunction()) || sl_is_kind(v_self, v_d, sl_KRecord())) && (t_59 = sl_spelling(v_self, v_d, ((size_t)0)), equal(t_59, v_name))))) {
{
v_found = v_d;
}
}
}}
return v_found;
}
static void sl_validate_pattern(Compiler * v_self, size_t v_d, size_t v_n, bool v_unit, bool v_callback, bool v_storage) {
(void)v_self;
(void)v_d;
(void)v_n;
(void)v_unit;
(void)v_callback;
(void)v_storage;
bool t_64;
size_t t_60;
bool t_79;
bool t_92;
bool t_107;
bool t_132;
bool t_156;
bool t_189;
size_t t_166;
size_t t_259;
bool t_268;
bool t_351;
size_t t_302;
size_t t_345;
{
if (sl_is_kind(v_self, v_n, sl_KTypeApply())) {
{
Bytes v_name = sl_spelling(v_self, v_n, ((size_t)0));
(void)v_name;
size_t v_target = sl_template_type(v_self, v_name);
(void)v_target;
bool v_result = equal(v_name, SL_BYTES("Result"));
(void)v_result;
bool v_builtin = (v_result || equal(v_name, SL_BYTES("Vec")));
(void)v_builtin;
(t_64 = (t_60 = sl_formal(v_self, v_d, v_name), (t_60==((size_t)0))), sl_need(v_self, t_64, v_n, SL_BYTES("cannot apply a type parameter")));
(t_79 = (v_builtin || (v_target!=((size_t)0))), sl_need(v_self, t_79, v_n, SL_BYTES("expected a generic type")));
(t_92 = ((!v_result) || (!sl_compiler_mode(v_self))), sl_need(v_self, t_92, v_n, SL_BYTES("Result is unavailable in compiler mode")));
(t_107 = (!equal(v_name, SL_BYTES("Vec")) || v_storage), sl_need(v_self, t_107, v_n, SL_BYTES("Vec requires an owner result or a loan")));
(t_132 = (((v_storage || v_builtin) || (!sl_is_kind(v_self, v_target, sl_KRecord()))) || (!sl_owns_fields(v_self, v_target))), sl_need(v_self, t_132, v_n, SL_BYTES("an owning record requires a loan or transfer")));
(t_156 = (((v_callback || v_builtin) || (!sl_is_kind(v_self, v_target, sl_KCallback()))) || sl_static_callback(v_self, v_target)), sl_need(v_self, t_156, v_n, SL_BYTES("callback type requires a parameter")));
(t_189 = (t_166 = sl_arity(v_self, v_n), (t_166==add(((size_t)1), (v_result ? ((size_t)2) : (v_builtin ? ((size_t)1) : sl_arity(v_self, sl_child(v_self, v_target, ((size_t)1)))))))), sl_need(v_self, t_189, v_n, SL_BYTES("wrong number of type arguments")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_n);
for (; v_i < stop; ++v_i) {
bool v_can_own = ((v_storage && ((v_result && (v_i==((size_t)1))) || equal(v_name, SL_BYTES("Vec")))) || (((v_target!=((size_t)0)) && sl_is_kind(v_self, v_target, sl_KRecord())) && (v_storage || (!sl_stores_formal(v_self, v_target, sub(v_i, ((size_t)1)))))));
(void)v_can_own;
(t_259 = sl_child(v_self, v_n, v_i), t_268 = (v_result && (v_i==((size_t)1))), sl_validate_pattern(v_self, v_d, t_259, t_268, false, v_can_own));
}}
}
} else {
{
Bytes v_name = sl_text(v_self, v_n);
(void)v_name;
if ((sl_wasm_mode(v_self) && sl_host_type(sl_parse_type(v_name)))) {
{
sl_unavailable(v_self, v_n);
}
}
(t_351 = (((((t_302 = sl_formal(v_self, v_d, v_name), (t_302!=((size_t)0))) || (v_unit && equal(v_name, SL_BYTES("Unit")))) || sl_value_type(v_self, sl_parse_type(v_name))) || ((v_storage && (!sl_compiler_mode(v_self))) && sl_owner(v_self, sl_parse_type(v_name)))) || (v_callback && (t_345 = sl_callback_id(v_self, sl_parse_type(v_name)), (t_345!=((size_t)0))))), sl_need(v_self, t_351, v_n, SL_BYTES("unknown or unsupported generic type")));
}
}
}
}
static void sl_validate_template(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
bool t_62;
bool t_74;
Bytes t_105;
Bytes t_122;
bool t_147;
ty_Type t_132;
size_t t_142;
bool t_175;
bool t_221;
size_t t_216;
bool t_296;
size_t t_257;
size_t t_268;
size_t t_280;
Bytes t_290;
bool t_341;
size_t t_334;
size_t t_366;
size_t t_377;
bool t_410;
size_t t_387;
size_t t_395;
size_t t_472;
bool t_489;
bool t_519;
bool t_539;
size_t t_536;
bool t_633;
Bytes t_564;
size_t t_606;
size_t t_625;
size_t t_646;
size_t t_656;
ty_Type t_660;
size_t t_690;
size_t t_725;
size_t t_739;
bool t_809;
size_t t_804;
bool t_872;
size_t t_848;
ty_Type t_856;
size_t t_867;
bool t_894;
size_t t_889;
bool t_920;
Bytes t_916;
size_t t_913;
size_t t_930;
{
Bytes v_name = sl_spelling(v_self, v_d, ((size_t)0));
(void)v_name;
ty_NodeKind v_k = sl_node_kind(v_self, v_d);
(void)v_k;
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
(t_62 = ((((eq_NodeKind(v_k, sl_KTags())) || (eq_NodeKind(v_k, sl_KRecord()))) || (eq_NodeKind(v_k, sl_KFunction()))) || ((eq_NodeKind(v_k, sl_KCallback())) && (!sl_compiler_mode(v_self)))), sl_need(v_self, t_62, v_d, SL_BYTES("unsupported generic declaration")));
(t_74 = !equal(v_name, SL_BYTES("main")), sl_need(v_self, t_74, v_d, SL_BYTES("main takes no type parameters")));
if ((((!sl_nominal_name(v_self, sl_parse_type(v_name))) || sl_parallel_fold(v_name)) || ((!eq_NodeKind(v_k, sl_KFunction())) && (t_105 = sl_original(v_self, sl_child(v_self, v_d, ((size_t)0))), equal(t_105, SL_BYTES("Result")))))) {
{
(t_122 = sl_original(v_self, sl_child(v_self, v_d, ((size_t)0))), sl_taken(v_self, v_d, t_122, SL_BYTES("name")));
}
}
(t_147 = ((t_132 = sl_return_type(v_self, v_name), (eq_Type(t_132, sl_TUnknown()))) && (t_142 = sl_type_id(v_self, sl_parse_type(v_name)), (t_142==((size_t)0)))), sl_need(v_self, t_147, v_d, SL_BYTES("duplicate generic name")));
if (sl_compiler_mode(v_self)) {
{
(t_175 = ((!equal(v_name, SL_BYTES("compile")) && !equal(v_name, SL_BYTES("parse"))) && !equal(v_name, SL_BYTES("next_token"))), sl_need(v_self, t_175, v_d, SL_BYTES("generic entry point")));
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_generic_count(v_self);
for (; v_i < stop; ++v_i) {
size_t v_other = sl_generic_at(v_self, v_i);
(void)v_other;
if (v_other!=v_d) {
{
(t_221 = (!equal(v_name, sl_spelling(v_self, v_other, ((size_t)0))) && (t_216 = sl_generic_variant(v_self, v_other, v_name), (t_216==((size_t)0)))), sl_need(v_self, t_221, v_d, SL_BYTES("duplicate generic name")));
}
}
}}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_p = sl_child(v_self, v_params, v_i);
(void)v_p;
Bytes v_key = sl_spelling(v_self, v_p, ((size_t)0));
(void)v_key;
(t_296 = ((t_257 = sl_arity(v_self, v_p), (t_257==((size_t)1))) || ((((!sl_compiler_mode(v_self)) && (t_268 = sl_arity(v_self, v_p), (t_268==((size_t)2)))) && (t_280 = sl_child(v_self, v_p, ((size_t)1)), sl_is_kind(v_self, t_280, sl_KName()))) && (t_290 = sl_spelling(v_self, v_p, ((size_t)1)), equal(t_290, SL_BYTES("Copy"))))), sl_need(v_self, t_296, v_p, SL_BYTES("only the Copy constraint is supported")));
if (((!sl_nominal_name(v_self, sl_parse_type(v_key))) || equal(v_key, SL_BYTES("Result")))) {
{
sl_error_named(v_self, v_p, SL_BYTES(""), v_key, SL_BYTES(" is a built-in type. Choose another name for this type parameter, for example T"));
}
}
(t_341 = (t_334 = sl_formal(v_self, v_d, v_key), (t_334==SL_NEXT_PROVEN(v_i, ((size_t)1)))), sl_need(v_self, t_341, v_p, SL_BYTES("duplicate type parameter")));
}}
if (eq_NodeKind(v_k, sl_KFunction())) {
{
size_t v_groups = sl_child(v_self, v_d, ((size_t)2));
(void)v_groups;
bool v_effects = ((t_366 = sl_arity(v_self, v_d), (t_366>((size_t)5))) && (t_377 = sl_child(v_self, v_d, ((size_t)4)), sl_is_kind(v_self, t_377, sl_KEffects())));
(void)v_effects;
(t_410 = (((t_387 = sl_arity(v_self, v_d), (t_387==((size_t)5))) || (((t_395 = sl_arity(v_self, v_d), (t_395==((size_t)6))) && v_effects) && (!sl_compiler_mode(v_self)))) || sl_contracts_allowed(v_self)), sl_need(v_self, t_410, v_d, SL_BYTES("unsupported generic function declaration")));
if (v_effects) {
{
sl_register_effects(v_self, sl_child(v_self, v_d, ((size_t)4)));
if (sl_wasm_mode(v_self)) {
{
sl_check_wasm(v_self, sl_child(v_self, v_d, ((size_t)4)));
}
}
}
}
size_t v_base = sl_local_count(v_self);
(void)v_base;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_groups);
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_groups, v_i);
(void)v_g;
ty_NodeKind v_mode = sl_node_kind(v_self, v_g);
(void)v_mode;
size_t v_ref = sl_child(v_self, v_g, (t_472 = sl_arity(v_self, v_g), sub(t_472, ((size_t)1))));
(void)v_ref;
(t_489 = (eq_NodeKind(v_mode, sl_KValues())), sl_validate_pattern(v_self, v_d, v_ref, false, t_489, ((eq_NodeKind(v_mode, sl_KShared())) || (eq_NodeKind(v_mode, sl_KExclusive())))));
if ((sl_writable_group(v_self, v_g) && (!sl_compiler_mode(v_self)))) {
{
(t_519 = (!sl_resource(sl_type_at(v_self, v_ref))), sl_need(v_self, t_519, v_ref, SL_BYTES("unsupported writable parameter type")));
if (v_effects) {
{
(t_539 = (t_536 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)4))), sl_has_effect(t_536, ((size_t)32))), sl_need(v_self, t_539, v_g, SL_BYTES("missing effect state")));
}
}
}
} else {
(t_633 = (((eq_NodeKind(v_mode, sl_KValues())) || ((eq_NodeKind(v_mode, sl_KBorrowed())) && ((t_564 = sl_text(v_self, v_ref), equal(t_564, SL_BYTES("u8"))) || ((!sl_compiler_mode(v_self)) && (!sl_resource(sl_type_at(v_self, v_ref))))))) || (((eq_NodeKind(v_mode, sl_KShared())) && (!sl_compiler_mode(v_self))) && ((sl_owner_pattern(v_self, v_d, v_ref) || (t_606 = sl_formal(v_self, v_d, sl_text(v_self, v_ref)), (t_606!=((size_t)0)))) || (sl_is_kind(v_self, v_ref, sl_KTypeApply()) && (t_625 = sl_template_type(v_self, sl_spelling(v_self, v_ref, ((size_t)0))), (t_625!=((size_t)0))))))), sl_need(v_self, t_633, v_g, SL_BYTES("unsupported parameter type or mode")));
}
{
size_t v_j = ((size_t)0);
size_t stop = (t_646 = sl_arity(v_self, v_g), sub(t_646, ((size_t)1)));
for (; v_j < stop; ++v_j) {
(t_656 = sl_child(v_self, v_g, v_j), t_660 = sl_TNamed(SL_BYTES("_")), sl_bind(v_self, t_656, t_660, false, ((v_i==((size_t)0)) && (v_j==((size_t)0)))));
}}
}}
sl_rewind_locals(v_self, v_base);
(t_690 = sl_child(v_self, v_d, ((size_t)3)), sl_validate_pattern(v_self, v_d, t_690, true, false, true));
}
} else {
if (eq_NodeKind(v_k, sl_KCallback())) {
{
size_t v_args = sl_child(v_self, v_d, ((size_t)2));
(void)v_args;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_args);
for (; v_i < stop; ++v_i) {
(t_725 = sl_child(v_self, v_args, v_i), sl_validate_pattern(v_self, v_d, t_725, false, false, false));
}}
(t_739 = sl_child(v_self, v_d, ((size_t)3)), sl_validate_pattern(v_self, v_d, t_739, true, false, false));
sl_register_effects(v_self, sl_child(v_self, v_d, ((size_t)4)));
if (sl_wasm_mode(v_self)) {
{
sl_check_wasm(v_self, sl_child(v_self, v_d, ((size_t)4)));
}
}
}
} else {
{
{
size_t v_i = ((size_t)2);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_item = sl_child(v_self, v_d, v_i);
(void)v_item;
Bytes v_key = sl_spelling(v_self, v_item, ((size_t)0));
(void)v_key;
if (eq_NodeKind(v_k, sl_KTags())) {
{
(t_809 = (sl_is_kind(v_self, v_item, sl_KVariant()) && (t_804 = sl_arity(v_self, v_item), (t_804<=((size_t)2)))), sl_need(v_self, t_809, v_item, SL_BYTES("expected a variant with at most one payload")));
if ((((!sl_nominal_name(v_self, sl_parse_type(v_key))) || sl_parallel_fold(v_key)) || equal(v_key, SL_BYTES("main")))) {
{
sl_taken(v_self, v_item, v_key, SL_BYTES("name"));
}
}
(t_872 = (((t_848 = sl_callable_template(v_self, v_key), (t_848==v_d)) && (t_856 = sl_return_type(v_self, v_key), (eq_Type(t_856, sl_TUnknown())))) && (t_867 = sl_type_id(v_self, sl_parse_type(v_key)), (t_867==((size_t)0)))), sl_need(v_self, t_872, v_item, SL_BYTES("duplicate constructor")));
}
} else {
(t_894 = (sl_is_kind(v_self, v_item, sl_KFieldDecl()) && (t_889 = sl_arity(v_self, v_item), (t_889==((size_t)2)))), sl_need(v_self, t_894, v_item, SL_BYTES("expected a plain record field")));
}
{
size_t v_j = ((size_t)2);
size_t stop = v_i;
for (; v_j < stop; ++v_j) {
(t_920 = (t_916 = (t_913 = sl_child(v_self, v_d, v_j), sl_spelling(v_self, t_913, ((size_t)0))), !equal(t_916, v_key)), sl_need(v_self, t_920, v_item, SL_BYTES("duplicate generic member")));
}}
if (t_930 = sl_arity(v_self, v_item), (t_930==((size_t)2))) {
{
size_t v_ref = sl_child(v_self, v_item, ((size_t)1));
(void)v_ref;
sl_validate_pattern(v_self, v_d, v_ref, false, false, (((eq_NodeKind(v_k, sl_KRecord())) && (!sl_compiler_mode(v_self))) && sl_owner_pattern(v_self, v_d, v_ref)));
}
}
}}
}
}
}
}
}
static void sl_separate_templates(Compiler * v_self, size_t v_program) {
(void)v_self;
(void)v_program;
size_t t_25;
{
size_t v_count = sl_arity(v_self, v_program);
(void)v_count;
{
size_t v_step = ((size_t)0);
size_t stop = v_count;
for (; v_step < stop; ++v_step) {
size_t v_i = (t_25 = sub(v_count, ((size_t)1)), sub(t_25, v_step));
(void)v_i;
if (sl_generic(v_self, sl_child(v_self, v_program, v_i))) {
{
sl_detach_template(v_self, v_i);
}
}
}}
sl_index_declarations(v_self, v_program);
sl_validate_layouts(v_self);
if ((!sl_compiler_mode(v_self))) {
{
sl_mark_owning_records(v_self, v_program);
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_generic_count(v_self);
for (; v_i < stop; ++v_i) {
sl_validate_template(v_self, sl_generic_at(v_self, v_i));
}}
}
}
static bool sl_copy_bound(const Compiler * v_self, size_t v_d, size_t v_i) {
(void)v_self;
(void)v_d;
(void)v_i;
size_t t_21;
size_t t_17;
return (t_21 = sl_arity(v_self, (t_17 = sl_child(v_self, v_d, ((size_t)1)), sl_child(v_self, t_17, v_i))), (t_21==((size_t)2)));
}
static void sl_bind_type(Compiler * v_self, size_t v_site, size_t v_i, ty_Type v_t, size_t v_source) {
(void)v_self;
(void)v_site;
(void)v_i;
(void)v_t;
(void)v_source;
ty_Type t_56;
bool t_123;
ty_Span t_157;
Bytes t_165;
Bytes t_169;
{
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
{
sl_unavailable(v_self, v_source);
}
}
size_t v_d = sl_template_of(v_self, v_site);
(void)v_d;
if (((((!sl_compiler_mode(v_self)) && sl_copy_bound(v_self, v_d, v_i)) && (!sl_scalar(v_self, v_t))) && (t_56 = sl_type_argument(v_self, v_site, v_i), (eq_Type(t_56, sl_TUnknown()))))) {
{
sl_require_copy(v_self, v_d, v_i, v_t, v_source);
}
}
bool v_owned = (((!sl_compiler_mode(v_self)) && sl_owner(v_self, v_t)) && (sl_is_kind(v_self, v_d, sl_KFunction()) || sl_is_kind(v_self, v_d, sl_KRecord())));
(void)v_owned;
(t_123 = (v_owned || (sl_value_type(v_self, v_t) && ((!sl_compiler_mode(v_self)) || ((!eq_Type(v_t, sl_TToken())) && (!eq_Type(v_t, sl_TMark())))))), sl_need(v_self, t_123, v_source, SL_BYTES("expected a value or owned type")));
ty_Type v_prior = sl_type_argument(v_self, v_site, v_i);
(void)v_prior;
if (((!eq_Type(v_prior, sl_TUnknown())) && (!sl_same_type(v_prior, v_t)))) {
(t_157 = sl_source_span(v_self, sl_NodeId(v_source)), t_165 = sl_diagnostic_type(v_self, v_prior), t_169 = sl_diagnostic_type(v_self, v_t), sl_report(v_self, t_157, SL_BYTES("type_mismatch"), SL_BYTES("conflicting type arguments"), t_165, t_169, SL_BYTES(""), ((size_t)0)));
} else {
sl_set_type_arg(v_self, v_site, v_i, v_t);
}
}
}
static void sl_complete_instance(Compiler * v_self, size_t v_site) {
(void)v_self;
(void)v_site;
ty_Type t_31;
ty_Span t_42;
Bytes t_60;
size_t t_57;
size_t t_54;
Bytes t_68;
{
size_t v_d = sl_template_of(v_self, v_site);
(void)v_d;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, sl_child(v_self, v_d, ((size_t)1)));
for (; v_i < stop; ++v_i) {
if (t_31 = sl_type_argument(v_self, v_site, v_i), (eq_Type(t_31, sl_TUnknown()))) {
{
(t_42 = sl_source_span(v_self, sl_NodeId(v_site)), t_60 = (t_57 = (t_54 = sl_child(v_self, v_d, ((size_t)1)), sl_child(v_self, t_54, v_i)), sl_spelling(v_self, t_57, ((size_t)0))), t_68 = sl_spelling(v_self, v_d, ((size_t)0)), sl_report(v_self, t_42, SL_BYTES("generic_inference"), SL_BYTES("cannot infer type argument"), t_60, SL_BYTES(""), t_68, ((size_t)0)));
}
}
}}
size_t v_before = sl_arity(v_self, sl_root(v_self));
(void)v_before;
sl_instantiate(v_self, v_site);
if (v_before!=sl_arity(v_self, sl_root(v_self))) {
{
size_t v_copy = sl_instance(v_self, v_site);
(void)v_copy;
sl_prepare_header(v_self, v_copy);
if (sl_is_kind(v_self, v_copy, sl_KFunction())) {
sl_inspect(v_self, v_copy, true);
} else {
if (sl_is_kind(v_self, v_copy, sl_KRecord())) {
sl_record_header(v_self, v_copy);
} else {
if (sl_is_kind(v_self, v_copy, sl_KCallback())) {
sl_callback_header(v_self, v_copy);
} else {
sl_sum_header(v_self, v_copy);
}
}
}
}
}
}
}
static void sl_concrete_type(Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
bool t_43;
size_t t_39;
size_t t_32;
Bytes t_64;
bool t_72;
bool t_86;
size_t t_82;
size_t t_119;
bool t_147;
size_t t_176;
size_t t_202;
{
if (sl_is_kind(v_self, v_n, sl_KTypeApply())) {
{
size_t v_scope = sl_enclosing(v_self, v_n);
(void)v_scope;
if (v_scope!=((size_t)0)) {
{
(t_43 = (t_39 = (t_32 = sl_template_of(v_self, v_scope), sl_formal(v_self, t_32, sl_spelling(v_self, v_n, ((size_t)0)))), (t_39==((size_t)0))), sl_need(v_self, t_43, v_n, SL_BYTES("cannot apply a type parameter")));
}
}
if (sl_vector_application(v_self, v_n)) {
sl_resolve_vector(v_self, v_n);
} else {
if ((t_64 = sl_spelling(v_self, v_n, ((size_t)0)), equal(t_64, SL_BYTES("Result")))) {
{
(t_72 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_72, v_n, SL_BYTES("applied types are unavailable in compiler mode")));
(t_86 = (t_82 = sl_arity(v_self, v_n), (t_82==((size_t)3))), sl_need(v_self, t_86, v_n, SL_BYTES("expected Result[T,E]")));
{
size_t v_i = ((size_t)1);
size_t stop = ((size_t)3);
for (; v_i < stop; ++v_i) {
sl_concrete_type(v_self, sl_child(v_self, v_n, v_i));
}}
size_t v_before = sl_arity(v_self, sl_root(v_self));
(void)v_before;
sl_specialize(v_self, v_n);
if (t_119 = sl_arity(v_self, sl_root(v_self)), (t_119!=v_before)) {
{
sl_instance_header(v_self, v_n);
}
}
}
} else {
{
size_t v_d = sl_template_type(v_self, sl_spelling(v_self, v_n, ((size_t)0)));
(void)v_d;
(t_147 = (v_d!=((size_t)0)), sl_need(v_self, t_147, v_n, SL_BYTES("expected a generic type")));
sl_begin_types(v_self, v_n, v_d);
sl_explicit_types(v_self, v_n, v_n);
sl_complete_instance(v_self, v_n);
sl_rename_node(v_self, v_n, (t_176 = sl_instance(v_self, v_n), sl_spelling(v_self, t_176, ((size_t)0))));
}
}
}
}
} else {
{
size_t v_frame = sl_enclosing(v_self, v_n);
(void)v_frame;
if (v_frame!=((size_t)0)) {
{
size_t v_key = (t_202 = sl_template_of(v_self, v_frame), sl_formal(v_self, t_202, sl_text(v_self, v_n)));
(void)v_key;
if (v_key!=((size_t)0)) {
{
sl_rename_node(v_self, v_n, sl_type_key(sl_type_argument(v_self, v_frame, sub(v_key, ((size_t)1)))));
}
}
}
}
}
}
}
}
static void sl_explicit_types(Compiler * v_self, size_t v_site, size_t v_list_id) {
(void)v_self;
(void)v_site;
(void)v_list_id;
bool t_33;
size_t t_20;
size_t t_29;
size_t t_65;
ty_Type t_69;
{
size_t v_d = sl_template_of(v_self, v_site);
(void)v_d;
(t_33 = (t_20 = sl_arity(v_self, v_list_id), (t_20==(t_29 = sl_arity(v_self, sl_child(v_self, v_d, ((size_t)1))), add(t_29, ((size_t)1))))), sl_need(v_self, t_33, v_list_id, SL_BYTES("wrong number of type arguments")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_list_id);
for (; v_i < stop; ++v_i) {
size_t v_arg = sl_child(v_self, v_list_id, v_i);
(void)v_arg;
sl_concrete_type(v_self, v_arg);
(t_65 = sub(v_i, ((size_t)1)), t_69 = sl_type_at(v_self, v_arg), sl_bind_type(v_self, v_site, t_65, t_69, v_arg));
}}
}
}
static void sl_prepare_header(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_66;
size_t t_114;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_d);
(void)v_k;
if (((eq_NodeKind(v_k, sl_KFunction())) || (eq_NodeKind(v_k, sl_KCallback())))) {
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_params, v_i);
(void)v_g;
sl_concrete_type(v_self, ((eq_NodeKind(v_k, sl_KCallback())) ? v_g : sl_child(v_self, v_g, (t_66 = sl_arity(v_self, v_g), sub(t_66, ((size_t)1))))));
}}
sl_concrete_type(v_self, sl_child(v_self, v_d, ((size_t)2)));
}
} else {
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_item = sl_child(v_self, v_d, v_i);
(void)v_item;
if (((sl_is_kind(v_self, v_item, sl_KFieldDecl()) || sl_is_kind(v_self, v_item, sl_KVariant())) && (t_114 = sl_arity(v_self, v_item), (t_114==((size_t)2))))) {
{
sl_concrete_type(v_self, sl_child(v_self, v_item, ((size_t)1)));
}
}
}}
}
}
}
}
static bool sl_stores_formal(const Compiler * v_self, size_t v_d, size_t v_index) {
(void)v_self;
(void)v_d;
(void)v_index;
size_t t_39;
size_t t_35;
return ((v_d==((size_t)0)) || ((v_index<sl_arity(v_self, sl_child(v_self, v_d, ((size_t)1)))) && (t_39 = sl_number_of(v_self, (t_35 = sl_child(v_self, v_d, ((size_t)1)), sl_child(v_self, t_35, v_index))), (t_39!=((size_t)0)))));
}
static bool sl_layout_ready(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
size_t t_38;
bool v_ready = true;
(void)v_ready;
if (sl_is_kind(v_self, v_n, sl_KTypeApply())) {
{
size_t v_d = sl_template_type(v_self, sl_spelling(v_self, v_n, ((size_t)0)));
(void)v_d;
v_ready = ((v_d==((size_t)0)) || (t_38 = sl_number_of(v_self, v_d), (t_38!=((size_t)0))));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_n);
for (; v_i < stop; ++v_i) {
if ((v_ready && sl_stores_formal(v_self, v_d, sub(v_i, ((size_t)1))))) {
{
v_ready = sl_layout_ready(v_self, sl_child(v_self, v_n, v_i));
}
}
}}
}
}
return v_ready;
}
static void sl_mark_storage(Compiler * v_self, size_t v_d, size_t v_n) {
(void)v_self;
(void)v_d;
(void)v_n;
size_t t_85;
size_t t_79;
{
if (sl_is_kind(v_self, v_n, sl_KTypeApply())) {
{
size_t v_target = sl_template_type(v_self, sl_spelling(v_self, v_n, ((size_t)0)));
(void)v_target;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_n);
for (; v_i < stop; ++v_i) {
if (sl_stores_formal(v_self, v_target, sub(v_i, ((size_t)1)))) {
{
sl_mark_storage(v_self, v_d, sl_child(v_self, v_n, v_i));
}
}
}}
}
} else {
{
size_t v_key = sl_formal(v_self, v_d, sl_text(v_self, v_n));
(void)v_key;
if (v_key!=((size_t)0)) {
{
(t_85 = (t_79 = sl_child(v_self, v_d, ((size_t)1)), sl_child(v_self, t_79, sub(v_key, ((size_t)1)))), sl_note_number(v_self, t_85, ((size_t)1)));
}
}
}
}
}
}
static void sl_validate_layouts(Compiler * v_self) {
(void)v_self;
size_t t_40;
size_t t_79;
{
size_t v_left = sl_generic_count(v_self);
(void)v_left;
while (v_left>((size_t)0)) {
size_t before = v_left;
size_t v_before = v_left;
(void)v_before;
size_t v_pending = ((size_t)0);
(void)v_pending;
{
size_t v_i = ((size_t)0);
size_t stop = sl_generic_count(v_self);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_generic_at(v_self, v_i);
(void)v_d;
if (t_40 = sl_number_of(v_self, v_d), (t_40==((size_t)0))) {
{
bool v_ready = true;
(void)v_ready;
if ((sl_is_kind(v_self, v_d, sl_KTags()) || sl_is_kind(v_self, v_d, sl_KRecord()))) {
{
{
size_t v_j = ((size_t)2);
size_t stop = sl_arity(v_self, v_d);
for (; v_j < stop; ++v_j) {
size_t v_item = sl_child(v_self, v_d, v_j);
(void)v_item;
if (t_79 = sl_arity(v_self, v_item), (t_79==((size_t)2))) {
{
size_t v_ref = sl_child(v_self, v_item, ((size_t)1));
(void)v_ref;
if (sl_layout_ready(v_self, v_ref)) {
sl_mark_storage(v_self, v_d, v_ref);
} else {
{
v_ready = false;
}
}
}
}
}}
}
}
if (v_ready) {
{
sl_note_number(v_self, v_d, ((size_t)1));
v_left = sub(v_left, ((size_t)1));
}
} else {
{
v_pending = v_d;
}
}
}
}
}}
if (v_left==v_before) {
{
sl_error_at(v_self, v_pending, SL_BYTES("recursive generic layout"));
}
}
require(v_left < before, "loop measure did not decrease");
}
}
}
static bool sl_overflow_marker(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_25;
size_t t_34;
Bytes t_47;
size_t t_60;
Bytes t_77;
size_t t_73;
return (((((((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KTags())) && (t_25 = sl_arity(v_self, v_d), (t_25==((size_t)2)))) && (t_34 = sl_template_of(v_self, v_d), (t_34==((size_t)0)))) && (t_47 = sl_original(v_self, sl_child(v_self, v_d, ((size_t)0))), equal(t_47, SL_BYTES("Overflow")))) && (t_60 = sl_arity(v_self, sl_child(v_self, v_d, ((size_t)1))), (t_60==((size_t)1)))) && (t_77 = sl_original(v_self, (t_73 = sl_child(v_self, v_d, ((size_t)1)), sl_child(v_self, t_73, ((size_t)0)))), equal(t_77, SL_BYTES("Overflow"))));
}
static void sl_arithmetic_result(Compiler * v_self, size_t v_id, ty_Type v_t) {
(void)v_self;
(void)v_id;
(void)v_t;
size_t t_14;
size_t t_29;
ty_Span t_51;
Bytes t_73;
{
size_t v_d = ((t_14 = sl_module_count(v_self), (t_14==((size_t)0))) ? sl_type_id(v_self, sl_TNamed(SL_BYTES("Overflow"))) : (t_29 = sl_module_of(v_self, v_id), sl_lookup(v_self, t_29, SL_BYTES("Overflow"), true)));
(void)v_d;
if ((!sl_overflow_marker(v_self, v_d))) {
{
(t_51 = sl_source_span(v_self, sl_NodeId(sl_child(v_self, v_id, ((size_t)1)))), sl_report(v_self, t_51, SL_BYTES("overflow_type"), SL_BYTES("fallible arithmetic needs use std.arithmetic.{Overflow} or type Overflow = Overflow"), SL_BYTES("type Overflow = Overflow"), SL_BYTES(""), SL_BYTES(""), ((size_t)0)));
}
}
(t_73 = sl_type_key(v_t), sl_infer_result(v_self, v_id, t_73, sl_spelling(v_self, v_d, ((size_t)0))));
}
}
static void sl_infer_result(Compiler * v_self, size_t v_id, Bytes v_value, Bytes v_key) {
(void)v_self;
(void)v_id;
(void)v_value;
(void)v_key;
size_t t_23;
{
ty_ResultSlot v_slot = sl_result_slot(v_self, v_value, v_key);
(void)v_slot;
if (t_23 = v_slot.f_prior, (t_23!=((size_t)0))) {
sl_annotate(v_self, v_id, sl_type_at(v_self, v_slot.f_prior));
} else {
{
size_t v_start = (v_self->f_children).len;
(void)v_start;
size_t v_first = (v_self->f_nodes).len;
(void)v_first;
sl_header_node(v_self, sl_KName(), v_id, v_start, SL_BYTES("Result"));
sl_header_node(v_self, sl_KName(), v_id, v_start, v_value);
sl_header_node(v_self, sl_KName(), v_id, v_start, v_key);
{
size_t v_i = v_first;
size_t stop = add(v_first, ((size_t)3));
for (; v_i < stop; ++v_i) {
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (sl_NodeId(v_i)));
}}
size_t v_ref = (v_self->f_nodes).len;
(void)v_ref;
sl_header_node(v_self, sl_KTypeApply(), v_id, v_start, SL_BYTES(""));
sl_append_result(v_self, v_ref, v_slot.f_ordinal);
sl_instance_header(v_self, v_ref);
sl_annotate(v_self, v_id, sl_type_at(v_self, v_ref));
}
}
}
}
static void sl_emit_supervised_result(Compiler * v_self) {
(void)v_self;
bool t_21;
size_t t_17;
{
ty_ResultSlot v_slot = sl_result_slot(v_self, SL_BYTES("usize"), SL_BYTES("usize"));
(void)v_slot;
(t_21 = (t_17 = v_slot.f_prior, (t_17!=((size_t)0))), sl_ensure(t_21, SL_BYTES("missing supervised chunk result")));
sl_write(v_self, SL_BYTES("SLOP_TRY_CHUNKS("));
sl_write_type(v_self, sl_type_at(v_self, v_slot.f_prior));
sl_write(v_self, SL_BYTES(")\n"));
}
}
static void sl_emit_arithmetic_result(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
{
ty_Type v_t = sl_child_type(v_self, v_d, ((size_t)1));
(void)v_t;
if ((sl_integer_type(v_t) && sl_overflow_marker(v_self, sl_type_id(v_self, sl_child_type(v_self, v_d, ((size_t)2)))))) {
{
sl_write(v_self, SL_BYTES("SLOP_FALLIBLE_INTS("));
sl_write_type(v_self, sl_type_at(v_self, v_d));
sl_write(v_self, SL_BYTES(", "));
sl_write_type(v_self, v_t);
sl_write(v_self, SL_BYTES(", "));
sl_write(v_self, sl_type_key(v_t));
sl_write(v_self, SL_BYTES(")\n"));
}
}
}
}
static Bytes sl_disk_field(Bytes v_data, Words v_pos) {
(void)v_data;
(void)v_pos;
size_t t_58;
uint8_t t_75;
size_t t_99;
size_t t_109;
size_t t_120;
size_t v_start = sl_word_get(v_pos, ((size_t)0));
(void)v_start;
Bytes v_result = SL_BYTES("");
(void)v_result;
size_t v_next = add(v_data.len, ((size_t)1));
(void)v_next;
if (v_start<v_data.len) {
{
size_t v_end = sl_skip_range(v_data, v_start, ((size_t)48), ((size_t)57));
(void)v_end;
if (((((v_start<v_end) && (t_58 = sub(v_end, v_start), (t_58<=((size_t)9)))) && (v_end<v_data.len)) && (t_75 = at(v_data, v_end), (t_75==((size_t)58))))) {
{
size_t v_n = sl_parse_num(slice(v_data, v_start, v_end));
(void)v_n;
if (v_n<=(t_99 = sub(v_data.len, v_end), sub(t_99, ((size_t)1)))) {
{
v_next = (t_109 = add(v_end, ((size_t)1)), add(t_109, v_n));
v_result = (t_120 = add(v_end, ((size_t)1)), slice(v_data, t_120, v_next));
}
}
}
}
}
}
sl_word_set(v_pos, ((size_t)0), v_next);
return v_result;
}
static Bytes sl_disk_mode(const Compiler * v_self) {
(void)v_self;
return (sl_compiler_mode(v_self) ? SL_BYTES("compiler") : ((v_self->f_config).f_erase ? SL_BYTES("unverified") : SL_BYTES("program")));
}
static void sl_import_graph(Compiler * v_self, Buffer v_dst) {
(void)v_self;
(void)v_dst;
size_t t_97;
{
Buffer v_path = sl_buffer();
(void)v_path;
sl_focus_frame(v_dst, sl_disk_mode(v_self));
sl_focus_frame(v_dst, sl_number_text(sl_usize_max()));
sl_focus_frame(v_dst, v_self->f_root_dir);
sl_focus_frame(v_dst, v_self->f_std_dir);
sl_focus_frame(v_dst, sl_number_text(sl_module_count(v_self)));
{
size_t v_file = ((size_t)0);
size_t stop = sl_module_count(v_self);
for (; v_file < stop; ++v_file) {
ty_SourceFile v_m = SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file));
(void)v_m;
sl_focus_frame(v_dst, (v_m.f_standard ? SL_BYTES("std") : SL_BYTES("project")));
sl_focus_frame(v_dst, v_m.f_path);
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, (v_m.f_root).f_raw);
for (; v_i < stop; ++v_i) {
size_t v_d = (t_97 = (v_m.f_root).f_raw, sl_child(v_self, t_97, v_i));
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KUse())) {
{
sl_import_path(v_self, v_d, v_path);
sl_focus_frame(v_dst, sl_original(v_self, v_d));
sl_focus_frame(v_dst, (sl_standard_import(v_self, v_d) ? SL_BYTES("std") : SL_BYTES("project")));
sl_focus_frame(v_dst, sl_buf_bytes(v_path));
sl_focus_frame(v_dst, (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (sl_use_target(v_self, v_d)))).f_path);
}
}
}}
sl_focus_frame(v_dst, SL_BYTES(""));
}}
}
}
static bool sl_disk_files(const Compiler * v_self, Bytes v_data, Bytes v_sources, Words v_cursor) {
(void)v_self;
(void)v_data;
(void)v_sources;
(void)v_cursor;
Bytes t_25;
Bytes t_35;
Bytes t_48;
Bytes t_75;
size_t t_231;
Bytes t_238;
size_t t_269;
Bytes t_283;
Bytes t_367;
size_t t_392;
Words v_pos = sl_words(((size_t)1));
(void)v_pos;
bool v_same = (((t_25 = sl_disk_field(v_data, v_pos), equal(t_25, sl_disk_mode(v_self))) && (t_35 = sl_disk_field(v_data, v_pos), equal(t_35, sl_number_text(sl_usize_max())))) && (t_48 = sl_disk_field(v_data, v_pos), equal(t_48, v_self->f_root_dir)));
(void)v_same;
Bytes v_std = sl_disk_field(v_data, v_pos);
(void)v_std;
v_same = (v_same && (equal(v_std, SL_BYTES("")) ? (t_75 = v_self->f_std_dir, equal(t_75, SL_BYTES(""))) : equal(v_std, sl_standard_directory(v_self))));
size_t v_count = sl_disk_offset(sl_disk_field(v_data, v_pos));
(void)v_count;
v_same = ((v_same && (v_count>((size_t)0))) && (v_count<=v_data.len));
size_t v_file = ((size_t)0);
(void)v_file;
while ((v_same && (v_file<v_count))) {
size_t before = sub(v_count, v_file);
Bytes v_domain = sl_disk_field(v_data, v_pos);
(void)v_domain;
Bytes v_dir = (equal(v_domain, SL_BYTES("std")) ? v_std : v_self->f_root_dir);
(void)v_dir;
Bytes v_path = sl_disk_field(v_data, v_pos);
(void)v_path;
if (v_file==((size_t)0)) {
{
v_same = (equal(v_domain, SL_BYTES("project")) && equal(v_path, (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (((size_t)0)))).f_path));
}
} else {
if ((((equal(v_domain, SL_BYTES("std")) || equal(v_domain, SL_BYTES("project"))) && !equal(v_dir, SL_BYTES(""))) && sl_under_root(v_dir, v_path))) {
{
ty_SourceRead v_read = sl_checked_read(v_path, false);
(void)v_read;
v_same = ((t_231 = v_read.f_fault, (t_231==((size_t)0))) && (t_238 = v_read.f_data, equal(t_238, sl_disk_field(v_sources, v_cursor))));
}
} else {
{
v_same = false;
}
}
}
bool v_more = true;
(void)v_more;
while ((v_same && v_more)) {
size_t before = (t_269 = add(v_data.len, ((size_t)1)), sub(t_269, sl_word_get(v_pos, ((size_t)0))));
v_more = (t_283 = sl_disk_field(v_data, v_pos), !equal(t_283, SL_BYTES("")));
if (v_more) {
{
Bytes v_kind = sl_disk_field(v_data, v_pos);
(void)v_kind;
Bytes v_base = (equal(v_kind, SL_BYTES("std")) ? v_std : v_self->f_root_dir);
(void)v_base;
Bytes v_lookup = sl_disk_field(v_data, v_pos);
(void)v_lookup;
Bytes v_target = sl_disk_field(v_data, v_pos);
(void)v_target;
v_same = (((((equal(v_kind, SL_BYTES("std")) || equal(v_kind, SL_BYTES("project"))) && !equal(v_base, SL_BYTES(""))) && sl_under_root(v_base, v_lookup)) && sl_under_root(v_base, v_target)) && (t_367 = sl_real_path(v_lookup), equal(t_367, v_target)));
}
}
progress(t_269, before, sl_word_get(v_pos, ((size_t)0)));
}
v_file = add(v_file, ((size_t)1));
progress(v_count, before, v_file);
}
return (v_same && (t_392 = sl_word_get(v_pos, ((size_t)0)), (t_392==v_data.len)));
}
static void sl_disk_start(Compiler * v_self, bool v_early) {
(void)v_self;
(void)v_early;
size_t t_86;
Buffer t_271;
{
if ((!v_early)) {
{
Buffer v_graph = sl_buffer();
(void)v_graph;
sl_import_graph(v_self, v_graph);
{
Bytes value = sl_buf_take_bytes(v_graph);
v_self->f_disk_inputs = value;
}
}
}
Bytes v_data = v_self->f_disk_prior;
(void)v_data;
if (v_data.len>((size_t)0)) {
{
Words v_pos = sl_words(((size_t)1));
(void)v_pos;
Bytes v_inputs = sl_disk_field(v_data, v_pos);
(void)v_inputs;
Bytes v_source = sl_disk_field(v_data, v_pos);
(void)v_source;
bool v_identical = equal(v_source, sl_node_source(v_self, ((size_t)0)));
(void)v_identical;
bool v_framed = (!equal(v_inputs, SL_BYTES("")) && (t_86 = sl_word_get(v_pos, ((size_t)0)), (t_86<=v_data.len)));
(void)v_framed;
{
Bytes value = (v_framed ? SL_BYTES("inputs") : SL_BYTES("corrupt"));
v_self->f_disk_reason = value;
}
if ((v_framed && (v_early ? (v_identical && sl_disk_files(v_self, v_inputs, v_data, v_pos)) : equal(v_inputs, v_self->f_disk_inputs)))) {
{
{
Bytes value = SL_BYTES("corrupt");
v_self->f_disk_reason = value;
}
if ((!v_early)) {
{
{
size_t v_file = ((size_t)1);
size_t stop = sl_module_count(v_self);
for (; v_file < stop; ++v_file) {
Bytes v_previous = sl_disk_field(v_data, v_pos);
(void)v_previous;
if (!equal(v_previous, sl_node_source(v_self, v_file))) {
{
v_identical = false;
}
}
}}
}
}
size_t v_count = sl_disk_offset(sl_disk_field(v_data, v_pos));
(void)v_count;
Bytes v_generated = sl_disk_field(v_data, v_pos);
(void)v_generated;
Bytes v_header = sl_disk_field(v_data, v_pos);
(void)v_header;
size_t v_offset = sl_word_get(v_pos, ((size_t)0));
(void)v_offset;
if ((((((v_offset<v_data.len) && (v_count>((size_t)0))) && (v_count!=sl_usize_max())) && (v_generated.len>((size_t)0))) && !equal(v_header, SL_BYTES("")))) {
{
if ((v_identical && sl_disk_complete(v_data, v_pos, v_count, v_generated.len))) {
{
{
size_t value = v_count;
v_self->f_reused = value;
}
{
bool value = true;
v_self->f_disk_hit = value;
}
{
Bytes value = SL_BYTES("identical");
v_self->f_disk_reason = value;
}
(t_271 = v_self->f_output, sl_buf_append(t_271, v_generated));
}
} else {
if ((!v_identical)) {
{
{
Bytes value = SL_BYTES("interfaces");
v_self->f_disk_reason = value;
}
{
Bytes value = v_header;
v_self->f_disk_header = value;
}
{
Bytes value = v_generated;
v_self->f_disk_generated = value;
}
{
Bytes value = slice(v_data, v_offset, v_data.len);
v_self->f_disk_tail = value;
}
}
}
}
}
}
}
}
}
}
}
}
static bool sl_disk_complete(Bytes v_data, Words v_pos, size_t v_count, size_t v_bytes) {
(void)v_data;
(void)v_pos;
(void)v_count;
(void)v_bytes;
size_t t_27;
Bytes t_51;
size_t t_116;
size_t v_rows = ((size_t)0);
(void)v_rows;
bool v_valid = true;
(void)v_valid;
while (((v_valid && (t_27 = sl_word_get(v_pos, ((size_t)0)), (t_27<v_data.len))) && (v_rows<v_count))) {
size_t before = sub(v_count, v_rows);
if ((t_51 = sl_disk_field(v_data, v_pos), !equal(t_51, SL_BYTES("")))) {
{
size_t v_start = sl_disk_offset(sl_disk_field(v_data, v_pos));
(void)v_start;
size_t v_end = sl_disk_offset(sl_disk_field(v_data, v_pos));
(void)v_end;
Bytes v_eq = sl_disk_field(v_data, v_pos);
(void)v_eq;
v_valid = ((v_start<v_end) && (v_end<=v_bytes));
}
}
v_rows = add(v_rows, ((size_t)1));
progress(v_count, before, v_rows);
}
return (v_valid && (t_116 = sl_word_get(v_pos, ((size_t)0)), (t_116==v_data.len)));
}
static void sl_disk_number(Buffer v_dst, size_t v_value) {
(void)v_dst;
(void)v_value;
{
size_t v_n = v_value;
(void)v_n;
while (v_n>=((size_t)128)) {
size_t before = v_n;
sl_buf_push(v_dst, sl_narrow(add(((size_t)128), sl_rem(v_n, ((size_t)128)))));
v_n = sl_div(v_n, ((size_t)128));
require(v_n < before, "loop measure did not decrease");
}
sl_buf_push(v_dst, sl_narrow(v_n));
}
}
static void sl_disk_shape(const Compiler * v_self, Buffer v_dst, size_t v_d, size_t v_start, size_t v_end) {
(void)v_self;
(void)v_dst;
(void)v_d;
(void)v_start;
(void)v_end;
size_t t_77;
size_t t_91;
size_t t_141;
size_t t_135;
{
size_t v_first = sl_first_leaf(v_self, v_d);
(void)v_first;
size_t v_base = sl_source_start(v_self, v_d);
(void)v_base;
sl_disk_number(v_dst, sub(v_end, v_start));
{
size_t v_n = v_start;
size_t stop = v_end;
for (; v_n < stop; ++v_n) {
ty_SyntaxNode v_node = SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n));
(void)v_node;
Bytes v_label = sl_kind_name(v_node.f_kind);
(void)v_label;
sl_disk_number(v_dst, v_label.len);
sl_buf_append(v_dst, v_label);
sl_disk_number(v_dst, (t_77 = ((v_node.f_span).f_start).f_raw, sub(t_77, v_base)));
sl_disk_number(v_dst, (t_91 = ((v_node.f_span).f_end).f_raw, sub(t_91, v_base)));
sl_disk_number(v_dst, (v_node.f_qualified).len);
sl_buf_append(v_dst, v_node.f_qualified);
sl_disk_number(v_dst, v_node.f_count);
{
size_t v_j = ((size_t)0);
size_t stop = v_node.f_count;
for (; v_j < stop; ++v_j) {
sl_disk_number(v_dst, (t_141 = (SL_VEC_AT(ty_NodeId, v_self->f_children, ((t_135 = (v_node.f_first).f_raw, add(t_135, v_j))))).f_raw, sub(t_141, v_first)));
}}
}}
}
}
static void sl_disk_declaration(const Compiler * v_self, Buffer v_dst, size_t v_d, bool v_signature) {
(void)v_self;
(void)v_dst;
(void)v_d;
(void)v_signature;
size_t t_98;
size_t t_113;
{
size_t v_last = (v_signature ? sl_signature_end(v_self, v_d) : v_d);
(void)v_last;
Bytes v_src = sl_node_source(v_self, sl_module_of(v_self, v_d));
(void)v_src;
sl_disk_number(v_dst, sl_module_of(v_self, v_d));
sl_disk_number(v_dst, sl_arity(v_self, v_d));
sl_disk_number(v_dst, (sl_is_public(v_self, v_d) ? ((size_t)1) : ((size_t)0)));
sl_disk_number(v_dst, (sl_hidden_fields(v_self, v_d) ? ((size_t)2) : (sl_private_constructor(v_self, v_d) ? ((size_t)1) : ((size_t)0))));
sl_focus_frame(v_dst, sl_tag(v_self, v_d));
sl_focus_frame(v_dst, (t_98 = sl_source_start(v_self, v_d), slice(v_src, t_98, sl_source_end(v_self, v_last))));
(t_113 = sl_first_leaf(v_self, v_d), sl_disk_shape(v_self, v_dst, v_d, t_113, add(v_last, ((size_t)1))));
}
}
static Bytes sl_disk_body(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_34;
size_t t_50;
Buffer v_dst = sl_buffer();
(void)v_dst;
Bytes v_src = sl_node_source(v_self, sl_module_of(v_self, v_d));
(void)v_src;
size_t v_last = sl_signature_end(v_self, v_d);
(void)v_last;
sl_focus_frame(v_dst, (t_34 = sl_source_end(v_self, v_last), slice(v_src, t_34, sl_source_end(v_self, v_d))));
(t_50 = add(v_last, ((size_t)1)), sl_disk_shape(v_self, v_dst, v_d, t_50, v_d));
return sl_buf_take_bytes(v_dst);
}
static void sl_disk_keys(Compiler * v_self) {
(void)v_self;
{
Buffer v_dst = sl_buffer();
(void)v_dst;
size_t v_program = sl_root(v_self);
(void)v_program;
{
size_t value = sl_arity(v_self, v_program);
v_self->f_header_count = value;
}
sl_disk_number(v_dst, sl_generic_count(v_self));
{
size_t v_i = ((size_t)0);
size_t stop = sl_generic_count(v_self);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_generic_at(v_self, v_i);
(void)v_d;
sl_disk_declaration(v_self, v_dst, v_d, sl_template_signature(v_self, v_d));
}}
sl_disk_number(v_dst, v_self->f_header_count);
{
size_t v_i = ((size_t)0);
size_t stop = v_self->f_header_count;
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
bool v_function = sl_is_kind(v_self, v_d, sl_KFunction());
(void)v_function;
sl_disk_declaration(v_self, v_dst, v_d, v_function);
if (v_function) {
{
Bytes v_key = sl_disk_body(v_self, v_d);
(void)v_key;
SL_VEC_PUSH(Bytes, &v_self->f_disk_keys, (v_key));
}
}
}}
{
Bytes value = sl_buf_take_bytes(v_dst);
v_self->f_disk_header = value;
}
}
}
static size_t sl_disk_offset(Bytes v_s) {
(void)v_s;
size_t t_30;
return ((((v_s.len>((size_t)0)) && (v_s.len<=((size_t)9))) && (t_30 = sl_skip_range(v_s, ((size_t)0), ((size_t)48), ((size_t)57)), (t_30==v_s.len))) ? sl_parse_num(v_s) : sl_usize_max());
}
static void sl_disk_equalities(Compiler * v_self, size_t v_d, Bytes v_keys) {
(void)v_self;
(void)v_d;
(void)v_keys;
ty_Type t_47;
{
size_t v_start = ((size_t)0);
(void)v_start;
while (v_start<v_keys.len) {
size_t before = sub(v_keys.len, v_start);
size_t v_end = sl_find_byte(v_keys, v_start, ((size_t)32));
(void)v_end;
(t_47 = sl_parse_type(slice(v_keys, v_start, v_end)), sl_require_equality(v_self, t_47, v_d));
v_start = ((v_end<v_keys.len) ? add(v_end, ((size_t)1)) : v_end);
progress(v_keys.len, before, v_start);
}
}
}
static void sl_disk_reuse(Compiler * v_self) {
(void)v_self;
size_t t_188;
size_t t_220;
Bytes t_277;
size_t t_298;
{
Bytes v_previous = v_self->f_disk_header;
(void)v_previous;
sl_disk_keys(v_self);
Bytes v_data = v_self->f_disk_tail;
(void)v_data;
Words v_pos = sl_words(((size_t)1));
(void)v_pos;
if (((v_data.len>((size_t)0)) && equal(v_previous, v_self->f_disk_header))) {
{
size_t v_program = sl_root(v_self);
(void)v_program;
Bytes v_code = v_self->f_disk_generated;
(void)v_code;
size_t v_j = ((size_t)0);
(void)v_j;
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_nodes).len;
for (; v_i < stop; ++v_i) {
SL_VEC_PUSH(Bytes, &v_self->f_cache, (SL_BYTES("")));
}}
{
size_t v_i = ((size_t)0);
size_t stop = v_self->f_header_count;
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
Bytes v_key = sl_disk_field(v_data, v_pos);
(void)v_key;
Bytes v_eq = SL_BYTES("");
(void)v_eq;
if (!equal(v_key, SL_BYTES(""))) {
{
size_t v_start = sl_disk_offset(sl_disk_field(v_data, v_pos));
(void)v_start;
size_t v_end = sl_disk_offset(sl_disk_field(v_data, v_pos));
(void)v_end;
v_eq = sl_disk_field(v_data, v_pos);
if (((v_start>=v_end) || (v_end>v_code.len))) {
sl_word_set(v_pos, ((size_t)0), add(v_data.len, ((size_t)1)));
} else {
if (equal(v_key, SL_VEC_AT(Bytes, v_self->f_disk_keys, (v_j)))) {
{
SL_VEC_SET(Bytes, &v_self->f_cache, (v_d), (slice(v_code, v_start, v_end)));
{
size_t value = (t_188 = v_self->f_reused, add(t_188, ((size_t)1)));
v_self->f_reused = value;
}
}
}
}
}
}
SL_VEC_PUSH(Bytes, &v_self->f_disk_needs, (v_eq));
v_j = SL_NEXT_PROVEN(v_j, ((size_t)1));
}
}
}}
if (t_220 = sl_word_get(v_pos, ((size_t)0)), (t_220!=v_data.len)) {
{
slop_vec_reset(&v_self->f_cache);
{
size_t value = ((size_t)0);
v_self->f_reused = value;
}
{
Bytes value = SL_BYTES("corrupt");
v_self->f_disk_reason = value;
}
}
} else {
{
{
Bytes value = SL_BYTES("bodies");
v_self->f_disk_reason = value;
}
v_j = ((size_t)0);
{
size_t v_i = ((size_t)0);
size_t stop = v_self->f_header_count;
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
if ((t_277 = sl_cached(v_self, v_d), !equal(t_277, SL_BYTES("")))) {
{
sl_disk_equalities(v_self, v_d, SL_VEC_AT(Bytes, v_self->f_disk_needs, (v_j)));
if (sl_compiler_mode(v_self)) {
{
{
size_t v_n = (t_298 = sl_signature_end(v_self, v_d), add(t_298, ((size_t)1)));
size_t stop = v_d;
for (; v_n < stop; ++v_n) {
{
size_t pos = v_n;
bool value = true;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_sealed = value;
}
}}
}
}
}
}
v_j = add(v_j, ((size_t)1));
}
}
}}
}
}
}
}
}
}
static ty_0G0 sl_disk_requirements(const Compiler * v_self, size_t v_d, size_t v_i) {
(void)v_self;
(void)v_d;
(void)v_i;
Bytes t_15;
return ((t_15 = sl_cached(v_self, v_d), !equal(t_15, SL_BYTES(""))) ? ((ty_0G0){.tag=2,.data.p_Some=SL_VEC_AT(Bytes, v_self->f_disk_needs, (v_i))}) : (sl_needs_binding_pass(v_self, v_d) ? ((ty_0G0){.tag=1}) : sl_disk_comparisons(v_self, v_d)));
}
static ty_0G0 sl_disk_comparisons(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_22;
Bytes t_92;
bool v_ok = true;
(void)v_ok;
WordMap v_keys = sl_word_map();
(void)v_keys;
size_t v_n = (t_22 = sl_signature_end(v_self, v_d), add(t_22, ((size_t)1)));
(void)v_n;
while ((v_ok && (v_n<v_d))) {
size_t before = sub(v_d, v_n);
ty_NodeKind v_k = sl_node_kind(v_self, v_n);
(void)v_k;
if (eq_NodeKind(v_k, sl_KTypeApply())) {
{
v_ok = false;
}
} else {
if (eq_NodeKind(v_k, sl_KCompare())) {
{
ty_Type v_t = sl_inferred_type(v_self, sl_child(v_self, v_n, ((size_t)0)));
(void)v_t;
if ((!sl_scalar(v_self, v_t))) {
{
if (sl_same_form(v_t, sl_TNamed(SL_BYTES("")))) {
(t_92 = sl_type_key(v_t), sl_map_put(v_keys, t_92, ((size_t)1)));
} else {
{
v_ok = false;
}
}
}
}
}
}
}
v_n = add(v_n, ((size_t)1));
progress(v_d, before, v_n);
}
Buffer v_dst = sl_buffer();
(void)v_dst;
{
size_t v_j = ((size_t)0);
size_t stop = sl_map_len(v_keys);
for (; v_j < stop; ++v_j) {
if (v_j>((size_t)0)) {
{
sl_buf_push(v_dst, ((size_t)32));
}
}
sl_buf_append(v_dst, sl_map_key(v_keys, v_j));
}}
return (v_ok ? ((ty_0G0){.tag=2,.data.p_Some=sl_buf_take_bytes(v_dst)}) : ((ty_0G0){.tag=1}));
}
static void sl_disk_finish(Compiler * v_self) {
(void)v_self;
size_t t_87;
{
Buffer v_dst = sl_buffer();
(void)v_dst;
sl_focus_frame(v_dst, v_self->f_disk_inputs);
sl_focus_frame(v_dst, sl_node_source(v_self, ((size_t)0)));
{
size_t v_file = ((size_t)1);
size_t stop = sl_module_count(v_self);
for (; v_file < stop; ++v_file) {
sl_focus_frame(v_dst, sl_node_source(v_self, v_file));
}}
sl_focus_frame(v_dst, sl_number_text((v_self->f_definitions).len));
sl_focus_frame(v_dst, sl_buf_bytes(v_self->f_output));
sl_focus_frame(v_dst, v_self->f_disk_header);
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_disk_keys).len;
for (; v_i < stop; ++v_i) {
ty_Definition v_def = SL_VEC_AT(ty_Definition, v_self->f_definitions, (v_i));
(void)v_def;
{
ty_0G0 t_141 = (t_87 = (v_def.f_node).f_raw, sl_disk_requirements(v_self, t_87, v_i));
switch (t_141.tag) {
case 1: {
sl_focus_frame(v_dst, SL_BYTES(""));
break;
}
case 2: {
Bytes v_eq = t_141.data.p_Some;
(void)v_eq;
{
sl_focus_frame(v_dst, SL_VEC_AT(Bytes, v_self->f_disk_keys, (v_i)));
sl_focus_frame(v_dst, sl_number_text((v_def.f_start).f_raw));
sl_focus_frame(v_dst, sl_number_text((v_def.f_end).f_raw));
sl_focus_frame(v_dst, v_eq);
}
break;
}
default: abort();
}}
}}
{
Bytes value = sl_buf_take_bytes(v_dst);
v_self->f_disk_output = value;
}
}
}
static void sl_disk_status(const Compiler * v_self, Bytes v_reason, bool v_stored) {
(void)v_self;
(void)v_reason;
(void)v_stored;
size_t t_26;
size_t t_100;
{
Bytes v_state = ((!v_self->f_disk_enabled) ? SL_BYTES("bypass") : (v_self->f_disk_hit ? SL_BYTES("hit") : ((t_26 = v_self->f_reused, (t_26>((size_t)0))) ? SL_BYTES("partial") : SL_BYTES("miss"))));
(void)v_state;
Bytes v_why = (equal(v_reason, SL_BYTES("loaded")) ? v_self->f_disk_reason : v_reason);
(void)v_why;
Buffer v_dst = sl_buffer();
(void)v_dst;
sl_buf_append(v_dst, SL_BYTES("{\"cache\":"));
sl_json_string(v_dst, v_state);
sl_json_detail(v_dst, SL_BYTES("reason"), v_why);
sl_driver_number(v_dst, SL_BYTES(",\"reused\":"), v_self->f_reused);
sl_driver_number(v_dst, SL_BYTES(",\"checked\":"), (v_self->f_disk_hit ? ((size_t)0) : (t_100 = (v_self->f_definitions).len, sub(t_100, v_self->f_reused))));
sl_buf_append(v_dst, (v_stored ? SL_BYTES(",\"stored\":true}") : SL_BYTES(",\"stored\":false}")));
sl_err_line(sl_buf_take_bytes(v_dst));
}
}
static bool sl_has_environment(const Compiler * v_self, size_t v_cb) {
(void)v_self;
(void)v_cb;
WordMap t_22;
return ((v_self->f_has_captures && (v_cb!=((size_t)0))) && (t_22 = v_self->f_captured_callbacks, sl_map_has(t_22, sl_spelling(v_self, v_cb, ((size_t)0)))));
}
static WordMap sl_captured_locals(const Compiler * v_self, size_t v_first, size_t v_id) {
(void)v_self;
(void)v_first;
(void)v_id;
size_t t_88;
ty_Type t_112;
WordMap v_found = sl_word_map();
(void)v_found;
{
size_t v_n = v_first;
size_t stop = v_id;
for (; v_n < stop; ++v_n) {
ty_NodeKind v_k = sl_node_kind(v_self, v_n);
(void)v_k;
if (((((((((eq_NodeKind(v_k, sl_KVariable())) || (eq_NodeKind(v_k, sl_KField()))) || (eq_NodeKind(v_k, sl_KLength()))) || (eq_NodeKind(v_k, sl_KIndex()))) || (eq_NodeKind(v_k, sl_KSlice()))) || (eq_NodeKind(v_k, sl_KBorrowMut()))) || (eq_NodeKind(v_k, sl_KAssign()))) || ((eq_NodeKind(v_k, sl_KCall())) && (t_88 = sl_callback_id(v_self, sl_binding_type(v_self, sl_spelling(v_self, v_n, ((size_t)0)))), (t_88!=((size_t)0)))))) {
{
size_t v_leaf = sl_child(v_self, v_n, ((size_t)0));
(void)v_leaf;
Bytes v_name = sl_text(v_self, v_leaf);
(void)v_name;
if (((t_112 = sl_binding_type(v_self, v_name), (!eq_Type(t_112, sl_TUnknown()))) && (!sl_map_has(v_found, v_name)))) {
{
sl_map_put(v_found, v_name, v_leaf);
}
}
}
}
}}
return v_found;
}
static size_t sl_closure_start(const Compiler * v_self, size_t v_cb) {
(void)v_self;
(void)v_cb;
return sl_arity(v_self, sl_child(v_self, v_cb, ((size_t)1)));
}
static void sl_emit_adapter(Compiler * v_self, size_t v_d, size_t v_cb) {
(void)v_self;
(void)v_d;
(void)v_cb;
size_t t_48;
size_t t_237;
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
size_t v_args = sl_child(v_self, v_cb, ((size_t)1));
(void)v_args;
ty_Type v_result = sl_child_type(v_self, v_cb, ((size_t)2));
(void)v_result;
size_t v_first = sl_closure_start(v_self, v_cb);
(void)v_first;
bool v_extra = (sl_lambda_function(v_self, v_d) && (t_48 = sl_arity(v_self, v_params), (t_48>v_first)));
(void)v_extra;
if (v_extra) {
{
sl_write(v_self, SL_BYTES("typedef struct { "));
{
size_t v_i = v_first;
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_group = sl_child(v_self, v_params, v_i);
(void)v_group;
sl_write_type(v_self, sl_param_type(v_self, v_group));
sl_render(v_self, v_group, SL_BYTES(" f_$0; "));
}}
sl_render(v_self, v_d, SL_BYTES("} scope_$0;\n"));
}
}
sl_write(v_self, SL_BYTES("SL_LOCAL "));
sl_write_type(v_self, v_result);
sl_render(v_self, v_d, SL_BYTES(" adapt_$0(const void *raw"));
{
size_t v_i = ((size_t)0);
size_t stop = v_first;
for (; v_i < stop; ++v_i) {
sl_write(v_self, SL_BYTES(", "));
ty_Type v_t = sl_child_type(v_self, v_args, v_i);
(void)v_t;
sl_write_type(v_self, v_t);
sl_write(v_self, SL_BYTES(" a"));
sl_digits(v_self, v_i, ((size_t)10), ((size_t)1));
}}
sl_write(v_self, SL_BYTES(") {\n"));
if (v_extra) {
sl_render(v_self, v_d, SL_BYTES("const scope_$0 *scope = raw;\n"));
} else {
sl_write(v_self, SL_BYTES("(void)raw;\n"));
}
if (!eq_Type(v_result, sl_TUnit())) {
{
sl_write(v_self, SL_BYTES("return "));
}
}
sl_render(v_self, v_d, SL_BYTES("sl_$0("));
{
size_t v_i = ((size_t)0);
size_t stop = v_first;
for (; v_i < stop; ++v_i) {
if (v_i>((size_t)0)) {
{
sl_write(v_self, SL_BYTES(", "));
}
}
sl_write(v_self, SL_BYTES("a"));
sl_digits(v_self, v_i, ((size_t)10), ((size_t)1));
}}
if (v_extra) {
{
{
size_t v_i = v_first;
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
if (v_i>((size_t)0)) {
{
sl_write(v_self, SL_BYTES(", "));
}
}
(t_237 = sl_child(v_self, v_params, v_i), sl_render(v_self, t_237, SL_BYTES("scope->f_$0")));
}}
}
}
sl_write(v_self, SL_BYTES(");\n}\n"));
}
}
static void sl_emit_adapters(Compiler * v_self) {
(void)v_self;
size_t t_28;
if (v_self->f_has_captures) {
{
WordMap v_seen = sl_word_map();
(void)v_seen;
{
size_t v_id = ((size_t)0);
size_t stop = (v_self->f_effects).len;
for (; v_id < stop; ++v_id) {
if (t_28 = (SL_VEC_AT(ty_EffectInfo, v_self->f_effects, (v_id))).f_formal, (t_28!=((size_t)0))) {
{
size_t v_d = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0)));
(void)v_d;
size_t v_cb = sl_callback_id(v_self, sl_inferred_type(v_self, v_id));
(void)v_cb;
if (((v_d!=((size_t)0)) && sl_has_environment(v_self, v_cb))) {
{
Bytes v_name = sl_spelling(v_self, v_d, ((size_t)0));
(void)v_name;
if ((!sl_map_has(v_seen, v_name))) {
{
sl_map_put(v_seen, v_name, ((size_t)1));
size_t v_start = sl_code_offset(v_self);
(void)v_start;
sl_emit_adapter(v_self, v_d, v_cb);
sl_code_part(v_self, v_d, v_start);
}
}
}
}
}
}
}}
}
}
}
static void sl_emit_provider(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_71;
size_t t_108;
{
size_t v_cb = sl_callback_id(v_self, sl_inferred_type(v_self, v_id));
(void)v_cb;
size_t v_d = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0)));
(void)v_d;
if ((!sl_has_environment(v_self, v_cb))) {
sl_render(v_self, v_d, SL_BYTES("sl_$0"));
} else {
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
size_t v_first = sl_closure_start(v_self, v_cb);
(void)v_first;
sl_render(v_self, v_id, SL_BYTES("(($T){"));
sl_render(v_self, v_d, SL_BYTES("adapt_$0, "));
if ((sl_lambda_function(v_self, v_d) && (t_71 = sl_arity(v_self, v_params), (t_71>v_first)))) {
{
sl_render(v_self, v_d, SL_BYTES("&(scope_$0){"));
{
size_t v_i = v_first;
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
if (v_i>v_first) {
{
sl_write(v_self, SL_BYTES(", "));
}
}
(t_108 = sl_child(v_self, v_params, v_i), sl_render(v_self, t_108, SL_BYTES("v_$0")));
}}
sl_write(v_self, SL_BYTES("}"));
}
} else {
sl_write(v_self, SL_BYTES("NULL"));
}
sl_write(v_self, SL_BYTES("})"));
}
}
}
}
static bool sl_copyable_value(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
size_t t_52;
size_t t_62;
bool t_76;
bool v_valid = (sl_value_type(v_self, v_t) && (!sl_resource(v_t)));
(void)v_valid;
if ((v_valid && (!sl_scalar(v_self, v_t)))) {
{
WordMap v_seen = sl_word_map();
(void)v_seen;
Words v_pending = sl_words(((size_t)0));
(void)v_pending;
sl_word_push(v_pending, sl_type_id(v_self, v_t));
size_t v_fuel = (t_52 = (v_self->f_nodes).len, add(t_52, ((size_t)1)));
(void)v_fuel;
while ((v_valid && (t_62 = sl_word_len(v_pending), (t_62>((size_t)0))))) {
size_t before = v_fuel;
(t_76 = (v_fuel>((size_t)0)), sl_ensure(t_76, SL_BYTES("invalid copy layout")));
v_fuel = sub(v_fuel, ((size_t)1));
size_t v_d = sl_word_pop(v_pending);
(void)v_d;
Bytes v_key = sl_number_text(v_d);
(void)v_key;
if ((!sl_map_has(v_seen, v_key))) {
{
sl_map_put(v_seen, v_key, ((size_t)1));
{
size_t v_i = ((size_t)1);
size_t stop = (sl_is_kind(v_self, v_d, sl_KCallback()) ? ((size_t)1) : sl_layout_end(v_self, v_d));
for (; v_i < stop; ++v_i) {
ty_Type v_item = sl_member_type(v_self, v_d, v_i);
(void)v_item;
if (((!eq_Type(v_item, sl_TUnit())) && (!sl_scalar(v_self, v_item)))) {
{
if ((sl_resource(v_item) || (!sl_value_type(v_self, v_item)))) {
{
v_valid = false;
}
} else {
sl_word_push(v_pending, sl_type_id(v_self, v_item));
}
}
}
}}
}
}
require(v_fuel < before, "loop measure did not decrease");
}
}
}
return v_valid;
}
static void sl_check_copy(Compiler * v_self, ty_CopyCheck v_c) {
(void)v_self;
(void)v_c;
size_t t_25;
size_t t_22;
Bytes t_38;
ty_Span t_48;
Bytes t_59;
Bytes t_68;
size_t t_65;
{
if ((!sl_copyable_value(v_self, v_c.f_actual))) {
{
size_t v_p = (t_25 = (t_22 = (v_c.f_decl).f_raw, sl_child(v_self, t_22, ((size_t)1))), sl_child(v_self, t_25, v_c.f_index));
(void)v_p;
Bytes v_expected = (t_38 = sl_spelling(v_self, v_p, ((size_t)0)), sl_join_bytes(t_38, SL_BYTES(":Copy")));
(void)v_expected;
(t_48 = sl_source_span(v_self, v_c.f_source), t_59 = sl_diagnostic_type(v_self, v_c.f_actual), t_68 = (t_65 = (v_c.f_decl).f_raw, sl_spelling(v_self, t_65, ((size_t)0))), sl_report(v_self, t_48, SL_BYTES("copy_bound"), SL_BYTES("type argument must satisfy Copy"), v_expected, t_59, t_68, ((size_t)0)));
}
}
}
}
static void sl_require_copy(Compiler * v_self, size_t v_d, size_t v_i, ty_Type v_t, size_t v_source) {
(void)v_self;
(void)v_d;
(void)v_i;
(void)v_t;
(void)v_source;
ty_NodeId t_21;
ty_NodeId t_25;
{
ty_CopyCheck v_obligation = (t_21 = sl_NodeId(v_source), t_25 = sl_NodeId(v_d), sl_CopyCheck(t_21, t_25, v_i, v_t));
(void)v_obligation;
if (((v_self->f_copy_ready || sl_resource(v_t)) || (!sl_value_type(v_self, v_t)))) {
sl_check_copy(v_self, v_obligation);
} else {
SL_VEC_PUSH(ty_CopyCheck, &v_self->f_pending_copy, (v_obligation));
}
}
}
static void sl_check_pending_copy(Compiler * v_self) {
(void)v_self;
{
{
bool value = true;
v_self->f_copy_ready = value;
}
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_pending_copy).len;
for (; v_i < stop; ++v_i) {
ty_CopyCheck v_check = SL_VEC_AT(ty_CopyCheck, v_self->f_pending_copy, (v_i));
(void)v_check;
sl_check_copy(v_self, v_check);
}}
slop_vec_reset(&v_self->f_pending_copy);
}
}
static bool sl_core_mode(const Compiler * v_self) {
(void)v_self;
return (v_self->f_config).f_core;
}
static void sl_core_services(Compiler * v_self) {
(void)v_self;
size_t t_83;
size_t t_96;
{
size_t v_pure = ((size_t)0);
(void)v_pure;
size_t v_alloc = ((size_t)4);
(void)v_alloc;
size_t v_state = ((size_t)32);
(void)v_state;
sl_service(v_self, v_pure, SL_BYTES("Unit"), SL_BYTES("Bool,Bytes"), SL_BYTES("core_require"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("Bytes,usize"), SL_BYTES("find_non_ascii"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES(""), SL_BYTES("usize_max"));
sl_service(v_self, v_pure, SL_BYTES("usize"), SL_BYTES("u8"), SL_BYTES("widen"));
sl_service(v_self, v_pure, SL_BYTES("u8"), SL_BYTES("usize"), SL_BYTES("narrow"));
sl_service(v_self, v_alloc, SL_BYTES("ByteVec"), SL_BYTES(""), SL_BYTES("byte_vec"));
(t_83 = add(v_alloc, v_state), sl_service(v_self, t_83, SL_BYTES("Unit"), SL_BYTES("mut ByteVec,u8"), SL_BYTES("vec_push")));
(t_96 = add(v_alloc, v_state), sl_service(v_self, t_96, SL_BYTES("Unit"), SL_BYTES("mut ByteVec,Bytes"), SL_BYTES("vec_extend")));
sl_service(v_self, v_alloc, SL_BYTES("Bytes"), SL_BYTES("ByteVec"), SL_BYTES("vec_bytes"));
}
}
static void sl_library_symbols(Compiler * v_self, bool v_define) {
(void)v_self;
(void)v_define;
bool t_45;
Bytes t_40;
{
size_t v_file = sl_root(v_self);
(void)v_file;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_file, v_i);
(void)v_d;
(t_45 = (sl_is_kind(v_self, v_d, sl_KFunction()) && (t_40 = sl_spelling(v_self, v_d, ((size_t)0)), !equal(t_40, SL_BYTES("main")))), sl_need(v_self, t_45, v_d, SL_BYTES("expected a library function")));
if ((!sl_is_public(v_self, v_d))) {
{
sl_render(v_self, v_d, (v_define ? SL_BYTES("#define sl_$0 slop_private_$0\n") : SL_BYTES("#undef sl_$0\n")));
}
}
}}
}
}
static void sl_emit_core(Compiler * v_self) {
(void)v_self;
{
sl_write(v_self, SL_BYTES("// Generated by slopc --core < std/core.slop. Edit the Slop source.\n"));
sl_write(v_self, SL_BYTES("#ifndef SLOP_CORE_H\n#define SLOP_CORE_H\n"));
sl_write(v_self, SL_BYTES("#define SL_BYTES(s) ((Bytes){(const uint8_t *)(s), sizeof(s)-1})\n"));
sl_write(v_self, SL_BYTES("#define sl_core_require slop_require_bytes\n#define sl_byte_vec slop_internal_vec\n"));
sl_library_symbols(v_self, true);
sl_functions(v_self, true);
sl_functions(v_self, false);
sl_library_symbols(v_self, false);
sl_write(v_self, SL_BYTES("#undef sl_byte_vec\n#undef sl_core_require\n#undef SL_BYTES\n#endif\n"));
}
}
static Bytes sl_display_symbol(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
size_t t_50;
size_t t_56;
ty_FileId t_132;
size_t t_138;
size_t v_file = ((size_t)0);
(void)v_file;
size_t v_i = ((size_t)0);
(void)v_i;
while ((((v_file<sl_module_count(v_self)) && (v_i<v_name.len)) && sl_digit(at(v_name, v_i)))) {
size_t before = sub(v_name.len, v_i);
v_file = (t_50 = sl_mul(v_file, ((size_t)10)), add(t_50, (t_56 = sl_widen(at(v_name, v_i)), sub(t_56, ((size_t)48)))));
v_i = add(v_i, ((size_t)1));
progress(v_name.len, before, v_i);
}
Bytes v_symbol = v_name;
(void)v_symbol;
if (sl_starts_with(v_name, ((size_t)0), SL_BYTES("0N_"))) {
{
v_symbol = slice(v_name, ((size_t)3), v_name.len);
}
} else {
if (sl_starts_with(v_name, ((size_t)0), SL_BYTES("0L"))) {
{
v_symbol = SL_BYTES("lambda");
}
} else {
if ((((v_file<sl_module_count(v_self)) && (v_i>((size_t)0))) && sl_starts_with(v_name, v_i, SL_BYTES("_")))) {
{
v_symbol = (t_132 = sl_FileId(v_file), sl_file_symbol(v_self, t_132, (t_138 = add(v_i, ((size_t)1)), slice(v_name, t_138, v_name.len))));
}
}
}
}
return v_symbol;
}
static Bytes sl_module_label(const Compiler * v_self, ty_FileId v_file) {
(void)v_self;
(void)v_file;
ty_SourceFile v_m = SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file.f_raw));
(void)v_m;
Bytes v_dir = (v_m.f_standard ? v_self->f_std_dir : v_self->f_root_dir);
(void)v_dir;
size_t v_start = ((v_dir.len==((size_t)1)) ? ((size_t)1) : add(v_dir.len, ((size_t)1)));
(void)v_start;
Bytes v_path = v_m.f_path;
(void)v_path;
Bytes v_label = slice(v_path, v_start, v_path.len);
(void)v_label;
return (v_m.f_standard ? sl_join_bytes(SL_BYTES("std/"), v_label) : (sl_starts_with(v_label, ((size_t)0), SL_BYTES("std/")) ? sl_join_bytes(SL_BYTES("./"), v_label) : v_label));
}
static Bytes sl_file_symbol(const Compiler * v_self, ty_FileId v_file, Bytes v_name) {
(void)v_self;
(void)v_file;
(void)v_name;
Bytes t_16;
return (t_16 = sl_module_label(v_self, v_file), sl_join_bytes(t_16, sl_join_bytes(SL_BYTES("."), v_name)));
}
static size_t sl_label_declaration(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
Bytes t_68;
ty_Type t_86;
size_t t_116;
Bytes t_135;
size_t v_found = ((size_t)0);
(void)v_found;
if (sl_result_key(sl_parse_type(v_name))) {
{
size_t v_program = sl_root(v_self);
(void)v_program;
size_t v_i = sl_arity(v_self, v_program);
(void)v_i;
while (((v_i>((size_t)0)) && (v_found==((size_t)0)))) {
size_t before = v_i;
v_i = sub(v_i, ((size_t)1));
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if ((sl_is_kind(v_self, v_d, sl_KTypeApply()) && (t_68 = sl_text(v_self, v_d), equal(t_68, v_name)))) {
{
v_found = v_d;
}
}
require(v_i < before, "loop measure did not decrease");
}
}
} else {
if ((t_86 = sl_parse_type(v_name), sl_same_form(t_86, sl_TInstance(SL_BYTES(""))))) {
{
size_t v_i = ((size_t)0);
(void)v_i;
while (((v_i<(v_self->f_instances).len) && (v_found==((size_t)0)))) {
size_t before = (t_116 = (v_self->f_instances).len, sub(t_116, v_i));
size_t v_d = (SL_VEC_AT(ty_NodeId, v_self->f_instances, (v_i))).f_raw;
(void)v_d;
if ((t_135 = sl_spelling(v_self, v_d, ((size_t)0)), equal(t_135, v_name))) {
{
v_found = v_d;
}
}
v_i = add(v_i, ((size_t)1));
require((t_116 = (v_self->f_instances).len, sub(t_116, v_i)) < before, "loop measure did not decrease");
}
}
}
}
return v_found;
}
static bool sl_label_part(Buffer v_dst, Bytes v_part) {
(void)v_dst;
(void)v_part;
bool v_fits = (v_part.len<=sub(((size_t)2048), sl_buf_size(v_dst)));
(void)v_fits;
if (v_fits) {
{
sl_buf_append(v_dst, v_part);
}
}
return v_fits;
}
static bool sl_describe_key(const Compiler * v_self, Buffer v_dst, Bytes v_name, size_t v_depth) {
(void)v_self;
(void)v_dst;
(void)v_name;
(void)v_depth;
Bytes t_50;
size_t t_115;
Bytes t_209;
bool v_complete = (v_depth<=((size_t)128));
(void)v_complete;
if (v_complete) {
{
ty_Type v_resolved = sl_parse_type(v_name);
(void)v_resolved;
if (sl_vector(v_resolved)) {
{
v_complete = ((sl_label_part(v_dst, SL_BYTES("Vec[")) && (t_50 = sl_type_key(sl_element(v_resolved)), sl_describe_key(v_self, v_dst, t_50, add(v_depth, ((size_t)1))))) && sl_label_part(v_dst, SL_BYTES("]")));
}
} else {
{
size_t v_decl = ((v_name.len>((size_t)2)) ? sl_label_declaration(v_self, v_name) : ((size_t)0));
(void)v_decl;
if (v_decl==((size_t)0)) {
{
v_complete = sl_label_part(v_dst, sl_display_symbol(v_self, v_name));
}
} else {
{
bool v_result = sl_result_key(v_resolved);
(void)v_result;
Bytes v_base = (v_result ? SL_BYTES("Result") : (t_115 = sl_template_of(v_self, v_decl), sl_spelling(v_self, t_115, ((size_t)0))));
(void)v_base;
v_complete = (sl_label_part(v_dst, sl_display_symbol(v_self, v_base)) && sl_label_part(v_dst, SL_BYTES("[")));
size_t v_count = (v_result ? ((size_t)2) : sl_parameter_count(v_self, sl_template_of(v_self, v_decl)));
(void)v_count;
size_t v_i = ((size_t)0);
(void)v_i;
while ((v_complete && (v_i<v_count))) {
size_t before = sub(v_count, v_i);
ty_Type v_t = (v_result ? sl_child_type(v_self, v_decl, add(v_i, ((size_t)1))) : sl_type_argument(v_self, v_decl, v_i));
(void)v_t;
v_complete = (((v_i==((size_t)0)) || sl_label_part(v_dst, SL_BYTES(","))) && (t_209 = sl_type_key(v_t), sl_describe_key(v_self, v_dst, t_209, add(v_depth, ((size_t)1)))));
v_i = add(v_i, ((size_t)1));
progress(v_count, before, v_i);
}
v_complete = (v_complete && sl_label_part(v_dst, SL_BYTES("]")));
}
}
}
}
}
}
return v_complete;
}
static Bytes sl_display_name(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
uint8_t t_23;
Bytes v_label = v_name;
(void)v_label;
if ((((v_name.len>((size_t)2)) && (t_23 = at(v_name, ((size_t)0)), (t_23==((size_t)48)))) && sl_contains(SL_BYTES("GRV"), at(v_name, ((size_t)1))))) {
{
Buffer v_dst = sl_buffer();
(void)v_dst;
if ((!sl_describe_key(v_self, v_dst, v_name, ((size_t)0)))) {
{
sl_buf_append(v_dst, SL_BYTES("...#"));
sl_buf_append(v_dst, v_name);
}
}
v_label = sl_buf_take_bytes(v_dst);
}
} else {
{
v_label = sl_display_symbol(v_self, v_name);
}
}
return v_label;
}
static Bytes sl_diagnostic_type(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
Bytes t_38;
return (sl_vector_view(v_t) ? sl_join_bytes(SL_BYTES("view "), sl_display_name(v_self, sl_type_key(v_t))) : (sl_slice_loan(v_t) ? sl_join_bytes(SL_BYTES("mut ["), (t_38 = sl_display_name(v_self, sl_type_key(sl_element(v_t))), sl_join_bytes(t_38, SL_BYTES("]")))) : sl_type_key(v_t)));
}
static void sl_json_string(Buffer v_dst, Bytes v_s) {
(void)v_dst;
(void)v_s;
size_t t_69;
size_t t_83;
{
Bytes v_hex = SL_BYTES("0123456789abcdef");
(void)v_hex;
sl_buf_append(v_dst, SL_BYTES("\""));
Bytes v_rest = v_s;
(void)v_rest;
while (v_rest.len>((size_t)0)) {
size_t before = v_rest.len;
size_t v_valid = sl_utf8_error(v_rest);
(void)v_valid;
{
size_t v_i = ((size_t)0);
size_t stop = v_valid;
for (; v_i < stop; ++v_i) {
uint8_t v_ch = at(v_rest, v_i);
(void)v_ch;
if (v_ch<((size_t)32)) {
{
sl_buf_append(v_dst, SL_BYTES("\\u00"));
sl_buf_push(v_dst, at(v_hex, (t_69 = sl_widen(v_ch), sl_div(t_69, ((size_t)16)))));
sl_buf_push(v_dst, at(v_hex, (t_83 = sl_widen(v_ch), sl_rem(t_83, ((size_t)16)))));
}
} else {
{
if (sl_contains(SL_BYTES("\"\\"), v_ch)) {
{
sl_buf_append(v_dst, SL_BYTES("\\"));
}
}
sl_buf_push(v_dst, v_ch);
}
}
}}
if (v_valid==v_rest.len) {
{
v_rest = SL_BYTES("");
}
} else {
{
sl_buf_append(v_dst, SL_BYTES("\\ufffd"));
size_t v_next = sl_utf8_bad_end(v_rest);
(void)v_next;
v_rest = slice(v_rest, v_next, v_rest.len);
}
}
require(v_rest.len < before, "loop measure did not decrease");
}
sl_buf_append(v_dst, SL_BYTES("\""));
}
}
static void sl_json_detail(Buffer v_dst, Bytes v_key, Bytes v_value) {
(void)v_dst;
(void)v_key;
(void)v_value;
if (!equal(v_value, SL_BYTES(""))) {
{
sl_buf_append(v_dst, SL_BYTES(",\""));
sl_buf_append(v_dst, v_key);
sl_buf_append(v_dst, SL_BYTES("\":"));
sl_json_string(v_dst, v_value);
}
}
}
static void sl_select_source(Compiler * v_self, size_t v_file) {
(void)v_self;
(void)v_file;
size_t t_10;
if (t_10 = sl_module_count(v_self), (t_10>((size_t)0))) {
{
{
Bytes value = (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_path;
v_self->f_diag_path = value;
}
{
Bytes value = (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_source;
v_self->f_diag_source = value;
}
}
}
}
static ty_SourcePosition sl_line_column(Bytes v_src, ty_ByteOffset v_base, ty_ByteOffset v_start) {
(void)v_src;
(void)v_base;
(void)v_start;
uint8_t t_64;
size_t v_line = ((size_t)1);
(void)v_line;
size_t v_column = ((size_t)1);
(void)v_column;
{
size_t v_i = v_base.f_raw;
size_t stop = v_start.f_raw;
for (; v_i < stop; ++v_i) {
uint8_t v_ch = at(v_src, v_i);
(void)v_ch;
if (((v_ch==((size_t)13)) || (v_ch==((size_t)10)))) {
{
if ((((v_ch==((size_t)13)) || (v_i==v_base.f_raw)) || (t_64 = at(v_src, sub(v_i, ((size_t)1))), (t_64!=((size_t)13))))) {
{
v_line = add(v_line, ((size_t)1));
}
}
v_column = ((size_t)1);
}
} else {
{
v_column = add(v_column, ((size_t)1));
}
}
}}
return sl_SourcePosition(v_line, v_column);
}
static Buffer sl_begin_diagnostic(const Compiler * v_self, Bytes v_category, size_t v_start, size_t v_end, Bytes v_code, Bytes v_message) {
(void)v_self;
(void)v_category;
(void)v_start;
(void)v_end;
(void)v_code;
(void)v_message;
Bytes t_28;
ty_FileId t_39;
ty_ByteOffset t_43;
size_t t_57;
Bytes t_86;
ty_ByteOffset t_90;
bool t_128;
Bytes t_144;
ty_ByteOffset t_147;
Buffer v_dst = sl_buffer();
(void)v_dst;
bool v_focus = (t_28 = ((v_self->f_config).f_query).f_name, !equal(t_28, SL_BYTES("")));
(void)v_focus;
ty_Span v_source = (t_39 = sl_FileId(((size_t)0)), t_43 = sl_ByteOffset(v_start), sl_Span(t_39, t_43, sl_ByteOffset(v_end)));
(void)v_source;
ty_SourcePart v_part = (((v_focus && (t_57 = (v_self->f_parts).len, (t_57!=((size_t)0)))) && !equal(v_category, SL_BYTES("focus"))) ? sl_focus_location(v_self, v_source) : (t_86 = (equal(v_category, SL_BYTES("focus")) ? SL_BYTES("") : v_self->f_diag_path), t_90 = sl_ByteOffset(((size_t)0)), sl_SourcePart(t_86, t_90, sl_ByteOffset((v_self->f_diag_source).len))));
(void)v_part;
Bytes v_path = v_part.f_path;
(void)v_path;
if (!equal(v_path, SL_BYTES(""))) {
{
(t_128 = ((v_start<=v_end) && (v_end<=(v_self->f_diag_source).len)), sl_ensure(t_128, SL_BYTES("invalid source range")));
}
}
ty_SourcePosition v_pos = (!equal(v_path, SL_BYTES("")) ? (t_144 = v_self->f_diag_source, t_147 = v_part.f_start, sl_line_column(t_144, t_147, v_source.f_start)) : sl_SourcePosition(((size_t)1), ((size_t)1)));
(void)v_pos;
if ((v_self->f_config).f_json) {
{
sl_buf_append(v_dst, SL_BYTES("{\"category\":"));
sl_json_string(v_dst, v_category);
sl_json_detail(v_dst, SL_BYTES("code"), (equal(v_code, SL_BYTES("")) ? v_category : v_code));
if (!equal(v_path, SL_BYTES(""))) {
{
sl_json_detail(v_dst, SL_BYTES("file"), v_path);
sl_driver_number(v_dst, SL_BYTES(",\"line\":"), v_pos.f_line);
sl_driver_number(v_dst, SL_BYTES(",\"column\":"), v_pos.f_column);
}
}
sl_driver_number(v_dst, SL_BYTES(",\"start\":"), v_start);
sl_driver_number(v_dst, SL_BYTES(",\"end\":"), v_end);
sl_buf_append(v_dst, SL_BYTES(",\"message\":"));
sl_json_string(v_dst, v_message);
if (v_focus) {
{
sl_focus_diagnostic(v_self, v_dst, v_category, v_part, v_start, v_end);
}
}
}
} else {
{
if (!equal(v_path, SL_BYTES(""))) {
{
sl_buf_append(v_dst, v_path);
sl_driver_number(v_dst, SL_BYTES(":"), v_pos.f_line);
sl_driver_number(v_dst, SL_BYTES(":"), v_pos.f_column);
sl_buf_append(v_dst, SL_BYTES(": "));
}
}
sl_buf_append(v_dst, v_category);
sl_driver_number(v_dst, SL_BYTES(" "), sub(v_start, (v_part.f_start).f_raw));
sl_driver_number(v_dst, SL_BYTES(" "), sub(v_end, (v_part.f_start).f_raw));
sl_buf_append(v_dst, SL_BYTES(" "));
sl_buf_append(v_dst, v_message);
}
}
return v_dst;
}
static void sl_finish_diagnostic(const Compiler * v_self, Buffer v_dst) {
(void)v_self;
(void)v_dst;
{
if ((v_self->f_config).f_json) {
{
sl_buf_append(v_dst, SL_BYTES("}"));
}
}
sl_buf_append(v_dst, SL_BYTES("\n"));
if ((v_self->f_config).f_session) {
sl_buf_write(v_dst);
} else {
sl_err_bytes(sl_buf_take_bytes(v_dst));
}
sl_reject();
}
}
static bool sl_ends_with(Bytes v_s, Bytes v_tail) {
(void)v_s;
(void)v_tail;
Bytes t_26;
size_t t_22;
return ((v_s.len>=v_tail.len) && (t_26 = (t_22 = sub(v_s.len, v_tail.len), slice(v_s, t_22, v_s.len)), equal(t_26, v_tail)));
}
static Bytes sl_sentence(Bytes v_a, Bytes v_b, Bytes v_c) {
(void)v_a;
(void)v_b;
(void)v_c;
return sl_join_bytes(v_a, sl_join_bytes(v_b, v_c));
}
static Bytes sl_found_text(const Compiler * v_self, size_t v_start, size_t v_end, Bytes v_expected) {
(void)v_self;
(void)v_start;
(void)v_end;
(void)v_expected;
Bytes t_44;
Bytes t_79;
Bytes t_96;
Bytes v_src = v_self->f_input;
(void)v_src;
Bytes v_text = slice(v_src, v_start, v_end);
(void)v_text;
Bytes v_kind = sl_token_tag(sl_next_token(v_src, v_start));
(void)v_kind;
return ((v_start==v_end) ? ((t_44 = v_self->f_boundary_issue, equal(t_44, SL_BYTES(""))) ? SL_BYTES("the end of the file") : SL_BYTES("the end of this definition")) : (equal(v_kind, SL_BYTES("StringLit")) ? SL_BYTES("a string") : (equal(v_kind, SL_BYTES("Keyword")) ? (t_79 = (equal(v_expected, SL_BYTES("identifier")) ? SL_BYTES("the reserved keyword ") : SL_BYTES("the keyword ")), sl_join_bytes(t_79, v_text)) : ((v_text.len>((size_t)40)) ? (t_96 = slice(v_text, ((size_t)0), ((size_t)40)), sl_join_bytes(t_96, SL_BYTES("..."))) : v_text))));
}
static uint8_t sl_first_byte(Bytes v_s) {
(void)v_s;
return ((v_s.len==((size_t)0)) ? ((size_t)0) : at(v_s, ((size_t)0)));
}
static Bytes sl_last_word(Bytes v_s) {
(void)v_s;
size_t v_i = v_s.len;
(void)v_i;
while (((v_i>((size_t)0)) && (sl_letter(at(v_s, sub(v_i, ((size_t)1)))) || sl_digit(at(v_s, sub(v_i, ((size_t)1))))))) {
size_t before = v_i;
v_i = sub(v_i, ((size_t)1));
require(v_i < before, "loop measure did not decrease");
}
return slice(v_s, v_i, v_s.len);
}
static bool sl_listed(Bytes v_words, Bytes v_word) {
(void)v_words;
(void)v_word;
size_t t_26;
return (!equal(v_word, SL_BYTES("")) && (t_26 = sl_find_bytes(v_words, ((size_t)0), sl_sentence(SL_BYTES(" "), v_word, SL_BYTES(" "))), (t_26<v_words.len)));
}
static Bytes sl_latest(Bytes v_s, Bytes v_words) {
(void)v_s;
(void)v_words;
Bytes t_21;
Bytes t_35;
size_t t_46;
size_t t_57;
Bytes v_found = SL_BYTES("");
(void)v_found;
ty_Lookahead v_t = sl_look(v_s, ((size_t)0));
(void)v_t;
while ((t_21 = v_t.f_kind, !equal(t_21, SL_BYTES("Eof")))) {
size_t before = sub(v_s.len, v_t.f_start);
if (((t_35 = v_t.f_kind, !equal(t_35, SL_BYTES("StringLit"))) && sl_listed(v_words, (t_46 = v_t.f_start, slice(v_s, t_46, v_t.f_end))))) {
{
v_found = (t_57 = v_t.f_start, slice(v_s, t_57, v_t.f_end));
}
}
v_t = sl_look(v_s, v_t.f_end);
progress(v_s.len, before, v_t.f_start);
}
return v_found;
}
static Bytes sl_syntax_hint(Bytes v_before, Bytes v_gap, Bytes v_rest, Bytes v_expected, Bytes v_found) {
(void)v_before;
(void)v_gap;
(void)v_rest;
(void)v_expected;
(void)v_found;
Bytes t_508;
Bytes v_word = sl_last_word(v_before);
(void)v_word;
bool v_fresh = ((equal(v_before, SL_BYTES("")) || sl_contains(v_gap, ((size_t)10))) || sl_contains(v_gap, ((size_t)13)));
(void)v_fresh;
Bytes v_left = (sl_listed(SL_BYTES(" ) ] } else "), v_expected) ? sl_leftover_hint(v_before, v_gap, v_word, v_found, v_fresh) : SL_BYTES(""));
(void)v_left;
return ((sl_ends_with(v_before, SL_BYTES(",")) && sl_listed(SL_BYTES(" ) ] } "), v_found)) ? SL_BYTES("Leave out the comma after the last item") : ((sl_starts_with(v_rest, ((size_t)0), SL_BYTES("/*")) || sl_starts_with(v_rest, ((size_t)0), SL_BYTES("--"))) ? SL_BYTES("A comment starts with //") : (equal(v_expected, SL_BYTES(".")) ? SL_BYTES("Name what you import, as in use std.option.{Option}") : (sl_starts_with(v_rest, ((size_t)0), SL_BYTES("::")) ? SL_BYTES("Write a case without its type, as in Circle(3)") : ((equal(v_found, SL_BYTES("<")) && !equal(v_expected, SL_BYTES("expression"))) ? SL_BYTES("Type parameters stand in brackets, as in Vec[u32] or fn f[T](x:T)->T") : (!equal(v_left, SL_BYTES("")) ? v_left : ((equal(v_found, SL_BYTES(")")) && ((equal(v_expected, SL_BYTES("newline or }")) || equal(v_expected, SL_BYTES("fn or type"))) || sl_listed(SL_BYTES(" then else decreases { = .. "), v_expected))) ? SL_BYTES("This ) has no open (") : (equal(v_expected, SL_BYTES("expression")) ? sl_expression_hint(v_before, v_word, v_found, v_fresh, (sl_starts_with(v_rest, ((size_t)0), SL_BYTES("fn")) && sl_ends_line(v_gap))) : (equal(v_expected, SL_BYTES("fn or type")) ? sl_outside_hint(v_before, v_gap, v_word, v_found, v_fresh) : (equal(v_expected, SL_BYTES("newline or }")) ? sl_leftover_hint(v_before, v_gap, v_word, v_found, v_fresh) : (equal(v_expected, SL_BYTES("identifier")) ? sl_name_hint(v_before, v_word, v_found) : (equal(v_expected, SL_BYTES("=")) ? sl_equals_hint(v_before, v_gap, v_word, v_found, v_fresh) : ((((equal(v_expected, SL_BYTES("{")) || equal(v_expected, SL_BYTES("decreases"))) || equal(v_expected, SL_BYTES("then"))) || equal(v_expected, SL_BYTES(".."))) ? sl_flow_hint(v_before, v_gap, v_word, v_expected, v_found, v_fresh) : (equal(v_expected, SL_BYTES("block or if")) ? SL_BYTES("Write else { ... }, or if c then a else b for a value") : (equal(v_expected, SL_BYTES("else")) ? SL_BYTES("An if with then gives a value, so it needs else. Write if c { ... } for a statement") : (equal(v_expected, SL_BYTES("->")) ? SL_BYTES("Every function names its result type, such as ->Unit") : (equal(v_expected, SL_BYTES("!")) ? SL_BYTES("A function type names its effects, as in type F = fn(usize)->usize !{}") : (equal(v_expected, SL_BYTES(":")) ? (equal(v_found, SL_BYTES(",")) ? SL_BYTES("Put spaces between parameters of one type, as in a b:usize") : SL_BYTES("The type follows a colon, as in n:usize")) : (equal(v_expected, SL_BYTES("=>")) ? sl_arm_hint(v_found) : (equal(v_expected, SL_BYTES(")")) ? (equal(v_found, SL_BYTES("(")) ? sl_nested_hint(v_before, v_word) : ((v_fresh && sl_listed(SL_BYTES(" let return while for break continue fn type } = requires ensures decreases invariant "), v_found)) ? SL_BYTES("The line above may need its closing )") : ((equal(v_found, SL_BYTES("=")) && sl_in_type(v_before)) ? SL_BYTES("A parameter has no default value") : ((equal(v_found, SL_BYTES(":")) || equal(v_found, SL_BYTES("="))) ? SL_BYTES("Pass arguments by position, as in f(1,2), and compare with ==") : (((sl_letter(sl_first_byte(v_found)) || sl_digit(sl_first_byte(v_found))) && (!v_fresh)) ? SL_BYTES("Put a comma between two items") : SL_BYTES("")))))) : ((equal(v_expected, SL_BYTES("|")) && equal(v_found, SL_BYTES(":"))) ? SL_BYTES("A lambda leaves out types, as in |x| x+1") : ((equal(v_expected, SL_BYTES("|")) && equal(v_found, SL_BYTES(","))) ? SL_BYTES("Put spaces between the names, as in |a b| a+b") : ((equal(v_expected, SL_BYTES("]")) && equal(v_found, SL_BYTES(":"))) ? SL_BYTES("Write a range as xs[lo..hi]") : (((equal(v_expected, SL_BYTES("}")) && equal(v_found, SL_BYTES("="))) && (t_508 = sl_latest(v_before, SL_BYTES(" match type use ")), equal(t_508, SL_BYTES("match")))) ? SL_BYTES("Put an assignment in braces, as in { n=1 }") : SL_BYTES("")))))))))))))))))))))))));
}
static bool sl_ends_line(Bytes v_gap) {
(void)v_gap;
return (sl_ends_with(v_gap, SL_BYTES("\n")) || sl_ends_with(v_gap, SL_BYTES("\r")));
}
static bool sl_in_type(Bytes v_before) {
(void)v_before;
size_t v_i = v_before.len;
(void)v_i;
while (((v_i>((size_t)0)) && (!sl_contains(SL_BYTES("(:"), at(v_before, sub(v_i, ((size_t)1))))))) {
size_t before = v_i;
v_i = sub(v_i, ((size_t)1));
require(v_i < before, "loop measure did not decrease");
}
return ((v_i>((size_t)0)) && sl_contains(SL_BYTES(":"), at(v_before, sub(v_i, ((size_t)1)))));
}
static Bytes sl_nested_hint(Bytes v_before, Bytes v_word) {
(void)v_before;
(void)v_word;
return (sl_in_type(v_before) ? SL_BYTES("Type arguments stand in brackets, as in Vec[u32]") : (sl_ends_with(v_before, sl_join_bytes(SL_BYTES("mut "), v_word)) ? SL_BYTES("Bind a new value before you lend it, as in let mut v=f() and then g(mut v)") : (sl_ends_with(v_before, sl_join_bytes(SL_BYTES("("), v_word)) ? SL_BYTES("Patterns do not nest. Bind the value, as in Err(e), and match e inside the arm") : SL_BYTES(""))));
}
static Bytes sl_expression_hint(Bytes v_before, Bytes v_word, Bytes v_found, bool v_fresh, bool v_outer) {
(void)v_before;
(void)v_word;
(void)v_found;
(void)v_fresh;
(void)v_outer;
size_t t_48;
Bytes t_157;
Bytes t_333;
size_t v_sign = ((sl_ends_with(v_before, SL_BYTES("<<")) || sl_ends_with(v_before, SL_BYTES(">>"))) ? ((size_t)2) : ((size_t)1));
(void)v_sign;
Bytes v_op = ((v_before.len<v_sign) ? SL_BYTES("") : (t_48 = sub(v_before.len, v_sign), slice(v_before, t_48, v_before.len)));
(void)v_op;
return ((sl_ends_with(v_before, SL_BYTES("..")) && equal(v_found, SL_BYTES("="))) ? SL_BYTES("A range leaves out its end, so write 0..n+1 to include n") : (((sl_ends_with(v_before, SL_BYTES("..")) && equal(v_found, SL_BYTES("]"))) || (sl_ends_with(v_before, SL_BYTES("[")) && equal(v_found, SL_BYTES("..")))) ? SL_BYTES("A range in brackets needs both ends, as in xs[1..xs.len]") : ((sl_ends_with(v_before, SL_BYTES("=")) && equal(v_found, SL_BYTES("="))) ? SL_BYTES("Compare with == or !=") : (((equal(v_found, SL_BYTES("=")) && (!v_fresh)) && sl_listed(SL_BYTES(" + - * / % & | ^ << >> "), v_op)) ? (t_157 = sl_sentence(SL_BYTES("Write n=n"), v_op, (((v_sign==((size_t)1)) && sl_contains(SL_BYTES("+-"), at(v_op, ((size_t)0)))) ? SL_BYTES("1 instead of n") : SL_BYTES("2 instead of n"))), sl_sentence(t_157, v_op, (((v_sign==((size_t)1)) && sl_contains(SL_BYTES("+-"), at(v_op, ((size_t)0)))) ? SL_BYTES("=1") : SL_BYTES("=2")))) : ((sl_ends_with(v_before, SL_BYTES("++")) || (equal(v_op, SL_BYTES("+")) && equal(v_found, SL_BYTES("+")))) ? SL_BYTES("Write n=n+1 instead of n++") : (sl_ends_with(v_before, SL_BYTES("--")) ? SL_BYTES("Write n=n-1 instead of n--") : ((equal(v_op, SL_BYTES("/")) && equal(v_found, SL_BYTES("*"))) ? SL_BYTES("A comment starts with //") : ((equal(v_word, SL_BYTES("return")) && ((v_fresh || equal(v_found, SL_BYTES(""))) || equal(v_found, SL_BYTES("}")))) ? SL_BYTES("return needs a value, such as return ()") : (((equal(v_word, SL_BYTES("if")) || equal(v_word, SL_BYTES("while"))) && equal(v_found, SL_BYTES("let"))) ? SL_BYTES("Use match and name every case, as in match o { Some(x) => f(x), None => () }") : ((equal(v_word, SL_BYTES("then")) && sl_listed(SL_BYTES(" return break continue let "), v_found)) ? sl_sentence(SL_BYTES("Leave out then, as in if c { "), v_found, SL_BYTES(" ... }")) : ((equal(v_found, SL_BYTES("&")) && (!v_fresh)) ? SL_BYTES("Pass x itself, or mut x to an argument that the function changes") : (equal(v_found, SL_BYTES("[")) ? SL_BYTES("Start with let mut xs=Vec[u32]() and push each element") : (((v_fresh && sl_listed(SL_BYTES(" fn type pub let return break continue while for } "), v_found)) && sl_open_end(v_before)) ? (((t_333 = sl_latest(v_before, SL_BYTES(" let ghost type fn { ")), equal(t_333, SL_BYTES("fn"))) && sl_ends_with(v_before, SL_BYTES("="))) ? SL_BYTES("Put a body of several lines in braces") : SL_BYTES("The line above is not finished")) : (((v_fresh && (equal(v_found, SL_BYTES("type")) || equal(v_found, SL_BYTES("pub")))) || (equal(v_found, SL_BYTES("fn")) && v_outer)) ? SL_BYTES("A block above may need its closing }") : (equal(v_found, SL_BYTES("fn")) ? SL_BYTES("Declare each function at the top level. An argument can be a lambda, as in |x| x+1") : (sl_listed(SL_BYTES(" return break continue let while for "), v_found) ? sl_sentence(SL_BYTES("This is a statement, so put it in braces, as in { "), v_found, SL_BYTES(" ... }")) : ((v_fresh && sl_operator(v_found)) ? sl_line_hint(v_found) : SL_BYTES(""))))))))))))))))));
}
static bool sl_open_end(Bytes v_before) {
(void)v_before;
return ((v_before.len>((size_t)0)) && sl_contains(SL_BYTES("=+-*/%<>!&|^~(,[.:"), at(v_before, sub(v_before.len, ((size_t)1)))));
}
static bool sl_operator(Bytes v_found) {
(void)v_found;
return sl_listed(SL_BYTES(" + * / % & | ^ && || == != < > <= >= << >> - +\077 *\077 -\077 +% *% -% +| *| -| ==> "), v_found);
}
static Bytes sl_line_hint(Bytes v_found) {
(void)v_found;
return sl_sentence(SL_BYTES("To continue a line, end it with "), v_found, SL_BYTES(""));
}
static Bytes sl_leftover_hint(Bytes v_before, Bytes v_gap, Bytes v_word, Bytes v_found, bool v_fresh) {
(void)v_before;
(void)v_gap;
(void)v_word;
(void)v_found;
(void)v_fresh;
uint8_t t_177;
return (((equal(v_gap, SL_BYTES("")) && sl_digit(sl_first_byte(v_word))) && sl_letter(sl_first_byte(v_found))) ? SL_BYTES("Write a number in decimal digits, such as 65 or 1000, and its type as in let n:u32=1") : (v_fresh ? SL_BYTES("") : (equal(v_found, SL_BYTES("as")) ? SL_BYTES("Convert with the name of the type, as in u32(x)") : ((equal(v_found, SL_BYTES("{")) && equal(v_word, SL_BYTES("loop"))) ? SL_BYTES("Write while true decreases m {") : ((equal(v_found, SL_BYTES("{")) && sl_contains(SL_BYTES("ABCDEFGHIJKLMNOPQRSTUVWXYZ"), sl_first_byte(v_word))) ? SL_BYTES("Build a record with its values in order, as in P(1,2)") : (equal(v_word, SL_BYTES("not")) ? SL_BYTES("Write !x for not x") : ((equal(v_found, SL_BYTES("and")) || equal(v_word, SL_BYTES("and"))) ? SL_BYTES("Write && for and") : ((equal(v_found, SL_BYTES("or")) || equal(v_word, SL_BYTES("or"))) ? SL_BYTES("Write || for or") : (sl_listed(SL_BYTES(" elif elsif elseif "), v_word) ? SL_BYTES("Write else if after the closing }") : (equal(v_found, SL_BYTES("if")) ? SL_BYTES("Write if c then a else b") : (equal(v_found, SL_BYTES("..")) ? SL_BYTES("A range stands in a for loop or in brackets") : ((equal(v_found, SL_BYTES("!")) && sl_listed(SL_BYTES(" print println "), v_word)) ? SL_BYTES("Write print_line(s)") : ((sl_ends_with(v_before, SL_BYTES("\077")) && ((sl_letter(sl_first_byte(v_found)) || sl_digit(sl_first_byte(v_found))) || (t_177 = sl_first_byte(v_found), (t_177==((size_t)34))))) ? SL_BYTES("Write if c then a else b") : SL_BYTES(""))))))))))))));
}
static Bytes sl_outside_hint(Bytes v_before, Bytes v_gap, Bytes v_word, Bytes v_found, bool v_fresh) {
(void)v_before;
(void)v_gap;
(void)v_word;
(void)v_found;
(void)v_fresh;
Bytes v_left = sl_leftover_hint(v_before, v_gap, v_word, v_found, v_fresh);
(void)v_left;
bool v_closed = sl_ends_with(v_before, SL_BYTES("}"));
(void)v_closed;
return (!equal(v_left, SL_BYTES("")) ? v_left : ((equal(v_word, SL_BYTES("pub")) && equal(v_found, SL_BYTES("use"))) ? SL_BYTES("Leave out pub, because an import counts only in its own file") : ((equal(v_found, SL_BYTES("}")) || ((v_closed && v_fresh) && (!sl_ends_line(v_gap)))) ? SL_BYTES("A } above may have closed the function too early") : (sl_listed(SL_BYTES(" requires ensures decreases where "), v_found) ? SL_BYTES("Contract clauses stand before the = of a function") : (sl_listed(SL_BYTES(" let const static var val "), v_found) ? SL_BYTES("Write a constant as a function, as in fn limit()->usize = 64") : (sl_listed(SL_BYTES(" struct class interface "), v_found) ? SL_BYTES("Write a record as type P = {x:usize,y:usize}") : (equal(v_found, SL_BYTES("enum")) ? SL_BYTES("Write a union as type E = A | B(usize)") : ((equal(v_found, SL_BYTES("impl")) || equal(v_found, SL_BYTES("trait"))) ? SL_BYTES("Slop has no methods. Write fn f(p:P)->usize") : (sl_listed(SL_BYTES(" def func function "), v_found) ? SL_BYTES("Write fn") : (sl_listed(SL_BYTES(" import from include "), v_found) ? SL_BYTES("Write use std.option.{Option}") : (((!equal(v_before, SL_BYTES("")) && v_fresh) && sl_operator(v_found)) ? sl_line_hint(v_found) : SL_BYTES("Only use, type and fn stand outside a function"))))))))))));
}
static Bytes sl_name_hint(Bytes v_before, Bytes v_word, Bytes v_found) {
(void)v_before;
(void)v_word;
(void)v_found;
Bytes t_107;
Bytes t_148;
uint8_t t_172;
Bytes t_204;
bool v_ty = ((sl_ends_with(v_before, SL_BYTES(":")) || sl_ends_with(v_before, SL_BYTES("->"))) || sl_ends_with(v_before, SL_BYTES("[")));
(void)v_ty;
return (equal(v_found, SL_BYTES("mut")) ? SL_BYTES("mut stands before the name of a parameter, as in mut xs:Vec[u8]") : (equal(v_found, SL_BYTES("&")) ? SL_BYTES("Slop has no reference types. Write in xs:[T] to read and mut xs:Vec[T] to change") : ((equal(v_found, SL_BYTES("fn")) && v_ty) ? SL_BYTES("Declare the type of a function first, as in type F = fn(usize)->usize !{}") : (((equal(v_found, SL_BYTES("(")) && (v_ty || sl_listed(SL_BYTES(" let mut for "), v_word))) || (sl_digit(sl_first_byte(v_found)) && sl_ends_with(v_before, SL_BYTES(".")))) ? SL_BYTES("Slop has no tuples, so use a record") : (((equal(v_found, SL_BYTES("[")) && sl_ends_with(v_before, SL_BYTES(":"))) && (t_107 = sl_latest(v_before, SL_BYTES(" fn let ")), equal(t_107, SL_BYTES("fn")))) ? SL_BYTES("Write in xs:[T] to read elements or mut xs:[T] to write them") : ((equal(v_found, SL_BYTES("[")) && sl_ends_with(v_before, SL_BYTES("->"))) ? SL_BYTES("A result owns its elements, as in ->Vec[T]") : (((equal(v_found, SL_BYTES(")")) && sl_ends_with(v_before, SL_BYTES("("))) && (t_148 = sl_latest(v_before, SL_BYTES(" type fn ")), equal(t_148, SL_BYTES("type")))) ? SL_BYTES("Leave out () after a case without a value") : ((((((sl_digit(sl_first_byte(v_found)) || sl_listed(SL_BYTES(" - true false "), v_found)) || (t_172 = sl_first_byte(v_found), (t_172==((size_t)34)))) && (v_before.len>((size_t)0))) && sl_contains(SL_BYTES("{,|("), at(v_before, sub(v_before.len, ((size_t)1))))) && (t_204 = sl_latest(v_before, SL_BYTES(" match type fn use ")), equal(t_204, SL_BYTES("match")))) ? SL_BYTES("A match takes a union, Option or Result. Use if for numbers, Bool and Bytes") : SL_BYTES("")))))))));
}
static Bytes sl_equals_hint(Bytes v_before, Bytes v_gap, Bytes v_word, Bytes v_found, bool v_fresh) {
(void)v_before;
(void)v_gap;
(void)v_word;
(void)v_found;
(void)v_fresh;
Bytes t_32;
Bytes v_kind = sl_latest(v_before, SL_BYTES(" let ghost type fn "));
(void)v_kind;
bool v_clause = (equal(v_kind, SL_BYTES("fn")) && (t_32 = sl_latest(v_before, SL_BYTES(" -> requires ensures decreases ")), !equal(t_32, SL_BYTES("->"))));
(void)v_clause;
Bytes v_left = (v_clause ? sl_leftover_hint(v_before, v_gap, v_word, v_found, v_fresh) : SL_BYTES(""));
(void)v_left;
return ((equal(v_kind, SL_BYTES("let")) || equal(v_kind, SL_BYTES("ghost"))) ? (equal(v_found, SL_BYTES(",")) ? SL_BYTES("Bind one name on each line") : SL_BYTES("Give each name its value at once, as in let n=0")) : (!equal(v_left, SL_BYTES("")) ? v_left : ((v_clause && equal(v_found, SL_BYTES("=>"))) ? SL_BYTES("In a contract, write ==> for implies") : ((v_clause && equal(v_found, SL_BYTES(","))) ? SL_BYTES("Join conditions with &&, or repeat the word") : (equal(v_found, SL_BYTES("{")) ? (equal(v_kind, SL_BYTES("type")) ? SL_BYTES("Put = before the {, as in type P = {x:usize}") : SL_BYTES("Put = before the body, as in fn f()->Unit = {")) : ((equal(v_found, SL_BYTES("=>")) || equal(v_found, SL_BYTES(":"))) ? SL_BYTES("Put = before the body, as in fn f()->Unit = {") : (equal(v_found, SL_BYTES("!")) ? SL_BYTES("Effects such as !{io} go right after the result type") : (equal(v_found, SL_BYTES("where")) ? SL_BYTES("Write requires for a condition on the arguments") : SL_BYTES("")))))))));
}
static Bytes sl_flow_hint(Bytes v_before, Bytes v_gap, Bytes v_word, Bytes v_expected, Bytes v_found, bool v_fresh) {
(void)v_before;
(void)v_gap;
(void)v_word;
(void)v_expected;
(void)v_found;
(void)v_fresh;
Bytes v_kind = sl_latest(v_before, SL_BYTES(" while for match if use fn "));
(void)v_kind;
Bytes v_left = (equal(v_found, SL_BYTES("{")) ? SL_BYTES("") : sl_leftover_hint(v_before, v_gap, v_word, v_found, v_fresh));
(void)v_left;
return (equal(v_found, SL_BYTES("=")) ? SL_BYTES("Compare with ==") : (!equal(v_left, SL_BYTES("")) ? v_left : (equal(v_expected, SL_BYTES("..")) ? (equal(v_found, SL_BYTES("]")) ? SL_BYTES("After mut comes a variable, one of its fields or a range, as in mut xs[0..n]") : SL_BYTES("A for loop counts, as in for i in 0..xs.len {")) : (equal(v_expected, SL_BYTES("decreases")) ? SL_BYTES("A while loop needs a measure that gets smaller, as in while i<n decreases n-i {") : (equal(v_expected, SL_BYTES("then")) ? (sl_listed(SL_BYTES(" return break continue "), v_found) ? sl_sentence(SL_BYTES("Write if c { "), v_found, SL_BYTES(" ... }")) : SL_BYTES("Write if c { ... }, or if c then a else b for a value")) : (equal(v_found, SL_BYTES("invariant")) ? SL_BYTES("Write invariant before decreases, as in while c invariant p decreases m {") : ((equal(v_found, SL_BYTES("decreases")) && equal(v_kind, SL_BYTES("for"))) ? SL_BYTES("A for loop takes no decreases") : ((equal(v_found, SL_BYTES("decreases")) && equal(v_kind, SL_BYTES("while"))) ? SL_BYTES("A while loop takes one decreases") : ((equal(v_kind, SL_BYTES("for")) || equal(v_kind, SL_BYTES("while"))) ? SL_BYTES("Put the body of a loop in braces") : (sl_ends_with(v_before, SL_BYTES("!")) ? SL_BYTES("Write effects in braces, as in !{io}") : SL_BYTES("")))))))))));
}
static Bytes sl_arm_hint(Bytes v_found) {
(void)v_found;
return ((equal(v_found, SL_BYTES("->")) || equal(v_found, SL_BYTES(":"))) ? SL_BYTES("Write => after the pattern") : (equal(v_found, SL_BYTES(".")) ? SL_BYTES("Write a case without its type, as in Circle(3)") : (equal(v_found, SL_BYTES("if")) ? SL_BYTES("An arm has no condition. Write the if inside the arm") : ((equal(v_found, SL_BYTES("|")) || equal(v_found, SL_BYTES("("))) ? SL_BYTES("Only cases without a value can share an arm") : SL_BYTES("")))));
}
static Bytes sl_syntax_text(const Compiler * v_self, size_t v_start, size_t v_end, Bytes v_expected) {
(void)v_self;
(void)v_start;
(void)v_end;
(void)v_expected;
Bytes t_36;
Bytes t_43;
size_t t_40;
Bytes t_50;
Bytes t_81;
Bytes t_190;
Bytes v_src = v_self->f_input;
(void)v_src;
Bytes v_found = sl_found_text(v_self, v_start, v_end, v_expected);
(void)v_found;
Bytes v_hint = (t_36 = slice(v_src, ((size_t)0), v_self->f_last_end), t_43 = (t_40 = v_self->f_last_end, slice(v_src, t_40, v_start)), t_50 = slice(v_src, v_start, v_src.len), sl_syntax_hint(t_36, t_43, t_50, v_expected, slice(v_src, v_start, v_end)));
(void)v_hint;
Bytes v_tail = (equal(v_hint, SL_BYTES("")) ? SL_BYTES("") : (t_81 = (sl_ends_with(v_found, SL_BYTES(".")) ? SL_BYTES(" ") : SL_BYTES(". ")), sl_join_bytes(t_81, v_hint)));
(void)v_tail;
Bytes v_what = (equal(v_expected, SL_BYTES("identifier")) ? SL_BYTES("a name") : (equal(v_expected, SL_BYTES("expression")) ? SL_BYTES("an expression") : (equal(v_expected, SL_BYTES("declaration")) ? SL_BYTES("use, type or fn") : (equal(v_expected, SL_BYTES("block or if")) ? SL_BYTES("{ or if") : (equal(v_expected, SL_BYTES("newline or }")) ? SL_BYTES("a new line or }") : ((equal(v_expected, SL_BYTES("}")) && (v_start!=v_end)) ? SL_BYTES(", or }") : v_expected))))));
(void)v_what;
return (equal(v_expected, SL_BYTES("writable place")) ? SL_BYTES("only a variable can stand before =") : (equal(v_expected, SL_BYTES("unknown syntax node kind")) ? v_expected : (equal(v_expected, SL_BYTES("parentheses around a pipeline before another operator")) ? sl_sentence(SL_BYTES("put parentheses around the pipeline before "), v_found, SL_BYTES("")) : (t_190 = sl_sentence(SL_BYTES("expected "), v_what, SL_BYTES(" here, found ")), sl_sentence(t_190, v_found, v_tail)))));
}
static Bytes sl_lexical_text(const Compiler * v_self, size_t v_start, size_t v_end, Bytes v_kind) {
(void)v_self;
(void)v_start;
(void)v_end;
(void)v_kind;
uint8_t t_60;
uint8_t t_68;
Bytes v_src = v_self->f_input;
(void)v_src;
Bytes v_text = slice(v_src, v_start, v_end);
(void)v_text;
return (equal(v_kind, SL_BYTES("UnclosedString")) ? SL_BYTES("this string has no closing quote on its line") : (equal(v_kind, SL_BYTES("BadEscape")) ? SL_BYTES("unknown escape in this string. Use \\n, \\r, \\t, \\\" or \\\\") : (!equal(v_kind, SL_BYTES("Invalid")) ? v_kind : (((v_text.len==((size_t)1)) && ((t_60 = at(v_text, ((size_t)0)), (t_60<((size_t)32))) || (t_68 = at(v_text, ((size_t)0)), (t_68==((size_t)127))))) ? sl_join_bytes(SL_BYTES("unexpected byte "), sl_number_text(sl_widen(at(v_text, ((size_t)0))))) : sl_sentence(SL_BYTES("unexpected character "), v_text, (equal(v_text, SL_BYTES(";")) ? SL_BYTES(". A line break ends a statement") : (equal(v_text, SL_BYTES("'")) ? SL_BYTES(". Write a byte as a number, such as 65 for A") : (equal(v_text, SL_BYTES("#")) ? SL_BYTES(". A comment starts with //") : (equal(v_text, SL_BYTES("`")) ? SL_BYTES(". Leave out Markdown") : SL_BYTES(""))))))))));
}
static Bytes sl_place_text(const Compiler * v_self, size_t v_start, Bytes v_message) {
(void)v_self;
(void)v_start;
(void)v_message;
Bytes t_24;
size_t t_34;
Bytes t_44;
ty_ByteOffset t_48;
Bytes t_67;
Bytes t_64;
Bytes t_72;
Bytes v_place = SL_BYTES("");
(void)v_place;
if ((((!(v_self->f_config).f_json) && (t_24 = v_self->f_diag_path, equal(t_24, SL_BYTES("")))) && (t_34 = (v_self->f_parts).len, (t_34==((size_t)0))))) {
{
ty_SourcePosition v_pos = (t_44 = v_self->f_diag_source, t_48 = sl_ByteOffset(((size_t)0)), sl_line_column(t_44, t_48, sl_ByteOffset(v_start)));
(void)v_pos;
v_place = (t_67 = (t_64 = sl_number_text(v_pos.f_line), sl_sentence(SL_BYTES("line "), t_64, SL_BYTES(", column "))), t_72 = sl_number_text(v_pos.f_column), sl_sentence(t_67, t_72, SL_BYTES(": ")));
}
}
return sl_join_bytes(v_place, v_message);
}
static void sl_syntax_issue(Compiler * v_self, Bytes v_category, size_t v_start, size_t v_end, Bytes v_message) {
(void)v_self;
(void)v_category;
(void)v_start;
(void)v_end;
(void)v_message;
Bytes t_52;
size_t t_161;
{
Bytes v_text = (equal(v_category, SL_BYTES("syntax")) ? sl_syntax_text(v_self, v_start, v_end, v_message) : (equal(v_category, SL_BYTES("lexical")) ? sl_lexical_text(v_self, v_start, v_end, v_message) : v_message));
(void)v_text;
if ((t_52 = v_self->f_boundary_issue, !equal(t_52, SL_BYTES("")))) {
sl_focus_boundary_issue(v_self, v_category, v_start, v_end, v_message, v_text);
} else {
{
Buffer v_dst = sl_begin_diagnostic(v_self, v_category, v_start, v_end, SL_BYTES(""), sl_place_text(v_self, v_start, v_text));
(void)v_dst;
if (((v_self->f_config).f_json && equal(v_category, SL_BYTES("syntax")))) {
{
sl_json_detail(v_dst, SL_BYTES("expected"), v_message);
}
}
size_t v_edge = (v_self->f_replacement_end).f_raw;
(void)v_edge;
if ((((v_self->f_editing && equal(v_category, SL_BYTES("syntax"))) && (v_start>=v_edge)) && (v_end>v_edge))) {
{
{
Bytes value = sl_buf_bytes(v_dst);
v_self->f_boundary_issue = value;
}
Bytes v_src = v_self->f_input;
(void)v_src;
{
Bytes value = (t_161 = (v_self->f_edit_outer).f_raw, slice(v_src, t_161, v_edge));
v_self->f_input = value;
}
slop_vec_reset(&v_self->f_stack);
sl_parse_input(v_self);
}
}
sl_finish_diagnostic(v_self, v_dst);
}
}
}
}
static void sl_module_issue(Compiler * v_self, size_t v_at, Bytes v_code, Bytes v_message) {
(void)v_self;
(void)v_at;
(void)v_code;
(void)v_message;
{
size_t v_start = ((size_t)0);
(void)v_start;
size_t v_end = ((size_t)0);
(void)v_end;
if (v_at!=sl_usize_max()) {
{
sl_select_source(v_self, sl_module_of(v_self, v_at));
v_start = sl_source_start(v_self, v_at);
v_end = sl_source_end(v_self, v_at);
}
}
sl_finish_diagnostic(v_self, sl_begin_diagnostic(v_self, SL_BYTES("module"), v_start, v_end, v_code, v_message));
}
}
static void sl_error_at(Compiler * v_self, size_t v_n, Bytes v_message) {
(void)v_self;
(void)v_n;
(void)v_message;
size_t t_25;
size_t t_29;
{
sl_select_source(v_self, sl_module_of(v_self, v_n));
sl_finish_diagnostic(v_self, (t_25 = sl_source_start(v_self, v_n), t_29 = sl_source_end(v_self, v_n), sl_begin_diagnostic(v_self, SL_BYTES("compile"), t_25, t_29, SL_BYTES(""), v_message)));
}
}
static void sl_error_named(Compiler * v_self, size_t v_n, Bytes v_before, Bytes v_name, Bytes v_after) {
(void)v_self;
(void)v_n;
(void)v_before;
(void)v_name;
(void)v_after;
sl_error_at(v_self, v_n, sl_join_bytes(v_before, sl_join_bytes(v_name, v_after)));
}
static Bytes sl_library_home(Bytes v_name) {
(void)v_name;
return (sl_listed(SL_BYTES(" Option Some None is_some is_none unwrap_or map flatten "), v_name) ? SL_BYTES("option") : (sl_listed(SL_BYTES(" map_error map_ok and_then "), v_name) ? SL_BYTES("result") : (equal(v_name, SL_BYTES("Overflow")) ? SL_BYTES("arithmetic") : (sl_listed(SL_BYTES(" get first last extend copy "), v_name) ? SL_BYTES("vec") : (sl_listed(SL_BYTES(" Map put lookup put_by lookup_by entry_at by_usize by_bytes "), v_name) ? SL_BYTES("map") : (sl_listed(SL_BYTES(" try_fold try_fold_at collect "), v_name) ? SL_BYTES("stream") : (sl_listed(SL_BYTES(" parse_nums try_parse_num try_parse_nums NumError "), v_name) ? SL_BYTES("parse") : (equal(v_name, SL_BYTES("next_line")) ? SL_BYTES("lines") : (equal(v_name, SL_BYTES("FileError")) ? SL_BYTES("io") : SL_BYTES(""))))))))));
}
static void sl_unknown(Compiler * v_self, size_t v_node, Bytes v_what) {
(void)v_self;
(void)v_node;
(void)v_what;
size_t t_20;
Bytes t_72;
Bytes t_80;
{
Bytes v_name = sl_original(v_self, v_node);
(void)v_name;
Bytes v_home = ((t_20 = sl_module_count(v_self), (t_20==((size_t)0))) ? SL_BYTES("") : sl_library_home(v_name));
(void)v_home;
Bytes v_item = ((equal(v_name, SL_BYTES("Some")) || equal(v_name, SL_BYTES("None"))) ? SL_BYTES("Option") : v_name);
(void)v_item;
sl_error_at(v_self, v_node, (equal(v_home, SL_BYTES("")) ? v_what : (t_72 = sl_sentence(v_what, SL_BYTES(" "), v_name), t_80 = sl_sentence(SL_BYTES(". Add use std."), v_home, SL_BYTES(".{")), sl_sentence(t_72, t_80, sl_join_bytes(v_item, SL_BYTES("} at the top of the file"))))));
}
}
static Bytes sl_method_text(const Compiler * v_self, size_t v_id, ty_Type v_t, Bytes v_otherwise) {
(void)v_self;
(void)v_id;
(void)v_t;
(void)v_otherwise;
size_t t_38;
Bytes v_name = sl_original(v_self, sl_child(v_self, v_id, ((size_t)1)));
(void)v_name;
Bytes v_src = sl_node_source(v_self, sl_module_of(v_self, v_id));
(void)v_src;
Bytes v_place = (t_38 = sl_source_start(v_self, v_id), slice(v_src, t_38, sl_source_start(v_self, sl_child(v_self, v_id, ((size_t)1)))));
(void)v_place;
bool v_short = (((v_place.len<=((size_t)40)) && (!sl_contains(v_place, ((size_t)10)))) && (!sl_contains(v_place, ((size_t)13))));
(void)v_short;
Bytes v_root = (v_short ? v_place : SL_BYTES("xs."));
(void)v_root;
bool v_counts = ((((sl_vector(v_t) || sl_vector_view(v_t)) || sl_slice_loan(v_t)) || (eq_Type(v_t, sl_TBytes()))) || (eq_Type(v_t, sl_TByteVec())));
(void)v_counts;
return ((v_counts && equal(v_name, SL_BYTES("len"))) ? sl_sentence(SL_BYTES("write "), v_root, SL_BYTES("len without parentheses")) : ((v_counts && equal(v_name, SL_BYTES("is_empty"))) ? sl_sentence(SL_BYTES("write "), v_root, SL_BYTES("len==0")) : (sl_listed(SL_BYTES(" push pop set clear view "), v_name) ? v_otherwise : SL_BYTES("only a Vec has methods, and they are push, pop, set, clear and view. Write f(x) to call a function"))));
}
static void sl_taken(Compiler * v_self, size_t v_site, Bytes v_name, Bytes v_what) {
(void)v_self;
(void)v_site;
(void)v_name;
(void)v_what;
Bytes t_35;
uint8_t t_25;
Bytes t_53;
{
Bytes v_own = (t_35 = (((v_name.len>((size_t)0)) && (t_25 = at(v_name, ((size_t)0)), (t_25<((size_t)97)))) ? SL_BYTES("My") : SL_BYTES("my_")), sl_join_bytes(t_35, v_name));
(void)v_own;
sl_error_named(v_self, v_site, SL_BYTES(""), v_name, (t_53 = sl_join_bytes(SL_BYTES(" is a built-in "), v_what), sl_join_bytes(t_53, sl_join_bytes(SL_BYTES(". Choose another name, for example "), v_own))));
}
}
static void sl_via(Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
size_t t_13;
if (t_13 = (v_self->f_via_path).len, (t_13<((size_t)16))) {
{
Bytes v_label = sl_display_name(v_self, v_name);
(void)v_label;
SL_VEC_PUSH(Bytes, &v_self->f_via_path, (v_label));
}
} else {
{
{
bool value = true;
v_self->f_via_truncated = value;
}
}
}
}
static void sl_effect_path(const Compiler * v_self, Buffer v_dst, Bytes v_label) {
(void)v_self;
(void)v_dst;
(void)v_label;
size_t t_16;
if (t_16 = (v_self->f_via_path).len, (t_16>((size_t)0))) {
{
bool v_json = (v_self->f_config).f_json;
(void)v_json;
if (v_json) {
sl_buf_append(v_dst, SL_BYTES(",\"via\":["));
} else {
{
sl_buf_append(v_dst, SL_BYTES(" "));
sl_buf_append(v_dst, v_label);
sl_buf_append(v_dst, SL_BYTES(" ("));
}
}
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_via_path).len;
for (; v_i < stop; ++v_i) {
if (v_i>((size_t)0)) {
{
sl_buf_append(v_dst, (v_json ? SL_BYTES(",") : SL_BYTES(" -> ")));
}
}
if (v_json) {
sl_json_string(v_dst, SL_VEC_AT(Bytes, v_self->f_via_path, (v_i)));
} else {
sl_buf_append(v_dst, SL_VEC_AT(Bytes, v_self->f_via_path, (v_i)));
}
}}
if (v_json) {
{
sl_buf_append(v_dst, SL_BYTES("]"));
if (v_self->f_via_truncated) {
{
sl_buf_append(v_dst, SL_BYTES(",\"via_truncated\":true"));
}
}
}
} else {
sl_buf_append(v_dst, (v_self->f_via_truncated ? SL_BYTES(" -> ...)") : SL_BYTES(")")));
}
}
}
}
static void sl_problem(Compiler * v_self, size_t v_file, size_t v_start, size_t v_end, Bytes v_code, Bytes v_message, Bytes v_expected, Bytes v_actual, Bytes v_callee, size_t v_argument) {
(void)v_self;
(void)v_file;
(void)v_start;
(void)v_end;
(void)v_code;
(void)v_message;
(void)v_expected;
(void)v_actual;
(void)v_callee;
(void)v_argument;
bool t_40;
size_t t_23;
bool t_64;
Bytes t_194;
{
(t_40 = ((t_23 = sl_module_count(v_self), (t_23>((size_t)0))) ? (v_file<sl_module_count(v_self)) : (v_file==((size_t)0))), sl_ensure(t_40, SL_BYTES("invalid diagnostic file")));
Bytes v_src = sl_node_source(v_self, v_file);
(void)v_src;
(t_64 = ((v_start<=v_end) && (v_end<=v_src.len)), sl_ensure(t_64, SL_BYTES("invalid diagnostic span")));
sl_select_source(v_self, v_file);
Bytes v_want = sl_display_name(v_self, v_expected);
(void)v_want;
Bytes v_got = sl_display_name(v_self, v_actual);
(void)v_got;
Bytes v_target = sl_display_name(v_self, v_callee);
(void)v_target;
Buffer v_dst = sl_begin_diagnostic(v_self, SL_BYTES("compile"), v_start, v_end, v_code, v_message);
(void)v_dst;
if ((v_self->f_config).f_json) {
{
sl_json_detail(v_dst, SL_BYTES("expected"), v_want);
sl_json_detail(v_dst, SL_BYTES("actual"), v_got);
sl_json_detail(v_dst, SL_BYTES("callee"), v_target);
if (v_argument>((size_t)0)) {
{
sl_driver_number(v_dst, SL_BYTES(",\"argument\":"), v_argument);
}
}
if (equal(v_code, SL_BYTES("missing_case"))) {
{
sl_json_detail(v_dst, SL_BYTES("missing"), v_want);
}
}
if (equal(v_code, SL_BYTES("receiver_type"))) {
{
sl_json_detail(v_dst, SL_BYTES("receiver"), SL_BYTES("self"));
}
}
}
} else {
if ((!equal(v_want, SL_BYTES("")) && ((t_194 = ((v_self->f_config).f_query).f_name, !equal(t_194, SL_BYTES(""))) || equal(v_code, SL_BYTES("missing_case"))))) {
{
sl_buf_append(v_dst, (equal(v_code, SL_BYTES("missing_case")) ? SL_BYTES(" (missing ") : SL_BYTES(" (expected ")));
sl_buf_append(v_dst, v_want);
if (!equal(v_got, SL_BYTES(""))) {
{
sl_buf_append(v_dst, SL_BYTES(", got "));
sl_buf_append(v_dst, v_got);
}
}
sl_buf_append(v_dst, SL_BYTES(")"));
}
}
}
sl_effect_path(v_self, v_dst, (equal(v_code, SL_BYTES("missing_effect")) ? v_want : v_got));
sl_finish_diagnostic(v_self, v_dst);
}
}
static Bytes sl_protected_place(const Compiler * v_self, size_t v_loan) {
(void)v_self;
(void)v_loan;
size_t v_source = sl_loan_source(v_self, v_loan);
(void)v_source;
size_t v_count = sl_path_parts(v_self, v_source);
(void)v_count;
Buffer v_dst = sl_buffer();
(void)v_dst;
sl_buf_append(v_dst, sl_place_root(v_self, v_source));
{
size_t v_i = ((size_t)1);
size_t stop = v_count;
for (; v_i < stop; ++v_i) {
sl_buf_append(v_dst, SL_BYTES("."));
sl_buf_append(v_dst, sl_part(v_self, v_source, v_count, v_i));
}}
return sl_buf_take_bytes(v_dst);
}
static void sl_note_position(Buffer v_dst, Bytes v_path, ty_SourcePosition v_pos) {
(void)v_dst;
(void)v_path;
(void)v_pos;
{
sl_buf_append(v_dst, (equal(v_path, SL_BYTES("")) ? SL_BYTES("<stdin>") : v_path));
sl_driver_number(v_dst, SL_BYTES(":"), v_pos.f_line);
sl_driver_number(v_dst, SL_BYTES(":"), v_pos.f_column);
}
}
static void sl_borrow_note(const Compiler * v_self, Buffer v_dst, ty_Span v_span, Bytes v_role, Bytes v_message) {
(void)v_self;
(void)v_dst;
(void)v_span;
(void)v_role;
(void)v_message;
Bytes t_30;
ty_ByteOffset t_33;
Bytes t_119;
size_t t_135;
Bytes t_144;
ty_ByteOffset t_158;
Bytes t_184;
{
ty_SourcePart v_part = sl_focus_location(v_self, v_span);
(void)v_part;
ty_SourcePosition v_pos = (t_30 = sl_node_source(v_self, (v_span.f_file).f_raw), t_33 = v_part.f_start, sl_line_column(t_30, t_33, v_span.f_start));
(void)v_pos;
if ((v_self->f_config).f_json) {
{
sl_buf_append(v_dst, SL_BYTES("{\"role\":"));
sl_json_string(v_dst, v_role);
sl_json_detail(v_dst, SL_BYTES("message"), v_message);
sl_json_detail(v_dst, SL_BYTES("file"), v_part.f_path);
sl_driver_number(v_dst, SL_BYTES(",\"line\":"), v_pos.f_line);
sl_driver_number(v_dst, SL_BYTES(",\"column\":"), v_pos.f_column);
sl_driver_number(v_dst, SL_BYTES(",\"start\":"), (v_span.f_start).f_raw);
sl_driver_number(v_dst, SL_BYTES(",\"end\":"), (v_span.f_end).f_raw);
if ((t_119 = ((v_self->f_config).f_query).f_name, !equal(t_119, SL_BYTES("")))) {
(t_135 = (v_span.f_start).f_raw, sl_focus_diagnostic(v_self, v_dst, SL_BYTES("compile"), v_part, t_135, (v_span.f_end).f_raw));
} else {
if ((t_144 = v_part.f_path, !equal(t_144, SL_BYTES("")))) {
{
(t_158 = v_span.f_start, sl_focus_range(v_dst, SL_BYTES("file_span"), v_part, t_158, v_span.f_end));
}
}
}
sl_buf_append(v_dst, SL_BYTES("}"));
}
} else {
{
sl_buf_append(v_dst, SL_BYTES("\n"));
(t_184 = v_part.f_path, sl_note_position(v_dst, t_184, v_pos));
sl_buf_append(v_dst, SL_BYTES(": "));
sl_buf_append(v_dst, v_message);
}
}
}
}
static void sl_live_view_issue(Compiler * v_self, ty_Span v_here, size_t v_loan, ty_ViewOrigin v_origin, bool v_moving) {
(void)v_self;
(void)v_here;
(void)v_loan;
(void)v_origin;
(void)v_moving;
size_t t_42;
size_t t_47;
size_t t_75;
size_t t_120;
Bytes t_175;
size_t t_184;
Bytes t_194;
ty_ByteOffset t_198;
{
sl_select_source(v_self, (v_here.f_file).f_raw);
Bytes v_message = (v_moving ? SL_BYTES("cannot move an owner with a live view") : SL_BYTES("cannot mutate an owner with a live view"));
(void)v_message;
Buffer v_dst = (t_42 = (v_here.f_start).f_raw, t_47 = (v_here.f_end).f_raw, sl_begin_diagnostic(v_self, SL_BYTES("compile"), t_42, t_47, SL_BYTES("live_view"), v_message));
(void)v_dst;
ty_Span v_created = sl_source_span(v_self, v_origin.f_binding);
(void)v_created;
ty_Span v_used = sl_source_span(v_self, v_origin.f_last);
(void)v_used;
Bytes v_name = sl_original(v_self, (t_75 = (v_origin.f_binding).f_raw, sl_child(v_self, t_75, ((size_t)0))));
(void)v_name;
Bytes v_owner = sl_protected_place(v_self, v_loan);
(void)v_owner;
Bytes v_label = sl_join_bytes(SL_BYTES("view '"), sl_join_bytes(v_name, SL_BYTES("'")));
(void)v_label;
Bytes v_first = sl_join_bytes(v_label, sl_join_bytes(SL_BYTES(" borrows '"), sl_join_bytes(v_owner, SL_BYTES("' here"))));
(void)v_first;
bool v_later = (t_120 = (v_used.f_start).f_raw, (t_120>=(v_here.f_end).f_raw));
(void)v_later;
Bytes v_last = sl_join_bytes(v_label, (v_later ? SL_BYTES(" is used again here") : (v_origin.f_again ? SL_BYTES(" is used here in the same loop") : SL_BYTES(" is used here in the same statement"))));
(void)v_last;
Bytes v_hint = (v_later ? (v_moving ? SL_BYTES("Move the owner after the last use of the view.") : SL_BYTES("Write to the owner after the last use of the view.")) : (v_origin.f_again ? (v_moving ? SL_BYTES("Move the owner after the loop.") : SL_BYTES("Write to the owner after the loop, or create the view inside it.")) : SL_BYTES("Store what you need from the view in a local before this statement.")));
(void)v_hint;
if (((t_175 = v_self->f_diag_path, equal(t_175, SL_BYTES(""))) && (t_184 = (v_self->f_parts).len, (t_184==((size_t)0))))) {
{
ty_SourcePosition v_pos = (t_194 = v_self->f_diag_source, t_198 = sl_ByteOffset(((size_t)0)), sl_line_column(t_194, t_198, v_here.f_start));
(void)v_pos;
if ((v_self->f_config).f_json) {
{
sl_driver_number(v_dst, SL_BYTES(",\"line\":"), v_pos.f_line);
sl_driver_number(v_dst, SL_BYTES(",\"column\":"), v_pos.f_column);
}
} else {
{
sl_buf_append(v_dst, SL_BYTES(" at "));
sl_note_position(v_dst, SL_BYTES(""), v_pos);
}
}
}
}
if ((v_self->f_config).f_json) {
{
sl_json_detail(v_dst, SL_BYTES("actual"), sl_place_root(v_self, v_loan));
sl_json_detail(v_dst, SL_BYTES("owner"), v_owner);
sl_json_detail(v_dst, SL_BYTES("view"), v_name);
sl_json_detail(v_dst, SL_BYTES("help"), v_hint);
sl_buf_append(v_dst, SL_BYTES(",\"related\":["));
}
}
sl_borrow_note(v_self, v_dst, v_created, SL_BYTES("view_created"), v_first);
if ((v_self->f_config).f_json) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_borrow_note(v_self, v_dst, v_used, SL_BYTES("view_used"), v_last);
if ((v_self->f_config).f_json) {
sl_buf_append(v_dst, SL_BYTES("]"));
} else {
{
sl_buf_append(v_dst, SL_BYTES("\n"));
sl_buf_append(v_dst, v_hint);
}
}
sl_finish_diagnostic(v_self, v_dst);
}
}
static void sl_payload_issue(Compiler * v_self, size_t v_name, size_t v_label, size_t v_owner) {
(void)v_self;
(void)v_name;
(void)v_label;
(void)v_owner;
size_t t_151;
size_t t_202;
size_t t_206;
{
Bytes v_word = sl_original(v_self, v_name);
(void)v_word;
bool v_known = ((v_owner==((size_t)0)) || (!sl_is_kind(v_self, v_owner, sl_KArm())));
(void)v_known;
Buffer v_dst = sl_buffer();
(void)v_dst;
sl_buf_append(v_dst, sl_original(v_self, v_label));
sl_buf_append(v_dst, SL_BYTES("("));
sl_buf_append(v_dst, v_word);
sl_buf_append(v_dst, SL_BYTES(") would accept any payload. "));
if (v_known) {
{
sl_buf_append(v_dst, v_word);
sl_buf_append(v_dst, SL_BYTES(" is a case of "));
sl_buf_append(v_dst, ((v_owner==((size_t)0)) ? SL_BYTES("Result") : sl_original(v_self, sl_child(v_self, v_owner, ((size_t)0)))));
}
} else {
sl_buf_append(v_dst, SL_BYTES("A payload name cannot start with a capital letter"));
}
sl_buf_append(v_dst, SL_BYTES(". To test what is inside, write "));
sl_buf_append(v_dst, sl_original(v_self, v_label));
sl_buf_append(v_dst, SL_BYTES("(x) => match x { "));
if (v_known) {
{
sl_buf_append(v_dst, v_word);
if (((v_owner==((size_t)0)) || (t_151 = sl_arity(v_self, sl_child(v_self, v_owner, sl_case_index(v_self, v_owner, v_word))), (t_151==((size_t)2))))) {
{
sl_buf_append(v_dst, SL_BYTES("(y)"));
}
}
sl_buf_append(v_dst, SL_BYTES(" => "));
}
}
sl_buf_append(v_dst, SL_BYTES("... }"));
if (v_known) {
{
sl_buf_append(v_dst, SL_BYTES(". Otherwise choose another name"));
}
}
sl_select_source(v_self, sl_module_of(v_self, v_name));
sl_finish_diagnostic(v_self, (t_202 = sl_source_start(v_self, v_name), t_206 = sl_source_end(v_self, v_name), sl_begin_diagnostic(v_self, SL_BYTES("compile"), t_202, t_206, SL_BYTES("payload_name"), sl_buf_take_bytes(v_dst))));
}
}
static void sl_chain_issue(Compiler * v_self, size_t v_operand, Bytes v_op) {
(void)v_self;
(void)v_operand;
(void)v_op;
{
Buffer v_dst = sl_buffer();
(void)v_dst;
sl_buf_append(v_dst, v_op);
sl_buf_append(v_dst, SL_BYTES(" works on bits and binds tighter than a comparison, so this compares "));
sl_buf_append(v_dst, sl_original(v_self, v_operand));
sl_buf_append(v_dst, SL_BYTES(". "));
sl_buf_append(v_dst, SL_BYTES("Write "));
if (!equal(v_op, SL_BYTES("^"))) {
{
sl_buf_append(v_dst, v_op);
sl_buf_append(v_dst, v_op);
sl_buf_append(v_dst, SL_BYTES(" to join two conditions or "));
}
}
sl_buf_append(v_dst, SL_BYTES("("));
sl_buf_append(v_dst, sl_original(v_self, v_operand));
sl_buf_append(v_dst, SL_BYTES(") to keep this meaning"));
sl_grouping_issue(v_self, v_operand, sl_buf_take_bytes(v_dst));
}
}
static void sl_implication_issue(Compiler * v_self, size_t v_id, Bytes v_op) {
(void)v_self;
(void)v_id;
(void)v_op;
sl_grouping_issue(v_self, v_id, sl_join_bytes(v_op, SL_BYTES(" binds tighter than ==>, so the second ==> depends on both sides of it. Put each rule in parentheses or in a clause of its own")));
}
static void sl_grouping_issue(Compiler * v_self, size_t v_n, Bytes v_message) {
(void)v_self;
(void)v_n;
(void)v_message;
size_t t_25;
size_t t_29;
{
sl_select_source(v_self, sl_module_of(v_self, v_n));
sl_finish_diagnostic(v_self, (t_25 = sl_source_start(v_self, v_n), t_29 = sl_source_end(v_self, v_n), sl_begin_diagnostic(v_self, SL_BYTES("compile"), t_25, t_29, SL_BYTES("grouping"), v_message)));
}
}
static size_t sl_digest_add(size_t v_a, size_t v_b) {
(void)v_a;
(void)v_b;
size_t t_12;
return (t_12 = slop_int_usize_wrap_add(v_a, v_b), slop_int_usize_and(t_12, ((size_t)4294967295)));
}
static size_t sl_digest_rotate(size_t v_x, size_t v_bits) {
(void)v_x;
(void)v_bits;
size_t t_23;
size_t t_12;
return (t_23 = (t_12 = slop_int_usize_shr(v_x, (uint64_t)v_bits), slop_int_usize_or(t_12, slop_int_usize_shl(v_x, (uint64_t)sub(((size_t)32), v_bits)))), slop_int_usize_and(t_23, ((size_t)4294967295)));
}
static ty_DigestColumn sl_digest_mix(ty_DigestColumn v_v, Words v_block, Bytes v_row, size_t v_i) {
(void)v_v;
(void)v_block;
(void)v_row;
(void)v_i;
size_t t_24;
size_t t_43;
size_t t_59;
size_t t_54;
size_t t_72;
size_t t_68;
size_t t_81;
size_t t_94;
size_t t_90;
size_t t_106;
size_t t_118;
size_t t_143;
size_t t_140;
size_t v_x = sl_word_get(v_block, (t_24 = sl_widen(at(v_row, v_i)), slop_int_usize_and(t_24, ((size_t)15))));
(void)v_x;
size_t v_y = sl_word_get(v_block, (t_43 = sl_widen(at(v_row, add(v_i, ((size_t)1)))), slop_int_usize_and(t_43, ((size_t)15))));
(void)v_y;
size_t v_first = (t_59 = (t_54 = v_v.f_a, slop_int_usize_wrap_add(t_54, v_v.f_b)), sl_digest_add(t_59, v_x));
(void)v_first;
size_t v_lower = (t_72 = (t_68 = v_v.f_d, slop_int_usize_xor(t_68, v_first)), sl_digest_rotate(t_72, ((size_t)16)));
(void)v_lower;
size_t v_third = (t_81 = v_v.f_c, sl_digest_add(t_81, v_lower));
(void)v_third;
size_t v_upper = (t_94 = (t_90 = v_v.f_b, slop_int_usize_xor(t_90, v_third)), sl_digest_rotate(t_94, ((size_t)12)));
(void)v_upper;
size_t v_left = (t_106 = slop_int_usize_wrap_add(v_first, v_upper), sl_digest_add(t_106, v_y));
(void)v_left;
size_t v_bottom = (t_118 = slop_int_usize_xor(v_lower, v_left), sl_digest_rotate(t_118, ((size_t)8)));
(void)v_bottom;
size_t v_right = sl_digest_add(v_third, v_bottom);
(void)v_right;
return (t_143 = (t_140 = slop_int_usize_xor(v_upper, v_right), sl_digest_rotate(t_140, ((size_t)7))), sl_DigestColumn(v_left, t_143, v_right, v_bottom));
}
static Words sl_digest_iv(void) {
Words v_v = sl_words(((size_t)0));
(void)v_v;
sl_word_push(v_v, ((size_t)1779033703));
sl_word_push(v_v, ((size_t)3144134277));
sl_word_push(v_v, ((size_t)1013904242));
sl_word_push(v_v, ((size_t)2773480762));
sl_word_push(v_v, ((size_t)1359893119));
sl_word_push(v_v, ((size_t)2600822924));
sl_word_push(v_v, ((size_t)528734635));
sl_word_push(v_v, ((size_t)1541459225));
return v_v;
}
static ty_DigestColumn sl_digest_column(Words v_h, Words v_iv, size_t v_i, size_t v_flag) {
(void)v_h;
(void)v_iv;
(void)v_i;
(void)v_flag;
size_t t_17;
size_t t_26;
size_t t_32;
size_t t_41;
return (t_17 = sl_word_get(v_h, v_i), t_26 = sl_word_get(v_h, add(v_i, ((size_t)4))), t_32 = sl_word_get(v_iv, v_i), sl_DigestColumn(t_17, t_26, t_32, (t_41 = sl_word_get(v_iv, add(v_i, ((size_t)4))), slop_int_usize_xor(t_41, v_flag))));
}
static void sl_digest_store(Words v_h, size_t v_i, ty_DigestColumn v_v) {
(void)v_h;
(void)v_i;
(void)v_v;
size_t t_27;
size_t t_22;
size_t t_41;
size_t t_55;
size_t t_50;
{
sl_word_set(v_h, v_i, (t_27 = (t_22 = sl_word_get(v_h, v_i), slop_int_usize_xor(t_22, v_v.f_a)), slop_int_usize_xor(t_27, v_v.f_c)));
(t_41 = add(v_i, ((size_t)4)), sl_word_set(v_h, t_41, (t_55 = (t_50 = sl_word_get(v_h, add(v_i, ((size_t)4))), slop_int_usize_xor(t_50, v_v.f_b)), slop_int_usize_xor(t_55, v_v.f_d))));
}
}
static void sl_digest_block(Words v_h, Words v_iv, Words v_block, size_t v_low, size_t v_high, size_t v_last) {
(void)v_h;
(void)v_iv;
(void)v_block;
(void)v_low;
(void)v_high;
(void)v_last;
size_t t_77;
size_t t_83;
ty_DigestColumn t_152;
size_t t_142;
size_t t_145;
size_t t_148;
ty_DigestColumn t_176;
size_t t_166;
size_t t_169;
size_t t_172;
ty_DigestColumn t_200;
size_t t_190;
size_t t_193;
size_t t_196;
ty_DigestColumn t_224;
size_t t_214;
size_t t_217;
size_t t_220;
size_t t_237;
size_t t_240;
size_t t_243;
size_t t_253;
size_t t_256;
size_t t_259;
size_t t_269;
size_t t_272;
size_t t_275;
size_t t_285;
size_t t_288;
size_t t_291;
{
Bytes v_schedule = SL_BYTES("pabcdefghijklmnonjdhiomfalpbkgeckhlpebomjncfgaidgicamlknbfejdpohipegbdjonaklfhcmblfjpkhcdmgeonaileaonmdjpgfcibhkmkgnlaciepodhfbjfonikcphlbmgadjejbhdgfaeokinclmp");
(void)v_schedule;
ty_DigestColumn v_p = sl_digest_column(v_h, v_iv, ((size_t)0), v_low);
(void)v_p;
ty_DigestColumn v_q = sl_digest_column(v_h, v_iv, ((size_t)1), v_high);
(void)v_q;
ty_DigestColumn v_r = sl_digest_column(v_h, v_iv, ((size_t)2), v_last);
(void)v_r;
ty_DigestColumn v_s = sl_digest_column(v_h, v_iv, ((size_t)3), ((size_t)0));
(void)v_s;
{
size_t v_i = ((size_t)0);
size_t stop = ((size_t)10);
for (; v_i < stop; ++v_i) {
Bytes v_row = (t_77 = sl_mul(v_i, ((size_t)16)), slice(v_schedule, t_77, (t_83 = sl_mul(v_i, ((size_t)16)), add(t_83, ((size_t)16)))));
(void)v_row;
v_p = sl_digest_mix(v_p, v_block, v_row, ((size_t)0));
v_q = sl_digest_mix(v_q, v_block, v_row, ((size_t)2));
v_r = sl_digest_mix(v_r, v_block, v_row, ((size_t)4));
v_s = sl_digest_mix(v_s, v_block, v_row, ((size_t)6));
ty_DigestColumn v_e = (t_152 = (t_142 = v_p.f_a, t_145 = v_q.f_b, t_148 = v_r.f_c, sl_DigestColumn(t_142, t_145, t_148, v_s.f_d)), sl_digest_mix(t_152, v_block, v_row, ((size_t)8)));
(void)v_e;
ty_DigestColumn v_f = (t_176 = (t_166 = v_q.f_a, t_169 = v_r.f_b, t_172 = v_s.f_c, sl_DigestColumn(t_166, t_169, t_172, v_p.f_d)), sl_digest_mix(t_176, v_block, v_row, ((size_t)10)));
(void)v_f;
ty_DigestColumn v_g = (t_200 = (t_190 = v_r.f_a, t_193 = v_s.f_b, t_196 = v_p.f_c, sl_DigestColumn(t_190, t_193, t_196, v_q.f_d)), sl_digest_mix(t_200, v_block, v_row, ((size_t)12)));
(void)v_g;
ty_DigestColumn v_t = (t_224 = (t_214 = v_s.f_a, t_217 = v_p.f_b, t_220 = v_q.f_c, sl_DigestColumn(t_214, t_217, t_220, v_r.f_d)), sl_digest_mix(t_224, v_block, v_row, ((size_t)14)));
(void)v_t;
v_p = (t_237 = v_e.f_a, t_240 = v_t.f_b, t_243 = v_g.f_c, sl_DigestColumn(t_237, t_240, t_243, v_f.f_d));
v_q = (t_253 = v_f.f_a, t_256 = v_e.f_b, t_259 = v_t.f_c, sl_DigestColumn(t_253, t_256, t_259, v_g.f_d));
v_r = (t_269 = v_g.f_a, t_272 = v_f.f_b, t_275 = v_e.f_c, sl_DigestColumn(t_269, t_272, t_275, v_t.f_d));
v_s = (t_285 = v_t.f_a, t_288 = v_g.f_b, t_291 = v_f.f_c, sl_DigestColumn(t_285, t_288, t_291, v_e.f_d));
}}
sl_digest_store(v_h, ((size_t)0), v_p);
sl_digest_store(v_h, ((size_t)1), v_q);
sl_digest_store(v_h, ((size_t)2), v_r);
sl_digest_store(v_h, ((size_t)3), v_s);
}
}
static void sl_digest_load(Words v_block, Bytes v_src) {
(void)v_block;
(void)v_src;
size_t t_62;
size_t t_47;
size_t t_32;
size_t t_42;
size_t t_57;
size_t t_72;
{
{
size_t v_i = ((size_t)0);
size_t stop = ((size_t)16);
for (; v_i < stop; ++v_i) {
size_t v_j = sl_mul(((size_t)4), v_i);
(void)v_j;
sl_word_set(v_block, v_i, (t_62 = (t_47 = (t_32 = sl_widen(at(v_src, v_j)), slop_int_usize_or(t_32, (t_42 = sl_widen(at(v_src, add(v_j, ((size_t)1)))), slop_int_usize_shl(t_42, (uint64_t)((size_t)8))))), slop_int_usize_or(t_47, (t_57 = sl_widen(at(v_src, add(v_j, ((size_t)2)))), slop_int_usize_shl(t_57, (uint64_t)((size_t)16))))), slop_int_usize_or(t_62, (t_72 = sl_widen(at(v_src, add(v_j, ((size_t)3)))), slop_int_usize_shl(t_72, (uint64_t)((size_t)24))))));
}}
}
}
static Bytes sl_digest_hex(Words v_state) {
(void)v_state;
size_t t_41;
Buffer v_dst = sl_buffer();
(void)v_dst;
Bytes v_hex = SL_BYTES("0123456789abcdef");
(void)v_hex;
{
size_t v_i = ((size_t)0);
size_t stop = ((size_t)8);
for (; v_i < stop; ++v_i) {
size_t v_v = sl_word_get(v_state, v_i);
(void)v_v;
{
size_t v_j = ((size_t)0);
size_t stop = ((size_t)4);
for (; v_j < stop; ++v_j) {
sl_buf_push(v_dst, at(v_hex, (t_41 = sl_div(v_v, ((size_t)16)), sl_rem(t_41, ((size_t)16)))));
sl_buf_push(v_dst, at(v_hex, sl_rem(v_v, ((size_t)16))));
v_v = sl_div(v_v, ((size_t)256));
}}
}}
return sl_buf_take_bytes(v_dst);
}
static Bytes sl_focus_digest(Bytes v_src) {
(void)v_src;
size_t t_24;
size_t t_51;
size_t t_69;
size_t t_83;
size_t t_100;
size_t t_110;
size_t t_106;
size_t t_128;
size_t t_137;
size_t t_177;
size_t t_188;
size_t t_184;
Words v_iv = sl_digest_iv();
(void)v_iv;
Words v_h = sl_digest_iv();
(void)v_h;
sl_word_set(v_h, ((size_t)0), (t_24 = sl_word_get(v_h, ((size_t)0)), slop_int_usize_xor(t_24, ((size_t)16842784))));
Words v_block = sl_words(((size_t)16));
(void)v_block;
size_t v_full = ((v_src.len==((size_t)0)) ? ((size_t)0) : (t_51 = sub(v_src.len, ((size_t)1)), sl_div(t_51, ((size_t)64))));
(void)v_full;
{
size_t v_k = ((size_t)0);
size_t stop = v_full;
for (; v_k < stop; ++v_k) {
size_t v_end = (t_69 = sl_mul(v_k, ((size_t)64)), add(t_69, ((size_t)64)));
(void)v_end;
sl_digest_load(v_block, (t_83 = sl_mul(v_k, ((size_t)64)), slice(v_src, t_83, v_end)));
(t_100 = slop_int_usize_and(v_end, ((size_t)4294967295)), t_110 = (t_106 = sl_div(v_end, ((size_t)65536)), sl_div(t_106, ((size_t)65536))), sl_digest_block(v_h, v_iv, v_block, t_100, t_110, ((size_t)0)));
}}
Buffer v_tail = sl_buffer();
(void)v_tail;
sl_buf_append(v_tail, (t_128 = sl_mul(v_full, ((size_t)64)), slice(v_src, t_128, v_src.len)));
while (t_137 = sl_buf_size(v_tail), (t_137<((size_t)64))) {
size_t before = sub(((size_t)64), sl_buf_size(v_tail));
sl_buf_push(v_tail, ((size_t)0));
progress(((size_t)64), before, sl_buf_size(v_tail));
}
sl_digest_load(v_block, sl_buf_take_bytes(v_tail));
(t_177 = slop_int_usize_and(v_src.len, ((size_t)4294967295)), t_188 = (t_184 = sl_div(v_src.len, ((size_t)65536)), sl_div(t_184, ((size_t)65536))), sl_digest_block(v_h, v_iv, v_block, t_177, t_188, ((size_t)4294967295)));
return sl_digest_hex(v_h);
}
static void sl_usage(void) {
Bytes t_42;
Bytes t_50;
{
sl_err_bytes(SL_BYTES("usage: slopc [--json] [--index] [--compiler | --tree | --spans | --core] < source.slop\n"));
sl_err_bytes(SL_BYTES("       slopc --compiler --session < framed-sources\n"));
sl_err_bytes(SL_BYTES("       slopc --session --file PATH [--root DIR] [--std-root DIR] --overlay-stdin < framed-sources\n"));
sl_err_bytes(SL_BYTES("       slopc [--json] [--index] [--no-verify] --file PATH [--root DIR] [--std-root DIR] [--overlay-stdin]\n"));
sl_err_bytes(SL_BYTES("       slopc --module-map [--proof-tree] --json --no-verify --file PATH [--root DIR] [--std-root DIR]\n"));
sl_err_bytes(SL_BYTES("       slopc --symbols [--checked] [--json] [--file PATH [--root DIR] [--std-root DIR] [--overlay-stdin]]\n"));
sl_err_bytes(SL_BYTES("             [--no-verify] (with --checked and --file)\n"));
bool v_focus = false;
(void)v_focus;
{
size_t v_i = ((size_t)0);
size_t stop = sl_argc();
for (; v_i < stop; ++v_i) {
if (((t_42 = sl_arg(v_i), equal(t_42, SL_BYTES("--focus"))) || (t_50 = sl_arg(v_i), equal(t_50, SL_BYTES("--help"))))) {
{
v_focus = true;
}
}
}}
if (v_focus) {
{
sl_err_bytes(SL_BYTES("       slopc --focus NAME [--file PATH [--root DIR] [--std-root DIR] | --compiler | --core] [--json]\n"));
sl_err_bytes(SL_BYTES("             [--project DIR] (repository root: DIR/compiler sources, DIR/std/core.slop as core)\n"));
sl_err_bytes(SL_BYTES("             [--compact] [--callers | --with-callers] [--checked] [--at BYTE]\n"));
sl_err_bytes(SL_BYTES("             [--all-files] [--transitive] (caller queries)\n"));
sl_err_bytes(SL_BYTES("             [--matches] (list match sites for a tagged union)\n"));
sl_err_bytes(SL_BYTES("             [--add-case VARIANT [--bind NAME] [--arm EXPR] [--arm-at SITE EXPR] [--append-main CALL]]\n"));
sl_err_bytes(SL_BYTES("             [--body EXPR | --replace OLD NEW | --patch | --range START END TEXT]\n"));
sl_err_bytes(SL_BYTES("             [--against REVISION] [--emit-c] [--no-verify] (checked file views or edits)\n"));
sl_err_bytes(SL_BYTES("             [--import 'module.{name}'] [--preview] (file edits)\n"));
sl_err_bytes(SL_BYTES("             [--proof-input --json [--against REVISION]] (verifier input, needs --file)\n"));
sl_err_bytes(SL_BYTES("             [--proof-unit --json] (build input for main, needs --file)\n"));
sl_err_bytes(SL_BYTES("             [--proof-library --json] (build input without a main driver, needs --file)\n"));
}
}
sl_err_bytes(SL_BYTES("       native --file and --compiler builds accept --cache-dir DIR [--cache-stats]\n"));
sl_err_bytes(SL_BYTES("       ordinary programs accept --target native|wasm32-wasi\n"));
sl_stop_usage();
}
}
static void sl_check_option_value(size_t v_i) {
(void)v_i;
Bytes t_15;
Bytes t_25;
{
if ((((v_i>=sl_argc()) || (t_15 = sl_arg(v_i), equal(t_15, SL_BYTES("")))) || (t_25 = sl_arg(v_i), sl_starts_with(t_25, ((size_t)0), SL_BYTES("--"))))) {
{
sl_usage();
}
}
}
}
static Bytes sl_option_value(size_t v_i) {
(void)v_i;
sl_check_option_value(v_i);
return sl_arg(v_i);
}
static ty_Settings sl_read_options(void) {
size_t t_145;
Bytes t_656;
size_t t_780;
size_t t_777;
Bytes t_795;
size_t t_831;
size_t t_828;
Bytes t_846;
Bytes t_853;
Bytes t_1562;
Bytes t_1571;
bool t_1835;
bool t_2112;
bool t_2146;
bool t_2152;
bool t_2173;
bool t_2184;
bool t_2200;
bool t_2206;
bool t_2217;
Bytes v_mode = SL_BYTES("");
(void)v_mode;
Bytes v_target = SL_BYTES("");
(void)v_target;
Bytes v_file = SL_BYTES("");
(void)v_file;
Bytes v_root_dir = SL_BYTES("");
(void)v_root_dir;
Bytes v_std_root = SL_BYTES("");
(void)v_std_root;
bool v_json = false;
(void)v_json;
bool v_session = false;
(void)v_session;
Bytes v_directory = SL_BYTES("");
(void)v_directory;
bool v_stats = false;
(void)v_stats;
bool v_index = false;
(void)v_index;
bool v_symbols = false;
(void)v_symbols;
bool v_overlay = false;
(void)v_overlay;
Bytes v_name = SL_BYTES("");
(void)v_name;
Bytes v_project = SL_BYTES("");
(void)v_project;
bool v_callers = false;
(void)v_callers;
bool v_group = false;
(void)v_group;
bool v_compact = false;
(void)v_compact;
bool v_checked = false;
(void)v_checked;
bool v_matches = false;
(void)v_matches;
Bytes v_variant = SL_BYTES("");
(void)v_variant;
Bytes v_binding = SL_BYTES("");
(void)v_binding;
Bytes v_arm = SL_BYTES("");
(void)v_arm;
size_t v_overrides = ((size_t)0);
(void)v_overrides;
Bytes v_call = SL_BYTES("");
(void)v_call;
bool v_across = false;
(void)v_across;
bool v_transitive = false;
(void)v_transitive;
Bytes v_point = SL_BYTES("");
(void)v_point;
ty_FocusEdit v_edit = sl_NoEdit();
(void)v_edit;
Bytes v_against = SL_BYTES("");
(void)v_against;
bool v_emit = false;
(void)v_emit;
Bytes v_added = SL_BYTES("");
(void)v_added;
bool v_preview = false;
(void)v_preview;
bool v_proof = false;
(void)v_proof;
bool v_proof_unit = false;
(void)v_proof_unit;
bool v_proof_library = false;
(void)v_proof_library;
bool v_erase = false;
(void)v_erase;
bool v_mapped = false;
(void)v_mapped;
bool v_proof_tree = false;
(void)v_proof_tree;
size_t v_i = ((size_t)0);
(void)v_i;
while (v_i<sl_argc()) {
size_t before = (t_145 = sl_argc(), sub(t_145, v_i));
Bytes v_opt = sl_arg(v_i);
(void)v_opt;
v_i = add(v_i, ((size_t)1));
if (((!v_json) && equal(v_opt, SL_BYTES("--json")))) {
{
v_json = true;
}
} else {
if ((equal(v_directory, SL_BYTES("")) && equal(v_opt, SL_BYTES("--cache-dir")))) {
{
v_directory = sl_option_value(v_i);
v_i = add(v_i, ((size_t)1));
}
} else {
if (((!v_stats) && equal(v_opt, SL_BYTES("--cache-stats")))) {
{
v_stats = true;
}
} else {
if (((!v_session) && equal(v_opt, SL_BYTES("--session")))) {
{
v_session = true;
}
} else {
if (((!v_index) && equal(v_opt, SL_BYTES("--index")))) {
{
v_index = true;
}
} else {
if (((!v_symbols) && equal(v_opt, SL_BYTES("--symbols")))) {
{
v_symbols = true;
}
} else {
if (((!v_overlay) && equal(v_opt, SL_BYTES("--overlay-stdin")))) {
{
v_overlay = true;
}
} else {
if ((((!v_callers) && (!v_group)) && equal(v_opt, SL_BYTES("--callers")))) {
{
v_callers = true;
}
} else {
if ((((!v_group) && (!v_callers)) && equal(v_opt, SL_BYTES("--with-callers")))) {
{
v_group = true;
}
} else {
if (((!v_compact) && equal(v_opt, SL_BYTES("--compact")))) {
{
v_compact = true;
}
} else {
if (((!v_checked) && equal(v_opt, SL_BYTES("--checked")))) {
{
v_checked = true;
}
} else {
if (((!v_across) && equal(v_opt, SL_BYTES("--all-files")))) {
{
v_across = true;
}
} else {
if (((!v_transitive) && equal(v_opt, SL_BYTES("--transitive")))) {
{
v_transitive = true;
}
} else {
if (((!v_matches) && equal(v_opt, SL_BYTES("--matches")))) {
{
v_matches = true;
}
} else {
if ((equal(v_variant, SL_BYTES("")) && equal(v_opt, SL_BYTES("--add-case")))) {
{
v_variant = sl_option_value(v_i);
v_i = add(v_i, ((size_t)1));
}
} else {
if ((equal(v_binding, SL_BYTES("")) && equal(v_opt, SL_BYTES("--bind")))) {
{
v_binding = sl_option_value(v_i);
v_i = add(v_i, ((size_t)1));
}
} else {
if ((equal(v_arm, SL_BYTES("")) && equal(v_opt, SL_BYTES("--arm")))) {
{
v_arm = sl_option_value(v_i);
v_i = add(v_i, ((size_t)1));
}
} else {
if (equal(v_opt, SL_BYTES("--arm-at"))) {
{
sl_check_option_value(v_i);
sl_check_option_value(add(v_i, ((size_t)1)));
v_overrides = add(v_overrides, ((size_t)1));
v_i = add(v_i, ((size_t)2));
}
} else {
if ((equal(v_call, SL_BYTES("")) && equal(v_opt, SL_BYTES("--append-main")))) {
{
v_call = sl_option_value(v_i);
v_i = add(v_i, ((size_t)1));
}
} else {
if (((!v_emit) && equal(v_opt, SL_BYTES("--emit-c")))) {
{
v_emit = true;
}
} else {
if (((!v_preview) && equal(v_opt, SL_BYTES("--preview")))) {
{
v_preview = true;
}
} else {
if (((!v_erase) && equal(v_opt, SL_BYTES("--no-verify")))) {
{
v_erase = true;
}
} else {
if (((!v_mapped) && equal(v_opt, SL_BYTES("--module-map")))) {
{
v_mapped = true;
}
} else {
if (((!v_proof_tree) && equal(v_opt, SL_BYTES("--proof-tree")))) {
{
v_proof_tree = true;
}
} else {
if (((!v_proof) && equal(v_opt, SL_BYTES("--proof-input")))) {
{
v_proof = true;
}
} else {
if (((!v_proof) && (equal(v_opt, SL_BYTES("--proof-unit")) || equal(v_opt, SL_BYTES("--proof-library"))))) {
{
v_proof = true;
v_proof_unit = true;
v_proof_library = equal(v_opt, SL_BYTES("--proof-library"));
}
} else {
if ((equal(v_added, SL_BYTES("")) && equal(v_opt, SL_BYTES("--import")))) {
{
v_added = sl_join_bytes(SL_BYTES("use "), (t_656 = sl_option_value(v_i), sl_join_bytes(t_656, SL_BYTES("\n"))));
v_i = add(v_i, ((size_t)1));
}
} else {
if ((equal(v_point, SL_BYTES("")) && equal(v_opt, SL_BYTES("--at")))) {
{
v_point = sl_option_value(v_i);
v_i = add(v_i, ((size_t)1));
}
} else {
if ((equal(v_against, SL_BYTES("")) && equal(v_opt, SL_BYTES("--against")))) {
{
v_against = sl_option_value(v_i);
v_i = add(v_i, ((size_t)1));
}
} else {
if (((eq_FocusEdit(v_edit, sl_NoEdit())) && equal(v_opt, SL_BYTES("--body")))) {
{
if (v_i==sl_argc()) {
{
sl_usage();
}
}
v_edit = sl_NewBody(sl_arg(v_i));
v_i = add(v_i, ((size_t)1));
}
} else {
if (((eq_FocusEdit(v_edit, sl_NoEdit())) && equal(v_opt, SL_BYTES("--replace")))) {
{
if (t_780 = (t_777 = sl_argc(), sub(t_777, v_i)), (t_780<((size_t)2))) {
{
sl_usage();
}
}
v_edit = sl_LiteralEdit((t_795 = sl_arg(v_i), sl_TextPair(t_795, sl_arg(add(v_i, ((size_t)1))))));
v_i = add(v_i, ((size_t)2));
}
} else {
if (((eq_FocusEdit(v_edit, sl_NoEdit())) && equal(v_opt, SL_BYTES("--range")))) {
{
if (t_831 = (t_828 = sl_argc(), sub(t_828, v_i)), (t_831<((size_t)3))) {
{
sl_usage();
}
}
v_edit = sl_ByteEdit((t_846 = sl_arg(v_i), t_853 = sl_arg(add(v_i, ((size_t)1))), sl_RangeChange(t_846, t_853, sl_arg(add(v_i, ((size_t)2))))));
v_i = add(v_i, ((size_t)3));
}
} else {
if (((eq_FocusEdit(v_edit, sl_NoEdit())) && equal(v_opt, SL_BYTES("--patch")))) {
{
v_edit = sl_PatchInput();
}
} else {
if ((equal(v_name, SL_BYTES("")) && equal(v_opt, SL_BYTES("--focus")))) {
{
v_name = sl_option_value(v_i);
v_i = add(v_i, ((size_t)1));
}
} else {
if ((equal(v_project, SL_BYTES("")) && equal(v_opt, SL_BYTES("--project")))) {
{
v_project = sl_option_value(v_i);
v_i = add(v_i, ((size_t)1));
}
} else {
if ((equal(v_mode, SL_BYTES("")) && (((equal(v_opt, SL_BYTES("--compiler")) || equal(v_opt, SL_BYTES("--tree"))) || equal(v_opt, SL_BYTES("--spans"))) || equal(v_opt, SL_BYTES("--core"))))) {
{
v_mode = v_opt;
}
} else {
if ((equal(v_target, SL_BYTES("")) && equal(v_opt, SL_BYTES("--target")))) {
{
v_target = sl_option_value(v_i);
if ((!equal(v_target, SL_BYTES("native")) && !equal(v_target, SL_BYTES("wasm32-wasi")))) {
{
sl_usage();
}
}
v_i = add(v_i, ((size_t)1));
}
} else {
if ((equal(v_file, SL_BYTES("")) && equal(v_opt, SL_BYTES("--file")))) {
{
v_file = sl_option_value(v_i);
v_i = add(v_i, ((size_t)1));
}
} else {
if ((equal(v_root_dir, SL_BYTES("")) && equal(v_opt, SL_BYTES("--root")))) {
{
v_root_dir = sl_option_value(v_i);
v_i = add(v_i, ((size_t)1));
}
} else {
if ((equal(v_std_root, SL_BYTES("")) && equal(v_opt, SL_BYTES("--std-root")))) {
{
v_std_root = sl_option_value(v_i);
v_i = add(v_i, ((size_t)1));
}
} else {
sl_usage();
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
require((t_145 = sl_argc(), sub(t_145, v_i)) < before, "loop measure did not decrease");
}
if (!equal(v_point, SL_BYTES(""))) {
{
if (((v_compact || v_group) || v_callers)) {
{
sl_usage();
}
}
v_checked = true;
}
}
if ((v_matches && (((((equal(v_name, SL_BYTES("")) || (!eq_FocusEdit(v_edit, sl_NoEdit()))) || v_checked) || v_callers) || v_group) || v_compact))) {
{
sl_usage();
}
}
if (!equal(v_variant, SL_BYTES(""))) {
{
if ((((((((((((equal(v_name, SL_BYTES("")) || equal(v_file, SL_BYTES(""))) || (!eq_FocusEdit(v_edit, sl_NoEdit()))) || v_overlay) || !equal(v_target, SL_BYTES(""))) || v_compact) || v_checked) || v_group) || v_callers) || v_proof) || !equal(v_added, SL_BYTES(""))) || (v_preview && v_emit))) {
{
sl_usage();
}
}
v_matches = true;
}
} else {
if ((((!equal(v_arm, SL_BYTES("")) || !equal(v_binding, SL_BYTES(""))) || !equal(v_call, SL_BYTES(""))) || (v_overrides!=((size_t)0)))) {
sl_usage();
} else {
if (eq_FocusEdit(v_edit, sl_NoEdit())) {
{
if ((v_emit || (!equal(v_against, SL_BYTES("")) && (!v_proof)))) {
{
sl_usage();
}
}
}
} else {
{
if (((((equal(v_name, SL_BYTES("")) || v_callers) || v_group) || v_compact) || v_checked)) {
{
sl_usage();
}
}
if ((((eq_FocusEdit(v_edit, sl_PatchInput())) || (eq_FocusEdit(v_edit, sl_NewBody(SL_BYTES("-"))))) && (v_overlay || (equal(v_file, SL_BYTES("")) && (equal(v_project, SL_BYTES("")) || equal(v_mode, SL_BYTES("--core"))))))) {
{
sl_usage();
}
}
}
}
}
}
if ((v_symbols && ((((((!equal(v_name, SL_BYTES("")) || v_index) || v_session) || !equal(v_mode, SL_BYTES(""))) || !equal(v_point, SL_BYTES(""))) || !equal(v_directory, SL_BYTES(""))) || !equal(v_target, SL_BYTES(""))))) {
{
sl_usage();
}
}
if (equal(v_name, SL_BYTES(""))) {
{
if (((((!equal(v_project, SL_BYTES("")) || v_group) || v_callers) || v_compact) || (v_checked && (!v_symbols)))) {
{
sl_usage();
}
}
}
} else {
{
if (((((v_index || v_session) || equal(v_mode, SL_BYTES("--tree"))) || equal(v_mode, SL_BYTES("--spans"))) || (v_callers && v_compact))) {
{
sl_usage();
}
}
if (((!equal(v_project, SL_BYTES("")) && equal(v_mode, SL_BYTES(""))) && equal(v_file, SL_BYTES("")))) {
{
v_mode = SL_BYTES("--compiler");
}
}
}
}
bool v_compiler = equal(v_mode, SL_BYTES("--compiler"));
(void)v_compiler;
bool v_core_file = (((!equal(v_project, SL_BYTES("")) && !equal(v_file, SL_BYTES(""))) && (t_1562 = sl_real_path(v_file), !equal(t_1562, SL_BYTES("")))) && (t_1571 = sl_real_path(v_file), equal(t_1571, sl_real_path(sl_join_bytes(v_project, SL_BYTES("/std/core.slop"))))));
(void)v_core_file;
if ((!equal(v_variant, SL_BYTES("")) && v_core_file)) {
{
sl_usage();
}
}
if (v_erase) {
{
if ((((((equal(v_file, SL_BYTES("")) || v_core_file) || v_proof) || (v_symbols && (!v_checked))) || v_session) || !equal(v_mode, SL_BYTES("")))) {
{
sl_usage();
}
}
if ((!equal(v_name, SL_BYTES("")) && (((((((!v_checked) && (eq_FocusEdit(v_edit, sl_NoEdit()))) || !equal(v_added, SL_BYTES(""))) || v_preview) || v_across) || v_transitive) || v_matches))) {
{
sl_usage();
}
}
}
}
if ((v_mapped && ((((((((!v_erase) || (!v_json)) || v_symbols) || v_index) || !equal(v_name, SL_BYTES(""))) || v_overlay) || !equal(v_directory, SL_BYTES(""))) || v_session))) {
{
sl_usage();
}
}
if ((v_proof_tree && (!v_mapped))) {
{
sl_usage();
}
}
if (((!equal(v_added, SL_BYTES("")) || (v_preview && equal(v_variant, SL_BYTES("")))) || v_proof)) {
{
if (((((((((equal(v_name, SL_BYTES("")) || equal(v_file, SL_BYTES(""))) || v_core_file) || (!equal(v_target, SL_BYTES("")) && (!v_proof_unit))) || v_overlay) || v_callers) || v_group) || v_matches) || !equal(v_point, SL_BYTES("")))) {
{
sl_usage();
}
}
if ((v_preview && ((eq_FocusEdit(v_edit, sl_NoEdit())) || v_emit))) {
{
sl_usage();
}
}
if ((v_proof && ((((!v_json) || v_emit) || v_checked) || v_compact))) {
{
sl_usage();
}
}
if ((v_proof_unit && ((((t_1835 = equal(v_name, SL_BYTES("main")), (t_1835==v_proof_library)) || (!eq_FocusEdit(v_edit, sl_NoEdit()))) || !equal(v_added, SL_BYTES(""))) || !equal(v_against, SL_BYTES(""))))) {
{
sl_usage();
}
}
}
}
if (((v_across || v_transitive) && ((((equal(v_file, SL_BYTES("")) && equal(v_project, SL_BYTES(""))) || v_core_file) || equal(v_mode, SL_BYTES("--core"))) || (!(v_callers || v_group))))) {
{
sl_usage();
}
}
bool v_tree = equal(v_mode, SL_BYTES("--tree"));
(void)v_tree;
bool v_spans = equal(v_mode, SL_BYTES("--spans"));
(void)v_spans;
if (!equal(v_file, SL_BYTES(""))) {
{
if (!equal(v_mode, SL_BYTES(""))) {
{
sl_usage();
}
}
}
} else {
if (((!equal(v_root_dir, SL_BYTES("")) || !equal(v_std_root, SL_BYTES(""))) || v_overlay)) {
{
sl_usage();
}
}
}
if ((v_index && ((v_tree || v_spans) || equal(v_mode, SL_BYTES("--core"))))) {
{
sl_usage();
}
}
if ((!equal(v_target, SL_BYTES("")) && (!equal(v_mode, SL_BYTES("")) || v_core_file))) {
{
sl_usage();
}
}
if ((v_session && ((!equal(v_target, SL_BYTES("")) || v_index) || (!(v_compiler || v_overlay))))) {
{
sl_usage();
}
}
if ((v_stats && equal(v_directory, SL_BYTES("")))) {
{
sl_usage();
}
}
if ((!equal(v_directory, SL_BYTES("")) && ((((v_session || v_index) || !equal(v_name, SL_BYTES(""))) || equal(v_target, SL_BYTES("wasm32-wasi"))) || ((!v_compiler) && equal(v_file, SL_BYTES("")))))) {
{
sl_usage();
}
}
ty_CaseOptions v_cases = sl_CaseOptions(v_variant, v_binding, v_arm, v_overrides, v_call);
(void)v_cases;
ty_FocusOptions v_query = (t_2112 = (v_across || v_transitive), sl_FocusOptions(v_name, v_project, v_callers, v_group, v_compact, v_checked, v_matches, t_2112, v_transitive, v_point, v_edit, v_against, v_emit, v_added, v_preview, v_proof, v_proof_unit, v_cases));
(void)v_query;
return (t_2146 = (equal(v_mode, SL_BYTES("--core")) || v_core_file), t_2152 = equal(v_target, SL_BYTES("wasm32-wasi")), t_2173 = (((((v_index || v_checked) || v_preview) || v_proof) || v_proof_tree) || !equal(v_added, SL_BYTES(""))), t_2184 = (v_json || v_session), t_2200 = !equal(v_file, SL_BYTES("")), t_2206 = !equal(v_root_dir, SL_BYTES("")), t_2217 = (v_mapped || v_proof_unit), sl_Settings(v_compiler, t_2146, t_2152, t_2173, v_spans, v_symbols, v_tree, t_2184, v_session, v_overlay, v_file, v_root_dir, v_std_root, t_2200, t_2206, v_directory, v_stats, v_erase, t_2217, v_proof_tree, v_query));
}
static void sl_driver_number(Buffer v_dst, Bytes v_prefix, size_t v_value) {
(void)v_dst;
(void)v_prefix;
(void)v_value;
{
sl_buf_append(v_dst, v_prefix);
sl_buf_append(v_dst, sl_number_text(v_value));
}
}
static void sl_write_spans(const Compiler * v_self) {
(void)v_self;
{
Buffer v_dst = sl_buffer();
(void)v_dst;
size_t v_program = sl_root(v_self);
(void)v_program;
sl_buf_append(v_dst, SL_BYTES("["));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_id = sl_child(v_self, v_program, v_i);
(void)v_id;
size_t v_name = sl_child(v_self, v_id, ((size_t)0));
(void)v_name;
if (v_i>((size_t)0)) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_buf_append(v_dst, SL_BYTES("["));
sl_json_string(v_dst, sl_tag(v_self, v_id));
sl_driver_number(v_dst, SL_BYTES(","), sl_outer_start(v_self, v_id));
sl_driver_number(v_dst, SL_BYTES(","), sl_source_start(v_self, v_id));
sl_driver_number(v_dst, SL_BYTES(","), sl_source_end(v_self, v_id));
sl_driver_number(v_dst, SL_BYTES(","), sl_source_start(v_self, v_name));
sl_driver_number(v_dst, SL_BYTES(","), sl_source_end(v_self, v_name));
sl_buf_append(v_dst, SL_BYTES("]"));
}}
sl_buf_append(v_dst, SL_BYTES("]\n"));
sl_buf_write(v_dst);
}
}
static void sl_index_effects(Buffer v_dst, size_t v_bits) {
(void)v_dst;
(void)v_bits;
{
sl_buf_append(v_dst, SL_BYTES("["));
bool v_first = true;
(void)v_first;
size_t v_bit = ((size_t)1);
(void)v_bit;
while (v_bit<((size_t)512)) {
size_t before = sub(((size_t)512), v_bit);
if (sl_has_effect(v_bits, v_bit)) {
{
if ((!v_first)) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_json_string(v_dst, sl_effect_name(v_bit));
v_first = false;
}
}
v_bit = sl_mul(v_bit, ((size_t)2));
progress(((size_t)512), before, v_bit);
}
sl_buf_append(v_dst, SL_BYTES("]"));
}
}
static void sl_write_index(const Compiler * v_self) {
(void)v_self;
size_t t_38;
size_t t_64;
size_t t_139;
{
Buffer v_dst = sl_buffer();
(void)v_dst;
sl_buf_append(v_dst, SL_BYTES("["));
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_definitions).len;
for (; v_i < stop; ++v_i) {
ty_Definition v_d = SL_VEC_AT(ty_Definition, v_self->f_definitions, (v_i));
(void)v_d;
size_t v_name = (t_38 = (v_d.f_node).f_raw, sl_child(v_self, t_38, ((size_t)0)));
(void)v_name;
if (v_i>((size_t)0)) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_buf_append(v_dst, SL_BYTES("{\"file\":"));
if (t_64 = sl_module_count(v_self), (t_64>((size_t)0))) {
{
size_t v_file = sl_module_of(v_self, (v_d.f_node).f_raw);
(void)v_file;
sl_json_string(v_dst, (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_path);
}
} else {
sl_buf_append(v_dst, SL_BYTES("null"));
}
sl_buf_append(v_dst, SL_BYTES(",\"name\":"));
if (sl_lambda_function(v_self, (v_d.f_node).f_raw)) {
{
sl_json_string(v_dst, SL_BYTES("lambda"));
sl_buf_append(v_dst, SL_BYTES(",\"lambda\":true"));
}
} else {
sl_json_string(v_dst, sl_original(v_self, v_name));
}
if (t_139 = sl_template_of(v_self, (v_d.f_node).f_raw), (t_139!=((size_t)0))) {
{
sl_buf_append(v_dst, SL_BYTES(",\"specialization\":"));
sl_json_string(v_dst, sl_display_name(v_self, sl_text(v_self, v_name)));
}
}
sl_driver_number(v_dst, SL_BYTES(",\"start\":"), sl_source_start(v_self, (v_d.f_node).f_raw));
sl_driver_number(v_dst, SL_BYTES(",\"end\":"), sl_source_end(v_self, (v_d.f_node).f_raw));
sl_driver_number(v_dst, SL_BYTES(",\"c_start\":"), (v_d.f_start).f_raw);
sl_driver_number(v_dst, SL_BYTES(",\"c_end\":"), (v_d.f_end).f_raw);
sl_buf_append(v_dst, SL_BYTES(",\"effects\":"));
if (sl_compiler_mode(v_self)) {
sl_buf_append(v_dst, SL_BYTES("null"));
} else {
sl_index_effects(v_dst, sl_number_of(v_self, (v_d.f_node).f_raw));
}
sl_buf_append(v_dst, SL_BYTES("}"));
}}
sl_buf_append(v_dst, SL_BYTES("]\n"));
sl_buf_write(v_dst);
}
}
static void sl_session_header(const Compiler * v_self) {
(void)v_self;
size_t t_37;
size_t t_98;
{
size_t v_specializations = ((size_t)0);
(void)v_specializations;
size_t v_lambdas = ((size_t)0);
(void)v_lambdas;
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_definitions).len;
for (; v_i < stop; ++v_i) {
size_t v_d = ((SL_VEC_AT(ty_Definition, v_self->f_definitions, (v_i))).f_node).f_raw;
(void)v_d;
if (t_37 = sl_template_of(v_self, v_d), (t_37!=((size_t)0))) {
{
v_specializations = SL_NEXT_PROVEN(v_specializations, ((size_t)1));
}
} else {
if (sl_lambda_function(v_self, v_d)) {
{
v_lambdas = SL_NEXT_PROVEN(v_lambdas, ((size_t)1));
}
}
}
}}
Buffer v_dst = sl_buffer();
(void)v_dst;
sl_driver_number(v_dst, SL_BYTES("{\"bytes\":"), sl_buf_size(v_self->f_output));
sl_driver_number(v_dst, SL_BYTES(",\"reused\":"), v_self->f_reused);
sl_driver_number(v_dst, SL_BYTES(",\"checked\":"), (t_98 = (v_self->f_definitions).len, sub(t_98, v_self->f_reused)));
if (v_specializations>((size_t)0)) {
{
sl_driver_number(v_dst, SL_BYTES(",\"specializations\":"), v_specializations);
}
}
if (v_lambdas>((size_t)0)) {
{
sl_driver_number(v_dst, SL_BYTES(",\"lambdas\":"), v_lambdas);
}
}
sl_buf_append(v_dst, SL_BYTES("}\n"));
sl_buf_write(v_dst);
}
}
static void sl_dispatch_request(Compiler * v_self) {
(void)v_self;
Bytes t_30;
{
if (((!sl_compiler_mode(v_self)) && (!sl_core_mode(v_self)))) {
{
sl_library_services(v_self);
}
}
if ((v_self->f_config).f_symbols) {
sl_focus_symbols(v_self);
} else {
if ((t_30 = ((v_self->f_config).f_query).f_name, !equal(t_30, SL_BYTES("")))) {
sl_focus_request(v_self);
} else {
if ((v_self->f_config).f_module_map) {
sl_mapped_program(v_self);
} else {
sl_translate_unit(v_self);
}
}
}
}
}
static void sl_run_request(Compiler * v_self) {
(void)v_self;
Bytes t_76;
Bytes t_132;
Bytes t_165;
{
ty_FocusOptions v_query = (v_self->f_config).f_query;
(void)v_query;
bool v_raw = (v_self->f_disk_enabled && sl_compiler_mode(v_self));
(void)v_raw;
if (v_raw) {
{
{
Bytes value = sl_input_bytes();
v_self->f_source = value;
}
sl_disk_start(v_self, false);
if ((!v_self->f_disk_hit)) {
{
sl_parse_source(v_self, v_self->f_source);
sl_no_imports(v_self);
}
}
}
} else {
if (((v_self->f_config).f_has_file && sl_core_mode(v_self))) {
sl_load_core_file(v_self);
} else {
if ((v_self->f_config).f_has_file) {
{
sl_load_entry(v_self);
if ((!v_self->f_disk_hit)) {
{
sl_load_imports(v_self);
}
}
}
} else {
if ((sl_compiler_mode(v_self) && (t_76 = v_query.f_project, !equal(t_76, SL_BYTES(""))))) {
sl_focus_sources(v_self);
} else {
sl_parse_stdin_unit(v_self);
}
}
}
}
if ((v_self->f_config).f_spans) {
sl_write_spans(v_self);
} else {
if ((!(v_self->f_config).f_tree)) {
{
if (((v_self->f_disk_enabled && (!v_self->f_disk_hit)) && (!v_raw))) {
{
sl_disk_start(v_self, false);
}
}
if ((!v_self->f_disk_hit)) {
{
{
WordMap value = sl_word_map();
v_self->f_signature_ids = value;
}
if (((t_132 = v_query.f_name, equal(t_132, SL_BYTES(""))) && (!(v_self->f_config).f_symbols))) {
{
{
SlopVec value = sl_collect_templates(v_self);
slop_vec_drop(&v_self->f_templates);
v_self->f_templates = value;
}
}
}
sl_compile(v_self);
if (v_self->f_disk_enabled) {
{
sl_disk_finish(v_self);
}
}
}
}
if ((((t_165 = v_query.f_name, equal(t_165, SL_BYTES(""))) && (!(v_self->f_config).f_symbols)) && (!(v_self->f_config).f_module_map))) {
{
if ((v_self->f_config).f_index) {
sl_write_index(v_self);
} else {
{
if ((v_self->f_config).f_session) {
{
sl_session_header(v_self);
}
}
sl_buf_write(v_self->f_output);
}
}
}
}
}
}
}
}
}
static ty_EffectWitness sl_call_witness(const Compiler * v_self, size_t v_call, size_t v_bit, bool v_fixed) {
(void)v_self;
(void)v_call;
(void)v_bit;
(void)v_fixed;
size_t t_69;
size_t t_98;
size_t t_118;
size_t t_132;
size_t t_143;
size_t t_176;
size_t t_205;
size_t t_223;
size_t t_271;
size_t v_site = sl_child(v_self, v_call, ((size_t)0));
(void)v_site;
size_t v_target = sl_number_of(v_self, v_site);
(void)v_target;
ty_EffectWitness v_none = sl_EffectWitness(((size_t)0), ((size_t)0), ((size_t)0));
(void)v_none;
ty_EffectWitness v_local = sl_EffectWitness(v_site, ((size_t)0), ((size_t)0));
(void)v_local;
bool v_fold = sl_parallel_fold(sl_text(v_self, v_site));
(void)v_fold;
ty_EffectWitness v_result = v_none;
(void)v_result;
if (v_target==((size_t)0)) {
{
if ((t_69 = sl_primitive_effects(v_self, v_site), sl_has_effect(t_69, v_bit))) {
{
v_result = v_local;
}
}
}
} else {
if (sl_is_kind(v_self, v_target, sl_KCallback())) {
{
if ((((!v_fixed) || sl_static_callback(v_self, v_target)) && (t_98 = sl_bound_effects(v_self, v_target), sl_has_effect(t_98, v_bit)))) {
{
v_result = v_local;
}
}
}
} else {
if ((v_fold && (t_118 = sl_fold_effects(sl_text(v_self, v_site)), sl_has_effect(t_118, v_bit)))) {
{
v_result = v_local;
}
} else {
if (((t_132 = sl_fixed_effects(v_self, v_target), sl_has_effect(t_132, v_bit)) && (t_143 = sl_number_of(v_self, sl_child(v_self, v_target, ((size_t)1))), (t_143!=((size_t)0))))) {
{
v_result = sl_EffectWitness(v_site, v_target, (v_fold ? sl_child(v_self, v_target, ((size_t)0)) : ((size_t)0)));
}
} else {
{
if (((!v_fold) && (t_176 = (v_self->f_effects).len, (t_176!=((size_t)0))))) {
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_call);
for (; v_i < stop; ++v_i) {
size_t v_arg = sl_child(v_self, v_call, v_i);
(void)v_arg;
size_t v_cb = sl_invoked_callback(v_self, v_arg);
(void)v_cb;
if ((((t_205 = v_result.f_site, (t_205==((size_t)0))) && (v_cb!=((size_t)0))) && (t_223 = sl_provider_effects(v_self, v_arg, v_cb), sl_has_effect(t_223, v_bit)))) {
{
size_t v_name = sl_child(v_self, v_arg, ((size_t)0));
(void)v_name;
size_t v_provider = sl_number_of(v_self, v_name);
(void)v_provider;
if (v_provider==((size_t)0)) {
{
if ((!v_fixed)) {
{
v_result = sl_EffectWitness(v_site, ((size_t)0), v_name);
}
}
}
} else {
if (t_271 = sl_number_of(v_self, sl_child(v_self, v_provider, ((size_t)1))), (t_271!=((size_t)0))) {
{
v_result = sl_EffectWitness(v_site, v_provider, v_name);
}
}
}
}
}
}}
}
}
}
}
}
}
}
return v_result;
}
static ty_EffectWitness sl_find_effect(const Compiler * v_self, size_t v_id, size_t v_bit, bool v_fixed) {
(void)v_self;
(void)v_id;
(void)v_bit;
(void)v_fixed;
size_t t_45;
size_t t_56;
size_t t_97;
size_t t_117;
ty_EffectWitness v_found = (((v_bit==((size_t)4)) && sl_is_kind(v_self, v_id, sl_KScratch())) ? sl_EffectWitness(v_id, ((size_t)0), ((size_t)0)) : ((sl_is_kind(v_self, v_id, sl_KMethod()) && (t_45 = sl_method_effects(v_self, v_id), sl_has_effect(t_45, v_bit))) ? (t_56 = sl_child(v_self, v_id, ((size_t)1)), sl_EffectWitness(t_56, ((size_t)0), ((size_t)0))) : (sl_is_kind(v_self, v_id, sl_KCall()) ? sl_call_witness(v_self, v_id, v_bit, v_fixed) : sl_EffectWitness(((size_t)0), ((size_t)0), ((size_t)0)))));
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
if (((t_97 = v_found.f_site, (t_97==((size_t)0))) && (!sl_proof_only(sl_node_kind(v_self, v_id))))) {
{
v_found = (t_117 = sl_child(v_self, v_id, v_i), sl_find_effect(v_self, t_117, v_bit, v_fixed));
}
}
}}
return v_found;
}
static void sl_trace_effect(Compiler * v_self, size_t v_d, size_t v_bit) {
(void)v_self;
(void)v_d;
(void)v_bit;
size_t t_51;
size_t t_87;
size_t t_97;
size_t t_123;
Bytes t_135;
size_t t_143;
size_t t_192;
size_t t_188;
size_t t_199;
{
size_t v_program = sl_root(v_self);
(void)v_program;
Words v_targets = sl_words((v_self->f_nodes).len);
(void)v_targets;
Words v_providers = sl_words((v_self->f_nodes).len);
(void)v_providers;
size_t v_remaining = sl_arity(v_self, v_program);
(void)v_remaining;
while (((v_remaining>((size_t)0)) && (t_51 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)1))), (t_51==((size_t)0))))) {
size_t before = v_remaining;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_program, v_i);
(void)v_f;
if (((sl_is_kind(v_self, v_f, sl_KFunction()) && (t_87 = sl_number_of(v_self, sl_child(v_self, v_f, ((size_t)1))), (t_87==((size_t)0)))) && (t_97 = sl_number_of(v_self, v_f), sl_has_effect(t_97, v_bit)))) {
{
size_t v_params = sl_child(v_self, v_f, ((size_t)1));
(void)v_params;
bool v_row = (sl_has_effect_row(v_self, v_f) && (t_123 = sl_number_of(v_self, sl_child(v_self, v_f, ((size_t)3))), sl_has_effect(t_123, v_bit)));
(void)v_row;
bool v_input = (((t_135 = sl_spelling(v_self, v_f, ((size_t)0)), equal(t_135, SL_BYTES("main"))) && (t_143 = sl_arity(v_self, v_params), (t_143>((size_t)0)))) && sl_has_effect(((size_t)5), v_bit));
(void)v_input;
if (((v_row || v_input) || ((v_bit==((size_t)32)) && sl_writes_slots(v_self, v_f)))) {
sl_note_number(v_self, v_params, v_f);
} else {
{
ty_EffectWitness v_witness = (t_192 = sl_child(v_self, v_f, (t_188 = sl_arity(v_self, v_f), sub(t_188, ((size_t)1)))), sl_find_effect(v_self, t_192, v_bit, (t_199 = sl_fixed_effects(v_self, v_f), sl_has_effect(t_199, v_bit))));
(void)v_witness;
sl_note_number(v_self, v_params, v_witness.f_site);
sl_word_set(v_targets, v_f, v_witness.f_target);
sl_word_set(v_providers, v_f, v_witness.f_via);
}
}
}
}
}}
v_remaining = sub(v_remaining, ((size_t)1));
require(v_remaining < before, "loop measure did not decrease");
}
size_t v_cursor = v_d;
(void)v_cursor;
sl_via(v_self, sl_spelling(v_self, v_cursor, ((size_t)0)));
v_remaining = sl_arity(v_self, v_program);
while (((v_remaining>((size_t)0)) && (v_cursor!=((size_t)0)))) {
size_t before = v_remaining;
size_t v_site = sl_number_of(v_self, sl_child(v_self, v_cursor, ((size_t)1)));
(void)v_site;
if (((v_site==v_cursor) || (v_site==((size_t)0)))) {
{
v_cursor = ((size_t)0);
}
} else {
{
sl_via(v_self, (sl_is_kind(v_self, v_site, sl_KScratch()) ? SL_BYTES("scratch") : sl_text(v_self, v_site)));
size_t v_provider = sl_word_get(v_providers, v_cursor);
(void)v_provider;
if (v_provider!=((size_t)0)) {
{
sl_via(v_self, sl_text(v_self, v_provider));
}
}
v_cursor = sl_word_get(v_targets, v_cursor);
}
}
v_remaining = sub(v_remaining, ((size_t)1));
require(v_remaining < before, "loop measure did not decrease");
}
}
}
static size_t sl_callback_slot(const Compiler * v_self, size_t v_params, size_t v_site) {
(void)v_self;
(void)v_params;
(void)v_site;
size_t t_41;
Bytes t_50;
bool t_73;
Bytes v_name = sl_text(v_self, v_site);
(void)v_name;
size_t v_found = ((size_t)0);
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_group = sl_child(v_self, v_params, v_i);
(void)v_group;
{
size_t v_j = ((size_t)0);
size_t stop = (t_41 = sl_arity(v_self, v_group), sub(t_41, ((size_t)1)));
for (; v_j < stop; ++v_j) {
if ((t_50 = sl_spelling(v_self, v_group, v_j), equal(t_50, v_name))) {
{
v_found = sl_child(v_self, v_group, v_j);
}
}
}}
}}
(t_73 = (v_found!=((size_t)0)), sl_ensure(t_73, SL_BYTES("missing checked callback parameter")));
return v_found;
}
static void sl_callback_links(Compiler * v_self, size_t v_params, size_t v_call, size_t v_target, ty_CallEdges v_links) {
(void)v_self;
(void)v_params;
(void)v_call;
(void)v_target;
(void)v_links;
size_t t_45;
size_t t_42;
size_t t_58;
bool t_118;
size_t t_132;
size_t t_129;
size_t t_160;
{
size_t v_callee = sl_child(v_self, v_target, ((size_t)1));
(void)v_callee;
size_t v_pos = sl_arity(v_self, v_call);
(void)v_pos;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_callee);
for (; v_i < stop; ++v_i) {
size_t v_group = sl_child(v_self, v_callee, (t_45 = (t_42 = sl_arity(v_self, v_callee), sub(t_42, v_i)), sub(t_45, ((size_t)1))));
(void)v_group;
ty_Type v_t = sl_child_type(v_self, v_group, (t_58 = sl_arity(v_self, v_group), sub(t_58, ((size_t)1))));
(void)v_t;
size_t v_cb = (sl_function_value(v_self, v_t) ? ((size_t)0) : sl_callback_id(v_self, v_t));
(void)v_cb;
{
size_t v_j = ((size_t)1);
size_t stop = sl_arity(v_self, v_group);
for (; v_j < stop; ++v_j) {
v_pos = sub(v_pos, ((size_t)1));
if (v_cb!=((size_t)0)) {
{
size_t v_arg = sl_child(v_self, v_call, v_pos);
(void)v_arg;
(t_118 = ((v_pos>((size_t)0)) && sl_is_kind(v_self, v_arg, sl_KVariable())), sl_ensure(t_118, SL_BYTES("missing checked callback argument")));
size_t v_leaf = sl_child(v_self, v_group, (t_132 = (t_129 = sl_arity(v_self, v_group), sub(t_129, ((size_t)1))), sub(t_132, v_j)));
(void)v_leaf;
{
size_t pos = v_arg;
size_t value = v_leaf;
SL_STATE_SLOT(ty_EffectInfo, v_self->f_effects, pos).f_formal = value;
}
size_t v_site = sl_child(v_self, v_arg, ((size_t)0));
(void)v_site;
if (t_160 = sl_number_of(v_self, v_site), (t_160==((size_t)0))) {
{
sl_add_edge(v_links, v_leaf, sl_callback_slot(v_self, v_params, v_site));
}
}
}
}
}}
}}
}
}
static void sl_mark_logical(const Compiler * v_self, size_t v_id, Words v_logical) {
(void)v_self;
(void)v_id;
(void)v_logical;
size_t t_33;
{
sl_word_set(v_logical, v_id, ((size_t)1));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
(t_33 = sl_child(v_self, v_id, v_i), sl_mark_logical(v_self, t_33, v_logical));
}}
}
}
static bool sl_logical_node(Words v_logical, size_t v_id) {
(void)v_logical;
(void)v_id;
size_t t_12;
size_t t_22;
return ((t_12 = sl_word_len(v_logical), (t_12!=((size_t)0))) && (t_22 = sl_word_get(v_logical, v_id), (t_22!=((size_t)0))));
}
static void sl_callback_flow(Compiler * v_self, size_t v_program, Words v_logical) {
(void)v_self;
(void)v_program;
(void)v_logical;
size_t t_60;
size_t t_75;
size_t t_135;
size_t t_199;
Words t_223;
Words t_240;
size_t t_252;
Words t_286;
{
ty_CallEdges v_links = sl_call_edges((v_self->f_nodes).len);
(void)v_links;
Words v_todo = sl_words(((size_t)0));
(void)v_todo;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
{
size_t v_n = (t_60 = sl_signature_end(v_self, v_d), add(t_60, ((size_t)1)));
size_t stop = v_d;
for (; v_n < stop; ++v_n) {
if (((sl_is_kind(v_self, v_n, sl_KCall()) && (t_75 = sl_checked_node(v_self, v_n), (t_75==v_n))) && (!sl_logical_node(v_logical, v_n)))) {
{
size_t v_name = sl_child(v_self, v_n, ((size_t)0));
(void)v_name;
size_t v_target = sl_number_of(v_self, v_name);
(void)v_target;
if (v_target!=((size_t)0)) {
{
if (sl_static_callback(v_self, v_target)) {
} else {
if (sl_is_kind(v_self, v_target, sl_KCallback())) {
{
size_t v_leaf = sl_callback_slot(v_self, v_params, v_name);
(void)v_leaf;
if (t_135 = (SL_VEC_AT(ty_EffectInfo, v_self->f_effects, (v_leaf))).f_invoked, (t_135==((size_t)0))) {
{
{
size_t pos = v_leaf;
size_t value = v_target;
SL_STATE_SLOT(ty_EffectInfo, v_self->f_effects, pos).f_invoked = value;
}
sl_word_push(v_todo, v_leaf);
}
}
}
} else {
if ((!sl_parallel_fold(sl_text(v_self, v_name)))) {
{
sl_callback_links(v_self, v_params, v_n, v_target, v_links);
}
}
}
}
}
}
}
}
}}
}
}
}}
size_t v_fuel = (v_self->f_nodes).len;
(void)v_fuel;
while (t_199 = sl_word_len(v_todo), (t_199>((size_t)0))) {
size_t before = v_fuel;
v_fuel = sub(v_fuel, ((size_t)1));
size_t v_leaf = sl_word_pop(v_todo);
(void)v_leaf;
size_t v_link = (t_223 = v_links.f_heads, sl_word_get(t_223, v_leaf));
(void)v_link;
while (v_link!=((size_t)0)) {
size_t before = v_link;
size_t v_src = (t_240 = v_links.f_targets, sl_word_get(t_240, v_link));
(void)v_src;
if (t_252 = (SL_VEC_AT(ty_EffectInfo, v_self->f_effects, (v_src))).f_invoked, (t_252==((size_t)0))) {
{
{
size_t pos = v_src;
size_t value = (SL_VEC_AT(ty_EffectInfo, v_self->f_effects, (v_leaf))).f_invoked;
SL_STATE_SLOT(ty_EffectInfo, v_self->f_effects, pos).f_invoked = value;
}
sl_word_push(v_todo, v_src);
}
}
v_link = (t_286 = v_links.f_links, sl_word_get(t_286, v_link));
require(v_link < before, "loop measure did not decrease");
}
require(v_fuel < before, "loop measure did not decrease");
}
}
}
static size_t sl_invoked_callback(const Compiler * v_self, size_t v_arg) {
(void)v_self;
(void)v_arg;
return (SL_VEC_AT(ty_EffectInfo, v_self->f_effects, ((SL_VEC_AT(ty_EffectInfo, v_self->f_effects, (v_arg))).f_formal))).f_invoked;
}
static size_t sl_fixed_effects(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_13;
return ((t_13 = (v_self->f_effects).len, (t_13==((size_t)0))) ? sl_number_of(v_self, v_d) : (SL_VEC_AT(ty_EffectInfo, v_self->f_effects, (v_d))).f_fixed);
}
static size_t sl_bound_effects(const Compiler * v_self, size_t v_cb) {
(void)v_self;
(void)v_cb;
return sl_number_of(v_self, sl_child(v_self, v_cb, ((size_t)3)));
}
static size_t sl_provider_effects(const Compiler * v_self, size_t v_arg, size_t v_cb) {
(void)v_self;
(void)v_arg;
(void)v_cb;
size_t v_provider = sl_number_of(v_self, sl_child(v_self, v_arg, ((size_t)0)));
(void)v_provider;
return ((v_provider==((size_t)0)) ? sl_bound_effects(v_self, v_cb) : sl_number_of(v_self, v_provider));
}
static size_t sl_applied_effects(const Compiler * v_self, size_t v_call) {
(void)v_self;
(void)v_call;
size_t v_bits = sl_fixed_effects(v_self, sl_number_of(v_self, sl_child(v_self, v_call, ((size_t)0))));
(void)v_bits;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_call);
for (; v_i < stop; ++v_i) {
size_t v_arg = sl_child(v_self, v_call, v_i);
(void)v_arg;
size_t v_cb = sl_invoked_callback(v_self, v_arg);
(void)v_cb;
if (v_cb!=((size_t)0)) {
{
v_bits = sl_merge_effects(v_bits, sl_provider_effects(v_self, v_arg, v_cb));
}
}
}}
return v_bits;
}
static size_t sl_local_effects(const Compiler * v_self, size_t v_d, ty_CallEdges v_users, Words v_logical) {
(void)v_self;
(void)v_d;
(void)v_users;
(void)v_logical;
size_t t_25;
size_t t_34;
size_t t_134;
size_t t_175;
size_t t_198;
size_t v_bits = sl_number_of(v_self, v_d);
(void)v_bits;
{
size_t v_id = (t_25 = sl_signature_end(v_self, v_d), add(t_25, ((size_t)1)));
size_t stop = v_d;
for (; v_id < stop; ++v_id) {
if (((t_34 = sl_checked_node(v_self, v_id), (t_34!=v_id)) || sl_logical_node(v_logical, v_id))) {
} else {
if (sl_is_kind(v_self, v_id, sl_KMethod())) {
{
v_bits = sl_merge_effects(v_bits, sl_method_effects(v_self, v_id));
}
} else {
if (sl_is_kind(v_self, v_id, sl_KScratch())) {
{
v_bits = sl_merge_effects(v_bits, ((size_t)516));
}
} else {
if (sl_is_kind(v_self, v_id, sl_KCall())) {
{
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
size_t v_target = sl_number_of(v_self, v_site);
(void)v_target;
if (v_target==((size_t)0)) {
{
v_bits = sl_merge_effects(v_bits, sl_primitive_effects(v_self, v_site));
}
} else {
if (sl_is_kind(v_self, v_target, sl_KCallback())) {
{
v_bits = sl_merge_effects(v_bits, (sl_static_callback(v_self, v_target) ? (t_134 = sl_bound_effects(v_self, v_target), sl_merge_effects(t_134, ((size_t)512))) : ((size_t)512)));
}
} else {
{
sl_add_edge(v_users, v_target, v_d);
if (sl_parallel_fold(sl_text(v_self, v_site))) {
{
v_bits = sl_merge_effects(v_bits, sl_fold_effects(sl_text(v_self, v_site)));
}
} else {
if (t_175 = (v_self->f_effects).len, (t_175!=((size_t)0))) {
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_arg = sl_child(v_self, v_id, v_i);
(void)v_arg;
if (t_198 = sl_invoked_callback(v_self, v_arg), (t_198!=((size_t)0))) {
{
size_t v_provider = sl_number_of(v_self, sl_child(v_self, v_arg, ((size_t)0)));
(void)v_provider;
if (v_provider!=((size_t)0)) {
{
sl_add_edge(v_users, v_provider, v_d);
}
}
}
}
}}
}
}
}
}
}
}
}
}
}
}
}
}}
return v_bits;
}
static void sl_infer_effects(Compiler * v_self, size_t v_program, bool v_callbacks) {
(void)v_self;
(void)v_program;
(void)v_callbacks;
size_t t_158;
size_t t_167;
Words t_191;
Words t_208;
Words t_253;
size_t t_329;
{
slop_vec_reset(&v_self->f_effects);
Words v_logical = sl_words((sl_contracts_allowed(v_self) ? (v_self->f_nodes).len : ((size_t)0)));
(void)v_logical;
{
size_t v_n = ((size_t)1);
size_t stop = sl_word_len(v_logical);
for (; v_n < stop; ++v_n) {
if (sl_proof_only(sl_node_kind(v_self, v_n))) {
{
sl_mark_logical(v_self, v_n, v_logical);
}
}
}}
if (v_callbacks) {
{
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_nodes).len;
for (; v_i < stop; ++v_i) {
SL_VEC_PUSH(ty_EffectInfo, &v_self->f_effects, (sl_EffectInfo(((size_t)0), ((size_t)0), ((size_t)0))));
}}
sl_callback_flow(v_self, v_program, v_logical);
}
}
ty_CallEdges v_users = sl_call_edges((v_self->f_nodes).len);
(void)v_users;
Words v_todo = sl_words(((size_t)0));
(void)v_todo;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
size_t v_bits = sl_local_effects(v_self, v_d, v_users, v_logical);
(void)v_bits;
sl_note_number(v_self, v_d, v_bits);
if (v_bits!=((size_t)0)) {
{
sl_word_push(v_todo, v_d);
}
}
}
}
}}
size_t v_remaining = (t_158 = sl_arity(v_self, v_program), sl_mul(t_158, ((size_t)10)));
(void)v_remaining;
while (t_167 = sl_word_len(v_todo), (t_167>((size_t)0))) {
size_t before = v_remaining;
v_remaining = sub(v_remaining, ((size_t)1));
size_t v_d = sl_word_pop(v_todo);
(void)v_d;
size_t v_edge = (t_191 = v_users.f_heads, sl_word_get(t_191, v_d));
(void)v_edge;
while (v_edge!=((size_t)0)) {
size_t before = v_edge;
size_t v_caller = (t_208 = v_users.f_targets, sl_word_get(t_208, v_edge));
(void)v_caller;
size_t v_prev = sl_number_of(v_self, v_caller);
(void)v_prev;
size_t v_bits = sl_merge_effects(v_prev, sl_number_of(v_self, v_d));
(void)v_bits;
if (v_bits!=v_prev) {
{
sl_note_number(v_self, v_caller, v_bits);
sl_word_push(v_todo, v_caller);
}
}
v_edge = (t_253 = v_users.f_links, sl_word_get(t_253, v_edge));
require(v_edge < before, "loop measure did not decrease");
}
require(v_remaining < before, "loop measure did not decrease");
}
if (v_callbacks) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
size_t v_bits = sl_number_of(v_self, v_d);
(void)v_bits;
{
size_t pos = v_d;
size_t value = v_bits;
SL_STATE_SLOT(ty_EffectInfo, v_self->f_effects, pos).f_fixed = value;
}
{
size_t v_j = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_j < stop; ++v_j) {
size_t v_group = sl_child(v_self, v_params, v_j);
(void)v_group;
{
size_t v_k = ((size_t)0);
size_t stop = (t_329 = sl_arity(v_self, v_group), sub(t_329, ((size_t)1)));
for (; v_k < stop; ++v_k) {
size_t v_cb = (SL_VEC_AT(ty_EffectInfo, v_self->f_effects, (sl_child(v_self, v_group, v_k)))).f_invoked;
(void)v_cb;
if (v_cb!=((size_t)0)) {
{
v_bits = sl_merge_effects(v_bits, sl_bound_effects(v_self, v_cb));
}
}
}}
}}
sl_note_number(v_self, v_d, v_bits);
}
}
}}
}
}
}
}
static ty_FocusUses sl_focus_uses(void) {
WordMap t_5;
WordMap t_7;
WordMap t_9;
WordMap t_11;
WordMap t_13;
return (t_5 = sl_word_map(), t_7 = sl_word_map(), t_9 = sl_word_map(), t_11 = sl_word_map(), t_13 = sl_word_map(), sl_FocusUses(t_5, t_7, t_9, t_11, t_13, sl_words(((size_t)0))));
}
static void sl_focus_error(const Compiler * v_self, Bytes v_code, Bytes v_message) {
(void)v_self;
(void)v_code;
(void)v_message;
sl_finish_diagnostic(v_self, sl_begin_diagnostic(v_self, SL_BYTES("focus"), ((size_t)0), ((size_t)0), v_code, v_message));
}
static ty_NodeId sl_focus_unit(const Compiler * v_self, ty_FileId v_file) {
(void)v_self;
(void)v_file;
size_t t_10;
return ((t_10 = sl_module_count(v_self), (t_10==((size_t)0))) ? sl_NodeId(sl_root(v_self)) : (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file.f_raw))).f_root);
}
static Bytes sl_focus_key(ty_FileId v_file, Bytes v_name) {
(void)v_file;
(void)v_name;
size_t t_11;
Bytes t_23;
return ((t_11 = v_file.f_raw, (t_11==((size_t)0))) ? v_name : (t_23 = sl_number_text(v_file.f_raw), sl_join_bytes(t_23, sl_join_bytes(SL_BYTES(":"), v_name))));
}
static Bytes sl_focus_name(const Compiler * v_self, ty_NodeId v_id) {
(void)v_self;
(void)v_id;
size_t t_13;
return sl_original(v_self, (t_13 = v_id.f_raw, sl_child(v_self, t_13, ((size_t)0))));
}
static ty_NodeId sl_focus_type(ty_FocusIndex v_index, ty_FileId v_file, Bytes v_name) {
(void)v_index;
(void)v_file;
(void)v_name;
WordMap t_16;
return sl_NodeId((t_16 = v_index.f_types, sl_map_get(t_16, sl_focus_key(v_file, v_name))));
}
static ty_NodeId sl_focus_function(ty_FocusIndex v_index, Bytes v_name) {
(void)v_index;
(void)v_name;
WordMap t_13;
return sl_NodeId((t_13 = v_index.f_functions, sl_map_get(t_13, v_name)));
}
static bool sl_focus_has_contract(const Compiler * v_self, ty_NodeId v_id) {
(void)v_self;
(void)v_id;
size_t t_25;
bool v_found = false;
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id.f_raw);
for (; v_i < stop; ++v_i) {
ty_NodeKind v_k = sl_node_kind(v_self, (t_25 = v_id.f_raw, sl_child(v_self, t_25, v_i)));
(void)v_k;
if (((((eq_NodeKind(v_k, sl_KRequires())) || (eq_NodeKind(v_k, sl_KEnsures()))) || (eq_NodeKind(v_k, sl_KDecreases()))) || (eq_NodeKind(v_k, sl_KWhere())))) {
{
v_found = true;
}
}
}}
return v_found;
}
static void sl_focus_cases(const Compiler * v_self, WordMap v_cases, ty_NodeId v_decl, ty_FileId v_file) {
(void)v_self;
(void)v_cases;
(void)v_decl;
(void)v_file;
size_t t_27;
Bytes t_50;
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_decl.f_raw);
for (; v_i < stop; ++v_i) {
size_t v_v = (t_27 = v_decl.f_raw, sl_child(v_self, t_27, v_i));
(void)v_v;
if (sl_is_kind(v_self, v_v, sl_KVariant())) {
{
(t_50 = sl_focus_key(v_file, sl_spelling(v_self, v_v, ((size_t)0))), sl_map_put(v_cases, t_50, v_decl.f_raw));
}
}
}}
}
}
static ty_FocusIndex sl_focus_index(const Compiler * v_self) {
(void)v_self;
size_t t_39;
ty_FileId t_107;
size_t t_111;
ty_FileId t_159;
size_t t_266;
Bytes t_285;
size_t t_348;
Bytes t_367;
size_t t_412;
size_t t_426;
ty_FileId t_448;
size_t t_478;
ty_NodeId t_506;
size_t t_527;
WordMap v_functions = sl_word_map();
(void)v_functions;
WordMap v_types = sl_word_map();
(void)v_types;
WordMap v_imports = sl_word_map();
(void)v_imports;
WordMap v_cases = sl_word_map();
(void)v_cases;
WordMap v_tokens = sl_word_map();
(void)v_tokens;
WordMap v_fields = sl_word_map();
(void)v_fields;
WordMap v_names = sl_word_map();
(void)v_names;
bool v_ambiguous = false;
(void)v_ambiguous;
size_t v_files = ((t_39 = sl_module_count(v_self), (t_39==((size_t)0))) ? ((size_t)1) : sl_module_count(v_self));
(void)v_files;
{
size_t v_file = ((size_t)0);
size_t stop = v_files;
for (; v_file < stop; ++v_file) {
ty_NodeId v_unit = sl_focus_unit(v_self, sl_FileId(v_file));
(void)v_unit;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_unit.f_raw);
for (; v_i < stop; ++v_i) {
ty_NodeId v_d = sl_child_at(v_self, v_unit, sl_ChildIndex(v_i));
(void)v_d;
ty_NodeKind v_kind = sl_node_kind(v_self, v_d.f_raw);
(void)v_kind;
if (eq_NodeKind(v_kind, sl_KUse())) {
{
{
size_t v_j = ((size_t)1);
size_t stop = sl_arity(v_self, v_d.f_raw);
for (; v_j < stop; ++v_j) {
Bytes v_key = (t_107 = sl_FileId(v_file), sl_focus_key(t_107, (t_111 = v_d.f_raw, sl_spelling(v_self, t_111, v_j))));
(void)v_key;
if (sl_map_has(v_names, v_key)) {
{
v_ambiguous = true;
}
}
sl_map_put(v_names, v_key, v_d.f_raw);
sl_map_put(v_imports, v_key, v_d.f_raw);
}}
}
} else {
{
Bytes v_name = sl_focus_name(v_self, v_d);
(void)v_name;
Bytes v_key = (t_159 = sl_FileId(v_file), sl_focus_key(t_159, v_name));
(void)v_key;
if (sl_map_has(v_names, v_key)) {
{
v_ambiguous = true;
}
}
sl_map_put(v_names, v_key, v_d.f_raw);
if ((((v_file==((size_t)0)) || sl_is_public(v_self, v_d.f_raw)) || ((v_self->f_config).f_query).f_across)) {
{
if (eq_NodeKind(v_kind, sl_KFunction())) {
{
if (sl_map_has(v_functions, v_key)) {
{
sl_focus_error(v_self, SL_BYTES("duplicate_function"), sl_join_bytes(SL_BYTES("duplicate function "), v_name));
}
}
sl_map_put(v_functions, v_key, v_d.f_raw);
}
} else {
if (((sl_compiler_mode(v_self) && (eq_NodeKind(v_kind, sl_KTags()))) && equal(v_name, SL_BYTES("Token")))) {
{
{
size_t v_j = ((size_t)1);
size_t stop = sl_arity(v_self, v_d.f_raw);
for (; v_j < stop; ++v_j) {
size_t v_v = (t_266 = v_d.f_raw, sl_child(v_self, t_266, v_j));
(void)v_v;
if (sl_is_kind(v_self, v_v, sl_KVariant())) {
{
(t_285 = sl_spelling(v_self, v_v, ((size_t)0)), sl_map_put(v_tokens, t_285, v_v));
}
}
}}
}
} else {
{
sl_map_put(v_types, v_key, v_d.f_raw);
if (eq_NodeKind(v_kind, sl_KTags())) {
{
sl_focus_cases(v_self, v_cases, v_d, sl_FileId(v_file));
}
}
if (((sl_compiler_mode(v_self) && equal(v_name, SL_BYTES("CompilerState"))) && (eq_NodeKind(v_kind, sl_KRecord())))) {
{
{
size_t v_j = ((size_t)1);
size_t stop = sl_arity(v_self, v_d.f_raw);
for (; v_j < stop; ++v_j) {
size_t v_field = (t_348 = v_d.f_raw, sl_child(v_self, t_348, v_j));
(void)v_field;
if (sl_is_kind(v_self, v_field, sl_KFieldDecl())) {
{
(t_367 = sl_spelling(v_self, v_field, ((size_t)0)), sl_map_put(v_fields, t_367, v_field));
}
}
}}
}
}
}
}
}
}
}
}
}
}}
}}
{
size_t v_i = ((size_t)0);
size_t stop = sl_map_len(v_imports);
for (; v_i < stop; ++v_i) {
Bytes v_key = sl_map_key(v_imports, v_i);
(void)v_key;
size_t v_site = sl_map_get(v_imports, v_key);
(void)v_site;
size_t v_start = ((t_412 = sl_module_of(v_self, v_site), (t_412==((size_t)0))) ? ((size_t)0) : (t_426 = sl_find_byte(v_key, ((size_t)0), ((size_t)58)), add(t_426, ((size_t)1))));
(void)v_start;
Bytes v_name = slice(v_key, v_start, v_key.len);
(void)v_name;
Bytes v_origin = (t_448 = sl_FileId(sl_use_target(v_self, v_site)), sl_focus_key(t_448, v_name));
(void)v_origin;
size_t v_ty = sl_map_get(v_types, v_origin);
(void)v_ty;
size_t v_fn_id = sl_map_get(v_functions, v_origin);
(void)v_fn_id;
if (((v_ty!=((size_t)0)) && (t_478 = sl_module_of(v_self, v_ty), (t_478==sl_use_target(v_self, v_site))))) {
{
sl_map_put(v_types, v_key, v_ty);
if (sl_is_kind(v_self, v_ty, sl_KTags())) {
{
(t_506 = sl_NodeId(v_ty), sl_focus_cases(v_self, v_cases, t_506, sl_FileId(sl_module_of(v_self, v_site))));
}
}
}
}
if (((v_fn_id!=((size_t)0)) && (t_527 = sl_module_of(v_self, v_fn_id), (t_527==sl_use_target(v_self, v_site))))) {
{
sl_map_put(v_functions, v_key, v_fn_id);
}
}
}}
return sl_FocusIndex(v_functions, v_types, v_imports, v_cases, v_tokens, v_fields, v_ambiguous);
}
static void sl_focus_type_ref(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusUses v_uses, ty_NodeId v_owner, ty_NodeId v_ref) {
(void)v_self;
(void)v_index;
(void)v_uses;
(void)v_owner;
(void)v_ref;
size_t t_19;
size_t t_27;
size_t t_87;
size_t t_84;
ty_FileId t_100;
WordMap t_109;
WordMap t_123;
{
if ((t_19 = v_ref.f_raw, sl_is_kind(v_self, t_19, sl_KTypeApply()))) {
{
Bytes v_head = (t_27 = v_ref.f_raw, sl_spelling(v_self, t_27, ((size_t)0)));
(void)v_head;
{
size_t v_i = ((equal(v_head, SL_BYTES("Result")) || equal(v_head, SL_BYTES("Vec"))) ? ((size_t)1) : ((size_t)0));
size_t stop = sl_arity(v_self, v_ref.f_raw);
for (; v_i < stop; ++v_i) {
sl_focus_type_ref(v_self, v_index, v_uses, v_owner, sl_child_at(v_self, v_ref, sl_ChildIndex(v_i)));
}}
}
} else {
{
Bytes v_name = sl_original(v_self, v_ref.f_raw);
(void)v_name;
if (t_87 = (t_84 = v_owner.f_raw, sl_formal(v_self, t_84, v_name)), (t_87==((size_t)0))) {
{
Bytes v_key = (t_100 = sl_FileId(sl_module_of(v_self, v_owner.f_raw)), sl_focus_key(t_100, v_name));
(void)v_key;
size_t v_d = (t_109 = v_index.f_types, sl_map_get(t_109, v_key));
(void)v_d;
if (v_d!=((size_t)0)) {
{
(t_123 = v_uses.f_types, sl_map_put(t_123, v_key, v_d));
}
}
}
}
}
}
}
}
static void sl_focus_proof_refs(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusUses v_uses, size_t v_id) {
(void)v_self;
(void)v_index;
(void)v_uses;
(void)v_id;
ty_FileId t_34;
size_t t_49;
WordMap t_64;
{
Bytes v_name = sl_proof_callee(v_self, v_id);
(void)v_name;
if (!equal(v_name, SL_BYTES(""))) {
{
Bytes v_key = (t_34 = sl_FileId(sl_module_of(v_self, v_id)), sl_focus_key(t_34, v_name));
(void)v_key;
ty_NodeId v_d = sl_focus_function(v_index, v_key);
(void)v_d;
if (((t_49 = v_d.f_raw, (t_49!=((size_t)0))) && (!sl_generic(v_self, v_d.f_raw)))) {
{
(t_64 = v_uses.f_calls, sl_map_put(t_64, v_key, ((size_t)1)));
}
}
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
sl_focus_proof_refs(v_self, v_index, v_uses, sl_child(v_self, v_id, v_i));
}}
}
}
static void sl_focus_interface(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusUses v_uses, ty_NodeId v_d) {
(void)v_self;
(void)v_index;
(void)v_uses;
(void)v_d;
WordMap t_22;
size_t t_97;
Bytes t_125;
size_t t_122;
{
if (sl_focus_has_contract(v_self, v_d)) {
{
(t_22 = v_uses.f_flags, sl_map_put(t_22, SL_BYTES("complete"), ((size_t)1)));
}
}
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d.f_raw);
for (; v_i < stop; ++v_i) {
ty_NodeId v_item = sl_child_at(v_self, v_d, sl_ChildIndex(v_i));
(void)v_item;
ty_NodeKind v_k = sl_node_kind(v_self, v_item.f_raw);
(void)v_k;
if (((eq_NodeKind(v_k, sl_KParams())) || (eq_NodeKind(v_k, sl_KGenerics())))) {
{
{
size_t v_j = ((size_t)0);
size_t stop = sl_arity(v_self, v_item.f_raw);
for (; v_j < stop; ++v_j) {
ty_NodeId v_group = sl_child_at(v_self, v_item, sl_ChildIndex(v_j));
(void)v_group;
size_t v_start = ((eq_NodeKind(v_k, sl_KParams())) ? (t_97 = sl_arity(v_self, v_group.f_raw), sub(t_97, ((size_t)1))) : ((size_t)1));
(void)v_start;
{
size_t v_pos = v_start;
size_t stop = sl_arity(v_self, v_group.f_raw);
for (; v_pos < stop; ++v_pos) {
if (((!eq_NodeKind(v_k, sl_KGenerics())) || (t_125 = (t_122 = v_group.f_raw, sl_spelling(v_self, t_122, v_pos)), !equal(t_125, SL_BYTES("Copy"))))) {
{
sl_focus_type_ref(v_self, v_index, v_uses, v_d, sl_child_at(v_self, v_group, sl_ChildIndex(v_pos)));
}
}
}}
}}
}
} else {
if ((((eq_NodeKind(v_k, sl_KVariant())) || (eq_NodeKind(v_k, sl_KFieldDecl()))) || (eq_NodeKind(v_k, sl_KCallbackArgs())))) {
{
{
size_t v_j = ((eq_NodeKind(v_k, sl_KCallbackArgs())) ? ((size_t)0) : ((size_t)1));
size_t stop = sl_arity(v_self, v_item.f_raw);
for (; v_j < stop; ++v_j) {
sl_focus_type_ref(v_self, v_index, v_uses, v_d, sl_child_at(v_self, v_item, sl_ChildIndex(v_j)));
}}
}
} else {
if (sl_proof_clause(v_k)) {
sl_focus_proof_refs(v_self, v_index, v_uses, v_item.f_raw);
} else {
if (((eq_NodeKind(v_k, sl_KTypeApply())) || (eq_NodeKind(v_k, sl_KName())))) {
{
sl_focus_type_ref(v_self, v_index, v_uses, v_d, v_item);
}
}
}
}
}
}}
}
}
static bool sl_focus_callback(const Compiler * v_self, ty_FocusIndex v_index, ty_NodeId v_d, ty_NodeId v_group) {
(void)v_self;
(void)v_index;
(void)v_d;
(void)v_group;
size_t t_17;
size_t t_22;
ty_FileId t_61;
size_t t_68;
size_t t_76;
size_t t_87;
size_t t_84;
size_t v_ref = (t_17 = v_group.f_raw, sl_child(v_self, t_17, (t_22 = sl_arity(v_self, v_group.f_raw), sub(t_22, ((size_t)1)))));
(void)v_ref;
bool v_applied = sl_is_kind(v_self, v_ref, sl_KTypeApply());
(void)v_applied;
Bytes v_name = (v_applied ? sl_spelling(v_self, v_ref, ((size_t)0)) : sl_original(v_self, v_ref));
(void)v_name;
ty_NodeId v_ty = (t_61 = sl_FileId(sl_module_of(v_self, v_d.f_raw)), sl_focus_type(v_index, t_61, v_name));
(void)v_ty;
return ((((t_68 = v_ty.f_raw, (t_68!=((size_t)0))) && (t_76 = v_ty.f_raw, sl_is_kind(v_self, t_76, sl_KCallback()))) && (t_87 = (t_84 = v_d.f_raw, sl_formal(v_self, t_84, v_name)), (t_87==((size_t)0)))) && (!(v_applied && (equal(v_name, SL_BYTES("Vec")) || equal(v_name, SL_BYTES("Result"))))));
}
static void sl_focus_reference(const Compiler * v_self, ty_FocusUses v_uses, size_t v_site) {
(void)v_self;
(void)v_uses;
(void)v_site;
WordMap t_15;
Bytes t_19;
Words t_33;
{
(t_15 = v_uses.f_calls, t_19 = sl_original(v_self, v_site), sl_map_put(t_15, t_19, ((size_t)1)));
if (((v_self->f_config).f_query).f_across) {
{
(t_33 = v_uses.f_sites, sl_word_push(t_33, v_site));
}
}
}
}
static void sl_focus_provider(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusUses v_uses, WordMap v_bound, size_t v_arg) {
(void)v_self;
(void)v_index;
(void)v_uses;
(void)v_bound;
(void)v_arg;
size_t t_33;
size_t t_58;
ty_FileId t_48;
if ((sl_is_kind(v_self, v_arg, sl_KVariable()) && (t_33 = sl_map_get(v_bound, sl_spelling(v_self, v_arg, ((size_t)0))), (t_33==((size_t)0))))) {
{
if (t_58 = (sl_focus_function(v_index, (t_48 = sl_FileId(sl_module_of(v_self, v_arg)), sl_focus_key(t_48, sl_spelling(v_self, v_arg, ((size_t)0)))))).f_raw, (t_58==((size_t)0))) {
{
sl_focus_reference(v_self, v_uses, sl_child(v_self, v_arg, ((size_t)0)));
}
}
}
}
}
static void sl_focus_call(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusUses v_uses, ty_FocusScope v_scope, ty_NodeId v_call) {
(void)v_self;
(void)v_index;
(void)v_uses;
(void)v_scope;
(void)v_call;
size_t t_32;
ty_NodeId t_54;
size_t t_73;
ty_FileId t_92;
size_t t_116;
WordMap t_125;
WordMap t_134;
WordMap t_143;
size_t t_157;
WordMap t_154;
size_t t_164;
WordMap t_173;
WordMap t_190;
size_t t_204;
WordMap t_296;
size_t t_300;
WordMap t_317;
size_t t_321;
size_t t_336;
size_t t_345;
size_t t_379;
size_t t_376;
WordMap t_426;
size_t t_430;
{
ty_NodeId v_target = sl_child_at(v_self, v_call, sl_ChildIndex(((size_t)0)));
(void)v_target;
bool v_applied = (t_32 = v_target.f_raw, sl_is_kind(v_self, t_32, sl_KTypeApply()));
(void)v_applied;
if (v_applied) {
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_target.f_raw);
for (; v_i < stop; ++v_i) {
(t_54 = v_scope.f_fn_id, sl_focus_type_ref(v_self, v_index, v_uses, t_54, sl_child_at(v_self, v_target, sl_ChildIndex(v_i))));
}}
}
}
Bytes v_callee = (v_applied ? (t_73 = v_target.f_raw, sl_spelling(v_self, t_73, ((size_t)0))) : sl_original(v_self, v_target.f_raw));
(void)v_callee;
Bytes v_key = (t_92 = sl_FileId(sl_module_of(v_self, v_call.f_raw)), sl_focus_key(t_92, v_callee));
(void)v_key;
ty_NodeId v_d = sl_focus_function(v_index, v_key);
(void)v_d;
bool v_result = ((((((!sl_compiler_mode(v_self)) && sl_result_case(v_callee)) && (t_116 = v_d.f_raw, (t_116==((size_t)0)))) && (!(t_125 = v_index.f_cases, sl_map_has(t_125, v_key)))) && (!(t_134 = v_index.f_imports, sl_map_has(t_134, v_key)))) && (!(t_143 = v_index.f_types, sl_map_has(t_143, v_key))));
(void)v_result;
bool v_local = (((t_157 = (t_154 = v_scope.f_bound, sl_map_get(t_154, v_callee)), (t_157!=((size_t)0))) && (t_164 = v_d.f_raw, (t_164==((size_t)0)))) && (!(t_173 = v_index.f_imports, sl_map_has(t_173, v_key))));
(void)v_local;
if ((((!v_result) && (!v_local)) && (!(t_190 = v_scope.f_callbacks, sl_map_has(t_190, v_callee))))) {
{
sl_focus_reference(v_self, v_uses, (v_applied ? (t_204 = v_target.f_raw, sl_child(v_self, t_204, ((size_t)0))) : v_target.f_raw));
size_t v_count = sl_arity(v_self, v_call.f_raw);
(void)v_count;
if (((sl_parallel_fold(v_callee) && (!sl_compiler_mode(v_self))) && (!sl_core_mode(v_self)))) {
{
bool v_two = (equal(v_callee, SL_BYTES("walk_files")) || equal(v_callee, SL_BYTES("probe_files")));
(void)v_two;
size_t v_n = (equal(v_callee, SL_BYTES("walk_files")) ? ((size_t)9) : (((equal(v_callee, SL_BYTES("sum_files_limited")) || equal(v_callee, SL_BYTES("sum_files_joined"))) || equal(v_callee, SL_BYTES("probe_files"))) ? ((size_t)7) : ((size_t)6)));
(void)v_n;
if (v_count==v_n) {
{
(t_296 = v_scope.f_bound, sl_focus_provider(v_self, v_index, v_uses, t_296, (t_300 = v_call.f_raw, sl_child(v_self, t_300, sub(v_count, ((size_t)1))))));
if (v_two) {
{
(t_317 = v_scope.f_bound, sl_focus_provider(v_self, v_index, v_uses, t_317, (t_321 = v_call.f_raw, sl_child(v_self, t_321, sub(v_count, ((size_t)2))))));
}
}
}
}
}
} else {
if (t_336 = v_d.f_raw, (t_336!=((size_t)0))) {
{
size_t v_params = (t_345 = v_d.f_raw, sl_child(v_self, t_345, (sl_generic(v_self, v_d.f_raw) ? ((size_t)2) : ((size_t)1))));
(void)v_params;
size_t v_pos = v_count;
(void)v_pos;
{
size_t v_step = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_step < stop; ++v_step) {
size_t v_group = sl_child(v_self, v_params, (t_379 = (t_376 = sl_arity(v_self, v_params), sub(t_376, ((size_t)1))), sub(t_379, v_step)));
(void)v_group;
bool v_callback = sl_focus_callback(v_self, v_index, v_d, sl_NodeId(v_group));
(void)v_callback;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_group);
for (; v_i < stop; ++v_i) {
if (v_pos>((size_t)1)) {
{
v_pos = sub(v_pos, ((size_t)1));
if (v_callback) {
{
(t_426 = v_scope.f_bound, sl_focus_provider(v_self, v_index, v_uses, t_426, (t_430 = v_call.f_raw, sl_child(v_self, t_430, v_pos))));
}
}
}
}
}}
}}
}
}
}
}
}
}
}
static void sl_focus_bind(const Compiler * v_self, ty_FocusScope v_scope, size_t v_id) {
(void)v_self;
(void)v_scope;
(void)v_id;
Words t_15;
WordMap t_22;
Bytes t_26;
{
(t_15 = v_scope.f_bindings, sl_word_push(t_15, v_id));
(t_22 = v_scope.f_bound, t_26 = sl_original(v_self, v_id), sl_map_add(t_22, t_26, ((size_t)1)));
}
}
static void sl_focus_walk(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusUses v_uses, ty_FocusScope v_scope, ty_NodeId v_n) {
(void)v_self;
(void)v_index;
(void)v_uses;
(void)v_scope;
(void)v_n;
ty_NodeId t_56;
WordMap t_75;
WordMap t_106;
ty_FileId t_113;
WordMap t_134;
Bytes t_140;
ty_FileId t_169;
size_t t_180;
WordMap t_177;
WordMap t_188;
size_t t_199;
WordMap t_256;
Bytes t_262;
WordMap t_276;
WordMap t_288;
WordMap t_300;
Bytes t_306;
WordMap t_310;
WordMap t_366;
size_t t_411;
size_t t_434;
WordMap t_442;
Bytes t_449;
size_t t_446;
size_t t_489;
size_t t_521;
size_t t_546;
WordMap t_568;
size_t t_577;
WordMap t_574;
{
size_t v_id = v_n.f_raw;
(void)v_id;
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if (eq_NodeKind(v_k, sl_KCall())) {
sl_focus_call(v_self, v_index, v_uses, v_scope, v_n);
} else {
if (sl_typed_binding(v_k)) {
(t_56 = v_scope.f_fn_id, sl_focus_type_ref(v_self, v_index, v_uses, t_56, sl_child_at(v_self, v_n, sl_ChildIndex(((size_t)1)))));
} else {
if (eq_NodeKind(v_k, sl_KMatch())) {
(t_75 = v_uses.f_flags, sl_map_put(t_75, SL_BYTES("complete"), ((size_t)1)));
} else {
if (eq_NodeKind(v_k, sl_KArm())) {
{
size_t v_pattern = sl_child(v_self, v_id, ((size_t)0));
(void)v_pattern;
{
size_t v_i = ((size_t)0);
size_t stop = sl_label_count(v_self, v_pattern);
for (; v_i < stop; ++v_i) {
size_t v_ty = (t_106 = v_index.f_cases, sl_map_get(t_106, (t_113 = sl_FileId(sl_module_of(v_self, v_id)), sl_focus_key(t_113, sl_original(v_self, sl_arm_label(v_self, v_pattern, v_i))))));
(void)v_ty;
if (v_ty!=((size_t)0)) {
{
(t_134 = v_uses.f_types, t_140 = sl_spelling(v_self, v_ty, ((size_t)0)), sl_map_put(t_134, t_140, v_ty));
}
}
}}
}
} else {
if (eq_NodeKind(v_k, sl_KVariable())) {
{
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_name;
Bytes v_key = (t_169 = sl_FileId(sl_module_of(v_self, v_id)), sl_focus_key(t_169, v_name));
(void)v_key;
if (((t_180 = (t_177 = v_scope.f_bound, sl_map_get(t_177, v_name)), (t_180==((size_t)0))) && ((t_188 = v_index.f_cases, sl_map_has(t_188, v_key)) || (t_199 = (sl_focus_function(v_index, v_key)).f_raw, (t_199!=((size_t)0)))))) {
{
sl_focus_reference(v_self, v_uses, sl_child(v_self, v_id, ((size_t)0)));
}
}
}
} else {
if (((((eq_NodeKind(v_k, sl_KField())) || (eq_NodeKind(v_k, sl_KLength()))) || (eq_NodeKind(v_k, sl_KProject()))) || (eq_NodeKind(v_k, sl_KBorrowMut())))) {
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
(t_256 = v_uses.f_members, t_262 = sl_spelling(v_self, v_id, v_i), sl_map_put(t_256, t_262, ((size_t)1)));
}}
if ((((eq_NodeKind(v_k, sl_KField())) && (t_276 = v_scope.f_contexts, sl_map_has(t_276, sl_spelling(v_self, v_id, ((size_t)0))))) && (t_288 = v_index.f_fields, sl_map_has(t_288, sl_spelling(v_self, v_id, ((size_t)1)))))) {
{
(t_300 = v_uses.f_fields, t_306 = sl_spelling(v_self, v_id, ((size_t)1)), sl_map_put(t_300, t_306, (t_310 = v_index.f_fields, sl_map_get(t_310, sl_spelling(v_self, v_id, ((size_t)1))))));
}
}
}
}
}
}
}
}
}
size_t v_base = sl_word_len(v_scope.f_bindings);
(void)v_base;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
ty_NodeId v_item = sl_child_at(v_self, v_n, sl_ChildIndex(v_i));
(void)v_item;
ty_NodeKind v_kind = sl_node_kind(v_self, v_item.f_raw);
(void)v_kind;
if (sl_proof_only(v_kind)) {
{
if ((t_366 = v_uses.f_flags, sl_map_has(t_366, SL_BYTES("view")))) {
{
sl_focus_proof_refs(v_self, v_index, v_uses, v_item.f_raw);
}
}
}
} else {
if (!eq_NodeKind(v_kind, sl_KName())) {
{
sl_focus_walk(v_self, v_index, v_uses, v_scope, v_item);
}
}
}
if (sl_is_binding(v_kind)) {
{
sl_focus_bind(v_self, v_scope, (t_411 = v_item.f_raw, sl_child(v_self, t_411, ((size_t)0))));
if ((((eq_NodeKind(v_kind, sl_KBind())) || (eq_NodeKind(v_kind, sl_KTypedBind()))) && (t_434 = sl_initializer(v_self, v_item.f_raw), sl_named_call(v_self, t_434, SL_BYTES("baseline"))))) {
{
(t_442 = v_scope.f_contexts, t_449 = (t_446 = v_item.f_raw, sl_spelling(v_self, t_446, ((size_t)0))), sl_map_put(t_442, t_449, ((size_t)1)));
}
}
}
} else {
if (((eq_NodeKind(v_k, sl_KRangeLoop())) && (v_i==((size_t)2)))) {
sl_focus_bind(v_self, v_scope, sl_child(v_self, v_id, ((size_t)0)));
} else {
if (((eq_NodeKind(v_k, sl_KLambda())) && (t_489 = SL_NEXT_PROVEN(v_i, ((size_t)1)), (t_489<sl_arity(v_self, v_id))))) {
sl_focus_bind(v_self, v_scope, v_item.f_raw);
} else {
if ((((eq_NodeKind(v_k, sl_KArm())) && (v_i>((size_t)0))) && (t_521 = SL_NEXT_PROVEN(v_i, ((size_t)1)), (t_521<sl_arity(v_self, v_id))))) {
{
sl_focus_bind(v_self, v_scope, v_item.f_raw);
}
}
}
}
}
}}
while (t_546 = sl_word_len(v_scope.f_bindings), (t_546>v_base)) {
size_t before = sl_word_len(v_scope.f_bindings);
Bytes v_name = sl_original(v_self, sl_word_pop(v_scope.f_bindings));
(void)v_name;
(t_568 = v_scope.f_bound, sl_map_put(t_568, v_name, (t_577 = (t_574 = v_scope.f_bound, sl_map_get(t_574, v_name)), sub(t_577, ((size_t)1)))));
require(sl_word_len(v_scope.f_bindings) < before, "loop measure did not decrease");
}
}
}
static void sl_focus_references(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusUses v_uses, ty_NodeId v_d) {
(void)v_self;
(void)v_index;
(void)v_uses;
(void)v_d;
WordMap t_20;
Words t_24;
WordMap t_26;
size_t t_47;
size_t t_86;
size_t t_127;
WordMap t_154;
WordMap t_167;
size_t t_192;
{
ty_FocusScope v_scope = (t_20 = sl_word_map(), t_24 = sl_words(((size_t)0)), t_26 = sl_word_map(), sl_FocusScope(v_d, t_20, t_24, t_26, sl_word_map()));
(void)v_scope;
size_t v_pos = (sl_generic(v_self, v_d.f_raw) ? ((size_t)2) : ((size_t)1));
(void)v_pos;
size_t v_params = (t_47 = v_d.f_raw, sl_child(v_self, t_47, v_pos));
(void)v_params;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_group = sl_child(v_self, v_params, v_i);
(void)v_group;
bool v_callback = sl_focus_callback(v_self, v_index, v_d, sl_NodeId(v_group));
(void)v_callback;
Bytes v_t = sl_spelling(v_self, v_group, (t_86 = sl_arity(v_self, v_group), sub(t_86, ((size_t)1))));
(void)v_t;
bool v_context = ((sl_is_kind(v_self, v_group, sl_KShared()) || sl_is_kind(v_self, v_group, sl_KExclusive())) && (equal(v_t, SL_BYTES("Parser")) || equal(v_t, SL_BYTES("Compiler"))));
(void)v_context;
{
size_t v_j = ((size_t)0);
size_t stop = (t_127 = sl_arity(v_self, v_group), sub(t_127, ((size_t)1)));
for (; v_j < stop; ++v_j) {
Bytes v_name = sl_spelling(v_self, v_group, v_j);
(void)v_name;
sl_focus_bind(v_self, v_scope, sl_child(v_self, v_group, v_j));
if (v_callback) {
{
(t_154 = v_scope.f_callbacks, sl_map_put(t_154, v_name, ((size_t)1)));
}
}
if (v_context) {
{
(t_167 = v_scope.f_contexts, sl_map_put(t_167, v_name, ((size_t)1)));
}
}
}}
}}
sl_focus_walk(v_self, v_index, v_uses, v_scope, sl_child_at(v_self, v_d, sl_ChildIndex((t_192 = sl_arity(v_self, v_d.f_raw), sub(t_192, ((size_t)1))))));
}
}
static ty_CaseBuiltins sl_case_builtins(const Compiler * v_self) {
(void)v_self;
WordMap t_22;
WordMap t_35;
size_t t_48;
WordMap v_names = sl_word_map();
(void)v_names;
{
size_t v_i = ((size_t)0);
size_t stop = sl_map_len(v_self->f_signature_ids);
for (; v_i < stop; ++v_i) {
Bytes v_key = (t_22 = v_self->f_signature_ids, sl_map_key(t_22, v_i));
(void)v_key;
sl_map_put(v_names, v_key, (t_35 = v_self->f_signature_ids, sl_map_get(t_35, v_key)));
}}
return (t_48 = (v_self->f_signatures).len, sl_CaseBuiltins(v_names, t_48, (v_self->f_parameters).len));
}
static void sl_check_case_request(const Compiler * v_self, ty_NodeId v_decl) {
(void)v_self;
(void)v_decl;
size_t t_18;
size_t t_62;
Bytes t_71;
uint8_t t_82;
uint8_t t_94;
Bytes t_137;
size_t t_145;
Bytes t_167;
size_t t_176;
size_t t_196;
Bytes t_203;
{
ty_FocusOptions v_q = (v_self->f_config).f_query;
(void)v_q;
if (((t_18 = v_decl.f_raw, (t_18==((size_t)0))) || (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (sl_module_of(v_self, v_decl.f_raw)))).f_standard)) {
{
sl_focus_error(v_self, SL_BYTES("not_editable"), SL_BYTES("--add-case needs a tagged union in the project"));
}
}
Bytes v_tag = (v_q.f_cases).f_variant;
(void)v_tag;
ty_Lookahead v_token = sl_scan_one(v_tag, ((size_t)0), false);
(void)v_token;
bool v_payload = (t_62 = v_token.f_end, (t_62!=v_tag.len));
(void)v_payload;
if (((t_71 = v_token.f_kind, !equal(t_71, SL_BYTES("Name"))) || (v_payload && ((t_82 = at(v_tag, v_token.f_end), (t_82!=((size_t)40))) || (t_94 = at(v_tag, sub(v_tag.len, ((size_t)1))), (t_94!=((size_t)41))))))) {
{
sl_focus_error(v_self, SL_BYTES("invalid_case"), SL_BYTES("--add-case expects one variant such as Cancelled or Timeout(usize)"));
}
}
Bytes v_binding = (v_q.f_cases).f_binding;
(void)v_binding;
if (!equal(v_binding, SL_BYTES(""))) {
{
ty_Lookahead v_name = sl_scan_one(v_binding, ((size_t)0), false);
(void)v_name;
if ((((!v_payload) || (t_137 = v_name.f_kind, !equal(t_137, SL_BYTES("Name")))) || (t_145 = v_name.f_end, (t_145!=v_binding.len)))) {
{
sl_focus_error(v_self, SL_BYTES("invalid_case"), SL_BYTES("--bind needs one name and a case with a payload"));
}
}
}
} else {
if ((v_payload && ((t_167 = (v_q.f_cases).f_arm, !equal(t_167, SL_BYTES(""))) || (t_176 = (v_q.f_cases).f_overrides, (t_176!=((size_t)0)))))) {
{
sl_focus_error(v_self, SL_BYTES("invalid_case"), SL_BYTES("give the payload a name with --bind"));
}
}
}
if (((t_196 = (v_q.f_cases).f_overrides, (t_196!=((size_t)0))) && (t_203 = v_q.f_against, equal(t_203, SL_BYTES(""))))) {
{
sl_focus_error(v_self, SL_BYTES("revision_required"), SL_BYTES("--arm-at requires --against with the --matches revision"));
}
}
}
}
static Bytes sl_case_trim(Bytes v_s) {
(void)v_s;
size_t v_start = sl_skip_any(v_s, ((size_t)0), SL_BYTES(" \t\r\n"));
(void)v_start;
size_t v_end = v_s.len;
(void)v_end;
while (((v_end>v_start) && sl_contains(SL_BYTES(" \t\r\n"), at(v_s, sub(v_end, ((size_t)1)))))) {
size_t before = v_end;
v_end = sub(v_end, ((size_t)1));
require(v_end < before, "loop measure did not decrease");
}
return slice(v_s, v_start, v_end);
}
static Bytes sl_case_indent(Bytes v_src, size_t v_at) {
(void)v_src;
(void)v_at;
size_t v_start = v_at;
(void)v_start;
while (((v_start>((size_t)0)) && sl_contains(SL_BYTES(" \t"), at(v_src, sub(v_start, ((size_t)1)))))) {
size_t before = v_start;
v_start = sub(v_start, ((size_t)1));
require(v_start < before, "loop measure did not decrease");
}
return (((v_start==((size_t)0)) || sl_contains(SL_BYTES("\r\n"), at(v_src, sub(v_start, ((size_t)1))))) ? slice(v_src, v_start, v_at) : SL_BYTES("  "));
}
static Bytes sl_case_newline(Bytes v_src, size_t v_at) {
(void)v_src;
(void)v_at;
return (sl_starts_with(v_src, v_at, SL_BYTES("\r\n")) ? SL_BYTES("\r\n") : (sl_starts_with(v_src, v_at, SL_BYTES("\r")) ? SL_BYTES("\r") : SL_BYTES("\n")));
}
static void sl_case_change(Compiler * v_self, WordMap v_changes, size_t v_parent, size_t v_start, size_t v_end, Bytes v_text, Bytes v_added, size_t v_site) {
(void)v_self;
(void)v_changes;
(void)v_parent;
(void)v_start;
(void)v_end;
(void)v_text;
(void)v_added;
(void)v_site;
ty_FileId t_28;
ty_ByteOffset t_32;
bool t_67;
Bytes t_92;
{
ty_Span v_span = (t_28 = sl_FileId(sl_module_of(v_self, v_parent)), t_32 = sl_ByteOffset(v_start), sl_Span(t_28, t_32, sl_ByteOffset(v_end)));
(void)v_span;
if ((SL_VEC_AT(ty_SourceFile, v_self->f_modules, ((v_span.f_file).f_raw))).f_standard) {
{
sl_focus_error(v_self, SL_BYTES("not_editable"), SL_BYTES("case previews cannot edit the standard library"));
}
}
(t_67 = (!sl_map_has(v_changes, sl_number_text(v_parent))), sl_ensure(t_67, SL_BYTES("two case edits share a parent")));
SL_VEC_PUSH(ty_CaseEdit, &v_self->f_case_edits, (sl_CaseEdit(v_span, v_text, v_added, v_site)));
(t_92 = sl_number_text(v_parent), sl_map_put(v_changes, t_92, (v_self->f_case_edits).len));
}
}
static void sl_case_arm(Compiler * v_self, WordMap v_changes, size_t v_id, size_t v_site, Bytes v_value) {
(void)v_self;
(void)v_changes;
(void)v_id;
(void)v_site;
(void)v_value;
size_t t_31;
size_t t_47;
Bytes t_87;
Bytes t_107;
Bytes t_114;
Bytes t_222;
{
Bytes v_src = sl_node_source(v_self, sl_module_of(v_self, v_id));
(void)v_src;
size_t v_last = sl_child(v_self, v_id, (t_31 = sl_arity(v_self, v_id), sub(t_31, ((size_t)1))));
(void)v_last;
size_t v_start = sl_source_end(v_self, v_last);
(void)v_start;
size_t v_close = (t_47 = sl_source_end(v_self, v_id), sub(t_47, ((size_t)1)));
(void)v_close;
Bytes v_gap = slice(v_src, v_start, v_close);
(void)v_gap;
size_t v_line = sl_find_any(v_gap, ((size_t)0), SL_BYTES("\r\n"));
(void)v_line;
ty_CaseOptions v_q = ((v_self->f_config).f_query).f_cases;
(void)v_q;
Bytes v_tag = v_q.f_variant;
(void)v_tag;
Bytes v_label = ((t_87 = v_q.f_binding, equal(t_87, SL_BYTES(""))) ? v_tag : (t_107 = slice(v_tag, ((size_t)0), (sl_scan_one(v_tag, ((size_t)0), false)).f_end), sl_join_bytes(t_107, sl_join_bytes(SL_BYTES("("), (t_114 = v_q.f_binding, sl_join_bytes(t_114, SL_BYTES(")")))))));
(void)v_label;
Bytes v_added = sl_join_bytes(v_label, sl_join_bytes(SL_BYTES(" => "), sl_case_trim(v_value)));
(void)v_added;
Buffer v_dst = sl_buffer();
(void)v_dst;
sl_buf_append(v_dst, SL_BYTES(","));
size_t v_end = v_start;
(void)v_end;
if (v_line==v_gap.len) {
sl_buf_append(v_dst, SL_BYTES(" "));
} else {
{
v_end = add(v_start, v_line);
sl_buf_append(v_dst, slice(v_gap, ((size_t)0), v_line));
sl_buf_append(v_dst, sl_case_newline(v_gap, v_line));
sl_buf_append(v_dst, sl_case_indent(v_src, sl_source_start(v_self, v_last)));
}
}
sl_buf_append(v_dst, v_added);
(t_222 = sl_buf_take_bytes(v_dst), sl_case_change(v_self, v_changes, v_id, v_start, v_end, t_222, v_added, v_site));
}
}
static void sl_case_main_block(Compiler * v_self, WordMap v_changes, size_t v_d, Bytes v_call) {
(void)v_self;
(void)v_changes;
(void)v_d;
(void)v_call;
size_t t_22;
size_t t_38;
size_t t_133;
size_t t_152;
size_t t_219;
Bytes t_223;
{
size_t v_body = sl_child(v_self, v_d, (t_22 = sl_arity(v_self, v_d), sub(t_22, ((size_t)1))));
(void)v_body;
Bytes v_src = sl_node_source(v_self, ((size_t)0));
(void)v_src;
size_t v_close = (t_38 = sl_source_end(v_self, v_body), sub(t_38, ((size_t)1)));
(void)v_close;
size_t v_pos = v_close;
(void)v_pos;
while (((v_pos>((size_t)0)) && sl_contains(SL_BYTES(" \t"), at(v_src, sub(v_pos, ((size_t)1)))))) {
size_t before = v_pos;
v_pos = sub(v_pos, ((size_t)1));
require(v_pos < before, "loop measure did not decrease");
}
bool v_multiline = ((v_pos>((size_t)0)) && sl_contains(SL_BYTES("\r\n"), at(v_src, sub(v_pos, ((size_t)1)))));
(void)v_multiline;
size_t v_line = (v_multiline ? sub(v_pos, ((size_t)1)) : sl_find_any(v_src, ((size_t)0), SL_BYTES("\r\n")));
(void)v_line;
Bytes v_eol = sl_case_newline(v_src, (((v_multiline && (v_line>((size_t)0))) && (t_133 = sub(v_line, ((size_t)1)), sl_starts_with(v_src, t_133, SL_BYTES("\r\n")))) ? sub(v_line, ((size_t)1)) : v_line));
(void)v_eol;
Bytes v_indent = ((t_152 = sl_arity(v_self, v_body), (t_152>((size_t)0))) ? sl_case_indent(v_src, sl_source_start(v_self, sl_child(v_self, v_body, ((size_t)0)))) : SL_BYTES("  "));
(void)v_indent;
Buffer v_dst = sl_buffer();
(void)v_dst;
if ((!v_multiline)) {
{
sl_buf_append(v_dst, v_eol);
}
}
sl_buf_append(v_dst, v_indent);
sl_buf_append(v_dst, v_call);
sl_buf_append(v_dst, v_eol);
(t_219 = (v_multiline ? v_pos : v_close), t_223 = sl_buf_take_bytes(v_dst), sl_case_change(v_self, v_changes, v_body, v_pos, t_219, t_223, v_call, ((size_t)0)));
}
}
static void sl_wrap_main(Compiler * v_self, WordMap v_changes, size_t v_d, Bytes v_call, bool v_opening) {
(void)v_self;
(void)v_changes;
(void)v_d;
(void)v_call;
(void)v_opening;
ty_Span t_72;
ty_FileId t_67;
Bytes t_78;
{
Bytes v_src = sl_node_source(v_self, ((size_t)0));
(void)v_src;
Bytes v_eol = sl_case_newline(v_src, sl_find_any(v_src, ((size_t)0), SL_BYTES("\r\n")));
(void)v_eol;
Bytes v_indent = sl_join_bytes(v_eol, SL_BYTES("  "));
(void)v_indent;
if (v_opening) {
{
ty_ByteOffset v_start = (sl_focus_body(v_self, sl_NodeId(v_d))).f_start;
(void)v_start;
SL_VEC_PUSH(ty_CaseEdit, &v_self->f_case_edits, ((t_72 = (t_67 = sl_FileId(((size_t)0)), sl_Span(t_67, v_start, v_start)), t_78 = sl_join_bytes(SL_BYTES("{"), v_indent), sl_CaseEdit(t_72, t_78, SL_BYTES(""), ((size_t)0)))));
}
} else {
{
size_t v_last = sl_source_end(v_self, v_d);
(void)v_last;
size_t v_tail = sl_skip_any(v_src, v_last, SL_BYTES(" \t"));
(void)v_tail;
size_t v_pos = (sl_starts_with(v_src, v_tail, SL_BYTES("//")) ? sl_find_any(v_src, v_tail, SL_BYTES("\r\n")) : v_last);
(void)v_pos;
Bytes v_text = sl_join_bytes(v_indent, sl_join_bytes(v_call, sl_join_bytes(v_eol, SL_BYTES("}"))));
(void)v_text;
sl_case_change(v_self, v_changes, v_d, v_pos, v_pos, v_text, v_call, ((size_t)0));
}
}
}
}
static void sl_plan_case(Compiler * v_self, ty_CasePlan v_plan, Bytes v_shared) {
(void)v_self;
(void)v_plan;
(void)v_shared;
Bytes t_49;
bool t_140;
size_t t_135;
Bytes t_200;
Bytes t_203;
Bytes t_223;
Bytes t_236;
size_t t_257;
size_t t_253;
ty_Type t_269;
size_t t_300;
Bytes t_387;
{
ty_CaseOptions v_q = ((v_self->f_config).f_query).f_cases;
(void)v_q;
WordMap v_changes = v_plan.f_changes;
(void)v_changes;
WordMap v_sites = v_plan.f_before;
(void)v_sites;
SlopVec v_rows = sl_checked_matches(v_self, v_sites);
(void)v_rows;
WordMap v_overrides = sl_word_map();
(void)v_overrides;
{
size_t v_i = ((size_t)0);
size_t stop = sl_argc();
for (; v_i < stop; ++v_i) {
if ((t_49 = sl_arg(v_i), equal(t_49, SL_BYTES("--arm-at")))) {
{
Bytes v_key = sl_arg(SL_NEXT_PROVEN(v_i, ((size_t)1)));
(void)v_key;
size_t v_site = (sl_focus_offset(v_self, v_key)).f_raw;
(void)v_site;
if ((((v_site==((size_t)0)) || (v_site>sl_map_len(v_sites))) || !equal(v_key, sl_number_text(v_site)))) {
{
sl_focus_error(v_self, SL_BYTES("unknown_site"), SL_BYTES("expected a site number from --matches --json"));
}
}
if (sl_map_has(v_overrides, v_key)) {
{
sl_focus_error(v_self, SL_BYTES("duplicate_site"), SL_BYTES("supply one expression per site"));
}
}
sl_map_put(v_overrides, v_key, add(v_i, ((size_t)2)));
}
}
}}
(t_140 = (t_135 = sl_map_len(v_overrides), (t_135==v_q.f_overrides)), sl_ensure(t_140, SL_BYTES("--arm-at options differ from read_options")));
{
size_t v_file = ((size_t)0);
size_t stop = sl_module_count(v_self);
for (; v_file < stop; ++v_file) {
size_t v_unit = sl_module_root(v_self, v_file);
(void)v_unit;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_unit);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_unit, v_i);
(void)v_d;
if (v_d==(v_self->f_match_subject).f_raw) {
{
size_t v_pos = sl_source_end(v_self, v_d);
(void)v_pos;
(t_200 = sl_join_bytes(SL_BYTES(" | "), v_q.f_variant), t_203 = v_q.f_variant, sl_case_change(v_self, v_changes, v_d, v_pos, v_pos, t_200, t_203, ((size_t)0)));
}
} else {
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
bool v_append = (((v_file==((size_t)0)) && (t_223 = v_q.f_call, !equal(t_223, SL_BYTES("")))) && (t_236 = sl_original(v_self, sl_child(v_self, v_d, ((size_t)0))), equal(t_236, SL_BYTES("main"))));
(void)v_append;
bool v_wrap = (v_append && (!(t_257 = sl_child(v_self, v_d, (t_253 = sl_arity(v_self, v_d), sub(t_253, ((size_t)1)))), sl_is_kind(v_self, t_257, sl_KBlock()))));
(void)v_wrap;
if ((v_append && (t_269 = sl_return_type(v_self, SL_BYTES("main")), (!eq_Type(t_269, sl_TUnit()))))) {
{
sl_focus_error(v_self, SL_BYTES("invalid_main"), SL_BYTES("--append-main expects main to return Unit"));
}
}
if (v_wrap) {
{
sl_wrap_main(v_self, v_changes, v_d, SL_BYTES(""), true);
}
}
{
size_t v_n = (t_300 = sl_signature_end(v_self, v_d), add(t_300, ((size_t)1)));
size_t stop = v_d;
for (; v_n < stop; ++v_n) {
if (sl_is_kind(v_self, v_n, sl_KMatch())) {
{
size_t v_site = sl_map_get(v_sites, sl_match_key(v_self, v_n));
(void)v_site;
if (v_site!=((size_t)0)) {
{
size_t v_index = sl_map_get(v_overrides, sl_number_text(v_site));
(void)v_index;
Bytes v_value = ((v_index==((size_t)0)) ? v_shared : sl_arg(v_index));
(void)v_value;
if (!equal(v_value, SL_BYTES(""))) {
{
sl_case_arm(v_self, v_changes, v_n, v_site, v_value);
}
}
}
}
}
}
}}
if (v_wrap) {
(t_387 = sl_case_trim(v_q.f_call), sl_wrap_main(v_self, v_changes, v_d, t_387, false));
} else {
if (v_append) {
{
sl_case_main_block(v_self, v_changes, v_d, sl_case_trim(v_q.f_call));
}
}
}
}
}
}
}}
}}
slop_vec_drop(&v_rows);
}
}
static void sl_isolate_case(Compiler * v_self, ty_CasePlan v_plan, size_t v_before, size_t v_after) {
(void)v_self;
(void)v_plan;
(void)v_before;
(void)v_after;
WordMap t_58;
ty_NodeKind t_92;
bool t_100;
size_t t_111;
size_t t_175;
size_t t_197;
ty_NodeKind t_228;
Bytes t_236;
WordMap t_287;
WordMap t_303;
Bytes t_307;
size_t t_361;
size_t t_368;
{
sl_restore_lambda(v_self, v_before);
ty_NodeKind v_k = sl_node_kind(v_self, v_before);
(void)v_k;
bool v_editable = ((((eq_NodeKind(v_k, sl_KTags())) || (eq_NodeKind(v_k, sl_KMatch()))) || (eq_NodeKind(v_k, sl_KBlock()))) || (eq_NodeKind(v_k, sl_KFunction())));
(void)v_editable;
size_t v_extra = (v_editable ? (t_58 = v_plan.f_changes, sl_map_get(t_58, sl_number_text(v_before))) : ((size_t)0));
(void)v_extra;
size_t v_count = sl_arity(v_self, v_before);
(void)v_count;
bool v_wrapped = ((v_extra!=((size_t)0)) && (eq_NodeKind(v_k, sl_KFunction())));
(void)v_wrapped;
if ((((t_92 = sl_node_kind(v_self, v_after), (!eq_NodeKind(t_92, v_k))) || (t_100 = sl_is_public(v_self, v_before), (t_100!=sl_is_public(v_self, v_after)))) || (t_111 = sl_arity(v_self, v_after), (t_111!=add(v_count, (((v_extra!=((size_t)0)) && (!v_wrapped)) ? ((size_t)1) : ((size_t)0))))))) {
{
sl_focus_error(v_self, SL_BYTES("escaped_case"), SL_BYTES("an edit changed syntax outside the requested case or call"));
}
}
if (v_extra!=((size_t)0)) {
{
size_t v_parent = (v_wrapped ? sl_child(v_self, v_after, sub(v_count, ((size_t)1))) : v_after);
(void)v_parent;
if ((v_wrapped && ((!sl_is_kind(v_self, v_parent, sl_KBlock())) || (t_175 = sl_arity(v_self, v_parent), (t_175!=((size_t)2)))))) {
{
sl_focus_error(v_self, SL_BYTES("escaped_case"), SL_BYTES("expected one extra call in main"));
}
}
size_t v_added = sl_child(v_self, v_parent, (t_197 = sl_arity(v_self, v_parent), sub(t_197, ((size_t)1))));
(void)v_added;
ty_NodeKind v_expected = ((eq_NodeKind(v_k, sl_KTags())) ? sl_KVariant() : ((eq_NodeKind(v_k, sl_KMatch())) ? sl_KArm() : sl_KCall()));
(void)v_expected;
if (((t_228 = sl_node_kind(v_self, v_added), (!eq_NodeKind(t_228, v_expected))) || (t_236 = sl_original(v_self, v_added), !equal(t_236, (SL_VEC_AT(ty_CaseEdit, v_self->f_case_edits, (sub(v_extra, ((size_t)1))))).f_added)))) {
{
sl_focus_error(v_self, SL_BYTES("escaped_case"), SL_BYTES("expected one case, one arm expression or one main call"));
}
}
if (eq_NodeKind(v_k, sl_KTags())) {
{
{
ty_NodeId value = sl_NodeId(v_after);
v_self->f_match_subject = value;
}
}
}
}
}
if (eq_NodeKind(v_k, sl_KMatch())) {
{
size_t v_site = (t_287 = v_plan.f_before, sl_map_get(t_287, sl_match_key(v_self, v_before)));
(void)v_site;
if (v_site!=((size_t)0)) {
{
(t_303 = v_plan.f_after, t_307 = sl_match_key(v_self, v_after), sl_map_put(t_303, t_307, v_site));
}
}
}
}
if (eq_NodeKind(v_k, sl_KUse())) {
{
{
size_t pos = v_after;
ty_NodeLink value = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_before))).f_link;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_link = value;
}
}
}
{
size_t v_i = ((size_t)0);
size_t stop = v_count;
for (; v_i < stop; ++v_i) {
size_t v_item = sl_child(v_self, v_after, v_i);
(void)v_item;
(t_361 = sl_child(v_self, v_before, v_i), sl_isolate_case(v_self, v_plan, t_361, ((v_wrapped && (t_368 = SL_NEXT_PROVEN(v_i, ((size_t)1)), (t_368==v_count))) ? sl_child(v_self, v_item, ((size_t)0)) : v_item)));
}}
}
}
static void sl_reparse_case(Compiler * v_self, ty_CasePlan v_plan, ty_CaseBuiltins v_base) {
(void)v_self;
(void)v_plan;
(void)v_base;
size_t t_68;
size_t t_78;
bool t_130;
size_t t_124;
size_t t_221;
bool t_259;
size_t t_296;
size_t t_319;
{
sl_restore_filters(v_self);
size_t v_next = ((size_t)0);
(void)v_next;
{
size_t v_i = ((size_t)0);
size_t stop = sl_module_count(v_self);
for (; v_i < stop; ++v_i) {
ty_SourceFile v_file = SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_i));
(void)v_file;
Bytes v_src = v_file.f_disk;
(void)v_src;
size_t v_first = v_next;
(void)v_first;
Buffer v_dst = sl_buffer();
(void)v_dst;
size_t v_pos = ((size_t)0);
(void)v_pos;
while (((v_next<(v_self->f_case_edits).len) && (t_68 = (((SL_VEC_AT(ty_CaseEdit, v_self->f_case_edits, (v_next))).f_span).f_file).f_raw, (t_68==v_i)))) {
size_t before = (t_78 = (v_self->f_case_edits).len, sub(t_78, v_next));
ty_CaseEdit v_edit = SL_VEC_AT(ty_CaseEdit, v_self->f_case_edits, (v_next));
(void)v_edit;
size_t v_start = ((v_edit.f_span).f_start).f_raw;
(void)v_start;
(t_130 = (((v_pos<=v_start) && (v_start<=((v_edit.f_span).f_end).f_raw)) && (t_124 = ((v_edit.f_span).f_end).f_raw, (t_124<=v_src.len))), sl_ensure(t_130, SL_BYTES("overlapping case edits")));
sl_buf_append(v_dst, slice(v_src, v_pos, v_start));
sl_buf_append(v_dst, v_edit.f_text);
v_pos = ((v_edit.f_span).f_end).f_raw;
v_next = add(v_next, ((size_t)1));
require((t_78 = (v_self->f_case_edits).len, sub(t_78, v_next)) < before, "loop measure did not decrease");
}
if (v_next>v_first) {
{
sl_buf_append(v_dst, slice(v_src, v_pos, v_src.len));
{
size_t pos = v_i;
Bytes value = sl_buf_take_bytes(v_dst);
SL_STATE_SLOT(ty_SourceFile, v_self->f_modules, pos).f_source = value;
}
}
}
{
ty_FileId value = sl_FileId(v_i);
v_self->f_current_file = value;
}
sl_parse_source(v_self, sl_node_source(v_self, v_i));
(t_221 = (v_file.f_root).f_raw, sl_isolate_case(v_self, v_plan, t_221, sl_root(v_self)));
{
size_t pos = v_i;
ty_NodeId value = sl_NodeId(sl_root(v_self));
SL_STATE_SLOT(ty_SourceFile, v_self->f_modules, pos).f_root = value;
}
{
size_t pos = v_i;
size_t value = ((size_t)0);
SL_STATE_SLOT(ty_SourceFile, v_self->f_modules, pos).f_bindings = value;
}
}}
(t_259 = (v_next==(v_self->f_case_edits).len), sl_ensure(t_259, SL_BYTES("unused case edits")));
sl_collect_declarations(v_self);
{
ty_NodeId value = sl_focus_unit(v_self, sl_FileId(((size_t)0)));
v_self->f_focus_unit_id = value;
}
{
bool value = false;
v_self->f_indexed = value;
}
slop_vec_reset(&v_self->f_symbols);
{
WordMap value = v_base.f_names;
v_self->f_signature_ids = value;
}
while (t_296 = (v_self->f_signatures).len, (t_296>v_base.f_signatures)) {
size_t before = (v_self->f_signatures).len;
ty_Signature v_removed = SL_VEC_POP(ty_Signature, &v_self->f_signatures);
(void)v_removed;
require((v_self->f_signatures).len < before, "loop measure did not decrease");
}
while (t_319 = (v_self->f_parameters).len, (t_319>v_base.f_parameters)) {
size_t before = (v_self->f_parameters).len;
ty_Type v_removed = SL_VEC_POP(ty_Type, &v_self->f_parameters);
(void)v_removed;
require((v_self->f_parameters).len < before, "loop measure did not decrease");
}
slop_vec_reset(&v_self->f_uses);
slop_vec_reset(&v_self->f_arguments);
slop_vec_reset(&v_self->f_instances);
{
ty_NodeId value = sl_NodeId(((size_t)0));
v_self->f_copied_pattern = value;
}
{
size_t value = ((size_t)0);
v_self->f_cloned_nodes = value;
}
{
bool value = false;
v_self->f_has_captures = value;
}
{
bool value = false;
v_self->f_copy_ready = value;
}
{
size_t value = ((size_t)0);
v_self->f_root_capacity = value;
}
{
SlopVec value = sl_collect_templates(v_self);
slop_vec_drop(&v_self->f_templates);
v_self->f_templates = value;
}
sl_check_unit(v_self);
}
}
static void sl_case_output(Compiler * v_self, Bytes v_revision, WordMap v_sites) {
(void)v_self;
(void)v_revision;
(void)v_sites;
size_t t_147;
Bytes t_217;
size_t t_224;
size_t t_255;
{
ty_FocusOptions v_q = (v_self->f_config).f_query;
(void)v_q;
Buffer v_dst = sl_buffer();
(void)v_dst;
if ((v_self->f_config).f_json) {
{
sl_buf_append(v_dst, SL_BYTES("{\"version\":1,\"checked\":"));
sl_json_string(v_dst, v_q.f_name);
sl_json_detail(v_dst, SL_BYTES("revision"), v_revision);
sl_json_detail(v_dst, SL_BYTES("case"), (v_q.f_cases).f_variant);
sl_buf_append(v_dst, SL_BYTES(",\"edits\":["));
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_case_edits).len;
for (; v_i < stop; ++v_i) {
ty_CaseEdit v_edit = SL_VEC_AT(ty_CaseEdit, v_self->f_case_edits, (v_i));
(void)v_edit;
if (v_i!=((size_t)0)) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_buf_append(v_dst, SL_BYTES("{\"file\":"));
sl_json_string(v_dst, (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (((v_edit.f_span).f_file).f_raw))).f_path);
sl_driver_number(v_dst, SL_BYTES(",\"start\":"), ((v_edit.f_span).f_start).f_raw);
sl_driver_number(v_dst, SL_BYTES(",\"end\":"), ((v_edit.f_span).f_end).f_raw);
if (t_147 = v_edit.f_site, (t_147!=((size_t)0))) {
{
sl_driver_number(v_dst, SL_BYTES(",\"site\":"), v_edit.f_site);
}
}
sl_buf_append(v_dst, SL_BYTES(",\"text\":"));
sl_json_string(v_dst, v_edit.f_text);
sl_buf_append(v_dst, SL_BYTES("}"));
}}
sl_buf_append(v_dst, SL_BYTES("],\"matches\":["));
sl_focus_sites(v_self, v_dst, v_sites);
sl_buf_append(v_dst, SL_BYTES("]}\n"));
}
} else {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_module_count(v_self);
for (; v_i < stop; ++v_i) {
ty_SourceFile v_file = SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_i));
(void)v_file;
if ((t_217 = v_file.f_source, !equal(t_217, v_file.f_disk))) {
{
if (t_224 = sl_module_count(v_self), (t_224>((size_t)1))) {
{
sl_buf_append(v_dst, SL_BYTES("// "));
sl_focus_line(v_dst, sl_module_label(v_self, sl_FileId(v_i)));
}
}
sl_buf_append(v_dst, v_file.f_source);
if (t_255 = sl_module_count(v_self), (t_255>((size_t)1))) {
{
sl_buf_append(v_dst, SL_BYTES("\n"));
}
}
}
}
}}
}
}
sl_focus_current(v_self, sl_node_source(v_self, ((size_t)0)));
sl_buf_write(v_dst);
}
}
static void sl_preview_case(Compiler * v_self, Bytes v_revision) {
(void)v_self;
(void)v_revision;
size_t t_19;
Bytes t_44;
WordMap t_67;
WordMap t_69;
size_t t_90;
{
ty_CaseBuiltins v_base = sl_case_builtins(v_self);
(void)v_base;
sl_check_unit(v_self);
if (t_19 = (v_self->f_omissions).len, (t_19>((size_t)0))) {
{
sl_match_report(v_self, v_revision, sl_word_map());
}
}
ty_FocusOptions v_q = (v_self->f_config).f_query;
(void)v_q;
Bytes v_shared = ((t_44 = (v_q.f_cases).f_arm, equal(t_44, SL_BYTES("-"))) ? sl_input_bytes() : (v_q.f_cases).f_arm);
(void)v_shared;
sl_focus_current(v_self, sl_node_source(v_self, ((size_t)0)));
ty_CasePlan v_plan = (t_67 = sl_word_map(), t_69 = sl_word_map(), sl_CasePlan(t_67, t_69, sl_word_map()));
(void)v_plan;
sl_plan_case(v_self, v_plan, v_shared);
sl_reparse_case(v_self, v_plan, v_base);
if (t_90 = (v_self->f_omissions).len, (t_90>((size_t)0))) {
sl_match_report(v_self, v_revision, v_plan.f_after);
} else {
{
sl_emit_program(v_self);
if (v_q.f_emit) {
{
sl_focus_current(v_self, sl_node_source(v_self, ((size_t)0)));
sl_buf_write(v_self->f_output);
}
} else {
sl_case_output(v_self, v_revision, v_plan.f_after);
}
}
}
}
}
static void sl_focus_part(Compiler * v_self, Buffer v_dst, Bytes v_path) {
(void)v_self;
(void)v_dst;
(void)v_path;
size_t t_21;
{
ty_SourceRead v_read = sl_checked_read(v_path, false);
(void)v_read;
if (t_21 = v_read.f_fault, (t_21!=((size_t)0))) {
{
sl_focus_error(v_self, SL_BYTES("source_read"), sl_join_bytes(SL_BYTES("cannot read compiler source "), v_path));
}
}
ty_ByteOffset v_start = sl_ByteOffset(sl_buf_size(v_dst));
(void)v_start;
sl_buf_append(v_dst, v_read.f_data);
SL_VEC_PUSH(ty_SourcePart, &v_self->f_parts, (sl_SourcePart(v_path, v_start, sl_ByteOffset(sl_buf_size(v_dst)))));
}
}
static WordMap sl_focus_paths(const Compiler * v_self) {
(void)v_self;
Bytes t_15;
Bytes t_53;
Bytes t_65;
size_t t_84;
size_t t_77;
size_t t_92;
size_t t_102;
Bytes t_148;
size_t t_144;
Bytes t_176;
Bytes v_dir = sl_real_path((t_15 = ((v_self->f_config).f_query).f_project, sl_join_bytes(t_15, SL_BYTES("/compiler"))));
(void)v_dir;
if ((equal(v_dir, SL_BYTES("")) || (!sl_is_directory(v_dir)))) {
{
sl_focus_error(v_self, SL_BYTES("source_dir"), SL_BYTES("missing compiler directory"));
}
}
WordMap v_paths = sl_word_map();
(void)v_paths;
(t_53 = sl_join_bytes(v_dir, SL_BYTES("/tokenizer.slop")), sl_map_put(v_paths, t_53, ((size_t)1)));
(t_65 = sl_join_bytes(v_dir, SL_BYTES("/parser.slop")), sl_map_put(v_paths, t_65, ((size_t)1)));
PathTree v_files = (t_84 = (t_77 = add(((size_t)1), ((size_t)32)), add(t_77, sl_mul(((size_t)2), ((size_t)65536)))), sl_scan_tree(v_dir, t_84, ((size_t)1)));
(void)v_files;
if (((t_92 = sl_tree_len(v_files), (t_92==((size_t)0))) || (t_102 = sl_tree_error(v_files, ((size_t)0)), (t_102!=((size_t)0))))) {
{
sl_focus_error(v_self, SL_BYTES("source_dir"), SL_BYTES("cannot list compiler directory"));
}
}
{
size_t v_i = ((size_t)1);
size_t stop = sl_tree_len(v_files);
for (; v_i < stop; ++v_i) {
Bytes v_name = sl_tree_name(v_files, v_i);
(void)v_name;
if (((((v_name.len>=((size_t)5)) && (t_148 = (t_144 = sub(v_name.len, ((size_t)5)), slice(v_name, t_144, v_name.len)), equal(t_148, SL_BYTES(".slop")))) && !equal(v_name, SL_BYTES("tokenizer.slop"))) && !equal(v_name, SL_BYTES("parser.slop")))) {
{
(t_176 = sl_tree_path(v_files, v_i), sl_map_put(v_paths, t_176, ((size_t)1)));
}
}
}}
return v_paths;
}
static void sl_focus_sources(Compiler * v_self) {
(void)v_self;
{
WordMap v_paths = sl_focus_paths(v_self);
(void)v_paths;
Buffer v_dst = sl_buffer();
(void)v_dst;
{
size_t v_i = ((size_t)0);
size_t stop = sl_map_len(v_paths);
for (; v_i < stop; ++v_i) {
sl_focus_part(v_self, v_dst, sl_map_key(v_paths, v_i));
}}
{
Bytes value = sl_buf_take_bytes(v_dst);
v_self->f_source = value;
}
sl_parse_source(v_self, v_self->f_source);
sl_no_imports(v_self);
}
}
static ty_SourcePart sl_focus_location(const Compiler * v_self, ty_Span v_span) {
(void)v_self;
(void)v_span;
ty_ByteOffset t_16;
size_t t_31;
Bytes t_48;
ty_ByteOffset t_51;
size_t t_105;
size_t t_125;
Bytes t_135;
ty_ByteOffset t_139;
ty_SourcePart v_part = (t_16 = sl_ByteOffset(((size_t)0)), sl_SourcePart(SL_BYTES(""), t_16, sl_ByteOffset((sl_node_source(v_self, (v_span.f_file).f_raw)).len)));
(void)v_part;
if (t_31 = sl_module_count(v_self), (t_31>((size_t)0))) {
{
v_part = (t_48 = (SL_VEC_AT(ty_SourceFile, v_self->f_modules, ((v_span.f_file).f_raw))).f_path, t_51 = v_part.f_start, sl_SourcePart(t_48, t_51, v_part.f_end));
}
} else {
{
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_parts).len;
for (; v_i < stop; ++v_i) {
ty_SourcePart v_p = SL_VEC_AT(ty_SourcePart, v_self->f_parts, (v_i));
(void)v_p;
size_t v_start = sl_shifted(v_self, (v_p.f_start).f_raw);
(void)v_start;
size_t v_end = sl_shifted(v_self, (v_p.f_end).f_raw);
(void)v_end;
if ((((v_start<=(v_span.f_start).f_raw) && ((t_105 = (v_span.f_start).f_raw, (t_105<v_end)) || (v_end==(v_self->f_source).len))) && (t_125 = (v_span.f_end).f_raw, (t_125<=v_end)))) {
{
v_part = (t_135 = v_p.f_path, t_139 = sl_ByteOffset(v_start), sl_SourcePart(t_135, t_139, sl_ByteOffset(v_end)));
}
}
}}
}
}
return v_part;
}
static ty_Span sl_focus_body(const Compiler * v_self, ty_NodeId v_d) {
(void)v_self;
(void)v_d;
size_t t_36;
size_t t_33;
ty_FileId t_44;
ty_ByteOffset t_48;
ty_Span v_span = sl_source_span(v_self, v_d);
(void)v_span;
Bytes v_src = sl_node_source(v_self, (v_span.f_file).f_raw);
(void)v_src;
size_t v_start = (t_36 = (t_33 = (sl_focus_separator(v_self, v_d)).f_raw, add(t_33, ((size_t)1))), sl_skip_any(v_src, t_36, SL_BYTES(" \t\r\n")));
(void)v_start;
return (t_44 = v_span.f_file, t_48 = sl_ByteOffset(v_start), sl_Span(t_44, t_48, v_span.f_end));
}
static void sl_focus_range(Buffer v_dst, Bytes v_key, ty_SourcePart v_part, ty_ByteOffset v_start, ty_ByteOffset v_end) {
(void)v_dst;
(void)v_key;
(void)v_part;
(void)v_start;
(void)v_end;
size_t t_35;
size_t t_50;
{
sl_buf_append(v_dst, SL_BYTES(",\""));
sl_buf_append(v_dst, v_key);
sl_driver_number(v_dst, SL_BYTES("\":["), (t_35 = v_start.f_raw, sub(t_35, (v_part.f_start).f_raw)));
sl_driver_number(v_dst, SL_BYTES(","), (t_50 = v_end.f_raw, sub(t_50, (v_part.f_start).f_raw)));
sl_buf_append(v_dst, SL_BYTES("]"));
}
}
static ty_NodeId sl_focus_subject(const Compiler * v_self, ty_FocusIndex v_index, Bytes v_name) {
(void)v_self;
(void)v_index;
(void)v_name;
size_t t_22;
WordMap t_32;
ty_FileId t_42;
WordMap t_49;
WordMap t_57;
WordMap t_66;
ty_NodeId v_d = sl_focus_function(v_index, v_name);
(void)v_d;
return ((t_22 = v_d.f_raw, (t_22!=((size_t)0))) ? v_d : ((t_32 = v_index.f_types, sl_map_has(t_32, v_name)) ? (t_42 = sl_FileId(((size_t)0)), sl_focus_type(v_index, t_42, v_name)) : ((t_49 = v_index.f_cases, sl_map_has(t_49, v_name)) ? sl_NodeId((t_57 = v_index.f_cases, sl_map_get(t_57, v_name))) : sl_NodeId((t_66 = v_index.f_tokens, sl_map_get(t_66, v_name))))));
}
static void sl_focus_describe(const Compiler * v_self, Buffer v_dst, ty_NodeId v_d) {
(void)v_self;
(void)v_dst;
(void)v_d;
size_t t_29;
Bytes t_59;
ty_ByteOffset t_63;
ty_ByteOffset t_92;
size_t t_100;
ty_ByteOffset t_119;
{
ty_Span v_span = sl_source_span(v_self, v_d);
(void)v_span;
ty_SourcePart v_part = sl_focus_location(v_self, v_span);
(void)v_part;
size_t v_prefix = ((t_29 = (v_span.f_file).f_raw, (t_29==((size_t)0))) ? (((v_self->f_config).f_query).f_add_import).len : ((size_t)0));
(void)v_prefix;
ty_SourcePart v_disk = ((v_prefix==((size_t)0)) ? v_part : (t_59 = v_part.f_path, t_63 = sl_ByteOffset(v_prefix), sl_SourcePart(t_59, t_63, v_part.f_end)));
(void)v_disk;
sl_json_detail(v_dst, SL_BYTES("file"), v_part.f_path);
(t_92 = sl_ByteOffset(sl_outer_start(v_self, v_d.f_raw)), sl_focus_range(v_dst, SL_BYTES("declaration"), v_disk, t_92, v_span.f_end));
if ((t_100 = v_d.f_raw, sl_is_kind(v_self, t_100, sl_KFunction()))) {
{
ty_Span v_body = sl_focus_body(v_self, v_d);
(void)v_body;
(t_119 = v_body.f_start, sl_focus_range(v_dst, SL_BYTES("body"), v_disk, t_119, v_body.f_end));
}
}
}
}
static void sl_focus_output(const Compiler * v_self, ty_NodeId v_subject, Bytes v_context, Bytes v_revision, WordMap v_callers) {
(void)v_self;
(void)v_subject;
(void)v_context;
(void)v_revision;
(void)v_callers;
Bytes t_70;
size_t t_95;
size_t t_180;
size_t t_189;
Bytes t_211;
{
ty_FocusOptions v_query = (v_self->f_config).f_query;
(void)v_query;
Buffer v_dst = sl_buffer();
(void)v_dst;
if ((v_self->f_config).f_json) {
{
sl_buf_append(v_dst, SL_BYTES("{\"version\":1,\"name\":"));
sl_json_string(v_dst, v_query.f_name);
sl_json_detail(v_dst, SL_BYTES("revision"), v_revision);
if ((v_self->f_config).f_erase) {
{
sl_json_detail(v_dst, SL_BYTES("verification"), SL_BYTES("disabled"));
}
}
if ((t_70 = v_query.f_add_import, !equal(t_70, SL_BYTES("")))) {
{
sl_focus_changes(v_self, v_dst);
}
}
sl_buf_append(v_dst, (v_query.f_checked ? SL_BYTES(",\"checked\":true") : SL_BYTES(",\"checked\":false")));
if (t_95 = v_subject.f_raw, (t_95!=((size_t)0))) {
{
sl_focus_describe(v_self, v_dst, v_subject);
}
}
if ((v_query.f_group || v_query.f_callers)) {
{
sl_buf_append(v_dst, SL_BYTES(",\"callers\":["));
{
size_t v_i = ((size_t)0);
size_t stop = sl_map_len(v_callers);
for (; v_i < stop; ++v_i) {
if (v_i!=((size_t)0)) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_json_string(v_dst, sl_map_key(v_callers, v_i));
}}
sl_buf_append(v_dst, SL_BYTES("]"));
}
}
if ((!v_query.f_callers)) {
{
sl_json_detail(v_dst, SL_BYTES("context"), v_context);
}
}
if (((v_query.f_checked && (t_180 = v_subject.f_raw, (t_180!=((size_t)0)))) && (t_189 = v_subject.f_raw, sl_is_kind(v_self, t_189, sl_KFunction())))) {
{
sl_focus_facts(v_self, v_dst, v_subject);
}
}
sl_buf_append(v_dst, SL_BYTES("}\n"));
}
} else {
if ((t_211 = v_query.f_point, !equal(t_211, SL_BYTES("")))) {
sl_focus_facts(v_self, v_dst, v_subject);
} else {
if (v_query.f_callers) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_map_len(v_callers);
for (; v_i < stop; ++v_i) {
sl_focus_line(v_dst, sl_map_key(v_callers, v_i));
}}
}
} else {
sl_buf_append(v_dst, v_context);
}
}
}
sl_buf_write(v_dst);
}
}
static void sl_focus_request(Compiler * v_self) {
(void)v_self;
Bytes t_21;
Bytes t_35;
Bytes t_42;
{
ty_FocusOptions v_query = (v_self->f_config).f_query;
(void)v_query;
Bytes v_revision = (((v_self->f_config).f_json || (t_21 = v_query.f_against, !equal(t_21, SL_BYTES("")))) ? sl_focus_revision(v_self) : SL_BYTES(""));
(void)v_revision;
if (((t_35 = v_query.f_against, !equal(t_35, SL_BYTES(""))) && (t_42 = v_query.f_against, !equal(t_42, v_revision)))) {
{
sl_focus_stale(v_self);
}
}
ty_FocusIndex v_index = sl_focus_index(v_self);
(void)v_index;
if (v_query.f_across) {
sl_focus_graph(v_self, v_index, v_revision);
} else {
sl_focus_local(v_self, v_index, v_revision);
}
}
}
static void sl_focus_local(Compiler * v_self, ty_FocusIndex v_index, Bytes v_revision) {
(void)v_self;
(void)v_index;
(void)v_revision;
size_t t_34;
Bytes t_64;
ty_FocusEdit t_71;
size_t t_83;
size_t t_92;
size_t t_101;
Bytes t_118;
size_t t_125;
size_t t_133;
ty_FocusEdit t_182;
Bytes t_230;
Bytes t_266;
Bytes t_283;
{
ty_FocusOptions v_query = (v_self->f_config).f_query;
(void)v_query;
Bytes v_name = v_query.f_name;
(void)v_name;
ty_NodeId v_d = sl_focus_subject(v_self, v_index, v_name);
(void)v_d;
if ((((t_34 = v_d.f_raw, (t_34==((size_t)0))) && (!sl_focus_builtin(v_self, v_name))) && (!v_query.f_matches))) {
{
sl_focus_error(v_self, SL_BYTES("unknown_function"), sl_join_bytes(SL_BYTES("unknown function "), v_name));
}
}
if (((((t_64 = v_query.f_add_import, !equal(t_64, SL_BYTES(""))) || (t_71 = v_query.f_edit, (!eq_FocusEdit(t_71, sl_NoEdit())))) || v_query.f_proof) && (((t_83 = v_d.f_raw, (t_83==((size_t)0))) || (t_92 = sl_module_of(v_self, v_d.f_raw), (t_92!=((size_t)0)))) || (!(t_101 = v_d.f_raw, sl_is_kind(v_self, t_101, sl_KFunction())))))) {
{
sl_focus_error(v_self, SL_BYTES("not_editable"), SL_BYTES("expected a function defined in the entry source"));
}
}
if (((t_118 = v_query.f_point, !equal(t_118, SL_BYTES(""))) && ((t_125 = v_d.f_raw, (t_125==((size_t)0))) || (!(t_133 = v_d.f_raw, sl_is_kind(v_self, t_133, sl_KFunction())))))) {
{
sl_focus_error(v_self, SL_BYTES("not_function"), SL_BYTES("--at expects a function"));
}
}
if ((((v_self->f_config).f_erase && (!(v_self->f_config).f_json)) && (!v_query.f_emit))) {
{
sl_err_bytes(SL_BYTES("verification disabled (--no-verify)\n"));
}
}
if (v_query.f_matches) {
sl_focus_matches(v_self, v_index, v_revision);
} else {
if (t_182 = v_query.f_edit, (!eq_FocusEdit(t_182, sl_NoEdit()))) {
sl_focus_edit(v_self, v_d, v_revision);
} else {
if (v_query.f_proof) {
sl_focus_proof(v_self, v_d, v_revision, sl_node_source(v_self, ((size_t)0)));
} else {
{
WordMap v_callers = ((v_query.f_group || v_query.f_callers) ? sl_focus_callers(v_self, v_index, v_name) : sl_word_map());
(void)v_callers;
Bytes v_context = ((v_query.f_callers || (t_230 = v_query.f_point, !equal(t_230, SL_BYTES("")))) ? SL_BYTES("") : sl_focus_context(v_self, v_index, v_name, v_callers));
(void)v_context;
if (v_query.f_checked) {
{
{
ty_NodeId value = sl_focus_unit(v_self, sl_FileId(((size_t)0)));
v_self->f_focus_unit_id = value;
}
sl_focus_validate(v_self);
}
} else {
if ((t_266 = v_query.f_add_import, !equal(t_266, SL_BYTES("")))) {
{
sl_bind_modules(v_self);
}
}
}
if (((v_self->f_config).f_json || (t_283 = v_query.f_add_import, !equal(t_283, SL_BYTES(""))))) {
{
sl_focus_current(v_self, sl_node_source(v_self, ((size_t)0)));
}
}
sl_focus_output(v_self, v_d, v_context, v_revision, v_callers);
}
}
}
}
}
}
static void sl_focus_diagnostic(const Compiler * v_self, Buffer v_dst, Bytes v_category, ty_SourcePart v_part, size_t v_start, size_t v_end) {
(void)v_self;
(void)v_dst;
(void)v_category;
(void)v_part;
(void)v_start;
(void)v_end;
size_t t_29;
size_t t_45;
Bytes t_55;
ty_ByteOffset t_70;
size_t t_80;
Bytes t_92;
size_t t_112;
size_t t_190;
size_t t_230;
if (!equal(v_category, SL_BYTES("focus"))) {
{
if (t_29 = (v_self->f_proof_instance).f_raw, (t_29!=((size_t)0))) {
{
sl_json_detail(v_dst, SL_BYTES("instance"), sl_display_name(v_self, (t_45 = (v_self->f_proof_instance).f_raw, sl_spelling(v_self, t_45, ((size_t)0)))));
}
}
if ((t_55 = v_part.f_path, !equal(t_55, SL_BYTES("")))) {
{
(t_70 = sl_ByteOffset(v_start), sl_focus_range(v_dst, SL_BYTES("file_span"), v_part, t_70, sl_ByteOffset(v_end)));
}
}
bool v_entry = ((t_80 = sl_module_count(v_self), (t_80==((size_t)0))) || (t_92 = (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (((size_t)0)))).f_path, equal(t_92, v_part.f_path)));
(void)v_entry;
if ((((v_self->f_editing && v_entry) && (t_112 = ((v_self->f_change).f_start).f_raw, (t_112<=v_start))) && (v_end<=(v_self->f_replacement_end).f_raw))) {
{
sl_json_detail(v_dst, SL_BYTES("function"), ((v_self->f_config).f_query).f_name);
sl_driver_number(v_dst, SL_BYTES(",\"body\":["), sub(v_start, ((v_self->f_change).f_start).f_raw));
sl_driver_number(v_dst, SL_BYTES(","), sub(v_end, ((v_self->f_change).f_start).f_raw));
sl_buf_append(v_dst, SL_BYTES("]"));
}
} else {
if ((equal(v_category, SL_BYTES("compile")) && (t_190 = (v_self->f_focus_unit_id).f_raw, (t_190!=((size_t)0))))) {
{
size_t v_unit = (v_self->f_focus_unit_id).f_raw;
(void)v_unit;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_unit);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_unit, v_i);
(void)v_d;
if ((((sl_is_kind(v_self, v_d, sl_KFunction()) && v_entry) && (t_230 = sl_outer_start(v_self, v_d), (t_230<=v_start))) && (v_end<=sl_source_end(v_self, v_d)))) {
{
sl_json_detail(v_dst, SL_BYTES("function"), sl_original(v_self, sl_child(v_self, v_d, ((size_t)0))));
}
}
}}
}
}
}
}
}
}
static void sl_focus_boundary_issue(Compiler * v_self, Bytes v_category, size_t v_start, size_t v_end, Bytes v_message, Bytes v_text) {
(void)v_self;
(void)v_category;
(void)v_start;
(void)v_end;
(void)v_message;
(void)v_text;
{
Bytes v_saved = v_self->f_boundary_issue;
(void)v_saved;
if (((equal(v_category, SL_BYTES("syntax")) && (v_start==(v_self->f_input).len)) && (v_end==v_start))) {
{
size_t v_at = (v_self->f_replacement_end).f_raw;
(void)v_at;
Buffer v_dst = sl_begin_diagnostic(v_self, SL_BYTES("syntax"), v_at, v_at, SL_BYTES(""), v_text);
(void)v_dst;
if ((v_self->f_config).f_json) {
{
sl_json_detail(v_dst, SL_BYTES("expected"), v_message);
sl_buf_append(v_dst, SL_BYTES(",\"original\":"));
sl_buf_append(v_dst, v_saved);
sl_buf_append(v_dst, SL_BYTES("}"));
}
}
sl_finish_diagnostic(v_self, v_dst);
}
} else {
{
sl_err_bytes(v_saved);
sl_err_line(((v_self->f_config).f_json ? SL_BYTES("}") : SL_BYTES("")));
sl_reject();
}
}
}
}
static Bytes sl_replace_bytes(Bytes v_src, ty_ByteOffset v_start, ty_ByteOffset v_end, Bytes v_value) {
(void)v_src;
(void)v_start;
(void)v_end;
(void)v_value;
size_t t_40;
Buffer v_dst = sl_buffer();
(void)v_dst;
sl_buf_append(v_dst, slice(v_src, ((size_t)0), v_start.f_raw));
sl_buf_append(v_dst, v_value);
sl_buf_append(v_dst, (t_40 = v_end.f_raw, slice(v_src, t_40, v_src.len)));
return sl_buf_take_bytes(v_dst);
}
static ty_ByteOffset sl_focus_offset(const Compiler * v_self, Bytes v_s) {
(void)v_self;
(void)v_s;
size_t t_25;
size_t t_39;
if ((((v_s.len==((size_t)0)) || (t_25 = sl_skip_range(v_s, ((size_t)0), ((size_t)48), ((size_t)57)), (t_25!=v_s.len))) || (!sl_fits(v_s, (sl_integer_spec(sl_TUsize(), (t_39 = sl_usize_max(), (t_39==((size_t)4294967295))))).f_positive)))) {
{
sl_focus_error(v_self, SL_BYTES("invalid_range"), SL_BYTES("expected a nonnegative byte offset"));
}
}
return sl_ByteOffset(sl_parse_num(v_s));
}
static bool sl_focus_boundary(Bytes v_body, ty_ByteOffset v_pos) {
(void)v_body;
(void)v_pos;
size_t t_11;
uint8_t t_21;
uint8_t t_31;
return (((t_11 = v_pos.f_raw, (t_11==v_body.len)) || (t_21 = at(v_body, v_pos.f_raw), (t_21<((size_t)128)))) || (t_31 = at(v_body, v_pos.f_raw), (t_31>=((size_t)192))));
}
static Bytes sl_replace_range(const Compiler * v_self, Bytes v_body, ty_RangeChange v_edit) {
(void)v_self;
(void)v_body;
(void)v_edit;
Bytes t_18;
size_t t_47;
size_t t_55;
if ((t_18 = ((v_self->f_config).f_query).f_against, equal(t_18, SL_BYTES("")))) {
{
sl_focus_error(v_self, SL_BYTES("revision_required"), SL_BYTES("--range requires --against with the current revision"));
}
}
ty_ByteOffset v_start = sl_focus_offset(v_self, v_edit.f_start);
(void)v_start;
ty_ByteOffset v_end = sl_focus_offset(v_self, v_edit.f_end);
(void)v_end;
if (((t_47 = v_start.f_raw, (t_47>v_end.f_raw)) || (t_55 = v_end.f_raw, (t_55>v_body.len)))) {
{
sl_focus_error(v_self, SL_BYTES("invalid_range"), SL_BYTES("byte range outside the function body"));
}
}
if (((!sl_focus_boundary(v_body, v_start)) || (!sl_focus_boundary(v_body, v_end)))) {
{
sl_focus_error(v_self, SL_BYTES("invalid_range"), SL_BYTES("byte range splits a UTF-8 character"));
}
}
return sl_replace_bytes(v_body, v_start, v_end, v_edit.f_text);
}
static void sl_focus_ambiguous(const Compiler * v_self, Bytes v_body, Bytes v_needle, Bytes v_revision, size_t v_start) {
(void)v_self;
(void)v_body;
(void)v_needle;
(void)v_revision;
(void)v_start;
size_t t_168;
{
Bytes v_current = (equal(v_revision, SL_BYTES("")) ? sl_focus_revision(v_self) : v_revision);
(void)v_current;
Buffer v_dst = sl_begin_diagnostic(v_self, SL_BYTES("focus"), ((size_t)0), ((size_t)0), SL_BYTES("ambiguous_text"), SL_BYTES("expected exactly one match in the function body"));
(void)v_dst;
bool v_json = (v_self->f_config).f_json;
(void)v_json;
if (v_json) {
{
sl_json_detail(v_dst, SL_BYTES("revision"), v_current);
sl_buf_append(v_dst, SL_BYTES(",\"ranges\":["));
}
} else {
{
sl_buf_append(v_dst, SL_BYTES(". Use --range with --against "));
sl_buf_append(v_dst, v_current);
sl_buf_append(v_dst, SL_BYTES(". Matching byte ranges ["));
}
}
size_t v_i = v_start;
(void)v_i;
size_t v_count = ((size_t)0);
(void)v_count;
while (((v_i<v_body.len) && (v_count<((size_t)8)))) {
size_t before = sub(v_body.len, v_i);
if (v_count>((size_t)0)) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_driver_number(v_dst, SL_BYTES("["), v_i);
sl_driver_number(v_dst, SL_BYTES(","), add(v_i, v_needle.len));
sl_buf_append(v_dst, SL_BYTES("]"));
v_count = add(v_count, ((size_t)1));
v_i = (t_168 = add(v_i, ((size_t)1)), sl_find_bytes(v_body, t_168, v_needle));
progress(v_body.len, before, v_i);
}
sl_buf_append(v_dst, SL_BYTES("]"));
if (v_json) {
{
sl_buf_append(v_dst, ((v_i<v_body.len) ? SL_BYTES(",\"more\":true") : SL_BYTES(",\"more\":false")));
}
}
sl_finish_diagnostic(v_self, v_dst);
}
}
static Bytes sl_replace_text(const Compiler * v_self, Bytes v_body, ty_TextPair v_edit, Bytes v_revision) {
(void)v_self;
(void)v_body;
(void)v_edit;
(void)v_revision;
size_t t_66;
size_t t_63;
ty_ByteOffset t_90;
ty_ByteOffset t_98;
Bytes v_needle = v_edit.f_before;
(void)v_needle;
size_t v_i = ((v_needle.len>((size_t)0)) ? sl_find_bytes(v_body, ((size_t)0), v_needle) : v_body.len);
(void)v_i;
if (v_i==v_body.len) {
{
sl_focus_error(v_self, SL_BYTES("missing_text"), SL_BYTES("expected exactly one match in the function body"));
}
}
if (t_66 = (t_63 = add(v_i, ((size_t)1)), sl_find_bytes(v_body, t_63, v_needle)), (t_66<v_body.len)) {
{
sl_focus_ambiguous(v_self, v_body, v_needle, v_revision, v_i);
}
}
return (t_90 = sl_ByteOffset(v_i), t_98 = sl_ByteOffset(add(v_i, v_needle.len)), sl_replace_bytes(v_body, t_90, t_98, v_edit.f_after));
}
static void sl_changed_body(Compiler * v_self, Bytes v_entry, ty_Span v_span, Bytes v_revision) {
(void)v_self;
(void)v_entry;
(void)v_span;
(void)v_revision;
size_t t_21;
ty_FocusEdit t_43;
ty_FocusEdit t_50;
Bytes t_69;
ty_TextPair t_133;
size_t t_160;
ty_ByteOffset t_173;
ty_ByteOffset t_176;
size_t t_182;
{
Bytes v_body = (t_21 = (v_span.f_start).f_raw, slice(v_entry, t_21, (v_span.f_end).f_raw));
(void)v_body;
ty_FocusOptions v_query = (v_self->f_config).f_query;
(void)v_query;
Bytes v_value = SL_BYTES("");
(void)v_value;
bool v_stdin = ((t_43 = v_query.f_edit, (eq_FocusEdit(t_43, sl_PatchInput()))) || (t_50 = v_query.f_edit, (eq_FocusEdit(t_50, sl_NewBody(SL_BYTES("-"))))));
(void)v_stdin;
if (v_stdin) {
{
v_value = sl_input_bytes();
}
}
if ((t_69 = v_query.f_against, !equal(t_69, SL_BYTES("")))) {
{
sl_focus_current(v_self, v_entry);
}
}
{
ty_FocusEdit t_140 = v_query.f_edit;
switch (t_140.tag) {
case 1: {
sl_usage();
break;
}
case 2: {
Bytes v_s = t_140.data.p_NewBody;
(void)v_s;
if ((!v_stdin)) {
{
v_value = v_s;
}
}
break;
}
case 5: {
ty_RangeChange v_r = t_140.data.p_ByteEdit;
(void)v_r;
{
v_value = sl_replace_range(v_self, v_body, v_r);
}
break;
}
case 3: {
ty_TextPair v_pair = t_140.data.p_LiteralEdit;
(void)v_pair;
{
v_value = sl_replace_text(v_self, v_body, v_pair, v_revision);
}
break;
}
case 4: {
{
v_value = (t_133 = sl_focus_patch(v_self, v_value), sl_replace_text(v_self, v_body, t_133, v_revision));
}
break;
}
default: abort();
}}
{
bool value = true;
v_self->f_editing = value;
}
{
ty_Span value = v_span;
v_self->f_change = value;
}
{
ty_ByteOffset value = sl_ByteOffset((t_160 = (v_span.f_start).f_raw, add(t_160, v_value.len)));
v_self->f_replacement_end = value;
}
Bytes v_candidate = (t_173 = v_span.f_start, t_176 = v_span.f_end, sl_replace_bytes(v_entry, t_173, t_176, v_value));
(void)v_candidate;
if (t_182 = sl_module_count(v_self), (t_182==((size_t)0))) {
{
{
Bytes value = v_candidate;
v_self->f_source = value;
}
}
} else {
{
{
size_t pos = ((size_t)0);
Bytes value = v_candidate;
SL_STATE_SLOT(ty_SourceFile, v_self->f_modules, pos).f_source = value;
}
}
}
sl_parse_source(v_self, v_candidate);
}
}
static size_t sl_shifted(const Compiler * v_self, size_t v_pos) {
(void)v_self;
(void)v_pos;
size_t t_33;
return ((v_self->f_editing && (v_pos>=((v_self->f_change).f_end).f_raw)) ? (t_33 = sub(v_pos, ((v_self->f_change).f_end).f_raw), add(t_33, (v_self->f_replacement_end).f_raw)) : v_pos);
}
static void sl_isolate_edit(Compiler * v_self, ty_NodeId v_unit, ty_NodeId v_selected) {
(void)v_self;
(void)v_unit;
(void)v_selected;
size_t t_17;
size_t t_44;
ty_NodeKind t_76;
size_t t_86;
size_t t_99;
size_t t_112;
size_t t_125;
size_t t_153;
size_t t_165;
size_t t_178;
size_t t_192;
size_t t_213;
size_t t_258;
{
size_t v_updated = sl_root(v_self);
(void)v_updated;
if (t_17 = sl_arity(v_self, v_updated), (t_17!=sl_arity(v_self, v_unit.f_raw))) {
{
sl_focus_error(v_self, SL_BYTES("declarations_changed"), SL_BYTES("declarations changed"));
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_updated);
for (; v_i < stop; ++v_i) {
size_t v_before = (t_44 = v_unit.f_raw, sl_child(v_self, t_44, v_i));
(void)v_before;
size_t v_after = sl_child(v_self, v_updated, v_i);
(void)v_after;
size_t v_first = sl_child(v_self, v_before, ((size_t)0));
(void)v_first;
size_t v_current = sl_child(v_self, v_after, ((size_t)0));
(void)v_current;
if ((((((t_76 = sl_node_kind(v_self, v_before), (!eq_NodeKind(t_76, sl_node_kind(v_self, v_after)))) || (t_86 = sl_outer_start(v_self, v_after), (t_86!=sl_shifted(v_self, sl_outer_start(v_self, v_before))))) || (t_99 = sl_source_start(v_self, v_after), (t_99!=sl_shifted(v_self, sl_source_start(v_self, v_before))))) || (t_112 = sl_source_start(v_self, v_current), (t_112!=sl_shifted(v_self, sl_source_start(v_self, v_first))))) || (t_125 = sl_source_end(v_self, v_current), (t_125!=sl_shifted(v_self, sl_source_end(v_self, v_first)))))) {
{
sl_focus_error(v_self, SL_BYTES("declarations_changed"), SL_BYTES("declarations changed"));
}
}
if (v_before==v_selected.f_raw) {
{
if (((((t_153 = sl_arity(v_self, v_before), (t_153!=sl_arity(v_self, v_after))) || (t_165 = sl_source_end(v_self, sl_signature_end(v_self, v_before)), (t_165!=sl_source_end(v_self, sl_signature_end(v_self, v_after))))) || (t_178 = sl_source_end(v_self, v_after), (t_178<((v_self->f_change).f_start).f_raw))) || (t_192 = sl_source_end(v_self, v_after), (t_192>(v_self->f_replacement_end).f_raw)))) {
{
sl_focus_error(v_self, SL_BYTES("escaped_body"), SL_BYTES("edit escaped function body"));
}
}
}
} else {
if (t_213 = sl_source_end(v_self, v_after), (t_213!=sl_shifted(v_self, sl_source_end(v_self, v_before)))) {
{
sl_focus_error(v_self, SL_BYTES("declarations_changed"), SL_BYTES("declarations changed"));
}
}
}
if (sl_is_kind(v_self, v_after, sl_KUse())) {
{
{
size_t pos = v_after;
ty_NodeLink value = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_before))).f_link;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_link = value;
}
}
}
}}
if (t_258 = sl_module_count(v_self), (t_258>((size_t)0))) {
{
{
size_t pos = ((size_t)0);
ty_NodeId value = sl_NodeId(v_updated);
SL_STATE_SLOT(ty_SourceFile, v_self->f_modules, pos).f_root = value;
}
sl_collect_declarations(v_self);
}
}
}
}
static void sl_focus_validate(Compiler * v_self) {
(void)v_self;
{
{
SlopVec value = sl_collect_templates(v_self);
slop_vec_drop(&v_self->f_templates);
v_self->f_templates = value;
}
sl_translate_unit(v_self);
}
}
static bool sl_edited_instance(const Compiler * v_self) {
(void)v_self;
size_t t_30;
size_t t_38;
bool v_used = false;
(void)v_used;
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_instances).len;
for (; v_i < stop; ++v_i) {
size_t v_n = (SL_VEC_AT(ty_NodeId, v_self->f_instances, (v_i))).f_raw;
(void)v_n;
if (((t_30 = sl_module_of(v_self, v_n), (t_30==((size_t)0))) && (t_38 = sl_outer_start(v_self, v_n), (t_38==(v_self->f_edit_outer).f_raw)))) {
{
v_used = true;
}
}
}}
return v_used;
}
static void sl_focus_changes(const Compiler * v_self, Buffer v_dst) {
(void)v_self;
(void)v_dst;
size_t t_84;
size_t t_101;
size_t t_123;
{
Bytes v_prefix = ((v_self->f_config).f_query).f_add_import;
(void)v_prefix;
sl_buf_append(v_dst, SL_BYTES(",\"edits\":["));
if (!equal(v_prefix, SL_BYTES(""))) {
{
sl_buf_append(v_dst, SL_BYTES("{\"start\":0,\"end\":0,\"text\":"));
sl_json_string(v_dst, v_prefix);
sl_buf_append(v_dst, SL_BYTES("}"));
}
}
if (v_self->f_editing) {
{
Bytes v_src = sl_node_source(v_self, ((size_t)0));
(void)v_src;
if (!equal(v_prefix, SL_BYTES(""))) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_driver_number(v_dst, SL_BYTES("{\"start\":"), (t_84 = ((v_self->f_change).f_start).f_raw, sub(t_84, v_prefix.len)));
sl_driver_number(v_dst, SL_BYTES(",\"end\":"), (t_101 = ((v_self->f_change).f_end).f_raw, sub(t_101, v_prefix.len)));
sl_buf_append(v_dst, SL_BYTES(",\"text\":"));
sl_json_string(v_dst, (t_123 = ((v_self->f_change).f_start).f_raw, slice(v_src, t_123, (v_self->f_replacement_end).f_raw)));
sl_buf_append(v_dst, SL_BYTES("}"));
}
}
sl_buf_append(v_dst, SL_BYTES("]"));
}
}
static ty_NodeId sl_focus_edited(const Compiler * v_self) {
(void)v_self;
size_t t_36;
bool t_67;
size_t t_63;
size_t v_unit = sl_module_root(v_self, ((size_t)0));
(void)v_unit;
ty_NodeId v_found = sl_NodeId(((size_t)0));
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_unit);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_unit, v_i);
(void)v_d;
if (((t_36 = sl_outer_start(v_self, v_d), (t_36==(v_self->f_edit_outer).f_raw)) && sl_is_kind(v_self, v_d, sl_KFunction()))) {
{
v_found = sl_NodeId(v_d);
}
}
}}
(t_67 = (t_63 = v_found.f_raw, (t_63!=((size_t)0))), sl_ensure(t_67, SL_BYTES("missing edited function")));
return v_found;
}
static void sl_focus_edit(Compiler * v_self, ty_NodeId v_d, Bytes v_revision) {
(void)v_self;
(void)v_d;
(void)v_revision;
ty_NodeId t_79;
{
ty_FocusOptions v_q = (v_self->f_config).f_query;
(void)v_q;
ty_NodeId v_unit = sl_focus_unit(v_self, sl_FileId(((size_t)0)));
(void)v_unit;
Bytes v_entry = sl_node_source(v_self, ((size_t)0));
(void)v_entry;
{
ty_ByteOffset value = sl_ByteOffset(sl_outer_start(v_self, v_d.f_raw));
v_self->f_edit_outer = value;
}
ty_Span v_body = sl_focus_body(v_self, v_d);
(void)v_body;
sl_changed_body(v_self, v_entry, v_body, v_revision);
sl_isolate_edit(v_self, v_unit, v_d);
{
ty_NodeId value = sl_focus_unit(v_self, sl_FileId(((size_t)0)));
v_self->f_focus_unit_id = value;
}
if (v_q.f_proof) {
(t_79 = sl_focus_edited(v_self), sl_focus_proof(v_self, t_79, v_revision, v_entry));
} else {
sl_focus_translate(v_self, v_d, v_revision, v_entry);
}
}
}
static void sl_focus_translate(Compiler * v_self, ty_NodeId v_d, Bytes v_revision, Bytes v_entry) {
(void)v_self;
(void)v_d;
(void)v_revision;
(void)v_entry;
Bytes t_24;
Bytes t_41;
Bytes t_133;
{
ty_FocusOptions v_q = (v_self->f_config).f_query;
(void)v_q;
sl_focus_validate(v_self);
if (((((t_24 = v_q.f_against, !equal(t_24, SL_BYTES(""))) || (v_self->f_config).f_json) || v_q.f_preview) || (t_41 = v_q.f_add_import, !equal(t_41, SL_BYTES(""))))) {
{
sl_focus_current(v_self, v_entry);
}
}
bool v_checked = ((!sl_generic(v_self, v_d.f_raw)) || sl_edited_instance(v_self));
(void)v_checked;
if (v_q.f_emit) {
sl_buf_write(v_self->f_output);
} else {
if ((v_self->f_config).f_json) {
{
Buffer v_dst = sl_buffer();
(void)v_dst;
sl_buf_append(v_dst, SL_BYTES("{\"version\":1,\"checked\":"));
sl_json_string(v_dst, v_q.f_name);
sl_buf_append(v_dst, (v_checked ? SL_BYTES(",\"body_checked\":true") : SL_BYTES(",\"body_checked\":false")));
sl_json_detail(v_dst, SL_BYTES("revision"), v_revision);
if ((v_self->f_config).f_erase) {
{
sl_json_detail(v_dst, SL_BYTES("verification"), SL_BYTES("disabled"));
}
}
if ((v_q.f_preview || (t_133 = v_q.f_add_import, !equal(t_133, SL_BYTES(""))))) {
{
sl_json_detail(v_dst, SL_BYTES("file"), (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (((size_t)0)))).f_path);
sl_focus_changes(v_self, v_dst);
sl_focus_facts(v_self, v_dst, sl_focus_edited(v_self));
}
}
sl_buf_append(v_dst, SL_BYTES("}\n"));
sl_buf_write(v_dst);
}
} else {
if (v_q.f_preview) {
sl_print_bytes(sl_node_source(v_self, ((size_t)0)));
} else {
if (v_checked) {
sl_print_line(sl_join_bytes(SL_BYTES("checked "), v_q.f_name));
} else {
sl_print_line(sl_join_bytes(SL_BYTES("unused template, body was parsed only: "), v_q.f_name));
}
}
}
}
}
}
static Bytes sl_focus_value_type(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
return sl_display_name(v_self, sl_diagnostic_type(v_self, v_t));
}
static bool sl_inline_provider(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_21;
return (sl_is_kind(v_self, v_id, sl_KVariable()) && (t_21 = sl_spelling(v_self, v_id, ((size_t)0)), sl_starts_with(t_21, ((size_t)0), SL_BYTES("0L"))));
}
static void sl_focus_captures(const Compiler * v_self, Buffer v_dst, size_t v_id) {
(void)v_self;
(void)v_dst;
(void)v_id;
size_t t_21;
{
size_t v_params = (t_21 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), sl_child(v_self, t_21, ((size_t)1)));
(void)v_params;
size_t v_first = sl_closure_start(v_self, sl_callback_id(v_self, sl_inferred_type(v_self, v_id)));
(void)v_first;
sl_buf_append(v_dst, SL_BYTES(",\"captures\":["));
{
size_t v_i = v_first;
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
if (v_i>v_first) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
size_t v_group = sl_child(v_self, v_params, v_i);
(void)v_group;
sl_buf_append(v_dst, SL_BYTES("{\"name\":"));
sl_json_string(v_dst, sl_spelling(v_self, v_group, ((size_t)0)));
sl_json_detail(v_dst, SL_BYTES("type"), sl_focus_value_type(v_self, sl_param_type(v_self, v_group)));
sl_buf_append(v_dst, SL_BYTES("}"));
}}
sl_buf_append(v_dst, SL_BYTES("]"));
}
}
static void sl_focus_providers(const Compiler * v_self, Buffer v_dst, size_t v_call) {
(void)v_self;
(void)v_dst;
(void)v_call;
size_t t_159;
size_t t_176;
{
bool v_json = (v_self->f_config).f_json;
(void)v_json;
bool v_first = true;
(void)v_first;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_call);
for (; v_i < stop; ++v_i) {
size_t v_arg = sl_child(v_self, v_call, v_i);
(void)v_arg;
size_t v_leaf = (SL_VEC_AT(ty_EffectInfo, v_self->f_effects, (v_arg))).f_formal;
(void)v_leaf;
if (v_leaf!=((size_t)0)) {
{
if (v_first) {
{
sl_buf_append(v_dst, (v_json ? SL_BYTES(",\"callee_effects\":") : SL_BYTES("  callee effects ")));
sl_index_effects(v_dst, sl_applied_effects(v_self, v_call));
if (v_json) {
{
sl_buf_append(v_dst, SL_BYTES(",\"callback_arguments\":["));
}
}
}
}
if (v_json) {
{
if ((!v_first)) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
size_t v_name = sl_child(v_self, v_arg, ((size_t)0));
(void)v_name;
size_t v_cb = sl_callback_id(v_self, sl_inferred_type(v_self, v_arg));
(void)v_cb;
sl_buf_append(v_dst, SL_BYTES("{\"parameter\":"));
sl_json_string(v_dst, sl_text(v_self, v_leaf));
sl_json_detail(v_dst, SL_BYTES("provider"), sl_display_name(v_self, sl_text(v_self, v_name)));
if (sl_inline_provider(v_self, v_arg)) {
{
sl_focus_captures(v_self, v_dst, v_arg);
}
}
sl_buf_append(v_dst, ((t_159 = sl_number_of(v_self, v_name), (t_159==((size_t)0))) ? SL_BYTES(",\"forwarded\":true") : SL_BYTES(",\"forwarded\":false")));
sl_buf_append(v_dst, ((t_176 = sl_invoked_callback(v_self, v_arg), (t_176==((size_t)0))) ? SL_BYTES(",\"invoked\":false") : SL_BYTES(",\"invoked\":true")));
sl_buf_append(v_dst, SL_BYTES(",\"bound\":"));
sl_index_effects(v_dst, sl_bound_effects(v_self, v_cb));
sl_buf_append(v_dst, SL_BYTES(",\"effects\":"));
sl_index_effects(v_dst, sl_provider_effects(v_self, v_arg, v_cb));
sl_buf_append(v_dst, SL_BYTES("}"));
}
}
v_first = false;
}
}
}}
if (((!v_first) && v_json)) {
{
sl_buf_append(v_dst, SL_BYTES("]"));
}
}
}
}
static bool sl_filter_stage(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
Bytes t_20;
return (sl_is_kind(v_self, v_n, sl_KCall()) && (t_20 = sl_spelling(v_self, v_n, ((size_t)0)), equal(t_20, SL_BYTES("0S_filter"))));
}
static void sl_focus_expression(const Compiler * v_self, Buffer v_dst, ty_Span v_body, ty_NodeId v_id) {
(void)v_self;
(void)v_dst;
(void)v_body;
(void)v_id;
size_t t_36;
size_t t_49;
Bytes t_86;
size_t t_103;
size_t t_115;
size_t t_250;
size_t t_270;
size_t t_290;
size_t t_310;
size_t t_463;
size_t t_516;
size_t t_656;
size_t t_694;
{
size_t v_n = v_id.f_raw;
(void)v_n;
ty_NodeKind v_kind = sl_node_kind(v_self, v_n);
(void)v_kind;
bool v_piped = (((eq_NodeKind(v_kind, sl_KCall())) && (t_36 = sl_arity(v_self, v_n), (t_36>((size_t)1)))) && (t_49 = sl_source_start(v_self, sl_child(v_self, v_n, ((size_t)1))), (t_49<sl_source_start(v_self, sl_child(v_self, v_n, ((size_t)0))))));
(void)v_piped;
bool v_stage = sl_filter_stage(v_self, v_n);
(void)v_stage;
Bytes v_ty = (v_stage ? sl_join_bytes(SL_BYTES("scoped Producer["), (t_86 = sl_focus_value_type(v_self, sl_element(sl_inferred_type(v_self, sl_child(v_self, v_n, ((size_t)1))))), sl_join_bytes(t_86, SL_BYTES("]")))) : sl_focus_value_type(v_self, sl_inferred_type(v_self, v_n)));
(void)v_ty;
size_t v_start = (t_103 = sl_source_start(v_self, v_n), sub(t_103, (v_body.f_start).f_raw));
(void)v_start;
size_t v_end = (t_115 = sl_source_end(v_self, v_n), sub(t_115, (v_body.f_start).f_raw));
(void)v_end;
if ((v_self->f_config).f_json) {
{
sl_buf_append(v_dst, SL_BYTES("{\"kind\":"));
sl_json_string(v_dst, (v_stage ? SL_BYTES("filter") : (sl_inline_provider(v_self, v_n) ? SL_BYTES("lambda") : sl_tag(v_self, v_n))));
sl_driver_number(v_dst, SL_BYTES(",\"span\":["), v_start);
sl_driver_number(v_dst, SL_BYTES(","), v_end);
sl_buf_append(v_dst, SL_BYTES("],\"type\":"));
sl_json_string(v_dst, v_ty);
if (sl_inline_provider(v_self, v_n)) {
{
sl_focus_captures(v_self, v_dst, v_n);
}
}
if (((eq_NodeKind(v_kind, sl_KSlice())) && (sl_vector_view(sl_inferred_type(v_self, v_n)) || sl_lent_range(v_self, v_n)))) {
{
sl_json_detail(v_dst, SL_BYTES("source"), sl_protected_place(v_self, sl_view_source(v_self, v_n)));
sl_json_detail(v_dst, SL_BYTES("element_type"), sl_focus_value_type(v_self, sl_element(sl_inferred_type(v_self, v_n))));
sl_driver_number(v_dst, SL_BYTES(",\"lower\":["), (t_250 = sl_source_start(v_self, sl_child(v_self, v_n, ((size_t)1))), sub(t_250, (v_body.f_start).f_raw)));
sl_driver_number(v_dst, SL_BYTES(","), (t_270 = sl_source_end(v_self, sl_child(v_self, v_n, ((size_t)1))), sub(t_270, (v_body.f_start).f_raw)));
sl_driver_number(v_dst, SL_BYTES("],\"upper\":["), (t_290 = sl_source_start(v_self, sl_child(v_self, v_n, ((size_t)2))), sub(t_290, (v_body.f_start).f_raw)));
sl_driver_number(v_dst, SL_BYTES(","), (t_310 = sl_source_end(v_self, sl_child(v_self, v_n, ((size_t)2))), sub(t_310, (v_body.f_start).f_raw)));
sl_buf_append(v_dst, SL_BYTES("]"));
}
}
if (((eq_NodeKind(v_kind, sl_KBinary())) && sl_machine_op(sl_spelling(v_self, v_n, ((size_t)1))))) {
{
sl_json_detail(v_dst, SL_BYTES("operator"), sl_spelling(v_self, v_n, ((size_t)1)));
sl_json_detail(v_dst, SL_BYTES("operand_type"), sl_focus_value_type(v_self, sl_inferred_type(v_self, sl_child(v_self, v_n, ((size_t)0)))));
}
}
if (sl_is_binding(v_kind)) {
{
sl_json_detail(v_dst, SL_BYTES("name"), sl_original(v_self, sl_child(v_self, v_n, ((size_t)0))));
}
}
if (v_stage) {
{
sl_json_detail(v_dst, SL_BYTES("consumer"), sl_text(v_self, v_n));
if (v_piped) {
{
sl_buf_append(v_dst, SL_BYTES(",\"piped\":true"));
}
}
}
} else {
if (eq_NodeKind(v_kind, sl_KCall())) {
{
size_t v_callee = sl_child(v_self, v_n, ((size_t)0));
(void)v_callee;
size_t v_target = sl_number_of(v_self, v_callee);
(void)v_target;
sl_json_detail(v_dst, SL_BYTES("callee"), sl_display_name(v_self, sl_text(v_self, v_callee)));
if (v_piped) {
{
sl_buf_append(v_dst, SL_BYTES(",\"piped\":true"));
}
}
if (t_463 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_receiver, (t_463!=((size_t)0))) {
{
sl_buf_append(v_dst, (sl_uses_receiver(v_self, v_n) ? SL_BYTES(",\"implicit_self\":true") : SL_BYTES(",\"implicit_self\":false")));
}
}
if (((v_target!=((size_t)0)) && sl_is_kind(v_self, v_target, sl_KCallback()))) {
{
sl_json_detail(v_dst, SL_BYTES("callback"), sl_display_name(v_self, sl_spelling(v_self, v_target, ((size_t)0))));
}
}
if (t_516 = (v_self->f_effects).len, (t_516!=((size_t)0))) {
{
sl_focus_providers(v_self, v_dst, v_n);
}
}
}
}
}
if (eq_NodeKind(v_kind, sl_KMethod())) {
{
sl_json_detail(v_dst, SL_BYTES("method"), sl_original(v_self, sl_child(v_self, v_n, ((size_t)1))));
}
}
sl_buf_append(v_dst, SL_BYTES("}"));
}
} else {
{
sl_buf_append(v_dst, v_ty);
sl_driver_number(v_dst, SL_BYTES("  ["), v_start);
sl_driver_number(v_dst, SL_BYTES(", "), v_end);
sl_buf_append(v_dst, SL_BYTES(")"));
if (((eq_NodeKind(v_kind, sl_KSlice())) && (sl_vector_view(sl_inferred_type(v_self, v_n)) || sl_lent_range(v_self, v_n)))) {
{
sl_buf_append(v_dst, SL_BYTES("  borrows "));
sl_buf_append(v_dst, sl_protected_place(v_self, sl_view_source(v_self, v_n)));
}
}
if (v_stage) {
{
sl_buf_append(v_dst, SL_BYTES("  consumed by "));
sl_buf_append(v_dst, sl_text(v_self, v_n));
}
}
if (((eq_NodeKind(v_kind, sl_KCall())) && (t_656 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_receiver, (t_656==((size_t)2))))) {
{
sl_buf_append(v_dst, SL_BYTES("  implicit self"));
}
}
if (v_piped) {
{
sl_buf_append(v_dst, SL_BYTES("  first argument from pipe"));
}
}
if ((((eq_NodeKind(v_kind, sl_KCall())) && (!v_stage)) && (t_694 = (v_self->f_effects).len, (t_694!=((size_t)0))))) {
{
sl_focus_providers(v_self, v_dst, v_n);
}
}
sl_buf_append(v_dst, SL_BYTES("\n"));
}
}
}
}
static void sl_focus_instance(const Compiler * v_self, Buffer v_dst, ty_NodeId v_d, ty_ByteOffset v_offset) {
(void)v_self;
(void)v_dst;
(void)v_d;
(void)v_offset;
Bytes t_35;
size_t t_46;
size_t t_75;
size_t t_139;
ty_Type t_161;
size_t t_178;
size_t t_189;
{
ty_Span v_body = sl_focus_body(v_self, v_d);
(void)v_body;
bool v_json = (v_self->f_config).f_json;
(void)v_json;
bool v_point = (t_35 = ((v_self->f_config).f_query).f_point, !equal(t_35, SL_BYTES("")));
(void)v_point;
Bytes v_name = sl_display_name(v_self, (t_46 = v_d.f_raw, sl_spelling(v_self, t_46, ((size_t)0))));
(void)v_name;
if (v_json) {
{
sl_buf_append(v_dst, SL_BYTES("{\"name\":"));
sl_json_string(v_dst, v_name);
sl_json_detail(v_dst, SL_BYTES("result"), sl_focus_value_type(v_self, (t_75 = v_d.f_raw, sl_child_type(v_self, t_75, ((size_t)2)))));
sl_buf_append(v_dst, SL_BYTES(",\"effects\":"));
if (sl_compiler_mode(v_self)) {
sl_buf_append(v_dst, SL_BYTES("null"));
} else {
sl_index_effects(v_dst, sl_number_of(v_self, v_d.f_raw));
}
sl_buf_append(v_dst, (v_point ? SL_BYTES(",\"expression\":") : SL_BYTES(",\"bindings_and_calls\":[")));
}
} else {
{
sl_buf_append(v_dst, v_name);
sl_buf_append(v_dst, SL_BYTES("  "));
}
}
bool v_first = true;
(void)v_first;
{
size_t v_source = (t_139 = sl_signature_end(v_self, v_d.f_raw), add(t_139, ((size_t)1)));
size_t stop = v_d.f_raw;
for (; v_source < stop; ++v_source) {
size_t v_id = sl_checked_node(v_self, v_source);
(void)v_id;
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if (((t_161 = sl_inferred_type(v_self, v_id), (!eq_Type(t_161, sl_TUnknown()))) || sl_filter_stage(v_self, v_id))) {
{
if (v_point) {
{
size_t v_at = (t_178 = (v_body.f_start).f_raw, add(t_178, v_offset.f_raw));
(void)v_at;
if (((v_first && (t_189 = sl_source_start(v_self, v_id), (t_189<=v_at))) && (v_at<sl_source_end(v_self, v_id)))) {
{
sl_focus_expression(v_self, v_dst, v_body, sl_NodeId(v_id));
v_first = false;
}
}
}
} else {
if (((sl_is_binding(v_k) || (eq_NodeKind(v_k, sl_KCall()))) || (eq_NodeKind(v_k, sl_KMethod())))) {
{
if ((v_json && (!v_first))) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_focus_expression(v_self, v_dst, v_body, sl_NodeId(v_id));
v_first = false;
}
}
}
}
}
}}
if ((v_point && v_first)) {
{
sl_buf_append(v_dst, (v_json ? SL_BYTES("null") : SL_BYTES("no type recorded at this byte\n")));
}
}
if (v_json) {
{
sl_buf_append(v_dst, (v_point ? SL_BYTES("}") : SL_BYTES("]}")));
}
}
}
}
static void sl_focus_facts(const Compiler * v_self, Buffer v_dst, ty_NodeId v_d) {
(void)v_self;
(void)v_dst;
(void)v_d;
size_t t_54;
size_t t_60;
size_t t_130;
{
Bytes v_point = ((v_self->f_config).f_query).f_point;
(void)v_point;
bool v_json = (v_self->f_config).f_json;
(void)v_json;
ty_ByteOffset v_offset = sl_ByteOffset(((size_t)0));
(void)v_offset;
if (!equal(v_point, SL_BYTES(""))) {
{
ty_Span v_body = sl_focus_body(v_self, v_d);
(void)v_body;
v_offset = sl_focus_offset(v_self, v_point);
if (t_54 = v_offset.f_raw, (t_54>=(t_60 = (v_body.f_end).f_raw, sub(t_60, (v_body.f_start).f_raw)))) {
{
sl_focus_error(v_self, SL_BYTES("invalid_range"), SL_BYTES("byte outside the function body"));
}
}
if (v_json) {
{
sl_driver_number(v_dst, SL_BYTES(",\"at\":"), v_offset.f_raw);
}
}
}
}
if (v_json) {
{
sl_buf_append(v_dst, SL_BYTES(",\"instances\":["));
}
}
if (sl_generic(v_self, v_d.f_raw)) {
{
size_t v_count = ((size_t)0);
(void)v_count;
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_instances).len;
for (; v_i < stop; ++v_i) {
ty_NodeId v_instance = SL_VEC_AT(ty_NodeId, v_self->f_instances, (v_i));
(void)v_instance;
if (t_130 = sl_template_of(v_self, v_instance.f_raw), (t_130==v_d.f_raw)) {
{
if (((v_count!=((size_t)0)) && v_json)) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_focus_instance(v_self, v_dst, v_instance, v_offset);
v_count = SL_NEXT_PROVEN(v_count, ((size_t)1));
}
}
}}
if (((v_count==((size_t)0)) && (!v_json))) {
{
sl_focus_line(v_dst, SL_BYTES("No checked instance of this function."));
}
}
}
} else {
sl_focus_instance(v_self, v_dst, v_d, v_offset);
}
if (v_json) {
{
sl_buf_append(v_dst, SL_BYTES("]"));
}
}
}
}
static SlopVec sl_graph_calls(const Compiler * v_self, ty_FocusIndex v_index) {
(void)v_self;
(void)v_index;
size_t t_19;
size_t t_64;
Words t_98;
SlopVec v_refs = ((SlopVec){0});
(void)v_refs;
size_t v_units = ((t_19 = sl_module_count(v_self), (t_19==((size_t)0))) ? ((size_t)1) : sl_module_count(v_self));
(void)v_units;
{
size_t v_file = ((size_t)0);
size_t stop = v_units;
for (; v_file < stop; ++v_file) {
ty_NodeId v_unit = sl_focus_unit(v_self, sl_FileId(v_file));
(void)v_unit;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_unit.f_raw);
for (; v_i < stop; ++v_i) {
ty_NodeId v_d = sl_child_at(v_self, v_unit, sl_ChildIndex(v_i));
(void)v_d;
if ((t_64 = v_d.f_raw, sl_is_kind(v_self, t_64, sl_KFunction()))) {
{
ty_FocusUses v_uses = sl_focus_uses();
(void)v_uses;
sl_focus_references(v_self, v_index, v_uses, v_d);
{
size_t v_j = ((size_t)0);
size_t stop = sl_word_len(v_uses.f_sites);
for (; v_j < stop; ++v_j) {
SL_VEC_PUSH(ty_SourceCall, &v_refs, (sl_SourceCall(v_d, sl_NodeId((t_98 = v_uses.f_sites, sl_word_get(t_98, v_j))))));
}}
}
}
}}
}}
SlopVec out_t_113 = slop_vec_take(&v_refs);
slop_vec_drop(&v_refs);
return out_t_113;
}
static Bytes sl_graph_label(const Compiler * v_self, ty_NodeId v_d) {
(void)v_self;
(void)v_d;
size_t t_11;
size_t t_24;
ty_FileId t_36;
return ((t_11 = v_d.f_raw, (t_11==((size_t)0))) ? ((v_self->f_config).f_query).f_name : ((t_24 = sl_module_count(v_self), (t_24!=((size_t)0))) ? (t_36 = sl_FileId(sl_module_of(v_self, v_d.f_raw)), sl_file_symbol(v_self, t_36, sl_focus_name(v_self, v_d))) : sl_graph_compiler_label(v_self, v_d)));
}
static Bytes sl_graph_compiler_label(const Compiler * v_self, ty_NodeId v_d) {
(void)v_self;
(void)v_d;
size_t t_48;
Bytes t_61;
ty_SourcePart v_part = sl_focus_location(v_self, sl_source_span(v_self, v_d));
(void)v_part;
Bytes v_path = v_part.f_path;
(void)v_path;
size_t v_slash = sl_rfind_byte(v_path, v_path.len, ((size_t)47));
(void)v_slash;
Bytes v_base = ((v_slash==v_path.len) ? v_path : (t_48 = add(v_slash, ((size_t)1)), slice(v_path, t_48, v_path.len)));
(void)v_base;
return (t_61 = sl_join_bytes(SL_BYTES("compiler/"), v_base), sl_join_bytes(t_61, sl_join_bytes(SL_BYTES("."), sl_focus_name(v_self, v_d))));
}
static WordMap sl_graph_compiler_names(const Compiler * v_self) {
(void)v_self;
Bytes t_52;
Bytes t_92;
WordMap v_names = sl_word_map();
(void)v_names;
if (sl_compiler_mode(v_self)) {
{
size_t v_program = sl_root(v_self);
(void)v_program;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if ((sl_is_kind(v_self, v_d, sl_KFunction()) || sl_is_kind(v_self, v_d, sl_KRecord()))) {
{
(t_52 = sl_focus_name(v_self, sl_NodeId(v_d)), sl_map_put(v_names, t_52, v_d));
}
} else {
if (sl_is_kind(v_self, v_d, sl_KTags())) {
{
{
size_t v_j = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_j < stop; ++v_j) {
size_t v_v = sl_child(v_self, v_d, v_j);
(void)v_v;
if (sl_is_kind(v_self, v_v, sl_KVariant())) {
{
(t_92 = sl_focus_name(v_self, sl_NodeId(v_v)), sl_map_put(v_names, t_92, v_v));
}
}
}}
}
}
}
}}
}
}
return v_names;
}
static size_t sl_graph_lookup(const Compiler * v_self, WordMap v_names, size_t v_file, Bytes v_name) {
(void)v_self;
(void)v_names;
(void)v_file;
(void)v_name;
return (sl_compiler_mode(v_self) ? sl_map_get(v_names, v_name) : sl_lookup(v_self, v_file, v_name, false));
}
static ty_NodeId sl_graph_subject(const Compiler * v_self, WordMap v_names, Bytes v_name, bool v_builtin) {
(void)v_self;
(void)v_names;
(void)v_name;
(void)v_builtin;
Bytes t_65;
Bytes t_99;
Bytes t_108;
size_t t_117;
Bytes t_135;
size_t t_169;
size_t v_local = sl_graph_lookup(v_self, v_names, ((size_t)0), v_name);
(void)v_local;
ty_NodeId v_found = sl_NodeId(v_local);
(void)v_found;
if (((v_local==((size_t)0)) && (!v_builtin))) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_map_len(v_names);
for (; v_i < stop; ++v_i) {
ty_NodeId v_id = sl_NodeId(sl_map_get(v_names, sl_map_key(v_names, v_i)));
(void)v_id;
if ((t_65 = sl_graph_label(v_self, v_id), equal(t_65, v_name))) {
{
v_found = v_id;
}
}
}}
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_symbols).len;
for (; v_i < stop; ++v_i) {
ty_Symbol v_s = SL_VEC_AT(ty_Symbol, v_self->f_symbols, (v_i));
(void)v_s;
if (((!v_s.f_types) && ((t_99 = v_s.f_name, equal(t_99, v_name)) || (t_108 = sl_graph_label(v_self, v_s.f_decl), equal(t_108, v_name))))) {
{
if (((t_117 = v_found.f_raw, (t_117!=((size_t)0))) && (!eq_NodeId(v_found, v_s.f_decl)))) {
{
Bytes v_both = (t_135 = sl_graph_label(v_self, v_found), sl_join_bytes(t_135, sl_join_bytes(SL_BYTES(" or "), sl_graph_label(v_self, v_s.f_decl))));
(void)v_both;
sl_focus_error(v_self, SL_BYTES("ambiguous_symbol"), sl_join_bytes(SL_BYTES("qualify the name, for example "), v_both));
}
}
v_found = v_s.f_decl;
}
}
}}
if (t_169 = v_found.f_raw, (t_169==((size_t)0))) {
{
sl_focus_error(v_self, SL_BYTES("unknown_function"), sl_join_bytes(SL_BYTES("unknown function "), v_name));
}
}
}
}
return v_found;
}
static void sl_graph_bind(Compiler * v_self, ty_FocusIndex v_index, WordMap v_heads, WordMap v_names, bool v_builtin) {
(void)v_self;
(void)v_index;
(void)v_heads;
(void)v_names;
(void)v_builtin;
size_t t_66;
size_t t_63;
size_t t_92;
{
SlopVec v_refs = sl_graph_calls(v_self, v_index);
(void)v_refs;
ty_FocusOptions v_query = (v_self->f_config).f_query;
(void)v_query;
if (v_query.f_checked) {
{
{
ty_NodeId value = sl_focus_unit(v_self, sl_FileId(((size_t)0)));
v_self->f_focus_unit_id = value;
}
sl_focus_validate(v_self);
}
} else {
if ((!sl_compiler_mode(v_self))) {
{
sl_bind_modules(v_self);
}
}
}
{
size_t v_step = ((size_t)0);
size_t stop = v_refs.len;
for (; v_step < stop; ++v_step) {
ty_SourceCall v_ref = SL_VEC_AT(ty_SourceCall, v_refs, ((t_66 = (t_63 = v_refs.len, sub(t_63, ((size_t)1))), sub(t_66, v_step))));
(void)v_ref;
size_t v_site = (v_ref.f_site).f_raw;
(void)v_site;
Bytes v_name = sl_original(v_self, v_site);
(void)v_name;
size_t v_callee = (t_92 = sl_module_of(v_self, v_site), sl_graph_lookup(v_self, v_names, t_92, v_name));
(void)v_callee;
if ((((v_callee!=((size_t)0)) || (v_builtin && equal(v_name, v_query.f_name))) && (!sl_is_fact(v_self, v_site, sl_ResultCall())))) {
{
Bytes v_key = sl_number_text(v_callee);
(void)v_key;
SL_VEC_PUSH(ty_FocusEdge, &v_self->f_caller_edges, (sl_FocusEdge(v_ref, sl_map_get(v_heads, v_key))));
sl_map_put(v_heads, v_key, (v_self->f_caller_edges).len);
}
}
}}
slop_vec_drop(&v_refs);
}
}
static void sl_graph_site(const Compiler * v_self, Buffer v_dst, ty_SourceCall v_call, ty_NodeId v_target, size_t v_depth) {
(void)v_self;
(void)v_dst;
(void)v_call;
(void)v_target;
(void)v_depth;
Bytes t_39;
ty_ByteOffset t_42;
size_t t_51;
ty_ByteOffset t_107;
{
ty_Span v_span = sl_source_span(v_self, v_call.f_site);
(void)v_span;
ty_SourcePart v_part = sl_focus_location(v_self, v_span);
(void)v_part;
ty_SourcePosition v_pos = (t_39 = sl_node_source(v_self, (v_span.f_file).f_raw), t_42 = v_part.f_start, sl_line_column(t_39, t_42, v_span.f_start));
(void)v_pos;
if (t_51 = sl_buf_size(v_dst), (t_51>((size_t)0))) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_buf_append(v_dst, SL_BYTES("{\"caller\":"));
sl_json_string(v_dst, sl_graph_label(v_self, v_call.f_caller));
sl_json_detail(v_dst, SL_BYTES("callee"), sl_graph_label(v_self, v_target));
sl_json_detail(v_dst, SL_BYTES("file"), v_part.f_path);
(t_107 = v_span.f_start, sl_focus_range(v_dst, SL_BYTES("file_span"), v_part, t_107, v_span.f_end));
sl_driver_number(v_dst, SL_BYTES(",\"line\":"), v_pos.f_line);
sl_driver_number(v_dst, SL_BYTES(",\"column\":"), v_pos.f_column);
sl_driver_number(v_dst, SL_BYTES(",\"depth\":"), v_depth);
sl_buf_append(v_dst, SL_BYTES("}"));
}
}
static void sl_graph_walk(const Compiler * v_self, ty_CallerGraph v_graph, ty_NodeId v_subject) {
(void)v_self;
(void)v_graph;
(void)v_subject;
Bytes t_36;
size_t t_53;
WordMap t_86;
WordMap t_126;
WordMap t_134;
Buffer t_151;
ty_SourceCall t_154;
{
Words v_todo = sl_words(((size_t)0));
(void)v_todo;
WordMap v_seen = sl_word_map();
(void)v_seen;
sl_word_push(v_todo, v_subject.f_raw);
(t_36 = sl_number_text(v_subject.f_raw), sl_map_put(v_seen, t_36, ((size_t)1)));
size_t v_front = ((size_t)0);
(void)v_front;
while (v_front<sl_word_len(v_todo)) {
size_t before = (t_53 = sl_usize_max(), sub(t_53, v_front));
ty_NodeId v_target = sl_NodeId(sl_word_get(v_todo, v_front));
(void)v_target;
Bytes v_key = sl_number_text(v_target.f_raw);
(void)v_key;
size_t v_depth = sl_map_get(v_seen, v_key);
(void)v_depth;
size_t v_next = (t_86 = v_graph.f_heads, sl_map_get(t_86, v_key));
(void)v_next;
while (v_next>((size_t)0)) {
size_t before = v_next;
ty_FocusEdge v_edge = SL_VEC_AT(ty_FocusEdge, v_self->f_caller_edges, (sub(v_next, ((size_t)1))));
(void)v_edge;
ty_NodeId v_caller = (v_edge.f_call).f_caller;
(void)v_caller;
Bytes v_name = sl_graph_label(v_self, v_caller);
(void)v_name;
if ((!(t_126 = v_graph.f_found, sl_map_has(t_126, v_name)))) {
{
(t_134 = v_graph.f_found, sl_map_put(t_134, v_name, v_caller.f_raw));
}
}
if ((v_self->f_config).f_json) {
{
(t_151 = v_graph.f_sites, t_154 = v_edge.f_call, sl_graph_site(v_self, t_151, t_154, v_target, v_depth));
}
}
Bytes v_id = sl_number_text(v_caller.f_raw);
(void)v_id;
if ((((v_self->f_config).f_query).f_transitive && (!sl_map_has(v_seen, v_id)))) {
{
sl_map_put(v_seen, v_id, add(v_depth, ((size_t)1)));
sl_word_push(v_todo, v_caller.f_raw);
}
}
v_next = v_edge.f_next;
require(v_next < before, "loop measure did not decrease");
}
v_front = add(v_front, ((size_t)1));
require((t_53 = sl_usize_max(), sub(t_53, v_front)) < before, "loop measure did not decrease");
}
}
}
static void sl_graph_definition(const Compiler * v_self, Buffer v_dst, ty_NodeId v_d) {
(void)v_self;
(void)v_dst;
(void)v_d;
Bytes t_32;
ty_ByteOffset t_35;
size_t t_81;
{
ty_Span v_span = sl_source_span(v_self, v_d);
(void)v_span;
ty_SourcePart v_part = sl_focus_location(v_self, v_span);
(void)v_part;
ty_SourcePosition v_pos = (t_32 = sl_node_source(v_self, (v_span.f_file).f_raw), t_35 = v_part.f_start, sl_line_column(t_32, t_35, v_span.f_start));
(void)v_pos;
sl_buf_append(v_dst, SL_BYTES("// "));
sl_buf_append(v_dst, sl_graph_label(v_self, v_d));
sl_driver_number(v_dst, SL_BYTES(" line "), v_pos.f_line);
sl_buf_append(v_dst, SL_BYTES("\n"));
bool v_signature = (((v_self->f_config).f_query).f_compact && (t_81 = v_d.f_raw, sl_is_kind(v_self, t_81, sl_KFunction())));
(void)v_signature;
sl_focus_line(v_dst, (v_signature ? sl_focus_signature(v_self, v_d) : sl_focus_definition(v_self, v_d)));
}
}
static Bytes sl_graph_context(const Compiler * v_self, ty_FocusIndex v_index, WordMap v_found, ty_NodeId v_subject) {
(void)v_self;
(void)v_index;
(void)v_found;
(void)v_subject;
size_t t_21;
size_t t_42;
ty_FileId t_54;
WordMap t_65;
Buffer v_dst = sl_buffer();
(void)v_dst;
if (t_21 = v_subject.f_raw, (t_21==((size_t)0))) {
sl_focus_external(v_self, v_index, v_dst, ((v_self->f_config).f_query).f_name);
} else {
if ((t_42 = v_subject.f_raw, sl_is_kind(v_self, t_42, sl_KVariant()))) {
{
Bytes v_key = (t_54 = sl_FileId(sl_module_of(v_self, v_subject.f_raw)), sl_focus_key(t_54, sl_focus_name(v_self, v_subject)));
(void)v_key;
size_t v_parent = (t_65 = v_index.f_cases, sl_map_get(t_65, v_key));
(void)v_parent;
sl_graph_definition(v_self, v_dst, ((v_parent==((size_t)0)) ? v_subject : sl_NodeId(v_parent)));
}
} else {
sl_graph_definition(v_self, v_dst, v_subject);
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_map_len(v_found);
for (; v_i < stop; ++v_i) {
ty_NodeId v_d = sl_NodeId(sl_map_get(v_found, sl_map_key(v_found, v_i)));
(void)v_d;
if (!eq_NodeId(v_d, v_subject)) {
{
sl_graph_definition(v_self, v_dst, v_d);
}
}
}}
return sl_buf_take_bytes(v_dst);
}
static void sl_focus_graph(Compiler * v_self, ty_FocusIndex v_index, Bytes v_revision) {
(void)v_self;
(void)v_index;
(void)v_revision;
WordMap t_15;
WordMap t_17;
WordMap t_42;
Bytes t_58;
WordMap t_89;
size_t t_182;
size_t t_199;
WordMap t_248;
WordMap t_318;
{
ty_CallerGraph v_graph = (t_15 = sl_word_map(), t_17 = sl_word_map(), sl_CallerGraph(t_15, t_17, sl_buffer()));
(void)v_graph;
bool v_builtin = sl_focus_builtin(v_self, ((v_self->f_config).f_query).f_name);
(void)v_builtin;
WordMap v_names = sl_graph_compiler_names(v_self);
(void)v_names;
(t_42 = v_graph.f_heads, sl_graph_bind(v_self, v_index, t_42, v_names, v_builtin));
ty_NodeId v_subject = (t_58 = ((v_self->f_config).f_query).f_name, sl_graph_subject(v_self, v_names, t_58, v_builtin));
(void)v_subject;
sl_graph_walk(v_self, v_graph, v_subject);
ty_FocusOptions v_query = (v_self->f_config).f_query;
(void)v_query;
Buffer v_dst = sl_buffer();
(void)v_dst;
Bytes v_text = (v_query.f_group ? (t_89 = v_graph.f_found, sl_graph_context(v_self, v_index, t_89, v_subject)) : SL_BYTES(""));
(void)v_text;
if ((v_self->f_config).f_json) {
{
sl_focus_current(v_self, sl_node_source(v_self, ((size_t)0)));
sl_buf_append(v_dst, SL_BYTES("{\"version\":1,\"scope\":"));
sl_json_string(v_dst, (sl_compiler_mode(v_self) ? SL_BYTES("compiler") : SL_BYTES("imports")));
sl_buf_append(v_dst, SL_BYTES(",\"name\":"));
sl_json_string(v_dst, v_query.f_name);
sl_json_detail(v_dst, SL_BYTES("symbol"), sl_graph_label(v_self, v_subject));
sl_json_detail(v_dst, SL_BYTES("revision"), v_revision);
sl_buf_append(v_dst, (v_query.f_checked ? SL_BYTES(",\"checked\":true") : SL_BYTES(",\"checked\":false")));
sl_buf_append(v_dst, (v_query.f_transitive ? SL_BYTES(",\"transitive\":true") : SL_BYTES(",\"transitive\":false")));
if (t_182 = v_subject.f_raw, (t_182!=((size_t)0))) {
{
sl_focus_describe(v_self, v_dst, v_subject);
if ((v_query.f_checked && (t_199 = v_subject.f_raw, sl_is_kind(v_self, t_199, sl_KFunction())))) {
{
sl_focus_facts(v_self, v_dst, v_subject);
}
}
}
}
sl_buf_append(v_dst, SL_BYTES(",\"callers\":["));
{
size_t v_i = ((size_t)0);
size_t stop = sl_map_len(v_graph.f_found);
for (; v_i < stop; ++v_i) {
if (v_i!=((size_t)0)) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_json_string(v_dst, (t_248 = v_graph.f_found, sl_map_key(t_248, v_i)));
}}
sl_buf_append(v_dst, SL_BYTES("],\"sites\":["));
sl_buf_append(v_dst, sl_buf_take_bytes(v_graph.f_sites));
sl_buf_append(v_dst, SL_BYTES("]"));
if (v_query.f_group) {
{
sl_json_detail(v_dst, SL_BYTES("context"), v_text);
}
}
sl_buf_append(v_dst, SL_BYTES("}\n"));
}
} else {
if (v_query.f_group) {
sl_buf_append(v_dst, v_text);
} else {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_map_len(v_graph.f_found);
for (; v_i < stop; ++v_i) {
sl_focus_line(v_dst, (t_318 = v_graph.f_found, sl_map_key(t_318, v_i)));
}}
}
}
}
sl_buf_write(v_dst);
}
}
static bool sl_selected_sum(const Compiler * v_self, ty_NodeId v_decl) {
(void)v_self;
(void)v_decl;
size_t t_13;
size_t t_21;
size_t t_36;
return ((t_13 = (v_self->f_match_subject).f_raw, (t_13==((size_t)0))) ? (t_21 = v_decl.f_raw, sl_is_kind(v_self, t_21, sl_KTypeApply())) : ((eq_NodeId(v_decl, v_self->f_match_subject)) || (t_36 = sl_template_of(v_self, v_decl.f_raw), (t_36==(v_self->f_match_subject).f_raw))));
}
static void sl_missing_case(Compiler * v_self, ty_NodeId v_site, ty_NodeId v_decl, ty_ChildIndex v_index) {
(void)v_self;
(void)v_site;
(void)v_decl;
(void)v_index;
size_t t_17;
size_t t_39;
size_t t_54;
size_t t_50;
ty_Span t_77;
{
Bytes v_name = (t_17 = v_decl.f_raw, sl_variant_name(v_self, t_17, v_index.f_raw));
(void)v_name;
if ((((v_self->f_config).f_query).f_matches && sl_selected_sum(v_self, v_decl))) {
{
Bytes v_label = ((t_39 = v_decl.f_raw, sl_is_kind(v_self, t_39, sl_KTypeApply())) ? v_name : sl_original(v_self, (t_54 = (t_50 = v_decl.f_raw, sl_child(v_self, t_50, v_index.f_raw)), sl_child(v_self, t_54, ((size_t)0)))));
(void)v_label;
SL_VEC_PUSH(ty_MissingArm, &v_self->f_omissions, (sl_MissingArm(v_site, v_label)));
}
} else {
(t_77 = sl_source_span(v_self, v_site), sl_report(v_self, t_77, SL_BYTES("missing_case"), SL_BYTES("non-exhaustive match"), v_name, SL_BYTES(""), SL_BYTES(""), ((size_t)0)));
}
}
}
static void sl_focus_site(const Compiler * v_self, Buffer v_dst, WordMap v_first, ty_NodeId v_fn_id, ty_NodeId v_site, size_t v_number) {
(void)v_self;
(void)v_dst;
(void)v_first;
(void)v_fn_id;
(void)v_site;
(void)v_number;
Bytes t_39;
ty_ByteOffset t_42;
size_t t_53;
size_t t_65;
ty_ByteOffset t_135;
Bytes t_170;
ty_NodeId t_277;
size_t t_287;
{
ty_Span v_span = sl_source_span(v_self, v_site);
(void)v_span;
ty_SourcePart v_part = sl_focus_location(v_self, v_span);
(void)v_part;
ty_SourcePosition v_pos = (t_39 = sl_node_source(v_self, (v_span.f_file).f_raw), t_42 = v_part.f_start, sl_line_column(t_39, t_42, v_span.f_start));
(void)v_pos;
Bytes v_name = sl_display_name(v_self, (t_53 = v_fn_id.f_raw, sl_spelling(v_self, t_53, ((size_t)0))));
(void)v_name;
Bytes v_ty = sl_focus_value_type(v_self, sl_inferred_type(v_self, (t_65 = v_site.f_raw, sl_child(v_self, t_65, ((size_t)0)))));
(void)v_ty;
bool v_json = (v_self->f_config).f_json;
(void)v_json;
if (v_json) {
{
sl_buf_append(v_dst, SL_BYTES("{\"function\":"));
sl_json_string(v_dst, v_name);
if (v_number!=((size_t)0)) {
{
sl_driver_number(v_dst, SL_BYTES(",\"site\":"), v_number);
}
}
sl_json_detail(v_dst, SL_BYTES("type"), v_ty);
sl_json_detail(v_dst, SL_BYTES("file"), v_part.f_path);
(t_135 = v_span.f_start, sl_focus_range(v_dst, SL_BYTES("file_span"), v_part, t_135, v_span.f_end));
sl_driver_number(v_dst, SL_BYTES(",\"line\":"), v_pos.f_line);
sl_driver_number(v_dst, SL_BYTES(",\"column\":"), v_pos.f_column);
sl_buf_append(v_dst, SL_BYTES(",\"missing\":["));
}
} else {
{
sl_buf_append(v_dst, ((t_170 = v_part.f_path, equal(t_170, SL_BYTES(""))) ? SL_BYTES("<stdin>") : v_part.f_path));
sl_driver_number(v_dst, SL_BYTES(":"), v_pos.f_line);
sl_driver_number(v_dst, SL_BYTES(":"), v_pos.f_column);
sl_buf_append(v_dst, SL_BYTES("  "));
sl_buf_append(v_dst, v_name);
sl_buf_append(v_dst, SL_BYTES("  "));
sl_buf_append(v_dst, v_ty);
}
}
size_t v_start = sl_map_get(v_first, sl_number_text(v_site.f_raw));
(void)v_start;
if (v_start>((size_t)0)) {
{
size_t v_j = sub(v_start, ((size_t)1));
(void)v_j;
if ((!v_json)) {
{
sl_buf_append(v_dst, SL_BYTES("  missing "));
}
}
while (((v_j<(v_self->f_omissions).len) && (t_277 = (SL_VEC_AT(ty_MissingArm, v_self->f_omissions, (v_j))).f_site, (eq_NodeId(t_277, v_site))))) {
size_t before = (t_287 = (v_self->f_omissions).len, sub(t_287, v_j));
if (v_j!=sub(v_start, ((size_t)1))) {
{
sl_buf_append(v_dst, (v_json ? SL_BYTES(",") : SL_BYTES(", ")));
}
}
Bytes v_label = (SL_VEC_AT(ty_MissingArm, v_self->f_omissions, (v_j))).f_label;
(void)v_label;
if (v_json) {
sl_json_string(v_dst, v_label);
} else {
sl_buf_append(v_dst, v_label);
}
v_j = add(v_j, ((size_t)1));
require((t_287 = (v_self->f_omissions).len, sub(t_287, v_j)) < before, "loop measure did not decrease");
}
}
}
sl_buf_append(v_dst, (v_json ? SL_BYTES("]}") : SL_BYTES("\n")));
}
}
static Bytes sl_match_key(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
ty_FileId t_15;
return (t_15 = sl_FileId(sl_module_of(v_self, v_n)), sl_focus_key(t_15, sl_number_text(sl_source_start(v_self, v_n))));
}
static SlopVec sl_checked_matches(const Compiler * v_self, WordMap v_sites) {
(void)v_self;
(void)v_sites;
size_t t_52;
size_t t_95;
size_t t_116;
ty_NodeId t_130;
SlopVec v_rows = ((SlopVec){0});
(void)v_rows;
size_t v_program = sl_root(v_self);
(void)v_program;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if ((sl_is_kind(v_self, v_d, sl_KFunction()) && (!sl_lambda_function(v_self, v_d)))) {
{
{
size_t v_source = (t_52 = sl_signature_end(v_self, v_d), add(t_52, ((size_t)1)));
size_t stop = v_d;
for (; v_source < stop; ++v_source) {
size_t v_n = sl_checked_node(v_self, v_source);
(void)v_n;
if ((sl_is_kind(v_self, v_n, sl_KMatch()) && sl_selected_sum(v_self, sl_NodeId(sl_sum_id(v_self, sl_inferred_type(v_self, sl_child(v_self, v_n, ((size_t)0)))))))) {
{
Bytes v_key = sl_match_key(v_self, v_n);
(void)v_key;
if (((t_95 = (v_self->f_case_edits).len, (t_95==((size_t)0))) && (!sl_map_has(v_sites, v_key)))) {
{
sl_map_put(v_sites, v_key, (t_116 = sl_map_len(v_sites), add(t_116, ((size_t)1))));
}
}
SL_VEC_PUSH(ty_CheckedMatch, &v_rows, ((t_130 = sl_NodeId(v_d), sl_CheckedMatch(t_130, sl_NodeId(v_n)))));
}
}
}}
}
}
}}
SlopVec out_t_146 = slop_vec_take(&v_rows);
slop_vec_drop(&v_rows);
return out_t_146;
}
static void sl_focus_sites(const Compiler * v_self, Buffer v_dst, WordMap v_sites) {
(void)v_self;
(void)v_dst;
(void)v_sites;
ty_NodeId t_50;
Bytes t_63;
ty_NodeId t_118;
ty_NodeId t_121;
size_t t_137;
{
WordMap v_first = sl_word_map();
(void)v_first;
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_omissions).len;
for (; v_i < stop; ++v_i) {
ty_NodeId v_site = (SL_VEC_AT(ty_MissingArm, v_self->f_omissions, (v_i))).f_site;
(void)v_site;
if (((v_i==((size_t)0)) || (t_50 = (SL_VEC_AT(ty_MissingArm, v_self->f_omissions, (sub(v_i, ((size_t)1))))).f_site, (!eq_NodeId(t_50, v_site))))) {
{
(t_63 = sl_number_text(v_site.f_raw), sl_map_put(v_first, t_63, SL_NEXT_PROVEN(v_i, ((size_t)1))));
}
}
}}
SlopVec v_rows = sl_checked_matches(v_self, v_sites);
(void)v_rows;
{
size_t v_i = ((size_t)0);
size_t stop = v_rows.len;
for (; v_i < stop; ++v_i) {
if (((v_i!=((size_t)0)) && (v_self->f_config).f_json)) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
ty_CheckedMatch v_row = SL_VEC_AT(ty_CheckedMatch, v_rows, (v_i));
(void)v_row;
(t_118 = v_row.f_function, t_121 = v_row.f_site, sl_focus_site(v_self, v_dst, v_first, t_118, t_121, sl_map_get(v_sites, sl_match_key(v_self, (v_row.f_site).f_raw))));
}}
if (((t_137 = v_rows.len, (t_137==((size_t)0))) && (!(v_self->f_config).f_json))) {
{
sl_focus_line(v_dst, SL_BYTES("No checked match sites."));
}
}
slop_vec_drop(&v_rows);
}
}
static ty_NodeId sl_focus_union(const Compiler * v_self, ty_FocusIndex v_index, Bytes v_name) {
(void)v_self;
(void)v_index;
(void)v_name;
ty_FileId t_19;
size_t t_26;
size_t t_69;
Bytes t_82;
Bytes t_90;
size_t t_99;
Bytes t_109;
ty_NodeId v_found = (t_19 = sl_FileId(((size_t)0)), sl_focus_type(v_index, t_19, v_name));
(void)v_found;
if (((t_26 = v_found.f_raw, (t_26==((size_t)0))) && !equal(v_name, SL_BYTES("Result")))) {
{
{
size_t v_file = ((size_t)1);
size_t stop = sl_module_count(v_self);
for (; v_file < stop; ++v_file) {
size_t v_unit = sl_module_root(v_self, v_file);
(void)v_unit;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_unit);
for (; v_i < stop; ++v_i) {
ty_NodeId v_d = sl_NodeId(sl_child(v_self, v_unit, v_i));
(void)v_d;
if ((((t_69 = v_d.f_raw, sl_is_kind(v_self, t_69, sl_KTags())) && sl_is_public(v_self, v_d.f_raw)) && ((t_82 = sl_focus_name(v_self, v_d), equal(t_82, v_name)) || (t_90 = sl_graph_label(v_self, v_d), equal(t_90, v_name))))) {
{
if (t_99 = v_found.f_raw, (t_99!=((size_t)0))) {
{
Bytes v_both = (t_109 = sl_graph_label(v_self, v_found), sl_join_bytes(t_109, sl_join_bytes(SL_BYTES(" or "), sl_graph_label(v_self, v_d))));
(void)v_both;
sl_focus_error(v_self, SL_BYTES("ambiguous_symbol"), sl_join_bytes(SL_BYTES("qualify the name, for example "), v_both));
}
}
v_found = v_d;
}
}
}}
}}
}
}
return v_found;
}
static void sl_focus_matches(Compiler * v_self, ty_FocusIndex v_index, Bytes v_revision) {
(void)v_self;
(void)v_index;
(void)v_revision;
size_t t_31;
size_t t_39;
size_t t_57;
Bytes t_87;
Bytes t_122;
{
Bytes v_name = ((v_self->f_config).f_query).f_name;
(void)v_name;
ty_NodeId v_decl = sl_focus_union(v_self, v_index, v_name);
(void)v_decl;
if (((!((t_31 = v_decl.f_raw, (t_31!=((size_t)0))) && (t_39 = v_decl.f_raw, sl_is_kind(v_self, t_39, sl_KTags())))) && (!((equal(v_name, SL_BYTES("Result")) && (!sl_compiler_mode(v_self))) && (t_57 = v_decl.f_raw, (t_57==((size_t)0))))))) {
{
sl_focus_error(v_self, SL_BYTES("not_union"), SL_BYTES("--matches expects a tagged union"));
}
}
{
ty_NodeId value = v_decl;
v_self->f_match_subject = value;
}
if ((t_87 = (((v_self->f_config).f_query).f_cases).f_variant, !equal(t_87, SL_BYTES("")))) {
{
sl_check_case_request(v_self, v_decl);
}
}
{
ty_NodeId value = sl_focus_unit(v_self, sl_FileId(((size_t)0)));
v_self->f_focus_unit_id = value;
}
{
SlopVec value = sl_collect_templates(v_self);
slop_vec_drop(&v_self->f_templates);
v_self->f_templates = value;
}
if ((t_122 = (((v_self->f_config).f_query).f_cases).f_variant, !equal(t_122, SL_BYTES("")))) {
sl_preview_case(v_self, v_revision);
} else {
{
sl_check_unit(v_self);
sl_match_report(v_self, v_revision, sl_word_map());
}
}
}
}
static void sl_match_report(Compiler * v_self, Bytes v_revision, WordMap v_sites) {
(void)v_self;
(void)v_revision;
(void)v_sites;
size_t t_17;
Bytes t_40;
size_t t_91;
size_t t_96;
{
bool v_bad = (t_17 = (v_self->f_omissions).len, (t_17>((size_t)0)));
(void)v_bad;
Buffer v_dst = sl_buffer();
(void)v_dst;
if (((v_self->f_config).f_json || (t_40 = (((v_self->f_config).f_query).f_cases).f_variant, !equal(t_40, SL_BYTES(""))))) {
{
sl_focus_current(v_self, sl_node_source(v_self, ((size_t)0)));
}
}
if ((v_self->f_config).f_json) {
{
if (v_bad) {
{
ty_MissingArm v_missing = SL_VEC_AT(ty_MissingArm, v_self->f_omissions, (((size_t)0)));
(void)v_missing;
ty_Span v_span = sl_source_span(v_self, v_missing.f_site);
(void)v_span;
sl_select_source(v_self, (v_span.f_file).f_raw);
v_dst = (t_91 = (v_span.f_start).f_raw, t_96 = (v_span.f_end).f_raw, sl_begin_diagnostic(v_self, SL_BYTES("compile"), t_91, t_96, SL_BYTES("missing_case"), SL_BYTES("non-exhaustive match")));
sl_json_detail(v_dst, SL_BYTES("missing"), v_missing.f_label);
sl_buf_append(v_dst, SL_BYTES(","));
}
} else {
sl_buf_append(v_dst, SL_BYTES("{"));
}
sl_buf_append(v_dst, SL_BYTES("\"version\":1,\"name\":"));
sl_json_string(v_dst, ((v_self->f_config).f_query).f_name);
sl_json_detail(v_dst, SL_BYTES("revision"), v_revision);
sl_buf_append(v_dst, SL_BYTES(",\"matches\":["));
}
}
sl_focus_sites(v_self, v_dst, v_sites);
if ((v_self->f_config).f_json) {
{
sl_buf_append(v_dst, SL_BYTES("]}\n"));
}
}
if (v_bad) {
{
sl_err_bytes(sl_buf_take_bytes(v_dst));
sl_reject();
}
} else {
sl_buf_write(v_dst);
}
}
}
static void sl_patch_error(const Compiler * v_self) {
(void)v_self;
sl_focus_error(v_self, SL_BYTES("invalid_patch"), SL_BYTES("expected a JSON pair of strings [old, new]"));
}
static size_t sl_patch_expect(const Compiler * v_self, Bytes v_s, size_t v_start, uint8_t v_c) {
(void)v_self;
(void)v_s;
(void)v_start;
(void)v_c;
uint8_t t_35;
size_t v_i = sl_skip_any(v_s, v_start, SL_BYTES(" \n\r\t"));
(void)v_i;
if (((v_i==v_s.len) || (t_35 = at(v_s, v_i), (t_35!=v_c)))) {
{
sl_patch_error(v_self);
}
}
return add(v_i, ((size_t)1));
}
static size_t sl_patch_hex(const Compiler * v_self, Bytes v_s, size_t v_start) {
(void)v_self;
(void)v_s;
(void)v_start;
size_t t_17;
size_t t_123;
if (t_17 = sub(v_s.len, v_start), (t_17<((size_t)4))) {
{
sl_patch_error(v_self);
}
}
size_t v_n = ((size_t)0);
(void)v_n;
{
size_t v_i = v_start;
size_t stop = add(v_start, ((size_t)4));
for (; v_i < stop; ++v_i) {
size_t v_c = sl_widen(at(v_s, v_i));
(void)v_c;
size_t v_x = (((v_c>=((size_t)48)) && (v_c<=((size_t)57))) ? sub(v_c, ((size_t)48)) : (((v_c>=((size_t)65)) && (v_c<=((size_t)70))) ? sub(v_c, ((size_t)55)) : (((v_c>=((size_t)97)) && (v_c<=((size_t)102))) ? sub(v_c, ((size_t)87)) : ((size_t)16))));
(void)v_x;
if (v_x==((size_t)16)) {
{
sl_patch_error(v_self);
}
}
v_n = (t_123 = sl_mul(v_n, ((size_t)16)), add(t_123, v_x));
}}
return v_n;
}
static void sl_patch_scalar(Buffer v_dst, size_t v_n) {
(void)v_dst;
(void)v_n;
size_t t_91;
size_t t_112;
if (v_n<((size_t)128)) {
sl_buf_push(v_dst, sl_narrow(v_n));
} else {
{
if (v_n<((size_t)2048)) {
sl_buf_push(v_dst, sl_narrow(add(((size_t)192), sl_div(v_n, ((size_t)64)))));
} else {
{
if (v_n<((size_t)65536)) {
sl_buf_push(v_dst, sl_narrow(add(((size_t)224), sl_div(v_n, ((size_t)4096)))));
} else {
{
sl_buf_push(v_dst, sl_narrow(add(((size_t)240), sl_div(v_n, ((size_t)262144)))));
sl_buf_push(v_dst, sl_narrow(add(((size_t)128), (t_91 = sl_div(v_n, ((size_t)4096)), sl_rem(t_91, ((size_t)64))))));
}
}
sl_buf_push(v_dst, sl_narrow(add(((size_t)128), (t_112 = sl_div(v_n, ((size_t)64)), sl_rem(t_112, ((size_t)64))))));
}
}
sl_buf_push(v_dst, sl_narrow(add(((size_t)128), sl_rem(v_n, ((size_t)64)))));
}
}
}
static ty_PatchString sl_patch_string(const Compiler * v_self, Bytes v_s, size_t v_start) {
(void)v_self;
(void)v_s;
(void)v_start;
uint8_t t_36;
size_t t_194;
size_t t_189;
Bytes t_319;
Buffer v_dst = sl_buffer();
(void)v_dst;
size_t v_i = sl_patch_expect(v_self, v_s, v_start, ((size_t)34));
(void)v_i;
while (((v_i<v_s.len) && (t_36 = at(v_s, v_i), (t_36!=((size_t)34))))) {
size_t before = sub(v_s.len, v_i);
uint8_t v_c = at(v_s, v_i);
(void)v_c;
v_i = add(v_i, ((size_t)1));
if (v_c<((size_t)32)) {
sl_patch_error(v_self);
} else {
if (v_c!=((size_t)92)) {
sl_buf_push(v_dst, v_c);
} else {
{
if (v_i==v_s.len) {
{
sl_patch_error(v_self);
}
}
uint8_t v_escape = at(v_s, v_i);
(void)v_escape;
v_i = add(v_i, ((size_t)1));
if (v_escape==((size_t)117)) {
{
size_t v_high = sl_patch_hex(v_self, v_s, v_i);
(void)v_high;
v_i = add(v_i, ((size_t)4));
if (((v_high>=((size_t)55296)) && (v_high<((size_t)56320)))) {
{
if ((!sl_starts_with(v_s, v_i, SL_BYTES("\\u")))) {
{
sl_patch_error(v_self);
}
}
size_t v_low = sl_patch_hex(v_self, v_s, add(v_i, ((size_t)2)));
(void)v_low;
if (((v_low<((size_t)56320)) || (v_low>=((size_t)57344)))) {
{
sl_patch_error(v_self);
}
}
sl_patch_scalar(v_dst, (t_194 = add(((size_t)65536), (t_189 = sub(v_high, ((size_t)55296)), sl_mul(t_189, ((size_t)1024)))), add(t_194, sub(v_low, ((size_t)56320)))));
v_i = add(v_i, ((size_t)6));
}
} else {
if (((v_high>=((size_t)56320)) && (v_high<((size_t)57344)))) {
sl_patch_error(v_self);
} else {
sl_patch_scalar(v_dst, v_high);
}
}
}
} else {
if (sl_contains(SL_BYTES("\"\\/"), v_escape)) {
sl_buf_push(v_dst, v_escape);
} else {
if (sl_contains(SL_BYTES("bfnrt"), v_escape)) {
{
sl_buf_push(v_dst, ((v_escape==((size_t)98)) ? ((size_t)8) : ((v_escape==((size_t)102)) ? ((size_t)12) : ((v_escape==((size_t)110)) ? ((size_t)10) : ((v_escape==((size_t)114)) ? ((size_t)13) : ((size_t)9))))));
}
} else {
sl_patch_error(v_self);
}
}
}
}
}
}
progress(v_s.len, before, v_i);
}
if (v_i==v_s.len) {
{
sl_patch_error(v_self);
}
}
return (t_319 = sl_buf_take_bytes(v_dst), sl_PatchString(t_319, add(v_i, ((size_t)1))));
}
static ty_TextPair sl_focus_patch(const Compiler * v_self, Bytes v_s) {
(void)v_self;
(void)v_s;
size_t t_12;
size_t t_45;
size_t t_65;
size_t t_62;
size_t t_59;
Bytes t_78;
if (t_12 = sl_utf8_error(v_s), (t_12!=v_s.len)) {
{
sl_patch_error(v_self);
}
}
ty_PatchString v_left = sl_patch_string(v_self, v_s, sl_patch_expect(v_self, v_s, ((size_t)0), ((size_t)91)));
(void)v_left;
ty_PatchString v_right = sl_patch_string(v_self, v_s, (t_45 = v_left.f_next, sl_patch_expect(v_self, v_s, t_45, ((size_t)44))));
(void)v_right;
if (t_65 = (t_62 = (t_59 = v_right.f_next, sl_patch_expect(v_self, v_s, t_59, ((size_t)93))), sl_skip_any(v_s, t_62, SL_BYTES(" \n\r\t"))), (t_65!=v_s.len)) {
{
sl_patch_error(v_self);
}
}
return (t_78 = v_left.f_text, sl_TextPair(t_78, v_right.f_text));
}
static bool sl_contracts_allowed(const Compiler * v_self) {
(void)v_self;
return (((v_self->f_config).f_query).f_proof || (v_self->f_config).f_erase);
}
static void sl_inspect_body(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_19;
{
if ((((v_self->f_config).f_query).f_proof && (t_19 = sl_template_of(v_self, v_d), (t_19!=((size_t)0))))) {
{
{
ty_NodeId value = sl_NodeId(v_d);
v_self->f_proof_instance = value;
}
}
}
sl_inspect(v_self, v_d, false);
{
ty_NodeId value = sl_NodeId(((size_t)0));
v_self->f_proof_instance = value;
}
}
}
static bool sl_proof_option(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_33;
size_t t_46;
Bytes t_59;
size_t t_88;
size_t t_97;
size_t t_105;
Bytes t_118;
Bytes t_131;
size_t t_143;
Bytes t_153;
bool v_valid = false;
(void)v_valid;
if (((((((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KTags())) && sl_generic(v_self, v_d)) && (t_33 = sl_arity(v_self, v_d), (t_33==((size_t)4)))) && (t_46 = sl_arity(v_self, sl_child(v_self, v_d, ((size_t)1))), (t_46==((size_t)1)))) && (t_59 = sl_original(v_self, sl_child(v_self, v_d, ((size_t)0))), equal(t_59, SL_BYTES("Option"))))) {
{
size_t v_empty = sl_child(v_self, v_d, ((size_t)2));
(void)v_empty;
size_t v_some = sl_child(v_self, v_d, ((size_t)3));
(void)v_some;
size_t v_param = (t_88 = sl_child(v_self, v_d, ((size_t)1)), sl_child(v_self, t_88, ((size_t)0)));
(void)v_param;
v_valid = ((((((t_97 = sl_arity(v_self, v_empty), (t_97==((size_t)1))) && (t_105 = sl_arity(v_self, v_some), (t_105==((size_t)2)))) && (t_118 = sl_original(v_self, sl_child(v_self, v_empty, ((size_t)0))), equal(t_118, SL_BYTES("None")))) && (t_131 = sl_original(v_self, sl_child(v_self, v_some, ((size_t)0))), equal(t_131, SL_BYTES("Some")))) && (t_143 = sl_child(v_self, v_some, ((size_t)1)), sl_is_kind(v_self, t_143, sl_KName()))) && (t_153 = sl_spelling(v_self, v_some, ((size_t)1)), equal(t_153, sl_spelling(v_self, v_param, ((size_t)0)))));
}
}
return v_valid;
}
static void sl_proof_header(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
bool t_14;
bool t_45;
size_t t_75;
size_t t_97;
bool t_129;
bool t_155;
{
(t_14 = (!sl_hidden_fields(v_self, v_d)), sl_need(v_self, t_14, v_d, SL_BYTES("opaque records are outside the proof profile")));
(t_45 = (((sl_is_kind(v_self, v_d, sl_KFunction()) || sl_is_kind(v_self, v_d, sl_KRecord())) || sl_is_kind(v_self, v_d, sl_KTags())) || sl_static_callback(v_self, v_d)), sl_need(v_self, t_45, v_d, SL_BYTES("proof modules support functions, records, tagged unions and static function types")));
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
size_t v_start = (sl_generic(v_self, v_d) ? ((size_t)4) : ((size_t)3));
(void)v_start;
size_t v_prefix = ((t_75 = sl_child(v_self, v_d, v_start), sl_is_kind(v_self, t_75, sl_KEffects())) ? add(v_start, ((size_t)1)) : v_start);
(void)v_prefix;
bool v_promised = false;
(void)v_promised;
{
size_t v_i = v_prefix;
size_t stop = (t_97 = sl_arity(v_self, v_d), sub(t_97, ((size_t)1)));
for (; v_i < stop; ++v_i) {
size_t v_clause = sl_child(v_self, v_d, v_i);
(void)v_clause;
(t_129 = ((sl_is_kind(v_self, v_clause, sl_KRequires()) || sl_is_kind(v_self, v_clause, sl_KEnsures())) || sl_is_kind(v_self, v_clause, sl_KDecreases())), sl_need(v_self, t_129, v_clause, SL_BYTES("expected requires, ensures or decreases")));
if (sl_is_kind(v_self, v_clause, sl_KEnsures())) {
{
v_promised = true;
}
}
}}
(t_155 = ((!sl_generic(v_self, v_d)) || v_promised), sl_need(v_self, t_155, v_d, SL_BYTES("a generic proof needs an ensures clause")));
}
}
}
}
static void sl_proof_uses(Compiler * v_self) {
(void)v_self;
Bytes t_44;
ty_Span t_90;
Bytes t_104;
{
WordMap v_used = sl_word_map();
(void)v_used;
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_instances).len;
for (; v_i < stop; ++v_i) {
size_t v_d = sl_template_of(v_self, (SL_VEC_AT(ty_NodeId, v_self->f_instances, (v_i))).f_raw);
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
(t_44 = sl_spelling(v_self, v_d, ((size_t)0)), sl_map_put(v_used, t_44, ((size_t)1)));
}
}
}}
{
size_t v_i = ((size_t)0);
size_t stop = sl_generic_count(v_self);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_generic_at(v_self, v_i);
(void)v_d;
if ((sl_is_kind(v_self, v_d, sl_KFunction()) && (!sl_map_has(v_used, sl_spelling(v_self, v_d, ((size_t)0)))))) {
{
(t_90 = sl_source_span(v_self, sl_NodeId(sl_child(v_self, v_d, ((size_t)0)))), t_104 = sl_spelling(v_self, v_d, ((size_t)0)), sl_report(v_self, t_90, SL_BYTES("unused_generic"), SL_BYTES("proof needs a concrete call to this function"), SL_BYTES(""), SL_BYTES(""), t_104, ((size_t)0)));
}
}
}}
}
}
static bool sl_proof_clause(ty_NodeKind v_k) {
(void)v_k;
return ((((eq_NodeKind(v_k, sl_KRequires())) || (eq_NodeKind(v_k, sl_KEnsures()))) || (eq_NodeKind(v_k, sl_KDecreases()))) || sl_proof_only(v_k));
}
static Bytes sl_proof_callee(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
size_t t_25;
Bytes v_name = SL_BYTES("");
(void)v_name;
if ((sl_is_kind(v_self, v_n, sl_KCall()) && (t_25 = sl_child(v_self, v_n, ((size_t)0)), sl_is_kind(v_self, t_25, sl_KName())))) {
{
Bytes v_head = sl_original(v_self, sl_child(v_self, v_n, ((size_t)0)));
(void)v_head;
if ((((((((!equal(v_head, SL_BYTES("old")) && !equal(v_head, SL_BYTES("all"))) && !equal(v_head, SL_BYTES("byte"))) && !equal(v_head, SL_BYTES("decimal"))) && !equal(v_head, SL_BYTES("concat"))) && !equal(v_head, SL_BYTES("count_byte"))) && !equal(v_head, SL_BYTES("trunc_div"))) && !equal(v_head, SL_BYTES("trunc_rem")))) {
{
v_name = v_head;
}
}
}
}
return v_name;
}
static size_t sl_proof_target(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
size_t t_23;
size_t t_33;
Bytes v_name = sl_proof_callee(v_self, v_n);
(void)v_name;
size_t v_d = ((!equal(v_name, SL_BYTES("")) && (t_23 = sl_module_count(v_self), (t_23>((size_t)0)))) ? (t_33 = sl_module_of(v_self, v_n), sl_lookup(v_self, t_33, v_name, false)) : ((size_t)0));
(void)v_d;
return ((((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KFunction())) && (!sl_generic(v_self, v_d))) ? v_d : ((size_t)0));
}
static void sl_proof_node(const Compiler * v_self, Buffer v_dst, size_t v_n, bool v_logical) {
(void)v_self;
(void)v_dst;
(void)v_n;
(void)v_logical;
size_t t_43;
size_t t_53;
Bytes t_61;
size_t t_111;
Bytes t_229;
size_t t_252;
size_t t_404;
size_t t_446;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_n);
(void)v_k;
size_t v_target = (v_logical ? sl_proof_target(v_self, v_n) : ((size_t)0));
(void)v_target;
size_t v_binding = (((v_logical && (eq_NodeKind(v_k, sl_KVariable()))) && (t_43 = sl_module_count(v_self), (t_43>((size_t)0)))) ? (t_53 = sl_module_of(v_self, v_n), t_61 = sl_original(v_self, sl_child(v_self, v_n, ((size_t)0))), sl_lookup(v_self, t_53, t_61, false)) : ((size_t)0));
(void)v_binding;
bool v_named = (((v_binding!=((size_t)0)) && sl_is_kind(v_self, v_binding, sl_KFunction())) && (!sl_generic(v_self, v_binding)));
(void)v_named;
bool v_clause = (v_logical || sl_proof_clause(v_k));
(void)v_clause;
bool v_constructor = ((eq_NodeKind(v_k, sl_KCall())) && (t_111 = sl_child(v_self, v_n, ((size_t)0)), sl_is_fact(v_self, t_111, sl_ResultCall())));
(void)v_constructor;
size_t v_resolved = (((!v_logical) && ((eq_NodeKind(v_k, sl_KVariable())) || (eq_NodeKind(v_k, sl_KCall())))) ? sl_number_of(v_self, sl_child(v_self, v_n, ((size_t)0))) : ((size_t)0));
(void)v_resolved;
bool v_provider = (((eq_NodeKind(v_k, sl_KVariable())) && (v_resolved!=((size_t)0))) && sl_function_value(v_self, sl_inferred_type(v_self, v_n)));
(void)v_provider;
bool v_indirect = ((eq_NodeKind(v_k, sl_KCall())) && sl_static_callback(v_self, v_resolved));
(void)v_indirect;
sl_buf_append(v_dst, SL_BYTES("["));
sl_json_string(v_dst, ((v_target!=((size_t)0)) ? SL_BYTES("proof_call") : (v_provider ? SL_BYTES("function_ref") : (v_indirect ? SL_BYTES("indirect_call") : (((eq_NodeKind(v_k, sl_KCallback())) && sl_static_callback(v_self, v_n)) ? SL_BYTES("static_callback") : (v_constructor ? ((t_229 = sl_original(v_self, sl_child(v_self, v_n, ((size_t)0))), equal(t_229, SL_BYTES("Ok"))) ? SL_BYTES("ok") : SL_BYTES("err")) : (((eq_NodeKind(v_k, sl_KCall())) && (t_252 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_receiver, (t_252==((size_t)2)))) ? SL_BYTES("implicit_call") : sl_tag(v_self, v_n))))))));
sl_driver_number(v_dst, SL_BYTES(","), sl_source_start(v_self, v_n));
sl_driver_number(v_dst, SL_BYTES(","), sl_source_end(v_self, v_n));
sl_buf_append(v_dst, SL_BYTES(","));
sl_json_string(v_dst, sl_type_key(sl_inferred_type(v_self, v_n)));
sl_buf_append(v_dst, SL_BYTES(","));
sl_json_string(v_dst, ((v_target!=((size_t)0)) ? sl_spelling(v_self, v_target, ((size_t)0)) : ((v_provider || v_indirect) ? sl_spelling(v_self, v_resolved, ((size_t)0)) : (v_named ? sl_spelling(v_self, v_binding, ((size_t)0)) : (((((((eq_NodeKind(v_k, sl_KName())) || (eq_NodeKind(v_k, sl_KTypeApply()))) || (eq_NodeKind(v_k, sl_KNumberToken()))) || (eq_NodeKind(v_k, sl_KStringToken()))) || (eq_NodeKind(v_k, sl_KCmp()))) || (eq_NodeKind(v_k, sl_KOp()))) ? sl_text(v_self, v_n) : (((eq_NodeKind(v_k, sl_KArm())) && (t_404 = sl_child(v_self, v_n, ((size_t)0)), sl_is_kind(v_self, t_404, sl_KName()))) ? sl_original(v_self, sl_child(v_self, v_n, ((size_t)0))) : SL_BYTES("")))))));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_n);
for (; v_i < stop; ++v_i) {
sl_buf_append(v_dst, SL_BYTES(","));
(t_446 = sl_child(v_self, v_n, v_i), sl_proof_node(v_self, v_dst, t_446, v_clause));
}}
sl_buf_append(v_dst, SL_BYTES("]"));
}
}
static void sl_proof_types(Compiler * v_self, Buffer v_dst, size_t v_program, size_t v_count, bool v_options) {
(void)v_self;
(void)v_dst;
(void)v_program;
(void)v_count;
(void)v_options;
size_t t_68;
Bytes t_113;
bool t_135;
size_t t_208;
size_t t_237;
{
bool v_started = false;
(void)v_started;
{
size_t v_i = v_count;
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
bool v_option = (sl_is_kind(v_self, v_d, sl_KTags()) && sl_proof_option(v_self, sl_template_of(v_self, v_d)));
(void)v_option;
bool v_result = (sl_is_kind(v_self, v_d, sl_KTypeApply()) && sl_result_key(sl_type_at(v_self, v_d)));
(void)v_result;
bool v_concrete = ((t_68 = sl_template_of(v_self, v_d), (t_68!=((size_t)0))) && (((sl_is_kind(v_self, v_d, sl_KFunction()) || sl_is_kind(v_self, v_d, sl_KRecord())) || sl_is_kind(v_self, v_d, sl_KTags())) || sl_static_callback(v_self, v_d)));
(void)v_concrete;
bool v_lifted = (sl_is_kind(v_self, v_d, sl_KFunction()) && (t_113 = sl_spelling(v_self, v_d, ((size_t)0)), sl_starts_with(t_113, ((size_t)0), SL_BYTES("0L"))));
(void)v_lifted;
(t_135 = (((v_concrete || v_result) || v_lifted) || (v_self->f_config).f_proof_tree), sl_need(v_self, t_135, v_d, SL_BYTES("unsupported type in proof")));
if (((v_option && v_options) || (v_result && (!v_options)))) {
{
if (v_started) {
sl_buf_append(v_dst, SL_BYTES(","));
} else {
sl_buf_append(v_dst, (v_options ? SL_BYTES(",\"option_types\":{") : SL_BYTES(",\"result_types\":{")));
}
v_started = true;
sl_json_string(v_dst, (v_option ? sl_spelling(v_self, v_d, ((size_t)0)) : sl_text(v_self, v_d)));
sl_buf_append(v_dst, SL_BYTES(":["));
sl_json_string(v_dst, (v_option ? (t_208 = sl_template_of(v_self, v_d), sl_spelling(v_self, t_208, ((size_t)0))) : sl_spelling(v_self, v_d, ((size_t)1))));
sl_buf_append(v_dst, SL_BYTES(","));
sl_json_string(v_dst, (v_option ? (t_237 = sl_child(v_self, v_d, ((size_t)2)), sl_spelling(v_self, t_237, ((size_t)1))) : sl_spelling(v_self, v_d, ((size_t)2))));
sl_buf_append(v_dst, SL_BYTES("]"));
}
}
}}
if (v_started) {
{
sl_buf_append(v_dst, SL_BYTES("}"));
}
}
}
}
static void sl_proof_unions(const Compiler * v_self, Buffer v_dst, size_t v_file, bool v_templates) {
(void)v_self;
(void)v_dst;
(void)v_file;
(void)v_templates;
bool t_67;
{
size_t v_link = (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_bindings;
(void)v_link;
bool v_started = false;
(void)v_started;
while (v_link>((size_t)0)) {
size_t before = v_link;
ty_Symbol v_symbol = SL_VEC_AT(ty_Symbol, v_self->f_symbols, (sub(v_link, ((size_t)1))));
(void)v_symbol;
size_t v_d = (v_symbol.f_decl).f_raw;
(void)v_d;
if (((((v_symbol.f_types && sl_is_kind(v_self, v_d, sl_KTags())) && (t_67 = sl_generic(v_self, v_d), (t_67==v_templates))) && (!sl_proof_option(v_self, v_d))) && (!sl_overflow_marker(v_self, v_d)))) {
{
sl_buf_append(v_dst, (v_started ? SL_BYTES(",") : (v_templates ? SL_BYTES(",\"union_templates\":[") : SL_BYTES(",\"unions\":["))));
sl_json_string(v_dst, sl_spelling(v_self, v_d, ((size_t)0)));
v_started = true;
}
}
v_link = v_symbol.f_previous;
require(v_link < before, "loop measure did not decrease");
}
if (v_started) {
{
sl_buf_append(v_dst, SL_BYTES("]"));
}
}
}
}
static void sl_proof_names(const Compiler * v_self, Buffer v_dst, size_t v_file) {
(void)v_self;
(void)v_dst;
(void)v_file;
{
size_t v_link = (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_bindings;
(void)v_link;
bool v_started = false;
(void)v_started;
while (v_link>((size_t)0)) {
size_t before = v_link;
ty_Symbol v_symbol = SL_VEC_AT(ty_Symbol, v_self->f_symbols, (sub(v_link, ((size_t)1))));
(void)v_symbol;
size_t v_d = (v_symbol.f_decl).f_raw;
(void)v_d;
if ((v_symbol.f_types && (sl_is_kind(v_self, v_d, sl_KRecord()) || sl_overflow_marker(v_self, v_d)))) {
{
sl_buf_append(v_dst, (v_started ? SL_BYTES(",") : SL_BYTES(",\"named_types\":[")));
sl_json_string(v_dst, sl_spelling(v_self, v_d, ((size_t)0)));
v_started = true;
}
}
v_link = v_symbol.f_previous;
require(v_link < before, "loop measure did not decrease");
}
if (v_started) {
{
sl_buf_append(v_dst, SL_BYTES("]"));
}
}
}
}
static void sl_proof_scope(const Compiler * v_self, Buffer v_dst, size_t v_file) {
(void)v_self;
(void)v_dst;
(void)v_file;
{
sl_proof_unions(v_self, v_dst, v_file, false);
sl_proof_unions(v_self, v_dst, v_file, true);
sl_proof_names(v_self, v_dst, v_file);
size_t v_choice = sl_lookup(v_self, v_file, SL_BYTES("Option"), true);
(void)v_choice;
if (sl_proof_option(v_self, v_choice)) {
{
sl_json_detail(v_dst, SL_BYTES("option"), sl_spelling(v_self, v_choice, ((size_t)0)));
}
}
}
}
static void sl_write_modules(const Compiler * v_self, Buffer v_dst, bool v_scopes) {
(void)v_self;
(void)v_dst;
(void)v_scopes;
{
sl_buf_append(v_dst, SL_BYTES(",\"modules\":["));
{
size_t v_i = ((size_t)0);
size_t stop = sl_module_count(v_self);
for (; v_i < stop; ++v_i) {
if (v_i!=((size_t)0)) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_buf_append(v_dst, SL_BYTES("{\"path\":"));
sl_json_string(v_dst, (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_i))).f_path);
if (v_scopes) {
{
sl_proof_scope(v_self, v_dst, v_i);
}
}
sl_json_detail(v_dst, SL_BYTES("source"), sl_node_source(v_self, v_i));
sl_buf_append(v_dst, SL_BYTES("}"));
}}
sl_buf_append(v_dst, SL_BYTES("]"));
}
}
static void sl_proof_definition(const Compiler * v_self, Buffer v_dst, size_t v_d) {
(void)v_self;
(void)v_dst;
(void)v_d;
size_t t_152;
size_t t_149;
{
sl_driver_number(v_dst, SL_BYTES("{\"file\":"), sl_module_of(v_self, v_d));
if (sl_hidden_fields(v_self, v_d)) {
{
sl_buf_append(v_dst, SL_BYTES(",\"opaque\":true"));
}
}
if ((sl_private_constructor(v_self, v_d) && (!sl_static_callback(v_self, v_d)))) {
{
sl_buf_append(v_dst, SL_BYTES(",\"private_constructor\":true"));
}
}
if ((sl_is_kind(v_self, v_d, sl_KTags()) && (!sl_overflow_marker(v_self, v_d)))) {
{
sl_buf_append(v_dst, SL_BYTES(",\"union\":true"));
}
}
size_t v_decl = sl_template_of(v_self, v_d);
(void)v_decl;
if (v_decl!=((size_t)0)) {
{
sl_json_detail(v_dst, SL_BYTES("template"), sl_spelling(v_self, v_decl, ((size_t)0)));
sl_buf_append(v_dst, SL_BYTES(",\"substitution\":["));
{
size_t v_j = ((size_t)0);
size_t stop = sl_parameter_count(v_self, v_decl);
for (; v_j < stop; ++v_j) {
if (v_j!=((size_t)0)) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
Bytes v_key = sl_type_key(sl_type_argument(v_self, v_d, v_j));
(void)v_key;
sl_buf_append(v_dst, SL_BYTES("["));
sl_json_string(v_dst, (t_152 = (t_149 = sl_child(v_self, v_decl, ((size_t)1)), sl_child(v_self, t_149, v_j)), sl_spelling(v_self, t_152, ((size_t)0))));
sl_buf_append(v_dst, SL_BYTES(","));
sl_json_string(v_dst, v_key);
sl_buf_append(v_dst, SL_BYTES(","));
sl_json_string(v_dst, sl_display_name(v_self, v_key));
sl_buf_append(v_dst, SL_BYTES("]"));
}}
sl_buf_append(v_dst, SL_BYTES("]"));
}
}
sl_buf_append(v_dst, (sl_is_public(v_self, v_d) ? SL_BYTES(",\"public\":true") : SL_BYTES(",\"public\":false")));
sl_buf_append(v_dst, SL_BYTES(",\"effects\":"));
sl_index_effects(v_dst, (sl_static_callback(v_self, v_d) ? sl_bound_effects(v_self, v_d) : sl_number_of(v_self, v_d)));
sl_buf_append(v_dst, SL_BYTES(",\"node\":"));
sl_proof_node(v_self, v_dst, v_d, false);
sl_buf_append(v_dst, SL_BYTES("}"));
}
}
static void sl_proof_definitions(const Compiler * v_self, Buffer v_dst, size_t v_program, size_t v_count) {
(void)v_self;
(void)v_dst;
(void)v_program;
(void)v_count;
{
sl_buf_append(v_dst, SL_BYTES(",\"definitions\":["));
bool v_emitted = false;
(void)v_emitted;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
bool v_supported = (((sl_is_kind(v_self, v_d, sl_KFunction()) || sl_is_kind(v_self, v_d, sl_KRecord())) || sl_static_callback(v_self, v_d)) || (sl_is_kind(v_self, v_d, sl_KTags()) && ((v_i<v_count) || (!sl_proof_option(v_self, sl_template_of(v_self, v_d))))));
(void)v_supported;
if (v_supported) {
{
if (v_emitted) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_proof_definition(v_self, v_dst, v_d);
v_emitted = true;
}
}
}}
sl_buf_append(v_dst, SL_BYTES("]"));
}
}
static void sl_focus_proof(Compiler * v_self, ty_NodeId v_subject, Bytes v_revision, Bytes v_entry) {
(void)v_self;
(void)v_subject;
(void)v_revision;
(void)v_entry;
size_t t_56;
size_t t_90;
size_t t_150;
size_t t_178;
Bytes t_279;
{
{
ty_NodeId value = sl_focus_unit(v_self, sl_FileId(((size_t)0)));
v_self->f_focus_unit_id = value;
}
Buffer v_graph = sl_buffer();
(void)v_graph;
sl_import_graph(v_self, v_graph);
sl_focus_frame(v_graph, ((v_self->f_config).f_query).f_add_import);
size_t v_program = sl_root(v_self);
(void)v_program;
{
SlopVec value = sl_collect_templates(v_self);
slop_vec_drop(&v_self->f_templates);
v_self->f_templates = value;
}
size_t v_count = (t_56 = sl_arity(v_self, v_program), sub(t_56, sl_generic_count(v_self)));
(void)v_count;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
sl_proof_header(v_self, sl_child(v_self, v_program, v_i));
}}
if (v_count==((size_t)0)) {
{
sl_proof_uses(v_self);
}
}
sl_check_unit(v_self);
if (t_90 = sl_generic_count(v_self), (t_90>((size_t)0))) {
{
sl_proof_uses(v_self);
}
}
Buffer v_dst = sl_buffer();
(void)v_dst;
sl_buf_append(v_dst, SL_BYTES("{\"proof_ir\":1"));
sl_json_detail(v_dst, SL_BYTES("revision"), v_revision);
sl_json_detail(v_dst, SL_BYTES("import_graph"), sl_focus_digest(sl_buf_take_bytes(v_graph)));
sl_json_detail(v_dst, SL_BYTES("name"), ((v_self->f_config).f_query).f_name);
sl_json_detail(v_dst, SL_BYTES("target"), (t_150 = v_subject.f_raw, sl_spelling(v_self, t_150, ((size_t)0))));
sl_driver_number(v_dst, SL_BYTES(",\"usize_bits\":"), (sl_small_target(v_self) ? ((size_t)32) : ((size_t)64)));
sl_proof_types(v_self, v_dst, v_program, v_count, false);
if (t_178 = sl_generic_count(v_self), (t_178>((size_t)0))) {
{
sl_proof_types(v_self, v_dst, v_program, v_count, true);
}
}
sl_focus_changes(v_self, v_dst);
sl_write_modules(v_self, v_dst, true);
sl_proof_definitions(v_self, v_dst, v_program, v_count);
ty_Span v_span = sl_focus_body(v_self, v_subject);
(void)v_span;
sl_driver_number(v_dst, SL_BYTES(",\"body\":["), (v_self->f_editing ? ((v_self->f_change).f_start).f_raw : (v_span.f_start).f_raw));
sl_driver_number(v_dst, SL_BYTES(","), (v_self->f_editing ? (v_self->f_replacement_end).f_raw : (v_span.f_end).f_raw));
sl_buf_append(v_dst, SL_BYTES("]"));
if (((v_self->f_config).f_query).f_proof_unit) {
{
sl_emit_translation(v_self, (t_279 = ((v_self->f_config).f_query).f_name, equal(t_279, SL_BYTES("main"))));
if ((v_self->f_config).f_module_map) {
{
sl_write_module_map(v_self, v_dst);
}
}
sl_json_detail(v_dst, SL_BYTES("candidate_c"), sl_buf_bytes(v_self->f_output));
}
}
sl_buf_append(v_dst, SL_BYTES("}\n"));
sl_focus_current(v_self, v_entry);
sl_buf_write(v_dst);
}
}
static void sl_focus_frame(Buffer v_dst, Bytes v_data) {
(void)v_dst;
(void)v_data;
{
sl_buf_append(v_dst, sl_number_text(v_data.len));
sl_buf_append(v_dst, SL_BYTES(":"));
sl_buf_append(v_dst, v_data);
}
}
static Bytes sl_focus_revision(const Compiler * v_self) {
(void)v_self;
size_t t_25;
size_t t_55;
Bytes t_128;
Bytes t_154;
size_t t_183;
Buffer v_dst = sl_buffer();
(void)v_dst;
sl_buf_append(v_dst, SL_BYTES("slop-focus-v1\n"));
FileMapping v_image = sl_try_mapping(SL_BYTES("/proc/self/exe"));
(void)v_image;
if (t_25 = sl_mapping_error(v_image), (t_25==((size_t)0))) {
sl_focus_frame(v_dst, sl_mapping_bytes(v_image));
} else {
{
Bytes v_path = sl_real_path(sl_env_value(SL_BYTES("SLOP_FOCUS_EXE")));
(void)v_path;
ty_SourceRead v_engine = sl_checked_read(v_path, false);
(void)v_engine;
if (t_55 = v_engine.f_fault, (t_55!=((size_t)0))) {
{
sl_focus_error(v_self, SL_BYTES("compiler_identity"), SL_BYTES("cannot read the compiler executable"));
}
}
sl_focus_frame(v_dst, v_engine.f_data);
}
}
sl_focus_frame(v_dst, (sl_compiler_mode(v_self) ? SL_BYTES("compiler") : (sl_core_mode(v_self) ? SL_BYTES("core") : SL_BYTES("program"))));
sl_focus_frame(v_dst, (sl_wasm_mode(v_self) ? SL_BYTES("wasm32-wasi") : SL_BYTES("native")));
sl_focus_frame(v_dst, ((v_self->f_config).f_query).f_name);
sl_focus_frame(v_dst, v_self->f_root_dir);
if ((t_128 = ((v_self->f_config).f_query).f_add_import, !equal(t_128, SL_BYTES("")))) {
{
sl_focus_frame(v_dst, SL_BYTES("import"));
sl_focus_frame(v_dst, ((v_self->f_config).f_query).f_add_import);
}
}
if ((t_154 = v_self->f_std_dir, !equal(t_154, SL_BYTES("")))) {
{
sl_focus_frame(v_dst, SL_BYTES("std"));
sl_focus_frame(v_dst, v_self->f_std_dir);
}
}
sl_focus_frame(v_dst, sl_number_text(sl_module_count(v_self)));
if (t_183 = sl_module_count(v_self), (t_183==((size_t)0))) {
{
sl_focus_frame(v_dst, v_self->f_source);
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_parts).len;
for (; v_i < stop; ++v_i) {
ty_SourcePart v_part = SL_VEC_AT(ty_SourcePart, v_self->f_parts, (v_i));
(void)v_part;
sl_focus_frame(v_dst, v_part.f_path);
sl_focus_frame(v_dst, sl_number_text((v_part.f_end).f_raw));
}}
}
} else {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_module_count(v_self);
for (; v_i < stop; ++v_i) {
ty_SourceFile v_file = SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_i));
(void)v_file;
sl_focus_frame(v_dst, v_file.f_path);
sl_focus_frame(v_dst, v_file.f_source);
size_t v_unit = (v_file.f_root).f_raw;
(void)v_unit;
{
size_t v_j = ((size_t)0);
size_t stop = sl_arity(v_self, v_unit);
for (; v_j < stop; ++v_j) {
size_t v_d = sl_child(v_self, v_unit, v_j);
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KUse())) {
{
sl_focus_frame(v_dst, sl_number_text(sl_use_target(v_self, v_d)));
}
}
}}
sl_focus_frame(v_dst, SL_BYTES(""));
}}
}
}
return sl_focus_digest(sl_buf_take_bytes(v_dst));
}
static void sl_focus_stale(const Compiler * v_self) {
(void)v_self;
sl_focus_error(v_self, SL_BYTES("stale_context"), SL_BYTES("stale context"));
}
static void sl_focus_check_file(const Compiler * v_self, Bytes v_path, Bytes v_before) {
(void)v_self;
(void)v_path;
(void)v_before;
size_t t_19;
Bytes t_26;
{
ty_SourceRead v_current = sl_checked_read(v_path, false);
(void)v_current;
if (((t_19 = v_current.f_fault, (t_19!=((size_t)0))) || (t_26 = v_current.f_data, !equal(t_26, v_before)))) {
{
sl_focus_stale(v_self);
}
}
}
}
static void sl_focus_current(Compiler * v_self, Bytes v_entry) {
(void)v_self;
(void)v_entry;
size_t t_10;
Bytes t_46;
Bytes t_52;
Bytes t_66;
Bytes t_115;
size_t t_138;
Bytes t_160;
size_t t_186;
Bytes t_229;
Bytes t_259;
size_t t_270;
size_t t_282;
Bytes t_312;
Bytes t_328;
size_t t_334;
{
if (t_10 = sl_module_count(v_self), (t_10!=((size_t)0))) {
{
Bytes v_root = ((v_self->f_config).f_has_root ? sl_real_path((v_self->f_config).f_root) : sl_entry_directory((v_self->f_config).f_file));
(void)v_root;
if (((!equal(v_root, v_self->f_root_dir) || ((t_46 = v_self->f_std_dir, !equal(t_46, SL_BYTES(""))) && (t_52 = sl_standard_directory(v_self), !equal(t_52, v_self->f_std_dir)))) || (t_66 = sl_real_path((v_self->f_config).f_file), !equal(t_66, (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (((size_t)0)))).f_path)))) {
{
sl_focus_stale(v_self);
}
}
Buffer v_name = sl_buffer();
(void)v_name;
{
size_t v_i = ((size_t)0);
size_t stop = sl_module_count(v_self);
for (; v_i < stop; ++v_i) {
ty_SourceFile v_file = SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_i));
(void)v_file;
if (((v_i!=((size_t)0)) || (!(v_self->f_config).f_overlay))) {
{
(t_115 = v_file.f_path, sl_focus_check_file(v_self, t_115, v_file.f_disk));
}
}
{
size_t v_j = ((size_t)0);
size_t stop = sl_arity(v_self, (v_file.f_root).f_raw);
for (; v_j < stop; ++v_j) {
size_t v_d = (t_138 = (v_file.f_root).f_raw, sl_child(v_self, t_138, v_j));
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KUse())) {
{
sl_import_path(v_self, v_d, v_name);
if ((t_160 = sl_real_path(sl_buf_bytes(v_name)), !equal(t_160, (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (sl_use_target(v_self, v_d)))).f_path))) {
{
sl_focus_stale(v_self);
}
}
}
}
}}
}}
}
} else {
if (((t_186 = (v_self->f_parts).len, (t_186>((size_t)0))) && sl_core_mode(v_self))) {
{
Bytes v_root = ((v_self->f_config).f_has_root ? sl_real_path((v_self->f_config).f_root) : sl_entry_directory((v_self->f_config).f_file));
(void)v_root;
if ((!equal(v_root, v_self->f_root_dir) || (t_229 = sl_real_path((v_self->f_config).f_file), !equal(t_229, (SL_VEC_AT(ty_SourcePart, v_self->f_parts, (((size_t)0)))).f_path)))) {
{
sl_focus_stale(v_self);
}
}
if ((!(v_self->f_config).f_overlay)) {
{
(t_259 = (SL_VEC_AT(ty_SourcePart, v_self->f_parts, (((size_t)0)))).f_path, sl_focus_check_file(v_self, t_259, v_entry));
}
}
}
} else {
if (t_270 = (v_self->f_parts).len, (t_270>((size_t)0))) {
{
WordMap v_paths = sl_focus_paths(v_self);
(void)v_paths;
if (t_282 = sl_map_len(v_paths), (t_282!=(v_self->f_parts).len)) {
{
sl_focus_stale(v_self);
}
}
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_parts).len;
for (; v_i < stop; ++v_i) {
ty_SourcePart v_part = SL_VEC_AT(ty_SourcePart, v_self->f_parts, (v_i));
(void)v_part;
if ((t_312 = v_part.f_path, !equal(t_312, sl_map_key(v_paths, v_i)))) {
{
sl_focus_stale(v_self);
}
}
(t_328 = v_part.f_path, sl_focus_check_file(v_self, t_328, (t_334 = (v_part.f_start).f_raw, slice(v_entry, t_334, (v_part.f_end).f_raw))));
}}
}
}
}
}
}
}
static ty_SymbolCalls sl_symbol_calls(const Compiler * v_self, ty_NodeId v_unit, ty_FocusIndex v_index) {
(void)v_self;
(void)v_unit;
(void)v_index;
size_t t_43;
size_t t_53;
WordMap t_85;
WordMap t_94;
size_t t_125;
WordMap v_heads = sl_word_map();
(void)v_heads;
Words v_links = sl_words(((size_t)1));
(void)v_links;
size_t v_count = sl_arity(v_self, v_unit.f_raw);
(void)v_count;
{
size_t v_i = ((size_t)0);
size_t stop = v_count;
for (; v_i < stop; ++v_i) {
ty_NodeId v_d = sl_child_at(v_self, v_unit, sl_ChildIndex((t_43 = sub(v_count, ((size_t)1)), sub(t_43, v_i))));
(void)v_d;
if ((t_53 = v_d.f_raw, sl_is_kind(v_self, t_53, sl_KFunction()))) {
{
ty_FocusUses v_uses = sl_focus_uses();
(void)v_uses;
sl_focus_references(v_self, v_index, v_uses, v_d);
WordMap v_linked = sl_word_map();
(void)v_linked;
{
size_t v_j = ((size_t)0);
size_t stop = sl_map_len(v_uses.f_calls);
for (; v_j < stop; ++v_j) {
Bytes v_target = (t_85 = v_uses.f_calls, sl_map_key(t_85, v_j));
(void)v_target;
size_t v_variant = (t_94 = v_index.f_cases, sl_map_get(t_94, v_target));
(void)v_variant;
Bytes v_name = ((v_variant==((size_t)0)) ? v_target : sl_focus_name(v_self, sl_NodeId(v_variant)));
(void)v_name;
if ((((v_variant==((size_t)0)) || (t_125 = sl_module_of(v_self, v_variant), (t_125==((size_t)0)))) && (!sl_map_has(v_linked, v_name)))) {
{
sl_map_put(v_linked, v_name, ((size_t)1));
size_t v_slot = sl_word_len(v_links);
(void)v_slot;
sl_word_push(v_links, sl_map_get(v_heads, v_name));
sl_word_push(v_links, v_d.f_raw);
sl_map_put(v_heads, v_name, v_slot);
}
}
}}
}
}
}}
return sl_SymbolCalls(v_heads, v_links);
}
static void sl_symbol_row(const Compiler * v_self, Buffer v_dst, ty_NodeId v_d, ty_SymbolCalls v_calls) {
(void)v_self;
(void)v_dst;
(void)v_d;
(void)v_calls;
size_t t_39;
WordMap t_153;
Words t_192;
Words t_206;
{
Bytes v_name = sl_focus_name(v_self, v_d);
(void)v_name;
size_t v_start = sl_outer_start(v_self, v_d.f_raw);
(void)v_start;
size_t v_end = sl_source_end(v_self, v_d.f_raw);
(void)v_end;
size_t v_header = ((t_39 = v_d.f_raw, sl_is_kind(v_self, t_39, sl_KFunction())) ? add(v_start, (sl_focus_signature(v_self, v_d)).len) : v_end);
(void)v_header;
sl_buf_append(v_dst, SL_BYTES("{\"name\":"));
sl_json_string(v_dst, v_name);
sl_json_detail(v_dst, SL_BYTES("kind"), sl_tag(v_self, v_d.f_raw));
if (sl_private_constructor(v_self, v_d.f_raw)) {
{
sl_buf_append(v_dst, SL_BYTES(",\"private_constructor\":true"));
}
}
if (sl_hidden_fields(v_self, v_d.f_raw)) {
{
sl_buf_append(v_dst, SL_BYTES(",\"opaque\":true"));
}
}
sl_buf_append(v_dst, (sl_is_public(v_self, v_d.f_raw) ? SL_BYTES(",\"public\":true") : SL_BYTES(",\"public\":false")));
sl_driver_number(v_dst, SL_BYTES(",\"start\":"), v_start);
sl_driver_number(v_dst, SL_BYTES(",\"header_end\":"), v_header);
sl_driver_number(v_dst, SL_BYTES(",\"end\":"), v_end);
sl_buf_append(v_dst, SL_BYTES(",\"callers\":["));
size_t v_first = (t_153 = v_calls.f_heads, sl_map_get(t_153, v_name));
(void)v_first;
size_t v_slot = v_first;
(void)v_slot;
while (v_slot!=((size_t)0)) {
size_t before = v_slot;
if (v_slot!=v_first) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_json_string(v_dst, sl_focus_name(v_self, sl_NodeId((t_192 = v_calls.f_links, sl_word_get(t_192, add(v_slot, ((size_t)1)))))));
v_slot = (t_206 = v_calls.f_links, sl_word_get(t_206, v_slot));
require(v_slot < before, "loop measure did not decrease");
}
sl_buf_append(v_dst, SL_BYTES("]}"));
}
}
static void sl_symbol_effects(const Compiler * v_self, Buffer v_dst) {
(void)v_self;
(void)v_dst;
size_t t_35;
size_t t_64;
{
WordMap v_masks = sl_word_map();
(void)v_masks;
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_definitions).len;
for (; v_i < stop; ++v_i) {
ty_NodeId v_d = (SL_VEC_AT(ty_Definition, v_self->f_definitions, (v_i))).f_node;
(void)v_d;
if (((t_35 = sl_module_of(v_self, v_d.f_raw), (t_35==((size_t)0))) && (!sl_lambda_function(v_self, v_d.f_raw)))) {
{
Bytes v_name = sl_focus_name(v_self, v_d);
(void)v_name;
sl_map_put(v_masks, v_name, (t_64 = sl_map_get(v_masks, v_name), sl_merge_effects(t_64, sl_number_of(v_self, v_d.f_raw))));
}
}
}}
sl_buf_append(v_dst, SL_BYTES("{"));
{
size_t v_i = ((size_t)0);
size_t stop = sl_map_len(v_masks);
for (; v_i < stop; ++v_i) {
if (v_i>((size_t)0)) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
Bytes v_name = sl_map_key(v_masks, v_i);
(void)v_name;
sl_json_string(v_dst, v_name);
sl_buf_append(v_dst, SL_BYTES(":"));
sl_index_effects(v_dst, sl_map_get(v_masks, v_name));
}}
sl_buf_append(v_dst, SL_BYTES("}"));
}
}
static void sl_focus_symbols(Compiler * v_self) {
(void)v_self;
size_t t_82;
size_t t_114;
{
ty_NodeId v_unit = sl_focus_unit(v_self, sl_FileId(((size_t)0)));
(void)v_unit;
Bytes v_entry = sl_node_source(v_self, ((size_t)0));
(void)v_entry;
ty_FocusIndex v_index = sl_focus_index(v_self);
(void)v_index;
ty_SymbolCalls v_calls = sl_symbol_calls(v_self, v_unit, v_index);
(void)v_calls;
WordMap v_names = sl_word_map();
(void)v_names;
Buffer v_dst = sl_buffer();
(void)v_dst;
sl_buf_append(v_dst, SL_BYTES("{\"version\":1"));
sl_driver_number(v_dst, SL_BYTES(",\"bytes\":"), v_entry.len);
sl_buf_append(v_dst, SL_BYTES(",\"symbols\":["));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_unit.f_raw);
for (; v_i < stop; ++v_i) {
ty_NodeId v_d = sl_child_at(v_self, v_unit, sl_ChildIndex(v_i));
(void)v_d;
if ((!(t_82 = v_d.f_raw, sl_is_kind(v_self, t_82, sl_KUse())))) {
{
Bytes v_name = sl_focus_name(v_self, v_d);
(void)v_name;
if (sl_map_has(v_names, v_name)) {
{
sl_focus_error(v_self, SL_BYTES("duplicate_symbol"), sl_join_bytes(SL_BYTES("duplicate symbol "), v_name));
}
}
if (t_114 = sl_map_len(v_names), (t_114!=((size_t)0))) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_map_put(v_names, v_name, ((size_t)1));
sl_symbol_row(v_self, v_dst, v_d, v_calls);
}
}
}}
sl_buf_append(v_dst, SL_BYTES("],\"effects\":"));
if (((v_self->f_config).f_query).f_checked) {
{
{
ty_NodeId value = v_unit;
v_self->f_focus_unit_id = value;
}
sl_focus_validate(v_self);
sl_symbol_effects(v_self, v_dst);
}
} else {
sl_buf_append(v_dst, SL_BYTES("null"));
}
sl_focus_current(v_self, v_entry);
sl_buf_append(v_dst, SL_BYTES("}\n"));
sl_buf_write(v_dst);
}
}
static Words sl_focus_order(WordMap v_names) {
(void)v_names;
size_t t_153;
Bytes t_142;
size_t v_count = sl_map_len(v_names);
(void)v_count;
Words v_from = sl_words(v_count);
(void)v_from;
Words v_into = sl_words(v_count);
(void)v_into;
{
size_t v_i = ((size_t)0);
size_t stop = v_count;
for (; v_i < stop; ++v_i) {
sl_word_set(v_from, v_i, v_i);
}}
size_t v_width = ((size_t)1);
(void)v_width;
while (v_width<v_count) {
size_t before = sub(v_count, v_width);
size_t v_lo = ((size_t)0);
(void)v_lo;
while (v_lo<v_count) {
size_t before = sub(v_count, v_lo);
size_t v_mid = ((v_width<sub(v_count, v_lo)) ? add(v_lo, v_width) : v_count);
(void)v_mid;
size_t v_hi = ((v_width<sub(v_count, v_mid)) ? add(v_mid, v_width) : v_count);
(void)v_hi;
size_t v_a = v_lo;
(void)v_a;
size_t v_b = v_mid;
(void)v_b;
{
size_t v_j = v_lo;
size_t stop = v_hi;
for (; v_j < stop; ++v_j) {
bool v_left = ((v_b==v_hi) || ((v_a<v_mid) && (t_153 = (t_142 = sl_map_key(v_names, sl_word_get(v_from, v_a)), sl_compare_bytes(t_142, sl_map_key(v_names, sl_word_get(v_from, v_b)))), (t_153!=((size_t)2)))));
(void)v_left;
sl_word_set(v_into, v_j, sl_word_get(v_from, (v_left ? v_a : v_b)));
if (v_left) {
{
v_a = add(v_a, ((size_t)1));
}
} else {
{
v_b = add(v_b, ((size_t)1));
}
}
}}
v_lo = v_hi;
progress(v_count, before, v_lo);
}
Words v_tmp = v_from;
(void)v_tmp;
v_from = v_into;
v_into = v_tmp;
v_width = ((v_width<sub(v_count, v_width)) ? sl_mul(v_width, ((size_t)2)) : v_count);
progress(v_count, before, v_width);
}
return v_from;
}
static Bytes sl_focus_definition(const Compiler * v_self, ty_NodeId v_id) {
(void)v_self;
(void)v_id;
size_t t_29;
ty_Span v_span = sl_source_span(v_self, v_id);
(void)v_span;
Bytes v_src = sl_node_source(v_self, (v_span.f_file).f_raw);
(void)v_src;
return (t_29 = sl_outer_start(v_self, v_id.f_raw), slice(v_src, t_29, (v_span.f_end).f_raw));
}
static ty_ByteOffset sl_focus_separator(const Compiler * v_self, ty_NodeId v_id) {
(void)v_self;
(void)v_id;
bool t_49;
size_t t_34;
uint8_t t_44;
Bytes v_src = sl_node_source(v_self, sl_module_of(v_self, v_id.f_raw));
(void)v_src;
ty_Lookahead v_sep = sl_look(v_src, sl_source_end(v_self, sl_signature_end(v_self, v_id.f_raw)));
(void)v_sep;
(t_49 = ((t_34 = v_sep.f_start, (t_34<v_src.len)) && (t_44 = at(v_src, v_sep.f_start), (t_44==((size_t)61)))), sl_ensure(t_49, SL_BYTES("missing body delimiter")));
return sl_ByteOffset(v_sep.f_start);
}
static Bytes sl_focus_signature(const Compiler * v_self, ty_NodeId v_id) {
(void)v_self;
(void)v_id;
size_t t_59;
Bytes v_src = sl_node_source(v_self, sl_module_of(v_self, v_id.f_raw));
(void)v_src;
size_t v_end = (sl_focus_separator(v_self, v_id)).f_raw;
(void)v_end;
while (((v_end>((size_t)0)) && sl_contains(SL_BYTES(" \r\n\t"), at(v_src, sub(v_end, ((size_t)1)))))) {
size_t before = v_end;
v_end = sub(v_end, ((size_t)1));
require(v_end < before, "loop measure did not decrease");
}
return (t_59 = sl_outer_start(v_self, v_id.f_raw), slice(v_src, t_59, v_end));
}
static void sl_focus_line(Buffer v_dst, Bytes v_s) {
(void)v_dst;
(void)v_s;
{
sl_buf_append(v_dst, v_s);
sl_buf_append(v_dst, SL_BYTES("\n"));
}
}
static void sl_focus_worker_signature(Buffer v_dst, Bytes v_name) {
(void)v_dst;
(void)v_name;
{
bool v_walk = equal(v_name, SL_BYTES("walk_files"));
(void)v_walk;
bool v_probe = equal(v_name, SL_BYTES("probe_files"));
(void)v_probe;
bool v_filter = equal(v_name, SL_BYTES("scan_tree_if"));
(void)v_filter;
sl_buf_append(v_dst, (equal(v_name, SL_BYTES("run_copies")) ? SL_BYTES("usize,Buffer,Words,") : (sl_chunk_fold(v_name) ? SL_BYTES("Bytes,u8,usize,") : SL_BYTES("Bytes,usize,usize,"))));
if ((equal(v_name, SL_BYTES("sum_files_limited")) || v_walk)) {
{
sl_buf_append(v_dst, SL_BYTES("usize,"));
}
}
if ((equal(v_name, SL_BYTES("sum_files_joined")) || v_walk)) {
{
sl_buf_append(v_dst, SL_BYTES("Bytes,"));
}
}
sl_buf_append(v_dst, SL_BYTES("T,"));
if (((v_walk || v_probe) || v_filter)) {
{
sl_buf_append(v_dst, SL_BYTES("fn(T,Bytes,usize)->Bool"));
if ((!v_filter)) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
}
}
if (v_filter) {
sl_buf_append(v_dst, SL_BYTES(")->PathTree"));
} else {
if (equal(v_name, SL_BYTES("run_copies"))) {
sl_buf_append(v_dst, SL_BYTES("fn(T,usize)->Bytes)->Bool"));
} else {
if (equal(v_name, SL_BYTES("sum_chunks"))) {
sl_buf_append(v_dst, SL_BYTES("fn(T,Bytes,usize)->usize)->usize"));
} else {
if (equal(v_name, SL_BYTES("try_sum_chunks"))) {
sl_buf_append(v_dst, SL_BYTES("fn(T,Bytes,usize)->usize !{})->Result[usize,usize]"));
} else {
sl_buf_append(v_dst, SL_BYTES("fn(T,Bytes,Bytes)->usize)->usize"));
}
}
}
}
}
}
static bool sl_focus_builtin(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
ty_Type t_25;
return (((equal(v_name, SL_BYTES("Vec")) || equal(v_name, SL_BYTES("move"))) || ((t_25 = sl_return_type(v_self, v_name), (!eq_Type(t_25, sl_TUnknown()))) && (!sl_starts_with(v_name, ((size_t)0), SL_BYTES("0N_"))))) || ((!sl_compiler_mode(v_self)) && (sl_integer_type(sl_parse_type(v_name)) || ((!sl_core_mode(v_self)) && sl_parallel_fold(v_name)))));
}
static void sl_focus_external(const Compiler * v_self, ty_FocusIndex v_index, Buffer v_dst, Bytes v_name) {
(void)v_self;
(void)v_index;
(void)v_dst;
(void)v_name;
WordMap t_19;
{
size_t v_token = (t_19 = v_index.f_tokens, sl_map_get(t_19, v_name));
(void)v_token;
if (v_token!=((size_t)0)) {
{
sl_buf_append(v_dst, sl_original(v_self, v_token));
sl_focus_line(v_dst, SL_BYTES("->Token"));
}
} else {
if (equal(v_name, SL_BYTES("Vec"))) {
sl_focus_line(v_dst, SL_BYTES("Vec[T]()->Vec[T] // owned, initially empty"));
} else {
if (equal(v_name, SL_BYTES("move"))) {
{
sl_focus_line(v_dst, SL_BYTES("move(Vec[T])->Vec[T] // transfers ownership"));
if (((!sl_compiler_mode(v_self)) && (!sl_core_mode(v_self)))) {
{
sl_focus_line(v_dst, SL_BYTES("move(ByteVec)->ByteVec // also accepts an owning record"));
}
}
}
} else {
if ((!sl_focus_builtin(v_self, v_name))) {
{
sl_buf_append(v_dst, SL_BYTES("\077 "));
sl_focus_line(v_dst, v_name);
}
} else {
{
sl_buf_append(v_dst, v_name);
sl_buf_append(v_dst, SL_BYTES("("));
if (((!sl_compiler_mode(v_self)) && sl_integer_type(sl_parse_type(v_name)))) {
{
sl_buf_append(v_dst, SL_BYTES("integer)->"));
sl_buf_append(v_dst, v_name);
sl_buf_append(v_dst, SL_BYTES(" // checked conversion"));
}
} else {
if (((!sl_compiler_mode(v_self)) && sl_integer_output(v_name))) {
sl_buf_append(v_dst, SL_BYTES("integer)->Unit"));
} else {
if (sl_parallel_fold(v_name)) {
sl_focus_worker_signature(v_dst, v_name);
} else {
{
if (sl_has_self(v_self, v_name)) {
{
sl_buf_append(v_dst, SL_BYTES("self:"));
}
}
{
size_t v_j = ((size_t)0);
size_t stop = sl_arg_count(v_self, v_name);
for (; v_j < stop; ++v_j) {
if (v_j!=((size_t)0)) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_buf_append(v_dst, sl_type_key(sl_argument_type(v_self, v_name, v_j)));
}}
sl_buf_append(v_dst, SL_BYTES(")->"));
sl_buf_append(v_dst, sl_type_key(sl_return_type(v_self, v_name)));
}
}
}
}
sl_buf_append(v_dst, SL_BYTES("\n"));
}
}
}
}
}
}
}
static size_t sl_focus_characters(Bytes v_s) {
(void)v_s;
uint8_t t_19;
uint8_t t_27;
size_t v_n = ((size_t)0);
(void)v_n;
{
size_t v_i = ((size_t)0);
size_t stop = v_s.len;
for (; v_i < stop; ++v_i) {
if (((t_19 = SL_AT_PROVEN(v_s, v_i), (t_19<((size_t)128))) || (t_27 = SL_AT_PROVEN(v_s, v_i), (t_27>=((size_t)192))))) {
{
v_n = SL_NEXT_PROVEN(v_n, ((size_t)1));
}
}
}}
return v_n;
}
static bool sl_focus_plain_fields(const Compiler * v_self, ty_FocusIndex v_index, size_t v_d, Words v_pending) {
(void)v_self;
(void)v_index;
(void)v_d;
(void)v_pending;
size_t t_59;
ty_FileId t_96;
size_t t_121;
size_t t_163;
WordMap t_172;
ty_FileId t_179;
size_t t_193;
bool v_plain = ((sl_is_kind(v_self, v_d, sl_KRecord()) && (!sl_generic(v_self, v_d))) && (!sl_focus_has_contract(v_self, sl_NodeId(v_d))));
(void)v_plain;
WordMap v_fields = sl_word_map();
(void)v_fields;
size_t v_j = ((size_t)1);
(void)v_j;
while ((v_plain && (v_j<sl_arity(v_self, v_d)))) {
size_t before = (t_59 = sl_arity(v_self, v_d), sub(t_59, v_j));
size_t v_field = sl_child(v_self, v_d, v_j);
(void)v_field;
Bytes v_field_name = sl_spelling(v_self, v_field, ((size_t)0));
(void)v_field_name;
Bytes v_ty = sl_spelling(v_self, v_field, ((size_t)1));
(void)v_ty;
ty_NodeId v_ref = (t_96 = sl_FileId(sl_module_of(v_self, v_d)), sl_focus_type(v_index, t_96, v_ty));
(void)v_ref;
ty_Type v_t = sl_parse_type(v_ty);
(void)v_t;
v_plain = ((!sl_map_has(v_fields, v_field_name)) && (t_121 = sl_child(v_self, v_field, ((size_t)1)), sl_is_kind(v_self, t_121, sl_KName())));
sl_map_put(v_fields, v_field_name, ((size_t)1));
if ((((sl_scalar(v_self, v_t) || (eq_Type(v_t, sl_TF64()))) || sl_integer_type(v_t)) || (eq_Type(v_t, sl_TPattern())))) {
{
v_plain = ((v_plain && (t_163 = v_ref.f_raw, (t_163==((size_t)0)))) && (!(t_172 = v_index.f_imports, sl_map_has(t_172, (t_179 = sl_FileId(sl_module_of(v_self, v_d)), sl_focus_key(t_179, v_ty))))));
}
} else {
{
v_plain = (v_plain && (t_193 = v_ref.f_raw, (t_193!=((size_t)0))));
if (v_plain) {
{
sl_word_push(v_pending, v_ref.f_raw);
}
}
}
}
v_j = add(v_j, ((size_t)1));
require((t_59 = sl_arity(v_self, v_d), sub(t_59, v_j)) < before, "loop measure did not decrease");
}
return v_plain;
}
static bool sl_focus_plain(const Compiler * v_self, ty_FocusIndex v_index, ty_NodeId v_id) {
(void)v_self;
(void)v_index;
(void)v_id;
size_t t_44;
Bytes t_79;
Words v_pending = sl_words(((size_t)0));
(void)v_pending;
WordMap v_state = sl_word_map();
(void)v_state;
sl_word_push(v_pending, v_id.f_raw);
size_t v_left = (v_self->f_nodes).len;
(void)v_left;
bool v_plain = true;
(void)v_plain;
while ((v_plain && (t_44 = sl_word_len(v_pending), (t_44>((size_t)0))))) {
size_t before = v_left;
v_left = sub(v_left, ((size_t)1));
size_t v_d = sl_word_pop(v_pending);
(void)v_d;
if (v_d==((size_t)0)) {
(t_79 = sl_number_text(sl_word_pop(v_pending)), sl_map_put(v_state, t_79, ((size_t)2)));
} else {
{
Bytes v_key = sl_number_text(v_d);
(void)v_key;
size_t v_seen = sl_map_get(v_state, v_key);
(void)v_seen;
if (v_seen==((size_t)1)) {
{
v_plain = false;
}
} else {
if (v_seen==((size_t)0)) {
{
sl_map_put(v_state, v_key, ((size_t)1));
sl_word_push(v_pending, v_d);
sl_word_push(v_pending, ((size_t)0));
v_plain = sl_focus_plain_fields(v_self, v_index, v_d, v_pending);
}
}
}
}
}
require(v_left < before, "loop measure did not decrease");
}
return v_plain;
}
static Bytes sl_focus_short_type(const Compiler * v_self, ty_FocusUses v_uses, ty_NodeId v_d, bool v_record) {
(void)v_self;
(void)v_uses;
(void)v_d;
(void)v_record;
size_t t_55;
size_t t_60;
size_t t_80;
WordMap t_97;
WordMap t_118;
Bytes t_190;
size_t t_220;
size_t t_225;
Buffer v_dst = sl_buffer();
(void)v_dst;
size_t v_count = sl_arity(v_self, v_d.f_raw);
(void)v_count;
size_t v_first = (sl_generic(v_self, v_d.f_raw) ? ((size_t)2) : ((size_t)1));
(void)v_first;
Bytes v_src = sl_node_source(v_self, sl_module_of(v_self, v_d.f_raw));
(void)v_src;
sl_buf_append(v_dst, (t_55 = sl_outer_start(v_self, v_d.f_raw), slice(v_src, t_55, sl_source_start(v_self, (t_60 = v_d.f_raw, sl_child(v_self, t_60, v_first))))));
size_t v_omitted = ((size_t)0);
(void)v_omitted;
{
size_t v_i = v_first;
size_t stop = v_count;
for (; v_i < stop; ++v_i) {
size_t v_item = (t_80 = v_d.f_raw, sl_child(v_self, t_80, v_i));
(void)v_item;
Bytes v_name = sl_spelling(v_self, v_item, ((size_t)0));
(void)v_name;
bool v_keep = (t_97 = v_uses.f_calls, sl_map_has(t_97, v_name));
(void)v_keep;
if (v_record) {
{
ty_Type v_ty = sl_parse_type(sl_spelling(v_self, v_item, ((size_t)1)));
(void)v_ty;
v_keep = ((t_118 = v_uses.f_members, sl_map_has(t_118, v_name)) || (!((sl_scalar(v_self, v_ty) || sl_integer_type(v_ty)) || (eq_Type(v_ty, sl_TF64())))));
}
}
if (v_keep) {
{
sl_buf_append(v_dst, sl_original(v_self, v_item));
sl_buf_append(v_dst, (v_record ? SL_BYTES(",") : SL_BYTES(" | ")));
}
} else {
{
v_omitted = SL_NEXT_PROVEN(v_omitted, ((size_t)1));
}
}
}}
Bytes v_full = sl_focus_definition(v_self, v_d);
(void)v_full;
(t_190 = (v_record ? SL_BYTES("...} // ") : SL_BYTES("... // ")), sl_driver_number(v_dst, t_190, v_omitted));
sl_buf_append(v_dst, (v_record ? SL_BYTES(" fields omitted") : SL_BYTES(" cases omitted")));
Bytes v_short = sl_buf_take_bytes(v_dst);
(void)v_short;
return (((v_omitted>=((size_t)2)) && (t_220 = sl_focus_characters(v_short), (t_220<=(t_225 = sl_focus_characters(v_full), sl_div(t_225, ((size_t)2)))))) ? v_short : v_full);
}
static Bytes sl_opaque_header(const Compiler * v_self, ty_NodeId v_d) {
(void)v_self;
(void)v_d;
Bytes t_46;
size_t t_36;
size_t t_41;
size_t v_last = (sl_generic(v_self, v_d.f_raw) ? ((size_t)1) : ((size_t)0));
(void)v_last;
Bytes v_src = sl_node_source(v_self, sl_module_of(v_self, v_d.f_raw));
(void)v_src;
return (t_46 = (t_36 = sl_outer_start(v_self, v_d.f_raw), slice(v_src, t_36, sl_source_end(v_self, (t_41 = v_d.f_raw, sl_child(v_self, t_41, v_last))))), sl_join_bytes(t_46, SL_BYTES(" = opaque {...}")));
}
static Bytes sl_focus_decl(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusUses v_uses, ty_NodeId v_d) {
(void)v_self;
(void)v_index;
(void)v_uses;
(void)v_d;
WordMap t_26;
size_t t_59;
size_t t_98;
WordMap t_112;
bool v_compact = (((v_self->f_config).f_query).f_compact && (!(t_26 = v_uses.f_flags, sl_map_has(t_26, SL_BYTES("complete")))));
(void)v_compact;
ty_NodeKind v_kind = sl_node_kind(v_self, v_d.f_raw);
(void)v_kind;
return ((eq_NodeKind(v_kind, sl_KFunction())) ? sl_focus_signature(v_self, v_d) : ((sl_hidden_fields(v_self, v_d.f_raw) && (t_59 = sl_module_of(v_self, v_d.f_raw), (t_59!=((size_t)0)))) ? sl_opaque_header(v_self, v_d) : ((v_compact && (eq_NodeKind(v_kind, sl_KTags()))) ? sl_focus_short_type(v_self, v_uses, v_d, false) : ((((((v_compact && (eq_NodeKind(v_kind, sl_KRecord()))) && (t_98 = sl_arity(v_self, v_d.f_raw), (t_98>=((size_t)7)))) && (!v_index.f_ambiguous)) && (!(t_112 = v_uses.f_calls, sl_map_has(t_112, sl_focus_name(v_self, v_d))))) && sl_focus_plain(v_self, v_index, v_d)) ? sl_focus_short_type(v_self, v_uses, v_d, true) : sl_focus_definition(v_self, v_d)))));
}
static void sl_focus_select(const Compiler * v_self, ty_FocusView v_view, ty_NodeId v_d) {
(void)v_self;
(void)v_view;
(void)v_d;
uint8_t t_49;
WordMap t_66;
Bytes t_70;
WordMap t_77;
Bytes t_82;
{
size_t v_file = sl_module_of(v_self, v_d.f_raw);
(void)v_file;
if (v_file!=((size_t)0)) {
{
Bytes v_path = sl_module_label(v_self, sl_FileId(v_file));
(void)v_path;
Buffer v_key = sl_buffer();
(void)v_key;
{
size_t v_i = ((size_t)0);
size_t stop = v_path.len;
for (; v_i < stop; ++v_i) {
sl_buf_push(v_key, ((t_49 = SL_AT_PROVEN(v_path, v_i), (t_49==((size_t)47))) ? ((size_t)0) : SL_AT_PROVEN(v_path, v_i)));
}}
(t_66 = v_view.f_remote, t_70 = sl_buf_take_bytes(v_key), sl_map_put(t_66, t_70, v_file));
(t_77 = v_view.f_selected, t_82 = sl_number_text(v_d.f_raw), sl_map_put(t_77, t_82, ((size_t)1)));
}
}
}
}
static void sl_focus_expand(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusView v_view) {
(void)v_self;
(void)v_index;
(void)v_view;
WordMap t_29;
WordMap t_33;
ty_NodeId t_47;
size_t t_63;
WordMap t_93;
WordMap t_117;
WordMap t_131;
Bytes t_137;
size_t t_143;
WordMap t_166;
WordMap t_173;
WordMap t_179;
size_t t_206;
WordMap t_215;
WordMap t_219;
size_t t_242;
{
ty_FocusUses v_uses = v_view.f_uses;
(void)v_uses;
{
size_t v_i = ((size_t)0);
size_t stop = sl_map_len(v_uses.f_fields);
for (; v_i < stop; ++v_i) {
size_t v_field = (t_29 = v_uses.f_fields, sl_map_get(t_29, (t_33 = v_uses.f_fields, sl_map_key(t_33, v_i))));
(void)v_field;
(t_47 = sl_NodeId(v_field), sl_focus_type_ref(v_self, v_index, v_uses, t_47, sl_NodeId(sl_child(v_self, v_field, ((size_t)1)))));
}}
size_t v_limit = (t_63 = sl_map_len(v_uses.f_calls), add(t_63, sl_map_len(v_index.f_functions)));
(void)v_limit;
size_t v_i = ((size_t)0);
(void)v_i;
while (v_i<sl_map_len(v_uses.f_calls)) {
size_t before = sub(v_limit, v_i);
Bytes v_name = (t_93 = v_uses.f_calls, sl_map_key(t_93, v_i));
(void)v_name;
v_i = add(v_i, ((size_t)1));
ty_NodeId v_d = sl_focus_function(v_index, v_name);
(void)v_d;
size_t v_sum = (t_117 = v_index.f_cases, sl_map_get(t_117, v_name));
(void)v_sum;
if (v_sum!=((size_t)0)) {
(t_131 = v_uses.f_types, t_137 = sl_spelling(v_self, v_sum, ((size_t)0)), sl_map_put(t_131, t_137, v_sum));
} else {
if (t_143 = v_d.f_raw, (t_143!=((size_t)0))) {
{
sl_focus_select(v_self, v_view, v_d);
sl_focus_interface(v_self, v_index, v_uses, v_d);
}
} else {
if ((t_166 = v_index.f_types, sl_map_has(t_166, v_name))) {
{
(t_173 = v_uses.f_types, sl_map_put(t_173, v_name, (t_179 = v_index.f_types, sl_map_get(t_179, v_name))));
}
}
}
}
progress(v_limit, before, v_i);
}
size_t v_pos = ((size_t)0);
(void)v_pos;
while (v_pos<sl_map_len(v_uses.f_types)) {
size_t before = (t_206 = sl_map_len(v_index.f_types), sub(t_206, v_pos));
ty_NodeId v_d = sl_NodeId((t_215 = v_uses.f_types, sl_map_get(t_215, (t_219 = v_uses.f_types, sl_map_key(t_219, v_pos)))));
(void)v_d;
sl_focus_select(v_self, v_view, v_d);
if (((!sl_hidden_fields(v_self, v_d.f_raw)) || (t_242 = sl_module_of(v_self, v_d.f_raw), (t_242==((size_t)0))))) {
{
sl_focus_interface(v_self, v_index, v_uses, v_d);
}
}
v_pos = add(v_pos, ((size_t)1));
require((t_206 = sl_map_len(v_index.f_types), sub(t_206, v_pos)) < before, "loop measure did not decrease");
}
}
}
static void sl_focus_import(const Compiler * v_self, ty_FocusView v_view, Buffer v_dst, ty_NodeId v_site) {
(void)v_self;
(void)v_view;
(void)v_dst;
(void)v_site;
size_t t_44;
WordMap t_62;
WordMap t_71;
size_t t_110;
size_t t_146;
{
ty_FileId v_file = sl_FileId(sl_module_of(v_self, v_site.f_raw));
(void)v_file;
Buffer v_selected = sl_buffer();
(void)v_selected;
size_t v_count = ((size_t)0);
(void)v_count;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_site.f_raw);
for (; v_i < stop; ++v_i) {
Bytes v_name = (t_44 = v_site.f_raw, sl_spelling(v_self, t_44, v_i));
(void)v_name;
Bytes v_key = sl_focus_key(v_file, v_name);
(void)v_key;
if (((t_62 = (v_view.f_uses).f_types, sl_map_has(t_62, v_key)) || (t_71 = (v_view.f_uses).f_calls, sl_map_has(t_71, v_key)))) {
{
if (v_count!=((size_t)0)) {
{
sl_buf_append(v_selected, SL_BYTES(","));
}
}
sl_buf_append(v_selected, v_name);
v_count = SL_NEXT_PROVEN(v_count, ((size_t)1));
}
}
}}
if (t_110 = add(v_count, ((size_t)1)), (t_110==sl_arity(v_self, v_site.f_raw))) {
sl_focus_line(v_dst, sl_original(v_self, v_site.f_raw));
} else {
if (v_count!=((size_t)0)) {
{
sl_buf_append(v_dst, SL_BYTES("use "));
sl_buf_append(v_dst, sl_original(v_self, (t_146 = v_site.f_raw, sl_child(v_self, t_146, ((size_t)0)))));
sl_buf_append(v_dst, SL_BYTES(".{"));
sl_buf_append(v_dst, sl_buf_take_bytes(v_selected));
sl_focus_line(v_dst, SL_BYTES("}"));
}
}
}
}
}
static void sl_focus_modules(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusView v_view, Buffer v_dst) {
(void)v_self;
(void)v_index;
(void)v_view;
(void)v_dst;
WordMap t_55;
WordMap t_59;
WordMap t_132;
ty_FocusUses t_147;
{
size_t v_count = sl_map_len(v_view.f_remote);
(void)v_count;
if (v_count>((size_t)0)) {
{
Words v_order = sl_focus_order(v_view.f_remote);
(void)v_order;
{
size_t v_i = ((size_t)0);
size_t stop = add(v_count, ((size_t)1));
for (; v_i < stop; ++v_i) {
size_t v_file = ((v_i==v_count) ? ((size_t)0) : (t_55 = v_view.f_remote, sl_map_get(t_55, (t_59 = v_view.f_remote, sl_map_key(t_59, sl_word_get(v_order, v_i))))));
(void)v_file;
sl_buf_append(v_dst, SL_BYTES("// "));
sl_focus_line(v_dst, sl_module_label(v_self, sl_FileId(v_file)));
size_t v_unit = sl_module_root(v_self, v_file);
(void)v_unit;
{
size_t v_j = ((size_t)0);
size_t stop = sl_arity(v_self, v_unit);
for (; v_j < stop; ++v_j) {
size_t v_item = sl_child(v_self, v_unit, v_j);
(void)v_item;
if (sl_is_kind(v_self, v_item, sl_KUse())) {
sl_focus_import(v_self, v_view, v_dst, sl_NodeId(v_item));
} else {
if (((v_file!=((size_t)0)) && (t_132 = v_view.f_selected, sl_map_has(t_132, sl_number_text(v_item))))) {
{
sl_focus_line(v_dst, (t_147 = v_view.f_uses, sl_focus_decl(v_self, v_index, t_147, sl_NodeId(v_item))));
}
}
}
}}
}}
}
}
}
}
static Bytes sl_focus_render(const Compiler * v_self, ty_FocusIndex v_index, ty_FocusView v_view) {
(void)v_self;
(void)v_index;
(void)v_view;
WordMap t_47;
WordMap t_61;
size_t t_71;
size_t t_95;
WordMap t_103;
WordMap t_150;
WordMap t_154;
WordMap t_192;
WordMap t_204;
WordMap t_212;
size_t t_228;
size_t t_237;
WordMap t_256;
WordMap t_287;
WordMap t_300;
Buffer v_dst = sl_buffer();
(void)v_dst;
sl_focus_modules(v_self, v_index, v_view, v_dst);
ty_FocusUses v_uses = v_view.f_uses;
(void)v_uses;
Words v_types = sl_focus_order(v_uses.f_types);
(void)v_types;
{
size_t v_i = ((size_t)0);
size_t stop = sl_word_len(v_types);
for (; v_i < stop; ++v_i) {
Bytes v_name = (t_47 = v_uses.f_types, sl_map_key(t_47, sl_word_get(v_types, v_i)));
(void)v_name;
ty_NodeId v_d = sl_NodeId((t_61 = v_uses.f_types, sl_map_get(t_61, v_name)));
(void)v_d;
if (t_71 = sl_module_of(v_self, v_d.f_raw), (t_71==((size_t)0))) {
{
sl_focus_line(v_dst, sl_focus_decl(v_self, v_index, v_uses, v_d));
}
}
}}
if (((t_95 = sl_map_len(v_uses.f_fields), (t_95>((size_t)0))) && (!(t_103 = v_uses.f_types, sl_map_has(t_103, SL_BYTES("CompilerState")))))) {
{
Words v_fields = sl_focus_order(v_uses.f_fields);
(void)v_fields;
sl_buf_append(v_dst, SL_BYTES("// CompilerState fields  "));
{
size_t v_i = ((size_t)0);
size_t stop = sl_word_len(v_fields);
for (; v_i < stop; ++v_i) {
if (v_i!=((size_t)0)) {
{
sl_buf_append(v_dst, SL_BYTES(", "));
}
}
sl_buf_append(v_dst, sl_original(v_self, (t_150 = v_uses.f_fields, sl_map_get(t_150, (t_154 = v_uses.f_fields, sl_map_key(t_154, sl_word_get(v_fields, v_i)))))));
}}
sl_buf_append(v_dst, SL_BYTES("\n"));
}
}
Words v_calls = sl_focus_order(v_uses.f_calls);
(void)v_calls;
{
size_t v_i = ((size_t)0);
size_t stop = sl_word_len(v_calls);
for (; v_i < stop; ++v_i) {
Bytes v_name = (t_192 = v_uses.f_calls, sl_map_key(t_192, sl_word_get(v_calls, v_i)));
(void)v_name;
if (((!(t_204 = v_view.f_bodies, sl_map_has(t_204, v_name))) && (!(t_212 = v_index.f_cases, sl_map_has(t_212, v_name))))) {
{
ty_NodeId v_d = sl_focus_function(v_index, v_name);
(void)v_d;
if (t_228 = v_d.f_raw, (t_228!=((size_t)0))) {
{
if (t_237 = sl_module_of(v_self, v_d.f_raw), (t_237==((size_t)0))) {
{
sl_focus_line(v_dst, sl_focus_signature(v_self, v_d));
}
}
}
} else {
if ((!(t_256 = v_index.f_types, sl_map_has(t_256, v_name)))) {
{
sl_focus_external(v_self, v_index, v_dst, v_name);
}
}
}
}
}
}}
{
size_t v_i = ((size_t)0);
size_t stop = sl_map_len(v_view.f_bodies);
for (; v_i < stop; ++v_i) {
Bytes v_name = (t_287 = v_view.f_bodies, sl_map_key(t_287, v_i));
(void)v_name;
sl_focus_line(v_dst, sl_focus_definition(v_self, sl_NodeId((t_300 = v_view.f_bodies, sl_map_get(t_300, v_name)))));
}}
return sl_buf_take_bytes(v_dst);
}
static Bytes sl_focus_context(const Compiler * v_self, ty_FocusIndex v_index, Bytes v_name, WordMap v_callers) {
(void)v_self;
(void)v_index;
(void)v_name;
(void)v_callers;
ty_FocusUses t_18;
WordMap t_20;
WordMap t_22;
WordMap t_32;
Bytes t_44;
size_t t_54;
WordMap t_71;
Bytes t_77;
size_t t_94;
size_t t_103;
WordMap t_112;
WordMap t_124;
WordMap t_135;
WordMap t_168;
WordMap t_194;
WordMap t_198;
ty_FocusUses t_210;
ty_FocusUses t_219;
ty_FocusView v_view = (t_18 = sl_focus_uses(), t_20 = sl_word_map(), t_22 = sl_word_map(), sl_FocusView(t_18, t_20, t_22, sl_word_map()));
(void)v_view;
(t_32 = (v_view.f_uses).f_flags, sl_map_put(t_32, SL_BYTES("view"), ((size_t)1)));
if ((t_44 = ((v_self->f_config).f_query).f_add_import, !equal(t_44, SL_BYTES("")))) {
{
size_t v_item = (t_54 = sl_module_root(v_self, ((size_t)0)), sl_child(v_self, t_54, ((size_t)0)));
(void)v_item;
{
size_t v_j = ((size_t)1);
size_t stop = sl_arity(v_self, v_item);
for (; v_j < stop; ++v_j) {
(t_71 = (v_view.f_uses).f_calls, t_77 = sl_spelling(v_self, v_item, v_j), sl_map_put(t_71, t_77, ((size_t)1)));
}}
}
}
ty_NodeId v_d = sl_focus_function(v_index, v_name);
(void)v_d;
if (((t_94 = v_d.f_raw, (t_94!=((size_t)0))) && (t_103 = sl_module_of(v_self, v_d.f_raw), (t_103==((size_t)0))))) {
(t_112 = v_view.f_bodies, sl_map_put(t_112, v_name, v_d.f_raw));
} else {
{
(t_124 = (v_view.f_uses).f_calls, sl_map_put(t_124, v_name, ((size_t)1)));
(t_135 = (v_view.f_uses).f_flags, sl_map_put(t_135, SL_BYTES("complete"), ((size_t)1)));
}
}
if (((v_self->f_config).f_query).f_group) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_map_len(v_callers);
for (; v_i < stop; ++v_i) {
Bytes v_fn_name = sl_map_key(v_callers, v_i);
(void)v_fn_name;
(t_168 = v_view.f_bodies, sl_map_put(t_168, v_fn_name, sl_map_get(v_callers, v_fn_name)));
}}
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_map_len(v_view.f_bodies);
for (; v_i < stop; ++v_i) {
ty_NodeId v_target = sl_NodeId((t_194 = v_view.f_bodies, sl_map_get(t_194, (t_198 = v_view.f_bodies, sl_map_key(t_198, v_i)))));
(void)v_target;
(t_210 = v_view.f_uses, sl_focus_interface(v_self, v_index, t_210, v_target));
(t_219 = v_view.f_uses, sl_focus_references(v_self, v_index, t_219, v_target));
}}
sl_focus_expand(v_self, v_index, v_view);
return sl_focus_render(v_self, v_index, v_view);
}
static WordMap sl_focus_callers(const Compiler * v_self, ty_FocusIndex v_index, Bytes v_name) {
(void)v_self;
(void)v_index;
(void)v_name;
size_t t_45;
WordMap t_64;
Bytes t_74;
WordMap v_found = sl_word_map();
(void)v_found;
ty_NodeId v_unit = sl_focus_unit(v_self, sl_FileId(((size_t)0)));
(void)v_unit;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_unit.f_raw);
for (; v_i < stop; ++v_i) {
ty_NodeId v_d = sl_child_at(v_self, v_unit, sl_ChildIndex(v_i));
(void)v_d;
if ((t_45 = v_d.f_raw, sl_is_kind(v_self, t_45, sl_KFunction()))) {
{
ty_FocusUses v_uses = sl_focus_uses();
(void)v_uses;
sl_focus_references(v_self, v_index, v_uses, v_d);
if ((t_64 = v_uses.f_calls, sl_map_has(t_64, v_name))) {
{
(t_74 = sl_focus_name(v_self, v_d), sl_map_put(v_found, t_74, v_d.f_raw));
}
}
}
}
}}
return v_found;
}
static size_t sl_frame_size(void) {
bool t_28;
bool t_57;
bool t_85;
size_t t_80;
size_t t_77;
size_t t_73;
size_t t_95;
size_t v_ch = sl_read_octet();
(void)v_ch;
size_t v_n = ((size_t)0);
(void)v_n;
if (v_ch==((size_t)256)) {
{
v_n = sl_usize_max();
}
} else {
{
(t_28 = (v_ch!=((size_t)10)), sl_ensure(t_28, SL_BYTES("expected session byte count")));
size_t v_remaining = sl_usize_max();
(void)v_remaining;
while (v_ch!=((size_t)10)) {
size_t before = v_remaining;
(t_57 = ((v_ch>=((size_t)48)) && (v_ch<=((size_t)57))), sl_ensure(t_57, SL_BYTES("expected session byte count")));
size_t v_digit = sub(v_ch, ((size_t)48));
(void)v_digit;
(t_85 = (v_n<=(t_80 = (t_77 = (t_73 = sl_usize_max(), sl_div(t_73, ((size_t)2))), sub(t_77, v_digit)), sl_div(t_80, ((size_t)10)))), sl_ensure(t_85, SL_BYTES("session input too large")));
v_n = (t_95 = sl_mul(v_n, ((size_t)10)), add(t_95, v_digit));
v_ch = sl_read_octet();
v_remaining = sub(v_remaining, ((size_t)1));
require(v_remaining < before, "loop measure did not decrease");
}
}
}
return v_n;
}
static void sl_append_declaration(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_40;
size_t t_109;
{
size_t v_program = sl_root(v_self);
(void)v_program;
size_t v_count = sl_arity(v_self, v_program);
(void)v_count;
if (v_count>=v_self->f_root_capacity) {
{
size_t v_start = (v_self->f_children).len;
(void)v_start;
{
size_t value = (t_40 = add(v_count, v_count), add(t_40, ((size_t)8)));
v_self->f_root_capacity = value;
}
{
size_t v_i = ((size_t)0);
size_t stop = v_count;
for (; v_i < stop; ++v_i) {
size_t v_item = sl_child(v_self, v_program, v_i);
(void)v_item;
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (sl_NodeId(v_item)));
}}
{
size_t v_i = v_count;
size_t stop = v_self->f_root_capacity;
for (; v_i < stop; ++v_i) {
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (sl_NodeId(((size_t)0))));
}}
{
size_t pos = v_program;
ty_ChildOffset value = sl_ChildOffset(v_start);
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_first = value;
}
}
}
size_t v_slot = (t_109 = ((SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_program))).f_first).f_raw, add(t_109, v_count));
(void)v_slot;
SL_VEC_SET(ty_NodeId, &v_self->f_children, (v_slot), (sl_NodeId(v_d)));
{
size_t pos = v_program;
size_t value = add(v_count, ((size_t)1));
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_count = value;
}
sl_index_declaration(v_self, v_d);
}
}
static void sl_detach_template(Compiler * v_self, size_t v_i) {
(void)v_self;
(void)v_i;
bool t_25;
size_t t_71;
size_t t_68;
{
size_t v_program = sl_root(v_self);
(void)v_program;
size_t v_count = sl_arity(v_self, v_program);
(void)v_count;
(t_25 = (v_i<v_count), sl_ensure(t_25, SL_BYTES("invalid template position")));
size_t v_first = ((SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_program))).f_first).f_raw;
(void)v_first;
{
size_t v_j = add(v_i, ((size_t)1));
size_t stop = v_count;
for (; v_j < stop; ++v_j) {
ty_NodeId v_item = SL_VEC_AT(ty_NodeId, v_self->f_children, (add(v_first, v_j)));
(void)v_item;
(t_71 = (t_68 = add(v_first, v_j), sub(t_68, ((size_t)1))), SL_VEC_SET(ty_NodeId, &v_self->f_children, (t_71), (v_item)));
}}
{
size_t pos = v_program;
size_t value = sub(v_count, ((size_t)1));
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_count = value;
}
}
}
static size_t sl_enclosing(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return ((SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_enclosing).f_raw;
}
static size_t sl_template_of(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
size_t v_usage = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_usage;
(void)v_usage;
return ((v_usage==((size_t)0)) ? ((size_t)0) : ((SL_VEC_AT(ty_TypeUse, v_self->f_uses, (sub(v_usage, ((size_t)1))))).f_decl).f_raw);
}
static ty_TypeUse sl_type_use(const Compiler * v_self, size_t v_site) {
(void)v_self;
(void)v_site;
bool t_17;
size_t t_13;
size_t t_31;
(t_17 = (t_13 = sl_template_of(v_self, v_site), (t_13!=((size_t)0))), sl_ensure(t_17, SL_BYTES("missing type bindings")));
return SL_VEC_AT(ty_TypeUse, v_self->f_uses, ((t_31 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_site))).f_usage, sub(t_31, ((size_t)1)))));
}
static size_t sl_parameter_count(const Compiler * v_self, size_t v_decl) {
(void)v_self;
(void)v_decl;
return sl_arity(v_self, sl_child(v_self, v_decl, ((size_t)1)));
}
static void sl_begin_types(Compiler * v_self, size_t v_site, size_t v_decl) {
(void)v_self;
(void)v_site;
(void)v_decl;
bool t_18;
size_t t_14;
bool t_47;
size_t t_39;
ty_NodeId t_61;
size_t t_66;
{
(t_18 = (t_14 = sl_template_of(v_self, v_site), (t_14==((size_t)0))), sl_ensure(t_18, SL_BYTES("duplicate type bindings")));
size_t v_count = sl_parameter_count(v_self, v_decl);
(void)v_count;
(t_47 = ((v_count<=((size_t)1048576)) && (t_39 = (v_self->f_arguments).len, (t_39<=sub(((size_t)1048576), v_count)))), sl_need(v_self, t_47, v_site, SL_BYTES("too many generic arguments")));
SL_VEC_PUSH(ty_TypeUse, &v_self->f_uses, ((t_61 = sl_NodeId(v_decl), t_66 = (v_self->f_arguments).len, sl_TypeUse(t_61, t_66, sl_NodeId(((size_t)0))))));
{
size_t pos = v_site;
size_t value = (v_self->f_uses).len;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_usage = value;
}
{
size_t v_i = ((size_t)0);
size_t stop = v_count;
for (; v_i < stop; ++v_i) {
SL_VEC_PUSH(ty_Type, &v_self->f_arguments, (sl_TUnknown()));
}}
}
}
static ty_Type sl_type_argument(const Compiler * v_self, size_t v_site, size_t v_i) {
(void)v_self;
(void)v_site;
(void)v_i;
bool t_27;
size_t t_36;
ty_TypeUse v_binding = sl_type_use(v_self, v_site);
(void)v_binding;
(t_27 = (v_i<sl_parameter_count(v_self, (v_binding.f_decl).f_raw)), sl_ensure(t_27, SL_BYTES("invalid type argument index")));
return SL_VEC_AT(ty_Type, v_self->f_arguments, ((t_36 = v_binding.f_first, add(t_36, v_i))));
}
static void sl_set_type_arg(Compiler * v_self, size_t v_site, size_t v_i, ty_Type v_name) {
(void)v_self;
(void)v_site;
(void)v_i;
(void)v_name;
bool t_40;
size_t t_24;
size_t t_53;
size_t t_50;
{
ty_TypeUse v_binding = sl_type_use(v_self, v_site);
(void)v_binding;
(t_40 = ((t_24 = (v_binding.f_instance).f_raw, (t_24==((size_t)0))) && (v_i<sl_parameter_count(v_self, (v_binding.f_decl).f_raw))), sl_ensure(t_40, SL_BYTES("invalid type assignment")));
(t_53 = (t_50 = v_binding.f_first, add(t_50, v_i)), SL_VEC_SET(ty_Type, &v_self->f_arguments, (t_53), (v_name)));
}
}
static size_t sl_instance(const Compiler * v_self, size_t v_site) {
(void)v_self;
(void)v_site;
return ((sl_type_use(v_self, v_site)).f_instance).f_raw;
}
static void sl_clone_tree(Compiler * v_self, size_t v_site, size_t v_decl, bool v_definition) {
(void)v_self;
(void)v_site;
(void)v_decl;
(void)v_definition;
size_t t_26;
bool t_48;
size_t t_40;
size_t t_59;
size_t t_69;
bool t_157;
ty_NodeKind t_183;
ty_Span t_186;
ty_ChildOffset t_190;
size_t t_198;
size_t t_195;
size_t t_201;
ty_ByteOffset t_204;
bool t_207;
bool t_210;
bool t_213;
ty_NodeLink t_220;
Bytes t_223;
{
size_t v_first = sl_child(v_self, v_decl, ((size_t)0));
(void)v_first;
size_t v_count = (t_26 = sub(v_decl, v_first), add(t_26, ((size_t)1)));
(void)v_count;
(t_48 = ((v_count<=((size_t)1048576)) && (t_40 = v_self->f_cloned_nodes, (t_40<=sub(((size_t)1048576), v_count)))), sl_need(v_self, t_48, v_site, SL_BYTES("generic expansion too large")));
{
size_t value = (t_59 = v_self->f_cloned_nodes, add(t_59, v_count));
v_self->f_cloned_nodes = value;
}
size_t v_offset = (t_69 = (v_self->f_nodes).len, sub(t_69, v_first));
(void)v_offset;
size_t v_scope = (v_definition ? add(v_decl, v_offset) : v_site);
(void)v_scope;
{
size_t v_id = v_first;
size_t stop = add(v_decl, ((size_t)1));
for (; v_id < stop; ++v_id) {
sl_check_node(v_self, v_id);
ty_SyntaxNode v_node = SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_id));
(void)v_node;
size_t v_start = (v_self->f_children).len;
(void)v_start;
{
size_t v_i = ((size_t)0);
size_t stop = v_node.f_count;
for (; v_i < stop; ++v_i) {
if ((!((v_definition && (v_id==v_decl)) && (v_i==((size_t)1))))) {
{
size_t v_item = sl_child(v_self, v_id, v_i);
(void)v_item;
(t_157 = ((v_first<=v_item) && (v_item<v_id)), sl_ensure(t_157, SL_BYTES("invalid template tree")));
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (sl_NodeId(add(v_item, v_offset))));
}
}
}}
SL_VEC_PUSH(ty_SyntaxNode, &v_self->f_nodes, ((t_183 = v_node.f_kind, t_186 = v_node.f_span, t_190 = sl_ChildOffset(v_start), t_198 = (t_195 = (v_self->f_children).len, sub(t_195, v_start)), t_201 = v_node.f_height, t_204 = v_node.f_outer, t_207 = v_node.f_sealed, t_210 = v_node.f_hidden, t_213 = v_node.f_restricted, t_220 = v_node.f_link, t_223 = v_node.f_qualified, sl_SyntaxNode(t_183, t_186, t_190, t_198, t_201, t_204, t_207, t_210, t_213, sl_NoFact(), ((size_t)0), t_220, t_223, ((size_t)0), sl_NodeId(v_scope)))));
}}
}
}
static void sl_copy_pattern(Compiler * v_self, size_t v_site, size_t v_n) {
(void)v_self;
(void)v_site;
(void)v_n;
bool t_25;
size_t t_14;
size_t t_44;
{
(t_25 = ((t_14 = sl_template_of(v_self, v_site), (t_14!=((size_t)0))) && sl_is_kind(v_self, v_n, sl_KTypeApply())), sl_ensure(t_25, SL_BYTES("invalid generic type pattern")));
sl_clone_tree(v_self, v_site, v_n, false);
{
ty_NodeId value = sl_NodeId((t_44 = (v_self->f_nodes).len, sub(t_44, ((size_t)1))));
v_self->f_copied_pattern = value;
}
}
}
static size_t sl_copied_pattern(const Compiler * v_self) {
(void)v_self;
return (v_self->f_copied_pattern).f_raw;
}
static size_t sl_find_instance(const Compiler * v_self, ty_TypeUse v_binding) {
(void)v_self;
(void)v_binding;
size_t t_46;
ty_NodeId t_68;
ty_Type t_93;
size_t t_89;
size_t t_100;
size_t v_count = sl_parameter_count(v_self, (v_binding.f_decl).f_raw);
(void)v_count;
size_t v_found = ((size_t)0);
(void)v_found;
size_t v_i = ((size_t)0);
(void)v_i;
while (((v_i<(v_self->f_instances).len) && (v_found==((size_t)0)))) {
size_t before = (t_46 = (v_self->f_instances).len, sub(t_46, v_i));
size_t v_prior = (SL_VEC_AT(ty_NodeId, v_self->f_instances, (v_i))).f_raw;
(void)v_prior;
ty_TypeUse v_candidate = sl_type_use(v_self, v_prior);
(void)v_candidate;
if (t_68 = v_candidate.f_decl, (eq_NodeId(t_68, v_binding.f_decl))) {
{
size_t v_j = ((size_t)0);
(void)v_j;
while (((v_j<v_count) && (t_93 = SL_VEC_AT(ty_Type, v_self->f_arguments, ((t_89 = v_candidate.f_first, add(t_89, v_j)))), (eq_Type(t_93, SL_VEC_AT(ty_Type, v_self->f_arguments, ((t_100 = v_binding.f_first, add(t_100, v_j))))))))) {
size_t before = sub(v_count, v_j);
v_j = add(v_j, ((size_t)1));
progress(v_count, before, v_j);
}
if (v_j==v_count) {
{
v_found = v_prior;
}
}
}
}
v_i = add(v_i, ((size_t)1));
require((t_46 = (v_self->f_instances).len, sub(t_46, v_i)) < before, "loop measure did not decrease");
}
return v_found;
}
static void sl_instantiate(Compiler * v_self, size_t v_site) {
(void)v_self;
(void)v_site;
bool t_114;
bool t_179;
size_t t_175;
size_t t_192;
size_t t_200;
size_t t_253;
{
ty_TypeUse v_binding = sl_type_use(v_self, v_site);
(void)v_binding;
size_t v_usage = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_site))).f_usage;
(void)v_usage;
size_t v_prior = sl_find_instance(v_self, v_binding);
(void)v_prior;
if (v_prior!=((size_t)0)) {
{
{
size_t pos = sub(v_usage, ((size_t)1));
ty_NodeId value = sl_NodeId(v_prior);
SL_STATE_SLOT(ty_TypeUse, v_self->f_uses, pos).f_instance = value;
}
}
} else {
{
size_t v_scope = sl_enclosing(v_self, v_site);
(void)v_scope;
size_t v_parent = (((v_scope!=((size_t)0)) && sl_is_kind(v_self, v_scope, sl_KCall())) ? sl_enclosing(v_self, v_scope) : v_scope);
(void)v_parent;
size_t v_frame = v_parent;
(void)v_frame;
size_t v_depth = ((size_t)0);
(void)v_depth;
while (v_frame!=((size_t)0)) {
size_t before = sub(((size_t)64), v_depth);
v_depth = add(v_depth, ((size_t)1));
(t_114 = (v_depth<((size_t)64)), sl_need(v_self, t_114, v_site, SL_BYTES("generic specialization depth exceeded")));
{
ty_NodeLink t_168 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_frame))).f_link;
switch (t_168.tag) {
case 3: {
ty_NodeId v_id = t_168.data.p_InstanceParent;
(void)v_id;
{
v_frame = v_id.f_raw;
}
break;
}
case 1: {
{
v_frame = ((size_t)0);
}
break;
}
case 2: {
ty_FileId v_id = t_168.data.p_ImportedFile;
(void)v_id;
sl_ensure(false, SL_BYTES("expected an instance parent"));
break;
}
case 4: {
ty_NodeId v_id = t_168.data.p_LambdaPart;
(void)v_id;
sl_ensure(false, SL_BYTES("expected an instance parent"));
break;
}
case 5: {
size_t v_count = t_168.data.p_InlineArgs;
(void)v_count;
sl_ensure(false, SL_BYTES("expected an instance parent"));
break;
}
default: abort();
}}
progress(((size_t)64), before, v_depth);
}
(t_179 = (t_175 = (v_self->f_instances).len, (t_175<((size_t)4096))), sl_need(v_self, t_179, v_site, SL_BYTES("too many generic specializations")));
(t_192 = (v_binding.f_decl).f_raw, sl_clone_tree(v_self, v_site, t_192, true));
size_t v_copy = (t_200 = (v_self->f_nodes).len, sub(t_200, ((size_t)1)));
(void)v_copy;
{
size_t pos = sub(v_usage, ((size_t)1));
ty_NodeId value = sl_NodeId(v_copy);
SL_STATE_SLOT(ty_TypeUse, v_self->f_uses, pos).f_instance = value;
}
{
size_t pos = v_copy;
size_t value = v_usage;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_usage = value;
}
{
size_t pos = v_copy;
ty_NodeLink value = sl_InstanceParent(sl_NodeId(v_parent));
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_link = value;
}
(t_253 = sl_child(v_self, v_copy, ((size_t)0)), sl_rename_node(v_self, t_253, sl_join_bytes(SL_BYTES("0G"), sl_number_text((v_self->f_instances).len))));
sl_append_declaration(v_self, v_copy);
SL_VEC_PUSH(ty_NodeId, &v_self->f_instances, (sl_NodeId(v_copy)));
}
}
}
}
static void sl_resolve_storage(Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_rename_node(v_self, v_n, sl_join_bytes(SL_BYTES("0V"), sl_spelling(v_self, v_n, ((size_t)1))));
}
static ty_Type sl_vector_element(Bytes v_key) {
(void)v_key;
return sl_parse_type(slice(v_key, ((size_t)2), v_key.len));
}
static ty_Type sl_slice_type(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
return ((sl_value_type(v_self, v_t) && (!sl_resource(v_t))) ? sl_TVectorView(sl_join_bytes(SL_BYTES("0V"), sl_type_key(v_t))) : sl_TUnknown());
}
static ty_ResultSlot sl_result_slot(const Compiler * v_self, Bytes v_value, Bytes v_error) {
(void)v_self;
(void)v_value;
(void)v_error;
Bytes t_76;
Bytes t_86;
size_t v_program = sl_root(v_self);
(void)v_program;
size_t v_ordinal = ((size_t)0);
(void)v_ordinal;
size_t v_prior = ((size_t)0);
(void)v_prior;
size_t v_i = sl_arity(v_self, v_program);
(void)v_i;
while (((v_i>((size_t)0)) && (v_prior==((size_t)0)))) {
size_t before = v_i;
v_i = sub(v_i, ((size_t)1));
size_t v_candidate = sl_child(v_self, v_program, v_i);
(void)v_candidate;
if (sl_is_kind(v_self, v_candidate, sl_KTypeApply())) {
{
v_ordinal = add(v_ordinal, ((size_t)1));
if (((t_76 = sl_spelling(v_self, v_candidate, ((size_t)1)), equal(t_76, v_value)) && (t_86 = sl_spelling(v_self, v_candidate, ((size_t)2)), equal(t_86, v_error)))) {
{
v_prior = v_candidate;
}
}
}
}
require(v_i < before, "loop measure did not decrease");
}
return sl_ResultSlot(v_prior, v_ordinal);
}
static void sl_append_result(Compiler * v_self, size_t v_n, size_t v_ordinal) {
(void)v_self;
(void)v_n;
(void)v_ordinal;
{
sl_rename_node(v_self, v_n, sl_join_bytes(SL_BYTES("0R"), sl_number_text(v_ordinal)));
sl_append_declaration(v_self, v_n);
}
}
static void sl_specialize(Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
bool t_35;
size_t t_19;
Bytes t_30;
Bytes t_46;
size_t t_57;
{
(t_35 = ((sl_is_kind(v_self, v_n, sl_KTypeApply()) && (t_19 = sl_arity(v_self, v_n), (t_19==((size_t)3)))) && (t_30 = sl_spelling(v_self, v_n, ((size_t)0)), equal(t_30, SL_BYTES("Result")))), sl_ensure(t_35, SL_BYTES("invalid application")));
ty_ResultSlot v_slot = (t_46 = sl_spelling(v_self, v_n, ((size_t)1)), sl_result_slot(v_self, t_46, sl_spelling(v_self, v_n, ((size_t)2))));
(void)v_slot;
if (t_57 = v_slot.f_prior, (t_57!=((size_t)0))) {
sl_rename_node(v_self, v_n, sl_text(v_self, v_slot.f_prior));
} else {
sl_append_result(v_self, v_n, v_slot.f_ordinal);
}
}
}
static void sl_header_node(Compiler * v_self, ty_NodeKind v_kind, size_t v_site, size_t v_start, Bytes v_name) {
(void)v_self;
(void)v_kind;
(void)v_site;
(void)v_start;
(void)v_name;
ty_ChildOffset t_44;
size_t t_52;
size_t t_49;
ty_ByteOffset t_57;
{
ty_Span v_span = sl_source_span(v_self, sl_NodeId(v_site));
(void)v_span;
ty_NodeId v_scope = sl_NodeId(sl_enclosing(v_self, v_site));
(void)v_scope;
SL_VEC_PUSH(ty_SyntaxNode, &v_self->f_nodes, ((t_44 = sl_ChildOffset(v_start), t_52 = (t_49 = (v_self->f_children).len, sub(t_49, v_start)), t_57 = v_span.f_start, sl_SyntaxNode(v_kind, v_span, t_44, t_52, ((size_t)1), t_57, false, false, false, sl_NoFact(), ((size_t)0), sl_NoLink(), v_name, ((size_t)0), v_scope))));
}
}
static bool sl_lambda_function(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
Bytes t_21;
return (sl_is_kind(v_self, v_d, sl_KFunction()) && (t_21 = sl_spelling(v_self, v_d, ((size_t)0)), sl_starts_with(t_21, ((size_t)0), SL_BYTES("0L"))));
}
static size_t sl_lambda_arity(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_15;
size_t t_24;
return ((t_15 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_15, sl_KOp())) ? ((size_t)0) : (t_24 = sl_arity(v_self, v_id), sub(t_24, ((size_t)1))));
}
static void sl_lambda_parameter(Compiler * v_self, size_t v_param, ty_Type v_t) {
(void)v_self;
(void)v_param;
(void)v_t;
{
size_t v_start = (v_self->f_children).len;
(void)v_start;
size_t v_leaf = (v_self->f_nodes).len;
(void)v_leaf;
Bytes v_name = sl_text(v_self, v_param);
(void)v_name;
sl_header_node(v_self, sl_KName(), v_param, v_start, v_name);
sl_header_node(v_self, sl_KName(), v_param, v_start, sl_type_key(v_t));
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (sl_NodeId(v_leaf)));
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (sl_NodeId(add(v_leaf, ((size_t)1)))));
sl_header_node(v_self, sl_KValues(), v_param, v_start, SL_BYTES(""));
}
}
static void sl_lambda_body(Compiler * v_self, size_t v_site, size_t v_first) {
(void)v_self;
(void)v_site;
(void)v_first;
bool t_34;
size_t t_26;
size_t t_45;
size_t t_55;
bool t_107;
ty_NodeKind t_131;
ty_Span t_134;
ty_ChildOffset t_138;
size_t t_141;
size_t t_144;
ty_ByteOffset t_147;
ty_NodeLink t_157;
Bytes t_160;
{
size_t v_count = sub(v_site, v_first);
(void)v_count;
(t_34 = ((v_count<=((size_t)1048576)) && (t_26 = v_self->f_cloned_nodes, (t_26<=sub(((size_t)1048576), v_count)))), sl_need(v_self, t_34, v_site, SL_BYTES("lambda expansion too large")));
{
size_t value = (t_45 = v_self->f_cloned_nodes, add(t_45, v_count));
v_self->f_cloned_nodes = value;
}
size_t v_offset = (t_55 = (v_self->f_nodes).len, sub(t_55, v_first));
(void)v_offset;
{
size_t v_n = v_first;
size_t stop = v_site;
for (; v_n < stop; ++v_n) {
ty_SyntaxNode v_node = SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n));
(void)v_node;
size_t v_start = (v_self->f_children).len;
(void)v_start;
{
size_t v_i = ((size_t)0);
size_t stop = v_node.f_count;
for (; v_i < stop; ++v_i) {
size_t v_item = sl_child(v_self, v_n, v_i);
(void)v_item;
(t_107 = ((v_item>=v_first) && (v_item<v_n)), sl_ensure(t_107, SL_BYTES("invalid lambda tree")));
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (sl_NodeId(add(v_item, v_offset))));
}}
SL_VEC_PUSH(ty_SyntaxNode, &v_self->f_nodes, ((t_131 = v_node.f_kind, t_134 = v_node.f_span, t_138 = sl_ChildOffset(v_start), t_141 = v_node.f_count, t_144 = v_node.f_height, t_147 = v_node.f_outer, t_157 = v_node.f_link, t_160 = v_node.f_qualified, sl_SyntaxNode(t_131, t_134, t_138, t_141, t_144, t_147, false, false, false, sl_NoFact(), ((size_t)0), t_157, t_160, ((size_t)0), v_node.f_enclosing))));
}}
}
}
static size_t sl_checked_node(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
{
ty_NodeLink t_44 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_link;
switch (t_44.tag) {
case 4: {
ty_NodeId v_next = t_44.data.p_LambdaPart;
(void)v_next;
return sl_checked_node(v_self, v_next.f_raw);
}
case 5: {
size_t v_count = t_44.data.p_InlineArgs;
(void)v_count;
return v_n;
}
case 3: {
ty_NodeId v_parent = t_44.data.p_InstanceParent;
(void)v_parent;
return v_n;
}
case 2: {
ty_FileId v_file = t_44.data.p_ImportedFile;
(void)v_file;
return v_n;
}
case 1: {
return v_n;
}
default: abort();
}}
}
static void sl_bind_lambda(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_24;
size_t t_19;
{
(t_24 = (sl_is_kind(v_self, v_id, sl_KLambda()) && (t_19 = sl_arity(v_self, v_id), (t_19>((size_t)1)))), sl_ensure(t_24, SL_BYTES("expected lambda syntax")));
size_t v_count = sl_arity(v_self, v_id);
(void)v_count;
{
size_t pos = v_id;
ty_NodeLink value = sl_InlineArgs(v_count);
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_link = value;
}
{
size_t pos = v_id;
ty_NodeKind value = sl_KVariable();
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_kind = value;
}
{
size_t pos = v_id;
size_t value = ((size_t)1);
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_count = value;
}
}
}
static void sl_restore_lambda(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
{
ty_NodeLink t_58 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_id))).f_link;
switch (t_58.tag) {
case 5: {
size_t v_count = t_58.data.p_InlineArgs;
(void)v_count;
{
{
size_t pos = v_id;
ty_NodeKind value = sl_KLambda();
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_kind = value;
}
{
size_t pos = v_id;
size_t value = v_count;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_count = value;
}
}
break;
}
case 4: {
ty_NodeId v_node = t_58.data.p_LambdaPart;
(void)v_node;
break;
}
case 2: {
ty_FileId v_file = t_58.data.p_ImportedFile;
(void)v_file;
break;
}
case 3: {
ty_NodeId v_parent = t_58.data.p_InstanceParent;
(void)v_parent;
break;
}
case 1: {
break;
}
default: abort();
}}
}
static void sl_bind_inline_input(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_target, size_t v_ref, size_t v_param, bool v_first) {
(void)v_self;
(void)v_site;
(void)v_pattern;
(void)v_target;
(void)v_ref;
(void)v_param;
(void)v_first;
size_t t_68;
{
ty_Type v_t = sl_TUnknown();
(void)v_t;
if (sl_is_kind(v_self, v_ref, sl_KName())) {
{
size_t v_index = sl_formal(v_self, v_target, sl_text(v_self, v_ref));
(void)v_index;
if (v_index==((size_t)0)) {
{
v_t = sl_type_at(v_self, v_ref);
}
} else {
{
size_t v_arg = sl_child(v_self, v_pattern, v_index);
(void)v_arg;
if (sl_is_kind(v_self, v_arg, sl_KName())) {
{
size_t v_key = (t_68 = sl_template_of(v_self, v_site), sl_formal(v_self, t_68, sl_text(v_self, v_arg)));
(void)v_key;
v_t = ((v_key==((size_t)0)) ? sl_type_at(v_self, v_arg) : sl_type_argument(v_self, v_site, sub(v_key, ((size_t)1))));
}
} else {
if ((!sl_unbound(v_self, v_site, v_arg))) {
{
sl_copy_pattern(v_self, v_site, v_arg);
size_t v_copy = sl_copied_pattern(v_self);
(void)v_copy;
sl_concrete_type(v_self, v_copy);
v_t = sl_type_at(v_self, v_copy);
}
}
}
}
}
}
}
if (!eq_Type(v_t, sl_TUnknown())) {
{
sl_bind(v_self, v_param, v_t, false, v_first);
}
}
}
}
static void sl_infer_lambda(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_id) {
(void)v_self;
(void)v_site;
(void)v_pattern;
(void)v_id;
bool t_72;
size_t t_68;
size_t t_89;
size_t t_85;
size_t t_196;
size_t t_220;
{
size_t v_target = (sl_is_kind(v_self, v_pattern, sl_KTypeApply()) ? sl_template_type(v_self, sl_spelling(v_self, v_pattern, ((size_t)0))) : ((size_t)0));
(void)v_target;
if ((((v_target!=((size_t)0)) && sl_is_kind(v_self, v_target, sl_KCallback())) && sl_unbound(v_self, v_site, v_pattern))) {
{
size_t v_args = sl_child(v_self, v_target, ((size_t)2));
(void)v_args;
size_t v_count = sl_arity(v_self, v_args);
(void)v_count;
(t_72 = (t_68 = sl_lambda_arity(v_self, v_id), (t_68==v_count)), sl_need(v_self, t_72, v_id, SL_BYTES("lambda parameter count does not match callback")));
size_t v_first = (t_89 = sl_child(v_self, v_id, (t_85 = sl_arity(v_self, v_id), sub(t_85, ((size_t)2)))), add(t_89, ((size_t)1)));
(void)v_first;
bool v_known = true;
(void)v_known;
{
size_t v_n = v_first;
size_t stop = v_id;
for (; v_n < stop; ++v_n) {
ty_NodeKind v_k = sl_node_kind(v_self, v_n);
(void)v_k;
if ((((((eq_NodeKind(v_k, sl_KBlock())) || (eq_NodeKind(v_k, sl_KReturn()))) || (eq_NodeKind(v_k, sl_KTry()))) || (eq_NodeKind(v_k, sl_KLambda()))) || (eq_NodeKind(v_k, sl_KMatch())))) {
{
v_known = false;
}
}
}}
size_t v_base = sl_local_count(v_self);
(void)v_base;
{
size_t v_i = ((size_t)0);
size_t stop = v_count;
for (; v_i < stop; ++v_i) {
size_t v_ref = sl_child(v_self, v_args, v_i);
(void)v_ref;
size_t v_before = sl_local_count(v_self);
(void)v_before;
size_t v_param = sl_child(v_self, v_id, v_i);
(void)v_param;
sl_bind_inline_input(v_self, v_site, v_pattern, v_target, v_ref, v_param, (v_i==((size_t)0)));
if (t_196 = sl_local_count(v_self), (t_196==v_before)) {
{
v_known = false;
}
}
}}
if (v_known) {
{
sl_lambda_body(v_self, v_id, v_first);
size_t v_probe = (t_220 = (v_self->f_nodes).len, sub(t_220, ((size_t)1)));
(void)v_probe;
sl_check(v_self, v_probe, sl_TUnknown());
ty_Type v_result = sl_inferred_type(v_self, v_probe);
(void)v_result;
size_t v_output = sl_child(v_self, v_target, ((size_t)3));
(void)v_output;
sl_infer_projected(v_self, v_site, v_output, v_result, v_id, v_pattern);
}
}
sl_rewind_locals(v_self, v_base);
}
}
}
}
static void sl_lift_lambda(Compiler * v_self, size_t v_id, ty_Type v_want) {
(void)v_self;
(void)v_id;
(void)v_want;
bool t_40;
size_t t_36;
size_t t_73;
size_t t_69;
bool t_103;
WordMap t_129;
Bytes t_133;
size_t t_155;
bool t_182;
ty_Type t_178;
ty_Span t_253;
size_t t_326;
size_t t_348;
size_t t_357;
size_t t_373;
size_t t_439;
{
size_t v_cb = sl_callback_id(v_self, v_want);
(void)v_cb;
size_t v_args = sl_child(v_self, v_cb, ((size_t)1));
(void)v_args;
size_t v_count = sl_arity(v_self, v_args);
(void)v_count;
(t_40 = (t_36 = sl_lambda_arity(v_self, v_id), (t_36==v_count)), sl_need(v_self, t_40, v_id, SL_BYTES("lambda parameter count does not match callback")));
size_t v_program = sl_root(v_self);
(void)v_program;
Bytes v_key = sl_join_bytes(SL_BYTES("0L"), sl_number_text(sl_arity(v_self, v_program)));
(void)v_key;
size_t v_first = (t_73 = sl_child(v_self, v_id, (t_69 = sl_arity(v_self, v_id), sub(t_69, ((size_t)2)))), add(t_73, ((size_t)1)));
(void)v_first;
WordMap v_captures = sl_captured_locals(v_self, v_first, v_id);
(void)v_captures;
size_t v_extra = sl_map_len(v_captures);
(void)v_extra;
if (v_extra!=((size_t)0)) {
{
(t_103 = (!sl_static_callback(v_self, v_cb)), sl_need(v_self, t_103, v_id, SL_BYTES("a static function cannot capture a local value")));
if ((!v_self->f_has_captures)) {
{
{
bool value = true;
v_self->f_has_captures = value;
}
{
WordMap value = sl_word_map();
v_self->f_captured_callbacks = value;
}
}
}
(t_129 = v_self->f_captured_callbacks, t_133 = sl_type_key(v_want), sl_map_put(t_129, t_133, ((size_t)1)));
}
}
size_t v_start = (v_self->f_nodes).len;
(void)v_start;
(t_155 = (v_self->f_children).len, sl_header_node(v_self, sl_KName(), v_id, t_155, v_key));
{
size_t v_i = ((size_t)0);
size_t stop = v_count;
for (; v_i < stop; ++v_i) {
size_t v_param = sl_child(v_self, v_id, v_i);
(void)v_param;
(t_182 = (t_178 = sl_binding_type(v_self, sl_text(v_self, v_param)), (eq_Type(t_178, sl_TUnknown()))), sl_need(v_self, t_182, v_param, SL_BYTES("lambda parameter hides an active binding")));
ty_Type v_t = sl_child_type(v_self, v_args, v_i);
(void)v_t;
sl_lambda_parameter(v_self, v_param, v_t);
}}
{
size_t v_i = ((size_t)0);
size_t stop = v_extra;
for (; v_i < stop; ++v_i) {
Bytes v_name = sl_map_key(v_captures, v_i);
(void)v_name;
size_t v_param = sl_map_get(v_captures, v_name);
(void)v_param;
ty_Type v_t = sl_binding_type(v_self, v_name);
(void)v_t;
if (((sl_writable(v_self, v_name) || equal(v_name, SL_BYTES("self"))) || (!sl_copyable_value(v_self, v_t)))) {
{
(t_253 = sl_source_span(v_self, sl_NodeId(v_param)), sl_report(v_self, t_253, SL_BYTES("lambda_capture"), SL_BYTES("capture an immutable plain local value"), SL_BYTES(""), SL_BYTES(""), v_name, ((size_t)0)));
}
}
sl_lambda_parameter(v_self, v_param, v_t);
}}
size_t v_groups = (v_self->f_children).len;
(void)v_groups;
{
size_t v_i = ((size_t)0);
size_t stop = add(v_count, v_extra);
for (; v_i < stop; ++v_i) {
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (sl_NodeId(add(v_start, sl_mul(((size_t)3), SL_NEXT_PROVEN(v_i, ((size_t)1)))))));
}}
sl_header_node(v_self, sl_KParams(), v_id, v_groups, SL_BYTES(""));
size_t v_params = (t_326 = (v_self->f_nodes).len, sub(t_326, ((size_t)1)));
(void)v_params;
Bytes v_result = sl_spelling(v_self, v_cb, ((size_t)2));
(void)v_result;
(t_348 = (v_self->f_children).len, sl_header_node(v_self, sl_KName(), v_id, t_348, v_result));
size_t v_offset = (t_357 = (v_self->f_nodes).len, sub(t_357, v_first));
(void)v_offset;
sl_lambda_body(v_self, v_id, v_first);
size_t v_body = (t_373 = (v_self->f_nodes).len, sub(t_373, ((size_t)1)));
(void)v_body;
size_t v_index = (v_self->f_children).len;
(void)v_index;
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (sl_NodeId(v_start)));
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (sl_NodeId(v_params)));
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (sl_NodeId(add(v_params, ((size_t)1)))));
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (sl_NodeId(v_body)));
sl_header_node(v_self, sl_KFunction(), v_id, v_index, SL_BYTES(""));
size_t v_d = (t_439 = (v_self->f_nodes).len, sub(t_439, ((size_t)1)));
(void)v_d;
sl_append_declaration(v_self, v_d);
sl_inspect(v_self, v_d, true);
{
size_t v_n = v_first;
size_t stop = v_id;
for (; v_n < stop; ++v_n) {
{
size_t pos = v_n;
ty_NodeLink value = sl_LambdaPart(sl_NodeId(add(v_n, v_offset)));
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_link = value;
}
}}
size_t v_name = sl_child(v_self, v_id, ((size_t)0));
(void)v_name;
sl_bind_lambda(v_self, v_id);
ty_Span v_span = sl_source_span(v_self, sl_NodeId(v_id));
(void)v_span;
{
size_t pos = v_name;
ty_Span value = v_span;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_span = value;
}
{
size_t pos = v_name;
ty_ByteOffset value = v_span.f_start;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_outer = value;
}
sl_rename_node(v_self, v_name, v_key);
sl_note_number(v_self, v_name, v_d);
sl_annotate(v_self, v_id, v_want);
}
}
static Bytes sl_library_key(Bytes v_name) {
(void)v_name;
return sl_join_bytes(SL_BYTES("0N_"), v_name);
}
static void sl_library_native(Compiler * v_self, Bytes v_owner, size_t v_mask, Bytes v_result, Bytes v_args, Bytes v_name) {
(void)v_self;
(void)v_owner;
(void)v_mask;
(void)v_result;
(void)v_args;
(void)v_name;
size_t t_24;
(t_24 = add(v_mask, ((size_t)1024)), sl_library_service(v_self, v_owner, t_24, v_result, v_args, v_name));
}
static void sl_library_service(Compiler * v_self, Bytes v_owner, size_t v_mask, Bytes v_result, Bytes v_args, Bytes v_name) {
(void)v_self;
(void)v_owner;
(void)v_mask;
(void)v_result;
(void)v_args;
(void)v_name;
bool t_31;
ty_Type t_27;
size_t t_52;
{
Bytes v_key = sl_library_key(v_name);
(void)v_key;
(t_31 = (t_27 = sl_return_type(v_self, v_key), (eq_Type(t_27, sl_TUnknown()))), sl_ensure(t_31, SL_BYTES("duplicate private library operation")));
sl_service(v_self, v_mask, v_result, v_args, v_key);
{
size_t pos = (t_52 = (v_self->f_signatures).len, sub(t_52, ((size_t)1)));
Bytes value = v_owner;
SL_STATE_SLOT(ty_Signature, v_self->f_signatures, pos).f_owner = value;
}
}
}
static void sl_library_services(Compiler * v_self) {
(void)v_self;
size_t t_53;
size_t t_50;
size_t t_47;
size_t t_65;
size_t t_80;
size_t t_95;
size_t t_110;
size_t t_125;
size_t t_140;
size_t t_155;
size_t t_170;
size_t t_185;
size_t t_200;
size_t t_215;
size_t t_233;
size_t t_230;
size_t t_248;
size_t t_263;
size_t t_278;
size_t t_293;
size_t t_308;
size_t t_323;
size_t t_338;
size_t t_353;
size_t t_368;
size_t t_428;
size_t t_425;
size_t t_422;
size_t t_419;
size_t t_452;
size_t t_449;
size_t t_446;
size_t t_443;
size_t t_473;
size_t t_470;
size_t t_467;
size_t t_488;
size_t t_506;
size_t t_503;
size_t t_527;
size_t t_524;
size_t t_521;
size_t t_548;
size_t t_545;
size_t t_542;
size_t t_569;
size_t t_566;
size_t t_563;
size_t t_596;
size_t t_611;
size_t t_629;
size_t t_626;
size_t t_647;
size_t t_644;
size_t t_665;
size_t t_662;
size_t t_683;
size_t t_680;
size_t t_701;
size_t t_698;
size_t t_719;
size_t t_716;
size_t t_737;
size_t t_734;
{
size_t v_pure = ((size_t)0);
(void)v_pure;
size_t v_io = ((size_t)1);
(void)v_io;
size_t v_fs = ((size_t)2);
(void)v_fs;
size_t v_alloc = ((size_t)4);
(void)v_alloc;
size_t v_clock = ((size_t)16);
(void)v_clock;
size_t v_state = ((size_t)32);
(void)v_state;
size_t v_parallel = ((size_t)64);
(void)v_parallel;
size_t v_process = ((size_t)256);
(void)v_process;
size_t v_serial = ((size_t)512);
(void)v_serial;
size_t v_command = (t_53 = (t_50 = (t_47 = add(v_process, v_io), add(t_47, v_alloc)), add(t_50, v_serial)), add(t_53, v_state));
(void)v_command;
(t_65 = add(v_serial, v_state), sl_library_service(v_self, SL_BYTES("history"), t_65, SL_BYTES("usize"), SL_BYTES(""), SL_BYTES("history_stamp")));
(t_80 = add(v_command, v_parallel), sl_library_native(v_self, SL_BYTES("workers"), t_80, SL_BYTES("usize"), SL_BYTES("usize,usize,Bool"), SL_BYTES("crew_start")));
(t_95 = add(v_command, v_parallel), sl_library_native(v_self, SL_BYTES("workers"), t_95, SL_BYTES("0Vusize"), SL_BYTES(""), SL_BYTES("crew_owner")));
(t_110 = add(v_command, v_parallel), sl_library_native(v_self, SL_BYTES("workers"), t_110, SL_BYTES("0Vusize"), SL_BYTES("usize"), SL_BYTES("crew_reserve")));
(t_125 = add(v_serial, v_state), sl_library_native(v_self, SL_BYTES("workers"), t_125, SL_BYTES("usize"), SL_BYTES("usize"), SL_BYTES("crew_capacity")));
(t_140 = add(v_serial, v_state), sl_library_native(v_self, SL_BYTES("workers"), t_140, SL_BYTES("usize"), SL_BYTES("usize"), SL_BYTES("crew_available")));
(t_155 = add(v_serial, v_state), sl_library_native(v_self, SL_BYTES("workers"), t_155, SL_BYTES("usize"), SL_BYTES("usize"), SL_BYTES("crew_pending")));
(t_170 = add(v_serial, v_state), sl_library_native(v_self, SL_BYTES("workers"), t_170, SL_BYTES("usize"), SL_BYTES("usize"), SL_BYTES("crew_storage")));
(t_185 = add(v_serial, v_state), sl_library_native(v_self, SL_BYTES("workers"), t_185, SL_BYTES("Bool"), SL_BYTES("usize,usize,u32,usize"), SL_BYTES("crew_push")));
(t_200 = add(v_serial, v_state), sl_library_native(v_self, SL_BYTES("workers"), t_200, SL_BYTES("usize"), SL_BYTES("usize,usize"), SL_BYTES("crew_room")));
(t_215 = add(v_command, v_parallel), sl_library_native(v_self, SL_BYTES("workers"), t_215, SL_BYTES("usize"), SL_BYTES("usize,usize"), SL_BYTES("crew_send")));
(t_233 = (t_230 = add(v_command, v_parallel), add(t_230, v_clock)), sl_library_native(v_self, SL_BYTES("workers"), t_233, SL_BYTES("usize"), SL_BYTES("usize,usize"), SL_BYTES("crew_wait")));
(t_248 = add(v_serial, v_state), sl_library_native(v_self, SL_BYTES("workers"), t_248, SL_BYTES("usize"), SL_BYTES("usize"), SL_BYTES("crew_field")));
(t_263 = add(v_command, v_parallel), sl_library_native(v_self, SL_BYTES("workers"), t_263, SL_BYTES("Bool"), SL_BYTES("usize,usize"), SL_BYTES("crew_cancel")));
(t_278 = add(v_command, v_parallel), sl_library_native(v_self, SL_BYTES("workers"), t_278, SL_BYTES("Unit"), SL_BYTES("usize"), SL_BYTES("crew_stop")));
(t_293 = add(v_command, v_parallel), sl_library_native(v_self, SL_BYTES("workers"), t_293, SL_BYTES("Bytes"), SL_BYTES(""), SL_BYTES("crew_receive")));
(t_308 = add(v_serial, v_state), sl_library_native(v_self, SL_BYTES("workers"), t_308, SL_BYTES("usize"), SL_BYTES(""), SL_BYTES("crew_number")));
(t_323 = add(v_command, v_parallel), sl_library_native(v_self, SL_BYTES("workers"), t_323, SL_BYTES("Unit"), SL_BYTES("Bool,usize"), SL_BYTES("crew_reply")));
(t_338 = add(v_serial, v_state), sl_library_native(v_self, SL_BYTES("workers"), t_338, SL_BYTES("Unit"), SL_BYTES("usize,Bool"), SL_BYTES("crew_mark")));
(t_353 = add(v_serial, v_state), sl_library_native(v_self, SL_BYTES("workers"), t_353, SL_BYTES("Bytes"), SL_BYTES("usize"), SL_BYTES("crew_rows")));
(t_368 = add(v_serial, v_state), sl_library_native(v_self, SL_BYTES("workers"), t_368, SL_BYTES("Bool"), SL_BYTES("usize"), SL_BYTES("crew_hit")));
sl_library_native(v_self, SL_BYTES("workers"), v_pure, SL_BYTES("usize"), SL_BYTES("Bytes"), SL_BYTES("crew_count"));
sl_library_native(v_self, SL_BYTES("workers"), v_pure, SL_BYTES("u32"), SL_BYTES("Bytes,usize"), SL_BYTES("crew_tag"));
sl_library_native(v_self, SL_BYTES("workers"), v_pure, SL_BYTES("usize"), SL_BYTES("Bytes,usize"), SL_BYTES("crew_value"));
(t_428 = (t_425 = (t_422 = (t_419 = add(v_io, v_fs), add(t_419, v_alloc)), add(t_422, v_state)), add(t_425, v_serial)), sl_library_native(v_self, SL_BYTES("inspect"), t_428, SL_BYTES("Input"), SL_BYTES("Bytes,Words"), SL_BYTES("inspect_regular")));
(t_452 = (t_449 = (t_446 = (t_443 = add(v_io, v_fs), add(t_443, v_alloc)), add(t_446, v_state)), add(t_449, v_serial)), sl_library_native(v_self, SL_BYTES("inspect"), t_452, SL_BYTES("Bytes"), SL_BYTES("Bytes,Words"), SL_BYTES("inspect_link")));
(t_473 = (t_470 = (t_467 = add(v_io, v_fs), add(t_467, v_alloc)), add(t_470, v_serial)), sl_library_native(v_self, SL_BYTES("fs"), t_473, SL_BYTES("FileSink"), SL_BYTES("Bytes"), SL_BYTES("file_stage")));
(t_488 = add(v_state, v_serial), sl_library_native(v_self, SL_BYTES("fs"), t_488, SL_BYTES("usize"), SL_BYTES("FileSink"), SL_BYTES("file_stage_error")));
(t_506 = (t_503 = add(v_io, v_state), add(t_503, v_serial)), sl_library_native(v_self, SL_BYTES("fs"), t_506, SL_BYTES("usize"), SL_BYTES("FileSink,Bytes"), SL_BYTES("file_stage_write")));
(t_527 = (t_524 = (t_521 = add(v_io, v_fs), add(t_521, v_state)), add(t_524, v_serial)), sl_library_native(v_self, SL_BYTES("fs"), t_527, SL_BYTES("usize"), SL_BYTES("FileSink,Bool"), SL_BYTES("file_stage_finish")));
(t_548 = (t_545 = (t_542 = add(v_io, v_fs), add(t_542, v_alloc)), add(t_545, v_serial)), sl_library_native(v_self, SL_BYTES("fs"), t_548, SL_BYTES("usize"), SL_BYTES("Bytes,Bytes"), SL_BYTES("file_replace_sync")));
(t_569 = (t_566 = (t_563 = add(v_fs, v_alloc), add(t_563, v_state)), add(t_566, v_serial)), sl_library_native(v_self, SL_BYTES("fs"), t_569, SL_BYTES("Bytes"), SL_BYTES("Words"), SL_BYTES("file_walk_status")));
sl_library_native(v_self, SL_BYTES("process"), v_command, SL_BYTES("usize"), SL_BYTES("Strings,usize,Bytes,Buffer,Buffer"), SL_BYTES("proc_capture"));
(t_596 = add(v_command, v_clock), sl_library_native(v_self, SL_BYTES("process"), t_596, SL_BYTES("usize"), SL_BYTES("Strings,usize,Bytes,Buffer,Buffer,usize"), SL_BYTES("proc_capture_for")));
(t_611 = add(v_command, v_clock), sl_library_native(v_self, SL_BYTES("process"), t_611, SL_BYTES("usize"), SL_BYTES("Bytes,Strings,usize,Bytes,Buffer,Buffer,usize"), SL_BYTES("proc_capture_in")));
(t_629 = (t_626 = add(v_command, v_clock), add(t_626, v_parallel)), sl_library_native(v_self, SL_BYTES("process"), t_629, SL_BYTES("usize"), SL_BYTES("Strings,Words,Strings,usize,Words,Strings,Strings"), SL_BYTES("proc_batch")));
(t_647 = (t_644 = add(v_command, v_clock), add(t_644, v_parallel)), sl_library_native(v_self, SL_BYTES("process"), t_647, SL_BYTES("usize"), SL_BYTES("Strings,Words,Strings,Words,Strings,usize,Words,Strings,Strings"), SL_BYTES("proc_batch_in")));
(t_665 = (t_662 = add(v_command, v_clock), add(t_662, v_parallel)), sl_library_native(v_self, SL_BYTES("process"), t_665, SL_BYTES("usize"), SL_BYTES("Words,usize"), SL_BYTES("proc_pool_open")));
(t_683 = (t_680 = add(v_command, v_clock), add(t_680, v_parallel)), sl_library_native(v_self, SL_BYTES("process"), t_683, SL_BYTES("usize"), SL_BYTES("Words,usize,Strings,usize,Bytes,usize"), SL_BYTES("proc_pool_submit")));
(t_701 = (t_698 = add(v_command, v_clock), add(t_698, v_parallel)), sl_library_native(v_self, SL_BYTES("process"), t_701, SL_BYTES("usize"), SL_BYTES("Words,usize,Bool,Words,Buffer,Buffer"), SL_BYTES("proc_pool_wait")));
(t_719 = (t_716 = add(v_command, v_clock), add(t_716, v_parallel)), sl_library_native(v_self, SL_BYTES("process"), t_719, SL_BYTES("usize"), SL_BYTES("Words,usize"), SL_BYTES("proc_pool_cancel")));
(t_737 = (t_734 = add(v_command, v_clock), add(t_734, v_parallel)), sl_library_native(v_self, SL_BYTES("process"), t_737, SL_BYTES("usize"), SL_BYTES("Words"), SL_BYTES("proc_pool_close")));
}
}
static void sl_resolve_library_call(Compiler * v_self, size_t v_node) {
(void)v_self;
(void)v_node;
ty_Span t_27;
Bytes t_110;
Bytes t_115;
ty_Span t_146;
{
Bytes v_name = sl_original(v_self, v_node);
(void)v_name;
if (equal(v_name, SL_BYTES("filter"))) {
{
(t_27 = sl_source_span(v_self, sl_NodeId(v_node)), sl_report(v_self, t_27, SL_BYTES("scoped_filter"), SL_BYTES("filter must feed try_fold, try_fold_at or collect from std.stream directly"), SL_BYTES(""), SL_BYTES(""), v_name, ((size_t)0)));
}
}
Bytes v_key = sl_library_key(v_name);
(void)v_key;
size_t v_slot = sl_find_signature(v_self, v_key);
(void)v_slot;
if (v_slot>=(v_self->f_signatures).len) {
{
sl_unknown(v_self, v_node, SL_BYTES("unknown function"));
}
}
Bytes v_owner = (SL_VEC_AT(ty_Signature, v_self->f_signatures, (v_slot))).f_owner;
(void)v_owner;
size_t v_file = sl_module_of(v_self, v_node);
(void)v_file;
if ((((v_file!=((size_t)0)) && (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_standard) && (t_110 = (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_path, equal(t_110, (t_115 = v_self->f_std_dir, sl_root_child(t_115, sl_join_bytes(v_owner, SL_BYTES(".slop")))))))) {
{
sl_rename_node(v_self, v_node, v_key);
}
} else {
{
Bytes v_message = sl_join_bytes(SL_BYTES("private operation of std."), v_owner);
(void)v_message;
(t_146 = sl_source_span(v_self, sl_NodeId(v_node)), sl_report(v_self, t_146, SL_BYTES("private_native"), v_message, SL_BYTES(""), SL_BYTES(""), v_name, ((size_t)0)));
}
}
}
}
static void sl_parse_source(Compiler * v_self, Bytes v_src) {
(void)v_self;
(void)v_src;
size_t t_19;
size_t t_60;
{
{
Bytes value = v_src;
v_self->f_input = value;
}
if (t_19 = (v_self->f_modules).len, (t_19==((size_t)0))) {
{
{
Bytes value = v_src;
v_self->f_diag_source = value;
}
}
} else {
sl_select_source(v_self, (v_self->f_current_file).f_raw);
}
size_t v_start = sl_utf8_error(v_src);
(void)v_start;
if (v_start<v_src.len) {
{
(t_60 = sl_utf8_bad_end(v_src), sl_syntax_issue(v_self, SL_BYTES("lexical"), v_start, t_60, SL_BYTES("invalid UTF-8")));
}
}
slop_vec_reset(&v_self->f_stack);
sl_parse_input(v_self);
}
}
static void sl_parse_stdin_unit(Compiler * v_self) {
(void)v_self;
{
if ((!(v_self->f_config).f_session)) {
{
{
Bytes value = sl_input_bytes();
v_self->f_source = value;
}
}
}
sl_parse_source(v_self, v_self->f_source);
if (((!(v_self->f_config).f_tree) && (!(v_self->f_config).f_spans))) {
{
sl_no_imports(v_self);
}
}
}
}
static void sl_no_imports(Compiler * v_self) {
(void)v_self;
{
size_t v_program = sl_root(v_self);
(void)v_program;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_item = sl_child(v_self, v_program, v_i);
(void)v_item;
if (sl_is_kind(v_self, v_item, sl_KUse())) {
{
sl_module_issue(v_self, v_item, SL_BYTES("use_requires_file"), SL_BYTES("use requires --file"));
}
}
}}
}
}
static Bytes sl_entry_directory(Bytes v_entry) {
(void)v_entry;
size_t v_slash = sl_rfind_byte(v_entry, v_entry.len, ((size_t)47));
(void)v_slash;
return sl_real_path(((v_slash==v_entry.len) ? SL_BYTES(".") : ((v_slash==((size_t)0)) ? SL_BYTES("/") : slice(v_entry, ((size_t)0), v_slash))));
}
static Bytes sl_root_child(Bytes v_dir, Bytes v_name) {
(void)v_dir;
(void)v_name;
Bytes t_22;
return (t_22 = (equal(v_dir, SL_BYTES("/")) ? v_dir : sl_join_bytes(v_dir, SL_BYTES("/"))), sl_join_bytes(t_22, v_name));
}
static Bytes sl_standard_directory(const Compiler * v_self) {
(void)v_self;
Bytes t_65;
size_t t_61;
Bytes t_77;
Bytes v_chosen = (v_self->f_config).f_std_root;
(void)v_chosen;
Bytes v_dir = SL_BYTES("");
(void)v_dir;
if (!equal(v_chosen, SL_BYTES(""))) {
{
v_dir = sl_real_path(v_chosen);
}
} else {
{
Bytes v_exe = sl_real_path(SL_BYTES("/proc/self/exe"));
(void)v_exe;
if (!equal(v_exe, SL_BYTES(""))) {
{
Bytes v_base = sl_entry_directory(v_exe);
(void)v_base;
if (((v_base.len>=((size_t)6)) && (t_65 = (t_61 = sub(v_base.len, ((size_t)6)), slice(v_base, t_61, v_base.len)), equal(t_65, SL_BYTES("/build"))))) {
{
v_dir = sl_real_path((t_77 = sl_entry_directory(v_base), sl_root_child(t_77, SL_BYTES("std"))));
}
}
}
}
}
}
return ((!equal(v_dir, SL_BYTES("")) && sl_is_directory(v_dir)) ? v_dir : SL_BYTES(""));
}
static bool sl_standard_import(const Compiler * v_self, size_t v_item) {
(void)v_self;
(void)v_item;
size_t t_20;
Bytes t_32;
size_t v_path = sl_child(v_self, v_item, ((size_t)0));
(void)v_path;
return ((t_20 = sl_arity(v_self, v_path), (t_20>((size_t)1))) && (t_32 = sl_original(v_self, sl_child(v_self, v_path, ((size_t)0))), equal(t_32, SL_BYTES("std"))));
}
static void sl_read_module(Compiler * v_self, Bytes v_path, size_t v_site, bool v_standard) {
(void)v_self;
(void)v_path;
(void)v_site;
(void)v_standard;
size_t t_39;
size_t t_54;
size_t t_69;
size_t t_84;
size_t t_99;
Bytes t_188;
ty_NodeId t_192;
ty_FileId t_195;
Bytes t_225;
size_t t_267;
size_t t_290;
size_t t_299;
size_t t_322;
size_t t_318;
size_t t_344;
{
bool v_overlay = ((v_site==sl_usize_max()) && (v_self->f_config).f_overlay);
(void)v_overlay;
ty_SourceRead v_read = sl_checked_read(v_path, v_overlay);
(void)v_read;
if (t_39 = v_read.f_fault, (t_39==((size_t)1))) {
sl_module_issue(v_self, v_site, SL_BYTES("module_read"), SL_BYTES("cannot inspect module"));
} else {
if (t_54 = v_read.f_fault, (t_54==((size_t)2))) {
sl_module_issue(v_self, v_site, SL_BYTES("module_not_regular"), SL_BYTES("module must be a regular file"));
} else {
if (t_69 = v_read.f_fault, (t_69==((size_t)3))) {
sl_module_issue(v_self, v_site, SL_BYTES("module_read"), SL_BYTES("cannot open module"));
} else {
if (t_84 = v_read.f_fault, (t_84==((size_t)4))) {
sl_module_issue(v_self, v_site, SL_BYTES("module_read"), SL_BYTES("module changed while opening"));
} else {
if (t_99 = v_read.f_fault, (t_99==((size_t)5))) {
{
sl_module_issue(v_self, v_site, SL_BYTES("module_read"), SL_BYTES("cannot read module"));
}
}
}
}
}
}
size_t v_file = (v_self->f_modules).len;
(void)v_file;
Bytes v_prefix = ((v_file==((size_t)0)) ? ((v_self->f_config).f_query).f_add_import : SL_BYTES(""));
(void)v_prefix;
Bytes v_src = (!equal(v_prefix, SL_BYTES("")) ? sl_join_bytes(v_prefix, v_read.f_data) : ((!v_overlay) ? v_read.f_data : ((v_self->f_config).f_session ? v_self->f_source : sl_input_bytes())));
(void)v_src;
SL_VEC_PUSH(ty_SourceFile, &v_self->f_modules, ((t_188 = v_read.f_data, t_192 = sl_NodeId(((size_t)0)), t_195 = v_self->f_current_file, sl_SourceFile(v_path, v_src, t_188, t_192, t_195, ((size_t)0), false, ((size_t)0), v_standard))));
{
ty_FileId value = sl_FileId(v_file);
v_self->f_current_file = value;
}
if ((((v_file==((size_t)0)) && v_self->f_disk_enabled) && (t_225 = v_self->f_disk_prior, !equal(t_225, SL_BYTES(""))))) {
{
sl_disk_start(v_self, true);
}
}
if ((!v_self->f_disk_hit)) {
{
sl_parse_source(v_self, v_src);
if (!equal(v_prefix, SL_BYTES(""))) {
{
size_t v_count = sl_arity(v_self, sl_root(v_self));
(void)v_count;
size_t v_first = ((v_count==((size_t)0)) ? ((size_t)0) : (t_267 = sl_root(v_self), sl_child(v_self, t_267, ((size_t)0))));
(void)v_first;
if ((((((((v_count==((size_t)0)) || (!sl_is_kind(v_self, v_first, sl_KUse()))) || (t_290 = sl_source_start(v_self, v_first), (t_290!=((size_t)0)))) || (t_299 = sl_source_end(v_self, v_first), (t_299!=sub(v_prefix.len, ((size_t)1))))) || ((v_count>((size_t)1)) && (t_322 = sl_source_start(v_self, (t_318 = sl_root(v_self), sl_child(v_self, t_318, ((size_t)1)))), (t_322<v_prefix.len)))) || sl_contains(v_prefix, ((size_t)13))) || (t_344 = sl_find_byte(v_prefix, ((size_t)0), ((size_t)10)), (t_344!=sub(v_prefix.len, ((size_t)1)))))) {
{
sl_focus_error(v_self, SL_BYTES("invalid_import"), SL_BYTES("expected one import such as math.{mid}"));
}
}
}
}
{
size_t pos = v_file;
ty_NodeId value = sl_NodeId(sl_root(v_self));
SL_STATE_SLOT(ty_SourceFile, v_self->f_modules, pos).f_root = value;
}
}
}
}
}
static bool sl_under_root(Bytes v_dir, Bytes v_path) {
(void)v_dir;
(void)v_path;
uint8_t t_35;
return (sl_starts_with(v_path, ((size_t)0), v_dir) && (((v_dir.len==((size_t)1)) || (v_path.len==v_dir.len)) || (t_35 = at(v_path, v_dir.len), (t_35==((size_t)47)))));
}
static void sl_visit_module(Compiler * v_self, Bytes v_path, size_t v_item) {
(void)v_self;
(void)v_path;
(void)v_item;
Bytes t_149;
size_t t_159;
bool t_219;
{
size_t v_site = ((v_item==sl_usize_max()) ? v_item : sl_child(v_self, v_item, ((size_t)0)));
(void)v_site;
bool v_standard = ((v_item!=sl_usize_max()) && sl_standard_import(v_self, v_item));
(void)v_standard;
if ((((!v_standard) && (v_item!=sl_usize_max())) && (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (sl_module_of(v_self, v_item)))).f_standard)) {
{
sl_module_issue(v_self, v_site, SL_BYTES("standard_import"), SL_BYTES("standard library modules can only import std modules"));
}
}
if (equal(v_path, SL_BYTES(""))) {
{
sl_module_issue(v_self, v_site, SL_BYTES("module_not_found"), SL_BYTES("module not found"));
}
}
Bytes v_dir = (v_standard ? v_self->f_std_dir : v_self->f_root_dir);
(void)v_dir;
if ((!sl_under_root(v_dir, v_path))) {
{
if (v_standard) {
{
sl_module_issue(v_self, v_site, SL_BYTES("module_outside_root"), SL_BYTES("module is outside the standard library root"));
}
}
sl_module_issue(v_self, v_site, SL_BYTES("module_outside_root"), SL_BYTES("module is outside the source root"));
}
}
size_t v_file = ((size_t)0);
(void)v_file;
while (((v_file<(v_self->f_modules).len) && (t_149 = (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_path, !equal(t_149, v_path)))) {
size_t before = (t_159 = (v_self->f_modules).len, sub(t_159, v_file));
v_file = add(v_file, ((size_t)1));
require((t_159 = (v_self->f_modules).len, sub(t_159, v_file)) < before, "loop measure did not decrease");
}
if (v_file==(v_self->f_modules).len) {
sl_read_module(v_self, v_path, v_site, v_standard);
} else {
if (((v_item!=sl_usize_max()) && (v_file==sl_module_of(v_self, v_item)))) {
{
sl_module_issue(v_self, v_site, SL_BYTES("module_cycle"), SL_BYTES("a module cannot import itself"));
}
} else {
if (t_219 = (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_standard, (t_219!=v_standard)) {
{
sl_module_issue(v_self, v_site, SL_BYTES("module_alias"), SL_BYTES("a file cannot be both a project and a standard library module"));
}
}
}
}
if (v_item!=sl_usize_max()) {
{
{
size_t pos = v_item;
ty_NodeLink value = sl_ImportedFile(sl_FileId(v_file));
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_link = value;
}
}
}
}
}
static void sl_import_path(Compiler * v_self, size_t v_item, Buffer v_name) {
(void)v_self;
(void)v_item;
(void)v_name;
Bytes t_30;
uint8_t t_157;
{
size_t v_site = sl_child(v_self, v_item, ((size_t)0));
(void)v_site;
bool v_standard = sl_standard_import(v_self, v_item);
(void)v_standard;
if ((v_standard && (t_30 = v_self->f_std_dir, equal(t_30, SL_BYTES(""))))) {
{
{
Bytes value = sl_standard_directory(v_self);
v_self->f_std_dir = value;
}
}
}
Bytes v_dir = (v_standard ? v_self->f_std_dir : v_self->f_root_dir);
(void)v_dir;
size_t v_first = (v_standard ? ((size_t)1) : ((size_t)0));
(void)v_first;
sl_buf_clear(v_name);
if (equal(v_dir, SL_BYTES(""))) {
{
sl_module_issue(v_self, v_site, SL_BYTES("standard_root"), SL_BYTES("no standard library found, pass --std-root DIR"));
}
}
sl_buf_append(v_name, v_dir);
{
size_t v_i = v_first;
size_t stop = sl_arity(v_self, v_site);
for (; v_i < stop; ++v_i) {
Bytes v_part = sl_original(v_self, sl_child(v_self, v_site, v_i));
(void)v_part;
if ((((equal(v_part, SL_BYTES("")) || sl_contains(v_part, ((size_t)47))) || sl_contains(v_part, ((size_t)46))) || sl_contains(v_part, ((size_t)0)))) {
{
sl_module_issue(v_self, v_site, SL_BYTES("module_path"), SL_BYTES("invalid module path"));
}
}
if (((v_i>v_first) || (t_157 = at(v_dir, sub(v_dir.len, ((size_t)1))), (t_157!=((size_t)47))))) {
{
sl_buf_push(v_name, ((size_t)47));
}
}
sl_buf_append(v_name, v_part);
}}
sl_buf_append(v_name, SL_BYTES(".slop"));
}
}
static void sl_collect_declarations(Compiler * v_self) {
(void)v_self;
ty_NodeKind t_82;
size_t t_86;
size_t t_90;
{
{
ty_FileId value = sl_FileId(((size_t)0));
v_self->f_current_file = value;
}
sl_select_source(v_self, ((size_t)0));
slop_vec_reset(&v_self->f_stack);
{
size_t v_file = ((size_t)0);
size_t stop = (v_self->f_modules).len;
for (; v_file < stop; ++v_file) {
size_t v_unit = sl_module_root(v_self, v_file);
(void)v_unit;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_unit);
for (; v_i < stop; ++v_i) {
size_t v_item = sl_child(v_self, v_unit, v_i);
(void)v_item;
if ((!sl_is_kind(v_self, v_item, sl_KUse()))) {
{
SL_VEC_PUSH(ty_NodeId, &v_self->f_stack, (sl_NodeId(v_item)));
}
}
}}
}}
size_t v_entry = sl_module_root(v_self, ((size_t)0));
(void)v_entry;
(t_82 = sl_node_kind(v_self, v_entry), t_86 = sl_source_start(v_self, v_entry), t_90 = sl_source_end(v_self, v_entry), sl_append_node(v_self, t_82, t_86, t_90, (v_self->f_stack).len));
}
}
static void sl_load_entry(Compiler * v_self) {
(void)v_self;
Bytes t_59;
size_t t_67;
Bytes t_77;
size_t t_91;
Bytes t_103;
Bytes t_116;
size_t t_132;
Bytes t_152;
{
Bytes v_entry = (v_self->f_config).f_file;
(void)v_entry;
{
Bytes value = ((v_self->f_config).f_has_root ? (v_self->f_config).f_root : v_entry);
v_self->f_diag_path = value;
}
{
Bytes value = ((v_self->f_config).f_has_root ? sl_real_path((v_self->f_config).f_root) : sl_entry_directory(v_entry));
v_self->f_root_dir = value;
}
if (((!(v_self->f_config).f_has_root) && (t_59 = v_self->f_root_dir, equal(t_59, SL_BYTES(""))))) {
{
(t_67 = sl_usize_max(), sl_module_issue(v_self, t_67, SL_BYTES("module_not_found"), SL_BYTES("module not found")));
}
}
if (((t_77 = v_self->f_root_dir, equal(t_77, SL_BYTES(""))) || (!sl_is_directory(v_self->f_root_dir)))) {
{
(t_91 = sl_usize_max(), sl_module_issue(v_self, t_91, SL_BYTES("module_root"), SL_BYTES("invalid source root")));
}
}
if ((t_103 = (v_self->f_config).f_std_root, !equal(t_103, SL_BYTES("")))) {
{
{
Bytes value = sl_standard_directory(v_self);
v_self->f_std_dir = value;
}
if ((t_116 = v_self->f_std_dir, equal(t_116, SL_BYTES("")))) {
{
{
Bytes value = (v_self->f_config).f_std_root;
v_self->f_diag_path = value;
}
(t_132 = sl_usize_max(), sl_module_issue(v_self, t_132, SL_BYTES("standard_root"), SL_BYTES("invalid standard library root")));
}
}
}
}
{
Bytes value = v_entry;
v_self->f_diag_path = value;
}
(t_152 = sl_real_path(v_entry), sl_visit_module(v_self, t_152, sl_usize_max()));
}
}
static void sl_load_core_file(Compiler * v_self) {
(void)v_self;
Bytes t_32;
ty_ByteOffset t_36;
{
sl_load_entry(v_self);
sl_no_imports(v_self);
ty_SourceFile v_entry = SL_VEC_AT(ty_SourceFile, v_self->f_modules, (((size_t)0)));
(void)v_entry;
{
Bytes value = v_entry.f_source;
v_self->f_source = value;
}
SL_VEC_PUSH(ty_SourcePart, &v_self->f_parts, ((t_32 = v_entry.f_path, t_36 = sl_ByteOffset(((size_t)0)), sl_SourcePart(t_32, t_36, sl_ByteOffset((v_entry.f_source).len)))));
slop_vec_reset(&v_self->f_modules);
}
}
static void sl_load_imports(Compiler * v_self) {
(void)v_self;
size_t t_49;
size_t t_102;
size_t t_131;
size_t t_125;
Bytes t_159;
{
Buffer v_name = sl_buffer();
(void)v_name;
size_t v_fuel = sl_usize_max();
(void)v_fuel;
while ((!(SL_VEC_AT(ty_SourceFile, v_self->f_modules, (((size_t)0)))).f_complete)) {
size_t before = v_fuel;
v_fuel = sub(v_fuel, ((size_t)1));
size_t v_file = (v_self->f_current_file).f_raw;
(void)v_file;
ty_SourceFile v_unit = SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file));
(void)v_unit;
if (t_49 = v_unit.f_next, (t_49==sl_arity(v_self, (v_unit.f_root).f_raw))) {
{
{
size_t pos = v_file;
bool value = true;
SL_STATE_SLOT(ty_SourceFile, v_self->f_modules, pos).f_complete = value;
}
{
ty_FileId value = v_unit.f_parent;
v_self->f_current_file = value;
}
}
} else {
{
size_t v_i = v_unit.f_next;
(void)v_i;
{
size_t pos = v_file;
size_t value = add(v_i, ((size_t)1));
SL_STATE_SLOT(ty_SourceFile, v_self->f_modules, pos).f_next = value;
}
size_t v_item = (t_102 = (v_unit.f_root).f_raw, sl_child(v_self, t_102, v_i));
(void)v_item;
if (sl_is_kind(v_self, v_item, sl_KUse())) {
{
if (((v_i>((size_t)0)) && (!(t_131 = (t_125 = (v_unit.f_root).f_raw, sl_child(v_self, t_125, sub(v_i, ((size_t)1)))), sl_is_kind(v_self, t_131, sl_KUse()))))) {
{
sl_module_issue(v_self, v_item, SL_BYTES("use_order"), SL_BYTES("use must precede declarations"));
}
}
sl_import_path(v_self, v_item, v_name);
(t_159 = sl_real_path(sl_buf_bytes(v_name)), sl_visit_module(v_self, t_159, v_item));
}
}
}
}
require(v_fuel < before, "loop measure did not decrease");
}
sl_collect_declarations(v_self);
}
}
static size_t sl_code_offset(const Compiler * v_self) {
(void)v_self;
return ((v_self->f_config).f_module_map ? sl_buf_size(v_self->f_output) : ((size_t)0));
}
static void sl_code_preamble(Compiler * v_self) {
(void)v_self;
{
if ((v_self->f_config).f_module_map) {
{
{
size_t value = sl_code_offset(v_self);
v_self->f_code_prefix = value;
}
}
}
}
}
static void sl_code_complete(Compiler * v_self) {
(void)v_self;
{
if ((v_self->f_config).f_module_map) {
{
{
size_t value = sl_code_offset(v_self);
v_self->f_code_end = value;
}
}
}
}
}
static void sl_code_part(Compiler * v_self, size_t v_d, size_t v_start) {
(void)v_self;
(void)v_d;
(void)v_start;
ty_NodeId t_36;
ty_OutputOffset t_40;
{
if ((v_self->f_config).f_module_map) {
{
size_t v_end = sl_buf_size(v_self->f_output);
(void)v_end;
if (v_start<v_end) {
{
SL_VEC_PUSH(ty_Definition, &v_self->f_code_parts, ((t_36 = sl_NodeId(v_d), t_40 = sl_OutputOffset(v_start), sl_Definition(t_36, t_40, sl_OutputOffset(v_end)))));
}
}
}
}
}
}
static void sl_write_module_map(const Compiler * v_self, Buffer v_dst) {
(void)v_self;
(void)v_dst;
bool t_73;
size_t t_59;
bool t_147;
{
sl_driver_number(v_dst, SL_BYTES(",\"module_map\":{\"version\":1,\"prefix\":"), v_self->f_code_prefix);
sl_driver_number(v_dst, SL_BYTES(",\"end\":"), v_self->f_code_end);
size_t v_pos = v_self->f_code_prefix;
(void)v_pos;
sl_buf_append(v_dst, SL_BYTES(",\"parts\":["));
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_code_parts).len;
for (; v_i < stop; ++v_i) {
ty_Definition v_part = SL_VEC_AT(ty_Definition, v_self->f_code_parts, (v_i));
(void)v_part;
(t_73 = ((t_59 = (v_part.f_start).f_raw, (t_59==v_pos)) && (v_pos<(v_part.f_end).f_raw)), sl_ensure(t_73, SL_BYTES("noncontiguous module map")));
v_pos = (v_part.f_end).f_raw;
if (v_i!=((size_t)0)) {
{
sl_buf_append(v_dst, SL_BYTES(","));
}
}
sl_driver_number(v_dst, SL_BYTES("["), sl_module_of(v_self, (v_part.f_node).f_raw));
sl_driver_number(v_dst, SL_BYTES(","), (v_part.f_start).f_raw);
sl_driver_number(v_dst, SL_BYTES(","), (v_part.f_end).f_raw);
sl_buf_append(v_dst, SL_BYTES("]"));
}}
(t_147 = (v_pos==v_self->f_code_end), sl_ensure(t_147, SL_BYTES("incomplete module map")));
sl_buf_append(v_dst, SL_BYTES("]}"));
}
}
static void sl_mapped_program(Compiler * v_self) {
(void)v_self;
size_t t_18;
size_t t_93;
{
Bytes v_revision = sl_focus_revision(v_self);
(void)v_revision;
size_t v_program = sl_root(v_self);
(void)v_program;
size_t v_count = (t_18 = sl_arity(v_self, v_program), sub(t_18, sl_generic_count(v_self)));
(void)v_count;
sl_check_unit(v_self);
Buffer v_dst = sl_buffer();
(void)v_dst;
sl_buf_append(v_dst, SL_BYTES("{\"verification\":\"disabled\""));
sl_json_detail(v_dst, SL_BYTES("revision"), v_revision);
sl_json_detail(v_dst, SL_BYTES("target"), (sl_wasm_mode(v_self) ? SL_BYTES("wasm32-wasi") : SL_BYTES("native")));
sl_driver_number(v_dst, SL_BYTES(",\"usize_bits\":"), (sl_small_target(v_self) ? ((size_t)32) : ((size_t)64)));
sl_write_modules(v_self, v_dst, (v_self->f_config).f_proof_tree);
if ((v_self->f_config).f_proof_tree) {
{
sl_proof_types(v_self, v_dst, v_program, v_count, false);
if (t_93 = sl_generic_count(v_self), (t_93>((size_t)0))) {
{
sl_proof_types(v_self, v_dst, v_program, v_count, true);
}
}
sl_proof_definitions(v_self, v_dst, v_program, v_count);
}
}
sl_emit_program(v_self);
sl_write_module_map(v_self, v_dst);
sl_json_detail(v_dst, SL_BYTES("candidate_c"), sl_buf_bytes(v_self->f_output));
sl_buf_append(v_dst, SL_BYTES("}\n"));
sl_focus_current(v_self, SL_BYTES(""));
sl_buf_write(v_dst);
}
}
static ty_Lookahead sl_scan_one(Bytes v_src, size_t v_start, bool v_newline) {
(void)v_src;
(void)v_start;
(void)v_newline;
bool t_53;
bool t_78;
Token v_token = sl_next_token(v_src, v_start);
(void)v_token;
Bytes v_tag = sl_token_tag(v_token);
(void)v_tag;
size_t v_end = sl_token_end(v_token);
(void)v_end;
if (v_start==v_src.len) {
(t_53 = ((v_end==v_src.len) && equal(v_tag, SL_BYTES("Eof"))), sl_ensure(t_53, SL_BYTES("missing EOF")));
} else {
(t_78 = (((v_start<v_end) && (v_end<=v_src.len)) && !equal(v_tag, SL_BYTES("Eof"))), sl_ensure(t_78, SL_BYTES("invalid token span")));
}
return sl_Lookahead(v_start, v_tag, v_end, v_newline);
}
static ty_Lookahead sl_look(Bytes v_src, size_t v_start) {
(void)v_src;
(void)v_start;
Bytes t_20;
Bytes t_27;
Bytes t_35;
size_t t_54;
Bytes t_60;
ty_Lookahead v_t = sl_scan_one(v_src, v_start, false);
(void)v_t;
while ((((t_20 = v_t.f_kind, equal(t_20, SL_BYTES("Space"))) || (t_27 = v_t.f_kind, equal(t_27, SL_BYTES("Comment")))) || (t_35 = v_t.f_kind, equal(t_35, SL_BYTES("Newline"))))) {
size_t before = sub(v_src.len, v_t.f_start);
v_t = (t_54 = v_t.f_end, sl_scan_one(v_src, t_54, (v_t.f_newline || (t_60 = v_t.f_kind, equal(t_60, SL_BYTES("Newline"))))));
progress(v_src.len, before, v_t.f_start);
}
return v_t;
}
static void sl_set_current(Parser * v_self, ty_Lookahead v_t) {
(void)v_self;
(void)v_t;
Bytes t_17;
Bytes t_24;
Bytes t_32;
size_t t_43;
size_t t_46;
Bytes t_59;
{
{
ty_Lookahead value = v_t;
v_self->f_current = value;
}
if ((((t_17 = v_t.f_kind, equal(t_17, SL_BYTES("Invalid"))) || (t_24 = v_t.f_kind, equal(t_24, SL_BYTES("UnclosedString")))) || (t_32 = v_t.f_kind, equal(t_32, SL_BYTES("BadEscape"))))) {
{
(t_43 = v_t.f_start, t_46 = v_t.f_end, sl_token_failure(v_self, SL_BYTES("lexical"), t_43, t_46, v_t.f_kind));
}
}
{
ty_Lookahead value = (t_59 = v_self->f_input, sl_look(t_59, v_t.f_end));
v_self->f_following = value;
}
}
}
static void sl_start_parser(Parser * v_self) {
(void)v_self;
Bytes t_39;
bool t_66;
size_t t_51;
size_t t_61;
{
{
size_t value = ((size_t)0);
v_self->f_last_end = value;
}
{
size_t value = ((size_t)0);
v_self->f_events = value;
}
{
size_t value = ((size_t)0);
v_self->f_depth = value;
}
{
bool value = false;
v_self->f_wrapped = value;
}
{
Bytes value = SL_BYTES("");
v_self->f_last_node = value;
}
sl_set_current(v_self, (t_39 = v_self->f_input, sl_look(t_39, ((size_t)0))));
sl_parse(v_self);
(t_66 = ((t_51 = (v_self->f_current).f_start, (t_51==(v_self->f_input).len)) && (t_61 = v_self->f_events, (t_61==((size_t)1)))), sl_ensure(t_66, SL_BYTES("incomplete parse")));
}
}
static void sl_fail(Parser * v_self, Bytes v_expected) {
(void)v_self;
(void)v_expected;
size_t t_16;
size_t t_21;
(t_16 = (v_self->f_current).f_start, t_21 = (v_self->f_current).f_end, sl_token_failure(v_self, SL_BYTES("syntax"), t_16, t_21, v_expected));
}
static size_t sl_parser_limit(void) {
return ((size_t)512);
}
static void sl_enter(Parser * v_self) {
(void)v_self;
size_t t_11;
size_t t_18;
size_t t_30;
size_t t_35;
{
{
size_t value = (t_11 = v_self->f_depth, add(t_11, ((size_t)1)));
v_self->f_depth = value;
}
if (t_18 = v_self->f_depth, (t_18>sl_parser_limit())) {
{
(t_30 = (v_self->f_current).f_start, t_35 = (v_self->f_current).f_end, sl_token_failure(v_self, SL_BYTES("limit"), t_30, t_35, SL_BYTES("nesting")));
}
}
}
}
static void sl_leave(Parser * v_self) {
(void)v_self;
size_t t_11;
{
{
size_t value = (t_11 = v_self->f_depth, sub(t_11, ((size_t)1)));
v_self->f_depth = value;
}
}
}
static bool sl_at(const Parser * v_self, Bytes v_s) {
(void)v_self;
(void)v_s;
Bytes t_25;
size_t t_19;
Bytes v_src = v_self->f_input;
(void)v_src;
return (t_25 = (t_19 = (v_self->f_current).f_start, slice(v_src, t_19, (v_self->f_current).f_end)), equal(t_25, v_s));
}
static bool sl_follows(const Parser * v_self, ty_Lookahead v_t, Bytes v_s) {
(void)v_self;
(void)v_t;
(void)v_s;
Bytes t_32;
size_t t_28;
Bytes v_src = v_self->f_input;
(void)v_src;
return ((v_self->f_wrapped || (!v_t.f_newline)) && (t_32 = (t_28 = v_t.f_start, slice(v_src, t_28, v_t.f_end)), equal(t_32, v_s)));
}
static bool sl_ahead(const Parser * v_self, Bytes v_s) {
(void)v_self;
(void)v_s;
ty_Lookahead t_12;
return (t_12 = v_self->f_following, sl_follows(v_self, t_12, v_s));
}
static bool sl_after_brackets(const Parser * v_self, Bytes v_s) {
(void)v_self;
(void)v_s;
size_t t_79;
size_t t_75;
ty_Lookahead t_141;
Bytes v_src = v_self->f_input;
(void)v_src;
size_t v_depth = ((size_t)1);
(void)v_depth;
size_t v_i = (v_self->f_current).f_end;
(void)v_i;
while ((((v_depth>((size_t)0)) && (v_depth<=sl_parser_limit())) && (v_i<v_src.len))) {
size_t before = sub(v_src.len, v_i);
ty_Lookahead v_t = ((v_i==(v_self->f_current).f_end) ? v_self->f_following : sl_look(v_src, v_i));
(void)v_t;
if (t_79 = (t_75 = v_t.f_end, sub(t_75, v_t.f_start)), (t_79==((size_t)1))) {
{
uint8_t v_ch = at(v_src, v_t.f_start);
(void)v_ch;
if (sl_contains(SL_BYTES("["), v_ch)) {
{
v_depth = add(v_depth, ((size_t)1));
}
} else {
if (sl_contains(SL_BYTES("]"), v_ch)) {
{
v_depth = sub(v_depth, ((size_t)1));
}
}
}
}
}
v_i = v_t.f_end;
progress(v_src.len, before, v_i);
}
return ((v_depth==((size_t)0)) && (t_141 = sl_look(v_src, v_i), sl_follows(v_self, t_141, v_s)));
}
static bool sl_kind(const Parser * v_self, Bytes v_s) {
(void)v_self;
(void)v_s;
Bytes t_13;
return (t_13 = (v_self->f_current).f_kind, equal(t_13, v_s));
}
static bool sl_last_is(const Parser * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
Bytes t_11;
return (t_11 = v_self->f_last_node, equal(t_11, v_name));
}
static bool sl_line_break(const Parser * v_self) {
(void)v_self;
return ((!v_self->f_wrapped) && (v_self->f_current).f_newline);
}
static bool sl_wrapped(const Parser * v_self) {
(void)v_self;
return v_self->f_wrapped;
}
static void sl_set_wrap(Parser * v_self, bool v_value) {
(void)v_self;
(void)v_value;
{
{
bool value = v_value;
v_self->f_wrapped = value;
}
}
}
static size_t sl_remaining(const Parser * v_self) {
(void)v_self;
size_t t_10;
return (t_10 = (v_self->f_input).len, sub(t_10, (v_self->f_current).f_start));
}
static Mark sl_mark(const Parser * v_self) {
(void)v_self;
size_t t_11;
return (t_11 = (v_self->f_current).f_start, sl_make_mark(t_11, v_self->f_events));
}
static void sl_advance(Parser * v_self) {
(void)v_self;
bool t_18;
size_t t_11;
{
(t_18 = (t_11 = (v_self->f_current).f_start, (t_11<(v_self->f_input).len)), sl_ensure(t_18, SL_BYTES("advance past EOF")));
{
size_t value = (v_self->f_current).f_end;
v_self->f_last_end = value;
}
sl_set_current(v_self, v_self->f_following);
}
}
static void sl_record_node(Parser * v_self, Bytes v_event, Bytes v_name, size_t v_start, size_t v_end, size_t v_count) {
(void)v_self;
(void)v_event;
(void)v_name;
(void)v_start;
(void)v_end;
(void)v_count;
size_t t_72;
size_t t_69;
{
if ((v_self->f_config).f_tree) {
{
sl_print_bytes(v_event);
sl_write_num(v_start);
sl_print_bytes(SL_BYTES(" "));
sl_write_num(v_end);
sl_print_bytes(SL_BYTES(" "));
sl_write_num(v_count);
sl_print_bytes(SL_BYTES(" "));
sl_print_line(v_name);
}
} else {
sl_scan_into_tree(v_self, v_name, v_start, v_end, v_count);
}
{
size_t value = (t_72 = (t_69 = v_self->f_events, sub(t_69, v_count)), add(t_72, ((size_t)1)));
v_self->f_events = value;
}
{
Bytes value = v_name;
v_self->f_last_node = value;
}
}
}
static void sl_leaf(Parser * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
size_t t_18;
size_t t_23;
{
(t_18 = (v_self->f_current).f_start, t_23 = (v_self->f_current).f_end, sl_record_node(v_self, SL_BYTES("L "), v_name, t_18, t_23, ((size_t)0)));
sl_advance(v_self);
}
}
static void sl_finish(Parser * v_self, Mark v_m, Bytes v_name) {
(void)v_self;
(void)v_m;
(void)v_name;
bool t_31;
size_t t_38;
size_t t_61;
{
size_t v_start = sl_mark_start(v_m);
(void)v_start;
size_t v_count = sl_mark_count(v_m);
(void)v_count;
(t_31 = (v_count<=v_self->f_events), sl_ensure(t_31, SL_BYTES("invalid tree mark")));
size_t v_end = ((t_38 = v_self->f_last_end, (t_38<v_start)) ? v_start : v_self->f_last_end);
(void)v_end;
sl_record_node(v_self, SL_BYTES("N "), v_name, v_start, v_end, (t_61 = v_self->f_events, sub(t_61, v_count)));
}
}
static size_t sl_first_leaf(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_16;
size_t v_n = v_id;
(void)v_n;
while (t_16 = sl_arity(v_self, v_n), (t_16>((size_t)0))) {
size_t before = v_n;
v_n = sl_child(v_self, v_n, ((size_t)0));
require(v_n < before, "loop measure did not decrease");
}
return v_n;
}
static size_t sl_signature_end(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_15;
return sl_child(v_self, v_id, (t_15 = sl_arity(v_self, v_id), sub(t_15, ((size_t)2))));
}
static bool sl_same_declaration(const Compiler * v_self, const Compiler * v_prior, size_t v_id, size_t v_previous, bool v_signature) {
(void)v_self;
(void)v_prior;
(void)v_id;
(void)v_previous;
(void)v_signature;
size_t t_55;
bool t_65;
ty_NodeKind t_77;
bool t_86;
bool t_95;
size_t t_162;
Bytes t_182;
size_t t_177;
size_t t_191;
size_t t_204;
ty_NodeKind t_213;
size_t t_226;
size_t t_290;
size_t t_310;
size_t t_302;
size_t t_318;
size_t t_343;
size_t t_335;
size_t t_351;
ty_NodeKind t_364;
Bytes t_376;
size_t t_410;
size_t t_407;
size_t t_401;
size_t t_425;
size_t t_419;
size_t v_file = sl_module_of(v_self, v_id);
(void)v_file;
bool v_same = (v_file==sl_module_of(v_prior, v_previous));
(void)v_same;
ty_SyntaxNode v_p = SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_id));
(void)v_p;
ty_SyntaxNode v_q = SL_VEC_AT(ty_SyntaxNode, v_prior->f_nodes, (v_previous));
(void)v_q;
v_same = (((((v_same && (t_55 = v_p.f_count, (t_55==v_q.f_count))) && (t_65 = sl_is_public(v_self, v_id), (t_65==sl_is_public(v_prior, v_previous)))) && (t_77 = v_p.f_kind, (eq_NodeKind(t_77, v_q.f_kind)))) && (t_86 = v_p.f_restricted, (t_86==v_q.f_restricted))) && (t_95 = v_p.f_hidden, (t_95==v_q.f_hidden)));
if (v_same) {
{
Bytes v_src = sl_node_source(v_self, v_file);
(void)v_src;
Bytes v_before = sl_node_source(v_prior, v_file);
(void)v_before;
size_t v_first = sl_first_leaf(v_self, v_id);
(void)v_first;
size_t v_prev = sl_first_leaf(v_prior, v_previous);
(void)v_prev;
size_t v_last = (v_signature ? sl_signature_end(v_self, v_id) : v_id);
(void)v_last;
size_t v_past = (v_signature ? sl_signature_end(v_prior, v_previous) : v_previous);
(void)v_past;
v_same = ((t_162 = sub(v_last, v_first), (t_162==sub(v_past, v_prev))) && (t_182 = (t_177 = ((v_p.f_span).f_start).f_raw, slice(v_src, t_177, sl_source_end(v_self, v_last))), equal(t_182, (t_191 = ((v_q.f_span).f_start).f_raw, slice(v_before, t_191, sl_source_end(v_prior, v_past))))));
bool v_names = ((t_204 = sl_module_count(v_self), (t_204>((size_t)0))) && (v_signature || (t_213 = v_p.f_kind, (!eq_NodeKind(t_213, sl_KFunction())))));
(void)v_names;
size_t v_count = (t_226 = sub(v_last, v_first), add(t_226, ((size_t)1)));
(void)v_count;
size_t v_i = ((size_t)0);
(void)v_i;
while ((v_same && (v_i<v_count))) {
size_t before = sub(v_count, v_i);
sl_check_node(v_self, add(v_first, v_i));
sl_check_node(v_prior, add(v_prev, v_i));
ty_SyntaxNode v_x = SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (add(v_first, v_i)));
(void)v_x;
ty_SyntaxNode v_y = SL_VEC_AT(ty_SyntaxNode, v_prior->f_nodes, (add(v_prev, v_i)));
(void)v_y;
v_same = (((((t_290 = v_x.f_count, (t_290==v_y.f_count)) && (t_310 = (t_302 = ((v_x.f_span).f_start).f_raw, sub(t_302, ((v_p.f_span).f_start).f_raw)), (t_310==(t_318 = ((v_y.f_span).f_start).f_raw, sub(t_318, ((v_q.f_span).f_start).f_raw))))) && (t_343 = (t_335 = ((v_x.f_span).f_end).f_raw, sub(t_335, ((v_p.f_span).f_start).f_raw)), (t_343==(t_351 = ((v_y.f_span).f_end).f_raw, sub(t_351, ((v_q.f_span).f_start).f_raw))))) && (t_364 = v_x.f_kind, (eq_NodeKind(t_364, v_y.f_kind)))) && ((!v_names) || (t_376 = v_x.f_qualified, equal(t_376, v_y.f_qualified))));
{
size_t v_j = ((size_t)0);
size_t stop = v_x.f_count;
for (; v_j < stop; ++v_j) {
v_same = (v_same && (t_410 = (t_407 = (SL_VEC_AT(ty_NodeId, v_self->f_children, ((t_401 = (v_x.f_first).f_raw, add(t_401, v_j))))).f_raw, sub(t_407, v_first)), (t_410==(t_425 = (SL_VEC_AT(ty_NodeId, v_prior->f_children, ((t_419 = (v_y.f_first).f_raw, add(t_419, v_j))))).f_raw, sub(t_425, v_prev)))));
}}
v_i = add(v_i, ((size_t)1));
progress(v_count, before, v_i);
}
}
}
return v_same;
}
static bool sl_same_imports(const Compiler * v_self, const Compiler * v_prior) {
(void)v_self;
(void)v_prior;
size_t t_11;
Bytes t_20;
Bytes t_29;
size_t t_51;
Bytes t_83;
bool t_91;
size_t t_137;
size_t t_150;
size_t t_181;
bool v_same = (((t_11 = sl_module_count(v_self), (t_11==sl_module_count(v_prior))) && (t_20 = v_self->f_root_dir, equal(t_20, v_prior->f_root_dir))) && (t_29 = v_self->f_std_dir, equal(t_29, v_prior->f_std_dir)));
(void)v_same;
size_t v_file = ((size_t)0);
(void)v_file;
while ((v_same && (v_file<sl_module_count(v_self)))) {
size_t before = (t_51 = sl_module_count(v_self), sub(t_51, v_file));
ty_SourceFile v_m = SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file));
(void)v_m;
ty_SourceFile v_p = SL_VEC_AT(ty_SourceFile, v_prior->f_modules, (v_file));
(void)v_p;
size_t v_count = sl_arity(v_self, (v_m.f_root).f_raw);
(void)v_count;
v_same = (((t_83 = v_m.f_path, equal(t_83, v_p.f_path)) && (t_91 = v_m.f_standard, (t_91==v_p.f_standard))) && (v_count==sl_arity(v_prior, (v_p.f_root).f_raw)));
size_t v_i = ((size_t)0);
(void)v_i;
while ((v_same && (v_i<v_count))) {
size_t before = sub(v_count, v_i);
size_t v_id = (t_137 = (v_m.f_root).f_raw, sl_child(v_self, t_137, v_i));
(void)v_id;
size_t v_previous = (t_150 = (v_p.f_root).f_raw, sl_child(v_prior, t_150, v_i));
(void)v_previous;
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
v_same = ((eq_NodeKind(v_k, sl_node_kind(v_prior, v_previous))) && ((!eq_NodeKind(v_k, sl_KUse())) || ((t_181 = sl_use_target(v_self, v_id), (t_181==sl_use_target(v_prior, v_previous))) && sl_same_declaration(v_self, v_prior, v_id, v_previous, false))));
v_i = add(v_i, ((size_t)1));
progress(v_count, before, v_i);
}
v_file = add(v_file, ((size_t)1));
require((t_51 = sl_module_count(v_self), sub(t_51, v_file)) < before, "loop measure did not decrease");
}
return v_same;
}
static bool sl_template_signature(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
return ((!sl_compiler_mode(v_self)) && sl_is_kind(v_self, v_d, sl_KFunction()));
}
static bool sl_same_headers(const Compiler * v_self, const Compiler * v_prior) {
(void)v_self;
(void)v_prior;
size_t t_11;
size_t t_20;
size_t t_42;
size_t t_63;
size_t t_104;
size_t t_129;
bool v_same = ((t_11 = sl_generic_count(v_self), (t_11==sl_generic_count(v_prior))) && (t_20 = v_self->f_header_count, (t_20==v_prior->f_header_count)));
(void)v_same;
size_t v_i = ((size_t)0);
(void)v_i;
while ((v_same && (v_i<sl_generic_count(v_self)))) {
size_t before = (t_42 = sl_generic_count(v_self), sub(t_42, v_i));
size_t v_d = sl_generic_at(v_self, v_i);
(void)v_d;
v_same = (t_63 = sl_generic_at(v_prior, v_i), sl_same_declaration(v_self, v_prior, v_d, t_63, sl_template_signature(v_self, v_d)));
v_i = add(v_i, ((size_t)1));
require((t_42 = sl_generic_count(v_self), sub(t_42, v_i)) < before, "loop measure did not decrease");
}
size_t v_program = sl_root(v_self);
(void)v_program;
size_t v_base = sl_root(v_prior);
(void)v_base;
v_i = ((size_t)0);
while ((v_same && (v_i<v_self->f_header_count))) {
size_t before = (t_104 = v_self->f_header_count, sub(t_104, v_i));
size_t v_id = sl_child(v_self, v_program, v_i);
(void)v_id;
v_same = (t_129 = sl_child(v_prior, v_base, v_i), sl_same_declaration(v_self, v_prior, v_id, t_129, sl_is_kind(v_self, v_id, sl_KFunction())));
v_i = add(v_i, ((size_t)1));
require((t_104 = v_self->f_header_count, sub(t_104, v_i)) < before, "loop measure did not decrease");
}
return v_same;
}
static bool sl_plain_call(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
{
ty_NodeFact t_39 = sl_node_fact(v_self, v_n);
switch (t_39.tag) {
case 1: {
return true;
}
case 3: {
size_t v_id = t_39.data.p_NumberFact;
(void)v_id;
return true;
}
case 2: {
ty_Type v_t = t_39.data.p_HasType;
(void)v_t;
return false;
}
case 4: {
return false;
}
case 5: {
return false;
}
case 6: {
return false;
}
case 7: {
return false;
}
case 8: {
return false;
}
default: abort();
}}
}
static bool sl_needs_binding_pass(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_13;
size_t t_39;
size_t t_67;
Bytes t_116;
size_t v_j = (t_13 = sl_signature_end(v_self, v_id), add(t_13, ((size_t)1)));
(void)v_j;
bool v_needed = false;
(void)v_needed;
while (((!v_needed) && (v_j<v_id))) {
size_t before = sub(v_id, v_j);
if (((t_39 = sl_template_of(v_self, v_j), (t_39!=((size_t)0))) || sl_fallible_integer(v_self, v_j))) {
{
v_needed = true;
}
} else {
if (sl_is_kind(v_self, v_j, sl_KVariable())) {
{
v_needed = (t_67 = sl_number_of(v_self, sl_child(v_self, v_j, ((size_t)0))), (t_67!=((size_t)0)));
}
} else {
if (sl_is_kind(v_self, v_j, sl_KCall())) {
{
size_t v_name = sl_child(v_self, v_j, ((size_t)0));
(void)v_name;
size_t v_target = sl_number_of(v_self, v_name);
(void)v_target;
v_needed = ((!sl_plain_call(v_self, v_name)) || ((v_target!=((size_t)0)) && ((!sl_is_kind(v_self, v_target, sl_KFunction())) || (t_116 = sl_text(v_self, v_name), !equal(t_116, sl_spelling(v_self, v_target, ((size_t)0)))))));
}
}
}
}
v_j = add(v_j, ((size_t)1));
progress(v_id, before, v_j);
}
return v_needed;
}
static void sl_reuse_definitions(Compiler * v_self) {
(void)v_self;
size_t t_23;
bool t_112;
ty_NodeId t_105;
bool t_167;
size_t t_160;
size_t t_182;
size_t t_195;
size_t t_204;
bool t_314;
size_t t_303;
{
const Compiler * v_prior = sl_baseline();
(void)v_prior;
size_t v_program = sl_root(v_self);
(void)v_program;
size_t v_base = sl_root(v_prior);
(void)v_base;
bool v_discovered = (t_23 = v_prior->f_header_count, (t_23!=sl_arity(v_prior, v_base)));
(void)v_discovered;
Bytes v_output = v_prior->f_saved_output;
(void)v_output;
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_nodes).len;
for (; v_i < stop; ++v_i) {
SL_VEC_PUSH(Bytes, &v_self->f_cache, (SL_BYTES("")));
}}
size_t v_k = ((size_t)0);
(void)v_k;
{
size_t v_i = ((size_t)0);
size_t stop = v_self->f_header_count;
for (; v_i < stop; ++v_i) {
size_t v_id = sl_child(v_self, v_program, v_i);
(void)v_id;
if (sl_is_kind(v_self, v_id, sl_KFunction())) {
{
size_t v_previous = sl_child(v_prior, v_base, v_i);
(void)v_previous;
(t_112 = ((v_k<(v_prior->f_definitions).len) && (t_105 = (SL_VEC_AT(ty_Definition, v_prior->f_definitions, (v_k))).f_node, (eq_NodeId(t_105, sl_NodeId(v_previous))))), sl_ensure(t_112, SL_BYTES("mismatched base definitions")));
ty_Definition v_def = SL_VEC_AT(ty_Definition, v_prior->f_definitions, (v_k));
(void)v_def;
v_k = SL_NEXT_PROVEN(v_k, ((size_t)1));
if ((sl_same_declaration(v_self, v_prior, v_id, v_previous, false) && ((sl_compiler_mode(v_self) && (!v_discovered)) || (!sl_needs_binding_pass(v_prior, v_previous))))) {
{
(t_167 = (t_160 = (v_def.f_start).f_raw, (t_160<(v_def.f_end).f_raw)), sl_ensure(t_167, SL_BYTES("empty definition in checked base")));
SL_VEC_SET(Bytes, &v_self->f_cache, (v_id), ((t_182 = (v_def.f_start).f_raw, slice(v_output, t_182, (v_def.f_end).f_raw))));
{
size_t value = (t_195 = v_self->f_reused, add(t_195, ((size_t)1)));
v_self->f_reused = value;
}
{
size_t v_j = (t_204 = sl_signature_end(v_self, v_id), add(t_204, ((size_t)1)));
size_t stop = v_id;
for (; v_j < stop; ++v_j) {
size_t v_prev_node = sub(v_previous, sub(v_id, v_j));
(void)v_prev_node;
if (sl_is_kind(v_prior, v_prev_node, sl_KCompare())) {
{
ty_Type v_t = sl_inferred_type(v_prior, sl_child(v_prior, v_prev_node, ((size_t)0)));
(void)v_t;
if ((!sl_scalar(v_self, v_t))) {
{
sl_require_equality(v_self, v_t, v_id);
}
}
}
}
if (sl_compiler_mode(v_self)) {
{
{
size_t pos = v_j;
bool value = true;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_sealed = value;
}
}
}
}}
}
}
}
}
}}
{
size_t v_i = v_k;
size_t stop = (v_prior->f_definitions).len;
for (; v_i < stop; ++v_i) {
size_t v_id = ((SL_VEC_AT(ty_Definition, v_prior->f_definitions, (v_i))).f_node).f_raw;
(void)v_id;
(t_314 = ((t_303 = sl_template_of(v_prior, v_id), (t_303!=((size_t)0))) || sl_lambda_function(v_prior, v_id)), sl_ensure(t_314, SL_BYTES("unmatched base definition")));
}}
}
}
static void sl_prepare_bodies(Compiler * v_self, size_t v_program) {
(void)v_self;
(void)v_program;
ty_Type t_30;
{
if ((!sl_compiler_mode(v_self))) {
{
sl_check_pending_copy(v_self);
}
}
if (((!sl_core_mode(v_self)) && ((!((v_self->f_config).f_query).f_proof) || (t_30 = sl_return_type(v_self, SL_BYTES("main")), (!eq_Type(t_30, sl_TUnknown())))))) {
{
sl_entry_point(v_self, v_program);
}
}
if (v_self->f_disk_enabled) {
sl_disk_reuse(v_self);
} else {
sl_begin_reuse(v_self);
}
}
}
static void sl_begin_reuse(Compiler * v_self) {
(void)v_self;
size_t t_32;
size_t t_40;
size_t t_47;
size_t t_55;
bool t_104;
bool t_65;
size_t t_99;
if ((v_self->f_config).f_session) {
{
{
size_t value = sl_arity(v_self, sl_root(v_self));
v_self->f_header_count = value;
}
const Compiler * v_prior = sl_baseline();
(void)v_prior;
if ((v_prior->f_config).f_session) {
{
bool v_files = (sl_compiler_mode(v_self) ? ((t_32 = sl_module_count(v_self), (t_32==((size_t)0))) && (t_40 = sl_module_count(v_prior), (t_40==((size_t)0)))) : ((t_47 = sl_module_count(v_self), (t_47>((size_t)0))) && (t_55 = sl_module_count(v_prior), (t_55>((size_t)0)))));
(void)v_files;
(t_104 = (((((((t_65 = sl_compiler_mode(v_self), (t_65==sl_compiler_mode(v_prior))) && v_files) && (!sl_wasm_mode(v_self))) && (!sl_wasm_mode(v_prior))) && (!sl_index_mode(v_self))) && (!sl_index_mode(v_prior))) && (t_99 = (v_self->f_cache).len, (t_99==((size_t)0)))), sl_ensure(t_104, SL_BYTES("invalid recheck context")));
if (((sl_compiler_mode(v_self) || sl_same_imports(v_self, v_prior)) && sl_same_headers(v_self, v_prior))) {
{
sl_reuse_definitions(v_self);
}
}
}
}
}
}
}
static Bytes sl_cached(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
if (v_id<(v_self->f_cache).len) {
{
sl_check_node(v_self, v_id);
}
}
return ((v_id<(v_self->f_cache).len) ? SL_VEC_AT(Bytes, v_self->f_cache, (v_id)) : SL_BYTES(""));
}
static ty_CallEdges sl_call_edges(size_t v_n) {
(void)v_n;
Words t_10;
Words t_14;
return (t_10 = sl_words(v_n), t_14 = sl_words(((size_t)1)), sl_CallEdges(t_10, t_14, sl_words(((size_t)1))));
}
static void sl_add_edge(ty_CallEdges v_graph, size_t v_from, size_t v_to) {
(void)v_graph;
(void)v_from;
(void)v_to;
Words t_13;
Words t_17;
Words t_25;
Words t_32;
size_t t_39;
{
(t_13 = v_graph.f_links, sl_word_push(t_13, (t_17 = v_graph.f_heads, sl_word_get(t_17, v_from))));
(t_25 = v_graph.f_targets, sl_word_push(t_25, v_to));
(t_32 = v_graph.f_heads, sl_word_set(t_32, v_from, (t_39 = sl_word_len(v_graph.f_targets), sub(t_39, ((size_t)1)))));
}
}
static void sl_finish_order(ty_CallEdges v_graph, Words v_seen, Words v_stack, Words v_order, size_t v_start) {
(void)v_graph;
(void)v_seen;
(void)v_stack;
(void)v_order;
(void)v_start;
size_t t_37;
size_t t_33;
size_t t_45;
size_t t_66;
Words t_76;
Words t_98;
Words t_104;
Words t_113;
size_t t_123;
{
sl_word_push(v_stack, v_start);
sl_word_set(v_seen, v_start, ((size_t)1));
size_t v_fuel = (t_37 = (t_33 = sl_word_len(v_graph.f_targets), sl_mul(t_33, ((size_t)2))), add(t_37, ((size_t)1)));
(void)v_fuel;
while (t_45 = sl_word_len(v_stack), (t_45>((size_t)0))) {
size_t before = v_fuel;
v_fuel = sub(v_fuel, ((size_t)1));
size_t v_v = sl_word_get(v_stack, (t_66 = sl_word_len(v_stack), sub(t_66, ((size_t)1))));
(void)v_v;
size_t v_edge = (t_76 = v_graph.f_heads, sl_word_get(t_76, v_v));
(void)v_edge;
if (v_edge==((size_t)0)) {
sl_word_push(v_order, sl_word_pop(v_stack));
} else {
{
(t_98 = v_graph.f_heads, sl_word_set(t_98, v_v, (t_104 = v_graph.f_links, sl_word_get(t_104, v_edge))));
size_t v_w = (t_113 = v_graph.f_targets, sl_word_get(t_113, v_edge));
(void)v_w;
if (t_123 = sl_word_get(v_seen, v_w), (t_123==((size_t)0))) {
{
sl_word_set(v_seen, v_w, ((size_t)1));
sl_word_push(v_stack, v_w);
}
}
}
}
require(v_fuel < before, "loop measure did not decrease");
}
}
}
static ty_CallEdges sl_copy_heads(ty_CallEdges v_graph) {
(void)v_graph;
Words t_30;
Words t_41;
Words v_heads = sl_words(sl_word_len(v_graph.f_heads));
(void)v_heads;
{
size_t v_i = ((size_t)0);
size_t stop = sl_word_len(v_heads);
for (; v_i < stop; ++v_i) {
sl_word_set(v_heads, v_i, (t_30 = v_graph.f_heads, sl_word_get(t_30, v_i)));
}}
return (t_41 = v_graph.f_links, sl_CallEdges(v_heads, t_41, v_graph.f_targets));
}
static void sl_mark_cycles(ty_CallEdges v_graph, ty_CallEdges v_reverse, Words v_guarded) {
(void)v_graph;
(void)v_reverse;
(void)v_guarded;
size_t t_44;
size_t t_79;
size_t t_99;
size_t t_125;
size_t t_145;
{
size_t v_n = sl_word_len(v_guarded);
(void)v_n;
Words v_seen = sl_words(v_n);
(void)v_seen;
Words v_stack = sl_words(((size_t)0));
(void)v_stack;
Words v_order = sl_words(((size_t)0));
(void)v_order;
{
size_t v_i = ((size_t)1);
size_t stop = v_n;
for (; v_i < stop; ++v_i) {
if (t_44 = sl_word_get(v_seen, v_i), (t_44==((size_t)0))) {
{
sl_finish_order(v_graph, v_seen, v_stack, v_order, v_i);
}
}
}}
Words v_marked = sl_words(v_n);
(void)v_marked;
Words v_component = sl_words(((size_t)0));
(void)v_component;
while (t_79 = sl_word_len(v_order), (t_79>((size_t)0))) {
size_t before = sl_word_len(v_order);
size_t v_id = sl_word_pop(v_order);
(void)v_id;
if (t_99 = sl_word_get(v_marked, v_id), (t_99==((size_t)0))) {
{
sl_word_truncate(v_component, ((size_t)0));
sl_finish_order(v_reverse, v_marked, v_stack, v_component, v_id);
if (t_125 = sl_word_len(v_component), (t_125>((size_t)1))) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_word_len(v_component);
for (; v_i < stop; ++v_i) {
(t_145 = sl_word_get(v_component, v_i), sl_word_set(v_guarded, t_145, ((size_t)1)));
}}
}
}
}
}
require(sl_word_len(v_order) < before, "loop measure did not decrease");
}
}
}
static void sl_connect_providers(const Compiler * v_self, size_t v_file, Words v_indices, ty_CallEdges v_graph, ty_CallEdges v_reverse) {
(void)v_self;
(void)v_file;
(void)v_indices;
(void)v_graph;
(void)v_reverse;
size_t t_41;
size_t t_56;
bool t_111;
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_file, v_i);
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
{
size_t v_j = (t_41 = sl_signature_end(v_self, v_d), add(t_41, ((size_t)1)));
size_t stop = v_d;
for (; v_j < stop; ++v_j) {
if ((sl_is_kind(v_self, v_j, sl_KVariable()) && (t_56 = sl_checked_node(v_self, v_j), (t_56==v_j)))) {
{
size_t v_target = sl_number_of(v_self, sl_child(v_self, v_j, ((size_t)0)));
(void)v_target;
if (v_target!=((size_t)0)) {
{
size_t v_from = sl_word_get(v_indices, sl_callback_id(v_self, sl_inferred_type(v_self, v_j)));
(void)v_from;
size_t v_to = sl_word_get(v_indices, v_target);
(void)v_to;
(t_111 = ((v_from!=((size_t)0)) && (v_to!=((size_t)0))), sl_ensure(t_111, SL_BYTES("missing callback provider")));
sl_add_edge(v_graph, v_from, v_to);
sl_add_edge(v_reverse, v_to, v_from);
}
}
}
}
}}
}
}
}}
}
}
static Words sl_recursive_functions(const Compiler * v_self, size_t v_file, bool v_closed) {
(void)v_self;
(void)v_file;
(void)v_closed;
size_t t_16;
size_t t_123;
size_t t_138;
ty_CallEdges t_253;
ty_CallEdges t_257;
size_t t_295;
size_t t_305;
size_t v_n = (t_16 = sl_arity(v_self, v_file), add(t_16, ((size_t)1)));
(void)v_n;
Words v_indices = sl_words((v_self->f_nodes).len);
(void)v_indices;
ty_CallEdges v_graph = sl_call_edges(v_n);
(void)v_graph;
ty_CallEdges v_reverse = sl_call_edges(v_n);
(void)v_reverse;
Words v_guarded = sl_words(v_n);
(void)v_guarded;
Words v_invokes = sl_words(v_n);
(void)v_invokes;
bool v_indirect = false;
(void)v_indirect;
{
size_t v_i = ((size_t)1);
size_t stop = v_n;
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_file, sub(v_i, ((size_t)1)));
(void)v_d;
if ((sl_is_kind(v_self, v_d, sl_KFunction()) || sl_is_kind(v_self, v_d, sl_KCallback()))) {
{
sl_word_set(v_indices, v_d, v_i);
}
}
}}
{
size_t v_i = ((size_t)1);
size_t stop = v_n;
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_file, sub(v_i, ((size_t)1)));
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
{
size_t v_j = (t_123 = sl_signature_end(v_self, v_d), add(t_123, ((size_t)1)));
size_t stop = v_d;
for (; v_j < stop; ++v_j) {
if ((sl_is_kind(v_self, v_j, sl_KCall()) && (t_138 = sl_checked_node(v_self, v_j), (t_138==v_j)))) {
{
size_t v_target = sl_number_of(v_self, sl_child(v_self, v_j, ((size_t)0)));
(void)v_target;
if (v_target!=((size_t)0)) {
{
size_t v_next = sl_word_get(v_indices, v_target);
(void)v_next;
if (sl_is_kind(v_self, v_target, sl_KCallback())) {
{
if ((!v_closed)) {
sl_word_set(v_guarded, v_i, ((size_t)1));
} else {
{
v_indirect = true;
sl_word_set(v_invokes, v_i, ((size_t)1));
}
}
}
}
if (v_next==v_i) {
sl_word_set(v_guarded, v_i, ((size_t)1));
} else {
if (v_next!=((size_t)0)) {
{
sl_add_edge(v_graph, v_i, v_next);
sl_add_edge(v_reverse, v_next, v_i);
}
}
}
}
}
}
}
}}
}
}
}}
if (v_indirect) {
{
(t_253 = sl_copy_heads(v_graph), t_257 = sl_copy_heads(v_reverse), sl_mark_cycles(t_253, t_257, v_guarded));
sl_connect_providers(v_self, v_file, v_indices, v_graph, v_reverse);
Words v_cyclic = sl_words(v_n);
(void)v_cyclic;
sl_mark_cycles(v_graph, v_reverse, v_cyclic);
{
size_t v_i = ((size_t)1);
size_t stop = v_n;
for (; v_i < stop; ++v_i) {
if (((t_295 = sl_word_get(v_invokes, v_i), (t_295!=((size_t)0))) && (t_305 = sl_word_get(v_cyclic, v_i), (t_305!=((size_t)0))))) {
{
sl_word_set(v_guarded, v_i, ((size_t)1));
}
}
}}
}
} else {
sl_mark_cycles(v_graph, v_reverse, v_guarded);
}
return v_guarded;
}
static void sl_recursion_wrapper(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_56;
uint8_t t_104;
{
ty_Type v_result = sl_child_type(v_self, v_id, ((size_t)2));
(void)v_result;
size_t v_params = sl_child(v_self, v_id, ((size_t)1));
(void)v_params;
{
size_t v_i = ((size_t)0);
size_t stop = ((size_t)2);
for (; v_i < stop; ++v_i) {
sl_write(v_self, SL_BYTES("SL_LOCAL "));
sl_write_type(v_self, v_result);
sl_render(v_self, v_id, ((v_i==((size_t)0)) ? SL_BYTES(" slop_body_$0(") : SL_BYTES(" sl_$0(")));
if (t_56 = sl_arity(v_self, v_params), (t_56==((size_t)0))) {
{
sl_write(v_self, SL_BYTES("void"));
}
}
sl_forward_args(v_self, v_params, true);
sl_write(v_self, ((v_i==((size_t)0)) ? SL_BYTES(");\n") : SL_BYTES(") {\n")));
}}
Bytes v_name = sl_original(v_self, sl_child(v_self, v_id, ((size_t)0)));
(void)v_name;
sl_write(v_self, SL_BYTES("slop_stack_enter(\"recursion limit exceeded in "));
sl_write(v_self, ((t_104 = at(v_name, ((size_t)0)), (t_104==((size_t)124))) ? SL_BYTES("a lambda") : v_name));
sl_write(v_self, SL_BYTES("\");\n"));
if (!eq_Type(v_result, sl_TUnit())) {
{
sl_write_type(v_self, v_result);
sl_write(v_self, SL_BYTES(" value = "));
}
}
sl_render(v_self, v_id, SL_BYTES("slop_body_$0("));
sl_forward_args(v_self, v_params, false);
sl_write(v_self, SL_BYTES(");\nslop_stack_leave();\n"));
if (!eq_Type(v_result, sl_TUnit())) {
{
sl_write(v_self, SL_BYTES("return value;\n"));
}
}
sl_write(v_self, SL_BYTES("}\n"));
}
}
static void sl_forward_args(Compiler * v_self, size_t v_params, bool v_declare_types) {
(void)v_self;
(void)v_params;
(void)v_declare_types;
size_t t_33;
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_group = sl_child(v_self, v_params, v_i);
(void)v_group;
{
size_t v_j = ((size_t)0);
size_t stop = (t_33 = sl_arity(v_self, v_group), sub(t_33, ((size_t)1)));
for (; v_j < stop; ++v_j) {
if (((v_i!=((size_t)0)) || (v_j!=((size_t)0)))) {
{
sl_write(v_self, SL_BYTES(", "));
}
}
if (v_declare_types) {
{
sl_write_type(v_self, sl_param_type(v_self, v_group));
sl_write(v_self, (sl_is_kind(v_self, v_group, sl_KExclusive()) ? SL_BYTES(" *") : SL_BYTES(" ")));
}
}
sl_write(v_self, SL_BYTES("v_"));
sl_write(v_self, sl_spelling(v_self, v_group, v_j));
}}
}}
}
}
static void sl_emit_guards(Compiler * v_self, size_t v_file, bool v_closed) {
(void)v_self;
(void)v_file;
(void)v_closed;
size_t t_56;
{
Words v_guarded = sl_recursive_functions(v_self, v_file, v_closed);
(void)v_guarded;
bool v_header = false;
(void)v_header;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_file, v_i);
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
size_t v_start = sl_code_offset(v_self);
(void)v_start;
if (t_56 = sl_word_get(v_guarded, SL_NEXT_PROVEN(v_i, ((size_t)1))), (t_56==((size_t)0))) {
sl_render(v_self, v_d, SL_BYTES("#define slop_body_$0 sl_$0\n"));
} else {
{
if ((!v_header)) {
{
sl_write(v_self, SL_BYTES("#include \"recursion.h\"\n"));
v_header = true;
}
}
sl_recursion_wrapper(v_self, v_d);
}
}
sl_code_part(v_self, v_d, v_start);
}
}
}}
}
}
static bool sl_slot_result(const Compiler * v_self) {
(void)v_self;
return v_self->f_slot_result;
}
static void sl_set_slot_result(Compiler * v_self, bool v_on) {
(void)v_self;
(void)v_on;
{
{
bool value = v_on;
v_self->f_slot_result = value;
}
}
}
static bool sl_stream_consumer(const Compiler * v_self, size_t v_id, size_t v_params) {
(void)v_self;
(void)v_id;
(void)v_params;
size_t t_66;
Bytes t_119;
Bytes t_124;
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
Bytes v_name = sl_original(v_self, (sl_is_kind(v_self, v_site, sl_KTypeApply()) ? sl_child(v_self, v_site, ((size_t)0)) : v_site));
(void)v_name;
bool v_recognized = ((equal(v_name, SL_BYTES("try_fold")) || equal(v_name, SL_BYTES("try_fold_at"))) || equal(v_name, SL_BYTES("collect")));
(void)v_recognized;
size_t v_d = (v_recognized ? (t_66 = sl_module_of(v_self, v_id), sl_lookup(v_self, t_66, v_name, false)) : ((size_t)0));
(void)v_d;
size_t v_file = ((v_d==((size_t)0)) ? ((size_t)0) : sl_module_of(v_self, v_d));
(void)v_file;
return (((((v_file!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KFunction())) && (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_standard) && (t_119 = (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_path, equal(t_119, (t_124 = v_self->f_std_dir, sl_root_child(t_124, SL_BYTES("stream.slop")))))) && (!sl_callback_parameter(v_self, v_params, v_name)));
}
static void sl_fuse_filter(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_24;
size_t t_19;
bool t_51;
size_t t_46;
ty_NodeId t_160;
size_t t_198;
{
(t_24 = (sl_is_kind(v_self, v_id, sl_KCall()) && (t_19 = sl_arity(v_self, v_id), (t_19>((size_t)1)))), sl_ensure(t_24, SL_BYTES("expected a consumer call")));
size_t v_stage = sl_child(v_self, v_id, ((size_t)1));
(void)v_stage;
(t_51 = (sl_is_kind(v_self, v_stage, sl_KCall()) && (t_46 = sl_arity(v_self, v_stage), (t_46==((size_t)3)))), sl_ensure(t_51, SL_BYTES("expected a filter stage")));
size_t v_count = sl_arity(v_self, v_id);
(void)v_count;
size_t v_first = (v_self->f_children).len;
(void)v_first;
size_t v_head = sl_child(v_self, v_id, ((size_t)0));
(void)v_head;
size_t v_source = sl_child(v_self, v_stage, ((size_t)1));
(void)v_source;
size_t v_keep = sl_child(v_self, v_stage, ((size_t)2));
(void)v_keep;
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (sl_NodeId(v_head)));
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (sl_NodeId(v_source)));
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (sl_NodeId(v_keep)));
{
size_t v_i = ((size_t)2);
size_t stop = v_count;
for (; v_i < stop; ++v_i) {
size_t v_arg = sl_child(v_self, v_id, v_i);
(void)v_arg;
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (sl_NodeId(v_arg)));
}}
ty_ChildOffset v_saved = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_id))).f_first;
(void)v_saved;
SL_VEC_PUSH(ty_FilterSite, &v_self->f_filters, ((t_160 = sl_NodeId(v_id), sl_FilterSite(t_160, v_saved))));
{
size_t pos = v_id;
ty_ChildOffset value = sl_ChildOffset(v_first);
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_first = value;
}
{
size_t pos = v_id;
size_t value = add(v_count, ((size_t)1));
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_count = value;
}
(t_198 = sl_child(v_self, v_stage, ((size_t)0)), sl_rename_node(v_self, t_198, SL_BYTES("0S_filter")));
sl_rename_node(v_self, v_stage, sl_original(v_self, (sl_is_kind(v_self, v_head, sl_KTypeApply()) ? sl_child(v_self, v_head, ((size_t)0)) : v_head)));
}
}
static void sl_resolve_filter(Compiler * v_self, size_t v_id, size_t v_params) {
(void)v_self;
(void)v_id;
(void)v_params;
size_t t_59;
size_t t_55;
bool t_86;
bool t_100;
size_t t_96;
{
size_t v_stage = sl_child(v_self, v_id, ((size_t)1));
(void)v_stage;
size_t v_site = sl_child(v_self, v_stage, ((size_t)0));
(void)v_site;
Bytes v_name = sl_original(v_self, (sl_is_kind(v_self, v_site, sl_KTypeApply()) ? sl_child(v_self, v_site, ((size_t)0)) : v_site));
(void)v_name;
if ((((equal(v_name, SL_BYTES("filter")) && (t_59 = (t_55 = sl_module_of(v_self, v_id), sl_lookup(v_self, t_55, v_name, false)), (t_59==((size_t)0)))) && (!sl_callback_parameter(v_self, v_params, v_name))) && sl_stream_consumer(v_self, v_id, v_params))) {
{
(t_86 = sl_is_kind(v_self, v_site, sl_KName()), sl_need(v_self, t_86, v_site, SL_BYTES("specialize the stream consumer instead of filter")));
(t_100 = (t_96 = sl_arity(v_self, v_stage), (t_96==((size_t)3))), sl_need(v_self, t_100, v_stage, SL_BYTES("filter needs a vector and a predicate")));
sl_fuse_filter(v_self, v_id);
}
}
}
}
static void sl_restore_filters(Compiler * v_self) {
(void)v_self;
bool t_48;
{
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_filters).len;
for (; v_i < stop; ++v_i) {
ty_FilterSite v_run = SL_VEC_AT(ty_FilterSite, v_self->f_filters, (v_i));
(void)v_run;
size_t v_id = (v_run.f_call).f_raw;
(void)v_id;
size_t v_count = sl_arity(v_self, v_id);
(void)v_count;
(t_48 = (sl_is_kind(v_self, v_id, sl_KCall()) && (v_count>=((size_t)3))), sl_ensure(t_48, SL_BYTES("invalid filter expansion")));
{
size_t pos = v_id;
ty_ChildOffset value = v_run.f_first;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_first = value;
}
{
size_t pos = v_id;
size_t value = sub(v_count, ((size_t)1));
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_count = value;
}
}}
slop_vec_reset(&v_self->f_filters);
}
}
static void sl_index_declaration(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_d);
(void)v_k;
bool v_value = (eq_NodeKind(v_k, sl_KFunction()));
(void)v_value;
if (((((v_value || (eq_NodeKind(v_k, sl_KTags()))) || (eq_NodeKind(v_k, sl_KRecord()))) || (eq_NodeKind(v_k, sl_KCallback()))) || (eq_NodeKind(v_k, sl_KTypeApply())))) {
{
WordMap v_table = (v_value ? v_self->f_functions : v_self->f_types);
(void)v_table;
Bytes v_name = ((eq_NodeKind(v_k, sl_KTypeApply())) ? sl_text(v_self, v_d) : sl_spelling(v_self, v_d, ((size_t)0)));
(void)v_name;
if ((!sl_map_has(v_table, v_name))) {
{
sl_map_put(v_table, v_name, v_d);
}
}
}
}
}
}
static void sl_index_declarations(Compiler * v_self, size_t v_program) {
(void)v_self;
(void)v_program;
{
{
WordMap value = sl_word_map();
v_self->f_types = value;
}
{
WordMap value = sl_word_map();
v_self->f_functions = value;
}
{
size_t v_i = sl_first_declaration(v_self);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
sl_index_declaration(v_self, sl_child(v_self, v_program, v_i));
}}
{
bool value = true;
v_self->f_indexed = value;
}
}
}
static size_t sl_declaration_id(const Compiler * v_self, Bytes v_name, bool v_types) {
(void)v_self;
(void)v_name;
(void)v_types;
WordMap t_27;
WordMap t_34;
return ((!v_self->f_indexed) ? sl_scan_declarations(v_self, v_name, v_types) : (v_types ? (t_27 = v_self->f_types, sl_map_get(t_27, v_name)) : (t_34 = v_self->f_functions, sl_map_get(t_34, v_name))));
}
static void sl_declare(Compiler * v_self, Bytes v_name, Bytes v_result, bool v_receiver) {
(void)v_self;
(void)v_name;
(void)v_result;
(void)v_receiver;
ty_Type t_19;
(t_19 = sl_parse_type(v_result), sl_declare_function(v_self, v_name, t_19, v_receiver));
}
static void sl_parameter(Compiler * v_self, Bytes v_key) {
(void)v_self;
(void)v_key;
sl_add_parameter(v_self, sl_parse_type(v_key));
}
static void sl_declare_function(Compiler * v_self, Bytes v_name, ty_Type v_result, bool v_receiver) {
(void)v_self;
(void)v_name;
(void)v_result;
(void)v_receiver;
size_t t_26;
WordMap t_40;
{
SL_VEC_PUSH(ty_Signature, &v_self->f_signatures, ((t_26 = (v_self->f_parameters).len, sl_Signature(v_result, t_26, ((size_t)0), v_receiver, ((size_t)1023), SL_BYTES("")))));
(t_40 = v_self->f_signature_ids, sl_map_put(t_40, v_name, (v_self->f_signatures).len));
}
}
static void sl_add_parameter(Compiler * v_self, ty_Type v_ty) {
(void)v_self;
(void)v_ty;
bool t_18;
size_t t_14;
size_t t_27;
{
(t_18 = (t_14 = (v_self->f_signatures).len, (t_14>((size_t)0))), sl_ensure(t_18, SL_BYTES("no signature for parameter")));
size_t v_i = (t_27 = (v_self->f_signatures).len, sub(t_27, ((size_t)1)));
(void)v_i;
size_t v_count = (SL_VEC_AT(ty_Signature, v_self->f_signatures, (v_i))).f_count;
(void)v_count;
SL_VEC_PUSH(ty_Type, &v_self->f_parameters, (v_ty));
{
size_t pos = v_i;
size_t value = add(v_count, ((size_t)1));
SL_STATE_SLOT(ty_Signature, v_self->f_signatures, pos).f_count = value;
}
}
}
static size_t sl_find_signature(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
WordMap t_13;
size_t v_slot = (t_13 = v_self->f_signature_ids, sl_map_get(t_13, v_name));
(void)v_slot;
return ((v_slot==((size_t)0)) ? (v_self->f_signatures).len : sub(v_slot, ((size_t)1)));
}
static void sl_service(Compiler * v_self, size_t v_mask, Bytes v_result, Bytes v_args, Bytes v_names) {
(void)v_self;
(void)v_mask;
(void)v_result;
(void)v_args;
(void)v_names;
{
size_t v_first = (v_self->f_signatures).len;
(void)v_first;
sl_provide(v_self, v_result, v_args, v_names);
{
size_t v_i = v_first;
size_t stop = (v_self->f_signatures).len;
for (; v_i < stop; ++v_i) {
{
size_t pos = v_i;
size_t value = v_mask;
SL_STATE_SLOT(ty_Signature, v_self->f_signatures, pos).f_mask = value;
}
}}
}
}
static size_t sl_service_mask(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
size_t v_i = sl_find_signature(v_self, v_name);
(void)v_i;
return ((v_i<(v_self->f_signatures).len) ? (SL_VEC_AT(ty_Signature, v_self->f_signatures, (v_i))).f_mask : ((size_t)1023));
}
static ty_Type sl_return_type(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
size_t v_i = sl_find_signature(v_self, v_name);
(void)v_i;
return ((v_i<(v_self->f_signatures).len) ? (SL_VEC_AT(ty_Signature, v_self->f_signatures, (v_i))).f_result : sl_TUnknown());
}
static bool sl_has_self(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
size_t v_i = sl_find_signature(v_self, v_name);
(void)v_i;
return ((v_i<(v_self->f_signatures).len) && (SL_VEC_AT(ty_Signature, v_self->f_signatures, (v_i))).f_receiver);
}
static size_t sl_arg_count(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
bool t_24;
size_t v_i = sl_find_signature(v_self, v_name);
(void)v_i;
(t_24 = (v_i<(v_self->f_signatures).len), sl_ensure(t_24, SL_BYTES("missing signature")));
return (SL_VEC_AT(ty_Signature, v_self->f_signatures, (v_i))).f_count;
}
static ty_Type sl_argument_type(const Compiler * v_self, Bytes v_name, size_t v_i) {
(void)v_self;
(void)v_name;
(void)v_i;
bool t_40;
size_t t_54;
size_t v_index = sl_find_signature(v_self, v_name);
(void)v_index;
(t_40 = ((v_index<(v_self->f_signatures).len) && (v_i<(SL_VEC_AT(ty_Signature, v_self->f_signatures, (v_index))).f_count)), sl_ensure(t_40, SL_BYTES("parameter index out of range")));
return SL_VEC_AT(ty_Type, v_self->f_parameters, ((t_54 = (SL_VEC_AT(ty_Signature, v_self->f_signatures, (v_index))).f_first, add(t_54, v_i))));
}
static size_t sl_local_count(const Compiler * v_self) {
(void)v_self;
return (v_self->f_locals).len;
}
static Bytes sl_local_name(const Compiler * v_self, size_t v_i) {
(void)v_self;
(void)v_i;
bool t_18;
(t_18 = (v_i<(v_self->f_locals).len), sl_ensure(t_18, SL_BYTES("invalid local index")));
return (SL_VEC_AT(ty_Binding, v_self->f_locals, (v_i))).f_name;
}
static void sl_bind_local(Compiler * v_self, Bytes v_name, ty_Type v_ty, bool v_can_write) {
(void)v_self;
(void)v_name;
(void)v_ty;
(void)v_can_write;
SL_VEC_PUSH(ty_Binding, &v_self->f_locals, (sl_Binding(v_name, v_ty, v_can_write)));
}
static void sl_rewind_locals(Compiler * v_self, size_t v_count) {
(void)v_self;
(void)v_count;
bool t_18;
size_t t_26;
{
(t_18 = (v_count<=(v_self->f_locals).len), sl_ensure(t_18, SL_BYTES("invalid scope")));
while (t_26 = (v_self->f_locals).len, (t_26>v_count)) {
size_t before = (v_self->f_locals).len;
ty_Binding v_removed = SL_VEC_POP(ty_Binding, &v_self->f_locals);
(void)v_removed;
require((v_self->f_locals).len < before, "loop measure did not decrease");
}
}
}
static size_t sl_find_local(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
Bytes t_32;
size_t v_i = (v_self->f_locals).len;
(void)v_i;
while (((v_i>((size_t)0)) && (t_32 = (SL_VEC_AT(ty_Binding, v_self->f_locals, (sub(v_i, ((size_t)1))))).f_name, !equal(t_32, v_name)))) {
size_t before = v_i;
v_i = sub(v_i, ((size_t)1));
require(v_i < before, "loop measure did not decrease");
}
return v_i;
}
static ty_Type sl_binding_type(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
size_t v_i = sl_find_local(v_self, v_name);
(void)v_i;
return ((v_i>((size_t)0)) ? (SL_VEC_AT(ty_Binding, v_self->f_locals, (sub(v_i, ((size_t)1))))).f_ty : sl_TUnknown());
}
static bool sl_writable(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
size_t v_i = sl_find_local(v_self, v_name);
(void)v_i;
return ((v_i>((size_t)0)) && (SL_VEC_AT(ty_Binding, v_self->f_locals, (sub(v_i, ((size_t)1))))).f_writable);
}
static size_t sl_lookup(const Compiler * v_self, size_t v_file, Bytes v_name, bool v_types) {
(void)v_self;
(void)v_file;
(void)v_name;
(void)v_types;
bool t_24;
bool t_63;
Bytes t_70;
(t_24 = (v_file<(v_self->f_modules).len), sl_ensure(t_24, SL_BYTES("module index out of range")));
size_t v_link = (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_bindings;
(void)v_link;
size_t v_decl = ((size_t)0);
(void)v_decl;
while (v_link>((size_t)0)) {
size_t before = v_link;
ty_Symbol v_symbol = SL_VEC_AT(ty_Symbol, v_self->f_symbols, (sub(v_link, ((size_t)1))));
(void)v_symbol;
if (((t_63 = v_symbol.f_types, (t_63==v_types)) && (t_70 = v_symbol.f_name, equal(t_70, v_name)))) {
{
v_decl = (v_symbol.f_decl).f_raw;
}
}
v_link = v_symbol.f_previous;
require(v_link < before, "loop measure did not decrease");
}
return v_decl;
}
static void sl_add_binding(Compiler * v_self, size_t v_file, Bytes v_name, bool v_types, size_t v_decl) {
(void)v_self;
(void)v_file;
(void)v_name;
(void)v_types;
(void)v_decl;
bool t_27;
ty_NodeId t_53;
{
(t_27 = (v_file<(v_self->f_modules).len), sl_ensure(t_27, SL_BYTES("module index out of range")));
size_t v_previous = (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_bindings;
(void)v_previous;
SL_VEC_PUSH(ty_Symbol, &v_self->f_symbols, ((t_53 = sl_NodeId(v_decl), sl_Symbol(v_name, v_types, t_53, v_previous))));
{
size_t pos = v_file;
size_t value = (v_self->f_symbols).len;
SL_STATE_SLOT(ty_SourceFile, v_self->f_modules, pos).f_bindings = value;
}
}
}
static void sl_qualify(Compiler * v_self, size_t v_n, size_t v_owner) {
(void)v_self;
(void)v_n;
(void)v_owner;
bool t_26;
Bytes t_35;
{
(t_26 = ((v_owner<(v_self->f_modules).len) && sl_is_kind(v_self, v_n, sl_KName())), sl_ensure(t_26, SL_BYTES("invalid name qualification")));
Bytes v_prefix = (t_35 = sl_number_text(v_owner), sl_join_bytes(t_35, SL_BYTES("_")));
(void)v_prefix;
sl_rename_node(v_self, v_n, sl_join_bytes(v_prefix, sl_original(v_self, v_n)));
}
}
static WordMap sl_match_cases(const Compiler * v_self, size_t v_id, size_t v_d) {
(void)v_self;
(void)v_id;
(void)v_d;
Bytes t_29;
WordMap v_cases = sl_word_map();
(void)v_cases;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
(t_29 = sl_variant_name(v_self, v_d, v_i), sl_map_put(v_cases, t_29, v_i));
}}
return v_cases;
}
static size_t sl_claim_case(WordMap v_cases, Bytes v_name) {
(void)v_cases;
(void)v_name;
size_t v_index = sl_map_get(v_cases, v_name);
(void)v_index;
sl_map_put(v_cases, v_name, ((size_t)0));
return v_index;
}
static size_t sl_case_index(const Compiler * v_self, size_t v_d, Bytes v_name) {
(void)v_self;
(void)v_d;
(void)v_name;
Bytes t_44;
size_t v_index = ((size_t)0);
(void)v_index;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_v = sl_child(v_self, v_d, v_i);
(void)v_v;
if ((sl_is_kind(v_self, v_v, sl_KVariant()) && (t_44 = sl_original(v_self, sl_child(v_self, v_v, ((size_t)0))), equal(t_44, v_name)))) {
{
v_index = v_i;
}
}
}}
return v_index;
}
static size_t sl_case_owner(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
size_t t_20;
size_t t_30;
size_t t_64;
size_t t_109;
Bytes v_name = sl_original(v_self, v_n);
(void)v_name;
size_t v_d = ((size_t)0);
(void)v_d;
if (t_20 = sl_module_count(v_self), (t_20>((size_t)0))) {
{
size_t v_found = (t_30 = sl_module_of(v_self, v_n), sl_lookup(v_self, t_30, v_name, false));
(void)v_found;
if (((v_found!=((size_t)0)) && sl_is_kind(v_self, v_found, sl_KVariant()))) {
{
v_d = v_found;
while ((!sl_is_kind(v_self, v_d, sl_KTags()))) {
size_t before = (t_64 = (v_self->f_nodes).len, sub(t_64, v_d));
v_d = add(v_d, ((size_t)1));
require((t_64 = (v_self->f_nodes).len, sub(t_64, v_d)) < before, "loop measure did not decrease");
}
}
}
}
} else {
{
size_t v_program = sl_root(v_self);
(void)v_program;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_item = sl_child(v_self, v_program, v_i);
(void)v_item;
if ((sl_is_kind(v_self, v_item, sl_KTags()) && (t_109 = sl_case_index(v_self, v_item, v_name), (t_109!=((size_t)0))))) {
{
v_d = v_item;
}
}
}}
}
}
return v_d;
}
static void sl_check_readings(Compiler * v_self, size_t v_program) {
(void)v_self;
(void)v_program;
size_t t_47;
Bytes t_65;
size_t t_61;
{
WordMap v_cases = sl_word_map();
(void)v_cases;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_item = sl_child(v_self, v_program, v_i);
(void)v_item;
if (sl_is_kind(v_self, v_item, sl_KTags())) {
{
{
size_t v_j = ((size_t)1);
size_t stop = sl_arity(v_self, v_item);
for (; v_j < stop; ++v_j) {
if ((t_47 = sl_child(v_self, v_item, v_j), sl_is_kind(v_self, t_47, sl_KVariant()))) {
{
(t_65 = sl_original(v_self, (t_61 = sl_child(v_self, v_item, v_j), sl_child(v_self, t_61, ((size_t)0)))), sl_map_put(v_cases, t_65, ((size_t)1)));
}
}
}}
}
}
}}
sl_check_reading(v_self, v_program, v_cases);
}
}
static void sl_check_reading(Compiler * v_self, size_t v_id, WordMap v_cases) {
(void)v_self;
(void)v_id;
(void)v_cases;
size_t t_35;
size_t t_72;
{
if (sl_is_kind(v_self, v_id, sl_KArm())) {
{
sl_check_payload_name(v_self, v_id, v_cases);
}
}
if ((sl_is_kind(v_self, v_id, sl_KCompare()) && (t_35 = sl_arity(v_self, v_id), (t_35>((size_t)3))))) {
{
sl_check_chain(v_self, v_id);
}
}
if (sl_is_kind(v_self, v_id, sl_KBinary())) {
{
sl_check_implication(v_self, v_id);
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
(t_72 = sl_child(v_self, v_id, v_i), sl_check_reading(v_self, t_72, v_cases));
}}
}
}
static void sl_check_payload_name(Compiler * v_self, size_t v_arm, WordMap v_cases) {
(void)v_self;
(void)v_arm;
(void)v_cases;
size_t t_18;
size_t t_42;
size_t t_74;
uint8_t t_83;
uint8_t t_91;
size_t t_105;
{
{
size_t v_i = ((size_t)1);
size_t stop = (t_18 = sl_arity(v_self, v_arm), sub(t_18, ((size_t)1)));
for (; v_i < stop; ++v_i) {
size_t v_name = sl_child(v_self, v_arm, v_i);
(void)v_name;
Bytes v_word = sl_original(v_self, v_name);
(void)v_word;
size_t v_d = ((t_42 = sl_map_get(v_cases, v_word), (t_42!=((size_t)0))) ? sl_case_owner(v_self, v_name) : ((size_t)0));
(void)v_d;
if (((v_d!=((size_t)0)) || sl_result_case(v_word))) {
{
(t_74 = sl_child(v_self, v_arm, ((size_t)0)), sl_payload_issue(v_self, v_name, t_74, v_d));
}
}
if (((t_83 = at(v_word, ((size_t)0)), (t_83>=((size_t)65))) && (t_91 = at(v_word, ((size_t)0)), (t_91<=((size_t)90))))) {
{
(t_105 = sl_child(v_self, v_arm, ((size_t)0)), sl_payload_issue(v_self, v_name, t_105, v_arm));
}
}
}}
}
}
static void sl_check_chain(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_18;
size_t t_15;
{
{
size_t v_i = ((size_t)0);
size_t stop = (t_18 = (t_15 = sl_arity(v_self, v_id), add(t_15, ((size_t)1))), sl_div(t_18, ((size_t)2)));
for (; v_i < stop; ++v_i) {
size_t v_operand = sl_child(v_self, v_id, sl_mul(((size_t)2), v_i));
(void)v_operand;
if ((sl_is_kind(v_self, v_operand, sl_KBinary()) && (!sl_parenthesized(v_self, v_id, sl_mul(((size_t)2), v_i))))) {
{
Bytes v_op = sl_spelling(v_self, v_operand, ((size_t)1));
(void)v_op;
if (((equal(v_op, SL_BYTES("&")) || equal(v_op, SL_BYTES("|"))) || equal(v_op, SL_BYTES("^")))) {
{
sl_chain_issue(v_self, v_operand, v_op);
}
}
}
}
}}
}
}
static void sl_check_implication(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_14;
Bytes t_38;
if ((t_14 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_14, SL_BYTES("==>")))) {
{
size_t v_last = sl_child(v_self, v_id, ((size_t)2));
(void)v_last;
if ((((sl_is_kind(v_self, v_last, sl_KBinary()) && (t_38 = sl_spelling(v_self, v_last, ((size_t)1)), equal(t_38, SL_BYTES("==>")))) && (!sl_parenthesized(v_self, v_id, ((size_t)2)))) && (!sl_parenthesized(v_self, v_last, ((size_t)0))))) {
{
ty_NodeKind v_k = sl_node_kind(v_self, sl_child(v_self, v_last, ((size_t)0)));
(void)v_k;
if (((eq_NodeKind(v_k, sl_KBoth())) || (eq_NodeKind(v_k, sl_KEither())))) {
{
sl_implication_issue(v_self, v_id, ((eq_NodeKind(v_k, sl_KBoth())) ? SL_BYTES("&&") : SL_BYTES("||")));
}
}
}
}
}
}
}
static bool sl_parenthesized(const Compiler * v_self, size_t v_id, size_t v_index) {
(void)v_self;
(void)v_id;
(void)v_index;
uint8_t t_69;
uint8_t t_82;
uint8_t t_96;
size_t v_start = sl_source_start(v_self, sl_child(v_self, v_id, v_index));
(void)v_start;
Bytes v_src = sl_node_source(v_self, sl_module_of(v_self, v_id));
(void)v_src;
size_t v_at = ((v_index==((size_t)0)) ? sl_source_start(v_self, v_id) : sl_source_end(v_self, sl_child(v_self, v_id, sub(v_index, ((size_t)1)))));
(void)v_at;
bool v_found = false;
(void)v_found;
while (v_at<v_start) {
size_t before = sub(v_start, v_at);
if (t_69 = at(v_src, v_at), (t_69==((size_t)40))) {
{
v_found = true;
}
}
if (t_82 = at(v_src, v_at), (t_82==((size_t)47))) {
{
while (((v_at<v_start) && (t_96 = at(v_src, v_at), (t_96!=((size_t)10))))) {
size_t before = sub(v_start, v_at);
v_at = add(v_at, ((size_t)1));
progress(v_start, before, v_at);
}
}
} else {
{
v_at = add(v_at, ((size_t)1));
}
}
progress(v_start, before, v_at);
}
return v_found;
}
static void sl_check_payload(Compiler * v_self, size_t v_arm, ty_Type v_payload) {
(void)v_self;
(void)v_arm;
(void)v_payload;
size_t t_39;
size_t t_53;
{
size_t v_d = sl_sum_id(v_self, v_payload);
(void)v_d;
size_t v_name = sl_child(v_self, v_arm, ((size_t)1));
(void)v_name;
if (((v_d!=((size_t)0)) && (t_39 = sl_case_index(v_self, v_d, sl_original(v_self, v_name)), (t_39!=((size_t)0))))) {
{
(t_53 = sl_child(v_self, v_arm, ((size_t)0)), sl_payload_issue(v_self, v_name, t_53, v_d));
}
}
}
}
static void sl_store_node(Compiler * v_self, Bytes v_name, size_t v_start, size_t v_end, size_t v_count) {
(void)v_self;
(void)v_name;
(void)v_start;
(void)v_end;
(void)v_count;
size_t t_117;
size_t t_133;
{
bool v_hidden = equal(v_name, SL_BYTES("opaque_record"));
(void)v_hidden;
bool v_stored = equal(v_name, SL_BYTES("static_callback"));
(void)v_stored;
bool v_restricted = ((v_hidden || equal(v_name, SL_BYTES("private_record"))) || v_stored);
(void)v_restricted;
bool v_piped = equal(v_name, SL_BYTES("pipe"));
(void)v_piped;
ty_NodeKind v_kind = (v_stored ? sl_KCallback() : (v_restricted ? sl_KRecord() : (v_piped ? sl_KCall() : sl_parse_kind(v_name))));
(void)v_kind;
if (v_piped) {
{
sl_pipe_arguments(v_self, v_count);
}
}
if (eq_NodeKind(v_kind, sl_KInvalid())) {
sl_syntax_issue(v_self, SL_BYTES("syntax"), v_start, v_end, SL_BYTES("unknown syntax node kind"));
} else {
sl_append_node(v_self, v_kind, v_start, v_end, v_count);
}
if (v_restricted) {
{
{
size_t pos = (t_117 = (v_self->f_nodes).len, sub(t_117, ((size_t)1)));
bool value = true;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_restricted = value;
}
{
size_t pos = (t_133 = (v_self->f_nodes).len, sub(t_133, ((size_t)1)));
bool value = v_hidden;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_hidden = value;
}
}
}
}
}
static void sl_pipe_arguments(Compiler * v_self, size_t v_count) {
(void)v_self;
(void)v_count;
bool t_25;
size_t t_34;
size_t t_75;
{
(t_25 = ((v_count>=((size_t)2)) && (v_count<=(v_self->f_stack).len)), sl_ensure(t_25, SL_BYTES("invalid pipe arguments")));
size_t v_first = (t_34 = (v_self->f_stack).len, sub(t_34, v_count));
(void)v_first;
ty_NodeId v_input = SL_VEC_AT(ty_NodeId, v_self->f_stack, (v_first));
(void)v_input;
ty_NodeId v_site = SL_VEC_AT(ty_NodeId, v_self->f_stack, (add(v_first, ((size_t)1))));
(void)v_site;
SL_VEC_SET(ty_NodeId, &v_self->f_stack, (v_first), (v_site));
(t_75 = add(v_first, ((size_t)1)), SL_VEC_SET(ty_NodeId, &v_self->f_stack, (t_75), (v_input)));
}
}
static void sl_append_node(Compiler * v_self, ty_NodeKind v_kind, size_t v_start, size_t v_end, size_t v_count) {
(void)v_self;
(void)v_kind;
(void)v_start;
(void)v_end;
(void)v_count;
size_t t_19;
bool t_36;
size_t t_106;
size_t t_146;
ty_FileId t_175;
ty_ByteOffset t_179;
ty_ChildOffset t_198;
ty_ByteOffset t_205;
{
size_t v_base = (t_19 = (v_self->f_stack).len, sub(t_19, v_count));
(void)v_base;
if (eq_NodeKind(v_kind, sl_KPublic())) {
{
(t_36 = (v_count==((size_t)1)), sl_ensure(t_36, SL_BYTES("invalid public declaration")));
ty_NodeId v_id = SL_VEC_AT(ty_NodeId, v_self->f_stack, (v_base));
(void)v_id;
{
size_t pos = v_id.f_raw;
ty_ByteOffset value = sl_ByteOffset(v_start);
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_outer = value;
}
}
} else {
{
size_t v_first = (v_self->f_children).len;
(void)v_first;
size_t v_height = ((size_t)1);
(void)v_height;
{
size_t v_i = v_base;
size_t stop = (v_self->f_stack).len;
for (; v_i < stop; ++v_i) {
ty_NodeId v_item = SL_VEC_AT(ty_NodeId, v_self->f_stack, (v_i));
(void)v_item;
SL_VEC_PUSH(ty_NodeId, &v_self->f_children, (v_item));
size_t v_depth = (t_106 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_item.f_raw))).f_height, add(t_106, ((size_t)1)));
(void)v_depth;
if (v_depth>v_height) {
{
v_height = v_depth;
}
}
}}
if (v_height>sl_parser_limit()) {
{
sl_syntax_issue(v_self, SL_BYTES("limit"), v_start, v_end, SL_BYTES("tree depth"));
}
}
while (t_146 = (v_self->f_stack).len, (t_146>v_base)) {
size_t before = (v_self->f_stack).len;
ty_NodeId v_removed = SL_VEC_POP(ty_NodeId, &v_self->f_stack);
(void)v_removed;
require((v_self->f_stack).len < before, "loop measure did not decrease");
}
size_t v_index = (v_self->f_nodes).len;
(void)v_index;
ty_Span v_span = (t_175 = v_self->f_current_file, t_179 = sl_ByteOffset(v_start), sl_Span(t_175, t_179, sl_ByteOffset(v_end)));
(void)v_span;
SL_VEC_PUSH(ty_SyntaxNode, &v_self->f_nodes, ((t_198 = sl_ChildOffset(v_first), t_205 = v_span.f_start, sl_SyntaxNode(v_kind, v_span, t_198, v_count, v_height, t_205, false, false, false, sl_NoFact(), ((size_t)0), sl_NoLink(), SL_BYTES(""), ((size_t)0), sl_NodeId(((size_t)0))))));
SL_VEC_PUSH(ty_NodeId, &v_self->f_stack, (sl_NodeId(v_index)));
}
}
}
}
static bool sl_compiler_mode(const Compiler * v_self) {
(void)v_self;
return (v_self->f_config).f_compiler;
}
static bool sl_wasm_mode(const Compiler * v_self) {
(void)v_self;
return (v_self->f_config).f_wasm;
}
static bool sl_index_mode(const Compiler * v_self) {
(void)v_self;
return (v_self->f_config).f_index;
}
static bool sl_small_target(const Compiler * v_self) {
(void)v_self;
size_t t_9;
return (sl_wasm_mode(v_self) || (t_9 = sl_usize_max(), (t_9==((size_t)4294967295))));
}
static size_t sl_record_limit(const Compiler * v_self) {
(void)v_self;
return (sl_wasm_mode(v_self) ? ((size_t)536870911) : sl_word_limit());
}
static size_t sl_root(const Compiler * v_self) {
(void)v_self;
bool t_15;
size_t t_11;
(t_15 = (t_11 = (v_self->f_stack).len, (t_11==((size_t)1))), sl_ensure(t_15, SL_BYTES("missing tree root")));
return (SL_VEC_AT(ty_NodeId, v_self->f_stack, (((size_t)0)))).f_raw;
}
static size_t sl_module_count(const Compiler * v_self) {
(void)v_self;
return (v_self->f_modules).len;
}
static size_t sl_module_root(const Compiler * v_self, size_t v_file) {
(void)v_self;
(void)v_file;
return ((SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_root).f_raw;
}
static Bytes sl_node_source(const Compiler * v_self, size_t v_file) {
(void)v_self;
(void)v_file;
size_t t_10;
return ((t_10 = sl_module_count(v_self), (t_10==((size_t)0))) ? v_self->f_source : (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_source);
}
static void sl_check_node(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
bool t_18;
bool t_31;
{
(t_18 = (v_n<(v_self->f_nodes).len), sl_ensure(t_18, SL_BYTES("node index out of range")));
(t_31 = (!(SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_sealed), sl_ensure(t_31, SL_BYTES("unexpected access to a reused function body")));
}
}
static ty_NodeKind sl_node_kind(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_kind;
}
static bool sl_same_kind(ty_NodeKind v_a, ty_NodeKind v_b) {
(void)v_a;
(void)v_b;
return (eq_NodeKind(v_a, v_b));
}
static bool sl_same_type(ty_Type v_a, ty_Type v_b) {
(void)v_a;
(void)v_b;
return (eq_Type(v_a, v_b));
}
static Bytes sl_tag(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
return sl_kind_name(sl_node_kind(v_self, v_n));
}
static size_t sl_arity(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_count;
}
static size_t sl_child(const Compiler * v_self, size_t v_n, size_t v_i) {
(void)v_self;
(void)v_n;
(void)v_i;
bool t_26;
size_t t_42;
sl_check_node(v_self, v_n);
(t_26 = (v_i<(SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_count), sl_ensure(t_26, SL_BYTES("child index out of range")));
return (SL_VEC_AT(ty_NodeId, v_self->f_children, ((t_42 = ((SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_first).f_raw, add(t_42, v_i))))).f_raw;
}
static size_t sl_module_of(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return (((SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_span).f_file).f_raw;
}
static size_t sl_use_target(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
size_t v_file = ((size_t)0);
(void)v_file;
{
ty_NodeLink t_65 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_link;
switch (t_65.tag) {
case 2: {
ty_FileId v_id = t_65.data.p_ImportedFile;
(void)v_id;
{
v_file = v_id.f_raw;
}
break;
}
case 1: {
sl_ensure(false, SL_BYTES("unresolved import"));
break;
}
case 3: {
ty_NodeId v_id = t_65.data.p_InstanceParent;
(void)v_id;
sl_ensure(false, SL_BYTES("expected an import"));
break;
}
case 4: {
ty_NodeId v_id = t_65.data.p_LambdaPart;
(void)v_id;
sl_ensure(false, SL_BYTES("expected an import"));
break;
}
case 5: {
size_t v_count = t_65.data.p_InlineArgs;
(void)v_count;
sl_ensure(false, SL_BYTES("expected an import"));
break;
}
default: abort();
}}
return v_file;
}
static size_t sl_outer_start(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return ((SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_outer).f_raw;
}
static bool sl_is_public(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
size_t t_12;
return (t_12 = sl_outer_start(v_self, v_n), (t_12!=sl_source_start(v_self, v_n)));
}
static bool sl_private_constructor(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_restricted;
}
static bool sl_hidden_fields(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_hidden;
}
static size_t sl_source_start(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return (((SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_span).f_start).f_raw;
}
static size_t sl_source_end(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return (((SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_span).f_end).f_raw;
}
static Bytes sl_original(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
size_t t_37;
sl_check_node(v_self, v_n);
ty_Span v_span = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_span;
(void)v_span;
Bytes v_src = sl_node_source(v_self, (v_span.f_file).f_raw);
(void)v_src;
return (t_37 = (v_span.f_start).f_raw, slice(v_src, t_37, (v_span.f_end).f_raw));
}
static Bytes sl_text(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
Bytes v_name = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_qualified;
(void)v_name;
return (equal(v_name, SL_BYTES("")) ? sl_original(v_self, v_n) : v_name);
}
static void sl_rename_node(Compiler * v_self, size_t v_n, Bytes v_name) {
(void)v_self;
(void)v_n;
(void)v_name;
{
sl_check_node(v_self, v_n);
{
size_t pos = v_n;
Bytes value = v_name;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_qualified = value;
}
}
}
static size_t sl_generic_count(const Compiler * v_self) {
(void)v_self;
return (v_self->f_templates).len;
}
static size_t sl_generic_at(const Compiler * v_self, size_t v_i) {
(void)v_self;
(void)v_i;
return (SL_VEC_AT(ty_NodeId, v_self->f_templates, (v_i))).f_raw;
}
static void sl_set_fact(Compiler * v_self, size_t v_n, ty_NodeFact v_fact) {
(void)v_self;
(void)v_n;
(void)v_fact;
{
sl_check_node(v_self, v_n);
{
size_t pos = v_n;
ty_NodeFact value = v_fact;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_fact = value;
}
}
}
static ty_NodeFact sl_node_fact(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_fact;
}
static void sl_note_number(Compiler * v_self, size_t v_n, size_t v_value) {
(void)v_self;
(void)v_n;
(void)v_value;
sl_set_fact(v_self, v_n, sl_NumberFact(v_value));
}
static size_t sl_number_of(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
{
ty_NodeFact t_47 = sl_node_fact(v_self, v_n);
switch (t_47.tag) {
case 3: {
size_t v_v = t_47.data.p_NumberFact;
(void)v_v;
return v_v;
}
case 1: {
return ((size_t)0);
}
case 2: {
ty_Type v_t = t_47.data.p_HasType;
(void)v_t;
return ((size_t)0);
}
case 4: {
return ((size_t)0);
}
case 5: {
return ((size_t)0);
}
case 6: {
return ((size_t)0);
}
case 7: {
return ((size_t)0);
}
case 8: {
return ((size_t)0);
}
default: abort();
}}
}
static void sl_set_receiver(Compiler * v_self, size_t v_n, bool v_implicit) {
(void)v_self;
(void)v_n;
(void)v_implicit;
bool t_28;
size_t t_24;
{
sl_check_node(v_self, v_n);
(t_28 = (t_24 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_receiver, (t_24==((size_t)0))), sl_ensure(t_28, SL_BYTES("call already checked")));
{
size_t pos = v_n;
size_t value = (v_implicit ? ((size_t)2) : ((size_t)1));
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_receiver = value;
}
}
}
static bool sl_uses_receiver(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
bool t_25;
size_t t_21;
size_t t_36;
sl_check_node(v_self, v_n);
(t_25 = (t_21 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_receiver, (t_21!=((size_t)0))), sl_ensure(t_25, SL_BYTES("unchecked call")));
return (t_36 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_receiver, (t_36==((size_t)2)));
}
static void sl_section(Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
Bytes t_42;
ty_NodeId t_71;
bool t_89;
size_t t_85;
size_t t_100;
{
{
ty_NodeId value = sl_NodeId(((v_n==((size_t)0)) ? ((size_t)0) : sl_child(v_self, v_n, ((size_t)0))));
v_self->f_local_base = value;
}
if (((sl_index_mode(v_self) || (v_self->f_config).f_session) || (t_42 = (v_self->f_config).f_cache_dir, !equal(t_42, SL_BYTES(""))))) {
{
ty_OutputOffset v_pos = sl_OutputOffset(sl_buf_size(v_self->f_output));
(void)v_pos;
if (v_n!=((size_t)0)) {
SL_VEC_PUSH(ty_Definition, &v_self->f_definitions, ((t_71 = sl_NodeId(v_n), sl_Definition(t_71, v_pos, sl_OutputOffset(((size_t)0))))));
} else {
{
(t_89 = (t_85 = (v_self->f_definitions).len, (t_85>((size_t)0))), sl_ensure(t_89, SL_BYTES("missing definition")));
{
size_t pos = (t_100 = (v_self->f_definitions).len, sub(t_100, ((size_t)1)));
ty_OutputOffset value = v_pos;
SL_STATE_SLOT(ty_Definition, v_self->f_definitions, pos).f_end = value;
}
}
}
}
}
}
}
static size_t sl_relative_id(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return sub(v_n, (v_self->f_local_base).f_raw);
}
static void sl_write(Compiler * v_self, Bytes v_text) {
(void)v_self;
(void)v_text;
Buffer t_12;
(t_12 = v_self->f_output, sl_buf_append(t_12, v_text));
}
static void sl_write_real(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_27;
{
Bytes v_literal = sl_hex_real(sl_original(v_self, sl_child(v_self, v_id, ((size_t)0))));
(void)v_literal;
(t_27 = !equal(v_literal, SL_BYTES("")), sl_need(v_self, t_27, v_id, SL_BYTES("floating literal out of range")));
sl_write(v_self, v_literal);
}
}
static Bytes sl_record_temp_name(size_t v_n) {
(void)v_n;
return sl_join_bytes(SL_BYTES("!"), sl_number_text(v_n));
}
static void sl_infer_pattern(Compiler * v_self, size_t v_site, size_t v_pattern, ty_Type v_actual, size_t v_source) {
(void)v_self;
(void)v_site;
(void)v_pattern;
(void)v_actual;
(void)v_source;
{
sl_infer_projected(v_self, v_site, v_pattern, v_actual, v_source, ((size_t)0));
}
}
static void sl_infer_projected(Compiler * v_self, size_t v_site, size_t v_pattern, ty_Type v_actual, size_t v_source, size_t v_projection) {
(void)v_self;
(void)v_site;
(void)v_pattern;
(void)v_actual;
(void)v_source;
(void)v_projection;
size_t t_66;
ty_Type t_70;
Bytes t_91;
size_t t_119;
ty_Type t_125;
size_t t_139;
size_t t_166;
ty_Type t_175;
size_t t_220;
size_t t_239;
{
size_t v_d = ((v_projection==((size_t)0)) ? sl_template_of(v_self, v_site) : sl_template_type(v_self, sl_spelling(v_self, v_projection, ((size_t)0))));
(void)v_d;
if (sl_is_kind(v_self, v_pattern, sl_KTypeApply())) {
{
size_t v_layout = sl_type_id(v_self, v_actual);
(void)v_layout;
if (sl_vector_application(v_self, v_pattern)) {
{
if (sl_vector(v_actual)) {
{
(t_66 = sl_child(v_self, v_pattern, ((size_t)1)), t_70 = sl_element(v_actual), sl_infer_projected(v_self, v_site, t_66, t_70, v_source, v_projection));
}
}
}
} else {
if (v_layout!=((size_t)0)) {
{
bool v_builtin = (t_91 = sl_spelling(v_self, v_pattern, ((size_t)0)), equal(t_91, SL_BYTES("Result")));
(void)v_builtin;
if ((v_builtin && sl_is_kind(v_self, v_layout, sl_KTypeApply()))) {
{
{
size_t v_i = ((size_t)1);
size_t stop = ((size_t)3);
for (; v_i < stop; ++v_i) {
(t_119 = sl_child(v_self, v_pattern, v_i), t_125 = sl_child_type(v_self, v_layout, v_i), sl_infer_projected(v_self, v_site, t_119, t_125, v_source, v_projection));
}}
}
} else {
if (((!v_builtin) && (t_139 = sl_template_of(v_self, v_layout), (t_139==sl_template_type(v_self, sl_spelling(v_self, v_pattern, ((size_t)0))))))) {
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_pattern);
for (; v_i < stop; ++v_i) {
(t_166 = sl_child(v_self, v_pattern, v_i), t_175 = sl_type_argument(v_self, v_layout, sub(v_i, ((size_t)1))), sl_infer_projected(v_self, v_site, t_166, t_175, v_source, v_projection));
}}
}
}
}
}
}
}
}
} else {
{
size_t v_key = sl_formal(v_self, v_d, sl_text(v_self, v_pattern));
(void)v_key;
if (((v_key!=((size_t)0)) && (v_projection!=((size_t)0)))) {
(t_220 = sl_child(v_self, v_projection, v_key), sl_infer_pattern(v_self, v_site, t_220, v_actual, v_source));
} else {
if (v_key!=((size_t)0)) {
{
(t_239 = sub(v_key, ((size_t)1)), sl_bind_type(v_self, v_site, t_239, v_actual, v_source));
}
}
}
}
}
}
}
static bool sl_unbound(const Compiler * v_self, size_t v_site, size_t v_pattern) {
(void)v_self;
(void)v_site;
(void)v_pattern;
size_t t_48;
ty_Type t_70;
bool v_missing = false;
(void)v_missing;
if (sl_is_kind(v_self, v_pattern, sl_KTypeApply())) {
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_pattern);
for (; v_i < stop; ++v_i) {
v_missing = (v_missing || sl_unbound(v_self, v_site, sl_child(v_self, v_pattern, v_i)));
}}
}
} else {
{
size_t v_key = (t_48 = sl_template_of(v_self, v_site), sl_formal(v_self, t_48, sl_text(v_self, v_pattern)));
(void)v_key;
v_missing = ((v_key!=((size_t)0)) && (t_70 = sl_type_argument(v_self, v_site, sub(v_key, ((size_t)1))), (eq_Type(t_70, sl_TUnknown()))));
}
}
return v_missing;
}
static Bytes sl_call_name(const Compiler * v_self, size_t v_site) {
(void)v_self;
(void)v_site;
return (sl_is_kind(v_self, v_site, sl_KTypeApply()) ? sl_spelling(v_self, v_site, ((size_t)0)) : sl_text(v_self, v_site));
}
static bool sl_mentions(const Compiler * v_self, size_t v_pattern, Bytes v_name) {
(void)v_self;
(void)v_pattern;
(void)v_name;
Bytes t_22;
size_t t_45;
bool v_found = (sl_is_kind(v_self, v_pattern, sl_KName()) && (t_22 = sl_text(v_self, v_pattern), equal(t_22, v_name)));
(void)v_found;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_pattern);
for (; v_i < stop; ++v_i) {
v_found = (v_found || (t_45 = sl_child(v_self, v_pattern, v_i), sl_mentions(v_self, t_45, v_name)));
}}
return v_found;
}
static size_t sl_record_priority(const Compiler * v_self, size_t v_id, size_t v_d, size_t v_pattern, size_t v_result) {
(void)v_self;
(void)v_id;
(void)v_d;
(void)v_pattern;
(void)v_result;
Bytes t_39;
size_t t_78;
size_t t_108;
size_t t_124;
size_t v_types = sl_child(v_self, v_d, ((size_t)1));
(void)v_types;
bool v_project = (((v_pattern!=((size_t)0)) && sl_is_kind(v_self, v_pattern, sl_KTypeApply())) && (t_39 = sl_spelling(v_self, v_pattern, ((size_t)0)), equal(t_39, sl_spelling(v_self, v_d, ((size_t)0)))));
(void)v_project;
size_t v_best = ((size_t)3);
(void)v_best;
size_t v_worst = ((size_t)0);
(void)v_worst;
bool v_complete = false;
(void)v_complete;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_field = (t_78 = sl_child(v_self, v_d, SL_NEXT_PROVEN(v_i, ((size_t)1))), sl_child(v_self, t_78, ((size_t)1)));
(void)v_field;
bool v_relevant = false;
(void)v_relevant;
bool v_all = true;
(void)v_all;
{
size_t v_j = ((size_t)0);
size_t stop = sl_arity(v_self, v_types);
for (; v_j < stop; ++v_j) {
if (((!v_project) || (t_108 = sl_child(v_self, v_pattern, SL_NEXT_PROVEN(v_j, ((size_t)1))), sl_mentions(v_self, t_108, sl_text(v_self, v_result))))) {
{
if (sl_mentions(v_self, v_field, (t_124 = sl_child(v_self, v_types, v_j), sl_spelling(v_self, t_124, ((size_t)0))))) {
{
v_relevant = true;
}
} else {
{
v_all = false;
}
}
}
}
}}
if (v_relevant) {
{
size_t v_rank = sl_priority(v_self, sl_child(v_self, v_id, v_i));
(void)v_rank;
if (v_rank>v_worst) {
{
v_worst = v_rank;
}
}
if (v_all) {
{
v_complete = true;
if (v_rank<v_best) {
{
v_best = v_rank;
}
}
}
}
}
}
}}
return (v_complete ? v_best : v_worst);
}
static size_t sl_function_priority(const Compiler * v_self, size_t v_id, size_t v_d) {
(void)v_self;
(void)v_id;
(void)v_d;
size_t t_83;
size_t t_93;
Bytes t_114;
size_t t_111;
ty_Type t_123;
size_t t_172;
size_t t_198;
size_t t_236;
size_t t_272;
size_t t_358;
size_t v_types = sl_child(v_self, v_d, ((size_t)1));
(void)v_types;
size_t v_groups = sl_child(v_self, v_d, ((size_t)2));
(void)v_groups;
size_t v_result = sl_child(v_self, v_d, ((size_t)3));
(void)v_result;
bool v_direct = ((!sl_compiler_mode(v_self)) && sl_is_kind(v_self, v_result, sl_KName()));
(void)v_direct;
size_t v_key = (v_direct ? sl_formal(v_self, v_d, sl_text(v_self, v_result)) : ((size_t)0));
(void)v_key;
size_t v_count = ((size_t)0);
(void)v_count;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_groups);
for (; v_i < stop; ++v_i) {
v_count = (t_83 = add(v_count, sl_arity(v_self, sl_child(v_self, v_groups, v_i))), sub(t_83, ((size_t)1)));
}}
bool v_implicit = ((((t_93 = sl_arity(v_self, v_id), (t_93==v_count)) && (v_count>((size_t)0))) && (t_114 = (t_111 = sl_child(v_self, v_groups, ((size_t)0)), sl_spelling(v_self, t_111, ((size_t)0))), equal(t_114, SL_BYTES("self")))) && (t_123 = sl_binding_type(v_self, SL_BYTES("self")), (!eq_Type(t_123, sl_TUnknown()))));
(void)v_implicit;
size_t v_index = (v_implicit ? ((size_t)0) : ((size_t)1));
(void)v_index;
size_t v_best = ((size_t)3);
(void)v_best;
size_t v_worst = ((size_t)0);
(void)v_worst;
bool v_complete = false;
(void)v_complete;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_groups);
for (; v_i < stop; ++v_i) {
size_t v_group = sl_child(v_self, v_groups, v_i);
(void)v_group;
size_t v_pattern = sl_child(v_self, v_group, (t_172 = sl_arity(v_self, v_group), sub(t_172, ((size_t)1))));
(void)v_pattern;
size_t v_keys = ((size_t)0);
(void)v_keys;
{
size_t v_j = ((size_t)0);
size_t stop = sl_arity(v_self, v_types);
for (; v_j < stop; ++v_j) {
if (sl_mentions(v_self, v_pattern, (t_198 = sl_child(v_self, v_types, v_j), sl_spelling(v_self, t_198, ((size_t)0))))) {
{
v_keys = SL_NEXT_PROVEN(v_keys, ((size_t)1));
}
}
}}
bool v_guides = ((v_key!=((size_t)0)) && sl_mentions(v_self, v_pattern, sl_text(v_self, v_result)));
(void)v_guides;
{
size_t v_j = ((size_t)0);
size_t stop = (t_236 = sl_arity(v_self, v_group), sub(t_236, ((size_t)1)));
for (; v_j < stop; ++v_j) {
if (((v_keys>((size_t)0)) && (v_index<sl_arity(v_self, v_id)))) {
{
size_t v_rank = ((v_index==((size_t)0)) ? ((size_t)0) : (v_guides ? (t_272 = sl_child(v_self, v_id, v_index), sl_projected_priority(v_self, t_272, v_pattern, v_result)) : sl_priority(v_self, sl_child(v_self, v_id, v_index))));
(void)v_rank;
if (v_rank>v_worst) {
{
v_worst = v_rank;
}
}
if (((v_keys==sl_arity(v_self, v_types)) || v_guides)) {
{
v_complete = true;
if (v_rank<v_best) {
{
v_best = v_rank;
}
}
}
}
}
}
v_index = add(v_index, ((size_t)1));
}}
}}
return ((v_direct && (v_key==((size_t)0))) ? ((size_t)0) : (v_complete ? v_best : ((t_358 = sl_arity(v_self, v_id), (t_358==((size_t)1))) ? ((size_t)3) : v_worst)));
}
static size_t sl_priority(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
return sl_projected_priority(v_self, v_id, ((size_t)0), ((size_t)0));
}
static size_t sl_projected_priority(const Compiler * v_self, size_t v_id, size_t v_pattern, size_t v_result) {
(void)v_self;
(void)v_id;
(void)v_pattern;
(void)v_result;
size_t t_119;
size_t t_181;
size_t t_203;
ty_Type t_221;
size_t t_237;
size_t t_248;
size_t t_275;
size_t t_299;
size_t t_355;
size_t t_352;
size_t t_385;
size_t t_403;
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
size_t v_rank = ((size_t)0);
(void)v_rank;
if (eq_NodeKind(v_k, sl_KNumber())) {
{
v_rank = ((size_t)2);
}
} else {
if (sl_needs_context(v_self, v_id)) {
{
v_rank = ((size_t)3);
}
} else {
if (((eq_NodeKind(v_k, sl_KMatch())) && (!sl_compiler_mode(v_self)))) {
{
v_rank = (sl_leading_arm(v_self, v_id)).f_rank;
}
} else {
if (eq_NodeKind(v_k, sl_KMinus())) {
{
size_t v_inner = sl_priority(v_self, sl_child(v_self, v_id, ((size_t)0)));
(void)v_inner;
v_rank = ((v_inner==((size_t)2)) ? ((size_t)1) : v_inner);
}
} else {
if (((eq_NodeKind(v_k, sl_KComplement())) || sl_is_shift(v_self, v_id))) {
{
v_rank = sl_priority(v_self, sl_child(v_self, v_id, ((size_t)0)));
}
} else {
if ((((eq_NodeKind(v_k, sl_KBranch())) && ((t_119 = sl_generic_count(v_self), (t_119!=((size_t)0))) || (!sl_compiler_mode(v_self)))) || ((!sl_compiler_mode(v_self)) && (((eq_NodeKind(v_k, sl_KAdd())) || (eq_NodeKind(v_k, sl_KSub()))) || (eq_NodeKind(v_k, sl_KBinary())))))) {
{
size_t v_left = sl_priority(v_self, sl_child(v_self, v_id, ((eq_NodeKind(v_k, sl_KBranch())) ? ((size_t)1) : ((size_t)0))));
(void)v_left;
size_t v_right = sl_priority(v_self, sl_child(v_self, v_id, (t_181 = sl_arity(v_self, v_id), sub(t_181, ((size_t)1)))));
(void)v_right;
v_rank = ((v_left<v_right) ? v_left : v_right);
}
} else {
if (t_203 = sl_generic_count(v_self), (t_203!=((size_t)0))) {
{
if (((eq_NodeKind(v_k, sl_KVariable())) && (t_221 = sl_binding_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))), (eq_Type(t_221, sl_TUnknown()))))) {
{
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_name;
size_t v_target = ((t_237 = sl_module_count(v_self), (t_237==((size_t)0))) ? ((size_t)0) : (t_248 = sl_module_of(v_self, v_id), sl_lookup(v_self, t_248, v_name, false)));
(void)v_target;
Bytes v_key = ((v_target==((size_t)0)) ? v_name : sl_spelling(v_self, v_target, ((size_t)0)));
(void)v_key;
if (t_275 = sl_callable_template(v_self, v_key), (t_275!=((size_t)0))) {
{
v_rank = ((size_t)3);
}
}
}
} else {
if (((eq_NodeKind(v_k, sl_KCall())) && (t_299 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_299, sl_KName())))) {
{
size_t v_d = sl_callable_template(v_self, sl_spelling(v_self, v_id, ((size_t)0)));
(void)v_d;
if (((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KFunction()))) {
{
v_rank = sl_function_priority(v_self, v_id, v_d);
}
} else {
if ((((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KRecord())) && (t_355 = (t_352 = sl_arity(v_self, v_id), add(t_352, ((size_t)1))), (t_355==sl_arity(v_self, v_d))))) {
{
v_rank = sl_record_priority(v_self, v_id, v_d, v_pattern, v_result);
}
} else {
if (v_d!=((size_t)0)) {
{
if (((t_385 = sl_arity(v_self, v_id), (t_385==((size_t)1))) || (sl_is_kind(v_self, v_d, sl_KTags()) && (t_403 = sl_arity(v_self, sl_child(v_self, v_d, ((size_t)1))), (t_403>((size_t)1)))))) {
{
v_rank = ((size_t)3);
}
}
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_nested = sl_priority(v_self, sl_child(v_self, v_id, v_i));
(void)v_nested;
if (v_nested>v_rank) {
{
v_rank = v_nested;
}
}
}}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
}
return v_rank;
}
static void sl_guide_constructor(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_arg) {
(void)v_self;
(void)v_site;
(void)v_pattern;
(void)v_arg;
size_t t_30;
size_t t_96;
size_t t_138;
size_t t_175;
ty_Type t_179;
{
if (((sl_is_kind(v_self, v_pattern, sl_KTypeApply()) && sl_is_kind(v_self, v_arg, sl_KCall())) && (t_30 = sl_child(v_self, v_arg, ((size_t)0)), sl_is_kind(v_self, t_30, sl_KName())))) {
{
size_t v_d = sl_template_type(v_self, sl_spelling(v_self, v_pattern, ((size_t)0)));
(void)v_d;
if (((v_d!=((size_t)0)) && (v_d==sl_callable_template(v_self, sl_spelling(v_self, v_arg, ((size_t)0)))))) {
{
sl_begin_types(v_self, v_arg, v_d);
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_pattern);
for (; v_i < stop; ++v_i) {
size_t v_part = sl_child(v_self, v_pattern, v_i);
(void)v_part;
if (sl_is_kind(v_self, v_part, sl_KName())) {
{
size_t v_key = (t_96 = sl_template_of(v_self, v_site), sl_formal(v_self, t_96, sl_text(v_self, v_part)));
(void)v_key;
ty_Type v_t = ((v_key==((size_t)0)) ? sl_type_at(v_self, v_part) : sl_type_argument(v_self, v_site, sub(v_key, ((size_t)1))));
(void)v_t;
if (!eq_Type(v_t, sl_TUnknown())) {
{
(t_138 = sub(v_i, ((size_t)1)), sl_bind_type(v_self, v_arg, t_138, v_t, v_part));
}
}
}
} else {
if ((!sl_unbound(v_self, v_site, v_part))) {
{
sl_copy_pattern(v_self, v_site, v_part);
size_t v_copy = sl_copied_pattern(v_self);
(void)v_copy;
sl_concrete_type(v_self, v_copy);
(t_175 = sub(v_i, ((size_t)1)), t_179 = sl_type_at(v_self, v_copy), sl_bind_type(v_self, v_arg, t_175, t_179, v_part));
}
}
}
}}
}
}
}
}
}
}
static size_t sl_record_template(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_22;
size_t t_58;
size_t t_55;
size_t v_d = ((sl_is_kind(v_self, v_id, sl_KCall()) && (t_22 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_22, sl_KName()))) ? sl_callable_template(v_self, sl_spelling(v_self, v_id, ((size_t)0))) : ((size_t)0));
(void)v_d;
return ((((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KRecord())) && (t_58 = (t_55 = sl_arity(v_self, v_id), add(t_55, ((size_t)1))), (t_58==sl_arity(v_self, v_d)))) ? v_d : ((size_t)0));
}
static void sl_share_fields(Compiler * v_self, size_t v_first, size_t v_peer, size_t v_d, size_t v_pass) {
(void)v_self;
(void)v_first;
(void)v_peer;
(void)v_d;
(void)v_pass;
size_t t_15;
size_t t_45;
size_t t_60;
size_t t_76;
{
if (t_15 = sl_template_of(v_self, v_first), (t_15==((size_t)0))) {
{
sl_begin_types(v_self, v_first, v_d);
}
}
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_first);
for (; v_i < stop; ++v_i) {
size_t v_field = (t_45 = sl_child(v_self, v_d, SL_NEXT_PROVEN(v_i, ((size_t)1))), sl_child(v_self, t_45, ((size_t)1)));
(void)v_field;
(t_60 = sl_child(v_self, v_first, v_i), sl_infer_argument(v_self, v_first, v_field, t_60, v_pass, sl_KValues()));
(t_76 = sl_child(v_self, v_peer, v_i), sl_infer_argument(v_self, v_first, v_field, t_76, v_pass, sl_KValues()));
}}
}
}
static void sl_share_arguments(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_first) {
(void)v_self;
(void)v_site;
(void)v_pattern;
(void)v_first;
size_t t_33;
size_t t_87;
size_t t_84;
size_t t_97;
size_t t_109;
Bytes t_118;
size_t t_165;
{
size_t v_f = sl_template_of(v_self, v_site);
(void)v_f;
if (((sl_is_kind(v_self, v_f, sl_KFunction()) && sl_is_kind(v_self, v_pattern, sl_KName())) && (t_33 = sl_arity(v_self, v_site), (t_33>((size_t)2))))) {
{
size_t v_d = sl_record_template(v_self, v_first);
(void)v_d;
if (v_d!=((size_t)0)) {
{
size_t v_params = sl_child(v_self, v_f, ((size_t)2));
(void)v_params;
{
size_t v_pass = ((size_t)0);
size_t stop = ((size_t)3);
for (; v_pass < stop; ++v_pass) {
size_t v_index = sl_arity(v_self, v_site);
(void)v_index;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_group = sl_child(v_self, v_params, (t_87 = (t_84 = sl_arity(v_self, v_params), sub(t_84, ((size_t)1))), sub(t_87, v_i)));
(void)v_group;
size_t v_n = (t_97 = sl_arity(v_self, v_group), sub(t_97, ((size_t)1)));
(void)v_n;
bool v_relevant = ((t_109 = sl_child(v_self, v_group, v_n), sl_is_kind(v_self, t_109, sl_KName())) && (t_118 = sl_spelling(v_self, v_group, v_n), equal(t_118, sl_text(v_self, v_pattern))));
(void)v_relevant;
{
size_t v_j = ((size_t)0);
size_t stop = v_n;
for (; v_j < stop; ++v_j) {
if (v_index>((size_t)1)) {
{
v_index = sub(v_index, ((size_t)1));
size_t v_peer = sl_child(v_self, v_site, v_index);
(void)v_peer;
if (((v_relevant && (v_peer!=v_first)) && (t_165 = sl_record_template(v_self, v_peer), (t_165==v_d)))) {
{
sl_share_fields(v_self, v_first, v_peer, v_d, v_pass);
}
}
}
}
}}
}}
}}
}
}
}
}
}
}
static void sl_infer_provider(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_arg, size_t v_target) {
(void)v_self;
(void)v_site;
(void)v_pattern;
(void)v_arg;
(void)v_target;
bool t_18;
bool t_54;
size_t t_50;
size_t t_72;
bool t_118;
ty_Type t_103;
size_t t_111;
size_t t_139;
ty_Type t_145;
size_t t_160;
ty_Type t_164;
{
(t_18 = sl_is_kind(v_self, v_arg, sl_KVariable()), sl_need(v_self, t_18, v_arg, SL_BYTES("expected a named callback")));
size_t v_leaf = sl_child(v_self, v_arg, ((size_t)0));
(void)v_leaf;
ty_Type v_local = sl_binding_type(v_self, sl_text(v_self, v_leaf));
(void)v_local;
if (!eq_Type(v_local, sl_TUnknown())) {
{
(t_54 = (t_50 = sl_callback_id(v_self, v_local), (t_50!=((size_t)0))), sl_need(v_self, t_54, v_arg, SL_BYTES("expected a named callback")));
sl_infer_pattern(v_self, v_site, v_pattern, v_local, v_arg);
}
} else {
{
if (t_72 = sl_module_count(v_self), (t_72>((size_t)0))) {
{
sl_resolve_value(v_self, v_leaf, sl_KCall());
}
}
Bytes v_name = sl_text(v_self, v_leaf);
(void)v_name;
size_t v_args = sl_child(v_self, v_target, ((size_t)2));
(void)v_args;
(t_118 = ((t_103 = sl_return_type(v_self, v_name), (!eq_Type(t_103, sl_TUnknown()))) && (t_111 = sl_arg_count(v_self, v_name), (t_111==sl_arity(v_self, v_args)))), sl_need(v_self, t_118, v_arg, SL_BYTES("callback signature mismatch")));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_args);
for (; v_i < stop; ++v_i) {
(t_139 = sl_child(v_self, v_args, v_i), t_145 = sl_argument_type(v_self, v_name, v_i), sl_infer_projected(v_self, v_site, t_139, t_145, v_arg, v_pattern));
}}
(t_160 = sl_child(v_self, v_target, ((size_t)3)), t_164 = sl_return_type(v_self, v_name), sl_infer_projected(v_self, v_site, t_160, t_164, v_arg, v_pattern));
}
}
}
}
static bool sl_copy_argument(const Compiler * v_self, size_t v_d, size_t v_pattern, size_t v_arg) {
(void)v_self;
(void)v_d;
(void)v_pattern;
(void)v_arg;
ty_Type t_60;
size_t v_key = (sl_is_kind(v_self, v_pattern, sl_KName()) ? sl_formal(v_self, v_d, sl_text(v_self, v_pattern)) : ((size_t)0));
(void)v_key;
return ((((v_key!=((size_t)0)) && sl_copy_bound(v_self, v_d, sub(v_key, ((size_t)1)))) && sl_is_kind(v_self, v_arg, sl_KVariable())) && (t_60 = sl_binding_type(v_self, sl_spelling(v_self, v_arg, ((size_t)0))), (!eq_Type(t_60, sl_TUnknown()))));
}
static void sl_infer_argument(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_arg, size_t v_pass, ty_NodeKind v_mode) {
(void)v_self;
(void)v_site;
(void)v_pattern;
(void)v_arg;
(void)v_pass;
(void)v_mode;
ty_Type t_25;
size_t t_41;
ty_Type t_145;
ty_Type t_180;
size_t t_255;
ty_Type t_318;
{
if (((((!sl_is_kind(v_self, v_arg, sl_KLambda())) && (t_25 = sl_inferred_type(v_self, v_arg), (eq_Type(t_25, sl_TUnknown())))) && sl_unbound(v_self, v_site, v_pattern)) && (t_41 = sl_priority(v_self, v_arg), (t_41==v_pass)))) {
{
size_t v_target = (sl_is_kind(v_self, v_pattern, sl_KTypeApply()) ? sl_template_type(v_self, sl_spelling(v_self, v_pattern, ((size_t)0))) : ((size_t)0));
(void)v_target;
if ((((v_target!=((size_t)0)) && sl_is_kind(v_self, v_target, sl_KCallback())) && (sl_is_kind(v_self, v_arg, sl_KVariable()) || (!sl_static_callback(v_self, v_target))))) {
sl_infer_provider(v_self, v_site, v_pattern, v_arg, v_target);
} else {
if (((!sl_compiler_mode(v_self)) && (eq_NodeKind(v_mode, sl_KExclusiveSlice())))) {
{
sl_check_slice_loan(v_self, v_arg, sl_TUnknown(), SL_BYTES(""), ((size_t)0));
(t_145 = sl_element(sl_lent_type(sl_inferred_type(v_self, (sl_lent_range(v_self, v_arg) ? sl_child(v_self, v_arg, ((size_t)0)) : v_arg)))), sl_infer_pattern(v_self, v_site, v_pattern, t_145, v_arg));
}
} else {
if (((!sl_compiler_mode(v_self)) && (eq_NodeKind(v_mode, sl_KBorrowed())))) {
{
sl_check_slice_argument(v_self, v_arg, sl_TUnknown(), SL_BYTES(""), ((size_t)0));
(t_180 = sl_element(sl_inferred_type(v_self, v_arg)), sl_infer_pattern(v_self, v_site, v_pattern, t_180, v_arg));
}
} else {
{
size_t v_d = sl_template_of(v_self, v_site);
(void)v_d;
bool v_storage = sl_owner_pattern(v_self, v_d, v_pattern);
(void)v_storage;
if ((v_storage && sl_is_kind(v_self, v_d, sl_KRecord()))) {
sl_take_owner(v_self, v_arg, sl_TUnknown());
} else {
if (sl_is_kind(v_self, v_arg, sl_KBorrowMut())) {
sl_check_place(v_self, v_arg, sl_TUnknown(), SL_BYTES(""), ((size_t)0));
} else {
if ((((v_storage || (eq_NodeKind(v_mode, sl_KShared()))) || ((!sl_compiler_mode(v_self)) && sl_copy_argument(v_self, v_d, v_pattern, v_arg))) && ((t_255 = sl_path_parts(v_self, v_arg), (t_255>((size_t)0))) || sl_indexed_path(v_self, v_arg)))) {
sl_check_named_path(v_self, v_arg);
} else {
{
sl_share_arguments(v_self, v_site, v_pattern, v_arg);
sl_guide_constructor(v_self, v_site, v_pattern, v_arg);
if (sl_is_kind(v_self, v_d, sl_KRecord())) {
sl_check_init(v_self, v_arg, false, sl_TUnknown());
} else {
sl_check(v_self, v_arg, sl_TUnknown());
}
}
}
}
}
(t_318 = sl_inferred_type(v_self, v_arg), sl_infer_pattern(v_self, v_site, v_pattern, t_318, v_arg));
}
}
}
}
}
}
}
}
static void sl_infer_function(Compiler * v_self, size_t v_site, size_t v_d, ty_Type v_want) {
(void)v_self;
(void)v_site;
(void)v_d;
(void)v_want;
size_t t_25;
size_t t_51;
Bytes t_84;
size_t t_81;
bool t_100;
size_t t_120;
ty_Type t_133;
size_t t_195;
size_t t_191;
size_t t_244;
size_t t_256;
{
size_t v_params = sl_child(v_self, v_d, ((size_t)2));
(void)v_params;
size_t v_given = (t_25 = sl_arity(v_self, v_site), sub(t_25, ((size_t)1)));
(void)v_given;
size_t v_count = ((size_t)0);
(void)v_count;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
v_count = add(v_count, (t_51 = sl_arity(v_self, sl_child(v_self, v_params, v_i)), sub(t_51, ((size_t)1))));
}}
bool v_skip = (((v_given<v_count) && (v_given==sub(v_count, ((size_t)1)))) && (t_84 = (t_81 = sl_child(v_self, v_params, ((size_t)0)), sl_spelling(v_self, t_81, ((size_t)0))), equal(t_84, SL_BYTES("self"))));
(void)v_skip;
(t_100 = ((v_given==v_count) || v_skip), sl_need(v_self, t_100, v_site, SL_BYTES("wrong number of arguments")));
if (!eq_Type(v_want, sl_TUnknown())) {
{
(t_120 = sl_child(v_self, v_d, ((size_t)3)), sl_infer_pattern(v_self, v_site, t_120, v_want, v_site));
}
}
if ((v_skip && (t_133 = sl_binding_type(v_self, SL_BYTES("self")), (!eq_Type(t_133, sl_TUnknown()))))) {
{
size_t v_g = sl_child(v_self, v_params, ((size_t)0));
(void)v_g;
ty_Type v_receiver = sl_read_type(sl_binding_type(v_self, SL_BYTES("self")));
(void)v_receiver;
ty_Type v_t = (((sl_is_kind(v_self, v_g, sl_KBorrowed()) || sl_is_kind(v_self, v_g, sl_KExclusiveSlice())) && sl_vector_view(v_receiver)) ? sl_element(v_receiver) : v_receiver);
(void)v_t;
(t_195 = sl_child(v_self, v_g, (t_191 = sl_arity(v_self, v_g), sub(t_191, ((size_t)1)))), sl_infer_pattern(v_self, v_site, t_195, v_t, v_site));
}
}
{
size_t v_pass = ((size_t)0);
size_t stop = (sl_compiler_mode(v_self) ? ((size_t)4) : ((size_t)5));
for (; v_pass < stop; ++v_pass) {
size_t v_index = (v_skip ? ((size_t)0) : ((size_t)1));
(void)v_index;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_group = sl_child(v_self, v_params, v_i);
(void)v_group;
size_t v_pattern = sl_child(v_self, v_group, (t_244 = sl_arity(v_self, v_group), sub(t_244, ((size_t)1))));
(void)v_pattern;
{
size_t v_j = ((size_t)0);
size_t stop = (t_256 = sl_arity(v_self, v_group), sub(t_256, ((size_t)1)));
for (; v_j < stop; ++v_j) {
if (v_index>((size_t)0)) {
{
size_t v_arg = sl_child(v_self, v_site, v_index);
(void)v_arg;
if (v_pass<((size_t)4)) {
sl_infer_argument(v_self, v_site, v_pattern, v_arg, v_pass, sl_node_kind(v_self, v_group));
} else {
if (sl_is_kind(v_self, v_arg, sl_KLambda())) {
{
sl_infer_lambda(v_self, v_site, v_pattern, v_arg);
}
}
}
}
}
v_index = add(v_index, ((size_t)1));
}}
}}
}}
}
}
static void sl_infer_data(Compiler * v_self, size_t v_site, size_t v_d, size_t v_variant, ty_Type v_want) {
(void)v_self;
(void)v_site;
(void)v_d;
(void)v_variant;
(void)v_want;
size_t t_29;
ty_Type t_56;
bool t_90;
size_t t_84;
size_t t_99;
size_t t_117;
size_t t_123;
bool t_146;
size_t t_140;
size_t t_137;
size_t t_179;
size_t t_176;
size_t t_185;
{
size_t v_expected = sl_type_id(v_self, v_want);
(void)v_expected;
if (((v_expected!=((size_t)0)) && (t_29 = sl_template_of(v_self, v_expected), (t_29==v_d)))) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, sl_child(v_self, v_d, ((size_t)1)));
for (; v_i < stop; ++v_i) {
(t_56 = sl_type_argument(v_self, v_expected, v_i), sl_bind_type(v_self, v_site, v_i, t_56, v_site));
}}
}
}
if (v_variant!=((size_t)0)) {
{
size_t v_item = sl_child(v_self, v_d, add(v_variant, ((size_t)1)));
(void)v_item;
(t_90 = (t_84 = sl_arity(v_self, v_site), (t_84==sl_arity(v_self, v_item))), sl_need(v_self, t_90, v_site, SL_BYTES("wrong number of constructor arguments")));
if (t_99 = sl_arity(v_self, v_item), (t_99==((size_t)2))) {
{
{
size_t v_pass = ((size_t)0);
size_t stop = ((size_t)4);
for (; v_pass < stop; ++v_pass) {
(t_117 = sl_child(v_self, v_item, ((size_t)1)), t_123 = sl_child(v_self, v_site, ((size_t)1)), sl_infer_argument(v_self, v_site, t_117, t_123, v_pass, sl_KValues()));
}}
}
}
}
} else {
{
(t_146 = (t_140 = (t_137 = sl_arity(v_self, v_site), add(t_137, ((size_t)1))), (t_140==sl_arity(v_self, v_d))), sl_need(v_self, t_146, v_site, SL_BYTES("wrong number of constructor arguments")));
{
size_t v_pass = ((size_t)0);
size_t stop = ((size_t)4);
for (; v_pass < stop; ++v_pass) {
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_site);
for (; v_i < stop; ++v_i) {
(t_179 = (t_176 = sl_child(v_self, v_d, SL_NEXT_PROVEN(v_i, ((size_t)1))), sl_child(v_self, t_176, ((size_t)1))), t_185 = sl_child(v_self, v_site, v_i), sl_infer_argument(v_self, v_site, t_179, t_185, v_pass, sl_KValues()));
}}
}}
}
}
}
}
static void sl_concrete_argument(Compiler * v_self, size_t v_arg, ty_Type v_t, Bytes v_name, size_t v_index) {
(void)v_self;
(void)v_arg;
(void)v_t;
(void)v_name;
(void)v_index;
bool t_25;
ty_Type t_34;
ty_Type t_53;
ty_Span t_64;
Bytes t_72;
Bytes t_78;
{
(t_25 = (!sl_is_kind(v_self, v_arg, sl_KBorrowMut())), sl_need(v_self, t_25, v_arg, SL_BYTES("unexpected mut argument")));
if (t_34 = sl_inferred_type(v_self, v_arg), (eq_Type(t_34, sl_TUnknown()))) {
sl_check_as(v_self, v_arg, v_t, v_name, v_index);
} else {
if ((!(t_53 = sl_inferred_type(v_self, v_arg), sl_same_type(t_53, v_t)))) {
{
(t_64 = sl_source_span(v_self, sl_NodeId(v_arg)), t_72 = sl_diagnostic_type(v_self, v_t), t_78 = sl_diagnostic_type(v_self, sl_inferred_type(v_self, v_arg)), sl_report(v_self, t_64, SL_BYTES("argument_type"), SL_BYTES("type mismatch"), t_72, t_78, v_name, v_index));
}
}
}
}
}
static void sl_check_generic(Compiler * v_self, size_t v_site, ty_Type v_want) {
(void)v_self;
(void)v_site;
(void)v_want;
bool t_38;
bool t_65;
size_t t_74;
bool t_182;
size_t t_176;
size_t t_191;
size_t t_202;
ty_Type t_208;
{
size_t v_callee = sl_child(v_self, v_site, ((size_t)0));
(void)v_callee;
Bytes v_name = sl_call_name(v_self, v_callee);
(void)v_name;
size_t v_d = sl_callable_template(v_self, v_name);
(void)v_d;
(t_38 = (v_d!=((size_t)0)), sl_need(v_self, t_38, v_callee, SL_BYTES("expected a generic function or constructor")));
size_t v_variant = sl_generic_variant(v_self, v_d, v_name);
(void)v_variant;
(t_65 = (sl_is_kind(v_self, v_site, sl_KCall()) || (v_variant!=((size_t)0))), sl_need(v_self, t_65, v_site, SL_BYTES("expected a call")));
if (t_74 = sl_template_of(v_self, v_site), (t_74==((size_t)0))) {
{
sl_begin_types(v_self, v_site, v_d);
}
}
if (sl_is_kind(v_self, v_callee, sl_KTypeApply())) {
sl_explicit_types(v_self, v_site, v_callee);
} else {
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
sl_infer_function(v_self, v_site, v_d, v_want);
} else {
sl_infer_data(v_self, v_site, v_d, v_variant, v_want);
}
}
sl_complete_instance(v_self, v_site);
size_t v_copy = sl_instance(v_self, v_site);
(void)v_copy;
Bytes v_key = sl_spelling(v_self, v_copy, ((size_t)0));
(void)v_key;
if (v_variant==((size_t)0)) {
{
sl_rename_node(v_self, v_callee, v_key);
sl_check_call(v_self, sl_call_site(v_self, sl_NodeId(v_site)));
}
} else {
{
size_t v_item = sl_child(v_self, v_copy, v_variant);
(void)v_item;
(t_182 = (t_176 = sl_arity(v_self, v_site), (t_176==sl_arity(v_self, v_item))), sl_need(v_self, t_182, v_site, SL_BYTES("wrong number of constructor arguments")));
if (t_191 = sl_arity(v_self, v_item), (t_191==((size_t)2))) {
{
(t_202 = sl_child(v_self, v_site, ((size_t)1)), t_208 = sl_child_type(v_self, v_item, ((size_t)1)), sl_concrete_argument(v_self, t_202, t_208, v_name, ((size_t)1)));
}
}
sl_rename_node(v_self, v_callee, v_name);
sl_set_fact(v_self, v_callee, sl_GenericCase());
if (sl_is_kind(v_self, v_site, sl_KCall())) {
{
sl_set_receiver(v_self, v_site, false);
}
}
sl_annotate(v_self, v_site, sl_parse_type(v_key));
}
}
}
}
static void sl_emit_generic_case(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_37;
size_t t_46;
{
size_t v_d = sl_type_id(v_self, sl_inferred_type(v_self, v_id));
(void)v_d;
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_name;
sl_render(v_self, v_id, SL_BYTES("(($T){.tag="));
(t_37 = sl_variant_index(v_self, v_d, v_name), sl_digits(v_self, t_37, ((size_t)10), ((size_t)1)));
if (t_46 = sl_arity(v_self, v_id), (t_46==((size_t)2))) {
{
sl_write(v_self, SL_BYTES(",.data.p_"));
sl_write(v_self, v_name);
sl_render(v_self, v_id, SL_BYTES("=$1"));
}
}
sl_write(v_self, SL_BYTES("})"));
}
}
static ty_IntegerSpec sl_integer_spec(ty_Type v_t, bool v_small) {
(void)v_t;
(void)v_small;
Bytes t_22;
return ((eq_Type(v_t, sl_TUsize())) ? (t_22 = (v_small ? SL_BYTES("4294967295") : SL_BYTES("18446744073709551615")), sl_IntegerSpec(t_22, SL_BYTES(""))) : ((eq_Type(v_t, sl_TU8())) ? sl_IntegerSpec(SL_BYTES("255"), SL_BYTES("")) : ((eq_Type(v_t, sl_TU16())) ? sl_IntegerSpec(SL_BYTES("65535"), SL_BYTES("")) : ((eq_Type(v_t, sl_TU32())) ? sl_IntegerSpec(SL_BYTES("4294967295"), SL_BYTES("")) : ((eq_Type(v_t, sl_TU64())) ? sl_IntegerSpec(SL_BYTES("18446744073709551615"), SL_BYTES("")) : ((eq_Type(v_t, sl_TI8())) ? sl_IntegerSpec(SL_BYTES("127"), SL_BYTES("128")) : ((eq_Type(v_t, sl_TI16())) ? sl_IntegerSpec(SL_BYTES("32767"), SL_BYTES("32768")) : ((eq_Type(v_t, sl_TI32())) ? sl_IntegerSpec(SL_BYTES("2147483647"), SL_BYTES("2147483648")) : ((eq_Type(v_t, sl_TI64())) ? sl_IntegerSpec(SL_BYTES("9223372036854775807"), SL_BYTES("9223372036854775808")) : ((eq_Type(v_t, sl_TIsize())) ? (v_small ? sl_IntegerSpec(SL_BYTES("2147483647"), SL_BYTES("2147483648")) : sl_IntegerSpec(SL_BYTES("9223372036854775807"), SL_BYTES("9223372036854775808"))) : sl_IntegerSpec(SL_BYTES(""), SL_BYTES(""))))))))))));
}
static bool sl_integer_type(ty_Type v_t) {
(void)v_t;
Bytes t_12;
return (t_12 = (sl_integer_spec(v_t, false)).f_positive, !equal(t_12, SL_BYTES("")));
}
static bool sl_signed_integer(ty_Type v_t) {
(void)v_t;
Bytes t_12;
return (t_12 = (sl_integer_spec(v_t, false)).f_negative, !equal(t_12, SL_BYTES("")));
}
static bool sl_integer_output(Bytes v_name) {
(void)v_name;
return (equal(v_name, SL_BYTES("print_num")) || equal(v_name, SL_BYTES("write_num")));
}
static bool sl_integer_primitive(Bytes v_name) {
(void)v_name;
return (sl_integer_output(v_name) || sl_integer_type(sl_parse_type(v_name)));
}
static bool sl_arithmetic_type(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
return (((eq_Type(v_t, sl_TUsize())) || (eq_Type(v_t, sl_TF64()))) || ((!sl_compiler_mode(v_self)) && sl_integer_type(v_t)));
}
static bool sl_whole_number(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
return (sl_integer_type(v_t) && sl_arithmetic_type(v_self, v_t));
}
static void sl_check_literal(Compiler * v_self, size_t v_id, ty_Type v_t, bool v_negative) {
(void)v_self;
(void)v_id;
(void)v_t;
(void)v_negative;
bool t_67;
Bytes t_63;
{
ty_IntegerSpec v_spec = sl_integer_spec(v_t, (sl_compiler_mode(v_self) || sl_small_target(v_self)));
(void)v_spec;
Bytes v_bound = (v_negative ? v_spec.f_negative : v_spec.f_positive);
(void)v_bound;
size_t v_literal = (v_negative ? sl_child(v_self, v_id, ((size_t)0)) : v_id);
(void)v_literal;
(t_67 = (!equal(v_bound, SL_BYTES("")) && (t_63 = sl_spelling(v_self, v_literal, ((size_t)0)), sl_fits(t_63, v_bound))), sl_need(v_self, t_67, v_id, SL_BYTES("integer literal out of range")));
if (v_negative) {
{
sl_annotate(v_self, v_literal, v_t);
}
}
sl_annotate(v_self, v_id, v_t);
}
}
static void sl_check_minus(Compiler * v_self, size_t v_id, ty_Type v_want) {
(void)v_self;
(void)v_id;
(void)v_want;
ty_Type t_37;
size_t t_50;
bool t_85;
{
size_t v_arg = sl_child(v_self, v_id, ((size_t)0));
(void)v_arg;
if (sl_is_kind(v_self, v_arg, sl_KNumber())) {
(t_37 = (sl_integer_type(v_want) ? v_want : sl_TI64()), sl_check_literal(v_self, v_id, t_37, true));
} else {
{
ty_Type v_hint = (sl_arithmetic_type(v_self, v_want) ? v_want : ((t_50 = sl_priority(v_self, v_arg), (t_50==((size_t)2))) ? sl_TI64() : sl_TUnknown()));
(void)v_hint;
sl_check(v_self, v_arg, v_hint);
ty_Type v_t = sl_inferred_type(v_self, v_arg);
(void)v_t;
(t_85 = (sl_signed_integer(v_t) || (eq_Type(v_t, sl_TF64()))), sl_need(v_self, t_85, v_id, SL_BYTES("negation requires a signed integer or f64")));
sl_annotate(v_self, v_id, v_t);
}
}
}
}
static void sl_check_integer_argument(Compiler * v_self, size_t v_arg, Bytes v_name) {
(void)v_self;
(void)v_arg;
(void)v_name;
size_t t_31;
ty_Type t_56;
ty_Span t_79;
Bytes t_89;
{
bool v_literal = (sl_is_kind(v_self, v_arg, sl_KNumber()) || (sl_is_kind(v_self, v_arg, sl_KMinus()) && (t_31 = sl_child(v_self, v_arg, ((size_t)0)), sl_is_kind(v_self, t_31, sl_KNumber()))));
(void)v_literal;
(t_56 = ((v_literal && sl_integer_type(sl_parse_type(v_name))) ? sl_parse_type(v_name) : sl_TUnknown()), sl_check_as(v_self, v_arg, t_56, v_name, ((size_t)1)));
ty_Type v_t = sl_inferred_type(v_self, v_arg);
(void)v_t;
if ((!sl_integer_type(v_t))) {
{
(t_79 = sl_source_span(v_self, sl_NodeId(v_arg)), t_89 = sl_diagnostic_type(v_self, v_t), sl_report(v_self, t_79, SL_BYTES("argument_type"), SL_BYTES("type mismatch"), SL_BYTES("integer"), t_89, v_name, ((size_t)1)));
}
}
}
}
static void sl_check_conversion(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_25;
size_t t_21;
size_t t_37;
{
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_name;
(t_25 = (t_21 = sl_arity(v_self, v_id), (t_21==((size_t)2))), sl_need(v_self, t_25, v_id, SL_BYTES("wrong number of arguments")));
(t_37 = sl_child(v_self, v_id, ((size_t)1)), sl_check_integer_argument(v_self, t_37, v_name));
sl_set_receiver(v_self, v_id, false);
sl_annotate(v_self, v_id, sl_parse_type(v_name));
}
}
static void sl_emit_integer_literal(Compiler * v_self, size_t v_id, bool v_negative) {
(void)v_self;
(void)v_id;
(void)v_negative;
size_t t_24;
size_t t_71;
uint8_t t_80;
{
Bytes v_s = (t_24 = (v_negative ? sl_child(v_self, v_id, ((size_t)0)) : v_id), sl_spelling(v_self, t_24, ((size_t)0)));
(void)v_s;
ty_Type v_t = sl_inferred_type(v_self, v_id);
(void)v_t;
if ((sl_compiler_mode(v_self) || (((eq_Type(v_t, sl_TUsize())) && (!sl_fits(v_s, SL_BYTES("0")))) && sl_fits(v_s, SL_BYTES("9223372036854775807"))))) {
sl_decimal(v_self, v_s);
} else {
{
size_t v_i = ((size_t)0);
(void)v_i;
while (((t_71 = add(v_i, ((size_t)1)), (t_71<v_s.len)) && (t_80 = at(v_s, v_i), (t_80==((size_t)48))))) {
size_t before = sub(v_s.len, v_i);
v_i = add(v_i, ((size_t)1));
progress(v_s.len, before, v_i);
}
Bytes v_digits = slice(v_s, v_i, v_s.len);
(void)v_digits;
sl_render(v_self, v_id, SL_BYTES("(($T){"));
if ((v_negative && equal(v_digits, SL_BYTES("9223372036854775808")))) {
sl_write(v_self, SL_BYTES("INT64_MIN"));
} else {
if (((eq_Type(v_t, sl_TU64())) || (eq_Type(v_t, sl_TUsize())))) {
{
sl_write(v_self, SL_BYTES("UINT64_C("));
sl_write(v_self, v_digits);
sl_write(v_self, SL_BYTES(")"));
}
} else {
{
if (v_negative) {
{
sl_write(v_self, SL_BYTES("-"));
}
}
sl_write(v_self, v_digits);
}
}
}
sl_write(v_self, SL_BYTES("})"));
}
}
}
}
static bool sl_integer_mode(Bytes v_op) {
(void)v_op;
return ((((((((equal(v_op, SL_BYTES("+\077")) || equal(v_op, SL_BYTES("-\077"))) || equal(v_op, SL_BYTES("*\077"))) || equal(v_op, SL_BYTES("+%"))) || equal(v_op, SL_BYTES("-%"))) || equal(v_op, SL_BYTES("*%"))) || equal(v_op, SL_BYTES("+|"))) || equal(v_op, SL_BYTES("-|"))) || equal(v_op, SL_BYTES("*|")));
}
static bool sl_fallible_integer(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes v_op = (sl_is_kind(v_self, v_id, sl_KBinary()) ? sl_spelling(v_self, v_id, ((size_t)1)) : SL_BYTES(""));
(void)v_op;
return ((equal(v_op, SL_BYTES("+\077")) || equal(v_op, SL_BYTES("-\077"))) || equal(v_op, SL_BYTES("*\077")));
}
static void sl_check_integer_mode(Compiler * v_self, size_t v_id, ty_Type v_want) {
(void)v_self;
(void)v_id;
(void)v_want;
bool t_21;
size_t t_33;
size_t t_39;
bool t_64;
{
(t_21 = ((!sl_compiler_mode(v_self)) || (!sl_fallible_integer(v_self, v_id))), sl_need(v_self, t_21, v_id, SL_BYTES("fallible arithmetic is unavailable in compiler mode")));
(t_33 = sl_child(v_self, v_id, ((size_t)0)), t_39 = sl_child(v_self, v_id, ((size_t)2)), sl_check_pair(v_self, t_33, t_39, (sl_integer_type(v_want) ? v_want : sl_TUnknown())));
ty_Type v_t = sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0)));
(void)v_t;
(t_64 = sl_whole_number(v_self, v_t), sl_need(v_self, t_64, v_id, SL_BYTES("explicit arithmetic modes require integers")));
if (sl_fallible_integer(v_self, v_id)) {
sl_arithmetic_result(v_self, v_id, v_t);
} else {
sl_annotate(v_self, v_id, v_t);
}
}
}
static void sl_emit_integer_mode(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_45;
{
Bytes v_op = sl_spelling(v_self, v_id, ((size_t)1));
(void)v_op;
if (sl_fallible_integer(v_self, v_id)) {
sl_render(v_self, v_id, SL_BYTES("slop_try_$T"));
} else {
{
sl_write(v_self, SL_BYTES("slop_int_"));
sl_write(v_self, sl_type_key(sl_inferred_type(v_self, v_id)));
sl_write(v_self, ((t_45 = slice(v_op, ((size_t)1), ((size_t)2)), equal(t_45, SL_BYTES("%"))) ? SL_BYTES("_wrap") : SL_BYTES("_sat")));
}
}
Bytes v_sign = slice(v_op, ((size_t)0), ((size_t)1));
(void)v_sign;
sl_render(v_self, v_id, (equal(v_sign, SL_BYTES("+")) ? SL_BYTES("_add($0, $2)") : (equal(v_sign, SL_BYTES("-")) ? SL_BYTES("_sub($0, $2)") : SL_BYTES("_mul($0, $2)"))));
}
}
static bool sl_shift(Bytes v_op) {
(void)v_op;
return (equal(v_op, SL_BYTES("<<")) || equal(v_op, SL_BYTES(">>")));
}
static bool sl_bitwise(Bytes v_op) {
(void)v_op;
return (((equal(v_op, SL_BYTES("&")) || equal(v_op, SL_BYTES("|"))) || equal(v_op, SL_BYTES("^"))) || sl_shift(v_op));
}
static bool sl_machine_op(Bytes v_op) {
(void)v_op;
return (sl_integer_mode(v_op) || sl_bitwise(v_op));
}
static bool sl_is_shift(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
return (sl_is_kind(v_self, v_id, sl_KBinary()) && sl_shift(sl_spelling(v_self, v_id, ((size_t)1))));
}
static void sl_check_bitwise(Compiler * v_self, size_t v_id, ty_Type v_want) {
(void)v_self;
(void)v_id;
(void)v_want;
bool t_61;
bool t_87;
{
ty_Type v_hint = (sl_integer_type(v_want) ? v_want : sl_TUnknown());
(void)v_hint;
size_t v_first = sl_child(v_self, v_id, ((size_t)0));
(void)v_first;
size_t v_last = sl_child(v_self, v_id, ((size_t)2));
(void)v_last;
if (sl_is_shift(v_self, v_id)) {
{
sl_check(v_self, v_first, v_hint);
sl_check(v_self, v_last, sl_TUnknown());
(t_61 = sl_integer_type(sl_inferred_type(v_self, v_last)), sl_need(v_self, t_61, v_last, SL_BYTES("a shift count must be an integer")));
}
} else {
sl_check_pair(v_self, v_first, v_last, v_hint);
}
ty_Type v_t = sl_inferred_type(v_self, v_first);
(void)v_t;
(t_87 = sl_whole_number(v_self, v_t), sl_need(v_self, t_87, v_id, SL_BYTES("bitwise operators require integers")));
sl_annotate(v_self, v_id, v_t);
}
}
static void sl_check_complement(Compiler * v_self, size_t v_id, ty_Type v_want) {
(void)v_self;
(void)v_id;
(void)v_want;
bool t_43;
{
size_t v_arg = sl_child(v_self, v_id, ((size_t)0));
(void)v_arg;
sl_check(v_self, v_arg, (sl_integer_type(v_want) ? v_want : sl_TUnknown()));
ty_Type v_t = sl_inferred_type(v_self, v_arg);
(void)v_t;
(t_43 = sl_whole_number(v_self, v_t), sl_need(v_self, t_43, v_id, SL_BYTES("bitwise operators require integers")));
sl_annotate(v_self, v_id, v_t);
}
}
static void sl_emit_bitwise(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
{
Bytes v_op = sl_spelling(v_self, v_id, ((size_t)1));
(void)v_op;
sl_write(v_self, SL_BYTES("slop_int_"));
sl_write(v_self, sl_type_key(sl_inferred_type(v_self, v_id)));
sl_render(v_self, v_id, (equal(v_op, SL_BYTES("&")) ? SL_BYTES("_and($0, $2)") : (equal(v_op, SL_BYTES("|")) ? SL_BYTES("_or($0, $2)") : (equal(v_op, SL_BYTES("^")) ? SL_BYTES("_xor($0, $2)") : (equal(v_op, SL_BYTES("<<")) ? SL_BYTES("_shl($0, (uint64_t)$2)") : SL_BYTES("_shr($0, (uint64_t)$2)"))))));
}
}
static void sl_emit_integer_op(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_65;
Bytes t_140;
Bytes t_156;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if (((eq_NodeKind(v_k, sl_KBinary())) && sl_integer_mode(sl_spelling(v_self, v_id, ((size_t)1))))) {
sl_emit_integer_mode(v_self, v_id);
} else {
if (((eq_NodeKind(v_k, sl_KBinary())) && sl_bitwise(sl_spelling(v_self, v_id, ((size_t)1))))) {
sl_emit_bitwise(v_self, v_id);
} else {
if (((eq_NodeKind(v_k, sl_KMinus())) && (t_65 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_65, sl_KNumber())))) {
sl_emit_integer_literal(v_self, v_id, true);
} else {
{
sl_write(v_self, SL_BYTES("slop_int_"));
sl_write(v_self, sl_type_key(sl_inferred_type(v_self, v_id)));
if (eq_NodeKind(v_k, sl_KMinus())) {
sl_render(v_self, v_id, SL_BYTES("_neg($0)"));
} else {
if (eq_NodeKind(v_k, sl_KComplement())) {
sl_render(v_self, v_id, SL_BYTES("_not($0)"));
} else {
if (eq_NodeKind(v_k, sl_KAdd())) {
sl_render(v_self, v_id, SL_BYTES("_add($0, $1)"));
} else {
if (eq_NodeKind(v_k, sl_KSub())) {
sl_render(v_self, v_id, SL_BYTES("_sub($0, $1)"));
} else {
if ((t_140 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_140, SL_BYTES("*")))) {
sl_render(v_self, v_id, SL_BYTES("_mul($0, $2)"));
} else {
if ((t_156 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_156, SL_BYTES("/")))) {
sl_render(v_self, v_id, SL_BYTES("_div($0, $2)"));
} else {
sl_render(v_self, v_id, SL_BYTES("_rem($0, $2)"));
}
}
}
}
}
}
}
}
}
}
}
}
static void sl_emit_integer_call(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
{
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_name;
ty_Type v_t = sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)1)));
(void)v_t;
if (sl_same_type(v_t, sl_parse_type(v_name))) {
sl_render(v_self, v_id, SL_BYTES("$1"));
} else {
{
sl_write(v_self, SL_BYTES("slop_int_"));
if (equal(v_name, SL_BYTES("print_num"))) {
sl_write(v_self, SL_BYTES("print_"));
} else {
if (equal(v_name, SL_BYTES("write_num"))) {
sl_write(v_self, SL_BYTES("write_"));
} else {
{
sl_write(v_self, v_name);
sl_write(v_self, SL_BYTES("_from_"));
}
}
}
sl_render(v_self, v_id, (sl_signed_integer(v_t) ? SL_BYTES("signed($1)") : SL_BYTES("unsigned($1)")));
}
}
}
}
static ty_NodeId sl_child_at(const Compiler * v_self, ty_NodeId v_parent, ty_ChildIndex v_index) {
(void)v_self;
(void)v_parent;
(void)v_index;
size_t t_16;
return sl_NodeId((t_16 = v_parent.f_raw, sl_child(v_self, t_16, v_index.f_raw)));
}
static ty_Span sl_source_span(const Compiler * v_self, ty_NodeId v_node) {
(void)v_self;
(void)v_node;
ty_FileId t_16;
ty_ByteOffset t_23;
return (t_16 = sl_FileId(sl_module_of(v_self, v_node.f_raw)), t_23 = sl_ByteOffset(sl_source_start(v_self, v_node.f_raw)), sl_Span(t_16, t_23, sl_ByteOffset(sl_source_end(v_self, v_node.f_raw))));
}
static void sl_report(Compiler * v_self, ty_Span v_span, Bytes v_code, Bytes v_message, Bytes v_expected, Bytes v_actual, Bytes v_callee, size_t v_argument) {
(void)v_self;
(void)v_span;
(void)v_code;
(void)v_message;
(void)v_expected;
(void)v_actual;
(void)v_callee;
(void)v_argument;
size_t t_24;
size_t t_29;
size_t t_34;
(t_24 = (v_span.f_file).f_raw, t_29 = (v_span.f_start).f_raw, t_34 = (v_span.f_end).f_raw, sl_problem(v_self, t_24, t_29, t_34, v_code, v_message, v_expected, v_actual, v_callee, v_argument));
}
static size_t sl_first_declaration(const Compiler * v_self) {
(void)v_self;
return (sl_compiler_mode(v_self) ? ((size_t)1) : ((size_t)0));
}
static size_t sl_scan_declarations(const Compiler * v_self, Bytes v_name, bool v_types) {
(void)v_self;
(void)v_name;
(void)v_types;
size_t t_42;
Bytes t_72;
Bytes t_118;
size_t v_program = sl_root(v_self);
(void)v_program;
size_t v_i = sl_first_declaration(v_self);
(void)v_i;
size_t v_found = ((size_t)0);
(void)v_found;
while (((v_i<sl_arity(v_self, v_program)) && (v_found==((size_t)0)))) {
size_t before = (t_42 = sl_arity(v_self, v_program), sub(t_42, v_i));
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
ty_NodeKind v_k = sl_node_kind(v_self, v_d);
(void)v_k;
if ((v_types && (eq_NodeKind(v_k, sl_KTypeApply())))) {
{
if ((t_72 = sl_text(v_self, v_d), equal(t_72, v_name))) {
{
v_found = v_d;
}
}
}
} else {
if (((v_types ? (((eq_NodeKind(v_k, sl_KTags())) || (eq_NodeKind(v_k, sl_KRecord()))) || (eq_NodeKind(v_k, sl_KCallback()))) : (eq_NodeKind(v_k, sl_KFunction()))) && (t_118 = sl_spelling(v_self, v_d, ((size_t)0)), equal(t_118, v_name)))) {
{
v_found = v_d;
}
}
}
v_i = add(v_i, ((size_t)1));
require((t_42 = sl_arity(v_self, v_program), sub(t_42, v_i)) < before, "loop measure did not decrease");
}
return v_found;
}
static ty_0G1 sl_function_id(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
size_t v_found = sl_declaration_id(v_self, v_name, false);
(void)v_found;
return ((v_found==((size_t)0)) ? ((ty_0G1){.tag=1}) : ((ty_0G1){.tag=2,.data.p_Some=sl_NodeId(v_found)}));
}
static bool sl_core_type(ty_Type v_t) {
(void)v_t;
return ((((((eq_Type(v_t, sl_TUnit())) || (eq_Type(v_t, sl_TBool()))) || (eq_Type(v_t, sl_TBytes()))) || (eq_Type(v_t, sl_TByteVec()))) || (eq_Type(v_t, sl_TByteView()))) || sl_core_callable(v_t));
}
static bool sl_core_callable(ty_Type v_t) {
(void)v_t;
return (((eq_Type(v_t, sl_TF64())) || (eq_Type(v_t, sl_TNamed(SL_BYTES("Vec"))))) || sl_integer_type(v_t));
}
static void sl_bind_symbol(Compiler * v_self, size_t v_file, size_t v_d, size_t v_site, size_t v_parent) {
(void)v_self;
(void)v_file;
(void)v_d;
(void)v_site;
(void)v_parent;
size_t t_36;
bool t_64;
bool t_152;
size_t t_147;
size_t t_159;
bool t_233;
{
size_t v_node = sl_child(v_self, v_d, ((size_t)0));
(void)v_node;
Bytes v_name = sl_original(v_self, v_node);
(void)v_name;
ty_NodeKind v_k = sl_node_kind(v_self, v_d);
(void)v_k;
bool v_local = (t_36 = sl_module_of(v_self, v_d), (t_36==v_file));
(void)v_local;
if (v_local) {
{
(t_64 = (!equal(v_name, SL_BYTES("main")) || ((v_file==((size_t)0)) && (eq_NodeKind(v_k, sl_KFunction())))), sl_need(v_self, t_64, v_node, SL_BYTES("main must be a function in the entry file")));
ty_Type v_known = sl_parse_type(v_name);
(void)v_known;
if ((sl_core_callable(v_known) || ((!eq_NodeKind(v_k, sl_KVariant())) && sl_core_type(v_known)))) {
{
sl_taken(v_self, v_node, v_name, SL_BYTES("type"));
}
}
if (sl_parallel_fold(v_name)) {
{
sl_taken(v_self, v_node, v_name, SL_BYTES("parallel operation"));
}
}
}
}
size_t v_t = sl_lookup(v_self, v_file, v_name, true);
(void)v_t;
(t_152 = (((v_t==((size_t)0)) || (v_t==v_parent)) && (t_147 = sl_lookup(v_self, v_file, v_name, false), (t_147==((size_t)0)))), t_159 = (v_local ? v_node : v_site), sl_need(v_self, t_152, t_159, (v_local ? SL_BYTES("duplicate declaration") : SL_BYTES("duplicate or conflicting import"))));
if ((((eq_NodeKind(v_k, sl_KTags())) || (eq_NodeKind(v_k, sl_KRecord()))) || (eq_NodeKind(v_k, sl_KCallback())))) {
{
sl_add_binding(v_self, v_file, v_name, true, v_d);
}
}
if (eq_NodeKind(v_k, sl_KTags())) {
{
{
size_t v_i = (sl_generic(v_self, v_d) ? ((size_t)2) : ((size_t)1));
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_v = sl_child(v_self, v_d, v_i);
(void)v_v;
(t_233 = sl_is_kind(v_self, v_v, sl_KVariant()), sl_need(v_self, t_233, v_v, SL_BYTES("expected a variant")));
sl_bind_symbol(v_self, v_file, v_v, v_site, v_d);
}}
}
} else {
if (!eq_NodeKind(v_k, sl_KCallback())) {
{
sl_add_binding(v_self, v_file, v_name, false, v_d);
}
}
}
if ((v_local && !equal(v_name, SL_BYTES("main")))) {
{
sl_qualify(v_self, v_node, v_file);
}
}
}
}
static void sl_import_symbols(Compiler * v_self, size_t v_file, size_t v_id) {
(void)v_self;
(void)v_file;
(void)v_id;
bool t_79;
size_t t_74;
bool t_92;
bool t_102;
{
size_t v_target = sl_use_target(v_self, v_id);
(void)v_target;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_site = sl_child(v_self, v_id, v_i);
(void)v_site;
Bytes v_name = sl_original(v_self, v_site);
(void)v_name;
size_t v_t = sl_lookup(v_self, v_target, v_name, true);
(void)v_t;
size_t v_d = ((v_t!=((size_t)0)) ? v_t : sl_lookup(v_self, v_target, v_name, false));
(void)v_d;
(t_79 = ((v_d!=((size_t)0)) && (t_74 = sl_module_of(v_self, v_d), (t_74==v_target))), sl_need(v_self, t_79, v_site, SL_BYTES("unknown import")));
(t_92 = (!sl_is_kind(v_self, v_d, sl_KVariant())), sl_need(v_self, t_92, v_site, SL_BYTES("import the type instead of a constructor")));
(t_102 = sl_is_public(v_self, v_d), sl_need(v_self, t_102, v_site, SL_BYTES("private declaration")));
sl_bind_symbol(v_self, v_file, v_d, v_site, ((size_t)0));
}}
}
}
static void sl_resolve_type(Compiler * v_self, size_t v_d, size_t v_node, bool v_published) {
(void)v_self;
(void)v_d;
(void)v_node;
(void)v_published;
Bytes t_30;
size_t t_49;
size_t t_70;
size_t t_87;
size_t t_98;
bool t_139;
{
Bytes v_name = sl_original(v_self, v_node);
(void)v_name;
if (sl_is_kind(v_self, v_node, sl_KTypeApply())) {
{
if (((t_30 = sl_spelling(v_self, v_node, ((size_t)0)), !equal(t_30, SL_BYTES("Result"))) && (!sl_vector_application(v_self, v_node)))) {
{
(t_49 = sl_child(v_self, v_node, ((size_t)0)), sl_resolve_type(v_self, v_d, t_49, v_published));
}
}
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_node);
for (; v_i < stop; ++v_i) {
(t_70 = sl_child(v_self, v_node, v_i), sl_resolve_type(v_self, v_d, t_70, v_published));
}}
}
} else {
if ((sl_is_kind(v_self, v_node, sl_KName()) && (t_87 = sl_formal(v_self, v_d, v_name), (t_87==((size_t)0))))) {
{
size_t v_owner = (t_98 = sl_module_of(v_self, v_node), sl_lookup(v_self, t_98, v_name, true));
(void)v_owner;
if (((v_owner==((size_t)0)) && sl_nominal_name(v_self, sl_parse_type(v_name)))) {
{
sl_unknown(v_self, v_node, SL_BYTES("unknown type"));
}
}
if (v_owner!=((size_t)0)) {
{
(t_139 = ((!v_published) || sl_is_public(v_self, v_owner)), sl_need(v_self, t_139, v_node, SL_BYTES("private type in public declaration")));
sl_qualify(v_self, v_node, sl_module_of(v_self, v_owner));
}
}
}
}
}
}
}
static void sl_resolve_value(Compiler * v_self, size_t v_node, ty_NodeKind v_k) {
(void)v_self;
(void)v_node;
(void)v_k;
size_t t_23;
size_t t_49;
ty_Span t_63;
ty_Type t_88;
bool t_147;
{
Bytes v_name = sl_original(v_self, v_node);
(void)v_name;
size_t v_d = (t_23 = sl_module_of(v_self, v_node), sl_lookup(v_self, t_23, v_name, false));
(void)v_d;
if (eq_NodeKind(v_k, sl_KCall())) {
{
if ((((v_d!=((size_t)0)) && sl_private_constructor(v_self, v_d)) && (t_49 = sl_module_of(v_self, v_d), (t_49!=sl_module_of(v_self, v_node))))) {
{
(t_63 = sl_source_span(v_self, sl_NodeId(v_node)), sl_report(v_self, t_63, SL_BYTES("private_constructor"), SL_BYTES("only the defining module can construct this record"), SL_BYTES(""), SL_BYTES(""), v_name, ((size_t)0)));
}
}
if (((((((v_d==((size_t)0)) && (t_88 = sl_return_type(v_self, v_name), (eq_Type(t_88, sl_TUnknown())))) && (!sl_integer_type(sl_parse_type(v_name)))) && (!sl_parallel_fold(v_name))) && !equal(v_name, SL_BYTES("move"))) && (!sl_result_case(v_name)))) {
{
sl_resolve_library_call(v_self, v_node);
}
}
}
} else {
if (eq_NodeKind(v_k, sl_KArm())) {
{
(t_147 = (!equal(v_name, SL_BYTES("_")) || (v_d!=((size_t)0))), sl_need(v_self, t_147, v_node, SL_BYTES("a match has no _ case. Name every case")));
if (((!((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KVariant()))) && (!sl_result_case(v_name)))) {
{
sl_unknown(v_self, v_node, SL_BYTES("unknown constructor"));
}
}
}
}
}
if ((((v_d!=((size_t)0)) && !equal(v_name, SL_BYTES("main"))) && ((!eq_NodeKind(v_k, sl_KVariable())) || sl_is_kind(v_self, v_d, sl_KVariant())))) {
{
sl_qualify(v_self, v_node, sl_module_of(v_self, v_d));
}
}
}
}
static void sl_resolve_bare(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_10;
size_t t_21;
if (t_10 = sl_module_count(v_self), (t_10>((size_t)0))) {
{
(t_21 = sl_child(v_self, v_id, ((size_t)0)), sl_resolve_value(v_self, t_21, sl_KVariable()));
}
}
}
static bool sl_local_function(const Compiler * v_self, size_t v_d, size_t v_id) {
(void)v_self;
(void)v_d;
(void)v_id;
size_t t_26;
size_t t_22;
ty_Type t_34;
size_t t_51;
size_t t_47;
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_name;
return (((t_26 = (t_22 = sl_module_of(v_self, v_id), sl_lookup(v_self, t_22, v_name, false)), (t_26==((size_t)0))) && (t_34 = sl_return_type(v_self, v_name), (eq_Type(t_34, sl_TUnknown())))) && (t_51 = sl_child(v_self, v_d, (t_47 = sl_arity(v_self, v_d), sub(t_47, ((size_t)1)))), sl_binds_name(v_self, t_51, v_name)));
}
static void sl_resolve_calls(Compiler * v_self, size_t v_d, size_t v_id, size_t v_params) {
(void)v_self;
(void)v_d;
(void)v_id;
(void)v_params;
size_t t_33;
size_t t_45;
size_t t_70;
size_t t_85;
size_t t_109;
size_t t_130;
size_t t_162;
size_t t_200;
size_t t_224;
if (sl_proof_only(sl_node_kind(v_self, v_id))) {
} else {
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if ((((eq_NodeKind(v_k, sl_KCall())) && (t_33 = sl_arity(v_self, v_id), (t_33>((size_t)1)))) && (t_45 = sl_child(v_self, v_id, ((size_t)1)), sl_is_kind(v_self, t_45, sl_KCall())))) {
{
sl_resolve_filter(v_self, v_id, v_params);
}
}
if (sl_typed_binding(v_k)) {
(t_70 = sl_child(v_self, v_id, ((size_t)1)), sl_resolve_type(v_self, v_d, t_70, false));
} else {
if (((eq_NodeKind(v_k, sl_KCall())) && (t_85 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_85, sl_KTypeApply())))) {
{
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
if ((!sl_vector_application(v_self, v_site))) {
{
(t_109 = sl_child(v_self, v_site, ((size_t)0)), sl_resolve_value(v_self, t_109, v_k));
}
}
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_site);
for (; v_i < stop; ++v_i) {
(t_130 = sl_child(v_self, v_site, v_i), sl_resolve_type(v_self, v_d, t_130, false));
}}
}
} else {
if (eq_NodeKind(v_k, sl_KArm())) {
{
size_t v_pattern = sl_child(v_self, v_id, ((size_t)0));
(void)v_pattern;
{
size_t v_i = ((size_t)0);
size_t stop = sl_label_count(v_self, v_pattern);
for (; v_i < stop; ++v_i) {
(t_162 = sl_arm_label(v_self, v_pattern, v_i), sl_resolve_value(v_self, t_162, v_k));
}}
}
} else {
if ((((eq_NodeKind(v_k, sl_KCall())) && (!sl_callback_parameter(v_self, v_params, sl_spelling(v_self, v_id, ((size_t)0))))) && (!sl_local_function(v_self, v_d, v_id)))) {
{
(t_200 = sl_child(v_self, v_id, ((size_t)0)), sl_resolve_value(v_self, t_200, v_k));
}
}
}
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
(t_224 = sl_child(v_self, v_id, v_i), sl_resolve_calls(v_self, v_d, t_224, v_params));
}}
}
}
}
static size_t sl_claimed(const Compiler * v_self, size_t v_n, Bytes v_word, bool v_inside) {
(void)v_self;
(void)v_n;
(void)v_word;
(void)v_inside;
Bytes t_106;
size_t t_178;
ty_NodeKind v_k = sl_node_kind(v_self, v_n);
(void)v_k;
bool v_entry = equal(v_word, SL_BYTES("old"));
(void)v_entry;
bool v_claim = ((v_inside || (eq_NodeKind(v_k, sl_KEnsures()))) || (v_entry && (((eq_NodeKind(v_k, sl_KRequires())) || (eq_NodeKind(v_k, sl_KDecreases()))) || sl_proof_only(v_k))));
(void)v_claim;
size_t v_site = ((v_entry && (eq_NodeKind(v_k, sl_KCall()))) ? sl_child(v_self, v_n, ((size_t)0)) : v_n);
(void)v_site;
size_t v_found = ((((v_claim && sl_is_kind(v_self, v_site, sl_KName())) && ((v_site!=v_n) || (!v_entry))) && (t_106 = sl_original(v_self, v_site), equal(t_106, v_word))) ? v_site : ((size_t)0));
(void)v_found;
bool v_member = ((((eq_NodeKind(v_k, sl_KField())) || (eq_NodeKind(v_k, sl_KLength()))) || (eq_NodeKind(v_k, sl_KProject()))) || (eq_NodeKind(v_k, sl_KMethod())));
(void)v_member;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_n);
for (; v_i < stop; ++v_i) {
if (((v_found==((size_t)0)) && (!(v_member && (v_i==((size_t)1)))))) {
{
v_found = (t_178 = sl_child(v_self, v_n, v_i), sl_claimed(v_self, t_178, v_word, v_claim));
}
}
}}
return v_found;
}
static size_t sl_introduced(const Compiler * v_self, size_t v_n, Bytes v_word) {
(void)v_self;
(void)v_n;
(void)v_word;
Bytes t_109;
size_t t_131;
ty_NodeKind v_k = sl_node_kind(v_self, v_n);
(void)v_k;
size_t v_count = sl_arity(v_self, v_n);
(void)v_count;
bool v_group = ((((((eq_NodeKind(v_k, sl_KValues())) || (eq_NodeKind(v_k, sl_KBorrowed()))) || (eq_NodeKind(v_k, sl_KShared()))) || (eq_NodeKind(v_k, sl_KExclusive()))) || (eq_NodeKind(v_k, sl_KExclusiveSlice()))) || (eq_NodeKind(v_k, sl_KLambda())));
(void)v_group;
size_t v_found = ((size_t)0);
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = v_count;
for (; v_i < stop; ++v_i) {
size_t v_c = sl_child(v_self, v_n, v_i);
(void)v_c;
if (v_found==((size_t)0)) {
{
if ((!sl_is_kind(v_self, v_c, sl_KName()))) {
{
v_found = sl_introduced(v_self, v_c, v_word);
}
} else {
if (((t_109 = sl_original(v_self, v_c), equal(t_109, v_word)) && (((eq_NodeKind(v_k, sl_KGeneric())) && (v_i==((size_t)0))) || ((t_131 = SL_NEXT_PROVEN(v_i, ((size_t)1)), (t_131<v_count)) && (v_group || ((eq_NodeKind(v_k, sl_KArm())) && (v_i>((size_t)0)))))))) {
{
v_found = v_c;
}
}
}
}
}
}}
return v_found;
}
static bool sl_visible(const Compiler * v_self, size_t v_file, Bytes v_name) {
(void)v_self;
(void)v_file;
(void)v_name;
size_t t_18;
size_t t_29;
return ((t_18 = sl_lookup(v_self, v_file, v_name, true), (t_18!=((size_t)0))) || (t_29 = sl_lookup(v_self, v_file, v_name, false), (t_29!=((size_t)0))));
}
static void sl_check_claims(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_25;
size_t t_42;
size_t t_62;
{
size_t v_file = sl_module_of(v_self, v_d);
(void)v_file;
size_t v_own = ((size_t)0);
(void)v_own;
{
size_t v_i = ((size_t)1);
size_t stop = (t_25 = sl_arity(v_self, v_d), sub(t_25, ((size_t)1)));
for (; v_i < stop; ++v_i) {
if (v_own==((size_t)0)) {
{
v_own = (t_42 = sl_child(v_self, v_d, v_i), sl_introduced(v_self, t_42, SL_BYTES("out")));
}
}
}}
if (((v_own!=((size_t)0)) && (t_62 = sl_claimed(v_self, v_d, SL_BYTES("out"), false), (t_62!=((size_t)0))))) {
{
sl_unclear(v_self, v_own, SL_BYTES("out is the result in ensures. Rename this out, for example to dst"));
}
}
if (sl_visible(v_self, v_file, SL_BYTES("out"))) {
{
size_t v_site = sl_claimed(v_self, v_d, SL_BYTES("out"), false);
(void)v_site;
if (v_site!=((size_t)0)) {
{
sl_unclear(v_self, v_site, SL_BYTES("out is the result in ensures. Rename your own function or type called out"));
}
}
}
}
if (sl_visible(v_self, v_file, SL_BYTES("old"))) {
{
size_t v_site = sl_claimed(v_self, v_d, SL_BYTES("old"), false);
(void)v_site;
if (v_site!=((size_t)0)) {
{
sl_unclear(v_self, v_site, SL_BYTES("old(...) is the value at entry in a contract. Rename your own function or type called old"));
}
}
}
}
}
}
static void sl_unclear(Compiler * v_self, size_t v_site, Bytes v_message) {
(void)v_self;
(void)v_site;
(void)v_message;
ty_Span t_18;
(t_18 = sl_source_span(v_self, sl_NodeId(v_site)), sl_report(v_self, t_18, SL_BYTES("unclear_name"), v_message, SL_BYTES(""), SL_BYTES(""), SL_BYTES(""), ((size_t)0)));
}
static void sl_resolve_references(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_59;
size_t t_71;
size_t t_88;
size_t t_123;
size_t t_119;
size_t t_139;
size_t t_156;
size_t t_152;
size_t t_203;
size_t t_219;
size_t t_267;
{
bool v_published = sl_is_public(v_self, v_d);
(void)v_published;
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
if (sl_contracts_allowed(v_self)) {
{
sl_check_claims(v_self, v_d);
}
}
size_t v_pos = (sl_generic(v_self, v_d) ? ((size_t)2) : ((size_t)1));
(void)v_pos;
size_t v_params = sl_child(v_self, v_d, v_pos);
(void)v_params;
if ((sl_is_kind(v_self, v_params, sl_KParams()) && ((sl_contracts_allowed(v_self) || (t_59 = sl_arity(v_self, v_d), (t_59==add(v_pos, ((size_t)3))))) || ((t_71 = sl_arity(v_self, v_d), (t_71==add(v_pos, ((size_t)4)))) && (t_88 = sl_child(v_self, v_d, add(v_pos, ((size_t)2))), sl_is_kind(v_self, t_88, sl_KEffects())))))) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_group = sl_child(v_self, v_params, v_i);
(void)v_group;
(t_123 = sl_child(v_self, v_group, (t_119 = sl_arity(v_self, v_group), sub(t_119, ((size_t)1)))), sl_resolve_type(v_self, v_d, t_123, v_published));
}}
(t_139 = sl_child(v_self, v_d, add(v_pos, ((size_t)1))), sl_resolve_type(v_self, v_d, t_139, v_published));
(t_156 = sl_child(v_self, v_d, (t_152 = sl_arity(v_self, v_d), sub(t_152, ((size_t)1)))), sl_resolve_calls(v_self, v_d, t_156, v_params));
}
}
}
} else {
if (sl_is_kind(v_self, v_d, sl_KCallback())) {
{
size_t v_pos = (sl_generic(v_self, v_d) ? ((size_t)2) : ((size_t)1));
(void)v_pos;
size_t v_args = sl_child(v_self, v_d, v_pos);
(void)v_args;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_args);
for (; v_i < stop; ++v_i) {
(t_203 = sl_child(v_self, v_args, v_i), sl_resolve_type(v_self, v_d, t_203, v_published));
}}
(t_219 = sl_child(v_self, v_d, add(v_pos, ((size_t)1))), sl_resolve_type(v_self, v_d, t_219, v_published));
}
} else {
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_item = sl_child(v_self, v_d, v_i);
(void)v_item;
if ((sl_is_kind(v_self, v_item, sl_KFieldDecl()) || sl_is_kind(v_self, v_item, sl_KVariant()))) {
{
{
size_t v_j = ((size_t)1);
size_t stop = sl_arity(v_self, v_item);
for (; v_j < stop; ++v_j) {
(t_267 = sl_child(v_self, v_item, v_j), sl_resolve_type(v_self, v_d, t_267, (v_published && (!sl_hidden_fields(v_self, v_d)))));
}}
}
}
}}
}
}
}
}
}
static void sl_bind_modules(Compiler * v_self) {
(void)v_self;
size_t t_29;
size_t t_37;
{
size_t v_program = sl_root(v_self);
(void)v_program;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
(t_29 = sl_module_of(v_self, v_d), t_37 = sl_child(v_self, v_d, ((size_t)0)), sl_bind_symbol(v_self, t_29, v_d, t_37, ((size_t)0)));
}}
{
size_t v_file = ((size_t)0);
size_t stop = sl_module_count(v_self);
for (; v_file < stop; ++v_file) {
size_t v_unit = sl_module_root(v_self, v_file);
(void)v_unit;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_unit);
for (; v_i < stop; ++v_i) {
size_t v_id = sl_child(v_self, v_unit, v_i);
(void)v_id;
if (sl_is_kind(v_self, v_id, sl_KUse())) {
{
sl_import_symbols(v_self, v_file, v_id);
}
}
}}
}}
}
}
static void sl_resolve_modules(Compiler * v_self) {
(void)v_self;
{
sl_bind_modules(v_self);
size_t v_program = sl_root(v_self);
(void)v_program;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
sl_resolve_references(v_self, sl_child(v_self, v_program, v_i));
}}
}
}
static Bytes sl_kind_name(ty_NodeKind v_k) {
(void)v_k;
{
ty_NodeKind t_324 = v_k;
switch (t_324.tag) {
case 1: {
return SL_BYTES("NAME");
}
case 2: {
return SL_BYTES("NUMBER");
}
case 3: {
return SL_BYTES("REAL");
}
case 4: {
return SL_BYTES("STRING");
}
case 5: {
return SL_BYTES("CMP");
}
case 6: {
return SL_BYTES("OP");
}
case 7: {
return SL_BYTES("start");
}
case 8: {
return SL_BYTES("public");
}
case 9: {
return SL_BYTES("path");
}
case 10: {
return SL_BYTES("use");
}
case 11: {
return SL_BYTES("function");
}
case 12: {
return SL_BYTES("params");
}
case 13: {
return SL_BYTES("values");
}
case 14: {
return SL_BYTES("borrowed");
}
case 15: {
return SL_BYTES("shared");
}
case 16: {
return SL_BYTES("exclusive");
}
case 17: {
return SL_BYTES("exclusive_slice");
}
case 18: {
return SL_BYTES("record");
}
case 19: {
return SL_BYTES("field_decl");
}
case 20: {
return SL_BYTES("tags");
}
case 21: {
return SL_BYTES("variant");
}
case 22: {
return SL_BYTES("callback");
}
case 23: {
return SL_BYTES("callback_args");
}
case 24: {
return SL_BYTES("effects");
}
case 25: {
return SL_BYTES("generics");
}
case 26: {
return SL_BYTES("generic");
}
case 27: {
return SL_BYTES("type_apply");
}
case 28: {
return SL_BYTES("where");
}
case 29: {
return SL_BYTES("requires");
}
case 30: {
return SL_BYTES("ensures");
}
case 31: {
return SL_BYTES("decreases");
}
case 32: {
return SL_BYTES("invariant");
}
case 33: {
return SL_BYTES("block");
}
case 34: {
return SL_BYTES("bind");
}
case 35: {
return SL_BYTES("mutable");
}
case 36: {
return SL_BYTES("typed_bind");
}
case 37: {
return SL_BYTES("typed_mutable");
}
case 38: {
return SL_BYTES("assign");
}
case 39: {
return SL_BYTES("store");
}
case 40: {
return SL_BYTES("return");
}
case 41: {
return SL_BYTES("break");
}
case 42: {
return SL_BYTES("continue");
}
case 43: {
return SL_BYTES("scratch");
}
case 44: {
return SL_BYTES("range_loop");
}
case 45: {
return SL_BYTES("loop");
}
case 46: {
return SL_BYTES("branch");
}
case 47: {
return SL_BYTES("match");
}
case 48: {
return SL_BYTES("arm");
}
case 49: {
return SL_BYTES("lambda");
}
case 50: {
return SL_BYTES("unit");
}
case 51: {
return SL_BYTES("number");
}
case 52: {
return SL_BYTES("real");
}
case 53: {
return SL_BYTES("string");
}
case 54: {
return SL_BYTES("yes");
}
case 55: {
return SL_BYTES("no");
}
case 56: {
return SL_BYTES("variable");
}
case 57: {
return SL_BYTES("borrow_mut");
}
case 58: {
return SL_BYTES("index");
}
case 59: {
return SL_BYTES("slice");
}
case 60: {
return SL_BYTES("field");
}
case 61: {
return SL_BYTES("length");
}
case 62: {
return SL_BYTES("project");
}
case 63: {
return SL_BYTES("slot_index");
}
case 64: {
return SL_BYTES("call");
}
case 65: {
return SL_BYTES("method");
}
case 66: {
return SL_BYTES("try");
}
case 67: {
return SL_BYTES("negate");
}
case 68: {
return SL_BYTES("minus");
}
case 69: {
return SL_BYTES("add");
}
case 70: {
return SL_BYTES("sub");
}
case 71: {
return SL_BYTES("both");
}
case 72: {
return SL_BYTES("either");
}
case 73: {
return SL_BYTES("binary");
}
case 74: {
return SL_BYTES("compare");
}
case 75: {
return SL_BYTES("");
}
case 76: {
return SL_BYTES("alternatives");
}
case 77: {
return SL_BYTES("prove");
}
case 78: {
return SL_BYTES("ghost");
}
case 79: {
return SL_BYTES("complement");
}
default: abort();
}}
}
static bool sl_is_kind(const Compiler * v_self, size_t v_n, ty_NodeKind v_k) {
(void)v_self;
(void)v_n;
(void)v_k;
ty_NodeKind t_16;
return (t_16 = sl_node_kind(v_self, v_n), sl_same_kind(t_16, v_k));
}
static bool sl_proof_only(ty_NodeKind v_k) {
(void)v_k;
return (((eq_NodeKind(v_k, sl_KInvariant())) || (eq_NodeKind(v_k, sl_KProve()))) || (eq_NodeKind(v_k, sl_KGhost())));
}
static ty_NodeKind sl_parse_kind(Bytes v_name) {
(void)v_name;
return ((v_name.len==((size_t)2)) ? (equal(v_name, SL_BYTES("OP")) ? sl_KOp() : (equal(v_name, SL_BYTES("no")) ? sl_KNo() : sl_KInvalid())) : ((v_name.len==((size_t)3)) ? (equal(v_name, SL_BYTES("CMP")) ? sl_KCmp() : (equal(v_name, SL_BYTES("use")) ? sl_KUse() : (equal(v_name, SL_BYTES("arm")) ? sl_KArm() : (equal(v_name, SL_BYTES("yes")) ? sl_KYes() : (equal(v_name, SL_BYTES("try")) ? sl_KTry() : (equal(v_name, SL_BYTES("add")) ? sl_KAdd() : (equal(v_name, SL_BYTES("sub")) ? sl_KSub() : sl_KInvalid()))))))) : ((v_name.len==((size_t)4)) ? (equal(v_name, SL_BYTES("NAME")) ? sl_KName() : (equal(v_name, SL_BYTES("REAL")) ? sl_KRealToken() : (equal(v_name, SL_BYTES("path")) ? sl_KPath() : (equal(v_name, SL_BYTES("tags")) ? sl_KTags() : (equal(v_name, SL_BYTES("bind")) ? sl_KBind() : (equal(v_name, SL_BYTES("loop")) ? sl_KLoop() : (equal(v_name, SL_BYTES("unit")) ? sl_KUnit() : (equal(v_name, SL_BYTES("real")) ? sl_KReal() : (equal(v_name, SL_BYTES("call")) ? sl_KCall() : (equal(v_name, SL_BYTES("both")) ? sl_KBoth() : sl_KInvalid())))))))))) : ((v_name.len==((size_t)5)) ? (equal(v_name, SL_BYTES("prove")) ? sl_KProve() : (equal(v_name, SL_BYTES("ghost")) ? sl_KGhost() : (equal(v_name, SL_BYTES("start")) ? sl_KStart() : (equal(v_name, SL_BYTES("where")) ? sl_KWhere() : (equal(v_name, SL_BYTES("block")) ? sl_KBlock() : (equal(v_name, SL_BYTES("store")) ? sl_KStore() : (equal(v_name, SL_BYTES("break")) ? sl_KBreak() : (equal(v_name, SL_BYTES("match")) ? sl_KMatch() : (equal(v_name, SL_BYTES("index")) ? sl_KIndex() : (equal(v_name, SL_BYTES("slice")) ? sl_KSlice() : (equal(v_name, SL_BYTES("field")) ? sl_KField() : (equal(v_name, SL_BYTES("minus")) ? sl_KMinus() : sl_KInvalid())))))))))))) : ((v_name.len==((size_t)6)) ? (equal(v_name, SL_BYTES("NUMBER")) ? sl_KNumberToken() : (equal(v_name, SL_BYTES("STRING")) ? sl_KStringToken() : (equal(v_name, SL_BYTES("public")) ? sl_KPublic() : (equal(v_name, SL_BYTES("params")) ? sl_KParams() : (equal(v_name, SL_BYTES("values")) ? sl_KValues() : (equal(v_name, SL_BYTES("shared")) ? sl_KShared() : (equal(v_name, SL_BYTES("record")) ? sl_KRecord() : (equal(v_name, SL_BYTES("assign")) ? sl_KAssign() : (equal(v_name, SL_BYTES("return")) ? sl_KReturn() : (equal(v_name, SL_BYTES("branch")) ? sl_KBranch() : (equal(v_name, SL_BYTES("lambda")) ? sl_KLambda() : (equal(v_name, SL_BYTES("number")) ? sl_KNumber() : (equal(v_name, SL_BYTES("string")) ? sl_KString() : (equal(v_name, SL_BYTES("length")) ? sl_KLength() : (equal(v_name, SL_BYTES("method")) ? sl_KMethod() : (equal(v_name, SL_BYTES("negate")) ? sl_KNegate() : (equal(v_name, SL_BYTES("either")) ? sl_KEither() : (equal(v_name, SL_BYTES("binary")) ? sl_KBinary() : sl_KInvalid())))))))))))))))))) : ((v_name.len==((size_t)7)) ? (equal(v_name, SL_BYTES("variant")) ? sl_KVariant() : (equal(v_name, SL_BYTES("effects")) ? sl_KEffects() : (equal(v_name, SL_BYTES("generic")) ? sl_KGeneric() : (equal(v_name, SL_BYTES("ensures")) ? sl_KEnsures() : (equal(v_name, SL_BYTES("mutable")) ? sl_KMutable() : (equal(v_name, SL_BYTES("scratch")) ? sl_KScratch() : (equal(v_name, SL_BYTES("project")) ? sl_KProject() : (equal(v_name, SL_BYTES("compare")) ? sl_KCompare() : sl_KInvalid())))))))) : ((v_name.len==((size_t)8)) ? (equal(v_name, SL_BYTES("function")) ? sl_KFunction() : (equal(v_name, SL_BYTES("borrowed")) ? sl_KBorrowed() : (equal(v_name, SL_BYTES("callback")) ? sl_KCallback() : (equal(v_name, SL_BYTES("generics")) ? sl_KGenerics() : (equal(v_name, SL_BYTES("requires")) ? sl_KRequires() : (equal(v_name, SL_BYTES("continue")) ? sl_KContinue() : (equal(v_name, SL_BYTES("variable")) ? sl_KVariable() : sl_KInvalid()))))))) : ((v_name.len==((size_t)9)) ? (equal(v_name, SL_BYTES("exclusive")) ? sl_KExclusive() : (equal(v_name, SL_BYTES("decreases")) ? sl_KDecreases() : (equal(v_name, SL_BYTES("invariant")) ? sl_KInvariant() : sl_KInvalid()))) : ((v_name.len==((size_t)10)) ? (equal(v_name, SL_BYTES("field_decl")) ? sl_KFieldDecl() : (equal(v_name, SL_BYTES("type_apply")) ? sl_KTypeApply() : (equal(v_name, SL_BYTES("typed_bind")) ? sl_KTypedBind() : (equal(v_name, SL_BYTES("range_loop")) ? sl_KRangeLoop() : (equal(v_name, SL_BYTES("borrow_mut")) ? sl_KBorrowMut() : (equal(v_name, SL_BYTES("slot_index")) ? sl_KSlotIndex() : (equal(v_name, SL_BYTES("complement")) ? sl_KComplement() : sl_KInvalid()))))))) : ((v_name.len==((size_t)12)) ? (equal(v_name, SL_BYTES("alternatives")) ? sl_KAlternatives() : sl_KInvalid()) : ((v_name.len==((size_t)13)) ? (equal(v_name, SL_BYTES("callback_args")) ? sl_KCallbackArgs() : (equal(v_name, SL_BYTES("typed_mutable")) ? sl_KTypedMutable() : sl_KInvalid())) : ((v_name.len==((size_t)15)) ? (equal(v_name, SL_BYTES("exclusive_slice")) ? sl_KExclusiveSlice() : sl_KInvalid()) : sl_KInvalid()))))))))))));
}
static bool sl_storage_type(ty_Type v_t) {
(void)v_t;
return (((((((eq_Type(v_t, sl_TByteVec())) || sl_vector(v_t)) || sl_view_type(v_t)) || (eq_Type(v_t, sl_TByteLoan()))) || sl_vector_loan(v_t)) || sl_record_loan(v_t)) || sl_slice_loan(v_t));
}
static bool sl_scoped_type(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
return (sl_storage_type(v_t) || sl_record_owner(v_self, v_t));
}
static bool sl_named_call(const Compiler * v_self, size_t v_id, Bytes v_name) {
(void)v_self;
(void)v_id;
(void)v_name;
Bytes t_23;
return (sl_is_kind(v_self, v_id, sl_KCall()) && (t_23 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_23, v_name)));
}
static bool sl_owner_result(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
size_t t_18;
return (sl_result_key(v_t) && sl_owner(v_self, (t_18 = sl_type_id(v_self, v_t), sl_child_type(v_self, t_18, ((size_t)1)))));
}
static void sl_take_owner(Compiler * v_self, size_t v_value, ty_Type v_want) {
(void)v_self;
(void)v_value;
(void)v_want;
bool t_37;
size_t t_22;
size_t t_33;
bool t_85;
bool t_95;
Bytes t_125;
size_t t_170;
ty_Type t_182;
bool t_241;
ty_Span t_267;
Bytes t_275;
Bytes t_279;
{
if (sl_named_call(v_self, v_value, SL_BYTES("move"))) {
{
(t_37 = ((t_22 = sl_arity(v_self, v_value), (t_22==((size_t)2))) && (t_33 = sl_child(v_self, v_value, ((size_t)1)), sl_is_kind(v_self, t_33, sl_KVariable()))), sl_need(v_self, t_37, v_value, SL_BYTES("move requires an owner name")));
size_t v_arg = sl_child(v_self, v_value, ((size_t)1));
(void)v_arg;
ty_Type v_t = sl_binding_type(v_self, sl_spelling(v_self, v_arg, ((size_t)0)));
(void)v_t;
(t_85 = ((((!eq_Type(v_t, sl_TByteLoan())) && (!sl_vector_loan(v_t))) && (!sl_record_loan(v_t))) && (!sl_slice_loan(v_t))), sl_need(v_self, t_85, v_value, SL_BYTES("cannot move a borrowed owner")));
(t_95 = sl_owner(v_self, v_t), sl_need(v_self, t_95, v_arg, SL_BYTES("move requires an owner")));
sl_check(v_self, v_arg, v_t);
sl_annotate(v_self, v_value, v_t);
}
} else {
if ((sl_is_kind(v_self, v_value, sl_KMethod()) && (t_125 = sl_spelling(v_self, v_value, ((size_t)1)), equal(t_125, SL_BYTES("pop"))))) {
sl_check_method(v_self, v_value);
} else {
if (sl_vector_new(v_self, v_value)) {
sl_check_vector_new(v_self, v_value);
} else {
if (sl_generic_call(v_self, v_value)) {
sl_check_generic(v_self, v_value, v_want);
} else {
if ((sl_is_kind(v_self, v_value, sl_KCall()) && (sl_owner(v_self, sl_return_type(v_self, sl_spelling(v_self, v_value, ((size_t)0)))) || ((t_170 = sl_module_count(v_self), (t_170==((size_t)0))) && (t_182 = sl_return_type(v_self, sl_spelling(v_self, v_value, ((size_t)0))), (eq_Type(t_182, sl_TUnknown()))))))) {
sl_check_call(v_self, sl_call_site(v_self, sl_NodeId(v_value)));
} else {
if (sl_is_kind(v_self, v_value, sl_KTry())) {
sl_check_try(v_self, v_value, v_want);
} else {
sl_error_at(v_self, v_value, SL_BYTES("expected a new owner or move"));
}
}
}
}
}
}
ty_Type v_actual = sl_inferred_type(v_self, v_value);
(void)v_actual;
(t_241 = (sl_owner(v_self, v_actual) && ((!sl_compiler_mode(v_self)) || sl_vector(v_actual))), sl_need(v_self, t_241, v_value, SL_BYTES("expected an owned value")));
if (((!eq_Type(v_want, sl_TUnknown())) && (!sl_same_type(v_actual, v_want)))) {
{
(t_267 = sl_source_span(v_self, sl_NodeId(v_value)), t_275 = sl_diagnostic_type(v_self, v_want), t_279 = sl_diagnostic_type(v_self, v_actual), sl_report(v_self, t_267, SL_BYTES("type_mismatch"), SL_BYTES("owner type mismatch"), t_275, t_279, SL_BYTES(""), ((size_t)0)));
}
}
}
}
static bool sl_generic_call(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_21;
size_t t_32;
return (sl_is_kind(v_self, v_id, sl_KCall()) && ((t_21 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_21, sl_KTypeApply())) || (t_32 = sl_callable_template(v_self, sl_spelling(v_self, v_id, ((size_t)0))), (t_32!=((size_t)0)))));
}
static void sl_check_init(Compiler * v_self, size_t v_value, bool v_changing, ty_Type v_want) {
(void)v_self;
(void)v_value;
(void)v_changing;
(void)v_want;
Bytes t_88;
bool t_123;
Bytes t_143;
bool t_152;
bool t_172;
bool t_181;
ty_Span t_243;
Bytes t_251;
Bytes t_255;
{
if ((((sl_owner(v_self, v_want) || sl_vector_new(v_self, v_value)) || sl_named_call(v_self, v_value, SL_BYTES("move"))) || (sl_is_kind(v_self, v_value, sl_KCall()) && sl_owner(v_self, sl_return_type(v_self, sl_spelling(v_self, v_value, ((size_t)0))))))) {
sl_take_owner(v_self, v_value, v_want);
} else {
if (sl_generic_call(v_self, v_value)) {
sl_check_generic(v_self, v_value, v_want);
} else {
if (sl_is_kind(v_self, v_value, sl_KTry())) {
sl_check_try(v_self, v_value, v_want);
} else {
if ((sl_is_kind(v_self, v_value, sl_KMethod()) && (t_88 = sl_spelling(v_self, v_value, ((size_t)1)), equal(t_88, SL_BYTES("pop"))))) {
sl_check_method(v_self, v_value);
} else {
if (((!sl_compiler_mode(v_self)) && sl_is_kind(v_self, v_value, sl_KSlice()))) {
{
sl_check_local(v_self, v_value, sl_KSlice());
if (sl_vector_view(sl_inferred_type(v_self, v_value))) {
{
(t_123 = (!v_changing), sl_need(v_self, t_123, v_value, SL_BYTES("a view must be immutable")));
}
}
}
} else {
if ((sl_is_kind(v_self, v_value, sl_KMethod()) && (t_143 = sl_spelling(v_self, v_value, ((size_t)1)), equal(t_143, SL_BYTES("view"))))) {
{
(t_152 = (!v_changing), sl_need(v_self, t_152, v_value, SL_BYTES("a view must be immutable")));
sl_check_method(v_self, v_value);
}
} else {
if (sl_named_call(v_self, v_value, SL_BYTES("vec_view"))) {
{
(t_172 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_172, v_value, SL_BYTES("owned storage is unavailable in compiler mode")));
(t_181 = (!v_changing), sl_need(v_self, t_181, v_value, SL_BYTES("a view must be immutable")));
sl_check_call(v_self, sl_call_site(v_self, sl_NodeId(v_value)));
}
} else {
{
sl_check(v_self, v_value, (sl_view_type(v_want) ? sl_TUnknown() : v_want));
}
}
}
}
}
}
}
}
ty_Type v_actual = sl_inferred_type(v_self, v_value);
(void)v_actual;
if (((!eq_Type(v_want, sl_TUnknown())) && (!sl_same_type(v_actual, v_want)))) {
{
(t_243 = sl_source_span(v_self, sl_NodeId(v_value)), t_251 = sl_diagnostic_type(v_self, v_want), t_255 = sl_diagnostic_type(v_self, v_actual), sl_report(v_self, t_243, SL_BYTES("type_mismatch"), SL_BYTES("type mismatch"), t_251, t_255, SL_BYTES(""), ((size_t)0)));
}
}
}
}
static void sl_check_scoped_operand(Compiler * v_self, size_t v_id, ty_Type v_actual, ty_Type v_want) {
(void)v_self;
(void)v_id;
(void)v_actual;
(void)v_want;
ty_Type t_32;
ty_Span t_44;
Bytes t_54;
size_t t_88;
Bytes t_123;
bool t_165;
{
if ((((eq_Type(v_want, sl_TBytes())) && (sl_vector(v_actual) || sl_vector_view(v_actual))) && (t_32 = sl_element(v_actual), (eq_Type(t_32, sl_TU8()))))) {
{
(t_44 = sl_source_span(v_self, sl_NodeId(v_id)), t_54 = sl_diagnostic_type(v_self, v_actual), sl_report(v_self, t_44, SL_BYTES("byte_loan"), SL_BYTES("a borrowed vector of u8 cannot become immutable Bytes"), SL_BYTES("Bytes"), t_54, SL_BYTES(""), ((size_t)0)));
}
}
bool v_borrow = ((sl_is_kind(v_self, v_id, sl_KVariable()) || ((((!sl_compiler_mode(v_self)) && sl_owner(v_self, v_actual)) && (!sl_is_kind(v_self, v_id, sl_KBorrowMut()))) && ((t_88 = sl_path_parts(v_self, v_id), (t_88>((size_t)0))) || sl_indexed_path(v_self, v_id)))) || ((eq_Type(v_actual, sl_TByteView())) && (sl_named_call(v_self, v_id, SL_BYTES("vec_view")) || (sl_is_kind(v_self, v_id, sl_KMethod()) && (t_123 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_123, SL_BYTES("view")))))));
(void)v_borrow;
bool v_matches = (sl_same_type(v_actual, v_want) || (sl_owner(v_self, v_actual) && sl_owner(v_self, v_want)));
(void)v_matches;
(t_165 = ((v_matches && v_borrow) && ((!sl_compiler_mode(v_self)) || sl_vector(v_actual))), sl_need(v_self, t_165, v_id, SL_BYTES("scoped storage requires a named loan or move")));
}
}
static bool sl_mutating_method(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_20;
return (sl_is_kind(v_self, v_id, sl_KMethod()) && (t_20 = sl_spelling(v_self, v_id, ((size_t)1)), !equal(t_20, SL_BYTES("view"))));
}
static bool sl_guard_reads(ty_AccessGuard v_guard) {
(void)v_guard;
{
ty_AccessGuard t_18 = v_guard;
switch (t_18.tag) {
case 1: {
return true;
}
case 2: {
return false;
}
case 3: {
ty_ViewOrigin v_origin = t_18.data.p_DuringView;
(void)v_origin;
return false;
}
default: abort();
}}
}
static void sl_forbid_access(Compiler * v_self, size_t v_id, size_t v_loan, ty_AccessGuard v_guard) {
(void)v_self;
(void)v_id;
(void)v_loan;
(void)v_guard;
Bytes t_154;
Bytes t_173;
Bytes t_179;
size_t t_220;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
bool v_read = (((((eq_NodeKind(v_k, sl_KVariable())) || (eq_NodeKind(v_k, sl_KIndex()))) || (eq_NodeKind(v_k, sl_KSlice()))) || (eq_NodeKind(v_k, sl_KField()))) || (eq_NodeKind(v_k, sl_KLength())));
(void)v_read;
bool v_access = (((v_read && sl_guard_reads(v_guard)) || (eq_NodeKind(v_k, sl_KBorrowMut()))) || (eq_NodeKind(v_k, sl_KAssign())));
(void)v_access;
bool v_moving = (((!sl_guard_reads(v_guard)) && sl_named_call(v_self, v_id, SL_BYTES("move"))) && sl_overlaps(v_self, v_loan, sl_child(v_self, v_id, ((size_t)1))));
(void)v_moving;
if (((v_moving || (v_access && sl_overlaps(v_self, v_loan, v_id))) || (sl_mutating_method(v_self, v_id) && sl_overlaps(v_self, v_loan, sl_child(v_self, v_id, ((size_t)0)))))) {
{
ty_Span v_here = sl_source_span(v_self, sl_NodeId(v_id));
(void)v_here;
{
ty_AccessGuard t_199 = v_guard;
switch (t_199.tag) {
case 1: {
(t_154 = sl_place_root(v_self, v_loan), sl_report(v_self, v_here, SL_BYTES("use_after_move"), SL_BYTES("use after move"), SL_BYTES(""), t_154, SL_BYTES(""), ((size_t)0)));
break;
}
case 2: {
(t_173 = (v_moving ? SL_BYTES("cannot move a borrowed owner") : SL_BYTES("overlapping access to a mutable argument")), t_179 = sl_place_root(v_self, v_loan), sl_report(v_self, v_here, SL_BYTES("loan_conflict"), t_173, SL_BYTES(""), t_179, SL_BYTES(""), ((size_t)0)));
break;
}
case 3: {
ty_ViewOrigin v_origin = t_199.data.p_DuringView;
(void)v_origin;
sl_live_view_issue(v_self, v_here, v_loan, v_origin, v_moving);
break;
}
default: abort();
}}
}
}
if ((!sl_proof_only(v_k))) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
(t_220 = sl_child(v_self, v_id, v_i), sl_forbid_access(v_self, t_220, v_loan, v_guard));
}}
}
}
}
}
static bool sl_binds_name(const Compiler * v_self, size_t v_id, Bytes v_name) {
(void)v_self;
(void)v_id;
(void)v_name;
Bytes t_24;
size_t t_39;
Bytes t_50;
size_t t_81;
bool v_found = ((sl_is_binding(sl_node_kind(v_self, v_id)) && (t_24 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_24, v_name))) || ((sl_is_kind(v_self, v_id, sl_KArm()) && (t_39 = sl_arity(v_self, v_id), (t_39==((size_t)3)))) && (t_50 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_50, v_name))));
(void)v_found;
if ((!sl_proof_only(sl_node_kind(v_self, v_id)))) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
v_found = (v_found || (t_81 = sl_child(v_self, v_id, v_i), sl_binds_name(v_self, t_81, v_name)));
}}
}
}
return v_found;
}
static void sl_check_transfers(Compiler * v_self, size_t v_scope, size_t v_slot, size_t v_expr, bool v_binding) {
(void)v_self;
(void)v_scope;
(void)v_slot;
(void)v_expr;
(void)v_binding;
Bytes t_72;
size_t t_133;
size_t t_174;
{
size_t v_site = sl_child(v_self, v_scope, v_slot);
(void)v_site;
if (sl_named_call(v_self, v_expr, SL_BYTES("move"))) {
{
size_t v_source = sl_child(v_self, v_expr, ((size_t)1));
(void)v_source;
if (v_binding) {
{
bool v_same = false;
(void)v_same;
{
size_t v_i = ((size_t)0);
size_t stop = v_slot;
for (; v_i < stop; ++v_i) {
size_t v_prior = sl_child(v_self, v_scope, v_i);
(void)v_prior;
if (((sl_is_binding(sl_node_kind(v_self, v_prior)) && sl_owner(v_self, sl_inferred_type(v_self, v_prior))) && (t_72 = sl_spelling(v_self, v_prior, ((size_t)0)), equal(t_72, sl_spelling(v_self, v_source, ((size_t)0)))))) {
{
v_same = true;
}
}
}}
sl_need(v_self, v_same, v_expr, SL_BYTES("move requires an owner from this block"));
}
}
if (((!sl_is_kind(v_self, v_site, sl_KReturn())) || (!sl_binds_name(v_self, v_site, sl_spelling(v_self, v_source, ((size_t)0)))))) {
{
{
size_t v_i = add(v_slot, ((size_t)1));
size_t stop = sl_arity(v_self, v_scope);
for (; v_i < stop; ++v_i) {
(t_133 = sl_child(v_self, v_scope, v_i), sl_forbid_access(v_self, t_133, v_source, sl_AfterMove()));
}}
}
}
}
} else {
if ((sl_is_kind(v_self, v_site, sl_KReturn()) && (!sl_proof_only(sl_node_kind(v_self, v_expr))))) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_expr);
for (; v_i < stop; ++v_i) {
(t_174 = sl_child(v_self, v_expr, v_i), sl_check_transfers(v_self, v_scope, v_slot, t_174, false));
}}
}
} else {
if (sl_owner_constructor(v_self, v_expr)) {
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_expr);
for (; v_i < stop; ++v_i) {
size_t v_arg = sl_child(v_self, v_expr, v_i);
(void)v_arg;
if (sl_owner(v_self, sl_inferred_type(v_self, v_arg))) {
{
sl_check_transfers(v_self, v_scope, v_slot, v_arg, v_binding);
}
}
}}
}
}
}
}
}
}
static size_t sl_view_source(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_21;
return ((sl_is_kind(v_self, v_id, sl_KSlice()) && (!(t_21 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_21, sl_KName())))) ? sl_view_source(v_self, sl_child(v_self, v_id, ((size_t)0))) : (sl_is_kind(v_self, v_id, sl_KMethod()) ? sl_child(v_self, v_id, ((size_t)0)) : (sl_is_kind(v_self, v_id, sl_KCall()) ? sl_child(v_self, v_id, ((size_t)1)) : v_id)));
}
static size_t sl_last_read(const Compiler * v_self, size_t v_id, Bytes v_name) {
(void)v_self;
(void)v_id;
(void)v_name;
Bytes t_60;
size_t t_86;
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
bool v_read = (((((eq_NodeKind(v_k, sl_KVariable())) || (eq_NodeKind(v_k, sl_KIndex()))) || (eq_NodeKind(v_k, sl_KSlice()))) || (eq_NodeKind(v_k, sl_KField()))) || (eq_NodeKind(v_k, sl_KLength())));
(void)v_read;
size_t v_found = ((v_read && (t_60 = sl_place_root(v_self, v_id), equal(t_60, v_name))) ? v_id : ((size_t)0));
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_inner = (t_86 = sl_child(v_self, v_id, v_i), sl_last_read(v_self, t_86, v_name));
(void)v_inner;
if (v_inner!=((size_t)0)) {
{
v_found = v_inner;
}
}
}}
return v_found;
}
static bool sl_read_in_body(const Compiler * v_self, size_t v_id, Bytes v_name) {
(void)v_self;
(void)v_id;
(void)v_name;
size_t t_34;
size_t t_31;
bool v_found = false;
(void)v_found;
{
size_t v_i = ((size_t)3);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
v_found = (v_found || (t_34 = (t_31 = sl_child(v_self, v_id, v_i), sl_last_read(v_self, t_31, v_name)), (t_34!=((size_t)0))));
}}
return v_found;
}
static bool sl_reborrows(const Compiler * v_self, size_t v_id, Bytes v_name) {
(void)v_self;
(void)v_id;
(void)v_name;
Bytes t_32;
return ((sl_is_binding(sl_node_kind(v_self, v_id)) && sl_view_type(sl_inferred_type(v_self, v_id))) && (t_32 = sl_place_root(v_self, sl_view_source(v_self, sl_initializer(v_self, v_id))), equal(t_32, v_name)));
}
static bool sl_repeats(const Compiler * v_self, size_t v_id, Bytes v_name) {
(void)v_self;
(void)v_id;
(void)v_name;
return (sl_is_kind(v_self, v_id, sl_KLoop()) || (sl_is_kind(v_self, v_id, sl_KRangeLoop()) && sl_read_in_body(v_self, v_id, v_name)));
}
static void sl_protect_view(Compiler * v_self, size_t v_scope, size_t v_from, size_t v_view, size_t v_source) {
(void)v_self;
(void)v_scope;
(void)v_from;
(void)v_view;
(void)v_source;
size_t t_42;
ty_NodeId t_73;
ty_NodeId t_77;
size_t t_99;
size_t t_134;
{
Bytes v_name = sl_spelling(v_self, v_view, ((size_t)0));
(void)v_name;
size_t v_end = v_from;
(void)v_end;
size_t v_last = ((size_t)0);
(void)v_last;
{
size_t v_i = v_from;
size_t stop = sl_arity(v_self, v_scope);
for (; v_i < stop; ++v_i) {
size_t v_read = (t_42 = sl_child(v_self, v_scope, v_i), sl_last_read(v_self, t_42, v_name));
(void)v_read;
if (v_read!=((size_t)0)) {
{
v_end = SL_NEXT_PROVEN(v_i, ((size_t)1));
v_last = v_read;
}
}
}}
ty_AccessGuard v_guard = sl_DuringView((t_73 = sl_NodeId(v_view), t_77 = sl_NodeId(v_last), sl_ViewOrigin(t_73, t_77, false)));
(void)v_guard;
{
size_t v_i = v_from;
size_t stop = v_end;
for (; v_i < stop; ++v_i) {
size_t v_site = sl_child(v_self, v_scope, v_i);
(void)v_site;
if (t_99 = SL_NEXT_PROVEN(v_i, ((size_t)1)), (t_99<v_end)) {
sl_forbid_access(v_self, v_site, v_source, v_guard);
} else {
sl_protect_last(v_self, v_site, v_view, v_source);
}
if (sl_reborrows(v_self, v_site, v_name)) {
{
(t_134 = SL_NEXT_PROVEN(v_i, ((size_t)1)), sl_protect_view(v_self, v_scope, t_134, v_site, v_source));
}
}
}}
}
}
static void sl_protect_last(Compiler * v_self, size_t v_id, size_t v_view, size_t v_source) {
(void)v_self;
(void)v_id;
(void)v_view;
(void)v_source;
ty_NodeId t_31;
ty_NodeId t_39;
size_t t_91;
size_t t_113;
size_t t_110;
size_t t_124;
size_t t_163;
size_t t_159;
size_t t_189;
size_t t_215;
size_t t_227;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
Bytes v_name = sl_spelling(v_self, v_view, ((size_t)0));
(void)v_name;
ty_AccessGuard v_guard = sl_DuringView((t_31 = sl_NodeId(v_view), t_39 = sl_NodeId(sl_last_read(v_self, v_id, v_name)), sl_ViewOrigin(t_31, t_39, sl_repeats(v_self, v_id, v_name))));
(void)v_guard;
if (((eq_NodeKind(v_k, sl_KBlock())) || (eq_NodeKind(v_k, sl_KScratch())))) {
sl_protect_view(v_self, v_id, ((size_t)0), v_view, v_source);
} else {
if (((eq_NodeKind(v_k, sl_KBranch())) || (eq_NodeKind(v_k, sl_KMatch())))) {
{
(t_91 = sl_child(v_self, v_id, ((size_t)0)), sl_forbid_access(v_self, t_91, v_source, v_guard));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
if (t_113 = (t_110 = sl_child(v_self, v_id, v_i), sl_last_read(v_self, t_110, v_name)), (t_113!=((size_t)0))) {
{
(t_124 = sl_child(v_self, v_id, v_i), sl_protect_last(v_self, t_124, v_view, v_source));
}
}
}}
}
} else {
if ((((eq_NodeKind(v_k, sl_KArm())) || (eq_NodeKind(v_k, sl_KReturn()))) || sl_is_binding(v_k))) {
(t_163 = sl_child(v_self, v_id, (t_159 = sl_arity(v_self, v_id), sub(t_159, ((size_t)1)))), sl_protect_last(v_self, t_163, v_view, v_source));
} else {
if (((eq_NodeKind(v_k, sl_KAssign())) && (!sl_overlaps(v_self, v_source, v_id)))) {
(t_189 = sl_child(v_self, v_id, ((size_t)1)), sl_protect_last(v_self, t_189, v_view, v_source));
} else {
if (((eq_NodeKind(v_k, sl_KRangeLoop())) && (!sl_repeats(v_self, v_id, v_name)))) {
{
(t_215 = sl_child(v_self, v_id, ((size_t)1)), sl_forbid_access(v_self, t_215, v_source, v_guard));
(t_227 = sl_child(v_self, v_id, ((size_t)2)), sl_forbid_access(v_self, t_227, v_source, v_guard));
}
} else {
sl_forbid_access(v_self, v_id, v_source, v_guard);
}
}
}
}
}
}
}
static void sl_check_lifetime(Compiler * v_self, size_t v_scope, size_t v_slot) {
(void)v_self;
(void)v_scope;
(void)v_slot;
Bytes t_70;
size_t t_93;
{
size_t v_declaration = sl_child(v_self, v_scope, v_slot);
(void)v_declaration;
size_t v_init = sl_initializer(v_self, v_declaration);
(void)v_init;
if (sl_view_type(sl_inferred_type(v_self, v_declaration))) {
{
size_t v_source = sl_view_source(v_self, v_init);
(void)v_source;
bool v_first = true;
(void)v_first;
{
size_t v_i = ((size_t)0);
size_t stop = v_slot;
for (; v_i < stop; ++v_i) {
size_t v_prior = sl_child(v_self, v_scope, v_i);
(void)v_prior;
if (((sl_is_binding(sl_node_kind(v_self, v_prior)) && sl_view_type(sl_inferred_type(v_self, v_prior))) && (t_70 = sl_spelling(v_self, v_prior, ((size_t)0)), equal(t_70, sl_place_root(v_self, v_source))))) {
{
v_first = false;
}
}
}}
if (v_first) {
{
(t_93 = add(v_slot, ((size_t)1)), sl_protect_view(v_self, v_scope, t_93, v_declaration, v_source));
}
}
}
} else {
sl_check_transfers(v_self, v_scope, v_slot, v_init, true);
}
}
}
static bool sl_writes_receiver(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_17;
bool v_view = sl_view_type((t_17 = sl_spelling(v_self, v_id, ((size_t)0)), sl_argument_type(v_self, t_17, ((size_t)0))));
(void)v_view;
bool v_found = false;
(void)v_found;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_arg = sl_child(v_self, v_id, v_i);
(void)v_arg;
v_found = (v_found || ((v_view || (!sl_is_kind(v_self, v_arg, sl_KBorrowMut()))) && sl_writes_name(v_self, v_arg, SL_BYTES("self"))));
}}
return v_found;
}
static bool sl_borrowed_receiver(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_35;
Bytes v_n = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_n;
return ((((!equal(v_n, SL_BYTES("move")) && (!sl_parallel_fold(v_n))) && (!(t_35 = sl_child(v_self, v_id, ((size_t)0)), sl_is_fact(v_self, t_35, sl_ResultCall())))) && sl_uses_receiver(v_self, v_id)) && (sl_owner(v_self, sl_argument_type(v_self, v_n, ((size_t)0))) || ((!sl_compiler_mode(v_self)) && sl_writes_receiver(v_self, v_id))));
}
static void sl_check_owners(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_44;
ty_Span t_62;
Bytes t_74;
size_t t_160;
size_t t_192;
size_t t_196;
size_t t_223;
size_t t_256;
size_t t_287;
size_t t_326;
size_t t_338;
size_t t_372;
size_t t_395;
size_t t_403;
size_t t_456;
size_t t_469;
size_t t_504;
size_t t_522;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if (eq_NodeKind(v_k, sl_KCall())) {
{
if (sl_static_callback(v_self, sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))))) {
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
if ((t_44 = sl_child(v_self, v_id, v_i), sl_writes_name(v_self, t_44, sl_spelling(v_self, v_id, ((size_t)0))))) {
{
(t_62 = sl_source_span(v_self, sl_NodeId(sl_child(v_self, v_id, v_i))), t_74 = sl_spelling(v_self, v_id, ((size_t)0)), sl_report(v_self, t_62, SL_BYTES("loan_conflict"), SL_BYTES("overlapping access to a mutable argument"), SL_BYTES(""), t_74, SL_BYTES(""), ((size_t)0)));
}
}
}}
}
}
bool v_implicit = sl_borrowed_receiver(v_self, v_id);
(void)v_implicit;
bool v_constructor = sl_owner_constructor(v_self, v_id);
(void)v_constructor;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_arg = sl_child(v_self, v_id, v_i);
(void)v_arg;
if (v_implicit) {
{
sl_forbid_access(v_self, v_arg, ((size_t)0), sl_DuringCall());
}
}
bool v_range = sl_lent_range(v_self, v_arg);
(void)v_range;
if ((v_range || sl_is_kind(v_self, v_arg, sl_KBorrowMut()))) {
{
{
size_t v_j = SL_NEXT_PROVEN(v_i, ((size_t)1));
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
(t_160 = (v_range ? sl_child(v_self, v_arg, ((size_t)0)) : v_arg), sl_check_disjoint(v_self, t_160, sl_child(v_self, v_id, v_j)));
}}
}
} else {
if (sl_vector_view(sl_inferred_type(v_self, v_arg))) {
{
{
size_t v_j = SL_NEXT_PROVEN(v_i, ((size_t)1));
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
(t_192 = sl_child(v_self, v_id, v_j), t_196 = sl_view_source(v_self, v_arg), sl_forbid_access(v_self, t_192, t_196, sl_DuringCall()));
}}
}
} else {
if ((v_constructor && sl_owner(v_self, sl_inferred_type(v_self, v_arg)))) {
sl_check_transfers(v_self, v_id, v_i, v_arg, false);
} else {
if ((((t_223 = sl_path_parts(v_self, v_arg), (t_223>((size_t)0))) || sl_indexed_path(v_self, v_arg)) && sl_owner(v_self, sl_inferred_type(v_self, v_arg)))) {
{
{
size_t v_j = SL_NEXT_PROVEN(v_i, ((size_t)1));
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
(t_256 = sl_child(v_self, v_id, v_j), sl_forbid_access(v_self, t_256, v_arg, sl_DuringCall()));
}}
}
}
}
}
}
}}
}
} else {
if (sl_mutating_method(v_self, v_id)) {
{
{
size_t v_i = ((size_t)2);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
(t_287 = sl_child(v_self, v_id, ((size_t)0)), sl_check_disjoint(v_self, t_287, sl_child(v_self, v_id, v_i)));
}}
}
} else {
if (((eq_NodeKind(v_k, sl_KSlice())) && (sl_vector_view(sl_inferred_type(v_self, v_id)) || (!sl_compiler_mode(v_self))))) {
{
size_t v_source = sl_view_source(v_self, v_id);
(void)v_source;
(t_326 = sl_child(v_self, v_id, ((size_t)1)), sl_forbid_access(v_self, t_326, v_source, sl_DuringCall()));
(t_338 = sl_child(v_self, v_id, ((size_t)2)), sl_forbid_access(v_self, t_338, v_source, sl_DuringCall()));
}
} else {
if (((eq_NodeKind(v_k, sl_KIndex())) && (sl_vector(sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0)))) || (!sl_compiler_mode(v_self))))) {
{
(t_372 = sl_child(v_self, v_id, ((size_t)1)), sl_forbid_access(v_self, t_372, v_id, sl_DuringCall()));
}
} else {
if (((eq_NodeKind(v_k, sl_KSlotIndex())) && (!sl_compiler_mode(v_self)))) {
{
(t_395 = sl_child(v_self, v_id, ((size_t)1)), t_403 = sl_view_source(v_self, sl_child(v_self, v_id, ((size_t)0))), sl_forbid_access(v_self, t_395, t_403, sl_DuringCall()));
}
}
}
}
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_n = sl_child(v_self, v_id, v_i);
(void)v_n;
if ((sl_is_binding(sl_node_kind(v_self, v_n)) && sl_scoped_type(v_self, sl_inferred_type(v_self, v_n)))) {
{
sl_check_lifetime(v_self, v_id, v_i);
}
}
if ((sl_mutating_method(v_self, v_n) && (t_456 = sl_arity(v_self, v_n), (t_456>((size_t)2))))) {
{
size_t v_value = sl_child(v_self, v_n, (t_469 = sl_arity(v_self, v_n), sub(t_469, ((size_t)1))));
(void)v_value;
if (sl_owner(v_self, sl_inferred_type(v_self, v_value))) {
{
sl_check_transfers(v_self, v_id, v_i, v_value, true);
}
}
}
}
if ((sl_is_kind(v_self, v_n, sl_KReturn()) && (t_504 = SL_NEXT_PROVEN(v_i, ((size_t)1)), (t_504<sl_arity(v_self, v_id))))) {
{
(t_522 = sl_child(v_self, v_n, ((size_t)0)), sl_check_transfers(v_self, v_id, v_i, t_522, false));
}
}
if ((!sl_proof_only(sl_node_kind(v_self, v_n)))) {
{
sl_check_owners(v_self, v_n);
}
}
}}
}
}
static bool sl_independent(ty_Type v_t) {
(void)v_t;
return (((((sl_integer_type(v_t) || (eq_Type(v_t, sl_TF64()))) || (eq_Type(v_t, sl_TBool()))) || (eq_Type(v_t, sl_TUnit()))) || (eq_Type(v_t, sl_TByteVec()))) || ((sl_vector(v_t) || sl_slice_loan(v_t)) && sl_independent(sl_element(v_t))));
}
static bool sl_scratch_value(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
bool v_valid = sl_independent(v_t);
(void)v_valid;
if ((!v_valid)) {
{
size_t v_d = sl_type_id(v_self, v_t);
(void)v_d;
if (((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KRecord()))) {
{
v_valid = true;
{
size_t v_i = ((size_t)1);
size_t stop = sl_record_end(v_self, v_d);
for (; v_i < stop; ++v_i) {
ty_Type v_field = sl_member_type(v_self, v_d, v_i);
(void)v_field;
if ((((!sl_integer_type(v_field)) && (!eq_Type(v_field, sl_TF64()))) && (!eq_Type(v_field, sl_TBool())))) {
{
v_valid = false;
}
}
}}
}
}
}
}
return v_valid;
}
static void sl_check_scratch(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_90;
bool t_111;
bool t_143;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if ((((eq_NodeKind(v_k, sl_KAssign())) || (eq_NodeKind(v_k, sl_KBorrowMut()))) || sl_mutating_method(v_self, v_id))) {
{
size_t v_target = ((eq_NodeKind(v_k, sl_KMethod())) ? sl_child(v_self, v_id, ((size_t)0)) : v_id);
(void)v_target;
ty_Type v_outer = sl_binding_type(v_self, sl_place_root(v_self, v_target));
(void)v_outer;
if (!eq_Type(v_outer, sl_TUnknown())) {
{
ty_Type v_place = ((eq_NodeKind(v_k, sl_KAssign())) ? v_outer : sl_inferred_type(v_self, v_target));
(void)v_place;
(t_90 = (sl_scratch_value(v_self, v_place) || (eq_Type(v_place, sl_TByteSlot()))), sl_need(v_self, t_90, v_id, SL_BYTES("scratch value cannot escape through an outer binding")));
}
}
}
} else {
if (eq_NodeKind(v_k, sl_KReturn())) {
(t_111 = sl_scratch_value(v_self, sl_inferred_type(v_self, v_id)), sl_need(v_self, t_111, v_id, SL_BYTES("scratch value cannot escape through return")));
} else {
if (eq_NodeKind(v_k, sl_KTry())) {
{
size_t v_source = sl_type_id(v_self, sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0))));
(void)v_source;
(t_143 = sl_scratch_value(v_self, sl_child_type(v_self, v_source, ((size_t)2))), sl_need(v_self, t_143, v_id, SL_BYTES("scratch value cannot escape through \077")));
}
}
}
}
if ((!sl_proof_only(v_k))) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
sl_check_scratch(v_self, sl_child(v_self, v_id, v_i));
}}
}
}
}
}
static void sl_drop_to(Compiler * v_self, size_t v_base, bool v_jump) {
(void)v_self;
(void)v_base;
(void)v_jump;
{
size_t v_i = sl_local_count(v_self);
(void)v_i;
bool v_done = false;
(void)v_done;
while (((v_i>v_base) && (!v_done))) {
size_t before = v_i;
v_i = sub(v_i, ((size_t)1));
Bytes v_name = sl_local_name(v_self, v_i);
(void)v_name;
if (equal(v_name, SL_BYTES(""))) {
{
v_done = v_jump;
}
} else {
if (equal(v_name, SL_BYTES("#"))) {
sl_write(v_self, SL_BYTES("slop_scratch_leave();\n"));
} else {
{
sl_write_drop(v_self, sl_binding_type(v_self, v_name));
if (sl_starts_with(v_name, ((size_t)0), SL_BYTES("!"))) {
{
sl_write(v_self, SL_BYTES("(&t_"));
sl_write(v_self, slice(v_name, ((size_t)1), v_name.len));
}
} else {
{
sl_write(v_self, SL_BYTES("(&v_"));
sl_write(v_self, v_name);
}
}
sl_write(v_self, SL_BYTES(");\n"));
}
}
}
require(v_i < before, "loop measure did not decrease");
}
}
}
static void sl_emit_scoped_block(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
{
size_t v_base = sl_local_count(v_self);
(void)v_base;
sl_write(v_self, SL_BYTES("{\n"));
if (sl_is_kind(v_self, v_id, sl_KScratch())) {
{
sl_write(v_self, SL_BYTES("slop_scratch_enter();\n"));
sl_bind_local(v_self, SL_BYTES("#"), sl_TUnknown(), false);
}
}
sl_sequence(v_self, v_id, ((size_t)0), sl_arity(v_self, v_id));
sl_drop_to(v_self, v_base, false);
sl_rewind_locals(v_self, v_base);
sl_write(v_self, SL_BYTES("}\n"));
}
}
static bool sl_shareable(const Compiler * v_self, ty_Type v_t, size_t v_d) {
(void)v_self;
(void)v_t;
(void)v_d;
size_t t_40;
return (sl_scoped_type(v_self, v_t) ? false : (sl_resource(v_t) ? (eq_Type(v_t, sl_TPattern())) : ((v_d==((size_t)0)) || (t_40 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_40!=((size_t)1))))));
}
static bool sl_chunk_fold(Bytes v_n) {
(void)v_n;
return (equal(v_n, SL_BYTES("sum_chunks")) || equal(v_n, SL_BYTES("try_sum_chunks")));
}
static bool sl_parallel_fold(Bytes v_n) {
(void)v_n;
return (((((((sl_chunk_fold(v_n) || equal(v_n, SL_BYTES("sum_files"))) || equal(v_n, SL_BYTES("sum_files_limited"))) || equal(v_n, SL_BYTES("sum_files_joined"))) || equal(v_n, SL_BYTES("scan_tree_if"))) || equal(v_n, SL_BYTES("walk_files"))) || equal(v_n, SL_BYTES("probe_files"))) || equal(v_n, SL_BYTES("run_copies")));
}
static size_t sl_fold_effects(Bytes v_n) {
(void)v_n;
size_t t_28;
size_t t_25;
size_t t_22;
size_t t_19;
size_t t_16;
size_t t_45;
size_t t_42;
return (equal(v_n, SL_BYTES("try_sum_chunks")) ? (t_28 = (t_25 = (t_22 = (t_19 = (t_16 = add(((size_t)1), ((size_t)4)), add(t_16, ((size_t)16))), add(t_19, ((size_t)32))), add(t_22, ((size_t)64))), add(t_25, ((size_t)256))), add(t_28, ((size_t)512))) : (equal(v_n, SL_BYTES("run_copies")) ? (t_45 = (t_42 = add(((size_t)4), ((size_t)64)), add(t_42, ((size_t)256))), add(t_45, ((size_t)512))) : (equal(v_n, SL_BYTES("sum_chunks")) ? ((size_t)68) : ((size_t)70))));
}
static void sl_check_worker(Compiler * v_self, size_t v_visitor, size_t v_site, bool v_filter) {
(void)v_self;
(void)v_visitor;
(void)v_site;
(void)v_filter;
bool t_32;
ty_Type t_27;
size_t t_47;
bool t_169;
ty_Type t_121;
size_t t_134;
ty_Type t_145;
ty_Type t_157;
bool t_187;
size_t t_183;
Bytes t_197;
size_t t_209;
size_t t_222;
{
(t_32 = (sl_is_kind(v_self, v_visitor, sl_KVariable()) && (t_27 = sl_binding_type(v_self, sl_spelling(v_self, v_visitor, ((size_t)0))), (eq_Type(t_27, sl_TUnknown())))), sl_need(v_self, t_32, v_visitor, SL_BYTES("expected a named visitor function")));
size_t v_target = sl_child(v_self, v_visitor, ((size_t)0));
(void)v_target;
if (t_47 = sl_module_count(v_self), (t_47>((size_t)0))) {
{
sl_resolve_value(v_self, v_target, sl_KCall());
}
}
Bytes v_name = sl_text(v_self, v_target);
(void)v_name;
bool v_chunks = ((!v_filter) && sl_chunk_fold(sl_text(v_self, v_site)));
(void)v_chunks;
Bytes v_signature = (v_filter ? SL_BYTES("expected predicate(T,Bytes,usize)->Bool") : (v_chunks ? SL_BYTES("expected visitor(T,Bytes,usize)->usize") : SL_BYTES("expected visitor(T,Bytes,Bytes)->usize")));
(void)v_signature;
{
ty_0G1 t_249 = sl_function_id(v_self, v_name);
switch (t_249.tag) {
case 1: {
sl_error_at(v_self, v_visitor, v_signature);
break;
}
case 2: {
ty_NodeId v_node = t_249.data.p_Some;
(void)v_node;
{
size_t v_d = v_node.f_raw;
(void)v_d;
(t_169 = (((((!sl_writes_slots(v_self, v_d)) && (t_121 = sl_return_type(v_self, v_name), sl_same_type(t_121, (v_filter ? sl_TBool() : sl_TUsize())))) && (t_134 = sl_arg_count(v_self, v_name), (t_134==((size_t)3)))) && (t_145 = sl_argument_type(v_self, v_name, ((size_t)1)), (eq_Type(t_145, sl_TBytes())))) && (t_157 = sl_argument_type(v_self, v_name, ((size_t)2)), sl_same_type(t_157, ((v_filter || v_chunks) ? sl_TUsize() : sl_TBytes())))), sl_need(v_self, t_169, v_visitor, v_signature));
(t_187 = (t_183 = sl_callback_id(v_self, sl_argument_type(v_self, v_name, ((size_t)0))), (t_183==((size_t)0))), sl_need(v_self, t_187, v_visitor, SL_BYTES("callback cannot be a worker context")));
bool v_supervised = ((t_197 = sl_text(v_self, v_site), equal(t_197, SL_BYTES("try_sum_chunks"))) || (t_209 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_209==((size_t)6))));
(void)v_supervised;
(t_222 = sl_child(v_self, v_d, ((size_t)0)), sl_note_number(v_self, t_222, (v_supervised ? ((size_t)6) : (v_filter ? ((size_t)2) : (v_chunks ? ((size_t)3) : ((size_t)1))))));
sl_note_number(v_self, v_site, v_d);
}
break;
}
default: abort();
}}
}
}
static void sl_check_copies(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_12;
bool t_26;
size_t t_22;
bool t_59;
ty_Type t_54;
size_t t_74;
bool t_150;
ty_Type t_126;
size_t t_134;
ty_Type t_146;
bool t_172;
size_t t_168;
bool t_183;
size_t t_195;
size_t t_205;
size_t t_215;
size_t t_229;
size_t t_243;
size_t t_257;
{
(t_12 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_12, v_id, SL_BYTES("run_copies is unavailable in compiler mode")));
(t_26 = (t_22 = sl_arity(v_self, v_id), (t_22==((size_t)6))), sl_need(v_self, t_26, v_id, SL_BYTES("run_copies expects five arguments")));
size_t v_visitor = sl_child(v_self, v_id, ((size_t)5));
(void)v_visitor;
(t_59 = (sl_is_kind(v_self, v_visitor, sl_KVariable()) && (t_54 = sl_binding_type(v_self, sl_spelling(v_self, v_visitor, ((size_t)0))), (eq_Type(t_54, sl_TUnknown())))), sl_need(v_self, t_59, v_visitor, SL_BYTES("expected a named visitor function")));
size_t v_target = sl_child(v_self, v_visitor, ((size_t)0));
(void)v_target;
if (t_74 = sl_module_count(v_self), (t_74>((size_t)0))) {
{
sl_resolve_value(v_self, v_target, sl_KCall());
}
}
Bytes v_name = sl_text(v_self, v_target);
(void)v_name;
Bytes v_signature = SL_BYTES("expected visitor(T,usize)->Bytes");
(void)v_signature;
{
ty_0G1 t_267 = sl_function_id(v_self, v_name);
switch (t_267.tag) {
case 1: {
sl_error_at(v_self, v_visitor, v_signature);
break;
}
case 2: {
ty_NodeId v_node = t_267.data.p_Some;
(void)v_node;
{
size_t v_d = v_node.f_raw;
(void)v_d;
(t_150 = ((((!sl_writes_slots(v_self, v_d)) && (t_126 = sl_return_type(v_self, v_name), sl_same_type(t_126, sl_TBytes()))) && (t_134 = sl_arg_count(v_self, v_name), (t_134==((size_t)2)))) && (t_146 = sl_argument_type(v_self, v_name, ((size_t)1)), sl_same_type(t_146, sl_TUsize()))), sl_need(v_self, t_150, v_visitor, v_signature));
ty_Type v_ctx = sl_argument_type(v_self, v_name, ((size_t)0));
(void)v_ctx;
(t_172 = (t_168 = sl_callback_id(v_self, v_ctx), (t_168==((size_t)0))), sl_need(v_self, t_172, v_visitor, SL_BYTES("callback cannot be a worker context")));
(t_183 = (!sl_scoped_type(v_self, v_ctx)), sl_need(v_self, t_183, v_visitor, SL_BYTES("a copy cannot own its context")));
(t_195 = sl_child(v_self, v_d, ((size_t)0)), sl_note_number(v_self, t_195, ((size_t)7)));
(t_205 = sl_child(v_self, v_id, ((size_t)0)), sl_note_number(v_self, t_205, v_d));
(t_215 = sl_child(v_self, v_id, ((size_t)1)), sl_check_as(v_self, t_215, sl_TUsize(), SL_BYTES("run_copies"), ((size_t)1)));
(t_229 = sl_child(v_self, v_id, ((size_t)2)), sl_check_as(v_self, t_229, sl_TBuffer(), SL_BYTES("run_copies"), ((size_t)2)));
(t_243 = sl_child(v_self, v_id, ((size_t)3)), sl_check_as(v_self, t_243, sl_TWords(), SL_BYTES("run_copies"), ((size_t)3)));
(t_257 = sl_child(v_self, v_id, ((size_t)4)), sl_check_as(v_self, t_257, v_ctx, SL_BYTES("run_copies"), ((size_t)4)));
}
break;
}
default: abort();
}}
sl_annotate(v_self, v_id, sl_TBool());
}
}
static void sl_check_fold(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_14;
bool t_48;
bool t_141;
size_t t_126;
size_t t_193;
size_t t_207;
Bytes t_218;
size_t t_254;
size_t t_251;
bool t_277;
ty_Type t_274;
Bytes t_271;
size_t t_291;
size_t t_348;
size_t t_363;
if ((t_14 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_14, SL_BYTES("run_copies")))) {
sl_check_copies(v_self, v_id);
} else {
{
Bytes v_fold = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_fold;
bool v_chunks = sl_chunk_fold(v_fold);
(void)v_chunks;
bool v_probe = equal(v_fold, SL_BYTES("probe_files"));
(void)v_probe;
(t_48 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_48, v_id, (equal(v_fold, SL_BYTES("try_sum_chunks")) ? SL_BYTES("try_sum_chunks is unavailable in compiler mode") : (v_chunks ? SL_BYTES("sum_chunks is unavailable in compiler mode") : (v_probe ? SL_BYTES("probe_files is unavailable in compiler mode") : SL_BYTES("sum_files is unavailable in compiler mode"))))));
bool v_limited = equal(v_fold, SL_BYTES("sum_files_limited"));
(void)v_limited;
bool v_joined = equal(v_fold, SL_BYTES("sum_files_joined"));
(void)v_joined;
bool v_filter = equal(v_fold, SL_BYTES("scan_tree_if"));
(void)v_filter;
bool v_walk = equal(v_fold, SL_BYTES("walk_files"));
(void)v_walk;
size_t v_slot = (v_walk ? ((size_t)6) : ((v_limited || v_joined) ? ((size_t)5) : ((size_t)4)));
(void)v_slot;
(t_141 = (t_126 = sl_arity(v_self, v_id), (t_126==add(v_slot, ((v_walk || v_probe) ? ((size_t)3) : ((size_t)2))))), sl_need(v_self, t_141, v_id, (v_walk ? SL_BYTES("walk_files expects eight arguments") : (v_probe ? SL_BYTES("probe_files expects six arguments") : (equal(v_fold, SL_BYTES("try_sum_chunks")) ? SL_BYTES("try_sum_chunks expects five arguments") : (v_chunks ? SL_BYTES("sum_chunks expects five arguments") : (v_filter ? SL_BYTES("scan_tree_if expects five arguments") : (v_joined ? SL_BYTES("sum_files_joined expects six arguments") : (v_limited ? SL_BYTES("sum_files_limited expects six arguments") : SL_BYTES("sum_files expects five arguments"))))))))));
size_t v_visitor = sl_child(v_self, v_id, (t_193 = sl_arity(v_self, v_id), sub(t_193, ((size_t)1))));
(void)v_visitor;
(t_207 = sl_child(v_self, v_id, ((size_t)0)), sl_check_worker(v_self, v_visitor, t_207, v_filter));
ty_Type v_ctx = (t_218 = sl_spelling(v_self, v_visitor, ((size_t)0)), sl_argument_type(v_self, t_218, ((size_t)0)));
(void)v_ctx;
if ((v_walk || v_probe)) {
{
size_t v_accept = sl_child(v_self, v_id, add(v_slot, ((size_t)1)));
(void)v_accept;
sl_check_worker(v_self, v_accept, v_accept, true);
(t_254 = (t_251 = sl_number_of(v_self, v_accept), sl_child(v_self, t_251, ((size_t)0))), sl_note_number(v_self, t_254, (v_probe ? ((size_t)4) : ((size_t)5))));
(t_277 = (t_274 = (t_271 = sl_spelling(v_self, v_accept, ((size_t)0)), sl_argument_type(v_self, t_271, ((size_t)0))), sl_same_type(t_274, v_ctx)), sl_need(v_self, t_277, v_accept, SL_BYTES("predicate and visitor need the same context")));
}
}
(t_291 = sl_child(v_self, v_id, ((size_t)1)), sl_check_as(v_self, t_291, sl_TBytes(), v_fold, ((size_t)1)));
{
size_t v_i = ((size_t)2);
size_t stop = v_slot;
for (; v_i < stop; ++v_i) {
ty_Type v_t = ((v_chunks && (v_i==((size_t)2))) ? sl_TU8() : (((v_joined && (v_i==((size_t)4))) || (v_walk && (v_i==((size_t)5)))) ? sl_TBytes() : sl_TUsize()));
(void)v_t;
(t_348 = sl_child(v_self, v_id, v_i), sl_check_as(v_self, t_348, v_t, v_fold, v_i));
}}
(t_363 = sl_child(v_self, v_id, v_slot), sl_check_as(v_self, t_363, v_ctx, v_fold, v_slot));
if (equal(v_fold, SL_BYTES("try_sum_chunks"))) {
sl_infer_result(v_self, v_id, SL_BYTES("usize"), SL_BYTES("usize"));
} else {
sl_annotate(v_self, v_id, (v_filter ? sl_TPathTree() : sl_TUsize()));
}
}
}
}
static void sl_emit_visitors(Compiler * v_self, size_t v_program) {
(void)v_self;
(void)v_program;
size_t t_40;
Bytes t_53;
bool t_83;
size_t t_89;
{
bool v_prepared = false;
(void)v_prepared;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if ((sl_is_kind(v_self, v_d, sl_KFunction()) && (t_40 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_40!=((size_t)0))))) {
{
ty_Type v_t = (t_53 = sl_spelling(v_self, v_d, ((size_t)0)), sl_argument_type(v_self, t_53, ((size_t)0)));
(void)v_t;
size_t v_role = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0)));
(void)v_role;
(t_83 = ((v_role==((size_t)7)) || sl_shareable(v_self, v_t, sl_type_id(v_self, v_t))), t_89 = sl_child(v_self, v_d, ((size_t)1)), sl_need(v_self, t_83, t_89, SL_BYTES("mutable resource in visitor context")));
size_t v_start = sl_code_offset(v_self);
(void)v_start;
if (((v_role==((size_t)6)) && (!v_prepared))) {
{
sl_emit_supervised_result(v_self);
v_prepared = true;
}
}
if (v_role==((size_t)7)) {
sl_render(v_self, v_d, SL_BYTES("static Bytes visit_$0(const void *context, size_t index) {\nreturn sl_$0(*(const "));
} else {
if ((((v_role==((size_t)2)) || (v_role==((size_t)4))) || (v_role==((size_t)5)))) {
sl_render(v_self, v_d, SL_BYTES("static bool visit_$0(const void *context, Bytes path, size_t data) {\nreturn sl_$0(*(const "));
} else {
if (((v_role==((size_t)3)) || (v_role==((size_t)6)))) {
sl_render(v_self, v_d, SL_BYTES("static size_t visit_$0(const void *context, Bytes path, size_t data) {\nreturn sl_$0(*(const "));
} else {
sl_render(v_self, v_d, SL_BYTES("static size_t visit_$0(const void *context, Bytes path, Bytes data) {\nreturn sl_$0(*(const "));
}
}
}
sl_write_type(v_self, v_t);
sl_write(v_self, ((v_role==((size_t)7)) ? SL_BYTES(" *)context, index);\n}\n") : SL_BYTES(" *)context, path, data);\n}\n")));
sl_code_part(v_self, v_d, v_start);
}
}
}}
}
}
static void sl_emit_fold(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_15;
size_t t_25;
Bytes t_41;
Bytes t_63;
Bytes t_75;
Bytes t_87;
Bytes t_99;
Bytes t_111;
size_t t_187;
size_t t_201;
{
bool v_probe = (t_15 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_15, SL_BYTES("probe_files")));
(void)v_probe;
bool v_extra = ((t_25 = sl_arity(v_self, v_id), (t_25==((size_t)7))) && (!v_probe));
(void)v_extra;
bool v_walk = (t_41 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_41, SL_BYTES("walk_files")));
(void)v_walk;
sl_render(v_self, v_id, (v_walk ? SL_BYTES("slop_walk_files($1, $2, $3, $4, $5, (") : (v_probe ? SL_BYTES("slop_probe_files($1, $2, $3, (") : ((t_63 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_63, SL_BYTES("try_sum_chunks"))) ? SL_BYTES("slop_try_sum_chunks($1, $2, $3, (") : ((t_75 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_75, SL_BYTES("run_copies"))) ? SL_BYTES("slop_run_copies($1, $2, $3, (") : ((t_87 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_87, SL_BYTES("sum_chunks"))) ? SL_BYTES("slop_sum_chunks($1, $2, $3, (") : ((t_99 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_99, SL_BYTES("scan_tree_if"))) ? SL_BYTES("slop_scan_tree_if($1, $2, $3, (") : ((t_111 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_111, SL_BYTES("sum_files_joined"))) ? SL_BYTES("slop_sum_files_joined($1, $2, $3, $4, (") : (v_extra ? SL_BYTES("slop_sum_files_limited($1, $2, $3, $4, (") : SL_BYTES("slop_sum_files($1, $2, $3, ("))))))))));
sl_write_type(v_self, sl_inferred_type(v_self, sl_child(v_self, v_id, (v_walk ? ((size_t)6) : (v_extra ? ((size_t)5) : ((size_t)4))))));
sl_render(v_self, v_id, (v_walk ? SL_BYTES("[]){$6}, ") : (v_extra ? SL_BYTES("[]){$5}, ") : SL_BYTES("[]){$4}, "))));
if ((v_walk || v_probe)) {
{
(t_187 = sl_number_of(v_self, sl_child(v_self, v_id, (v_walk ? ((size_t)7) : ((size_t)5)))), sl_render(v_self, t_187, SL_BYTES("visit_$0, ")));
}
}
(t_201 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), sl_render(v_self, t_201, SL_BYTES("visit_$0)")));
}
}
static bool sl_writable_group(const Compiler * v_self, size_t v_g) {
(void)v_self;
(void)v_g;
return (sl_is_kind(v_self, v_g, sl_KExclusive()) || sl_is_kind(v_self, v_g, sl_KExclusiveSlice()));
}
static bool sl_writes_slots(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
bool v_found = false;
(void)v_found;
if (v_d!=((size_t)0)) {
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
v_found = (v_found || sl_writable_group(v_self, sl_child(v_self, v_params, v_i)));
}}
}
}
return v_found;
}
static bool sl_copies_back(const Compiler * v_self, size_t v_params) {
(void)v_self;
(void)v_params;
size_t t_28;
bool v_found = false;
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
v_found = (v_found || (t_28 = sl_child(v_self, v_params, v_i), sl_is_kind(v_self, t_28, sl_KExclusive())));
}}
return v_found;
}
static bool sl_mutable_arg(const Compiler * v_self, ty_0G1 v_d, size_t v_index) {
(void)v_self;
(void)v_d;
(void)v_index;
size_t t_25;
size_t t_58;
{
ty_0G1 t_94 = v_d;
switch (t_94.tag) {
case 1: {
return false;
}
case 2: {
ty_NodeId v_node = t_94.data.p_Some;
(void)v_node;
size_t v_params = (t_25 = v_node.f_raw, sl_child(v_self, t_25, ((size_t)1)));
(void)v_params;
bool v_found = false;
(void)v_found;
size_t v_first = ((size_t)0);
(void)v_first;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_params, v_i);
(void)v_g;
size_t v_next = add(v_first, (t_58 = sl_arity(v_self, v_g), sub(t_58, ((size_t)1))));
(void)v_next;
if (((v_index>=v_first) && (v_index<v_next))) {
{
v_found = sl_writable_group(v_self, v_g);
}
}
v_first = v_next;
}}
return v_found;
}
default: abort();
}}
}
static void sl_check_place(Compiler * v_self, size_t v_id, ty_Type v_want, Bytes v_callee, size_t v_position) {
(void)v_self;
(void)v_id;
(void)v_want;
(void)v_callee;
(void)v_position;
bool t_24;
bool t_57;
ty_Span t_98;
Bytes t_108;
bool t_142;
size_t t_148;
size_t t_160;
Bytes t_195;
bool t_217;
size_t t_223;
ty_Span t_248;
Bytes t_256;
Bytes t_260;
{
(t_24 = sl_is_kind(v_self, v_id, sl_KBorrowMut()), sl_need(v_self, t_24, v_id, (sl_lent_range(v_self, v_id) ? SL_BYTES("a mut range needs a writable slice parameter") : SL_BYTES("expected an explicit mut argument"))));
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_name;
ty_Type v_t = sl_binding_type(v_self, v_name);
(void)v_t;
(t_57 = (!eq_Type(v_t, sl_TUnknown())), sl_need(v_self, t_57, v_id, SL_BYTES("unknown local")));
if ((((eq_Type(v_t, sl_TByteLoan())) || sl_vector_loan(v_t)) || sl_record_loan(v_t))) {
{
v_t = sl_read_type(v_t);
}
}
if ((!sl_writable(v_self, v_name))) {
{
(t_98 = sl_source_span(v_self, sl_NodeId(v_id)), t_108 = sl_diagnostic_type(v_self, v_t), sl_report(v_self, t_98, SL_BYTES("borrow_mode"), SL_BYTES("cannot borrow an immutable place"), SL_BYTES("mut"), t_108, v_callee, v_position));
}
}
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_type_id(v_self, v_t);
(void)v_d;
(t_142 = ((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KRecord())), t_148 = sl_child(v_self, v_id, v_i), sl_need(v_self, t_142, t_148, SL_BYTES("expected a writable record field")));
(t_160 = sl_child(v_self, v_id, v_i), sl_field_access(v_self, v_d, t_160, true));
Bytes v_field = sl_spelling(v_self, v_id, v_i);
(void)v_field;
v_t = sl_TUnknown();
{
size_t v_j = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_j < stop; ++v_j) {
size_t v_f = sl_child(v_self, v_d, v_j);
(void)v_f;
if ((t_195 = sl_spelling(v_self, v_f, ((size_t)0)), equal(t_195, v_field))) {
{
v_t = sl_child_type(v_self, v_f, ((size_t)1));
}
}
}}
(t_217 = (!eq_Type(v_t, sl_TUnknown())), t_223 = sl_child(v_self, v_id, v_i), sl_need(v_self, t_217, t_223, SL_BYTES("unknown field")));
}}
if (((!eq_Type(v_want, sl_TUnknown())) && (!sl_same_type(v_t, v_want)))) {
{
(t_248 = sl_source_span(v_self, sl_NodeId(v_id)), t_256 = sl_diagnostic_type(v_self, v_want), t_260 = sl_diagnostic_type(v_self, v_t), sl_report(v_self, t_248, SL_BYTES("argument_type"), SL_BYTES("writable argument type mismatch"), t_256, t_260, v_callee, v_position));
}
}
sl_annotate(v_self, v_id, v_t);
}
}
static size_t sl_path_parts(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
return ((eq_NodeKind(v_k, sl_KProject())) ? sl_projection_parts(sl_path_parts(v_self, sl_child(v_self, v_id, ((size_t)0)))) : ((((eq_NodeKind(v_k, sl_KField())) || (eq_NodeKind(v_k, sl_KLength()))) || (eq_NodeKind(v_k, sl_KBorrowMut()))) ? sl_arity(v_self, v_id) : ((eq_NodeKind(v_k, sl_KVariable())) ? ((size_t)1) : ((size_t)0))));
}
static size_t sl_projection_parts(size_t v_base) {
(void)v_base;
return ((v_base==((size_t)0)) ? ((size_t)0) : add(v_base, ((size_t)1)));
}
static Bytes sl_part(const Compiler * v_self, size_t v_id, size_t v_total, size_t v_index) {
(void)v_self;
(void)v_id;
(void)v_total;
(void)v_index;
size_t t_53;
size_t t_58;
return ((!sl_is_kind(v_self, v_id, sl_KProject())) ? sl_spelling(v_self, v_id, v_index) : ((v_total==((size_t)0)) ? SL_BYTES("") : ((v_index==sub(v_total, ((size_t)1))) ? sl_spelling(v_self, v_id, ((size_t)1)) : (t_53 = sl_child(v_self, v_id, ((size_t)0)), t_58 = sub(v_total, ((size_t)1)), sl_part(v_self, t_53, t_58, v_index)))));
}
static bool sl_indexed_path(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
return ((sl_is_kind(v_self, v_id, sl_KIndex()) || sl_is_kind(v_self, v_id, sl_KSlotIndex())) || (sl_is_kind(v_self, v_id, sl_KProject()) && sl_indexed_path(v_self, sl_child(v_self, v_id, ((size_t)0)))));
}
static size_t sl_loan_source(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
return (((v_id!=((size_t)0)) && (sl_is_kind(v_self, v_id, sl_KSlotIndex()) || (sl_is_kind(v_self, v_id, sl_KProject()) && sl_indexed_path(v_self, v_id)))) ? sl_loan_source(v_self, sl_child(v_self, v_id, ((size_t)0))) : v_id);
}
static Bytes sl_place_root(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_29;
size_t v_source = sl_loan_source(v_self, v_id);
(void)v_source;
return ((v_source==((size_t)0)) ? SL_BYTES("self") : (t_29 = sl_path_parts(v_self, v_source), sl_part(v_self, v_source, t_29, ((size_t)0))));
}
static bool sl_overlaps(const Compiler * v_self, size_t v_left, size_t v_right) {
(void)v_self;
(void)v_left;
(void)v_right;
Bytes t_47;
Bytes t_76;
size_t v_a = sl_loan_source(v_self, v_left);
(void)v_a;
size_t v_b = sl_loan_source(v_self, v_right);
(void)v_b;
size_t v_m = ((v_a==((size_t)0)) ? ((size_t)0) : sl_path_parts(v_self, v_a));
(void)v_m;
size_t v_n = sl_path_parts(v_self, v_b);
(void)v_n;
bool v_same = (t_47 = sl_place_root(v_self, v_a), equal(t_47, sl_place_root(v_self, v_b)));
(void)v_same;
{
size_t v_i = ((size_t)1);
size_t stop = ((v_m<v_n) ? v_m : v_n);
for (; v_i < stop; ++v_i) {
if ((t_76 = sl_part(v_self, v_a, v_m, v_i), !equal(t_76, sl_part(v_self, v_b, v_n, v_i)))) {
{
v_same = false;
}
}
}}
return v_same;
}
static void sl_check_disjoint(Compiler * v_self, size_t v_loan, size_t v_id) {
(void)v_self;
(void)v_loan;
(void)v_id;
size_t t_22;
Bytes t_103;
size_t t_115;
ty_Span t_158;
Bytes t_168;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
bool v_overlap = false;
(void)v_overlap;
if (t_22 = sl_path_parts(v_self, v_id), (t_22>((size_t)0))) {
{
v_overlap = sl_overlaps(v_self, v_loan, v_id);
}
} else {
{
Bytes v_name = sl_place_root(v_self, v_loan);
(void)v_name;
if ((((eq_NodeKind(v_k, sl_KSlice())) || (eq_NodeKind(v_k, sl_KIndex()))) || (eq_NodeKind(v_k, sl_KAssign())))) {
{
v_overlap = equal(v_name, sl_spelling(v_self, v_id, ((size_t)0)));
}
} else {
if ((((((eq_NodeKind(v_k, sl_KCall())) && equal(v_name, SL_BYTES("self"))) && (!sl_parallel_fold(sl_spelling(v_self, v_id, ((size_t)0))))) && (t_103 = sl_spelling(v_self, v_id, ((size_t)0)), !equal(t_103, SL_BYTES("move")))) && (!(t_115 = sl_child(v_self, v_id, ((size_t)0)), sl_is_fact(v_self, t_115, sl_ResultCall()))))) {
{
v_overlap = sl_uses_receiver(v_self, v_id);
}
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
sl_check_disjoint(v_self, v_loan, sl_child(v_self, v_id, v_i));
}}
}
}
if (v_overlap) {
{
(t_158 = sl_source_span(v_self, sl_NodeId(v_id)), t_168 = sl_place_root(v_self, v_loan), sl_report(v_self, t_158, SL_BYTES("loan_conflict"), SL_BYTES("overlapping access to a mutable argument"), SL_BYTES(""), t_168, SL_BYTES(""), ((size_t)0)));
}
}
}
}
static void sl_write_place(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
if (sl_slice_loan(sl_inferred_type(v_self, v_id))) {
sl_render(v_self, v_id, SL_BYTES("slot_$0"));
} else {
{
sl_write(v_self, SL_BYTES("&"));
sl_write_path(v_self, v_id);
}
}
}
static void sl_write_path(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
{
sl_render(v_self, v_id, SL_BYTES("v_$0"));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
sl_write(v_self, SL_BYTES(".f_"));
sl_write(v_self, sl_spelling(v_self, v_id, v_i));
}}
}
}
static bool sl_has_return(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool v_found = sl_is_kind(v_self, v_id, sl_KReturn());
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
v_found = (v_found || sl_has_return(v_self, sl_child(v_self, v_id, v_i)));
}}
return v_found;
}
static void sl_write_back(Compiler * v_self, size_t v_params) {
(void)v_self;
(void)v_params;
size_t t_36;
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_params, v_i);
(void)v_g;
if (sl_is_kind(v_self, v_g, sl_KExclusive())) {
{
{
size_t v_j = ((size_t)0);
size_t stop = (t_36 = sl_arity(v_self, v_g), sub(t_36, ((size_t)1)));
for (; v_j < stop; ++v_j) {
Bytes v_name = sl_spelling(v_self, v_g, v_j);
(void)v_name;
sl_write(v_self, SL_BYTES("*slot_"));
sl_write(v_self, v_name);
sl_write(v_self, SL_BYTES(" = v_"));
sl_write(v_self, v_name);
sl_write(v_self, SL_BYTES(";\n"));
}}
}
}
}}
}
}
static bool sl_unit_success(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_18;
size_t t_30;
Bytes t_42;
Bytes t_57;
size_t t_54;
return ((((sl_is_kind(v_self, v_id, sl_KCall()) && (t_18 = sl_arity(v_self, v_id), (t_18==((size_t)2)))) && (t_30 = sl_child(v_self, v_id, ((size_t)0)), sl_is_fact(v_self, t_30, sl_ResultCall()))) && (t_42 = sl_original(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_42, SL_BYTES("Ok")))) && (t_57 = (t_54 = sl_type_id(v_self, sl_inferred_type(v_self, v_id)), sl_spelling(v_self, t_54, ((size_t)1))), equal(t_57, SL_BYTES("Unit"))));
}
static bool sl_needs_steps(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
ty_Type t_31;
bool v_found = false;
(void)v_found;
if ((!sl_compiler_mode(v_self))) {
{
v_found = (((sl_is_kind(v_self, v_id, sl_KTry()) || (sl_is_kind(v_self, v_id, sl_KMatch()) && (t_31 = sl_inferred_type(v_self, v_id), (!eq_Type(t_31, sl_TUnknown()))))) || sl_unit_success(v_self, v_id)) || sl_slot_method(v_self, v_id));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
v_found = (v_found || sl_needs_steps(v_self, sl_child(v_self, v_id, v_i)));
}}
}
}
return v_found;
}
static void sl_prepared(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
if (sl_needs_steps(v_self, v_id)) {
sl_temp(v_self, v_id);
} else {
sl_lower(v_self, v_id, false);
}
}
static void sl_prepare_operand(Compiler * v_self, size_t v_id, size_t v_i) {
(void)v_self;
(void)v_id;
(void)v_i;
{
size_t v_n = sl_child(v_self, v_id, v_i);
(void)v_n;
if (sl_needs_steps(v_self, v_n)) {
sl_prepare(v_self, v_n);
} else {
if (sl_needs_temp(v_self, v_id, v_i)) {
{
sl_render(v_self, v_n, SL_BYTES("$i = "));
sl_lower(v_self, v_n, false);
sl_write(v_self, SL_BYTES(";\n"));
}
}
}
}
}
static void sl_choose_value(Compiler * v_self, size_t v_id, size_t v_index) {
(void)v_self;
(void)v_id;
(void)v_index;
{
size_t v_value = sl_child(v_self, v_id, v_index);
(void)v_value;
sl_prepare(v_self, v_value);
sl_render(v_self, v_id, SL_BYTES("$i = "));
sl_prepared(v_self, v_value);
sl_write(v_self, SL_BYTES(";\n"));
}
}
static void sl_prepare_choice(Compiler * v_self, size_t v_id, ty_NodeKind v_k) {
(void)v_self;
(void)v_id;
(void)v_k;
{
sl_prepare(v_self, sl_child(v_self, v_id, ((size_t)0)));
sl_render(v_self, v_id, SL_BYTES("$T $i;\nif $\077 {\n"));
if (eq_NodeKind(v_k, sl_KEither())) {
sl_render(v_self, v_id, SL_BYTES("$i = true;\n"));
} else {
sl_choose_value(v_self, v_id, ((size_t)1));
}
sl_write(v_self, SL_BYTES("} else {\n"));
if (eq_NodeKind(v_k, sl_KBoth())) {
sl_render(v_self, v_id, SL_BYTES("$i = false;\n"));
} else {
sl_choose_value(v_self, v_id, ((eq_NodeKind(v_k, sl_KEither())) ? ((size_t)1) : ((size_t)2)));
}
sl_write(v_self, SL_BYTES("}\n"));
}
}
static void sl_prepare_try(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
ty_Type t_76;
{
size_t v_input = sl_child(v_self, v_id, ((size_t)0));
(void)v_input;
sl_prepare(v_self, v_input);
sl_render(v_self, v_input, SL_BYTES("$T try_$i = "));
sl_prepared(v_self, v_input);
sl_write(v_self, SL_BYTES(";\n"));
sl_render(v_self, v_input, SL_BYTES("if (try_$i.tag == 2) {\n"));
sl_drop_to(v_self, ((size_t)0), false);
sl_write(v_self, (sl_slot_result(v_self) ? SL_BYTES("slop_result = ") : SL_BYTES("return ")));
sl_render(v_self, v_input, SL_BYTES("(slop_return_type){.tag=2,.data.p_Err=try_$i.data.p_Err};\n"));
if (sl_slot_result(v_self)) {
{
sl_write(v_self, SL_BYTES("goto slop_exit;\n"));
}
}
sl_write(v_self, SL_BYTES("}\n"));
if (t_76 = sl_inferred_type(v_self, v_id), (!eq_Type(t_76, sl_TUnit()))) {
{
sl_render(v_self, v_id, SL_BYTES("$T $i = "));
sl_render(v_self, v_input, SL_BYTES("try_$i.data.p_Ok;\n"));
}
}
}
}
static void sl_prepare(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_154;
Bytes t_175;
ty_Type t_179;
ty_Type t_190;
{
if (sl_needs_steps(v_self, v_id)) {
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if (eq_NodeKind(v_k, sl_KTry())) {
sl_prepare_try(v_self, v_id);
} else {
if (eq_NodeKind(v_k, sl_KMatch())) {
{
sl_prepare(v_self, sl_child(v_self, v_id, ((size_t)0)));
sl_render(v_self, v_id, SL_BYTES("$T $i;\n"));
sl_emit_match(v_self, v_id, sl_TUnit());
}
} else {
if ((((eq_NodeKind(v_k, sl_KBranch())) || (eq_NodeKind(v_k, sl_KBoth()))) || (eq_NodeKind(v_k, sl_KEither())))) {
sl_prepare_choice(v_self, v_id, v_k);
} else {
{
size_t v_base = sl_local_count(v_self);
(void)v_base;
if (sl_unit_success(v_self, v_id)) {
sl_write_stmt(v_self, sl_child(v_self, v_id, ((size_t)1)));
} else {
{
bool v_record = sl_owner_constructor(v_self, v_id);
(void)v_record;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
if (((v_i==((size_t)0)) && sl_slot_method(v_self, v_id))) {
sl_prepare_slot(v_self, v_id);
} else {
sl_prepare_operand(v_self, v_id, v_i);
}
size_t v_n = sl_child(v_self, v_id, v_i);
(void)v_n;
if ((((v_record && (v_i>((size_t)0))) && (t_154 = SL_NEXT_PROVEN(v_i, ((size_t)1)), (t_154<sl_arity(v_self, v_id)))) && sl_owner(v_self, sl_inferred_type(v_self, v_n)))) {
{
(t_175 = sl_record_temp_name(sl_relative_id(v_self, v_n)), t_179 = sl_inferred_type(v_self, v_n), sl_bind_local(v_self, t_175, t_179, false));
}
}
}}
}
}
if (t_190 = sl_inferred_type(v_self, v_id), (!eq_Type(t_190, sl_TUnit()))) {
{
sl_render(v_self, v_id, SL_BYTES("$T $i = "));
}
}
sl_write_expr(v_self, v_id);
sl_write(v_self, SL_BYTES(";\n"));
sl_rewind_locals(v_self, v_base);
}
}
}
}
}
}
}
}
static bool sl_owns_fields(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_21;
size_t t_37;
size_t v_base = sl_template_of(v_self, v_d);
(void)v_base;
return ((t_21 = sl_child(v_self, v_d, ((size_t)0)), sl_is_fact(v_self, t_21, sl_OwningRecord())) || ((v_base!=((size_t)0)) && (t_37 = sl_child(v_self, v_base, ((size_t)0)), sl_is_fact(v_self, t_37, sl_OwningRecord()))));
}
static bool sl_record_owner(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
size_t v_d = (sl_compiler_mode(v_self) ? ((size_t)0) : sl_type_id(v_self, v_t));
(void)v_d;
return (((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KRecord())) && sl_owns_fields(v_self, v_d));
}
static bool sl_owner_pattern(const Compiler * v_self, size_t v_d, size_t v_ref) {
(void)v_self;
(void)v_d;
(void)v_ref;
size_t t_50;
bool v_applied = sl_is_kind(v_self, v_ref, sl_KTypeApply());
(void)v_applied;
size_t v_target = (v_applied ? sl_template_type(v_self, sl_spelling(v_self, v_ref, ((size_t)0))) : ((size_t)0));
(void)v_target;
bool v_owned = sl_vector_application(v_self, v_ref);
(void)v_owned;
if ((!v_applied)) {
{
v_owned = ((t_50 = sl_formal(v_self, v_d, sl_text(v_self, v_ref)), (t_50==((size_t)0))) && sl_owner(v_self, sl_type_at(v_self, v_ref)));
}
} else {
if (((v_target!=((size_t)0)) && sl_is_kind(v_self, v_target, sl_KRecord()))) {
{
v_owned = sl_owns_fields(v_self, v_target);
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_ref);
for (; v_i < stop; ++v_i) {
v_owned = (v_owned || (sl_stores_formal(v_self, v_target, sub(v_i, ((size_t)1))) && sl_owner_pattern(v_self, v_d, sl_child(v_self, v_ref, v_i))));
}}
}
}
}
return v_owned;
}
static void sl_mark_owning_records(Compiler * v_self, size_t v_file) {
(void)v_self;
(void)v_file;
size_t t_134;
{
size_t v_plain = sl_arity(v_self, v_file);
(void)v_plain;
size_t v_count = add(v_plain, sl_generic_count(v_self));
(void)v_count;
bool v_changed = true;
(void)v_changed;
size_t v_remaining = v_count;
(void)v_remaining;
while ((v_changed && (v_remaining>((size_t)0)))) {
size_t before = v_remaining;
v_remaining = sub(v_remaining, ((size_t)1));
v_changed = false;
{
size_t v_i = ((size_t)0);
size_t stop = v_count;
for (; v_i < stop; ++v_i) {
size_t v_d = ((v_i<v_plain) ? sl_child(v_self, v_file, v_i) : sl_generic_at(v_self, sub(v_i, v_plain)));
(void)v_d;
if ((sl_is_kind(v_self, v_d, sl_KRecord()) && (!sl_owns_fields(v_self, v_d)))) {
{
{
size_t v_j = (sl_generic(v_self, v_d) ? ((size_t)2) : ((size_t)1));
size_t stop = sl_arity(v_self, v_d);
for (; v_j < stop; ++v_j) {
size_t v_f = sl_child(v_self, v_d, v_j);
(void)v_f;
if ((sl_is_kind(v_self, v_f, sl_KFieldDecl()) && sl_owner_pattern(v_self, v_d, sl_child(v_self, v_f, ((size_t)1))))) {
{
(t_134 = sl_child(v_self, v_d, ((size_t)0)), sl_set_fact(v_self, t_134, sl_OwningRecord()));
v_changed = true;
}
}
}}
}
}
}}
require(v_remaining < before, "loop measure did not decrease");
}
}
}
static bool sl_owner_constructor(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
ty_Type t_21;
return ((sl_is_kind(v_self, v_id, sl_KCall()) && (t_21 = sl_child_type(v_self, v_id, ((size_t)0)), sl_same_type(t_21, sl_inferred_type(v_self, v_id)))) && sl_record_owner(v_self, sl_inferred_type(v_self, v_id)));
}
static bool sl_record_loan(ty_Type v_t) {
(void)v_t;
return sl_same_form(v_t, sl_TRecordLoan(SL_BYTES("")));
}
static void sl_write_drop(Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
{
if (sl_vector(v_t)) {
sl_write(v_self, SL_BYTES("slop_vec_drop"));
} else {
if (eq_Type(v_t, sl_TByteVec())) {
sl_write(v_self, SL_BYTES("slop_drop_vec"));
} else {
{
sl_write(v_self, SL_BYTES("drop_"));
sl_write(v_self, sl_type_key(v_t));
}
}
}
}
}
static void sl_emit_move(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
{
ty_Type v_t = sl_inferred_type(v_self, v_id);
(void)v_t;
if (sl_vector(v_t)) {
sl_render(v_self, v_id, SL_BYTES("slop_vec_take(&$1)"));
} else {
if (eq_Type(v_t, sl_TByteVec())) {
sl_render(v_self, v_id, SL_BYTES("slop_move_vec(&$1)"));
} else {
{
sl_write(v_self, SL_BYTES("take_"));
sl_write(v_self, sl_type_key(v_t));
sl_render(v_self, v_id, SL_BYTES("(&$1)"));
}
}
}
}
}
static void sl_emit_record_owner(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_29;
{
sl_render(v_self, v_d, SL_BYTES("SL_LOCAL void drop_$0(ty_$0 *v) {\n"));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, (t_29 = sl_arity(v_self, v_d), sub(t_29, v_i)));
(void)v_f;
ty_Type v_t = sl_child_type(v_self, v_f, ((size_t)1));
(void)v_t;
if (sl_owner(v_self, v_t)) {
{
sl_write_drop(v_self, v_t);
sl_render(v_self, v_f, SL_BYTES("(&v->f_$0);\n"));
}
}
}}
sl_render(v_self, v_d, SL_BYTES("}\nSL_LOCAL void slop_elem_drop_$0(void *data, size_t i) { drop_$0(&((ty_$0 *)data)[i]); }\n"));
sl_render(v_self, v_d, SL_BYTES("SL_LOCAL ty_$0 take_$0(ty_$0 *v) { ty_$0 moved = *v; *v = (ty_$0){0}; return moved; }\n"));
}
}
static size_t sl_record_end(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_31;
size_t v_size = sl_arity(v_self, v_d);
(void)v_size;
return (((sl_contracts_allowed(v_self) && sl_private_constructor(v_self, v_d)) && (t_31 = sl_child(v_self, v_d, sub(v_size, ((size_t)1))), sl_is_kind(v_self, t_31, sl_KWhere()))) ? sub(v_size, ((size_t)1)) : v_size);
}
static size_t sl_layout_end(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
return (sl_is_kind(v_self, v_d, sl_KRecord()) ? sl_record_end(v_self, v_d) : sl_arity(v_self, v_d));
}
static void sl_record_header(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
Bytes t_28;
bool t_42;
size_t t_38;
bool t_60;
bool t_87;
size_t t_108;
bool t_143;
size_t t_138;
bool t_172;
Bytes t_164;
size_t t_161;
bool t_202;
bool t_289;
size_t t_295;
size_t t_310;
size_t t_322;
bool t_341;
size_t t_347;
{
ty_Type v_record = sl_child_type(v_self, v_d, ((size_t)0));
(void)v_record;
if ((!sl_nominal_name(v_self, v_record))) {
{
(t_28 = sl_type_key(v_record), sl_taken(v_self, v_d, t_28, SL_BYTES("type")));
}
}
(t_42 = (t_38 = sl_type_id(v_self, v_record), (t_38==v_d)), sl_need(v_self, t_42, v_d, SL_BYTES("duplicate type")));
size_t v_end = sl_record_end(v_self, v_d);
(void)v_end;
(t_60 = (v_end>((size_t)1)), sl_need(v_self, t_60, v_d, SL_BYTES("record needs a field")));
bool v_restricted = (sl_private_constructor(v_self, v_d) && (!sl_hidden_fields(v_self, v_d)));
(void)v_restricted;
(t_87 = ((!sl_private_constructor(v_self, v_d)) || (!sl_compiler_mode(v_self))), sl_need(v_self, t_87, v_d, SL_BYTES("private constructors require an ordinary program")));
bool v_state = sl_state_type(v_self, v_record);
(void)v_state;
if ((!v_state)) {
{
(t_108 = sl_child(v_self, v_d, ((size_t)0)), sl_register(v_self, t_108, v_record, false));
}
}
{
size_t v_i = ((size_t)1);
size_t stop = v_end;
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, v_i);
(void)v_f;
(t_143 = (sl_is_kind(v_self, v_f, sl_KFieldDecl()) && (t_138 = sl_arity(v_self, v_f), (t_138==((size_t)2)))), sl_need(v_self, t_143, v_f, SL_BYTES("expected a plain record field")));
{
size_t v_j = ((size_t)1);
size_t stop = v_i;
for (; v_j < stop; ++v_j) {
(t_172 = (t_164 = (t_161 = sl_child(v_self, v_d, v_j), sl_spelling(v_self, t_161, ((size_t)0))), !equal(t_164, sl_spelling(v_self, v_f, ((size_t)0)))), sl_need(v_self, t_172, v_f, SL_BYTES("duplicate field")));
}}
ty_Type v_t = sl_child_type(v_self, v_f, ((size_t)1));
(void)v_t;
(t_202 = ((!v_restricted) || ((!sl_owner(v_self, v_t)) && (!sl_resource(v_t)))), sl_need(v_self, t_202, v_f, SL_BYTES("a private constructor requires plain fields")));
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
{
sl_unavailable(v_self, sl_child(v_self, v_f, ((size_t)1)));
}
}
size_t v_dep = sl_type_id(v_self, v_t);
(void)v_dep;
(t_289 = ((((sl_scalar(v_self, v_t) || sl_resource(v_t)) || (v_state && sl_vector(v_t))) || ((!sl_compiler_mode(v_self)) && sl_owner(v_self, v_t))) || ((((v_dep!=((size_t)0)) && (!sl_state_type(v_self, v_t))) && ((!sl_is_kind(v_self, v_dep, sl_KCallback())) || sl_static_callback(v_self, v_dep))) && (!sl_owner_result(v_self, v_t)))), t_295 = sl_child(v_self, v_f, ((size_t)1)), sl_need(v_self, t_289, t_295, SL_BYTES("unsupported field type")));
if ((((!v_state) && sl_owner(v_self, v_t)) && (t_310 = sl_template_of(v_self, v_d), (t_310!=((size_t)0))))) {
{
(t_322 = sl_child(v_self, v_d, ((size_t)0)), sl_set_fact(v_self, t_322, sl_OwningRecord()));
}
}
(t_341 = (((!sl_owner(v_self, v_t)) || v_state) || sl_owns_fields(v_self, v_d)), t_347 = sl_child(v_self, v_f, ((size_t)1)), sl_need(v_self, t_341, t_347, SL_BYTES("unsupported owned field")));
sl_note_number(v_self, v_f, v_dep);
if ((!v_state)) {
{
sl_add_parameter(v_self, v_t);
}
}
}}
}
}
static void sl_field_access(Compiler * v_self, size_t v_d, size_t v_field, bool v_writing) {
(void)v_self;
(void)v_d;
(void)v_field;
(void)v_writing;
size_t t_20;
ty_Span t_33;
Bytes t_47;
ty_Span t_67;
Bytes t_81;
{
if (sl_hidden_fields(v_self, v_d)) {
{
if (t_20 = sl_module_of(v_self, v_field), (t_20!=sl_module_of(v_self, v_d))) {
{
(t_33 = sl_source_span(v_self, sl_NodeId(v_field)), t_47 = sl_spelling(v_self, v_d, ((size_t)0)), sl_report(v_self, t_33, SL_BYTES("opaque_field"), SL_BYTES("only the defining module can access this field"), SL_BYTES(""), SL_BYTES(""), t_47, ((size_t)0)));
}
}
}
} else {
if ((v_writing && sl_private_constructor(v_self, v_d))) {
{
(t_67 = sl_source_span(v_self, sl_NodeId(v_field)), t_81 = sl_spelling(v_self, v_d, ((size_t)0)), sl_report(v_self, t_67, SL_BYTES("private_field"), SL_BYTES("fields of this record are read-only"), SL_BYTES(""), SL_BYTES(""), t_81, ((size_t)0)));
}
}
}
}
}
static void sl_check_named_path(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_22;
size_t t_13;
{
(t_22 = ((t_13 = sl_path_parts(v_self, v_id), (t_13>((size_t)0))) || sl_indexed_path(v_self, v_id)), sl_need(v_self, t_22, v_id, SL_BYTES("expected a named owner")));
if (sl_is_kind(v_self, v_id, sl_KIndex())) {
sl_check_local(v_self, v_id, sl_KIndex());
} else {
if (sl_is_kind(v_self, v_id, sl_KSlotIndex())) {
sl_check_slot(v_self, v_id);
} else {
if (sl_is_kind(v_self, v_id, sl_KVariable())) {
sl_check_local(v_self, v_id, sl_KVariable());
} else {
sl_check_field(v_self, v_id, sl_is_kind(v_self, v_id, sl_KProject()));
}
}
}
}
}
static void sl_check_field(Compiler * v_self, size_t v_id, bool v_nested) {
(void)v_self;
(void)v_id;
(void)v_nested;
size_t t_58;
bool t_143;
Bytes t_198;
bool t_238;
Bytes t_271;
bool t_299;
ty_Type t_295;
{
size_t v_base = sl_child(v_self, v_id, ((size_t)0));
(void)v_base;
if ((v_nested && sl_state_field(v_self, v_base))) {
sl_check_field(v_self, v_base, false);
} else {
if (((v_nested && (!sl_compiler_mode(v_self))) && sl_is_kind(v_self, v_base, sl_KSlice()))) {
sl_check_slice(v_self, v_base);
} else {
if (((v_nested && (!sl_compiler_mode(v_self))) && ((t_58 = sl_path_parts(v_self, v_base), (t_58>((size_t)0))) || sl_indexed_path(v_self, v_base)))) {
sl_check_named_path(v_self, v_base);
} else {
if (v_nested) {
{
ty_Type v_t = (sl_is_kind(v_self, v_base, sl_KVariable()) ? sl_read_type(sl_binding_type(v_self, sl_spelling(v_self, v_base, ((size_t)0)))) : sl_TUnknown());
(void)v_t;
sl_check(v_self, v_base, ((sl_view_type(v_t) || sl_vector(v_t)) ? v_t : sl_TUnknown()));
}
} else {
sl_annotate(v_self, v_base, sl_read_type(sl_binding_type(v_self, sl_text(v_self, v_base))));
}
}
}
}
ty_Type v_t = sl_inferred_type(v_self, v_base);
(void)v_t;
(t_143 = (!eq_Type(v_t, sl_TUnknown())), sl_need(v_self, t_143, v_base, SL_BYTES("unknown local")));
size_t v_field = sl_child(v_self, v_id, ((size_t)1));
(void)v_field;
bool v_byte_field = (((eq_Type(v_t, sl_TByteVec())) && v_nested) && (!sl_is_kind(v_self, v_base, sl_KVariable())));
(void)v_byte_field;
if ((((((eq_Type(v_t, sl_TBytes())) || sl_view_type(v_t)) || sl_vector(v_t)) || v_byte_field) && (t_198 = sl_text(v_self, v_field), equal(t_198, SL_BYTES("len"))))) {
sl_annotate(v_self, v_id, sl_TUsize());
} else {
{
size_t v_d = sl_type_id(v_self, (sl_context_type(v_t) ? sl_TNamed(SL_BYTES("CompilerState")) : v_t));
(void)v_d;
(t_238 = ((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KRecord())), sl_need(v_self, t_238, v_field, SL_BYTES("expected a record")));
sl_field_access(v_self, v_d, v_field, false);
{
size_t v_i = ((size_t)1);
size_t stop = sl_record_end(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, v_i);
(void)v_f;
if ((t_271 = sl_spelling(v_self, v_f, ((size_t)0)), equal(t_271, sl_text(v_self, v_field)))) {
{
sl_annotate(v_self, v_id, sl_child_type(v_self, v_f, ((size_t)1)));
}
}
}}
(t_299 = (t_295 = sl_inferred_type(v_self, v_id), (!eq_Type(t_295, sl_TUnknown()))), sl_need(v_self, t_299, v_field, SL_BYTES("unknown field")));
}
}
}
}
static Bytes sl_field_format(const Compiler * v_self, size_t v_id, bool v_nested) {
(void)v_self;
(void)v_id;
(void)v_nested;
ty_Type t_36;
ty_Type t_70;
return (sl_context_type(sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0)))) ? (v_nested ? SL_BYTES("($0)->f_$1") : SL_BYTES("v_$0->f_$1")) : (((((t_36 = sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0))), (eq_Type(t_36, sl_TBytes()))) || sl_view_type(sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0))))) || sl_vector(sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0))))) || (t_70 = sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0))), (eq_Type(t_70, sl_TByteVec())))) ? (v_nested ? SL_BYTES("($0).len") : SL_BYTES("v_$0.len")) : (v_nested ? SL_BYTES("($0).f_$1") : SL_BYTES("v_$0.f_$1"))));
}
static void sl_open_layout(Compiler * v_self, ty_Type v_t, bool v_named) {
(void)v_self;
(void)v_t;
(void)v_named;
{
sl_write(v_self, (v_named ? SL_BYTES("struct ") : SL_BYTES("typedef struct ")));
if (v_named) {
{
sl_write(v_self, SL_BYTES("s_"));
sl_write(v_self, sl_type_key(v_t));
sl_write(v_self, SL_BYTES(" "));
}
}
}
}
static void sl_close_layout(Compiler * v_self, ty_Type v_t, bool v_named) {
(void)v_self;
(void)v_t;
(void)v_named;
{
if ((!v_named)) {
{
sl_write(v_self, SL_BYTES(" ty_"));
sl_write(v_self, sl_type_key(v_t));
}
}
sl_write(v_self, SL_BYTES(";\n"));
}
}
static void sl_emit_record(Compiler * v_self, size_t v_d, bool v_named) {
(void)v_self;
(void)v_d;
(void)v_named;
ty_Type t_18;
ty_Type t_66;
{
(t_18 = sl_child_type(v_self, v_d, ((size_t)0)), sl_open_layout(v_self, t_18, v_named));
sl_write(v_self, SL_BYTES("{\n"));
{
size_t v_i = ((size_t)1);
size_t stop = sl_record_end(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, v_i);
(void)v_f;
sl_write_type(v_self, sl_child_type(v_self, v_f, ((size_t)1)));
sl_render(v_self, v_f, SL_BYTES(" f_$0;\n"));
}}
sl_write(v_self, SL_BYTES("}"));
(t_66 = sl_child_type(v_self, v_d, ((size_t)0)), sl_close_layout(v_self, t_66, v_named));
if ((!sl_state_type(v_self, sl_child_type(v_self, v_d, ((size_t)0))))) {
{
sl_emit_record_constructor(v_self, v_d);
}
}
if (sl_owns_fields(v_self, v_d)) {
{
sl_emit_record_owner(v_self, v_d);
}
}
}
}
static void sl_emit_record_constructor(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_88;
{
sl_render(v_self, v_d, SL_BYTES("SL_LOCAL ty_$0 sl_$0("));
{
size_t v_i = ((size_t)1);
size_t stop = sl_record_end(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, v_i);
(void)v_f;
if (v_i>((size_t)1)) {
{
sl_write(v_self, SL_BYTES(", "));
}
}
sl_write_type(v_self, sl_child_type(v_self, v_f, ((size_t)1)));
sl_render(v_self, v_f, SL_BYTES(" v_$0"));
}}
sl_render(v_self, v_d, SL_BYTES(") { return (ty_$0){"));
{
size_t v_i = ((size_t)1);
size_t stop = sl_record_end(v_self, v_d);
for (; v_i < stop; ++v_i) {
if (v_i>((size_t)1)) {
{
sl_write(v_self, SL_BYTES(", "));
}
}
(t_88 = sl_child(v_self, v_d, v_i), sl_render(v_self, t_88, SL_BYTES("v_$0")));
}}
sl_write(v_self, SL_BYTES("}; }\n"));
}
}
static size_t sl_dependency_of(const Compiler * v_self, size_t v_d, size_t v_i) {
(void)v_self;
(void)v_d;
(void)v_i;
size_t v_dep = (sl_is_kind(v_self, v_d, sl_KTypeApply()) ? sl_type_id(v_self, sl_child_type(v_self, v_d, v_i)) : sl_number_of(v_self, sl_child(v_self, v_d, v_i)));
(void)v_dep;
return (sl_static_callback(v_self, v_dep) ? ((size_t)0) : v_dep);
}
static size_t sl_blocked_by(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_79;
size_t v_blocked = ((size_t)0);
(void)v_blocked;
{
size_t v_i = ((size_t)1);
size_t stop = sl_layout_end(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_dependency = sl_dependency_of(v_self, v_d, v_i);
(void)v_dependency;
if ((!sl_compiler_mode(v_self))) {
{
ty_Type v_t = sl_member_type(v_self, v_d, v_i);
(void)v_t;
while (sl_vector(v_t)) {
size_t before = (sl_type_key(v_t)).len;
v_t = sl_element(v_t);
require((sl_type_key(v_t)).len < before, "loop measure did not decrease");
}
if (sl_record_owner(v_self, v_t)) {
{
v_dependency = sl_type_id(v_self, v_t);
}
}
}
}
if (((v_dependency!=((size_t)0)) && (t_79 = sl_number_of(v_self, v_dependency), (t_79==((size_t)0))))) {
{
v_blocked = v_dependency;
}
}
}}
return v_blocked;
}
static void sl_measure_layout(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
bool t_84;
size_t t_80;
size_t t_90;
size_t t_125;
bool t_216;
size_t t_212;
size_t t_222;
bool t_257;
bool t_301;
bool t_318;
bool t_336;
size_t t_348;
{
bool v_record = sl_is_kind(v_self, v_d, sl_KRecord());
(void)v_record;
bool v_state = (v_record && sl_state_type(v_self, sl_child_type(v_self, v_d, ((size_t)0))));
(void)v_state;
size_t v_words = ((size_t)0);
(void)v_words;
bool v_shared = true;
(void)v_shared;
bool v_handles = false;
(void)v_handles;
{
size_t v_i = ((size_t)1);
size_t stop = sl_layout_end(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_dep = sl_dependency_of(v_self, v_d, v_i);
(void)v_dep;
ty_Type v_t = sl_member_type(v_self, v_d, v_i);
(void)v_t;
if ((v_state && (v_dep!=((size_t)0)))) {
{
(t_84 = (t_80 = sl_number_of(v_self, sl_child(v_self, v_dep, ((size_t)0))), (t_80==((size_t)0))), t_90 = sl_child(v_self, v_d, v_i), sl_need(v_self, t_84, t_90, SL_BYTES("compiler state cannot contain nested handles")));
}
}
if ((!sl_shareable(v_self, v_t, v_dep))) {
{
v_shared = false;
}
}
if ((sl_resource(v_t) || ((v_dep!=((size_t)0)) && (t_125 = sl_number_of(v_self, sl_child(v_self, v_dep, ((size_t)0))), (t_125!=((size_t)0)))))) {
{
v_handles = true;
}
}
size_t v_size = ((v_dep!=((size_t)0)) ? sl_number_of(v_self, v_dep) : (((((eq_Type(v_t, sl_TF64())) || (eq_Type(v_t, sl_TI64()))) || (eq_Type(v_t, sl_TU64()))) || (eq_Type(v_t, sl_TFileMapping()))) ? ((size_t)4) : ((eq_Type(v_t, sl_TBytes())) ? ((size_t)2) : (sl_vector(v_t) ? ((size_t)4) : (sl_owner(v_self, v_t) ? ((size_t)3) : ((size_t)1))))));
(void)v_size;
if (v_record) {
{
(t_216 = (v_size<=(t_212 = sl_record_limit(v_self), sub(t_212, v_words))), t_222 = sl_child(v_self, v_d, v_i), sl_need(v_self, t_216, t_222, SL_BYTES("record layout too large")));
v_words = add(v_words, v_size);
}
} else {
if (v_size>v_words) {
{
v_words = v_size;
}
}
}
}}
if ((!v_record)) {
{
(t_257 = (v_words<sl_record_limit(v_self)), sl_need(v_self, t_257, v_d, SL_BYTES("union layout too large")));
v_words = add(v_words, ((size_t)1));
}
}
sl_note_number(v_self, v_d, v_words);
size_t v_usage = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0)));
(void)v_usage;
if ((sl_private_constructor(v_self, v_d) && (!sl_hidden_fields(v_self, v_d)))) {
{
(t_301 = (!v_handles), sl_need(v_self, t_301, v_d, SL_BYTES("a private constructor requires plain fields")));
}
}
if (v_usage!=((size_t)0)) {
{
(t_318 = (!v_handles), sl_need(v_self, t_318, v_usage, SL_BYTES("a vector element cannot contain a resource handle")));
}
}
if ((v_record && sl_owns_fields(v_self, v_d))) {
(t_336 = (!v_handles), sl_need(v_self, t_336, v_d, SL_BYTES("an owning record cannot contain a resource handle")));
} else {
(t_348 = sl_child(v_self, v_d, ((size_t)0)), sl_note_number(v_self, t_348, ((!v_shared) ? ((size_t)1) : (v_handles ? ((size_t)2) : ((size_t)0)))));
}
}
}
static void sl_emit_layouts(Compiler * v_self, size_t v_file) {
(void)v_self;
(void)v_file;
size_t t_143;
size_t t_152;
{
size_t v_start = (sl_compiler_mode(v_self) ? ((size_t)1) : ((size_t)0));
(void)v_start;
size_t v_left = ((size_t)0);
(void)v_left;
{
size_t v_i = v_start;
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
ty_NodeKind v_k = sl_node_kind(v_self, sl_child(v_self, v_file, v_i));
(void)v_k;
if (((!eq_NodeKind(v_k, sl_KFunction())) && (!eq_NodeKind(v_k, sl_KCallback())))) {
{
v_left = SL_NEXT_PROVEN(v_left, ((size_t)1));
}
}
}}
bool v_named = false;
(void)v_named;
{
size_t v_i = v_start;
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
v_named = (v_named || sl_static_callback(v_self, sl_child(v_self, v_file, v_i)));
}}
if (v_named) {
{
sl_emit_static_callbacks(v_self, v_file);
}
}
while (v_left>((size_t)0)) {
size_t before = v_left;
size_t v_before = v_left;
(void)v_before;
size_t v_blocked = v_file;
(void)v_blocked;
{
size_t v_i = v_start;
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_file, v_i);
(void)v_d;
if ((((!sl_is_kind(v_self, v_d, sl_KFunction())) && (!sl_is_kind(v_self, v_d, sl_KCallback()))) && (t_143 = sl_number_of(v_self, v_d), (t_143==((size_t)0))))) {
{
if (t_152 = sl_blocked_by(v_self, v_d), (t_152==((size_t)0))) {
{
ty_Type v_compared = sl_inferred_type(v_self, v_d);
(void)v_compared;
sl_measure_layout(v_self, v_d);
size_t v_first = sl_code_offset(v_self);
(void)v_first;
if (sl_is_kind(v_self, v_d, sl_KRecord())) {
sl_emit_record(v_self, v_d, v_named);
} else {
sl_emit_sum(v_self, v_d, v_named);
}
if (!eq_Type(v_compared, sl_TUnknown())) {
{
sl_emit_equality(v_self, v_d, v_compared);
}
}
sl_code_part(v_self, v_d, v_first);
v_left = sub(v_left, ((size_t)1));
}
} else {
{
v_blocked = v_d;
}
}
}
}
}}
if (v_left==v_before) {
{
{
size_t v_step = ((size_t)0);
size_t stop = v_left;
for (; v_step < stop; ++v_step) {
v_blocked = sl_blocked_by(v_self, v_blocked);
}}
sl_error_at(v_self, v_blocked, (sl_is_kind(v_self, v_blocked, sl_KRecord()) ? SL_BYTES("recursive record layout") : SL_BYTES("recursive union layout")));
}
}
require(v_left < before, "loop measure did not decrease");
}
}
}
static bool sl_result_key(ty_Type v_t) {
(void)v_t;
return sl_same_form(v_t, sl_TResult(SL_BYTES("")));
}
static bool sl_result_case(Bytes v_name) {
(void)v_name;
return (equal(v_name, SL_BYTES("Ok")) || equal(v_name, SL_BYTES("Err")));
}
static void sl_instance_header(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
bool t_62;
size_t t_68;
{
{
size_t v_i = ((size_t)1);
size_t stop = ((size_t)3);
for (; v_i < stop; ++v_i) {
ty_Type v_t = sl_child_type(v_self, v_d, v_i);
(void)v_t;
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
{
sl_unavailable(v_self, sl_child(v_self, v_d, v_i));
}
}
(t_62 = ((((eq_Type(v_t, sl_TUnit())) || sl_owner(v_self, v_t)) && (v_i==((size_t)1))) || sl_value_type(v_self, v_t)), t_68 = sl_child(v_self, v_d, v_i), sl_need(v_self, t_62, t_68, SL_BYTES("unsupported Result payload")));
}}
}
}
static bool sl_needs_context(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
ty_Type t_39;
return (sl_is_kind(v_self, v_id, sl_KNumber()) || ((sl_is_kind(v_self, v_id, sl_KCall()) && sl_result_case(sl_original(v_self, sl_child(v_self, v_id, ((size_t)0))))) && (t_39 = sl_return_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))), (eq_Type(t_39, sl_TUnknown())))));
}
static void sl_check_constructor(Compiler * v_self, size_t v_id, ty_Type v_t) {
(void)v_self;
(void)v_id;
(void)v_t;
Bytes t_24;
size_t t_35;
bool t_69;
size_t t_49;
size_t t_63;
size_t t_78;
bool t_136;
size_t t_142;
size_t t_167;
bool t_180;
size_t t_186;
size_t t_204;
Bytes t_210;
{
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
bool v_success = (t_24 = sl_original(v_self, v_site), equal(t_24, SL_BYTES("Ok")));
(void)v_success;
ty_Type v_payload = (t_35 = sl_type_id(v_self, v_t), sl_child_type(v_self, t_35, (v_success ? ((size_t)1) : ((size_t)2))));
(void)v_payload;
(t_69 = ((t_49 = sl_arity(v_self, v_id), (t_49==((size_t)2))) || ((eq_Type(v_payload, sl_TUnit())) && (t_63 = sl_arity(v_self, v_id), (t_63==((size_t)1))))), sl_need(v_self, t_69, v_id, SL_BYTES("wrong number of constructor arguments")));
if (t_78 = sl_arity(v_self, v_id), (t_78==((size_t)2))) {
{
if (sl_owner(v_self, v_payload)) {
sl_error_at(v_self, v_id, SL_BYTES("owned Ok must be a direct return"));
} else {
if (eq_Type(v_payload, sl_TUnit())) {
{
ty_NodeKind v_k = sl_node_kind(v_self, sl_child(v_self, v_id, ((size_t)1)));
(void)v_k;
(t_136 = ((((eq_NodeKind(v_k, sl_KUnit())) || (eq_NodeKind(v_k, sl_KCall()))) || (eq_NodeKind(v_k, sl_KTry()))) || (eq_NodeKind(v_k, sl_KMethod()))), t_142 = sl_child(v_self, v_id, ((size_t)1)), sl_need(v_self, t_136, t_142, SL_BYTES("expected a Unit expression")));
sl_check_stmt(v_self, sl_child(v_self, v_id, ((size_t)1)));
if (eq_NodeKind(v_k, sl_KCall())) {
{
{
ty_0G1 t_194 = sl_function_id(v_self, (t_167 = sl_child(v_self, v_id, ((size_t)1)), sl_spelling(v_self, t_167, ((size_t)0))));
switch (t_194.tag) {
case 2: {
ty_NodeId v_node = t_194.data.p_Some;
(void)v_node;
(t_180 = (!sl_writes_slots(v_self, v_node.f_raw)), t_186 = sl_child(v_self, v_id, ((size_t)1)), sl_need(v_self, t_180, t_186, SL_BYTES("mutable call requires a statement")));
break;
}
case 1: {
break;
}
default: abort();
}}
}
}
}
} else {
(t_204 = sl_child(v_self, v_id, ((size_t)1)), t_210 = sl_original(v_self, v_site), sl_check_as(v_self, t_204, v_payload, t_210, ((size_t)1)));
}
}
}
}
sl_set_fact(v_self, v_site, sl_ResultCall());
sl_annotate(v_self, v_id, v_t);
}
}
static void sl_guide_try(Compiler * v_self, size_t v_input, ty_Type v_want, ty_Type v_result) {
(void)v_self;
(void)v_input;
(void)v_want;
(void)v_result;
size_t t_25;
Bytes t_77;
size_t t_86;
size_t t_95;
size_t t_122;
size_t t_138;
ty_Type t_146;
size_t t_143;
{
if (((sl_is_kind(v_self, v_input, sl_KCall()) && (t_25 = sl_child(v_self, v_input, ((size_t)0)), sl_is_kind(v_self, t_25, sl_KName()))) && sl_result_key(v_result))) {
{
size_t v_decl = sl_callable_template(v_self, sl_spelling(v_self, v_input, ((size_t)0)));
(void)v_decl;
if (((v_decl!=((size_t)0)) && sl_is_kind(v_self, v_decl, sl_KFunction()))) {
{
size_t v_pattern = sl_child(v_self, v_decl, ((size_t)3));
(void)v_pattern;
if (((sl_is_kind(v_self, v_pattern, sl_KTypeApply()) && (t_77 = sl_spelling(v_self, v_pattern, ((size_t)0)), equal(t_77, SL_BYTES("Result")))) && (t_86 = sl_arity(v_self, v_pattern), (t_86==((size_t)3))))) {
{
if (t_95 = sl_template_of(v_self, v_input), (t_95==((size_t)0))) {
{
sl_begin_types(v_self, v_input, v_decl);
}
}
if (!eq_Type(v_want, sl_TUnknown())) {
{
(t_122 = sl_child(v_self, v_pattern, ((size_t)1)), sl_infer_pattern(v_self, v_input, t_122, v_want, v_input));
}
}
(t_138 = sl_child(v_self, v_pattern, ((size_t)2)), t_146 = (t_143 = sl_type_id(v_self, v_result), sl_child_type(v_self, t_143, ((size_t)2))), sl_infer_pattern(v_self, v_input, t_138, t_146, v_input));
}
}
}
}
}
}
}
}
static void sl_check_try(Compiler * v_self, size_t v_id, ty_Type v_want) {
(void)v_self;
(void)v_id;
(void)v_want;
size_t t_17;
ty_Span t_72;
Bytes t_82;
ty_Span t_99;
Bytes t_109;
size_t t_126;
ty_Span t_152;
Bytes t_160;
Bytes t_164;
{
ty_Type v_result = (t_17 = sl_number_of(v_self, v_id), sl_child_type(v_self, t_17, ((size_t)2)));
(void)v_result;
size_t v_input = sl_child(v_self, v_id, ((size_t)0));
(void)v_input;
sl_guide_try(v_self, v_input, v_want, v_result);
if (sl_fallible_integer(v_self, v_input)) {
sl_check_integer_mode(v_self, v_input, v_want);
} else {
sl_check(v_self, v_input, sl_TUnknown());
}
ty_Type v_source = sl_inferred_type(v_self, v_input);
(void)v_source;
if ((!sl_result_key(v_result))) {
(t_72 = sl_source_span(v_self, sl_NodeId(v_id)), t_82 = sl_diagnostic_type(v_self, v_result), sl_report(v_self, t_72, SL_BYTES("expected_result"), SL_BYTES("\077 requires a Result return type"), SL_BYTES("Result[T,E]"), t_82, SL_BYTES(""), ((size_t)0)));
} else {
if ((!sl_result_key(v_source))) {
(t_99 = sl_source_span(v_self, sl_NodeId(v_input)), t_109 = sl_diagnostic_type(v_self, v_source), sl_report(v_self, t_99, SL_BYTES("expected_result"), SL_BYTES("\077 requires a Result operand"), SL_BYTES("Result[T,E]"), t_109, SL_BYTES(""), ((size_t)0)));
} else {
{
size_t v_d = sl_type_id(v_self, v_source);
(void)v_d;
ty_Type v_expected = (t_126 = sl_type_id(v_self, v_result), sl_child_type(v_self, t_126, ((size_t)2)));
(void)v_expected;
ty_Type v_actual = sl_child_type(v_self, v_d, ((size_t)2));
(void)v_actual;
if ((!sl_same_type(v_expected, v_actual))) {
{
(t_152 = sl_source_span(v_self, sl_NodeId(v_id)), t_160 = sl_diagnostic_type(v_self, v_expected), t_164 = sl_diagnostic_type(v_self, v_actual), sl_report(v_self, t_152, SL_BYTES("error_type"), SL_BYTES("\077 cannot change the error type"), t_160, t_164, SL_BYTES(""), ((size_t)0)));
}
}
sl_annotate(v_self, v_id, sl_child_type(v_self, v_d, ((size_t)1)));
}
}
}
}
}
static void sl_emit_constructor(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_17;
Bytes t_35;
size_t t_32;
{
bool v_ok = (t_17 = sl_original(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_17, SL_BYTES("Ok")));
(void)v_ok;
bool v_unit = (v_ok && (t_35 = (t_32 = sl_type_id(v_self, sl_inferred_type(v_self, v_id)), sl_spelling(v_self, t_32, ((size_t)1))), equal(t_35, SL_BYTES("Unit"))));
(void)v_unit;
sl_render(v_self, v_id, SL_BYTES("(($T){.tag="));
sl_write(v_self, (v_ok ? SL_BYTES("1") : SL_BYTES("2")));
if ((!v_unit)) {
{
sl_render(v_self, v_id, (v_ok ? SL_BYTES(",.data.p_Ok=$1") : SL_BYTES(",.data.p_Err=$1")));
}
}
sl_write(v_self, SL_BYTES("})"));
}
}
static void sl_host_services(Compiler * v_self) {
(void)v_self;
{
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("Bool,Bytes"), SL_BYTES("ensure"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES(""), SL_BYTES("reject stop_usage"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES(""), SL_BYTES("word_limit read_octet"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES(""), SL_BYTES("input_bytes"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Bytes"), SL_BYTES("utf8_bad_end"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("Bytes"), SL_BYTES("hex_real"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("Bytes"), SL_BYTES("is_directory"));
sl_provide(v_self, SL_BYTES("SourceRead"), SL_BYTES("Bytes,Bool"), SL_BYTES("checked_read"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("Token"), SL_BYTES("token_tag"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Token"), SL_BYTES("token_end"));
sl_provide(v_self, SL_BYTES("Mark"), SL_BYTES("usize,usize"), SL_BYTES("make_mark"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Mark"), SL_BYTES("mark_start mark_count"));
sl_provide(v_self, SL_BYTES("in Compiler"), SL_BYTES(""), SL_BYTES("baseline"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler"), SL_BYTES("parse_input"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Parser,Bytes,usize,usize,usize"), SL_BYTES("scan_into_tree"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Parser,Bytes,usize,usize,Bytes"), SL_BYTES("token_failure"));
}
}
static bool sl_has_request(const Compiler * v_self) {
(void)v_self;
{
ty_0G1 t_17 = sl_function_id(v_self, SL_BYTES("run_request"));
switch (t_17.tag) {
case 2: {
ty_NodeId v_id = t_17.data.p_Some;
(void)v_id;
return true;
}
case 1: {
return false;
}
default: abort();
}}
}
static bool sl_state_type(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
return ((eq_Type(v_t, sl_TNamed(SL_BYTES("CompilerState")))) && sl_hosted(v_self));
}
static bool sl_hosted(const Compiler * v_self) {
(void)v_self;
ty_Type t_11;
return (sl_compiler_mode(v_self) && (t_11 = sl_return_type(v_self, SL_BYTES("baseline")), (eq_Type(t_11, sl_TCompilerIn()))));
}
static bool sl_context_type(ty_Type v_t) {
(void)v_t;
return ((eq_Type(v_t, sl_TCompilerIn())) || (eq_Type(v_t, sl_TParserIn())));
}
static bool sl_state_field(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
return (sl_is_kind(v_self, v_n, sl_KField()) && sl_context_type(sl_read_type(sl_binding_type(v_self, sl_spelling(v_self, v_n, ((size_t)0))))));
}
static void sl_host_member(Compiler * v_self, size_t v_id, Bytes v_record, Bytes v_field, ty_Type v_ty) {
(void)v_self;
(void)v_id;
(void)v_record;
(void)v_field;
(void)v_ty;
bool t_37;
Bytes t_66;
bool t_81;
ty_Type t_78;
{
size_t v_d = sl_type_id(v_self, sl_parse_type(v_record));
(void)v_d;
(t_37 = ((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KRecord())), sl_need(v_self, t_37, v_id, SL_BYTES("expected a compiler host record")));
bool v_found = false;
(void)v_found;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_item = sl_child(v_self, v_d, v_i);
(void)v_item;
if ((t_66 = sl_spelling(v_self, v_item, ((size_t)0)), equal(t_66, v_field))) {
{
(t_81 = (t_78 = sl_child_type(v_self, v_item, ((size_t)1)), sl_same_type(t_78, v_ty)), sl_need(v_self, t_81, v_item, SL_BYTES("incorrect compiler host field type")));
v_found = true;
}
}
}}
sl_need(v_self, v_found, v_d, SL_BYTES("missing compiler host field"));
}
}
static bool sl_tree_entry(const Compiler * v_self, Bytes v_name, ty_Type v_context, ty_Type v_last) {
(void)v_self;
(void)v_name;
(void)v_context;
(void)v_last;
ty_Type t_16;
size_t t_24;
ty_Type t_36;
ty_Type t_46;
ty_Type t_57;
ty_Type t_68;
ty_Type t_80;
return (((((((t_16 = sl_return_type(v_self, v_name), (eq_Type(t_16, sl_TUnit()))) && (t_24 = sl_arg_count(v_self, v_name), (t_24==((size_t)5)))) && (t_36 = sl_argument_type(v_self, v_name, ((size_t)0)), sl_same_type(t_36, v_context))) && (t_46 = sl_argument_type(v_self, v_name, ((size_t)1)), (eq_Type(t_46, sl_TBytes())))) && (t_57 = sl_argument_type(v_self, v_name, ((size_t)2)), (eq_Type(t_57, sl_TUsize())))) && (t_68 = sl_argument_type(v_self, v_name, ((size_t)3)), (eq_Type(t_68, sl_TUsize())))) && (t_80 = sl_argument_type(v_self, v_name, ((size_t)4)), sl_same_type(t_80, v_last)));
}
static void sl_check_host(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_92;
ty_Type t_58;
size_t t_69;
ty_Type t_78;
size_t t_87;
ty_Type t_173;
bool t_297;
ty_Type t_182;
size_t t_190;
ty_Type t_201;
ty_Type t_212;
ty_Type t_221;
size_t t_230;
ty_Type t_241;
ty_Type t_252;
ty_Type t_263;
ty_Type t_272;
size_t t_281;
ty_Type t_292;
{
(t_92 = (((((((((sl_entry(v_self, SL_BYTES("run_request"), sl_TCompilerMut()) && sl_entry(v_self, SL_BYTES("start_parser"), sl_TParserMut())) && sl_entry(v_self, SL_BYTES("enter"), sl_TParserMut())) && sl_entry(v_self, SL_BYTES("leave"), sl_TParserMut())) && sl_tree_entry(v_self, SL_BYTES("store_node"), sl_TCompilerMut(), sl_TUsize())) && sl_tree_entry(v_self, SL_BYTES("syntax_issue"), sl_TCompilerMut(), sl_TBytes())) && (t_58 = sl_return_type(v_self, SL_BYTES("read_options")), (eq_Type(t_58, sl_TNamed(SL_BYTES("Settings")))))) && (t_69 = sl_arg_count(v_self, SL_BYTES("read_options")), (t_69==((size_t)0)))) && (t_78 = sl_return_type(v_self, SL_BYTES("frame_size")), (eq_Type(t_78, sl_TUsize())))) && (t_87 = sl_arg_count(v_self, SL_BYTES("frame_size")), (t_87==((size_t)0)))), sl_need(v_self, t_92, v_id, SL_BYTES("invalid compiler host interface")));
sl_host_member(v_self, v_id, SL_BYTES("CompilerState"), SL_BYTES("config"), sl_TNamed(SL_BYTES("Settings")));
sl_host_member(v_self, v_id, SL_BYTES("CompilerState"), SL_BYTES("source"), sl_TBytes());
sl_host_member(v_self, v_id, SL_BYTES("CompilerState"), SL_BYTES("output"), sl_TBuffer());
sl_host_member(v_self, v_id, SL_BYTES("CompilerState"), SL_BYTES("saved_output"), sl_TBytes());
sl_host_member(v_self, v_id, SL_BYTES("Settings"), SL_BYTES("session"), sl_TBool());
sl_host_member(v_self, v_id, SL_BYTES("SourceRead"), SL_BYTES("fault"), sl_TUsize());
sl_host_member(v_self, v_id, SL_BYTES("SourceRead"), SL_BYTES("data"), sl_TBytes());
if (t_173 = sl_return_type(v_self, SL_BYTES("disk_start")), (!eq_Type(t_173, sl_TUnknown()))) {
{
(t_297 = ((((((((((((t_182 = sl_return_type(v_self, SL_BYTES("disk_start")), (eq_Type(t_182, sl_TUnit()))) && (t_190 = sl_arg_count(v_self, SL_BYTES("disk_start")), (t_190==((size_t)2)))) && (t_201 = sl_argument_type(v_self, SL_BYTES("disk_start"), ((size_t)0)), (eq_Type(t_201, sl_TCompilerMut())))) && (t_212 = sl_argument_type(v_self, SL_BYTES("disk_start"), ((size_t)1)), (eq_Type(t_212, sl_TBool())))) && (t_221 = sl_return_type(v_self, SL_BYTES("disk_status")), (eq_Type(t_221, sl_TUnit())))) && (t_230 = sl_arg_count(v_self, SL_BYTES("disk_status")), (t_230==((size_t)3)))) && (t_241 = sl_argument_type(v_self, SL_BYTES("disk_status"), ((size_t)0)), (eq_Type(t_241, sl_TCompilerIn())))) && (t_252 = sl_argument_type(v_self, SL_BYTES("disk_status"), ((size_t)1)), (eq_Type(t_252, sl_TBytes())))) && (t_263 = sl_argument_type(v_self, SL_BYTES("disk_status"), ((size_t)2)), (eq_Type(t_263, sl_TBool())))) && (t_272 = sl_return_type(v_self, SL_BYTES("focus_digest")), (eq_Type(t_272, sl_TBytes())))) && (t_281 = sl_arg_count(v_self, SL_BYTES("focus_digest")), (t_281==((size_t)1)))) && (t_292 = sl_argument_type(v_self, SL_BYTES("focus_digest"), ((size_t)0)), (eq_Type(t_292, sl_TBytes())))), sl_need(v_self, t_297, v_id, SL_BYTES("invalid cache host interface")));
sl_host_member(v_self, v_id, SL_BYTES("Settings"), SL_BYTES("compiler"), sl_TBool());
sl_host_member(v_self, v_id, SL_BYTES("Settings"), SL_BYTES("file"), sl_TBytes());
sl_host_member(v_self, v_id, SL_BYTES("Settings"), SL_BYTES("cache_dir"), sl_TBytes());
sl_host_member(v_self, v_id, SL_BYTES("Settings"), SL_BYTES("cache_stats"), sl_TBool());
sl_host_member(v_self, v_id, SL_BYTES("CompilerState"), SL_BYTES("disk_enabled"), sl_TBool());
sl_host_member(v_self, v_id, SL_BYTES("CompilerState"), SL_BYTES("disk_hit"), sl_TBool());
sl_host_member(v_self, v_id, SL_BYTES("CompilerState"), SL_BYTES("disk_prior"), sl_TBytes());
sl_host_member(v_self, v_id, SL_BYTES("CompilerState"), SL_BYTES("disk_output"), sl_TBytes());
}
}
}
}
static void sl_check_state_field(Compiler * v_self, size_t v_n, bool v_writing) {
(void)v_self;
(void)v_n;
(void)v_writing;
bool t_19;
bool t_52;
{
(t_19 = (sl_state_field(v_self, v_n) && sl_hosted(v_self)), sl_need(v_self, t_19, v_n, SL_BYTES("fields and slices are read-only")));
ty_Type v_t = sl_binding_type(v_self, sl_spelling(v_self, v_n, ((size_t)0)));
(void)v_t;
(t_52 = (((!v_writing) || (eq_Type(v_t, sl_TCompilerMut()))) || (eq_Type(v_t, sl_TParserMut()))), sl_need(v_self, t_52, v_n, SL_BYTES("read-only compiler context")));
sl_check_field(v_self, v_n, false);
}
}
static void sl_check_table(Compiler * v_self, size_t v_n, bool v_writing) {
(void)v_self;
(void)v_n;
(void)v_writing;
bool t_24;
{
sl_check_state_field(v_self, v_n, v_writing);
(t_24 = sl_vector(sl_inferred_type(v_self, v_n)), sl_need(v_self, t_24, v_n, SL_BYTES("expected a compiler table")));
}
}
static void sl_check_state_handle(Compiler * v_self, size_t v_id, Bytes v_callee, size_t v_argument) {
(void)v_self;
(void)v_id;
(void)v_callee;
(void)v_argument;
bool t_104;
{
ty_Type v_mode = (sl_is_kind(v_self, v_id, sl_KField()) ? sl_binding_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))) : sl_TUnknown());
(void)v_mode;
bool v_map_read = (((equal(v_callee, SL_BYTES("map_get")) || equal(v_callee, SL_BYTES("map_has"))) || equal(v_callee, SL_BYTES("map_len"))) || equal(v_callee, SL_BYTES("map_key")));
(void)v_map_read;
bool v_buffer_read = (equal(v_callee, SL_BYTES("buf_size")) || equal(v_callee, SL_BYTES("buf_bytes")));
(void)v_buffer_read;
(t_104 = (((eq_Type(v_mode, sl_TCompilerMut())) || (eq_Type(v_mode, sl_TParserMut()))) || ((v_argument==((size_t)1)) && (v_map_read || v_buffer_read))), sl_need(v_self, t_104, v_id, SL_BYTES("cannot expose a handle from a read-only compiler context")));
}
}
static void sl_check_slot(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_50;
bool t_67;
size_t t_82;
ty_Type t_106;
ty_Type t_114;
{
size_t v_field = sl_child(v_self, v_id, ((size_t)0));
(void)v_field;
if (sl_compiler_mode(v_self)) {
sl_check_table(v_self, v_field, false);
} else {
if (sl_is_kind(v_self, v_field, sl_KSlice())) {
sl_check_slice(v_self, v_field);
} else {
{
sl_check_named_path(v_self, v_field);
ty_Type v_t = sl_inferred_type(v_self, v_field);
(void)v_t;
(t_50 = (!eq_Type(v_t, sl_TBytes())), sl_need(v_self, t_50, v_field, SL_BYTES("name these bytes before you index them, as in let s=p.name and then s[0]")));
(t_67 = (sl_vector(v_t) || (eq_Type(v_t, sl_TByteVec()))), sl_need(v_self, t_67, v_field, SL_BYTES("non-vector fields are read-only")));
}
}
}
(t_82 = sl_child(v_self, v_id, ((size_t)1)), sl_check(v_self, t_82, sl_TUsize()));
if (sl_compiler_mode(v_self)) {
{
sl_check_table_index(v_self, v_field, sl_child(v_self, v_id, ((size_t)1)));
}
}
sl_annotate(v_self, v_id, (((t_106 = sl_inferred_type(v_self, v_field), (eq_Type(t_106, sl_TByteVec()))) || (t_114 = sl_inferred_type(v_self, v_field), (eq_Type(t_114, sl_TBytes())))) ? sl_TU8() : sl_element(sl_inferred_type(v_self, v_field))));
}
}
static void sl_check_table_index(Compiler * v_self, size_t v_table, size_t v_id) {
(void)v_self;
(void)v_table;
(void)v_id;
size_t t_22;
{
if ((sl_is_kind(v_self, v_id, sl_KMethod()) && (t_22 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_22, sl_KField())))) {
{
sl_check_disjoint(v_self, v_table, sl_child(v_self, v_id, ((size_t)0)));
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
sl_check_table_index(v_self, v_table, sl_child(v_self, v_id, v_i));
}}
}
}
static void sl_check_store(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_11;
size_t t_56;
size_t t_75;
bool t_93;
size_t t_89;
bool t_123;
bool t_143;
{
(t_11 = sl_hosted(v_self), sl_need(v_self, t_11, v_id, (sl_indexed_path(v_self, sl_child(v_self, v_id, ((size_t)0))) ? SL_BYTES("write an element with xs.set(i,x)") : SL_BYTES("fields and slices are read-only"))));
size_t v_place = sl_child(v_self, v_id, ((size_t)0));
(void)v_place;
size_t v_value = sl_child(v_self, v_id, ((size_t)1));
(void)v_value;
if ((sl_is_kind(v_self, v_place, sl_KProject()) && (t_56 = sl_child(v_self, v_place, ((size_t)0)), sl_is_kind(v_self, t_56, sl_KSlotIndex())))) {
{
size_t v_slot = sl_child(v_self, v_place, ((size_t)0));
(void)v_slot;
(t_75 = sl_child(v_self, v_slot, ((size_t)0)), sl_check_table(v_self, t_75, true));
sl_check_field(v_self, v_place, true);
(t_93 = (t_89 = sl_type_id(v_self, sl_inferred_type(v_self, v_slot)), (t_89!=((size_t)0))), sl_need(v_self, t_93, v_place, SL_BYTES("expected a table of records")));
}
} else {
sl_check_state_field(v_self, v_place, true);
}
ty_Type v_t = sl_inferred_type(v_self, v_place);
(void)v_t;
if (sl_vector(v_t)) {
{
(t_123 = (!sl_is_kind(v_self, v_place, sl_KProject())), sl_need(v_self, t_123, v_place, SL_BYTES("a table record cannot own a compiler table")));
(t_143 = (sl_is_kind(v_self, v_value, sl_KCall()) && (!sl_named_call(v_self, v_value, SL_BYTES("move")))), sl_need(v_self, t_143, v_value, SL_BYTES("expected a fresh compiler table")));
sl_take_owner(v_self, v_value, v_t);
}
} else {
sl_check(v_self, v_value, v_t);
}
}
}
static void sl_emit_store(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
{
size_t v_place = sl_child(v_self, v_id, ((size_t)0));
(void)v_place;
bool v_record = sl_is_kind(v_self, v_place, sl_KProject());
(void)v_record;
size_t v_slot = sl_child(v_self, v_place, ((size_t)0));
(void)v_slot;
ty_Type v_t = sl_inferred_type(v_self, v_place);
(void)v_t;
sl_write(v_self, SL_BYTES("{\n"));
if (v_record) {
{
sl_render(v_self, v_slot, SL_BYTES("size_t pos = $1;\n"));
}
}
sl_write_type(v_self, v_t);
sl_render(v_self, v_id, SL_BYTES(" value = $1;\n"));
if (v_record) {
{
sl_write(v_self, SL_BYTES("SL_STATE_SLOT("));
sl_write_type(v_self, sl_inferred_type(v_self, v_slot));
sl_render(v_self, v_slot, SL_BYTES(", $0, pos)"));
sl_render(v_self, v_place, SL_BYTES(".f_$1"));
}
} else {
{
if (sl_vector(v_t)) {
{
sl_render(v_self, v_id, SL_BYTES("slop_vec_drop(&$0);\n"));
}
}
sl_operand(v_self, v_id, ((size_t)0));
}
}
sl_write(v_self, SL_BYTES(" = value;\n}\n"));
}
}
static void sl_emit_state(Compiler * v_self) {
(void)v_self;
ty_Type t_9;
{
if (t_9 = sl_return_type(v_self, SL_BYTES("disk_start")), (eq_Type(t_9, sl_TUnit()))) {
{
sl_write(v_self, SL_BYTES("#define SLOP_DISK_CACHE 1\n"));
}
}
sl_write(v_self, SL_BYTES("#define SLOP_HOST 1\n#include \"host.h\"\n"));
sl_write(v_self, SL_BYTES("static void slop_release_state(Compiler *state) {\n"));
size_t v_d = sl_type_id(v_self, sl_TNamed(SL_BYTES("CompilerState")));
(void)v_d;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, v_i);
(void)v_f;
if (sl_vector(sl_child_type(v_self, v_f, ((size_t)1)))) {
{
sl_render(v_self, v_f, SL_BYTES("slop_vec_drop(&state->f_$0);\n"));
}
}
}}
sl_write(v_self, SL_BYTES("}\n"));
}
}
static bool sl_cursor_helper(Bytes v_name) {
(void)v_name;
return (((((((((equal(v_name, SL_BYTES("start_parser")) || equal(v_name, SL_BYTES("enter"))) || equal(v_name, SL_BYTES("leave"))) || equal(v_name, SL_BYTES("set_current"))) || equal(v_name, SL_BYTES("record_node"))) || equal(v_name, SL_BYTES("advance"))) || equal(v_name, SL_BYTES("set_wrap"))) || equal(v_name, SL_BYTES("leaf"))) || equal(v_name, SL_BYTES("finish"))) || equal(v_name, SL_BYTES("fail")));
}
static void sl_mark_next_pair(Compiler * v_self, size_t v_cursor, size_t v_one, Bytes v_name) {
(void)v_self;
(void)v_cursor;
(void)v_one;
(void)v_name;
Bytes t_24;
Bytes t_42;
size_t t_54;
if ((((sl_is_kind(v_self, v_cursor, sl_KVariable()) && (t_24 = sl_spelling(v_self, v_cursor, ((size_t)0)), equal(t_24, v_name))) && sl_is_kind(v_self, v_one, sl_KNumber())) && (t_42 = sl_spelling(v_self, v_one, ((size_t)0)), equal(t_42, SL_BYTES("1"))))) {
{
(t_54 = sl_child(v_self, v_one, ((size_t)0)), sl_note_number(v_self, t_54, ((size_t)1)));
}
}
}
static void sl_mark_next(Compiler * v_self, size_t v_id, Bytes v_name) {
(void)v_self;
(void)v_id;
(void)v_name;
{
if (sl_is_kind(v_self, v_id, sl_KAdd())) {
{
size_t v_left = sl_child(v_self, v_id, ((size_t)0));
(void)v_left;
size_t v_right = sl_child(v_self, v_id, ((size_t)1));
(void)v_right;
sl_mark_next_pair(v_self, v_left, v_right, v_name);
sl_mark_next_pair(v_self, v_right, v_left, v_name);
}
}
}
}
static void sl_mark_next_body(Compiler * v_self, size_t v_id, Bytes v_index) {
(void)v_self;
(void)v_id;
(void)v_index;
size_t t_31;
{
sl_mark_next(v_self, v_id, v_index);
{
size_t v_j = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
(t_31 = sl_child(v_self, v_id, v_j), sl_mark_next_body(v_self, t_31, v_index));
}}
}
}
static void sl_mark_successors(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_30;
{
Bytes v_index = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_index;
{
size_t v_j = ((size_t)3);
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
(t_30 = sl_child(v_self, v_id, v_j), sl_mark_next_body(v_self, t_30, v_index));
}}
}
}
static void sl_mark_counters(Compiler * v_self, size_t v_block, size_t v_loop) {
(void)v_self;
(void)v_block;
(void)v_loop;
size_t t_42;
size_t t_51;
{
{
size_t v_j = ((v_loop>((size_t)17)) ? sub(v_loop, ((size_t)17)) : ((size_t)0));
size_t stop = v_loop;
for (; v_j < stop; ++v_j) {
if (sl_starts_at_zero(v_self, sl_child(v_self, v_block, v_j))) {
{
(t_42 = SL_NEXT_PROVEN(v_j, ((size_t)1)), sl_mark_counter(v_self, v_block, t_42, v_loop, (t_51 = sl_child(v_self, v_block, v_j), sl_spelling(v_self, t_51, ((size_t)0)))));
}
}
}}
}
}
static bool sl_starts_at_zero(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_34;
return (sl_is_kind(v_self, v_id, sl_KMutable()) ? sl_zero(v_self, sl_child(v_self, v_id, ((size_t)1))) : ((sl_is_kind(v_self, v_id, sl_KTypedMutable()) && (t_34 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_34, SL_BYTES("usize")))) && sl_zero(v_self, sl_child(v_self, v_id, ((size_t)2)))));
}
static bool sl_zero(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_20;
return (sl_is_kind(v_self, v_id, sl_KNumber()) && (t_20 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_20, SL_BYTES("0"))));
}
static void sl_mark_counter(Compiler * v_self, size_t v_block, size_t v_first, size_t v_loop, Bytes v_name) {
(void)v_self;
(void)v_block;
(void)v_first;
(void)v_loop;
(void)v_name;
size_t t_33;
size_t t_30;
size_t t_67;
size_t t_64;
size_t t_94;
size_t t_91;
{
size_t v_j = v_first;
(void)v_j;
while (((v_j<v_loop) && (t_33 = (t_30 = sl_child(v_self, v_block, v_j), sl_writes_of(v_self, t_30, v_name)), (t_33==((size_t)0))))) {
size_t before = sub(v_loop, v_j);
v_j = add(v_j, ((size_t)1));
progress(v_loop, before, v_j);
}
if (((v_j==v_loop) && (t_67 = (t_64 = sl_child(v_self, v_block, v_loop), sl_writes_of(v_self, t_64, v_name)), (t_67==((size_t)1))))) {
{
{
size_t v_i = ((size_t)3);
size_t stop = sl_arity(v_self, sl_child(v_self, v_block, v_loop));
for (; v_i < stop; ++v_i) {
(t_94 = (t_91 = sl_child(v_self, v_block, v_loop), sl_child(v_self, t_91, v_i)), sl_mark_step(v_self, t_94, v_name));
}}
}
}
}
}
static size_t sl_writes_of(const Compiler * v_self, size_t v_id, Bytes v_name) {
(void)v_self;
(void)v_id;
(void)v_name;
Bytes t_31;
size_t t_59;
size_t v_n = (((sl_is_kind(v_self, v_id, sl_KAssign()) || sl_is_kind(v_self, v_id, sl_KBorrowMut())) && (t_31 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_31, v_name))) ? ((size_t)1) : ((size_t)0));
(void)v_n;
{
size_t v_j = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
v_n = add(v_n, (t_59 = sl_child(v_self, v_id, v_j), sl_writes_of(v_self, t_59, v_name)));
}}
return v_n;
}
static void sl_mark_step(Compiler * v_self, size_t v_id, Bytes v_name) {
(void)v_self;
(void)v_id;
(void)v_name;
Bytes t_29;
size_t t_41;
size_t t_78;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if (((eq_NodeKind(v_k, sl_KAssign())) && (t_29 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_29, v_name)))) {
(t_41 = sl_child(v_self, v_id, ((size_t)1)), sl_mark_next(v_self, t_41, v_name));
} else {
if ((((!eq_NodeKind(v_k, sl_KRangeLoop())) && (!eq_NodeKind(v_k, sl_KLoop()))) && (!eq_NodeKind(v_k, sl_KLambda())))) {
{
{
size_t v_j = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
(t_78 = sl_child(v_self, v_id, v_j), sl_mark_step(v_self, t_78, v_name));
}}
}
}
}
}
}
static bool sl_marked_one(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_22;
return (sl_is_kind(v_self, v_id, sl_KNumber()) && (t_22 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), (t_22==((size_t)1))));
}
static bool sl_proven_next(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
return (sl_marked_one(v_self, sl_child(v_self, v_id, ((size_t)0))) || sl_marked_one(v_self, sl_child(v_self, v_id, ((size_t)1))));
}
static bool sl_scalar(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
return (((((eq_Type(v_t, sl_TUsize())) || (eq_Type(v_t, sl_TU8()))) || (eq_Type(v_t, sl_TBool()))) || (eq_Type(v_t, sl_TBytes()))) || ((!sl_compiler_mode(v_self)) && ((eq_Type(v_t, sl_TF64())) || sl_integer_type(v_t))));
}
static bool sl_host_type(ty_Type v_t) {
(void)v_t;
return ((((eq_Type(v_t, sl_TPathTree())) || (eq_Type(v_t, sl_TFileMapping()))) || (eq_Type(v_t, sl_TInput()))) || (eq_Type(v_t, sl_TFileSink())));
}
static bool sl_resource(ty_Type v_t) {
(void)v_t;
return (((((((eq_Type(v_t, sl_TWords())) || (eq_Type(v_t, sl_TWordHeap()))) || (eq_Type(v_t, sl_TStrings()))) || (eq_Type(v_t, sl_TBuffer()))) || (eq_Type(v_t, sl_TWordMap()))) || (eq_Type(v_t, sl_TPattern()))) || sl_host_type(v_t));
}
static bool sl_nominal_name(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
return ((((((((!eq_Type(v_t, sl_TUnknown())) && (!sl_scalar(v_self, v_t))) && (!sl_resource(v_t))) && (!eq_Type(v_t, sl_TUnit()))) && (!eq_Type(v_t, sl_TF64()))) && (!eq_Type(v_t, sl_TNamed(SL_BYTES("Vec"))))) && (!sl_storage_type(v_t))) && ((!sl_compiler_mode(v_self)) || ((((!eq_Type(v_t, sl_TToken())) && (!eq_Type(v_t, sl_TMark()))) && (!eq_Type(v_t, sl_TNamed(SL_BYTES("Parser"))))) && (!eq_Type(v_t, sl_TNamed(SL_BYTES("Compiler")))))));
}
static size_t sl_type_id(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
Bytes t_17;
return (sl_nominal_name(v_self, v_t) ? (t_17 = sl_type_key(v_t), sl_declaration_id(v_self, t_17, true)) : ((size_t)0));
}
static size_t sl_sum_id(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
size_t v_d = sl_type_id(v_self, v_t);
(void)v_d;
return (((v_d!=((size_t)0)) && (sl_is_kind(v_self, v_d, sl_KTags()) || sl_is_kind(v_self, v_d, sl_KTypeApply()))) ? v_d : ((size_t)0));
}
static Bytes sl_variant_name(const Compiler * v_self, size_t v_d, size_t v_i) {
(void)v_self;
(void)v_d;
(void)v_i;
size_t t_33;
return (sl_is_kind(v_self, v_d, sl_KTypeApply()) ? ((v_i==((size_t)1)) ? SL_BYTES("Ok") : SL_BYTES("Err")) : (t_33 = sl_child(v_self, v_d, v_i), sl_spelling(v_self, t_33, ((size_t)0))));
}
static size_t sl_label_count(const Compiler * v_self, size_t v_pattern) {
(void)v_self;
(void)v_pattern;
return (sl_is_kind(v_self, v_pattern, sl_KAlternatives()) ? sl_arity(v_self, v_pattern) : ((size_t)1));
}
static size_t sl_arm_label(const Compiler * v_self, size_t v_pattern, size_t v_i) {
(void)v_self;
(void)v_pattern;
(void)v_i;
return (sl_is_kind(v_self, v_pattern, sl_KAlternatives()) ? sl_child(v_self, v_pattern, v_i) : v_pattern);
}
static Bytes sl_arm_name(const Compiler * v_self, size_t v_d, size_t v_label) {
(void)v_self;
(void)v_d;
(void)v_label;
return (sl_is_kind(v_self, v_d, sl_KTypeApply()) ? sl_original(v_self, v_label) : sl_text(v_self, v_label));
}
static ty_Type sl_member_type(const Compiler * v_self, size_t v_d, size_t v_i) {
(void)v_self;
(void)v_d;
(void)v_i;
size_t t_29;
size_t t_42;
return (sl_is_kind(v_self, v_d, sl_KTypeApply()) ? sl_child_type(v_self, v_d, v_i) : ((t_29 = sl_arity(v_self, sl_child(v_self, v_d, v_i)), (t_29==((size_t)1))) ? sl_TUnit() : (t_42 = sl_child(v_self, v_d, v_i), sl_child_type(v_self, t_42, ((size_t)1)))));
}
static size_t sl_variant_index(const Compiler * v_self, size_t v_d, Bytes v_name) {
(void)v_self;
(void)v_d;
(void)v_name;
Bytes t_28;
size_t v_index = ((size_t)0);
(void)v_index;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
if ((t_28 = sl_variant_name(v_self, v_d, v_i), equal(t_28, v_name))) {
{
v_index = v_i;
}
}
}}
return v_index;
}
static void sl_sum_header(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
Bytes t_35;
bool t_49;
size_t t_45;
bool t_85;
size_t t_80;
size_t t_94;
size_t t_105;
size_t t_115;
bool t_173;
size_t t_188;
{
ty_Type v_t = sl_child_type(v_self, v_d, ((size_t)0));
(void)v_t;
if (((!sl_nominal_name(v_self, v_t)) || sl_parallel_fold(sl_type_key(v_t)))) {
{
(t_35 = sl_type_key(v_t), sl_taken(v_self, v_d, t_35, SL_BYTES("name")));
}
}
(t_49 = (t_45 = sl_type_id(v_self, v_t), (t_45==v_d)), sl_need(v_self, t_49, v_d, SL_BYTES("duplicate type")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_v = sl_child(v_self, v_d, v_i);
(void)v_v;
(t_85 = (sl_is_kind(v_self, v_v, sl_KVariant()) && (t_80 = sl_arity(v_self, v_v), (t_80<=((size_t)2)))), sl_need(v_self, t_85, v_v, SL_BYTES("expected a variant with at most one payload")));
if (t_94 = sl_template_of(v_self, v_d), (t_94==((size_t)0))) {
{
(t_105 = sl_child(v_self, v_v, ((size_t)0)), sl_register(v_self, t_105, v_t, false));
}
}
if (t_115 = sl_arity(v_self, v_v), (t_115==((size_t)2))) {
{
ty_Type v_payload = sl_child_type(v_self, v_v, ((size_t)1));
(void)v_payload;
if ((sl_wasm_mode(v_self) && sl_host_type(v_payload))) {
{
sl_unavailable(v_self, sl_child(v_self, v_v, ((size_t)1)));
}
}
size_t v_dep = sl_type_id(v_self, v_payload);
(void)v_dep;
(t_173 = (sl_value_type(v_self, v_payload) && ((!sl_compiler_mode(v_self)) || ((!eq_Type(v_payload, sl_TToken())) && (!eq_Type(v_payload, sl_TMark()))))), sl_need(v_self, t_173, v_v, SL_BYTES("unsupported union payload")));
sl_note_number(v_self, v_v, v_dep);
if (t_188 = sl_template_of(v_self, v_d), (t_188==((size_t)0))) {
{
sl_add_parameter(v_self, v_payload);
}
}
}
}
}}
}
}
static bool sl_empty_variant(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
size_t t_37;
size_t t_48;
ty_Type v_t = sl_return_type(v_self, v_name);
(void)v_t;
size_t v_d = sl_sum_id(v_self, v_t);
(void)v_d;
return ((((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KTags())) && (t_37 = sl_arg_count(v_self, v_name), (t_37==((size_t)0)))) && (t_48 = sl_variant_index(v_self, v_d, v_name), (t_48!=((size_t)0))));
}
static size_t sl_arm_body(const Compiler * v_self, size_t v_arm) {
(void)v_self;
(void)v_arm;
size_t t_15;
return sl_child(v_self, v_arm, (t_15 = sl_arity(v_self, v_arm), sub(t_15, ((size_t)1))));
}
static size_t sl_arm_tail(const Compiler * v_self, size_t v_body) {
(void)v_self;
(void)v_body;
size_t t_18;
size_t t_30;
return ((sl_is_kind(v_self, v_body, sl_KBlock()) && (t_18 = sl_arity(v_self, v_body), (t_18>((size_t)0)))) ? sl_child(v_self, v_body, (t_30 = sl_arity(v_self, v_body), sub(t_30, ((size_t)1)))) : v_body);
}
static bool sl_arm_exit(ty_NodeKind v_k) {
(void)v_k;
return (((eq_NodeKind(v_k, sl_KReturn())) || (eq_NodeKind(v_k, sl_KBreak()))) || (eq_NodeKind(v_k, sl_KContinue())));
}
static ty_ArmOrder sl_leading_arm(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
ty_ArmOrder v_best = sl_ArmOrder(((size_t)1), ((size_t)4));
(void)v_best;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_tail = sl_arm_tail(v_self, sl_arm_body(v_self, sl_child(v_self, v_id, v_i)));
(void)v_tail;
ty_NodeKind v_k = sl_node_kind(v_self, v_tail);
(void)v_k;
size_t v_rank = (sl_arm_exit(v_k) ? ((size_t)4) : ((eq_NodeKind(v_k, sl_KMatch())) ? (sl_leading_arm(v_self, v_tail)).f_rank : sl_priority(v_self, v_tail)));
(void)v_rank;
if (v_rank<v_best.f_rank) {
{
v_best = sl_ArmOrder(v_i, v_rank);
}
}
}}
return v_best;
}
static void sl_check_local_arm(Compiler * v_self, size_t v_arm, ty_Type v_want) {
(void)v_self;
(void)v_arm;
(void)v_want;
bool t_32;
size_t t_28;
size_t t_46;
bool t_99;
{
size_t v_body = sl_arm_body(v_self, v_arm);
(void)v_body;
if (sl_is_kind(v_self, v_body, sl_KBlock())) {
{
(t_32 = (t_28 = sl_arity(v_self, v_body), (t_28>((size_t)0))), sl_need(v_self, t_32, v_body, SL_BYTES("missing match value")));
sl_statements_of(v_self, v_body, ((size_t)0), (t_46 = sl_arity(v_self, v_body), sub(t_46, ((size_t)1))));
}
}
size_t v_tail = sl_arm_tail(v_self, v_body);
(void)v_tail;
if (sl_arm_exit(sl_node_kind(v_self, v_tail))) {
sl_check_stmt(v_self, v_tail);
} else {
{
if (sl_is_kind(v_self, v_tail, sl_KMatch())) {
sl_check_match(v_self, v_tail, v_want, true);
} else {
sl_check(v_self, v_tail, v_want);
}
ty_Type v_ty = sl_inferred_type(v_self, v_tail);
(void)v_ty;
(t_99 = sl_value_type(v_self, v_ty), sl_need(v_self, t_99, v_tail, SL_BYTES("match arm must yield a plain value")));
sl_annotate(v_self, v_arm, v_ty);
}
}
}
}
static void sl_check_match(Compiler * v_self, size_t v_id, ty_Type v_result, bool v_local) {
(void)v_self;
(void)v_id;
(void)v_result;
(void)v_local;
bool t_28;
bool t_64;
size_t t_216;
size_t t_222;
bool t_261;
size_t t_270;
Bytes t_292;
size_t t_325;
ty_Type t_347;
size_t t_368;
size_t t_406;
ty_NodeId t_415;
ty_NodeId t_419;
{
if ((v_local && (!eq_Type(v_result, sl_TUnknown())))) {
{
(t_28 = sl_value_type(v_self, v_result), sl_need(v_self, t_28, v_id, SL_BYTES("match expression requires a plain value")));
}
}
size_t v_value = sl_child(v_self, v_id, ((size_t)0));
(void)v_value;
sl_check(v_self, v_value, sl_TUnknown());
size_t v_d = sl_sum_id(v_self, sl_inferred_type(v_self, v_value));
(void)v_d;
(t_64 = (v_d!=((size_t)0)), sl_need(v_self, t_64, v_value, SL_BYTES("match requires a tagged union")));
WordMap v_cases = sl_match_cases(v_self, v_id, v_d);
(void)v_cases;
size_t v_covered = ((size_t)1);
(void)v_covered;
size_t v_first = ((v_local && (eq_Type(v_result, sl_TUnknown()))) ? (sl_leading_arm(v_self, v_id)).f_first : ((size_t)1));
(void)v_first;
ty_Type v_output = v_result;
(void)v_output;
bool v_yields = false;
(void)v_yields;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_arm = sl_child(v_self, v_id, ((v_i==((size_t)1)) ? v_first : ((v_i<=v_first) ? sub(v_i, ((size_t)1)) : v_i)));
(void)v_arm;
size_t v_pattern = sl_child(v_self, v_arm, ((size_t)0));
(void)v_pattern;
size_t v_count = sl_label_count(v_self, v_pattern);
(void)v_count;
v_covered = add(v_covered, v_count);
size_t v_base = sl_local_count(v_self);
(void)v_base;
{
size_t v_j = ((size_t)0);
size_t stop = v_count;
for (; v_j < stop; ++v_j) {
size_t v_label = sl_arm_label(v_self, v_pattern, v_j);
(void)v_label;
Bytes v_name = sl_arm_name(v_self, v_d, v_label);
(void)v_name;
size_t v_index = sl_claim_case(v_cases, v_name);
(void)v_index;
if (v_index==((size_t)0)) {
{
(t_216 = ((v_count==((size_t)1)) ? v_arm : v_label), sl_error_at(v_self, t_216, ((t_222 = sl_variant_index(v_self, v_d, v_name), (t_222==((size_t)0))) ? SL_BYTES("variant does not belong to this type") : SL_BYTES("duplicate match arm"))));
}
}
sl_note_number(v_self, v_label, v_index);
ty_Type v_payload = sl_member_type(v_self, v_d, v_index);
(void)v_payload;
if (v_count>((size_t)1)) {
(t_261 = (eq_Type(v_payload, sl_TUnit())), sl_need(v_self, t_261, v_label, SL_BYTES("shared match arm requires variants without payloads")));
} else {
{
if (t_270 = sl_arity(v_self, v_arm), (t_270!=((eq_Type(v_payload, sl_TUnit())) ? ((size_t)2) : ((size_t)3)))) {
{
(t_292 = sl_original(v_self, v_label), sl_error_named(v_self, v_arm, SL_BYTES("wrong number of pattern bindings, write "), t_292, ((eq_Type(v_payload, sl_TUnit())) ? SL_BYTES("") : SL_BYTES("(x)"))));
}
}
if (!eq_Type(v_payload, sl_TUnit())) {
{
sl_check_payload(v_self, v_arm, v_payload);
(t_325 = sl_child(v_self, v_arm, ((size_t)1)), sl_bind(v_self, t_325, v_payload, false, false));
}
}
}
}
}}
if (v_local) {
{
sl_check_local_arm(v_self, v_arm, v_output);
if (t_347 = sl_inferred_type(v_self, v_arm), (!eq_Type(t_347, sl_TUnknown()))) {
{
v_output = sl_inferred_type(v_self, v_arm);
v_yields = true;
}
}
}
} else {
(t_368 = sl_arm_body(v_self, v_arm), sl_check_body(v_self, t_368, v_result));
}
sl_rewind_locals(v_self, v_base);
}}
if (v_covered!=sl_arity(v_self, v_d)) {
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
Bytes v_name = sl_variant_name(v_self, v_d, v_i);
(void)v_name;
if (t_406 = sl_claim_case(v_cases, v_name), (t_406!=((size_t)0))) {
{
(t_415 = sl_NodeId(v_id), t_419 = sl_NodeId(v_d), sl_missing_case(v_self, t_415, t_419, sl_ChildIndex(v_i)));
}
}
}}
}
}
if (v_local) {
{
sl_need(v_self, v_yields, v_id, SL_BYTES("match expression needs a value on at least one path"));
sl_annotate(v_self, v_id, v_output);
}
}
}
}
static void sl_write_type(Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
size_t t_12;
{
if (t_12 = sl_type_id(v_self, v_t), (t_12!=((size_t)0))) {
{
sl_write(v_self, SL_BYTES("ty_"));
sl_write(v_self, sl_type_key(v_t));
}
} else {
sl_write(v_self, sl_c_type(v_t));
}
}
}
static void sl_emit_sum(Compiler * v_self, size_t v_d, bool v_named) {
(void)v_self;
(void)v_d;
(void)v_named;
size_t t_115;
size_t t_140;
{
bool v_applied = sl_is_kind(v_self, v_d, sl_KTypeApply());
(void)v_applied;
ty_Type v_t = (v_applied ? sl_type_at(v_self, v_d) : sl_child_type(v_self, v_d, ((size_t)0)));
(void)v_t;
sl_open_layout(v_self, v_t, v_named);
sl_write(v_self, SL_BYTES("{ size_t tag; union { bool empty;\n"));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
ty_Type v_payload = sl_member_type(v_self, v_d, v_i);
(void)v_payload;
if (!eq_Type(v_payload, sl_TUnit())) {
{
sl_write_type(v_self, v_payload);
sl_write(v_self, SL_BYTES(" p_"));
sl_write(v_self, sl_variant_name(v_self, v_d, v_i));
sl_write(v_self, SL_BYTES(";\n"));
}
}
}}
sl_write(v_self, SL_BYTES("} data; }"));
sl_close_layout(v_self, v_t, v_named);
if (v_applied) {
{
sl_emit_arithmetic_result(v_self, v_d);
}
}
{
size_t v_i = ((size_t)1);
size_t stop = ((v_applied || (t_115 = sl_template_of(v_self, v_d), (t_115!=((size_t)0)))) ? ((size_t)1) : sl_arity(v_self, v_d));
for (; v_i < stop; ++v_i) {
size_t v_v = sl_child(v_self, v_d, v_i);
(void)v_v;
bool v_payload = (t_140 = sl_arity(v_self, v_v), (t_140==((size_t)2)));
(void)v_payload;
sl_write(v_self, SL_BYTES("SL_LOCAL "));
sl_write_type(v_self, v_t);
sl_render(v_self, v_v, SL_BYTES(" sl_$0("));
if (v_payload) {
{
sl_write_type(v_self, sl_child_type(v_self, v_v, ((size_t)1)));
sl_write(v_self, SL_BYTES(" x"));
}
} else {
sl_write(v_self, SL_BYTES("void"));
}
sl_write(v_self, SL_BYTES(") { return ("));
sl_write_type(v_self, v_t);
sl_write(v_self, SL_BYTES("){.tag="));
sl_digits(v_self, v_i, ((size_t)10), ((size_t)1));
if (v_payload) {
{
sl_render(v_self, v_v, SL_BYTES(",.data.p_$0=x"));
}
}
sl_write(v_self, SL_BYTES("}; }\n"));
}}
}
}
static void sl_emit_local_arm(Compiler * v_self, size_t v_arm, size_t v_target) {
(void)v_self;
(void)v_arm;
(void)v_target;
size_t t_30;
{
size_t v_body = sl_arm_body(v_self, v_arm);
(void)v_body;
if (sl_is_kind(v_self, v_body, sl_KBlock())) {
{
sl_sequence(v_self, v_body, ((size_t)0), (t_30 = sl_arity(v_self, v_body), sub(t_30, ((size_t)1))));
}
}
size_t v_tail = sl_arm_tail(v_self, v_body);
(void)v_tail;
if (sl_arm_exit(sl_node_kind(v_self, v_tail))) {
sl_write_stmt(v_self, v_tail);
} else {
{
sl_prepare(v_self, v_tail);
sl_render(v_self, v_target, SL_BYTES("$i = "));
sl_prepared(v_self, v_tail);
sl_write(v_self, SL_BYTES(";\n"));
}
}
}
}
static void sl_emit_match(Compiler * v_self, size_t v_id, ty_Type v_result) {
(void)v_self;
(void)v_id;
(void)v_result;
ty_Type t_44;
size_t t_103;
size_t t_125;
Bytes t_162;
size_t t_215;
{
size_t v_value = sl_child(v_self, v_id, ((size_t)0));
(void)v_value;
ty_Type v_t = sl_inferred_type(v_self, v_value);
(void)v_t;
size_t v_d = sl_sum_id(v_self, v_t);
(void)v_d;
sl_write(v_self, SL_BYTES("{\n"));
sl_write_type(v_self, v_t);
bool v_local = (t_44 = sl_inferred_type(v_self, v_id), (!eq_Type(t_44, sl_TUnknown())));
(void)v_local;
sl_render(v_self, v_id, (v_local ? SL_BYTES(" subject_$i = $0;\nswitch (subject_$i.tag) {\n") : SL_BYTES(" $i = $0;\nswitch ($i.tag) {\n")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_arm = sl_child(v_self, v_id, v_i);
(void)v_arm;
size_t v_pattern = sl_child(v_self, v_arm, ((size_t)0));
(void)v_pattern;
{
size_t v_j = ((size_t)0);
size_t stop = sl_label_count(v_self, v_pattern);
for (; v_j < stop; ++v_j) {
sl_write(v_self, SL_BYTES("case "));
(t_103 = sl_number_of(v_self, sl_arm_label(v_self, v_pattern, v_j)), sl_digits(v_self, t_103, ((size_t)10), ((size_t)1)));
sl_write(v_self, SL_BYTES(": "));
}}
sl_write(v_self, SL_BYTES("{\n"));
size_t v_base = sl_local_count(v_self);
(void)v_base;
if (t_125 = sl_arity(v_self, v_arm), (t_125==((size_t)3))) {
{
Bytes v_name = sl_arm_name(v_self, v_d, v_pattern);
(void)v_name;
ty_Type v_payload = sl_member_type(v_self, v_d, sl_number_of(v_self, v_pattern));
(void)v_payload;
sl_write_type(v_self, v_payload);
if (sl_owner(v_self, v_payload)) {
{
(t_162 = sl_spelling(v_self, v_arm, ((size_t)1)), sl_bind_local(v_self, t_162, v_payload, false));
}
}
sl_render(v_self, v_arm, SL_BYTES(" v_$1 = "));
if (v_local) {
{
sl_write(v_self, SL_BYTES("subject_"));
}
}
sl_temp(v_self, v_id);
sl_write(v_self, SL_BYTES(".data.p_"));
sl_write(v_self, v_name);
sl_render(v_self, v_arm, SL_BYTES(";\n(void)v_$1;\n"));
}
}
if (v_local) {
sl_emit_local_arm(v_self, v_arm, v_id);
} else {
(t_215 = sl_arm_body(v_self, v_arm), sl_function_body(v_self, t_215, v_result));
}
if (eq_Type(v_result, sl_TUnit())) {
{
sl_drop_to(v_self, v_base, false);
sl_write(v_self, SL_BYTES("break;\n"));
}
}
sl_rewind_locals(v_self, v_base);
sl_write(v_self, SL_BYTES("}\n"));
}}
sl_write(v_self, SL_BYTES("default: abort();\n}}\n"));
}
}
static SlopVec sl_collect_templates(const Compiler * v_self) {
(void)v_self;
size_t t_37;
size_t v_program = sl_root(v_self);
(void)v_program;
size_t v_count = sl_arity(v_self, v_program);
(void)v_count;
SlopVec v_ids = ((SlopVec){0});
(void)v_ids;
{
size_t v_step = ((size_t)0);
size_t stop = v_count;
for (; v_step < stop; ++v_step) {
size_t v_d = sl_child(v_self, v_program, (t_37 = sub(v_count, ((size_t)1)), sub(t_37, v_step)));
(void)v_d;
if (sl_generic(v_self, v_d)) {
{
SL_VEC_PUSH(ty_NodeId, &v_ids, (sl_NodeId(v_d)));
}
}
}}
SlopVec out_t_61 = slop_vec_take(&v_ids);
slop_vec_drop(&v_ids);
return out_t_61;
}
static size_t sl_type_code(ty_Type v_t) {
(void)v_t;
{
ty_Type t_188 = v_t;
switch (t_188.tag) {
case 1: {
return ((size_t)0);
}
case 2: {
return ((size_t)1);
}
case 3: {
return ((size_t)2);
}
case 4: {
return ((size_t)3);
}
case 5: {
return ((size_t)4);
}
case 6: {
return ((size_t)5);
}
case 7: {
return ((size_t)6);
}
case 8: {
return ((size_t)7);
}
case 9: {
return ((size_t)8);
}
case 10: {
return ((size_t)9);
}
case 11: {
return ((size_t)10);
}
case 12: {
return ((size_t)11);
}
case 13: {
return ((size_t)12);
}
case 14: {
return ((size_t)13);
}
case 15: {
return ((size_t)14);
}
case 16: {
return ((size_t)15);
}
case 17: {
return ((size_t)16);
}
case 18: {
return ((size_t)17);
}
case 19: {
return ((size_t)18);
}
case 20: {
return ((size_t)19);
}
case 21: {
return ((size_t)20);
}
case 22: {
return ((size_t)21);
}
case 23: {
return ((size_t)22);
}
case 24: {
return ((size_t)23);
}
case 25: {
return ((size_t)24);
}
case 26: {
return ((size_t)25);
}
case 27: {
return ((size_t)26);
}
case 28: {
return ((size_t)27);
}
case 29: {
return ((size_t)28);
}
case 30: {
return ((size_t)29);
}
case 31: {
return ((size_t)30);
}
case 32: {
return ((size_t)31);
}
case 33: {
return ((size_t)32);
}
case 34: {
Bytes v_key = t_188.data.p_TNamed;
(void)v_key;
return ((size_t)33);
}
case 35: {
Bytes v_key = t_188.data.p_TInstance;
(void)v_key;
return ((size_t)34);
}
case 36: {
Bytes v_key = t_188.data.p_TResult;
(void)v_key;
return ((size_t)35);
}
case 37: {
Bytes v_key = t_188.data.p_TVector;
(void)v_key;
return ((size_t)36);
}
case 38: {
Bytes v_key = t_188.data.p_TVectorView;
(void)v_key;
return ((size_t)37);
}
case 39: {
Bytes v_key = t_188.data.p_TVectorLoan;
(void)v_key;
return ((size_t)38);
}
case 40: {
Bytes v_key = t_188.data.p_TRecordLoan;
(void)v_key;
return ((size_t)39);
}
case 41: {
return ((size_t)40);
}
case 42: {
return ((size_t)41);
}
case 43: {
Bytes v_key = t_188.data.p_TSliceLoan;
(void)v_key;
return ((size_t)42);
}
default: abort();
}}
}
static ty_TypeInfo sl_type_info(ty_Type v_t) {
(void)v_t;
{
ty_Type t_360 = v_t;
switch (t_360.tag) {
case 1: {
return sl_TypeInfo(SL_BYTES(""), SL_BYTES(""));
}
case 2: {
return sl_TypeInfo(SL_BYTES("Unit"), SL_BYTES("void"));
}
case 3: {
return sl_TypeInfo(SL_BYTES("Bool"), SL_BYTES("bool"));
}
case 4: {
return sl_TypeInfo(SL_BYTES("Bytes"), SL_BYTES("Bytes"));
}
case 5: {
return sl_TypeInfo(SL_BYTES("usize"), SL_BYTES("size_t"));
}
case 6: {
return sl_TypeInfo(SL_BYTES("isize"), SL_BYTES("ptrdiff_t"));
}
case 7: {
return sl_TypeInfo(SL_BYTES("u8"), SL_BYTES("uint8_t"));
}
case 8: {
return sl_TypeInfo(SL_BYTES("u16"), SL_BYTES("uint16_t"));
}
case 9: {
return sl_TypeInfo(SL_BYTES("u32"), SL_BYTES("uint32_t"));
}
case 10: {
return sl_TypeInfo(SL_BYTES("u64"), SL_BYTES("uint64_t"));
}
case 11: {
return sl_TypeInfo(SL_BYTES("i8"), SL_BYTES("int8_t"));
}
case 12: {
return sl_TypeInfo(SL_BYTES("i16"), SL_BYTES("int16_t"));
}
case 13: {
return sl_TypeInfo(SL_BYTES("i32"), SL_BYTES("int32_t"));
}
case 14: {
return sl_TypeInfo(SL_BYTES("i64"), SL_BYTES("int64_t"));
}
case 15: {
return sl_TypeInfo(SL_BYTES("f64"), SL_BYTES("double"));
}
case 16: {
return sl_TypeInfo(SL_BYTES("ByteVec"), SL_BYTES("ByteVec"));
}
case 17: {
return sl_TypeInfo(SL_BYTES("ByteView"), SL_BYTES("ByteView"));
}
case 18: {
return sl_TypeInfo(SL_BYTES("mut ByteVec"), SL_BYTES("ByteVec *"));
}
case 19: {
return sl_TypeInfo(SL_BYTES("loan ByteVec"), SL_BYTES("ByteVec"));
}
case 20: {
return sl_TypeInfo(SL_BYTES("in Parser"), SL_BYTES("const Parser *"));
}
case 21: {
return sl_TypeInfo(SL_BYTES("mut Parser"), SL_BYTES("Parser *"));
}
case 22: {
return sl_TypeInfo(SL_BYTES("in Compiler"), SL_BYTES("const Compiler *"));
}
case 23: {
return sl_TypeInfo(SL_BYTES("mut Compiler"), SL_BYTES("Compiler *"));
}
case 24: {
return sl_TypeInfo(SL_BYTES("Token"), SL_BYTES("Token"));
}
case 25: {
return sl_TypeInfo(SL_BYTES("Mark"), SL_BYTES("Mark"));
}
case 26: {
return sl_TypeInfo(SL_BYTES("Buffer"), SL_BYTES("Buffer"));
}
case 27: {
return sl_TypeInfo(SL_BYTES("Words"), SL_BYTES("Words"));
}
case 28: {
return sl_TypeInfo(SL_BYTES("WordMap"), SL_BYTES("WordMap"));
}
case 42: {
return sl_TypeInfo(SL_BYTES("WordHeap"), SL_BYTES("WordHeap"));
}
case 29: {
return sl_TypeInfo(SL_BYTES("Strings"), SL_BYTES("Strings"));
}
case 30: {
return sl_TypeInfo(SL_BYTES("Input"), SL_BYTES("Input"));
}
case 41: {
return sl_TypeInfo(SL_BYTES("FileSink"), SL_BYTES("FileSink"));
}
case 31: {
return sl_TypeInfo(SL_BYTES("PathTree"), SL_BYTES("PathTree"));
}
case 32: {
return sl_TypeInfo(SL_BYTES("Pattern"), SL_BYTES("Pattern"));
}
case 33: {
return sl_TypeInfo(SL_BYTES("FileMapping"), SL_BYTES("FileMapping"));
}
case 34: {
Bytes v_key = t_360.data.p_TNamed;
(void)v_key;
return sl_TypeInfo(v_key, v_key);
}
case 35: {
Bytes v_key = t_360.data.p_TInstance;
(void)v_key;
return sl_TypeInfo(v_key, v_key);
}
case 36: {
Bytes v_key = t_360.data.p_TResult;
(void)v_key;
return sl_TypeInfo(v_key, v_key);
}
case 37: {
Bytes v_key = t_360.data.p_TVector;
(void)v_key;
return sl_TypeInfo(v_key, SL_BYTES("SlopVec"));
}
case 38: {
Bytes v_key = t_360.data.p_TVectorView;
(void)v_key;
return sl_TypeInfo(v_key, SL_BYTES("SlopView"));
}
case 39: {
Bytes v_key = t_360.data.p_TVectorLoan;
(void)v_key;
return sl_TypeInfo(v_key, SL_BYTES("SlopVec"));
}
case 43: {
Bytes v_key = t_360.data.p_TSliceLoan;
(void)v_key;
return sl_TypeInfo(v_key, SL_BYTES("SlopSlice"));
}
case 40: {
Bytes v_key = t_360.data.p_TRecordLoan;
(void)v_key;
return sl_TypeInfo(v_key, v_key);
}
default: abort();
}}
}
static Bytes sl_type_key(ty_Type v_t) {
(void)v_t;
return (sl_type_info(v_t)).f_key;
}
static bool sl_same_form(ty_Type v_a, ty_Type v_b) {
(void)v_a;
(void)v_b;
size_t t_10;
return (t_10 = sl_type_code(v_a), (t_10==sl_type_code(v_b)));
}
static ty_Type sl_parse_type(Bytes v_key) {
(void)v_key;
return ((v_key.len==((size_t)0)) ? sl_TUnknown() : ((v_key.len==((size_t)2)) ? (equal(v_key, SL_BYTES("u8")) ? sl_TU8() : (equal(v_key, SL_BYTES("i8")) ? sl_TI8() : sl_TNamed(v_key))) : ((v_key.len==((size_t)3)) ? (equal(v_key, SL_BYTES("u16")) ? sl_TU16() : (equal(v_key, SL_BYTES("u32")) ? sl_TU32() : (equal(v_key, SL_BYTES("u64")) ? sl_TU64() : (equal(v_key, SL_BYTES("i16")) ? sl_TI16() : (equal(v_key, SL_BYTES("i32")) ? sl_TI32() : (equal(v_key, SL_BYTES("i64")) ? sl_TI64() : (equal(v_key, SL_BYTES("f64")) ? sl_TF64() : sl_named_type(v_key)))))))) : ((v_key.len==((size_t)4)) ? (equal(v_key, SL_BYTES("Unit")) ? sl_TUnit() : (equal(v_key, SL_BYTES("Bool")) ? sl_TBool() : (equal(v_key, SL_BYTES("Mark")) ? sl_TMark() : sl_named_type(v_key)))) : ((v_key.len==((size_t)5)) ? (equal(v_key, SL_BYTES("Bytes")) ? sl_TBytes() : (equal(v_key, SL_BYTES("usize")) ? sl_TUsize() : (equal(v_key, SL_BYTES("isize")) ? sl_TIsize() : (equal(v_key, SL_BYTES("Token")) ? sl_TToken() : (equal(v_key, SL_BYTES("Words")) ? sl_TWords() : (equal(v_key, SL_BYTES("Input")) ? sl_TInput() : sl_named_type(v_key))))))) : ((v_key.len==((size_t)6)) ? (equal(v_key, SL_BYTES("Buffer")) ? sl_TBuffer() : sl_named_type(v_key)) : ((v_key.len==((size_t)7)) ? (equal(v_key, SL_BYTES("ByteVec")) ? sl_TByteVec() : (equal(v_key, SL_BYTES("WordMap")) ? sl_TWordMap() : (equal(v_key, SL_BYTES("Strings")) ? sl_TStrings() : (equal(v_key, SL_BYTES("Pattern")) ? sl_TPattern() : sl_named_type(v_key))))) : ((v_key.len==((size_t)8)) ? (equal(v_key, SL_BYTES("ByteView")) ? sl_TByteView() : (equal(v_key, SL_BYTES("PathTree")) ? sl_TPathTree() : (equal(v_key, SL_BYTES("FileSink")) ? sl_TFileSink() : (equal(v_key, SL_BYTES("WordHeap")) ? sl_TWordHeap() : sl_named_type(v_key))))) : ((v_key.len==((size_t)9)) ? (equal(v_key, SL_BYTES("in Parser")) ? sl_TParserIn() : sl_named_type(v_key)) : ((v_key.len==((size_t)10)) ? (equal(v_key, SL_BYTES("mut Parser")) ? sl_TParserMut() : sl_named_type(v_key)) : ((v_key.len==((size_t)11)) ? (equal(v_key, SL_BYTES("mut ByteVec")) ? sl_TByteSlot() : (equal(v_key, SL_BYTES("in Compiler")) ? sl_TCompilerIn() : (equal(v_key, SL_BYTES("FileMapping")) ? sl_TFileMapping() : sl_named_type(v_key)))) : ((v_key.len==((size_t)12)) ? (equal(v_key, SL_BYTES("loan ByteVec")) ? sl_TByteLoan() : (equal(v_key, SL_BYTES("mut Compiler")) ? sl_TCompilerMut() : sl_named_type(v_key))) : sl_named_type(v_key)))))))))))));
}
static ty_Type sl_named_type(Bytes v_key) {
(void)v_key;
return (sl_starts_with(v_key, ((size_t)0), SL_BYTES("0V")) ? sl_TVector(v_key) : (sl_starts_with(v_key, ((size_t)0), SL_BYTES("0R")) ? sl_TResult(v_key) : (sl_starts_with(v_key, ((size_t)0), SL_BYTES("0G")) ? sl_TInstance(v_key) : sl_TNamed(v_key))));
}
static ty_Type sl_type_at(const Compiler * v_self, size_t v_node) {
(void)v_self;
(void)v_node;
return sl_parse_type(sl_text(v_self, v_node));
}
static ty_Type sl_child_type(const Compiler * v_self, size_t v_d, size_t v_i) {
(void)v_self;
(void)v_d;
(void)v_i;
return sl_type_at(v_self, sl_child(v_self, v_d, v_i));
}
static size_t sl_fact_code(ty_NodeFact v_f) {
(void)v_f;
{
ty_NodeFact t_42 = v_f;
switch (t_42.tag) {
case 1: {
return ((size_t)0);
}
case 2: {
ty_Type v_t = t_42.data.p_HasType;
(void)v_t;
return ((size_t)1);
}
case 3: {
size_t v_n = t_42.data.p_NumberFact;
(void)v_n;
return ((size_t)2);
}
case 4: {
return ((size_t)3);
}
case 5: {
return ((size_t)4);
}
case 6: {
return ((size_t)5);
}
case 7: {
return ((size_t)6);
}
case 8: {
return ((size_t)7);
}
default: abort();
}}
}
static bool sl_is_fact(const Compiler * v_self, size_t v_id, ty_NodeFact v_f) {
(void)v_self;
(void)v_id;
(void)v_f;
size_t t_17;
return (t_17 = sl_fact_code(sl_node_fact(v_self, v_id)), (t_17==sl_fact_code(v_f)));
}
static ty_Type sl_inferred_type(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
{
ty_NodeFact t_47 = sl_node_fact(v_self, v_id);
switch (t_47.tag) {
case 2: {
ty_Type v_t = t_47.data.p_HasType;
(void)v_t;
return v_t;
}
case 1: {
return sl_TUnknown();
}
case 3: {
size_t v_n = t_47.data.p_NumberFact;
(void)v_n;
return sl_TUnknown();
}
case 4: {
return sl_TUnknown();
}
case 5: {
return sl_TUnknown();
}
case 6: {
return sl_TUnknown();
}
case 7: {
return sl_TUnknown();
}
case 8: {
return sl_TUnknown();
}
default: abort();
}}
}
static void sl_annotate(Compiler * v_self, size_t v_id, ty_Type v_t) {
(void)v_self;
(void)v_id;
(void)v_t;
sl_set_fact(v_self, v_id, sl_HasType(v_t));
}
static bool sl_vector(ty_Type v_t) {
(void)v_t;
return sl_same_form(v_t, sl_TVector(SL_BYTES("")));
}
static bool sl_vector_view(ty_Type v_t) {
(void)v_t;
return sl_same_form(v_t, sl_TVectorView(SL_BYTES("")));
}
static bool sl_vector_loan(ty_Type v_t) {
(void)v_t;
return sl_same_form(v_t, sl_TVectorLoan(SL_BYTES("")));
}
static bool sl_slice_loan(ty_Type v_t) {
(void)v_t;
return sl_same_form(v_t, sl_TSliceLoan(SL_BYTES("")));
}
static bool sl_owner(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
return (((eq_Type(v_t, sl_TByteVec())) || sl_vector(v_t)) || sl_record_owner(v_self, v_t));
}
static bool sl_view_type(ty_Type v_t) {
(void)v_t;
return ((eq_Type(v_t, sl_TByteView())) || sl_vector_view(v_t));
}
static ty_Type sl_element(ty_Type v_t) {
(void)v_t;
return sl_vector_element(sl_type_key(v_t));
}
static bool sl_vector_application(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
Bytes t_20;
return (sl_is_kind(v_self, v_n, sl_KTypeApply()) && (t_20 = sl_spelling(v_self, v_n, ((size_t)0)), equal(t_20, SL_BYTES("Vec"))));
}
static bool sl_vector_new(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
return (sl_is_kind(v_self, v_id, sl_KCall()) && sl_vector_application(v_self, sl_child(v_self, v_id, ((size_t)0))));
}
static void sl_resolve_vector(Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
bool t_17;
size_t t_13;
bool t_95;
{
(t_17 = (t_13 = sl_arity(v_self, v_n), (t_13==((size_t)2))), sl_need(v_self, t_17, v_n, SL_BYTES("expected Vec[T]")));
size_t v_item = sl_child(v_self, v_n, ((size_t)1));
(void)v_item;
sl_concrete_type(v_self, v_item);
ty_Type v_t = sl_type_at(v_self, v_item);
(void)v_t;
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
{
sl_unavailable(v_self, v_item);
}
}
bool v_plain = ((sl_value_type(v_self, v_t) && (!sl_resource(v_t))) && ((!sl_compiler_mode(v_self)) || ((!eq_Type(v_t, sl_TToken())) && (!eq_Type(v_t, sl_TMark())))));
(void)v_plain;
(t_95 = (v_plain || ((!sl_compiler_mode(v_self)) && sl_owner(v_self, v_t))), sl_need(v_self, t_95, v_item, (sl_compiler_mode(v_self) ? SL_BYTES("expected a copyable vector element") : SL_BYTES("expected a value or an owning vector element"))));
sl_note_vector_element(v_self, v_t, v_item);
sl_resolve_storage(v_self, v_n);
}
}
static void sl_note_vector_element(Compiler * v_self, ty_Type v_t, size_t v_item) {
(void)v_self;
(void)v_t;
(void)v_item;
size_t t_33;
size_t t_46;
size_t t_58;
{
size_t v_d = sl_type_id(v_self, v_t);
(void)v_d;
if (((((v_d!=((size_t)0)) && (!sl_record_owner(v_self, v_t))) && (t_33 = sl_callback_id(v_self, v_t), (t_33==((size_t)0)))) && (t_46 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_46==((size_t)0))))) {
{
(t_58 = sl_child(v_self, v_d, ((size_t)0)), sl_note_number(v_self, t_58, v_item));
}
}
}
}
static void sl_check_vector_new(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_25;
size_t t_21;
{
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
(t_25 = (t_21 = sl_arity(v_self, v_id), (t_21==((size_t)1))), sl_need(v_self, t_25, v_id, SL_BYTES("expected Vec[T]()")));
sl_concrete_type(v_self, v_site);
sl_set_fact(v_self, v_site, sl_VectorCall());
sl_set_receiver(v_self, v_id, false);
sl_annotate(v_self, v_id, sl_type_at(v_self, v_site));
}
}
static bool sl_function_field(const Compiler * v_self, ty_Type v_t, Bytes v_name) {
(void)v_self;
(void)v_t;
(void)v_name;
Bytes t_53;
size_t t_50;
size_t v_d = sl_type_id(v_self, v_t);
(void)v_d;
bool v_found = false;
(void)v_found;
if (((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KRecord()))) {
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_record_end(v_self, v_d);
for (; v_i < stop; ++v_i) {
v_found = (v_found || ((t_53 = (t_50 = sl_child(v_self, v_d, v_i), sl_spelling(v_self, t_50, ((size_t)0))), equal(t_53, v_name)) && sl_function_value(v_self, sl_member_type(v_self, v_d, v_i))));
}}
}
}
return v_found;
}
static void sl_check_method(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_161;
size_t t_262;
bool t_284;
size_t t_290;
bool t_329;
size_t t_325;
bool t_344;
ty_Type t_374;
ty_Span t_397;
Bytes t_407;
size_t t_428;
{
size_t v_receiver = sl_child(v_self, v_id, ((size_t)0));
(void)v_receiver;
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)1));
(void)v_name;
bool v_field = (((sl_is_kind(v_self, v_receiver, sl_KField()) || sl_is_kind(v_self, v_receiver, sl_KProject())) || sl_is_kind(v_self, v_receiver, sl_KLength())) || ((!sl_compiler_mode(v_self)) && sl_indexed_path(v_self, v_receiver)));
(void)v_field;
if ((((!v_field) && (!sl_is_kind(v_self, v_receiver, sl_KBorrowMut()))) && (!sl_is_kind(v_self, v_receiver, sl_KVariable())))) {
{
sl_error_at(v_self, v_receiver, sl_method_text(v_self, v_id, sl_TUnknown(), SL_BYTES("expected a named Vec owner")));
}
}
bool v_slice = ((!v_field) && sl_slice_loan(sl_binding_type(v_self, sl_spelling(v_self, v_receiver, ((size_t)0)))));
(void)v_slice;
if ((v_field && sl_compiler_mode(v_self))) {
sl_check_table(v_self, v_receiver, true);
} else {
if (v_field) {
{
sl_check_named_path(v_self, v_receiver);
}
}
}
ty_Type v_t = (v_field ? sl_inferred_type(v_self, v_receiver) : sl_read_type(sl_binding_type(v_self, sl_spelling(v_self, v_receiver, ((size_t)0)))));
(void)v_t;
bool v_bytes = (v_field && (eq_Type(v_t, sl_TByteVec())));
(void)v_bytes;
(t_161 = (!sl_function_field(v_self, v_t, v_name)), sl_need(v_self, t_161, v_id, SL_BYTES("bind the stored function to a local before calling it")));
if ((((!sl_vector(v_t)) && (!v_bytes)) && (!v_slice))) {
{
sl_error_at(v_self, v_receiver, sl_method_text(v_self, v_id, v_t, (v_field ? SL_BYTES("non-vector fields are read-only") : (sl_vector_view(v_t) ? SL_BYTES("a read-only slice cannot change") : SL_BYTES("expected a named Vec owner")))));
}
}
ty_Type v_item = (v_bytes ? sl_TU8() : sl_element(v_t));
(void)v_item;
bool v_view = equal(v_name, SL_BYTES("view"));
(void)v_view;
if ((((((!v_view) && !equal(v_name, SL_BYTES("push"))) && !equal(v_name, SL_BYTES("pop"))) && !equal(v_name, SL_BYTES("set"))) && !equal(v_name, SL_BYTES("clear")))) {
{
(t_262 = sl_child(v_self, v_id, ((size_t)1)), sl_error_at(v_self, t_262, sl_method_text(v_self, v_id, v_t, SL_BYTES("unknown Vec method"))));
}
}
(t_284 = ((!v_slice) || equal(v_name, SL_BYTES("set"))), t_290 = sl_child(v_self, v_id, ((size_t)1)), sl_need(v_self, t_284, t_290, (v_view ? SL_BYTES("pass a writable slice by name or take a range") : SL_BYTES("a writable slice has a fixed length"))));
size_t v_count = (equal(v_name, SL_BYTES("push")) ? ((size_t)3) : (equal(v_name, SL_BYTES("set")) ? ((size_t)4) : ((size_t)2)));
(void)v_count;
(t_329 = (t_325 = sl_arity(v_self, v_id), (t_325==v_count)), sl_need(v_self, t_329, v_id, SL_BYTES("wrong number of Vec arguments")));
if (v_view) {
{
(t_344 = ((!v_field) || (!sl_compiler_mode(v_self))), sl_need(v_self, t_344, v_id, SL_BYTES("a compiler table cannot lend a view")));
if ((!v_field)) {
{
sl_check(v_self, v_receiver, v_t);
}
}
}
} else {
{
if ((!v_field)) {
(t_374 = (v_slice ? sl_TUnknown() : v_t), sl_check_place(v_self, v_receiver, t_374, v_name, ((size_t)0)));
} else {
if (((!sl_compiler_mode(v_self)) && (!sl_writable(v_self, sl_place_root(v_self, v_receiver))))) {
{
(t_397 = sl_source_span(v_self, sl_NodeId(v_receiver)), t_407 = sl_diagnostic_type(v_self, v_t), sl_report(v_self, t_397, SL_BYTES("borrow_mode"), SL_BYTES("cannot borrow an immutable place"), SL_BYTES("mut"), t_407, v_name, ((size_t)0)));
}
}
}
if (equal(v_name, SL_BYTES("set"))) {
{
(t_428 = sl_child(v_self, v_id, ((size_t)2)), sl_check_as(v_self, t_428, sl_TUsize(), v_name, ((size_t)1)));
}
}
if (v_count>((size_t)2)) {
{
size_t v_value = sl_child(v_self, v_id, sub(v_count, ((size_t)1)));
(void)v_value;
if (sl_owner(v_self, v_item)) {
sl_take_owner(v_self, v_value, v_item);
} else {
sl_check_as(v_self, v_value, v_item, v_name, sub(v_count, ((size_t)2)));
}
}
}
}
}
sl_annotate(v_self, v_id, (v_view ? (v_bytes ? sl_TByteView() : sl_TVectorView(sl_type_key(v_t))) : (equal(v_name, SL_BYTES("pop")) ? v_item : sl_TUnit())));
}
}
static size_t sl_method_effects(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_14;
Bytes t_26;
return ((t_14 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_14, SL_BYTES("push"))) ? ((size_t)36) : ((t_26 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_26, SL_BYTES("view"))) ? ((size_t)0) : ((size_t)32)));
}
static void sl_emit_vector_new(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
{
ty_Type v_t = sl_element(sl_inferred_type(v_self, v_id));
(void)v_t;
if ((!sl_owner(v_self, v_t))) {
sl_write(v_self, SL_BYTES("((SlopVec){0})"));
} else {
{
sl_write(v_self, SL_BYTES("((SlopVec){.drop_item="));
if (sl_vector(v_t)) {
sl_write(v_self, SL_BYTES("slop_drop_vector_item"));
} else {
if (eq_Type(v_t, sl_TByteVec())) {
sl_write(v_self, SL_BYTES("slop_drop_byte_item"));
} else {
{
sl_write(v_self, SL_BYTES("slop_elem_drop_"));
sl_write(v_self, sl_type_key(v_t));
}
}
}
sl_write(v_self, SL_BYTES("})"));
}
}
}
}
static bool sl_slot_method(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
return (((!sl_compiler_mode(v_self)) && sl_mutating_method(v_self, v_id)) && sl_indexed_path(v_self, sl_child(v_self, v_id, ((size_t)0))));
}
static void sl_write_slot_path(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
if (sl_is_kind(v_self, v_id, sl_KProject())) {
{
sl_write_slot_path(v_self, sl_child(v_self, v_id, ((size_t)0)));
sl_render(v_self, v_id, SL_BYTES(".f_$1"));
}
} else {
if (sl_is_kind(v_self, v_id, sl_KIndex())) {
sl_render(v_self, v_id, SL_BYTES("SL_VEC_SLOT($T, v_$0, ($1))"));
} else {
sl_render(v_self, v_id, SL_BYTES("SL_VEC_SLOT($T, $0, ($1))"));
}
}
}
static void sl_prepare_slot(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
{
size_t v_receiver = sl_child(v_self, v_id, ((size_t)0));
(void)v_receiver;
size_t v_slot = v_receiver;
(void)v_slot;
while (sl_is_kind(v_self, v_slot, sl_KProject())) {
size_t before = v_slot;
v_slot = sl_child(v_self, v_slot, ((size_t)0));
require(v_slot < before, "loop measure did not decrease");
}
if (sl_is_kind(v_self, v_slot, sl_KSlotIndex())) {
{
sl_prepare_operand(v_self, v_slot, ((size_t)0));
}
}
sl_prepare_operand(v_self, v_slot, ((size_t)1));
sl_write_type(v_self, sl_inferred_type(v_self, v_receiver));
sl_render(v_self, v_id, SL_BYTES(" *slot_$i = &"));
sl_write_slot_path(v_self, v_receiver);
sl_write(v_self, SL_BYTES(";\n"));
}
}
static void sl_emit_method(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
ty_Type t_57;
{
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)1));
(void)v_name;
if (sl_slice_loan(sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0))))) {
{
sl_write(v_self, SL_BYTES("SL_SLICE_SET("));
sl_write_type(v_self, sl_element(sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0)))));
sl_render(v_self, v_id, SL_BYTES(", $0, ($2), ($3))"));
}
} else {
if (t_57 = sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0))), (eq_Type(t_57, sl_TByteVec()))) {
sl_render(v_self, v_id, (equal(v_name, SL_BYTES("view")) ? SL_BYTES("sl_vec_view($0)") : (equal(v_name, SL_BYTES("clear")) ? SL_BYTES("sl_vec_clear($0)") : (equal(v_name, SL_BYTES("push")) ? SL_BYTES("sl_vec_push($0, $2)") : (equal(v_name, SL_BYTES("pop")) ? SL_BYTES("slop_byte_pop($0)") : SL_BYTES("slop_byte_set($0, $2, $3)"))))));
} else {
if (equal(v_name, SL_BYTES("view"))) {
sl_render(v_self, v_id, SL_BYTES("slop_vec_view($0)"));
} else {
if (equal(v_name, SL_BYTES("clear"))) {
sl_render(v_self, v_id, SL_BYTES("slop_vec_reset($0)"));
} else {
{
sl_write(v_self, (equal(v_name, SL_BYTES("push")) ? SL_BYTES("SL_VEC_PUSH(") : (equal(v_name, SL_BYTES("pop")) ? SL_BYTES("SL_VEC_POP(") : SL_BYTES("SL_VEC_SET("))));
sl_write_type(v_self, sl_element(sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0)))));
sl_render(v_self, v_id, (equal(v_name, SL_BYTES("push")) ? SL_BYTES(", $0, ($2))") : (equal(v_name, SL_BYTES("pop")) ? SL_BYTES(", $0)") : SL_BYTES(", $0, ($2), ($3))"))));
}
}
}
}
}
}
}
static void sl_emit_vector_read(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
sl_render(v_self, v_id, SL_BYTES("SL_VEC_AT($T, v_$0, ($1))"));
}
static void sl_check_slice(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_22;
bool t_84;
bool t_103;
size_t t_117;
size_t t_127;
{
size_t v_base = sl_child(v_self, v_id, ((size_t)0));
(void)v_base;
(t_22 = (!sl_lent_range(v_self, v_id)), sl_need(v_self, t_22, v_id, SL_BYTES("a mut range needs a writable slice parameter")));
if (sl_is_kind(v_self, v_base, sl_KName())) {
sl_annotate(v_self, v_base, sl_read_type(sl_binding_type(v_self, sl_text(v_self, v_base))));
} else {
if (sl_is_kind(v_self, v_base, sl_KSlice())) {
sl_check_slice(v_self, v_base);
} else {
sl_check_named_path(v_self, v_base);
}
}
ty_Type v_t = sl_inferred_type(v_self, v_base);
(void)v_t;
(t_84 = (((eq_Type(v_t, sl_TBytes())) || sl_vector(v_t)) || sl_vector_view(v_t)), sl_need(v_self, t_84, v_id, SL_BYTES("expected a byte slice or vector")));
if (!eq_Type(v_t, sl_TBytes())) {
{
(t_103 = (!sl_owner(v_self, sl_element(v_t))), sl_need(v_self, t_103, v_id, SL_BYTES("a slice needs copyable elements")));
}
}
(t_117 = sl_child(v_self, v_id, ((size_t)1)), sl_check(v_self, t_117, sl_TUsize()));
(t_127 = sl_child(v_self, v_id, ((size_t)2)), sl_check(v_self, t_127, sl_TUsize()));
sl_annotate(v_self, v_id, ((eq_Type(v_t, sl_TBytes())) ? sl_TBytes() : sl_TVectorView(sl_type_key(v_t))));
}
}
static void sl_check_slice_argument(Compiler * v_self, size_t v_id, ty_Type v_want, Bytes v_name, size_t v_index) {
(void)v_self;
(void)v_id;
(void)v_want;
(void)v_name;
(void)v_index;
bool t_30;
ty_Type t_39;
Bytes t_67;
bool t_100;
bool t_113;
Bytes t_128;
ty_Span t_142;
Bytes t_150;
Bytes t_154;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
(t_30 = (!eq_NodeKind(v_k, sl_KBorrowMut())), sl_need(v_self, t_30, v_id, SL_BYTES("a read-only slice cannot take mut")));
if (t_39 = sl_inferred_type(v_self, v_id), (eq_Type(t_39, sl_TUnknown()))) {
{
if (eq_NodeKind(v_k, sl_KSlice())) {
sl_check_local(v_self, v_id, v_k);
} else {
if (((eq_NodeKind(v_k, sl_KMethod())) && (t_67 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_67, SL_BYTES("view"))))) {
sl_check_method(v_self, v_id);
} else {
sl_check_named_path(v_self, v_id);
}
}
}
}
ty_Type v_actual = sl_inferred_type(v_self, v_id);
(void)v_actual;
(t_100 = (sl_vector(v_actual) || sl_vector_view(v_actual)), sl_need(v_self, t_100, v_id, SL_BYTES("expected a vector or a typed view")));
(t_113 = (!sl_owner(v_self, sl_element(v_actual))), sl_need(v_self, t_113, v_id, SL_BYTES("a slice needs copyable elements")));
if (((!eq_Type(v_want, sl_TUnknown())) && (t_128 = sl_type_key(v_actual), !equal(t_128, sl_type_key(v_want))))) {
{
(t_142 = sl_source_span(v_self, sl_NodeId(v_id)), t_150 = sl_diagnostic_type(v_self, v_want), t_154 = sl_diagnostic_type(v_self, v_actual), sl_report(v_self, t_142, SL_BYTES("argument_type"), SL_BYTES("type mismatch"), t_150, t_154, v_name, v_index));
}
}
}
}
static ty_Type sl_writable_slice(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
ty_Type v_view = sl_slice_type(v_self, v_t);
(void)v_view;
return ((eq_Type(v_view, sl_TUnknown())) ? sl_TUnknown() : sl_TSliceLoan(sl_type_key(v_view)));
}
static bool sl_lent_range(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_21;
return (sl_is_kind(v_self, v_id, sl_KSlice()) && (t_21 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_21, sl_KBorrowMut())));
}
static void sl_check_slice_loan(Compiler * v_self, size_t v_id, ty_Type v_want, Bytes v_name, size_t v_index) {
(void)v_self;
(void)v_id;
(void)v_want;
(void)v_name;
(void)v_index;
ty_Type t_40;
bool t_77;
bool t_97;
size_t t_111;
size_t t_121;
Bytes t_154;
ty_Span t_168;
Bytes t_176;
Bytes t_180;
{
bool v_range = sl_lent_range(v_self, v_id);
(void)v_range;
size_t v_place = (v_range ? sl_child(v_self, v_id, ((size_t)0)) : v_id);
(void)v_place;
if (t_40 = sl_inferred_type(v_self, v_place), (eq_Type(t_40, sl_TUnknown()))) {
{
sl_check_place(v_self, v_place, sl_TUnknown(), v_name, v_index);
ty_Type v_t = sl_inferred_type(v_self, v_place);
(void)v_t;
(t_77 = ((sl_vector(v_t) || (eq_Type(v_t, sl_TByteVec()))) || sl_slice_loan(v_t)), sl_need(v_self, t_77, v_place, SL_BYTES("expected a vector or a writable slice")));
(t_97 = ((eq_Type(v_t, sl_TByteVec())) || (!sl_owner(v_self, sl_element(v_t)))), sl_need(v_self, t_97, v_place, SL_BYTES("a slice needs copyable elements")));
if (v_range) {
{
(t_111 = sl_child(v_self, v_id, ((size_t)1)), sl_check(v_self, t_111, sl_TUsize()));
(t_121 = sl_child(v_self, v_id, ((size_t)2)), sl_check(v_self, t_121, sl_TUsize()));
sl_annotate(v_self, v_id, sl_lent_type(v_t));
}
}
}
}
ty_Type v_actual = sl_lent_type(sl_inferred_type(v_self, v_place));
(void)v_actual;
if (((!eq_Type(v_want, sl_TUnknown())) && (t_154 = sl_type_key(v_actual), !equal(t_154, sl_type_key(v_want))))) {
{
(t_168 = sl_source_span(v_self, sl_NodeId(v_id)), t_176 = sl_diagnostic_type(v_self, v_want), t_180 = sl_diagnostic_type(v_self, v_actual), sl_report(v_self, t_168, SL_BYTES("argument_type"), SL_BYTES("type mismatch"), t_176, t_180, v_name, v_index));
}
}
}
}
static bool sl_written_bytes(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_21;
return ((sl_is_kind(v_self, v_id, sl_KSlice()) && (!(t_21 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_21, sl_KName())))) ? sl_written_bytes(v_self, sl_child(v_self, v_id, ((size_t)0))) : ((sl_is_kind(v_self, v_id, sl_KSlice()) || sl_is_kind(v_self, v_id, sl_KVariable())) && sl_lends_bytes(sl_binding_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))))));
}
static bool sl_lends_bytes(ty_Type v_t) {
(void)v_t;
ty_Type t_13;
return (sl_slice_loan(v_t) && (t_13 = sl_element(v_t), (eq_Type(t_13, sl_TU8()))));
}
static bool sl_keeps_no_bytes(const Compiler * v_self, ty_0G1 v_decl, Bytes v_name) {
(void)v_self;
(void)v_decl;
(void)v_name;
bool v_safe = sl_independent(sl_return_type(v_self, v_name));
(void)v_safe;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arg_count(v_self, v_name);
for (; v_i < stop; ++v_i) {
ty_Type v_t = sl_argument_type(v_self, v_name, v_i);
(void)v_t;
bool v_read = ((eq_Type(v_t, sl_TBytes())) || (sl_vector_view(v_t) && sl_independent(sl_element(v_t))));
(void)v_read;
v_safe = (v_safe && ((sl_independent(v_t) || (eq_Type(v_t, sl_TByteSlot()))) || (v_read && (!sl_mutable_arg(v_self, v_decl, v_i)))));
}}
return v_safe;
}
static void sl_check_written_bytes(Compiler * v_self, size_t v_id, ty_0G1 v_decl, Bytes v_name, size_t v_index) {
(void)v_self;
(void)v_id;
(void)v_decl;
(void)v_name;
(void)v_index;
ty_Span t_33;
Bytes t_45;
{
if ((!sl_keeps_no_bytes(v_self, v_decl, v_name))) {
{
(t_33 = sl_source_span(v_self, sl_NodeId(v_id)), t_45 = sl_diagnostic_type(v_self, sl_TSliceLoan(SL_BYTES("0Vu8"))), sl_report(v_self, t_33, SL_BYTES("byte_loan"), SL_BYTES("this function could keep bytes that change after the call"), SL_BYTES("Bytes"), t_45, v_name, v_index));
}
}
sl_check_slice_argument(v_self, v_id, sl_TUnknown(), v_name, v_index);
}
}
static ty_Type sl_lent_type(ty_Type v_t) {
(void)v_t;
return sl_TSliceLoan(((eq_Type(v_t, sl_TByteVec())) ? SL_BYTES("0Vu8") : sl_type_key(v_t)));
}
static void sl_emit_slice_loan(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
{
ty_Type v_t = sl_inferred_type(v_self, v_id);
(void)v_t;
if (sl_slice_loan(v_t)) {
sl_write_place(v_self, v_id);
} else {
{
sl_write(v_self, ((eq_Type(v_t, sl_TByteVec())) ? SL_BYTES("slop_byte_loan(") : SL_BYTES("slop_vec_loan(")));
sl_write_path(v_self, v_id);
sl_write(v_self, SL_BYTES(")"));
}
}
}
}
static void sl_emit_slice(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_22;
{
ty_Type v_t = sl_inferred_type(v_self, v_id);
(void)v_t;
bool v_named = (t_22 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_22, sl_KName()));
(void)v_named;
if (sl_slice_loan(v_t)) {
{
sl_write(v_self, SL_BYTES("slop_slice_range("));
sl_emit_slice_loan(v_self, sl_child(v_self, v_id, ((size_t)0)));
sl_render(v_self, v_id, SL_BYTES(", $1, $2, sizeof("));
sl_write_type(v_self, sl_element(v_t));
sl_write(v_self, SL_BYTES("))"));
}
} else {
if ((!sl_vector_view(v_t))) {
sl_render(v_self, v_id, (v_named ? SL_BYTES("slice(v_$0, $1, $2)") : SL_BYTES("slice($0, $1, $2)")));
} else {
{
bool v_whole = sl_vector(sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0))));
(void)v_whole;
sl_write(v_self, SL_BYTES("slop_vec_slice("));
if (v_whole) {
{
sl_write(v_self, SL_BYTES("slop_vec_view("));
}
}
sl_render(v_self, v_id, (v_named ? SL_BYTES("v_$0") : SL_BYTES("$0")));
if (v_whole) {
{
sl_write(v_self, SL_BYTES(")"));
}
}
sl_render(v_self, v_id, SL_BYTES(", $1, $2, sizeof("));
sl_write_type(v_self, sl_element(v_t));
sl_write(v_self, SL_BYTES("))"));
}
}
}
}
}
#include "compile_driver.c"
