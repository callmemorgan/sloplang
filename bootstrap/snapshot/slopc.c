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
bool f_compiler;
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
SL_LOCAL ty_Settings sl_Settings(bool v_compiler, bool v_wasm, bool v_index, bool v_spans, bool v_tree, bool v_json, bool v_session, bool v_overlay, Bytes v_file, Bytes v_root, bool v_has_file, bool v_has_root) { return (ty_Settings){v_compiler, v_wasm, v_index, v_spans, v_tree, v_json, v_session, v_overlay, v_file, v_root, v_has_file, v_has_root}; }
typedef struct {
Bytes f_kind;
size_t f_start;
size_t f_end;
size_t f_first;
size_t f_count;
size_t f_height;
bool f_exported;
bool f_sealed;
Bytes f_annotation;
size_t f_number;
size_t f_receiver;
size_t f_file;
size_t f_target;
Bytes f_qualified;
size_t f_usage;
size_t f_enclosing;
} ty_SyntaxNode;
SL_LOCAL ty_SyntaxNode sl_SyntaxNode(Bytes v_kind, size_t v_start, size_t v_end, size_t v_first, size_t v_count, size_t v_height, bool v_exported, bool v_sealed, Bytes v_annotation, size_t v_number, size_t v_receiver, size_t v_file, size_t v_target, Bytes v_qualified, size_t v_usage, size_t v_enclosing) { return (ty_SyntaxNode){v_kind, v_start, v_end, v_first, v_count, v_height, v_exported, v_sealed, v_annotation, v_number, v_receiver, v_file, v_target, v_qualified, v_usage, v_enclosing}; }
typedef struct {
Bytes f_name;
Bytes f_ty;
bool f_writable;
} ty_Binding;
SL_LOCAL ty_Binding sl_Binding(Bytes v_name, Bytes v_ty, bool v_writable) { return (ty_Binding){v_name, v_ty, v_writable}; }
typedef struct {
Bytes f_name;
bool f_types;
size_t f_decl;
size_t f_previous;
} ty_Symbol;
SL_LOCAL ty_Symbol sl_Symbol(Bytes v_name, bool v_types, size_t v_decl, size_t v_previous) { return (ty_Symbol){v_name, v_types, v_decl, v_previous}; }
typedef struct {
Bytes f_name;
Bytes f_result;
size_t f_first;
size_t f_count;
bool f_receiver;
} ty_Signature;
SL_LOCAL ty_Signature sl_Signature(Bytes v_name, Bytes v_result, size_t v_first, size_t v_count, bool v_receiver) { return (ty_Signature){v_name, v_result, v_first, v_count, v_receiver}; }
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
size_t f_raw;
} ty_NodeId;
SL_LOCAL ty_NodeId sl_NodeId(size_t v_raw) { return (ty_NodeId){v_raw}; }
typedef struct {
size_t f_raw;
} ty_ChildIndex;
SL_LOCAL ty_ChildIndex sl_ChildIndex(size_t v_raw) { return (ty_ChildIndex){v_raw}; }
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
ty_NodeId p_Some;
} data; } ty_0G0;
typedef struct {
ty_NodeId f_node;
ty_NodeId f_callee;
size_t f_given;
} ty_CallSite;
SL_LOCAL ty_CallSite sl_CallSite(ty_NodeId v_node, ty_NodeId v_callee, size_t v_given) { return (ty_CallSite){v_node, v_callee, v_given}; }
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
static void sl_named(Parser * v_self, Mark v_m);
static void sl_mark_range_reads(Compiler * v_self, size_t v_id, Bytes v_src, Bytes v_index);
static void sl_mark_range(Compiler * v_self, size_t v_id);
static void sl_mark_guarded(Compiler * v_self, size_t v_id);
static size_t sl_callback_id(const Compiler * v_self, Bytes v_t);
static void sl_callback_header(Compiler * v_self, size_t v_d);
static void sl_callback_binding(Compiler * v_self, size_t v_site);
static bool sl_callback_parameter(const Compiler * v_self, size_t v_params, Bytes v_name);
static void sl_check_callback(Compiler * v_self, size_t v_id, size_t v_d);
static void sl_supply_callback(Compiler * v_self, size_t v_id, Bytes v_want);
static void sl_check_providers(Compiler * v_self, size_t v_id);
static void sl_emit_callback(Compiler * v_self, size_t v_d);
static void sl_bind(Compiler * v_self, size_t v_id, Bytes v_ty, bool v_can_write, bool v_first);
static void sl_check_body(Compiler * v_self, size_t v_id, Bytes v_result);
static void sl_check_tail(Compiler * v_self, size_t v_id, Bytes v_result);
static void sl_statements_of(Compiler * v_self, size_t v_id, size_t v_start, size_t v_end);
static void sl_check_stmt(Compiler * v_self, size_t v_id);
static bool sl_fits(Bytes v_digits, Bytes v_bound);
static void sl_check_pair(Compiler * v_self, size_t v_a, size_t v_b, Bytes v_want);
static Bytes sl_read_type(Bytes v_ty);
static ty_CallSite sl_call_site(const Compiler * v_self, ty_NodeId v_node);
static ty_CallForm sl_call_form(size_t v_expected, size_t v_given);
static void sl_check_call(Compiler * v_self, ty_CallSite v_site);
static void sl_check_local(Compiler * v_self, size_t v_id, Bytes v_k);
static void sl_check_op(Compiler * v_self, size_t v_id, Bytes v_k);
static void sl_check(Compiler * v_self, size_t v_id, Bytes v_want);
static void sl_check_as(Compiler * v_self, size_t v_id, Bytes v_want, Bytes v_callee, size_t v_argument);
static size_t sl_end_of(Bytes v_s, size_t v_start, Bytes v_stop);
static void sl_provide(Compiler * v_self, Bytes v_result, Bytes v_args, Bytes v_names);
static void sl_prelude(Compiler * v_self);
static void sl_need(Compiler * v_self, bool v_ok, size_t v_id, Bytes v_message);
static Bytes sl_spelling(const Compiler * v_self, size_t v_id, size_t v_index);
static bool sl_value_type(const Compiler * v_self, Bytes v_t);
static Bytes sl_param_type(const Compiler * v_self, size_t v_g);
static void sl_register(Compiler * v_self, size_t v_id, Bytes v_result, bool v_method);
static void sl_inspect(Compiler * v_self, size_t v_id, bool v_header);
static void sl_variants(Compiler * v_self, size_t v_id);
static bool sl_entry(const Compiler * v_self, Bytes v_name, Bytes v_arg);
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
static Bytes sl_c_type(Bytes v_t);
static void sl_decimal(Compiler * v_self, Bytes v_s);
static void sl_digits(Compiler * v_self, size_t v_n, size_t v_base, size_t v_width);
static void sl_quoted_text(Compiler * v_self, Bytes v_s);
static bool sl_needs_temp(const Compiler * v_self, size_t v_id, size_t v_i);
static void sl_temp(Compiler * v_self, size_t v_id);
static void sl_lower(Compiler * v_self, size_t v_id, bool v_declare_only);
static void sl_operand(Compiler * v_self, size_t v_id, size_t v_i);
static void sl_render(Compiler * v_self, size_t v_id, Bytes v_fmt);
static Bytes sl_operation(const Compiler * v_self, size_t v_id, Bytes v_k);
static bool sl_real_op(Bytes v_k);
static Bytes sl_real_expr(const Compiler * v_self, size_t v_id, Bytes v_k);
static void sl_write_expr(Compiler * v_self, size_t v_id);
static void sl_sequence(Compiler * v_self, size_t v_id, size_t v_first, size_t v_stop);
static void sl_write_stmt(Compiler * v_self, size_t v_id);
static void sl_function_body(Compiler * v_self, size_t v_body, Bytes v_result);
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
static void sl_bind_type(Compiler * v_self, size_t v_site, size_t v_i, Bytes v_t, size_t v_source);
static void sl_complete_instance(Compiler * v_self, size_t v_site);
static void sl_concrete_type(Compiler * v_self, size_t v_n);
static void sl_explicit_types(Compiler * v_self, size_t v_site, size_t v_list_id);
static void sl_prepare_header(Compiler * v_self, size_t v_d);
static bool sl_layout_ready(const Compiler * v_self, size_t v_n);
static void sl_mark_storage(Compiler * v_self, size_t v_d, size_t v_n);
static void sl_validate_layouts(Compiler * v_self);
static Bytes sl_display_symbol(const Compiler * v_self, Bytes v_name);
static size_t sl_label_declaration(const Compiler * v_self, Bytes v_name);
static bool sl_label_part(Buffer v_dst, Bytes v_part);
static bool sl_describe_key(const Compiler * v_self, Buffer v_dst, Bytes v_name, size_t v_depth);
static Bytes sl_display_name(const Compiler * v_self, Bytes v_name);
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
static Bytes sl_type_arg(const Compiler * v_self, size_t v_site, size_t v_i);
static void sl_assign_type(Compiler * v_self, size_t v_site, size_t v_i, Bytes v_name);
static size_t sl_instance(const Compiler * v_self, size_t v_site);
static void sl_clone_tree(Compiler * v_self, size_t v_site, size_t v_decl, bool v_definition);
static void sl_copy_pattern(Compiler * v_self, size_t v_site, size_t v_n);
static size_t sl_copied_pattern(const Compiler * v_self);
static size_t sl_find_instance(const Compiler * v_self, ty_TypeUse v_binding);
static void sl_instantiate(Compiler * v_self, size_t v_site);
static bool sl_same_application(const Compiler * v_self, size_t v_a, size_t v_b);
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
static bool sl_needs_binding_pass(const Compiler * v_self, size_t v_id);
static void sl_reuse_definitions(Compiler * v_self);
static void sl_begin_reuse(Compiler * v_self);
static Bytes sl_cached(const Compiler * v_self, size_t v_id);
static void sl_index_declaration(Compiler * v_self, size_t v_d);
static void sl_index_declarations(Compiler * v_self, size_t v_program);
static size_t sl_declaration_id(const Compiler * v_self, Bytes v_name, bool v_types);
static void sl_declare(Compiler * v_self, Bytes v_name, Bytes v_result, bool v_receiver);
static void sl_parameter(Compiler * v_self, Bytes v_ty);
static size_t sl_find_signature(const Compiler * v_self, Bytes v_name);
static Bytes sl_result_type(const Compiler * v_self, Bytes v_name);
static bool sl_has_self(const Compiler * v_self, Bytes v_name);
static size_t sl_arg_count(const Compiler * v_self, Bytes v_name);
static Bytes sl_arg_type(const Compiler * v_self, Bytes v_name, size_t v_i);
static size_t sl_local_count(const Compiler * v_self);
static Bytes sl_local_name(const Compiler * v_self, size_t v_i);
static void sl_push_local(Compiler * v_self, Bytes v_name, Bytes v_ty, bool v_can_write);
static void sl_rewind_locals(Compiler * v_self, size_t v_count);
static size_t sl_find_local(const Compiler * v_self, Bytes v_name);
static Bytes sl_local_type(const Compiler * v_self, Bytes v_name);
static bool sl_writable(const Compiler * v_self, Bytes v_name);
static size_t sl_lookup(const Compiler * v_self, size_t v_file, Bytes v_name, bool v_types);
static void sl_add_binding(Compiler * v_self, size_t v_file, Bytes v_name, bool v_types, size_t v_decl);
static void sl_qualify(Compiler * v_self, size_t v_n, size_t v_owner);
static void sl_store_node(Compiler * v_self, Bytes v_kind, size_t v_start, size_t v_end, size_t v_count);
static bool sl_compiler_mode(const Compiler * v_self);
static bool sl_wasm_mode(const Compiler * v_self);
static bool sl_index_mode(const Compiler * v_self);
static size_t sl_record_limit(const Compiler * v_self);
static size_t sl_root(const Compiler * v_self);
static size_t sl_module_count(const Compiler * v_self);
static size_t sl_module_root(const Compiler * v_self, size_t v_file);
static Bytes sl_node_source(const Compiler * v_self, size_t v_file);
static void sl_check_node(const Compiler * v_self, size_t v_n);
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
static void sl_note(Compiler * v_self, size_t v_n, Bytes v_ty);
static Bytes sl_type_of(const Compiler * v_self, size_t v_n);
static void sl_note_number(Compiler * v_self, size_t v_n, size_t v_value);
static size_t sl_number_of(const Compiler * v_self, size_t v_n);
static void sl_set_receiver(Compiler * v_self, size_t v_n, bool v_implicit);
static bool sl_uses_receiver(const Compiler * v_self, size_t v_n);
static void sl_section(Compiler * v_self, size_t v_n);
static size_t sl_relative_id(const Compiler * v_self, size_t v_n);
static void sl_write(Compiler * v_self, Bytes v_text);
static void sl_write_real(Compiler * v_self, size_t v_id);
static void sl_infer_pattern(Compiler * v_self, size_t v_site, size_t v_pattern, Bytes v_actual, size_t v_source);
static void sl_infer_projected(Compiler * v_self, size_t v_site, size_t v_pattern, Bytes v_actual, size_t v_source, size_t v_projection);
static bool sl_unbound(const Compiler * v_self, size_t v_site, size_t v_pattern);
static Bytes sl_call_name(const Compiler * v_self, size_t v_site);
static bool sl_mentions(const Compiler * v_self, size_t v_pattern, Bytes v_name);
static size_t sl_function_priority(const Compiler * v_self, size_t v_id, size_t v_d);
static size_t sl_priority(const Compiler * v_self, size_t v_id);
static void sl_guide_constructor(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_arg);
static void sl_infer_provider(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_arg, size_t v_target);
static void sl_infer_argument(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_arg, size_t v_pass);
static void sl_infer_function(Compiler * v_self, size_t v_site, size_t v_d, Bytes v_want);
static void sl_infer_data(Compiler * v_self, size_t v_site, size_t v_d, size_t v_variant, Bytes v_want);
static void sl_concrete_argument(Compiler * v_self, size_t v_arg, Bytes v_t, Bytes v_name, size_t v_index);
static void sl_check_generic(Compiler * v_self, size_t v_site, Bytes v_want);
static void sl_emit_generic_case(Compiler * v_self, size_t v_id);
static ty_NodeId sl_child_at(const Compiler * v_self, ty_NodeId v_parent, ty_ChildIndex v_index);
static ty_Span sl_source_span(const Compiler * v_self, ty_NodeId v_node);
static void sl_report(Compiler * v_self, ty_Span v_span, Bytes v_code, Bytes v_message, Bytes v_expected, Bytes v_actual, Bytes v_callee, size_t v_argument);
static size_t sl_scan_declarations(const Compiler * v_self, Bytes v_name, bool v_types);
static ty_0G0 sl_function_id(const Compiler * v_self, Bytes v_name);
static void sl_bind_symbol(Compiler * v_self, size_t v_file, size_t v_d, size_t v_site, size_t v_parent);
static void sl_import_symbols(Compiler * v_self, size_t v_file, size_t v_id);
static void sl_resolve_type(Compiler * v_self, size_t v_d, size_t v_node, bool v_published);
static void sl_resolve_value(Compiler * v_self, size_t v_node, Bytes v_k);
static void sl_resolve_bare(Compiler * v_self, size_t v_id);
static void sl_resolve_calls(Compiler * v_self, size_t v_d, size_t v_id, size_t v_params);
static void sl_resolve_references(Compiler * v_self, size_t v_d);
static void sl_resolve_modules(Compiler * v_self);
static bool sl_scoped_type(Bytes v_t);
static bool sl_named_call(const Compiler * v_self, size_t v_id, Bytes v_name);
static bool sl_owner_result(const Compiler * v_self, Bytes v_t);
static void sl_take_owner(Compiler * v_self, size_t v_value, Bytes v_want);
static bool sl_generic_call(const Compiler * v_self, size_t v_id);
static void sl_check_init(Compiler * v_self, size_t v_value, bool v_changing);
static void sl_check_scoped_operand(Compiler * v_self, size_t v_id, Bytes v_actual, Bytes v_want);
static void sl_forbid_access(Compiler * v_self, size_t v_id, Bytes v_name, Bytes v_code);
static void sl_check_lifetime(Compiler * v_self, size_t v_scope, size_t v_slot);
static bool sl_borrowed_receiver(const Compiler * v_self, size_t v_id);
static void sl_check_owners(Compiler * v_self, size_t v_id);
static void sl_check_return_move(Compiler * v_self, size_t v_scope, size_t v_slot, size_t v_expr);
static bool sl_independent(Bytes v_t);
static void sl_check_scratch(Compiler * v_self, size_t v_id);
static void sl_drop_to(Compiler * v_self, size_t v_base, bool v_jump);
static void sl_emit_scoped_block(Compiler * v_self, size_t v_id);
static bool sl_shareable(const Compiler * v_self, Bytes v_t, size_t v_d);
static bool sl_parallel_fold(Bytes v_n);
static size_t sl_fold_effects(Bytes v_n);
static void sl_check_worker(Compiler * v_self, size_t v_visitor, size_t v_site, bool v_filter);
static void sl_check_fold(Compiler * v_self, size_t v_id);
static void sl_emit_visitors(Compiler * v_self, size_t v_program);
static void sl_emit_fold(Compiler * v_self, size_t v_id);
static bool sl_writes_slots(const Compiler * v_self, size_t v_d);
static bool sl_mutable_arg(const Compiler * v_self, ty_0G0 v_d, size_t v_index);
static void sl_check_place(Compiler * v_self, size_t v_id, Bytes v_want, Bytes v_callee, size_t v_position);
static size_t sl_path_parts(const Compiler * v_self, size_t v_id);
static size_t sl_projection_parts(size_t v_base);
static Bytes sl_part(const Compiler * v_self, size_t v_id, size_t v_total, size_t v_index);
static void sl_check_disjoint(Compiler * v_self, size_t v_loan, size_t v_id);
static void sl_write_place(Compiler * v_self, size_t v_id);
static bool sl_has_return(const Compiler * v_self, size_t v_id);
static void sl_write_back(Compiler * v_self, size_t v_params);
static bool sl_unit_success(const Compiler * v_self, size_t v_id);
static bool sl_needs_steps(const Compiler * v_self, size_t v_id);
static void sl_prepared(Compiler * v_self, size_t v_id);
static void sl_prepare_operand(Compiler * v_self, size_t v_id, size_t v_i);
static void sl_choose_value(Compiler * v_self, size_t v_id, size_t v_index);
static void sl_prepare_choice(Compiler * v_self, size_t v_id, Bytes v_k);
static void sl_prepare_try(Compiler * v_self, size_t v_id);
static void sl_prepare(Compiler * v_self, size_t v_id);
static void sl_record_header(Compiler * v_self, size_t v_d);
static void sl_check_field(Compiler * v_self, size_t v_id, bool v_nested);
static Bytes sl_field_format(const Compiler * v_self, size_t v_id, bool v_nested);
static void sl_emit_record(Compiler * v_self, size_t v_d);
static void sl_emit_record_constructor(Compiler * v_self, size_t v_d);
static size_t sl_dependency_of(const Compiler * v_self, size_t v_d, size_t v_i);
static size_t sl_blocked_by(const Compiler * v_self, size_t v_d);
static void sl_measure_layout(Compiler * v_self, size_t v_d);
static void sl_emit_layouts(Compiler * v_self, size_t v_file);
static bool sl_result_key(Bytes v_t);
static bool sl_result_case(Bytes v_name);
static void sl_instance_header(Compiler * v_self, size_t v_d);
static bool sl_needs_context(const Compiler * v_self, size_t v_id);
static void sl_check_constructor(Compiler * v_self, size_t v_id, Bytes v_t);
static void sl_check_try(Compiler * v_self, size_t v_id);
static void sl_emit_constructor(Compiler * v_self, size_t v_id);
static void sl_host_services(Compiler * v_self);
static bool sl_has_request(const Compiler * v_self);
static bool sl_state_type(const Compiler * v_self, Bytes v_t);
static bool sl_hosted(const Compiler * v_self);
static bool sl_context_type(Bytes v_t);
static bool sl_state_field(const Compiler * v_self, size_t v_n);
static void sl_host_member(Compiler * v_self, size_t v_id, Bytes v_record, Bytes v_field, Bytes v_ty);
static bool sl_tree_entry(const Compiler * v_self, Bytes v_name, Bytes v_context, Bytes v_last);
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
static bool sl_scalar(const Compiler * v_self, Bytes v_t);
static bool sl_host_type(Bytes v_t);
static bool sl_resource(Bytes v_t);
static bool sl_nominal_name(const Compiler * v_self, Bytes v_t);
static size_t sl_type_id(const Compiler * v_self, Bytes v_t);
static size_t sl_sum_id(const Compiler * v_self, Bytes v_t);
static Bytes sl_variant_name(const Compiler * v_self, size_t v_d, size_t v_i);
static Bytes sl_arm_name(const Compiler * v_self, size_t v_d, size_t v_arm);
static Bytes sl_member_type(const Compiler * v_self, size_t v_d, size_t v_i);
static size_t sl_variant_index(const Compiler * v_self, size_t v_d, Bytes v_name);
static void sl_sum_header(Compiler * v_self, size_t v_d);
static bool sl_empty_variant(const Compiler * v_self, Bytes v_name);
static Bytes sl_missing_case(const Compiler * v_self, size_t v_id, size_t v_d);
static void sl_check_match(Compiler * v_self, size_t v_id, Bytes v_result);
static void sl_write_type(Compiler * v_self, Bytes v_t);
static void sl_emit_sum(Compiler * v_self, size_t v_d);
static void sl_emit_match(Compiler * v_self, size_t v_id, Bytes v_result);
static SlopVec sl_collect_templates(const Compiler * v_self);
static bool sl_vector(Bytes v_t);
static bool sl_vector_view(Bytes v_t);
static bool sl_vector_loan(Bytes v_t);
static bool sl_owner(Bytes v_t);
static bool sl_view_type(Bytes v_t);
static Bytes sl_element(Bytes v_t);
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
sl_expect(v_self, SL_BYTES("="));
sl_expression(v_self);
sl_finish(v_self, v_m, (v_writable ? SL_BYTES("mutable") : (v_bind ? SL_BYTES("bind") : SL_BYTES("assign"))));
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
bool v_call = (sl_last_is(v_self, SL_BYTES("field")) && sl_ahead(v_self, SL_BYTES("(")));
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
sl_finish(v_self, v_m, SL_BYTES("project"));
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
{
sl_advance(v_self);
sl_grouped(v_self);
sl_expect(v_self, SL_BYTES("]"));
sl_finish(v_self, v_m, SL_BYTES("slot_index"));
}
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
Bytes t_16;
Bytes t_26;
Bytes t_39;
Bytes t_54;
size_t t_51;
size_t t_66;
size_t t_85;
{
if (((((t_16 = sl_tag(v_self, v_id), equal(t_16, SL_BYTES("index"))) && (t_26 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_26, v_src))) && (t_39 = sl_tag(v_self, sl_child(v_self, v_id, ((size_t)1))), equal(t_39, SL_BYTES("variable")))) && (t_54 = (t_51 = sl_child(v_self, v_id, ((size_t)1)), sl_spelling(v_self, t_51, ((size_t)0))), equal(t_54, v_index)))) {
(t_66 = sl_child(v_self, v_id, ((size_t)0)), sl_note_number(v_self, t_66, ((size_t)1)));
} else {
}
{
size_t v_j = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
(t_85 = sl_child(v_self, v_id, v_j), sl_mark_range_reads(v_self, t_85, v_src, v_index));
}}
}
}
static void sl_mark_range(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_20;
Bytes t_30;
Bytes t_47;
size_t t_79;
{
size_t v_stop = sl_child(v_self, v_id, ((size_t)2));
(void)v_stop;
if (((t_20 = sl_tag(v_self, v_stop), equal(t_20, SL_BYTES("length"))) && (t_30 = sl_spelling(v_self, v_stop, ((size_t)1)), equal(t_30, SL_BYTES("len"))))) {
{
Bytes v_src = sl_spelling(v_self, v_stop, ((size_t)0));
(void)v_src;
if (((t_47 = sl_local_type(v_self, v_src), equal(t_47, SL_BYTES("Bytes"))) && (!sl_writable(v_self, v_src)))) {
{
Bytes v_index = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_index;
{
size_t v_j = ((size_t)3);
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
(t_79 = sl_child(v_self, v_id, v_j), sl_mark_range_reads(v_self, t_79, v_src, v_index));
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
Bytes t_20;
size_t t_28;
Bytes t_41;
Bytes t_54;
Bytes t_69;
size_t t_66;
size_t t_82;
size_t t_94;
Bytes t_157;
Bytes t_172;
size_t t_210;
{
size_t v_test = sl_child(v_self, v_id, ((size_t)0));
(void)v_test;
if ((((((t_20 = sl_tag(v_self, v_test), equal(t_20, SL_BYTES("compare"))) && (t_28 = sl_arity(v_self, v_test), (t_28==((size_t)3)))) && (t_41 = sl_tag(v_self, sl_child(v_self, v_test, ((size_t)0))), equal(t_41, SL_BYTES("variable")))) && (t_54 = sl_tag(v_self, sl_child(v_self, v_test, ((size_t)2))), equal(t_54, SL_BYTES("length")))) && (t_69 = (t_66 = sl_child(v_self, v_test, ((size_t)2)), sl_spelling(v_self, t_66, ((size_t)1))), equal(t_69, SL_BYTES("len"))))) {
{
Bytes v_index = (t_82 = sl_child(v_self, v_test, ((size_t)0)), sl_spelling(v_self, t_82, ((size_t)0)));
(void)v_index;
Bytes v_src = (t_94 = sl_child(v_self, v_test, ((size_t)2)), sl_spelling(v_self, t_94, ((size_t)0)));
(void)v_src;
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
Bytes v_op = sl_spelling(v_self, v_test, ((size_t)1));
(void)v_op;
if (((((((equal(v_op, SL_BYTES("<")) && (equal(v_k, SL_BYTES("branch")) || equal(v_k, SL_BYTES("both")))) || (equal(v_op, SL_BYTES(">=")) && (equal(v_k, SL_BYTES("branch")) || equal(v_k, SL_BYTES("either"))))) && (t_157 = sl_local_type(v_self, v_index), equal(t_157, SL_BYTES("usize")))) && (!sl_writable(v_self, v_index))) && (t_172 = sl_local_type(v_self, v_src), equal(t_172, SL_BYTES("Bytes")))) && (!sl_writable(v_self, v_src)))) {
{
size_t v_arm = ((equal(v_k, SL_BYTES("branch")) && equal(v_op, SL_BYTES(">="))) ? ((size_t)2) : ((size_t)1));
(void)v_arm;
(t_210 = sl_child(v_self, v_id, v_arm), sl_mark_range_reads(v_self, t_210, v_src, v_index));
}
} else {
}
}
} else {
}
}
}
static size_t sl_callback_id(const Compiler * v_self, Bytes v_t) {
(void)v_self;
(void)v_t;
Bytes t_29;
size_t v_d = (sl_compiler_mode(v_self) ? ((size_t)0) : sl_type_id(v_self, v_t));
(void)v_d;
return (((v_d!=((size_t)0)) && (t_29 = sl_tag(v_self, v_d), equal(t_29, SL_BYTES("callback")))) ? v_d : ((size_t)0));
}
static void sl_callback_header(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
bool t_29;
size_t t_24;
bool t_54;
Bytes t_49;
bool t_68;
size_t t_64;
bool t_118;
size_t t_124;
bool t_165;
size_t t_171;
{
Bytes v_name = sl_spelling(v_self, v_d, ((size_t)0));
(void)v_name;
(t_29 = ((!sl_compiler_mode(v_self)) && (t_24 = sl_arity(v_self, v_d), (t_24==((size_t)4)))), sl_need(v_self, t_29, v_d, SL_BYTES("expected a plain callback declaration")));
(t_54 = ((sl_nominal_name(v_self, v_name) && (!sl_parallel_fold(v_name))) && (t_49 = sl_result_type(v_self, v_name), equal(t_49, SL_BYTES("")))), sl_need(v_self, t_54, v_d, SL_BYTES("reserved callback name")));
(t_68 = (t_64 = sl_type_id(v_self, v_name), (t_64==v_d)), sl_need(v_self, t_68, v_d, SL_BYTES("duplicate type")));
size_t v_args = sl_child(v_self, v_d, ((size_t)1));
(void)v_args;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_args);
for (; v_i < stop; ++v_i) {
Bytes v_t = sl_spelling(v_self, v_args, v_i);
(void)v_t;
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
sl_unavailable(v_self, sl_child(v_self, v_args, v_i));
} else {
}
(t_118 = sl_value_type(v_self, v_t), t_124 = sl_child(v_self, v_args, v_i), sl_need(v_self, t_118, t_124, SL_BYTES("unsupported callback argument")));
}}
Bytes v_result = sl_spelling(v_self, v_d, ((size_t)2));
(void)v_result;
if ((sl_wasm_mode(v_self) && sl_host_type(v_result))) {
sl_unavailable(v_self, sl_child(v_self, v_d, ((size_t)2)));
} else {
}
(t_165 = (equal(v_result, SL_BYTES("Unit")) || sl_value_type(v_self, v_result)), t_171 = sl_child(v_self, v_d, ((size_t)2)), sl_need(v_self, t_165, t_171, SL_BYTES("unsupported callback result")));
sl_register_effects(v_self, sl_child(v_self, v_d, ((size_t)3)));
}
}
static void sl_callback_binding(Compiler * v_self, size_t v_site) {
(void)v_self;
(void)v_site;
size_t t_17;
size_t t_30;
size_t t_26;
bool t_70;
Bytes t_44;
size_t t_53;
{
Bytes v_n = sl_text(v_self, v_site);
(void)v_n;
bool v_conflict = ((t_17 = sl_module_count(v_self), (t_17>((size_t)0))) && (t_30 = (t_26 = sl_module_of(v_self, v_site), sl_lookup(v_self, t_26, v_n, false)), (t_30!=((size_t)0))));
(void)v_conflict;
(t_70 = (((((!v_conflict) && (t_44 = sl_result_type(v_self, v_n), equal(t_44, SL_BYTES("")))) && (t_53 = sl_callable_template(v_self, v_n), (t_53==((size_t)0)))) && (!sl_result_case(v_n))) && (!sl_parallel_fold(v_n))), sl_need(v_self, t_70, v_site, SL_BYTES("callback parameter hides a callable name")));
}
}
static bool sl_callback_parameter(const Compiler * v_self, size_t v_params, Bytes v_name) {
(void)v_self;
(void)v_params;
(void)v_name;
size_t t_36;
Bytes t_45;
size_t t_57;
Bytes t_67;
size_t t_76;
Bytes t_84;
size_t t_96;
Bytes t_110;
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
size_t v_target = ((t_67 = sl_tag(v_self, v_t), equal(t_67, SL_BYTES("type_apply"))) ? (t_76 = sl_module_of(v_self, v_t), t_84 = sl_original(v_self, sl_child(v_self, v_t, ((size_t)0))), sl_lookup(v_self, t_76, t_84, true)) : ((size_t)0));
(void)v_target;
if (((t_96 = sl_callback_id(v_self, sl_text(v_self, v_t)), (t_96!=((size_t)0))) || ((v_target!=((size_t)0)) && (t_110 = sl_tag(v_self, v_target), equal(t_110, SL_BYTES("callback")))))) {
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
Bytes t_67;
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
(t_61 = sl_child(v_self, v_id, SL_NEXT_PROVEN(v_i, ((size_t)1))), t_67 = sl_spelling(v_self, v_params, v_i), t_71 = sl_text(v_self, v_site), sl_check_as(v_self, t_61, t_67, t_71, SL_NEXT_PROVEN(v_i, ((size_t)1))));
}}
sl_note_number(v_self, v_site, v_d);
sl_set_receiver(v_self, v_id, false);
sl_note(v_self, v_id, sl_spelling(v_self, v_d, ((size_t)2)));
}
}
static void sl_supply_callback(Compiler * v_self, size_t v_id, Bytes v_want) {
(void)v_self;
(void)v_id;
(void)v_want;
bool t_20;
Bytes t_16;
bool t_54;
size_t t_61;
bool t_118;
bool t_147;
Bytes t_128;
size_t t_140;
bool t_174;
Bytes t_166;
{
(t_20 = (t_16 = sl_tag(v_self, v_id), equal(t_16, SL_BYTES("variable"))), sl_need(v_self, t_20, v_id, SL_BYTES("expected a named callback")));
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
Bytes v_local = sl_local_type(v_self, sl_text(v_self, v_site));
(void)v_local;
if (!equal(v_local, SL_BYTES(""))) {
(t_54 = equal(v_local, v_want), sl_need(v_self, t_54, v_id, SL_BYTES("callback types do not match")));
} else {
{
if (t_61 = sl_module_count(v_self), (t_61>((size_t)0))) {
sl_resolve_value(v_self, v_site, SL_BYTES("call"));
} else {
}
Bytes v_n = sl_text(v_self, v_site);
(void)v_n;
Bytes v_reason = SL_BYTES("expected a named function without writable arguments");
(void)v_reason;
{
ty_0G0 t_190 = sl_function_id(v_self, v_n);
switch (t_190.tag) {
case 1: {
sl_error_at(v_self, v_id, v_reason);
break;
}
case 2: {
ty_NodeId v_node = t_190.data.p_Some;
(void)v_node;
{
size_t v_d = sl_callback_id(v_self, v_want);
(void)v_d;
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
(t_118 = (!sl_writes_slots(v_self, v_node.f_raw)), sl_need(v_self, t_118, v_id, v_reason));
(t_147 = ((t_128 = sl_result_type(v_self, v_n), equal(t_128, sl_spelling(v_self, v_d, ((size_t)2)))) && (t_140 = sl_arg_count(v_self, v_n), (t_140==sl_arity(v_self, v_params)))), sl_need(v_self, t_147, v_id, SL_BYTES("callback signature mismatch")));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
(t_174 = (t_166 = sl_arg_type(v_self, v_n, v_i), equal(t_166, sl_spelling(v_self, v_params, v_i))), sl_need(v_self, t_174, v_id, SL_BYTES("callback parameter type mismatch")));
}}
sl_note_number(v_self, v_site, v_node.f_raw);
}
break;
}
default: abort();
}}
}
}
sl_note(v_self, v_id, v_want);
}
}
static void sl_check_providers(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_12;
size_t t_24;
size_t t_54;
size_t t_87;
ty_Span t_97;
Bytes t_105;
Bytes t_109;
Bytes t_113;
{
if (((t_12 = sl_tag(v_self, v_id), equal(t_12, SL_BYTES("variable"))) && (t_24 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), (t_24!=((size_t)0))))) {
{
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
size_t v_actual = sl_number_of(v_self, sl_number_of(v_self, v_site));
(void)v_actual;
size_t v_allowed = sl_number_of(v_self, (t_54 = sl_callback_id(v_self, sl_type_of(v_self, v_id)), sl_child(v_self, t_54, ((size_t)3))));
(void)v_allowed;
size_t v_bit = ((size_t)1);
(void)v_bit;
{
size_t v_i = ((size_t)0);
size_t stop = ((size_t)8);
for (; v_i < stop; ++v_i) {
if ((sl_has_effect(v_actual, v_bit) && (!sl_has_effect(v_allowed, v_bit)))) {
{
(t_87 = sl_number_of(v_self, v_site), sl_trace_effect(v_self, t_87, v_bit));
(t_97 = sl_source_span(v_self, sl_NodeId(v_site)), t_105 = sl_type_of(v_self, v_id), t_109 = sl_effect_name(v_bit), t_113 = sl_text(v_self, v_site), sl_report(v_self, t_97, SL_BYTES("callback_effect"), SL_BYTES("callback exceeds effect bound"), t_105, t_109, t_113, ((size_t)0)));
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
sl_write_type(v_self, sl_spelling(v_self, v_d, ((size_t)2)));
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
sl_write_type(v_self, sl_spelling(v_self, v_params, v_i));
}}
sl_write(v_self, SL_BYTES(");\n"));
}
}
static void sl_bind(Compiler * v_self, size_t v_id, Bytes v_ty, bool v_can_write, bool v_first) {
(void)v_self;
(void)v_id;
(void)v_ty;
(void)v_can_write;
(void)v_first;
bool t_31;
bool t_45;
Bytes t_41;
{
Bytes v_name = sl_text(v_self, v_id);
(void)v_name;
(t_31 = (v_first || !equal(v_name, SL_BYTES("self"))), sl_need(v_self, t_31, v_id, SL_BYTES("self must be the first parameter")));
(t_45 = (t_41 = sl_local_type(v_self, v_name), equal(t_41, SL_BYTES(""))), sl_need(v_self, t_45, v_id, SL_BYTES("duplicate local or parameter")));
sl_push_local(v_self, v_name, v_ty, v_can_write);
}
}
static void sl_check_body(Compiler * v_self, size_t v_id, Bytes v_result) {
(void)v_self;
(void)v_id;
(void)v_result;
Bytes t_25;
bool t_42;
size_t t_68;
if (equal(v_result, SL_BYTES("Unit"))) {
sl_check_stmt(v_self, v_id);
} else {
if ((t_25 = sl_tag(v_self, v_id), equal(t_25, SL_BYTES("block")))) {
{
size_t v_count = sl_arity(v_self, v_id);
(void)v_count;
(t_42 = (v_count>((size_t)0)), sl_need(v_self, t_42, v_id, SL_BYTES("missing return value")));
sl_statements_of(v_self, v_id, ((size_t)0), sub(v_count, ((size_t)1)));
(t_68 = sl_child(v_self, v_id, sub(v_count, ((size_t)1))), sl_check_tail(v_self, t_68, v_result));
}
} else {
sl_check_tail(v_self, v_id, v_result);
}
}
}
static void sl_check_tail(Compiler * v_self, size_t v_id, Bytes v_result) {
(void)v_self;
(void)v_id;
(void)v_result;
Bytes t_15;
Bytes t_29;
Bytes t_55;
Bytes t_68;
bool t_82;
size_t t_78;
size_t t_94;
size_t t_99;
size_t t_110;
if ((t_15 = sl_tag(v_self, v_id), equal(t_15, SL_BYTES("match")))) {
sl_check_match(v_self, v_id, v_result);
} else {
if ((t_29 = sl_tag(v_self, v_id), equal(t_29, SL_BYTES("return")))) {
sl_check_stmt(v_self, v_id);
} else {
if (sl_owner(v_result)) {
sl_take_owner(v_self, v_id, v_result);
} else {
if (((sl_owner_result(v_self, v_result) && (t_55 = sl_tag(v_self, v_id), equal(t_55, SL_BYTES("call")))) && (t_68 = sl_original(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_68, SL_BYTES("Ok"))))) {
{
(t_82 = (t_78 = sl_arity(v_self, v_id), (t_78==((size_t)2))), sl_need(v_self, t_82, v_id, SL_BYTES("expected one owner")));
(t_94 = sl_child(v_self, v_id, ((size_t)1)), sl_take_owner(v_self, t_94, (t_99 = sl_type_id(v_self, v_result), sl_spelling(v_self, t_99, ((size_t)1)))));
(t_110 = sl_child(v_self, v_id, ((size_t)0)), sl_note(v_self, t_110, SL_BYTES("result_case")));
sl_note(v_self, v_id, v_result);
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
bool t_280;
bool t_290;
bool t_367;
bool t_383;
size_t t_411;
bool t_443;
size_t t_439;
{
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
if (((equal(v_k, SL_BYTES("block")) || equal(v_k, SL_BYTES("loop"))) || equal(v_k, SL_BYTES("range_loop")))) {
{
size_t v_base = sl_local_count(v_self);
(void)v_base;
bool v_range = equal(v_k, SL_BYTES("range_loop"));
(void)v_range;
if (v_range) {
{
(t_55 = sl_child(v_self, v_id, ((size_t)1)), sl_check(v_self, t_55, SL_BYTES("usize")));
(t_65 = sl_child(v_self, v_id, ((size_t)2)), sl_check(v_self, t_65, SL_BYTES("usize")));
sl_mark_range(v_self, v_id);
(t_79 = sl_child(v_self, v_id, ((size_t)0)), sl_bind(v_self, t_79, SL_BYTES("usize"), false, false));
}
} else {
if (equal(v_k, SL_BYTES("loop"))) {
{
(t_98 = sl_child(v_self, v_id, ((size_t)0)), sl_check(v_self, t_98, SL_BYTES("Bool")));
(t_108 = sl_child(v_self, v_id, ((size_t)1)), sl_check(v_self, t_108, SL_BYTES("usize")));
}
} else {
}
}
(t_134 = (v_range ? ((size_t)3) : (equal(v_k, SL_BYTES("loop")) ? ((size_t)2) : ((size_t)0))), sl_statements_of(v_self, v_id, t_134, sl_arity(v_self, v_id)));
sl_rewind_locals(v_self, v_base);
}
} else {
if (equal(v_k, SL_BYTES("scratch"))) {
{
(t_154 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_154, v_id, SL_BYTES("scratch is unavailable in compiler mode")));
size_t v_base = sl_local_count(v_self);
(void)v_base;
sl_statements_of(v_self, v_id, ((size_t)0), sl_arity(v_self, v_id));
sl_rewind_locals(v_self, v_base);
sl_check_scratch(v_self, v_id);
}
} else {
if (equal(v_k, SL_BYTES("branch"))) {
{
(t_195 = sl_child(v_self, v_id, ((size_t)0)), sl_check(v_self, t_195, SL_BYTES("Bool")));
sl_mark_guarded(v_self, v_id);
sl_check_stmt(v_self, sl_child(v_self, v_id, ((size_t)1)));
sl_check_stmt(v_self, sl_child(v_self, v_id, ((size_t)2)));
}
} else {
if (((equal(v_k, SL_BYTES("assign")) || equal(v_k, SL_BYTES("bind"))) || equal(v_k, SL_BYTES("mutable")))) {
{
size_t v_target = sl_child(v_self, v_id, ((size_t)0));
(void)v_target;
size_t v_value = sl_child(v_self, v_id, ((size_t)1));
(void)v_value;
if (equal(v_k, SL_BYTES("assign"))) {
{
Bytes v_name = sl_text(v_self, v_target);
(void)v_name;
Bytes v_ty = sl_local_type(v_self, v_name);
(void)v_ty;
(t_280 = !equal(v_ty, SL_BYTES("")), sl_need(v_self, t_280, v_target, SL_BYTES("unknown local")));
(t_290 = sl_writable(v_self, v_name), sl_need(v_self, t_290, v_target, SL_BYTES("cannot assign to immutable binding")));
if (sl_scoped_type(v_ty)) {
sl_error_at(v_self, v_target, SL_BYTES("cannot reassign scoped storage"));
} else {
sl_check(v_self, v_value, v_ty);
}
}
} else {
{
sl_check_init(v_self, v_value, equal(v_k, SL_BYTES("mutable")));
Bytes v_ty = sl_type_of(v_self, v_value);
(void)v_ty;
bool v_prior = (((equal(v_ty, SL_BYTES("in Compiler")) && equal(v_k, SL_BYTES("bind"))) && sl_hosted(v_self)) && sl_named_call(v_self, v_value, SL_BYTES("baseline")));
(void)v_prior;
(t_367 = ((sl_value_type(v_self, v_ty) || sl_scoped_type(v_ty)) || v_prior), sl_need(v_self, t_367, v_value, SL_BYTES("cannot bind Unit or a loan")));
(t_383 = equal(v_k, SL_BYTES("mutable")), sl_bind(v_self, v_target, v_ty, t_383, false));
sl_note(v_self, v_id, v_ty);
}
}
}
} else {
if (equal(v_k, SL_BYTES("return"))) {
{
size_t v_base = sl_local_count(v_self);
(void)v_base;
(t_411 = sl_child(v_self, v_id, ((size_t)0)), sl_check_body(v_self, t_411, sl_type_of(v_self, v_id)));
sl_rewind_locals(v_self, v_base);
}
} else {
if ((equal(v_k, SL_BYTES("break")) || equal(v_k, SL_BYTES("continue")))) {
(t_443 = (t_439 = sl_number_of(v_self, v_id), (t_439!=((size_t)0))), sl_need(v_self, t_443, v_id, SL_BYTES("jump outside loop")));
} else {
if (equal(v_k, SL_BYTES("store"))) {
sl_check_store(v_self, v_id);
} else {
if (equal(v_k, SL_BYTES("match"))) {
sl_check_match(v_self, v_id, SL_BYTES("Unit"));
} else {
if (((equal(v_k, SL_BYTES("call")) || equal(v_k, SL_BYTES("method"))) || equal(v_k, SL_BYTES("try")))) {
sl_check(v_self, v_id, SL_BYTES("Unit"));
} else {
if (equal(v_k, SL_BYTES("unit"))) {
sl_note(v_self, v_id, SL_BYTES("Unit"));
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
static void sl_check_pair(Compiler * v_self, size_t v_a, size_t v_b, Bytes v_want) {
(void)v_self;
(void)v_a;
(void)v_b;
(void)v_want;
size_t t_23;
{
bool v_reverse = (equal(v_want, SL_BYTES("")) && (t_23 = sl_priority(v_self, v_a), (t_23>sl_priority(v_self, v_b))));
(void)v_reverse;
size_t v_first = (v_reverse ? v_b : v_a);
(void)v_first;
size_t v_second = (v_reverse ? v_a : v_b);
(void)v_second;
sl_check(v_self, v_first, v_want);
sl_check(v_self, v_second, sl_type_of(v_self, v_first));
}
}
static Bytes sl_read_type(Bytes v_ty) {
(void)v_ty;
return (equal(v_ty, SL_BYTES("mut Parser")) ? SL_BYTES("in Parser") : (equal(v_ty, SL_BYTES("mut Compiler")) ? SL_BYTES("in Compiler") : ((equal(v_ty, SL_BYTES("mut ByteVec")) || equal(v_ty, SL_BYTES("loan ByteVec"))) ? SL_BYTES("ByteVec") : (sl_vector_loan(v_ty) ? slice(v_ty, ((size_t)2), v_ty.len) : v_ty))));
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
bool t_37;
size_t t_42;
bool t_74;
size_t t_58;
Bytes t_68;
size_t t_106;
bool t_139;
bool t_152;
bool t_166;
size_t t_162;
ty_Span t_193;
ty_NodeId t_233;
size_t t_266;
size_t t_280;
size_t t_288;
size_t t_302;
{
size_t v_id = (v_site.f_node).f_raw;
(void)v_id;
Bytes v_name = sl_text(v_self, (v_site.f_callee).f_raw);
(void)v_name;
Bytes v_result = sl_result_type(v_self, v_name);
(void)v_result;
(t_37 = !equal(v_result, SL_BYTES("")), t_42 = (v_site.f_callee).f_raw, sl_need(v_self, t_37, t_42, SL_BYTES("unknown function")));
if (sl_compiler_mode(v_self)) {
(t_74 = (!equal(v_result, SL_BYTES("f64")) && ((t_58 = sl_arg_count(v_self, v_name), (t_58==((size_t)0))) || (t_68 = sl_arg_type(v_self, v_name, ((size_t)0)), !equal(t_68, SL_BYTES("f64"))))), sl_need(v_self, t_74, v_id, SL_BYTES("f64 is unavailable in compiler mode")));
} else {
}
ty_0G0 v_decl = (sl_compiler_mode(v_self) ? ((ty_0G0){.tag=1}) : sl_function_id(v_self, v_name));
(void)v_decl;
size_t v_given = v_site.f_given;
(void)v_given;
size_t v_skip = ((size_t)0);
(void)v_skip;
{
ty_CallForm t_223 = (t_106 = sl_arg_count(v_self, v_name), sl_call_form(t_106, v_given));
switch (t_223.tag) {
case 1: {
break;
}
case 2: {
{
Bytes v_receiver = sl_local_type(v_self, SL_BYTES("self"));
(void)v_receiver;
Bytes v_expected = sl_arg_type(v_self, v_name, ((size_t)0));
(void)v_expected;
(t_139 = (!equal(v_receiver, SL_BYTES("")) && sl_has_self(v_self, v_name)), sl_need(v_self, t_139, v_id, SL_BYTES("wrong number of arguments")));
(t_152 = (!sl_mutable_arg(v_self, v_decl, ((size_t)0))), sl_need(v_self, t_152, v_id, SL_BYTES("write mut self explicitly")));
(t_166 = (t_162 = sl_callback_id(v_self, v_expected), (t_162==((size_t)0))), sl_need(v_self, t_166, v_id, SL_BYTES("pass a callback explicitly")));
if ((!(equal(v_expected, v_receiver) || equal(v_expected, sl_read_type(v_receiver))))) {
(t_193 = sl_source_span(v_self, v_site.f_node), sl_report(v_self, t_193, SL_BYTES("receiver_type"), SL_BYTES("receiver type mismatch"), v_expected, v_receiver, v_name, ((size_t)0)));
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
{
size_t v_i = ((size_t)0);
size_t stop = v_given;
for (; v_i < stop; ++v_i) {
ty_NodeId v_arg = (t_233 = v_site.f_node, sl_child_at(v_self, t_233, sl_ChildIndex(SL_NEXT_PROVEN(v_i, ((size_t)1)))));
(void)v_arg;
Bytes v_t = sl_arg_type(v_self, v_name, add(v_i, v_skip));
(void)v_t;
if (sl_mutable_arg(v_self, v_decl, add(v_i, v_skip))) {
(t_266 = v_arg.f_raw, sl_check_place(v_self, t_266, v_t, v_name, SL_NEXT_PROVEN(v_i, ((size_t)1))));
} else {
if (t_280 = sl_template_of(v_self, v_id), (t_280!=((size_t)0))) {
(t_288 = v_arg.f_raw, sl_concrete_argument(v_self, t_288, v_t, v_name, SL_NEXT_PROVEN(v_i, ((size_t)1))));
} else {
(t_302 = v_arg.f_raw, sl_check_as(v_self, t_302, v_t, v_name, SL_NEXT_PROVEN(v_i, ((size_t)1))));
}
}
}}
sl_set_receiver(v_self, v_id, (v_skip==((size_t)1)));
sl_note(v_self, v_id, v_result);
}
}
static void sl_check_local(Compiler * v_self, size_t v_id, Bytes v_k) {
(void)v_self;
(void)v_id;
(void)v_k;
size_t t_50;
bool t_88;
size_t t_84;
bool t_100;
size_t t_176;
size_t t_186;
bool t_219;
size_t t_231;
size_t t_247;
{
Bytes v_ty = sl_local_type(v_self, sl_spelling(v_self, v_id, ((size_t)0)));
(void)v_ty;
if (((equal(v_k, SL_BYTES("variable")) && equal(v_ty, SL_BYTES(""))) && sl_empty_variant(v_self, sl_spelling(v_self, v_id, ((size_t)0))))) {
{
(t_50 = sl_child(v_self, v_id, ((size_t)0)), sl_note(v_self, t_50, SL_BYTES("constructor")));
sl_note(v_self, v_id, sl_result_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))));
}
} else {
if ((equal(v_k, SL_BYTES("variable")) || equal(v_k, SL_BYTES("borrow_mut")))) {
{
(t_88 = (t_84 = sl_arity(v_self, v_id), (t_84==((size_t)1))), sl_need(v_self, t_88, v_id, SL_BYTES("expected a writable field argument")));
(t_100 = !equal(v_ty, SL_BYTES("")), sl_need(v_self, t_100, v_id, SL_BYTES("unknown local")));
Bytes v_read = sl_read_type(v_ty);
(void)v_read;
sl_note(v_self, v_id, (equal(v_k, SL_BYTES("variable")) ? v_read : ((equal(v_read, SL_BYTES("ByteVec")) && sl_writable(v_self, sl_spelling(v_self, v_id, ((size_t)0)))) ? SL_BYTES("mut ByteVec") : v_ty)));
}
} else {
if ((equal(v_k, SL_BYTES("index")) && (sl_vector(sl_read_type(v_ty)) || sl_vector_view(v_ty)))) {
{
Bytes v_t = sl_read_type(v_ty);
(void)v_t;
(t_176 = sl_child(v_self, v_id, ((size_t)0)), sl_note(v_self, t_176, v_t));
(t_186 = sl_child(v_self, v_id, ((size_t)1)), sl_check(v_self, t_186, SL_BYTES("usize")));
sl_note(v_self, v_id, sl_element(v_t));
}
} else {
{
(t_219 = (equal(v_ty, SL_BYTES("Bytes")) || (equal(v_ty, SL_BYTES("ByteView")) && equal(v_k, SL_BYTES("index")))), sl_need(v_self, t_219, v_id, SL_BYTES("expected a byte slice or vector")));
(t_231 = sl_child(v_self, v_id, ((size_t)1)), sl_check(v_self, t_231, SL_BYTES("usize")));
if (equal(v_k, SL_BYTES("slice"))) {
(t_247 = sl_child(v_self, v_id, ((size_t)2)), sl_check(v_self, t_247, SL_BYTES("usize")));
} else {
}
sl_note(v_self, v_id, (equal(v_k, SL_BYTES("index")) ? SL_BYTES("u8") : SL_BYTES("Bytes")));
}
}
}
}
}
}
static void sl_check_op(Compiler * v_self, size_t v_id, Bytes v_k) {
(void)v_self;
(void)v_id;
(void)v_k;
size_t t_27;
bool t_47;
size_t t_43;
bool t_127;
bool t_199;
bool t_246;
{
size_t v_first = sl_child(v_self, v_id, ((size_t)0));
(void)v_first;
size_t v_last = sl_child(v_self, v_id, (t_27 = sl_arity(v_self, v_id), sub(t_27, ((size_t)1))));
(void)v_last;
if (equal(v_k, SL_BYTES("compare"))) {
{
(t_47 = (t_43 = sl_arity(v_self, v_id), (t_43==((size_t)3))), sl_need(v_self, t_47, v_id, SL_BYTES("chained comparisons are unsupported")));
sl_check_pair(v_self, v_first, v_last, SL_BYTES(""));
Bytes v_ty = sl_type_of(v_self, v_first);
(void)v_ty;
Bytes v_op = sl_spelling(v_self, v_id, ((size_t)1));
(void)v_op;
bool v_eq = (equal(v_op, SL_BYTES("==")) || equal(v_op, SL_BYTES("!=")));
(void)v_eq;
(t_127 = (((equal(v_ty, SL_BYTES("usize")) || equal(v_ty, SL_BYTES("u8"))) || equal(v_ty, SL_BYTES("f64"))) || (v_eq && (equal(v_ty, SL_BYTES("Bytes")) || equal(v_ty, SL_BYTES("Bool"))))), sl_need(v_self, t_127, v_id, SL_BYTES("unsupported comparison")));
sl_note(v_self, v_id, SL_BYTES("Bool"));
}
} else {
if ((equal(v_k, SL_BYTES("both")) || equal(v_k, SL_BYTES("either")))) {
{
sl_check_pair(v_self, v_first, v_last, SL_BYTES("Bool"));
sl_mark_guarded(v_self, v_id);
sl_note(v_self, v_id, SL_BYTES("Bool"));
}
} else {
{
sl_check_pair(v_self, v_first, v_last, SL_BYTES(""));
Bytes v_ty = sl_type_of(v_self, v_first);
(void)v_ty;
(t_199 = (equal(v_ty, SL_BYTES("usize")) || equal(v_ty, SL_BYTES("f64"))), sl_need(v_self, t_199, v_id, SL_BYTES("arithmetic requires usize or f64")));
if (equal(v_k, SL_BYTES("binary"))) {
{
Bytes v_op = sl_spelling(v_self, v_id, ((size_t)1));
(void)v_op;
(t_246 = ((equal(v_op, SL_BYTES("*")) || equal(v_op, SL_BYTES("/"))) || (equal(v_op, SL_BYTES("%")) && equal(v_ty, SL_BYTES("usize")))), sl_need(v_self, t_246, v_id, SL_BYTES("unsupported operator")));
}
} else {
}
sl_note(v_self, v_id, v_ty);
}
}
}
}
}
static void sl_check(Compiler * v_self, size_t v_id, Bytes v_want) {
(void)v_self;
(void)v_id;
(void)v_want;
sl_check_as(v_self, v_id, v_want, SL_BYTES(""), ((size_t)0));
}
static void sl_check_as(Compiler * v_self, size_t v_id, Bytes v_want, Bytes v_callee, size_t v_argument) {
(void)v_self;
(void)v_id;
(void)v_want;
(void)v_callee;
(void)v_argument;
Bytes t_35;
size_t t_44;
size_t t_59;
bool t_103;
Bytes t_100;
Bytes t_181;
size_t t_194;
size_t t_408;
size_t t_473;
size_t t_497;
size_t t_526;
size_t t_553;
size_t t_648;
bool t_666;
bool t_684;
Bytes t_715;
Bytes t_727;
ty_Span t_764;
ty_Span t_811;
{
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
if (((equal(v_k, SL_BYTES("variable")) && (t_35 = sl_local_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))), equal(t_35, SL_BYTES("")))) && (t_44 = sl_callback_id(v_self, v_want), (t_44==((size_t)0))))) {
sl_resolve_bare(v_self, v_id);
} else {
}
if (t_59 = sl_callback_id(v_self, v_want), (t_59!=((size_t)0))) {
sl_supply_callback(v_self, v_id, v_want);
} else {
if (equal(v_k, SL_BYTES("number"))) {
{
bool v_byte = equal(v_want, SL_BYTES("u8"));
(void)v_byte;
Bytes v_bound = (v_byte ? SL_BYTES("255") : SL_BYTES("4294967295"));
(void)v_bound;
(t_103 = (t_100 = sl_spelling(v_self, v_id, ((size_t)0)), sl_fits(t_100, v_bound)), sl_need(v_self, t_103, v_id, SL_BYTES("integer literal out of range")));
sl_note(v_self, v_id, (v_byte ? SL_BYTES("u8") : SL_BYTES("usize")));
}
} else {
if ((equal(v_k, SL_BYTES("real")) && (!sl_compiler_mode(v_self)))) {
sl_note(v_self, v_id, SL_BYTES("f64"));
} else {
if ((equal(v_k, SL_BYTES("yes")) || equal(v_k, SL_BYTES("no")))) {
sl_note(v_self, v_id, SL_BYTES("Bool"));
} else {
if (equal(v_k, SL_BYTES("string"))) {
sl_note(v_self, v_id, SL_BYTES("Bytes"));
} else {
if (((equal(v_k, SL_BYTES("variable")) && (t_181 = sl_local_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))), equal(t_181, SL_BYTES("")))) && (t_194 = sl_callable_template(v_self, sl_spelling(v_self, v_id, ((size_t)0))), (t_194!=((size_t)0))))) {
sl_check_generic(v_self, v_id, v_want);
} else {
if ((((equal(v_k, SL_BYTES("variable")) || equal(v_k, SL_BYTES("borrow_mut"))) || equal(v_k, SL_BYTES("index"))) || equal(v_k, SL_BYTES("slice")))) {
sl_check_local(v_self, v_id, v_k);
} else {
if (((equal(v_k, SL_BYTES("length")) || equal(v_k, SL_BYTES("field"))) || equal(v_k, SL_BYTES("project")))) {
{
sl_check_field(v_self, v_id, equal(v_k, SL_BYTES("project")));
if (((sl_compiler_mode(v_self) && sl_resource(sl_type_of(v_self, v_id))) && sl_context_type(sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0)))))) {
sl_check_state_handle(v_self, v_id, v_callee, v_argument);
} else {
}
}
} else {
if (equal(v_k, SL_BYTES("slot_index"))) {
sl_check_slot(v_self, v_id);
} else {
if (equal(v_k, SL_BYTES("try"))) {
sl_check_try(v_self, v_id);
} else {
if (((equal(v_k, SL_BYTES("call")) && sl_result_key(v_want)) && sl_result_case(sl_original(v_self, sl_child(v_self, v_id, ((size_t)0)))))) {
sl_check_constructor(v_self, v_id, v_want);
} else {
if (equal(v_k, SL_BYTES("method"))) {
sl_check_method(v_self, v_id);
} else {
if (sl_vector_new(v_self, v_id)) {
sl_check_vector_new(v_self, v_id);
} else {
if (sl_generic_call(v_self, v_id)) {
sl_check_generic(v_self, v_id, v_want);
} else {
if ((equal(v_k, SL_BYTES("call")) && sl_needs_context(v_self, v_id))) {
sl_error_at(v_self, v_id, SL_BYTES("cannot infer Result type"));
} else {
if ((equal(v_k, SL_BYTES("call")) && (t_408 = sl_callback_id(v_self, sl_local_type(v_self, sl_spelling(v_self, v_id, ((size_t)0)))), (t_408!=((size_t)0))))) {
sl_check_callback(v_self, v_id, sl_callback_id(v_self, sl_local_type(v_self, sl_spelling(v_self, v_id, ((size_t)0)))));
} else {
if ((equal(v_k, SL_BYTES("call")) && sl_parallel_fold(sl_spelling(v_self, v_id, ((size_t)0))))) {
sl_check_fold(v_self, v_id);
} else {
if (equal(v_k, SL_BYTES("call"))) {
sl_check_call(v_self, sl_call_site(v_self, sl_NodeId(v_id)));
} else {
if (equal(v_k, SL_BYTES("branch"))) {
{
(t_473 = sl_child(v_self, v_id, ((size_t)0)), sl_check(v_self, t_473, SL_BYTES("Bool")));
sl_mark_guarded(v_self, v_id);
size_t v_yes = sl_child(v_self, v_id, ((size_t)1));
(void)v_yes;
(t_497 = sl_child(v_self, v_id, ((size_t)2)), sl_check_pair(v_self, v_yes, t_497, v_want));
Bytes v_ty = sl_type_of(v_self, v_yes);
(void)v_ty;
sl_note(v_self, v_id, v_ty);
}
} else {
if (equal(v_k, SL_BYTES("negate"))) {
{
(t_526 = sl_child(v_self, v_id, ((size_t)0)), sl_check(v_self, t_526, SL_BYTES("Bool")));
sl_note(v_self, v_id, SL_BYTES("Bool"));
}
} else {
if ((equal(v_k, SL_BYTES("minus")) && (!sl_compiler_mode(v_self)))) {
{
(t_553 = sl_child(v_self, v_id, ((size_t)0)), sl_check(v_self, t_553, SL_BYTES("f64")));
sl_note(v_self, v_id, SL_BYTES("f64"));
}
} else {
if ((((((equal(v_k, SL_BYTES("add")) || equal(v_k, SL_BYTES("sub"))) || equal(v_k, SL_BYTES("both"))) || equal(v_k, SL_BYTES("either"))) || equal(v_k, SL_BYTES("binary"))) || equal(v_k, SL_BYTES("compare")))) {
sl_check_op(v_self, v_id, v_k);
} else {
sl_error_at(v_self, v_id, SL_BYTES("unsupported expression"));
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
Bytes v_actual = sl_type_of(v_self, v_id);
(void)v_actual;
if (t_648 = sl_callback_id(v_self, v_actual), (t_648!=((size_t)0))) {
(t_666 = (equal(v_actual, v_want) && equal(v_k, SL_BYTES("variable"))), sl_need(v_self, t_666, v_id, SL_BYTES("callback escapes its parameter")));
} else {
}
if (sl_owner_result(v_self, v_actual)) {
(t_684 = equal(v_k, SL_BYTES("call")), sl_need(v_self, t_684, v_id, SL_BYTES("an owned Result requires a direct call")));
} else {
}
if (sl_scoped_type(v_actual)) {
sl_check_scoped_operand(v_self, v_id, v_actual, v_want);
} else {
}
if ((equal(v_k, SL_BYTES("borrow_mut")) && (t_715 = sl_read_type(v_actual), equal(t_715, v_actual)))) {
{
Bytes v_code = ((t_727 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_727, SL_BYTES("self"))) ? SL_BYTES("receiver_type") : SL_BYTES("borrow_mode"));
(void)v_code;
Bytes v_mode = ((equal(v_want, SL_BYTES("mut Compiler")) || equal(v_want, SL_BYTES("mut Parser"))) ? v_want : SL_BYTES("mutable context"));
(void)v_mode;
(t_764 = sl_source_span(v_self, sl_NodeId(v_id)), sl_report(v_self, t_764, v_code, SL_BYTES("cannot borrow mutably"), v_mode, v_actual, v_callee, v_argument));
}
} else {
if ((!equal(v_want, SL_BYTES("")) && !equal(v_actual, v_want))) {
{
Bytes v_code = ((v_argument>((size_t)0)) ? SL_BYTES("argument_type") : SL_BYTES("type_mismatch"));
(void)v_code;
(t_811 = sl_source_span(v_self, sl_NodeId(v_id)), sl_report(v_self, t_811, v_code, SL_BYTES("type mismatch"), v_want, v_actual, v_callee, v_argument));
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
size_t t_838;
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
if (((sl_compiler_mode(v_self) && sl_has_request(v_self)) && (t_838 = sl_type_id(v_self, SL_BYTES("CompilerState")), (t_838!=((size_t)0))))) {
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
static bool sl_value_type(const Compiler * v_self, Bytes v_t) {
(void)v_self;
(void)v_t;
size_t t_43;
size_t t_52;
return (((sl_scalar(v_self, v_t) || sl_resource(v_t)) || (sl_compiler_mode(v_self) && (equal(v_t, SL_BYTES("Mark")) || equal(v_t, SL_BYTES("Token"))))) || ((((!sl_state_type(v_self, v_t)) && (t_43 = sl_type_id(v_self, v_t), (t_43!=((size_t)0)))) && (t_52 = sl_callback_id(v_self, v_t), (t_52==((size_t)0)))) && (!sl_owner_result(v_self, v_t))));
}
static Bytes sl_param_type(const Compiler * v_self, size_t v_g) {
(void)v_self;
(void)v_g;
size_t t_22;
size_t t_41;
Bytes v_mode = sl_tag(v_self, v_g);
(void)v_mode;
Bytes v_t = sl_spelling(v_self, v_g, (t_22 = sl_arity(v_self, v_g), sub(t_22, ((size_t)1))));
(void)v_t;
return ((equal(v_mode, SL_BYTES("values")) && (sl_value_type(v_self, v_t) || (t_41 = sl_callback_id(v_self, v_t), (t_41!=((size_t)0))))) ? v_t : ((equal(v_mode, SL_BYTES("borrowed")) && equal(v_t, SL_BYTES("u8"))) ? SL_BYTES("Bytes") : ((((!sl_compiler_mode(v_self)) && (equal(v_mode, SL_BYTES("exclusive")) || equal(v_mode, SL_BYTES("shared")))) && sl_owner(v_t)) ? v_t : ((((equal(v_mode, SL_BYTES("exclusive")) && (!sl_compiler_mode(v_self))) && sl_value_type(v_self, v_t)) && (!sl_resource(v_t))) ? v_t : ((!sl_compiler_mode(v_self)) ? SL_BYTES("") : ((equal(v_mode, SL_BYTES("shared")) && equal(v_t, SL_BYTES("Parser"))) ? SL_BYTES("in Parser") : ((equal(v_mode, SL_BYTES("exclusive")) && equal(v_t, SL_BYTES("Parser"))) ? SL_BYTES("mut Parser") : ((equal(v_mode, SL_BYTES("shared")) && equal(v_t, SL_BYTES("Compiler"))) ? SL_BYTES("in Compiler") : ((equal(v_mode, SL_BYTES("exclusive")) && equal(v_t, SL_BYTES("Compiler"))) ? SL_BYTES("mut Compiler") : SL_BYTES(""))))))))));
}
static void sl_register(Compiler * v_self, size_t v_id, Bytes v_result, bool v_method) {
(void)v_self;
(void)v_id;
(void)v_result;
(void)v_method;
bool t_40;
bool t_54;
size_t t_50;
bool t_86;
Bytes t_64;
size_t t_72;
size_t t_81;
{
Bytes v_name = sl_text(v_self, v_id);
(void)v_name;
(t_40 = (((!sl_parallel_fold(v_name)) && !equal(v_name, SL_BYTES("move"))) && !equal(v_name, SL_BYTES("Vec"))), sl_need(v_self, t_40, v_id, SL_BYTES("reserved operation")));
(t_54 = (t_50 = sl_callback_id(v_self, v_name), (t_50==((size_t)0))), sl_need(v_self, t_54, v_id, SL_BYTES("duplicate callback type")));
(t_86 = (((t_64 = sl_result_type(v_self, v_name), equal(t_64, SL_BYTES(""))) && (t_72 = sl_callable_template(v_self, v_name), (t_72==((size_t)0)))) && (t_81 = sl_template_type(v_self, v_name), (t_81==((size_t)0)))), sl_need(v_self, t_86, v_id, SL_BYTES("duplicate function or primitive")));
sl_declare(v_self, v_name, v_result, v_method);
}
}
static void sl_inspect(Compiler * v_self, size_t v_id, bool v_header) {
(void)v_self;
(void)v_id;
(void)v_header;
size_t t_24;
Bytes t_36;
bool t_63;
size_t t_47;
Bytes t_58;
bool t_76;
bool t_139;
size_t t_145;
Bytes t_160;
size_t t_169;
bool t_209;
size_t t_187;
Bytes t_195;
size_t t_204;
size_t t_226;
size_t t_232;
Bytes t_246;
size_t t_243;
size_t t_297;
bool t_311;
size_t t_321;
Bytes t_333;
bool t_348;
Bytes t_359;
Bytes t_367;
Bytes t_387;
bool t_411;
size_t t_432;
size_t t_466;
size_t t_490;
size_t t_523;
{
size_t v_params = sl_child(v_self, v_id, ((size_t)1));
(void)v_params;
bool v_annotated = ((t_24 = sl_arity(v_self, v_id), (t_24==((size_t)5))) && (t_36 = sl_tag(v_self, sl_child(v_self, v_id, ((size_t)3))), equal(t_36, SL_BYTES("effects"))));
(void)v_annotated;
(t_63 = (((t_47 = sl_arity(v_self, v_id), (t_47==((size_t)4))) || v_annotated) && (t_58 = sl_tag(v_self, v_params), equal(t_58, SL_BYTES("params")))), sl_need(v_self, t_63, v_id, SL_BYTES("contracts cannot be compiled by this backend")));
(t_76 = ((!v_annotated) || (!sl_compiler_mode(v_self))), sl_need(v_self, t_76, v_id, SL_BYTES("effect declarations are unavailable in compiler mode")));
Bytes v_result = sl_spelling(v_self, v_id, ((size_t)2));
(void)v_result;
if ((sl_wasm_mode(v_self) && sl_host_type(v_result))) {
sl_unavailable(v_self, sl_child(v_self, v_id, ((size_t)2)));
} else {
}
(t_139 = (((equal(v_result, SL_BYTES("Unit")) || sl_value_type(v_self, v_result)) || sl_vector(v_result)) || ((!sl_compiler_mode(v_self)) && (equal(v_result, SL_BYTES("ByteVec")) || sl_owner_result(v_self, v_result)))), t_145 = sl_child(v_self, v_id, ((size_t)2)), sl_need(v_self, t_139, t_145, SL_BYTES("unsupported result type")));
if ((((v_header && (!sl_compiler_mode(v_self))) && (t_160 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_160, SL_BYTES("main")))) && (t_169 = sl_arity(v_self, v_params), (t_169>((size_t)0))))) {
{
size_t v_group = sl_child(v_self, v_params, ((size_t)0));
(void)v_group;
(t_209 = (((t_187 = sl_arity(v_self, v_params), (t_187==((size_t)1))) && (t_195 = sl_tag(v_self, v_group), equal(t_195, SL_BYTES("borrowed")))) && (t_204 = sl_arity(v_self, v_group), (t_204==((size_t)2)))), sl_need(v_self, t_209, v_params, SL_BYTES("expected main(in src:[u8])")));
}
} else {
}
if (v_header) {
(t_226 = sl_child(v_self, v_id, ((size_t)0)), sl_register(v_self, t_226, v_result, ((t_232 = sl_arity(v_self, v_params), (t_232>((size_t)0))) && (t_246 = (t_243 = sl_child(v_self, v_params, ((size_t)0)), sl_spelling(v_self, t_243, ((size_t)0))), equal(t_246, SL_BYTES("self"))))));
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
Bytes v_t = sl_param_type(v_self, v_g);
(void)v_t;
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
sl_unavailable(v_self, sl_child(v_self, v_g, (t_297 = sl_arity(v_self, v_g), sub(t_297, ((size_t)1)))));
} else {
}
(t_311 = !equal(v_t, SL_BYTES("")), sl_need(v_self, t_311, v_g, SL_BYTES("unsupported parameter type or mode")));
size_t v_count = (t_321 = sl_arity(v_self, v_g), sub(t_321, ((size_t)1)));
(void)v_count;
bool v_slot = ((!sl_compiler_mode(v_self)) && (t_333 = sl_tag(v_self, v_g), equal(t_333, SL_BYTES("exclusive"))));
(void)v_slot;
if (v_slot) {
(t_348 = equal(v_result, SL_BYTES("Unit")), sl_need(v_self, t_348, v_g, SL_BYTES("a writable parameter requires a Unit result")));
} else {
if ((sl_compiler_mode(v_self) && ((t_359 = sl_tag(v_self, v_g), equal(t_359, SL_BYTES("exclusive"))) || (t_367 = sl_tag(v_self, v_g), equal(t_367, SL_BYTES("shared")))))) {
{
v_contexts = add(v_contexts, v_count);
v_writes = (v_writes || (t_387 = sl_tag(v_self, v_g), equal(t_387, SL_BYTES("exclusive"))));
(t_411 = ((!v_writes) || ((v_contexts==((size_t)1)) && equal(v_result, SL_BYTES("Unit")))), sl_need(v_self, t_411, v_g, SL_BYTES("expected a single mutable context and Unit result")));
}
} else {
}
}
{
size_t v_j = ((size_t)0);
size_t stop = v_count;
for (; v_j < stop; ++v_j) {
if (((!v_header) && (t_432 = sl_callback_id(v_self, v_t), (t_432!=((size_t)0))))) {
sl_callback_binding(v_self, sl_child(v_self, v_g, v_j));
} else {
}
if (v_header) {
sl_parameter(v_self, v_t);
} else {
{
Bytes v_loan = (sl_vector(v_t) ? sl_type_of(v_self, (t_466 = sl_child(v_self, v_g, v_count), sl_child(v_self, t_466, ((size_t)0)))) : (equal(v_t, SL_BYTES("ByteVec")) ? SL_BYTES("loan ByteVec") : v_t));
(void)v_loan;
(t_490 = sl_child(v_self, v_g, v_j), sl_bind(v_self, t_490, v_loan, v_slot, ((v_i==((size_t)0)) && (v_j==((size_t)0)))));
}
}
}}
}}
if ((!v_header)) {
{
size_t v_body = sl_child(v_self, v_id, (t_523 = sl_arity(v_self, v_id), sub(t_523, ((size_t)1))));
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
bool t_68;
Bytes t_44;
size_t t_52;
Bytes t_63;
size_t t_80;
{
(t_19 = (t_15 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_15, SL_BYTES("Token"))), sl_need(v_self, t_19, v_id, SL_BYTES("expected Token declaration")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_v = sl_child(v_self, v_id, v_i);
(void)v_v;
(t_68 = (((t_44 = sl_tag(v_self, v_v), equal(t_44, SL_BYTES("variant"))) && (t_52 = sl_arity(v_self, v_v), (t_52==((size_t)2)))) && (t_63 = sl_spelling(v_self, v_v, ((size_t)1)), equal(t_63, SL_BYTES("usize")))), sl_need(v_self, t_68, v_v, SL_BYTES("token variant requires one usize")));
(t_80 = sl_child(v_self, v_v, ((size_t)0)), sl_register(v_self, t_80, SL_BYTES("Token"), false));
sl_parameter(v_self, SL_BYTES("usize"));
}}
}
}
static bool sl_entry(const Compiler * v_self, Bytes v_name, Bytes v_arg) {
(void)v_self;
(void)v_name;
(void)v_arg;
Bytes t_13;
size_t t_21;
Bytes t_32;
return (((t_13 = sl_result_type(v_self, v_name), equal(t_13, SL_BYTES("Unit"))) && (t_21 = sl_arg_count(v_self, v_name), (t_21==((size_t)1)))) && (t_32 = sl_arg_type(v_self, v_name, ((size_t)0)), equal(t_32, v_arg)));
}
static void sl_entry_point(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_19;
Bytes t_27;
size_t t_36;
Bytes t_47;
Bytes t_58;
Bytes t_98;
bool t_203;
Bytes t_123;
Bytes t_139;
size_t t_148;
Bytes t_163;
size_t t_160;
Bytes t_178;
size_t t_175;
size_t t_187;
Bytes t_198;
bool t_232;
if (sl_compiler_mode(v_self)) {
{
bool v_valid = (((((((t_19 = sl_tag(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_19, SL_BYTES("tags"))) && (t_27 = sl_result_type(v_self, SL_BYTES("next_token")), equal(t_27, SL_BYTES("Token")))) && (t_36 = sl_arg_count(v_self, SL_BYTES("next_token")), (t_36==((size_t)2)))) && (t_47 = sl_arg_type(v_self, SL_BYTES("next_token"), ((size_t)0)), equal(t_47, SL_BYTES("Bytes")))) && (t_58 = sl_arg_type(v_self, SL_BYTES("next_token"), ((size_t)1)), equal(t_58, SL_BYTES("usize")))) && sl_entry(v_self, SL_BYTES("parse"), SL_BYTES("mut Parser"))) && sl_entry(v_self, SL_BYTES("compile"), SL_BYTES("mut Compiler")));
(void)v_valid;
sl_need(v_self, v_valid, v_id, SL_BYTES("invalid compiler entry points"));
if (sl_hosted(v_self)) {
sl_check_host(v_self, v_id);
} else {
}
if ((t_98 = sl_result_type(v_self, SL_BYTES("collect_templates")), !equal(t_98, SL_BYTES("")))) {
{
Bytes v_t = sl_result_type(v_self, SL_BYTES("collect_templates"));
(void)v_t;
size_t v_d = sl_type_id(v_self, SL_BYTES("NodeId"));
(void)v_d;
(t_203 = ((((((((sl_vector(v_t) && (t_123 = sl_element(v_t), equal(t_123, SL_BYTES("NodeId")))) && (v_d!=((size_t)0))) && (t_139 = sl_tag(v_self, v_d), equal(t_139, SL_BYTES("record")))) && (t_148 = sl_arity(v_self, v_d), (t_148==((size_t)2)))) && (t_163 = (t_160 = sl_child(v_self, v_d, ((size_t)1)), sl_spelling(v_self, t_160, ((size_t)0))), equal(t_163, SL_BYTES("raw")))) && (t_178 = (t_175 = sl_child(v_self, v_d, ((size_t)1)), sl_spelling(v_self, t_175, ((size_t)1))), equal(t_178, SL_BYTES("usize")))) && (t_187 = sl_arg_count(v_self, SL_BYTES("collect_templates")), (t_187==((size_t)1)))) && (t_198 = sl_arg_type(v_self, SL_BYTES("collect_templates"), ((size_t)0)), equal(t_198, SL_BYTES("in Compiler")))), sl_need(v_self, t_203, v_id, SL_BYTES("expected collect_templates(in self:Compiler)->Vec[NodeId] and a NodeId with raw:usize")));
}
} else {
}
}
} else {
{
Bytes v_result = sl_result_type(v_self, SL_BYTES("main"));
(void)v_result;
(t_232 = (equal(v_result, SL_BYTES("Unit")) || equal(v_result, SL_BYTES("usize"))), sl_need(v_self, t_232, v_id, SL_BYTES("expected main returning Unit or usize")));
}
}
}
static void sl_compile(Compiler * v_self) {
(void)v_self;
size_t t_9;
bool t_34;
size_t t_30;
Bytes t_50;
Bytes t_96;
Bytes t_108;
Bytes t_120;
bool t_137;
Bytes t_133;
bool t_183;
Bytes t_218;
Bytes t_226;
{
sl_prelude(v_self);
if (t_9 = sl_module_count(v_self), (t_9>((size_t)0))) {
sl_resolve_modules(v_self);
} else {
}
size_t v_program = sl_root(v_self);
(void)v_program;
sl_separate_templates(v_self, v_program);
(t_34 = (t_30 = sl_arity(v_self, v_program), (t_30>((size_t)0))), sl_need(v_self, t_34, v_program, SL_BYTES("missing entry point")));
bool v_tokens = (sl_compiler_mode(v_self) && (t_50 = sl_tag(v_self, sl_child(v_self, v_program, ((size_t)0))), equal(t_50, SL_BYTES("tags"))));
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
if ((t_96 = sl_tag(v_self, v_id), equal(t_96, SL_BYTES("tags")))) {
sl_sum_header(v_self, v_id);
} else {
if ((t_108 = sl_tag(v_self, v_id), equal(t_108, SL_BYTES("record")))) {
sl_record_header(v_self, v_id);
} else {
if ((t_120 = sl_tag(v_self, v_id), equal(t_120, SL_BYTES("callback")))) {
sl_callback_header(v_self, v_id);
} else {
{
(t_137 = (t_133 = sl_tag(v_self, v_id), equal(t_133, SL_BYTES("function"))), sl_need(v_self, t_137, v_id, SL_BYTES("unsupported declaration")));
sl_inspect(v_self, v_id, true);
}
}
}
}
}}
sl_entry_point(v_self, v_program);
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
if (((t_218 = sl_tag(v_self, v_d), equal(t_218, SL_BYTES("function"))) && (t_226 = sl_cached(v_self, v_d), equal(t_226, SL_BYTES(""))))) {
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
sl_emit_program(v_self);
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
size_t t_14;
return ((t_14 = sl_type_id(v_self, sl_result_type(v_self, v_n)), (t_14!=((size_t)0))) ? ((size_t)0) : (((equal(v_n, SL_BYTES("move")) || equal(v_n, SL_BYTES("vec_len"))) || equal(v_n, SL_BYTES("vec_view"))) ? ((size_t)0) : ((equal(v_n, SL_BYTES("vec_push")) || equal(v_n, SL_BYTES("vec_extend"))) ? ((size_t)36) : (equal(v_n, SL_BYTES("vec_clear")) ? ((size_t)32) : (((equal(v_n, SL_BYTES("byte_vec")) || equal(v_n, SL_BYTES("view_bytes"))) || equal(v_n, SL_BYTES("vec_bytes"))) ? ((size_t)4) : (equal(v_n, SL_BYTES("print_view")) ? ((size_t)1) : (((((equal(v_n, SL_BYTES("print_num")) || equal(v_n, SL_BYTES("print_line"))) || equal(v_n, SL_BYTES("print_bytes"))) || equal(v_n, SL_BYTES("write_num"))) || equal(v_n, SL_BYTES("write_byte"))) ? ((size_t)1) : (((((((equal(v_n, SL_BYTES("err_bytes")) || equal(v_n, SL_BYTES("err_line"))) || equal(v_n, SL_BYTES("report_error"))) || equal(v_n, SL_BYTES("stdin_is_pipe"))) || equal(v_n, SL_BYTES("stdout_is_tty"))) || equal(v_n, SL_BYTES("flush_stdout"))) || equal(v_n, SL_BYTES("stdout_bytes"))) ? ((size_t)257) : (equal(v_n, SL_BYTES("env_value")) ? ((size_t)132) : ((equal(v_n, SL_BYTES("argc")) || equal(v_n, SL_BYTES("arg"))) ? ((size_t)8) : (equal(v_n, SL_BYTES("stdin_chunk")) ? ((size_t)261) : (((equal(v_n, SL_BYTES("read_file")) || equal(v_n, SL_BYTES("map_file"))) || equal(v_n, SL_BYTES("open_input"))) ? ((size_t)7) : (equal(v_n, SL_BYTES("input_reopen")) ? ((size_t)35) : (equal(v_n, SL_BYTES("input_chunk")) ? ((size_t)293) : (equal(v_n, SL_BYTES("input_close")) ? ((size_t)289) : (equal(v_n, SL_BYTES("input_error")) ? ((size_t)288) : (equal(v_n, SL_BYTES("read_into")) ? ((size_t)39) : ((((equal(v_n, SL_BYTES("read_prefix")) || equal(v_n, SL_BYTES("working_dir"))) || equal(v_n, SL_BYTES("real_path"))) || equal(v_n, SL_BYTES("try_mapping"))) ? ((size_t)6) : (equal(v_n, SL_BYTES("stat_path")) ? ((size_t)34) : ((equal(v_n, SL_BYTES("mapping_error")) || equal(v_n, SL_BYTES("mapping_bytes"))) ? ((size_t)0) : ((equal(v_n, SL_BYTES("monotonic_ms")) || equal(v_n, SL_BYTES("unix_seconds"))) ? ((size_t)16) : (((equal(v_n, SL_BYTES("scan_tree")) || equal(v_n, SL_BYTES("scan_tree_limited"))) || equal(v_n, SL_BYTES("scan_tree_rules"))) ? ((size_t)70) : (sl_parallel_fold(v_n) ? sl_fold_effects(v_n) : (((((((((((((equal(v_n, SL_BYTES("word_map")) || equal(v_n, SL_BYTES("words"))) || equal(v_n, SL_BYTES("strings"))) || equal(v_n, SL_BYTES("buffer"))) || equal(v_n, SL_BYTES("number_text"))) || equal(v_n, SL_BYTES("join_bytes"))) || equal(v_n, SL_BYTES("error_text"))) || equal(v_n, SL_BYTES("regex_compile"))) || equal(v_n, SL_BYTES("pcre_compile"))) || equal(v_n, SL_BYTES("regex_error"))) || equal(v_n, SL_BYTES("pcre_error"))) || equal(v_n, SL_BYTES("pcre_bytes_error"))) || equal(v_n, SL_BYTES("pcre_bytes_compile"))) ? ((size_t)260) : (equal(v_n, SL_BYTES("unpack")) ? ((size_t)4) : (((((((equal(v_n, SL_BYTES("buf_bytes")) || equal(v_n, SL_BYTES("buf_take_bytes"))) || equal(v_n, SL_BYTES("map_add"))) || equal(v_n, SL_BYTES("map_put"))) || equal(v_n, SL_BYTES("buf_push"))) || equal(v_n, SL_BYTES("buf_append"))) || equal(v_n, SL_BYTES("word_push"))) ? ((size_t)292) : (((equal(v_n, SL_BYTES("text_set")) || equal(v_n, SL_BYTES("text_get"))) || equal(v_n, SL_BYTES("text_append"))) ? ((size_t)292) : (equal(v_n, SL_BYTES("text_length")) ? ((size_t)288) : (equal(v_n, SL_BYTES("buf_write")) ? ((size_t)289) : ((((sl_starts_with(v_n, ((size_t)0), SL_BYTES("tree_")) || sl_starts_with(v_n, ((size_t)0), SL_BYTES("map_"))) || sl_starts_with(v_n, ((size_t)0), SL_BYTES("word_"))) || sl_starts_with(v_n, ((size_t)0), SL_BYTES("buf_"))) ? ((size_t)288) : ((equal(v_n, SL_BYTES("glob_test")) || equal(v_n, SL_BYTES("pcre_available"))) ? ((size_t)256) : ((equal(v_n, SL_BYTES("real_text")) || equal(v_n, SL_BYTES("real_format"))) ? ((size_t)260) : (((((((((((((((equal(v_n, SL_BYTES("real")) || equal(v_n, SL_BYTES("real_uint"))) || equal(v_n, SL_BYTES("real_fits"))) || equal(v_n, SL_BYTES("real_finite"))) || equal(v_n, SL_BYTES("real_trunc"))) || equal(v_n, SL_BYTES("real_pow"))) || equal(v_n, SL_BYTES("real_rem"))) || equal(v_n, SL_BYTES("real_lo"))) || equal(v_n, SL_BYTES("real_hi"))) || equal(v_n, SL_BYTES("real_bits"))) || equal(v_n, SL_BYTES("real_end"))) || equal(v_n, SL_BYTES("parse_real"))) || equal(v_n, SL_BYTES("is_ascii"))) || equal(v_n, SL_BYTES("find_non_ascii"))) || equal(v_n, SL_BYTES("find_ascii_fold"))) ? ((size_t)0) : ((((((((((((((((((((((((((equal(v_n, SL_BYTES("contains")) || equal(v_n, SL_BYTES("starts_with"))) || equal(v_n, SL_BYTES("widen"))) || equal(v_n, SL_BYTES("mul"))) || equal(v_n, SL_BYTES("div"))) || equal(v_n, SL_BYTES("rem"))) || equal(v_n, SL_BYTES("utf8_error"))) || equal(v_n, SL_BYTES("narrow"))) || equal(v_n, SL_BYTES("find_byte"))) || equal(v_n, SL_BYTES("rfind_byte"))) || equal(v_n, SL_BYTES("find_bytes"))) || equal(v_n, SL_BYTES("count_byte"))) || equal(v_n, SL_BYTES("find_any"))) || equal(v_n, SL_BYTES("skip_any"))) || equal(v_n, SL_BYTES("skip_range"))) || equal(v_n, SL_BYTES("find_control"))) || equal(v_n, SL_BYTES("ascii_eq"))) || equal(v_n, SL_BYTES("compare_bytes"))) || equal(v_n, SL_BYTES("parse_num"))) || equal(v_n, SL_BYTES("regex_test"))) || equal(v_n, SL_BYTES("regex_start"))) || equal(v_n, SL_BYTES("regex_end"))) || equal(v_n, SL_BYTES("regex_capture_start"))) || equal(v_n, SL_BYTES("regex_capture_end"))) || equal(v_n, SL_BYTES("regex_found"))) || equal(v_n, SL_BYTES("usize_max"))) ? ((size_t)0) : ((size_t)511)))))))))))))))))))))))))))))))))));
}
static bool sl_program_effect(const Compiler * v_self, size_t v_program, size_t v_bit) {
(void)v_self;
(void)v_program;
(void)v_bit;
Bytes t_31;
size_t t_40;
bool v_found = false;
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if (((t_31 = sl_tag(v_self, v_d), equal(t_31, SL_BYTES("function"))) && (t_40 = sl_number_of(v_self, v_d), sl_has_effect(t_40, v_bit)))) {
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
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
if (equal(v_k, SL_BYTES("call"))) {
{
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
Bytes v_n = sl_text(v_self, v_site);
(void)v_n;
if ((sl_parallel_fold(v_n) || (((t_42 = sl_number_of(v_self, v_site), (t_42==((size_t)0))) && (t_52 = sl_type_id(v_self, sl_result_type(v_self, v_n)), (t_52==((size_t)0)))) && (((((((((((((((((((((((((((equal(v_n, SL_BYTES("read_file")) || equal(v_n, SL_BYTES("read_into"))) || equal(v_n, SL_BYTES("read_prefix"))) || equal(v_n, SL_BYTES("map_file"))) || equal(v_n, SL_BYTES("working_dir"))) || equal(v_n, SL_BYTES("scan_tree"))) || equal(v_n, SL_BYTES("scan_tree_limited"))) || equal(v_n, SL_BYTES("scan_tree_rules"))) || equal(v_n, SL_BYTES("unpack"))) || equal(v_n, SL_BYTES("pcre_compile"))) || equal(v_n, SL_BYTES("pcre_error"))) || equal(v_n, SL_BYTES("pcre_bytes_compile"))) || equal(v_n, SL_BYTES("pcre_bytes_error"))) || equal(v_n, SL_BYTES("stat_path"))) || equal(v_n, SL_BYTES("try_mapping"))) || equal(v_n, SL_BYTES("mapping_error"))) || equal(v_n, SL_BYTES("mapping_bytes"))) || equal(v_n, SL_BYTES("real_path"))) || equal(v_n, SL_BYTES("open_input"))) || equal(v_n, SL_BYTES("input_reopen"))) || equal(v_n, SL_BYTES("input_error"))) || equal(v_n, SL_BYTES("input_chunk"))) || equal(v_n, SL_BYTES("input_close"))) || equal(v_n, SL_BYTES("stdin_is_pipe"))) || equal(v_n, SL_BYTES("stdout_is_tty"))) || equal(v_n, SL_BYTES("env_value"))) || equal(v_n, SL_BYTES("pcre_available"))) || sl_starts_with(v_n, ((size_t)0), SL_BYTES("tree_")))))) {
sl_unavailable(v_self, v_site);
} else {
}
}
} else {
if (equal(v_k, SL_BYTES("effects"))) {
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
Bytes t_12;
size_t t_28;
Bytes t_36;
Bytes t_45;
Bytes t_54;
{
if ((t_12 = sl_tag(v_self, v_id), equal(t_12, SL_BYTES("call")))) {
{
size_t v_name = sl_child(v_self, v_id, ((size_t)0));
(void)v_name;
if (((((t_28 = sl_number_of(v_self, v_name), (t_28==((size_t)0))) && (t_36 = sl_type_of(v_self, v_name), !equal(t_36, SL_BYTES("result_case")))) && (t_45 = sl_type_of(v_self, v_name), !equal(t_45, SL_BYTES("generic_case")))) && (t_54 = sl_type_of(v_self, v_name), !equal(t_54, SL_BYTES("vector_new"))))) {
{
{
ty_0G0 t_84 = sl_function_id(v_self, sl_text(v_self, v_name));
switch (t_84.tag) {
case 2: {
ty_NodeId v_node = t_84.data.p_Some;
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
Bytes t_18;
Bytes t_26;
Bytes t_37;
Bytes t_59;
size_t t_71;
size_t t_87;
size_t v_target = sl_number_of(v_self, v_name);
(void)v_target;
return (((t_18 = sl_type_of(v_self, v_name), equal(t_18, SL_BYTES("result_case"))) || (t_26 = sl_type_of(v_self, v_name), equal(t_26, SL_BYTES("generic_case")))) ? ((size_t)0) : ((t_37 = sl_type_of(v_self, v_name), equal(t_37, SL_BYTES("vector_new"))) ? ((size_t)4) : ((v_target==((size_t)0)) ? sl_builtin_effects(v_self, sl_text(v_self, v_name)) : ((t_59 = sl_tag(v_self, v_target), equal(t_59, SL_BYTES("callback"))) ? (t_71 = sl_number_of(v_self, sl_child(v_self, v_target, ((size_t)3))), add(t_71, ((size_t)256))) : (sl_parallel_fold(sl_text(v_self, v_name)) ? (t_87 = sl_fold_effects(sl_text(v_self, v_name)), sl_merge_effects(t_87, sl_number_of(v_self, v_target))) : sl_number_of(v_self, v_target))))));
}
static size_t sl_required_effects(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_13;
Bytes t_29;
Bytes t_41;
size_t v_bits = ((t_13 = sl_tag(v_self, v_id), equal(t_13, SL_BYTES("call"))) ? sl_call_effects(v_self, sl_child(v_self, v_id, ((size_t)0))) : ((t_29 = sl_tag(v_self, v_id), equal(t_29, SL_BYTES("method"))) ? sl_method_effects(v_self, v_id) : ((t_41 = sl_tag(v_self, v_id), equal(t_41, SL_BYTES("scratch"))) ? ((size_t)260) : ((size_t)0))));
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
Bytes t_25;
size_t t_43;
size_t v_target = sl_number_of(v_self, v_name);
(void)v_target;
return ((((v_target==((size_t)0)) || (t_25 = sl_tag(v_self, v_target), equal(t_25, SL_BYTES("callback")))) || (sl_parallel_fold(sl_text(v_self, v_name)) && (t_43 = sl_fold_effects(sl_text(v_self, v_name)), sl_has_effect(t_43, v_bit)))) ? ((size_t)0) : v_target);
}
static size_t sl_find_effect(const Compiler * v_self, size_t v_id, size_t v_bit) {
(void)v_self;
(void)v_id;
(void)v_bit;
Bytes t_20;
Bytes t_35;
size_t t_44;
Bytes t_63;
size_t t_76;
size_t t_88;
size_t t_106;
size_t t_146;
size_t v_site = (((v_bit==((size_t)4)) && (t_20 = sl_tag(v_self, v_id), equal(t_20, SL_BYTES("scratch")))) ? v_id : ((size_t)0));
(void)v_site;
if (((t_35 = sl_tag(v_self, v_id), equal(t_35, SL_BYTES("method"))) && (t_44 = sl_method_effects(v_self, v_id), sl_has_effect(t_44, v_bit)))) {
{
v_site = sl_child(v_self, v_id, ((size_t)1));
}
} else {
}
if (((t_63 = sl_tag(v_self, v_id), equal(t_63, SL_BYTES("call"))) && (t_76 = sl_call_effects(v_self, sl_child(v_self, v_id, ((size_t)0))), sl_has_effect(t_76, v_bit)))) {
{
size_t v_target = (t_88 = sl_child(v_self, v_id, ((size_t)0)), sl_effect_target(v_self, t_88, v_bit));
(void)v_target;
if (((v_target==((size_t)0)) || (t_106 = sl_number_of(v_self, sl_child(v_self, v_target, ((size_t)1))), (t_106!=((size_t)0))))) {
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
v_site = (t_146 = sl_child(v_self, v_id, v_i), sl_find_effect(v_self, t_146, v_bit));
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
Bytes t_59;
size_t t_71;
size_t t_81;
size_t t_98;
size_t t_111;
Bytes t_123;
size_t t_131;
size_t t_182;
size_t t_178;
Bytes t_265;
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
if ((((t_59 = sl_tag(v_self, v_f), equal(t_59, SL_BYTES("function"))) && (t_71 = sl_number_of(v_self, sl_child(v_self, v_f, ((size_t)1))), (t_71==((size_t)0)))) && (t_81 = sl_number_of(v_self, v_f), sl_has_effect(t_81, v_bit)))) {
{
size_t v_params = sl_child(v_self, v_f, ((size_t)1));
(void)v_params;
bool v_row = ((t_98 = sl_arity(v_self, v_f), (t_98==((size_t)5))) && (t_111 = sl_number_of(v_self, sl_child(v_self, v_f, ((size_t)3))), sl_has_effect(t_111, v_bit)));
(void)v_row;
bool v_input = (((t_123 = sl_spelling(v_self, v_f, ((size_t)0)), equal(t_123, SL_BYTES("main"))) && (t_131 = sl_arity(v_self, v_params), (t_131>((size_t)0)))) && sl_has_effect(((size_t)5), v_bit));
(void)v_input;
if (((v_row || v_input) || ((v_bit==((size_t)32)) && sl_writes_slots(v_self, v_f)))) {
sl_note_number(v_self, v_params, v_f);
} else {
sl_note_number(v_self, v_params, (t_182 = sl_child(v_self, v_f, (t_178 = sl_arity(v_self, v_f), sub(t_178, ((size_t)1)))), sl_find_effect(v_self, t_182, v_bit)));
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
sl_via(v_self, ((t_265 = sl_tag(v_self, v_site), equal(t_265, SL_BYTES("scratch"))) ? SL_BYTES("scratch") : sl_text(v_self, v_site)));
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
Bytes t_100;
ty_Span t_119;
Bytes t_127;
size_t t_157;
bool t_168;
size_t t_182;
bool t_193;
size_t t_207;
bool t_222;
size_t t_218;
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
Bytes v_source = ((t_100 = sl_tag(v_self, v_name), equal(t_100, SL_BYTES("scratch"))) ? SL_BYTES("scratch") : sl_text(v_self, v_name));
(void)v_source;
(t_119 = sl_source_span(v_self, sl_NodeId(v_name)), t_127 = sl_effect_name(v_bit), sl_report(v_self, t_119, SL_BYTES("missing_effect"), SL_BYTES("missing effect"), t_127, SL_BYTES("undeclared"), v_source, ((size_t)0)));
}
} else {
}
v_bit = sl_mul(v_bit, ((size_t)2));
}}
}
} else {
}
if (t_157 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_157==((size_t)2))) {
{
(t_168 = (v_actual==((size_t)0)), sl_need(v_self, t_168, v_d, SL_BYTES("scan_tree_if requires a pure visitor")));
}
} else {
if (t_182 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_182==((size_t)4))) {
{
(t_193 = (v_actual==((size_t)0)), sl_need(v_self, t_193, v_d, SL_BYTES("probe_files requires a pure predicate")));
}
} else {
if (t_207 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_207!=((size_t)0))) {
{
(t_222 = (t_218 = sl_merge_effects(v_actual, ((size_t)37)), (t_218==((size_t)37))), sl_need(v_self, t_222, v_d, SL_BYTES("unsupported operation in parallel visitor")));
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
Bytes t_34;
Bytes t_46;
size_t t_54;
size_t t_96;
size_t t_110;
Bytes t_146;
size_t t_158;
Bytes t_169;
size_t t_181;
size_t t_194;
size_t t_220;
Bytes t_257;
size_t t_279;
bool t_320;
Bytes t_344;
size_t t_360;
{
bool v_requested = (sl_wasm_mode(v_self) || sl_index_mode(v_self));
(void)v_requested;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if ((t_34 = sl_tag(v_self, v_d), equal(t_34, SL_BYTES("callback")))) {
{
v_requested = true;
}
} else {
if ((t_46 = sl_tag(v_self, v_d), equal(t_46, SL_BYTES("function")))) {
{
if (t_54 = sl_arity(v_self, v_d), (t_54==((size_t)5))) {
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
sl_note_number(v_self, v_d, (t_96 = sl_number_of(v_self, v_d), sl_merge_effects(t_96, ((size_t)32))));
} else {
}
if (t_110 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_110!=((size_t)0))) {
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
if ((t_146 = sl_tag(v_self, v_d), equal(t_146, SL_BYTES("function")))) {
{
sl_connect_calls(v_self, sl_child(v_self, v_d, (t_158 = sl_arity(v_self, v_d), sub(t_158, ((size_t)1)))));
if (((t_169 = sl_spelling(v_self, v_d, ((size_t)0)), equal(t_169, SL_BYTES("main"))) && (t_181 = sl_arity(v_self, sl_child(v_self, v_d, ((size_t)1))), (t_181>((size_t)0))))) {
sl_note_number(v_self, v_d, (t_194 = sl_number_of(v_self, v_d), sl_merge_effects(t_194, ((size_t)5))));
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
size_t v_remaining = (t_220 = sl_arity(v_self, v_program), add(t_220, ((size_t)1)));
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
if ((t_257 = sl_tag(v_self, v_d), equal(t_257, SL_BYTES("function")))) {
{
size_t v_prev = sl_number_of(v_self, v_d);
(void)v_prev;
size_t v_bits = sl_merge_effects(v_prev, sl_required_effects(v_self, sl_child(v_self, v_d, (t_279 = sl_arity(v_self, v_d), sub(t_279, ((size_t)1))))));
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
(t_320 = (!v_changed), sl_need(v_self, t_320, v_program, SL_BYTES("effect inference did not converge")));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if ((t_344 = sl_tag(v_self, v_d), equal(t_344, SL_BYTES("function")))) {
{
sl_enforce_effects(v_self, v_d);
sl_check_providers(v_self, sl_child(v_self, v_d, (t_360 = sl_arity(v_self, v_d), sub(t_360, ((size_t)1)))));
}
} else {
}
}}
}
} else {
}
}
}
static Bytes sl_c_type(Bytes v_t) {
(void)v_t;
return (equal(v_t, SL_BYTES("usize")) ? SL_BYTES("size_t") : (equal(v_t, SL_BYTES("f64")) ? SL_BYTES("double") : (equal(v_t, SL_BYTES("u8")) ? SL_BYTES("uint8_t") : (equal(v_t, SL_BYTES("Bool")) ? SL_BYTES("bool") : (equal(v_t, SL_BYTES("Unit")) ? SL_BYTES("void") : (sl_vector(v_t) ? SL_BYTES("SlopVec") : (sl_vector_view(v_t) ? SL_BYTES("SlopView") : (equal(v_t, SL_BYTES("mut ByteVec")) ? SL_BYTES("ByteVec *") : (equal(v_t, SL_BYTES("in Parser")) ? SL_BYTES("const Parser *") : (equal(v_t, SL_BYTES("mut Parser")) ? SL_BYTES("Parser *") : (equal(v_t, SL_BYTES("in Compiler")) ? SL_BYTES("const Compiler *") : (equal(v_t, SL_BYTES("mut Compiler")) ? SL_BYTES("Compiler *") : v_t))))))))))));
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
size_t t_170;
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
bool v_left = ((v_i==((size_t)0)) && (((equal(v_k, SL_BYTES("add")) || equal(v_k, SL_BYTES("sub"))) || equal(v_k, SL_BYTES("binary"))) || equal(v_k, SL_BYTES("compare"))));
(void)v_left;
bool v_arg = ((t_57 = add(v_i, ((size_t)1)), (t_57<sl_arity(v_self, v_id))) && (((v_i>((size_t)0)) && (equal(v_k, SL_BYTES("call")) || equal(v_k, SL_BYTES("slice")))) || ((v_i>((size_t)1)) && equal(v_k, SL_BYTES("method")))));
(void)v_arg;
bool v_bound = (((v_i==((size_t)1)) && equal(v_k, SL_BYTES("range_loop"))) && sl_needs_steps(v_self, sl_child(v_self, v_id, ((size_t)2))));
(void)v_bound;
Bytes v_t = sl_tag(v_self, sl_child(v_self, v_id, v_i));
(void)v_t;
return ((((((((((v_left || v_arg) || v_bound) && !equal(v_t, SL_BYTES("variable"))) && !equal(v_t, SL_BYTES("borrow_mut"))) && (!equal(v_t, SL_BYTES("length")) || sl_vector(sl_type_of(v_self, (t_170 = sl_child(v_self, v_id, v_i), sl_child(v_self, t_170, ((size_t)0))))))) && !equal(v_t, SL_BYTES("number"))) && !equal(v_t, SL_BYTES("real"))) && !equal(v_t, SL_BYTES("string"))) && !equal(v_t, SL_BYTES("yes"))) && !equal(v_t, SL_BYTES("no")));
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
Bytes t_39;
{
size_t v_n = sl_child(v_self, v_id, v_i);
(void)v_n;
Bytes v_k = sl_tag(v_self, v_n);
(void)v_k;
Bytes v_t = sl_type_of(v_self, v_n);
(void)v_t;
if ((((v_i==((size_t)0)) && (t_39 = sl_tag(v_self, v_id), equal(t_39, SL_BYTES("method")))) && equal(v_k, SL_BYTES("field")))) {
sl_write(v_self, SL_BYTES("&"));
} else {
}
if (((equal(v_k, SL_BYTES("NAME")) || equal(v_k, SL_BYTES("CMP"))) || equal(v_k, SL_BYTES("type_apply")))) {
{
Bytes v_spelling = sl_text(v_self, v_n);
(void)v_spelling;
sl_write(v_self, v_spelling);
}
} else {
if ((equal(v_t, SL_BYTES("")) || equal(v_t, SL_BYTES("Unit")))) {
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
Bytes t_138;
Bytes t_150;
size_t t_207;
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
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
size_t v_first = (equal(v_k, SL_BYTES("block")) ? ((size_t)0) : (equal(v_k, SL_BYTES("range_loop")) ? ((size_t)3) : (equal(v_k, SL_BYTES("loop")) ? ((size_t)2) : ((size_t)1))));
(void)v_first;
sl_sequence(v_self, v_id, v_first, sl_arity(v_self, v_id));
}
} else {
if (equal(v_key, SL_BYTES("\077"))) {
{
size_t v_test = sl_child(v_self, v_id, ((size_t)0));
(void)v_test;
if ((((t_138 = sl_tag(v_self, v_test), equal(t_138, SL_BYTES("compare"))) && (t_150 = sl_type_of(v_self, sl_child(v_self, v_test, ((size_t)0))), !equal(t_150, SL_BYTES("Bytes")))) && (!sl_needs_steps(v_self, v_test)))) {
sl_operand(v_self, v_id, ((size_t)0));
} else {
sl_render(v_self, v_id, SL_BYTES("($0)"));
}
}
} else {
if (equal(v_key, SL_BYTES("T"))) {
{
sl_write_type(v_self, sl_type_of(v_self, v_id));
}
} else {
if (equal(v_key, SL_BYTES("i"))) {
sl_temp(v_self, v_id);
} else {
sl_operand(v_self, v_id, (t_207 = sl_widen(at(v_fmt, v_i)), sub(t_207, ((size_t)48))));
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
static Bytes sl_operation(const Compiler * v_self, size_t v_id, Bytes v_k) {
(void)v_self;
(void)v_id;
(void)v_k;
Bytes t_55;
Bytes v_op = sl_text(v_self, sl_child(v_self, v_id, ((size_t)1)));
(void)v_op;
return (equal(v_k, SL_BYTES("binary")) ? (equal(v_op, SL_BYTES("*")) ? SL_BYTES("sl_mul($0, $2)") : (equal(v_op, SL_BYTES("/")) ? SL_BYTES("sl_div($0, $2)") : SL_BYTES("sl_rem($0, $2)"))) : ((t_55 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), !equal(t_55, SL_BYTES("Bytes"))) ? SL_BYTES("($0$1$2)") : (equal(v_op, SL_BYTES("==")) ? SL_BYTES("equal($0, $2)") : SL_BYTES("!equal($0, $2)"))));
}
static bool sl_real_op(Bytes v_k) {
(void)v_k;
return (((equal(v_k, SL_BYTES("add")) || equal(v_k, SL_BYTES("sub"))) || equal(v_k, SL_BYTES("binary"))) || equal(v_k, SL_BYTES("minus")));
}
static Bytes sl_real_expr(const Compiler * v_self, size_t v_id, Bytes v_k) {
(void)v_self;
(void)v_id;
(void)v_k;
Bytes t_41;
return (equal(v_k, SL_BYTES("add")) ? SL_BYTES("(($0)+($1))") : (equal(v_k, SL_BYTES("sub")) ? SL_BYTES("(($0)-($1))") : (equal(v_k, SL_BYTES("minus")) ? SL_BYTES("(-($0))") : ((t_41 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_41, SL_BYTES("*"))) ? SL_BYTES("(($0)*($2))") : SL_BYTES("slop_real_div($0, $2)")))));
}
static void sl_write_expr(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_75;
Bytes t_184;
Bytes t_207;
Bytes t_237;
Bytes t_269;
Bytes t_338;
size_t t_359;
size_t t_425;
size_t t_456;
Bytes t_471;
{
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
if ((equal(v_k, SL_BYTES("number")) || equal(v_k, SL_BYTES("string")))) {
{
Bytes v_literal = sl_text(v_self, sl_child(v_self, v_id, ((size_t)0)));
(void)v_literal;
if (equal(v_k, SL_BYTES("number"))) {
sl_decimal(v_self, v_literal);
} else {
sl_quoted_text(v_self, v_literal);
}
}
} else {
if (equal(v_k, SL_BYTES("real"))) {
sl_write_real(v_self, v_id);
} else {
if ((equal(v_k, SL_BYTES("call")) && (t_75 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_75, SL_BYTES("move"))))) {
sl_render(v_self, v_id, (sl_vector(sl_type_of(v_self, v_id)) ? SL_BYTES("slop_vec_take(&$1)") : SL_BYTES("slop_move_vec(&$1)")));
} else {
if ((equal(v_k, SL_BYTES("borrow_mut")) && ((!sl_compiler_mode(v_self)) || sl_vector(sl_type_of(v_self, v_id))))) {
sl_write_place(v_self, v_id);
} else {
if (equal(v_k, SL_BYTES("method"))) {
sl_emit_method(v_self, v_id);
} else {
if (equal(v_k, SL_BYTES("slot_index"))) {
sl_render(v_self, v_id, SL_BYTES("SL_VEC_AT($T, $0, ($1))"));
} else {
if ((equal(v_k, SL_BYTES("index")) && (sl_vector(sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0)))) || sl_vector_view(sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))))))) {
sl_emit_vector_read(v_self, v_id);
} else {
if ((equal(v_k, SL_BYTES("call")) && (t_184 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_184, SL_BYTES("vector_new"))))) {
sl_write(v_self, SL_BYTES("((SlopVec){0})"));
} else {
if ((equal(v_k, SL_BYTES("call")) && (t_207 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_207, SL_BYTES("result_case"))))) {
sl_emit_constructor(v_self, v_id);
} else {
if (((equal(v_k, SL_BYTES("call")) || equal(v_k, SL_BYTES("variable"))) && (t_237 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_237, SL_BYTES("generic_case"))))) {
sl_emit_generic_case(v_self, v_id);
} else {
if ((equal(v_k, SL_BYTES("call")) && sl_parallel_fold(sl_spelling(v_self, v_id, ((size_t)0))))) {
sl_emit_fold(v_self, v_id);
} else {
if (((t_269 = sl_type_of(v_self, v_id), equal(t_269, SL_BYTES("f64"))) && sl_real_op(v_k))) {
sl_render(v_self, v_id, sl_real_expr(v_self, v_id, v_k));
} else {
{
Bytes v_fmt = ((equal(v_k, SL_BYTES("compare")) || equal(v_k, SL_BYTES("binary"))) ? sl_operation(v_self, v_id, v_k) : (equal(v_k, SL_BYTES("yes")) ? SL_BYTES("true") : (equal(v_k, SL_BYTES("no")) ? SL_BYTES("false") : ((equal(v_k, SL_BYTES("variable")) && (t_338 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_338, SL_BYTES("constructor")))) ? SL_BYTES("sl_$0()") : ((equal(v_k, SL_BYTES("variable")) && (t_359 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), (t_359!=((size_t)0)))) ? SL_BYTES("sl_$0") : ((equal(v_k, SL_BYTES("variable")) || equal(v_k, SL_BYTES("borrow_mut"))) ? SL_BYTES("v_$0") : (((equal(v_k, SL_BYTES("length")) || equal(v_k, SL_BYTES("field"))) || equal(v_k, SL_BYTES("project"))) ? sl_field_format(v_self, v_id, equal(v_k, SL_BYTES("project"))) : (equal(v_k, SL_BYTES("index")) ? ((t_425 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), (t_425==((size_t)1))) ? SL_BYTES("SL_AT_PROVEN(v_$0, $1)") : SL_BYTES("at(v_$0, $1)")) : (equal(v_k, SL_BYTES("slice")) ? SL_BYTES("slice(v_$0, $1, $2)") : (((equal(v_k, SL_BYTES("call")) && (t_456 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), (t_456!=((size_t)0)))) && (t_471 = sl_tag(v_self, sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0)))), equal(t_471, SL_BYTES("callback")))) ? SL_BYTES("v_$0($*)") : (equal(v_k, SL_BYTES("call")) ? SL_BYTES("sl_$0($*)") : (equal(v_k, SL_BYTES("branch")) ? SL_BYTES("($0 \077 $1 : $2)") : (equal(v_k, SL_BYTES("negate")) ? SL_BYTES("(!$0)") : (equal(v_k, SL_BYTES("both")) ? SL_BYTES("($0 && $1)") : (equal(v_k, SL_BYTES("either")) ? SL_BYTES("($0 || $1)") : (equal(v_k, SL_BYTES("add")) ? (sl_proven_next(v_self, v_id) ? SL_BYTES("SL_NEXT_PROVEN($0, $1)") : SL_BYTES("add($0, $1)")) : (equal(v_k, SL_BYTES("sub")) ? SL_BYTES("sub($0, $1)") : SL_BYTES(""))))))))))))))))));
(void)v_fmt;
if (equal(v_fmt, SL_BYTES(""))) {
sl_error_at(v_self, v_id, SL_BYTES("cannot emit expression"));
} else {
sl_render(v_self, v_id, v_fmt);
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
static void sl_sequence(Compiler * v_self, size_t v_id, size_t v_first, size_t v_stop) {
(void)v_self;
(void)v_id;
(void)v_first;
(void)v_stop;
Bytes t_15;
Bytes t_25;
Bytes t_33;
{
bool v_call = (t_15 = sl_tag(v_self, v_id), equal(t_15, SL_BYTES("call")));
(void)v_call;
bool v_loop = ((t_25 = sl_tag(v_self, v_id), equal(t_25, SL_BYTES("loop"))) || (t_33 = sl_tag(v_self, v_id), equal(t_33, SL_BYTES("range_loop"))));
(void)v_loop;
size_t v_base = sl_local_count(v_self);
(void)v_base;
if (v_loop) {
sl_push_local(v_self, SL_BYTES(""), SL_BYTES(""), false);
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
size_t t_173;
size_t t_209;
Bytes t_289;
Bytes t_293;
{
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
if (((equal(v_k, SL_BYTES("assign")) || equal(v_k, SL_BYTES("bind"))) || equal(v_k, SL_BYTES("mutable")))) {
sl_prepare(v_self, sl_child(v_self, v_id, ((size_t)1)));
} else {
if ((equal(v_k, SL_BYTES("branch")) || equal(v_k, SL_BYTES("match")))) {
sl_prepare(v_self, sl_child(v_self, v_id, ((size_t)0)));
} else {
if (equal(v_k, SL_BYTES("range_loop"))) {
{
sl_prepare_operand(v_self, v_id, ((size_t)1));
sl_prepare_operand(v_self, v_id, ((size_t)2));
}
} else {
}
}
}
if (equal(v_k, SL_BYTES("match"))) {
sl_emit_match(v_self, v_id, SL_BYTES("Unit"));
} else {
if ((equal(v_k, SL_BYTES("block")) || equal(v_k, SL_BYTES("scratch")))) {
sl_emit_scoped_block(v_self, v_id);
} else {
if (equal(v_k, SL_BYTES("branch"))) {
sl_render(v_self, v_id, SL_BYTES("if $\077 {\n$1} else {\n$2}\n"));
} else {
if ((equal(v_k, SL_BYTES("range_loop")) || equal(v_k, SL_BYTES("loop")))) {
sl_emit_loop(v_self, v_id, equal(v_k, SL_BYTES("range_loop")));
} else {
if ((equal(v_k, SL_BYTES("continue")) || equal(v_k, SL_BYTES("break")))) {
{
sl_drop_to(v_self, ((size_t)0), true);
(t_173 = sl_number_of(v_self, v_id), sl_render(v_self, t_173, (equal(v_k, SL_BYTES("continue")) ? SL_BYTES("goto next_$i;\n") : SL_BYTES("goto done_$i;\n"))));
}
} else {
if (equal(v_k, SL_BYTES("return"))) {
{
Bytes v_result = sl_type_of(v_self, v_id);
(void)v_result;
sl_write(v_self, SL_BYTES("{\n"));
(t_209 = sl_child(v_self, v_id, ((size_t)0)), sl_function_body(v_self, t_209, v_result));
if (equal(v_result, SL_BYTES("Unit"))) {
{
sl_drop_to(v_self, ((size_t)0), false);
sl_write(v_self, SL_BYTES("goto slop_exit;\n"));
}
} else {
}
sl_write(v_self, SL_BYTES("}\n"));
}
} else {
if (equal(v_k, SL_BYTES("assign"))) {
sl_render(v_self, v_id, SL_BYTES("v_$0 = $1;\n"));
} else {
if (equal(v_k, SL_BYTES("store"))) {
sl_emit_store(v_self, v_id);
} else {
if ((equal(v_k, SL_BYTES("bind")) || equal(v_k, SL_BYTES("mutable")))) {
{
sl_render(v_self, v_id, SL_BYTES("$T v_$0 = $1;\n"));
if (sl_owner(sl_type_of(v_self, v_id))) {
(t_289 = sl_spelling(v_self, v_id, ((size_t)0)), t_293 = sl_type_of(v_self, v_id), sl_push_local(v_self, t_289, t_293, false));
} else {
}
if (((!sl_compiler_mode(v_self)) || sl_hosted(v_self))) {
sl_render(v_self, v_id, SL_BYTES("(void)v_$0;\n"));
} else {
}
}
} else {
if ((equal(v_k, SL_BYTES("try")) || ((equal(v_k, SL_BYTES("call")) || equal(v_k, SL_BYTES("method"))) && sl_needs_steps(v_self, v_id)))) {
sl_prepare(v_self, v_id);
} else {
if ((equal(v_k, SL_BYTES("call")) || equal(v_k, SL_BYTES("method")))) {
{
sl_lower(v_self, v_id, false);
sl_write(v_self, SL_BYTES(";\n"));
}
} else {
if (equal(v_k, SL_BYTES("unit"))) {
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
static void sl_function_body(Compiler * v_self, size_t v_body, Bytes v_result) {
(void)v_self;
(void)v_body;
(void)v_result;
Bytes t_30;
size_t t_42;
Bytes t_78;
Bytes t_101;
size_t t_115;
size_t t_145;
if (equal(v_result, SL_BYTES("Unit"))) {
sl_write_stmt(v_self, v_body);
} else {
{
size_t v_base = sl_local_count(v_self);
(void)v_base;
bool v_block = (t_30 = sl_tag(v_self, v_body), equal(t_30, SL_BYTES("block")));
(void)v_block;
size_t v_last = (v_block ? (t_42 = sl_arity(v_self, v_body), sub(t_42, ((size_t)1))) : ((size_t)0));
(void)v_last;
if (v_block) {
sl_sequence(v_self, v_body, ((size_t)0), v_last);
} else {
}
size_t v_tail = (v_block ? sl_child(v_self, v_body, v_last) : v_body);
(void)v_tail;
if ((t_78 = sl_tag(v_self, v_tail), equal(t_78, SL_BYTES("match")))) {
{
sl_prepare(v_self, sl_child(v_self, v_tail, ((size_t)0)));
sl_emit_match(v_self, v_tail, v_result);
}
} else {
if ((t_101 = sl_tag(v_self, v_tail), equal(t_101, SL_BYTES("return")))) {
sl_write_stmt(v_self, v_tail);
} else {
{
sl_prepare(v_self, v_tail);
if (t_115 = sl_local_count(v_self), (t_115==((size_t)0))) {
sl_write(v_self, SL_BYTES("return "));
} else {
{
sl_write_type(v_self, v_result);
sl_render(v_self, v_tail, SL_BYTES(" out_$i = "));
}
}
sl_prepared(v_self, v_tail);
sl_write(v_self, SL_BYTES(";\n"));
if (t_145 = sl_local_count(v_self), (t_145>((size_t)0))) {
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
Bytes t_154;
bool t_176;
size_t t_190;
{
if ((!v_prototype)) {
sl_section(v_self, v_id);
} else {
}
size_t v_params = sl_child(v_self, v_id, ((size_t)1));
(void)v_params;
Bytes v_result = sl_text(v_self, sl_child(v_self, v_id, ((size_t)2)));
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
sl_render(v_self, v_id, ((v_count==((size_t)0)) ? SL_BYTES(" sl_$0(void") : SL_BYTES(" sl_$0(")));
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
Bytes v_t = sl_param_type(v_self, v_g);
(void)v_t;
bool v_slot = ((!v_compiler) && (t_154 = sl_tag(v_self, v_g), equal(t_154, SL_BYTES("exclusive"))));
(void)v_slot;
if (v_slot) {
(t_176 = (sl_owner(v_t) || sl_shareable(v_self, v_t, sl_type_id(v_self, v_t))), sl_need(v_self, t_176, v_g, SL_BYTES("mutable slot contains a shared resource")));
} else {
}
{
size_t v_j = ((size_t)0);
size_t stop = (t_190 = sl_arity(v_self, v_g), sub(t_190, ((size_t)1)));
for (; v_j < stop; ++v_j) {
Bytes v_arg = sl_text(v_self, sl_child(v_self, v_g, v_j));
(void)v_arg;
if ((equal(v_t, SL_BYTES("mut Parser")) && ((!v_host) || (!sl_cursor_helper(sl_spelling(v_self, v_id, ((size_t)0))))))) {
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
if (((!v_compiler) && equal(v_result, SL_BYTES("Unit")))) {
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
Bytes t_31;
Bytes t_58;
Bytes t_66;
Bytes t_75;
Bytes t_92;
Bytes t_105;
{
size_t v_file = sl_root(v_self);
(void)v_file;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
size_t v_id = sl_child(v_self, v_file, v_i);
(void)v_id;
if ((t_31 = sl_tag(v_self, v_id), equal(t_31, SL_BYTES("tags")))) {
{
if (((v_prototype && sl_compiler_mode(v_self)) && (v_i==((size_t)0)))) {
sl_emit_variants(v_self, v_id);
} else {
}
}
} else {
if ((((t_58 = sl_tag(v_self, v_id), equal(t_58, SL_BYTES("record"))) || (t_66 = sl_tag(v_self, v_id), equal(t_66, SL_BYTES("type_apply")))) || (t_75 = sl_tag(v_self, v_id), equal(t_75, SL_BYTES("callback"))))) {
} else {
if (((v_prototype && sl_compiler_mode(v_self)) && (t_92 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_92, SL_BYTES("next_token"))))) {
} else {
if (((!v_prototype) && (t_105 = sl_cached(v_self, v_id), !equal(t_105, SL_BYTES(""))))) {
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
Bytes t_50;
Bytes t_105;
size_t t_142;
Bytes t_152;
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
sl_write(v_self, SL_BYTES("#include \"runtime.h\"\n#include \"system.h\"\n"));
if (sl_hosted(v_self)) {
sl_write(v_self, SL_BYTES("static Token sl_next_token(Bytes, size_t);\n"));
} else {
if (v_compiler) {
{
if ((t_50 = sl_result_type(v_self, SL_BYTES("collect_templates")), !equal(t_50, SL_BYTES("")))) {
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
if ((t_105 = sl_tag(v_self, v_d), equal(t_105, SL_BYTES("callback")))) {
sl_emit_callback(v_self, v_d);
} else {
}
}}
sl_functions(v_self, true);
if ((!v_compiler)) {
sl_emit_visitors(v_self, v_file);
} else {
}
sl_functions(v_self, false);
if (v_compiler) {
sl_write(v_self, SL_BYTES("#include \"compile_driver.c\"\n"));
} else {
{
bool v_input = (t_142 = sl_arg_count(v_self, SL_BYTES("main")), (t_142==((size_t)1)));
(void)v_input;
bool v_unit = (t_152 = sl_result_type(v_self, SL_BYTES("main")), equal(t_152, SL_BYTES("Unit")));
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
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
if ((equal(v_k, SL_BYTES("break")) || equal(v_k, SL_BYTES("continue")))) {
{
(t_33 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_33, v_id, SL_BYTES("loop jumps are unavailable in compiler mode")));
(t_45 = (v_loop_id!=((size_t)0)), sl_need(v_self, t_45, v_id, SL_BYTES("jump outside loop")));
sl_note_number(v_self, v_id, v_loop_id);
size_t v_flags = sl_number_of(v_self, v_loop_id);
(void)v_flags;
size_t v_bit = (equal(v_k, SL_BYTES("break")) ? ((size_t)1) : ((size_t)2));
(void)v_bit;
if (t_85 = (t_82 = sl_div(v_flags, v_bit), sl_rem(t_82, ((size_t)2))), (t_85==((size_t)0))) {
sl_note_number(v_self, v_loop_id, add(v_flags, v_bit));
} else {
}
}
} else {
{
if (equal(v_k, SL_BYTES("try"))) {
{
(t_111 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_111, v_id, SL_BYTES("\077 is unavailable in compiler mode")));
sl_note_number(v_self, v_id, v_fn_id);
}
} else {
if (equal(v_k, SL_BYTES("return"))) {
{
(t_133 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_133, v_id, SL_BYTES("early return is unavailable in compiler mode")));
sl_note(v_self, v_id, sl_spelling(v_self, v_fn_id, ((size_t)2)));
}
} else {
}
}
if (equal(v_k, SL_BYTES("range_loop"))) {
sl_mark_successors(v_self, v_id);
} else {
}
size_t v_nested = ((equal(v_k, SL_BYTES("range_loop")) || equal(v_k, SL_BYTES("loop"))) ? v_id : v_loop_id);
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
Bytes t_24;
return ((t_12 = sl_arity(v_self, v_d), (t_12>((size_t)1))) && (t_24 = sl_tag(v_self, sl_child(v_self, v_d, ((size_t)1))), equal(t_24, SL_BYTES("generics"))));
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
Bytes t_27;
Bytes t_37;
size_t v_found = ((size_t)0);
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = sl_generic_count(v_self);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_generic_at(v_self, v_i);
(void)v_d;
if (((t_27 = sl_tag(v_self, v_d), !equal(t_27, SL_BYTES("function"))) && (t_37 = sl_spelling(v_self, v_d, ((size_t)0)), equal(t_37, v_name)))) {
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
Bytes t_19;
Bytes t_40;
size_t t_37;
size_t v_found = ((size_t)0);
(void)v_found;
if ((t_19 = sl_tag(v_self, v_d), equal(t_19, SL_BYTES("tags")))) {
{
{
size_t v_i = ((size_t)2);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
if ((t_40 = (t_37 = sl_child(v_self, v_d, v_i), sl_spelling(v_self, t_37, ((size_t)0))), equal(t_40, v_name))) {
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
Bytes t_27;
size_t t_37;
Bytes t_46;
Bytes t_54;
Bytes t_65;
size_t v_found = ((size_t)0);
(void)v_found;
{
size_t v_i = ((size_t)0);
size_t stop = sl_generic_count(v_self);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_generic_at(v_self, v_i);
(void)v_d;
if ((((t_27 = sl_tag(v_self, v_d), equal(t_27, SL_BYTES("tags"))) && (t_37 = sl_generic_variant(v_self, v_d, v_name), (t_37!=((size_t)0)))) || (((t_46 = sl_tag(v_self, v_d), equal(t_46, SL_BYTES("function"))) || (t_54 = sl_tag(v_self, v_d), equal(t_54, SL_BYTES("record")))) && (t_65 = sl_spelling(v_self, v_d, ((size_t)0)), equal(t_65, v_name))))) {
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
Bytes t_18;
bool t_66;
size_t t_62;
bool t_81;
bool t_94;
bool t_109;
bool t_129;
Bytes t_124;
bool t_162;
size_t t_139;
size_t t_183;
bool t_192;
bool t_265;
size_t t_234;
size_t t_259;
{
if ((t_18 = sl_tag(v_self, v_n), equal(t_18, SL_BYTES("type_apply")))) {
{
Bytes v_name = sl_spelling(v_self, v_n, ((size_t)0));
(void)v_name;
size_t v_target = sl_template_type(v_self, v_name);
(void)v_target;
bool v_result = equal(v_name, SL_BYTES("Result"));
(void)v_result;
bool v_builtin = (v_result || equal(v_name, SL_BYTES("Vec")));
(void)v_builtin;
(t_66 = (t_62 = sl_formal(v_self, v_d, v_name), (t_62==((size_t)0))), sl_need(v_self, t_66, v_n, SL_BYTES("cannot apply a type parameter")));
(t_81 = (v_builtin || (v_target!=((size_t)0))), sl_need(v_self, t_81, v_n, SL_BYTES("expected a generic type")));
(t_94 = ((!v_result) || (!sl_compiler_mode(v_self))), sl_need(v_self, t_94, v_n, SL_BYTES("Result is unavailable in compiler mode")));
(t_109 = (!equal(v_name, SL_BYTES("Vec")) || v_storage), sl_need(v_self, t_109, v_n, SL_BYTES("Vec requires an owner result or a loan")));
(t_129 = ((v_callback || v_builtin) || (t_124 = sl_tag(v_self, v_target), !equal(t_124, SL_BYTES("callback")))), sl_need(v_self, t_129, v_n, SL_BYTES("callback type requires a parameter")));
(t_162 = (t_139 = sl_arity(v_self, v_n), (t_139==add(((size_t)1), (v_result ? ((size_t)2) : (v_builtin ? ((size_t)1) : sl_arity(v_self, sl_child(v_self, v_target, ((size_t)1)))))))), sl_need(v_self, t_162, v_n, SL_BYTES("wrong number of type arguments")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_n);
for (; v_i < stop; ++v_i) {
(t_183 = sl_child(v_self, v_n, v_i), t_192 = (v_result && (v_i==((size_t)1))), sl_validate_pattern(v_self, v_d, t_183, t_192, false, ((v_result && (v_i==((size_t)1))) && v_storage)));
}}
}
} else {
{
Bytes v_name = sl_text(v_self, v_n);
(void)v_name;
if ((sl_wasm_mode(v_self) && sl_host_type(v_name))) {
sl_unavailable(v_self, v_n);
} else {
}
(t_265 = ((((t_234 = sl_formal(v_self, v_d, v_name), (t_234!=((size_t)0))) || (v_unit && equal(v_name, SL_BYTES("Unit")))) || sl_value_type(v_self, v_name)) || (v_callback && (t_259 = sl_callback_id(v_self, v_name), (t_259!=((size_t)0))))), sl_need(v_self, t_265, v_n, SL_BYTES("unknown or unsupported generic type")));
}
}
}
}
static void sl_validate_template(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
bool t_62;
bool t_112;
Bytes t_106;
bool t_135;
Bytes t_122;
size_t t_130;
bool t_163;
bool t_209;
size_t t_204;
bool t_250;
size_t t_246;
bool t_267;
bool t_286;
size_t t_279;
bool t_341;
size_t t_311;
size_t t_319;
Bytes t_331;
size_t t_350;
size_t t_410;
bool t_427;
bool t_459;
bool t_475;
Bytes t_471;
size_t t_484;
bool t_501;
size_t t_498;
bool t_548;
Bytes t_526;
size_t t_561;
size_t t_571;
size_t t_603;
size_t t_638;
size_t t_652;
bool t_724;
Bytes t_711;
size_t t_719;
bool t_754;
bool t_786;
size_t t_764;
Bytes t_772;
size_t t_781;
bool t_810;
Bytes t_797;
size_t t_805;
bool t_836;
Bytes t_832;
size_t t_829;
size_t t_846;
size_t t_859;
{
Bytes v_name = sl_spelling(v_self, v_d, ((size_t)0));
(void)v_name;
Bytes v_k = sl_tag(v_self, v_d);
(void)v_k;
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
(t_62 = (((equal(v_k, SL_BYTES("tags")) || equal(v_k, SL_BYTES("record"))) || equal(v_k, SL_BYTES("function"))) || (equal(v_k, SL_BYTES("callback")) && (!sl_compiler_mode(v_self)))), sl_need(v_self, t_62, v_d, SL_BYTES("unsupported generic declaration")));
(t_112 = ((((sl_nominal_name(v_self, v_name) && (!sl_parallel_fold(v_name))) && !equal(v_name, SL_BYTES("move"))) && !equal(v_name, SL_BYTES("main"))) && (equal(v_k, SL_BYTES("function")) || (t_106 = sl_original(v_self, sl_child(v_self, v_d, ((size_t)0))), !equal(t_106, SL_BYTES("Result"))))), sl_need(v_self, t_112, v_d, SL_BYTES("reserved generic name")));
(t_135 = ((t_122 = sl_result_type(v_self, v_name), equal(t_122, SL_BYTES(""))) && (t_130 = sl_type_id(v_self, v_name), (t_130==((size_t)0)))), sl_need(v_self, t_135, v_d, SL_BYTES("duplicate generic name")));
if (sl_compiler_mode(v_self)) {
(t_163 = ((!equal(v_name, SL_BYTES("compile")) && !equal(v_name, SL_BYTES("parse"))) && !equal(v_name, SL_BYTES("next_token"))), sl_need(v_self, t_163, v_d, SL_BYTES("generic entry point")));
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
(t_209 = (!equal(v_name, sl_spelling(v_self, v_other, ((size_t)0))) && (t_204 = sl_generic_variant(v_self, v_other, v_name), (t_204==((size_t)0)))), sl_need(v_self, t_209, v_d, SL_BYTES("duplicate generic name")));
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
(t_250 = (t_246 = sl_arity(v_self, v_p), (t_246==((size_t)1))), sl_need(v_self, t_250, v_p, SL_BYTES("generic constraints are unavailable")));
(t_267 = (sl_nominal_name(v_self, v_key) && !equal(v_key, SL_BYTES("Result"))), sl_need(v_self, t_267, v_p, SL_BYTES("reserved type parameter")));
(t_286 = (t_279 = sl_formal(v_self, v_d, v_key), (t_279==SL_NEXT_PROVEN(v_i, ((size_t)1)))), sl_need(v_self, t_286, v_p, SL_BYTES("duplicate type parameter")));
}}
if (equal(v_k, SL_BYTES("function"))) {
{
size_t v_groups = sl_child(v_self, v_d, ((size_t)2));
(void)v_groups;
(t_341 = ((t_311 = sl_arity(v_self, v_d), (t_311==((size_t)5))) || (((t_319 = sl_arity(v_self, v_d), (t_319==((size_t)6))) && (t_331 = sl_tag(v_self, sl_child(v_self, v_d, ((size_t)4))), equal(t_331, SL_BYTES("effects")))) && (!sl_compiler_mode(v_self)))), sl_need(v_self, t_341, v_d, SL_BYTES("unsupported generic function declaration")));
if (t_350 = sl_arity(v_self, v_d), (t_350==((size_t)6))) {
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
Bytes v_mode = sl_tag(v_self, v_g);
(void)v_mode;
size_t v_ref = sl_child(v_self, v_g, (t_410 = sl_arity(v_self, v_g), sub(t_410, ((size_t)1))));
(void)v_ref;
(t_427 = equal(v_mode, SL_BYTES("values")), sl_validate_pattern(v_self, v_d, v_ref, false, t_427, (equal(v_mode, SL_BYTES("shared")) || equal(v_mode, SL_BYTES("exclusive")))));
if ((equal(v_mode, SL_BYTES("exclusive")) && (!sl_compiler_mode(v_self)))) {
{
(t_459 = (!sl_resource(sl_text(v_self, v_ref))), sl_need(v_self, t_459, v_ref, SL_BYTES("unsupported writable parameter type")));
(t_475 = (t_471 = sl_spelling(v_self, v_d, ((size_t)3)), equal(t_471, SL_BYTES("Unit"))), sl_need(v_self, t_475, v_g, SL_BYTES("a writable parameter requires a Unit result")));
if (t_484 = sl_arity(v_self, v_d), (t_484==((size_t)6))) {
(t_501 = (t_498 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)4))), sl_has_effect(t_498, ((size_t)32))), sl_need(v_self, t_501, v_g, SL_BYTES("missing effect state")));
} else {
}
}
} else {
(t_548 = ((equal(v_mode, SL_BYTES("values")) || (equal(v_mode, SL_BYTES("borrowed")) && (t_526 = sl_text(v_self, v_ref), equal(t_526, SL_BYTES("u8"))))) || ((equal(v_mode, SL_BYTES("shared")) && sl_vector_application(v_self, v_ref)) && (!sl_compiler_mode(v_self)))), sl_need(v_self, t_548, v_g, SL_BYTES("unsupported parameter type or mode")));
}
{
size_t v_j = ((size_t)0);
size_t stop = (t_561 = sl_arity(v_self, v_g), sub(t_561, ((size_t)1)));
for (; v_j < stop; ++v_j) {
(t_571 = sl_child(v_self, v_g, v_j), sl_bind(v_self, t_571, SL_BYTES("_"), false, ((v_i==((size_t)0)) && (v_j==((size_t)0)))));
}}
}}
sl_rewind_locals(v_self, v_base);
(t_603 = sl_child(v_self, v_d, ((size_t)3)), sl_validate_pattern(v_self, v_d, t_603, true, false, true));
}
} else {
if (equal(v_k, SL_BYTES("callback"))) {
{
size_t v_args = sl_child(v_self, v_d, ((size_t)2));
(void)v_args;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_args);
for (; v_i < stop; ++v_i) {
(t_638 = sl_child(v_self, v_args, v_i), sl_validate_pattern(v_self, v_d, t_638, false, false, false));
}}
(t_652 = sl_child(v_self, v_d, ((size_t)3)), sl_validate_pattern(v_self, v_d, t_652, true, false, false));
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
if (equal(v_k, SL_BYTES("tags"))) {
{
(t_724 = ((t_711 = sl_tag(v_self, v_item), equal(t_711, SL_BYTES("variant"))) && (t_719 = sl_arity(v_self, v_item), (t_719<=((size_t)2)))), sl_need(v_self, t_724, v_item, SL_BYTES("expected a variant with at most one payload")));
(t_754 = (((sl_nominal_name(v_self, v_key) && (!sl_parallel_fold(v_key))) && !equal(v_key, SL_BYTES("move"))) && !equal(v_key, SL_BYTES("main"))), sl_need(v_self, t_754, v_item, SL_BYTES("reserved constructor")));
(t_786 = (((t_764 = sl_callable_template(v_self, v_key), (t_764==v_d)) && (t_772 = sl_result_type(v_self, v_key), equal(t_772, SL_BYTES("")))) && (t_781 = sl_type_id(v_self, v_key), (t_781==((size_t)0)))), sl_need(v_self, t_786, v_item, SL_BYTES("duplicate constructor")));
}
} else {
(t_810 = ((t_797 = sl_tag(v_self, v_item), equal(t_797, SL_BYTES("field_decl"))) && (t_805 = sl_arity(v_self, v_item), (t_805==((size_t)2)))), sl_need(v_self, t_810, v_item, SL_BYTES("expected a plain record field")));
}
{
size_t v_j = ((size_t)2);
size_t stop = v_i;
for (; v_j < stop; ++v_j) {
(t_836 = (t_832 = (t_829 = sl_child(v_self, v_d, v_j), sl_spelling(v_self, t_829, ((size_t)0))), !equal(t_832, v_key)), sl_need(v_self, t_836, v_item, SL_BYTES("duplicate generic member")));
}}
if (t_846 = sl_arity(v_self, v_item), (t_846==((size_t)2))) {
(t_859 = sl_child(v_self, v_item, ((size_t)1)), sl_validate_pattern(v_self, v_d, t_859, false, false, false));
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
{
size_t v_i = ((size_t)0);
size_t stop = sl_generic_count(v_self);
for (; v_i < stop; ++v_i) {
sl_validate_template(v_self, sl_generic_at(v_self, v_i));
}}
sl_validate_layouts(v_self);
}
}
static void sl_bind_type(Compiler * v_self, size_t v_site, size_t v_i, Bytes v_t, size_t v_source) {
(void)v_self;
(void)v_site;
(void)v_i;
(void)v_t;
(void)v_source;
bool t_51;
ty_Span t_84;
{
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
sl_unavailable(v_self, v_source);
} else {
}
(t_51 = (sl_value_type(v_self, v_t) && ((!sl_compiler_mode(v_self)) || (!equal(v_t, SL_BYTES("Token")) && !equal(v_t, SL_BYTES("Mark"))))), sl_need(v_self, t_51, v_source, SL_BYTES("expected an ordinary value type")));
Bytes v_prior = sl_type_arg(v_self, v_site, v_i);
(void)v_prior;
if ((!equal(v_prior, SL_BYTES("")) && !equal(v_prior, v_t))) {
(t_84 = sl_source_span(v_self, sl_NodeId(v_source)), sl_report(v_self, t_84, SL_BYTES("type_mismatch"), SL_BYTES("conflicting type arguments"), v_prior, v_t, SL_BYTES(""), ((size_t)0)));
} else {
sl_assign_type(v_self, v_site, v_i, v_t);
}
}
}
static void sl_complete_instance(Compiler * v_self, size_t v_site) {
(void)v_self;
(void)v_site;
Bytes t_31;
ty_Span t_42;
Bytes t_60;
size_t t_57;
size_t t_54;
Bytes t_68;
Bytes t_106;
Bytes t_119;
Bytes t_131;
{
size_t v_d = sl_template_of(v_self, v_site);
(void)v_d;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, sl_child(v_self, v_d, ((size_t)1)));
for (; v_i < stop; ++v_i) {
if ((t_31 = sl_type_arg(v_self, v_site, v_i), equal(t_31, SL_BYTES("")))) {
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
if ((t_106 = sl_tag(v_self, v_copy), equal(t_106, SL_BYTES("function")))) {
sl_inspect(v_self, v_copy, true);
} else {
if ((t_119 = sl_tag(v_self, v_copy), equal(t_119, SL_BYTES("record")))) {
sl_record_header(v_self, v_copy);
} else {
if ((t_131 = sl_tag(v_self, v_copy), equal(t_131, SL_BYTES("callback")))) {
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
Bytes t_12;
bool t_45;
size_t t_41;
size_t t_34;
Bytes t_66;
bool t_74;
bool t_88;
size_t t_84;
size_t t_121;
bool t_149;
size_t t_178;
size_t t_204;
{
if ((t_12 = sl_tag(v_self, v_n), equal(t_12, SL_BYTES("type_apply")))) {
{
size_t v_scope = sl_enclosing(v_self, v_n);
(void)v_scope;
if (v_scope!=((size_t)0)) {
(t_45 = (t_41 = (t_34 = sl_template_of(v_self, v_scope), sl_formal(v_self, t_34, sl_spelling(v_self, v_n, ((size_t)0)))), (t_41==((size_t)0))), sl_need(v_self, t_45, v_n, SL_BYTES("cannot apply a type parameter")));
} else {
}
if (sl_vector_application(v_self, v_n)) {
sl_resolve_vector(v_self, v_n);
} else {
if ((t_66 = sl_spelling(v_self, v_n, ((size_t)0)), equal(t_66, SL_BYTES("Result")))) {
{
(t_74 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_74, v_n, SL_BYTES("applied types are unavailable in compiler mode")));
(t_88 = (t_84 = sl_arity(v_self, v_n), (t_84==((size_t)3))), sl_need(v_self, t_88, v_n, SL_BYTES("expected Result[T,E]")));
{
size_t v_i = ((size_t)1);
size_t stop = ((size_t)3);
for (; v_i < stop; ++v_i) {
sl_concrete_type(v_self, sl_child(v_self, v_n, v_i));
}}
size_t v_before = sl_arity(v_self, sl_root(v_self));
(void)v_before;
sl_specialize(v_self, v_n);
if (t_121 = sl_arity(v_self, sl_root(v_self)), (t_121!=v_before)) {
sl_instance_header(v_self, v_n);
} else {
}
}
} else {
{
size_t v_d = sl_template_type(v_self, sl_spelling(v_self, v_n, ((size_t)0)));
(void)v_d;
(t_149 = (v_d!=((size_t)0)), sl_need(v_self, t_149, v_n, SL_BYTES("expected a generic type")));
sl_begin_types(v_self, v_n, v_d);
sl_explicit_types(v_self, v_n, v_n);
sl_complete_instance(v_self, v_n);
sl_rename_node(v_self, v_n, (t_178 = sl_instance(v_self, v_n), sl_spelling(v_self, t_178, ((size_t)0))));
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
size_t v_key = (t_204 = sl_template_of(v_self, v_frame), sl_formal(v_self, t_204, sl_text(v_self, v_n)));
(void)v_key;
if (v_key!=((size_t)0)) {
sl_rename_node(v_self, v_n, sl_type_arg(v_self, v_frame, sub(v_key, ((size_t)1))));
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
Bytes t_69;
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
(t_65 = sub(v_i, ((size_t)1)), t_69 = sl_text(v_self, v_arg), sl_bind_type(v_self, v_site, t_65, t_69, v_arg));
}}
}
}
static void sl_prepare_header(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
size_t t_66;
Bytes t_101;
Bytes t_109;
size_t t_118;
{
Bytes v_k = sl_tag(v_self, v_d);
(void)v_k;
if ((equal(v_k, SL_BYTES("function")) || equal(v_k, SL_BYTES("callback")))) {
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
(void)v_params;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_params, v_i);
(void)v_g;
sl_concrete_type(v_self, (equal(v_k, SL_BYTES("callback")) ? v_g : sl_child(v_self, v_g, (t_66 = sl_arity(v_self, v_g), sub(t_66, ((size_t)1))))));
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
if ((((t_101 = sl_tag(v_self, v_item), equal(t_101, SL_BYTES("field_decl"))) || (t_109 = sl_tag(v_self, v_item), equal(t_109, SL_BYTES("variant")))) && (t_118 = sl_arity(v_self, v_item), (t_118==((size_t)2))))) {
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
Bytes t_15;
size_t t_40;
size_t t_76;
size_t t_69;
bool v_ready = true;
(void)v_ready;
if ((t_15 = sl_tag(v_self, v_n), equal(t_15, SL_BYTES("type_apply")))) {
{
size_t v_d = sl_template_type(v_self, sl_spelling(v_self, v_n, ((size_t)0)));
(void)v_d;
v_ready = ((v_d==((size_t)0)) || (t_40 = sl_number_of(v_self, v_d), (t_40!=((size_t)0))));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_n);
for (; v_i < stop; ++v_i) {
if ((v_ready && ((v_d==((size_t)0)) || (t_76 = sl_number_of(v_self, (t_69 = sl_child(v_self, v_d, ((size_t)1)), sl_child(v_self, t_69, sub(v_i, ((size_t)1))))), (t_76!=((size_t)0)))))) {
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
Bytes t_13;
size_t t_55;
size_t t_48;
size_t t_104;
size_t t_98;
{
if ((t_13 = sl_tag(v_self, v_n), equal(t_13, SL_BYTES("type_apply")))) {
{
size_t v_target = sl_template_type(v_self, sl_spelling(v_self, v_n, ((size_t)0)));
(void)v_target;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_n);
for (; v_i < stop; ++v_i) {
if (((v_target==((size_t)0)) || (t_55 = sl_number_of(v_self, (t_48 = sl_child(v_self, v_target, ((size_t)1)), sl_child(v_self, t_48, sub(v_i, ((size_t)1))))), (t_55!=((size_t)0))))) {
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
(t_104 = (t_98 = sl_child(v_self, v_d, ((size_t)1)), sl_child(v_self, t_98, sub(v_key, ((size_t)1)))), sl_note_number(v_self, t_104, ((size_t)1)));
} else {
}
}
}
}
}
static void sl_validate_layouts(Compiler * v_self) {
(void)v_self;
size_t t_40;
Bytes t_51;
Bytes t_59;
size_t t_83;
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
if (((t_51 = sl_tag(v_self, v_d), equal(t_51, SL_BYTES("tags"))) || (t_59 = sl_tag(v_self, v_d), equal(t_59, SL_BYTES("record"))))) {
{
{
size_t v_j = ((size_t)2);
size_t stop = sl_arity(v_self, v_d);
for (; v_j < stop; ++v_j) {
size_t v_item = sl_child(v_self, v_d, v_j);
(void)v_item;
if (t_83 = sl_arity(v_self, v_item), (t_83==((size_t)2))) {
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
Bytes t_64;
Bytes t_72;
size_t t_119;
Bytes t_136;
size_t v_found = ((size_t)0);
(void)v_found;
if (sl_starts_with(v_name, ((size_t)0), SL_BYTES("0R"))) {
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
if (((t_64 = sl_tag(v_self, v_d), equal(t_64, SL_BYTES("type_apply"))) && (t_72 = sl_text(v_self, v_d), equal(t_72, v_name)))) {
{
v_found = v_d;
}
} else {
}
require(v_i < before, "loop measure did not decrease");
}
}
} else {
if (sl_starts_with(v_name, ((size_t)0), SL_BYTES("0G"))) {
{
size_t v_i = ((size_t)0);
(void)v_i;
while (((v_i<(v_self->f_instances).len) && (v_found==((size_t)0)))) {
size_t before = (t_119 = (v_self->f_instances).len, sub(t_119, v_i));
size_t v_d = SL_VEC_AT(size_t, v_self->f_instances, (v_i));
(void)v_d;
if ((t_136 = sl_spelling(v_self, v_d, ((size_t)0)), equal(t_136, v_name))) {
{
v_found = v_d;
}
} else {
}
v_i = add(v_i, ((size_t)1));
require((t_119 = (v_self->f_instances).len, sub(t_119, v_i)) < before, "loop measure did not decrease");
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
Bytes t_95;
size_t t_164;
bool v_complete = (v_depth<=((size_t)128));
(void)v_complete;
if (v_complete) {
{
bool v_view = sl_starts_with(v_name, ((size_t)0), SL_BYTES("0W"));
(void)v_view;
size_t v_first = (v_view ? ((size_t)2) : (sl_starts_with(v_name, ((size_t)0), SL_BYTES("0V")) ? ((size_t)4) : (sl_starts_with(v_name, ((size_t)0), SL_BYTES("0L")) ? ((size_t)6) : v_name.len)));
(void)v_first;
if (v_name.len>v_first) {
{
v_complete = ((sl_label_part(v_dst, (v_view ? SL_BYTES("view Vec[") : SL_BYTES("Vec["))) && (t_95 = slice(v_name, v_first, v_name.len), sl_describe_key(v_self, v_dst, t_95, add(v_depth, ((size_t)1))))) && sl_label_part(v_dst, SL_BYTES("]")));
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
bool v_result = sl_starts_with(v_name, ((size_t)0), SL_BYTES("0R"));
(void)v_result;
Bytes v_base = (v_result ? SL_BYTES("Result") : (t_164 = sl_template_of(v_self, v_decl), sl_spelling(v_self, t_164, ((size_t)0))));
(void)v_base;
v_complete = (sl_label_part(v_dst, sl_display_symbol(v_self, v_base)) && sl_label_part(v_dst, SL_BYTES("[")));
size_t v_count = (v_result ? ((size_t)2) : sl_parameter_count(v_self, sl_template_of(v_self, v_decl)));
(void)v_count;
size_t v_i = ((size_t)0);
(void)v_i;
while ((v_complete && (v_i<v_count))) {
size_t before = sub(v_count, v_i);
Bytes v_t = (v_result ? sl_spelling(v_self, v_decl, add(v_i, ((size_t)1))) : sl_type_arg(v_self, v_decl, v_i));
(void)v_t;
v_complete = (((v_i==((size_t)0)) || sl_label_part(v_dst, SL_BYTES(","))) && sl_describe_key(v_self, v_dst, v_t, add(v_depth, ((size_t)1))));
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
if ((((v_name.len>((size_t)2)) && (t_23 = at(v_name, ((size_t)0)), (t_23==((size_t)48)))) && sl_contains(SL_BYTES("GRLVW"), at(v_name, ((size_t)1))))) {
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
sl_err_bytes(SL_BYTES("usage: slopc [--json] [--index] [--compiler | --tree | --spans] < source.slop\n"));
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
bool t_371;
bool t_382;
bool t_396;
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
if ((equal(v_mode, SL_BYTES("")) && ((equal(v_opt, SL_BYTES("--compiler")) || equal(v_opt, SL_BYTES("--tree"))) || equal(v_opt, SL_BYTES("--spans"))))) {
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
if ((v_index && (v_tree || v_spans))) {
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
return (t_371 = equal(v_target, SL_BYTES("wasm32-wasi")), t_382 = (v_json || v_session), t_396 = !equal(v_file, SL_BYTES("")), sl_Settings(v_compiler, t_371, v_index, v_spans, v_tree, t_382, v_session, v_overlay, v_file, v_root_dir, t_396, !equal(v_root_dir, SL_BYTES(""))));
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
SL_VEC_PUSH(Bytes, &v_self->f_arguments, (SL_BYTES("")));
}}
}
}
static Bytes sl_type_arg(const Compiler * v_self, size_t v_site, size_t v_i) {
(void)v_self;
(void)v_site;
(void)v_i;
bool t_25;
size_t t_34;
ty_TypeUse v_binding = sl_type_use(v_self, v_site);
(void)v_binding;
(t_25 = (v_i<sl_parameter_count(v_self, v_binding.f_decl)), sl_ensure(t_25, SL_BYTES("invalid type argument index")));
return SL_VEC_AT(Bytes, v_self->f_arguments, ((t_34 = v_binding.f_first, add(t_34, v_i))));
}
static void sl_assign_type(Compiler * v_self, size_t v_site, size_t v_i, Bytes v_name) {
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
(t_49 = (t_46 = v_binding.f_first, add(t_46, v_i)), SL_VEC_SET(Bytes, &v_self->f_arguments, (t_49), (v_name)));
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
Bytes t_182;
size_t t_185;
size_t t_188;
size_t t_198;
size_t t_195;
size_t t_201;
bool t_204;
bool t_207;
size_t t_216;
size_t t_219;
Bytes t_222;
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
SL_VEC_PUSH(ty_SyntaxNode, &v_self->f_nodes, ((t_182 = v_node.f_kind, t_185 = v_node.f_start, t_188 = v_node.f_end, t_198 = (t_195 = (v_self->f_children).len, sub(t_195, v_start)), t_201 = v_node.f_height, t_204 = v_node.f_exported, t_207 = v_node.f_sealed, t_216 = v_node.f_file, t_219 = v_node.f_target, t_222 = v_node.f_qualified, sl_SyntaxNode(t_182, t_185, t_188, v_start, t_198, t_201, t_204, t_207, SL_BYTES(""), ((size_t)0), ((size_t)0), t_216, t_219, t_222, ((size_t)0), v_scope))));
}}
}
}
static void sl_copy_pattern(Compiler * v_self, size_t v_site, size_t v_n) {
(void)v_self;
(void)v_site;
(void)v_n;
bool t_27;
size_t t_14;
Bytes t_22;
size_t t_45;
{
(t_27 = ((t_14 = sl_template_of(v_self, v_site), (t_14!=((size_t)0))) && (t_22 = sl_tag(v_self, v_n), equal(t_22, SL_BYTES("type_apply")))), sl_ensure(t_27, SL_BYTES("invalid generic type pattern")));
sl_clone_tree(v_self, v_site, v_n, false);
{
size_t value = (t_45 = (v_self->f_nodes).len, sub(t_45, ((size_t)1)));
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
Bytes t_89;
size_t t_85;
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
while (((v_j<v_count) && (t_89 = SL_VEC_AT(Bytes, v_self->f_arguments, ((t_85 = v_candidate.f_first, add(t_85, v_j)))), equal(t_89, SL_VEC_AT(Bytes, v_self->f_arguments, ((t_96 = v_binding.f_first, add(t_96, v_j)))))))) {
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
static void sl_specialize(Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
bool t_34;
Bytes t_23;
Bytes t_43;
bool t_54;
Bytes t_120;
size_t t_135;
{
size_t v_program = sl_root(v_self);
(void)v_program;
size_t v_count = sl_arity(v_self, v_n);
(void)v_count;
(t_34 = ((t_23 = sl_tag(v_self, v_n), equal(t_23, SL_BYTES("type_apply"))) && (v_count>((size_t)1))), sl_ensure(t_34, SL_BYTES("invalid application")));
if ((t_43 = sl_spelling(v_self, v_n, ((size_t)0)), equal(t_43, SL_BYTES("Vec")))) {
{
(t_54 = (v_count==((size_t)2)), sl_ensure(t_54, SL_BYTES("invalid vector application")));
sl_rename_node(v_self, v_n, sl_join_bytes(SL_BYTES("0L0V0W"), sl_spelling(v_self, v_n, ((size_t)1))));
}
} else {
{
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
if ((t_120 = sl_tag(v_self, v_candidate), equal(t_120, SL_BYTES("type_apply")))) {
{
v_ordinal = add(v_ordinal, ((size_t)1));
if (((t_135 = sl_arity(v_self, v_candidate), (t_135==v_count)) && sl_same_application(v_self, v_n, v_candidate))) {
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
Bytes t_61;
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
if ((t_61 = sl_tag(v_self, v_item), equal(t_61, SL_BYTES("use")))) {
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
Bytes t_53;
Bytes t_79;
size_t t_83;
size_t t_87;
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
if ((t_53 = sl_tag(v_self, v_item), !equal(t_53, SL_BYTES("use")))) {
SL_VEC_PUSH(size_t, &v_self->f_stack, (v_item));
} else {
}
}}
}}
size_t v_entry = sl_module_root(v_self, ((size_t)0));
(void)v_entry;
(t_79 = sl_tag(v_self, v_entry), t_83 = sl_source_start(v_self, v_entry), t_87 = sl_source_end(v_self, v_entry), sl_store_node(v_self, t_79, t_83, t_87, (v_self->f_stack).len));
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
Bytes t_211;
Bytes t_233;
size_t t_226;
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
if ((t_211 = sl_tag(v_self, v_item), equal(t_211, SL_BYTES("use")))) {
{
if (((v_i>((size_t)0)) && (t_233 = sl_tag(v_self, (t_226 = v_unit.f_root, sl_child(v_self, t_226, sub(v_i, ((size_t)1))))), !equal(t_233, SL_BYTES("use"))))) {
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
Bytes t_73;
size_t t_140;
Bytes t_156;
size_t t_151;
size_t t_161;
size_t t_174;
Bytes t_183;
size_t t_196;
size_t t_260;
size_t t_272;
size_t t_268;
size_t t_276;
size_t t_289;
size_t t_285;
size_t t_293;
bool t_302;
Bytes t_311;
Bytes t_323;
size_t t_353;
size_t t_350;
size_t t_346;
size_t t_364;
size_t t_360;
size_t v_file = sl_module_of(v_self, v_id);
(void)v_file;
bool v_same = (v_file==sl_module_of(v_prior, v_previous));
(void)v_same;
ty_SyntaxNode v_p = SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_id));
(void)v_p;
ty_SyntaxNode v_q = SL_VEC_AT(ty_SyntaxNode, v_prior->f_nodes, (v_previous));
(void)v_q;
v_same = (((v_same && (t_55 = v_p.f_count, (t_55==v_q.f_count))) && (t_64 = v_p.f_exported, (t_64==v_q.f_exported))) && (t_73 = v_p.f_kind, equal(t_73, v_q.f_kind)));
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
bool v_names = ((t_174 = sl_module_count(v_self), (t_174>((size_t)0))) && (v_signature || (t_183 = v_p.f_kind, !equal(t_183, SL_BYTES("function")))));
(void)v_names;
size_t v_count = (t_196 = sub(v_last, v_first), add(t_196, ((size_t)1)));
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
v_same = ((((((t_260 = v_x.f_count, (t_260==v_y.f_count)) && (t_272 = (t_268 = v_x.f_start, sub(t_268, v_p.f_start)), (t_272==(t_276 = v_y.f_start, sub(t_276, v_q.f_start))))) && (t_289 = (t_285 = v_x.f_end, sub(t_285, v_p.f_start)), (t_289==(t_293 = v_y.f_end, sub(t_293, v_q.f_start))))) && (t_302 = v_x.f_exported, (t_302==v_y.f_exported))) && (t_311 = v_x.f_kind, equal(t_311, v_y.f_kind))) && ((!v_names) || (t_323 = v_x.f_qualified, equal(t_323, v_y.f_qualified))));
{
size_t v_j = ((size_t)0);
size_t stop = v_x.f_count;
for (; v_j < stop; ++v_j) {
v_same = (v_same && (t_353 = (t_350 = SL_VEC_AT(size_t, v_self->f_children, ((t_346 = v_x.f_first, add(t_346, v_j)))), sub(t_350, v_first)), (t_353==(t_364 = SL_VEC_AT(size_t, v_prior->f_children, ((t_360 = v_y.f_first, add(t_360, v_j)))), sub(t_364, v_prev)))));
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
size_t t_171;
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
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
v_same = (equal(v_k, sl_tag(v_prior, v_previous)) && (!equal(v_k, SL_BYTES("use")) || ((t_171 = sl_use_target(v_self, v_id), (t_171==sl_use_target(v_prior, v_previous))) && sl_same_declaration(v_self, v_prior, v_id, v_previous, false))));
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
Bytes t_126;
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
v_same = (t_122 = sl_child(v_prior, v_base, v_i), sl_same_declaration(v_self, v_prior, v_id, t_122, (t_126 = sl_tag(v_self, v_id), equal(t_126, SL_BYTES("function")))));
v_i = add(v_i, ((size_t)1));
require((t_97 = v_self->f_header_count, sub(t_97, v_i)) < before, "loop measure did not decrease");
}
return v_same;
}
static bool sl_needs_binding_pass(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_13;
size_t t_39;
Bytes t_51;
size_t t_64;
Bytes t_74;
Bytes t_97;
Bytes t_111;
Bytes t_119;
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
if ((t_51 = sl_tag(v_self, v_j), equal(t_51, SL_BYTES("variable")))) {
{
v_needed = (t_64 = sl_number_of(v_self, sl_child(v_self, v_j, ((size_t)0))), (t_64!=((size_t)0)));
}
} else {
if ((t_74 = sl_tag(v_self, v_j), equal(t_74, SL_BYTES("call")))) {
{
size_t v_name = sl_child(v_self, v_j, ((size_t)0));
(void)v_name;
size_t v_target = sl_number_of(v_self, v_name);
(void)v_target;
v_needed = ((t_97 = sl_type_of(v_self, v_name), !equal(t_97, SL_BYTES(""))) || ((v_target!=((size_t)0)) && ((t_111 = sl_tag(v_self, v_target), !equal(t_111, SL_BYTES("function"))) || (t_119 = sl_text(v_self, v_name), !equal(t_119, sl_spelling(v_self, v_target, ((size_t)0)))))));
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
Bytes t_75;
bool t_112;
size_t t_107;
bool t_163;
size_t t_158;
size_t t_176;
size_t t_187;
size_t t_198;
bool t_249;
size_t t_245;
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
if ((t_75 = sl_tag(v_self, v_id), equal(t_75, SL_BYTES("function")))) {
{
size_t v_previous = sl_child(v_prior, v_base, v_i);
(void)v_previous;
(t_112 = ((v_k<(v_prior->f_definitions).len) && (t_107 = (SL_VEC_AT(ty_Definition, v_prior->f_definitions, (v_k))).f_node, (t_107==v_previous))), sl_ensure(t_112, SL_BYTES("mismatched base definitions")));
ty_Definition v_def = SL_VEC_AT(ty_Definition, v_prior->f_definitions, (v_k));
(void)v_def;
v_k = add(v_k, ((size_t)1));
if ((sl_same_declaration(v_self, v_prior, v_id, v_previous, false) && ((sl_compiler_mode(v_self) && (!v_discovered)) || (!sl_needs_binding_pass(v_prior, v_previous))))) {
{
(t_163 = (t_158 = v_def.f_start, (t_158<v_def.f_end)), sl_ensure(t_163, SL_BYTES("empty definition in checked base")));
SL_VEC_SET(Bytes, &v_self->f_cache, (v_id), ((t_176 = v_def.f_start, slice(v_output, t_176, v_def.f_end))));
{
size_t value = (t_187 = v_self->f_reused, add(t_187, ((size_t)1)));
v_self->f_reused = value;
}
if (sl_compiler_mode(v_self)) {
{
{
size_t v_j = (t_198 = sl_signature_end(v_self, v_id), add(t_198, ((size_t)1)));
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
(t_249 = (t_245 = sl_template_of(v_prior, (SL_VEC_AT(ty_Definition, v_prior->f_definitions, (v_i))).f_node), (t_245!=((size_t)0))), sl_ensure(t_249, SL_BYTES("unmatched base definition")));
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
static void sl_index_declaration(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
{
Bytes v_k = sl_tag(v_self, v_d);
(void)v_k;
bool v_value = equal(v_k, SL_BYTES("function"));
(void)v_value;
if (((((v_value || equal(v_k, SL_BYTES("tags"))) || equal(v_k, SL_BYTES("record"))) || equal(v_k, SL_BYTES("callback"))) || equal(v_k, SL_BYTES("type_apply")))) {
{
WordMap v_table = (v_value ? v_self->f_functions : v_self->f_types);
(void)v_table;
Bytes v_name = (equal(v_k, SL_BYTES("type_apply")) ? sl_text(v_self, v_d) : sl_spelling(v_self, v_d, ((size_t)0)));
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
size_t t_26;
WordMap t_36;
{
SL_VEC_PUSH(ty_Signature, &v_self->f_signatures, ((t_26 = (v_self->f_parameters).len, sl_Signature(v_name, v_result, t_26, ((size_t)0), v_receiver))));
(t_36 = v_self->f_signature_ids, sl_map_put(t_36, v_name, (v_self->f_signatures).len));
}
}
static void sl_parameter(Compiler * v_self, Bytes v_ty) {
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
SL_VEC_PUSH(Bytes, &v_self->f_parameters, (v_ty));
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
static Bytes sl_result_type(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
size_t v_i = sl_find_signature(v_self, v_name);
(void)v_i;
return ((v_i<(v_self->f_signatures).len) ? (SL_VEC_AT(ty_Signature, v_self->f_signatures, (v_i))).f_result : SL_BYTES(""));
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
static Bytes sl_arg_type(const Compiler * v_self, Bytes v_name, size_t v_i) {
(void)v_self;
(void)v_name;
(void)v_i;
bool t_40;
size_t t_54;
size_t v_index = sl_find_signature(v_self, v_name);
(void)v_index;
(t_40 = ((v_index<(v_self->f_signatures).len) && (v_i<(SL_VEC_AT(ty_Signature, v_self->f_signatures, (v_index))).f_count)), sl_ensure(t_40, SL_BYTES("parameter index out of range")));
return SL_VEC_AT(Bytes, v_self->f_parameters, ((t_54 = (SL_VEC_AT(ty_Signature, v_self->f_signatures, (v_index))).f_first, add(t_54, v_i))));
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
static void sl_push_local(Compiler * v_self, Bytes v_name, Bytes v_ty, bool v_can_write) {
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
static Bytes sl_local_type(const Compiler * v_self, Bytes v_name) {
(void)v_self;
(void)v_name;
size_t v_i = sl_find_local(v_self, v_name);
(void)v_i;
return ((v_i>((size_t)0)) ? (SL_VEC_AT(ty_Binding, v_self->f_locals, (sub(v_i, ((size_t)1))))).f_ty : SL_BYTES(""));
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
bool t_28;
Bytes t_23;
Bytes t_37;
{
(t_28 = ((v_owner<(v_self->f_modules).len) && (t_23 = sl_tag(v_self, v_n), equal(t_23, SL_BYTES("NAME")))), sl_ensure(t_28, SL_BYTES("invalid name qualification")));
Bytes v_prefix = (t_37 = sl_number_text(v_owner), sl_join_bytes(t_37, SL_BYTES("_")));
(void)v_prefix;
sl_rename_node(v_self, v_n, sl_join_bytes(v_prefix, sl_original(v_self, v_n)));
}
}
static void sl_store_node(Compiler * v_self, Bytes v_kind, size_t v_start, size_t v_end, size_t v_count) {
(void)v_self;
(void)v_kind;
(void)v_start;
(void)v_end;
(void)v_count;
size_t t_19;
bool t_36;
size_t t_120;
size_t t_161;
size_t t_213;
{
size_t v_base = (t_19 = (v_self->f_stack).len, sub(t_19, v_count));
(void)v_base;
if (equal(v_kind, SL_BYTES("public"))) {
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
size_t value = v_start;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_number = value;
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
size_t v_depth = (t_120 = (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_item))).f_height, add(t_120, ((size_t)1)));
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
while (t_161 = (v_self->f_stack).len, (t_161>v_base)) {
size_t before = (v_self->f_stack).len;
size_t v_removed = SL_VEC_POP(size_t, &v_self->f_stack);
(void)v_removed;
require((v_self->f_stack).len < before, "loop measure did not decrease");
}
size_t v_index = (v_self->f_nodes).len;
(void)v_index;
SL_VEC_PUSH(ty_SyntaxNode, &v_self->f_nodes, ((t_213 = v_self->f_current_file, sl_SyntaxNode(v_kind, v_start, v_end, v_first, v_count, v_height, false, false, SL_BYTES(""), ((size_t)0), ((size_t)0), t_213, ((size_t)0), SL_BYTES(""), ((size_t)0), ((size_t)0)))));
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
static Bytes sl_tag(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_kind;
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
static void sl_note(Compiler * v_self, size_t v_n, Bytes v_ty) {
(void)v_self;
(void)v_n;
(void)v_ty;
{
sl_check_node(v_self, v_n);
{
size_t pos = v_n;
Bytes value = v_ty;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_annotation = value;
}
{
size_t pos = v_n;
size_t value = ((size_t)0);
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_number = value;
}
}
}
static Bytes sl_type_of(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_annotation;
}
static void sl_note_number(Compiler * v_self, size_t v_n, size_t v_value) {
(void)v_self;
(void)v_n;
(void)v_value;
{
sl_check_node(v_self, v_n);
{
size_t pos = v_n;
size_t value = v_value;
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_number = value;
}
{
size_t pos = v_n;
Bytes value = SL_BYTES("");
SL_STATE_SLOT(ty_SyntaxNode, v_self->f_nodes, pos).f_annotation = value;
}
}
}
static size_t sl_number_of(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
sl_check_node(v_self, v_n);
return (SL_VEC_AT(ty_SyntaxNode, v_self->f_nodes, (v_n))).f_number;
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
static void sl_infer_pattern(Compiler * v_self, size_t v_site, size_t v_pattern, Bytes v_actual, size_t v_source) {
(void)v_self;
(void)v_site;
(void)v_pattern;
(void)v_actual;
(void)v_source;
{
sl_infer_projected(v_self, v_site, v_pattern, v_actual, v_source, ((size_t)0));
}
}
static void sl_infer_projected(Compiler * v_self, size_t v_site, size_t v_pattern, Bytes v_actual, size_t v_source, size_t v_projection) {
(void)v_self;
(void)v_site;
(void)v_pattern;
(void)v_actual;
(void)v_source;
(void)v_projection;
Bytes t_41;
size_t t_68;
Bytes t_72;
Bytes t_93;
Bytes t_104;
size_t t_123;
Bytes t_129;
size_t t_143;
size_t t_170;
Bytes t_179;
size_t t_226;
size_t t_245;
{
size_t v_d = ((v_projection==((size_t)0)) ? sl_template_of(v_self, v_site) : sl_template_type(v_self, sl_spelling(v_self, v_projection, ((size_t)0))));
(void)v_d;
if ((t_41 = sl_tag(v_self, v_pattern), equal(t_41, SL_BYTES("type_apply")))) {
{
size_t v_layout = sl_type_id(v_self, v_actual);
(void)v_layout;
if (sl_vector_application(v_self, v_pattern)) {
{
if (sl_vector(v_actual)) {
(t_68 = sl_child(v_self, v_pattern, ((size_t)1)), t_72 = sl_element(v_actual), sl_infer_projected(v_self, v_site, t_68, t_72, v_source, v_projection));
} else {
}
}
} else {
if (v_layout!=((size_t)0)) {
{
bool v_builtin = (t_93 = sl_spelling(v_self, v_pattern, ((size_t)0)), equal(t_93, SL_BYTES("Result")));
(void)v_builtin;
if ((v_builtin && (t_104 = sl_tag(v_self, v_layout), equal(t_104, SL_BYTES("type_apply"))))) {
{
{
size_t v_i = ((size_t)1);
size_t stop = ((size_t)3);
for (; v_i < stop; ++v_i) {
(t_123 = sl_child(v_self, v_pattern, v_i), t_129 = sl_spelling(v_self, v_layout, v_i), sl_infer_projected(v_self, v_site, t_123, t_129, v_source, v_projection));
}}
}
} else {
if (((!v_builtin) && (t_143 = sl_template_of(v_self, v_layout), (t_143==sl_template_type(v_self, sl_spelling(v_self, v_pattern, ((size_t)0))))))) {
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_pattern);
for (; v_i < stop; ++v_i) {
(t_170 = sl_child(v_self, v_pattern, v_i), t_179 = sl_type_arg(v_self, v_layout, sub(v_i, ((size_t)1))), sl_infer_projected(v_self, v_site, t_170, t_179, v_source, v_projection));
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
(t_226 = sl_child(v_self, v_projection, v_key), sl_infer_pattern(v_self, v_site, t_226, v_actual, v_source));
} else {
if (v_key!=((size_t)0)) {
(t_245 = sub(v_key, ((size_t)1)), sl_bind_type(v_self, v_site, t_245, v_actual, v_source));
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
Bytes t_16;
size_t t_50;
Bytes t_72;
bool v_missing = false;
(void)v_missing;
if ((t_16 = sl_tag(v_self, v_pattern), equal(t_16, SL_BYTES("type_apply")))) {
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
size_t v_key = (t_50 = sl_template_of(v_self, v_site), sl_formal(v_self, t_50, sl_text(v_self, v_pattern)));
(void)v_key;
v_missing = ((v_key!=((size_t)0)) && (t_72 = sl_type_arg(v_self, v_site, sub(v_key, ((size_t)1))), equal(t_72, SL_BYTES(""))));
}
}
return v_missing;
}
static Bytes sl_call_name(const Compiler * v_self, size_t v_site) {
(void)v_self;
(void)v_site;
Bytes t_12;
return ((t_12 = sl_tag(v_self, v_site), equal(t_12, SL_BYTES("type_apply"))) ? sl_spelling(v_self, v_site, ((size_t)0)) : sl_text(v_self, v_site));
}
static bool sl_mentions(const Compiler * v_self, size_t v_pattern, Bytes v_name) {
(void)v_self;
(void)v_pattern;
(void)v_name;
Bytes t_16;
Bytes t_24;
size_t t_47;
bool v_found = ((t_16 = sl_tag(v_self, v_pattern), equal(t_16, SL_BYTES("NAME"))) && (t_24 = sl_text(v_self, v_pattern), equal(t_24, v_name)));
(void)v_found;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_pattern);
for (; v_i < stop; ++v_i) {
v_found = (v_found || (t_47 = sl_child(v_self, v_pattern, v_i), sl_mentions(v_self, t_47, v_name)));
}}
return v_found;
}
static size_t sl_function_priority(const Compiler * v_self, size_t v_id, size_t v_d) {
(void)v_self;
(void)v_id;
(void)v_d;
size_t t_48;
size_t t_58;
Bytes t_79;
size_t t_76;
Bytes t_88;
size_t t_137;
size_t t_163;
size_t t_185;
size_t t_282;
size_t v_types = sl_child(v_self, v_d, ((size_t)1));
(void)v_types;
size_t v_groups = sl_child(v_self, v_d, ((size_t)2));
(void)v_groups;
size_t v_count = ((size_t)0);
(void)v_count;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_groups);
for (; v_i < stop; ++v_i) {
v_count = (t_48 = add(v_count, sl_arity(v_self, sl_child(v_self, v_groups, v_i))), sub(t_48, ((size_t)1)));
}}
bool v_implicit = ((((t_58 = sl_arity(v_self, v_id), (t_58==v_count)) && (v_count>((size_t)0))) && (t_79 = (t_76 = sl_child(v_self, v_groups, ((size_t)0)), sl_spelling(v_self, t_76, ((size_t)0))), equal(t_79, SL_BYTES("self")))) && (t_88 = sl_local_type(v_self, SL_BYTES("self")), !equal(t_88, SL_BYTES(""))));
(void)v_implicit;
size_t v_index = (v_implicit ? ((size_t)0) : ((size_t)1));
(void)v_index;
size_t v_best = ((size_t)2);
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
size_t v_pattern = sl_child(v_self, v_group, (t_137 = sl_arity(v_self, v_group), sub(t_137, ((size_t)1))));
(void)v_pattern;
size_t v_keys = ((size_t)0);
(void)v_keys;
{
size_t v_j = ((size_t)0);
size_t stop = sl_arity(v_self, v_types);
for (; v_j < stop; ++v_j) {
if (sl_mentions(v_self, v_pattern, (t_163 = sl_child(v_self, v_types, v_j), sl_spelling(v_self, t_163, ((size_t)0))))) {
{
v_keys = add(v_keys, ((size_t)1));
}
} else {
}
}}
{
size_t v_j = ((size_t)0);
size_t stop = (t_185 = sl_arity(v_self, v_group), sub(t_185, ((size_t)1)));
for (; v_j < stop; ++v_j) {
if (((v_keys>((size_t)0)) && (v_index<sl_arity(v_self, v_id)))) {
{
size_t v_rank = ((v_index==((size_t)0)) ? ((size_t)0) : sl_priority(v_self, sl_child(v_self, v_id, v_index)));
(void)v_rank;
if (v_rank>v_worst) {
{
v_worst = v_rank;
}
} else {
}
if (v_keys==sl_arity(v_self, v_types)) {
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
return (v_complete ? v_best : ((t_282 = sl_arity(v_self, v_id), (t_282==((size_t)1))) ? ((size_t)2) : v_worst));
}
static size_t sl_priority(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_40;
Bytes t_58;
size_t t_74;
size_t t_85;
size_t t_112;
Bytes t_138;
Bytes t_163;
size_t t_187;
Bytes t_195;
size_t t_207;
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
size_t v_rank = ((size_t)0);
(void)v_rank;
if (equal(v_k, SL_BYTES("number"))) {
{
v_rank = ((size_t)1);
}
} else {
if (sl_needs_context(v_self, v_id)) {
{
v_rank = ((size_t)2);
}
} else {
if (t_40 = sl_generic_count(v_self), (t_40!=((size_t)0))) {
{
if ((equal(v_k, SL_BYTES("variable")) && (t_58 = sl_local_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))), equal(t_58, SL_BYTES(""))))) {
{
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_name;
size_t v_target = ((t_74 = sl_module_count(v_self), (t_74==((size_t)0))) ? ((size_t)0) : (t_85 = sl_module_of(v_self, v_id), sl_lookup(v_self, t_85, v_name, false)));
(void)v_target;
Bytes v_key = ((v_target==((size_t)0)) ? v_name : sl_spelling(v_self, v_target, ((size_t)0)));
(void)v_key;
if (t_112 = sl_callable_template(v_self, v_key), (t_112!=((size_t)0))) {
{
v_rank = ((size_t)2);
}
} else {
}
}
} else {
if ((equal(v_k, SL_BYTES("call")) && (t_138 = sl_tag(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_138, SL_BYTES("NAME"))))) {
{
size_t v_d = sl_callable_template(v_self, sl_spelling(v_self, v_id, ((size_t)0)));
(void)v_d;
if (((v_d!=((size_t)0)) && (t_163 = sl_tag(v_self, v_d), equal(t_163, SL_BYTES("function"))))) {
{
v_rank = sl_function_priority(v_self, v_id, v_d);
}
} else {
if (v_d!=((size_t)0)) {
{
if (((t_187 = sl_arity(v_self, v_id), (t_187==((size_t)1))) || ((t_195 = sl_tag(v_self, v_d), equal(t_195, SL_BYTES("tags"))) && (t_207 = sl_arity(v_self, sl_child(v_self, v_d, ((size_t)1))), (t_207>((size_t)1)))))) {
{
v_rank = ((size_t)2);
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
} else {
if (equal(v_k, SL_BYTES("branch"))) {
{
size_t v_left = sl_priority(v_self, sl_child(v_self, v_id, ((size_t)1)));
(void)v_left;
size_t v_right = sl_priority(v_self, sl_child(v_self, v_id, ((size_t)2)));
(void)v_right;
v_rank = ((v_left<v_right) ? v_left : v_right);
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
return v_rank;
}
static void sl_guide_constructor(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_arg) {
(void)v_self;
(void)v_site;
(void)v_pattern;
(void)v_arg;
Bytes t_14;
Bytes t_22;
Bytes t_35;
Bytes t_94;
size_t t_104;
size_t t_146;
size_t t_183;
Bytes t_187;
{
if ((((t_14 = sl_tag(v_self, v_pattern), equal(t_14, SL_BYTES("type_apply"))) && (t_22 = sl_tag(v_self, v_arg), equal(t_22, SL_BYTES("call")))) && (t_35 = sl_tag(v_self, sl_child(v_self, v_arg, ((size_t)0))), equal(t_35, SL_BYTES("NAME"))))) {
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
if ((t_94 = sl_tag(v_self, v_part), equal(t_94, SL_BYTES("NAME")))) {
{
size_t v_key = (t_104 = sl_template_of(v_self, v_site), sl_formal(v_self, t_104, sl_text(v_self, v_part)));
(void)v_key;
Bytes v_t = ((v_key==((size_t)0)) ? sl_text(v_self, v_part) : sl_type_arg(v_self, v_site, sub(v_key, ((size_t)1))));
(void)v_t;
if (!equal(v_t, SL_BYTES(""))) {
(t_146 = sub(v_i, ((size_t)1)), sl_bind_type(v_self, v_arg, t_146, v_t, v_part));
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
(t_183 = sub(v_i, ((size_t)1)), t_187 = sl_text(v_self, v_copy), sl_bind_type(v_self, v_arg, t_183, t_187, v_part));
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
static void sl_infer_provider(Compiler * v_self, size_t v_site, size_t v_pattern, size_t v_arg, size_t v_target) {
(void)v_self;
(void)v_site;
(void)v_pattern;
(void)v_arg;
(void)v_target;
bool t_20;
Bytes t_16;
bool t_56;
size_t t_52;
size_t t_74;
bool t_120;
Bytes t_105;
size_t t_113;
size_t t_141;
Bytes t_147;
size_t t_162;
Bytes t_166;
{
(t_20 = (t_16 = sl_tag(v_self, v_arg), equal(t_16, SL_BYTES("variable"))), sl_need(v_self, t_20, v_arg, SL_BYTES("expected a named callback")));
size_t v_leaf = sl_child(v_self, v_arg, ((size_t)0));
(void)v_leaf;
Bytes v_local = sl_local_type(v_self, sl_text(v_self, v_leaf));
(void)v_local;
if (!equal(v_local, SL_BYTES(""))) {
{
(t_56 = (t_52 = sl_callback_id(v_self, v_local), (t_52!=((size_t)0))), sl_need(v_self, t_56, v_arg, SL_BYTES("expected a named callback")));
sl_infer_pattern(v_self, v_site, v_pattern, v_local, v_arg);
}
} else {
{
if (t_74 = sl_module_count(v_self), (t_74>((size_t)0))) {
sl_resolve_value(v_self, v_leaf, SL_BYTES("call"));
} else {
}
Bytes v_name = sl_text(v_self, v_leaf);
(void)v_name;
size_t v_args = sl_child(v_self, v_target, ((size_t)2));
(void)v_args;
(t_120 = ((t_105 = sl_result_type(v_self, v_name), !equal(t_105, SL_BYTES(""))) && (t_113 = sl_arg_count(v_self, v_name), (t_113==sl_arity(v_self, v_args)))), sl_need(v_self, t_120, v_arg, SL_BYTES("callback signature mismatch")));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_args);
for (; v_i < stop; ++v_i) {
(t_141 = sl_child(v_self, v_args, v_i), t_147 = sl_arg_type(v_self, v_name, v_i), sl_infer_projected(v_self, v_site, t_141, t_147, v_arg, v_pattern));
}}
(t_162 = sl_child(v_self, v_target, ((size_t)3)), t_166 = sl_result_type(v_self, v_name), sl_infer_projected(v_self, v_site, t_162, t_166, v_arg, v_pattern));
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
Bytes t_15;
size_t t_30;
Bytes t_40;
Bytes t_66;
Bytes t_85;
Bytes t_107;
Bytes t_144;
{
if ((((t_15 = sl_type_of(v_self, v_arg), equal(t_15, SL_BYTES(""))) && sl_unbound(v_self, v_site, v_pattern)) && (t_30 = sl_priority(v_self, v_arg), (t_30==v_pass)))) {
{
size_t v_target = ((t_40 = sl_tag(v_self, v_pattern), equal(t_40, SL_BYTES("type_apply"))) ? sl_template_type(v_self, sl_spelling(v_self, v_pattern, ((size_t)0))) : ((size_t)0));
(void)v_target;
if (((v_target!=((size_t)0)) && (t_66 = sl_tag(v_self, v_target), equal(t_66, SL_BYTES("callback"))))) {
sl_infer_provider(v_self, v_site, v_pattern, v_arg, v_target);
} else {
{
if ((t_85 = sl_tag(v_self, v_arg), equal(t_85, SL_BYTES("borrow_mut")))) {
sl_check_place(v_self, v_arg, SL_BYTES(""), SL_BYTES(""), ((size_t)0));
} else {
if ((sl_vector_application(v_self, v_pattern) && (t_107 = sl_tag(v_self, v_arg), equal(t_107, SL_BYTES("variable"))))) {
sl_check_local(v_self, v_arg, SL_BYTES("variable"));
} else {
{
sl_guide_constructor(v_self, v_site, v_pattern, v_arg);
sl_check(v_self, v_arg, SL_BYTES(""));
}
}
}
(t_144 = sl_type_of(v_self, v_arg), sl_infer_pattern(v_self, v_site, v_pattern, t_144, v_arg));
}
}
}
} else {
}
}
}
static void sl_infer_function(Compiler * v_self, size_t v_site, size_t v_d, Bytes v_want) {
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
Bytes t_133;
size_t t_160;
size_t t_156;
Bytes t_166;
size_t t_209;
size_t t_221;
size_t t_241;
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
if (!equal(v_want, SL_BYTES(""))) {
(t_120 = sl_child(v_self, v_d, ((size_t)3)), sl_infer_pattern(v_self, v_site, t_120, v_want, v_site));
} else {
}
if ((v_skip && (t_133 = sl_local_type(v_self, SL_BYTES("self")), !equal(t_133, SL_BYTES(""))))) {
{
size_t v_g = sl_child(v_self, v_params, ((size_t)0));
(void)v_g;
(t_160 = sl_child(v_self, v_g, (t_156 = sl_arity(v_self, v_g), sub(t_156, ((size_t)1)))), t_166 = sl_read_type(sl_local_type(v_self, SL_BYTES("self"))), sl_infer_pattern(v_self, v_site, t_160, t_166, v_site));
}
} else {
}
{
size_t v_pass = ((size_t)0);
size_t stop = ((size_t)3);
for (; v_pass < stop; ++v_pass) {
size_t v_index = (v_skip ? ((size_t)0) : ((size_t)1));
(void)v_index;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_group = sl_child(v_self, v_params, v_i);
(void)v_group;
size_t v_pattern = sl_child(v_self, v_group, (t_209 = sl_arity(v_self, v_group), sub(t_209, ((size_t)1))));
(void)v_pattern;
{
size_t v_j = ((size_t)0);
size_t stop = (t_221 = sl_arity(v_self, v_group), sub(t_221, ((size_t)1)));
for (; v_j < stop; ++v_j) {
if (v_index>((size_t)0)) {
(t_241 = sl_child(v_self, v_site, v_index), sl_infer_argument(v_self, v_site, v_pattern, t_241, v_pass));
} else {
}
v_index = add(v_index, ((size_t)1));
}}
}}
}}
}
}
static void sl_infer_data(Compiler * v_self, size_t v_site, size_t v_d, size_t v_variant, Bytes v_want) {
(void)v_self;
(void)v_site;
(void)v_d;
(void)v_variant;
(void)v_want;
size_t t_29;
Bytes t_56;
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
(t_56 = sl_type_arg(v_self, v_expected, v_i), sl_bind_type(v_self, v_site, v_i, t_56, v_site));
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
size_t stop = ((size_t)3);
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
size_t stop = ((size_t)3);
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
static void sl_concrete_argument(Compiler * v_self, size_t v_arg, Bytes v_t, Bytes v_name, size_t v_index) {
(void)v_self;
(void)v_arg;
(void)v_t;
(void)v_name;
(void)v_index;
bool t_24;
Bytes t_20;
Bytes t_33;
Bytes t_51;
ty_Span t_62;
Bytes t_72;
{
(t_24 = (t_20 = sl_tag(v_self, v_arg), !equal(t_20, SL_BYTES("borrow_mut"))), sl_need(v_self, t_24, v_arg, SL_BYTES("unexpected mut argument")));
if ((t_33 = sl_type_of(v_self, v_arg), equal(t_33, SL_BYTES("")))) {
sl_check_as(v_self, v_arg, v_t, v_name, v_index);
} else {
if ((t_51 = sl_type_of(v_self, v_arg), !equal(t_51, v_t))) {
(t_62 = sl_source_span(v_self, sl_NodeId(v_arg)), t_72 = sl_type_of(v_self, v_arg), sl_report(v_self, t_62, SL_BYTES("argument_type"), SL_BYTES("type mismatch"), v_t, t_72, v_name, v_index));
} else {
}
}
}
}
static void sl_check_generic(Compiler * v_self, size_t v_site, Bytes v_want) {
(void)v_self;
(void)v_site;
(void)v_want;
bool t_38;
bool t_67;
Bytes t_56;
size_t t_76;
Bytes t_92;
Bytes t_106;
bool t_188;
size_t t_182;
size_t t_197;
size_t t_208;
Bytes t_214;
Bytes t_237;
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
(t_67 = ((t_56 = sl_tag(v_self, v_site), equal(t_56, SL_BYTES("call"))) || (v_variant!=((size_t)0))), sl_need(v_self, t_67, v_site, SL_BYTES("expected a call")));
if (t_76 = sl_template_of(v_self, v_site), (t_76==((size_t)0))) {
sl_begin_types(v_self, v_site, v_d);
} else {
}
if ((t_92 = sl_tag(v_self, v_callee), equal(t_92, SL_BYTES("type_apply")))) {
sl_explicit_types(v_self, v_site, v_callee);
} else {
if ((t_106 = sl_tag(v_self, v_d), equal(t_106, SL_BYTES("function")))) {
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
(t_188 = (t_182 = sl_arity(v_self, v_site), (t_182==sl_arity(v_self, v_item))), sl_need(v_self, t_188, v_site, SL_BYTES("wrong number of constructor arguments")));
if (t_197 = sl_arity(v_self, v_item), (t_197==((size_t)2))) {
(t_208 = sl_child(v_self, v_site, ((size_t)1)), t_214 = sl_spelling(v_self, v_item, ((size_t)1)), sl_concrete_argument(v_self, t_208, t_214, v_name, ((size_t)1)));
} else {
}
sl_rename_node(v_self, v_callee, v_name);
sl_note(v_self, v_callee, SL_BYTES("generic_case"));
if ((t_237 = sl_tag(v_self, v_site), equal(t_237, SL_BYTES("call")))) {
sl_set_receiver(v_self, v_site, false);
} else {
}
sl_note(v_self, v_site, v_key);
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
size_t v_d = sl_type_id(v_self, sl_type_of(v_self, v_id));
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
Bytes v_k = sl_tag(v_self, v_d);
(void)v_k;
if ((v_types && equal(v_k, SL_BYTES("type_apply")))) {
{
if ((t_80 = sl_text(v_self, v_d), equal(t_80, v_name))) {
{
v_found = v_d;
}
} else {
}
}
} else {
if (((v_types ? ((equal(v_k, SL_BYTES("tags")) || equal(v_k, SL_BYTES("record"))) || equal(v_k, SL_BYTES("callback"))) : equal(v_k, SL_BYTES("function"))) && (t_127 = sl_spelling(v_self, v_d, ((size_t)0)), equal(t_127, v_name)))) {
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
bool t_92;
bool t_106;
Bytes t_102;
bool t_149;
size_t t_144;
size_t t_156;
bool t_232;
Bytes t_228;
{
size_t v_node = sl_child(v_self, v_d, ((size_t)0));
(void)v_node;
Bytes v_name = sl_original(v_self, v_node);
(void)v_name;
Bytes v_k = sl_tag(v_self, v_d);
(void)v_k;
bool v_local = (t_36 = sl_module_of(v_self, v_d), (t_36==v_file));
(void)v_local;
if (v_local) {
{
(t_56 = ((!sl_parallel_fold(v_name)) && !equal(v_name, SL_BYTES("move"))), sl_need(v_self, t_56, v_node, SL_BYTES("reserved operation")));
(t_82 = (!equal(v_name, SL_BYTES("main")) || ((v_file==((size_t)0)) && equal(v_k, SL_BYTES("function")))), sl_need(v_self, t_82, v_node, SL_BYTES("main must be a function in the entry file")));
(t_92 = sl_nominal_name(v_self, v_name), sl_need(v_self, t_92, v_node, SL_BYTES("reserved type name")));
(t_106 = (t_102 = sl_result_type(v_self, v_name), equal(t_102, SL_BYTES(""))), sl_need(v_self, t_106, v_node, SL_BYTES("cannot redefine a primitive")));
}
} else {
}
size_t v_t = sl_lookup(v_self, v_file, v_name, true);
(void)v_t;
(t_149 = (((v_t==((size_t)0)) || (v_t==v_parent)) && (t_144 = sl_lookup(v_self, v_file, v_name, false), (t_144==((size_t)0)))), t_156 = (v_local ? v_node : v_site), sl_need(v_self, t_149, t_156, (v_local ? SL_BYTES("duplicate declaration") : SL_BYTES("duplicate or conflicting import"))));
if (((equal(v_k, SL_BYTES("tags")) || equal(v_k, SL_BYTES("record"))) || equal(v_k, SL_BYTES("callback")))) {
sl_add_binding(v_self, v_file, v_name, true, v_d);
} else {
}
if (equal(v_k, SL_BYTES("tags"))) {
{
{
size_t v_i = (sl_generic(v_self, v_d) ? ((size_t)2) : ((size_t)1));
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_v = sl_child(v_self, v_d, v_i);
(void)v_v;
(t_232 = (t_228 = sl_tag(v_self, v_v), equal(t_228, SL_BYTES("variant"))), sl_need(v_self, t_232, v_v, SL_BYTES("expected a variant")));
sl_bind_symbol(v_self, v_file, v_v, v_site, v_d);
}}
}
} else {
if (!equal(v_k, SL_BYTES("callback"))) {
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
bool t_93;
Bytes t_89;
bool t_103;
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
(t_93 = (t_89 = sl_tag(v_self, v_d), !equal(t_89, SL_BYTES("variant"))), sl_need(v_self, t_93, v_site, SL_BYTES("import the type instead of a constructor")));
(t_103 = sl_is_public(v_self, v_d), sl_need(v_self, t_103, v_site, SL_BYTES("private declaration")));
sl_bind_symbol(v_self, v_file, v_d, v_site, ((size_t)0));
}}
}
}
static void sl_resolve_type(Compiler * v_self, size_t v_d, size_t v_node, bool v_published) {
(void)v_self;
(void)v_d;
(void)v_node;
(void)v_published;
Bytes t_22;
Bytes t_32;
size_t t_51;
size_t t_72;
Bytes t_81;
size_t t_96;
size_t t_107;
bool t_119;
bool t_133;
{
Bytes v_name = sl_original(v_self, v_node);
(void)v_name;
if ((t_22 = sl_tag(v_self, v_node), equal(t_22, SL_BYTES("type_apply")))) {
{
if (((t_32 = sl_spelling(v_self, v_node, ((size_t)0)), !equal(t_32, SL_BYTES("Result"))) && (!sl_vector_application(v_self, v_node)))) {
(t_51 = sl_child(v_self, v_node, ((size_t)0)), sl_resolve_type(v_self, v_d, t_51, v_published));
} else {
}
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_node);
for (; v_i < stop; ++v_i) {
(t_72 = sl_child(v_self, v_node, v_i), sl_resolve_type(v_self, v_d, t_72, v_published));
}}
}
} else {
if ((((t_81 = sl_tag(v_self, v_node), equal(t_81, SL_BYTES("NAME"))) && sl_nominal_name(v_self, v_name)) && (t_96 = sl_formal(v_self, v_d, v_name), (t_96==((size_t)0))))) {
{
size_t v_owner = (t_107 = sl_module_of(v_self, v_node), sl_lookup(v_self, t_107, v_name, true));
(void)v_owner;
(t_119 = (v_owner!=((size_t)0)), sl_need(v_self, t_119, v_node, SL_BYTES("unknown type")));
(t_133 = ((!v_published) || sl_is_public(v_self, v_owner)), sl_need(v_self, t_133, v_node, SL_BYTES("private type in public declaration")));
sl_qualify(v_self, v_node, sl_module_of(v_self, v_owner));
}
} else {
}
}
}
}
static void sl_resolve_value(Compiler * v_self, size_t v_node, Bytes v_k) {
(void)v_self;
(void)v_node;
(void)v_k;
size_t t_23;
bool t_67;
Bytes t_45;
bool t_99;
Bytes t_89;
Bytes t_130;
{
Bytes v_name = sl_original(v_self, v_node);
(void)v_name;
size_t v_d = (t_23 = sl_module_of(v_self, v_node), sl_lookup(v_self, t_23, v_name, false));
(void)v_d;
if (equal(v_k, SL_BYTES("call"))) {
(t_67 = (((((v_d!=((size_t)0)) || (t_45 = sl_result_type(v_self, v_name), !equal(t_45, SL_BYTES("")))) || sl_parallel_fold(v_name)) || equal(v_name, SL_BYTES("move"))) || sl_result_case(v_name)), sl_need(v_self, t_67, v_node, SL_BYTES("unknown function")));
} else {
if (equal(v_k, SL_BYTES("arm"))) {
(t_99 = (((v_d!=((size_t)0)) && (t_89 = sl_tag(v_self, v_d), equal(t_89, SL_BYTES("variant")))) || sl_result_case(v_name)), sl_need(v_self, t_99, v_node, SL_BYTES("unknown constructor")));
} else {
}
}
if ((((v_d!=((size_t)0)) && !equal(v_name, SL_BYTES("main"))) && (!equal(v_k, SL_BYTES("variable")) || (t_130 = sl_tag(v_self, v_d), equal(t_130, SL_BYTES("variant")))))) {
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
(t_21 = sl_child(v_self, v_id, ((size_t)0)), sl_resolve_value(v_self, t_21, SL_BYTES("variable")));
} else {
}
}
static void sl_resolve_calls(Compiler * v_self, size_t v_d, size_t v_id, size_t v_params) {
(void)v_self;
(void)v_d;
(void)v_id;
(void)v_params;
Bytes t_30;
size_t t_55;
size_t t_76;
size_t t_112;
size_t t_134;
{
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
if ((equal(v_k, SL_BYTES("call")) && (t_30 = sl_tag(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_30, SL_BYTES("type_apply"))))) {
{
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(void)v_site;
if ((!sl_vector_application(v_self, v_site))) {
(t_55 = sl_child(v_self, v_site, ((size_t)0)), sl_resolve_value(v_self, t_55, v_k));
} else {
}
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_site);
for (; v_i < stop; ++v_i) {
(t_76 = sl_child(v_self, v_site, v_i), sl_resolve_type(v_self, v_d, t_76, false));
}}
}
} else {
if ((equal(v_k, SL_BYTES("arm")) || (equal(v_k, SL_BYTES("call")) && (!sl_callback_parameter(v_self, v_params, sl_spelling(v_self, v_id, ((size_t)0))))))) {
(t_112 = sl_child(v_self, v_id, ((size_t)0)), sl_resolve_value(v_self, t_112, v_k));
} else {
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
(t_134 = sl_child(v_self, v_id, v_i), sl_resolve_calls(v_self, v_d, t_134, v_params));
}}
}
}
static void sl_resolve_references(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
Bytes t_18;
Bytes t_45;
size_t t_53;
size_t t_64;
Bytes t_82;
size_t t_118;
size_t t_114;
size_t t_134;
size_t t_151;
size_t t_147;
Bytes t_162;
size_t t_201;
size_t t_217;
Bytes t_240;
Bytes t_248;
size_t t_269;
{
bool v_published = sl_is_public(v_self, v_d);
(void)v_published;
if ((t_18 = sl_tag(v_self, v_d), equal(t_18, SL_BYTES("function")))) {
{
size_t v_pos = (sl_generic(v_self, v_d) ? ((size_t)2) : ((size_t)1));
(void)v_pos;
size_t v_params = sl_child(v_self, v_d, v_pos);
(void)v_params;
if (((t_45 = sl_tag(v_self, v_params), equal(t_45, SL_BYTES("params"))) && ((t_53 = sl_arity(v_self, v_d), (t_53==add(v_pos, ((size_t)3)))) || ((t_64 = sl_arity(v_self, v_d), (t_64==add(v_pos, ((size_t)4)))) && (t_82 = sl_tag(v_self, sl_child(v_self, v_d, add(v_pos, ((size_t)2)))), equal(t_82, SL_BYTES("effects"))))))) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_group = sl_child(v_self, v_params, v_i);
(void)v_group;
(t_118 = sl_child(v_self, v_group, (t_114 = sl_arity(v_self, v_group), sub(t_114, ((size_t)1)))), sl_resolve_type(v_self, v_d, t_118, v_published));
}}
(t_134 = sl_child(v_self, v_d, add(v_pos, ((size_t)1))), sl_resolve_type(v_self, v_d, t_134, v_published));
(t_151 = sl_child(v_self, v_d, (t_147 = sl_arity(v_self, v_d), sub(t_147, ((size_t)1)))), sl_resolve_calls(v_self, v_d, t_151, v_params));
}
} else {
}
}
} else {
if ((t_162 = sl_tag(v_self, v_d), equal(t_162, SL_BYTES("callback")))) {
{
size_t v_pos = (sl_generic(v_self, v_d) ? ((size_t)2) : ((size_t)1));
(void)v_pos;
size_t v_args = sl_child(v_self, v_d, v_pos);
(void)v_args;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_args);
for (; v_i < stop; ++v_i) {
(t_201 = sl_child(v_self, v_args, v_i), sl_resolve_type(v_self, v_d, t_201, v_published));
}}
(t_217 = sl_child(v_self, v_d, add(v_pos, ((size_t)1))), sl_resolve_type(v_self, v_d, t_217, v_published));
}
} else {
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_item = sl_child(v_self, v_d, v_i);
(void)v_item;
if (((t_240 = sl_tag(v_self, v_item), equal(t_240, SL_BYTES("field_decl"))) || (t_248 = sl_tag(v_self, v_item), equal(t_248, SL_BYTES("variant"))))) {
{
{
size_t v_j = ((size_t)1);
size_t stop = sl_arity(v_self, v_item);
for (; v_j < stop; ++v_j) {
(t_269 = sl_child(v_self, v_item, v_j), sl_resolve_type(v_self, v_d, t_269, v_published));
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
Bytes t_71;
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
if ((t_71 = sl_tag(v_self, v_id), equal(t_71, SL_BYTES("use")))) {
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
static bool sl_scoped_type(Bytes v_t) {
(void)v_t;
return (((sl_owner(v_t) || sl_view_type(v_t)) || equal(v_t, SL_BYTES("loan ByteVec"))) || sl_vector_loan(v_t));
}
static bool sl_named_call(const Compiler * v_self, size_t v_id, Bytes v_name) {
(void)v_self;
(void)v_id;
(void)v_name;
Bytes t_15;
Bytes t_25;
return ((t_15 = sl_tag(v_self, v_id), equal(t_15, SL_BYTES("call"))) && (t_25 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_25, v_name)));
}
static bool sl_owner_result(const Compiler * v_self, Bytes v_t) {
(void)v_self;
(void)v_t;
size_t t_18;
return (sl_result_key(v_t) && sl_owner((t_18 = sl_type_id(v_self, v_t), sl_spelling(v_self, t_18, ((size_t)1)))));
}
static void sl_take_owner(Compiler * v_self, size_t v_value, Bytes v_want) {
(void)v_self;
(void)v_value;
(void)v_want;
bool t_39;
size_t t_22;
Bytes t_34;
bool t_75;
bool t_85;
Bytes t_125;
Bytes t_152;
bool t_191;
ty_Span t_216;
{
if (sl_named_call(v_self, v_value, SL_BYTES("move"))) {
{
(t_39 = ((t_22 = sl_arity(v_self, v_value), (t_22==((size_t)2))) && (t_34 = sl_tag(v_self, sl_child(v_self, v_value, ((size_t)1))), equal(t_34, SL_BYTES("variable")))), sl_need(v_self, t_39, v_value, SL_BYTES("move requires an owner name")));
size_t v_arg = sl_child(v_self, v_value, ((size_t)1));
(void)v_arg;
Bytes v_t = sl_local_type(v_self, sl_spelling(v_self, v_arg, ((size_t)0)));
(void)v_t;
(t_75 = (!equal(v_t, SL_BYTES("loan ByteVec")) && (!sl_vector_loan(v_t))), sl_need(v_self, t_75, v_value, SL_BYTES("cannot move a borrowed owner")));
(t_85 = sl_owner(v_t), sl_need(v_self, t_85, v_arg, SL_BYTES("move requires an owner")));
sl_check(v_self, v_arg, v_t);
sl_note(v_self, v_value, v_t);
}
} else {
if (sl_vector_new(v_self, v_value)) {
sl_check_vector_new(v_self, v_value);
} else {
if (sl_generic_call(v_self, v_value)) {
sl_check_generic(v_self, v_value, v_want);
} else {
if (((t_125 = sl_tag(v_self, v_value), equal(t_125, SL_BYTES("call"))) && sl_owner(sl_result_type(v_self, sl_spelling(v_self, v_value, ((size_t)0)))))) {
sl_check_call(v_self, sl_call_site(v_self, sl_NodeId(v_value)));
} else {
if ((t_152 = sl_tag(v_self, v_value), equal(t_152, SL_BYTES("try")))) {
sl_check_try(v_self, v_value);
} else {
sl_error_at(v_self, v_value, SL_BYTES("expected a new owner or move"));
}
}
}
}
}
Bytes v_actual = sl_type_of(v_self, v_value);
(void)v_actual;
(t_191 = (sl_owner(v_actual) && ((!sl_compiler_mode(v_self)) || sl_vector(v_actual))), sl_need(v_self, t_191, v_value, SL_BYTES("expected an owned vector")));
if ((!equal(v_want, SL_BYTES("")) && !equal(v_actual, v_want))) {
(t_216 = sl_source_span(v_self, sl_NodeId(v_value)), sl_report(v_self, t_216, SL_BYTES("type_mismatch"), SL_BYTES("owner type mismatch"), v_want, v_actual, SL_BYTES(""), ((size_t)0)));
} else {
}
}
}
static bool sl_generic_call(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_12;
Bytes t_24;
size_t t_36;
return ((t_12 = sl_tag(v_self, v_id), equal(t_12, SL_BYTES("call"))) && ((t_24 = sl_tag(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_24, SL_BYTES("type_apply"))) || (t_36 = sl_callable_template(v_self, sl_spelling(v_self, v_id, ((size_t)0))), (t_36!=((size_t)0)))));
}
static void sl_check_init(Compiler * v_self, size_t v_value, bool v_changing) {
(void)v_self;
(void)v_value;
(void)v_changing;
Bytes t_26;
Bytes t_62;
Bytes t_74;
Bytes t_84;
bool t_93;
bool t_113;
bool t_122;
{
if (((sl_vector_new(v_self, v_value) || sl_named_call(v_self, v_value, SL_BYTES("move"))) || ((t_26 = sl_tag(v_self, v_value), equal(t_26, SL_BYTES("call"))) && sl_owner(sl_result_type(v_self, sl_spelling(v_self, v_value, ((size_t)0))))))) {
sl_take_owner(v_self, v_value, SL_BYTES(""));
} else {
if (sl_generic_call(v_self, v_value)) {
sl_check_generic(v_self, v_value, SL_BYTES(""));
} else {
if ((t_62 = sl_tag(v_self, v_value), equal(t_62, SL_BYTES("try")))) {
sl_check_try(v_self, v_value);
} else {
if (((t_74 = sl_tag(v_self, v_value), equal(t_74, SL_BYTES("method"))) && (t_84 = sl_spelling(v_self, v_value, ((size_t)1)), equal(t_84, SL_BYTES("view"))))) {
{
(t_93 = (!v_changing), sl_need(v_self, t_93, v_value, SL_BYTES("a view must be immutable")));
sl_check_method(v_self, v_value);
}
} else {
if (sl_named_call(v_self, v_value, SL_BYTES("vec_view"))) {
{
(t_113 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_113, v_value, SL_BYTES("owned storage is unavailable in compiler mode")));
(t_122 = (!v_changing), sl_need(v_self, t_122, v_value, SL_BYTES("a view must be immutable")));
sl_check_call(v_self, sl_call_site(v_self, sl_NodeId(v_value)));
}
} else {
sl_check(v_self, v_value, SL_BYTES(""));
}
}
}
}
}
}
}
static void sl_check_scoped_operand(Compiler * v_self, size_t v_id, Bytes v_actual, Bytes v_want) {
(void)v_self;
(void)v_id;
(void)v_actual;
(void)v_want;
Bytes t_17;
bool t_69;
{
bool v_borrow = ((t_17 = sl_tag(v_self, v_id), equal(t_17, SL_BYTES("variable"))) || (equal(v_actual, SL_BYTES("ByteView")) && sl_named_call(v_self, v_id, SL_BYTES("vec_view"))));
(void)v_borrow;
bool v_matches = (equal(v_actual, v_want) || (sl_owner(v_actual) && sl_owner(v_want)));
(void)v_matches;
(t_69 = ((v_matches && v_borrow) && ((!sl_compiler_mode(v_self)) || sl_vector(v_actual))), sl_need(v_self, t_69, v_id, SL_BYTES("scoped storage requires a named loan or move")));
}
}
static void sl_forbid_access(Compiler * v_self, size_t v_id, Bytes v_name, Bytes v_code) {
(void)v_self;
(void)v_id;
(void)v_name;
(void)v_code;
Bytes t_83;
ty_Span t_95;
Bytes t_117;
Bytes t_149;
size_t t_146;
ty_Span t_161;
Bytes t_174;
size_t t_200;
{
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
bool v_read = ((((equal(v_k, SL_BYTES("variable")) || equal(v_k, SL_BYTES("index"))) || equal(v_k, SL_BYTES("slice"))) || equal(v_k, SL_BYTES("field"))) || equal(v_k, SL_BYTES("length")));
(void)v_read;
if (((((v_read && equal(v_code, SL_BYTES("use_after_move"))) || equal(v_k, SL_BYTES("borrow_mut"))) || equal(v_k, SL_BYTES("assign"))) && (t_83 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_83, v_name)))) {
(t_95 = sl_source_span(v_self, sl_NodeId(v_id)), t_117 = (equal(v_code, SL_BYTES("use_after_move")) ? SL_BYTES("use after move") : (equal(v_code, SL_BYTES("live_view")) ? SL_BYTES("cannot mutate an owner with a live view") : SL_BYTES("overlapping access to a mutable argument"))), sl_report(v_self, t_95, v_code, t_117, SL_BYTES(""), v_name, SL_BYTES(""), ((size_t)0)));
} else {
if (((!equal(v_code, SL_BYTES("use_after_move")) && sl_named_call(v_self, v_id, SL_BYTES("move"))) && (t_149 = (t_146 = sl_child(v_self, v_id, ((size_t)1)), sl_spelling(v_self, t_146, ((size_t)0))), equal(t_149, v_name)))) {
(t_161 = sl_source_span(v_self, sl_NodeId(v_id)), t_174 = (equal(v_code, SL_BYTES("live_view")) ? SL_BYTES("cannot move an owner with a live view") : SL_BYTES("cannot move a borrowed owner")), sl_report(v_self, t_161, v_code, t_174, SL_BYTES(""), v_name, SL_BYTES(""), ((size_t)0)));
} else {
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
(t_200 = sl_child(v_self, v_id, v_i), sl_forbid_access(v_self, t_200, v_name, v_code));
}}
}
}
static void sl_check_lifetime(Compiler * v_self, size_t v_scope, size_t v_slot) {
(void)v_self;
(void)v_scope;
(void)v_slot;
size_t t_61;
Bytes t_51;
Bytes t_88;
Bytes t_96;
Bytes t_114;
size_t t_154;
{
size_t v_declaration = sl_child(v_self, v_scope, v_slot);
(void)v_declaration;
bool v_view = sl_view_type(sl_type_of(v_self, v_declaration));
(void)v_view;
size_t v_init = sl_child(v_self, v_declaration, ((size_t)1));
(void)v_init;
if ((v_view || sl_named_call(v_self, v_init, SL_BYTES("move")))) {
{
Bytes v_source = (t_61 = sl_child(v_self, v_init, ((t_51 = sl_tag(v_self, v_init), equal(t_51, SL_BYTES("method"))) ? ((size_t)0) : ((size_t)1))), sl_spelling(v_self, t_61, ((size_t)0)));
(void)v_source;
if ((!v_view)) {
{
bool v_same = false;
(void)v_same;
{
size_t v_i = ((size_t)0);
size_t stop = v_slot;
for (; v_i < stop; ++v_i) {
size_t v_prior = sl_child(v_self, v_scope, v_i);
(void)v_prior;
if (((((t_88 = sl_tag(v_self, v_prior), equal(t_88, SL_BYTES("bind"))) || (t_96 = sl_tag(v_self, v_prior), equal(t_96, SL_BYTES("mutable")))) && sl_owner(sl_type_of(v_self, v_prior))) && (t_114 = sl_spelling(v_self, v_prior, ((size_t)0)), equal(t_114, v_source)))) {
{
v_same = true;
}
} else {
}
}}
sl_need(v_self, v_same, v_init, SL_BYTES("move requires an owner from this block"));
}
} else {
}
{
size_t v_i = add(v_slot, ((size_t)1));
size_t stop = sl_arity(v_self, v_scope);
for (; v_i < stop; ++v_i) {
(t_154 = sl_child(v_self, v_scope, v_i), sl_forbid_access(v_self, t_154, v_source, (v_view ? SL_BYTES("live_view") : SL_BYTES("use_after_move"))));
}}
}
} else {
}
}
}
static bool sl_borrowed_receiver(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_36;
Bytes v_n = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_n;
return ((((!equal(v_n, SL_BYTES("move")) && (!sl_parallel_fold(v_n))) && (t_36 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), !equal(t_36, SL_BYTES("result_case")))) && sl_uses_receiver(v_self, v_id)) && sl_owner(sl_arg_type(v_self, v_n, ((size_t)0))));
}
static void sl_check_owners(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_57;
Bytes t_87;
size_t t_115;
Bytes t_121;
Bytes t_143;
size_t t_162;
size_t t_195;
Bytes t_201;
Bytes t_228;
Bytes t_236;
Bytes t_260;
{
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
if (equal(v_k, SL_BYTES("call"))) {
{
bool v_implicit = sl_borrowed_receiver(v_self, v_id);
(void)v_implicit;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_arg = sl_child(v_self, v_id, v_i);
(void)v_arg;
if (v_implicit) {
sl_forbid_access(v_self, v_arg, SL_BYTES("self"), SL_BYTES("loan_conflict"));
} else {
}
if ((t_57 = sl_tag(v_self, v_arg), equal(t_57, SL_BYTES("borrow_mut")))) {
{
{
size_t v_j = SL_NEXT_PROVEN(v_i, ((size_t)1));
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
sl_check_disjoint(v_self, v_arg, sl_child(v_self, v_id, v_j));
}}
}
} else {
if (((t_87 = sl_tag(v_self, v_arg), equal(t_87, SL_BYTES("variable"))) && sl_owner(sl_type_of(v_self, v_arg)))) {
{
{
size_t v_j = SL_NEXT_PROVEN(v_i, ((size_t)1));
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
(t_115 = sl_child(v_self, v_id, v_j), t_121 = sl_spelling(v_self, v_arg, ((size_t)0)), sl_forbid_access(v_self, t_115, t_121, SL_BYTES("loan_conflict")));
}}
}
} else {
}
}
}}
}
} else {
if ((equal(v_k, SL_BYTES("method")) && (t_143 = sl_spelling(v_self, v_id, ((size_t)1)), !equal(t_143, SL_BYTES("view"))))) {
{
{
size_t v_i = ((size_t)2);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
(t_162 = sl_child(v_self, v_id, ((size_t)0)), sl_check_disjoint(v_self, t_162, sl_child(v_self, v_id, v_i)));
}}
}
} else {
if ((equal(v_k, SL_BYTES("index")) && sl_vector(sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0)))))) {
{
(t_195 = sl_child(v_self, v_id, ((size_t)1)), t_201 = sl_spelling(v_self, v_id, ((size_t)0)), sl_forbid_access(v_self, t_195, t_201, SL_BYTES("loan_conflict")));
}
} else {
}
}
}
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_n = sl_child(v_self, v_id, v_i);
(void)v_n;
if ((((t_228 = sl_tag(v_self, v_n), equal(t_228, SL_BYTES("bind"))) || (t_236 = sl_tag(v_self, v_n), equal(t_236, SL_BYTES("mutable")))) && sl_scoped_type(sl_type_of(v_self, v_n)))) {
sl_check_lifetime(v_self, v_id, v_i);
} else {
}
if ((t_260 = sl_tag(v_self, v_n), equal(t_260, SL_BYTES("return")))) {
sl_check_return_move(v_self, v_id, v_i, sl_child(v_self, v_n, ((size_t)0)));
} else {
}
sl_check_owners(v_self, v_n);
}}
}
}
static void sl_check_return_move(Compiler * v_self, size_t v_scope, size_t v_slot, size_t v_expr) {
(void)v_self;
(void)v_scope;
(void)v_slot;
(void)v_expr;
Bytes t_15;
Bytes t_27;
Bytes t_40;
size_t t_49;
size_t t_82;
size_t t_103;
{
bool v_ok = ((((t_15 = sl_tag(v_self, v_expr), equal(t_15, SL_BYTES("call"))) && (t_27 = sl_type_of(v_self, sl_child(v_self, v_expr, ((size_t)0))), equal(t_27, SL_BYTES("result_case")))) && (t_40 = sl_original(v_self, sl_child(v_self, v_expr, ((size_t)0))), equal(t_40, SL_BYTES("Ok")))) && (t_49 = sl_arity(v_self, v_expr), (t_49==((size_t)2))));
(void)v_ok;
size_t v_value = (v_ok ? sl_child(v_self, v_expr, ((size_t)1)) : v_expr);
(void)v_value;
if (sl_named_call(v_self, v_value, SL_BYTES("move"))) {
{
Bytes v_source = (t_82 = sl_child(v_self, v_value, ((size_t)1)), sl_spelling(v_self, t_82, ((size_t)0)));
(void)v_source;
{
size_t v_i = add(v_slot, ((size_t)1));
size_t stop = sl_arity(v_self, v_scope);
for (; v_i < stop; ++v_i) {
(t_103 = sl_child(v_self, v_scope, v_i), sl_forbid_access(v_self, t_103, v_source, SL_BYTES("use_after_move")));
}}
}
} else {
}
}
}
static bool sl_independent(Bytes v_t) {
(void)v_t;
return ((((((equal(v_t, SL_BYTES("usize")) || equal(v_t, SL_BYTES("u8"))) || equal(v_t, SL_BYTES("f64"))) || equal(v_t, SL_BYTES("Bool"))) || equal(v_t, SL_BYTES("Unit"))) || equal(v_t, SL_BYTES("ByteVec"))) || (sl_vector(v_t) && sl_independent(sl_element(v_t))));
}
static void sl_check_scratch(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_70;
bool t_92;
bool t_124;
{
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
if ((equal(v_k, SL_BYTES("assign")) || equal(v_k, SL_BYTES("borrow_mut")))) {
{
Bytes v_outer = sl_local_type(v_self, sl_spelling(v_self, v_id, ((size_t)0)));
(void)v_outer;
if (!equal(v_outer, SL_BYTES(""))) {
{
Bytes v_place = (equal(v_k, SL_BYTES("assign")) ? v_outer : sl_type_of(v_self, v_id));
(void)v_place;
(t_70 = (sl_independent(v_place) || equal(v_place, SL_BYTES("mut ByteVec"))), sl_need(v_self, t_70, v_id, SL_BYTES("scratch value cannot escape through an outer binding")));
}
} else {
}
}
} else {
if (equal(v_k, SL_BYTES("return"))) {
(t_92 = sl_independent(sl_type_of(v_self, v_id)), sl_need(v_self, t_92, v_id, SL_BYTES("scratch value cannot escape through return")));
} else {
if (equal(v_k, SL_BYTES("try"))) {
{
size_t v_source = sl_type_id(v_self, sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))));
(void)v_source;
(t_124 = sl_independent(sl_spelling(v_self, v_source, ((size_t)2))), sl_need(v_self, t_124, v_id, SL_BYTES("scratch value cannot escape through \077")));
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
sl_write(v_self, (sl_vector(sl_local_type(v_self, v_name)) ? SL_BYTES("slop_vec_drop(&v_") : SL_BYTES("slop_drop_vec(&v_")));
sl_write(v_self, v_name);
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
Bytes t_20;
{
size_t v_base = sl_local_count(v_self);
(void)v_base;
sl_write(v_self, SL_BYTES("{\n"));
if ((t_20 = sl_tag(v_self, v_id), equal(t_20, SL_BYTES("scratch")))) {
{
sl_write(v_self, SL_BYTES("slop_scratch_enter();\n"));
sl_push_local(v_self, SL_BYTES("#"), SL_BYTES(""), false);
}
} else {
}
sl_sequence(v_self, v_id, ((size_t)0), sl_arity(v_self, v_id));
sl_drop_to(v_self, v_base, false);
sl_rewind_locals(v_self, v_base);
sl_write(v_self, SL_BYTES("}\n"));
}
}
static bool sl_shareable(const Compiler * v_self, Bytes v_t, size_t v_d) {
(void)v_self;
(void)v_t;
(void)v_d;
size_t t_40;
return (sl_scoped_type(v_t) ? false : (sl_resource(v_t) ? equal(v_t, SL_BYTES("Pattern")) : ((v_d==((size_t)0)) || (t_40 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_40!=((size_t)1))))));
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
bool t_34;
Bytes t_17;
Bytes t_29;
size_t t_49;
Bytes t_75;
bool t_173;
Bytes t_124;
size_t t_138;
Bytes t_149;
Bytes t_160;
bool t_191;
size_t t_187;
size_t t_203;
{
(t_34 = ((t_17 = sl_tag(v_self, v_visitor), equal(t_17, SL_BYTES("variable"))) && (t_29 = sl_local_type(v_self, sl_spelling(v_self, v_visitor, ((size_t)0))), equal(t_29, SL_BYTES("")))), sl_need(v_self, t_34, v_visitor, SL_BYTES("expected a named visitor function")));
size_t v_target = sl_child(v_self, v_visitor, ((size_t)0));
(void)v_target;
if (t_49 = sl_module_count(v_self), (t_49>((size_t)0))) {
sl_resolve_value(v_self, v_target, SL_BYTES("call"));
} else {
}
Bytes v_name = sl_text(v_self, v_target);
(void)v_name;
bool v_chunks = ((!v_filter) && (t_75 = sl_text(v_self, v_site), equal(t_75, SL_BYTES("sum_chunks"))));
(void)v_chunks;
Bytes v_signature = (v_filter ? SL_BYTES("expected predicate(T,Bytes,usize)->Bool") : (v_chunks ? SL_BYTES("expected visitor(T,Bytes,usize)->usize") : SL_BYTES("expected visitor(T,Bytes,Bytes)->usize")));
(void)v_signature;
{
ty_0G0 t_225 = sl_function_id(v_self, v_name);
switch (t_225.tag) {
case 1: {
sl_error_at(v_self, v_visitor, v_signature);
break;
}
case 2: {
ty_NodeId v_node = t_225.data.p_Some;
(void)v_node;
{
size_t v_d = v_node.f_raw;
(void)v_d;
(t_173 = (((((!sl_writes_slots(v_self, v_d)) && (t_124 = sl_result_type(v_self, v_name), equal(t_124, (v_filter ? SL_BYTES("Bool") : SL_BYTES("usize"))))) && (t_138 = sl_arg_count(v_self, v_name), (t_138==((size_t)3)))) && (t_149 = sl_arg_type(v_self, v_name, ((size_t)1)), equal(t_149, SL_BYTES("Bytes")))) && (t_160 = sl_arg_type(v_self, v_name, ((size_t)2)), equal(t_160, ((v_filter || v_chunks) ? SL_BYTES("usize") : SL_BYTES("Bytes"))))), sl_need(v_self, t_173, v_visitor, v_signature));
(t_191 = (t_187 = sl_callback_id(v_self, sl_arg_type(v_self, v_name, ((size_t)0))), (t_187==((size_t)0))), sl_need(v_self, t_191, v_visitor, SL_BYTES("callback cannot be a worker context")));
(t_203 = sl_child(v_self, v_d, ((size_t)0)), sl_note_number(v_self, t_203, (v_filter ? ((size_t)2) : (v_chunks ? ((size_t)3) : ((size_t)1)))));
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
Bytes t_242;
Bytes t_239;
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
Bytes v_ctx = (t_188 = sl_spelling(v_self, v_visitor, ((size_t)0)), sl_arg_type(v_self, t_188, ((size_t)0)));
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
(t_246 = (t_242 = (t_239 = sl_spelling(v_self, v_accept, ((size_t)0)), sl_arg_type(v_self, t_239, ((size_t)0))), equal(t_242, v_ctx)), sl_need(v_self, t_246, v_accept, SL_BYTES("predicate and visitor need the same context")));
}
} else {
}
(t_261 = sl_child(v_self, v_id, ((size_t)1)), sl_check_as(v_self, t_261, SL_BYTES("Bytes"), v_fold, ((size_t)1)));
{
size_t v_i = ((size_t)2);
size_t stop = v_slot;
for (; v_i < stop; ++v_i) {
Bytes v_t = ((v_chunks && (v_i==((size_t)2))) ? SL_BYTES("u8") : (((v_joined && (v_i==((size_t)4))) || (v_walk && (v_i==((size_t)5)))) ? SL_BYTES("Bytes") : SL_BYTES("usize")));
(void)v_t;
(t_318 = sl_child(v_self, v_id, v_i), sl_check_as(v_self, t_318, v_t, v_fold, v_i));
}}
(t_333 = sl_child(v_self, v_id, v_slot), sl_check_as(v_self, t_333, v_ctx, v_fold, v_slot));
sl_note(v_self, v_id, (v_filter ? SL_BYTES("PathTree") : SL_BYTES("usize")));
}
}
static void sl_emit_visitors(Compiler * v_self, size_t v_program) {
(void)v_self;
(void)v_program;
Bytes t_27;
size_t t_39;
Bytes t_52;
bool t_65;
size_t t_71;
size_t t_82;
size_t t_94;
size_t t_113;
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(void)v_d;
if (((t_27 = sl_tag(v_self, v_d), equal(t_27, SL_BYTES("function"))) && (t_39 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_39!=((size_t)0))))) {
{
Bytes v_t = (t_52 = sl_spelling(v_self, v_d, ((size_t)0)), sl_arg_type(v_self, t_52, ((size_t)0)));
(void)v_t;
(t_65 = sl_shareable(v_self, v_t, sl_type_id(v_self, v_t)), t_71 = sl_child(v_self, v_d, ((size_t)1)), sl_need(v_self, t_65, t_71, SL_BYTES("mutable resource in visitor context")));
if (((t_82 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_82==((size_t)2))) || (t_94 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_94==((size_t)4))))) {
sl_render(v_self, v_d, SL_BYTES("static bool visit_$0(const void *context, Bytes path, size_t data) {\nreturn sl_$0(*(const "));
} else {
if (t_113 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_113==((size_t)3))) {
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
sl_write_type(v_self, sl_type_of(v_self, sl_child(v_self, v_id, (v_walk ? ((size_t)6) : (v_extra ? ((size_t)5) : ((size_t)4))))));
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
Bytes t_43;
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
v_found = (v_found || (t_43 = sl_tag(v_self, sl_child(v_self, v_params, v_i)), equal(t_43, SL_BYTES("exclusive"))));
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
Bytes t_81;
{
ty_0G0 t_99 = v_d;
switch (t_99.tag) {
case 1: {
return false;
}
case 2: {
ty_NodeId v_node = t_99.data.p_Some;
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
v_found = (t_81 = sl_tag(v_self, v_g), equal(t_81, SL_BYTES("exclusive")));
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
static void sl_check_place(Compiler * v_self, size_t v_id, Bytes v_want, Bytes v_callee, size_t v_position) {
(void)v_self;
(void)v_id;
(void)v_want;
(void)v_callee;
(void)v_position;
bool t_24;
Bytes t_20;
bool t_50;
ty_Span t_87;
bool t_131;
Bytes t_126;
size_t t_137;
Bytes t_173;
bool t_196;
size_t t_202;
ty_Span t_226;
{
(t_24 = (t_20 = sl_tag(v_self, v_id), equal(t_20, SL_BYTES("borrow_mut"))), sl_need(v_self, t_24, v_id, SL_BYTES("expected an explicit mut argument")));
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)0));
(void)v_name;
Bytes v_t = sl_local_type(v_self, v_name);
(void)v_t;
(t_50 = !equal(v_t, SL_BYTES("")), sl_need(v_self, t_50, v_id, SL_BYTES("unknown local")));
if ((equal(v_t, SL_BYTES("loan ByteVec")) || sl_vector_loan(v_t))) {
{
v_t = sl_read_type(v_t);
}
} else {
}
if ((!sl_writable(v_self, v_name))) {
(t_87 = sl_source_span(v_self, sl_NodeId(v_id)), sl_report(v_self, t_87, SL_BYTES("borrow_mode"), SL_BYTES("cannot borrow an immutable place"), SL_BYTES("mut"), v_t, v_callee, v_position));
} else {
}
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_type_id(v_self, v_t);
(void)v_d;
(t_131 = ((v_d!=((size_t)0)) && (t_126 = sl_tag(v_self, v_d), equal(t_126, SL_BYTES("record")))), t_137 = sl_child(v_self, v_id, v_i), sl_need(v_self, t_131, t_137, SL_BYTES("expected a writable record field")));
Bytes v_field = sl_spelling(v_self, v_id, v_i);
(void)v_field;
v_t = SL_BYTES("");
{
size_t v_j = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_j < stop; ++v_j) {
size_t v_f = sl_child(v_self, v_d, v_j);
(void)v_f;
if ((t_173 = sl_spelling(v_self, v_f, ((size_t)0)), equal(t_173, v_field))) {
{
v_t = sl_spelling(v_self, v_f, ((size_t)1));
}
} else {
}
}}
(t_196 = !equal(v_t, SL_BYTES("")), t_202 = sl_child(v_self, v_id, v_i), sl_need(v_self, t_196, t_202, SL_BYTES("unknown field")));
}}
if ((!equal(v_want, SL_BYTES("")) && !equal(v_t, v_want))) {
(t_226 = sl_source_span(v_self, sl_NodeId(v_id)), sl_report(v_self, t_226, SL_BYTES("argument_type"), SL_BYTES("writable argument type mismatch"), v_want, v_t, v_callee, v_position));
} else {
}
sl_note(v_self, v_id, v_t);
}
}
static size_t sl_path_parts(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
return (equal(v_k, SL_BYTES("project")) ? sl_projection_parts(sl_path_parts(v_self, sl_child(v_self, v_id, ((size_t)0)))) : (((equal(v_k, SL_BYTES("field")) || equal(v_k, SL_BYTES("length"))) || equal(v_k, SL_BYTES("borrow_mut"))) ? sl_arity(v_self, v_id) : (equal(v_k, SL_BYTES("variable")) ? ((size_t)1) : ((size_t)0))));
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
Bytes t_14;
size_t t_46;
size_t t_51;
return ((t_14 = sl_tag(v_self, v_id), !equal(t_14, SL_BYTES("project"))) ? sl_spelling(v_self, v_id, v_index) : ((v_index==sub(v_total, ((size_t)1))) ? sl_spelling(v_self, v_id, ((size_t)1)) : (t_46 = sl_child(v_self, v_id, ((size_t)0)), t_51 = sub(v_total, ((size_t)1)), sl_part(v_self, t_46, t_51, v_index))));
}
static void sl_check_disjoint(Compiler * v_self, size_t v_loan, size_t v_id) {
(void)v_self;
(void)v_loan;
(void)v_id;
Bytes t_57;
Bytes t_136;
Bytes t_149;
ty_Span t_193;
Bytes t_205;
{
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
size_t v_n = sl_path_parts(v_self, v_id);
(void)v_n;
bool v_overlap = (v_n>((size_t)0));
(void)v_overlap;
if (v_overlap) {
{
{
size_t v_i = ((size_t)0);
size_t stop = ((v_n<sl_arity(v_self, v_loan)) ? v_n : sl_arity(v_self, v_loan));
for (; v_i < stop; ++v_i) {
if ((t_57 = sl_part(v_self, v_id, v_n, v_i), !equal(t_57, sl_spelling(v_self, v_loan, v_i)))) {
{
v_overlap = false;
}
} else {
}
}}
}
} else {
{
Bytes v_name = sl_spelling(v_self, v_loan, ((size_t)0));
(void)v_name;
if ((equal(v_k, SL_BYTES("slice")) || equal(v_k, SL_BYTES("index")))) {
{
v_overlap = equal(v_name, sl_spelling(v_self, v_id, ((size_t)0)));
}
} else {
if (((((equal(v_k, SL_BYTES("call")) && equal(v_name, SL_BYTES("self"))) && (!sl_parallel_fold(sl_spelling(v_self, v_id, ((size_t)0))))) && (t_136 = sl_spelling(v_self, v_id, ((size_t)0)), !equal(t_136, SL_BYTES("move")))) && (t_149 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), !equal(t_149, SL_BYTES("result_case"))))) {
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
(t_193 = sl_source_span(v_self, sl_NodeId(v_id)), t_205 = sl_spelling(v_self, v_loan, ((size_t)0)), sl_report(v_self, t_193, SL_BYTES("loan_conflict"), SL_BYTES("overlapping access to a mutable argument"), SL_BYTES(""), t_205, SL_BYTES(""), ((size_t)0)));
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
Bytes t_13;
bool v_found = (t_13 = sl_tag(v_self, v_id), equal(t_13, SL_BYTES("return")));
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
Bytes t_27;
size_t t_38;
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_params, v_i);
(void)v_g;
if ((t_27 = sl_tag(v_self, v_g), equal(t_27, SL_BYTES("exclusive")))) {
{
{
size_t v_j = ((size_t)0);
size_t stop = (t_38 = sl_arity(v_self, v_g), sub(t_38, ((size_t)1)));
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
Bytes t_12;
size_t t_20;
Bytes t_33;
Bytes t_46;
Bytes t_61;
size_t t_58;
return (((((t_12 = sl_tag(v_self, v_id), equal(t_12, SL_BYTES("call"))) && (t_20 = sl_arity(v_self, v_id), (t_20==((size_t)2)))) && (t_33 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_33, SL_BYTES("result_case")))) && (t_46 = sl_original(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_46, SL_BYTES("Ok")))) && (t_61 = (t_58 = sl_type_id(v_self, sl_type_of(v_self, v_id)), sl_spelling(v_self, t_58, ((size_t)1))), equal(t_61, SL_BYTES("Unit"))));
}
static bool sl_needs_steps(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_19;
bool v_found = false;
(void)v_found;
if ((!sl_compiler_mode(v_self))) {
{
v_found = ((t_19 = sl_tag(v_self, v_id), equal(t_19, SL_BYTES("try"))) || sl_unit_success(v_self, v_id));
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
static void sl_prepare_choice(Compiler * v_self, size_t v_id, Bytes v_k) {
(void)v_self;
(void)v_id;
(void)v_k;
{
sl_prepare(v_self, sl_child(v_self, v_id, ((size_t)0)));
sl_render(v_self, v_id, SL_BYTES("$T $i;\nif $\077 {\n"));
if (equal(v_k, SL_BYTES("either"))) {
sl_render(v_self, v_id, SL_BYTES("$i = true;\n"));
} else {
sl_choose_value(v_self, v_id, ((size_t)1));
}
sl_write(v_self, SL_BYTES("} else {\n"));
if (equal(v_k, SL_BYTES("both"))) {
sl_render(v_self, v_id, SL_BYTES("$i = false;\n"));
} else {
sl_choose_value(v_self, v_id, (equal(v_k, SL_BYTES("either")) ? ((size_t)1) : ((size_t)2)));
}
sl_write(v_self, SL_BYTES("}\n"));
}
}
static void sl_prepare_try(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_55;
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
if ((t_55 = sl_type_of(v_self, v_id), !equal(t_55, SL_BYTES("Unit")))) {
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
Bytes t_86;
{
if (sl_needs_steps(v_self, v_id)) {
{
Bytes v_k = sl_tag(v_self, v_id);
(void)v_k;
if (equal(v_k, SL_BYTES("try"))) {
sl_prepare_try(v_self, v_id);
} else {
if (((equal(v_k, SL_BYTES("branch")) || equal(v_k, SL_BYTES("both"))) || equal(v_k, SL_BYTES("either")))) {
sl_prepare_choice(v_self, v_id, v_k);
} else {
{
if (sl_unit_success(v_self, v_id)) {
sl_write_stmt(v_self, sl_child(v_self, v_id, ((size_t)1)));
} else {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
sl_prepare_operand(v_self, v_id, v_i);
}}
}
}
if ((t_86 = sl_type_of(v_self, v_id), !equal(t_86, SL_BYTES("Unit")))) {
sl_render(v_self, v_id, SL_BYTES("$T $i = "));
} else {
}
sl_write_expr(v_self, v_id);
sl_write(v_self, SL_BYTES(";\n"));
}
}
}
}
} else {
}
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
bool t_109;
Bytes t_96;
size_t t_104;
bool t_138;
Bytes t_130;
size_t t_127;
bool t_221;
Bytes t_209;
size_t t_227;
{
Bytes v_name = sl_spelling(v_self, v_d, ((size_t)0));
(void)v_name;
(t_21 = sl_nominal_name(v_self, v_name), sl_need(v_self, t_21, v_d, SL_BYTES("reserved type name")));
(t_35 = (t_31 = sl_type_id(v_self, v_name), (t_31==v_d)), sl_need(v_self, t_35, v_d, SL_BYTES("duplicate type")));
(t_49 = (t_45 = sl_arity(v_self, v_d), (t_45>((size_t)1))), sl_need(v_self, t_49, v_d, SL_BYTES("record needs a field")));
bool v_state = sl_state_type(v_self, v_name);
(void)v_state;
if ((!v_state)) {
(t_70 = sl_child(v_self, v_d, ((size_t)0)), sl_register(v_self, t_70, v_name, false));
} else {
}
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, v_i);
(void)v_f;
(t_109 = ((t_96 = sl_tag(v_self, v_f), equal(t_96, SL_BYTES("field_decl"))) && (t_104 = sl_arity(v_self, v_f), (t_104==((size_t)2)))), sl_need(v_self, t_109, v_f, SL_BYTES("expected a plain record field")));
{
size_t v_j = ((size_t)1);
size_t stop = v_i;
for (; v_j < stop; ++v_j) {
(t_138 = (t_130 = (t_127 = sl_child(v_self, v_d, v_j), sl_spelling(v_self, t_127, ((size_t)0))), !equal(t_130, sl_spelling(v_self, v_f, ((size_t)0)))), sl_need(v_self, t_138, v_f, SL_BYTES("duplicate field")));
}}
Bytes v_t = sl_spelling(v_self, v_f, ((size_t)1));
(void)v_t;
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
sl_unavailable(v_self, sl_child(v_self, v_f, ((size_t)1)));
} else {
}
size_t v_dep = sl_type_id(v_self, v_t);
(void)v_dep;
(t_221 = (((sl_scalar(v_self, v_t) || sl_resource(v_t)) || (v_state && sl_vector(v_t))) || ((((v_dep!=((size_t)0)) && (!sl_state_type(v_self, v_t))) && (t_209 = sl_tag(v_self, v_dep), !equal(t_209, SL_BYTES("callback")))) && (!sl_owner_result(v_self, v_t)))), t_227 = sl_child(v_self, v_f, ((size_t)1)), sl_need(v_self, t_221, t_227, SL_BYTES("unsupported field type")));
sl_note_number(v_self, v_f, v_dep);
if ((!v_state)) {
sl_parameter(v_self, v_t);
} else {
}
}}
}
}
static void sl_check_field(Compiler * v_self, size_t v_id, bool v_nested) {
(void)v_self;
(void)v_id;
(void)v_nested;
Bytes t_38;
bool t_102;
Bytes t_135;
bool t_175;
Bytes t_170;
Bytes t_201;
bool t_229;
Bytes t_225;
{
size_t v_base = sl_child(v_self, v_id, ((size_t)0));
(void)v_base;
if ((v_nested && sl_state_field(v_self, v_base))) {
sl_check_field(v_self, v_base, false);
} else {
if (v_nested) {
{
Bytes v_t = ((t_38 = sl_tag(v_self, v_base), equal(t_38, SL_BYTES("variable"))) ? sl_read_type(sl_local_type(v_self, sl_spelling(v_self, v_base, ((size_t)0)))) : SL_BYTES(""));
(void)v_t;
sl_check(v_self, v_base, ((sl_view_type(v_t) || sl_vector(v_t)) ? v_t : SL_BYTES("")));
}
} else {
sl_note(v_self, v_base, sl_read_type(sl_local_type(v_self, sl_text(v_self, v_base))));
}
}
Bytes v_t = sl_type_of(v_self, v_base);
(void)v_t;
(t_102 = !equal(v_t, SL_BYTES("")), sl_need(v_self, t_102, v_base, SL_BYTES("unknown local")));
size_t v_field = sl_child(v_self, v_id, ((size_t)1));
(void)v_field;
if ((((equal(v_t, SL_BYTES("Bytes")) || sl_view_type(v_t)) || sl_vector(v_t)) && (t_135 = sl_text(v_self, v_field), equal(t_135, SL_BYTES("len"))))) {
sl_note(v_self, v_id, SL_BYTES("usize"));
} else {
{
size_t v_d = sl_type_id(v_self, (sl_context_type(v_t) ? SL_BYTES("CompilerState") : v_t));
(void)v_d;
(t_175 = ((v_d!=((size_t)0)) && (t_170 = sl_tag(v_self, v_d), equal(t_170, SL_BYTES("record")))), sl_need(v_self, t_175, v_field, SL_BYTES("expected a record")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, v_i);
(void)v_f;
if ((t_201 = sl_spelling(v_self, v_f, ((size_t)0)), equal(t_201, sl_text(v_self, v_field)))) {
sl_note(v_self, v_id, sl_spelling(v_self, v_f, ((size_t)1)));
} else {
}
}}
(t_229 = (t_225 = sl_type_of(v_self, v_id), !equal(t_225, SL_BYTES(""))), sl_need(v_self, t_229, v_field, SL_BYTES("unknown field")));
}
}
}
}
static Bytes sl_field_format(const Compiler * v_self, size_t v_id, bool v_nested) {
(void)v_self;
(void)v_id;
(void)v_nested;
Bytes t_36;
return (sl_context_type(sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0)))) ? (v_nested ? SL_BYTES("($0)->f_$1") : SL_BYTES("v_$0->f_$1")) : ((((t_36 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_36, SL_BYTES("Bytes"))) || sl_view_type(sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))))) || sl_vector(sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))))) ? (v_nested ? SL_BYTES("($0).len") : SL_BYTES("v_$0.len")) : (v_nested ? SL_BYTES("($0).f_$1") : SL_BYTES("v_$0.f_$1"))));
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
sl_write_type(v_self, sl_spelling(v_self, v_f, ((size_t)1)));
sl_render(v_self, v_f, SL_BYTES(" f_$0;\n"));
}}
sl_render(v_self, v_d, SL_BYTES("} ty_$0;\n"));
if ((!sl_state_type(v_self, sl_spelling(v_self, v_d, ((size_t)0))))) {
sl_emit_record_constructor(v_self, v_d);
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
sl_write_type(v_self, sl_spelling(v_self, v_f, ((size_t)1)));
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
Bytes t_13;
return ((t_13 = sl_tag(v_self, v_d), equal(t_13, SL_BYTES("type_apply"))) ? sl_type_id(v_self, sl_spelling(v_self, v_d, v_i)) : sl_number_of(v_self, sl_child(v_self, v_d, v_i)));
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
Bytes t_13;
bool t_86;
size_t t_82;
size_t t_92;
size_t t_128;
bool t_199;
size_t t_195;
size_t t_205;
bool t_241;
bool t_282;
size_t t_296;
{
bool v_record = (t_13 = sl_tag(v_self, v_d), equal(t_13, SL_BYTES("record")));
(void)v_record;
bool v_state = (v_record && sl_state_type(v_self, sl_spelling(v_self, v_d, ((size_t)0))));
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
Bytes v_t = sl_member_type(v_self, v_d, v_i);
(void)v_t;
if ((v_state && (v_dep!=((size_t)0)))) {
(t_86 = (t_82 = sl_number_of(v_self, sl_child(v_self, v_dep, ((size_t)0))), (t_82==((size_t)0))), t_92 = sl_child(v_self, v_d, v_i), sl_need(v_self, t_86, t_92, SL_BYTES("compiler state cannot contain nested handles")));
} else {
}
if ((!sl_shareable(v_self, v_t, v_dep))) {
{
v_shared = false;
}
} else {
}
if ((sl_resource(v_t) || ((v_dep!=((size_t)0)) && (t_128 = sl_number_of(v_self, sl_child(v_self, v_dep, ((size_t)0))), (t_128!=((size_t)0)))))) {
{
v_handles = true;
}
} else {
}
size_t v_size = ((v_dep!=((size_t)0)) ? sl_number_of(v_self, v_dep) : ((equal(v_t, SL_BYTES("f64")) || equal(v_t, SL_BYTES("FileMapping"))) ? ((size_t)4) : (equal(v_t, SL_BYTES("Bytes")) ? ((size_t)2) : (sl_owner(v_t) ? ((size_t)3) : ((size_t)1)))));
(void)v_size;
if (v_record) {
{
(t_199 = (v_size<=(t_195 = sl_record_limit(v_self), sub(t_195, v_words))), t_205 = sl_child(v_self, v_d, v_i), sl_need(v_self, t_199, t_205, SL_BYTES("record layout too large")));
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
(t_241 = (v_words<sl_record_limit(v_self)), sl_need(v_self, t_241, v_d, SL_BYTES("union layout too large")));
v_words = add(v_words, ((size_t)1));
}
} else {
}
sl_note_number(v_self, v_d, v_words);
size_t v_usage = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0)));
(void)v_usage;
if (v_usage!=((size_t)0)) {
(t_282 = (!v_handles), sl_need(v_self, t_282, v_usage, SL_BYTES("a vector element cannot contain a resource handle")));
} else {
}
(t_296 = sl_child(v_self, v_d, ((size_t)0)), sl_note_number(v_self, t_296, ((!v_shared) ? ((size_t)1) : (v_handles ? ((size_t)2) : ((size_t)0)))));
}
}
static void sl_emit_layouts(Compiler * v_self, size_t v_file) {
(void)v_self;
(void)v_file;
Bytes t_97;
Bytes t_105;
size_t t_114;
size_t t_123;
Bytes t_135;
Bytes t_191;
{
size_t v_start = (sl_compiler_mode(v_self) ? ((size_t)1) : ((size_t)0));
(void)v_start;
size_t v_left = ((size_t)0);
(void)v_left;
{
size_t v_i = v_start;
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
Bytes v_k = sl_tag(v_self, sl_child(v_self, v_file, v_i));
(void)v_k;
if ((!equal(v_k, SL_BYTES("function")) && !equal(v_k, SL_BYTES("callback")))) {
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
if ((((t_97 = sl_tag(v_self, v_d), !equal(t_97, SL_BYTES("function"))) && (t_105 = sl_tag(v_self, v_d), !equal(t_105, SL_BYTES("callback")))) && (t_114 = sl_number_of(v_self, v_d), (t_114==((size_t)0))))) {
{
if (t_123 = sl_blocked_by(v_self, v_d), (t_123==((size_t)0))) {
{
sl_measure_layout(v_self, v_d);
if ((t_135 = sl_tag(v_self, v_d), equal(t_135, SL_BYTES("record")))) {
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
sl_error_at(v_self, v_blocked, ((t_191 = sl_tag(v_self, v_blocked), equal(t_191, SL_BYTES("record"))) ? SL_BYTES("recursive record layout") : SL_BYTES("recursive union layout")));
}
} else {
}
require(v_left < before, "loop measure did not decrease");
}
}
}
static bool sl_result_key(Bytes v_t) {
(void)v_t;
return sl_starts_with(v_t, ((size_t)0), SL_BYTES("0R"));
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
Bytes v_t = sl_spelling(v_self, v_d, v_i);
(void)v_t;
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
sl_unavailable(v_self, sl_child(v_self, v_d, v_i));
} else {
}
(t_62 = (((equal(v_t, SL_BYTES("Unit")) || sl_owner(v_t)) && (v_i==((size_t)1))) || sl_value_type(v_self, v_t)), t_68 = sl_child(v_self, v_d, v_i), sl_need(v_self, t_62, t_68, SL_BYTES("unsupported Result payload")));
}}
}
}
static bool sl_needs_context(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_12;
Bytes t_20;
Bytes t_43;
return ((t_12 = sl_tag(v_self, v_id), equal(t_12, SL_BYTES("number"))) || (((t_20 = sl_tag(v_self, v_id), equal(t_20, SL_BYTES("call"))) && sl_result_case(sl_original(v_self, sl_child(v_self, v_id, ((size_t)0))))) && (t_43 = sl_result_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))), equal(t_43, SL_BYTES("")))));
}
static void sl_check_constructor(Compiler * v_self, size_t v_id, Bytes v_t) {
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
Bytes v_payload = (t_35 = sl_type_id(v_self, v_t), sl_spelling(v_self, t_35, (v_success ? ((size_t)1) : ((size_t)2))));
(void)v_payload;
(t_69 = ((t_49 = sl_arity(v_self, v_id), (t_49==((size_t)2))) || (equal(v_payload, SL_BYTES("Unit")) && (t_63 = sl_arity(v_self, v_id), (t_63==((size_t)1))))), sl_need(v_self, t_69, v_id, SL_BYTES("wrong number of constructor arguments")));
if (t_78 = sl_arity(v_self, v_id), (t_78==((size_t)2))) {
{
if (sl_owner(v_payload)) {
sl_error_at(v_self, v_id, SL_BYTES("owned Ok must be a direct return"));
} else {
if (equal(v_payload, SL_BYTES("Unit"))) {
{
Bytes v_k = sl_tag(v_self, sl_child(v_self, v_id, ((size_t)1)));
(void)v_k;
(t_136 = (((equal(v_k, SL_BYTES("unit")) || equal(v_k, SL_BYTES("call"))) || equal(v_k, SL_BYTES("try"))) || equal(v_k, SL_BYTES("method"))), t_142 = sl_child(v_self, v_id, ((size_t)1)), sl_need(v_self, t_136, t_142, SL_BYTES("expected a Unit expression")));
sl_check_stmt(v_self, sl_child(v_self, v_id, ((size_t)1)));
if (equal(v_k, SL_BYTES("call"))) {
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
sl_note(v_self, v_site, SL_BYTES("result_case"));
sl_note(v_self, v_id, v_t);
}
}
static void sl_check_try(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_14;
ty_Span t_50;
ty_Span t_75;
size_t t_100;
ty_Span t_125;
{
Bytes v_result = (t_14 = sl_number_of(v_self, v_id), sl_spelling(v_self, t_14, ((size_t)2)));
(void)v_result;
size_t v_input = sl_child(v_self, v_id, ((size_t)0));
(void)v_input;
sl_check(v_self, v_input, SL_BYTES(""));
Bytes v_source = sl_type_of(v_self, v_input);
(void)v_source;
if ((!sl_result_key(v_result))) {
(t_50 = sl_source_span(v_self, sl_NodeId(v_id)), sl_report(v_self, t_50, SL_BYTES("expected_result"), SL_BYTES("\077 requires a Result return type"), SL_BYTES("Result[T,E]"), v_result, SL_BYTES(""), ((size_t)0)));
} else {
if ((!sl_result_key(v_source))) {
(t_75 = sl_source_span(v_self, sl_NodeId(v_input)), sl_report(v_self, t_75, SL_BYTES("expected_result"), SL_BYTES("\077 requires a Result operand"), SL_BYTES("Result[T,E]"), v_source, SL_BYTES(""), ((size_t)0)));
} else {
{
size_t v_d = sl_type_id(v_self, v_source);
(void)v_d;
Bytes v_expected = (t_100 = sl_type_id(v_self, v_result), sl_spelling(v_self, t_100, ((size_t)2)));
(void)v_expected;
Bytes v_actual = sl_spelling(v_self, v_d, ((size_t)2));
(void)v_actual;
if (!equal(v_expected, v_actual)) {
(t_125 = sl_source_span(v_self, sl_NodeId(v_id)), sl_report(v_self, t_125, SL_BYTES("error_type"), SL_BYTES("\077 cannot change the error type"), v_expected, v_actual, SL_BYTES(""), ((size_t)0)));
} else {
}
sl_note(v_self, v_id, sl_spelling(v_self, v_d, ((size_t)1)));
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
bool v_unit = (v_ok && (t_35 = (t_32 = sl_type_id(v_self, sl_type_of(v_self, v_id)), sl_spelling(v_self, t_32, ((size_t)1))), equal(t_35, SL_BYTES("Unit"))));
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
static bool sl_state_type(const Compiler * v_self, Bytes v_t) {
(void)v_self;
(void)v_t;
return (equal(v_t, SL_BYTES("CompilerState")) && sl_hosted(v_self));
}
static bool sl_hosted(const Compiler * v_self) {
(void)v_self;
Bytes t_11;
return (sl_compiler_mode(v_self) && (t_11 = sl_result_type(v_self, SL_BYTES("baseline")), equal(t_11, SL_BYTES("in Compiler"))));
}
static bool sl_context_type(Bytes v_t) {
(void)v_t;
return (equal(v_t, SL_BYTES("in Compiler")) || equal(v_t, SL_BYTES("in Parser")));
}
static bool sl_state_field(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
Bytes t_12;
return ((t_12 = sl_tag(v_self, v_n), equal(t_12, SL_BYTES("field"))) && sl_context_type(sl_read_type(sl_local_type(v_self, sl_spelling(v_self, v_n, ((size_t)0))))));
}
static void sl_host_member(Compiler * v_self, size_t v_id, Bytes v_record, Bytes v_field, Bytes v_ty) {
(void)v_self;
(void)v_id;
(void)v_record;
(void)v_field;
(void)v_ty;
bool t_35;
Bytes t_30;
Bytes t_64;
bool t_79;
Bytes t_75;
{
size_t v_d = sl_type_id(v_self, v_record);
(void)v_d;
(t_35 = ((v_d!=((size_t)0)) && (t_30 = sl_tag(v_self, v_d), equal(t_30, SL_BYTES("record")))), sl_need(v_self, t_35, v_id, SL_BYTES("expected a compiler host record")));
bool v_found = false;
(void)v_found;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_item = sl_child(v_self, v_d, v_i);
(void)v_item;
if ((t_64 = sl_spelling(v_self, v_item, ((size_t)0)), equal(t_64, v_field))) {
{
(t_79 = (t_75 = sl_spelling(v_self, v_item, ((size_t)1)), equal(t_75, v_ty)), sl_need(v_self, t_79, v_item, SL_BYTES("incorrect compiler host field type")));
v_found = true;
}
} else {
}
}}
sl_need(v_self, v_found, v_d, SL_BYTES("missing compiler host field"));
}
}
static bool sl_tree_entry(const Compiler * v_self, Bytes v_name, Bytes v_context, Bytes v_last) {
(void)v_self;
(void)v_name;
(void)v_context;
(void)v_last;
Bytes t_14;
size_t t_22;
Bytes t_33;
Bytes t_44;
Bytes t_55;
Bytes t_66;
Bytes t_77;
return (((((((t_14 = sl_result_type(v_self, v_name), equal(t_14, SL_BYTES("Unit"))) && (t_22 = sl_arg_count(v_self, v_name), (t_22==((size_t)5)))) && (t_33 = sl_arg_type(v_self, v_name, ((size_t)0)), equal(t_33, v_context))) && (t_44 = sl_arg_type(v_self, v_name, ((size_t)1)), equal(t_44, SL_BYTES("Bytes")))) && (t_55 = sl_arg_type(v_self, v_name, ((size_t)2)), equal(t_55, SL_BYTES("usize")))) && (t_66 = sl_arg_type(v_self, v_name, ((size_t)3)), equal(t_66, SL_BYTES("usize")))) && (t_77 = sl_arg_type(v_self, v_name, ((size_t)4)), equal(t_77, v_last)));
}
static void sl_check_host(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
bool t_90;
Bytes t_58;
size_t t_67;
Bytes t_76;
size_t t_85;
{
(t_90 = (((((((((sl_entry(v_self, SL_BYTES("run_request"), SL_BYTES("mut Compiler")) && sl_entry(v_self, SL_BYTES("start_parser"), SL_BYTES("mut Parser"))) && sl_entry(v_self, SL_BYTES("enter"), SL_BYTES("mut Parser"))) && sl_entry(v_self, SL_BYTES("leave"), SL_BYTES("mut Parser"))) && sl_tree_entry(v_self, SL_BYTES("store_node"), SL_BYTES("mut Compiler"), SL_BYTES("usize"))) && sl_tree_entry(v_self, SL_BYTES("syntax_issue"), SL_BYTES("mut Compiler"), SL_BYTES("Bytes"))) && (t_58 = sl_result_type(v_self, SL_BYTES("read_options")), equal(t_58, SL_BYTES("Settings")))) && (t_67 = sl_arg_count(v_self, SL_BYTES("read_options")), (t_67==((size_t)0)))) && (t_76 = sl_result_type(v_self, SL_BYTES("frame_size")), equal(t_76, SL_BYTES("usize")))) && (t_85 = sl_arg_count(v_self, SL_BYTES("frame_size")), (t_85==((size_t)0)))), sl_need(v_self, t_90, v_id, SL_BYTES("invalid compiler host interface")));
sl_host_member(v_self, v_id, SL_BYTES("CompilerState"), SL_BYTES("config"), SL_BYTES("Settings"));
sl_host_member(v_self, v_id, SL_BYTES("CompilerState"), SL_BYTES("source"), SL_BYTES("Bytes"));
sl_host_member(v_self, v_id, SL_BYTES("CompilerState"), SL_BYTES("output"), SL_BYTES("Buffer"));
sl_host_member(v_self, v_id, SL_BYTES("CompilerState"), SL_BYTES("saved_output"), SL_BYTES("Bytes"));
sl_host_member(v_self, v_id, SL_BYTES("Settings"), SL_BYTES("session"), SL_BYTES("Bool"));
sl_host_member(v_self, v_id, SL_BYTES("SourceRead"), SL_BYTES("fault"), SL_BYTES("usize"));
sl_host_member(v_self, v_id, SL_BYTES("SourceRead"), SL_BYTES("data"), SL_BYTES("Bytes"));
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
Bytes v_t = sl_local_type(v_self, sl_spelling(v_self, v_n, ((size_t)0)));
(void)v_t;
(t_52 = (((!v_writing) || equal(v_t, SL_BYTES("mut Compiler"))) || equal(v_t, SL_BYTES("mut Parser"))), sl_need(v_self, t_52, v_n, SL_BYTES("read-only compiler context")));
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
(t_24 = sl_vector(sl_type_of(v_self, v_n)), sl_need(v_self, t_24, v_n, SL_BYTES("expected a compiler table")));
}
}
static void sl_check_state_handle(Compiler * v_self, size_t v_id, Bytes v_callee, size_t v_argument) {
(void)v_self;
(void)v_id;
(void)v_callee;
(void)v_argument;
Bytes t_19;
bool t_106;
{
Bytes v_mode = ((t_19 = sl_tag(v_self, v_id), equal(t_19, SL_BYTES("field"))) ? sl_local_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))) : SL_BYTES(""));
(void)v_mode;
bool v_map_read = (((equal(v_callee, SL_BYTES("map_get")) || equal(v_callee, SL_BYTES("map_has"))) || equal(v_callee, SL_BYTES("map_len"))) || equal(v_callee, SL_BYTES("map_key")));
(void)v_map_read;
bool v_buffer_read = (equal(v_callee, SL_BYTES("buf_size")) || equal(v_callee, SL_BYTES("buf_bytes")));
(void)v_buffer_read;
(t_106 = ((equal(v_mode, SL_BYTES("mut Compiler")) || equal(v_mode, SL_BYTES("mut Parser"))) || ((v_argument==((size_t)1)) && (v_map_read || v_buffer_read))), sl_need(v_self, t_106, v_id, SL_BYTES("cannot expose a handle from a read-only compiler context")));
}
}
static void sl_check_slot(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
size_t t_28;
{
size_t v_field = sl_child(v_self, v_id, ((size_t)0));
(void)v_field;
sl_check_table(v_self, v_field, false);
(t_28 = sl_child(v_self, v_id, ((size_t)1)), sl_check(v_self, t_28, SL_BYTES("usize")));
sl_check_table_index(v_self, v_field, sl_child(v_self, v_id, ((size_t)1)));
sl_note(v_self, v_id, sl_element(sl_type_of(v_self, v_field)));
}
}
static void sl_check_table_index(Compiler * v_self, size_t v_table, size_t v_id) {
(void)v_self;
(void)v_table;
(void)v_id;
Bytes t_13;
Bytes t_25;
{
if (((t_13 = sl_tag(v_self, v_id), equal(t_13, SL_BYTES("method"))) && (t_25 = sl_tag(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_25, SL_BYTES("field"))))) {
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
Bytes t_36;
Bytes t_48;
size_t t_68;
bool t_86;
size_t t_82;
bool t_125;
Bytes t_113;
{
(t_11 = sl_hosted(v_self), sl_need(v_self, t_11, v_id, SL_BYTES("fields and slices are read-only")));
size_t v_place = sl_child(v_self, v_id, ((size_t)0));
(void)v_place;
size_t v_value = sl_child(v_self, v_id, ((size_t)1));
(void)v_value;
if (((t_36 = sl_tag(v_self, v_place), equal(t_36, SL_BYTES("project"))) && (t_48 = sl_tag(v_self, sl_child(v_self, v_place, ((size_t)0))), equal(t_48, SL_BYTES("slot_index"))))) {
{
size_t v_slot = sl_child(v_self, v_place, ((size_t)0));
(void)v_slot;
(t_68 = sl_child(v_self, v_slot, ((size_t)0)), sl_check_table(v_self, t_68, true));
sl_check_field(v_self, v_place, true);
(t_86 = (t_82 = sl_type_id(v_self, sl_type_of(v_self, v_slot)), (t_82!=((size_t)0))), sl_need(v_self, t_86, v_place, SL_BYTES("expected a table of records")));
}
} else {
sl_check_state_field(v_self, v_place, true);
}
Bytes v_t = sl_type_of(v_self, v_place);
(void)v_t;
if (sl_vector(v_t)) {
{
(t_125 = ((t_113 = sl_tag(v_self, v_value), equal(t_113, SL_BYTES("call"))) && (!sl_named_call(v_self, v_value, SL_BYTES("move")))), sl_need(v_self, t_125, v_value, SL_BYTES("expected a fresh compiler table")));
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
Bytes t_21;
{
size_t v_place = sl_child(v_self, v_id, ((size_t)0));
(void)v_place;
bool v_record = (t_21 = sl_tag(v_self, v_place), equal(t_21, SL_BYTES("project")));
(void)v_record;
size_t v_slot = sl_child(v_self, v_place, ((size_t)0));
(void)v_slot;
Bytes v_t = sl_type_of(v_self, v_place);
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
sl_write_type(v_self, sl_type_of(v_self, v_slot));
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
size_t v_d = sl_type_id(v_self, SL_BYTES("CompilerState"));
(void)v_d;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, v_i);
(void)v_f;
if (sl_vector(sl_spelling(v_self, v_f, ((size_t)1)))) {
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
Bytes t_16;
Bytes t_26;
Bytes t_35;
Bytes t_46;
size_t t_58;
if (((((t_16 = sl_tag(v_self, v_cursor), equal(t_16, SL_BYTES("variable"))) && (t_26 = sl_spelling(v_self, v_cursor, ((size_t)0)), equal(t_26, v_index))) && (t_35 = sl_tag(v_self, v_one), equal(t_35, SL_BYTES("number")))) && (t_46 = sl_spelling(v_self, v_one, ((size_t)0)), equal(t_46, SL_BYTES("1"))))) {
(t_58 = sl_child(v_self, v_one, ((size_t)0)), sl_note_number(v_self, t_58, ((size_t)1)));
} else {
}
}
static void sl_mark_next_body(Compiler * v_self, size_t v_id, Bytes v_index) {
(void)v_self;
(void)v_id;
(void)v_index;
Bytes t_15;
size_t t_68;
{
if ((t_15 = sl_tag(v_self, v_id), equal(t_15, SL_BYTES("add")))) {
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
(t_68 = sl_child(v_self, v_id, v_j), sl_mark_next_body(v_self, t_68, v_index));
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
Bytes t_12;
size_t t_24;
return ((t_12 = sl_tag(v_self, v_id), equal(t_12, SL_BYTES("number"))) && (t_24 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), (t_24==((size_t)1))));
}
static bool sl_proven_next(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
return (sl_marked_one(v_self, sl_child(v_self, v_id, ((size_t)0))) || sl_marked_one(v_self, sl_child(v_self, v_id, ((size_t)1))));
}
static bool sl_scalar(const Compiler * v_self, Bytes v_t) {
(void)v_self;
(void)v_t;
return ((((equal(v_t, SL_BYTES("usize")) || equal(v_t, SL_BYTES("u8"))) || equal(v_t, SL_BYTES("Bool"))) || equal(v_t, SL_BYTES("Bytes"))) || (equal(v_t, SL_BYTES("f64")) && (!sl_compiler_mode(v_self))));
}
static bool sl_host_type(Bytes v_t) {
(void)v_t;
return ((equal(v_t, SL_BYTES("PathTree")) || equal(v_t, SL_BYTES("FileMapping"))) || equal(v_t, SL_BYTES("Input")));
}
static bool sl_resource(Bytes v_t) {
(void)v_t;
return (((((equal(v_t, SL_BYTES("Words")) || equal(v_t, SL_BYTES("Strings"))) || equal(v_t, SL_BYTES("Buffer"))) || equal(v_t, SL_BYTES("WordMap"))) || equal(v_t, SL_BYTES("Pattern"))) || sl_host_type(v_t));
}
static bool sl_nominal_name(const Compiler * v_self, Bytes v_t) {
(void)v_self;
(void)v_t;
return ((((((((((!equal(v_t, SL_BYTES("")) && (!sl_scalar(v_self, v_t))) && (!sl_resource(v_t))) && !equal(v_t, SL_BYTES("Unit"))) && !equal(v_t, SL_BYTES("Mark"))) && (!equal(v_t, SL_BYTES("Token")) || (!sl_compiler_mode(v_self)))) && !equal(v_t, SL_BYTES("Parser"))) && !equal(v_t, SL_BYTES("Compiler"))) && !equal(v_t, SL_BYTES("f64"))) && !equal(v_t, SL_BYTES("Vec"))) && (!sl_scoped_type(v_t)));
}
static size_t sl_type_id(const Compiler * v_self, Bytes v_t) {
(void)v_self;
(void)v_t;
return (sl_nominal_name(v_self, v_t) ? sl_declaration_id(v_self, v_t, true) : ((size_t)0));
}
static size_t sl_sum_id(const Compiler * v_self, Bytes v_t) {
(void)v_self;
(void)v_t;
Bytes t_24;
Bytes t_32;
size_t v_d = sl_type_id(v_self, v_t);
(void)v_d;
return (((v_d!=((size_t)0)) && ((t_24 = sl_tag(v_self, v_d), equal(t_24, SL_BYTES("tags"))) || (t_32 = sl_tag(v_self, v_d), equal(t_32, SL_BYTES("type_apply"))))) ? v_d : ((size_t)0));
}
static Bytes sl_variant_name(const Compiler * v_self, size_t v_d, size_t v_i) {
(void)v_self;
(void)v_d;
(void)v_i;
Bytes t_13;
size_t t_35;
return ((t_13 = sl_tag(v_self, v_d), equal(t_13, SL_BYTES("type_apply"))) ? ((v_i==((size_t)1)) ? SL_BYTES("Ok") : SL_BYTES("Err")) : (t_35 = sl_child(v_self, v_d, v_i), sl_spelling(v_self, t_35, ((size_t)0))));
}
static Bytes sl_arm_name(const Compiler * v_self, size_t v_d, size_t v_arm) {
(void)v_self;
(void)v_d;
(void)v_arm;
Bytes t_13;
return ((t_13 = sl_tag(v_self, v_d), equal(t_13, SL_BYTES("type_apply"))) ? sl_original(v_self, sl_child(v_self, v_arm, ((size_t)0))) : sl_spelling(v_self, v_arm, ((size_t)0)));
}
static Bytes sl_member_type(const Compiler * v_self, size_t v_d, size_t v_i) {
(void)v_self;
(void)v_d;
(void)v_i;
Bytes t_13;
size_t t_31;
size_t t_44;
return ((t_13 = sl_tag(v_self, v_d), equal(t_13, SL_BYTES("type_apply"))) ? sl_spelling(v_self, v_d, v_i) : ((t_31 = sl_arity(v_self, sl_child(v_self, v_d, v_i)), (t_31==((size_t)1))) ? SL_BYTES("Unit") : (t_44 = sl_child(v_self, v_d, v_i), sl_spelling(v_self, t_44, ((size_t)1)))));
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
bool t_27;
bool t_41;
size_t t_37;
bool t_79;
Bytes t_66;
size_t t_74;
size_t t_88;
size_t t_99;
size_t t_109;
bool t_182;
Bytes t_170;
size_t t_197;
{
Bytes v_t = sl_spelling(v_self, v_d, ((size_t)0));
(void)v_t;
(t_27 = (sl_nominal_name(v_self, v_t) && (!sl_parallel_fold(v_t))), sl_need(v_self, t_27, v_d, SL_BYTES("reserved type name")));
(t_41 = (t_37 = sl_type_id(v_self, v_t), (t_37==v_d)), sl_need(v_self, t_41, v_d, SL_BYTES("duplicate type")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_v = sl_child(v_self, v_d, v_i);
(void)v_v;
(t_79 = ((t_66 = sl_tag(v_self, v_v), equal(t_66, SL_BYTES("variant"))) && (t_74 = sl_arity(v_self, v_v), (t_74<=((size_t)2)))), sl_need(v_self, t_79, v_v, SL_BYTES("expected a variant with at most one payload")));
if (t_88 = sl_template_of(v_self, v_d), (t_88==((size_t)0))) {
(t_99 = sl_child(v_self, v_v, ((size_t)0)), sl_register(v_self, t_99, v_t, false));
} else {
}
if (t_109 = sl_arity(v_self, v_v), (t_109==((size_t)2))) {
{
Bytes v_payload = sl_spelling(v_self, v_v, ((size_t)1));
(void)v_payload;
if ((sl_wasm_mode(v_self) && sl_host_type(v_payload))) {
sl_unavailable(v_self, sl_child(v_self, v_v, ((size_t)1)));
} else {
}
size_t v_dep = sl_type_id(v_self, v_payload);
(void)v_dep;
(t_182 = ((sl_scalar(v_self, v_payload) || sl_resource(v_payload)) || ((((v_dep!=((size_t)0)) && (!sl_state_type(v_self, v_payload))) && (t_170 = sl_tag(v_self, v_dep), !equal(t_170, SL_BYTES("callback")))) && (!sl_owner_result(v_self, v_payload)))), sl_need(v_self, t_182, v_v, SL_BYTES("unsupported union payload")));
sl_note_number(v_self, v_v, v_dep);
if (t_197 = sl_template_of(v_self, v_d), (t_197==((size_t)0))) {
sl_parameter(v_self, v_payload);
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
Bytes t_30;
size_t t_39;
size_t t_50;
Bytes v_t = sl_result_type(v_self, v_name);
(void)v_t;
size_t v_d = sl_sum_id(v_self, v_t);
(void)v_d;
return ((((v_d!=((size_t)0)) && (t_30 = sl_tag(v_self, v_d), equal(t_30, SL_BYTES("tags")))) && (t_39 = sl_arg_count(v_self, v_name), (t_39==((size_t)0)))) && (t_50 = sl_variant_index(v_self, v_d, v_name), (t_50!=((size_t)0))));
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
static void sl_check_match(Compiler * v_self, size_t v_id, Bytes v_result) {
(void)v_self;
(void)v_id;
(void)v_result;
bool t_40;
bool t_83;
bool t_108;
Bytes t_104;
bool t_140;
size_t t_127;
size_t t_162;
size_t t_181;
size_t t_177;
size_t t_193;
ty_Span t_207;
Bytes t_217;
{
size_t v_value = sl_child(v_self, v_id, ((size_t)0));
(void)v_value;
sl_check(v_self, v_value, SL_BYTES(""));
size_t v_d = sl_sum_id(v_self, sl_type_of(v_self, v_value));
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
Bytes v_payload = sl_member_type(v_self, v_d, v_index);
(void)v_payload;
(t_140 = (t_127 = sl_arity(v_self, v_arm), (t_127==(equal(v_payload, SL_BYTES("Unit")) ? ((size_t)2) : ((size_t)3)))), sl_need(v_self, t_140, v_arm, SL_BYTES("wrong number of pattern bindings")));
size_t v_base = sl_local_count(v_self);
(void)v_base;
if (!equal(v_payload, SL_BYTES("Unit"))) {
(t_162 = sl_child(v_self, v_arm, ((size_t)1)), sl_bind(v_self, t_162, v_payload, false, false));
} else {
}
(t_181 = sl_child(v_self, v_arm, (t_177 = sl_arity(v_self, v_arm), sub(t_177, ((size_t)1)))), sl_check_body(v_self, t_181, v_result));
sl_rewind_locals(v_self, v_base);
}}
if ((!(t_193 = sl_arity(v_self, v_id), (t_193==sl_arity(v_self, v_d))))) {
(t_207 = sl_source_span(v_self, sl_NodeId(v_id)), t_217 = sl_missing_case(v_self, v_id, v_d), sl_report(v_self, t_207, SL_BYTES("missing_case"), SL_BYTES("non-exhaustive match"), t_217, SL_BYTES(""), SL_BYTES(""), ((size_t)0)));
} else {
}
}
}
static void sl_write_type(Compiler * v_self, Bytes v_t) {
(void)v_self;
(void)v_t;
size_t t_12;
{
if (t_12 = sl_type_id(v_self, v_t), (t_12!=((size_t)0))) {
sl_write(v_self, SL_BYTES("ty_"));
} else {
}
sl_write(v_self, sl_c_type(v_t));
}
}
static void sl_emit_sum(Compiler * v_self, size_t v_d) {
(void)v_self;
(void)v_d;
Bytes t_13;
size_t t_103;
size_t t_128;
{
bool v_applied = (t_13 = sl_tag(v_self, v_d), equal(t_13, SL_BYTES("type_apply")));
(void)v_applied;
Bytes v_t = (v_applied ? sl_text(v_self, v_d) : sl_spelling(v_self, v_d, ((size_t)0)));
(void)v_t;
sl_write(v_self, SL_BYTES("typedef struct { size_t tag; union { bool empty;\n"));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
Bytes v_payload = sl_member_type(v_self, v_d, v_i);
(void)v_payload;
if (!equal(v_payload, SL_BYTES("Unit"))) {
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
sl_write(v_self, v_t);
sl_write(v_self, SL_BYTES(";\n"));
{
size_t v_i = ((size_t)1);
size_t stop = ((v_applied || (t_103 = sl_template_of(v_self, v_d), (t_103!=((size_t)0)))) ? ((size_t)1) : sl_arity(v_self, v_d));
for (; v_i < stop; ++v_i) {
size_t v_v = sl_child(v_self, v_d, v_i);
(void)v_v;
bool v_payload = (t_128 = sl_arity(v_self, v_v), (t_128==((size_t)2)));
(void)v_payload;
sl_write(v_self, SL_BYTES("SL_LOCAL "));
sl_write_type(v_self, v_t);
sl_render(v_self, v_v, SL_BYTES(" sl_$0("));
if (v_payload) {
{
sl_write_type(v_self, sl_spelling(v_self, v_v, ((size_t)1)));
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
static void sl_emit_match(Compiler * v_self, size_t v_id, Bytes v_result) {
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
Bytes v_t = sl_type_of(v_self, v_value);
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
Bytes v_payload = sl_member_type(v_self, v_d, v_index);
(void)v_payload;
sl_write_type(v_self, v_payload);
if (sl_owner(v_payload)) {
(t_127 = sl_spelling(v_self, v_arm, ((size_t)1)), sl_push_local(v_self, t_127, v_payload, false));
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
if (equal(v_result, SL_BYTES("Unit"))) {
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
static bool sl_vector(Bytes v_t) {
(void)v_t;
return sl_starts_with(v_t, ((size_t)0), SL_BYTES("0V"));
}
static bool sl_vector_view(Bytes v_t) {
(void)v_t;
return sl_starts_with(v_t, ((size_t)0), SL_BYTES("0W"));
}
static bool sl_vector_loan(Bytes v_t) {
(void)v_t;
return sl_starts_with(v_t, ((size_t)0), SL_BYTES("0L"));
}
static bool sl_owner(Bytes v_t) {
(void)v_t;
return (equal(v_t, SL_BYTES("ByteVec")) || sl_vector(v_t));
}
static bool sl_view_type(Bytes v_t) {
(void)v_t;
return (equal(v_t, SL_BYTES("ByteView")) || sl_vector_view(v_t));
}
static Bytes sl_element(Bytes v_t) {
(void)v_t;
return (sl_vector(v_t) ? slice(v_t, ((size_t)4), v_t.len) : slice(v_t, ((size_t)2), v_t.len));
}
static bool sl_vector_application(const Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
Bytes t_12;
Bytes t_22;
return ((t_12 = sl_tag(v_self, v_n), equal(t_12, SL_BYTES("type_apply"))) && (t_22 = sl_spelling(v_self, v_n, ((size_t)0)), equal(t_22, SL_BYTES("Vec"))));
}
static bool sl_vector_new(const Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_12;
return ((t_12 = sl_tag(v_self, v_id), equal(t_12, SL_BYTES("call"))) && sl_vector_application(v_self, sl_child(v_self, v_id, ((size_t)0))));
}
static void sl_resolve_vector(Compiler * v_self, size_t v_n) {
(void)v_self;
(void)v_n;
bool t_17;
size_t t_13;
bool t_82;
size_t t_107;
size_t t_119;
size_t t_141;
{
(t_17 = (t_13 = sl_arity(v_self, v_n), (t_13==((size_t)2))), sl_need(v_self, t_17, v_n, SL_BYTES("expected Vec[T]")));
size_t v_item = sl_child(v_self, v_n, ((size_t)1));
(void)v_item;
sl_concrete_type(v_self, v_item);
Bytes v_t = sl_text(v_self, v_item);
(void)v_t;
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
sl_unavailable(v_self, v_item);
} else {
}
(t_82 = ((sl_value_type(v_self, v_t) && (!sl_resource(v_t))) && ((!sl_compiler_mode(v_self)) || (!equal(v_t, SL_BYTES("Token")) && !equal(v_t, SL_BYTES("Mark"))))), sl_need(v_self, t_82, v_item, SL_BYTES("expected a copyable vector element")));
size_t v_d = sl_type_id(v_self, v_t);
(void)v_d;
if (((v_d!=((size_t)0)) && (t_107 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_107==((size_t)0))))) {
(t_119 = sl_child(v_self, v_d, ((size_t)0)), sl_note_number(v_self, t_119, v_item));
} else {
}
sl_specialize(v_self, v_n);
Bytes v_loan = sl_text(v_self, v_n);
(void)v_loan;
(t_141 = sl_child(v_self, v_n, ((size_t)0)), sl_note(v_self, t_141, v_loan));
sl_rename_node(v_self, v_n, slice(v_loan, ((size_t)2), v_loan.len));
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
sl_note(v_self, v_site, SL_BYTES("vector_new"));
sl_set_receiver(v_self, v_id, false);
sl_note(v_self, v_id, sl_text(v_self, v_site));
}
}
static void sl_check_method(Compiler * v_self, size_t v_id) {
(void)v_self;
(void)v_id;
Bytes t_29;
bool t_55;
Bytes t_41;
Bytes t_50;
bool t_93;
bool t_137;
size_t t_143;
bool t_177;
size_t t_173;
bool t_188;
size_t t_228;
size_t t_253;
Bytes t_257;
{
size_t v_receiver = sl_child(v_self, v_id, ((size_t)0));
(void)v_receiver;
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)1));
(void)v_name;
bool v_field = (t_29 = sl_tag(v_self, v_receiver), equal(t_29, SL_BYTES("field")));
(void)v_field;
(t_55 = ((v_field || (t_41 = sl_tag(v_self, v_receiver), equal(t_41, SL_BYTES("borrow_mut")))) || (t_50 = sl_tag(v_self, v_receiver), equal(t_50, SL_BYTES("variable")))), sl_need(v_self, t_55, v_receiver, SL_BYTES("expected a named Vec owner")));
if (v_field) {
sl_check_table(v_self, v_receiver, true);
} else {
}
Bytes v_t = (v_field ? sl_type_of(v_self, v_receiver) : sl_read_type(sl_local_type(v_self, sl_spelling(v_self, v_receiver, ((size_t)0)))));
(void)v_t;
(t_93 = sl_vector(v_t), sl_need(v_self, t_93, v_receiver, SL_BYTES("expected a named Vec owner")));
bool v_view = equal(v_name, SL_BYTES("view"));
(void)v_view;
(t_137 = ((((v_view || equal(v_name, SL_BYTES("push"))) || equal(v_name, SL_BYTES("pop"))) || equal(v_name, SL_BYTES("set"))) || equal(v_name, SL_BYTES("clear"))), t_143 = sl_child(v_self, v_id, ((size_t)1)), sl_need(v_self, t_137, t_143, SL_BYTES("unknown Vec method")));
size_t v_count = (equal(v_name, SL_BYTES("push")) ? ((size_t)3) : (equal(v_name, SL_BYTES("set")) ? ((size_t)4) : ((size_t)2)));
(void)v_count;
(t_177 = (t_173 = sl_arity(v_self, v_id), (t_173==v_count)), sl_need(v_self, t_177, v_id, SL_BYTES("wrong number of Vec arguments")));
if (v_view) {
{
(t_188 = (!v_field), sl_need(v_self, t_188, v_id, SL_BYTES("a compiler table cannot lend a view")));
sl_check(v_self, v_receiver, v_t);
}
} else {
{
if ((!v_field)) {
sl_check_place(v_self, v_receiver, v_t, v_name, ((size_t)0));
} else {
}
if (equal(v_name, SL_BYTES("set"))) {
(t_228 = sl_child(v_self, v_id, ((size_t)2)), sl_check_as(v_self, t_228, SL_BYTES("usize"), v_name, ((size_t)1)));
} else {
}
if (v_count>((size_t)2)) {
(t_253 = sl_child(v_self, v_id, sub(v_count, ((size_t)1))), t_257 = sl_element(v_t), sl_check_as(v_self, t_253, t_257, v_name, sub(v_count, ((size_t)2))));
} else {
}
}
}
sl_note(v_self, v_id, (v_view ? slice(v_t, ((size_t)2), v_t.len) : (equal(v_name, SL_BYTES("pop")) ? sl_element(v_t) : SL_BYTES("Unit"))));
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
{
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)1));
(void)v_name;
if (equal(v_name, SL_BYTES("view"))) {
sl_render(v_self, v_id, SL_BYTES("slop_vec_view($0)"));
} else {
if (equal(v_name, SL_BYTES("clear"))) {
sl_render(v_self, v_id, SL_BYTES("slop_vec_reset($0)"));
} else {
{
sl_write(v_self, (equal(v_name, SL_BYTES("push")) ? SL_BYTES("SL_VEC_PUSH(") : (equal(v_name, SL_BYTES("pop")) ? SL_BYTES("SL_VEC_POP(") : SL_BYTES("SL_VEC_SET("))));
sl_write_type(v_self, sl_element(sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0)))));
sl_render(v_self, v_id, (equal(v_name, SL_BYTES("push")) ? SL_BYTES(", $0, ($2))") : (equal(v_name, SL_BYTES("pop")) ? SL_BYTES(", $0)") : SL_BYTES(", $0, ($2), ($3))"))));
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
