#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#ifndef _FILE_OFFSET_BITS
#define _FILE_OFFSET_BITS 64
#endif
#include "runtime.h"
#include "system.h"
static Token sl_next_token(Bytes, size_t);
#define SL_BYTES(s) ((Bytes){(const uint8_t *)(s), sizeof(s)-1})
typedef struct { size_t tag; union { bool empty;
} data; } ty_CallForm;
SL_LOCAL ty_CallForm sl_FullArgs(void) { return (ty_CallForm){.tag=1}; }
SL_LOCAL ty_CallForm sl_InsertSelf(void) { return (ty_CallForm){.tag=2}; }
SL_LOCAL ty_CallForm sl_BadArity(void) { return (ty_CallForm){.tag=3}; }
typedef struct {
Words f_heads;
Words f_links;
Words f_targets;
} ty_CallEdges;
SL_LOCAL ty_CallEdges sl_CallEdges(Words v_heads, Words v_links, Words v_targets) { return (ty_CallEdges){v_heads, v_links, v_targets}; }
typedef struct {
bool f_compiler;
bool f_core;
bool f_wasm;
bool f_index;
bool f_spans;
bool f_tree;
bool f_json;
bool f_session;
bool f_overlay;
Bytes f_file;
Bytes f_root;
bool f_has_file;
bool f_has_root;
} ty_Settings;
SL_LOCAL ty_Settings sl_Settings(bool v_compiler, bool v_core, bool v_wasm, bool v_index, bool v_spans, bool v_tree, bool v_json, bool v_session, bool v_overlay, Bytes v_file, Bytes v_root, bool v_has_file, bool v_has_root) { return (ty_Settings){v_compiler, v_core, v_wasm, v_index, v_spans, v_tree, v_json, v_session, v_overlay, v_file, v_root, v_has_file, v_has_root}; }
typedef struct {
Bytes f_name;
bool f_types;
size_t f_decl;
size_t f_previous;
} ty_Symbol;
SL_LOCAL ty_Symbol sl_Symbol(Bytes v_name, bool v_types, size_t v_decl, size_t v_previous) { return (ty_Symbol){v_name, v_types, v_decl, v_previous}; }
typedef struct {
size_t f_node;
size_t f_start;
size_t f_end;
} ty_Definition;
SL_LOCAL ty_Definition sl_Definition(size_t v_node, size_t v_start, size_t v_end) { return (ty_Definition){v_node, v_start, v_end}; }
typedef struct {
Bytes f_path;
Bytes f_source;
size_t f_root;
size_t f_parent;
size_t f_next;
bool f_complete;
size_t f_bindings;
} ty_SourceFile;
SL_LOCAL ty_SourceFile sl_SourceFile(Bytes v_path, Bytes v_source, size_t v_root, size_t v_parent, size_t v_next, bool v_complete, size_t v_bindings) { return (ty_SourceFile){v_path, v_source, v_root, v_parent, v_next, v_complete, v_bindings}; }
typedef struct {
size_t f_decl;
size_t f_first;
size_t f_instance;
} ty_TypeUse;
SL_LOCAL ty_TypeUse sl_TypeUse(size_t v_decl, size_t v_first, size_t v_instance) { return (ty_TypeUse){v_decl, v_first, v_instance}; }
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
ty_Settings f_config;
Bytes f_source;
Bytes f_root_dir;
size_t f_current_file;
SlopVec f_nodes;
SlopVec f_children;
SlopVec f_stack;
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
SlopVec f_templates;
SlopVec f_uses;
SlopVec f_arguments;
SlopVec f_instances;
SlopVec f_via_path;
bool f_via_truncated;
SlopVec f_cache;
size_t f_root_capacity;
size_t f_cloned_nodes;
size_t f_copied_pattern;
size_t f_local_base;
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
Bytes f_positive;
Bytes f_negative;
} ty_IntegerSpec;
SL_LOCAL ty_IntegerSpec sl_IntegerSpec(Bytes v_positive, Bytes v_negative) { return (ty_IntegerSpec){v_positive, v_negative}; }
typedef struct {
size_t f_raw;
} ty_NodeId;
SL_LOCAL ty_NodeId sl_NodeId(size_t v_raw) { return (ty_NodeId){v_raw}; }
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
typedef struct { size_t tag; union { bool empty;
Bytes p_TNamed;
Bytes p_TInstance;
Bytes p_TResult;
Bytes p_TVector;
Bytes p_TVectorView;
Bytes p_TVectorLoan;
Bytes p_TRecordLoan;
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
ty_NodeId p_Some;
} data; } ty_0G0;
typedef struct {
ty_NodeId f_node;
ty_NodeId f_callee;
size_t f_given;
} ty_CallSite;
SL_LOCAL ty_CallSite sl_CallSite(ty_NodeId v_node, ty_NodeId v_callee, size_t v_given) { return (ty_CallSite){v_node, v_callee, v_given}; }
typedef struct {
ty_NodeKind f_kind;
size_t f_start;
size_t f_end;
size_t f_first;
size_t f_count;
size_t f_height;
bool f_exported;
bool f_sealed;
ty_NodeFact f_fact;
size_t f_receiver;
size_t f_file;
size_t f_target;
Bytes f_qualified;
size_t f_usage;
size_t f_enclosing;
} ty_SyntaxNode;
SL_LOCAL ty_SyntaxNode sl_SyntaxNode(ty_NodeKind v_kind, size_t v_start, size_t v_end, size_t v_first, size_t v_count, size_t v_height, bool v_exported, bool v_sealed, ty_NodeFact v_fact, size_t v_receiver, size_t v_file, size_t v_target, Bytes v_qualified, size_t v_usage, size_t v_enclosing) { return (ty_SyntaxNode){v_kind, v_start, v_end, v_first, v_count, v_height, v_exported, v_sealed, v_fact, v_receiver, v_file, v_target, v_qualified, v_usage, v_enclosing}; }
typedef struct {
Bytes f_name;
ty_Type f_ty;
bool f_writable;
} ty_Binding;
SL_LOCAL ty_Binding sl_Binding(Bytes v_name, ty_Type v_ty, bool v_writable) { return (ty_Binding){v_name, v_ty, v_writable}; }
typedef struct {
Bytes f_name;
ty_Type f_result;
size_t f_first;
size_t f_count;
bool f_receiver;
} ty_Signature;
SL_LOCAL ty_Signature sl_Signature(Bytes v_name, ty_Type v_result, size_t v_first, size_t v_count, bool v_receiver) { return (ty_Signature){v_name, v_result, v_first, v_count, v_receiver}; }
#define SLOP_HOST 1
#include "host.h"
static void slop_release_state(Compiler *state) {
slop_vec_drop(&state->f_nodes);
slop_vec_drop(&state->f_children);
slop_vec_drop(&state->f_stack);
slop_vec_drop(&state->f_modules);
slop_vec_drop(&state->f_symbols);
slop_vec_drop(&state->f_locals);
slop_vec_drop(&state->f_signatures);
slop_vec_drop(&state->f_parameters);
slop_vec_drop(&state->f_definitions);
slop_vec_drop(&state->f_templates);
slop_vec_drop(&state->f_uses);
slop_vec_drop(&state->f_arguments);
slop_vec_drop(&state->f_instances);
slop_vec_drop(&state->f_via_path);
slop_vec_drop(&state->f_cache);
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
static void sl_grouped(Parser * v_self);
static void sl_atom(Parser * v_self, Mark v_m);
static void sl_slot_index(Parser * v_self, Mark v_m);
static void sl_named(Parser * v_self, Mark v_m);
static void sl_mark_range_reads(Compiler * v_self, size_t v_id, Bytes v_src, Bytes v_index);
static void sl_mark_range(Compiler * v_self, size_t v_id);
static void sl_mark_guarded(Compiler * v_self, size_t v_id);
static size_t sl_callback_id(const Compiler * v_self, ty_Type v_t);
static void sl_callback_header(Compiler * v_self, size_t v_d);
static void sl_callback_binding(Compiler * v_self, size_t v_site);
static bool sl_callback_parameter(const Compiler * v_self, size_t v_params, Bytes v_name);
static void sl_check_callback(Compiler * v_self, size_t v_id, size_t v_d);
static void sl_supply_callback(Compiler * v_self, size_t v_id, ty_Type v_want);
static void sl_check_providers(Compiler * v_self, size_t v_id);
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
static Bytes sl_effect_name(size_t v_bit);
static bool sl_has_effect(size_t v_mask, size_t v_bit);
static size_t sl_merge_effects(size_t v_a, size_t v_b);
static void sl_register_effects(Compiler * v_self, size_t v_row);
static size_t sl_builtin_effects(const Compiler * v_self, Bytes v_n);
static bool sl_program_effect(const Compiler * v_self, size_t v_program, size_t v_bit);
static void sl_unavailable(Compiler * v_self, size_t v_site);
static void sl_check_wasm(Compiler * v_self, size_t v_id);
static void sl_connect_calls(Compiler * v_self, size_t v_id);
static size_t sl_call_effects(const Compiler * v_self, size_t v_name);
static size_t sl_required_effects(const Compiler * v_self, size_t v_id);
static size_t sl_effect_target(const Compiler * v_self, size_t v_name, size_t v_bit);
static size_t sl_find_effect(const Compiler * v_self, size_t v_id, size_t v_bit);
static void sl_trace_effect(Compiler * v_self, size_t v_d, size_t v_bit);
static void sl_enforce_effects(Compiler * v_self, size_t v_d);
static void sl_check_effects(Compiler * v_self, size_t v_program);
static Bytes sl_c_type(ty_Type v_t);
static void sl_decimal(Compiler * v_self, Bytes v_s);
static void sl_digits(Compiler * v_self, size_t v_n, size_t v_base, size_t v_width);
static void sl_quoted_text(Compiler * v_self, Bytes v_s);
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
static void sl_function_body(Compiler * v_self, size_t v_body, ty_Type v_result);
static void sl_emit_variants(Compiler * v_self, size_t v_id);
static void sl_emit_function(Compiler * v_self, size_t v_id, bool v_prototype);
static void sl_functions(Compiler * v_self, bool v_prototype);
static void sl_emit_program(Compiler * v_self);
static void sl_locate_exits(Compiler * v_self, size_t v_id, size_t v_loop_id, size_t v_fn_id);
static void sl_emit_loop(Compiler * v_self, size_t v_id, bool v_range);
static bool sl_generic(const Compiler * v_self, size_t v_d);
static size_t sl_formal(const Compiler * v_self, size_t v_d, Bytes v_name);
static size_t sl_template_type(const Compiler * v_self, Bytes v_name);
static size_t sl_generic_variant(const Compiler * v_self, size_t v_d, Bytes v_name);
static size_t sl_callable_template(const Compiler * v_self, Bytes v_name);
static void sl_validate_pattern(Compiler * v_self, size_t v_d, size_t v_n, bool v_unit, bool v_callback, bool v_storage);
static void sl_validate_template(Compiler * v_self, size_t v_d);
static void sl_separate_templates(Compiler * v_self, size_t v_program);
static void sl_bind_type(Compiler * v_self, size_t v_site, size_t v_i, ty_Type v_t, size_t v_source);
static void sl_complete_instance(Compiler * v_self, size_t v_site);
static void sl_concrete_type(Compiler * v_self, size_t v_n);
static void sl_explicit_types(Compiler * v_self, size_t v_site, size_t v_list_id);
static void sl_prepare_header(Compiler * v_self, size_t v_d);
static bool sl_layout_ready(const Compiler * v_self, size_t v_n);
static void sl_mark_storage(Compiler * v_self, size_t v_d, size_t v_n);
static void sl_validate_layouts(Compiler * v_self);
static bool sl_core_mode(const Compiler * v_self);
static void sl_core_services(Compiler * v_self);
static void sl_library_symbols(Compiler * v_self, bool v_define);
static void sl_emit_core(Compiler * v_self);
static Bytes sl_display_symbol(const Compiler * v_self, Bytes v_name);
static size_t sl_label_declaration(const Compiler * v_self, Bytes v_name);
static bool sl_label_part(Buffer v_dst, Bytes v_part);
static bool sl_describe_key(const Compiler * v_self, Buffer v_dst, Bytes v_name, size_t v_depth);
static Bytes sl_display_name(const Compiler * v_self, Bytes v_name);
static Bytes sl_diagnostic_type(const Compiler * v_self, ty_Type v_t);
static void sl_json_string(Buffer v_dst, Bytes v_s);
static void sl_json_detail(Buffer v_dst, Bytes v_key, Bytes v_value);
static void sl_select_source(Compiler * v_self, size_t v_file);
static Buffer sl_begin_diagnostic(const Compiler * v_self, Bytes v_category, size_t v_start, size_t v_end, Bytes v_code, Bytes v_message);
static void sl_finish_diagnostic(const Compiler * v_self, Buffer v_dst);
static void sl_syntax_issue(Compiler * v_self, Bytes v_category, size_t v_start, size_t v_end, Bytes v_message);
static void sl_module_issue(Compiler * v_self, size_t v_at, Bytes v_code, Bytes v_message);
static void sl_error_at(Compiler * v_self, size_t v_n, Bytes v_message);
static void sl_via(Compiler * v_self, Bytes v_name);
static void sl_effect_path(const Compiler * v_self, Buffer v_dst, Bytes v_label);
static void sl_problem(Compiler * v_self, size_t v_file, size_t v_start, size_t v_end, Bytes v_code, Bytes v_message, Bytes v_expected, Bytes v_actual, Bytes v_callee, size_t v_argument);
static void sl_usage(void);
static Bytes sl_option_value(size_t v_i);
static ty_Settings sl_read_options(void);
static void sl_driver_number(Buffer v_dst, Bytes v_prefix, size_t v_value);
static void sl_write_spans(const Compiler * v_self);
static void sl_index_effects(Buffer v_dst, size_t v_bits);
static void sl_write_index(const Compiler * v_self);
static void sl_session_header(const Compiler * v_self);
static void sl_run_request(Compiler * v_self);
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
static bool sl_same_application(const Compiler * v_self, size_t v_a, size_t v_b);
static void sl_resolve_storage(Compiler * v_self, size_t v_n);
static ty_Type sl_vector_element(Bytes v_key);
static void sl_specialize(Compiler * v_self, size_t v_n);
static void sl_parse_source(Compiler * v_self, Bytes v_src);
static void sl_parse_stdin_unit(Compiler * v_self);
static Bytes sl_entry_directory(Bytes v_entry);
static void sl_read_module(Compiler * v_self, Bytes v_path, size_t v_site);
static void sl_visit_module(Compiler * v_self, Bytes v_path, size_t v_item);
static void sl_load_import(Compiler * v_self, size_t v_item, Buffer v_name);
static void sl_collect_declarations(Compiler * v_self);
static void sl_load_modules(Compiler * v_self);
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
static bool sl_same_headers(const Compiler * v_self, const Compiler * v_prior);
static bool sl_plain_call(const Compiler * v_self, size_t v_n);
static bool sl_needs_binding_pass(const Compiler * v_self, size_t v_id);
static void sl_reuse_definitions(Compiler * v_self);
static void sl_begin_reuse(Compiler * v_self);
static Bytes sl_cached(const Compiler * v_self, size_t v_id);
static ty_CallEdges sl_call_edges(size_t v_n);
static void sl_add_edge(ty_CallEdges v_graph, size_t v_from, size_t v_to);
static void sl_finish_order(ty_CallEdges v_graph, Words v_seen, Words v_stack, Words v_order, size_t v_start);
static Words sl_recursive_functions(const Compiler * v_self, size_t v_file);
static void sl_recursion_wrapper(Compiler * v_self, size_t v_id);
static void sl_forward_args(Compiler * v_self, size_t v_params, bool v_declare_types);
static void sl_emit_guards(Compiler * v_self, size_t v_file);
static void sl_index_declaration(Compiler * v_self, size_t v_d);
static void sl_index_declarations(Compiler * v_self, size_t v_program);
static size_t sl_declaration_id(const Compiler * v_self, Bytes v_name, bool v_types);
static void sl_declare(Compiler * v_self, Bytes v_name, Bytes v_result, bool v_receiver);
static void sl_parameter(Compiler * v_self, Bytes v_key);
static void sl_declare_function(Compiler * v_self, Bytes v_name, ty_Type v_result, bool v_receiver);
static void sl_add_parameter(Compiler * v_self, ty_Type v_ty);
static size_t sl_find_signature(const Compiler * v_self, Bytes v_name);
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
static void sl_store_node(Compiler * v_self, Bytes v_name, size_t v_start, size_t v_end, size_t v_count);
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
static Bytes sl_kind_name(ty_NodeKind v_k);
static Bytes sl_tag(const Compiler * v_self, size_t v_n);
static size_t sl_arity(const Compiler * v_self, size_t v_n);
static size_t sl_child(const Compiler * v_self, size_t v_n, size_t v_i);
static size_t sl_module_of(const Compiler * v_self, size_t v_n);
static size_t sl_use_target(const Compiler * v_self, size_t v_n);
static bool sl_is_public(const Compiler * v_self, size_t v_n);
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
static void sl_infer_argument(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_arg, size_t v_pass);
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
static void sl_check_literal(Compiler * v_self, size_t v_id, ty_Type v_t, bool v_negative);
static void sl_check_minus(Compiler * v_self, size_t v_id, ty_Type v_want);
static void sl_check_integer_argument(Compiler * v_self, size_t v_arg, Bytes v_name);
static void sl_check_conversion(Compiler * v_self, size_t v_id);
static void sl_emit_integer_literal(Compiler * v_self, size_t v_id, bool v_negative);
static void sl_emit_integer_op(Compiler * v_self, size_t v_id);
static void sl_emit_integer_call(Compiler * v_self, size_t v_id);
static ty_NodeId sl_child_at(const Compiler * v_self, ty_NodeId v_parent, ty_ChildIndex v_index);
static ty_Span sl_source_span(const Compiler * v_self, ty_NodeId v_node);
static void sl_report(Compiler * v_self, ty_Span v_span, Bytes v_code, Bytes v_message, Bytes v_expected, Bytes v_actual, Bytes v_callee, size_t v_argument);
static size_t sl_scan_declarations(const Compiler * v_self, Bytes v_name, bool v_types);
static ty_0G0 sl_function_id(const Compiler * v_self, Bytes v_name);
static void sl_bind_symbol(Compiler * v_self, size_t v_file, size_t v_d, size_t v_site, size_t v_parent);
static void sl_import_symbols(Compiler * v_self, size_t v_file, size_t v_id);
static void sl_resolve_type(Compiler * v_self, size_t v_d, size_t v_node, bool v_published);
static void sl_resolve_value(Compiler * v_self, size_t v_node, ty_NodeKind v_k);
static void sl_resolve_bare(Compiler * v_self, size_t v_id);
static void sl_resolve_calls(Compiler * v_self, size_t v_d, size_t v_id, size_t v_params);
static void sl_resolve_references(Compiler * v_self, size_t v_d);
static void sl_resolve_modules(Compiler * v_self);
static size_t sl_kind_code(ty_NodeKind v_k);
static bool sl_same_kind(ty_NodeKind v_a, ty_NodeKind v_b);
static bool sl_is_kind(const Compiler * v_self, size_t v_n, ty_NodeKind v_k);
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
static void sl_forbid_access(Compiler * v_self, size_t v_id, size_t v_loan, Bytes v_code);
static bool sl_binds_name(const Compiler * v_self, size_t v_id, Bytes v_name);
static void sl_check_transfers(Compiler * v_self, size_t v_scope, size_t v_slot, size_t v_expr, bool v_binding);
static void sl_check_lifetime(Compiler * v_self, size_t v_scope, size_t v_slot);
static bool sl_borrowed_receiver(const Compiler * v_self, size_t v_id);
static void sl_check_owners(Compiler * v_self, size_t v_id);
static bool sl_independent(ty_Type v_t);
static void sl_check_scratch(Compiler * v_self, size_t v_id);
static void sl_drop_to(Compiler * v_self, size_t v_base, bool v_jump);
static void sl_emit_scoped_block(Compiler * v_self, size_t v_id);
static bool sl_shareable(const Compiler * v_self, ty_Type v_t, size_t v_d);
static bool sl_parallel_fold(Bytes v_n);
static size_t sl_fold_effects(Bytes v_n);
static void sl_check_worker(Compiler * v_self, size_t v_visitor, size_t v_site, bool v_filter);
static void sl_check_fold(Compiler * v_self, size_t v_id);
static void sl_emit_visitors(Compiler * v_self, size_t v_program);
static void sl_emit_fold(Compiler * v_self, size_t v_id);
static bool sl_writes_slots(const Compiler * v_self, size_t v_d);
static bool sl_mutable_arg(const Compiler * v_self, ty_0G0 v_d, size_t v_index);
static void sl_check_place(Compiler * v_self, size_t v_id, ty_Type v_want, Bytes v_callee, size_t v_position);
static size_t sl_path_parts(const Compiler * v_self, size_t v_id);
static size_t sl_projection_parts(size_t v_base);
static Bytes sl_part(const Compiler * v_self, size_t v_id, size_t v_total, size_t v_index);
static Bytes sl_place_root(const Compiler * v_self, size_t v_id);
static bool sl_overlaps(const Compiler * v_self, size_t v_a, size_t v_b);
static void sl_check_disjoint(Compiler * v_self, size_t v_loan, size_t v_id);
static void sl_write_place(Compiler * v_self, size_t v_id);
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
static void sl_record_header(Compiler * v_self, size_t v_d);
static void sl_check_named_path(Compiler * v_self, size_t v_id);
static void sl_check_field(Compiler * v_self, size_t v_id, bool v_nested);
static Bytes sl_field_format(const Compiler * v_self, size_t v_id, bool v_nested);
static void sl_emit_record(Compiler * v_self, size_t v_d);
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
static void sl_mark_next_pair(Compiler * v_self, size_t v_cursor, size_t v_one, Bytes v_index);
static void sl_mark_next_body(Compiler * v_self, size_t v_id, Bytes v_index);
static void sl_mark_successors(Compiler * v_self, size_t v_id);
static bool sl_marked_one(const Compiler * v_self, size_t v_id);
static bool sl_proven_next(const Compiler * v_self, size_t v_id);
static bool sl_scalar(const Compiler * v_self, ty_Type v_t);
static bool sl_host_type(ty_Type v_t);
static bool sl_resource(ty_Type v_t);
static bool sl_nominal_name(const Compiler * v_self, ty_Type v_t);
static size_t sl_type_id(const Compiler * v_self, ty_Type v_t);
static size_t sl_sum_id(const Compiler * v_self, ty_Type v_t);
static Bytes sl_variant_name(const Compiler * v_self, size_t v_d, size_t v_i);
static Bytes sl_arm_name(const Compiler * v_self, size_t v_d, size_t v_arm);
static ty_Type sl_member_type(const Compiler * v_self, size_t v_d, size_t v_i);
static size_t sl_variant_index(const Compiler * v_self, size_t v_d, Bytes v_name);
static void sl_sum_header(Compiler * v_self, size_t v_d);
static bool sl_empty_variant(const Compiler * v_self, Bytes v_name);
static Bytes sl_missing_case(const Compiler * v_self, size_t v_id, size_t v_d);
static void sl_check_match(Compiler * v_self, size_t v_id, ty_Type v_result);
static void sl_write_type(Compiler * v_self, ty_Type v_t);
static void sl_emit_sum(Compiler * v_self, size_t v_d);
static void sl_emit_match(Compiler * v_self, size_t v_id, ty_Type v_result);
static SlopVec sl_collect_templates(const Compiler * v_self);
static size_t sl_type_code(ty_Type v_t);
static ty_TypeInfo sl_type_info(ty_Type v_t);
static Bytes sl_type_key(ty_Type v_t);
static bool sl_same_form(ty_Type v_a, ty_Type v_b);
static bool sl_same_type(ty_Type v_a, ty_Type v_b);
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
static bool sl_owner(const Compiler * v_self, ty_Type v_t);
static bool sl_view_type(ty_Type v_t);
static ty_Type sl_element(ty_Type v_t);
static bool sl_vector_application(const Compiler * v_self, size_t v_n);
static bool sl_vector_new(const Compiler * v_self, size_t v_id);
static void sl_resolve_vector(Compiler * v_self, size_t v_n);
static void sl_check_vector_new(Compiler * v_self, size_t v_id);
static void sl_check_method(Compiler * v_self, size_t v_id);
static size_t sl_method_effects(const Compiler * v_self, size_t v_id);
static void sl_emit_method(Compiler * v_self, size_t v_id);
static void sl_emit_vector_read(Compiler * v_self, size_t v_id);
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
return (((((((((((((((((((((((((equal(v_w, SL_BYTES("fn")) || equal(v_w, SL_BYTES("type"))) || equal(v_w, SL_BYTES("let"))) || equal(v_w, SL_BYTES("mut"))) || equal(v_w, SL_BYTES("in"))) || equal(v_w, SL_BYTES("if"))) || equal(v_w, SL_BYTES("then"))) || equal(v_w, SL_BYTES("else"))) || equal(v_w, SL_BYTES("match"))) || equal(v_w, SL_BYTES("while"))) || equal(v_w, SL_BYTES("for"))) || equal(v_w, SL_BYTES("true"))) || equal(v_w, SL_BYTES("false"))) || equal(v_w, SL_BYTES("requires"))) || equal(v_w, SL_BYTES("ensures"))) || equal(v_w, SL_BYTES("invariant"))) || equal(v_w, SL_BYTES("decreases"))) || equal(v_w, SL_BYTES("where"))) || equal(v_w, SL_BYTES("old"))) || equal(v_w, SL_BYTES("out"))) || equal(v_w, SL_BYTES("pub"))) || equal(v_w, SL_BYTES("use"))) || equal(v_w, SL_BYTES("move"))) || equal(v_w, SL_BYTES("return"))) || equal(v_w, SL_BYTES("break"))) || equal(v_w, SL_BYTES("continue")));
}
static Token sl_word(Bytes v_src, size_t v_i) {
(void)v_src;
(void)v_i;
size_t v_j = add(v_i, ((size_t)1));
(void)v_j;
while (((v_j<v_src.len) && (sl_letter(at(v_src, v_j)) || sl_digit(at(v_src, v_j))))) {
size_t before = sub(v_src.len, v_j);
v_j = add(v_j, ((size_t)1));
require(sub(v_src.len, v_j) < before, "loop measure did not decrease");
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
require(sub(v_src.len, v_j) < before, "loop measure did not decrease");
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
require(sub(v_src.len, v_j) < before, "loop measure did not decrease");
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
require(sub(v_src.len, v_j) < before, "loop measure did not decrease");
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
require(sub(v_src.len, v_j) < before, "loop measure did not decrease");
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
require(sub(v_src.len, v_j) < before, "loop measure did not decrease");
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
require(sub(v_src.len, v_j) < before, "loop measure did not decrease");
}
return (((v_j==v_src.len) || (!sl_contains(SL_BYTES("\""), at(v_src, v_j)))) ? sl_UnclosedString(v_j) : (v_bad ? sl_BadEscape(add(v_j, ((size_t)1))) : sl_StringLit(add(v_j, ((size_t)1)))));
}
static bool sl_pair(uint8_t v_a, uint8_t v_b) {
(void)v_a;
(void)v_b;
return ((((sl_contains(SL_BYTES("=!<>"), v_a) && sl_contains(SL_BYTES("="), v_b)) || (sl_contains(SL_BYTES("=-|"), v_a) && sl_contains(SL_BYTES(">"), v_b))) || (sl_contains(SL_BYTES("+-*"), v_a) && sl_contains(SL_BYTES("\077%|"), v_b))) || ((v_a==v_b) && sl_contains(SL_BYTES("&|."), v_a)));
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
require(sub(v_src.len, v_j) < before, "loop measure did not decrease");
}
return sl_Invalid(v_j);
}
static Token sl_symbol(Bytes v_src, size_t v_i) {
(void)v_src;
(void)v_i;
size_t t_28;
uint8_t t_38;
return (sl_starts_with(v_src, v_i, SL_BYTES("==>")) ? sl_Operator(add(v_i, ((size_t)3))) : (((t_28 = add(v_i, ((size_t)1)), (t_28<v_src.len)) && (t_38 = at(v_src, v_i), sl_pair(t_38, at(v_src, add(v_i, ((size_t)1)))))) ? sl_Operator(add(v_i, ((size_t)2))) : (sl_contains(SL_BYTES("(){}[],:."), at(v_src, v_i)) ? sl_Punct(add(v_i, ((size_t)1))) : (sl_contains(SL_BYTES("+-*/%=<>!\077|"), at(v_src, v_i)) ? sl_Operator(add(v_i, ((size_t)1))) : sl_invalid(v_src, v_i)))));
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
if (sl_kind(v_self, SL_BYTES("Keyword"))) {
sl_fail(v_self, SL_BYTES("expected an identifier, found a reserved keyword"));
} else {
sl_fail(v_self, SL_BYTES("identifier"));
}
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
sl_expect(v_self, SL_BYTES(")"));
sl_finish(v_self, v_params, SL_BYTES("callback_args"));
sl_expect(v_self, SL_BYTES("->"));
sl_type_ref(v_self);
sl_effect_row(v_self);
sl_finish(v_self, v_start, SL_BYTES("callback"));
}
} else {
if (sl_at(v_self, SL_BYTES("{"))) {
{
sl_delimited(v_self, SL_BYTES("field_decl"), SL_BYTES("}"));
if (sl_at(v_self, SL_BYTES("where"))) {
sl_clause(v_self, SL_BYTES("where"));
} else {
}
sl_finish(v_self, v_start, SL_BYTES("record"));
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
Bytes t_152;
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
if (sl_at(v_self, SL_BYTES("("))) {
(t_152 = (equal(v_item, SL_BYTES("arm")) ? SL_BYTES("name") : SL_BYTES("type")), sl_delimited(v_self, t_152, SL_BYTES(")")));
} else {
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
require(sl_remaining(v_self) < before, "loop measure did not decrease");
}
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
sl_expect(v_self, SL_BYTES("then"));
sl_expression(v_self);
sl_expect(v_self, SL_BYTES("else"));
sl_expression(v_self);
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
sl_leave(v_self);
}
static size_t sl_power(const Parser * v_self) {
(void)v_self;
return (sl_at(v_self, SL_BYTES("|>")) ? ((size_t)2) : (sl_line_break(v_self) ? ((size_t)0) : (sl_at(v_self, SL_BYTES("==>")) ? ((size_t)1) : (sl_at(v_self, SL_BYTES("||")) ? ((size_t)3) : (sl_at(v_self, SL_BYTES("&&")) ? ((size_t)4) : ((((((sl_at(v_self, SL_BYTES("<")) || sl_at(v_self, SL_BYTES("<="))) || sl_at(v_self, SL_BYTES("=="))) || sl_at(v_self, SL_BYTES("!="))) || sl_at(v_self, SL_BYTES(">="))) || sl_at(v_self, SL_BYTES(">"))) ? ((size_t)5) : ((((((((sl_at(v_self, SL_BYTES("+")) || sl_at(v_self, SL_BYTES("-"))) || sl_at(v_self, SL_BYTES("+\077"))) || sl_at(v_self, SL_BYTES("-\077"))) || sl_at(v_self, SL_BYTES("+%"))) || sl_at(v_self, SL_BYTES("-%"))) || sl_at(v_self, SL_BYTES("+|"))) || sl_at(v_self, SL_BYTES("-|"))) ? ((size_t)6) : ((((((sl_at(v_self, SL_BYTES("*")) || sl_at(v_self, SL_BYTES("/"))) || sl_at(v_self, SL_BYTES("%"))) || sl_at(v_self, SL_BYTES("*\077"))) || sl_at(v_self, SL_BYTES("*%"))) || sl_at(v_self, SL_BYTES("*|"))) ? ((size_t)7) : ((size_t)0)))))))));
}
static void sl_infix(Parser * v_self, size_t v_limit) {
(void)v_self;
(void)v_limit;
sl_enter(v_self);
{
Mark v_m = sl_mark(v_self);
(void)v_m;
if ((sl_at(v_self, SL_BYTES("!")) || sl_at(v_self, SL_BYTES("-")))) {
{
Bytes v_tag = (sl_at(v_self, SL_BYTES("!")) ? SL_BYTES("negate") : SL_BYTES("minus"));
(void)v_tag;
sl_advance(v_self);
sl_infix(v_self, ((size_t)7));
sl_finish(v_self, v_m, v_tag);
}
} else {
{
sl_atom(v_self, v_m);
while (((sl_at(v_self, SL_BYTES("\077")) || sl_at(v_self, SL_BYTES("."))) && (!sl_line_break(v_self)))) {
size_t before = sl_remaining(v_self);
if (sl_at(v_self, SL_BYTES("."))) {
{
sl_advance(v_self);
bool v_call = (((sl_last_is(v_self, SL_BYTES("field")) || sl_last_is(v_self, SL_BYTES("length"))) || sl_last_is(v_self, SL_BYTES("project"))) && sl_ahead(v_self, SL_BYTES("(")));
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
require(sl_remaining(v_self) < before, "loop measure did not decrease");
}
}
}
size_t v_level = sl_power(v_self);
(void)v_level;
while (v_level>v_limit) {
size_t before = sl_remaining(v_self);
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
v_level = sl_power(v_self);
if (((!v_compare) || (v_level!=((size_t)5)))) {
sl_finish(v_self, v_m, v_tag);
} else {
}
require(sl_remaining(v_self) < before, "loop measure did not decrease");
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
if ((((sl_kind(v_self, SL_BYTES("Name")) || sl_at(v_self, SL_BYTES("old"))) || sl_at(v_self, SL_BYTES("out"))) || (sl_at(v_self, SL_BYTES("move")) && sl_ahead(v_self, SL_BYTES("("))))) {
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
sl_expect(v_self, SL_BYTES("]"));
sl_finish(v_self, v_m, SL_BYTES("slot_index"));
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
(t_62 = sl_child(v_self, v_id, ((size_t)0)), sl_note_number(v_self, t_62, ((size_t)1)));
} else {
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
ty_Type t_46;
size_t t_77;
{
size_t v_stop = sl_child(v_self, v_id, ((size_t)2));
(void)v_stop;
if ((sl_is_kind(v_self, v_stop, sl_KLength()) && (t_28 = sl_spelling(v_self, v_stop, ((size_t)1)), equal(t_28, SL_BYTES("len"))))) {
{
Bytes v_src = sl_spelling(v_self, v_stop, ((size_t)0));
(void)v_src;
if (((t_46 = sl_binding_type(v_self, v_src), sl_same_type(t_46, sl_TBytes())) && (!sl_writable(v_self, v_src)))) {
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
} else {
}
}
} else {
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
ty_Type t_152;
ty_Type t_167;
size_t t_204;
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
if (((((((equal(v_op, SL_BYTES("<")) && (sl_same_kind(v_k, sl_KBranch()) || sl_same_kind(v_k, sl_KBoth()))) || (equal(v_op, SL_BYTES(">=")) && (sl_same_kind(v_k, sl_KBranch()) || sl_same_kind(v_k, sl_KEither())))) && (t_152 = sl_binding_type(v_self, v_index), sl_same_type(t_152, sl_TUsize()))) && (!sl_writable(v_self, v_index))) && (t_167 = sl_binding_type(v_self, v_src), sl_same_type(t_167, sl_TBytes()))) && (!sl_writable(v_self, v_src)))) {
{
size_t v_arm = ((sl_same_kind(v_k, sl_KBranch()) && equal(v_op, SL_BYTES(">="))) ? ((size_t)2) : ((size_t)1));
(void)v_arm;
(t_204 = sl_child(v_self, v_id, v_arm), sl_mark_range_reads(v_self, t_204, v_src, v_index));
}
} else {
}
}
} else {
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
static void sl_callback_header(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
bool t_29;
size_t t_24;
bool t_56;
ty_Type t_52;
bool t_72;
size_t t_68;
bool t_122;
size_t t_128;
bool t_169;
size_t t_175;
{
Bytes v_name = sl_spelling(v_self, v_d, ((size_t)0));
(void)v_name;
(t_29 = ((!sl_compiler_mode(v_self)) && (t_24 = sl_arity(v_self, v_d), (t_24==((size_t)4)))), sl_need(v_self, t_29, v_d, SL_BYTES("expected a plain callback declaration")));
(t_56 = ((sl_nominal_name(v_self, sl_parse_type(v_name)) && (!sl_parallel_fold(v_name))) && (t_52 = sl_return_type(v_self, v_name), sl_same_type(t_52, sl_TUnknown()))), sl_need(v_self, t_56, v_d, SL_BYTES("reserved callback name")));
(t_72 = (t_68 = sl_type_id(v_self, sl_parse_type(v_name)), (t_68==v_d)), sl_need(v_self, t_72, v_d, SL_BYTES("duplicate type")));
size_t v_args = sl_child(v_self, v_d, ((size_t)1));
(void)v_args;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_args);
for (; v_i < stop; ++v_i) {
ty_Type v_t = sl_child_type(v_self, v_args, v_i);
(void)v_t;
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
sl_unavailable(v_self, sl_child(v_self, v_args, v_i));
} else {
}
(t_122 = sl_value_type(v_self, v_t), t_128 = sl_child(v_self, v_args, v_i), sl_need(v_self, t_122, t_128, SL_BYTES("unsupported callback argument")));
}}
ty_Type v_result = sl_child_type(v_self, v_d, ((size_t)2));
(void)v_result;
if ((sl_wasm_mode(v_self) && sl_host_type(v_result))) {
sl_unavailable(v_self, sl_child(v_self, v_d, ((size_t)2)));
} else {
}
(t_169 = (sl_same_type(v_result, sl_TUnit()) || sl_value_type(v_self, v_result)), t_175 = sl_child(v_self, v_d, ((size_t)2)), sl_need(v_self, t_169, t_175, SL_BYTES("unsupported callback result")));
sl_register_effects(v_self, sl_child(v_self, v_d, ((size_t)3)));
}
}
static void sl_callback_binding(Compiler * v_self, size_t v_site) {
(void)v_self;
(void)v_site;
size_t t_17;
size_t t_30;
size_t t_26;
bool t_78;
ty_Type t_53;
size_t t_61;
{
Bytes v_n = sl_text(v_self, v_site);
(void)v_n;
bool v_conflict = ((t_17 = sl_module_count(v_self), (t_17>((size_t)0))) && (t_30 = (t_26 = sl_module_of(v_self, v_site), sl_lookup(v_self, t_26, v_n, false)), (t_30!=((size_t)0))));
(void)v_conflict;
(t_78 = ((((((!v_conflict) && (!sl_integer_type(sl_parse_type(v_n)))) && (t_53 = sl_return_type(v_self, v_n), sl_same_type(t_53, sl_TUnknown()))) && (t_61 = sl_callable_template(v_self, v_n), (t_61==((size_t)0)))) && (!sl_result_case(v_n))) && (!sl_parallel_fold(v_n))), sl_need(v_self, t_78, v_site, SL_BYTES("callback parameter hides a callable name")));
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
} else {
}
}
} else {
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
bool t_53;
size_t t_60;
bool t_117;
bool t_146;
ty_Type t_128;
size_t t_139;
bool t_173;
ty_Type t_166;
{
(t_18 = sl_is_kind(v_self, v_id, sl_KVariable()), sl_need(v_self, t_18, v_id, SL_BYTES("expected a named callback")));
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
ty_Type v_local = sl_binding_type(v_self, sl_text(v_self, v_site));
(void)v_local;
if ((!sl_same_type(v_local, sl_TUnknown()))) {
(t_53 = sl_same_type(v_local, v_want), sl_need(v_self, t_53, v_id, SL_BYTES("callback types do not match")));
} else {
{
if (t_60 = sl_module_count(v_self), (t_60>((size_t)0))) {
sl_resolve_value(v_self, v_site, sl_KCall());
} else {
}
Bytes v_n = sl_text(v_self, v_site);
(void)v_n;
Bytes v_reason = SL_BYTES("expected a named function without writable arguments");
(void)v_reason;
{
ty_0G0 t_189 = sl_function_id(v_self, v_n);
switch (t_189.tag) {
case 1: {
sl_error_at(v_self, v_id, v_reason);
break;
}
case 2: {
ty_NodeId v_node = t_189.data.p_Some;
(void)v_node;
{
size_t v_d = sl_callback_id(v_self, v_want);
(void)v_d;
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
(t_117 = (!sl_writes_slots(v_self, v_node.f_raw)), sl_need(v_self, t_117, v_id, v_reason));
(t_146 = ((t_128 = sl_return_type(v_self, v_n), sl_same_type(t_128, sl_child_type(v_self, v_d, ((size_t)2)))) && (t_139 = sl_arg_count(v_self, v_n), (t_139==sl_arity(v_self, v_params)))), sl_need(v_self, t_146, v_id, SL_BYTES("callback signature mismatch")));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
(t_173 = (t_166 = sl_argument_type(v_self, v_n, v_i), sl_same_type(t_166, sl_child_type(v_self, v_params, v_i))), sl_need(v_self, t_173, v_id, SL_BYTES("callback parameter type mismatch")));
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
size_t stop = ((size_t)8);
for (; v_i < stop; ++v_i) {
if ((sl_has_effect(v_actual, v_bit) && (!sl_has_effect(v_allowed, v_bit)))) {
{
(t_85 = sl_number_of(v_self, v_site), sl_trace_effect(v_self, t_85, v_bit));
(t_95 = sl_source_span(v_self, sl_NodeId(v_site)), t_105 = sl_diagnostic_type(v_self, sl_inferred_type(v_self, v_id)), t_109 = sl_effect_name(v_bit), t_113 = sl_text(v_self, v_site), sl_report(v_self, t_95, SL_BYTES("callback_effect"), SL_BYTES("callback exceeds effect bound"), t_105, t_109, t_113, ((size_t)0)));
}
} else {
}
v_bit = sl_mul(v_bit, ((size_t)2));
}}
}
} else {
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
sl_check_providers(v_self, sl_child(v_self, v_id, v_i));
}}
}
}
static void sl_emit_callback(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_38;
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
sl_write(v_self, SL_BYTES("typedef "));
sl_write_type(v_self, sl_child_type(v_self, v_d, ((size_t)2)));
sl_render(v_self, v_d, SL_BYTES(" (*ty_$0)("));
if (t_38 = sl_arity(v_self, v_params), (t_38==((size_t)0))) {
sl_write(v_self, SL_BYTES("void"));
} else {
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
if (v_i>((size_t)0)) {
sl_write(v_self, SL_BYTES(", "));
} else {
}
sl_write_type(v_self, sl_child_type(v_self, v_params, v_i));
}}
sl_write(v_self, SL_BYTES(");\n"));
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
ty_Type t_42;
{
Bytes v_name = sl_text(v_self, v_id);
(void)v_name;
(t_31 = (v_first || !equal(v_name, SL_BYTES("self"))), sl_need(v_self, t_31, v_id, SL_BYTES("self must be the first parameter")));
(t_45 = (t_42 = sl_binding_type(v_self, v_name), sl_same_type(t_42, sl_TUnknown())), sl_need(v_self, t_45, v_id, SL_BYTES("duplicate local or parameter")));
sl_bind_local(v_self, v_name, v_ty, v_can_write);
}
}
static void sl_check_body(Compiler * v_self, size_t v_id, ty_Type v_result) {
(void)v_self;
(void)v_id;
(void)v_result;
bool t_40;
size_t t_66;
if (sl_same_type(v_result, sl_TUnit())) {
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
Bytes t_62;
bool t_76;
size_t t_72;
size_t t_88;
size_t t_93;
size_t t_104;
if (sl_is_kind(v_self, v_id, sl_KMatch())) {
sl_check_match(v_self, v_id, v_result);
} else {
if (sl_is_kind(v_self, v_id, sl_KReturn())) {
sl_check_stmt(v_self, v_id);
} else {
if (sl_owner(v_self, v_result)) {
sl_take_owner(v_self, v_id, v_result);
} else {
if (((sl_owner_result(v_self, v_result) && sl_is_kind(v_self, v_id, sl_KCall())) && (t_62 = sl_original(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_62, SL_BYTES("Ok"))))) {
{
(t_76 = (t_72 = sl_arity(v_self, v_id), (t_72==((size_t)2))), sl_need(v_self, t_76, v_id, SL_BYTES("expected one owner")));
(t_88 = sl_child(v_self, v_id, ((size_t)1)), sl_take_owner(v_self, t_88, (t_93 = sl_type_id(v_self, v_result), sl_child_type(v_self, t_93, ((size_t)1)))));
(t_104 = sl_child(v_self, v_id, ((size_t)0)), sl_set_fact(v_self, t_104, sl_ResultCall()));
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
return (sl_same_kind(v_k, sl_KTypedBind()) || sl_same_kind(v_k, sl_KTypedMutable()));
}
static bool sl_is_binding(ty_NodeKind v_k) {
(void)v_k;
return ((sl_same_kind(v_k, sl_KBind()) || sl_same_kind(v_k, sl_KMutable())) || sl_typed_binding(v_k));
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
size_t t_108;
size_t t_134;
bool t_154;
size_t t_195;
bool t_270;
bool t_280;
bool t_372;
bool t_432;
size_t t_472;
bool t_504;
size_t t_500;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if (((sl_same_kind(v_k, sl_KBlock()) || sl_same_kind(v_k, sl_KLoop())) || sl_same_kind(v_k, sl_KRangeLoop()))) {
{
size_t v_base = sl_local_count(v_self);
(void)v_base;
bool v_range = sl_same_kind(v_k, sl_KRangeLoop());
(void)v_range;
if (v_range) {
{
(t_55 = sl_child(v_self, v_id, ((size_t)1)), sl_check(v_self, t_55, sl_TUsize()));
(t_65 = sl_child(v_self, v_id, ((size_t)2)), sl_check(v_self, t_65, sl_TUsize()));
sl_mark_range(v_self, v_id);
(t_79 = sl_child(v_self, v_id, ((size_t)0)), sl_bind(v_self, t_79, sl_TUsize(), false, false));
}
} else {
if (sl_same_kind(v_k, sl_KLoop())) {
{
(t_98 = sl_child(v_self, v_id, ((size_t)0)), sl_check(v_self, t_98, sl_TBool()));
(t_108 = sl_child(v_self, v_id, ((size_t)1)), sl_check(v_self, t_108, sl_TUsize()));
}
} else {
}
}
(t_134 = (v_range ? ((size_t)3) : (sl_same_kind(v_k, sl_KLoop()) ? ((size_t)2) : ((size_t)0))), sl_statements_of(v_self, v_id, t_134, sl_arity(v_self, v_id)));
sl_rewind_locals(v_self, v_base);
}
} else {
if (sl_same_kind(v_k, sl_KScratch())) {
{
(t_154 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_154, v_id, SL_BYTES("scratch is unavailable in compiler mode")));
size_t v_base = sl_local_count(v_self);
(void)v_base;
sl_statements_of(v_self, v_id, ((size_t)0), sl_arity(v_self, v_id));
sl_rewind_locals(v_self, v_base);
sl_check_scratch(v_self, v_id);
}
} else {
if (sl_same_kind(v_k, sl_KBranch())) {
{
(t_195 = sl_child(v_self, v_id, ((size_t)0)), sl_check(v_self, t_195, sl_TBool()));
sl_mark_guarded(v_self, v_id);
sl_check_stmt(v_self, sl_child(v_self, v_id, ((size_t)1)));
sl_check_stmt(v_self, sl_child(v_self, v_id, ((size_t)2)));
}
} else {
if ((sl_same_kind(v_k, sl_KAssign()) || sl_is_binding(v_k))) {
{
size_t v_target = sl_child(v_self, v_id, ((size_t)0));
(void)v_target;
size_t v_value = sl_initializer(v_self, v_id);
(void)v_value;
if (sl_same_kind(v_k, sl_KAssign())) {
{
Bytes v_name = sl_text(v_self, v_target);
(void)v_name;
ty_Type v_ty = sl_binding_type(v_self, v_name);
(void)v_ty;
(t_270 = (!sl_same_type(v_ty, sl_TUnknown())), sl_need(v_self, t_270, v_target, SL_BYTES("unknown local")));
(t_280 = sl_writable(v_self, v_name), sl_need(v_self, t_280, v_target, SL_BYTES("cannot assign to immutable binding")));
if (sl_scoped_type(v_self, v_ty)) {
sl_error_at(v_self, v_target, SL_BYTES("cannot reassign scoped storage"));
} else {
sl_check(v_self, v_value, v_ty);
}
}
} else {
{
bool v_changing = (sl_same_kind(v_k, sl_KMutable()) || sl_same_kind(v_k, sl_KTypedMutable()));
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
sl_unavailable(v_self, v_ref);
} else {
}
(t_372 = ((sl_value_type(v_self, v_want) || sl_owner(v_self, v_want)) || sl_view_type(v_want)), sl_need(v_self, t_372, v_ref, SL_BYTES("unknown or unsupported binding type")));
}
} else {
}
sl_check_init(v_self, v_value, v_changing, v_want);
ty_Type v_ty = sl_inferred_type(v_self, v_value);
(void)v_ty;
bool v_prior = (((sl_same_type(v_ty, sl_TCompilerIn()) && sl_same_kind(v_k, sl_KBind())) && sl_hosted(v_self)) && sl_named_call(v_self, v_value, SL_BYTES("baseline")));
(void)v_prior;
(t_432 = ((sl_value_type(v_self, v_ty) || sl_scoped_type(v_self, v_ty)) || v_prior), sl_need(v_self, t_432, v_value, SL_BYTES("cannot bind Unit or a loan")));
sl_bind(v_self, v_target, v_ty, v_changing, false);
sl_annotate(v_self, v_id, v_ty);
}
}
}
} else {
if (sl_same_kind(v_k, sl_KReturn())) {
{
size_t v_base = sl_local_count(v_self);
(void)v_base;
(t_472 = sl_child(v_self, v_id, ((size_t)0)), sl_check_body(v_self, t_472, sl_inferred_type(v_self, v_id)));
sl_rewind_locals(v_self, v_base);
}
} else {
if ((sl_same_kind(v_k, sl_KBreak()) || sl_same_kind(v_k, sl_KContinue()))) {
(t_504 = (t_500 = sl_number_of(v_self, v_id), (t_500!=((size_t)0))), sl_need(v_self, t_504, v_id, SL_BYTES("jump outside loop")));
} else {
if (sl_same_kind(v_k, sl_KStore())) {
sl_check_store(v_self, v_id);
} else {
if (sl_same_kind(v_k, sl_KMatch())) {
sl_check_match(v_self, v_id, sl_TUnit());
} else {
if (((sl_same_kind(v_k, sl_KCall()) || sl_same_kind(v_k, sl_KMethod())) || sl_same_kind(v_k, sl_KTry()))) {
sl_check(v_self, v_id, sl_TUnit());
} else {
if (sl_same_kind(v_k, sl_KUnit())) {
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
require(sub(v_digits.len, v_start) < before, "loop measure did not decrease");
}
size_t v_length = sub(v_digits.len, v_start);
(void)v_length;
size_t v_i = ((size_t)0);
(void)v_i;
while ((((v_i<v_length) && (v_i<v_bound.len)) && (t_76 = at(v_digits, add(v_start, v_i)), (t_76==at(v_bound, v_i))))) {
size_t before = sub(v_length, v_i);
v_i = add(v_i, ((size_t)1));
require(sub(v_length, v_i) < before, "loop measure did not decrease");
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
bool v_reverse = (sl_same_type(v_want, sl_TUnknown()) && (t_23 = sl_priority(v_self, v_a), (t_23>sl_priority(v_self, v_b))));
(void)v_reverse;
size_t v_first = (v_reverse ? v_b : v_a);
(void)v_first;
size_t v_second = (v_reverse ? v_a : v_b);
(void)v_second;
if ((((!sl_compiler_mode(v_self)) && sl_same_type(v_want, sl_TUnknown())) && (t_61 = sl_generic_count(v_self), (t_61>((size_t)0))))) {
{
size_t v_d = sl_record_template(v_self, v_first);
(void)v_d;
if (((v_d!=((size_t)0)) && (t_82 = sl_record_template(v_self, v_second), (t_82==v_d)))) {
{
{
size_t v_pass = ((size_t)0);
size_t stop = ((size_t)2);
for (; v_pass < stop; ++v_pass) {
sl_share_fields(v_self, v_first, v_second, v_d, v_pass);
}}
}
} else {
}
}
} else {
}
sl_check(v_self, v_first, v_want);
sl_check(v_self, v_second, sl_inferred_type(v_self, v_first));
}
}
static ty_Type sl_read_type(ty_Type v_ty) {
(void)v_ty;
return (sl_same_type(v_ty, sl_TParserMut()) ? sl_TParserIn() : (sl_same_type(v_ty, sl_TCompilerMut()) ? sl_TCompilerIn() : ((sl_same_type(v_ty, sl_TByteSlot()) || sl_same_type(v_ty, sl_TByteLoan())) ? sl_TByteVec() : (sl_vector_loan(v_ty) ? sl_TVector(sl_type_key(v_ty)) : (sl_record_loan(v_ty) ? sl_parse_type(sl_type_key(v_ty)) : v_ty)))));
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
bool t_38;
size_t t_43;
bool t_77;
size_t t_60;
ty_Type t_71;
size_t t_109;
bool t_143;
bool t_156;
bool t_170;
size_t t_166;
ty_Span t_197;
Bytes t_205;
Bytes t_209;
ty_Type t_237;
ty_NodeId t_256;
size_t t_289;
size_t t_311;
ty_Type t_327;
size_t t_334;
size_t t_341;
size_t t_363;
size_t t_375;
size_t t_389;
size_t t_397;
size_t t_411;
{
size_t v_id = (v_site.f_node).f_raw;
(void)v_id;
Bytes v_name = sl_text(v_self, (v_site.f_callee).f_raw);
(void)v_name;
ty_Type v_result = sl_return_type(v_self, v_name);
(void)v_result;
(t_38 = (!sl_same_type(v_result, sl_TUnknown())), t_43 = (v_site.f_callee).f_raw, sl_need(v_self, t_38, t_43, SL_BYTES("unknown function")));
if (sl_compiler_mode(v_self)) {
(t_77 = ((!sl_same_type(v_result, sl_TF64())) && ((t_60 = sl_arg_count(v_self, v_name), (t_60==((size_t)0))) || (!(t_71 = sl_argument_type(v_self, v_name, ((size_t)0)), sl_same_type(t_71, sl_TF64()))))), sl_need(v_self, t_77, v_id, SL_BYTES("f64 is unavailable in compiler mode")));
} else {
}
ty_0G0 v_decl = (sl_compiler_mode(v_self) ? ((ty_0G0){.tag=1}) : sl_function_id(v_self, v_name));
(void)v_decl;
size_t v_given = v_site.f_given;
(void)v_given;
size_t v_skip = ((size_t)0);
(void)v_skip;
{
ty_CallForm t_231 = (t_109 = sl_arg_count(v_self, v_name), sl_call_form(t_109, v_given));
switch (t_231.tag) {
case 1: {
break;
}
case 2: {
{
ty_Type v_receiver = sl_binding_type(v_self, SL_BYTES("self"));
(void)v_receiver;
ty_Type v_expected = sl_argument_type(v_self, v_name, ((size_t)0));
(void)v_expected;
(t_143 = ((!sl_same_type(v_receiver, sl_TUnknown())) && sl_has_self(v_self, v_name)), sl_need(v_self, t_143, v_id, SL_BYTES("wrong number of arguments")));
(t_156 = (!sl_mutable_arg(v_self, v_decl, ((size_t)0))), sl_need(v_self, t_156, v_id, SL_BYTES("write mut self explicitly")));
(t_170 = (t_166 = sl_callback_id(v_self, v_expected), (t_166==((size_t)0))), sl_need(v_self, t_170, v_id, SL_BYTES("pass a callback explicitly")));
if ((!(sl_same_type(v_expected, v_receiver) || sl_same_type(v_expected, sl_read_type(v_receiver))))) {
(t_197 = sl_source_span(v_self, v_site.f_node), t_205 = sl_diagnostic_type(v_self, v_expected), t_209 = sl_diagnostic_type(v_self, v_receiver), sl_report(v_self, t_197, SL_BYTES("receiver_type"), SL_BYTES("receiver type mismatch"), t_205, t_209, v_name, ((size_t)0)));
} else {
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
bool v_constructor = ((t_237 = sl_parse_type(v_name), sl_same_type(t_237, v_result)) && sl_record_owner(v_self, v_result));
(void)v_constructor;
{
size_t v_i = ((size_t)0);
size_t stop = v_given;
for (; v_i < stop; ++v_i) {
ty_NodeId v_arg = (t_256 = v_site.f_node, sl_child_at(v_self, t_256, sl_ChildIndex(SL_NEXT_PROVEN(v_i, ((size_t)1)))));
(void)v_arg;
ty_Type v_t = sl_argument_type(v_self, v_name, add(v_i, v_skip));
(void)v_t;
if (sl_mutable_arg(v_self, v_decl, add(v_i, v_skip))) {
(t_289 = v_arg.f_raw, sl_check_place(v_self, t_289, v_t, v_name, SL_NEXT_PROVEN(v_i, ((size_t)1))));
} else {
if (((!sl_compiler_mode(v_self)) && sl_integer_output(v_name))) {
(t_311 = v_arg.f_raw, sl_check_integer_argument(v_self, t_311, v_name));
} else {
if ((v_constructor && sl_owner(v_self, v_t))) {
{
if ((t_327 = sl_inferred_type(v_self, v_arg.f_raw), sl_same_type(t_327, sl_TUnknown()))) {
(t_334 = v_arg.f_raw, sl_take_owner(v_self, t_334, v_t));
} else {
(t_341 = v_arg.f_raw, sl_concrete_argument(v_self, t_341, v_t, v_name, SL_NEXT_PROVEN(v_i, ((size_t)1))));
}
}
} else {
if (((sl_same_type(v_t, sl_TByteSlot()) && (t_363 = v_arg.f_raw, sl_is_kind(v_self, t_363, sl_KBorrowMut()))) && (!sl_compiler_mode(v_self)))) {
(t_375 = v_arg.f_raw, sl_check_place(v_self, t_375, sl_TByteVec(), v_name, SL_NEXT_PROVEN(v_i, ((size_t)1))));
} else {
if (t_389 = sl_template_of(v_self, v_id), (t_389!=((size_t)0))) {
(t_397 = v_arg.f_raw, sl_concrete_argument(v_self, t_397, v_t, v_name, SL_NEXT_PROVEN(v_i, ((size_t)1))));
} else {
(t_411 = v_arg.f_raw, sl_check_as(v_self, t_411, v_t, v_name, SL_NEXT_PROVEN(v_i, ((size_t)1))));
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
bool t_88;
size_t t_84;
bool t_101;
size_t t_177;
size_t t_187;
bool t_220;
size_t t_232;
size_t t_248;
{
ty_Type v_ty = sl_binding_type(v_self, sl_spelling(v_self, v_id, ((size_t)0)));
(void)v_ty;
if (((sl_same_kind(v_k, sl_KVariable()) && sl_same_type(v_ty, sl_TUnknown())) && sl_empty_variant(v_self, sl_spelling(v_self, v_id, ((size_t)0))))) {
{
(t_50 = sl_child(v_self, v_id, ((size_t)0)), sl_set_fact(v_self, t_50, sl_EmptyConstructor()));
sl_annotate(v_self, v_id, sl_return_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))));
}
} else {
if ((sl_same_kind(v_k, sl_KVariable()) || sl_same_kind(v_k, sl_KBorrowMut()))) {
{
(t_88 = (t_84 = sl_arity(v_self, v_id), (t_84==((size_t)1))), sl_need(v_self, t_88, v_id, SL_BYTES("expected a writable field argument")));
(t_101 = (!sl_same_type(v_ty, sl_TUnknown())), sl_need(v_self, t_101, v_id, SL_BYTES("unknown local")));
ty_Type v_read = sl_read_type(v_ty);
(void)v_read;
sl_annotate(v_self, v_id, (sl_same_kind(v_k, sl_KVariable()) ? v_read : ((sl_same_type(v_read, sl_TByteVec()) && sl_writable(v_self, sl_spelling(v_self, v_id, ((size_t)0)))) ? sl_TByteSlot() : v_ty)));
}
} else {
if ((sl_same_kind(v_k, sl_KIndex()) && (sl_vector(sl_read_type(v_ty)) || sl_vector_view(v_ty)))) {
{
ty_Type v_t = sl_read_type(v_ty);
(void)v_t;
(t_177 = sl_child(v_self, v_id, ((size_t)0)), sl_annotate(v_self, t_177, v_t));
(t_187 = sl_child(v_self, v_id, ((size_t)1)), sl_check(v_self, t_187, sl_TUsize()));
sl_annotate(v_self, v_id, sl_element(v_t));
}
} else {
{
(t_220 = (sl_same_type(v_ty, sl_TBytes()) || (sl_same_type(v_ty, sl_TByteView()) && sl_same_kind(v_k, sl_KIndex()))), sl_need(v_self, t_220, v_id, SL_BYTES("expected a byte slice or vector")));
(t_232 = sl_child(v_self, v_id, ((size_t)1)), sl_check(v_self, t_232, sl_TUsize()));
if (sl_same_kind(v_k, sl_KSlice())) {
(t_248 = sl_child(v_self, v_id, ((size_t)2)), sl_check(v_self, t_248, sl_TUsize()));
} else {
}
sl_annotate(v_self, v_id, (sl_same_kind(v_k, sl_KIndex()) ? sl_TU8() : sl_TBytes()));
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
bool t_195;
bool t_240;
{
size_t v_first = sl_child(v_self, v_id, ((size_t)0));
(void)v_first;
size_t v_last = sl_child(v_self, v_id, (t_30 = sl_arity(v_self, v_id), sub(t_30, ((size_t)1))));
(void)v_last;
if (sl_same_kind(v_k, sl_KCompare())) {
{
(t_50 = (t_46 = sl_arity(v_self, v_id), (t_46==((size_t)3))), sl_need(v_self, t_50, v_id, SL_BYTES("chained comparisons are unsupported")));
sl_check_pair(v_self, v_first, v_last, sl_TUnknown());
ty_Type v_ty = sl_inferred_type(v_self, v_first);
(void)v_ty;
Bytes v_op = sl_spelling(v_self, v_id, ((size_t)1));
(void)v_op;
bool v_eq = (equal(v_op, SL_BYTES("==")) || equal(v_op, SL_BYTES("!=")));
(void)v_eq;
(t_121 = ((sl_arithmetic_type(v_self, v_ty) || sl_same_type(v_ty, sl_TU8())) || (v_eq && (sl_same_type(v_ty, sl_TBytes()) || sl_same_type(v_ty, sl_TBool())))), sl_need(v_self, t_121, v_id, SL_BYTES("unsupported comparison")));
sl_annotate(v_self, v_id, sl_TBool());
}
} else {
if ((sl_same_kind(v_k, sl_KBoth()) || sl_same_kind(v_k, sl_KEither()))) {
{
sl_check_pair(v_self, v_first, v_last, sl_TBool());
sl_mark_guarded(v_self, v_id);
sl_annotate(v_self, v_id, sl_TBool());
}
} else {
{
sl_check_pair(v_self, v_first, v_last, (((!sl_compiler_mode(v_self)) && sl_arithmetic_type(v_self, v_want)) ? v_want : sl_TUnknown()));
ty_Type v_ty = sl_inferred_type(v_self, v_first);
(void)v_ty;
(t_195 = sl_arithmetic_type(v_self, v_ty), sl_need(v_self, t_195, v_id, SL_BYTES("arithmetic requires integers or f64")));
if (sl_same_kind(v_k, sl_KBinary())) {
{
Bytes v_op = sl_spelling(v_self, v_id, ((size_t)1));
(void)v_op;
(t_240 = ((equal(v_op, SL_BYTES("*")) || equal(v_op, SL_BYTES("/"))) || (equal(v_op, SL_BYTES("%")) && sl_integer_type(v_ty))), sl_need(v_self, t_240, v_id, SL_BYTES("unsupported operator")));
}
} else {
}
sl_annotate(v_self, v_id, v_ty);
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
sl_check_state_handle(v_self, v_id, v_callee, v_argument);
} else {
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
sl_error_at(v_self, v_id, SL_BYTES("unsupported expression"));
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
ty_Type t_38;
size_t t_46;
size_t t_61;
ty_Type t_159;
size_t t_170;
size_t t_282;
size_t t_306;
size_t t_331;
size_t t_730;
bool t_748;
bool t_766;
ty_Type t_798;
Bytes t_809;
ty_Span t_848;
Bytes t_858;
ty_Span t_899;
Bytes t_907;
Bytes t_911;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if (((sl_same_kind(v_k, sl_KVariable()) && (t_38 = sl_binding_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))), sl_same_type(t_38, sl_TUnknown()))) && (t_46 = sl_callback_id(v_self, v_want), (t_46==((size_t)0))))) {
sl_resolve_bare(v_self, v_id);
} else {
}
if (t_61 = sl_callback_id(v_self, v_want), (t_61!=((size_t)0))) {
sl_supply_callback(v_self, v_id, v_want);
} else {
{
ty_NodeKind t_719 = v_k;
switch (t_719.tag) {
case 51: {
{
bool v_byte = sl_same_type(v_want, sl_TU8());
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
case 54: {
sl_annotate(v_self, v_id, sl_TBool());
break;
}
case 55: {
sl_annotate(v_self, v_id, sl_TBool());
break;
}
case 56: {
if (((t_159 = sl_binding_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))), sl_same_type(t_159, sl_TUnknown())) && (t_170 = sl_callable_template(v_self, sl_spelling(v_self, v_id, ((size_t)0))), (t_170!=((size_t)0))))) {
sl_check_generic(v_self, v_id, v_want);
} else {
sl_check_local(v_self, v_id, v_k);
}
break;
}
case 57: {
sl_check_local(v_self, v_id, v_k);
break;
}
case 58: {
sl_check_local(v_self, v_id, v_k);
break;
}
case 59: {
sl_check_local(v_self, v_id, v_k);
break;
}
case 61: {
sl_check_member(v_self, v_id, false, v_callee, v_argument);
break;
}
case 60: {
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
(t_282 = sl_child(v_self, v_id, ((size_t)0)), sl_check(v_self, t_282, sl_TBool()));
sl_mark_guarded(v_self, v_id);
size_t v_yes = sl_child(v_self, v_id, ((size_t)1));
(void)v_yes;
(t_306 = sl_child(v_self, v_id, ((size_t)2)), sl_check_pair(v_self, v_yes, t_306, v_want));
ty_Type v_ty = sl_inferred_type(v_self, v_yes);
(void)v_ty;
sl_annotate(v_self, v_id, v_ty);
}
break;
}
case 67: {
{
(t_331 = sl_child(v_self, v_id, ((size_t)0)), sl_check(v_self, t_331, sl_TBool()));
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
case 69: {
sl_check_op(v_self, v_id, v_k, v_want);
break;
}
case 70: {
sl_check_op(v_self, v_id, v_k, v_want);
break;
}
case 71: {
sl_check_op(v_self, v_id, v_k, v_want);
break;
}
case 72: {
sl_check_op(v_self, v_id, v_k, v_want);
break;
}
case 73: {
sl_check_op(v_self, v_id, v_k, v_want);
break;
}
case 74: {
sl_check_op(v_self, v_id, v_k, v_want);
break;
}
case 1: {
sl_bad_expr(v_self, v_id);
break;
}
case 2: {
sl_bad_expr(v_self, v_id);
break;
}
case 3: {
sl_bad_expr(v_self, v_id);
break;
}
case 4: {
sl_bad_expr(v_self, v_id);
break;
}
case 5: {
sl_bad_expr(v_self, v_id);
break;
}
case 6: {
sl_bad_expr(v_self, v_id);
break;
}
case 7: {
sl_bad_expr(v_self, v_id);
break;
}
case 8: {
sl_bad_expr(v_self, v_id);
break;
}
case 9: {
sl_bad_expr(v_self, v_id);
break;
}
case 10: {
sl_bad_expr(v_self, v_id);
break;
}
case 11: {
sl_bad_expr(v_self, v_id);
break;
}
case 12: {
sl_bad_expr(v_self, v_id);
break;
}
case 13: {
sl_bad_expr(v_self, v_id);
break;
}
case 14: {
sl_bad_expr(v_self, v_id);
break;
}
case 15: {
sl_bad_expr(v_self, v_id);
break;
}
case 16: {
sl_bad_expr(v_self, v_id);
break;
}
case 17: {
sl_bad_expr(v_self, v_id);
break;
}
case 18: {
sl_bad_expr(v_self, v_id);
break;
}
case 19: {
sl_bad_expr(v_self, v_id);
break;
}
case 20: {
sl_bad_expr(v_self, v_id);
break;
}
case 21: {
sl_bad_expr(v_self, v_id);
break;
}
case 22: {
sl_bad_expr(v_self, v_id);
break;
}
case 23: {
sl_bad_expr(v_self, v_id);
break;
}
case 24: {
sl_bad_expr(v_self, v_id);
break;
}
case 25: {
sl_bad_expr(v_self, v_id);
break;
}
case 26: {
sl_bad_expr(v_self, v_id);
break;
}
case 27: {
sl_bad_expr(v_self, v_id);
break;
}
case 28: {
sl_bad_expr(v_self, v_id);
break;
}
case 29: {
sl_bad_expr(v_self, v_id);
break;
}
case 30: {
sl_bad_expr(v_self, v_id);
break;
}
case 31: {
sl_bad_expr(v_self, v_id);
break;
}
case 32: {
sl_bad_expr(v_self, v_id);
break;
}
case 33: {
sl_bad_expr(v_self, v_id);
break;
}
case 34: {
sl_bad_expr(v_self, v_id);
break;
}
case 35: {
sl_bad_expr(v_self, v_id);
break;
}
case 36: {
sl_bad_expr(v_self, v_id);
break;
}
case 37: {
sl_bad_expr(v_self, v_id);
break;
}
case 38: {
sl_bad_expr(v_self, v_id);
break;
}
case 39: {
sl_bad_expr(v_self, v_id);
break;
}
case 40: {
sl_bad_expr(v_self, v_id);
break;
}
case 41: {
sl_bad_expr(v_self, v_id);
break;
}
case 42: {
sl_bad_expr(v_self, v_id);
break;
}
case 43: {
sl_bad_expr(v_self, v_id);
break;
}
case 44: {
sl_bad_expr(v_self, v_id);
break;
}
case 45: {
sl_bad_expr(v_self, v_id);
break;
}
case 47: {
sl_bad_expr(v_self, v_id);
break;
}
case 48: {
sl_bad_expr(v_self, v_id);
break;
}
case 49: {
sl_bad_expr(v_self, v_id);
break;
}
case 50: {
sl_bad_expr(v_self, v_id);
break;
}
case 75: {
sl_bad_expr(v_self, v_id);
break;
}
default: abort();
}}
}
ty_Type v_actual = sl_inferred_type(v_self, v_id);
(void)v_actual;
if (t_730 = sl_callback_id(v_self, v_actual), (t_730!=((size_t)0))) {
(t_748 = (sl_same_type(v_actual, v_want) && sl_same_kind(v_k, sl_KVariable())), sl_need(v_self, t_748, v_id, SL_BYTES("callback escapes its parameter")));
} else {
}
if (sl_owner_result(v_self, v_actual)) {
(t_766 = sl_same_kind(v_k, sl_KCall()), sl_need(v_self, t_766, v_id, SL_BYTES("an owned Result requires a direct call")));
} else {
}
if (sl_scoped_type(v_self, v_actual)) {
sl_check_scoped_operand(v_self, v_id, v_actual, v_want);
} else {
}
if ((sl_same_kind(v_k, sl_KBorrowMut()) && (t_798 = sl_read_type(v_actual), sl_same_type(t_798, v_actual)))) {
{
Bytes v_code = ((t_809 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_809, SL_BYTES("self"))) ? SL_BYTES("receiver_type") : SL_BYTES("borrow_mode"));
(void)v_code;
Bytes v_mode = ((sl_same_type(v_want, sl_TCompilerMut()) || sl_same_type(v_want, sl_TParserMut())) ? sl_type_key(v_want) : SL_BYTES("mutable context"));
(void)v_mode;
(t_848 = sl_source_span(v_self, sl_NodeId(v_id)), t_858 = sl_diagnostic_type(v_self, v_actual), sl_report(v_self, t_848, v_code, SL_BYTES("cannot borrow mutably"), v_mode, t_858, v_callee, v_argument));
}
} else {
if (((!sl_same_type(v_want, sl_TUnknown())) && (!sl_same_type(v_actual, v_want)))) {
{
Bytes v_code = ((v_argument>((size_t)0)) ? SL_BYTES("argument_type") : SL_BYTES("type_mismatch"));
(void)v_code;
(t_899 = sl_source_span(v_self, sl_NodeId(v_id)), t_907 = sl_diagnostic_type(v_self, v_want), t_911 = sl_diagnostic_type(v_self, v_actual), sl_report(v_self, t_899, v_code, SL_BYTES("type mismatch"), t_907, t_911, v_callee, v_argument));
}
} else {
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
require(sub(v_s.len, v_i) < before, "loop measure did not decrease");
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
require((t_84 = add(v_args.len, ((size_t)1)), sub(t_84, v_j)) < before, "loop measure did not decrease");
}
v_i = add(v_end, ((size_t)1));
require((t_37 = add(v_names.len, ((size_t)1)), sub(t_37, v_i)) < before, "loop measure did not decrease");
}
}
}
static void sl_prelude(Compiler * v_self) {
(void)v_self;
size_t t_840;
{
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("self Bytes,u8"), SL_BYTES("contains"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("self Bytes,usize,Bytes"), SL_BYTES("starts_with"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("u8"), SL_BYTES("widen"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("usize,usize"), SL_BYTES("mul div rem"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("usize"), SL_BYTES("print_num"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("Bytes"), SL_BYTES("print_line print_bytes"));
sl_provide(v_self, SL_BYTES("ByteVec"), SL_BYTES(""), SL_BYTES("byte_vec"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("ByteVec"), SL_BYTES("vec_len"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("mut ByteVec,u8"), SL_BYTES("vec_push"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("mut ByteVec,Bytes"), SL_BYTES("vec_extend"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("mut ByteVec"), SL_BYTES("vec_clear"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("ByteVec"), SL_BYTES("vec_bytes"));
sl_provide(v_self, SL_BYTES("ByteView"), SL_BYTES("ByteVec"), SL_BYTES("vec_view"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("ByteView"), SL_BYTES("view_bytes"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("ByteView"), SL_BYTES("print_view"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Bytes"), SL_BYTES("utf8_error"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("Bytes,usize"), SL_BYTES("report_error"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES(""), SL_BYTES("argc monotonic_ms usize_max"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES(""), SL_BYTES("unix_seconds"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("Bytes"), SL_BYTES("real_path"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Bytes,Words"), SL_BYTES("stat_path"));
sl_provide(v_self, SL_BYTES("FileMapping"), SL_BYTES("Bytes"), SL_BYTES("try_mapping"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("FileMapping"), SL_BYTES("mapping_error"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("FileMapping"), SL_BYTES("mapping_bytes"));
sl_provide(v_self, SL_BYTES("Input"), SL_BYTES("Bytes"), SL_BYTES("open_input"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("Input,Bytes"), SL_BYTES("input_reopen"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Input"), SL_BYTES("input_error"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("Input,usize"), SL_BYTES("input_chunk"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("Input"), SL_BYTES("input_close"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("usize"), SL_BYTES("arg number_text error_text stdin_chunk"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("Bytes"), SL_BYTES("read_file map_file unpack"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Buffer,Bytes"), SL_BYTES("read_into"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("Bytes,usize"), SL_BYTES("read_prefix"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("Bytes"), SL_BYTES("err_line err_bytes"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("usize"), SL_BYTES("write_num"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("u8"), SL_BYTES("write_byte"));
sl_provide(v_self, SL_BYTES("u8"), SL_BYTES("usize"), SL_BYTES("narrow"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Bytes,usize,u8"), SL_BYTES("find_byte rfind_byte"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Bytes,u8"), SL_BYTES("count_byte"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Bytes,usize,Bytes"), SL_BYTES("find_bytes find_any skip_any"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("Bytes,Bytes"), SL_BYTES("ascii_eq"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Bytes,Bytes"), SL_BYTES("compare_bytes"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("Bytes,Bytes"), SL_BYTES("join_bytes"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Bytes"), SL_BYTES("parse_num"));
sl_provide(v_self, SL_BYTES("f64"), SL_BYTES("usize"), SL_BYTES("real"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("f64"), SL_BYTES("real_uint real_lo real_hi"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("f64"), SL_BYTES("real_fits real_finite"));
sl_provide(v_self, SL_BYTES("f64"), SL_BYTES("f64"), SL_BYTES("real_trunc"));
sl_provide(v_self, SL_BYTES("f64"), SL_BYTES("f64,f64"), SL_BYTES("real_pow real_rem"));
sl_provide(v_self, SL_BYTES("f64"), SL_BYTES("usize,usize"), SL_BYTES("real_bits"));
sl_provide(v_self, SL_BYTES("f64"), SL_BYTES("Bytes"), SL_BYTES("parse_real"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Bytes"), SL_BYTES("real_end"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("f64"), SL_BYTES("real_text"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("f64,Bytes,usize"), SL_BYTES("real_format"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES(""), SL_BYTES("pcre_available"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("Bytes"), SL_BYTES("is_ascii"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Bytes,usize"), SL_BYTES("find_non_ascii"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Bytes,usize,Bytes"), SL_BYTES("find_ascii_fold"));
sl_provide(v_self, SL_BYTES("Pattern"), SL_BYTES("Bytes,Bool"), SL_BYTES("regex_compile pcre_compile pcre_bytes_compile"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("Bytes,Bool"), SL_BYTES("regex_error pcre_error pcre_bytes_error"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("Pattern,Bytes"), SL_BYTES("regex_test"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Pattern,Bytes,usize"), SL_BYTES("regex_start regex_end"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Pattern,Bytes,usize,usize"), SL_BYTES("regex_capture_start regex_capture_end"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("Bytes,Bytes,Bool"), SL_BYTES("glob_test"));
sl_provide(v_self, SL_BYTES("Buffer"), SL_BYTES(""), SL_BYTES("buffer"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("Buffer,u8"), SL_BYTES("buf_push"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("Buffer,usize"), SL_BYTES("buf_truncate"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("Buffer,Bytes"), SL_BYTES("buf_append"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("Buffer"), SL_BYTES("buf_clear buf_write"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Buffer"), SL_BYTES("buf_size"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("Buffer"), SL_BYTES("buf_bytes buf_take_bytes"));
sl_provide(v_self, SL_BYTES("Words"), SL_BYTES("usize"), SL_BYTES("words"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Words"), SL_BYTES("word_len word_pop"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Words,usize"), SL_BYTES("word_get"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("Words,usize,usize"), SL_BYTES("word_set"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("Words,usize"), SL_BYTES("word_push word_truncate"));
sl_provide(v_self, SL_BYTES("Strings"), SL_BYTES(""), SL_BYTES("strings"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("Strings,usize,Bytes"), SL_BYTES("text_set"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("Strings,usize"), SL_BYTES("text_get"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("Buffer,Strings,usize"), SL_BYTES("text_append"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Strings,usize"), SL_BYTES("text_length"));
sl_provide(v_self, SL_BYTES("WordMap"), SL_BYTES(""), SL_BYTES("word_map"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("WordMap"), SL_BYTES("map_len"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("WordMap,Bytes"), SL_BYTES("map_get"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("WordMap,Bytes"), SL_BYTES("map_has"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("WordMap,Bytes,usize"), SL_BYTES("map_put map_add"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("WordMap,usize"), SL_BYTES("map_key"));
sl_provide(v_self, SL_BYTES("PathTree"), SL_BYTES("Bytes,usize,usize"), SL_BYTES("scan_tree"));
sl_provide(v_self, SL_BYTES("PathTree"), SL_BYTES("Bytes,usize,usize,usize"), SL_BYTES("scan_tree_limited"));
sl_provide(v_self, SL_BYTES("PathTree"), SL_BYTES("Bytes,usize,usize,usize,usize,Bytes"), SL_BYTES("scan_tree_rules"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("PathTree"), SL_BYTES("tree_len"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("PathTree,usize"), SL_BYTES("tree_kind tree_parent tree_depth tree_error tree_size"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("PathTree,usize"), SL_BYTES("tree_blocks tree_dev tree_inode tree_links tree_mode"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("PathTree,usize"), SL_BYTES("tree_mtime tree_mtime_ns"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("PathTree,usize"), SL_BYTES("tree_path tree_name tree_bytes"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES(""), SL_BYTES("stdin_is_pipe stdout_is_tty"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES(""), SL_BYTES("flush_stdout"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES(""), SL_BYTES("stdout_bytes"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("Bytes"), SL_BYTES("env_value"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES(""), SL_BYTES("working_dir"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("PathTree,usize"), SL_BYTES("tree_empty"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Bytes,usize,u8,u8"), SL_BYTES("find_control skip_range"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("Pattern,Bytes,usize"), SL_BYTES("regex_found"));
if (((sl_compiler_mode(v_self) && sl_has_request(v_self)) && (t_840 = sl_type_id(v_self, sl_TNamed(SL_BYTES("CompilerState"))), (t_840!=((size_t)0))))) {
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
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Compiler"), SL_BYTES("root local_count module_count record_limit"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Compiler,usize"), SL_BYTES("number_of"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("self in Compiler,usize"), SL_BYTES("tag text type_of original local_name"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Compiler,usize"), SL_BYTES("arity module_of module_root use_target source_start source_end"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("self in Compiler,usize"), SL_BYTES("is_public"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Compiler,usize,Bytes,Bool"), SL_BYTES("lookup"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize,Bytes,Bool,usize"), SL_BYTES("add_binding"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize,usize"), SL_BYTES("qualify note_number"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Compiler,usize,usize"), SL_BYTES("child"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize,Bytes"), SL_BYTES("note error_at"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize,usize,usize,Bytes,Bytes,Bytes,Bytes,Bytes,usize"), SL_BYTES("problem"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize,Bool"), SL_BYTES("set_receiver"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("self in Compiler,usize"), SL_BYTES("uses_receiver"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,Bytes,Bytes,Bool"), SL_BYTES("declare"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,Bytes"), SL_BYTES("parameter write"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,Bytes"), SL_BYTES("via"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler"), SL_BYTES("begin_reuse"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("self in Compiler,usize"), SL_BYTES("cached"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize"), SL_BYTES("write_real"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("self in Compiler,Bytes"), SL_BYTES("result_type local_type"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Compiler,Bytes"), SL_BYTES("arg_count"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("self in Compiler,Bytes,usize"), SL_BYTES("arg_type"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,Bytes,Bytes,Bool"), SL_BYTES("push_local"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize"), SL_BYTES("rewind_locals"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("self in Compiler,Bytes"), SL_BYTES("writable has_self"));
sl_provide(v_self, SL_BYTES("Bool"), SL_BYTES("self in Compiler"), SL_BYTES("compiler_mode wasm_mode index_mode"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize"), SL_BYTES("section specialize detach_template instantiate"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Compiler"), SL_BYTES("generic_count copied_pattern"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Compiler,usize"), SL_BYTES("generic_at template_of enclosing instance"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("self in Compiler,usize,usize"), SL_BYTES("type_arg"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize,usize"), SL_BYTES("begin_types copy_pattern"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize,usize,Bytes"), SL_BYTES("assign_type"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("self mut Compiler,usize,Bytes"), SL_BYTES("rename_node"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("self in Compiler,usize"), SL_BYTES("relative_id"));
}
} else {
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
sl_error_at(v_self, v_id, v_message);
} else {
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
return (((sl_scalar(v_self, v_t) || sl_resource(v_t)) || (sl_compiler_mode(v_self) && (sl_same_type(v_t, sl_TMark()) || sl_same_type(v_t, sl_TToken())))) || (((((!sl_state_type(v_self, v_t)) && (t_43 = sl_type_id(v_self, v_t), (t_43!=((size_t)0)))) && (t_52 = sl_callback_id(v_self, v_t), (t_52==((size_t)0)))) && (!sl_owner_result(v_self, v_t))) && (!sl_record_owner(v_self, v_t))));
}
static ty_Type sl_param_type(const Compiler * v_self, size_t v_g) {
(void)v_self;
(void)v_g;
size_t t_22;
size_t t_41;
ty_NodeKind v_mode = sl_node_kind(v_self, v_g);
(void)v_mode;
ty_Type v_t = sl_child_type(v_self, v_g, (t_22 = sl_arity(v_self, v_g), sub(t_22, ((size_t)1))));
(void)v_t;
return ((sl_same_kind(v_mode, sl_KValues()) && (sl_value_type(v_self, v_t) || (t_41 = sl_callback_id(v_self, v_t), (t_41!=((size_t)0))))) ? v_t : ((sl_same_kind(v_mode, sl_KBorrowed()) && sl_same_type(v_t, sl_TU8())) ? sl_TBytes() : ((((!sl_compiler_mode(v_self)) && (sl_same_kind(v_mode, sl_KExclusive()) || sl_same_kind(v_mode, sl_KShared()))) && sl_owner(v_self, v_t)) ? v_t : ((((sl_same_kind(v_mode, sl_KExclusive()) && (!sl_compiler_mode(v_self))) && sl_value_type(v_self, v_t)) && (!sl_resource(v_t))) ? v_t : ((!sl_compiler_mode(v_self)) ? sl_TUnknown() : ((sl_same_kind(v_mode, sl_KShared()) && sl_same_type(v_t, sl_TNamed(SL_BYTES("Parser")))) ? sl_TParserIn() : ((sl_same_kind(v_mode, sl_KExclusive()) && sl_same_type(v_t, sl_TNamed(SL_BYTES("Parser")))) ? sl_TParserMut() : ((sl_same_kind(v_mode, sl_KShared()) && sl_same_type(v_t, sl_TNamed(SL_BYTES("Compiler")))) ? sl_TCompilerIn() : ((sl_same_kind(v_mode, sl_KExclusive()) && sl_same_type(v_t, sl_TNamed(SL_BYTES("Compiler")))) ? sl_TCompilerMut() : sl_TUnknown())))))))));
}
static void sl_register(Compiler * v_self, size_t v_id, ty_Type v_result, bool v_method) {
(void)v_self;
(void)v_id;
(void)v_result;
(void)v_method;
bool t_51;
bool t_67;
size_t t_63;
bool t_99;
ty_Type t_78;
size_t t_85;
size_t t_94;
{
Bytes v_name = sl_text(v_self, v_id);
(void)v_name;
(t_51 = ((((!sl_parallel_fold(v_name)) && !equal(v_name, SL_BYTES("move"))) && !equal(v_name, SL_BYTES("Vec"))) && (sl_compiler_mode(v_self) || (!sl_integer_type(sl_parse_type(v_name))))), sl_need(v_self, t_51, v_id, SL_BYTES("reserved operation")));
(t_67 = (t_63 = sl_callback_id(v_self, sl_parse_type(v_name)), (t_63==((size_t)0))), sl_need(v_self, t_67, v_id, SL_BYTES("duplicate callback type")));
(t_99 = (((t_78 = sl_return_type(v_self, v_name), sl_same_type(t_78, sl_TUnknown())) && (t_85 = sl_callable_template(v_self, v_name), (t_85==((size_t)0)))) && (t_94 = sl_template_type(v_self, v_name), (t_94==((size_t)0)))), sl_need(v_self, t_99, v_id, SL_BYTES("duplicate function or primitive")));
sl_declare_function(v_self, v_name, v_result, v_method);
}
}
static void sl_inspect(Compiler * v_self, size_t v_id, bool v_header) {
(void)v_self;
(void)v_id;
(void)v_header;
size_t t_24;
size_t t_35;
bool t_59;
size_t t_45;
bool t_72;
bool t_133;
size_t t_139;
Bytes t_154;
size_t t_163;
bool t_201;
size_t t_181;
size_t t_196;
size_t t_218;
size_t t_224;
Bytes t_238;
size_t t_235;
size_t t_289;
bool t_304;
size_t t_314;
bool t_339;
bool t_396;
size_t t_417;
size_t t_480;
size_t t_513;
{
size_t v_params = sl_child(v_self, v_id, ((size_t)1));
(void)v_params;
bool v_annotated = ((t_24 = sl_arity(v_self, v_id), (t_24==((size_t)5))) && (t_35 = sl_child(v_self, v_id, ((size_t)3)), sl_is_kind(v_self, t_35, sl_KEffects())));
(void)v_annotated;
(t_59 = (((t_45 = sl_arity(v_self, v_id), (t_45==((size_t)4))) || v_annotated) && sl_is_kind(v_self, v_params, sl_KParams())), sl_need(v_self, t_59, v_id, SL_BYTES("contracts cannot be compiled by this backend")));
(t_72 = ((!v_annotated) || (!sl_compiler_mode(v_self))), sl_need(v_self, t_72, v_id, SL_BYTES("effect declarations are unavailable in compiler mode")));
ty_Type v_result = sl_child_type(v_self, v_id, ((size_t)2));
(void)v_result;
if ((sl_wasm_mode(v_self) && sl_host_type(v_result))) {
sl_unavailable(v_self, sl_child(v_self, v_id, ((size_t)2)));
} else {
}
(t_133 = (((sl_same_type(v_result, sl_TUnit()) || sl_value_type(v_self, v_result)) || sl_vector(v_result)) || ((!sl_compiler_mode(v_self)) && (sl_owner(v_self, v_result) || sl_owner_result(v_self, v_result)))), t_139 = sl_child(v_self, v_id, ((size_t)2)), sl_need(v_self, t_133, t_139, SL_BYTES("unsupported result type")));
if ((((v_header && (!sl_compiler_mode(v_self))) && (t_154 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_154, SL_BYTES("main")))) && (t_163 = sl_arity(v_self, v_params), (t_163>((size_t)0))))) {
{
size_t v_group = sl_child(v_self, v_params, ((size_t)0));
(void)v_group;
(t_201 = (((t_181 = sl_arity(v_self, v_params), (t_181==((size_t)1))) && sl_is_kind(v_self, v_group, sl_KBorrowed())) && (t_196 = sl_arity(v_self, v_group), (t_196==((size_t)2)))), sl_need(v_self, t_201, v_params, SL_BYTES("expected main(in src:[u8])")));
}
} else {
}
if (v_header) {
(t_218 = sl_child(v_self, v_id, ((size_t)0)), sl_register(v_self, t_218, v_result, ((t_224 = sl_arity(v_self, v_params), (t_224>((size_t)0))) && (t_238 = (t_235 = sl_child(v_self, v_params, ((size_t)0)), sl_spelling(v_self, t_235, ((size_t)0))), equal(t_238, SL_BYTES("self"))))));
} else {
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
sl_unavailable(v_self, sl_child(v_self, v_g, (t_289 = sl_arity(v_self, v_g), sub(t_289, ((size_t)1)))));
} else {
}
(t_304 = (!sl_same_type(v_t, sl_TUnknown())), sl_need(v_self, t_304, v_g, SL_BYTES("unsupported parameter type or mode")));
size_t v_count = (t_314 = sl_arity(v_self, v_g), sub(t_314, ((size_t)1)));
(void)v_count;
bool v_slot = ((!sl_compiler_mode(v_self)) && sl_is_kind(v_self, v_g, sl_KExclusive()));
(void)v_slot;
if (v_slot) {
(t_339 = sl_same_type(v_result, sl_TUnit()), sl_need(v_self, t_339, v_g, SL_BYTES("a writable parameter requires a Unit result")));
} else {
if ((sl_compiler_mode(v_self) && (sl_is_kind(v_self, v_g, sl_KExclusive()) || sl_is_kind(v_self, v_g, sl_KShared())))) {
{
v_contexts = add(v_contexts, v_count);
v_writes = (v_writes || sl_is_kind(v_self, v_g, sl_KExclusive()));
(t_396 = ((!v_writes) || ((v_contexts==((size_t)1)) && sl_same_type(v_result, sl_TUnit()))), sl_need(v_self, t_396, v_g, SL_BYTES("expected a single mutable context and Unit result")));
}
} else {
}
}
{
size_t v_j = ((size_t)0);
size_t stop = v_count;
for (; v_j < stop; ++v_j) {
if (((!v_header) && (t_417 = sl_callback_id(v_self, v_t), (t_417!=((size_t)0))))) {
sl_callback_binding(v_self, sl_child(v_self, v_g, v_j));
} else {
}
if (v_header) {
sl_add_parameter(v_self, v_t);
} else {
{
ty_Type v_loan = (sl_vector(v_t) ? sl_TVectorLoan(sl_type_key(v_t)) : (sl_same_type(v_t, sl_TByteVec()) ? sl_TByteLoan() : (sl_record_owner(v_self, v_t) ? sl_TRecordLoan(sl_type_key(v_t)) : v_t)));
(void)v_loan;
(t_480 = sl_child(v_self, v_g, v_j), sl_bind(v_self, t_480, v_loan, v_slot, ((v_i==((size_t)0)) && (v_j==((size_t)0)))));
}
}
}}
}}
if ((!v_header)) {
{
size_t v_body = sl_child(v_self, v_id, (t_513 = sl_arity(v_self, v_id), sub(t_513, ((size_t)1))));
(void)v_body;
sl_locate_exits(v_self, v_body, ((size_t)0), v_id);
sl_check_body(v_self, v_body, v_result);
sl_check_owners(v_self, v_body);
sl_rewind_locals(v_self, ((size_t)0));
}
} else {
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
ty_Type t_16;
size_t t_23;
ty_Type t_35;
return (((t_16 = sl_return_type(v_self, v_name), sl_same_type(t_16, sl_TUnit())) && (t_23 = sl_arg_count(v_self, v_name), (t_23==((size_t)1)))) && (t_35 = sl_argument_type(v_self, v_name, ((size_t)0)), sl_same_type(t_35, v_arg)));
}
static void sl_entry_point(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_18;
ty_Type t_26;
size_t t_34;
ty_Type t_46;
ty_Type t_57;
ty_Type t_97;
bool t_204;
ty_Type t_125;
size_t t_149;
Bytes t_164;
size_t t_161;
Bytes t_179;
size_t t_176;
size_t t_188;
ty_Type t_200;
bool t_233;
if (sl_compiler_mode(v_self)) {
{
bool v_valid = (((((((t_18 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_18, sl_KTags())) && (t_26 = sl_return_type(v_self, SL_BYTES("next_token")), sl_same_type(t_26, sl_TToken()))) && (t_34 = sl_arg_count(v_self, SL_BYTES("next_token")), (t_34==((size_t)2)))) && (t_46 = sl_argument_type(v_self, SL_BYTES("next_token"), ((size_t)0)), sl_same_type(t_46, sl_TBytes()))) && (t_57 = sl_argument_type(v_self, SL_BYTES("next_token"), ((size_t)1)), sl_same_type(t_57, sl_TUsize()))) && sl_entry(v_self, SL_BYTES("parse"), sl_TParserMut())) && sl_entry(v_self, SL_BYTES("compile"), sl_TCompilerMut()));
(void)v_valid;
sl_need(v_self, v_valid, v_id, SL_BYTES("invalid compiler entry points"));
if (sl_hosted(v_self)) {
sl_check_host(v_self, v_id);
} else {
}
if ((!(t_97 = sl_return_type(v_self, SL_BYTES("collect_templates")), sl_same_type(t_97, sl_TUnknown())))) {
{
ty_Type v_t = sl_return_type(v_self, SL_BYTES("collect_templates"));
(void)v_t;
size_t v_d = sl_type_id(v_self, sl_TNamed(SL_BYTES("NodeId")));
(void)v_d;
(t_204 = ((((((((sl_vector(v_t) && (t_125 = sl_element(v_t), sl_same_type(t_125, sl_TNamed(SL_BYTES("NodeId"))))) && (v_d!=((size_t)0))) && sl_is_kind(v_self, v_d, sl_KRecord())) && (t_149 = sl_arity(v_self, v_d), (t_149==((size_t)2)))) && (t_164 = (t_161 = sl_child(v_self, v_d, ((size_t)1)), sl_spelling(v_self, t_161, ((size_t)0))), equal(t_164, SL_BYTES("raw")))) && (t_179 = (t_176 = sl_child(v_self, v_d, ((size_t)1)), sl_spelling(v_self, t_176, ((size_t)1))), equal(t_179, SL_BYTES("usize")))) && (t_188 = sl_arg_count(v_self, SL_BYTES("collect_templates")), (t_188==((size_t)1)))) && (t_200 = sl_argument_type(v_self, SL_BYTES("collect_templates"), ((size_t)0)), sl_same_type(t_200, sl_TCompilerIn()))), sl_need(v_self, t_204, v_id, SL_BYTES("expected collect_templates(in self:Compiler)->Vec[NodeId] and a NodeId with raw:usize")));
}
} else {
}
}
} else {
{
ty_Type v_result = sl_return_type(v_self, SL_BYTES("main"));
(void)v_result;
(t_233 = (sl_same_type(v_result, sl_TUnit()) || sl_same_type(v_result, sl_TUsize())), sl_need(v_self, t_233, v_id, SL_BYTES("expected main returning Unit or usize")));
}
}
}
static void sl_compile(Compiler * v_self) {
(void)v_self;
size_t t_14;
bool t_39;
size_t t_35;
size_t t_54;
bool t_132;
bool t_183;
Bytes t_224;
{
if (sl_core_mode(v_self)) {
sl_core_services(v_self);
} else {
sl_prelude(v_self);
}
if (t_14 = sl_module_count(v_self), (t_14>((size_t)0))) {
sl_resolve_modules(v_self);
} else {
}
size_t v_program = sl_root(v_self);
(void)v_program;
sl_separate_templates(v_self, v_program);
(t_39 = (t_35 = sl_arity(v_self, v_program), (t_35>((size_t)0))), sl_need(v_self, t_39, v_program, SL_BYTES("missing entry point")));
bool v_tokens = (sl_compiler_mode(v_self) && (t_54 = sl_child(v_self, v_program, ((size_t)0)), sl_is_kind(v_self, t_54, sl_KTags())));
(void)v_tokens;
if (v_tokens) {
sl_variants(v_self, sl_child(v_self, v_program, ((size_t)0)));
} else {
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
(t_132 = sl_is_kind(v_self, v_id, sl_KFunction()), sl_need(v_self, t_132, v_id, SL_BYTES("unsupported declaration")));
sl_inspect(v_self, v_id, true);
}
}
}
}
}}
if ((!sl_core_mode(v_self))) {
sl_entry_point(v_self, v_program);
} else {
}
sl_begin_reuse(v_self);
size_t v_first = ((size_t)0);
(void)v_first;
size_t v_fuel = ((size_t)66);
(void)v_fuel;
while (v_first<sl_arity(v_self, v_program)) {
size_t before = v_fuel;
(t_183 = (v_fuel>((size_t)0)), sl_need(v_self, t_183, v_program, SL_BYTES("generic specialization depth exceeded")));
v_fuel = sub(v_fuel, ((size_t)1));
size_t v_end = sl_arity(v_self, v_program);
(void)v_end;
{
size_t v_i = v_first;
size_t stop = v_end;
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if ((sl_is_kind(v_self, v_d, sl_KFunction()) && (t_224 = sl_cached(v_self, v_d), equal(t_224, SL_BYTES(""))))) {
sl_inspect(v_self, v_d, false);
} else {
}
}}
v_first = v_end;
require(v_fuel < before, "loop measure did not decrease");
}
if ((!sl_compiler_mode(v_self))) {
sl_check_effects(v_self, v_program);
} else {
}
if (sl_core_mode(v_self)) {
sl_emit_core(v_self);
} else {
sl_emit_program(v_self);
}
}
}
static Bytes sl_effect_name(size_t v_bit) {
(void)v_bit;
return ((v_bit==((size_t)1)) ? SL_BYTES("io") : ((v_bit==((size_t)2)) ? SL_BYTES("fs") : ((v_bit==((size_t)4)) ? SL_BYTES("alloc") : ((v_bit==((size_t)8)) ? SL_BYTES("args") : ((v_bit==((size_t)16)) ? SL_BYTES("clock") : ((v_bit==((size_t)32)) ? SL_BYTES("state") : ((v_bit==((size_t)64)) ? SL_BYTES("parallel") : ((v_bit==((size_t)128)) ? SL_BYTES("env") : SL_BYTES("")))))))));
}
static bool sl_has_effect(size_t v_mask, size_t v_bit) {
(void)v_mask;
(void)v_bit;
size_t t_16;
size_t t_13;
return (t_16 = (t_13 = sl_div(v_mask, v_bit), sl_rem(t_13, ((size_t)2))), (t_16==((size_t)1)));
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
size_t stop = ((size_t)9);
for (; v_i < stop; ++v_i) {
if ((sl_has_effect(v_b, v_bit) && (!sl_has_effect(v_a, v_bit)))) {
{
v_bits = add(v_bits, v_bit);
}
} else {
}
v_bit = sl_mul(v_bit, ((size_t)2));
}}
}
} else {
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
while (((v_bit<((size_t)256)) && (t_41 = sl_effect_name(v_bit), !equal(t_41, sl_text(v_self, v_name))))) {
size_t before = sub(((size_t)256), v_bit);
v_bit = sl_mul(v_bit, ((size_t)2));
require(sub(((size_t)256), v_bit) < before, "loop measure did not decrease");
}
(t_69 = (v_bit<((size_t)256)), sl_need(v_self, t_69, v_name, SL_BYTES("unknown effect")));
(t_82 = (!sl_has_effect(v_mask, v_bit)), sl_need(v_self, t_82, v_name, SL_BYTES("duplicate effect")));
v_mask = add(v_mask, v_bit);
}}
sl_note_number(v_self, v_row, v_mask);
}
}
static size_t sl_builtin_effects(const Compiler * v_self, Bytes v_n) {
(void)v_self;
(void)v_n;
size_t t_25;
return ((sl_core_mode(v_self) && equal(v_n, SL_BYTES("core_require"))) ? ((size_t)0) : ((t_25 = sl_type_id(v_self, sl_return_type(v_self, v_n)), (t_25!=((size_t)0))) ? ((size_t)0) : ((((sl_integer_type(sl_parse_type(v_n)) || equal(v_n, SL_BYTES("move"))) || equal(v_n, SL_BYTES("vec_len"))) || equal(v_n, SL_BYTES("vec_view"))) ? ((size_t)0) : ((equal(v_n, SL_BYTES("vec_push")) || equal(v_n, SL_BYTES("vec_extend"))) ? ((size_t)36) : (equal(v_n, SL_BYTES("vec_clear")) ? ((size_t)32) : (((equal(v_n, SL_BYTES("byte_vec")) || equal(v_n, SL_BYTES("view_bytes"))) || equal(v_n, SL_BYTES("vec_bytes"))) ? ((size_t)4) : (equal(v_n, SL_BYTES("print_view")) ? ((size_t)1) : (((((equal(v_n, SL_BYTES("print_num")) || equal(v_n, SL_BYTES("print_line"))) || equal(v_n, SL_BYTES("print_bytes"))) || equal(v_n, SL_BYTES("write_num"))) || equal(v_n, SL_BYTES("write_byte"))) ? ((size_t)1) : (((((((equal(v_n, SL_BYTES("err_bytes")) || equal(v_n, SL_BYTES("err_line"))) || equal(v_n, SL_BYTES("report_error"))) || equal(v_n, SL_BYTES("stdin_is_pipe"))) || equal(v_n, SL_BYTES("stdout_is_tty"))) || equal(v_n, SL_BYTES("flush_stdout"))) || equal(v_n, SL_BYTES("stdout_bytes"))) ? ((size_t)257) : (equal(v_n, SL_BYTES("env_value")) ? ((size_t)132) : ((equal(v_n, SL_BYTES("argc")) || equal(v_n, SL_BYTES("arg"))) ? ((size_t)8) : (equal(v_n, SL_BYTES("stdin_chunk")) ? ((size_t)261) : (((equal(v_n, SL_BYTES("read_file")) || equal(v_n, SL_BYTES("map_file"))) || equal(v_n, SL_BYTES("open_input"))) ? ((size_t)7) : (equal(v_n, SL_BYTES("input_reopen")) ? ((size_t)35) : (equal(v_n, SL_BYTES("input_chunk")) ? ((size_t)293) : (equal(v_n, SL_BYTES("input_close")) ? ((size_t)289) : (equal(v_n, SL_BYTES("input_error")) ? ((size_t)288) : (equal(v_n, SL_BYTES("read_into")) ? ((size_t)39) : ((((equal(v_n, SL_BYTES("read_prefix")) || equal(v_n, SL_BYTES("working_dir"))) || equal(v_n, SL_BYTES("real_path"))) || equal(v_n, SL_BYTES("try_mapping"))) ? ((size_t)6) : (equal(v_n, SL_BYTES("stat_path")) ? ((size_t)34) : ((equal(v_n, SL_BYTES("mapping_error")) || equal(v_n, SL_BYTES("mapping_bytes"))) ? ((size_t)0) : ((equal(v_n, SL_BYTES("monotonic_ms")) || equal(v_n, SL_BYTES("unix_seconds"))) ? ((size_t)16) : (((equal(v_n, SL_BYTES("scan_tree")) || equal(v_n, SL_BYTES("scan_tree_limited"))) || equal(v_n, SL_BYTES("scan_tree_rules"))) ? ((size_t)70) : (sl_parallel_fold(v_n) ? sl_fold_effects(v_n) : (((((((((((((equal(v_n, SL_BYTES("word_map")) || equal(v_n, SL_BYTES("words"))) || equal(v_n, SL_BYTES("strings"))) || equal(v_n, SL_BYTES("buffer"))) || equal(v_n, SL_BYTES("number_text"))) || equal(v_n, SL_BYTES("join_bytes"))) || equal(v_n, SL_BYTES("error_text"))) || equal(v_n, SL_BYTES("regex_compile"))) || equal(v_n, SL_BYTES("pcre_compile"))) || equal(v_n, SL_BYTES("regex_error"))) || equal(v_n, SL_BYTES("pcre_error"))) || equal(v_n, SL_BYTES("pcre_bytes_error"))) || equal(v_n, SL_BYTES("pcre_bytes_compile"))) ? ((size_t)260) : (equal(v_n, SL_BYTES("unpack")) ? ((size_t)4) : (((((((equal(v_n, SL_BYTES("buf_bytes")) || equal(v_n, SL_BYTES("buf_take_bytes"))) || equal(v_n, SL_BYTES("map_add"))) || equal(v_n, SL_BYTES("map_put"))) || equal(v_n, SL_BYTES("buf_push"))) || equal(v_n, SL_BYTES("buf_append"))) || equal(v_n, SL_BYTES("word_push"))) ? ((size_t)292) : (((equal(v_n, SL_BYTES("text_set")) || equal(v_n, SL_BYTES("text_get"))) || equal(v_n, SL_BYTES("text_append"))) ? ((size_t)292) : (equal(v_n, SL_BYTES("text_length")) ? ((size_t)288) : (equal(v_n, SL_BYTES("buf_write")) ? ((size_t)289) : ((((sl_starts_with(v_n, ((size_t)0), SL_BYTES("tree_")) || sl_starts_with(v_n, ((size_t)0), SL_BYTES("map_"))) || sl_starts_with(v_n, ((size_t)0), SL_BYTES("word_"))) || sl_starts_with(v_n, ((size_t)0), SL_BYTES("buf_"))) ? ((size_t)288) : ((equal(v_n, SL_BYTES("glob_test")) || equal(v_n, SL_BYTES("pcre_available"))) ? ((size_t)256) : ((equal(v_n, SL_BYTES("real_text")) || equal(v_n, SL_BYTES("real_format"))) ? ((size_t)260) : (((((((((((((((equal(v_n, SL_BYTES("real")) || equal(v_n, SL_BYTES("real_uint"))) || equal(v_n, SL_BYTES("real_fits"))) || equal(v_n, SL_BYTES("real_finite"))) || equal(v_n, SL_BYTES("real_trunc"))) || equal(v_n, SL_BYTES("real_pow"))) || equal(v_n, SL_BYTES("real_rem"))) || equal(v_n, SL_BYTES("real_lo"))) || equal(v_n, SL_BYTES("real_hi"))) || equal(v_n, SL_BYTES("real_bits"))) || equal(v_n, SL_BYTES("real_end"))) || equal(v_n, SL_BYTES("parse_real"))) || equal(v_n, SL_BYTES("is_ascii"))) || equal(v_n, SL_BYTES("find_non_ascii"))) || equal(v_n, SL_BYTES("find_ascii_fold"))) ? ((size_t)0) : ((((((((((((((((((((((((((equal(v_n, SL_BYTES("contains")) || equal(v_n, SL_BYTES("starts_with"))) || equal(v_n, SL_BYTES("widen"))) || equal(v_n, SL_BYTES("mul"))) || equal(v_n, SL_BYTES("div"))) || equal(v_n, SL_BYTES("rem"))) || equal(v_n, SL_BYTES("utf8_error"))) || equal(v_n, SL_BYTES("narrow"))) || equal(v_n, SL_BYTES("find_byte"))) || equal(v_n, SL_BYTES("rfind_byte"))) || equal(v_n, SL_BYTES("find_bytes"))) || equal(v_n, SL_BYTES("count_byte"))) || equal(v_n, SL_BYTES("find_any"))) || equal(v_n, SL_BYTES("skip_any"))) || equal(v_n, SL_BYTES("skip_range"))) || equal(v_n, SL_BYTES("find_control"))) || equal(v_n, SL_BYTES("ascii_eq"))) || equal(v_n, SL_BYTES("compare_bytes"))) || equal(v_n, SL_BYTES("parse_num"))) || equal(v_n, SL_BYTES("regex_test"))) || equal(v_n, SL_BYTES("regex_start"))) || equal(v_n, SL_BYTES("regex_end"))) || equal(v_n, SL_BYTES("regex_capture_start"))) || equal(v_n, SL_BYTES("regex_capture_end"))) || equal(v_n, SL_BYTES("regex_found"))) || equal(v_n, SL_BYTES("usize_max"))) ? ((size_t)0) : ((size_t)511))))))))))))))))))))))))))))))))))));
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
} else {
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
size_t t_52;
Bytes t_288;
Bytes t_296;
Bytes t_305;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if (sl_same_kind(v_k, sl_KCall())) {
{
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
Bytes v_n = sl_text(v_self, v_site);
(void)v_n;
if ((sl_parallel_fold(v_n) || (((t_42 = sl_number_of(v_self, v_site), (t_42==((size_t)0))) && (t_52 = sl_type_id(v_self, sl_return_type(v_self, v_n)), (t_52==((size_t)0)))) && (((((((((((((((((((((((((((equal(v_n, SL_BYTES("read_file")) || equal(v_n, SL_BYTES("read_into"))) || equal(v_n, SL_BYTES("read_prefix"))) || equal(v_n, SL_BYTES("map_file"))) || equal(v_n, SL_BYTES("working_dir"))) || equal(v_n, SL_BYTES("scan_tree"))) || equal(v_n, SL_BYTES("scan_tree_limited"))) || equal(v_n, SL_BYTES("scan_tree_rules"))) || equal(v_n, SL_BYTES("unpack"))) || equal(v_n, SL_BYTES("pcre_compile"))) || equal(v_n, SL_BYTES("pcre_error"))) || equal(v_n, SL_BYTES("pcre_bytes_compile"))) || equal(v_n, SL_BYTES("pcre_bytes_error"))) || equal(v_n, SL_BYTES("stat_path"))) || equal(v_n, SL_BYTES("try_mapping"))) || equal(v_n, SL_BYTES("mapping_error"))) || equal(v_n, SL_BYTES("mapping_bytes"))) || equal(v_n, SL_BYTES("real_path"))) || equal(v_n, SL_BYTES("open_input"))) || equal(v_n, SL_BYTES("input_reopen"))) || equal(v_n, SL_BYTES("input_error"))) || equal(v_n, SL_BYTES("input_chunk"))) || equal(v_n, SL_BYTES("input_close"))) || equal(v_n, SL_BYTES("stdin_is_pipe"))) || equal(v_n, SL_BYTES("stdout_is_tty"))) || equal(v_n, SL_BYTES("env_value"))) || equal(v_n, SL_BYTES("pcre_available"))) || sl_starts_with(v_n, ((size_t)0), SL_BYTES("tree_")))))) {
sl_unavailable(v_self, v_site);
} else {
}
}
} else {
if (sl_same_kind(v_k, sl_KEffects())) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_label = sl_child(v_self, v_id, v_i);
(void)v_label;
if ((((t_288 = sl_text(v_self, v_label), equal(t_288, SL_BYTES("fs"))) || (t_296 = sl_text(v_self, v_label), equal(t_296, SL_BYTES("env")))) || (t_305 = sl_text(v_self, v_label), equal(t_305, SL_BYTES("parallel"))))) {
sl_unavailable(v_self, v_label);
} else {
}
}}
}
} else {
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
sl_check_wasm(v_self, sl_child(v_self, v_id, v_i));
}}
}
}
static void sl_connect_calls(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_26;
{
if (sl_is_kind(v_self, v_id, sl_KCall())) {
{
size_t v_name = sl_child(v_self, v_id, ((size_t)0));
(void)v_name;
if (((((t_26 = sl_number_of(v_self, v_name), (t_26==((size_t)0))) && (!sl_is_fact(v_self, v_name, sl_ResultCall()))) && (!sl_is_fact(v_self, v_name, sl_GenericCase()))) && (!sl_is_fact(v_self, v_name, sl_VectorCall())))) {
{
{
ty_0G0 t_79 = sl_function_id(v_self, sl_text(v_self, v_name));
switch (t_79.tag) {
case 2: {
ty_NodeId v_node = t_79.data.p_Some;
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
} else {
}
}
} else {
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
sl_connect_calls(v_self, sl_child(v_self, v_id, v_i));
}}
}
}
static size_t sl_call_effects(const Compiler * v_self, size_t v_name) {
(void)v_self;
(void)v_name;
size_t t_63;
size_t t_79;
size_t v_target = sl_number_of(v_self, v_name);
(void)v_target;
return ((sl_is_fact(v_self, v_name, sl_ResultCall()) || sl_is_fact(v_self, v_name, sl_GenericCase())) ? ((size_t)0) : (sl_is_fact(v_self, v_name, sl_VectorCall()) ? ((size_t)4) : ((v_target==((size_t)0)) ? sl_builtin_effects(v_self, sl_text(v_self, v_name)) : (sl_is_kind(v_self, v_target, sl_KCallback()) ? (t_63 = sl_number_of(v_self, sl_child(v_self, v_target, ((size_t)3))), add(t_63, ((size_t)256))) : (sl_parallel_fold(sl_text(v_self, v_name)) ? (t_79 = sl_fold_effects(sl_text(v_self, v_name)), sl_merge_effects(t_79, sl_number_of(v_self, v_target))) : sl_number_of(v_self, v_target))))));
}
static size_t sl_required_effects(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t v_bits = (sl_is_kind(v_self, v_id, sl_KCall()) ? sl_call_effects(v_self, sl_child(v_self, v_id, ((size_t)0))) : (sl_is_kind(v_self, v_id, sl_KMethod()) ? sl_method_effects(v_self, v_id) : (sl_is_kind(v_self, v_id, sl_KScratch()) ? ((size_t)260) : ((size_t)0))));
(void)v_bits;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
v_bits = sl_merge_effects(v_bits, sl_required_effects(v_self, sl_child(v_self, v_id, v_i)));
}}
return v_bits;
}
static size_t sl_effect_target(const Compiler * v_self, size_t v_name, size_t v_bit) {
(void)v_self;
(void)v_name;
(void)v_bit;
size_t t_41;
size_t v_target = sl_number_of(v_self, v_name);
(void)v_target;
return ((((v_target==((size_t)0)) || sl_is_kind(v_self, v_target, sl_KCallback())) || (sl_parallel_fold(sl_text(v_self, v_name)) && (t_41 = sl_fold_effects(sl_text(v_self, v_name)), sl_has_effect(t_41, v_bit)))) ? ((size_t)0) : v_target);
}
static size_t sl_find_effect(const Compiler * v_self, size_t v_id, size_t v_bit) {
(void)v_self;
(void)v_id;
(void)v_bit;
size_t t_40;
size_t t_70;
size_t t_82;
size_t t_100;
size_t t_140;
size_t v_site = (((v_bit==((size_t)4)) && sl_is_kind(v_self, v_id, sl_KScratch())) ? v_id : ((size_t)0));
(void)v_site;
if ((sl_is_kind(v_self, v_id, sl_KMethod()) && (t_40 = sl_method_effects(v_self, v_id), sl_has_effect(t_40, v_bit)))) {
{
v_site = sl_child(v_self, v_id, ((size_t)1));
}
} else {
}
if ((sl_is_kind(v_self, v_id, sl_KCall()) && (t_70 = sl_call_effects(v_self, sl_child(v_self, v_id, ((size_t)0))), sl_has_effect(t_70, v_bit)))) {
{
size_t v_target = (t_82 = sl_child(v_self, v_id, ((size_t)0)), sl_effect_target(v_self, t_82, v_bit));
(void)v_target;
if (((v_target==((size_t)0)) || (t_100 = sl_number_of(v_self, sl_child(v_self, v_target, ((size_t)1))), (t_100!=((size_t)0))))) {
{
v_site = sl_child(v_self, v_id, ((size_t)0));
}
} else {
}
}
} else {
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
if (v_site==((size_t)0)) {
{
v_site = (t_140 = sl_child(v_self, v_id, v_i), sl_find_effect(v_self, t_140, v_bit));
}
} else {
}
}}
return v_site;
}
static void sl_trace_effect(Compiler * v_self, size_t v_d, size_t v_bit) {
(void)v_self;
(void)v_d;
(void)v_bit;
size_t t_33;
size_t t_69;
size_t t_79;
size_t t_96;
size_t t_109;
Bytes t_121;
size_t t_129;
size_t t_180;
size_t t_176;
{
size_t v_program = sl_root(v_self);
(void)v_program;
size_t v_remaining = sl_arity(v_self, v_program);
(void)v_remaining;
while (((v_remaining>((size_t)0)) && (t_33 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)1))), (t_33==((size_t)0))))) {
size_t before = v_remaining;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_program, v_i);
(void)v_f;
if (((sl_is_kind(v_self, v_f, sl_KFunction()) && (t_69 = sl_number_of(v_self, sl_child(v_self, v_f, ((size_t)1))), (t_69==((size_t)0)))) && (t_79 = sl_number_of(v_self, v_f), sl_has_effect(t_79, v_bit)))) {
{
size_t v_params = sl_child(v_self, v_f, ((size_t)1));
(void)v_params;
bool v_row = ((t_96 = sl_arity(v_self, v_f), (t_96==((size_t)5))) && (t_109 = sl_number_of(v_self, sl_child(v_self, v_f, ((size_t)3))), sl_has_effect(t_109, v_bit)));
(void)v_row;
bool v_input = (((t_121 = sl_spelling(v_self, v_f, ((size_t)0)), equal(t_121, SL_BYTES("main"))) && (t_129 = sl_arity(v_self, v_params), (t_129>((size_t)0)))) && sl_has_effect(((size_t)5), v_bit));
(void)v_input;
if (((v_row || v_input) || ((v_bit==((size_t)32)) && sl_writes_slots(v_self, v_f)))) {
sl_note_number(v_self, v_params, v_f);
} else {
sl_note_number(v_self, v_params, (t_180 = sl_child(v_self, v_f, (t_176 = sl_arity(v_self, v_f), sub(t_176, ((size_t)1)))), sl_find_effect(v_self, t_180, v_bit)));
}
}
} else {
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
v_cursor = sl_effect_target(v_self, v_site, v_bit);
if ((sl_parallel_fold(sl_text(v_self, v_site)) && (v_cursor!=((size_t)0)))) {
sl_via(v_self, sl_spelling(v_self, v_cursor, ((size_t)0)));
} else {
}
}
}
v_remaining = sub(v_remaining, ((size_t)1));
require(v_remaining < before, "loop measure did not decrease");
}
}
}
static void sl_enforce_effects(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_18;
ty_Span t_117;
Bytes t_125;
size_t t_155;
bool t_166;
size_t t_180;
bool t_191;
size_t t_205;
bool t_220;
size_t t_216;
{
size_t v_actual = sl_number_of(v_self, v_d);
(void)v_actual;
if (t_18 = sl_arity(v_self, v_d), (t_18==((size_t)5))) {
{
size_t v_declared = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)3)));
(void)v_declared;
size_t v_bit = ((size_t)1);
(void)v_bit;
{
size_t v_i = ((size_t)0);
size_t stop = ((size_t)8);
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
(t_117 = sl_source_span(v_self, sl_NodeId(v_name)), t_125 = sl_effect_name(v_bit), sl_report(v_self, t_117, SL_BYTES("missing_effect"), SL_BYTES("missing effect"), t_125, SL_BYTES("undeclared"), v_source, ((size_t)0)));
}
} else {
}
v_bit = sl_mul(v_bit, ((size_t)2));
}}
}
} else {
}
if (t_155 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_155==((size_t)2))) {
{
(t_166 = (v_actual==((size_t)0)), sl_need(v_self, t_166, v_d, SL_BYTES("scan_tree_if requires a pure visitor")));
}
} else {
if (t_180 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_180==((size_t)4))) {
{
(t_191 = (v_actual==((size_t)0)), sl_need(v_self, t_191, v_d, SL_BYTES("probe_files requires a pure predicate")));
}
} else {
if (t_205 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_205!=((size_t)0))) {
{
(t_220 = (t_216 = sl_merge_effects(v_actual, ((size_t)37)), (t_216==((size_t)37))), sl_need(v_self, t_220, v_d, SL_BYTES("unsupported operation in parallel visitor")));
}
} else {
}
}
}
}
}
static void sl_check_effects(Compiler * v_self, size_t v_program) {
(void)v_self;
(void)v_program;
size_t t_54;
size_t t_63;
size_t t_105;
size_t t_119;
Bytes t_163;
size_t t_175;
size_t t_188;
size_t t_214;
size_t t_271;
bool t_312;
size_t t_350;
{
bool v_requested = (sl_wasm_mode(v_self) || sl_index_mode(v_self));
(void)v_requested;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KCallback())) {
{
v_requested = true;
}
} else {
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
sl_connect_calls(v_self, sl_child(v_self, v_d, (t_54 = sl_arity(v_self, v_d), sub(t_54, ((size_t)1)))));
if (t_63 = sl_arity(v_self, v_d), (t_63==((size_t)5))) {
{
size_t v_row = sl_child(v_self, v_d, ((size_t)3));
(void)v_row;
sl_register_effects(v_self, v_row);
sl_note_number(v_self, v_d, sl_number_of(v_self, v_row));
v_requested = true;
}
} else {
}
if (sl_writes_slots(v_self, v_d)) {
sl_note_number(v_self, v_d, (t_105 = sl_number_of(v_self, v_d), sl_merge_effects(t_105, ((size_t)32))));
} else {
}
if (t_119 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_119!=((size_t)0))) {
{
v_requested = true;
}
} else {
}
}
} else {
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
if (((t_163 = sl_spelling(v_self, v_d, ((size_t)0)), equal(t_163, SL_BYTES("main"))) && (t_175 = sl_arity(v_self, sl_child(v_self, v_d, ((size_t)1))), (t_175>((size_t)0))))) {
sl_note_number(v_self, v_d, (t_188 = sl_number_of(v_self, v_d), sl_merge_effects(t_188, ((size_t)5))));
} else {
}
}
} else {
}
}}
if (sl_wasm_mode(v_self)) {
sl_check_wasm(v_self, v_program);
} else {
}
bool v_changed = true;
(void)v_changed;
size_t v_remaining = (t_214 = sl_arity(v_self, v_program), add(t_214, ((size_t)1)));
(void)v_remaining;
while ((v_changed && (v_remaining>((size_t)0)))) {
size_t before = v_remaining;
v_changed = false;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
size_t v_prev = sl_number_of(v_self, v_d);
(void)v_prev;
size_t v_bits = sl_merge_effects(v_prev, sl_required_effects(v_self, sl_child(v_self, v_d, (t_271 = sl_arity(v_self, v_d), sub(t_271, ((size_t)1))))));
(void)v_bits;
if (v_prev!=v_bits) {
{
v_changed = true;
sl_note_number(v_self, v_d, v_bits);
}
} else {
}
}
} else {
}
}}
v_remaining = sub(v_remaining, ((size_t)1));
require(v_remaining < before, "loop measure did not decrease");
}
(t_312 = (!v_changed), sl_need(v_self, t_312, v_program, SL_BYTES("effect inference did not converge")));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
sl_enforce_effects(v_self, v_d);
sl_check_providers(v_self, sl_child(v_self, v_d, (t_350 = sl_arity(v_self, v_d), sub(t_350, ((size_t)1)))));
}
} else {
}
}}
}
} else {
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
require(sub(v_s.len, v_i) < before, "loop measure did not decrease");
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
(t_30 = sl_div(v_n, v_base), sl_digits(v_self, t_30, v_base, ((v_width>((size_t)1)) ? sub(v_width, ((size_t)1)) : ((size_t)1))));
} else {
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
static bool sl_needs_temp(const Compiler * v_self, size_t v_id, size_t v_i) {
(void)v_self;
(void)v_id;
(void)v_i;
size_t t_57;
size_t t_173;
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
bool v_left = ((v_i==((size_t)0)) && (((sl_same_kind(v_k, sl_KAdd()) || sl_same_kind(v_k, sl_KSub())) || sl_same_kind(v_k, sl_KBinary())) || sl_same_kind(v_k, sl_KCompare())));
(void)v_left;
bool v_arg = ((t_57 = add(v_i, ((size_t)1)), (t_57<sl_arity(v_self, v_id))) && (((v_i>((size_t)0)) && (sl_same_kind(v_k, sl_KCall()) || sl_same_kind(v_k, sl_KSlice()))) || ((v_i>((size_t)1)) && sl_same_kind(v_k, sl_KMethod()))));
(void)v_arg;
bool v_bound = (((v_i==((size_t)1)) && sl_same_kind(v_k, sl_KRangeLoop())) && sl_needs_steps(v_self, sl_child(v_self, v_id, ((size_t)2))));
(void)v_bound;
ty_NodeKind v_t = sl_node_kind(v_self, sl_child(v_self, v_id, v_i));
(void)v_t;
return ((((((((((v_left || v_arg) || v_bound) && (!sl_same_kind(v_t, sl_KVariable()))) && (!sl_same_kind(v_t, sl_KBorrowMut()))) && ((!sl_same_kind(v_t, sl_KLength())) || sl_owner(v_self, sl_inferred_type(v_self, (t_173 = sl_child(v_self, v_id, v_i), sl_child(v_self, t_173, ((size_t)0))))))) && (!sl_same_kind(v_t, sl_KNumber()))) && (!sl_same_kind(v_t, sl_KReal()))) && (!sl_same_kind(v_t, sl_KString()))) && (!sl_same_kind(v_t, sl_KYes()))) && (!sl_same_kind(v_t, sl_KNo())));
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
sl_write(v_self, SL_BYTES("("));
} else {
}
v_saved = true;
sl_temp(v_self, v_n);
sl_write(v_self, SL_BYTES(" = "));
sl_lower(v_self, v_n, false);
sl_write(v_self, SL_BYTES(", "));
}
}
}
} else {
}
if (v_declare_only) {
sl_lower(v_self, v_n, true);
} else {
}
}}
if ((!v_declare_only)) {
{
sl_write_expr(v_self, v_id);
if (v_saved) {
sl_write(v_self, SL_BYTES(")"));
} else {
}
}
} else {
}
}
}
static void sl_operand(Compiler * v_self, size_t v_id, size_t v_i) {
(void)v_self;
(void)v_id;
(void)v_i;
Bytes t_56;
{
size_t v_n = sl_child(v_self, v_id, v_i);
(void)v_n;
ty_NodeKind v_k = sl_node_kind(v_self, v_n);
(void)v_k;
ty_Type v_t = sl_inferred_type(v_self, v_n);
(void)v_t;
if (((((v_i==((size_t)0)) && sl_is_kind(v_self, v_id, sl_KMethod())) && (!sl_same_kind(v_k, sl_KBorrowMut()))) && (t_56 = sl_spelling(v_self, v_id, ((size_t)1)), !equal(t_56, SL_BYTES("view"))))) {
sl_write(v_self, SL_BYTES("&"));
} else {
}
if (((sl_same_kind(v_k, sl_KName()) || sl_same_kind(v_k, sl_KCmp())) || sl_same_kind(v_k, sl_KTypeApply()))) {
{
Bytes v_spelling = sl_text(v_self, v_n);
(void)v_spelling;
sl_write(v_self, v_spelling);
}
} else {
if ((sl_same_type(v_t, sl_TUnknown()) || sl_same_type(v_t, sl_TUnit()))) {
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
static void sl_render(Compiler * v_self, size_t v_id, Bytes v_fmt) {
(void)v_self;
(void)v_id;
(void)v_fmt;
ty_Type t_149;
size_t t_206;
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
size_t v_first = (sl_same_kind(v_k, sl_KBlock()) ? ((size_t)0) : (sl_same_kind(v_k, sl_KRangeLoop()) ? ((size_t)3) : (sl_same_kind(v_k, sl_KLoop()) ? ((size_t)2) : ((size_t)1))));
(void)v_first;
sl_sequence(v_self, v_id, v_first, sl_arity(v_self, v_id));
}
} else {
if (equal(v_key, SL_BYTES("\077"))) {
{
size_t v_test = sl_child(v_self, v_id, ((size_t)0));
(void)v_test;
if (((sl_is_kind(v_self, v_test, sl_KCompare()) && (!(t_149 = sl_inferred_type(v_self, sl_child(v_self, v_test, ((size_t)0))), sl_same_type(t_149, sl_TBytes())))) && (!sl_needs_steps(v_self, v_test)))) {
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
if (equal(v_key, SL_BYTES("i"))) {
sl_temp(v_self, v_id);
} else {
sl_operand(v_self, v_id, (t_206 = sl_widen(at(v_fmt, v_i)), sub(t_206, ((size_t)48))));
}
}
}
}
v_start = add(v_i, ((size_t)1));
}
} else {
}
v_i = add(v_i, ((size_t)1));
require(sub(v_fmt.len, v_i) < before, "loop measure did not decrease");
}
sl_write(v_self, slice(v_fmt, v_start, v_i));
}
}
static Bytes sl_operation(const Compiler * v_self, size_t v_id, ty_NodeKind v_k) {
(void)v_self;
(void)v_id;
(void)v_k;
ty_Type t_56;
Bytes v_op = sl_text(v_self, sl_child(v_self, v_id, ((size_t)1)));
(void)v_op;
return (sl_same_kind(v_k, sl_KBinary()) ? (equal(v_op, SL_BYTES("*")) ? SL_BYTES("sl_mul($0, $2)") : (equal(v_op, SL_BYTES("/")) ? SL_BYTES("sl_div($0, $2)") : SL_BYTES("sl_rem($0, $2)"))) : ((!(t_56 = sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0))), sl_same_type(t_56, sl_TBytes()))) ? SL_BYTES("($0$1$2)") : (equal(v_op, SL_BYTES("==")) ? SL_BYTES("equal($0, $2)") : SL_BYTES("!equal($0, $2)"))));
}
static bool sl_arithmetic_op(ty_NodeKind v_k) {
(void)v_k;
return (((sl_same_kind(v_k, sl_KAdd()) || sl_same_kind(v_k, sl_KSub())) || sl_same_kind(v_k, sl_KBinary())) || sl_same_kind(v_k, sl_KMinus()));
}
static Bytes sl_real_expr(const Compiler * v_self, size_t v_id, ty_NodeKind v_k) {
(void)v_self;
(void)v_id;
(void)v_k;
Bytes t_41;
return (sl_same_kind(v_k, sl_KAdd()) ? SL_BYTES("(($0)+($1))") : (sl_same_kind(v_k, sl_KSub()) ? SL_BYTES("(($0)-($1))") : (sl_same_kind(v_k, sl_KMinus()) ? SL_BYTES("(-($0))") : ((t_41 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_41, SL_BYTES("*"))) ? SL_BYTES("(($0)*($2))") : SL_BYTES("slop_real_div($0, $2)")))));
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
if ((t_14 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_14, SL_BYTES("move")))) {
sl_emit_move(v_self, v_id);
} else {
if ((t_29 = sl_child(v_self, v_id, ((size_t)0)), sl_is_fact(v_self, t_29, sl_VectorCall()))) {
sl_write(v_self, SL_BYTES("((SlopVec){0})"));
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
sl_render(v_self, v_id, SL_BYTES("v_$0($*)"));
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
ty_Type t_23;
ty_Type t_33;
size_t t_101;
size_t t_115;
size_t t_132;
size_t t_212;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if ((sl_arithmetic_op(v_k) && (!(t_23 = sl_inferred_type(v_self, v_id), sl_same_type(t_23, sl_TUsize()))))) {
{
if ((t_33 = sl_inferred_type(v_self, v_id), sl_same_type(t_33, sl_TF64()))) {
sl_render(v_self, v_id, sl_real_expr(v_self, v_id, v_k));
} else {
sl_emit_integer_op(v_self, v_id);
}
}
} else {
{
ty_NodeKind t_677 = v_k;
switch (t_677.tag) {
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
if ((t_101 = sl_child(v_self, v_id, ((size_t)0)), sl_is_fact(v_self, t_101, sl_GenericCase()))) {
sl_emit_generic_case(v_self, v_id);
} else {
if ((t_115 = sl_child(v_self, v_id, ((size_t)0)), sl_is_fact(v_self, t_115, sl_EmptyConstructor()))) {
sl_render(v_self, v_id, SL_BYTES("sl_$0()"));
} else {
if (t_132 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), (t_132!=((size_t)0))) {
sl_render(v_self, v_id, SL_BYTES("sl_$0"));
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
sl_render(v_self, v_id, ((t_212 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), (t_212==((size_t)1))) ? SL_BYTES("SL_AT_PROVEN(v_$0, $1)") : SL_BYTES("at(v_$0, $1)")));
}
break;
}
case 59: {
sl_render(v_self, v_id, SL_BYTES("slice(v_$0, $1, $2)"));
break;
}
case 61: {
sl_render(v_self, v_id, sl_field_format(v_self, v_id, false));
break;
}
case 60: {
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
sl_render(v_self, v_id, sl_operation(v_self, v_id, v_k));
break;
}
case 73: {
sl_render(v_self, v_id, sl_operation(v_self, v_id, v_k));
break;
}
case 1: {
sl_bad_emit(v_self, v_id);
break;
}
case 2: {
sl_bad_emit(v_self, v_id);
break;
}
case 3: {
sl_bad_emit(v_self, v_id);
break;
}
case 4: {
sl_bad_emit(v_self, v_id);
break;
}
case 5: {
sl_bad_emit(v_self, v_id);
break;
}
case 6: {
sl_bad_emit(v_self, v_id);
break;
}
case 7: {
sl_bad_emit(v_self, v_id);
break;
}
case 8: {
sl_bad_emit(v_self, v_id);
break;
}
case 9: {
sl_bad_emit(v_self, v_id);
break;
}
case 10: {
sl_bad_emit(v_self, v_id);
break;
}
case 11: {
sl_bad_emit(v_self, v_id);
break;
}
case 12: {
sl_bad_emit(v_self, v_id);
break;
}
case 13: {
sl_bad_emit(v_self, v_id);
break;
}
case 14: {
sl_bad_emit(v_self, v_id);
break;
}
case 15: {
sl_bad_emit(v_self, v_id);
break;
}
case 16: {
sl_bad_emit(v_self, v_id);
break;
}
case 17: {
sl_bad_emit(v_self, v_id);
break;
}
case 18: {
sl_bad_emit(v_self, v_id);
break;
}
case 19: {
sl_bad_emit(v_self, v_id);
break;
}
case 20: {
sl_bad_emit(v_self, v_id);
break;
}
case 21: {
sl_bad_emit(v_self, v_id);
break;
}
case 22: {
sl_bad_emit(v_self, v_id);
break;
}
case 23: {
sl_bad_emit(v_self, v_id);
break;
}
case 24: {
sl_bad_emit(v_self, v_id);
break;
}
case 25: {
sl_bad_emit(v_self, v_id);
break;
}
case 26: {
sl_bad_emit(v_self, v_id);
break;
}
case 27: {
sl_bad_emit(v_self, v_id);
break;
}
case 28: {
sl_bad_emit(v_self, v_id);
break;
}
case 29: {
sl_bad_emit(v_self, v_id);
break;
}
case 30: {
sl_bad_emit(v_self, v_id);
break;
}
case 31: {
sl_bad_emit(v_self, v_id);
break;
}
case 32: {
sl_bad_emit(v_self, v_id);
break;
}
case 33: {
sl_bad_emit(v_self, v_id);
break;
}
case 34: {
sl_bad_emit(v_self, v_id);
break;
}
case 35: {
sl_bad_emit(v_self, v_id);
break;
}
case 36: {
sl_bad_emit(v_self, v_id);
break;
}
case 37: {
sl_bad_emit(v_self, v_id);
break;
}
case 38: {
sl_bad_emit(v_self, v_id);
break;
}
case 39: {
sl_bad_emit(v_self, v_id);
break;
}
case 40: {
sl_bad_emit(v_self, v_id);
break;
}
case 41: {
sl_bad_emit(v_self, v_id);
break;
}
case 42: {
sl_bad_emit(v_self, v_id);
break;
}
case 43: {
sl_bad_emit(v_self, v_id);
break;
}
case 44: {
sl_bad_emit(v_self, v_id);
break;
}
case 45: {
sl_bad_emit(v_self, v_id);
break;
}
case 47: {
sl_bad_emit(v_self, v_id);
break;
}
case 48: {
sl_bad_emit(v_self, v_id);
break;
}
case 49: {
sl_bad_emit(v_self, v_id);
break;
}
case 50: {
sl_bad_emit(v_self, v_id);
break;
}
case 66: {
sl_bad_emit(v_self, v_id);
break;
}
case 68: {
sl_bad_emit(v_self, v_id);
break;
}
case 75: {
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
{
bool v_call = sl_is_kind(v_self, v_id, sl_KCall());
(void)v_call;
bool v_loop = (sl_is_kind(v_self, v_id, sl_KLoop()) || sl_is_kind(v_self, v_id, sl_KRangeLoop()));
(void)v_loop;
size_t v_base = sl_local_count(v_self);
(void)v_base;
if (v_loop) {
sl_bind_local(v_self, SL_BYTES(""), sl_TUnknown(), false);
} else {
}
bool v_receiver = (v_call && sl_uses_receiver(v_self, v_id));
(void)v_receiver;
if (v_receiver) {
sl_write(v_self, SL_BYTES("v_self"));
} else {
}
{
size_t v_i = v_first;
size_t stop = v_stop;
for (; v_i < stop; ++v_i) {
if (v_call) {
{
if (((v_i>v_first) || v_receiver)) {
sl_write(v_self, SL_BYTES(", "));
} else {
}
sl_operand(v_self, v_id, v_i);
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
} else {
}
}
}
static void sl_write_stmt(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_162;
size_t t_198;
Bytes t_276;
ty_Type t_280;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if ((sl_same_kind(v_k, sl_KAssign()) || sl_is_binding(v_k))) {
sl_prepare(v_self, sl_initializer(v_self, v_id));
} else {
if ((sl_same_kind(v_k, sl_KBranch()) || sl_same_kind(v_k, sl_KMatch()))) {
sl_prepare(v_self, sl_child(v_self, v_id, ((size_t)0)));
} else {
if (sl_same_kind(v_k, sl_KRangeLoop())) {
{
sl_prepare_operand(v_self, v_id, ((size_t)1));
sl_prepare_operand(v_self, v_id, ((size_t)2));
}
} else {
}
}
}
if (sl_same_kind(v_k, sl_KMatch())) {
sl_emit_match(v_self, v_id, sl_TUnit());
} else {
if ((sl_same_kind(v_k, sl_KBlock()) || sl_same_kind(v_k, sl_KScratch()))) {
sl_emit_scoped_block(v_self, v_id);
} else {
if (sl_same_kind(v_k, sl_KBranch())) {
sl_render(v_self, v_id, SL_BYTES("if $\077 {\n$1} else {\n$2}\n"));
} else {
if ((sl_same_kind(v_k, sl_KRangeLoop()) || sl_same_kind(v_k, sl_KLoop()))) {
sl_emit_loop(v_self, v_id, sl_same_kind(v_k, sl_KRangeLoop()));
} else {
if ((sl_same_kind(v_k, sl_KContinue()) || sl_same_kind(v_k, sl_KBreak()))) {
{
sl_drop_to(v_self, ((size_t)0), true);
(t_162 = sl_number_of(v_self, v_id), sl_render(v_self, t_162, (sl_same_kind(v_k, sl_KContinue()) ? SL_BYTES("goto next_$i;\n") : SL_BYTES("goto done_$i;\n"))));
}
} else {
if (sl_same_kind(v_k, sl_KReturn())) {
{
ty_Type v_result = sl_inferred_type(v_self, v_id);
(void)v_result;
sl_write(v_self, SL_BYTES("{\n"));
(t_198 = sl_child(v_self, v_id, ((size_t)0)), sl_function_body(v_self, t_198, v_result));
if (sl_same_type(v_result, sl_TUnit())) {
{
sl_drop_to(v_self, ((size_t)0), false);
sl_write(v_self, SL_BYTES("goto slop_exit;\n"));
}
} else {
}
sl_write(v_self, SL_BYTES("}\n"));
}
} else {
if (sl_same_kind(v_k, sl_KAssign())) {
sl_render(v_self, v_id, SL_BYTES("v_$0 = $1;\n"));
} else {
if (sl_same_kind(v_k, sl_KStore())) {
sl_emit_store(v_self, v_id);
} else {
if (sl_is_binding(v_k)) {
{
sl_render(v_self, v_id, (sl_typed_binding(v_k) ? SL_BYTES("$T v_$0 = $2;\n") : SL_BYTES("$T v_$0 = $1;\n")));
if (sl_owner(v_self, sl_inferred_type(v_self, v_id))) {
(t_276 = sl_spelling(v_self, v_id, ((size_t)0)), t_280 = sl_inferred_type(v_self, v_id), sl_bind_local(v_self, t_276, t_280, false));
} else {
}
if (((!sl_compiler_mode(v_self)) || sl_hosted(v_self))) {
sl_render(v_self, v_id, SL_BYTES("(void)v_$0;\n"));
} else {
}
}
} else {
if ((sl_same_kind(v_k, sl_KTry()) || ((sl_same_kind(v_k, sl_KCall()) || sl_same_kind(v_k, sl_KMethod())) && sl_needs_steps(v_self, v_id)))) {
sl_prepare(v_self, v_id);
} else {
if ((sl_same_kind(v_k, sl_KCall()) || sl_same_kind(v_k, sl_KMethod()))) {
{
sl_lower(v_self, v_id, false);
sl_write(v_self, SL_BYTES(";\n"));
}
} else {
if (sl_same_kind(v_k, sl_KUnit())) {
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
static void sl_function_body(Compiler * v_self, size_t v_body, ty_Type v_result) {
(void)v_self;
(void)v_body;
(void)v_result;
size_t t_40;
size_t t_109;
size_t t_139;
if (sl_same_type(v_result, sl_TUnit())) {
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
sl_sequence(v_self, v_body, ((size_t)0), v_last);
} else {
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
if (t_109 = sl_local_count(v_self), (t_109==((size_t)0))) {
sl_write(v_self, SL_BYTES("return "));
} else {
{
sl_write_type(v_self, v_result);
sl_render(v_self, v_tail, SL_BYTES(" out_$i = "));
}
}
sl_prepared(v_self, v_tail);
sl_write(v_self, SL_BYTES(";\n"));
if (t_139 = sl_local_count(v_self), (t_139>((size_t)0))) {
{
sl_drop_to(v_self, ((size_t)0), false);
sl_render(v_self, v_tail, SL_BYTES("return out_$i;\n"));
}
} else {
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
bool t_188;
size_t t_202;
{
if ((!v_prototype)) {
sl_section(v_self, v_id);
} else {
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
sl_write(v_self, SL_BYTES("void"));
} else {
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
if (v_slot) {
(t_188 = (sl_owner(v_self, v_t) || sl_shareable(v_self, v_t, sl_type_id(v_self, v_t))), sl_need(v_self, t_188, v_g, SL_BYTES("mutable slot contains a shared resource")));
} else {
}
{
size_t v_j = ((size_t)0);
size_t stop = (t_202 = sl_arity(v_self, v_g), sub(t_202, ((size_t)1)));
for (; v_j < stop; ++v_j) {
Bytes v_arg = sl_text(v_self, sl_child(v_self, v_g, v_j));
(void)v_arg;
if ((sl_same_type(v_t, sl_TParserMut()) && ((!v_host) || (!sl_cursor_helper(sl_spelling(v_self, v_id, ((size_t)0))))))) {
{
v_cursor = v_arg;
}
} else {
}
if ((v_discard && v_slot)) {
{
sl_write_type(v_self, v_t);
sl_write(v_self, SL_BYTES(" v_"));
sl_write(v_self, v_arg);
sl_write(v_self, SL_BYTES(" = *slot_"));
}
} else {
if (v_discard) {
sl_write(v_self, SL_BYTES("(void)v_"));
} else {
{
if (((v_i>((size_t)0)) || (v_j>((size_t)0)))) {
sl_write(v_self, SL_BYTES(", "));
} else {
}
sl_write_type(v_self, v_t);
sl_write(v_self, (v_slot ? SL_BYTES(" *slot_") : SL_BYTES(" v_")));
}
}
}
sl_write(v_self, v_arg);
if (v_discard) {
sl_write(v_self, SL_BYTES(";\n"));
} else {
}
}}
}}
if ((!v_discard)) {
sl_write(v_self, (v_prototype ? SL_BYTES(");\n") : SL_BYTES(") {\n")));
} else {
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
} else {
}
sl_lower(v_self, v_body, true);
if (!equal(v_cursor, SL_BYTES(""))) {
{
sl_write(v_self, (v_host ? SL_BYTES("sl_enter(v_") : SL_BYTES("enter(v_")));
sl_write(v_self, v_cursor);
sl_write(v_self, SL_BYTES(");\n"));
}
} else {
}
sl_function_body(v_self, v_body, v_result);
if (((!v_compiler) && sl_same_type(v_result, sl_TUnit()))) {
{
if (sl_has_return(v_self, v_body)) {
sl_write(v_self, SL_BYTES("slop_exit: ;\n"));
} else {
}
sl_write_back(v_self, v_params);
}
} else {
}
if (!equal(v_cursor, SL_BYTES(""))) {
{
sl_write(v_self, (v_host ? SL_BYTES("sl_leave(v_") : SL_BYTES("--v_")));
sl_write(v_self, v_cursor);
sl_write(v_self, (v_host ? SL_BYTES(");\n") : SL_BYTES("->depth;\n")));
}
} else {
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
Bytes t_84;
Bytes t_97;
{
size_t v_file = sl_root(v_self);
(void)v_file;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
size_t v_id = sl_child(v_self, v_file, v_i);
(void)v_id;
if (sl_is_kind(v_self, v_id, sl_KTags())) {
{
if (((v_prototype && sl_compiler_mode(v_self)) && (v_i==((size_t)0)))) {
sl_emit_variants(v_self, v_id);
} else {
}
}
} else {
if (((sl_is_kind(v_self, v_id, sl_KRecord()) || sl_is_kind(v_self, v_id, sl_KTypeApply())) || sl_is_kind(v_self, v_id, sl_KCallback()))) {
} else {
if (((v_prototype && sl_compiler_mode(v_self)) && (t_84 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_84, SL_BYTES("next_token"))))) {
} else {
if (((!v_prototype) && (t_97 = sl_cached(v_self, v_id), !equal(t_97, SL_BYTES(""))))) {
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
}}
}
}
static void sl_emit_program(Compiler * v_self) {
(void)v_self;
size_t t_18;
ty_Type t_64;
size_t t_159;
ty_Type t_170;
{
bool v_compiler = sl_compiler_mode(v_self);
(void)v_compiler;
if (sl_wasm_mode(v_self)) {
{
sl_write(v_self, SL_BYTES("#define SLOP_WASM_TARGET 1\n"));
if ((t_18 = sl_root(v_self), sl_program_effect(v_self, t_18, ((size_t)16)))) {
sl_write(v_self, SL_BYTES("#define SLOP_USE_CLOCK 1\n"));
} else {
}
}
} else {
}
sl_write(v_self, SL_BYTES("#ifndef _GNU_SOURCE\n#define _GNU_SOURCE\n#endif\n#ifndef _FILE_OFFSET_BITS\n#define _FILE_OFFSET_BITS 64\n#endif\n"));
sl_write(v_self, SL_BYTES("#include \"runtime.h\"\n"));
if ((!v_compiler)) {
sl_write(v_self, SL_BYTES("#include \"integers.h\"\n"));
} else {
}
sl_write(v_self, SL_BYTES("#include \"system.h\"\n"));
if (sl_hosted(v_self)) {
sl_write(v_self, SL_BYTES("static Token sl_next_token(Bytes, size_t);\n"));
} else {
if (v_compiler) {
{
if ((!(t_64 = sl_return_type(v_self, SL_BYTES("collect_templates")), sl_same_type(t_64, sl_TUnknown())))) {
sl_write(v_self, SL_BYTES("#define SLOP_TEMPLATE_TABLE 1\n"));
} else {
}
sl_write(v_self, SL_BYTES("static Token sl_next_token(Bytes, size_t);\n#include \"input.h\"\n#include \"parser_runtime.h\"\n#include \"compiler_runtime.h\"\n"));
}
} else {
}
}
sl_write(v_self, SL_BYTES("#define SL_BYTES(s) ((Bytes){(const uint8_t *)(s), sizeof(s)-1})\n"));
size_t v_file = sl_root(v_self);
(void)v_file;
sl_emit_layouts(v_self, v_file);
if (sl_hosted(v_self)) {
sl_emit_state(v_self);
} else {
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_file, v_i);
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KCallback())) {
sl_emit_callback(v_self, v_d);
} else {
}
}}
sl_functions(v_self, true);
if ((!v_compiler)) {
{
sl_emit_guards(v_self, v_file);
sl_emit_visitors(v_self, v_file);
}
} else {
}
sl_functions(v_self, false);
if (v_compiler) {
sl_write(v_self, SL_BYTES("#include \"compile_driver.c\"\n"));
} else {
{
bool v_input = (t_159 = sl_arg_count(v_self, SL_BYTES("main")), (t_159==((size_t)1)));
(void)v_input;
bool v_unit = (t_170 = sl_return_type(v_self, SL_BYTES("main")), sl_same_type(t_170, sl_TUnit()));
(void)v_unit;
if (v_input) {
sl_write(v_self, SL_BYTES("#include \"program_input.h\"\n"));
} else {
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
static void sl_locate_exits(Compiler * v_self, size_t v_id, size_t v_loop_id, size_t v_fn_id) {
(void)v_self;
(void)v_id;
(void)v_loop_id;
(void)v_fn_id;
bool t_33;
bool t_45;
size_t t_85;
size_t t_82;
bool t_111;
bool t_133;
size_t t_198;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if ((sl_same_kind(v_k, sl_KBreak()) || sl_same_kind(v_k, sl_KContinue()))) {
{
(t_33 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_33, v_id, SL_BYTES("loop jumps are unavailable in compiler mode")));
(t_45 = (v_loop_id!=((size_t)0)), sl_need(v_self, t_45, v_id, SL_BYTES("jump outside loop")));
sl_note_number(v_self, v_id, v_loop_id);
size_t v_flags = sl_number_of(v_self, v_loop_id);
(void)v_flags;
size_t v_bit = (sl_same_kind(v_k, sl_KBreak()) ? ((size_t)1) : ((size_t)2));
(void)v_bit;
if (t_85 = (t_82 = sl_div(v_flags, v_bit), sl_rem(t_82, ((size_t)2))), (t_85==((size_t)0))) {
sl_note_number(v_self, v_loop_id, add(v_flags, v_bit));
} else {
}
}
} else {
{
if (sl_same_kind(v_k, sl_KTry())) {
{
(t_111 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_111, v_id, SL_BYTES("\077 is unavailable in compiler mode")));
sl_note_number(v_self, v_id, v_fn_id);
}
} else {
if (sl_same_kind(v_k, sl_KReturn())) {
{
(t_133 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_133, v_id, SL_BYTES("early return is unavailable in compiler mode")));
sl_annotate(v_self, v_id, sl_child_type(v_self, v_fn_id, ((size_t)2)));
}
} else {
}
}
if (sl_same_kind(v_k, sl_KRangeLoop())) {
sl_mark_successors(v_self, v_id);
} else {
}
size_t v_nested = ((sl_same_kind(v_k, sl_KRangeLoop()) || sl_same_kind(v_k, sl_KLoop())) ? v_id : v_loop_id);
(void)v_nested;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
(t_198 = sl_child(v_self, v_id, v_i), sl_locate_exits(v_self, t_198, v_nested, v_fn_id));
}}
}
}
}
}
static void sl_emit_loop(Compiler * v_self, size_t v_id, bool v_range) {
(void)v_self;
(void)v_id;
(void)v_range;
size_t t_144;
{
if (v_range) {
sl_render(v_self, v_id, SL_BYTES("{\nsize_t v_$0 = $1;\nsize_t stop = $2;\nfor (; v_$0 < stop; ++v_$0) {\n$*"));
} else {
if ((sl_needs_steps(v_self, sl_child(v_self, v_id, ((size_t)0))) || sl_needs_steps(v_self, sl_child(v_self, v_id, ((size_t)1))))) {
{
sl_write(v_self, SL_BYTES("for (;;) {\n"));
sl_prepare(v_self, sl_child(v_self, v_id, ((size_t)0)));
sl_render(v_self, v_id, SL_BYTES("if (!($0)) break;\nsize_t before;\n{\n"));
sl_prepare(v_self, sl_child(v_self, v_id, ((size_t)1)));
sl_render(v_self, v_id, SL_BYTES("before = $1;\n}\n$*"));
}
} else {
sl_render(v_self, v_id, SL_BYTES("while $\077 {\nsize_t before = $1;\n$*"));
}
}
size_t v_flags = sl_number_of(v_self, v_id);
(void)v_flags;
if (v_flags>=((size_t)2)) {
sl_render(v_self, v_id, SL_BYTES("next_$i: ;\n"));
} else {
}
if (v_range) {
sl_write(v_self, SL_BYTES("}}\n"));
} else {
if (sl_needs_steps(v_self, sl_child(v_self, v_id, ((size_t)1)))) {
{
sl_write(v_self, SL_BYTES("{\n"));
sl_prepare(v_self, sl_child(v_self, v_id, ((size_t)1)));
sl_render(v_self, v_id, SL_BYTES("require($1 < before, \"loop measure did not decrease\");\n}\n}\n"));
}
} else {
sl_render(v_self, v_id, SL_BYTES("require($1 < before, \"loop measure did not decrease\");\n}\n"));
}
}
if (t_144 = sl_rem(v_flags, ((size_t)2)), (t_144==((size_t)1))) {
sl_render(v_self, v_id, SL_BYTES("done_$i: ;\n"));
} else {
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
} else {
}
}}
}
} else {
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
} else {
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
} else {
}
}}
}
} else {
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
} else {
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
bool t_151;
bool t_184;
size_t t_161;
size_t t_205;
bool t_214;
bool t_307;
size_t t_258;
size_t t_301;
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
(t_151 = ((v_callback || v_builtin) || (!sl_is_kind(v_self, v_target, sl_KCallback()))), sl_need(v_self, t_151, v_n, SL_BYTES("callback type requires a parameter")));
(t_184 = (t_161 = sl_arity(v_self, v_n), (t_161==add(((size_t)1), (v_result ? ((size_t)2) : (v_builtin ? ((size_t)1) : sl_arity(v_self, sl_child(v_self, v_target, ((size_t)1)))))))), sl_need(v_self, t_184, v_n, SL_BYTES("wrong number of type arguments")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_n);
for (; v_i < stop; ++v_i) {
(t_205 = sl_child(v_self, v_n, v_i), t_214 = (v_result && (v_i==((size_t)1))), sl_validate_pattern(v_self, v_d, t_205, t_214, false, ((v_result && (v_i==((size_t)1))) && v_storage)));
}}
}
} else {
{
Bytes v_name = sl_text(v_self, v_n);
(void)v_name;
if ((sl_wasm_mode(v_self) && sl_host_type(sl_parse_type(v_name)))) {
sl_unavailable(v_self, v_n);
} else {
}
(t_307 = (((((t_258 = sl_formal(v_self, v_d, v_name), (t_258!=((size_t)0))) || (v_unit && equal(v_name, SL_BYTES("Unit")))) || sl_value_type(v_self, sl_parse_type(v_name))) || ((v_storage && (!sl_compiler_mode(v_self))) && sl_owner(v_self, sl_parse_type(v_name)))) || (v_callback && (t_301 = sl_callback_id(v_self, sl_parse_type(v_name)), (t_301!=((size_t)0))))), sl_need(v_self, t_307, v_n, SL_BYTES("unknown or unsupported generic type")));
}
}
}
}
static void sl_validate_template(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
bool t_62;
bool t_114;
Bytes t_108;
bool t_139;
ty_Type t_125;
size_t t_134;
bool t_167;
bool t_213;
size_t t_208;
bool t_254;
size_t t_250;
bool t_273;
bool t_292;
size_t t_285;
bool t_345;
size_t t_317;
size_t t_325;
size_t t_336;
size_t t_354;
size_t t_414;
bool t_431;
bool t_463;
bool t_479;
Bytes t_475;
size_t t_488;
bool t_505;
size_t t_502;
bool t_554;
Bytes t_530;
size_t t_567;
size_t t_577;
ty_Type t_581;
size_t t_611;
size_t t_646;
size_t t_660;
bool t_730;
size_t t_725;
bool t_762;
bool t_796;
size_t t_772;
ty_Type t_781;
size_t t_791;
bool t_818;
size_t t_813;
bool t_844;
Bytes t_840;
size_t t_837;
size_t t_854;
{
Bytes v_name = sl_spelling(v_self, v_d, ((size_t)0));
(void)v_name;
ty_NodeKind v_k = sl_node_kind(v_self, v_d);
(void)v_k;
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
(t_62 = (((sl_same_kind(v_k, sl_KTags()) || sl_same_kind(v_k, sl_KRecord())) || sl_same_kind(v_k, sl_KFunction())) || (sl_same_kind(v_k, sl_KCallback()) && (!sl_compiler_mode(v_self)))), sl_need(v_self, t_62, v_d, SL_BYTES("unsupported generic declaration")));
(t_114 = ((((sl_nominal_name(v_self, sl_parse_type(v_name)) && (!sl_parallel_fold(v_name))) && !equal(v_name, SL_BYTES("move"))) && !equal(v_name, SL_BYTES("main"))) && (sl_same_kind(v_k, sl_KFunction()) || (t_108 = sl_original(v_self, sl_child(v_self, v_d, ((size_t)0))), !equal(t_108, SL_BYTES("Result"))))), sl_need(v_self, t_114, v_d, SL_BYTES("reserved generic name")));
(t_139 = ((t_125 = sl_return_type(v_self, v_name), sl_same_type(t_125, sl_TUnknown())) && (t_134 = sl_type_id(v_self, sl_parse_type(v_name)), (t_134==((size_t)0)))), sl_need(v_self, t_139, v_d, SL_BYTES("duplicate generic name")));
if (sl_compiler_mode(v_self)) {
(t_167 = ((!equal(v_name, SL_BYTES("compile")) && !equal(v_name, SL_BYTES("parse"))) && !equal(v_name, SL_BYTES("next_token"))), sl_need(v_self, t_167, v_d, SL_BYTES("generic entry point")));
} else {
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_generic_count(v_self);
for (; v_i < stop; ++v_i) {
size_t v_other = sl_generic_at(v_self, v_i);
(void)v_other;
if (v_other!=v_d) {
{
(t_213 = (!equal(v_name, sl_spelling(v_self, v_other, ((size_t)0))) && (t_208 = sl_generic_variant(v_self, v_other, v_name), (t_208==((size_t)0)))), sl_need(v_self, t_213, v_d, SL_BYTES("duplicate generic name")));
}
} else {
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
(t_254 = (t_250 = sl_arity(v_self, v_p), (t_250==((size_t)1))), sl_need(v_self, t_254, v_p, SL_BYTES("generic constraints are unavailable")));
(t_273 = (sl_nominal_name(v_self, sl_parse_type(v_key)) && !equal(v_key, SL_BYTES("Result"))), sl_need(v_self, t_273, v_p, SL_BYTES("reserved type parameter")));
(t_292 = (t_285 = sl_formal(v_self, v_d, v_key), (t_285==SL_NEXT_PROVEN(v_i, ((size_t)1)))), sl_need(v_self, t_292, v_p, SL_BYTES("duplicate type parameter")));
}}
if (sl_same_kind(v_k, sl_KFunction())) {
{
size_t v_groups = sl_child(v_self, v_d, ((size_t)2));
(void)v_groups;
(t_345 = ((t_317 = sl_arity(v_self, v_d), (t_317==((size_t)5))) || (((t_325 = sl_arity(v_self, v_d), (t_325==((size_t)6))) && (t_336 = sl_child(v_self, v_d, ((size_t)4)), sl_is_kind(v_self, t_336, sl_KEffects()))) && (!sl_compiler_mode(v_self)))), sl_need(v_self, t_345, v_d, SL_BYTES("unsupported generic function declaration")));
if (t_354 = sl_arity(v_self, v_d), (t_354==((size_t)6))) {
{
sl_register_effects(v_self, sl_child(v_self, v_d, ((size_t)4)));
if (sl_wasm_mode(v_self)) {
sl_check_wasm(v_self, sl_child(v_self, v_d, ((size_t)4)));
} else {
}
}
} else {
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
size_t v_ref = sl_child(v_self, v_g, (t_414 = sl_arity(v_self, v_g), sub(t_414, ((size_t)1))));
(void)v_ref;
(t_431 = sl_same_kind(v_mode, sl_KValues()), sl_validate_pattern(v_self, v_d, v_ref, false, t_431, (sl_same_kind(v_mode, sl_KShared()) || sl_same_kind(v_mode, sl_KExclusive()))));
if ((sl_same_kind(v_mode, sl_KExclusive()) && (!sl_compiler_mode(v_self)))) {
{
(t_463 = (!sl_resource(sl_type_at(v_self, v_ref))), sl_need(v_self, t_463, v_ref, SL_BYTES("unsupported writable parameter type")));
(t_479 = (t_475 = sl_spelling(v_self, v_d, ((size_t)3)), equal(t_475, SL_BYTES("Unit"))), sl_need(v_self, t_479, v_g, SL_BYTES("a writable parameter requires a Unit result")));
if (t_488 = sl_arity(v_self, v_d), (t_488==((size_t)6))) {
(t_505 = (t_502 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)4))), sl_has_effect(t_502, ((size_t)32))), sl_need(v_self, t_505, v_g, SL_BYTES("missing effect state")));
} else {
}
}
} else {
(t_554 = ((sl_same_kind(v_mode, sl_KValues()) || (sl_same_kind(v_mode, sl_KBorrowed()) && (t_530 = sl_text(v_self, v_ref), equal(t_530, SL_BYTES("u8"))))) || ((sl_same_kind(v_mode, sl_KShared()) && sl_owner_pattern(v_self, v_d, v_ref)) && (!sl_compiler_mode(v_self)))), sl_need(v_self, t_554, v_g, SL_BYTES("unsupported parameter type or mode")));
}
{
size_t v_j = ((size_t)0);
size_t stop = (t_567 = sl_arity(v_self, v_g), sub(t_567, ((size_t)1)));
for (; v_j < stop; ++v_j) {
(t_577 = sl_child(v_self, v_g, v_j), t_581 = sl_TNamed(SL_BYTES("_")), sl_bind(v_self, t_577, t_581, false, ((v_i==((size_t)0)) && (v_j==((size_t)0)))));
}}
}}
sl_rewind_locals(v_self, v_base);
(t_611 = sl_child(v_self, v_d, ((size_t)3)), sl_validate_pattern(v_self, v_d, t_611, true, false, true));
}
} else {
if (sl_same_kind(v_k, sl_KCallback())) {
{
size_t v_args = sl_child(v_self, v_d, ((size_t)2));
(void)v_args;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_args);
for (; v_i < stop; ++v_i) {
(t_646 = sl_child(v_self, v_args, v_i), sl_validate_pattern(v_self, v_d, t_646, false, false, false));
}}
(t_660 = sl_child(v_self, v_d, ((size_t)3)), sl_validate_pattern(v_self, v_d, t_660, true, false, false));
sl_register_effects(v_self, sl_child(v_self, v_d, ((size_t)4)));
if (sl_wasm_mode(v_self)) {
sl_check_wasm(v_self, sl_child(v_self, v_d, ((size_t)4)));
} else {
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
if (sl_same_kind(v_k, sl_KTags())) {
{
(t_730 = (sl_is_kind(v_self, v_item, sl_KVariant()) && (t_725 = sl_arity(v_self, v_item), (t_725<=((size_t)2)))), sl_need(v_self, t_730, v_item, SL_BYTES("expected a variant with at most one payload")));
(t_762 = (((sl_nominal_name(v_self, sl_parse_type(v_key)) && (!sl_parallel_fold(v_key))) && !equal(v_key, SL_BYTES("move"))) && !equal(v_key, SL_BYTES("main"))), sl_need(v_self, t_762, v_item, SL_BYTES("reserved constructor")));
(t_796 = (((t_772 = sl_callable_template(v_self, v_key), (t_772==v_d)) && (t_781 = sl_return_type(v_self, v_key), sl_same_type(t_781, sl_TUnknown()))) && (t_791 = sl_type_id(v_self, sl_parse_type(v_key)), (t_791==((size_t)0)))), sl_need(v_self, t_796, v_item, SL_BYTES("duplicate constructor")));
}
} else {
(t_818 = (sl_is_kind(v_self, v_item, sl_KFieldDecl()) && (t_813 = sl_arity(v_self, v_item), (t_813==((size_t)2)))), sl_need(v_self, t_818, v_item, SL_BYTES("expected a plain record field")));
}
{
size_t v_j = ((size_t)2);
size_t stop = v_i;
for (; v_j < stop; ++v_j) {
(t_844 = (t_840 = (t_837 = sl_child(v_self, v_d, v_j), sl_spelling(v_self, t_837, ((size_t)0))), !equal(t_840, v_key)), sl_need(v_self, t_844, v_item, SL_BYTES("duplicate generic member")));
}}
if (t_854 = sl_arity(v_self, v_item), (t_854==((size_t)2))) {
{
size_t v_ref = sl_child(v_self, v_item, ((size_t)1));
(void)v_ref;
sl_validate_pattern(v_self, v_d, v_ref, false, false, ((sl_same_kind(v_k, sl_KRecord()) && (!sl_compiler_mode(v_self))) && sl_owner_pattern(v_self, v_d, v_ref)));
}
} else {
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
sl_detach_template(v_self, v_i);
} else {
}
}}
sl_index_declarations(v_self, v_program);
if ((!sl_compiler_mode(v_self))) {
sl_mark_owning_records(v_self, v_program);
} else {
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_generic_count(v_self);
for (; v_i < stop; ++v_i) {
sl_validate_template(v_self, sl_generic_at(v_self, v_i));
}}
sl_validate_layouts(v_self);
}
}
static void sl_bind_type(Compiler * v_self, size_t v_site, size_t v_i, ty_Type v_t, size_t v_source) {
(void)v_self;
(void)v_site;
(void)v_i;
(void)v_t;
(void)v_source;
bool t_53;
ty_Span t_88;
Bytes t_96;
Bytes t_100;
{
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
sl_unavailable(v_self, v_source);
} else {
}
(t_53 = (sl_value_type(v_self, v_t) && ((!sl_compiler_mode(v_self)) || ((!sl_same_type(v_t, sl_TToken())) && (!sl_same_type(v_t, sl_TMark()))))), sl_need(v_self, t_53, v_source, SL_BYTES("expected an ordinary value type")));
ty_Type v_prior = sl_type_argument(v_self, v_site, v_i);
(void)v_prior;
if (((!sl_same_type(v_prior, sl_TUnknown())) && (!sl_same_type(v_prior, v_t)))) {
(t_88 = sl_source_span(v_self, sl_NodeId(v_source)), t_96 = sl_diagnostic_type(v_self, v_prior), t_100 = sl_diagnostic_type(v_self, v_t), sl_report(v_self, t_88, SL_BYTES("type_mismatch"), SL_BYTES("conflicting type arguments"), t_96, t_100, SL_BYTES(""), ((size_t)0)));
} else {
sl_set_type_arg(v_self, v_site, v_i, v_t);
}
}
}
static void sl_complete_instance(Compiler * v_self, size_t v_site) {
(void)v_self;
(void)v_site;
ty_Type t_32;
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
if ((t_32 = sl_type_argument(v_self, v_site, v_i), sl_same_type(t_32, sl_TUnknown()))) {
(t_42 = sl_source_span(v_self, sl_NodeId(v_site)), t_60 = (t_57 = (t_54 = sl_child(v_self, v_d, ((size_t)1)), sl_child(v_self, t_54, v_i)), sl_spelling(v_self, t_57, ((size_t)0))), t_68 = sl_spelling(v_self, v_d, ((size_t)0)), sl_report(v_self, t_42, SL_BYTES("generic_inference"), SL_BYTES("cannot infer type argument"), t_60, SL_BYTES(""), t_68, ((size_t)0)));
} else {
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
} else {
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
(t_43 = (t_39 = (t_32 = sl_template_of(v_self, v_scope), sl_formal(v_self, t_32, sl_spelling(v_self, v_n, ((size_t)0)))), (t_39==((size_t)0))), sl_need(v_self, t_43, v_n, SL_BYTES("cannot apply a type parameter")));
} else {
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
sl_instance_header(v_self, v_n);
} else {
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
sl_rename_node(v_self, v_n, sl_type_key(sl_type_argument(v_self, v_frame, sub(v_key, ((size_t)1)))));
} else {
}
}
} else {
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
if ((sl_same_kind(v_k, sl_KFunction()) || sl_same_kind(v_k, sl_KCallback()))) {
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_params, v_i);
(void)v_g;
sl_concrete_type(v_self, (sl_same_kind(v_k, sl_KCallback()) ? v_g : sl_child(v_self, v_g, (t_66 = sl_arity(v_self, v_g), sub(t_66, ((size_t)1))))));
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
sl_concrete_type(v_self, sl_child(v_self, v_item, ((size_t)1)));
} else {
}
}}
}
}
}
}
static bool sl_layout_ready(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
size_t t_38;
size_t t_74;
size_t t_67;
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
if ((v_ready && ((v_d==((size_t)0)) || (t_74 = sl_number_of(v_self, (t_67 = sl_child(v_self, v_d, ((size_t)1)), sl_child(v_self, t_67, sub(v_i, ((size_t)1))))), (t_74!=((size_t)0)))))) {
{
v_ready = sl_layout_ready(v_self, sl_child(v_self, v_n, v_i));
}
} else {
}
}}
}
} else {
}
return v_ready;
}
static void sl_mark_storage(Compiler * v_self, size_t v_d, size_t v_n) {
(void)v_self;
(void)v_d;
(void)v_n;
size_t t_53;
size_t t_46;
size_t t_102;
size_t t_96;
{
if (sl_is_kind(v_self, v_n, sl_KTypeApply())) {
{
size_t v_target = sl_template_type(v_self, sl_spelling(v_self, v_n, ((size_t)0)));
(void)v_target;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_n);
for (; v_i < stop; ++v_i) {
if (((v_target==((size_t)0)) || (t_53 = sl_number_of(v_self, (t_46 = sl_child(v_self, v_target, ((size_t)1)), sl_child(v_self, t_46, sub(v_i, ((size_t)1))))), (t_53!=((size_t)0))))) {
sl_mark_storage(v_self, v_d, sl_child(v_self, v_n, v_i));
} else {
}
}}
}
} else {
{
size_t v_key = sl_formal(v_self, v_d, sl_text(v_self, v_n));
(void)v_key;
if (v_key!=((size_t)0)) {
(t_102 = (t_96 = sl_child(v_self, v_d, ((size_t)1)), sl_child(v_self, t_96, sub(v_key, ((size_t)1)))), sl_note_number(v_self, t_102, ((size_t)1)));
} else {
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
} else {
}
}}
}
} else {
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
} else {
}
}}
if (v_left==v_before) {
sl_error_at(v_self, v_pending, SL_BYTES("recursive generic layout"));
} else {
}
require(v_left < before, "loop measure did not decrease");
}
}
}
static bool sl_core_mode(const Compiler * v_self) {
(void)v_self;
return (v_self->f_config).f_core;
}
static void sl_core_services(Compiler * v_self) {
(void)v_self;
{
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("Bool,Bytes"), SL_BYTES("core_require"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("Bytes,usize"), SL_BYTES("find_non_ascii"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES(""), SL_BYTES("usize_max"));
sl_provide(v_self, SL_BYTES("usize"), SL_BYTES("u8"), SL_BYTES("widen"));
sl_provide(v_self, SL_BYTES("u8"), SL_BYTES("usize"), SL_BYTES("narrow"));
sl_provide(v_self, SL_BYTES("ByteVec"), SL_BYTES(""), SL_BYTES("byte_vec"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("mut ByteVec,u8"), SL_BYTES("vec_push"));
sl_provide(v_self, SL_BYTES("Unit"), SL_BYTES("mut ByteVec,Bytes"), SL_BYTES("vec_extend"));
sl_provide(v_self, SL_BYTES("Bytes"), SL_BYTES("ByteVec"), SL_BYTES("vec_bytes"));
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
sl_render(v_self, v_d, (v_define ? SL_BYTES("#define sl_$0 slop_private_$0\n") : SL_BYTES("#undef sl_$0\n")));
} else {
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
Bytes t_139;
size_t t_148;
size_t v_file = ((size_t)0);
(void)v_file;
size_t v_i = ((size_t)0);
(void)v_i;
while ((((v_file<sl_module_count(v_self)) && (v_i<v_name.len)) && sl_digit(at(v_name, v_i)))) {
size_t before = sub(v_name.len, v_i);
v_file = (t_50 = sl_mul(v_file, ((size_t)10)), add(t_50, (t_56 = sl_widen(at(v_name, v_i)), sub(t_56, ((size_t)48)))));
v_i = add(v_i, ((size_t)1));
require(sub(v_name.len, v_i) < before, "loop measure did not decrease");
}
Bytes v_symbol = v_name;
(void)v_symbol;
if ((((v_file<sl_module_count(v_self)) && (v_i>((size_t)0))) && sl_starts_with(v_name, v_i, SL_BYTES("_")))) {
{
Bytes v_path = (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_path;
(void)v_path;
size_t v_prefix = (v_self->f_root_dir).len;
(void)v_prefix;
size_t v_first = (sl_starts_with(v_path, v_prefix, SL_BYTES("/")) ? add(v_prefix, ((size_t)1)) : v_prefix);
(void)v_first;
v_symbol = (t_139 = slice(v_path, v_first, v_path.len), sl_join_bytes(t_139, sl_join_bytes(SL_BYTES("."), (t_148 = add(v_i, ((size_t)1)), slice(v_name, t_148, v_name.len)))));
}
} else {
}
return v_symbol;
}
static size_t sl_label_declaration(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
Bytes t_68;
ty_Type t_87;
size_t t_117;
Bytes t_134;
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
} else {
}
require(v_i < before, "loop measure did not decrease");
}
}
} else {
if ((t_87 = sl_parse_type(v_name), sl_same_form(t_87, sl_TInstance(SL_BYTES(""))))) {
{
size_t v_i = ((size_t)0);
(void)v_i;
while (((v_i<(v_self->f_instances).len) && (v_found==((size_t)0)))) {
size_t before = (t_117 = (v_self->f_instances).len, sub(t_117, v_i));
size_t v_d = SL_VEC_AT(size_t, v_self->f_instances, (v_i));
(void)v_d;
if ((t_134 = sl_spelling(v_self, v_d, ((size_t)0)), equal(t_134, v_name))) {
{
v_found = v_d;
}
} else {
}
v_i = add(v_i, ((size_t)1));
require((t_117 = (v_self->f_instances).len, sub(t_117, v_i)) < before, "loop measure did not decrease");
}
}
} else {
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
sl_buf_append(v_dst, v_part);
} else {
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
require(sub(v_count, v_i) < before, "loop measure did not decrease");
}
v_complete = (v_complete && sl_label_part(v_dst, SL_BYTES("]")));
}
}
}
}
}
} else {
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
} else {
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
return (sl_vector_view(v_t) ? sl_join_bytes(SL_BYTES("view "), sl_display_name(v_self, sl_type_key(v_t))) : sl_type_key(v_t));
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
sl_buf_append(v_dst, SL_BYTES("\\"));
} else {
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
} else {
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
} else {
}
}
static Buffer sl_begin_diagnostic(const Compiler * v_self, Bytes v_category, size_t v_start, size_t v_end, Bytes v_code, Bytes v_message) {
(void)v_self;
(void)v_category;
(void)v_start;
(void)v_end;
(void)v_code;
(void)v_message;
bool t_59;
uint8_t t_106;
Buffer v_dst = sl_buffer();
(void)v_dst;
Bytes v_path = v_self->f_diag_path;
(void)v_path;
size_t v_line = ((size_t)1);
(void)v_line;
size_t v_column = ((size_t)1);
(void)v_column;
if (!equal(v_path, SL_BYTES(""))) {
{
Bytes v_src = v_self->f_diag_source;
(void)v_src;
(t_59 = ((v_start<=v_end) && (v_end<=v_src.len)), sl_ensure(t_59, SL_BYTES("invalid source range")));
{
size_t v_i = ((size_t)0);
size_t stop = v_start;
for (; v_i < stop; ++v_i) {
uint8_t v_ch = at(v_src, v_i);
(void)v_ch;
if (((v_ch==((size_t)13)) || (v_ch==((size_t)10)))) {
{
if ((((v_ch==((size_t)13)) || (v_i==((size_t)0))) || (t_106 = at(v_src, sub(v_i, ((size_t)1))), (t_106!=((size_t)13))))) {
{
v_line = add(v_line, ((size_t)1));
}
} else {
}
v_column = ((size_t)1);
}
} else {
{
v_column = add(v_column, ((size_t)1));
}
}
}}
}
} else {
}
if ((v_self->f_config).f_json) {
{
sl_buf_append(v_dst, SL_BYTES("{\"category\":"));
sl_json_string(v_dst, v_category);
sl_json_detail(v_dst, SL_BYTES("code"), (equal(v_code, SL_BYTES("")) ? v_category : v_code));
if (!equal(v_path, SL_BYTES(""))) {
{
sl_json_detail(v_dst, SL_BYTES("file"), v_path);
sl_driver_number(v_dst, SL_BYTES(",\"line\":"), v_line);
sl_driver_number(v_dst, SL_BYTES(",\"column\":"), v_column);
}
} else {
}
sl_driver_number(v_dst, SL_BYTES(",\"start\":"), v_start);
sl_driver_number(v_dst, SL_BYTES(",\"end\":"), v_end);
sl_buf_append(v_dst, SL_BYTES(",\"message\":"));
sl_json_string(v_dst, v_message);
}
} else {
{
if (!equal(v_path, SL_BYTES(""))) {
{
sl_buf_append(v_dst, v_path);
sl_driver_number(v_dst, SL_BYTES(":"), v_line);
sl_driver_number(v_dst, SL_BYTES(":"), v_column);
sl_buf_append(v_dst, SL_BYTES(": "));
}
} else {
}
sl_buf_append(v_dst, v_category);
sl_driver_number(v_dst, SL_BYTES(" "), v_start);
sl_driver_number(v_dst, SL_BYTES(" "), v_end);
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
sl_buf_append(v_dst, SL_BYTES("}"));
} else {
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
static void sl_syntax_issue(Compiler * v_self, Bytes v_category, size_t v_start, size_t v_end, Bytes v_message) {
(void)v_self;
(void)v_category;
(void)v_start;
(void)v_end;
(void)v_message;
{
Buffer v_dst = sl_begin_diagnostic(v_self, v_category, v_start, v_end, SL_BYTES(""), v_message);
(void)v_dst;
if (((v_self->f_config).f_json && equal(v_category, SL_BYTES("syntax")))) {
sl_json_detail(v_dst, SL_BYTES("expected"), v_message);
} else {
}
sl_finish_diagnostic(v_self, v_dst);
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
} else {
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
sl_buf_append(v_dst, (v_json ? SL_BYTES(",") : SL_BYTES(" -> ")));
} else {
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
sl_buf_append(v_dst, SL_BYTES(",\"via_truncated\":true"));
} else {
}
}
} else {
sl_buf_append(v_dst, (v_self->f_via_truncated ? SL_BYTES(" -> ...)") : SL_BYTES(")")));
}
}
} else {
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
sl_driver_number(v_dst, SL_BYTES(",\"argument\":"), v_argument);
} else {
}
if (equal(v_code, SL_BYTES("missing_case"))) {
sl_json_detail(v_dst, SL_BYTES("missing"), v_want);
} else {
}
if (equal(v_code, SL_BYTES("receiver_type"))) {
sl_json_detail(v_dst, SL_BYTES("receiver"), SL_BYTES("self"));
} else {
}
}
} else {
}
sl_effect_path(v_self, v_dst, (equal(v_code, SL_BYTES("missing_effect")) ? v_want : v_got));
sl_finish_diagnostic(v_self, v_dst);
}
}
static void sl_usage(void) {
{
sl_err_bytes(SL_BYTES("usage: slopc [--json] [--index] [--compiler | --tree | --spans | --core] < source.slop\n"));
sl_err_bytes(SL_BYTES("       slopc --compiler --session < framed-sources\n"));
sl_err_bytes(SL_BYTES("       slopc --session --file PATH [--root DIR] --overlay-stdin < framed-sources\n"));
sl_err_bytes(SL_BYTES("       slopc [--json] [--index] --file PATH [--root DIR] [--overlay-stdin]\n"));
sl_err_bytes(SL_BYTES("       ordinary programs accept --target native|wasm32-wasi\n"));
sl_stop_usage();
}
}
static Bytes sl_option_value(size_t v_i) {
(void)v_i;
if (v_i==sl_argc()) {
sl_usage();
} else {
}
Bytes v_value = sl_arg(v_i);
(void)v_value;
if ((equal(v_value, SL_BYTES("")) || sl_starts_with(v_value, ((size_t)0), SL_BYTES("--")))) {
sl_usage();
} else {
}
return v_value;
}
static ty_Settings sl_read_options(void) {
size_t t_42;
bool t_385;
bool t_391;
bool t_402;
bool t_416;
Bytes v_mode = SL_BYTES("");
(void)v_mode;
Bytes v_target = SL_BYTES("");
(void)v_target;
Bytes v_file = SL_BYTES("");
(void)v_file;
Bytes v_root_dir = SL_BYTES("");
(void)v_root_dir;
bool v_json = false;
(void)v_json;
bool v_session = false;
(void)v_session;
bool v_index = false;
(void)v_index;
bool v_overlay = false;
(void)v_overlay;
size_t v_i = ((size_t)0);
(void)v_i;
while (v_i<sl_argc()) {
size_t before = (t_42 = sl_argc(), sub(t_42, v_i));
Bytes v_opt = sl_arg(v_i);
(void)v_opt;
v_i = add(v_i, ((size_t)1));
if (((!v_json) && equal(v_opt, SL_BYTES("--json")))) {
{
v_json = true;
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
if (((!v_overlay) && equal(v_opt, SL_BYTES("--overlay-stdin")))) {
{
v_overlay = true;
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
sl_usage();
} else {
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
sl_usage();
}
}
}
}
}
}
}
}
require((t_42 = sl_argc(), sub(t_42, v_i)) < before, "loop measure did not decrease");
}
bool v_compiler = equal(v_mode, SL_BYTES("--compiler"));
(void)v_compiler;
bool v_tree = equal(v_mode, SL_BYTES("--tree"));
(void)v_tree;
bool v_spans = equal(v_mode, SL_BYTES("--spans"));
(void)v_spans;
if (!equal(v_file, SL_BYTES(""))) {
{
if (!equal(v_mode, SL_BYTES(""))) {
sl_usage();
} else {
}
}
} else {
if ((!equal(v_root_dir, SL_BYTES("")) || v_overlay)) {
sl_usage();
} else {
}
}
if ((v_index && ((v_tree || v_spans) || equal(v_mode, SL_BYTES("--core"))))) {
sl_usage();
} else {
}
if ((!equal(v_target, SL_BYTES("")) && !equal(v_mode, SL_BYTES("")))) {
sl_usage();
} else {
}
if ((v_session && ((!equal(v_target, SL_BYTES("")) || v_index) || (!(v_compiler || v_overlay))))) {
sl_usage();
} else {
}
return (t_385 = equal(v_mode, SL_BYTES("--core")), t_391 = equal(v_target, SL_BYTES("wasm32-wasi")), t_402 = (v_json || v_session), t_416 = !equal(v_file, SL_BYTES("")), sl_Settings(v_compiler, t_385, t_391, v_index, v_spans, v_tree, t_402, v_session, v_overlay, v_file, v_root_dir, t_416, !equal(v_root_dir, SL_BYTES(""))));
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
sl_buf_append(v_dst, SL_BYTES(","));
} else {
}
sl_buf_append(v_dst, SL_BYTES("["));
sl_json_string(v_dst, sl_tag(v_self, v_id));
sl_driver_number(v_dst, SL_BYTES(","), (sl_is_public(v_self, v_id) ? sl_number_of(v_self, v_id) : sl_source_start(v_self, v_id)));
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
while (v_bit<((size_t)256)) {
size_t before = sub(((size_t)256), v_bit);
if (sl_has_effect(v_bits, v_bit)) {
{
if ((!v_first)) {
sl_buf_append(v_dst, SL_BYTES(","));
} else {
}
sl_json_string(v_dst, sl_effect_name(v_bit));
v_first = false;
}
} else {
}
v_bit = sl_mul(v_bit, ((size_t)2));
require(sub(((size_t)256), v_bit) < before, "loop measure did not decrease");
}
sl_buf_append(v_dst, SL_BYTES("]"));
}
}
static void sl_write_index(const Compiler * v_self) {
(void)v_self;
size_t t_36;
size_t t_62;
size_t t_112;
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
size_t v_name = (t_36 = v_d.f_node, sl_child(v_self, t_36, ((size_t)0)));
(void)v_name;
if (v_i>((size_t)0)) {
sl_buf_append(v_dst, SL_BYTES(","));
} else {
}
sl_buf_append(v_dst, SL_BYTES("{\"file\":"));
if (t_62 = sl_module_count(v_self), (t_62>((size_t)0))) {
{
size_t v_file = sl_module_of(v_self, v_d.f_node);
(void)v_file;
sl_json_string(v_dst, (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_path);
}
} else {
sl_buf_append(v_dst, SL_BYTES("null"));
}
sl_buf_append(v_dst, SL_BYTES(",\"name\":"));
sl_json_string(v_dst, sl_original(v_self, v_name));
if (t_112 = sl_template_of(v_self, v_d.f_node), (t_112!=((size_t)0))) {
{
sl_buf_append(v_dst, SL_BYTES(",\"specialization\":"));
sl_json_string(v_dst, sl_display_name(v_self, sl_text(v_self, v_name)));
}
} else {
}
sl_driver_number(v_dst, SL_BYTES(",\"start\":"), sl_source_start(v_self, v_d.f_node));
sl_driver_number(v_dst, SL_BYTES(",\"end\":"), sl_source_end(v_self, v_d.f_node));
sl_driver_number(v_dst, SL_BYTES(",\"c_start\":"), v_d.f_start);
sl_driver_number(v_dst, SL_BYTES(",\"c_end\":"), v_d.f_end);
sl_buf_append(v_dst, SL_BYTES(",\"effects\":"));
if (sl_compiler_mode(v_self)) {
sl_buf_append(v_dst, SL_BYTES("null"));
} else {
sl_index_effects(v_dst, sl_number_of(v_self, v_d.f_node));
}
sl_buf_append(v_dst, SL_BYTES("}"));
}}
sl_buf_append(v_dst, SL_BYTES("]\n"));
sl_buf_write(v_dst);
}
}
static void sl_session_header(const Compiler * v_self) {
(void)v_self;
size_t t_27;
size_t t_76;
{
size_t v_specializations = ((size_t)0);
(void)v_specializations;
{
size_t v_i = ((size_t)0);
size_t stop = (v_self->f_definitions).len;
for (; v_i < stop; ++v_i) {
if (t_27 = sl_template_of(v_self, (SL_VEC_AT(ty_Definition, v_self->f_definitions, (v_i))).f_node), (t_27!=((size_t)0))) {
{
v_specializations = add(v_specializations, ((size_t)1));
}
} else {
}
}}
Buffer v_dst = sl_buffer();
(void)v_dst;
sl_driver_number(v_dst, SL_BYTES("{\"bytes\":"), sl_buf_size(v_self->f_output));
sl_driver_number(v_dst, SL_BYTES(",\"reused\":"), v_self->f_reused);
sl_driver_number(v_dst, SL_BYTES(",\"checked\":"), (t_76 = (v_self->f_definitions).len, sub(t_76, v_self->f_reused)));
if (v_specializations>((size_t)0)) {
sl_driver_number(v_dst, SL_BYTES(",\"specializations\":"), v_specializations);
} else {
}
sl_buf_append(v_dst, SL_BYTES("}\n"));
sl_buf_write(v_dst);
}
}
static void sl_run_request(Compiler * v_self) {
(void)v_self;
{
if ((v_self->f_config).f_has_file) {
sl_load_modules(v_self);
} else {
sl_parse_stdin_unit(v_self);
}
if ((v_self->f_config).f_spans) {
sl_write_spans(v_self);
} else {
if ((!(v_self->f_config).f_tree)) {
{
{
WordMap value = sl_word_map();
v_self->f_signature_ids = value;
}
{
SlopVec value = sl_collect_templates(v_self);
slop_vec_drop(&v_self->f_templates);
v_self->f_templates = value;
}
sl_compile(v_self);
if ((v_self->f_config).f_index) {
sl_write_index(v_self);
} else {
{
if ((v_self->f_config).f_session) {
sl_session_header(v_self);
} else {
}
sl_buf_write(v_self->f_output);
}
}
}
} else {
}
}
}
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
size_t t_102;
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
SL_VEC_PUSH(size_t, &v_self->f_children, (v_item));
}}
{
size_t v_i = v_count;
size_t stop = v_self->f_root_capacity;
for (; v_i < stop; ++v_i) {
SL_VEC_PUSH(size_t, &v_self->f_children, (((size_t)0)));
}}
{
size_t pos = v_program;
size_t value = v_start;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_first = value;
}
}
} else {
}
size_t v_slot = (t_102 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_program))).f_first, add(t_102, v_count));
(void)v_slot;
SL_VEC_SET(size_t, &v_self->f_children, (v_slot), (v_d));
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
size_t t_69;
size_t t_66;
{
size_t v_program = sl_root(v_self);
(void)v_program;
size_t v_count = sl_arity(v_self, v_program);
(void)v_count;
(t_25 = (v_i<v_count), sl_ensure(t_25, SL_BYTES("invalid template position")));
size_t v_first = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_program))).f_first;
(void)v_first;
{
size_t v_j = add(v_i, ((size_t)1));
size_t stop = v_count;
for (; v_j < stop; ++v_j) {
size_t v_item = SL_VEC_AT(size_t, v_self->f_children, (add(v_first, v_j)));
(void)v_item;
(t_69 = (t_66 = add(v_first, v_j), sub(t_66, ((size_t)1))), SL_VEC_SET(size_t, &v_self->f_children, (t_69), (v_item)));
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
return (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_enclosing;
}
static size_t sl_template_of(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
size_t v_usage = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_usage;
(void)v_usage;
return ((v_usage==((size_t)0)) ? ((size_t)0) : (SL_VEC_AT(ty_TypeUse, v_self->f_uses, (sub(v_usage, ((size_t)1))))).f_decl);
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
size_t t_64;
{
(t_18 = (t_14 = sl_template_of(v_self, v_site), (t_14==((size_t)0))), sl_ensure(t_18, SL_BYTES("duplicate type bindings")));
size_t v_count = sl_parameter_count(v_self, v_decl);
(void)v_count;
(t_47 = ((v_count<=((size_t)1048576)) && (t_39 = (v_self->f_arguments).len, (t_39<=sub(((size_t)1048576), v_count)))), sl_need(v_self, t_47, v_site, SL_BYTES("too many generic arguments")));
SL_VEC_PUSH(ty_TypeUse, &v_self->f_uses, ((t_64 = (v_self->f_arguments).len, sl_TypeUse(v_decl, t_64, ((size_t)0)))));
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
bool t_25;
size_t t_34;
ty_TypeUse v_binding = sl_type_use(v_self, v_site);
(void)v_binding;
(t_25 = (v_i<sl_parameter_count(v_self, v_binding.f_decl)), sl_ensure(t_25, SL_BYTES("invalid type argument index")));
return SL_VEC_AT(ty_Type, v_self->f_arguments, ((t_34 = v_binding.f_first, add(t_34, v_i))));
}
static void sl_set_type_arg(Compiler * v_self, size_t v_site, size_t v_i, ty_Type v_name) {
(void)v_self;
(void)v_site;
(void)v_i;
(void)v_name;
bool t_36;
size_t t_22;
size_t t_49;
size_t t_46;
{
ty_TypeUse v_binding = sl_type_use(v_self, v_site);
(void)v_binding;
(t_36 = ((t_22 = v_binding.f_instance, (t_22==((size_t)0))) && (v_i<sl_parameter_count(v_self, v_binding.f_decl))), sl_ensure(t_36, SL_BYTES("invalid type assignment")));
(t_49 = (t_46 = v_binding.f_first, add(t_46, v_i)), SL_VEC_SET(ty_Type, &v_self->f_arguments, (t_49), (v_name)));
}
}
static size_t sl_instance(const Compiler * v_self, size_t v_site) {
(void)v_self;
(void)v_site;
return (sl_type_use(v_self, v_site)).f_instance;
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
ty_NodeKind t_182;
size_t t_185;
size_t t_188;
size_t t_198;
size_t t_195;
size_t t_201;
bool t_204;
bool t_207;
size_t t_214;
size_t t_217;
Bytes t_220;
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
SL_VEC_PUSH(size_t, &v_self->f_children, (add(v_item, v_offset)));
}
} else {
}
}}
SL_VEC_PUSH(ty_SyntaxNode, &v_self->f_nodes, ((t_182 = v_node.f_kind, t_185 = v_node.f_start, t_188 = v_node.f_end, t_198 = (t_195 = (v_self->f_children).len, sub(t_195, v_start)), t_201 = v_node.f_height, t_204 = v_node.f_exported, t_207 = v_node.f_sealed, t_214 = v_node.f_file, t_217 = v_node.f_target, t_220 = v_node.f_qualified, sl_SyntaxNode(t_182, t_185, t_188, v_start, t_198, t_201, t_204, t_207, sl_NoFact(), ((size_t)0), t_214, t_217, t_220, ((size_t)0), v_scope))));
}}
}
}
static void sl_copy_pattern(Compiler * v_self, size_t v_site, size_t v_n) {
(void)v_self;
(void)v_site;
(void)v_n;
bool t_25;
size_t t_14;
size_t t_43;
{
(t_25 = ((t_14 = sl_template_of(v_self, v_site), (t_14!=((size_t)0))) && sl_is_kind(v_self, v_n, sl_KTypeApply())), sl_ensure(t_25, SL_BYTES("invalid generic type pattern")));
sl_clone_tree(v_self, v_site, v_n, false);
{
size_t value = (t_43 = (v_self->f_nodes).len, sub(t_43, ((size_t)1)));
v_self->f_copied_pattern = value;
}
}
}
static size_t sl_copied_pattern(const Compiler * v_self) {
(void)v_self;
return v_self->f_copied_pattern;
}
static size_t sl_find_instance(const Compiler * v_self, ty_TypeUse v_binding) {
(void)v_self;
(void)v_binding;
size_t t_44;
size_t t_64;
ty_Type t_90;
size_t t_86;
size_t t_96;
size_t v_count = sl_parameter_count(v_self, v_binding.f_decl);
(void)v_count;
size_t v_found = ((size_t)0);
(void)v_found;
size_t v_i = ((size_t)0);
(void)v_i;
while (((v_i<(v_self->f_instances).len) && (v_found==((size_t)0)))) {
size_t before = (t_44 = (v_self->f_instances).len, sub(t_44, v_i));
size_t v_prior = SL_VEC_AT(size_t, v_self->f_instances, (v_i));
(void)v_prior;
ty_TypeUse v_candidate = sl_type_use(v_self, v_prior);
(void)v_candidate;
if (t_64 = v_candidate.f_decl, (t_64==v_binding.f_decl)) {
{
size_t v_j = ((size_t)0);
(void)v_j;
while (((v_j<v_count) && (t_90 = SL_VEC_AT(ty_Type, v_self->f_arguments, ((t_86 = v_candidate.f_first, add(t_86, v_j)))), sl_same_type(t_90, SL_VEC_AT(ty_Type, v_self->f_arguments, ((t_96 = v_binding.f_first, add(t_96, v_j)))))))) {
size_t before = sub(v_count, v_j);
v_j = add(v_j, ((size_t)1));
require(sub(v_count, v_j) < before, "loop measure did not decrease");
}
if (v_j==v_count) {
{
v_found = v_prior;
}
} else {
}
}
} else {
}
v_i = add(v_i, ((size_t)1));
require((t_44 = (v_self->f_instances).len, sub(t_44, v_i)) < before, "loop measure did not decrease");
}
return v_found;
}
static void sl_instantiate(Compiler * v_self, size_t v_site) {
(void)v_self;
(void)v_site;
bool t_90;
bool t_116;
size_t t_112;
size_t t_127;
size_t t_135;
size_t t_182;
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
size_t value = v_prior;
SL_STATE_SLOT(ty_TypeUse, v_self->f_uses, pos).f_instance = value;
}
}
} else {
{
size_t v_parent = sl_enclosing(v_self, v_site);
(void)v_parent;
size_t v_frame = v_parent;
(void)v_frame;
size_t v_depth = ((size_t)0);
(void)v_depth;
while (v_frame!=((size_t)0)) {
size_t before = sub(((size_t)64), v_depth);
v_depth = add(v_depth, ((size_t)1));
(t_90 = (v_depth<((size_t)64)), sl_need(v_self, t_90, v_site, SL_BYTES("generic specialization depth exceeded")));
v_frame = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_frame))).f_target;
require(sub(((size_t)64), v_depth) < before, "loop measure did not decrease");
}
(t_116 = (t_112 = (v_self->f_instances).len, (t_112<((size_t)4096))), sl_need(v_self, t_116, v_site, SL_BYTES("too many generic specializations")));
(t_127 = v_binding.f_decl, sl_clone_tree(v_self, v_site, t_127, true));
size_t v_copy = (t_135 = (v_self->f_nodes).len, sub(t_135, ((size_t)1)));
(void)v_copy;
{
size_t pos = sub(v_usage, ((size_t)1));
size_t value = v_copy;
SL_STATE_SLOT(ty_TypeUse, v_self->f_uses, pos).f_instance = value;
}
{
size_t pos = v_copy;
size_t value = v_usage;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_usage = value;
}
{
size_t pos = v_copy;
size_t value = v_parent;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_target = value;
}
(t_182 = sl_child(v_self, v_copy, ((size_t)0)), sl_rename_node(v_self, t_182, sl_join_bytes(SL_BYTES("0G"), sl_number_text((v_self->f_instances).len))));
sl_append_declaration(v_self, v_copy);
SL_VEC_PUSH(size_t, &v_self->f_instances, (v_copy));
}
}
}
}
static bool sl_same_application(const Compiler * v_self, size_t v_a, size_t v_b) {
(void)v_self;
(void)v_a;
(void)v_b;
Bytes t_31;
size_t v_count = sl_arity(v_self, v_a);
(void)v_count;
size_t v_i = ((size_t)0);
(void)v_i;
while (((v_i<v_count) && (t_31 = sl_spelling(v_self, v_a, v_i), equal(t_31, sl_spelling(v_self, v_b, v_i))))) {
size_t before = sub(v_count, v_i);
v_i = add(v_i, ((size_t)1));
require(sub(v_count, v_i) < before, "loop measure did not decrease");
}
return (v_i==v_count);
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
static void sl_specialize(Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
bool t_32;
size_t t_96;
{
size_t v_program = sl_root(v_self);
(void)v_program;
size_t v_count = sl_arity(v_self, v_n);
(void)v_count;
(t_32 = (sl_is_kind(v_self, v_n, sl_KTypeApply()) && (v_count>((size_t)1))), sl_ensure(t_32, SL_BYTES("invalid application")));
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
if (((t_96 = sl_arity(v_self, v_candidate), (t_96==v_count)) && sl_same_application(v_self, v_n, v_candidate))) {
{
v_prior = v_candidate;
}
} else {
}
}
} else {
}
require(v_i < before, "loop measure did not decrease");
}
if (v_prior!=((size_t)0)) {
sl_rename_node(v_self, v_n, sl_text(v_self, v_prior));
} else {
{
sl_rename_node(v_self, v_n, sl_join_bytes(SL_BYTES("0R"), sl_number_text(v_ordinal)));
sl_append_declaration(v_self, v_n);
}
}
}
}
static void sl_parse_source(Compiler * v_self, Bytes v_src) {
(void)v_self;
(void)v_src;
size_t t_19;
size_t t_58;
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
sl_select_source(v_self, v_self->f_current_file);
}
size_t v_start = sl_utf8_error(v_src);
(void)v_start;
if (v_start<v_src.len) {
(t_58 = sl_utf8_bad_end(v_src), sl_syntax_issue(v_self, SL_BYTES("lexical"), v_start, t_58, SL_BYTES("invalid UTF-8")));
} else {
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
} else {
}
sl_parse_source(v_self, v_self->f_source);
if (((!(v_self->f_config).f_tree) && (!(v_self->f_config).f_spans))) {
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
sl_module_issue(v_self, v_item, SL_BYTES("use_requires_file"), SL_BYTES("use requires --file"));
} else {
}
}}
}
} else {
}
}
}
static Bytes sl_entry_directory(Bytes v_entry) {
(void)v_entry;
size_t v_slash = sl_rfind_byte(v_entry, v_entry.len, ((size_t)47));
(void)v_slash;
return sl_real_path(((v_slash==v_entry.len) ? SL_BYTES(".") : ((v_slash==((size_t)0)) ? SL_BYTES("/") : slice(v_entry, ((size_t)0), v_slash))));
}
static void sl_read_module(Compiler * v_self, Bytes v_path, size_t v_site) {
(void)v_self;
(void)v_path;
(void)v_site;
size_t t_36;
size_t t_51;
size_t t_66;
size_t t_81;
size_t t_96;
size_t t_155;
{
bool v_overlay = ((v_site==sl_usize_max()) && (v_self->f_config).f_overlay);
(void)v_overlay;
ty_SourceRead v_read = sl_checked_read(v_path, v_overlay);
(void)v_read;
if (t_36 = v_read.f_fault, (t_36==((size_t)1))) {
sl_module_issue(v_self, v_site, SL_BYTES("module_read"), SL_BYTES("cannot inspect module"));
} else {
if (t_51 = v_read.f_fault, (t_51==((size_t)2))) {
sl_module_issue(v_self, v_site, SL_BYTES("module_not_regular"), SL_BYTES("module must be a regular file"));
} else {
if (t_66 = v_read.f_fault, (t_66==((size_t)3))) {
sl_module_issue(v_self, v_site, SL_BYTES("module_read"), SL_BYTES("cannot open module"));
} else {
if (t_81 = v_read.f_fault, (t_81==((size_t)4))) {
sl_module_issue(v_self, v_site, SL_BYTES("module_read"), SL_BYTES("module changed while opening"));
} else {
if (t_96 = v_read.f_fault, (t_96==((size_t)5))) {
sl_module_issue(v_self, v_site, SL_BYTES("module_read"), SL_BYTES("cannot read module"));
} else {
}
}
}
}
}
Bytes v_src = ((!v_overlay) ? v_read.f_data : ((v_self->f_config).f_session ? v_self->f_source : sl_input_bytes()));
(void)v_src;
size_t v_file = (v_self->f_modules).len;
(void)v_file;
SL_VEC_PUSH(ty_SourceFile, &v_self->f_modules, ((t_155 = v_self->f_current_file, sl_SourceFile(v_path, v_src, ((size_t)0), t_155, ((size_t)0), false, ((size_t)0)))));
{
size_t value = v_file;
v_self->f_current_file = value;
}
sl_parse_source(v_self, v_src);
{
size_t pos = v_file;
size_t value = sl_root(v_self);
SL_STATE_SLOT(ty_SourceFile, v_self->f_modules, pos).f_root = value;
}
}
}
static void sl_visit_module(Compiler * v_self, Bytes v_path, size_t v_item) {
(void)v_self;
(void)v_path;
(void)v_item;
uint8_t t_79;
Bytes t_116;
size_t t_126;
{
size_t v_site = ((v_item==sl_usize_max()) ? v_item : sl_child(v_self, v_item, ((size_t)0)));
(void)v_site;
if (equal(v_path, SL_BYTES(""))) {
sl_module_issue(v_self, v_site, SL_BYTES("module_not_found"), SL_BYTES("module not found"));
} else {
}
Bytes v_dir = v_self->f_root_dir;
(void)v_dir;
if (((!sl_starts_with(v_path, ((size_t)0), v_dir)) || (((v_dir.len>((size_t)1)) && (v_path.len>v_dir.len)) && (t_79 = at(v_path, v_dir.len), (t_79!=((size_t)47)))))) {
sl_module_issue(v_self, v_site, SL_BYTES("module_outside_root"), SL_BYTES("module is outside the source root"));
} else {
}
size_t v_file = ((size_t)0);
(void)v_file;
while (((v_file<(v_self->f_modules).len) && (t_116 = (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_path, !equal(t_116, v_path)))) {
size_t before = (t_126 = (v_self->f_modules).len, sub(t_126, v_file));
v_file = add(v_file, ((size_t)1));
require((t_126 = (v_self->f_modules).len, sub(t_126, v_file)) < before, "loop measure did not decrease");
}
if (v_file==(v_self->f_modules).len) {
sl_read_module(v_self, v_path, v_site);
} else {
if ((!(SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_complete)) {
sl_module_issue(v_self, v_site, SL_BYTES("module_cycle"), SL_BYTES("cyclic module import"));
} else {
}
}
if (v_item!=sl_usize_max()) {
{
{
size_t pos = v_item;
size_t value = v_file;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_target = value;
}
}
} else {
}
}
}
static void sl_load_import(Compiler * v_self, size_t v_item, Buffer v_name) {
(void)v_self;
(void)v_item;
(void)v_name;
uint8_t t_102;
Bytes t_135;
{
size_t v_site = sl_child(v_self, v_item, ((size_t)0));
(void)v_site;
Bytes v_dir = v_self->f_root_dir;
(void)v_dir;
sl_buf_clear(v_name);
sl_buf_append(v_name, v_dir);
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_site);
for (; v_i < stop; ++v_i) {
Bytes v_part = sl_original(v_self, sl_child(v_self, v_site, v_i));
(void)v_part;
if ((((equal(v_part, SL_BYTES("")) || sl_contains(v_part, ((size_t)47))) || sl_contains(v_part, ((size_t)46))) || sl_contains(v_part, ((size_t)0)))) {
sl_module_issue(v_self, v_site, SL_BYTES("module_path"), SL_BYTES("invalid module path"));
} else {
}
if (((v_i>((size_t)0)) || (t_102 = at(v_dir, sub(v_dir.len, ((size_t)1))), (t_102!=((size_t)47))))) {
sl_buf_push(v_name, ((size_t)47));
} else {
}
sl_buf_append(v_name, v_part);
}}
sl_buf_append(v_name, SL_BYTES(".slop"));
(t_135 = sl_real_path(sl_buf_bytes(v_name)), sl_visit_module(v_self, t_135, v_item));
}
}
static void sl_collect_declarations(Compiler * v_self) {
(void)v_self;
ty_NodeKind t_78;
size_t t_82;
size_t t_86;
{
{
size_t value = ((size_t)0);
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
SL_VEC_PUSH(size_t, &v_self->f_stack, (v_item));
} else {
}
}}
}}
size_t v_entry = sl_module_root(v_self, ((size_t)0));
(void)v_entry;
(t_78 = sl_node_kind(v_self, v_entry), t_82 = sl_source_start(v_self, v_entry), t_86 = sl_source_end(v_self, v_entry), sl_append_node(v_self, t_78, t_82, t_86, (v_self->f_stack).len));
}
}
static void sl_load_modules(Compiler * v_self) {
(void)v_self;
Bytes t_59;
size_t t_67;
Bytes t_77;
size_t t_91;
Bytes t_109;
size_t t_154;
size_t t_203;
size_t t_230;
size_t t_224;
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
(t_67 = sl_usize_max(), sl_module_issue(v_self, t_67, SL_BYTES("module_not_found"), SL_BYTES("module not found")));
} else {
}
if (((t_77 = v_self->f_root_dir, equal(t_77, SL_BYTES(""))) || (!sl_is_directory(v_self->f_root_dir)))) {
(t_91 = sl_usize_max(), sl_module_issue(v_self, t_91, SL_BYTES("module_root"), SL_BYTES("invalid source root")));
} else {
}
{
Bytes value = v_entry;
v_self->f_diag_path = value;
}
(t_109 = sl_real_path(v_entry), sl_visit_module(v_self, t_109, sl_usize_max()));
Buffer v_name = sl_buffer();
(void)v_name;
size_t v_fuel = sl_usize_max();
(void)v_fuel;
while ((!(SL_VEC_AT(ty_SourceFile, v_self->f_modules, (((size_t)0)))).f_complete)) {
size_t before = v_fuel;
v_fuel = sub(v_fuel, ((size_t)1));
size_t v_file = v_self->f_current_file;
(void)v_file;
ty_SourceFile v_unit = SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file));
(void)v_unit;
if (t_154 = v_unit.f_next, (t_154==sl_arity(v_self, v_unit.f_root))) {
{
{
size_t pos = v_file;
bool value = true;
SL_STATE_SLOT(ty_SourceFile, v_self->f_modules, pos).f_complete = value;
}
{
size_t value = v_unit.f_parent;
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
size_t v_item = (t_203 = v_unit.f_root, sl_child(v_self, t_203, v_i));
(void)v_item;
if (sl_is_kind(v_self, v_item, sl_KUse())) {
{
if (((v_i>((size_t)0)) && (!(t_230 = (t_224 = v_unit.f_root, sl_child(v_self, t_224, sub(v_i, ((size_t)1)))), sl_is_kind(v_self, t_230, sl_KUse()))))) {
sl_module_issue(v_self, v_item, SL_BYTES("use_order"), SL_BYTES("use must precede declarations"));
} else {
}
sl_load_import(v_self, v_item, v_name);
}
} else {
}
}
}
require(v_fuel < before, "loop measure did not decrease");
}
sl_collect_declarations(v_self);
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
require(sub(v_src.len, v_t.f_start) < before, "loop measure did not decrease");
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
(t_43 = v_t.f_start, t_46 = v_t.f_end, sl_token_failure(v_self, SL_BYTES("lexical"), t_43, t_46, v_t.f_kind));
} else {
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
(t_30 = (v_self->f_current).f_start, t_35 = (v_self->f_current).f_end, sl_token_failure(v_self, SL_BYTES("limit"), t_30, t_35, SL_BYTES("nesting")));
} else {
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
ty_Lookahead t_143;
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
} else {
}
}
}
} else {
}
v_i = v_t.f_end;
require(sub(v_src.len, v_i) < before, "loop measure did not decrease");
}
return ((v_depth==((size_t)0)) && (t_143 = sl_look(v_src, v_i), sl_follows(v_self, t_143, v_s)));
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
bool t_64;
ty_NodeKind t_74;
size_t t_140;
Bytes t_156;
size_t t_151;
size_t t_161;
size_t t_174;
ty_NodeKind t_184;
size_t t_197;
size_t t_261;
size_t t_273;
size_t t_269;
size_t t_277;
size_t t_290;
size_t t_286;
size_t t_294;
bool t_303;
ty_NodeKind t_313;
Bytes t_324;
size_t t_354;
size_t t_351;
size_t t_347;
size_t t_365;
size_t t_361;
size_t v_file = sl_module_of(v_self, v_id);
(void)v_file;
bool v_same = (v_file==sl_module_of(v_prior, v_previous));
(void)v_same;
ty_SyntaxNode v_p = SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_id));
(void)v_p;
ty_SyntaxNode v_q = SL_VEC_AT(ty_SyntaxNode, v_prior->f_nodes, (v_previous));
(void)v_q;
v_same = (((v_same && (t_55 = v_p.f_count, (t_55==v_q.f_count))) && (t_64 = v_p.f_exported, (t_64==v_q.f_exported))) && (t_74 = v_p.f_kind, sl_same_kind(t_74, v_q.f_kind)));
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
v_same = ((t_140 = sub(v_last, v_first), (t_140==sub(v_past, v_prev))) && (t_156 = (t_151 = v_p.f_start, slice(v_src, t_151, sl_source_end(v_self, v_last))), equal(t_156, (t_161 = v_q.f_start, slice(v_before, t_161, sl_source_end(v_prior, v_past))))));
bool v_names = ((t_174 = sl_module_count(v_self), (t_174>((size_t)0))) && (v_signature || (!(t_184 = v_p.f_kind, sl_same_kind(t_184, sl_KFunction())))));
(void)v_names;
size_t v_count = (t_197 = sub(v_last, v_first), add(t_197, ((size_t)1)));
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
v_same = ((((((t_261 = v_x.f_count, (t_261==v_y.f_count)) && (t_273 = (t_269 = v_x.f_start, sub(t_269, v_p.f_start)), (t_273==(t_277 = v_y.f_start, sub(t_277, v_q.f_start))))) && (t_290 = (t_286 = v_x.f_end, sub(t_286, v_p.f_start)), (t_290==(t_294 = v_y.f_end, sub(t_294, v_q.f_start))))) && (t_303 = v_x.f_exported, (t_303==v_y.f_exported))) && (t_313 = v_x.f_kind, sl_same_kind(t_313, v_y.f_kind))) && ((!v_names) || (t_324 = v_x.f_qualified, equal(t_324, v_y.f_qualified))));
{
size_t v_j = ((size_t)0);
size_t stop = v_x.f_count;
for (; v_j < stop; ++v_j) {
v_same = (v_same && (t_354 = (t_351 = SL_VEC_AT(size_t, v_self->f_children, ((t_347 = v_x.f_first, add(t_347, v_j)))), sub(t_351, v_first)), (t_354==(t_365 = SL_VEC_AT(size_t, v_prior->f_children, ((t_361 = v_y.f_first, add(t_361, v_j)))), sub(t_365, v_prev)))));
}}
v_i = add(v_i, ((size_t)1));
require(sub(v_count, v_i) < before, "loop measure did not decrease");
}
}
} else {
}
return v_same;
}
static bool sl_same_imports(const Compiler * v_self, const Compiler * v_prior) {
(void)v_self;
(void)v_prior;
size_t t_11;
Bytes t_20;
size_t t_42;
Bytes t_72;
Bytes t_86;
size_t t_129;
size_t t_140;
size_t t_172;
bool v_same = ((t_11 = sl_module_count(v_self), (t_11==sl_module_count(v_prior))) && (t_20 = v_self->f_root_dir, equal(t_20, v_prior->f_root_dir)));
(void)v_same;
size_t v_file = ((size_t)0);
(void)v_file;
while ((v_same && (v_file<sl_module_count(v_self)))) {
size_t before = (t_42 = sl_module_count(v_self), sub(t_42, v_file));
ty_SourceFile v_m = SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file));
(void)v_m;
ty_SourceFile v_p = SL_VEC_AT(ty_SourceFile, v_prior->f_modules, (v_file));
(void)v_p;
size_t v_count = sl_arity(v_self, v_m.f_root);
(void)v_count;
v_same = (((t_72 = v_m.f_path, equal(t_72, v_p.f_path)) && ((v_file==((size_t)0)) || (t_86 = v_m.f_source, equal(t_86, v_p.f_source)))) && (v_count==sl_arity(v_prior, v_p.f_root)));
size_t v_i = ((size_t)0);
(void)v_i;
while ((v_same && (v_i<v_count))) {
size_t before = sub(v_count, v_i);
size_t v_id = (t_129 = v_m.f_root, sl_child(v_self, t_129, v_i));
(void)v_id;
size_t v_previous = (t_140 = v_p.f_root, sl_child(v_prior, t_140, v_i));
(void)v_previous;
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
v_same = (sl_same_kind(v_k, sl_node_kind(v_prior, v_previous)) && ((!sl_same_kind(v_k, sl_KUse())) || ((t_172 = sl_use_target(v_self, v_id), (t_172==sl_use_target(v_prior, v_previous))) && sl_same_declaration(v_self, v_prior, v_id, v_previous, false))));
v_i = add(v_i, ((size_t)1));
require(sub(v_count, v_i) < before, "loop measure did not decrease");
}
v_file = add(v_file, ((size_t)1));
require((t_42 = sl_module_count(v_self), sub(t_42, v_file)) < before, "loop measure did not decrease");
}
return v_same;
}
static bool sl_same_headers(const Compiler * v_self, const Compiler * v_prior) {
(void)v_self;
(void)v_prior;
size_t t_11;
size_t t_20;
size_t t_42;
size_t t_53;
size_t t_59;
size_t t_97;
size_t t_122;
bool v_same = ((t_11 = sl_generic_count(v_self), (t_11==sl_generic_count(v_prior))) && (t_20 = v_self->f_header_count, (t_20==v_prior->f_header_count)));
(void)v_same;
size_t v_i = ((size_t)0);
(void)v_i;
while ((v_same && (v_i<sl_generic_count(v_self)))) {
size_t before = (t_42 = sl_generic_count(v_self), sub(t_42, v_i));
v_same = (t_53 = sl_generic_at(v_self, v_i), t_59 = sl_generic_at(v_prior, v_i), sl_same_declaration(v_self, v_prior, t_53, t_59, false));
v_i = add(v_i, ((size_t)1));
require((t_42 = sl_generic_count(v_self), sub(t_42, v_i)) < before, "loop measure did not decrease");
}
size_t v_program = sl_root(v_self);
(void)v_program;
size_t v_base = sl_root(v_prior);
(void)v_base;
v_i = ((size_t)0);
while ((v_same && (v_i<v_self->f_header_count))) {
size_t before = (t_97 = v_self->f_header_count, sub(t_97, v_i));
size_t v_id = sl_child(v_self, v_program, v_i);
(void)v_id;
v_same = (t_122 = sl_child(v_prior, v_base, v_i), sl_same_declaration(v_self, v_prior, v_id, t_122, sl_is_kind(v_self, v_id, sl_KFunction())));
v_i = add(v_i, ((size_t)1));
require((t_97 = v_self->f_header_count, sub(t_97, v_i)) < before, "loop measure did not decrease");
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
size_t t_62;
Bytes t_111;
size_t v_j = (t_13 = sl_signature_end(v_self, v_id), add(t_13, ((size_t)1)));
(void)v_j;
bool v_needed = false;
(void)v_needed;
while (((!v_needed) && (v_j<v_id))) {
size_t before = sub(v_id, v_j);
if (t_39 = sl_template_of(v_self, v_j), (t_39!=((size_t)0))) {
{
v_needed = true;
}
} else {
if (sl_is_kind(v_self, v_j, sl_KVariable())) {
{
v_needed = (t_62 = sl_number_of(v_self, sl_child(v_self, v_j, ((size_t)0))), (t_62!=((size_t)0)));
}
} else {
if (sl_is_kind(v_self, v_j, sl_KCall())) {
{
size_t v_name = sl_child(v_self, v_j, ((size_t)0));
(void)v_name;
size_t v_target = sl_number_of(v_self, v_name);
(void)v_target;
v_needed = ((!sl_plain_call(v_self, v_name)) || ((v_target!=((size_t)0)) && ((!sl_is_kind(v_self, v_target, sl_KFunction())) || (t_111 = sl_text(v_self, v_name), !equal(t_111, sl_spelling(v_self, v_target, ((size_t)0)))))));
}
} else {
}
}
}
v_j = add(v_j, ((size_t)1));
require(sub(v_id, v_j) < before, "loop measure did not decrease");
}
return v_needed;
}
static void sl_reuse_definitions(Compiler * v_self) {
(void)v_self;
size_t t_23;
bool t_110;
size_t t_105;
bool t_161;
size_t t_156;
size_t t_174;
size_t t_185;
size_t t_196;
bool t_247;
size_t t_243;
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
(t_110 = ((v_k<(v_prior->f_definitions).len) && (t_105 = (SL_VEC_AT(ty_Definition, v_prior->f_definitions, (v_k))).f_node, (t_105==v_previous))), sl_ensure(t_110, SL_BYTES("mismatched base definitions")));
ty_Definition v_def = SL_VEC_AT(ty_Definition, v_prior->f_definitions, (v_k));
(void)v_def;
v_k = add(v_k, ((size_t)1));
if ((sl_same_declaration(v_self, v_prior, v_id, v_previous, false) && ((sl_compiler_mode(v_self) && (!v_discovered)) || (!sl_needs_binding_pass(v_prior, v_previous))))) {
{
(t_161 = (t_156 = v_def.f_start, (t_156<v_def.f_end)), sl_ensure(t_161, SL_BYTES("empty definition in checked base")));
SL_VEC_SET(Bytes, &v_self->f_cache, (v_id), ((t_174 = v_def.f_start, slice(v_output, t_174, v_def.f_end))));
{
size_t value = (t_185 = v_self->f_reused, add(t_185, ((size_t)1)));
v_self->f_reused = value;
}
if (sl_compiler_mode(v_self)) {
{
{
size_t v_j = (t_196 = sl_signature_end(v_self, v_id), add(t_196, ((size_t)1)));
size_t stop = v_id;
for (; v_j < stop; ++v_j) {
{
size_t pos = v_j;
bool value = true;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_sealed = value;
}
}}
}
} else {
}
}
} else {
}
}
} else {
}
}}
{
size_t v_i = v_k;
size_t stop = (v_prior->f_definitions).len;
for (; v_i < stop; ++v_i) {
(t_247 = (t_243 = sl_template_of(v_prior, (SL_VEC_AT(ty_Definition, v_prior->f_definitions, (v_i))).f_node), (t_243!=((size_t)0))), sl_ensure(t_247, SL_BYTES("unmatched base definition")));
}}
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
sl_reuse_definitions(v_self);
} else {
}
}
} else {
}
}
} else {
}
}
static Bytes sl_cached(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
if (v_id<(v_self->f_cache).len) {
sl_check_node(v_self, v_id);
} else {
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
} else {
}
}
}
require(v_fuel < before, "loop measure did not decrease");
}
}
}
static Words sl_recursive_functions(const Compiler * v_self, size_t v_file) {
(void)v_self;
(void)v_file;
size_t t_13;
size_t t_104;
size_t t_226;
size_t t_261;
size_t t_281;
size_t t_307;
size_t t_327;
size_t v_n = (t_13 = sl_arity(v_self, v_file), add(t_13, ((size_t)1)));
(void)v_n;
Words v_indices = sl_words((v_self->f_nodes).len);
(void)v_indices;
ty_CallEdges v_graph = sl_call_edges(v_n);
(void)v_graph;
ty_CallEdges v_reverse = sl_call_edges(v_n);
(void)v_reverse;
Words v_guarded = sl_words(v_n);
(void)v_guarded;
{
size_t v_i = ((size_t)1);
size_t stop = v_n;
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_file, sub(v_i, ((size_t)1)));
(void)v_d;
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
sl_word_set(v_indices, v_d, v_i);
} else {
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
size_t v_j = (t_104 = sl_signature_end(v_self, v_d), add(t_104, ((size_t)1)));
size_t stop = v_d;
for (; v_j < stop; ++v_j) {
if (sl_is_kind(v_self, v_j, sl_KCall())) {
{
size_t v_target = sl_number_of(v_self, sl_child(v_self, v_j, ((size_t)0)));
(void)v_target;
if (v_target!=((size_t)0)) {
{
size_t v_next = sl_word_get(v_indices, v_target);
(void)v_next;
if (((v_next==v_i) || sl_is_kind(v_self, v_target, sl_KCallback()))) {
sl_word_set(v_guarded, v_i, ((size_t)1));
} else {
if (v_next!=((size_t)0)) {
{
sl_add_edge(v_graph, v_i, v_next);
sl_add_edge(v_reverse, v_next, v_i);
}
} else {
}
}
}
} else {
}
}
} else {
}
}}
}
} else {
}
}}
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
if (t_226 = sl_word_get(v_seen, v_i), (t_226==((size_t)0))) {
sl_finish_order(v_graph, v_seen, v_stack, v_order, v_i);
} else {
}
}}
Words v_marked = sl_words(v_n);
(void)v_marked;
Words v_component = sl_words(((size_t)0));
(void)v_component;
while (t_261 = sl_word_len(v_order), (t_261>((size_t)0))) {
size_t before = sl_word_len(v_order);
size_t v_id = sl_word_pop(v_order);
(void)v_id;
if (t_281 = sl_word_get(v_marked, v_id), (t_281==((size_t)0))) {
{
sl_word_truncate(v_component, ((size_t)0));
sl_finish_order(v_reverse, v_marked, v_stack, v_component, v_id);
if (t_307 = sl_word_len(v_component), (t_307>((size_t)1))) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_word_len(v_component);
for (; v_i < stop; ++v_i) {
(t_327 = sl_word_get(v_component, v_i), sl_word_set(v_guarded, t_327, ((size_t)1)));
}}
}
} else {
}
}
} else {
}
require(sl_word_len(v_order) < before, "loop measure did not decrease");
}
return v_guarded;
}
static void sl_recursion_wrapper(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_56;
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
sl_write(v_self, SL_BYTES("void"));
} else {
}
sl_forward_args(v_self, v_params, true);
sl_write(v_self, ((v_i==((size_t)0)) ? SL_BYTES(");\n") : SL_BYTES(") {\n")));
}}
sl_write(v_self, SL_BYTES("slop_stack_enter(\"recursion limit exceeded in "));
sl_write(v_self, sl_original(v_self, sl_child(v_self, v_id, ((size_t)0))));
sl_write(v_self, SL_BYTES("\");\n"));
if ((!sl_same_type(v_result, sl_TUnit()))) {
{
sl_write_type(v_self, v_result);
sl_write(v_self, SL_BYTES(" value = "));
}
} else {
}
sl_render(v_self, v_id, SL_BYTES("slop_body_$0("));
sl_forward_args(v_self, v_params, false);
sl_write(v_self, SL_BYTES(");\nslop_stack_leave();\n"));
if ((!sl_same_type(v_result, sl_TUnit()))) {
sl_write(v_self, SL_BYTES("return value;\n"));
} else {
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
sl_write(v_self, SL_BYTES(", "));
} else {
}
if (v_declare_types) {
{
sl_write_type(v_self, sl_param_type(v_self, v_group));
sl_write(v_self, (sl_is_kind(v_self, v_group, sl_KExclusive()) ? SL_BYTES(" *") : SL_BYTES(" ")));
}
} else {
}
sl_write(v_self, SL_BYTES("v_"));
sl_write(v_self, sl_spelling(v_self, v_group, v_j));
}}
}}
}
}
static void sl_emit_guards(Compiler * v_self, size_t v_file) {
(void)v_self;
(void)v_file;
size_t t_47;
{
Words v_guarded = sl_recursive_functions(v_self, v_file);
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
if (t_47 = sl_word_get(v_guarded, SL_NEXT_PROVEN(v_i, ((size_t)1))), (t_47==((size_t)0))) {
sl_render(v_self, v_d, SL_BYTES("#define slop_body_$0 sl_$0\n"));
} else {
{
if ((!v_header)) {
{
sl_write(v_self, SL_BYTES("#include \"recursion.h\"\n"));
v_header = true;
}
} else {
}
sl_recursion_wrapper(v_self, v_d);
}
}
}
} else {
}
}}
}
}
static void sl_index_declaration(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_d);
(void)v_k;
bool v_value = sl_same_kind(v_k, sl_KFunction());
(void)v_value;
if (((((v_value || sl_same_kind(v_k, sl_KTags())) || sl_same_kind(v_k, sl_KRecord())) || sl_same_kind(v_k, sl_KCallback())) || sl_same_kind(v_k, sl_KTypeApply()))) {
{
WordMap v_table = (v_value ? v_self->f_functions : v_self->f_types);
(void)v_table;
Bytes v_name = (sl_same_kind(v_k, sl_KTypeApply()) ? sl_text(v_self, v_d) : sl_spelling(v_self, v_d, ((size_t)0)));
(void)v_name;
if ((!sl_map_has(v_table, v_name))) {
sl_map_put(v_table, v_name, v_d);
} else {
}
}
} else {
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
size_t v_i = (sl_compiler_mode(v_self) ? ((size_t)1) : ((size_t)0));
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
size_t t_28;
WordMap t_38;
{
SL_VEC_PUSH(ty_Signature, &v_self->f_signatures, ((t_28 = (v_self->f_parameters).len, sl_Signature(v_name, v_result, t_28, ((size_t)0), v_receiver))));
(t_38 = v_self->f_signature_ids, sl_map_put(t_38, v_name, (v_self->f_signatures).len));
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
v_decl = v_symbol.f_decl;
}
} else {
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
{
(t_27 = (v_file<(v_self->f_modules).len), sl_ensure(t_27, SL_BYTES("module index out of range")));
size_t v_previous = (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_bindings;
(void)v_previous;
SL_VEC_PUSH(ty_Symbol, &v_self->f_symbols, (sl_Symbol(v_name, v_types, v_decl, v_previous)));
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
static void sl_store_node(Compiler * v_self, Bytes v_name, size_t v_start, size_t v_end, size_t v_count) {
(void)v_self;
(void)v_name;
(void)v_start;
(void)v_end;
(void)v_count;
{
ty_NodeKind v_kind = sl_parse_kind(v_name);
(void)v_kind;
if (sl_same_kind(v_kind, sl_KInvalid())) {
sl_syntax_issue(v_self, SL_BYTES("syntax"), v_start, v_end, SL_BYTES("unknown syntax node kind"));
} else {
sl_append_node(v_self, v_kind, v_start, v_end, v_count);
}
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
size_t t_122;
size_t t_163;
size_t t_213;
{
size_t v_base = (t_19 = (v_self->f_stack).len, sub(t_19, v_count));
(void)v_base;
if (sl_same_kind(v_kind, sl_KPublic())) {
{
(t_36 = (v_count==((size_t)1)), sl_ensure(t_36, SL_BYTES("invalid public declaration")));
size_t v_id = SL_VEC_AT(size_t, v_self->f_stack, (v_base));
(void)v_id;
{
size_t pos = v_id;
bool value = true;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_exported = value;
}
if ((v_self->f_config).f_spans) {
{
{
size_t pos = v_id;
ty_NodeFact value = sl_NumberFact(v_start);
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_fact = value;
}
}
} else {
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
size_t v_item = SL_VEC_AT(size_t, v_self->f_stack, (v_i));
(void)v_item;
SL_VEC_PUSH(size_t, &v_self->f_children, (v_item));
size_t v_depth = (t_122 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_item))).f_height, add(t_122, ((size_t)1)));
(void)v_depth;
if (v_depth>v_height) {
{
v_height = v_depth;
}
} else {
}
}}
if (v_height>sl_parser_limit()) {
sl_syntax_issue(v_self, SL_BYTES("limit"), v_start, v_end, SL_BYTES("tree depth"));
} else {
}
while (t_163 = (v_self->f_stack).len, (t_163>v_base)) {
size_t before = (v_self->f_stack).len;
size_t v_removed = SL_VEC_POP(size_t, &v_self->f_stack);
(void)v_removed;
require((v_self->f_stack).len < before, "loop measure did not decrease");
}
size_t v_index = (v_self->f_nodes).len;
(void)v_index;
SL_VEC_PUSH(ty_SyntaxNode, &v_self->f_nodes, ((t_213 = v_self->f_current_file, sl_SyntaxNode(v_kind, v_start, v_end, v_first, v_count, v_height, false, false, sl_NoFact(), ((size_t)0), t_213, ((size_t)0), SL_BYTES(""), ((size_t)0), ((size_t)0)))));
SL_VEC_PUSH(size_t, &v_self->f_stack, (v_index));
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
return SL_VEC_AT(size_t, v_self->f_stack, (((size_t)0)));
}
static size_t sl_module_count(const Compiler * v_self) {
(void)v_self;
return (v_self->f_modules).len;
}
static size_t sl_module_root(const Compiler * v_self, size_t v_file) {
(void)v_self;
(void)v_file;
return (SL_VEC_AT(ty_SourceFile, v_self->f_modules, (v_file))).f_root;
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
static Bytes sl_kind_name(ty_NodeKind v_k) {
(void)v_k;
{
ty_NodeKind t_308 = v_k;
switch (t_308.tag) {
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
default: abort();
}}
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
size_t t_40;
sl_check_node(v_self, v_n);
(t_26 = (v_i<(SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_count), sl_ensure(t_26, SL_BYTES("child index out of range")));
return SL_VEC_AT(size_t, v_self->f_children, ((t_40 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_first, add(t_40, v_i))));
}
static size_t sl_module_of(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_file;
}
static size_t sl_use_target(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_target;
}
static bool sl_is_public(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_exported;
}
static size_t sl_source_start(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_start;
}
static size_t sl_source_end(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_end;
}
static Bytes sl_original(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
size_t t_25;
Bytes v_src = sl_node_source(v_self, sl_module_of(v_self, v_n));
(void)v_src;
return (t_25 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_start, slice(v_src, t_25, (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_end));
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
bool t_71;
size_t t_67;
size_t t_82;
{
{
size_t value = ((v_n==((size_t)0)) ? ((size_t)0) : sl_child(v_self, v_n, ((size_t)0)));
v_self->f_local_base = value;
}
if ((sl_index_mode(v_self) || (v_self->f_config).f_session)) {
{
size_t v_pos = sl_buf_size(v_self->f_output);
(void)v_pos;
if (v_n!=((size_t)0)) {
SL_VEC_PUSH(ty_Definition, &v_self->f_definitions, (sl_Definition(v_n, v_pos, ((size_t)0))));
} else {
{
(t_71 = (t_67 = (v_self->f_definitions).len, (t_67>((size_t)0))), sl_ensure(t_71, SL_BYTES("missing definition")));
{
size_t pos = (t_82 = (v_self->f_definitions).len, sub(t_82, ((size_t)1)));
size_t value = v_pos;
SL_STATE_SLOT(ty_Definition, v_self->f_definitions, pos).f_end = value;
}
}
}
}
} else {
}
}
}
static size_t sl_relative_id(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return sub(v_n, v_self->f_local_base);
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
size_t t_222;
size_t t_241;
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
(t_66 = sl_child(v_self, v_pattern, ((size_t)1)), t_70 = sl_element(v_actual), sl_infer_projected(v_self, v_site, t_66, t_70, v_source, v_projection));
} else {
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
} else {
}
}
}
} else {
}
}
}
} else {
{
size_t v_key = sl_formal(v_self, v_d, sl_text(v_self, v_pattern));
(void)v_key;
if (((v_key!=((size_t)0)) && (v_projection!=((size_t)0)))) {
(t_222 = sl_child(v_self, v_projection, v_key), sl_infer_pattern(v_self, v_site, t_222, v_actual, v_source));
} else {
if (v_key!=((size_t)0)) {
(t_241 = sub(v_key, ((size_t)1)), sl_bind_type(v_self, v_site, t_241, v_actual, v_source));
} else {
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
ty_Type t_71;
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
v_missing = ((v_key!=((size_t)0)) && (t_71 = sl_type_argument(v_self, v_site, sub(v_key, ((size_t)1))), sl_same_type(t_71, sl_TUnknown())));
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
} else {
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
} else {
}
if (v_all) {
{
v_complete = true;
if (v_rank<v_best) {
{
v_best = v_rank;
}
} else {
}
}
} else {
}
}
} else {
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
ty_Type t_124;
size_t t_173;
size_t t_199;
size_t t_238;
size_t t_274;
size_t t_364;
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
bool v_implicit = ((((t_93 = sl_arity(v_self, v_id), (t_93==v_count)) && (v_count>((size_t)0))) && (t_114 = (t_111 = sl_child(v_self, v_groups, ((size_t)0)), sl_spelling(v_self, t_111, ((size_t)0))), equal(t_114, SL_BYTES("self")))) && (!(t_124 = sl_binding_type(v_self, SL_BYTES("self")), sl_same_type(t_124, sl_TUnknown()))));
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
size_t v_pattern = sl_child(v_self, v_group, (t_173 = sl_arity(v_self, v_group), sub(t_173, ((size_t)1))));
(void)v_pattern;
size_t v_keys = ((size_t)0);
(void)v_keys;
{
size_t v_j = ((size_t)0);
size_t stop = sl_arity(v_self, v_types);
for (; v_j < stop; ++v_j) {
if (sl_mentions(v_self, v_pattern, (t_199 = sl_child(v_self, v_types, v_j), sl_spelling(v_self, t_199, ((size_t)0))))) {
{
v_keys = add(v_keys, ((size_t)1));
}
} else {
}
}}
bool v_guides = ((v_key!=((size_t)0)) && sl_mentions(v_self, v_pattern, sl_text(v_self, v_result)));
(void)v_guides;
{
size_t v_j = ((size_t)0);
size_t stop = (t_238 = sl_arity(v_self, v_group), sub(t_238, ((size_t)1)));
for (; v_j < stop; ++v_j) {
if (((v_keys>((size_t)0)) && (v_index<sl_arity(v_self, v_id)))) {
{
size_t v_rank = ((v_index==((size_t)0)) ? ((size_t)0) : (v_guides ? (t_274 = sl_child(v_self, v_id, v_index), sl_projected_priority(v_self, t_274, v_pattern, v_result)) : sl_priority(v_self, sl_child(v_self, v_id, v_index))));
(void)v_rank;
if (v_rank>v_worst) {
{
v_worst = v_rank;
}
} else {
}
if (((v_keys==sl_arity(v_self, v_types)) || v_guides)) {
{
v_complete = true;
if (v_rank<v_best) {
{
v_best = v_rank;
}
} else {
}
}
} else {
}
}
} else {
}
v_index = add(v_index, ((size_t)1));
}}
}}
return ((v_direct && (v_key==((size_t)0))) ? ((size_t)0) : (v_complete ? v_best : ((t_364 = sl_arity(v_self, v_id), (t_364==((size_t)1))) ? ((size_t)3) : v_worst)));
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
size_t t_78;
size_t t_140;
size_t t_162;
ty_Type t_181;
size_t t_196;
size_t t_207;
size_t t_234;
size_t t_259;
size_t t_315;
size_t t_312;
size_t t_345;
size_t t_363;
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
size_t v_rank = ((size_t)0);
(void)v_rank;
if (sl_same_kind(v_k, sl_KNumber())) {
{
v_rank = ((size_t)2);
}
} else {
if (sl_needs_context(v_self, v_id)) {
{
v_rank = ((size_t)3);
}
} else {
if (sl_same_kind(v_k, sl_KMinus())) {
{
size_t v_inner = sl_priority(v_self, sl_child(v_self, v_id, ((size_t)0)));
(void)v_inner;
v_rank = ((v_inner==((size_t)2)) ? ((size_t)1) : v_inner);
}
} else {
if (((sl_same_kind(v_k, sl_KBranch()) && ((t_78 = sl_generic_count(v_self), (t_78!=((size_t)0))) || (!sl_compiler_mode(v_self)))) || ((!sl_compiler_mode(v_self)) && ((sl_same_kind(v_k, sl_KAdd()) || sl_same_kind(v_k, sl_KSub())) || sl_same_kind(v_k, sl_KBinary()))))) {
{
size_t v_left = sl_priority(v_self, sl_child(v_self, v_id, (sl_same_kind(v_k, sl_KBranch()) ? ((size_t)1) : ((size_t)0))));
(void)v_left;
size_t v_right = sl_priority(v_self, sl_child(v_self, v_id, (t_140 = sl_arity(v_self, v_id), sub(t_140, ((size_t)1)))));
(void)v_right;
v_rank = ((v_left<v_right) ? v_left : v_right);
}
} else {
if (t_162 = sl_generic_count(v_self), (t_162!=((size_t)0))) {
{
if ((sl_same_kind(v_k, sl_KVariable()) && (t_181 = sl_binding_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))), sl_same_type(t_181, sl_TUnknown())))) {
{
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_name;
size_t v_target = ((t_196 = sl_module_count(v_self), (t_196==((size_t)0))) ? ((size_t)0) : (t_207 = sl_module_of(v_self, v_id), sl_lookup(v_self, t_207, v_name, false)));
(void)v_target;
Bytes v_key = ((v_target==((size_t)0)) ? v_name : sl_spelling(v_self, v_target, ((size_t)0)));
(void)v_key;
if (t_234 = sl_callable_template(v_self, v_key), (t_234!=((size_t)0))) {
{
v_rank = ((size_t)3);
}
} else {
}
}
} else {
if ((sl_same_kind(v_k, sl_KCall()) && (t_259 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_259, sl_KName())))) {
{
size_t v_d = sl_callable_template(v_self, sl_spelling(v_self, v_id, ((size_t)0)));
(void)v_d;
if (((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KFunction()))) {
{
v_rank = sl_function_priority(v_self, v_id, v_d);
}
} else {
if ((((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KRecord())) && (t_315 = (t_312 = sl_arity(v_self, v_id), add(t_312, ((size_t)1))), (t_315==sl_arity(v_self, v_d))))) {
{
v_rank = sl_record_priority(v_self, v_id, v_d, v_pattern, v_result);
}
} else {
if (v_d!=((size_t)0)) {
{
if (((t_345 = sl_arity(v_self, v_id), (t_345==((size_t)1))) || (sl_is_kind(v_self, v_d, sl_KTags()) && (t_363 = sl_arity(v_self, sl_child(v_self, v_d, ((size_t)1))), (t_363>((size_t)1)))))) {
{
v_rank = ((size_t)3);
}
} else {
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
} else {
}
}}
}
} else {
}
}
}
}
} else {
}
}
}
} else {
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
size_t t_139;
size_t t_176;
ty_Type t_180;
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
if ((!sl_same_type(v_t, sl_TUnknown()))) {
(t_139 = sub(v_i, ((size_t)1)), sl_bind_type(v_self, v_arg, t_139, v_t, v_part));
} else {
}
}
} else {
if ((!sl_unbound(v_self, v_site, v_part))) {
{
sl_copy_pattern(v_self, v_site, v_part);
size_t v_copy = sl_copied_pattern(v_self);
(void)v_copy;
sl_concrete_type(v_self, v_copy);
(t_176 = sub(v_i, ((size_t)1)), t_180 = sl_type_at(v_self, v_copy), sl_bind_type(v_self, v_arg, t_176, t_180, v_part));
}
} else {
}
}
}}
}
} else {
}
}
} else {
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
size_t t_74;
{
if (t_15 = sl_template_of(v_self, v_first), (t_15==((size_t)0))) {
sl_begin_types(v_self, v_first, v_d);
} else {
}
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_first);
for (; v_i < stop; ++v_i) {
size_t v_field = (t_45 = sl_child(v_self, v_d, SL_NEXT_PROVEN(v_i, ((size_t)1))), sl_child(v_self, t_45, ((size_t)1)));
(void)v_field;
(t_60 = sl_child(v_self, v_first, v_i), sl_infer_argument(v_self, v_first, v_field, t_60, v_pass));
(t_74 = sl_child(v_self, v_peer, v_i), sl_infer_argument(v_self, v_first, v_field, t_74, v_pass));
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
size_t stop = ((size_t)2);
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
sl_share_fields(v_self, v_first, v_peer, v_d, v_pass);
} else {
}
}
} else {
}
}}
}}
}}
}
} else {
}
}
} else {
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
bool t_55;
size_t t_51;
size_t t_73;
bool t_120;
ty_Type t_105;
size_t t_113;
size_t t_141;
ty_Type t_147;
size_t t_162;
ty_Type t_166;
{
(t_18 = sl_is_kind(v_self, v_arg, sl_KVariable()), sl_need(v_self, t_18, v_arg, SL_BYTES("expected a named callback")));
size_t v_leaf = sl_child(v_self, v_arg, ((size_t)0));
(void)v_leaf;
ty_Type v_local = sl_binding_type(v_self, sl_text(v_self, v_leaf));
(void)v_local;
if ((!sl_same_type(v_local, sl_TUnknown()))) {
{
(t_55 = (t_51 = sl_callback_id(v_self, v_local), (t_51!=((size_t)0))), sl_need(v_self, t_55, v_arg, SL_BYTES("expected a named callback")));
sl_infer_pattern(v_self, v_site, v_pattern, v_local, v_arg);
}
} else {
{
if (t_73 = sl_module_count(v_self), (t_73>((size_t)0))) {
sl_resolve_value(v_self, v_leaf, sl_KCall());
} else {
}
Bytes v_name = sl_text(v_self, v_leaf);
(void)v_name;
size_t v_args = sl_child(v_self, v_target, ((size_t)2));
(void)v_args;
(t_120 = ((!(t_105 = sl_return_type(v_self, v_name), sl_same_type(t_105, sl_TUnknown()))) && (t_113 = sl_arg_count(v_self, v_name), (t_113==sl_arity(v_self, v_args)))), sl_need(v_self, t_120, v_arg, SL_BYTES("callback signature mismatch")));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_args);
for (; v_i < stop; ++v_i) {
(t_141 = sl_child(v_self, v_args, v_i), t_147 = sl_argument_type(v_self, v_name, v_i), sl_infer_projected(v_self, v_site, t_141, t_147, v_arg, v_pattern));
}}
(t_162 = sl_child(v_self, v_target, ((size_t)3)), t_166 = sl_return_type(v_self, v_name), sl_infer_projected(v_self, v_site, t_162, t_166, v_arg, v_pattern));
}
}
}
}
static void sl_infer_argument(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_arg, size_t v_pass) {
(void)v_self;
(void)v_site;
(void)v_pattern;
(void)v_arg;
(void)v_pass;
ty_Type t_16;
size_t t_30;
size_t t_128;
ty_Type t_172;
{
if ((((t_16 = sl_inferred_type(v_self, v_arg), sl_same_type(t_16, sl_TUnknown())) && sl_unbound(v_self, v_site, v_pattern)) && (t_30 = sl_priority(v_self, v_arg), (t_30==v_pass)))) {
{
size_t v_target = (sl_is_kind(v_self, v_pattern, sl_KTypeApply()) ? sl_template_type(v_self, sl_spelling(v_self, v_pattern, ((size_t)0))) : ((size_t)0));
(void)v_target;
if (((v_target!=((size_t)0)) && sl_is_kind(v_self, v_target, sl_KCallback()))) {
sl_infer_provider(v_self, v_site, v_pattern, v_arg, v_target);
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
if ((v_storage && (t_128 = sl_path_parts(v_self, v_arg), (t_128>((size_t)0))))) {
sl_check_named_path(v_self, v_arg);
} else {
{
sl_share_arguments(v_self, v_site, v_pattern, v_arg);
sl_guide_constructor(v_self, v_site, v_pattern, v_arg);
sl_check(v_self, v_arg, sl_TUnknown());
}
}
}
}
(t_172 = sl_inferred_type(v_self, v_arg), sl_infer_pattern(v_self, v_site, v_pattern, t_172, v_arg));
}
}
}
} else {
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
size_t t_121;
ty_Type t_135;
size_t t_162;
size_t t_158;
ty_Type t_168;
size_t t_211;
size_t t_223;
size_t t_243;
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
if ((!sl_same_type(v_want, sl_TUnknown()))) {
(t_121 = sl_child(v_self, v_d, ((size_t)3)), sl_infer_pattern(v_self, v_site, t_121, v_want, v_site));
} else {
}
if ((v_skip && (!(t_135 = sl_binding_type(v_self, SL_BYTES("self")), sl_same_type(t_135, sl_TUnknown()))))) {
{
size_t v_g = sl_child(v_self, v_params, ((size_t)0));
(void)v_g;
(t_162 = sl_child(v_self, v_g, (t_158 = sl_arity(v_self, v_g), sub(t_158, ((size_t)1)))), t_168 = sl_read_type(sl_binding_type(v_self, SL_BYTES("self"))), sl_infer_pattern(v_self, v_site, t_162, t_168, v_site));
}
} else {
}
{
size_t v_pass = ((size_t)0);
size_t stop = ((size_t)4);
for (; v_pass < stop; ++v_pass) {
size_t v_index = (v_skip ? ((size_t)0) : ((size_t)1));
(void)v_index;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_group = sl_child(v_self, v_params, v_i);
(void)v_group;
size_t v_pattern = sl_child(v_self, v_group, (t_211 = sl_arity(v_self, v_group), sub(t_211, ((size_t)1))));
(void)v_pattern;
{
size_t v_j = ((size_t)0);
size_t stop = (t_223 = sl_arity(v_self, v_group), sub(t_223, ((size_t)1)));
for (; v_j < stop; ++v_j) {
if (v_index>((size_t)0)) {
(t_243 = sl_child(v_self, v_site, v_index), sl_infer_argument(v_self, v_site, v_pattern, t_243, v_pass));
} else {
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
bool t_91;
size_t t_85;
size_t t_100;
size_t t_118;
size_t t_124;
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
} else {
}
if (v_variant!=((size_t)0)) {
{
size_t v_item = sl_child(v_self, v_d, add(v_variant, ((size_t)1)));
(void)v_item;
(t_91 = (t_85 = sl_arity(v_self, v_site), (t_85==sl_arity(v_self, v_item))), sl_need(v_self, t_91, v_site, SL_BYTES("wrong number of constructor arguments")));
if (t_100 = sl_arity(v_self, v_item), (t_100==((size_t)2))) {
{
{
size_t v_pass = ((size_t)0);
size_t stop = ((size_t)4);
for (; v_pass < stop; ++v_pass) {
(t_118 = sl_child(v_self, v_item, ((size_t)1)), t_124 = sl_child(v_self, v_site, ((size_t)1)), sl_infer_argument(v_self, v_site, t_118, t_124, v_pass));
}}
}
} else {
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
(t_179 = (t_176 = sl_child(v_self, v_d, SL_NEXT_PROVEN(v_i, ((size_t)1))), sl_child(v_self, t_176, ((size_t)1))), t_185 = sl_child(v_self, v_site, v_i), sl_infer_argument(v_self, v_site, t_179, t_185, v_pass));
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
ty_Type t_35;
ty_Type t_53;
ty_Span t_64;
Bytes t_72;
Bytes t_78;
{
(t_25 = (!sl_is_kind(v_self, v_arg, sl_KBorrowMut())), sl_need(v_self, t_25, v_arg, SL_BYTES("unexpected mut argument")));
if ((t_35 = sl_inferred_type(v_self, v_arg), sl_same_type(t_35, sl_TUnknown()))) {
sl_check_as(v_self, v_arg, v_t, v_name, v_index);
} else {
if ((!(t_53 = sl_inferred_type(v_self, v_arg), sl_same_type(t_53, v_t)))) {
(t_64 = sl_source_span(v_self, sl_NodeId(v_arg)), t_72 = sl_diagnostic_type(v_self, v_t), t_78 = sl_diagnostic_type(v_self, sl_inferred_type(v_self, v_arg)), sl_report(v_self, t_64, SL_BYTES("argument_type"), SL_BYTES("type mismatch"), t_72, t_78, v_name, v_index));
} else {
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
sl_begin_types(v_self, v_site, v_d);
} else {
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
(t_202 = sl_child(v_self, v_site, ((size_t)1)), t_208 = sl_child_type(v_self, v_item, ((size_t)1)), sl_concrete_argument(v_self, t_202, t_208, v_name, ((size_t)1)));
} else {
}
sl_rename_node(v_self, v_callee, v_name);
sl_set_fact(v_self, v_callee, sl_GenericCase());
if (sl_is_kind(v_self, v_site, sl_KCall())) {
sl_set_receiver(v_self, v_site, false);
} else {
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
} else {
}
sl_write(v_self, SL_BYTES("})"));
}
}
static ty_IntegerSpec sl_integer_spec(ty_Type v_t, bool v_small) {
(void)v_t;
(void)v_small;
Bytes t_22;
return (sl_same_type(v_t, sl_TUsize()) ? (t_22 = (v_small ? SL_BYTES("4294967295") : SL_BYTES("18446744073709551615")), sl_IntegerSpec(t_22, SL_BYTES(""))) : (sl_same_type(v_t, sl_TU8()) ? sl_IntegerSpec(SL_BYTES("255"), SL_BYTES("")) : (sl_same_type(v_t, sl_TU16()) ? sl_IntegerSpec(SL_BYTES("65535"), SL_BYTES("")) : (sl_same_type(v_t, sl_TU32()) ? sl_IntegerSpec(SL_BYTES("4294967295"), SL_BYTES("")) : (sl_same_type(v_t, sl_TU64()) ? sl_IntegerSpec(SL_BYTES("18446744073709551615"), SL_BYTES("")) : (sl_same_type(v_t, sl_TI8()) ? sl_IntegerSpec(SL_BYTES("127"), SL_BYTES("128")) : (sl_same_type(v_t, sl_TI16()) ? sl_IntegerSpec(SL_BYTES("32767"), SL_BYTES("32768")) : (sl_same_type(v_t, sl_TI32()) ? sl_IntegerSpec(SL_BYTES("2147483647"), SL_BYTES("2147483648")) : (sl_same_type(v_t, sl_TI64()) ? sl_IntegerSpec(SL_BYTES("9223372036854775807"), SL_BYTES("9223372036854775808")) : (sl_same_type(v_t, sl_TIsize()) ? (v_small ? sl_IntegerSpec(SL_BYTES("2147483647"), SL_BYTES("2147483648")) : sl_IntegerSpec(SL_BYTES("9223372036854775807"), SL_BYTES("9223372036854775808"))) : sl_IntegerSpec(SL_BYTES(""), SL_BYTES(""))))))))))));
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
return ((sl_same_type(v_t, sl_TUsize()) || sl_same_type(v_t, sl_TF64())) || ((!sl_compiler_mode(v_self)) && sl_integer_type(v_t)));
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
sl_annotate(v_self, v_literal, v_t);
} else {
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
(t_85 = (sl_signed_integer(v_t) || sl_same_type(v_t, sl_TF64())), sl_need(v_self, t_85, v_id, SL_BYTES("negation requires a signed integer or f64")));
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
(t_79 = sl_source_span(v_self, sl_NodeId(v_arg)), t_89 = sl_diagnostic_type(v_self, v_t), sl_report(v_self, t_79, SL_BYTES("argument_type"), SL_BYTES("type mismatch"), SL_BYTES("integer"), t_89, v_name, ((size_t)1)));
} else {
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
if ((sl_compiler_mode(v_self) || ((sl_same_type(v_t, sl_TUsize()) && (!sl_fits(v_s, SL_BYTES("0")))) && sl_fits(v_s, SL_BYTES("9223372036854775807"))))) {
sl_decimal(v_self, v_s);
} else {
{
size_t v_i = ((size_t)0);
(void)v_i;
while (((t_71 = add(v_i, ((size_t)1)), (t_71<v_s.len)) && (t_80 = at(v_s, v_i), (t_80==((size_t)48))))) {
size_t before = sub(v_s.len, v_i);
v_i = add(v_i, ((size_t)1));
require(sub(v_s.len, v_i) < before, "loop measure did not decrease");
}
Bytes v_digits = slice(v_s, v_i, v_s.len);
(void)v_digits;
sl_render(v_self, v_id, SL_BYTES("(($T){"));
if ((v_negative && equal(v_digits, SL_BYTES("9223372036854775808")))) {
sl_write(v_self, SL_BYTES("INT64_MIN"));
} else {
if ((sl_same_type(v_t, sl_TU64()) || sl_same_type(v_t, sl_TUsize()))) {
{
sl_write(v_self, SL_BYTES("UINT64_C("));
sl_write(v_self, v_digits);
sl_write(v_self, SL_BYTES(")"));
}
} else {
{
if (v_negative) {
sl_write(v_self, SL_BYTES("-"));
} else {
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
static void sl_emit_integer_op(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_27;
Bytes t_90;
Bytes t_106;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if ((sl_same_kind(v_k, sl_KMinus()) && (t_27 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_27, sl_KNumber())))) {
sl_emit_integer_literal(v_self, v_id, true);
} else {
{
sl_write(v_self, SL_BYTES("slop_int_"));
sl_write(v_self, sl_type_key(sl_inferred_type(v_self, v_id)));
if (sl_same_kind(v_k, sl_KMinus())) {
sl_render(v_self, v_id, SL_BYTES("_neg($0)"));
} else {
if (sl_same_kind(v_k, sl_KAdd())) {
sl_render(v_self, v_id, SL_BYTES("_add($0, $1)"));
} else {
if (sl_same_kind(v_k, sl_KSub())) {
sl_render(v_self, v_id, SL_BYTES("_sub($0, $1)"));
} else {
if ((t_90 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_90, SL_BYTES("*")))) {
sl_render(v_self, v_id, SL_BYTES("_mul($0, $2)"));
} else {
if ((t_106 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_106, SL_BYTES("/")))) {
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
static size_t sl_scan_declarations(const Compiler * v_self, Bytes v_name, bool v_types) {
(void)v_self;
(void)v_name;
(void)v_types;
size_t t_50;
Bytes t_80;
Bytes t_127;
size_t v_program = sl_root(v_self);
(void)v_program;
size_t v_i = ((v_types && sl_compiler_mode(v_self)) ? ((size_t)1) : ((size_t)0));
(void)v_i;
size_t v_found = ((size_t)0);
(void)v_found;
while (((v_i<sl_arity(v_self, v_program)) && (v_found==((size_t)0)))) {
size_t before = (t_50 = sl_arity(v_self, v_program), sub(t_50, v_i));
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
ty_NodeKind v_k = sl_node_kind(v_self, v_d);
(void)v_k;
if ((v_types && sl_same_kind(v_k, sl_KTypeApply()))) {
{
if ((t_80 = sl_text(v_self, v_d), equal(t_80, v_name))) {
{
v_found = v_d;
}
} else {
}
}
} else {
if (((v_types ? ((sl_same_kind(v_k, sl_KTags()) || sl_same_kind(v_k, sl_KRecord())) || sl_same_kind(v_k, sl_KCallback())) : sl_same_kind(v_k, sl_KFunction())) && (t_127 = sl_spelling(v_self, v_d, ((size_t)0)), equal(t_127, v_name)))) {
{
v_found = v_d;
}
} else {
}
}
v_i = add(v_i, ((size_t)1));
require((t_50 = sl_arity(v_self, v_program), sub(t_50, v_i)) < before, "loop measure did not decrease");
}
return v_found;
}
static ty_0G0 sl_function_id(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
size_t v_found = sl_declaration_id(v_self, v_name, false);
(void)v_found;
return ((v_found==((size_t)0)) ? ((ty_0G0){.tag=1}) : ((ty_0G0){.tag=2,.data.p_Some=sl_NodeId(v_found)}));
}
static void sl_bind_symbol(Compiler * v_self, size_t v_file, size_t v_d, size_t v_site, size_t v_parent) {
(void)v_self;
(void)v_file;
(void)v_d;
(void)v_site;
(void)v_parent;
size_t t_36;
bool t_56;
bool t_82;
bool t_94;
bool t_108;
ty_Type t_105;
bool t_151;
size_t t_146;
size_t t_158;
bool t_232;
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
(t_56 = ((!sl_parallel_fold(v_name)) && !equal(v_name, SL_BYTES("move"))), sl_need(v_self, t_56, v_node, SL_BYTES("reserved operation")));
(t_82 = (!equal(v_name, SL_BYTES("main")) || ((v_file==((size_t)0)) && sl_same_kind(v_k, sl_KFunction()))), sl_need(v_self, t_82, v_node, SL_BYTES("main must be a function in the entry file")));
(t_94 = sl_nominal_name(v_self, sl_parse_type(v_name)), sl_need(v_self, t_94, v_node, SL_BYTES("reserved type name")));
(t_108 = (t_105 = sl_return_type(v_self, v_name), sl_same_type(t_105, sl_TUnknown())), sl_need(v_self, t_108, v_node, SL_BYTES("cannot redefine a primitive")));
}
} else {
}
size_t v_t = sl_lookup(v_self, v_file, v_name, true);
(void)v_t;
(t_151 = (((v_t==((size_t)0)) || (v_t==v_parent)) && (t_146 = sl_lookup(v_self, v_file, v_name, false), (t_146==((size_t)0)))), t_158 = (v_local ? v_node : v_site), sl_need(v_self, t_151, t_158, (v_local ? SL_BYTES("duplicate declaration") : SL_BYTES("duplicate or conflicting import"))));
if (((sl_same_kind(v_k, sl_KTags()) || sl_same_kind(v_k, sl_KRecord())) || sl_same_kind(v_k, sl_KCallback()))) {
sl_add_binding(v_self, v_file, v_name, true, v_d);
} else {
}
if (sl_same_kind(v_k, sl_KTags())) {
{
{
size_t v_i = (sl_generic(v_self, v_d) ? ((size_t)2) : ((size_t)1));
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_v = sl_child(v_self, v_d, v_i);
(void)v_v;
(t_232 = sl_is_kind(v_self, v_v, sl_KVariant()), sl_need(v_self, t_232, v_v, SL_BYTES("expected a variant")));
sl_bind_symbol(v_self, v_file, v_v, v_site, v_d);
}}
}
} else {
if ((!sl_same_kind(v_k, sl_KCallback()))) {
sl_add_binding(v_self, v_file, v_name, false, v_d);
} else {
}
}
if ((v_local && !equal(v_name, SL_BYTES("main")))) {
sl_qualify(v_self, v_node, v_file);
} else {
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
size_t t_94;
size_t t_105;
bool t_117;
bool t_131;
{
Bytes v_name = sl_original(v_self, v_node);
(void)v_name;
if (sl_is_kind(v_self, v_node, sl_KTypeApply())) {
{
if (((t_30 = sl_spelling(v_self, v_node, ((size_t)0)), !equal(t_30, SL_BYTES("Result"))) && (!sl_vector_application(v_self, v_node)))) {
(t_49 = sl_child(v_self, v_node, ((size_t)0)), sl_resolve_type(v_self, v_d, t_49, v_published));
} else {
}
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_node);
for (; v_i < stop; ++v_i) {
(t_70 = sl_child(v_self, v_node, v_i), sl_resolve_type(v_self, v_d, t_70, v_published));
}}
}
} else {
if (((sl_is_kind(v_self, v_node, sl_KName()) && sl_nominal_name(v_self, sl_parse_type(v_name))) && (t_94 = sl_formal(v_self, v_d, v_name), (t_94==((size_t)0))))) {
{
size_t v_owner = (t_105 = sl_module_of(v_self, v_node), sl_lookup(v_self, t_105, v_name, true));
(void)v_owner;
(t_117 = (v_owner!=((size_t)0)), sl_need(v_self, t_117, v_node, SL_BYTES("unknown type")));
(t_131 = ((!v_published) || sl_is_public(v_self, v_owner)), sl_need(v_self, t_131, v_node, SL_BYTES("private type in public declaration")));
sl_qualify(v_self, v_node, sl_module_of(v_self, v_owner));
}
} else {
}
}
}
}
static void sl_resolve_value(Compiler * v_self, size_t v_node, ty_NodeKind v_k) {
(void)v_self;
(void)v_node;
(void)v_k;
size_t t_23;
bool t_75;
ty_Type t_46;
bool t_105;
{
Bytes v_name = sl_original(v_self, v_node);
(void)v_name;
size_t v_d = (t_23 = sl_module_of(v_self, v_node), sl_lookup(v_self, t_23, v_name, false));
(void)v_d;
if (sl_same_kind(v_k, sl_KCall())) {
(t_75 = ((((((v_d!=((size_t)0)) || (!(t_46 = sl_return_type(v_self, v_name), sl_same_type(t_46, sl_TUnknown())))) || sl_integer_type(sl_parse_type(v_name))) || sl_parallel_fold(v_name)) || equal(v_name, SL_BYTES("move"))) || sl_result_case(v_name)), sl_need(v_self, t_75, v_node, SL_BYTES("unknown function")));
} else {
if (sl_same_kind(v_k, sl_KArm())) {
(t_105 = (((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KVariant())) || sl_result_case(v_name)), sl_need(v_self, t_105, v_node, SL_BYTES("unknown constructor")));
} else {
}
}
if ((((v_d!=((size_t)0)) && !equal(v_name, SL_BYTES("main"))) && ((!sl_same_kind(v_k, sl_KVariable())) || sl_is_kind(v_self, v_d, sl_KVariant())))) {
sl_qualify(v_self, v_node, sl_module_of(v_self, v_d));
} else {
}
}
}
static void sl_resolve_bare(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_10;
size_t t_21;
if (t_10 = sl_module_count(v_self), (t_10>((size_t)0))) {
(t_21 = sl_child(v_self, v_id, ((size_t)0)), sl_resolve_value(v_self, t_21, sl_KVariable()));
} else {
}
}
static void sl_resolve_calls(Compiler * v_self, size_t v_d, size_t v_id, size_t v_params) {
(void)v_self;
(void)v_d;
(void)v_id;
(void)v_params;
size_t t_29;
size_t t_44;
size_t t_68;
size_t t_89;
size_t t_125;
size_t t_148;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if (sl_typed_binding(v_k)) {
(t_29 = sl_child(v_self, v_id, ((size_t)1)), sl_resolve_type(v_self, v_d, t_29, false));
} else {
if ((sl_same_kind(v_k, sl_KCall()) && (t_44 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_44, sl_KTypeApply())))) {
{
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
if ((!sl_vector_application(v_self, v_site))) {
(t_68 = sl_child(v_self, v_site, ((size_t)0)), sl_resolve_value(v_self, t_68, v_k));
} else {
}
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_site);
for (; v_i < stop; ++v_i) {
(t_89 = sl_child(v_self, v_site, v_i), sl_resolve_type(v_self, v_d, t_89, false));
}}
}
} else {
if ((sl_same_kind(v_k, sl_KArm()) || (sl_same_kind(v_k, sl_KCall()) && (!sl_callback_parameter(v_self, v_params, sl_spelling(v_self, v_id, ((size_t)0))))))) {
(t_125 = sl_child(v_self, v_id, ((size_t)0)), sl_resolve_value(v_self, t_125, v_k));
} else {
}
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
(t_148 = sl_child(v_self, v_id, v_i), sl_resolve_calls(v_self, v_d, t_148, v_params));
}}
}
}
static void sl_resolve_references(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_49;
size_t t_60;
size_t t_77;
size_t t_112;
size_t t_108;
size_t t_128;
size_t t_145;
size_t t_141;
size_t t_193;
size_t t_209;
size_t t_257;
{
bool v_published = sl_is_public(v_self, v_d);
(void)v_published;
if (sl_is_kind(v_self, v_d, sl_KFunction())) {
{
size_t v_pos = (sl_generic(v_self, v_d) ? ((size_t)2) : ((size_t)1));
(void)v_pos;
size_t v_params = sl_child(v_self, v_d, v_pos);
(void)v_params;
if ((sl_is_kind(v_self, v_params, sl_KParams()) && ((t_49 = sl_arity(v_self, v_d), (t_49==add(v_pos, ((size_t)3)))) || ((t_60 = sl_arity(v_self, v_d), (t_60==add(v_pos, ((size_t)4)))) && (t_77 = sl_child(v_self, v_d, add(v_pos, ((size_t)2))), sl_is_kind(v_self, t_77, sl_KEffects())))))) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_group = sl_child(v_self, v_params, v_i);
(void)v_group;
(t_112 = sl_child(v_self, v_group, (t_108 = sl_arity(v_self, v_group), sub(t_108, ((size_t)1)))), sl_resolve_type(v_self, v_d, t_112, v_published));
}}
(t_128 = sl_child(v_self, v_d, add(v_pos, ((size_t)1))), sl_resolve_type(v_self, v_d, t_128, v_published));
(t_145 = sl_child(v_self, v_d, (t_141 = sl_arity(v_self, v_d), sub(t_141, ((size_t)1)))), sl_resolve_calls(v_self, v_d, t_145, v_params));
}
} else {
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
(t_193 = sl_child(v_self, v_args, v_i), sl_resolve_type(v_self, v_d, t_193, v_published));
}}
(t_209 = sl_child(v_self, v_d, add(v_pos, ((size_t)1))), sl_resolve_type(v_self, v_d, t_209, v_published));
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
(t_257 = sl_child(v_self, v_item, v_j), sl_resolve_type(v_self, v_d, t_257, v_published));
}}
}
} else {
}
}}
}
}
}
}
}
static void sl_resolve_modules(Compiler * v_self) {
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
sl_import_symbols(v_self, v_file, v_id);
} else {
}
}}
}}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
sl_resolve_references(v_self, sl_child(v_self, v_program, v_i));
}}
}
}
static size_t sl_kind_code(ty_NodeKind v_k) {
(void)v_k;
{
ty_NodeKind t_308 = v_k;
switch (t_308.tag) {
case 1: {
return ((size_t)1);
}
case 2: {
return ((size_t)2);
}
case 3: {
return ((size_t)3);
}
case 4: {
return ((size_t)4);
}
case 5: {
return ((size_t)5);
}
case 6: {
return ((size_t)6);
}
case 7: {
return ((size_t)7);
}
case 8: {
return ((size_t)8);
}
case 9: {
return ((size_t)9);
}
case 10: {
return ((size_t)10);
}
case 11: {
return ((size_t)11);
}
case 12: {
return ((size_t)12);
}
case 13: {
return ((size_t)13);
}
case 14: {
return ((size_t)14);
}
case 15: {
return ((size_t)15);
}
case 16: {
return ((size_t)16);
}
case 17: {
return ((size_t)17);
}
case 18: {
return ((size_t)18);
}
case 19: {
return ((size_t)19);
}
case 20: {
return ((size_t)20);
}
case 21: {
return ((size_t)21);
}
case 22: {
return ((size_t)22);
}
case 23: {
return ((size_t)23);
}
case 24: {
return ((size_t)24);
}
case 25: {
return ((size_t)25);
}
case 26: {
return ((size_t)26);
}
case 27: {
return ((size_t)27);
}
case 28: {
return ((size_t)28);
}
case 29: {
return ((size_t)29);
}
case 30: {
return ((size_t)30);
}
case 31: {
return ((size_t)31);
}
case 32: {
return ((size_t)32);
}
case 33: {
return ((size_t)33);
}
case 34: {
return ((size_t)34);
}
case 35: {
return ((size_t)35);
}
case 36: {
return ((size_t)36);
}
case 37: {
return ((size_t)37);
}
case 38: {
return ((size_t)38);
}
case 39: {
return ((size_t)39);
}
case 40: {
return ((size_t)40);
}
case 41: {
return ((size_t)41);
}
case 42: {
return ((size_t)42);
}
case 43: {
return ((size_t)43);
}
case 44: {
return ((size_t)44);
}
case 45: {
return ((size_t)45);
}
case 46: {
return ((size_t)46);
}
case 47: {
return ((size_t)47);
}
case 48: {
return ((size_t)48);
}
case 49: {
return ((size_t)49);
}
case 50: {
return ((size_t)50);
}
case 51: {
return ((size_t)51);
}
case 52: {
return ((size_t)52);
}
case 53: {
return ((size_t)53);
}
case 54: {
return ((size_t)54);
}
case 55: {
return ((size_t)55);
}
case 56: {
return ((size_t)56);
}
case 57: {
return ((size_t)57);
}
case 58: {
return ((size_t)58);
}
case 59: {
return ((size_t)59);
}
case 60: {
return ((size_t)60);
}
case 61: {
return ((size_t)61);
}
case 62: {
return ((size_t)62);
}
case 63: {
return ((size_t)63);
}
case 64: {
return ((size_t)64);
}
case 65: {
return ((size_t)65);
}
case 66: {
return ((size_t)66);
}
case 67: {
return ((size_t)67);
}
case 68: {
return ((size_t)68);
}
case 69: {
return ((size_t)69);
}
case 70: {
return ((size_t)70);
}
case 71: {
return ((size_t)71);
}
case 72: {
return ((size_t)72);
}
case 73: {
return ((size_t)73);
}
case 74: {
return ((size_t)74);
}
case 75: {
return ((size_t)75);
}
default: abort();
}}
}
static bool sl_same_kind(ty_NodeKind v_a, ty_NodeKind v_b) {
(void)v_a;
(void)v_b;
size_t t_10;
return (t_10 = sl_kind_code(v_a), (t_10==sl_kind_code(v_b)));
}
static bool sl_is_kind(const Compiler * v_self, size_t v_n, ty_NodeKind v_k) {
(void)v_self;
(void)v_n;
(void)v_k;
ty_NodeKind t_16;
return (t_16 = sl_node_kind(v_self, v_n), sl_same_kind(t_16, v_k));
}
static ty_NodeKind sl_parse_kind(Bytes v_name) {
(void)v_name;
return ((v_name.len==((size_t)2)) ? (equal(v_name, SL_BYTES("OP")) ? sl_KOp() : (equal(v_name, SL_BYTES("no")) ? sl_KNo() : sl_KInvalid())) : ((v_name.len==((size_t)3)) ? (equal(v_name, SL_BYTES("CMP")) ? sl_KCmp() : (equal(v_name, SL_BYTES("use")) ? sl_KUse() : (equal(v_name, SL_BYTES("arm")) ? sl_KArm() : (equal(v_name, SL_BYTES("yes")) ? sl_KYes() : (equal(v_name, SL_BYTES("try")) ? sl_KTry() : (equal(v_name, SL_BYTES("add")) ? sl_KAdd() : (equal(v_name, SL_BYTES("sub")) ? sl_KSub() : sl_KInvalid()))))))) : ((v_name.len==((size_t)4)) ? (equal(v_name, SL_BYTES("NAME")) ? sl_KName() : (equal(v_name, SL_BYTES("REAL")) ? sl_KRealToken() : (equal(v_name, SL_BYTES("path")) ? sl_KPath() : (equal(v_name, SL_BYTES("tags")) ? sl_KTags() : (equal(v_name, SL_BYTES("bind")) ? sl_KBind() : (equal(v_name, SL_BYTES("loop")) ? sl_KLoop() : (equal(v_name, SL_BYTES("unit")) ? sl_KUnit() : (equal(v_name, SL_BYTES("real")) ? sl_KReal() : (equal(v_name, SL_BYTES("call")) ? sl_KCall() : (equal(v_name, SL_BYTES("both")) ? sl_KBoth() : sl_KInvalid())))))))))) : ((v_name.len==((size_t)5)) ? (equal(v_name, SL_BYTES("start")) ? sl_KStart() : (equal(v_name, SL_BYTES("where")) ? sl_KWhere() : (equal(v_name, SL_BYTES("block")) ? sl_KBlock() : (equal(v_name, SL_BYTES("store")) ? sl_KStore() : (equal(v_name, SL_BYTES("break")) ? sl_KBreak() : (equal(v_name, SL_BYTES("match")) ? sl_KMatch() : (equal(v_name, SL_BYTES("index")) ? sl_KIndex() : (equal(v_name, SL_BYTES("slice")) ? sl_KSlice() : (equal(v_name, SL_BYTES("field")) ? sl_KField() : (equal(v_name, SL_BYTES("minus")) ? sl_KMinus() : sl_KInvalid())))))))))) : ((v_name.len==((size_t)6)) ? (equal(v_name, SL_BYTES("NUMBER")) ? sl_KNumberToken() : (equal(v_name, SL_BYTES("STRING")) ? sl_KStringToken() : (equal(v_name, SL_BYTES("public")) ? sl_KPublic() : (equal(v_name, SL_BYTES("params")) ? sl_KParams() : (equal(v_name, SL_BYTES("values")) ? sl_KValues() : (equal(v_name, SL_BYTES("shared")) ? sl_KShared() : (equal(v_name, SL_BYTES("record")) ? sl_KRecord() : (equal(v_name, SL_BYTES("assign")) ? sl_KAssign() : (equal(v_name, SL_BYTES("return")) ? sl_KReturn() : (equal(v_name, SL_BYTES("branch")) ? sl_KBranch() : (equal(v_name, SL_BYTES("lambda")) ? sl_KLambda() : (equal(v_name, SL_BYTES("number")) ? sl_KNumber() : (equal(v_name, SL_BYTES("string")) ? sl_KString() : (equal(v_name, SL_BYTES("length")) ? sl_KLength() : (equal(v_name, SL_BYTES("method")) ? sl_KMethod() : (equal(v_name, SL_BYTES("negate")) ? sl_KNegate() : (equal(v_name, SL_BYTES("either")) ? sl_KEither() : (equal(v_name, SL_BYTES("binary")) ? sl_KBinary() : sl_KInvalid())))))))))))))))))) : ((v_name.len==((size_t)7)) ? (equal(v_name, SL_BYTES("variant")) ? sl_KVariant() : (equal(v_name, SL_BYTES("effects")) ? sl_KEffects() : (equal(v_name, SL_BYTES("generic")) ? sl_KGeneric() : (equal(v_name, SL_BYTES("ensures")) ? sl_KEnsures() : (equal(v_name, SL_BYTES("mutable")) ? sl_KMutable() : (equal(v_name, SL_BYTES("scratch")) ? sl_KScratch() : (equal(v_name, SL_BYTES("project")) ? sl_KProject() : (equal(v_name, SL_BYTES("compare")) ? sl_KCompare() : sl_KInvalid())))))))) : ((v_name.len==((size_t)8)) ? (equal(v_name, SL_BYTES("function")) ? sl_KFunction() : (equal(v_name, SL_BYTES("borrowed")) ? sl_KBorrowed() : (equal(v_name, SL_BYTES("callback")) ? sl_KCallback() : (equal(v_name, SL_BYTES("generics")) ? sl_KGenerics() : (equal(v_name, SL_BYTES("requires")) ? sl_KRequires() : (equal(v_name, SL_BYTES("continue")) ? sl_KContinue() : (equal(v_name, SL_BYTES("variable")) ? sl_KVariable() : sl_KInvalid()))))))) : ((v_name.len==((size_t)9)) ? (equal(v_name, SL_BYTES("exclusive")) ? sl_KExclusive() : (equal(v_name, SL_BYTES("decreases")) ? sl_KDecreases() : (equal(v_name, SL_BYTES("invariant")) ? sl_KInvariant() : sl_KInvalid()))) : ((v_name.len==((size_t)10)) ? (equal(v_name, SL_BYTES("field_decl")) ? sl_KFieldDecl() : (equal(v_name, SL_BYTES("type_apply")) ? sl_KTypeApply() : (equal(v_name, SL_BYTES("typed_bind")) ? sl_KTypedBind() : (equal(v_name, SL_BYTES("range_loop")) ? sl_KRangeLoop() : (equal(v_name, SL_BYTES("borrow_mut")) ? sl_KBorrowMut() : (equal(v_name, SL_BYTES("slot_index")) ? sl_KSlotIndex() : sl_KInvalid())))))) : ((v_name.len==((size_t)13)) ? (equal(v_name, SL_BYTES("callback_args")) ? sl_KCallbackArgs() : (equal(v_name, SL_BYTES("typed_mutable")) ? sl_KTypedMutable() : sl_KInvalid())) : ((v_name.len==((size_t)15)) ? (equal(v_name, SL_BYTES("exclusive_slice")) ? sl_KExclusiveSlice() : sl_KInvalid()) : sl_KInvalid())))))))))));
}
static bool sl_storage_type(ty_Type v_t) {
(void)v_t;
return (((((sl_same_type(v_t, sl_TByteVec()) || sl_vector(v_t)) || sl_view_type(v_t)) || sl_same_type(v_t, sl_TByteLoan())) || sl_vector_loan(v_t)) || sl_record_loan(v_t));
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
bool t_80;
bool t_90;
bool t_194;
ty_Span t_221;
Bytes t_229;
Bytes t_233;
{
if (sl_named_call(v_self, v_value, SL_BYTES("move"))) {
{
(t_37 = ((t_22 = sl_arity(v_self, v_value), (t_22==((size_t)2))) && (t_33 = sl_child(v_self, v_value, ((size_t)1)), sl_is_kind(v_self, t_33, sl_KVariable()))), sl_need(v_self, t_37, v_value, SL_BYTES("move requires an owner name")));
size_t v_arg = sl_child(v_self, v_value, ((size_t)1));
(void)v_arg;
ty_Type v_t = sl_binding_type(v_self, sl_spelling(v_self, v_arg, ((size_t)0)));
(void)v_t;
(t_80 = (((!sl_same_type(v_t, sl_TByteLoan())) && (!sl_vector_loan(v_t))) && (!sl_record_loan(v_t))), sl_need(v_self, t_80, v_value, SL_BYTES("cannot move a borrowed owner")));
(t_90 = sl_owner(v_self, v_t), sl_need(v_self, t_90, v_arg, SL_BYTES("move requires an owner")));
sl_check(v_self, v_arg, v_t);
sl_annotate(v_self, v_value, v_t);
}
} else {
if (sl_vector_new(v_self, v_value)) {
sl_check_vector_new(v_self, v_value);
} else {
if (sl_generic_call(v_self, v_value)) {
sl_check_generic(v_self, v_value, v_want);
} else {
if ((sl_is_kind(v_self, v_value, sl_KCall()) && sl_owner(v_self, sl_return_type(v_self, sl_spelling(v_self, v_value, ((size_t)0)))))) {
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
ty_Type v_actual = sl_inferred_type(v_self, v_value);
(void)v_actual;
(t_194 = (sl_owner(v_self, v_actual) && ((!sl_compiler_mode(v_self)) || sl_vector(v_actual))), sl_need(v_self, t_194, v_value, SL_BYTES("expected an owned value")));
if (((!sl_same_type(v_want, sl_TUnknown())) && (!sl_same_type(v_actual, v_want)))) {
(t_221 = sl_source_span(v_self, sl_NodeId(v_value)), t_229 = sl_diagnostic_type(v_self, v_want), t_233 = sl_diagnostic_type(v_self, v_actual), sl_report(v_self, t_221, SL_BYTES("type_mismatch"), SL_BYTES("owner type mismatch"), t_229, t_233, SL_BYTES(""), ((size_t)0)));
} else {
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
bool t_97;
bool t_117;
bool t_126;
ty_Span t_187;
Bytes t_195;
Bytes t_199;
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
if ((sl_is_kind(v_self, v_value, sl_KMethod()) && (t_88 = sl_spelling(v_self, v_value, ((size_t)1)), equal(t_88, SL_BYTES("view"))))) {
{
(t_97 = (!v_changing), sl_need(v_self, t_97, v_value, SL_BYTES("a view must be immutable")));
sl_check_method(v_self, v_value);
}
} else {
if (sl_named_call(v_self, v_value, SL_BYTES("vec_view"))) {
{
(t_117 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_117, v_value, SL_BYTES("owned storage is unavailable in compiler mode")));
(t_126 = (!v_changing), sl_need(v_self, t_126, v_value, SL_BYTES("a view must be immutable")));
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
ty_Type v_actual = sl_inferred_type(v_self, v_value);
(void)v_actual;
if (((!sl_same_type(v_want, sl_TUnknown())) && (!sl_same_type(v_actual, v_want)))) {
(t_187 = sl_source_span(v_self, sl_NodeId(v_value)), t_195 = sl_diagnostic_type(v_self, v_want), t_199 = sl_diagnostic_type(v_self, v_actual), sl_report(v_self, t_187, SL_BYTES("type_mismatch"), SL_BYTES("type mismatch"), t_195, t_199, SL_BYTES(""), ((size_t)0)));
} else {
}
}
}
static void sl_check_scoped_operand(Compiler * v_self, size_t v_id, ty_Type v_actual, ty_Type v_want) {
(void)v_self;
(void)v_id;
(void)v_actual;
(void)v_want;
size_t t_39;
Bytes t_69;
bool t_111;
{
bool v_borrow = ((sl_is_kind(v_self, v_id, sl_KVariable()) || ((((!sl_compiler_mode(v_self)) && sl_owner(v_self, v_actual)) && (!sl_is_kind(v_self, v_id, sl_KBorrowMut()))) && (t_39 = sl_path_parts(v_self, v_id), (t_39>((size_t)0))))) || (sl_same_type(v_actual, sl_TByteView()) && (sl_named_call(v_self, v_id, SL_BYTES("vec_view")) || (sl_is_kind(v_self, v_id, sl_KMethod()) && (t_69 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_69, SL_BYTES("view")))))));
(void)v_borrow;
bool v_matches = (sl_same_type(v_actual, v_want) || (sl_owner(v_self, v_actual) && sl_owner(v_self, v_want)));
(void)v_matches;
(t_111 = ((v_matches && v_borrow) && ((!sl_compiler_mode(v_self)) || sl_vector(v_actual))), sl_need(v_self, t_111, v_id, SL_BYTES("scoped storage requires a named loan or move")));
}
}
static bool sl_mutating_method(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_20;
return (sl_is_kind(v_self, v_id, sl_KMethod()) && (t_20 = sl_spelling(v_self, v_id, ((size_t)1)), !equal(t_20, SL_BYTES("view"))));
}
static void sl_forbid_access(Compiler * v_self, size_t v_id, size_t v_loan, Bytes v_code) {
(void)v_self;
(void)v_id;
(void)v_loan;
(void)v_code;
ty_Span t_111;
Bytes t_133;
Bytes t_139;
ty_Span t_175;
Bytes t_188;
Bytes t_194;
size_t t_216;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
bool v_read = ((((sl_same_kind(v_k, sl_KVariable()) || sl_same_kind(v_k, sl_KIndex())) || sl_same_kind(v_k, sl_KSlice())) || sl_same_kind(v_k, sl_KField())) || sl_same_kind(v_k, sl_KLength()));
(void)v_read;
bool v_access = (((v_read && equal(v_code, SL_BYTES("use_after_move"))) || sl_same_kind(v_k, sl_KBorrowMut())) || sl_same_kind(v_k, sl_KAssign()));
(void)v_access;
if (((v_access && sl_overlaps(v_self, v_loan, v_id)) || (sl_mutating_method(v_self, v_id) && sl_overlaps(v_self, v_loan, sl_child(v_self, v_id, ((size_t)0)))))) {
(t_111 = sl_source_span(v_self, sl_NodeId(v_id)), t_133 = (equal(v_code, SL_BYTES("use_after_move")) ? SL_BYTES("use after move") : (equal(v_code, SL_BYTES("live_view")) ? SL_BYTES("cannot mutate an owner with a live view") : SL_BYTES("overlapping access to a mutable argument"))), t_139 = sl_place_root(v_self, v_loan), sl_report(v_self, t_111, v_code, t_133, SL_BYTES(""), t_139, SL_BYTES(""), ((size_t)0)));
} else {
if (((!equal(v_code, SL_BYTES("use_after_move")) && sl_named_call(v_self, v_id, SL_BYTES("move"))) && sl_overlaps(v_self, v_loan, sl_child(v_self, v_id, ((size_t)1))))) {
(t_175 = sl_source_span(v_self, sl_NodeId(v_id)), t_188 = (equal(v_code, SL_BYTES("live_view")) ? SL_BYTES("cannot move an owner with a live view") : SL_BYTES("cannot move a borrowed owner")), t_194 = sl_place_root(v_self, v_loan), sl_report(v_self, t_175, v_code, t_188, SL_BYTES(""), t_194, SL_BYTES(""), ((size_t)0)));
} else {
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
(t_216 = sl_child(v_self, v_id, v_i), sl_forbid_access(v_self, t_216, v_loan, v_code));
}}
}
}
static bool sl_binds_name(const Compiler * v_self, size_t v_id, Bytes v_name) {
(void)v_self;
(void)v_id;
(void)v_name;
Bytes t_24;
size_t t_39;
Bytes t_50;
size_t t_74;
bool v_found = ((sl_is_binding(sl_node_kind(v_self, v_id)) && (t_24 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_24, v_name))) || ((sl_is_kind(v_self, v_id, sl_KArm()) && (t_39 = sl_arity(v_self, v_id), (t_39==((size_t)3)))) && (t_50 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_50, v_name))));
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
v_found = (v_found || (t_74 = sl_child(v_self, v_id, v_i), sl_binds_name(v_self, t_74, v_name)));
}}
return v_found;
}
static void sl_check_transfers(Compiler * v_self, size_t v_scope, size_t v_slot, size_t v_expr, bool v_binding) {
(void)v_self;
(void)v_scope;
(void)v_slot;
(void)v_expr;
(void)v_binding;
Bytes t_72;
size_t t_135;
size_t t_169;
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
} else {
}
}}
sl_need(v_self, v_same, v_expr, SL_BYTES("move requires an owner from this block"));
}
} else {
}
if (((!sl_is_kind(v_self, v_site, sl_KReturn())) || (!sl_binds_name(v_self, v_site, sl_spelling(v_self, v_source, ((size_t)0)))))) {
{
{
size_t v_i = add(v_slot, ((size_t)1));
size_t stop = sl_arity(v_self, v_scope);
for (; v_i < stop; ++v_i) {
(t_135 = sl_child(v_self, v_scope, v_i), sl_forbid_access(v_self, t_135, v_source, SL_BYTES("use_after_move")));
}}
}
} else {
}
}
} else {
if (sl_is_kind(v_self, v_site, sl_KReturn())) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_expr);
for (; v_i < stop; ++v_i) {
(t_169 = sl_child(v_self, v_expr, v_i), sl_check_transfers(v_self, v_scope, v_slot, t_169, false));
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
sl_check_transfers(v_self, v_scope, v_slot, v_arg, v_binding);
} else {
}
}}
}
} else {
}
}
}
}
}
static void sl_check_lifetime(Compiler * v_self, size_t v_scope, size_t v_slot) {
(void)v_self;
(void)v_scope;
(void)v_slot;
size_t t_63;
{
size_t v_declaration = sl_child(v_self, v_scope, v_slot);
(void)v_declaration;
size_t v_init = sl_initializer(v_self, v_declaration);
(void)v_init;
if (sl_view_type(sl_inferred_type(v_self, v_declaration))) {
{
size_t v_source = sl_child(v_self, v_init, (sl_is_kind(v_self, v_init, sl_KMethod()) ? ((size_t)0) : ((size_t)1)));
(void)v_source;
{
size_t v_i = add(v_slot, ((size_t)1));
size_t stop = sl_arity(v_self, v_scope);
for (; v_i < stop; ++v_i) {
(t_63 = sl_child(v_self, v_scope, v_i), sl_forbid_access(v_self, t_63, v_source, SL_BYTES("live_view")));
}}
}
} else {
sl_check_transfers(v_self, v_scope, v_slot, v_init, true);
}
}
}
static bool sl_borrowed_receiver(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_35;
Bytes v_n = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_n;
return ((((!equal(v_n, SL_BYTES("move")) && (!sl_parallel_fold(v_n))) && (!(t_35 = sl_child(v_self, v_id, ((size_t)0)), sl_is_fact(v_self, t_35, sl_ResultCall())))) && sl_uses_receiver(v_self, v_id)) && sl_owner(v_self, sl_argument_type(v_self, v_n, ((size_t)0))));
}
static void sl_check_owners(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_109;
size_t t_137;
size_t t_168;
size_t t_201;
size_t t_224;
size_t t_230;
size_t t_286;
size_t t_304;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if (sl_same_kind(v_k, sl_KCall())) {
{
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
sl_forbid_access(v_self, v_arg, ((size_t)0), SL_BYTES("loan_conflict"));
} else {
}
if (sl_is_kind(v_self, v_arg, sl_KBorrowMut())) {
{
{
size_t v_j = SL_NEXT_PROVEN(v_i, ((size_t)1));
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
sl_check_disjoint(v_self, v_arg, sl_child(v_self, v_id, v_j));
}}
}
} else {
if ((v_constructor && sl_owner(v_self, sl_inferred_type(v_self, v_arg)))) {
sl_check_transfers(v_self, v_id, v_i, v_arg, false);
} else {
if (((t_109 = sl_path_parts(v_self, v_arg), (t_109>((size_t)0))) && sl_owner(v_self, sl_inferred_type(v_self, v_arg)))) {
{
{
size_t v_j = SL_NEXT_PROVEN(v_i, ((size_t)1));
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
(t_137 = sl_child(v_self, v_id, v_j), sl_forbid_access(v_self, t_137, v_arg, SL_BYTES("loan_conflict")));
}}
}
} else {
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
(t_168 = sl_child(v_self, v_id, ((size_t)0)), sl_check_disjoint(v_self, t_168, sl_child(v_self, v_id, v_i)));
}}
}
} else {
if ((sl_same_kind(v_k, sl_KIndex()) && sl_vector(sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0)))))) {
{
(t_201 = sl_child(v_self, v_id, ((size_t)1)), sl_forbid_access(v_self, t_201, v_id, SL_BYTES("loan_conflict")));
}
} else {
if ((sl_same_kind(v_k, sl_KSlotIndex()) && (!sl_compiler_mode(v_self)))) {
{
(t_224 = sl_child(v_self, v_id, ((size_t)1)), t_230 = sl_child(v_self, v_id, ((size_t)0)), sl_forbid_access(v_self, t_224, t_230, SL_BYTES("loan_conflict")));
}
} else {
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
sl_check_lifetime(v_self, v_id, v_i);
} else {
}
if ((sl_is_kind(v_self, v_n, sl_KReturn()) && (t_286 = SL_NEXT_PROVEN(v_i, ((size_t)1)), (t_286<sl_arity(v_self, v_id))))) {
(t_304 = sl_child(v_self, v_n, ((size_t)0)), sl_check_transfers(v_self, v_id, v_i, t_304, false));
} else {
}
sl_check_owners(v_self, v_n);
}}
}
}
static bool sl_independent(ty_Type v_t) {
(void)v_t;
return (((((sl_integer_type(v_t) || sl_same_type(v_t, sl_TF64())) || sl_same_type(v_t, sl_TBool())) || sl_same_type(v_t, sl_TUnit())) || sl_same_type(v_t, sl_TByteVec())) || (sl_vector(v_t) && sl_independent(sl_element(v_t))));
}
static void sl_check_scratch(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_91;
bool t_113;
bool t_145;
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if (((sl_same_kind(v_k, sl_KAssign()) || sl_same_kind(v_k, sl_KBorrowMut())) || sl_mutating_method(v_self, v_id))) {
{
size_t v_target = (sl_same_kind(v_k, sl_KMethod()) ? sl_child(v_self, v_id, ((size_t)0)) : v_id);
(void)v_target;
ty_Type v_outer = sl_binding_type(v_self, sl_place_root(v_self, v_target));
(void)v_outer;
if ((!sl_same_type(v_outer, sl_TUnknown()))) {
{
ty_Type v_place = (sl_same_kind(v_k, sl_KAssign()) ? v_outer : sl_inferred_type(v_self, v_target));
(void)v_place;
(t_91 = (sl_independent(v_place) || sl_same_type(v_place, sl_TByteSlot())), sl_need(v_self, t_91, v_id, SL_BYTES("scratch value cannot escape through an outer binding")));
}
} else {
}
}
} else {
if (sl_same_kind(v_k, sl_KReturn())) {
(t_113 = sl_independent(sl_inferred_type(v_self, v_id)), sl_need(v_self, t_113, v_id, SL_BYTES("scratch value cannot escape through return")));
} else {
if (sl_same_kind(v_k, sl_KTry())) {
{
size_t v_source = sl_type_id(v_self, sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0))));
(void)v_source;
(t_145 = sl_independent(sl_child_type(v_self, v_source, ((size_t)2))), sl_need(v_self, t_145, v_id, SL_BYTES("scratch value cannot escape through \077")));
}
} else {
}
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
sl_check_scratch(v_self, sl_child(v_self, v_id, v_i));
}}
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
} else {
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
return (sl_scoped_type(v_self, v_t) ? false : (sl_resource(v_t) ? sl_same_type(v_t, sl_TPattern()) : ((v_d==((size_t)0)) || (t_40 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_40!=((size_t)1))))));
}
static bool sl_parallel_fold(Bytes v_n) {
(void)v_n;
return ((((((equal(v_n, SL_BYTES("sum_chunks")) || equal(v_n, SL_BYTES("sum_files"))) || equal(v_n, SL_BYTES("sum_files_limited"))) || equal(v_n, SL_BYTES("sum_files_joined"))) || equal(v_n, SL_BYTES("scan_tree_if"))) || equal(v_n, SL_BYTES("walk_files"))) || equal(v_n, SL_BYTES("probe_files")));
}
static size_t sl_fold_effects(Bytes v_n) {
(void)v_n;
return (equal(v_n, SL_BYTES("sum_chunks")) ? ((size_t)68) : ((size_t)70));
}
static void sl_check_worker(Compiler * v_self, size_t v_visitor, size_t v_site, bool v_filter) {
(void)v_self;
(void)v_visitor;
(void)v_site;
(void)v_filter;
bool t_32;
ty_Type t_28;
size_t t_47;
Bytes t_73;
bool t_171;
ty_Type t_123;
size_t t_136;
ty_Type t_148;
ty_Type t_159;
bool t_189;
size_t t_185;
size_t t_201;
{
(t_32 = (sl_is_kind(v_self, v_visitor, sl_KVariable()) && (t_28 = sl_binding_type(v_self, sl_spelling(v_self, v_visitor, ((size_t)0))), sl_same_type(t_28, sl_TUnknown()))), sl_need(v_self, t_32, v_visitor, SL_BYTES("expected a named visitor function")));
size_t v_target = sl_child(v_self, v_visitor, ((size_t)0));
(void)v_target;
if (t_47 = sl_module_count(v_self), (t_47>((size_t)0))) {
sl_resolve_value(v_self, v_target, sl_KCall());
} else {
}
Bytes v_name = sl_text(v_self, v_target);
(void)v_name;
bool v_chunks = ((!v_filter) && (t_73 = sl_text(v_self, v_site), equal(t_73, SL_BYTES("sum_chunks"))));
(void)v_chunks;
Bytes v_signature = (v_filter ? SL_BYTES("expected predicate(T,Bytes,usize)->Bool") : (v_chunks ? SL_BYTES("expected visitor(T,Bytes,usize)->usize") : SL_BYTES("expected visitor(T,Bytes,Bytes)->usize")));
(void)v_signature;
{
ty_0G0 t_223 = sl_function_id(v_self, v_name);
switch (t_223.tag) {
case 1: {
sl_error_at(v_self, v_visitor, v_signature);
break;
}
case 2: {
ty_NodeId v_node = t_223.data.p_Some;
(void)v_node;
{
size_t v_d = v_node.f_raw;
(void)v_d;
(t_171 = (((((!sl_writes_slots(v_self, v_d)) && (t_123 = sl_return_type(v_self, v_name), sl_same_type(t_123, (v_filter ? sl_TBool() : sl_TUsize())))) && (t_136 = sl_arg_count(v_self, v_name), (t_136==((size_t)3)))) && (t_148 = sl_argument_type(v_self, v_name, ((size_t)1)), sl_same_type(t_148, sl_TBytes()))) && (t_159 = sl_argument_type(v_self, v_name, ((size_t)2)), sl_same_type(t_159, ((v_filter || v_chunks) ? sl_TUsize() : sl_TBytes())))), sl_need(v_self, t_171, v_visitor, v_signature));
(t_189 = (t_185 = sl_callback_id(v_self, sl_argument_type(v_self, v_name, ((size_t)0))), (t_185==((size_t)0))), sl_need(v_self, t_189, v_visitor, SL_BYTES("callback cannot be a worker context")));
(t_201 = sl_child(v_self, v_d, ((size_t)0)), sl_note_number(v_self, t_201, (v_filter ? ((size_t)2) : (v_chunks ? ((size_t)3) : ((size_t)1)))));
sl_note_number(v_self, v_site, v_d);
}
break;
}
default: abort();
}}
}
}
static void sl_check_fold(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_36;
bool t_120;
size_t t_105;
size_t t_163;
size_t t_177;
Bytes t_188;
size_t t_226;
size_t t_223;
bool t_246;
ty_Type t_243;
Bytes t_240;
size_t t_261;
size_t t_318;
size_t t_333;
{
Bytes v_fold = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_fold;
bool v_chunks = equal(v_fold, SL_BYTES("sum_chunks"));
(void)v_chunks;
bool v_probe = equal(v_fold, SL_BYTES("probe_files"));
(void)v_probe;
(t_36 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_36, v_id, (v_chunks ? SL_BYTES("sum_chunks is unavailable in compiler mode") : (v_probe ? SL_BYTES("probe_files is unavailable in compiler mode") : SL_BYTES("sum_files is unavailable in compiler mode")))));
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
(t_120 = (t_105 = sl_arity(v_self, v_id), (t_105==add(v_slot, ((v_walk || v_probe) ? ((size_t)3) : ((size_t)2))))), sl_need(v_self, t_120, v_id, (v_walk ? SL_BYTES("walk_files expects eight arguments") : (v_probe ? SL_BYTES("probe_files expects six arguments") : (v_chunks ? SL_BYTES("sum_chunks expects five arguments") : (v_filter ? SL_BYTES("scan_tree_if expects five arguments") : (v_joined ? SL_BYTES("sum_files_joined expects six arguments") : (v_limited ? SL_BYTES("sum_files_limited expects six arguments") : SL_BYTES("sum_files expects five arguments")))))))));
size_t v_visitor = sl_child(v_self, v_id, (t_163 = sl_arity(v_self, v_id), sub(t_163, ((size_t)1))));
(void)v_visitor;
(t_177 = sl_child(v_self, v_id, ((size_t)0)), sl_check_worker(v_self, v_visitor, t_177, v_filter));
ty_Type v_ctx = (t_188 = sl_spelling(v_self, v_visitor, ((size_t)0)), sl_argument_type(v_self, t_188, ((size_t)0)));
(void)v_ctx;
if ((v_walk || v_probe)) {
{
size_t v_accept = sl_child(v_self, v_id, add(v_slot, ((size_t)1)));
(void)v_accept;
sl_check_worker(v_self, v_accept, v_accept, true);
if (v_probe) {
(t_226 = (t_223 = sl_number_of(v_self, v_accept), sl_child(v_self, t_223, ((size_t)0))), sl_note_number(v_self, t_226, ((size_t)4)));
} else {
}
(t_246 = (t_243 = (t_240 = sl_spelling(v_self, v_accept, ((size_t)0)), sl_argument_type(v_self, t_240, ((size_t)0))), sl_same_type(t_243, v_ctx)), sl_need(v_self, t_246, v_accept, SL_BYTES("predicate and visitor need the same context")));
}
} else {
}
(t_261 = sl_child(v_self, v_id, ((size_t)1)), sl_check_as(v_self, t_261, sl_TBytes(), v_fold, ((size_t)1)));
{
size_t v_i = ((size_t)2);
size_t stop = v_slot;
for (; v_i < stop; ++v_i) {
ty_Type v_t = ((v_chunks && (v_i==((size_t)2))) ? sl_TU8() : (((v_joined && (v_i==((size_t)4))) || (v_walk && (v_i==((size_t)5)))) ? sl_TBytes() : sl_TUsize()));
(void)v_t;
(t_318 = sl_child(v_self, v_id, v_i), sl_check_as(v_self, t_318, v_t, v_fold, v_i));
}}
(t_333 = sl_child(v_self, v_id, v_slot), sl_check_as(v_self, t_333, v_ctx, v_fold, v_slot));
sl_annotate(v_self, v_id, (v_filter ? sl_TPathTree() : sl_TUsize()));
}
}
static void sl_emit_visitors(Compiler * v_self, size_t v_program) {
(void)v_self;
(void)v_program;
size_t t_37;
Bytes t_50;
bool t_63;
size_t t_69;
size_t t_80;
size_t t_92;
size_t t_111;
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if ((sl_is_kind(v_self, v_d, sl_KFunction()) && (t_37 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_37!=((size_t)0))))) {
{
ty_Type v_t = (t_50 = sl_spelling(v_self, v_d, ((size_t)0)), sl_argument_type(v_self, t_50, ((size_t)0)));
(void)v_t;
(t_63 = sl_shareable(v_self, v_t, sl_type_id(v_self, v_t)), t_69 = sl_child(v_self, v_d, ((size_t)1)), sl_need(v_self, t_63, t_69, SL_BYTES("mutable resource in visitor context")));
if (((t_80 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_80==((size_t)2))) || (t_92 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_92==((size_t)4))))) {
sl_render(v_self, v_d, SL_BYTES("static bool visit_$0(const void *context, Bytes path, size_t data) {\nreturn sl_$0(*(const "));
} else {
if (t_111 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_111==((size_t)3))) {
sl_render(v_self, v_d, SL_BYTES("static size_t visit_$0(const void *context, Bytes path, size_t data) {\nreturn sl_$0(*(const "));
} else {
sl_render(v_self, v_d, SL_BYTES("static size_t visit_$0(const void *context, Bytes path, Bytes data) {\nreturn sl_$0(*(const "));
}
}
sl_write_type(v_self, v_t);
sl_write(v_self, SL_BYTES(" *)context, path, data);\n}\n"));
}
} else {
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
size_t t_161;
size_t t_175;
{
bool v_probe = (t_15 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_15, SL_BYTES("probe_files")));
(void)v_probe;
bool v_extra = ((t_25 = sl_arity(v_self, v_id), (t_25==((size_t)7))) && (!v_probe));
(void)v_extra;
bool v_walk = (t_41 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_41, SL_BYTES("walk_files")));
(void)v_walk;
sl_render(v_self, v_id, (v_walk ? SL_BYTES("slop_walk_files($1, $2, $3, $4, $5, (") : (v_probe ? SL_BYTES("slop_probe_files($1, $2, $3, (") : ((t_63 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_63, SL_BYTES("sum_chunks"))) ? SL_BYTES("slop_sum_chunks($1, $2, $3, (") : ((t_75 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_75, SL_BYTES("scan_tree_if"))) ? SL_BYTES("slop_scan_tree_if($1, $2, $3, (") : ((t_87 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_87, SL_BYTES("sum_files_joined"))) ? SL_BYTES("slop_sum_files_joined($1, $2, $3, $4, (") : (v_extra ? SL_BYTES("slop_sum_files_limited($1, $2, $3, $4, (") : SL_BYTES("slop_sum_files($1, $2, $3, ("))))))));
sl_write_type(v_self, sl_inferred_type(v_self, sl_child(v_self, v_id, (v_walk ? ((size_t)6) : (v_extra ? ((size_t)5) : ((size_t)4))))));
sl_render(v_self, v_id, (v_walk ? SL_BYTES("[]){$6}, ") : (v_extra ? SL_BYTES("[]){$5}, ") : SL_BYTES("[]){$4}, "))));
if ((v_walk || v_probe)) {
(t_161 = sl_number_of(v_self, sl_child(v_self, v_id, (v_walk ? ((size_t)7) : ((size_t)5)))), sl_render(v_self, t_161, SL_BYTES("visit_$0, ")));
} else {
}
(t_175 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), sl_render(v_self, t_175, SL_BYTES("visit_$0)")));
}
}
static bool sl_writes_slots(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_42;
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
v_found = (v_found || (t_42 = sl_child(v_self, v_params, v_i), sl_is_kind(v_self, t_42, sl_KExclusive())));
}}
}
} else {
}
return v_found;
}
static bool sl_mutable_arg(const Compiler * v_self, ty_0G0 v_d, size_t v_index) {
(void)v_self;
(void)v_d;
(void)v_index;
size_t t_25;
size_t t_58;
{
ty_0G0 t_97 = v_d;
switch (t_97.tag) {
case 1: {
return false;
}
case 2: {
ty_NodeId v_node = t_97.data.p_Some;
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
v_found = sl_is_kind(v_self, v_g, sl_KExclusive());
}
} else {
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
bool t_51;
ty_Span t_93;
Bytes t_103;
bool t_137;
size_t t_143;
Bytes t_179;
bool t_203;
size_t t_209;
ty_Span t_235;
Bytes t_243;
Bytes t_247;
{
(t_24 = sl_is_kind(v_self, v_id, sl_KBorrowMut()), sl_need(v_self, t_24, v_id, SL_BYTES("expected an explicit mut argument")));
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_name;
ty_Type v_t = sl_binding_type(v_self, v_name);
(void)v_t;
(t_51 = (!sl_same_type(v_t, sl_TUnknown())), sl_need(v_self, t_51, v_id, SL_BYTES("unknown local")));
if (((sl_same_type(v_t, sl_TByteLoan()) || sl_vector_loan(v_t)) || sl_record_loan(v_t))) {
{
v_t = sl_read_type(v_t);
}
} else {
}
if ((!sl_writable(v_self, v_name))) {
(t_93 = sl_source_span(v_self, sl_NodeId(v_id)), t_103 = sl_diagnostic_type(v_self, v_t), sl_report(v_self, t_93, SL_BYTES("borrow_mode"), SL_BYTES("cannot borrow an immutable place"), SL_BYTES("mut"), t_103, v_callee, v_position));
} else {
}
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_type_id(v_self, v_t);
(void)v_d;
(t_137 = ((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KRecord())), t_143 = sl_child(v_self, v_id, v_i), sl_need(v_self, t_137, t_143, SL_BYTES("expected a writable record field")));
Bytes v_field = sl_spelling(v_self, v_id, v_i);
(void)v_field;
v_t = sl_TUnknown();
{
size_t v_j = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_j < stop; ++v_j) {
size_t v_f = sl_child(v_self, v_d, v_j);
(void)v_f;
if ((t_179 = sl_spelling(v_self, v_f, ((size_t)0)), equal(t_179, v_field))) {
{
v_t = sl_child_type(v_self, v_f, ((size_t)1));
}
} else {
}
}}
(t_203 = (!sl_same_type(v_t, sl_TUnknown())), t_209 = sl_child(v_self, v_id, v_i), sl_need(v_self, t_203, t_209, SL_BYTES("unknown field")));
}}
if (((!sl_same_type(v_want, sl_TUnknown())) && (!sl_same_type(v_t, v_want)))) {
(t_235 = sl_source_span(v_self, sl_NodeId(v_id)), t_243 = sl_diagnostic_type(v_self, v_want), t_247 = sl_diagnostic_type(v_self, v_t), sl_report(v_self, t_235, SL_BYTES("argument_type"), SL_BYTES("writable argument type mismatch"), t_243, t_247, v_callee, v_position));
} else {
}
sl_annotate(v_self, v_id, v_t);
}
}
static size_t sl_path_parts(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
return (sl_same_kind(v_k, sl_KProject()) ? sl_projection_parts(sl_path_parts(v_self, sl_child(v_self, v_id, ((size_t)0)))) : (((sl_same_kind(v_k, sl_KField()) || sl_same_kind(v_k, sl_KLength())) || sl_same_kind(v_k, sl_KBorrowMut())) ? sl_arity(v_self, v_id) : (sl_same_kind(v_k, sl_KVariable()) ? ((size_t)1) : ((size_t)0))));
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
size_t t_45;
size_t t_50;
return ((!sl_is_kind(v_self, v_id, sl_KProject())) ? sl_spelling(v_self, v_id, v_index) : ((v_index==sub(v_total, ((size_t)1))) ? sl_spelling(v_self, v_id, ((size_t)1)) : (t_45 = sl_child(v_self, v_id, ((size_t)0)), t_50 = sub(v_total, ((size_t)1)), sl_part(v_self, t_45, t_50, v_index))));
}
static Bytes sl_place_root(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_23;
return ((v_id==((size_t)0)) ? SL_BYTES("self") : (t_23 = sl_path_parts(v_self, v_id), sl_part(v_self, v_id, t_23, ((size_t)0))));
}
static bool sl_overlaps(const Compiler * v_self, size_t v_a, size_t v_b) {
(void)v_self;
(void)v_a;
(void)v_b;
Bytes t_35;
Bytes t_64;
size_t v_m = ((v_a==((size_t)0)) ? ((size_t)0) : sl_path_parts(v_self, v_a));
(void)v_m;
size_t v_n = sl_path_parts(v_self, v_b);
(void)v_n;
bool v_same = (t_35 = sl_place_root(v_self, v_a), equal(t_35, sl_place_root(v_self, v_b)));
(void)v_same;
{
size_t v_i = ((size_t)1);
size_t stop = ((v_m<v_n) ? v_m : v_n);
for (; v_i < stop; ++v_i) {
if ((t_64 = sl_part(v_self, v_a, v_m, v_i), !equal(t_64, sl_part(v_self, v_b, v_n, v_i)))) {
{
v_same = false;
}
} else {
}
}}
return v_same;
}
static void sl_check_disjoint(Compiler * v_self, size_t v_loan, size_t v_id) {
(void)v_self;
(void)v_loan;
(void)v_id;
size_t t_22;
Bytes t_96;
size_t t_108;
ty_Span t_152;
Bytes t_162;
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
if ((sl_same_kind(v_k, sl_KSlice()) || sl_same_kind(v_k, sl_KIndex()))) {
{
v_overlap = equal(v_name, sl_spelling(v_self, v_id, ((size_t)0)));
}
} else {
if (((((sl_same_kind(v_k, sl_KCall()) && equal(v_name, SL_BYTES("self"))) && (!sl_parallel_fold(sl_spelling(v_self, v_id, ((size_t)0))))) && (t_96 = sl_spelling(v_self, v_id, ((size_t)0)), !equal(t_96, SL_BYTES("move")))) && (!(t_108 = sl_child(v_self, v_id, ((size_t)0)), sl_is_fact(v_self, t_108, sl_ResultCall()))))) {
{
v_overlap = sl_uses_receiver(v_self, v_id);
}
} else {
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
(t_152 = sl_source_span(v_self, sl_NodeId(v_id)), t_162 = sl_place_root(v_self, v_loan), sl_report(v_self, t_152, SL_BYTES("loan_conflict"), SL_BYTES("overlapping access to a mutable argument"), SL_BYTES(""), t_162, SL_BYTES(""), ((size_t)0)));
} else {
}
}
}
static void sl_write_place(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
{
sl_render(v_self, v_id, SL_BYTES("&v_$0"));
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
} else {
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
bool v_found = false;
(void)v_found;
if ((!sl_compiler_mode(v_self))) {
{
v_found = (sl_is_kind(v_self, v_id, sl_KTry()) || sl_unit_success(v_self, v_id));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
v_found = (v_found || sl_needs_steps(v_self, sl_child(v_self, v_id, v_i)));
}}
}
} else {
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
} else {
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
if (sl_same_kind(v_k, sl_KEither())) {
sl_render(v_self, v_id, SL_BYTES("$i = true;\n"));
} else {
sl_choose_value(v_self, v_id, ((size_t)1));
}
sl_write(v_self, SL_BYTES("} else {\n"));
if (sl_same_kind(v_k, sl_KBoth())) {
sl_render(v_self, v_id, SL_BYTES("$i = false;\n"));
} else {
sl_choose_value(v_self, v_id, (sl_same_kind(v_k, sl_KEither()) ? ((size_t)1) : ((size_t)2)));
}
sl_write(v_self, SL_BYTES("}\n"));
}
}
static void sl_prepare_try(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
ty_Type t_56;
{
size_t v_input = sl_child(v_self, v_id, ((size_t)0));
(void)v_input;
sl_prepare(v_self, v_input);
sl_render(v_self, v_input, SL_BYTES("$T try_$i = "));
sl_prepared(v_self, v_input);
sl_write(v_self, SL_BYTES(";\n"));
sl_render(v_self, v_input, SL_BYTES("if (try_$i.tag == 2) {\n"));
sl_drop_to(v_self, ((size_t)0), false);
sl_render(v_self, v_input, SL_BYTES("return (slop_return_type){.tag=2,.data.p_Err=try_$i.data.p_Err};\n}\n"));
if ((!(t_56 = sl_inferred_type(v_self, v_id), sl_same_type(t_56, sl_TUnit())))) {
{
sl_render(v_self, v_id, SL_BYTES("$T $i = "));
sl_render(v_self, v_input, SL_BYTES("try_$i.data.p_Ok;\n"));
}
} else {
}
}
}
static void sl_prepare(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_111;
Bytes t_132;
ty_Type t_136;
ty_Type t_148;
{
if (sl_needs_steps(v_self, v_id)) {
{
ty_NodeKind v_k = sl_node_kind(v_self, v_id);
(void)v_k;
if (sl_same_kind(v_k, sl_KTry())) {
sl_prepare_try(v_self, v_id);
} else {
if (((sl_same_kind(v_k, sl_KBranch()) || sl_same_kind(v_k, sl_KBoth())) || sl_same_kind(v_k, sl_KEither()))) {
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
sl_prepare_operand(v_self, v_id, v_i);
size_t v_n = sl_child(v_self, v_id, v_i);
(void)v_n;
if ((((v_record && (v_i>((size_t)0))) && (t_111 = SL_NEXT_PROVEN(v_i, ((size_t)1)), (t_111<sl_arity(v_self, v_id)))) && sl_owner(v_self, sl_inferred_type(v_self, v_n)))) {
(t_132 = sl_record_temp_name(sl_relative_id(v_self, v_n)), t_136 = sl_inferred_type(v_self, v_n), sl_bind_local(v_self, t_132, t_136, false));
} else {
}
}}
}
}
if ((!(t_148 = sl_inferred_type(v_self, v_id), sl_same_type(t_148, sl_TUnit())))) {
sl_render(v_self, v_id, SL_BYTES("$T $i = "));
} else {
}
sl_write_expr(v_self, v_id);
sl_write(v_self, SL_BYTES(";\n"));
sl_rewind_locals(v_self, v_base);
}
}
}
}
} else {
}
}
}
static bool sl_owns_fields(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_30;
size_t t_27;
size_t v_base = sl_template_of(v_self, v_d);
(void)v_base;
return (t_30 = (t_27 = ((v_base==((size_t)0)) ? v_d : v_base), sl_child(v_self, t_27, ((size_t)0))), sl_is_fact(v_self, t_30, sl_OwningRecord()));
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
size_t t_65;
bool v_applied = sl_is_kind(v_self, v_ref, sl_KTypeApply());
(void)v_applied;
size_t v_target = (v_applied ? sl_template_type(v_self, sl_spelling(v_self, v_ref, ((size_t)0))) : ((size_t)0));
(void)v_target;
return (v_applied ? (sl_vector_application(v_self, v_ref) || (((v_target!=((size_t)0)) && sl_is_kind(v_self, v_target, sl_KRecord())) && sl_owns_fields(v_self, v_target))) : ((t_65 = sl_formal(v_self, v_d, sl_text(v_self, v_ref)), (t_65==((size_t)0))) && sl_owner(v_self, sl_type_at(v_self, v_ref))));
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
} else {
}
}}
}
} else {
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
if (sl_same_type(v_t, sl_TByteVec())) {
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
if (sl_same_type(v_t, sl_TByteVec())) {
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
} else {
}
}}
sl_render(v_self, v_d, SL_BYTES("}\nSL_LOCAL ty_$0 take_$0(ty_$0 *v) { ty_$0 moved = *v; *v = (ty_$0){0}; return moved; }\n"));
}
}
static void sl_record_header(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
bool t_21;
bool t_35;
size_t t_31;
bool t_49;
size_t t_45;
size_t t_70;
bool t_107;
size_t t_102;
bool t_136;
Bytes t_128;
size_t t_125;
bool t_227;
size_t t_233;
bool t_250;
size_t t_256;
{
ty_Type v_record = sl_child_type(v_self, v_d, ((size_t)0));
(void)v_record;
(t_21 = sl_nominal_name(v_self, v_record), sl_need(v_self, t_21, v_d, SL_BYTES("reserved type name")));
(t_35 = (t_31 = sl_type_id(v_self, v_record), (t_31==v_d)), sl_need(v_self, t_35, v_d, SL_BYTES("duplicate type")));
(t_49 = (t_45 = sl_arity(v_self, v_d), (t_45>((size_t)1))), sl_need(v_self, t_49, v_d, SL_BYTES("record needs a field")));
bool v_state = sl_state_type(v_self, v_record);
(void)v_state;
if ((!v_state)) {
(t_70 = sl_child(v_self, v_d, ((size_t)0)), sl_register(v_self, t_70, v_record, false));
} else {
}
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, v_i);
(void)v_f;
(t_107 = (sl_is_kind(v_self, v_f, sl_KFieldDecl()) && (t_102 = sl_arity(v_self, v_f), (t_102==((size_t)2)))), sl_need(v_self, t_107, v_f, SL_BYTES("expected a plain record field")));
{
size_t v_j = ((size_t)1);
size_t stop = v_i;
for (; v_j < stop; ++v_j) {
(t_136 = (t_128 = (t_125 = sl_child(v_self, v_d, v_j), sl_spelling(v_self, t_125, ((size_t)0))), !equal(t_128, sl_spelling(v_self, v_f, ((size_t)0)))), sl_need(v_self, t_136, v_f, SL_BYTES("duplicate field")));
}}
ty_Type v_t = sl_child_type(v_self, v_f, ((size_t)1));
(void)v_t;
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
sl_unavailable(v_self, sl_child(v_self, v_f, ((size_t)1)));
} else {
}
size_t v_dep = sl_type_id(v_self, v_t);
(void)v_dep;
(t_227 = ((((sl_scalar(v_self, v_t) || sl_resource(v_t)) || (v_state && sl_vector(v_t))) || ((!sl_compiler_mode(v_self)) && sl_owner(v_self, v_t))) || ((((v_dep!=((size_t)0)) && (!sl_state_type(v_self, v_t))) && (!sl_is_kind(v_self, v_dep, sl_KCallback()))) && (!sl_owner_result(v_self, v_t)))), t_233 = sl_child(v_self, v_f, ((size_t)1)), sl_need(v_self, t_227, t_233, SL_BYTES("unsupported field type")));
(t_250 = (((!sl_owner(v_self, v_t)) || v_state) || sl_owns_fields(v_self, v_d)), t_256 = sl_child(v_self, v_f, ((size_t)1)), sl_need(v_self, t_250, t_256, SL_BYTES("unsupported owned field")));
sl_note_number(v_self, v_f, v_dep);
if ((!v_state)) {
sl_add_parameter(v_self, v_t);
} else {
}
}}
}
}
static void sl_check_named_path(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_17;
size_t t_13;
{
(t_17 = (t_13 = sl_path_parts(v_self, v_id), (t_13>((size_t)0))), sl_need(v_self, t_17, v_id, SL_BYTES("expected a named owner")));
if (sl_is_kind(v_self, v_id, sl_KVariable())) {
sl_check_local(v_self, v_id, sl_KVariable());
} else {
sl_check_field(v_self, v_id, sl_is_kind(v_self, v_id, sl_KProject()));
}
}
}
static void sl_check_field(Compiler * v_self, size_t v_id, bool v_nested) {
(void)v_self;
(void)v_id;
(void)v_nested;
size_t t_41;
bool t_121;
Bytes t_176;
bool t_216;
Bytes t_242;
bool t_271;
ty_Type t_267;
{
size_t v_base = sl_child(v_self, v_id, ((size_t)0));
(void)v_base;
if ((v_nested && sl_state_field(v_self, v_base))) {
sl_check_field(v_self, v_base, false);
} else {
if (((v_nested && (!sl_compiler_mode(v_self))) && (t_41 = sl_path_parts(v_self, v_base), (t_41>((size_t)0))))) {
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
ty_Type v_t = sl_inferred_type(v_self, v_base);
(void)v_t;
(t_121 = (!sl_same_type(v_t, sl_TUnknown())), sl_need(v_self, t_121, v_base, SL_BYTES("unknown local")));
size_t v_field = sl_child(v_self, v_id, ((size_t)1));
(void)v_field;
bool v_byte_field = ((sl_same_type(v_t, sl_TByteVec()) && v_nested) && (!sl_is_kind(v_self, v_base, sl_KVariable())));
(void)v_byte_field;
if (((((sl_same_type(v_t, sl_TBytes()) || sl_view_type(v_t)) || sl_vector(v_t)) || v_byte_field) && (t_176 = sl_text(v_self, v_field), equal(t_176, SL_BYTES("len"))))) {
sl_annotate(v_self, v_id, sl_TUsize());
} else {
{
size_t v_d = sl_type_id(v_self, (sl_context_type(v_t) ? sl_TNamed(SL_BYTES("CompilerState")) : v_t));
(void)v_d;
(t_216 = ((v_d!=((size_t)0)) && sl_is_kind(v_self, v_d, sl_KRecord())), sl_need(v_self, t_216, v_field, SL_BYTES("expected a record")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, v_i);
(void)v_f;
if ((t_242 = sl_spelling(v_self, v_f, ((size_t)0)), equal(t_242, sl_text(v_self, v_field)))) {
sl_annotate(v_self, v_id, sl_child_type(v_self, v_f, ((size_t)1)));
} else {
}
}}
(t_271 = (!(t_267 = sl_inferred_type(v_self, v_id), sl_same_type(t_267, sl_TUnknown()))), sl_need(v_self, t_271, v_field, SL_BYTES("unknown field")));
}
}
}
}
static Bytes sl_field_format(const Compiler * v_self, size_t v_id, bool v_nested) {
(void)v_self;
(void)v_id;
(void)v_nested;
ty_Type t_37;
ty_Type t_71;
return (sl_context_type(sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0)))) ? (v_nested ? SL_BYTES("($0)->f_$1") : SL_BYTES("v_$0->f_$1")) : (((((t_37 = sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0))), sl_same_type(t_37, sl_TBytes())) || sl_view_type(sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0))))) || sl_vector(sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0))))) || (t_71 = sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0))), sl_same_type(t_71, sl_TByteVec()))) ? (v_nested ? SL_BYTES("($0).len") : SL_BYTES("v_$0.len")) : (v_nested ? SL_BYTES("($0).f_$1") : SL_BYTES("v_$0.f_$1"))));
}
static void sl_emit_record(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
{
sl_write(v_self, SL_BYTES("typedef struct {\n"));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, v_i);
(void)v_f;
sl_write_type(v_self, sl_child_type(v_self, v_f, ((size_t)1)));
sl_render(v_self, v_f, SL_BYTES(" f_$0;\n"));
}}
sl_render(v_self, v_d, SL_BYTES("} ty_$0;\n"));
if ((!sl_state_type(v_self, sl_child_type(v_self, v_d, ((size_t)0))))) {
sl_emit_record_constructor(v_self, v_d);
} else {
}
if (sl_owns_fields(v_self, v_d)) {
sl_emit_record_owner(v_self, v_d);
} else {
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
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, v_i);
(void)v_f;
if (v_i>((size_t)1)) {
sl_write(v_self, SL_BYTES(", "));
} else {
}
sl_write_type(v_self, sl_child_type(v_self, v_f, ((size_t)1)));
sl_render(v_self, v_f, SL_BYTES(" v_$0"));
}}
sl_render(v_self, v_d, SL_BYTES(") { return (ty_$0){"));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
if (v_i>((size_t)1)) {
sl_write(v_self, SL_BYTES(", "));
} else {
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
return (sl_is_kind(v_self, v_d, sl_KTypeApply()) ? sl_type_id(v_self, sl_child_type(v_self, v_d, v_i)) : sl_number_of(v_self, sl_child(v_self, v_d, v_i)));
}
static size_t sl_blocked_by(const Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_37;
size_t v_blocked = ((size_t)0);
(void)v_blocked;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_dependency = sl_dependency_of(v_self, v_d, v_i);
(void)v_dependency;
if (((v_dependency!=((size_t)0)) && (t_37 = sl_number_of(v_self, v_dependency), (t_37==((size_t)0))))) {
{
v_blocked = v_dependency;
}
} else {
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
size_t t_126;
bool t_211;
size_t t_207;
size_t t_217;
bool t_253;
bool t_294;
bool t_312;
size_t t_324;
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
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_dep = sl_dependency_of(v_self, v_d, v_i);
(void)v_dep;
ty_Type v_t = sl_member_type(v_self, v_d, v_i);
(void)v_t;
if ((v_state && (v_dep!=((size_t)0)))) {
(t_84 = (t_80 = sl_number_of(v_self, sl_child(v_self, v_dep, ((size_t)0))), (t_80==((size_t)0))), t_90 = sl_child(v_self, v_d, v_i), sl_need(v_self, t_84, t_90, SL_BYTES("compiler state cannot contain nested handles")));
} else {
}
if ((!sl_shareable(v_self, v_t, v_dep))) {
{
v_shared = false;
}
} else {
}
if ((sl_resource(v_t) || ((v_dep!=((size_t)0)) && (t_126 = sl_number_of(v_self, sl_child(v_self, v_dep, ((size_t)0))), (t_126!=((size_t)0)))))) {
{
v_handles = true;
}
} else {
}
size_t v_size = ((v_dep!=((size_t)0)) ? sl_number_of(v_self, v_dep) : ((((sl_same_type(v_t, sl_TF64()) || sl_same_type(v_t, sl_TI64())) || sl_same_type(v_t, sl_TU64())) || sl_same_type(v_t, sl_TFileMapping())) ? ((size_t)4) : (sl_same_type(v_t, sl_TBytes()) ? ((size_t)2) : (sl_owner(v_self, v_t) ? ((size_t)3) : ((size_t)1)))));
(void)v_size;
if (v_record) {
{
(t_211 = (v_size<=(t_207 = sl_record_limit(v_self), sub(t_207, v_words))), t_217 = sl_child(v_self, v_d, v_i), sl_need(v_self, t_211, t_217, SL_BYTES("record layout too large")));
v_words = add(v_words, v_size);
}
} else {
if (v_size>v_words) {
{
v_words = v_size;
}
} else {
}
}
}}
if ((!v_record)) {
{
(t_253 = (v_words<sl_record_limit(v_self)), sl_need(v_self, t_253, v_d, SL_BYTES("union layout too large")));
v_words = add(v_words, ((size_t)1));
}
} else {
}
sl_note_number(v_self, v_d, v_words);
size_t v_usage = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0)));
(void)v_usage;
if (v_usage!=((size_t)0)) {
(t_294 = (!v_handles), sl_need(v_self, t_294, v_usage, SL_BYTES("a vector element cannot contain a resource handle")));
} else {
}
if ((v_record && sl_owns_fields(v_self, v_d))) {
(t_312 = (!v_handles), sl_need(v_self, t_312, v_d, SL_BYTES("an owning record cannot contain a resource handle")));
} else {
(t_324 = sl_child(v_self, v_d, ((size_t)0)), sl_note_number(v_self, t_324, ((!v_shared) ? ((size_t)1) : (v_handles ? ((size_t)2) : ((size_t)0)))));
}
}
}
static void sl_emit_layouts(Compiler * v_self, size_t v_file) {
(void)v_self;
(void)v_file;
size_t t_114;
size_t t_123;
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
if (((!sl_same_kind(v_k, sl_KFunction())) && (!sl_same_kind(v_k, sl_KCallback())))) {
{
v_left = add(v_left, ((size_t)1));
}
} else {
}
}}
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
if ((((!sl_is_kind(v_self, v_d, sl_KFunction())) && (!sl_is_kind(v_self, v_d, sl_KCallback()))) && (t_114 = sl_number_of(v_self, v_d), (t_114==((size_t)0))))) {
{
if (t_123 = sl_blocked_by(v_self, v_d), (t_123==((size_t)0))) {
{
sl_measure_layout(v_self, v_d);
if (sl_is_kind(v_self, v_d, sl_KRecord())) {
sl_emit_record(v_self, v_d);
} else {
sl_emit_sum(v_self, v_d);
}
v_left = sub(v_left, ((size_t)1));
}
} else {
{
v_blocked = v_d;
}
}
}
} else {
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
} else {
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
sl_unavailable(v_self, sl_child(v_self, v_d, v_i));
} else {
}
(t_62 = (((sl_same_type(v_t, sl_TUnit()) || sl_owner(v_self, v_t)) && (v_i==((size_t)1))) || sl_value_type(v_self, v_t)), t_68 = sl_child(v_self, v_d, v_i), sl_need(v_self, t_62, t_68, SL_BYTES("unsupported Result payload")));
}}
}
}
static bool sl_needs_context(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
ty_Type t_40;
return (sl_is_kind(v_self, v_id, sl_KNumber()) || ((sl_is_kind(v_self, v_id, sl_KCall()) && sl_result_case(sl_original(v_self, sl_child(v_self, v_id, ((size_t)0))))) && (t_40 = sl_return_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))), sl_same_type(t_40, sl_TUnknown()))));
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
size_t t_205;
Bytes t_211;
{
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
bool v_success = (t_24 = sl_original(v_self, v_site), equal(t_24, SL_BYTES("Ok")));
(void)v_success;
ty_Type v_payload = (t_35 = sl_type_id(v_self, v_t), sl_child_type(v_self, t_35, (v_success ? ((size_t)1) : ((size_t)2))));
(void)v_payload;
(t_69 = ((t_49 = sl_arity(v_self, v_id), (t_49==((size_t)2))) || (sl_same_type(v_payload, sl_TUnit()) && (t_63 = sl_arity(v_self, v_id), (t_63==((size_t)1))))), sl_need(v_self, t_69, v_id, SL_BYTES("wrong number of constructor arguments")));
if (t_78 = sl_arity(v_self, v_id), (t_78==((size_t)2))) {
{
if (sl_owner(v_self, v_payload)) {
sl_error_at(v_self, v_id, SL_BYTES("owned Ok must be a direct return"));
} else {
if (sl_same_type(v_payload, sl_TUnit())) {
{
ty_NodeKind v_k = sl_node_kind(v_self, sl_child(v_self, v_id, ((size_t)1)));
(void)v_k;
(t_136 = (((sl_same_kind(v_k, sl_KUnit()) || sl_same_kind(v_k, sl_KCall())) || sl_same_kind(v_k, sl_KTry())) || sl_same_kind(v_k, sl_KMethod())), t_142 = sl_child(v_self, v_id, ((size_t)1)), sl_need(v_self, t_136, t_142, SL_BYTES("expected a Unit expression")));
sl_check_stmt(v_self, sl_child(v_self, v_id, ((size_t)1)));
if (sl_same_kind(v_k, sl_KCall())) {
{
{
ty_0G0 t_194 = sl_function_id(v_self, (t_167 = sl_child(v_self, v_id, ((size_t)1)), sl_spelling(v_self, t_167, ((size_t)0))));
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
} else {
}
}
} else {
(t_205 = sl_child(v_self, v_id, ((size_t)1)), t_211 = sl_original(v_self, v_site), sl_check_as(v_self, t_205, v_payload, t_211, ((size_t)1)));
}
}
}
} else {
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
size_t t_123;
size_t t_139;
ty_Type t_147;
size_t t_144;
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
sl_begin_types(v_self, v_input, v_decl);
} else {
}
if ((!sl_same_type(v_want, sl_TUnknown()))) {
(t_123 = sl_child(v_self, v_pattern, ((size_t)1)), sl_infer_pattern(v_self, v_input, t_123, v_want, v_input));
} else {
}
(t_139 = sl_child(v_self, v_pattern, ((size_t)2)), t_147 = (t_144 = sl_type_id(v_self, v_result), sl_child_type(v_self, t_144, ((size_t)2))), sl_infer_pattern(v_self, v_input, t_139, t_147, v_input));
}
} else {
}
}
} else {
}
}
} else {
}
}
}
static void sl_check_try(Compiler * v_self, size_t v_id, ty_Type v_want) {
(void)v_self;
(void)v_id;
(void)v_want;
size_t t_17;
ty_Span t_61;
Bytes t_71;
ty_Span t_88;
Bytes t_98;
size_t t_115;
ty_Span t_141;
Bytes t_149;
Bytes t_153;
{
ty_Type v_result = (t_17 = sl_number_of(v_self, v_id), sl_child_type(v_self, t_17, ((size_t)2)));
(void)v_result;
size_t v_input = sl_child(v_self, v_id, ((size_t)0));
(void)v_input;
sl_guide_try(v_self, v_input, v_want, v_result);
sl_check(v_self, v_input, sl_TUnknown());
ty_Type v_source = sl_inferred_type(v_self, v_input);
(void)v_source;
if ((!sl_result_key(v_result))) {
(t_61 = sl_source_span(v_self, sl_NodeId(v_id)), t_71 = sl_diagnostic_type(v_self, v_result), sl_report(v_self, t_61, SL_BYTES("expected_result"), SL_BYTES("\077 requires a Result return type"), SL_BYTES("Result[T,E]"), t_71, SL_BYTES(""), ((size_t)0)));
} else {
if ((!sl_result_key(v_source))) {
(t_88 = sl_source_span(v_self, sl_NodeId(v_input)), t_98 = sl_diagnostic_type(v_self, v_source), sl_report(v_self, t_88, SL_BYTES("expected_result"), SL_BYTES("\077 requires a Result operand"), SL_BYTES("Result[T,E]"), t_98, SL_BYTES(""), ((size_t)0)));
} else {
{
size_t v_d = sl_type_id(v_self, v_source);
(void)v_d;
ty_Type v_expected = (t_115 = sl_type_id(v_self, v_result), sl_child_type(v_self, t_115, ((size_t)2)));
(void)v_expected;
ty_Type v_actual = sl_child_type(v_self, v_d, ((size_t)2));
(void)v_actual;
if ((!sl_same_type(v_expected, v_actual))) {
(t_141 = sl_source_span(v_self, sl_NodeId(v_id)), t_149 = sl_diagnostic_type(v_self, v_expected), t_153 = sl_diagnostic_type(v_self, v_actual), sl_report(v_self, t_141, SL_BYTES("error_type"), SL_BYTES("\077 cannot change the error type"), t_149, t_153, SL_BYTES(""), ((size_t)0)));
} else {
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
sl_render(v_self, v_id, (v_ok ? SL_BYTES(",.data.p_Ok=$1") : SL_BYTES(",.data.p_Err=$1")));
} else {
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
ty_0G0 t_17 = sl_function_id(v_self, SL_BYTES("run_request"));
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
return (sl_same_type(v_t, sl_TNamed(SL_BYTES("CompilerState"))) && sl_hosted(v_self));
}
static bool sl_hosted(const Compiler * v_self) {
(void)v_self;
ty_Type t_12;
return (sl_compiler_mode(v_self) && (t_12 = sl_return_type(v_self, SL_BYTES("baseline")), sl_same_type(t_12, sl_TCompilerIn())));
}
static bool sl_context_type(ty_Type v_t) {
(void)v_t;
return (sl_same_type(v_t, sl_TCompilerIn()) || sl_same_type(v_t, sl_TParserIn()));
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
} else {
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
ty_Type t_17;
size_t t_24;
ty_Type t_36;
ty_Type t_47;
ty_Type t_58;
ty_Type t_69;
ty_Type t_80;
return (((((((t_17 = sl_return_type(v_self, v_name), sl_same_type(t_17, sl_TUnit())) && (t_24 = sl_arg_count(v_self, v_name), (t_24==((size_t)5)))) && (t_36 = sl_argument_type(v_self, v_name, ((size_t)0)), sl_same_type(t_36, v_context))) && (t_47 = sl_argument_type(v_self, v_name, ((size_t)1)), sl_same_type(t_47, sl_TBytes()))) && (t_58 = sl_argument_type(v_self, v_name, ((size_t)2)), sl_same_type(t_58, sl_TUsize()))) && (t_69 = sl_argument_type(v_self, v_name, ((size_t)3)), sl_same_type(t_69, sl_TUsize()))) && (t_80 = sl_argument_type(v_self, v_name, ((size_t)4)), sl_same_type(t_80, v_last)));
}
static void sl_check_host(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_92;
ty_Type t_59;
size_t t_69;
ty_Type t_79;
size_t t_87;
{
(t_92 = (((((((((sl_entry(v_self, SL_BYTES("run_request"), sl_TCompilerMut()) && sl_entry(v_self, SL_BYTES("start_parser"), sl_TParserMut())) && sl_entry(v_self, SL_BYTES("enter"), sl_TParserMut())) && sl_entry(v_self, SL_BYTES("leave"), sl_TParserMut())) && sl_tree_entry(v_self, SL_BYTES("store_node"), sl_TCompilerMut(), sl_TUsize())) && sl_tree_entry(v_self, SL_BYTES("syntax_issue"), sl_TCompilerMut(), sl_TBytes())) && (t_59 = sl_return_type(v_self, SL_BYTES("read_options")), sl_same_type(t_59, sl_TNamed(SL_BYTES("Settings"))))) && (t_69 = sl_arg_count(v_self, SL_BYTES("read_options")), (t_69==((size_t)0)))) && (t_79 = sl_return_type(v_self, SL_BYTES("frame_size")), sl_same_type(t_79, sl_TUsize()))) && (t_87 = sl_arg_count(v_self, SL_BYTES("frame_size")), (t_87==((size_t)0)))), sl_need(v_self, t_92, v_id, SL_BYTES("invalid compiler host interface")));
sl_host_member(v_self, v_id, SL_BYTES("CompilerState"), SL_BYTES("config"), sl_TNamed(SL_BYTES("Settings")));
sl_host_member(v_self, v_id, SL_BYTES("CompilerState"), SL_BYTES("source"), sl_TBytes());
sl_host_member(v_self, v_id, SL_BYTES("CompilerState"), SL_BYTES("output"), sl_TBuffer());
sl_host_member(v_self, v_id, SL_BYTES("CompilerState"), SL_BYTES("saved_output"), sl_TBytes());
sl_host_member(v_self, v_id, SL_BYTES("Settings"), SL_BYTES("session"), sl_TBool());
sl_host_member(v_self, v_id, SL_BYTES("SourceRead"), SL_BYTES("fault"), sl_TUsize());
sl_host_member(v_self, v_id, SL_BYTES("SourceRead"), SL_BYTES("data"), sl_TBytes());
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
(t_52 = (((!v_writing) || sl_same_type(v_t, sl_TCompilerMut())) || sl_same_type(v_t, sl_TParserMut())), sl_need(v_self, t_52, v_n, SL_BYTES("read-only compiler context")));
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
(t_104 = ((sl_same_type(v_mode, sl_TCompilerMut()) || sl_same_type(v_mode, sl_TParserMut())) || ((v_argument==((size_t)1)) && (v_map_read || v_buffer_read))), sl_need(v_self, t_104, v_id, SL_BYTES("cannot expose a handle from a read-only compiler context")));
}
}
static void sl_check_slot(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_43;
ty_Type t_39;
size_t t_57;
ty_Type t_82;
{
size_t v_field = sl_child(v_self, v_id, ((size_t)0));
(void)v_field;
if (sl_compiler_mode(v_self)) {
sl_check_table(v_self, v_field, false);
} else {
{
sl_check_named_path(v_self, v_field);
(t_43 = (sl_vector(sl_inferred_type(v_self, v_field)) || (t_39 = sl_inferred_type(v_self, v_field), sl_same_type(t_39, sl_TByteVec()))), sl_need(v_self, t_43, v_field, SL_BYTES("non-vector fields are read-only")));
}
}
(t_57 = sl_child(v_self, v_id, ((size_t)1)), sl_check(v_self, t_57, sl_TUsize()));
if (sl_compiler_mode(v_self)) {
sl_check_table_index(v_self, v_field, sl_child(v_self, v_id, ((size_t)1)));
} else {
}
sl_annotate(v_self, v_id, ((t_82 = sl_inferred_type(v_self, v_field), sl_same_type(t_82, sl_TByteVec())) ? sl_TU8() : sl_element(sl_inferred_type(v_self, v_field))));
}
}
static void sl_check_table_index(Compiler * v_self, size_t v_table, size_t v_id) {
(void)v_self;
(void)v_table;
(void)v_id;
size_t t_22;
{
if ((sl_is_kind(v_self, v_id, sl_KMethod()) && (t_22 = sl_child(v_self, v_id, ((size_t)0)), sl_is_kind(v_self, t_22, sl_KField())))) {
sl_check_disjoint(v_self, v_table, sl_child(v_self, v_id, ((size_t)0)));
} else {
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
size_t t_45;
size_t t_64;
bool t_82;
size_t t_78;
bool t_119;
{
(t_11 = sl_hosted(v_self), sl_need(v_self, t_11, v_id, SL_BYTES("fields and slices are read-only")));
size_t v_place = sl_child(v_self, v_id, ((size_t)0));
(void)v_place;
size_t v_value = sl_child(v_self, v_id, ((size_t)1));
(void)v_value;
if ((sl_is_kind(v_self, v_place, sl_KProject()) && (t_45 = sl_child(v_self, v_place, ((size_t)0)), sl_is_kind(v_self, t_45, sl_KSlotIndex())))) {
{
size_t v_slot = sl_child(v_self, v_place, ((size_t)0));
(void)v_slot;
(t_64 = sl_child(v_self, v_slot, ((size_t)0)), sl_check_table(v_self, t_64, true));
sl_check_field(v_self, v_place, true);
(t_82 = (t_78 = sl_type_id(v_self, sl_inferred_type(v_self, v_slot)), (t_78!=((size_t)0))), sl_need(v_self, t_82, v_place, SL_BYTES("expected a table of records")));
}
} else {
sl_check_state_field(v_self, v_place, true);
}
ty_Type v_t = sl_inferred_type(v_self, v_place);
(void)v_t;
if (sl_vector(v_t)) {
{
(t_119 = (sl_is_kind(v_self, v_value, sl_KCall()) && (!sl_named_call(v_self, v_value, SL_BYTES("move")))), sl_need(v_self, t_119, v_value, SL_BYTES("expected a fresh compiler table")));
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
sl_render(v_self, v_slot, SL_BYTES("size_t pos = $1;\n"));
} else {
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
sl_render(v_self, v_id, SL_BYTES("slop_vec_drop(&$0);\n"));
} else {
}
sl_operand(v_self, v_id, ((size_t)0));
}
}
sl_write(v_self, SL_BYTES(" = value;\n}\n"));
}
}
static void sl_emit_state(Compiler * v_self) {
(void)v_self;
{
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
sl_render(v_self, v_f, SL_BYTES("slop_vec_drop(&state->f_$0);\n"));
} else {
}
}}
sl_write(v_self, SL_BYTES("}\n"));
}
}
static bool sl_cursor_helper(Bytes v_name) {
(void)v_name;
return (((((((((equal(v_name, SL_BYTES("start_parser")) || equal(v_name, SL_BYTES("enter"))) || equal(v_name, SL_BYTES("leave"))) || equal(v_name, SL_BYTES("set_current"))) || equal(v_name, SL_BYTES("record_node"))) || equal(v_name, SL_BYTES("advance"))) || equal(v_name, SL_BYTES("set_wrap"))) || equal(v_name, SL_BYTES("leaf"))) || equal(v_name, SL_BYTES("finish"))) || equal(v_name, SL_BYTES("fail")));
}
static void sl_mark_next_pair(Compiler * v_self, size_t v_cursor, size_t v_one, Bytes v_index) {
(void)v_self;
(void)v_cursor;
(void)v_one;
(void)v_index;
Bytes t_24;
Bytes t_42;
size_t t_54;
if ((((sl_is_kind(v_self, v_cursor, sl_KVariable()) && (t_24 = sl_spelling(v_self, v_cursor, ((size_t)0)), equal(t_24, v_index))) && sl_is_kind(v_self, v_one, sl_KNumber())) && (t_42 = sl_spelling(v_self, v_one, ((size_t)0)), equal(t_42, SL_BYTES("1"))))) {
(t_54 = sl_child(v_self, v_one, ((size_t)0)), sl_note_number(v_self, t_54, ((size_t)1)));
} else {
}
}
static void sl_mark_next_body(Compiler * v_self, size_t v_id, Bytes v_index) {
(void)v_self;
(void)v_id;
(void)v_index;
size_t t_66;
{
if (sl_is_kind(v_self, v_id, sl_KAdd())) {
{
size_t v_left = sl_child(v_self, v_id, ((size_t)0));
(void)v_left;
size_t v_right = sl_child(v_self, v_id, ((size_t)1));
(void)v_right;
sl_mark_next_pair(v_self, v_left, v_right, v_index);
sl_mark_next_pair(v_self, v_right, v_left, v_index);
}
} else {
}
{
size_t v_j = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
(t_66 = sl_child(v_self, v_id, v_j), sl_mark_next_body(v_self, t_66, v_index));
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
return ((((sl_same_type(v_t, sl_TUsize()) || sl_same_type(v_t, sl_TU8())) || sl_same_type(v_t, sl_TBool())) || sl_same_type(v_t, sl_TBytes())) || ((!sl_compiler_mode(v_self)) && (sl_same_type(v_t, sl_TF64()) || sl_integer_type(v_t))));
}
static bool sl_host_type(ty_Type v_t) {
(void)v_t;
return ((sl_same_type(v_t, sl_TPathTree()) || sl_same_type(v_t, sl_TFileMapping())) || sl_same_type(v_t, sl_TInput()));
}
static bool sl_resource(ty_Type v_t) {
(void)v_t;
return (((((sl_same_type(v_t, sl_TWords()) || sl_same_type(v_t, sl_TStrings())) || sl_same_type(v_t, sl_TBuffer())) || sl_same_type(v_t, sl_TWordMap())) || sl_same_type(v_t, sl_TPattern())) || sl_host_type(v_t));
}
static bool sl_nominal_name(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
return (((((((((((!sl_same_type(v_t, sl_TUnknown())) && (!sl_scalar(v_self, v_t))) && (!sl_resource(v_t))) && (!sl_same_type(v_t, sl_TUnit()))) && (!sl_same_type(v_t, sl_TMark()))) && ((!sl_same_type(v_t, sl_TToken())) || (!sl_compiler_mode(v_self)))) && (!sl_same_type(v_t, sl_TNamed(SL_BYTES("Parser"))))) && (!sl_same_type(v_t, sl_TNamed(SL_BYTES("Compiler"))))) && (!sl_same_type(v_t, sl_TF64()))) && (!sl_same_type(v_t, sl_TNamed(SL_BYTES("Vec"))))) && (!sl_storage_type(v_t)));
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
static Bytes sl_arm_name(const Compiler * v_self, size_t v_d, size_t v_arm) {
(void)v_self;
(void)v_d;
(void)v_arm;
return (sl_is_kind(v_self, v_d, sl_KTypeApply()) ? sl_original(v_self, sl_child(v_self, v_arm, ((size_t)0))) : sl_spelling(v_self, v_arm, ((size_t)0)));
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
} else {
}
}}
return v_index;
}
static void sl_sum_header(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
bool t_29;
bool t_43;
size_t t_39;
bool t_79;
size_t t_74;
size_t t_88;
size_t t_99;
size_t t_109;
bool t_169;
size_t t_184;
{
ty_Type v_t = sl_child_type(v_self, v_d, ((size_t)0));
(void)v_t;
(t_29 = (sl_nominal_name(v_self, v_t) && (!sl_parallel_fold(sl_type_key(v_t)))), sl_need(v_self, t_29, v_d, SL_BYTES("reserved type name")));
(t_43 = (t_39 = sl_type_id(v_self, v_t), (t_39==v_d)), sl_need(v_self, t_43, v_d, SL_BYTES("duplicate type")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_v = sl_child(v_self, v_d, v_i);
(void)v_v;
(t_79 = (sl_is_kind(v_self, v_v, sl_KVariant()) && (t_74 = sl_arity(v_self, v_v), (t_74<=((size_t)2)))), sl_need(v_self, t_79, v_v, SL_BYTES("expected a variant with at most one payload")));
if (t_88 = sl_template_of(v_self, v_d), (t_88==((size_t)0))) {
(t_99 = sl_child(v_self, v_v, ((size_t)0)), sl_register(v_self, t_99, v_t, false));
} else {
}
if (t_109 = sl_arity(v_self, v_v), (t_109==((size_t)2))) {
{
ty_Type v_payload = sl_child_type(v_self, v_v, ((size_t)1));
(void)v_payload;
if ((sl_wasm_mode(v_self) && sl_host_type(v_payload))) {
sl_unavailable(v_self, sl_child(v_self, v_v, ((size_t)1)));
} else {
}
size_t v_dep = sl_type_id(v_self, v_payload);
(void)v_dep;
(t_169 = (sl_value_type(v_self, v_payload) && ((!sl_compiler_mode(v_self)) || ((!sl_same_type(v_payload, sl_TToken())) && (!sl_same_type(v_payload, sl_TMark()))))), sl_need(v_self, t_169, v_v, SL_BYTES("unsupported union payload")));
sl_note_number(v_self, v_v, v_dep);
if (t_184 = sl_template_of(v_self, v_d), (t_184==((size_t)0))) {
sl_add_parameter(v_self, v_payload);
} else {
}
}
} else {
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
static Bytes sl_missing_case(const Compiler * v_self, size_t v_id, size_t v_d) {
(void)v_self;
(void)v_id;
(void)v_d;
Bytes t_51;
Bytes v_missing = SL_BYTES("");
(void)v_missing;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
Bytes v_name = sl_variant_name(v_self, v_d, v_i);
(void)v_name;
bool v_seen = false;
(void)v_seen;
{
size_t v_j = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
v_seen = (v_seen || (t_51 = sl_arm_name(v_self, v_d, sl_child(v_self, v_id, v_j)), equal(t_51, v_name)));
}}
if (((!v_seen) && equal(v_missing, SL_BYTES("")))) {
{
v_missing = v_name;
}
} else {
}
}}
return v_missing;
}
static void sl_check_match(Compiler * v_self, size_t v_id, ty_Type v_result) {
(void)v_self;
(void)v_id;
(void)v_result;
bool t_40;
bool t_83;
bool t_108;
Bytes t_104;
bool t_140;
size_t t_127;
size_t t_163;
size_t t_182;
size_t t_178;
size_t t_194;
ty_Span t_208;
Bytes t_218;
{
size_t v_value = sl_child(v_self, v_id, ((size_t)0));
(void)v_value;
sl_check(v_self, v_value, sl_TUnknown());
size_t v_d = sl_sum_id(v_self, sl_inferred_type(v_self, v_value));
(void)v_d;
(t_40 = (v_d!=((size_t)0)), sl_need(v_self, t_40, v_value, SL_BYTES("match requires a tagged union")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_arm = sl_child(v_self, v_id, v_i);
(void)v_arm;
Bytes v_name = sl_arm_name(v_self, v_d, v_arm);
(void)v_name;
size_t v_index = sl_variant_index(v_self, v_d, v_name);
(void)v_index;
(t_83 = (v_index!=((size_t)0)), sl_need(v_self, t_83, v_arm, SL_BYTES("variant does not belong to this type")));
{
size_t v_j = ((size_t)1);
size_t stop = v_i;
for (; v_j < stop; ++v_j) {
(t_108 = (t_104 = sl_arm_name(v_self, v_d, sl_child(v_self, v_id, v_j)), !equal(t_104, v_name)), sl_need(v_self, t_108, v_arm, SL_BYTES("duplicate match arm")));
}}
ty_Type v_payload = sl_member_type(v_self, v_d, v_index);
(void)v_payload;
(t_140 = (t_127 = sl_arity(v_self, v_arm), (t_127==(sl_same_type(v_payload, sl_TUnit()) ? ((size_t)2) : ((size_t)3)))), sl_need(v_self, t_140, v_arm, SL_BYTES("wrong number of pattern bindings")));
size_t v_base = sl_local_count(v_self);
(void)v_base;
if ((!sl_same_type(v_payload, sl_TUnit()))) {
(t_163 = sl_child(v_self, v_arm, ((size_t)1)), sl_bind(v_self, t_163, v_payload, false, false));
} else {
}
(t_182 = sl_child(v_self, v_arm, (t_178 = sl_arity(v_self, v_arm), sub(t_178, ((size_t)1)))), sl_check_body(v_self, t_182, v_result));
sl_rewind_locals(v_self, v_base);
}}
if ((!(t_194 = sl_arity(v_self, v_id), (t_194==sl_arity(v_self, v_d))))) {
(t_208 = sl_source_span(v_self, sl_NodeId(v_id)), t_218 = sl_missing_case(v_self, v_id, v_d), sl_report(v_self, t_208, SL_BYTES("missing_case"), SL_BYTES("non-exhaustive match"), t_218, SL_BYTES(""), SL_BYTES(""), ((size_t)0)));
} else {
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
static void sl_emit_sum(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_104;
size_t t_129;
{
bool v_applied = sl_is_kind(v_self, v_d, sl_KTypeApply());
(void)v_applied;
ty_Type v_t = (v_applied ? sl_type_at(v_self, v_d) : sl_child_type(v_self, v_d, ((size_t)0)));
(void)v_t;
sl_write(v_self, SL_BYTES("typedef struct { size_t tag; union { bool empty;\n"));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
ty_Type v_payload = sl_member_type(v_self, v_d, v_i);
(void)v_payload;
if ((!sl_same_type(v_payload, sl_TUnit()))) {
{
sl_write_type(v_self, v_payload);
sl_write(v_self, SL_BYTES(" p_"));
sl_write(v_self, sl_variant_name(v_self, v_d, v_i));
sl_write(v_self, SL_BYTES(";\n"));
}
} else {
}
}}
sl_write(v_self, SL_BYTES("} data; } ty_"));
sl_write(v_self, sl_type_key(v_t));
sl_write(v_self, SL_BYTES(";\n"));
{
size_t v_i = ((size_t)1);
size_t stop = ((v_applied || (t_104 = sl_template_of(v_self, v_d), (t_104!=((size_t)0)))) ? ((size_t)1) : sl_arity(v_self, v_d));
for (; v_i < stop; ++v_i) {
size_t v_v = sl_child(v_self, v_d, v_i);
(void)v_v;
bool v_payload = (t_129 = sl_arity(v_self, v_v), (t_129==((size_t)2)));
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
sl_render(v_self, v_v, SL_BYTES(",.data.p_$0=x"));
} else {
}
sl_write(v_self, SL_BYTES("}; }\n"));
}}
}
}
static void sl_emit_match(Compiler * v_self, size_t v_id, ty_Type v_result) {
(void)v_self;
(void)v_id;
(void)v_result;
size_t t_100;
Bytes t_127;
size_t t_172;
size_t t_168;
{
size_t v_value = sl_child(v_self, v_id, ((size_t)0));
(void)v_value;
ty_Type v_t = sl_inferred_type(v_self, v_value);
(void)v_t;
size_t v_d = sl_sum_id(v_self, v_t);
(void)v_d;
sl_write(v_self, SL_BYTES("{\n"));
sl_write_type(v_self, v_t);
sl_render(v_self, v_id, SL_BYTES(" $i = $0;\nswitch ($i.tag) {\n"));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_arm = sl_child(v_self, v_id, v_i);
(void)v_arm;
Bytes v_name = sl_arm_name(v_self, v_d, v_arm);
(void)v_name;
size_t v_index = sl_variant_index(v_self, v_d, v_name);
(void)v_index;
sl_write(v_self, SL_BYTES("case "));
sl_digits(v_self, v_index, ((size_t)10), ((size_t)1));
sl_write(v_self, SL_BYTES(": {\n"));
size_t v_base = sl_local_count(v_self);
(void)v_base;
if (t_100 = sl_arity(v_self, v_arm), (t_100==((size_t)3))) {
{
ty_Type v_payload = sl_member_type(v_self, v_d, v_index);
(void)v_payload;
sl_write_type(v_self, v_payload);
if (sl_owner(v_self, v_payload)) {
(t_127 = sl_spelling(v_self, v_arm, ((size_t)1)), sl_bind_local(v_self, t_127, v_payload, false));
} else {
}
sl_render(v_self, v_arm, SL_BYTES(" v_$1 = "));
sl_temp(v_self, v_id);
sl_write(v_self, SL_BYTES(".data.p_"));
sl_write(v_self, v_name);
sl_render(v_self, v_arm, SL_BYTES(";\n(void)v_$1;\n"));
}
} else {
}
(t_172 = sl_child(v_self, v_arm, (t_168 = sl_arity(v_self, v_arm), sub(t_168, ((size_t)1)))), sl_function_body(v_self, t_172, v_result));
if (sl_same_type(v_result, sl_TUnit())) {
{
sl_drop_to(v_self, v_base, false);
sl_write(v_self, SL_BYTES("break;\n"));
}
} else {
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
SL_VEC_PUSH(ty_NodeId, &v_ids, (sl_NodeId(v_d)));
} else {
}
}}
SlopVec out_t_61 = slop_vec_take(&v_ids);
slop_vec_drop(&v_ids);
return out_t_61;
}
static size_t sl_type_code(ty_Type v_t) {
(void)v_t;
{
ty_Type t_175 = v_t;
switch (t_175.tag) {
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
Bytes v_key = t_175.data.p_TNamed;
(void)v_key;
return ((size_t)33);
}
case 35: {
Bytes v_key = t_175.data.p_TInstance;
(void)v_key;
return ((size_t)34);
}
case 36: {
Bytes v_key = t_175.data.p_TResult;
(void)v_key;
return ((size_t)35);
}
case 37: {
Bytes v_key = t_175.data.p_TVector;
(void)v_key;
return ((size_t)36);
}
case 38: {
Bytes v_key = t_175.data.p_TVectorView;
(void)v_key;
return ((size_t)37);
}
case 39: {
Bytes v_key = t_175.data.p_TVectorLoan;
(void)v_key;
return ((size_t)38);
}
case 40: {
Bytes v_key = t_175.data.p_TRecordLoan;
(void)v_key;
return ((size_t)39);
}
default: abort();
}}
}
static ty_TypeInfo sl_type_info(ty_Type v_t) {
(void)v_t;
{
ty_Type t_335 = v_t;
switch (t_335.tag) {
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
case 29: {
return sl_TypeInfo(SL_BYTES("Strings"), SL_BYTES("Strings"));
}
case 30: {
return sl_TypeInfo(SL_BYTES("Input"), SL_BYTES("Input"));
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
Bytes v_key = t_335.data.p_TNamed;
(void)v_key;
return sl_TypeInfo(v_key, v_key);
}
case 35: {
Bytes v_key = t_335.data.p_TInstance;
(void)v_key;
return sl_TypeInfo(v_key, v_key);
}
case 36: {
Bytes v_key = t_335.data.p_TResult;
(void)v_key;
return sl_TypeInfo(v_key, v_key);
}
case 37: {
Bytes v_key = t_335.data.p_TVector;
(void)v_key;
return sl_TypeInfo(v_key, SL_BYTES("SlopVec"));
}
case 38: {
Bytes v_key = t_335.data.p_TVectorView;
(void)v_key;
return sl_TypeInfo(v_key, SL_BYTES("SlopView"));
}
case 39: {
Bytes v_key = t_335.data.p_TVectorLoan;
(void)v_key;
return sl_TypeInfo(v_key, SL_BYTES("SlopVec"));
}
case 40: {
Bytes v_key = t_335.data.p_TRecordLoan;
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
static bool sl_same_type(ty_Type v_a, ty_Type v_b) {
(void)v_a;
(void)v_b;
Bytes t_16;
return (sl_same_form(v_a, v_b) && (t_16 = sl_type_key(v_a), equal(t_16, sl_type_key(v_b))));
}
static ty_Type sl_parse_type(Bytes v_key) {
(void)v_key;
return ((v_key.len==((size_t)0)) ? sl_TUnknown() : ((v_key.len==((size_t)2)) ? (equal(v_key, SL_BYTES("u8")) ? sl_TU8() : (equal(v_key, SL_BYTES("i8")) ? sl_TI8() : sl_TNamed(v_key))) : ((v_key.len==((size_t)3)) ? (equal(v_key, SL_BYTES("u16")) ? sl_TU16() : (equal(v_key, SL_BYTES("u32")) ? sl_TU32() : (equal(v_key, SL_BYTES("u64")) ? sl_TU64() : (equal(v_key, SL_BYTES("i16")) ? sl_TI16() : (equal(v_key, SL_BYTES("i32")) ? sl_TI32() : (equal(v_key, SL_BYTES("i64")) ? sl_TI64() : (equal(v_key, SL_BYTES("f64")) ? sl_TF64() : sl_named_type(v_key)))))))) : ((v_key.len==((size_t)4)) ? (equal(v_key, SL_BYTES("Unit")) ? sl_TUnit() : (equal(v_key, SL_BYTES("Bool")) ? sl_TBool() : (equal(v_key, SL_BYTES("Mark")) ? sl_TMark() : sl_named_type(v_key)))) : ((v_key.len==((size_t)5)) ? (equal(v_key, SL_BYTES("Bytes")) ? sl_TBytes() : (equal(v_key, SL_BYTES("usize")) ? sl_TUsize() : (equal(v_key, SL_BYTES("isize")) ? sl_TIsize() : (equal(v_key, SL_BYTES("Token")) ? sl_TToken() : (equal(v_key, SL_BYTES("Words")) ? sl_TWords() : (equal(v_key, SL_BYTES("Input")) ? sl_TInput() : sl_named_type(v_key))))))) : ((v_key.len==((size_t)6)) ? (equal(v_key, SL_BYTES("Buffer")) ? sl_TBuffer() : sl_named_type(v_key)) : ((v_key.len==((size_t)7)) ? (equal(v_key, SL_BYTES("ByteVec")) ? sl_TByteVec() : (equal(v_key, SL_BYTES("WordMap")) ? sl_TWordMap() : (equal(v_key, SL_BYTES("Strings")) ? sl_TStrings() : (equal(v_key, SL_BYTES("Pattern")) ? sl_TPattern() : sl_named_type(v_key))))) : ((v_key.len==((size_t)8)) ? (equal(v_key, SL_BYTES("ByteView")) ? sl_TByteView() : (equal(v_key, SL_BYTES("PathTree")) ? sl_TPathTree() : sl_named_type(v_key))) : ((v_key.len==((size_t)9)) ? (equal(v_key, SL_BYTES("in Parser")) ? sl_TParserIn() : sl_named_type(v_key)) : ((v_key.len==((size_t)10)) ? (equal(v_key, SL_BYTES("mut Parser")) ? sl_TParserMut() : sl_named_type(v_key)) : ((v_key.len==((size_t)11)) ? (equal(v_key, SL_BYTES("mut ByteVec")) ? sl_TByteSlot() : (equal(v_key, SL_BYTES("in Compiler")) ? sl_TCompilerIn() : (equal(v_key, SL_BYTES("FileMapping")) ? sl_TFileMapping() : sl_named_type(v_key)))) : ((v_key.len==((size_t)12)) ? (equal(v_key, SL_BYTES("loan ByteVec")) ? sl_TByteLoan() : (equal(v_key, SL_BYTES("mut Compiler")) ? sl_TCompilerMut() : sl_named_type(v_key))) : sl_named_type(v_key)))))))))))));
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
static bool sl_owner(const Compiler * v_self, ty_Type v_t) {
(void)v_self;
(void)v_t;
return ((sl_same_type(v_t, sl_TByteVec()) || sl_vector(v_t)) || sl_record_owner(v_self, v_t));
}
static bool sl_view_type(ty_Type v_t) {
(void)v_t;
return (sl_same_type(v_t, sl_TByteView()) || sl_vector_view(v_t));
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
bool t_84;
size_t t_109;
size_t t_121;
{
(t_17 = (t_13 = sl_arity(v_self, v_n), (t_13==((size_t)2))), sl_need(v_self, t_17, v_n, SL_BYTES("expected Vec[T]")));
size_t v_item = sl_child(v_self, v_n, ((size_t)1));
(void)v_item;
sl_concrete_type(v_self, v_item);
ty_Type v_t = sl_type_at(v_self, v_item);
(void)v_t;
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
sl_unavailable(v_self, v_item);
} else {
}
(t_84 = ((sl_value_type(v_self, v_t) && (!sl_resource(v_t))) && ((!sl_compiler_mode(v_self)) || ((!sl_same_type(v_t, sl_TToken())) && (!sl_same_type(v_t, sl_TMark()))))), sl_need(v_self, t_84, v_item, SL_BYTES("expected a copyable vector element")));
size_t v_d = sl_type_id(v_self, v_t);
(void)v_d;
if (((v_d!=((size_t)0)) && (t_109 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_109==((size_t)0))))) {
(t_121 = sl_child(v_self, v_d, ((size_t)0)), sl_note_number(v_self, t_121, v_item));
} else {
}
sl_resolve_storage(v_self, v_n);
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
static void sl_check_method(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_63;
bool t_125;
bool t_185;
size_t t_191;
bool t_225;
size_t t_221;
bool t_240;
size_t t_281;
ty_Span t_294;
Bytes t_304;
size_t t_325;
size_t t_350;
{
size_t v_receiver = sl_child(v_self, v_id, ((size_t)0));
(void)v_receiver;
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)1));
(void)v_name;
bool v_field = ((sl_is_kind(v_self, v_receiver, sl_KField()) || sl_is_kind(v_self, v_receiver, sl_KProject())) || sl_is_kind(v_self, v_receiver, sl_KLength()));
(void)v_field;
(t_63 = ((v_field || sl_is_kind(v_self, v_receiver, sl_KBorrowMut())) || sl_is_kind(v_self, v_receiver, sl_KVariable())), sl_need(v_self, t_63, v_receiver, SL_BYTES("expected a named Vec owner")));
if ((v_field && sl_compiler_mode(v_self))) {
sl_check_table(v_self, v_receiver, true);
} else {
if (v_field) {
sl_check_named_path(v_self, v_receiver);
} else {
}
}
ty_Type v_t = (v_field ? sl_inferred_type(v_self, v_receiver) : sl_read_type(sl_binding_type(v_self, sl_spelling(v_self, v_receiver, ((size_t)0)))));
(void)v_t;
bool v_bytes = (v_field && sl_same_type(v_t, sl_TByteVec()));
(void)v_bytes;
(t_125 = (sl_vector(v_t) || v_bytes), sl_need(v_self, t_125, v_receiver, (v_field ? SL_BYTES("non-vector fields are read-only") : SL_BYTES("expected a named Vec owner"))));
ty_Type v_item = (v_bytes ? sl_TU8() : sl_element(v_t));
(void)v_item;
bool v_view = equal(v_name, SL_BYTES("view"));
(void)v_view;
(t_185 = ((((v_view || equal(v_name, SL_BYTES("push"))) || equal(v_name, SL_BYTES("pop"))) || equal(v_name, SL_BYTES("set"))) || equal(v_name, SL_BYTES("clear"))), t_191 = sl_child(v_self, v_id, ((size_t)1)), sl_need(v_self, t_185, t_191, SL_BYTES("unknown Vec method")));
size_t v_count = (equal(v_name, SL_BYTES("push")) ? ((size_t)3) : (equal(v_name, SL_BYTES("set")) ? ((size_t)4) : ((size_t)2)));
(void)v_count;
(t_225 = (t_221 = sl_arity(v_self, v_id), (t_221==v_count)), sl_need(v_self, t_225, v_id, SL_BYTES("wrong number of Vec arguments")));
if (v_view) {
{
(t_240 = ((!v_field) || (!sl_compiler_mode(v_self))), sl_need(v_self, t_240, v_id, SL_BYTES("a compiler table cannot lend a view")));
if ((!v_field)) {
sl_check(v_self, v_receiver, v_t);
} else {
}
}
} else {
{
if ((!v_field)) {
sl_check_place(v_self, v_receiver, v_t, v_name, ((size_t)0));
} else {
if (((!sl_compiler_mode(v_self)) && (!sl_writable(v_self, (t_281 = sl_path_parts(v_self, v_receiver), sl_part(v_self, v_receiver, t_281, ((size_t)0))))))) {
(t_294 = sl_source_span(v_self, sl_NodeId(v_receiver)), t_304 = sl_diagnostic_type(v_self, v_t), sl_report(v_self, t_294, SL_BYTES("borrow_mode"), SL_BYTES("cannot borrow an immutable place"), SL_BYTES("mut"), t_304, v_name, ((size_t)0)));
} else {
}
}
if (equal(v_name, SL_BYTES("set"))) {
(t_325 = sl_child(v_self, v_id, ((size_t)2)), sl_check_as(v_self, t_325, sl_TUsize(), v_name, ((size_t)1)));
} else {
}
if (v_count>((size_t)2)) {
(t_350 = sl_child(v_self, v_id, sub(v_count, ((size_t)1))), sl_check_as(v_self, t_350, v_item, v_name, sub(v_count, ((size_t)2))));
} else {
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
static void sl_emit_method(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
ty_Type t_25;
{
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)1));
(void)v_name;
if ((t_25 = sl_inferred_type(v_self, sl_child(v_self, v_id, ((size_t)0))), sl_same_type(t_25, sl_TByteVec()))) {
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
static void sl_emit_vector_read(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
sl_render(v_self, v_id, SL_BYTES("SL_VEC_AT($T, v_$0, ($1))"));
}
#include "compile_driver.c"
