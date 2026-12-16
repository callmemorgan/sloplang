#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#ifndef _FILE_OFFSET_BITS
#define _FILE_OFFSET_BITS 64
#endif
#include "runtime.h"
#include "system.h"
#define SLOP_TEMPLATE_TABLE 1
static Token sl_next_token(Bytes, size_t);
#include "input.h"
#include "parser_runtime.h"
#include "compiler_runtime.h"
#define SL_BYTES(s) ((Bytes){(const uint8_t *)(s), sizeof(s)-1})
typedef struct { size_t tag; union { bool empty;
} data; } ty_CallForm;
SL_LOCAL ty_CallForm sl_FullArgs(void) { return (ty_CallForm){.tag=1}; }
SL_LOCAL ty_CallForm sl_InsertSelf(void) { return (ty_CallForm){.tag=2}; }
SL_LOCAL ty_CallForm sl_BadArity(void) { return (ty_CallForm){.tag=3}; }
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
return sl_contains(SL_BYTES("_abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"), v_c);
}
static bool sl_digit(uint8_t v_c) {
return sl_contains(SL_BYTES("0123456789"), v_c);
}
static bool sl_keyword(Bytes v_w) {
return (((((((((((((((((((((((((equal(v_w, SL_BYTES("fn")) || equal(v_w, SL_BYTES("type"))) || equal(v_w, SL_BYTES("let"))) || equal(v_w, SL_BYTES("mut"))) || equal(v_w, SL_BYTES("in"))) || equal(v_w, SL_BYTES("if"))) || equal(v_w, SL_BYTES("then"))) || equal(v_w, SL_BYTES("else"))) || equal(v_w, SL_BYTES("match"))) || equal(v_w, SL_BYTES("while"))) || equal(v_w, SL_BYTES("for"))) || equal(v_w, SL_BYTES("true"))) || equal(v_w, SL_BYTES("false"))) || equal(v_w, SL_BYTES("requires"))) || equal(v_w, SL_BYTES("ensures"))) || equal(v_w, SL_BYTES("invariant"))) || equal(v_w, SL_BYTES("decreases"))) || equal(v_w, SL_BYTES("where"))) || equal(v_w, SL_BYTES("old"))) || equal(v_w, SL_BYTES("out"))) || equal(v_w, SL_BYTES("pub"))) || equal(v_w, SL_BYTES("use"))) || equal(v_w, SL_BYTES("move"))) || equal(v_w, SL_BYTES("return"))) || equal(v_w, SL_BYTES("break"))) || equal(v_w, SL_BYTES("continue")));
}
static Token sl_word(Bytes v_src, size_t v_i) {
size_t v_j = add(v_i, ((size_t)1));
while (((v_j<v_src.len) && (sl_letter(at(v_src, v_j)) || sl_digit(at(v_src, v_j))))) {
size_t before = sub(v_src.len, v_j);
v_j = add(v_j, ((size_t)1));
require(sub(v_src.len, v_j) < before, "loop measure did not decrease");
}
return (sl_keyword(slice(v_src, v_i, v_j)) ? sl_Keyword(v_j) : sl_Name(v_j));
}
static bool sl_has_exponent(Bytes v_src, size_t v_i) {
size_t t_21;
size_t t_52;
return ((sl_contains(SL_BYTES("eE"), at(v_src, v_i)) && (t_21 = add(v_i, ((size_t)1)), (t_21<v_src.len))) && (sl_digit(at(v_src, add(v_i, ((size_t)1)))) || ((sl_contains(SL_BYTES("+-"), at(v_src, add(v_i, ((size_t)1)))) && (t_52 = add(v_i, ((size_t)2)), (t_52<v_src.len))) && sl_digit(at(v_src, add(v_i, ((size_t)2)))))));
}
static Token sl_exponent(Bytes v_src, size_t v_i) {
size_t t_14;
size_t v_j = (((t_14 = add(v_i, ((size_t)1)), (t_14<v_src.len)) && sl_contains(SL_BYTES("+-"), at(v_src, add(v_i, ((size_t)1))))) ? add(v_i, ((size_t)2)) : add(v_i, ((size_t)1)));
while (((v_j<v_src.len) && sl_digit(at(v_src, v_j)))) {
size_t before = sub(v_src.len, v_j);
v_j = add(v_j, ((size_t)1));
require(sub(v_src.len, v_j) < before, "loop measure did not decrease");
}
return sl_Real(v_j);
}
static Token sl_fraction(Bytes v_src, size_t v_i) {
size_t v_j = add(v_i, ((size_t)1));
while (((v_j<v_src.len) && sl_digit(at(v_src, v_j)))) {
size_t before = sub(v_src.len, v_j);
v_j = add(v_j, ((size_t)1));
require(sub(v_src.len, v_j) < before, "loop measure did not decrease");
}
return (((v_j<v_src.len) && sl_has_exponent(v_src, v_j)) ? sl_exponent(v_src, v_j) : sl_Real(v_j));
}
static Token sl_number(Bytes v_src, size_t v_i) {
size_t t_64;
size_t v_j = add(v_i, ((size_t)1));
while (((v_j<v_src.len) && sl_digit(at(v_src, v_j)))) {
size_t before = sub(v_src.len, v_j);
v_j = add(v_j, ((size_t)1));
require(sub(v_src.len, v_j) < before, "loop measure did not decrease");
}
return (((((v_j<v_src.len) && sl_contains(SL_BYTES("."), at(v_src, v_j))) && (t_64 = add(v_j, ((size_t)1)), (t_64<v_src.len))) && sl_digit(at(v_src, add(v_j, ((size_t)1))))) ? sl_fraction(v_src, add(v_j, ((size_t)1))) : (((v_j<v_src.len) && sl_has_exponent(v_src, v_j)) ? sl_exponent(v_src, v_j) : sl_Integer(v_j)));
}
static Token sl_space(Bytes v_src, size_t v_i) {
size_t v_j = add(v_i, ((size_t)1));
while (((v_j<v_src.len) && sl_contains(SL_BYTES(" \t"), at(v_src, v_j)))) {
size_t before = sub(v_src.len, v_j);
v_j = add(v_j, ((size_t)1));
require(sub(v_src.len, v_j) < before, "loop measure did not decrease");
}
return sl_Space(v_j);
}
static Token sl_comment(Bytes v_src, size_t v_i) {
size_t v_j = add(v_i, ((size_t)2));
while (((v_j<v_src.len) && (!sl_contains(SL_BYTES("\r\n"), at(v_src, v_j))))) {
size_t before = sub(v_src.len, v_j);
v_j = add(v_j, ((size_t)1));
require(sub(v_src.len, v_j) < before, "loop measure did not decrease");
}
return sl_Comment(v_j);
}
static Token sl_quoted(Bytes v_src, size_t v_i) {
size_t t_55;
size_t v_j = add(v_i, ((size_t)1));
bool v_bad = false;
while (((v_j<v_src.len) && (!sl_contains(SL_BYTES("\"\r\n"), at(v_src, v_j))))) {
size_t before = sub(v_src.len, v_j);
bool v_escape = ((sl_contains(SL_BYTES("\\"), at(v_src, v_j)) && (t_55 = add(v_j, ((size_t)1)), (t_55<v_src.len))) && (!sl_contains(SL_BYTES("\r\n"), at(v_src, add(v_j, ((size_t)1))))));
v_bad = (v_bad || (v_escape && (!sl_contains(SL_BYTES("\"\\nrt"), at(v_src, add(v_j, ((size_t)1)))))));
v_j = (v_escape ? add(v_j, ((size_t)2)) : add(v_j, ((size_t)1)));
require(sub(v_src.len, v_j) < before, "loop measure did not decrease");
}
return (((v_j==v_src.len) || (!sl_contains(SL_BYTES("\""), at(v_src, v_j)))) ? sl_UnclosedString(v_j) : (v_bad ? sl_BadEscape(add(v_j, ((size_t)1))) : sl_StringLit(add(v_j, ((size_t)1)))));
}
static bool sl_pair(uint8_t v_a, uint8_t v_b) {
return ((((sl_contains(SL_BYTES("=!<>"), v_a) && sl_contains(SL_BYTES("="), v_b)) || (sl_contains(SL_BYTES("=-|"), v_a) && sl_contains(SL_BYTES(">"), v_b))) || (sl_contains(SL_BYTES("+-*"), v_a) && sl_contains(SL_BYTES("\077%|"), v_b))) || ((v_a==v_b) && sl_contains(SL_BYTES("&|."), v_a)));
}
static Token sl_invalid(Bytes v_src, size_t v_i) {
uint8_t t_26;
uint8_t t_35;
size_t v_j = add(v_i, ((size_t)1));
while ((((v_j<v_src.len) && (t_26 = at(v_src, v_j), (t_26>=((size_t)128)))) && (t_35 = at(v_src, v_j), (t_35<((size_t)192))))) {
size_t before = sub(v_src.len, v_j);
v_j = add(v_j, ((size_t)1));
require(sub(v_src.len, v_j) < before, "loop measure did not decrease");
}
return sl_Invalid(v_j);
}
static Token sl_symbol(Bytes v_src, size_t v_i) {
size_t t_28;
uint8_t t_38;
return (sl_starts_with(v_src, v_i, SL_BYTES("==>")) ? sl_Operator(add(v_i, ((size_t)3))) : (((t_28 = add(v_i, ((size_t)1)), (t_28<v_src.len)) && (t_38 = at(v_src, v_i), sl_pair(t_38, at(v_src, add(v_i, ((size_t)1)))))) ? sl_Operator(add(v_i, ((size_t)2))) : (sl_contains(SL_BYTES("(){}[],:."), at(v_src, v_i)) ? sl_Punct(add(v_i, ((size_t)1))) : (sl_contains(SL_BYTES("+-*/%=<>!\077|"), at(v_src, v_i)) ? sl_Operator(add(v_i, ((size_t)1))) : sl_invalid(v_src, v_i)))));
}
static Token sl_scan(Bytes v_src, size_t v_i, uint8_t v_c) {
return (sl_letter(v_c) ? sl_word(v_src, v_i) : (sl_digit(v_c) ? sl_number(v_src, v_i) : (sl_contains(SL_BYTES(" \t"), v_c) ? sl_space(v_src, v_i) : (sl_starts_with(v_src, v_i, SL_BYTES("\r\n")) ? sl_Newline(add(v_i, ((size_t)2))) : (sl_contains(SL_BYTES("\r\n"), v_c) ? sl_Newline(add(v_i, ((size_t)1))) : (sl_starts_with(v_src, v_i, SL_BYTES("//")) ? sl_comment(v_src, v_i) : (sl_contains(SL_BYTES("\""), v_c) ? sl_quoted(v_src, v_i) : sl_symbol(v_src, v_i))))))));
}
static Token sl_next_token(Bytes v_src, size_t v_i) {
return ((v_i>=v_src.len) ? sl_Eof(v_src.len) : sl_scan(v_src, v_i, SL_AT_PROVEN(v_src, v_i)));
}
static void sl_expect(Parser * v_self, Bytes v_text) {
enter(v_self);
if (sl_at(v_self, v_text)) {
sl_advance(v_self);
} else {
sl_fail(v_self, v_text);
}
--v_self->depth;
}
static void sl_identifier(Parser * v_self) {
enter(v_self);
if (sl_kind(v_self, SL_BYTES("Name"))) {
sl_leaf(v_self, SL_BYTES("NAME"));
} else {
if (sl_kind(v_self, SL_BYTES("Keyword"))) {
sl_fail(v_self, SL_BYTES("expected an identifier, found a reserved keyword"));
} else {
sl_fail(v_self, SL_BYTES("identifier"));
}
}
--v_self->depth;
}
static void sl_parse(Parser * v_self) {
enter(v_self);
{
Mark v_m = sl_mark(v_self);
if (sl_kind(v_self, SL_BYTES("Eof"))) {
sl_fail(v_self, SL_BYTES("declaration"));
} else {
}
while ((!sl_kind(v_self, SL_BYTES("Eof")))) {
size_t before = sl_remaining(v_self);
Mark v_outer = sl_mark(v_self);
bool v_exported = sl_at(v_self, SL_BYTES("pub"));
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
--v_self->depth;
}
static void sl_import_names(Parser * v_self, Mark v_m) {
enter(v_self);
{
sl_advance(v_self);
bool v_outer = sl_wrapped(v_self);
sl_set_wrap(v_self, true);
Mark v_path = sl_mark(v_self);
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
--v_self->depth;
}
static void sl_declaration(Parser * v_self) {
enter(v_self);
{
Mark v_start = sl_mark(v_self);
bool v_is_type = sl_at(v_self, SL_BYTES("type"));
if (((!v_is_type) && (!sl_at(v_self, SL_BYTES("fn"))))) {
sl_fail(v_self, SL_BYTES("fn or type"));
} else {
}
sl_advance(v_self);
sl_identifier(v_self);
if (sl_at(v_self, SL_BYTES("["))) {
{
Mark v_args = sl_mark(v_self);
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
--v_self->depth;
}
static void sl_list(Parser * v_self, Bytes v_item, Bytes v_sep) {
Bytes t_152;
enter(v_self);
{
bool v_first = true;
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
--v_self->depth;
}
static void sl_delimited(Parser * v_self, Bytes v_item, Bytes v_end) {
enter(v_self);
{
sl_advance(v_self);
sl_list(v_self, v_item, SL_BYTES(","));
sl_expect(v_self, v_end);
}
--v_self->depth;
}
static void sl_clause(Parser * v_self, Bytes v_tag) {
enter(v_self);
{
Mark v_m = sl_mark(v_self);
sl_advance(v_self);
sl_expression(v_self);
sl_finish(v_self, v_m, v_tag);
}
--v_self->depth;
}
static void sl_type_ref(Parser * v_self) {
enter(v_self);
{
Mark v_m = sl_mark(v_self);
sl_identifier(v_self);
if (sl_at(v_self, SL_BYTES("["))) {
{
sl_delimited(v_self, SL_BYTES("type"), SL_BYTES("]"));
sl_finish(v_self, v_m, SL_BYTES("type_apply"));
}
} else {
}
}
--v_self->depth;
}
static void sl_effect_row(Parser * v_self) {
enter(v_self);
{
Mark v_row = sl_mark(v_self);
sl_expect(v_self, SL_BYTES("!"));
sl_expect(v_self, SL_BYTES("{"));
if ((!sl_at(v_self, SL_BYTES("}")))) {
sl_list(v_self, SL_BYTES("name"), SL_BYTES(","));
} else {
}
sl_expect(v_self, SL_BYTES("}"));
sl_finish(v_self, v_row, SL_BYTES("effects"));
}
--v_self->depth;
}
static void sl_function(Parser * v_self, Mark v_m) {
enter(v_self);
{
sl_expect(v_self, SL_BYTES("("));
Mark v_params = sl_mark(v_self);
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
sl_clause(v_self, v_tag);
require(sl_remaining(v_self) < before, "loop measure did not decrease");
}
sl_expect(v_self, SL_BYTES("="));
sl_expression(v_self);
sl_finish(v_self, v_m, SL_BYTES("function"));
}
--v_self->depth;
}
static void sl_names(Parser * v_self) {
enter(v_self);
{
sl_identifier(v_self);
while (sl_kind(v_self, SL_BYTES("Name"))) {
size_t before = sl_remaining(v_self);
sl_identifier(v_self);
require(sl_remaining(v_self) < before, "loop measure did not decrease");
}
}
--v_self->depth;
}
static void sl_group(Parser * v_self) {
enter(v_self);
{
Mark v_m = sl_mark(v_self);
bool v_shared = sl_at(v_self, SL_BYTES("in"));
bool v_exclusive = sl_at(v_self, SL_BYTES("mut"));
if ((v_shared || v_exclusive)) {
sl_advance(v_self);
} else {
}
sl_names(v_self);
sl_expect(v_self, SL_BYTES(":"));
bool v_view = ((v_shared || v_exclusive) && sl_at(v_self, SL_BYTES("[")));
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
sl_finish(v_self, v_m, v_tag);
}
--v_self->depth;
}
static void sl_statements(Parser * v_self) {
enter(v_self);
{
sl_expect(v_self, SL_BYTES("{"));
bool v_outer = sl_wrapped(v_self);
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
--v_self->depth;
}
static void sl_statement(Parser * v_self) {
enter(v_self);
{
Mark v_m = sl_mark(v_self);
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
sl_advance(v_self);
sl_finish(v_self, v_m, v_tag);
}
} else {
if ((sl_at(v_self, SL_BYTES("let")) || (sl_kind(v_self, SL_BYTES("Name")) && sl_ahead(v_self, SL_BYTES("="))))) {
{
bool v_bind = sl_at(v_self, SL_BYTES("let"));
if (v_bind) {
sl_advance(v_self);
} else {
}
bool v_writable = sl_at(v_self, SL_BYTES("mut"));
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
--v_self->depth;
}
static void sl_expression(Parser * v_self) {
enter(v_self);
{
Mark v_m = sl_mark(v_self);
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
--v_self->depth;
}
static size_t sl_power(const Parser * v_self) {
return (sl_at(v_self, SL_BYTES("|>")) ? ((size_t)2) : (sl_line_break(v_self) ? ((size_t)0) : (sl_at(v_self, SL_BYTES("==>")) ? ((size_t)1) : (sl_at(v_self, SL_BYTES("||")) ? ((size_t)3) : (sl_at(v_self, SL_BYTES("&&")) ? ((size_t)4) : ((((((sl_at(v_self, SL_BYTES("<")) || sl_at(v_self, SL_BYTES("<="))) || sl_at(v_self, SL_BYTES("=="))) || sl_at(v_self, SL_BYTES("!="))) || sl_at(v_self, SL_BYTES(">="))) || sl_at(v_self, SL_BYTES(">"))) ? ((size_t)5) : ((((((((sl_at(v_self, SL_BYTES("+")) || sl_at(v_self, SL_BYTES("-"))) || sl_at(v_self, SL_BYTES("+\077"))) || sl_at(v_self, SL_BYTES("-\077"))) || sl_at(v_self, SL_BYTES("+%"))) || sl_at(v_self, SL_BYTES("-%"))) || sl_at(v_self, SL_BYTES("+|"))) || sl_at(v_self, SL_BYTES("-|"))) ? ((size_t)6) : ((((((sl_at(v_self, SL_BYTES("*")) || sl_at(v_self, SL_BYTES("/"))) || sl_at(v_self, SL_BYTES("%"))) || sl_at(v_self, SL_BYTES("*\077"))) || sl_at(v_self, SL_BYTES("*%"))) || sl_at(v_self, SL_BYTES("*|"))) ? ((size_t)7) : ((size_t)0)))))))));
}
static void sl_infix(Parser * v_self, size_t v_limit) {
enter(v_self);
{
Mark v_m = sl_mark(v_self);
if ((sl_at(v_self, SL_BYTES("!")) || sl_at(v_self, SL_BYTES("-")))) {
{
Bytes v_tag = (sl_at(v_self, SL_BYTES("!")) ? SL_BYTES("negate") : SL_BYTES("minus"));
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
sl_identifier(v_self);
sl_finish(v_self, v_m, SL_BYTES("project"));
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
while (v_level>v_limit) {
size_t before = sl_remaining(v_self);
bool v_compare = (v_level==((size_t)5));
Bytes v_tag = (v_compare ? SL_BYTES("compare") : (sl_at(v_self, SL_BYTES("+")) ? SL_BYTES("add") : (sl_at(v_self, SL_BYTES("-")) ? SL_BYTES("sub") : (sl_at(v_self, SL_BYTES("&&")) ? SL_BYTES("both") : (sl_at(v_self, SL_BYTES("||")) ? SL_BYTES("either") : SL_BYTES("binary"))))));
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
--v_self->depth;
}
static void sl_grouped(Parser * v_self) {
enter(v_self);
{
bool v_outer = sl_wrapped(v_self);
sl_set_wrap(v_self, true);
sl_expression(v_self);
sl_set_wrap(v_self, v_outer);
}
--v_self->depth;
}
static void sl_atom(Parser * v_self, Mark v_m) {
enter(v_self);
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
--v_self->depth;
}
static void sl_named(Parser * v_self, Mark v_m) {
enter(v_self);
{
sl_leaf(v_self, SL_BYTES("NAME"));
bool v_same = (!sl_line_break(v_self));
if (((v_same && sl_at(v_self, SL_BYTES("["))) && sl_after_brackets(v_self, SL_BYTES("(")))) {
{
sl_delimited(v_self, SL_BYTES("type"), SL_BYTES("]"));
sl_finish(v_self, v_m, SL_BYTES("type_apply"));
}
} else {
}
bool v_member = (v_same && sl_at(v_self, SL_BYTES(".")));
if (v_member) {
sl_advance(v_self);
} else {
}
if ((v_member && (!sl_ahead(v_self, SL_BYTES("("))))) {
{
Bytes v_tag = (sl_at(v_self, SL_BYTES("len")) ? SL_BYTES("length") : SL_BYTES("field"));
sl_identifier(v_self);
sl_finish(v_self, v_m, v_tag);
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
--v_self->depth;
}
static void sl_mark_range_reads(Compiler * v_self, size_t v_id, Bytes v_src, Bytes v_index) {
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
Bytes t_20;
Bytes t_30;
Bytes t_47;
size_t t_79;
{
size_t v_stop = sl_child(v_self, v_id, ((size_t)2));
if (((t_20 = sl_tag(v_self, v_stop), equal(t_20, SL_BYTES("length"))) && (t_30 = sl_spelling(v_self, v_stop, ((size_t)1)), equal(t_30, SL_BYTES("len"))))) {
{
Bytes v_src = sl_spelling(v_self, v_stop, ((size_t)0));
if (((t_47 = sl_local_type(v_self, v_src), equal(t_47, SL_BYTES("Bytes"))) && (!sl_writable(v_self, v_src)))) {
{
Bytes v_index = sl_spelling(v_self, v_id, ((size_t)0));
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
if ((((((t_20 = sl_tag(v_self, v_test), equal(t_20, SL_BYTES("compare"))) && (t_28 = sl_arity(v_self, v_test), (t_28==((size_t)3)))) && (t_41 = sl_tag(v_self, sl_child(v_self, v_test, ((size_t)0))), equal(t_41, SL_BYTES("variable")))) && (t_54 = sl_tag(v_self, sl_child(v_self, v_test, ((size_t)2))), equal(t_54, SL_BYTES("length")))) && (t_69 = (t_66 = sl_child(v_self, v_test, ((size_t)2)), sl_spelling(v_self, t_66, ((size_t)1))), equal(t_69, SL_BYTES("len"))))) {
{
Bytes v_index = (t_82 = sl_child(v_self, v_test, ((size_t)0)), sl_spelling(v_self, t_82, ((size_t)0)));
Bytes v_src = (t_94 = sl_child(v_self, v_test, ((size_t)2)), sl_spelling(v_self, t_94, ((size_t)0)));
Bytes v_k = sl_tag(v_self, v_id);
Bytes v_op = sl_spelling(v_self, v_test, ((size_t)1));
if (((((((equal(v_op, SL_BYTES("<")) && (equal(v_k, SL_BYTES("branch")) || equal(v_k, SL_BYTES("both")))) || (equal(v_op, SL_BYTES(">=")) && (equal(v_k, SL_BYTES("branch")) || equal(v_k, SL_BYTES("either"))))) && (t_157 = sl_local_type(v_self, v_index), equal(t_157, SL_BYTES("usize")))) && (!sl_writable(v_self, v_index))) && (t_172 = sl_local_type(v_self, v_src), equal(t_172, SL_BYTES("Bytes")))) && (!sl_writable(v_self, v_src)))) {
{
size_t v_arm = ((equal(v_k, SL_BYTES("branch")) && equal(v_op, SL_BYTES(">="))) ? ((size_t)2) : ((size_t)1));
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
Bytes t_29;
size_t v_d = (sl_compiler_mode(v_self) ? ((size_t)0) : sl_type_id(v_self, v_t));
return (((v_d!=((size_t)0)) && (t_29 = sl_tag(v_self, v_d), equal(t_29, SL_BYTES("callback")))) ? v_d : ((size_t)0));
}
static void sl_callback_header(Compiler * v_self, size_t v_d) {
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
(t_29 = ((!sl_compiler_mode(v_self)) && (t_24 = sl_arity(v_self, v_d), (t_24==((size_t)4)))), sl_need(v_self, t_29, v_d, SL_BYTES("expected a plain callback declaration")));
(t_54 = ((sl_nominal_name(v_self, v_name) && (!sl_parallel_fold(v_name))) && (t_49 = sl_result_type(v_self, v_name), equal(t_49, SL_BYTES("")))), sl_need(v_self, t_54, v_d, SL_BYTES("reserved callback name")));
(t_68 = (t_64 = sl_type_id(v_self, v_name), (t_64==v_d)), sl_need(v_self, t_68, v_d, SL_BYTES("duplicate type")));
size_t v_args = sl_child(v_self, v_d, ((size_t)1));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_args);
for (; v_i < stop; ++v_i) {
Bytes v_t = sl_spelling(v_self, v_args, v_i);
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
sl_unavailable(v_self, sl_child(v_self, v_args, v_i));
} else {
}
(t_118 = sl_value_type(v_self, v_t), t_124 = sl_child(v_self, v_args, v_i), sl_need(v_self, t_118, t_124, SL_BYTES("unsupported callback argument")));
}}
Bytes v_result = sl_spelling(v_self, v_d, ((size_t)2));
if ((sl_wasm_mode(v_self) && sl_host_type(v_result))) {
sl_unavailable(v_self, sl_child(v_self, v_d, ((size_t)2)));
} else {
}
(t_165 = (equal(v_result, SL_BYTES("Unit")) || sl_value_type(v_self, v_result)), t_171 = sl_child(v_self, v_d, ((size_t)2)), sl_need(v_self, t_165, t_171, SL_BYTES("unsupported callback result")));
sl_register_effects(v_self, sl_child(v_self, v_d, ((size_t)3)));
}
}
static void sl_callback_binding(Compiler * v_self, size_t v_site) {
size_t t_17;
size_t t_30;
size_t t_26;
bool t_70;
Bytes t_44;
size_t t_53;
{
Bytes v_n = sl_text(v_self, v_site);
bool v_conflict = ((t_17 = sl_module_count(v_self), (t_17>((size_t)0))) && (t_30 = (t_26 = sl_module_of(v_self, v_site), sl_lookup(v_self, t_26, v_n, false)), (t_30!=((size_t)0))));
(t_70 = (((((!v_conflict) && (t_44 = sl_result_type(v_self, v_n), equal(t_44, SL_BYTES("")))) && (t_53 = sl_callable_template(v_self, v_n), (t_53==((size_t)0)))) && (!sl_result_case(v_n))) && (!sl_parallel_fold(v_n))), sl_need(v_self, t_70, v_site, SL_BYTES("callback parameter hides a callable name")));
}
}
static bool sl_callback_parameter(const Compiler * v_self, size_t v_params, Bytes v_name) {
size_t t_36;
Bytes t_45;
size_t t_57;
Bytes t_67;
size_t t_76;
Bytes t_84;
size_t t_96;
Bytes t_110;
bool v_found = false;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_params, v_i);
{
size_t v_j = ((size_t)0);
size_t stop = (t_36 = sl_arity(v_self, v_g), sub(t_36, ((size_t)1)));
for (; v_j < stop; ++v_j) {
if ((t_45 = sl_spelling(v_self, v_g, v_j), equal(t_45, v_name))) {
{
size_t v_t = sl_child(v_self, v_g, (t_57 = sl_arity(v_self, v_g), sub(t_57, ((size_t)1))));
size_t v_target = ((t_67 = sl_tag(v_self, v_t), equal(t_67, SL_BYTES("type_apply"))) ? (t_76 = sl_module_of(v_self, v_t), t_84 = sl_original(v_self, sl_child(v_self, v_t, ((size_t)0))), sl_lookup(v_self, t_76, t_84, true)) : ((size_t)0));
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
bool t_39;
size_t t_30;
size_t t_35;
size_t t_61;
Bytes t_67;
Bytes t_71;
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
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
Bytes v_local = sl_local_type(v_self, sl_text(v_self, v_site));
if (!equal(v_local, SL_BYTES(""))) {
(t_54 = equal(v_local, v_want), sl_need(v_self, t_54, v_id, SL_BYTES("callback types do not match")));
} else {
{
if (t_61 = sl_module_count(v_self), (t_61>((size_t)0))) {
sl_resolve_value(v_self, v_site, SL_BYTES("call"));
} else {
}
Bytes v_n = sl_text(v_self, v_site);
Bytes v_reason = SL_BYTES("expected a named function without writable arguments");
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
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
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
size_t v_actual = sl_number_of(v_self, sl_number_of(v_self, v_site));
size_t v_allowed = sl_number_of(v_self, (t_54 = sl_callback_id(v_self, sl_type_of(v_self, v_id)), sl_child(v_self, t_54, ((size_t)3))));
size_t v_bit = ((size_t)1);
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
size_t t_38;
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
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
bool t_31;
bool t_45;
Bytes t_41;
{
Bytes v_name = sl_text(v_self, v_id);
(t_31 = (v_first || !equal(v_name, SL_BYTES("self"))), sl_need(v_self, t_31, v_id, SL_BYTES("self must be the first parameter")));
(t_45 = (t_41 = sl_local_type(v_self, v_name), equal(t_41, SL_BYTES(""))), sl_need(v_self, t_45, v_id, SL_BYTES("duplicate local or parameter")));
sl_push_local(v_self, v_name, v_ty, v_can_write);
}
}
static void sl_check_body(Compiler * v_self, size_t v_id, Bytes v_result) {
Bytes t_25;
bool t_42;
size_t t_68;
if (equal(v_result, SL_BYTES("Unit"))) {
sl_check_stmt(v_self, v_id);
} else {
if ((t_25 = sl_tag(v_self, v_id), equal(t_25, SL_BYTES("block")))) {
{
size_t v_count = sl_arity(v_self, v_id);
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
bool t_339;
bool t_355;
size_t t_383;
bool t_415;
size_t t_411;
{
Bytes v_k = sl_tag(v_self, v_id);
if (((equal(v_k, SL_BYTES("block")) || equal(v_k, SL_BYTES("loop"))) || equal(v_k, SL_BYTES("range_loop")))) {
{
size_t v_base = sl_local_count(v_self);
bool v_range = equal(v_k, SL_BYTES("range_loop"));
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
size_t v_value = sl_child(v_self, v_id, ((size_t)1));
if (equal(v_k, SL_BYTES("assign"))) {
{
Bytes v_name = sl_text(v_self, v_target);
Bytes v_ty = sl_local_type(v_self, v_name);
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
(t_339 = (sl_value_type(v_self, v_ty) || sl_scoped_type(v_ty)), sl_need(v_self, t_339, v_value, SL_BYTES("cannot bind Unit or a loan")));
(t_355 = equal(v_k, SL_BYTES("mutable")), sl_bind(v_self, v_target, v_ty, t_355, false));
sl_note(v_self, v_id, v_ty);
}
}
}
} else {
if (equal(v_k, SL_BYTES("return"))) {
{
size_t v_base = sl_local_count(v_self);
(t_383 = sl_child(v_self, v_id, ((size_t)0)), sl_check_body(v_self, t_383, sl_type_of(v_self, v_id)));
sl_rewind_locals(v_self, v_base);
}
} else {
if ((equal(v_k, SL_BYTES("break")) || equal(v_k, SL_BYTES("continue")))) {
(t_415 = (t_411 = sl_number_of(v_self, v_id), (t_411!=((size_t)0))), sl_need(v_self, t_415, v_id, SL_BYTES("jump outside loop")));
} else {
if (equal(v_k, SL_BYTES("store"))) {
sl_error_at(v_self, v_id, SL_BYTES("fields and slices are read-only"));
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
size_t t_15;
uint8_t t_24;
uint8_t t_76;
uint8_t t_123;
size_t v_start = ((size_t)0);
while (((t_15 = add(v_start, ((size_t)1)), (t_15<v_digits.len)) && (t_24 = at(v_digits, v_start), (t_24==((size_t)48))))) {
size_t before = sub(v_digits.len, v_start);
v_start = add(v_start, ((size_t)1));
require(sub(v_digits.len, v_start) < before, "loop measure did not decrease");
}
size_t v_length = sub(v_digits.len, v_start);
size_t v_i = ((size_t)0);
while ((((v_i<v_length) && (v_i<v_bound.len)) && (t_76 = at(v_digits, add(v_start, v_i)), (t_76==at(v_bound, v_i))))) {
size_t before = sub(v_length, v_i);
v_i = add(v_i, ((size_t)1));
require(sub(v_length, v_i) < before, "loop measure did not decrease");
}
return ((v_length<v_bound.len) || ((v_length==v_bound.len) && ((v_i==v_length) || (t_123 = at(v_digits, add(v_start, v_i)), (t_123<at(v_bound, v_i))))));
}
static void sl_check_pair(Compiler * v_self, size_t v_a, size_t v_b, Bytes v_want) {
size_t t_23;
{
bool v_reverse = (equal(v_want, SL_BYTES("")) && (t_23 = sl_priority(v_self, v_a), (t_23>sl_priority(v_self, v_b))));
size_t v_first = (v_reverse ? v_b : v_a);
size_t v_second = (v_reverse ? v_a : v_b);
sl_check(v_self, v_first, v_want);
sl_check(v_self, v_second, sl_type_of(v_self, v_first));
}
}
static Bytes sl_read_type(Bytes v_ty) {
return (equal(v_ty, SL_BYTES("mut Parser")) ? SL_BYTES("in Parser") : (equal(v_ty, SL_BYTES("mut Compiler")) ? SL_BYTES("in Compiler") : ((equal(v_ty, SL_BYTES("mut ByteVec")) || equal(v_ty, SL_BYTES("loan ByteVec"))) ? SL_BYTES("ByteVec") : (sl_vector_loan(v_ty) ? slice(v_ty, ((size_t)2), v_ty.len) : v_ty))));
}
static ty_CallSite sl_call_site(const Compiler * v_self, ty_NodeId v_node) {
ty_NodeId t_19;
size_t t_24;
return (t_19 = sl_child_at(v_self, v_node, sl_ChildIndex(((size_t)0))), sl_CallSite(v_node, t_19, (t_24 = sl_arity(v_self, v_node.f_raw), sub(t_24, ((size_t)1)))));
}
static ty_CallForm sl_call_form(size_t v_expected, size_t v_given) {
return ((v_given==v_expected) ? sl_FullArgs() : (((v_expected>((size_t)0)) && (v_given==sub(v_expected, ((size_t)1)))) ? sl_InsertSelf() : sl_BadArity()));
}
static void sl_check_call(Compiler * v_self, ty_CallSite v_site) {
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
Bytes v_name = sl_text(v_self, (v_site.f_callee).f_raw);
Bytes v_result = sl_result_type(v_self, v_name);
(t_37 = !equal(v_result, SL_BYTES("")), t_42 = (v_site.f_callee).f_raw, sl_need(v_self, t_37, t_42, SL_BYTES("unknown function")));
if (sl_compiler_mode(v_self)) {
(t_74 = (!equal(v_result, SL_BYTES("f64")) && ((t_58 = sl_arg_count(v_self, v_name), (t_58==((size_t)0))) || (t_68 = sl_arg_type(v_self, v_name, ((size_t)0)), !equal(t_68, SL_BYTES("f64"))))), sl_need(v_self, t_74, v_id, SL_BYTES("f64 is unavailable in compiler mode")));
} else {
}
ty_0G0 v_decl = (sl_compiler_mode(v_self) ? ((ty_0G0){.tag=1}) : sl_function_id(v_self, v_name));
size_t v_given = v_site.f_given;
size_t v_skip = ((size_t)0);
{
ty_CallForm t_223 = (t_106 = sl_arg_count(v_self, v_name), sl_call_form(t_106, v_given));
switch (t_223.tag) {
case 1: {
break;
}
case 2: {
{
Bytes v_receiver = sl_local_type(v_self, SL_BYTES("self"));
Bytes v_expected = sl_arg_type(v_self, v_name, ((size_t)0));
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
Bytes v_t = sl_arg_type(v_self, v_name, add(v_i, v_skip));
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
sl_note(v_self, v_id, (equal(v_k, SL_BYTES("variable")) ? v_read : ((equal(v_read, SL_BYTES("ByteVec")) && sl_writable(v_self, sl_spelling(v_self, v_id, ((size_t)0)))) ? SL_BYTES("mut ByteVec") : v_ty)));
}
} else {
if ((equal(v_k, SL_BYTES("index")) && (sl_vector(sl_read_type(v_ty)) || sl_vector_view(v_ty)))) {
{
Bytes v_t = sl_read_type(v_ty);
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
size_t t_27;
bool t_47;
size_t t_43;
bool t_127;
bool t_199;
bool t_246;
{
size_t v_first = sl_child(v_self, v_id, ((size_t)0));
size_t v_last = sl_child(v_self, v_id, (t_27 = sl_arity(v_self, v_id), sub(t_27, ((size_t)1))));
if (equal(v_k, SL_BYTES("compare"))) {
{
(t_47 = (t_43 = sl_arity(v_self, v_id), (t_43==((size_t)3))), sl_need(v_self, t_47, v_id, SL_BYTES("chained comparisons are unsupported")));
sl_check_pair(v_self, v_first, v_last, SL_BYTES(""));
Bytes v_ty = sl_type_of(v_self, v_first);
Bytes v_op = sl_spelling(v_self, v_id, ((size_t)1));
bool v_eq = (equal(v_op, SL_BYTES("==")) || equal(v_op, SL_BYTES("!=")));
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
(t_199 = (equal(v_ty, SL_BYTES("usize")) || equal(v_ty, SL_BYTES("f64"))), sl_need(v_self, t_199, v_id, SL_BYTES("arithmetic requires usize or f64")));
if (equal(v_k, SL_BYTES("binary"))) {
{
Bytes v_op = sl_spelling(v_self, v_id, ((size_t)1));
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
sl_check_as(v_self, v_id, v_want, SL_BYTES(""), ((size_t)0));
}
static void sl_check_as(Compiler * v_self, size_t v_id, Bytes v_want, Bytes v_callee, size_t v_argument) {
Bytes t_35;
size_t t_44;
size_t t_59;
bool t_103;
Bytes t_100;
Bytes t_181;
size_t t_194;
size_t t_367;
size_t t_432;
size_t t_456;
size_t t_485;
size_t t_512;
size_t t_606;
bool t_624;
bool t_642;
Bytes t_673;
Bytes t_685;
ty_Span t_722;
ty_Span t_769;
{
Bytes v_k = sl_tag(v_self, v_id);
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
Bytes v_bound = (v_byte ? SL_BYTES("255") : SL_BYTES("4294967295"));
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
sl_check_field(v_self, v_id, equal(v_k, SL_BYTES("project")));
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
if ((equal(v_k, SL_BYTES("call")) && (t_367 = sl_callback_id(v_self, sl_local_type(v_self, sl_spelling(v_self, v_id, ((size_t)0)))), (t_367!=((size_t)0))))) {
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
(t_432 = sl_child(v_self, v_id, ((size_t)0)), sl_check(v_self, t_432, SL_BYTES("Bool")));
sl_mark_guarded(v_self, v_id);
size_t v_yes = sl_child(v_self, v_id, ((size_t)1));
(t_456 = sl_child(v_self, v_id, ((size_t)2)), sl_check_pair(v_self, v_yes, t_456, v_want));
Bytes v_ty = sl_type_of(v_self, v_yes);
sl_note(v_self, v_id, v_ty);
}
} else {
if (equal(v_k, SL_BYTES("negate"))) {
{
(t_485 = sl_child(v_self, v_id, ((size_t)0)), sl_check(v_self, t_485, SL_BYTES("Bool")));
sl_note(v_self, v_id, SL_BYTES("Bool"));
}
} else {
if ((equal(v_k, SL_BYTES("minus")) && (!sl_compiler_mode(v_self)))) {
{
(t_512 = sl_child(v_self, v_id, ((size_t)0)), sl_check(v_self, t_512, SL_BYTES("f64")));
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
Bytes v_actual = sl_type_of(v_self, v_id);
if (t_606 = sl_callback_id(v_self, v_actual), (t_606!=((size_t)0))) {
(t_624 = (equal(v_actual, v_want) && equal(v_k, SL_BYTES("variable"))), sl_need(v_self, t_624, v_id, SL_BYTES("callback escapes its parameter")));
} else {
}
if (sl_owner_result(v_self, v_actual)) {
(t_642 = equal(v_k, SL_BYTES("call")), sl_need(v_self, t_642, v_id, SL_BYTES("an owned Result requires a direct call")));
} else {
}
if (sl_scoped_type(v_actual)) {
sl_check_scoped_operand(v_self, v_id, v_actual, v_want);
} else {
}
if ((equal(v_k, SL_BYTES("borrow_mut")) && (t_673 = sl_read_type(v_actual), equal(t_673, v_actual)))) {
{
Bytes v_code = ((t_685 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_685, SL_BYTES("self"))) ? SL_BYTES("receiver_type") : SL_BYTES("borrow_mode"));
Bytes v_mode = ((equal(v_want, SL_BYTES("mut Compiler")) || equal(v_want, SL_BYTES("mut Parser"))) ? v_want : SL_BYTES("mutable context"));
(t_722 = sl_source_span(v_self, sl_NodeId(v_id)), sl_report(v_self, t_722, v_code, SL_BYTES("cannot borrow mutably"), v_mode, v_actual, v_callee, v_argument));
}
} else {
if ((!equal(v_want, SL_BYTES("")) && !equal(v_actual, v_want))) {
{
Bytes v_code = ((v_argument>((size_t)0)) ? SL_BYTES("argument_type") : SL_BYTES("type_mismatch"));
(t_769 = sl_source_span(v_self, sl_NodeId(v_id)), sl_report(v_self, t_769, v_code, SL_BYTES("type mismatch"), v_want, v_actual, v_callee, v_argument));
}
} else {
}
}
}
}
static size_t sl_end_of(Bytes v_s, size_t v_start, Bytes v_stop) {
size_t v_i = v_start;
while (((v_i<v_s.len) && (!sl_contains(v_stop, at(v_s, v_i))))) {
size_t before = sub(v_s.len, v_i);
v_i = add(v_i, ((size_t)1));
require(sub(v_s.len, v_i) < before, "loop measure did not decrease");
}
return v_i;
}
static void sl_provide(Compiler * v_self, Bytes v_result, Bytes v_args, Bytes v_names) {
size_t t_37;
Bytes t_57;
size_t t_84;
{
bool v_method = sl_starts_with(v_args, ((size_t)0), SL_BYTES("self "));
size_t v_i = ((size_t)0);
while (v_i<v_names.len) {
size_t before = (t_37 = add(v_names.len, ((size_t)1)), sub(t_37, v_i));
size_t v_end = sl_end_of(v_names, v_i, SL_BYTES(" "));
(t_57 = slice(v_names, v_i, v_end), sl_declare(v_self, t_57, v_result, v_method));
size_t v_j = (v_method ? ((size_t)5) : ((size_t)0));
while (v_j<v_args.len) {
size_t before = (t_84 = add(v_args.len, ((size_t)1)), sub(t_84, v_j));
size_t v_next = sl_end_of(v_args, v_j, SL_BYTES(","));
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
static void sl_need(Compiler * v_self, bool v_ok, size_t v_id, Bytes v_message) {
if ((!v_ok)) {
sl_error_at(v_self, v_id, v_message);
} else {
}
}
static Bytes sl_spelling(const Compiler * v_self, size_t v_id, size_t v_index) {
return sl_text(v_self, sl_child(v_self, v_id, v_index));
}
static bool sl_value_type(const Compiler * v_self, Bytes v_t) {
size_t t_38;
size_t t_46;
return (((sl_scalar(v_self, v_t) || sl_resource(v_t)) || (sl_compiler_mode(v_self) && (equal(v_t, SL_BYTES("Mark")) || equal(v_t, SL_BYTES("Token"))))) || (((t_38 = sl_type_id(v_self, v_t), (t_38!=((size_t)0))) && (t_46 = sl_callback_id(v_self, v_t), (t_46==((size_t)0)))) && (!sl_owner_result(v_self, v_t))));
}
static Bytes sl_param_type(const Compiler * v_self, size_t v_g) {
size_t t_22;
size_t t_41;
Bytes v_mode = sl_tag(v_self, v_g);
Bytes v_t = sl_spelling(v_self, v_g, (t_22 = sl_arity(v_self, v_g), sub(t_22, ((size_t)1))));
return ((equal(v_mode, SL_BYTES("values")) && (sl_value_type(v_self, v_t) || (t_41 = sl_callback_id(v_self, v_t), (t_41!=((size_t)0))))) ? v_t : ((equal(v_mode, SL_BYTES("borrowed")) && equal(v_t, SL_BYTES("u8"))) ? SL_BYTES("Bytes") : ((((!sl_compiler_mode(v_self)) && (equal(v_mode, SL_BYTES("exclusive")) || equal(v_mode, SL_BYTES("shared")))) && sl_owner(v_t)) ? v_t : ((((equal(v_mode, SL_BYTES("exclusive")) && (!sl_compiler_mode(v_self))) && sl_value_type(v_self, v_t)) && (!sl_resource(v_t))) ? v_t : ((!sl_compiler_mode(v_self)) ? SL_BYTES("") : ((equal(v_mode, SL_BYTES("shared")) && equal(v_t, SL_BYTES("Parser"))) ? SL_BYTES("in Parser") : ((equal(v_mode, SL_BYTES("exclusive")) && equal(v_t, SL_BYTES("Parser"))) ? SL_BYTES("mut Parser") : ((equal(v_mode, SL_BYTES("shared")) && equal(v_t, SL_BYTES("Compiler"))) ? SL_BYTES("in Compiler") : ((equal(v_mode, SL_BYTES("exclusive")) && equal(v_t, SL_BYTES("Compiler"))) ? SL_BYTES("mut Compiler") : SL_BYTES(""))))))))));
}
static void sl_register(Compiler * v_self, size_t v_id, Bytes v_result, bool v_method) {
bool t_40;
bool t_54;
size_t t_50;
bool t_86;
Bytes t_64;
size_t t_72;
size_t t_81;
{
Bytes v_name = sl_text(v_self, v_id);
(t_40 = (((!sl_parallel_fold(v_name)) && !equal(v_name, SL_BYTES("move"))) && !equal(v_name, SL_BYTES("Vec"))), sl_need(v_self, t_40, v_id, SL_BYTES("reserved operation")));
(t_54 = (t_50 = sl_callback_id(v_self, v_name), (t_50==((size_t)0))), sl_need(v_self, t_54, v_id, SL_BYTES("duplicate callback type")));
(t_86 = (((t_64 = sl_result_type(v_self, v_name), equal(t_64, SL_BYTES(""))) && (t_72 = sl_callable_template(v_self, v_name), (t_72==((size_t)0)))) && (t_81 = sl_template_type(v_self, v_name), (t_81==((size_t)0)))), sl_need(v_self, t_86, v_id, SL_BYTES("duplicate function or primitive")));
sl_declare(v_self, v_name, v_result, v_method);
}
}
static void sl_inspect(Compiler * v_self, size_t v_id, bool v_header) {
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
bool v_annotated = ((t_24 = sl_arity(v_self, v_id), (t_24==((size_t)5))) && (t_36 = sl_tag(v_self, sl_child(v_self, v_id, ((size_t)3))), equal(t_36, SL_BYTES("effects"))));
(t_63 = (((t_47 = sl_arity(v_self, v_id), (t_47==((size_t)4))) || v_annotated) && (t_58 = sl_tag(v_self, v_params), equal(t_58, SL_BYTES("params")))), sl_need(v_self, t_63, v_id, SL_BYTES("contracts cannot be compiled by this backend")));
(t_76 = ((!v_annotated) || (!sl_compiler_mode(v_self))), sl_need(v_self, t_76, v_id, SL_BYTES("effect declarations are unavailable in compiler mode")));
Bytes v_result = sl_spelling(v_self, v_id, ((size_t)2));
if ((sl_wasm_mode(v_self) && sl_host_type(v_result))) {
sl_unavailable(v_self, sl_child(v_self, v_id, ((size_t)2)));
} else {
}
(t_139 = (((equal(v_result, SL_BYTES("Unit")) || sl_value_type(v_self, v_result)) || sl_vector(v_result)) || ((!sl_compiler_mode(v_self)) && (equal(v_result, SL_BYTES("ByteVec")) || sl_owner_result(v_self, v_result)))), t_145 = sl_child(v_self, v_id, ((size_t)2)), sl_need(v_self, t_139, t_145, SL_BYTES("unsupported result type")));
if ((((v_header && (!sl_compiler_mode(v_self))) && (t_160 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_160, SL_BYTES("main")))) && (t_169 = sl_arity(v_self, v_params), (t_169>((size_t)0))))) {
{
size_t v_group = sl_child(v_self, v_params, ((size_t)0));
(t_209 = (((t_187 = sl_arity(v_self, v_params), (t_187==((size_t)1))) && (t_195 = sl_tag(v_self, v_group), equal(t_195, SL_BYTES("borrowed")))) && (t_204 = sl_arity(v_self, v_group), (t_204==((size_t)2)))), sl_need(v_self, t_209, v_params, SL_BYTES("expected main(in src:[u8])")));
}
} else {
}
if (v_header) {
(t_226 = sl_child(v_self, v_id, ((size_t)0)), sl_register(v_self, t_226, v_result, ((t_232 = sl_arity(v_self, v_params), (t_232>((size_t)0))) && (t_246 = (t_243 = sl_child(v_self, v_params, ((size_t)0)), sl_spelling(v_self, t_243, ((size_t)0))), equal(t_246, SL_BYTES("self"))))));
} else {
}
size_t v_contexts = ((size_t)0);
bool v_writes = false;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_params, v_i);
Bytes v_t = sl_param_type(v_self, v_g);
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
sl_unavailable(v_self, sl_child(v_self, v_g, (t_297 = sl_arity(v_self, v_g), sub(t_297, ((size_t)1)))));
} else {
}
(t_311 = !equal(v_t, SL_BYTES("")), sl_need(v_self, t_311, v_g, SL_BYTES("unsupported parameter type or mode")));
size_t v_count = (t_321 = sl_arity(v_self, v_g), sub(t_321, ((size_t)1)));
bool v_slot = ((!sl_compiler_mode(v_self)) && (t_333 = sl_tag(v_self, v_g), equal(t_333, SL_BYTES("exclusive"))));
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
(t_490 = sl_child(v_self, v_g, v_j), sl_bind(v_self, t_490, v_loan, v_slot, ((v_i==((size_t)0)) && (v_j==((size_t)0)))));
}
}
}}
}}
if ((!v_header)) {
{
size_t v_body = sl_child(v_self, v_id, (t_523 = sl_arity(v_self, v_id), sub(t_523, ((size_t)1))));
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
(t_68 = (((t_44 = sl_tag(v_self, v_v), equal(t_44, SL_BYTES("variant"))) && (t_52 = sl_arity(v_self, v_v), (t_52==((size_t)2)))) && (t_63 = sl_spelling(v_self, v_v, ((size_t)1)), equal(t_63, SL_BYTES("usize")))), sl_need(v_self, t_68, v_v, SL_BYTES("token variant requires one usize")));
(t_80 = sl_child(v_self, v_v, ((size_t)0)), sl_register(v_self, t_80, SL_BYTES("Token"), false));
sl_parameter(v_self, SL_BYTES("usize"));
}}
}
}
static bool sl_entry(const Compiler * v_self, Bytes v_name, Bytes v_arg) {
Bytes t_13;
size_t t_21;
Bytes t_32;
return (((t_13 = sl_result_type(v_self, v_name), equal(t_13, SL_BYTES("Unit"))) && (t_21 = sl_arg_count(v_self, v_name), (t_21==((size_t)1)))) && (t_32 = sl_arg_type(v_self, v_name, ((size_t)0)), equal(t_32, v_arg)));
}
static void sl_entry_point(Compiler * v_self, size_t v_id) {
Bytes t_19;
Bytes t_27;
size_t t_36;
Bytes t_47;
Bytes t_58;
Bytes t_90;
bool t_195;
Bytes t_115;
Bytes t_131;
size_t t_140;
Bytes t_155;
size_t t_152;
Bytes t_170;
size_t t_167;
size_t t_179;
Bytes t_190;
bool t_224;
if (sl_compiler_mode(v_self)) {
{
bool v_valid = (((((((t_19 = sl_tag(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_19, SL_BYTES("tags"))) && (t_27 = sl_result_type(v_self, SL_BYTES("next_token")), equal(t_27, SL_BYTES("Token")))) && (t_36 = sl_arg_count(v_self, SL_BYTES("next_token")), (t_36==((size_t)2)))) && (t_47 = sl_arg_type(v_self, SL_BYTES("next_token"), ((size_t)0)), equal(t_47, SL_BYTES("Bytes")))) && (t_58 = sl_arg_type(v_self, SL_BYTES("next_token"), ((size_t)1)), equal(t_58, SL_BYTES("usize")))) && sl_entry(v_self, SL_BYTES("parse"), SL_BYTES("mut Parser"))) && sl_entry(v_self, SL_BYTES("compile"), SL_BYTES("mut Compiler")));
sl_need(v_self, v_valid, v_id, SL_BYTES("invalid compiler entry points"));
if ((t_90 = sl_result_type(v_self, SL_BYTES("collect_templates")), !equal(t_90, SL_BYTES("")))) {
{
Bytes v_t = sl_result_type(v_self, SL_BYTES("collect_templates"));
size_t v_d = sl_type_id(v_self, SL_BYTES("NodeId"));
(t_195 = ((((((((sl_vector(v_t) && (t_115 = sl_element(v_t), equal(t_115, SL_BYTES("NodeId")))) && (v_d!=((size_t)0))) && (t_131 = sl_tag(v_self, v_d), equal(t_131, SL_BYTES("record")))) && (t_140 = sl_arity(v_self, v_d), (t_140==((size_t)2)))) && (t_155 = (t_152 = sl_child(v_self, v_d, ((size_t)1)), sl_spelling(v_self, t_152, ((size_t)0))), equal(t_155, SL_BYTES("raw")))) && (t_170 = (t_167 = sl_child(v_self, v_d, ((size_t)1)), sl_spelling(v_self, t_167, ((size_t)1))), equal(t_170, SL_BYTES("usize")))) && (t_179 = sl_arg_count(v_self, SL_BYTES("collect_templates")), (t_179==((size_t)1)))) && (t_190 = sl_arg_type(v_self, SL_BYTES("collect_templates"), ((size_t)0)), equal(t_190, SL_BYTES("in Compiler")))), sl_need(v_self, t_195, v_id, SL_BYTES("expected collect_templates(in self:Compiler)->Vec[NodeId] and a NodeId with raw:usize")));
}
} else {
}
}
} else {
{
Bytes v_result = sl_result_type(v_self, SL_BYTES("main"));
(t_224 = (equal(v_result, SL_BYTES("Unit")) || equal(v_result, SL_BYTES("usize"))), sl_need(v_self, t_224, v_id, SL_BYTES("expected main returning Unit or usize")));
}
}
}
static void sl_compile(Compiler * v_self) {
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
sl_separate_templates(v_self, v_program);
(t_34 = (t_30 = sl_arity(v_self, v_program), (t_30>((size_t)0))), sl_need(v_self, t_34, v_program, SL_BYTES("missing entry point")));
bool v_tokens = (sl_compiler_mode(v_self) && (t_50 = sl_tag(v_self, sl_child(v_self, v_program, ((size_t)0))), equal(t_50, SL_BYTES("tags"))));
if (v_tokens) {
sl_variants(v_self, sl_child(v_self, v_program, ((size_t)0)));
} else {
}
{
size_t v_i = (v_tokens ? ((size_t)1) : ((size_t)0));
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_id = sl_child(v_self, v_program, v_i);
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
size_t v_fuel = ((size_t)66);
while (v_first<sl_arity(v_self, v_program)) {
size_t before = v_fuel;
(t_183 = (v_fuel>((size_t)0)), sl_need(v_self, t_183, v_program, SL_BYTES("generic specialization depth exceeded")));
v_fuel = sub(v_fuel, ((size_t)1));
size_t v_end = sl_arity(v_self, v_program);
{
size_t v_i = v_first;
size_t stop = v_end;
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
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
return ((v_bit==((size_t)1)) ? SL_BYTES("io") : ((v_bit==((size_t)2)) ? SL_BYTES("fs") : ((v_bit==((size_t)4)) ? SL_BYTES("alloc") : ((v_bit==((size_t)8)) ? SL_BYTES("args") : ((v_bit==((size_t)16)) ? SL_BYTES("clock") : ((v_bit==((size_t)32)) ? SL_BYTES("state") : ((v_bit==((size_t)64)) ? SL_BYTES("parallel") : ((v_bit==((size_t)128)) ? SL_BYTES("env") : SL_BYTES("")))))))));
}
static bool sl_has_effect(size_t v_mask, size_t v_bit) {
size_t t_16;
size_t t_13;
return (t_16 = (t_13 = sl_div(v_mask, v_bit), sl_rem(t_13, ((size_t)2))), (t_16==((size_t)1)));
}
static size_t sl_merge_effects(size_t v_a, size_t v_b) {
size_t v_bits = v_a;
size_t v_bit = ((size_t)1);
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
Bytes t_41;
bool t_69;
bool t_82;
{
size_t v_mask = ((size_t)0);
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_row);
for (; v_i < stop; ++v_i) {
size_t v_name = sl_child(v_self, v_row, v_i);
size_t v_bit = ((size_t)1);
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
size_t t_14;
return ((t_14 = sl_type_id(v_self, sl_result_type(v_self, v_n)), (t_14!=((size_t)0))) ? ((size_t)0) : (((equal(v_n, SL_BYTES("move")) || equal(v_n, SL_BYTES("vec_len"))) || equal(v_n, SL_BYTES("vec_view"))) ? ((size_t)0) : ((equal(v_n, SL_BYTES("vec_push")) || equal(v_n, SL_BYTES("vec_extend"))) ? ((size_t)36) : (equal(v_n, SL_BYTES("vec_clear")) ? ((size_t)32) : (((equal(v_n, SL_BYTES("byte_vec")) || equal(v_n, SL_BYTES("view_bytes"))) || equal(v_n, SL_BYTES("vec_bytes"))) ? ((size_t)4) : (equal(v_n, SL_BYTES("print_view")) ? ((size_t)1) : (((((equal(v_n, SL_BYTES("print_num")) || equal(v_n, SL_BYTES("print_line"))) || equal(v_n, SL_BYTES("print_bytes"))) || equal(v_n, SL_BYTES("write_num"))) || equal(v_n, SL_BYTES("write_byte"))) ? ((size_t)1) : (((((((equal(v_n, SL_BYTES("err_bytes")) || equal(v_n, SL_BYTES("err_line"))) || equal(v_n, SL_BYTES("report_error"))) || equal(v_n, SL_BYTES("stdin_is_pipe"))) || equal(v_n, SL_BYTES("stdout_is_tty"))) || equal(v_n, SL_BYTES("flush_stdout"))) || equal(v_n, SL_BYTES("stdout_bytes"))) ? ((size_t)257) : (equal(v_n, SL_BYTES("env_value")) ? ((size_t)132) : ((equal(v_n, SL_BYTES("argc")) || equal(v_n, SL_BYTES("arg"))) ? ((size_t)8) : (equal(v_n, SL_BYTES("stdin_chunk")) ? ((size_t)261) : (((equal(v_n, SL_BYTES("read_file")) || equal(v_n, SL_BYTES("map_file"))) || equal(v_n, SL_BYTES("open_input"))) ? ((size_t)7) : (equal(v_n, SL_BYTES("input_reopen")) ? ((size_t)35) : (equal(v_n, SL_BYTES("input_chunk")) ? ((size_t)293) : (equal(v_n, SL_BYTES("input_close")) ? ((size_t)289) : (equal(v_n, SL_BYTES("input_error")) ? ((size_t)288) : (equal(v_n, SL_BYTES("read_into")) ? ((size_t)39) : ((((equal(v_n, SL_BYTES("read_prefix")) || equal(v_n, SL_BYTES("working_dir"))) || equal(v_n, SL_BYTES("real_path"))) || equal(v_n, SL_BYTES("try_mapping"))) ? ((size_t)6) : (equal(v_n, SL_BYTES("stat_path")) ? ((size_t)34) : ((equal(v_n, SL_BYTES("mapping_error")) || equal(v_n, SL_BYTES("mapping_bytes"))) ? ((size_t)0) : ((equal(v_n, SL_BYTES("monotonic_ms")) || equal(v_n, SL_BYTES("unix_seconds"))) ? ((size_t)16) : (((equal(v_n, SL_BYTES("scan_tree")) || equal(v_n, SL_BYTES("scan_tree_limited"))) || equal(v_n, SL_BYTES("scan_tree_rules"))) ? ((size_t)70) : (sl_parallel_fold(v_n) ? sl_fold_effects(v_n) : (((((((((((((equal(v_n, SL_BYTES("word_map")) || equal(v_n, SL_BYTES("words"))) || equal(v_n, SL_BYTES("strings"))) || equal(v_n, SL_BYTES("buffer"))) || equal(v_n, SL_BYTES("number_text"))) || equal(v_n, SL_BYTES("join_bytes"))) || equal(v_n, SL_BYTES("error_text"))) || equal(v_n, SL_BYTES("regex_compile"))) || equal(v_n, SL_BYTES("pcre_compile"))) || equal(v_n, SL_BYTES("regex_error"))) || equal(v_n, SL_BYTES("pcre_error"))) || equal(v_n, SL_BYTES("pcre_bytes_error"))) || equal(v_n, SL_BYTES("pcre_bytes_compile"))) ? ((size_t)260) : (equal(v_n, SL_BYTES("unpack")) ? ((size_t)4) : (((((((equal(v_n, SL_BYTES("buf_bytes")) || equal(v_n, SL_BYTES("buf_take_bytes"))) || equal(v_n, SL_BYTES("map_add"))) || equal(v_n, SL_BYTES("map_put"))) || equal(v_n, SL_BYTES("buf_push"))) || equal(v_n, SL_BYTES("buf_append"))) || equal(v_n, SL_BYTES("word_push"))) ? ((size_t)292) : (((equal(v_n, SL_BYTES("text_set")) || equal(v_n, SL_BYTES("text_get"))) || equal(v_n, SL_BYTES("text_append"))) ? ((size_t)292) : (equal(v_n, SL_BYTES("text_length")) ? ((size_t)288) : (equal(v_n, SL_BYTES("buf_write")) ? ((size_t)289) : ((((sl_starts_with(v_n, ((size_t)0), SL_BYTES("tree_")) || sl_starts_with(v_n, ((size_t)0), SL_BYTES("map_"))) || sl_starts_with(v_n, ((size_t)0), SL_BYTES("word_"))) || sl_starts_with(v_n, ((size_t)0), SL_BYTES("buf_"))) ? ((size_t)288) : ((equal(v_n, SL_BYTES("glob_test")) || equal(v_n, SL_BYTES("pcre_available"))) ? ((size_t)256) : ((equal(v_n, SL_BYTES("real_text")) || equal(v_n, SL_BYTES("real_format"))) ? ((size_t)260) : (((((((((((((((equal(v_n, SL_BYTES("real")) || equal(v_n, SL_BYTES("real_uint"))) || equal(v_n, SL_BYTES("real_fits"))) || equal(v_n, SL_BYTES("real_finite"))) || equal(v_n, SL_BYTES("real_trunc"))) || equal(v_n, SL_BYTES("real_pow"))) || equal(v_n, SL_BYTES("real_rem"))) || equal(v_n, SL_BYTES("real_lo"))) || equal(v_n, SL_BYTES("real_hi"))) || equal(v_n, SL_BYTES("real_bits"))) || equal(v_n, SL_BYTES("real_end"))) || equal(v_n, SL_BYTES("parse_real"))) || equal(v_n, SL_BYTES("is_ascii"))) || equal(v_n, SL_BYTES("find_non_ascii"))) || equal(v_n, SL_BYTES("find_ascii_fold"))) ? ((size_t)0) : ((((((((((((((((((((((((((equal(v_n, SL_BYTES("contains")) || equal(v_n, SL_BYTES("starts_with"))) || equal(v_n, SL_BYTES("widen"))) || equal(v_n, SL_BYTES("mul"))) || equal(v_n, SL_BYTES("div"))) || equal(v_n, SL_BYTES("rem"))) || equal(v_n, SL_BYTES("utf8_error"))) || equal(v_n, SL_BYTES("narrow"))) || equal(v_n, SL_BYTES("find_byte"))) || equal(v_n, SL_BYTES("rfind_byte"))) || equal(v_n, SL_BYTES("find_bytes"))) || equal(v_n, SL_BYTES("count_byte"))) || equal(v_n, SL_BYTES("find_any"))) || equal(v_n, SL_BYTES("skip_any"))) || equal(v_n, SL_BYTES("skip_range"))) || equal(v_n, SL_BYTES("find_control"))) || equal(v_n, SL_BYTES("ascii_eq"))) || equal(v_n, SL_BYTES("compare_bytes"))) || equal(v_n, SL_BYTES("parse_num"))) || equal(v_n, SL_BYTES("regex_test"))) || equal(v_n, SL_BYTES("regex_start"))) || equal(v_n, SL_BYTES("regex_end"))) || equal(v_n, SL_BYTES("regex_capture_start"))) || equal(v_n, SL_BYTES("regex_capture_end"))) || equal(v_n, SL_BYTES("regex_found"))) || equal(v_n, SL_BYTES("usize_max"))) ? ((size_t)0) : ((size_t)511)))))))))))))))))))))))))))))))))));
}
static bool sl_program_effect(const Compiler * v_self, size_t v_program, size_t v_bit) {
Bytes t_31;
size_t t_40;
bool v_found = false;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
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
ty_Span t_15;
Bytes t_25;
(t_15 = sl_source_span(v_self, sl_NodeId(v_site)), t_25 = sl_text(v_self, v_site), sl_report(v_self, t_15, SL_BYTES("unsupported_target"), SL_BYTES("unavailable on wasm32-wasi"), SL_BYTES("wasm32-wasi"), t_25, SL_BYTES(""), ((size_t)0)));
}
static void sl_check_wasm(Compiler * v_self, size_t v_id) {
size_t t_42;
size_t t_52;
Bytes t_288;
Bytes t_296;
Bytes t_305;
{
Bytes v_k = sl_tag(v_self, v_id);
if (equal(v_k, SL_BYTES("call"))) {
{
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
Bytes v_n = sl_text(v_self, v_site);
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
Bytes t_12;
size_t t_28;
Bytes t_36;
Bytes t_45;
Bytes t_54;
{
if ((t_12 = sl_tag(v_self, v_id), equal(t_12, SL_BYTES("call")))) {
{
size_t v_name = sl_child(v_self, v_id, ((size_t)0));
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
Bytes t_18;
Bytes t_26;
Bytes t_37;
Bytes t_59;
size_t t_71;
size_t t_87;
size_t v_target = sl_number_of(v_self, v_name);
return (((t_18 = sl_type_of(v_self, v_name), equal(t_18, SL_BYTES("result_case"))) || (t_26 = sl_type_of(v_self, v_name), equal(t_26, SL_BYTES("generic_case")))) ? ((size_t)0) : ((t_37 = sl_type_of(v_self, v_name), equal(t_37, SL_BYTES("vector_new"))) ? ((size_t)4) : ((v_target==((size_t)0)) ? sl_builtin_effects(v_self, sl_text(v_self, v_name)) : ((t_59 = sl_tag(v_self, v_target), equal(t_59, SL_BYTES("callback"))) ? (t_71 = sl_number_of(v_self, sl_child(v_self, v_target, ((size_t)3))), add(t_71, ((size_t)256))) : (sl_parallel_fold(sl_text(v_self, v_name)) ? (t_87 = sl_fold_effects(sl_text(v_self, v_name)), sl_merge_effects(t_87, sl_number_of(v_self, v_target))) : sl_number_of(v_self, v_target))))));
}
static size_t sl_required_effects(const Compiler * v_self, size_t v_id) {
Bytes t_13;
Bytes t_29;
Bytes t_41;
size_t v_bits = ((t_13 = sl_tag(v_self, v_id), equal(t_13, SL_BYTES("call"))) ? sl_call_effects(v_self, sl_child(v_self, v_id, ((size_t)0))) : ((t_29 = sl_tag(v_self, v_id), equal(t_29, SL_BYTES("method"))) ? sl_method_effects(v_self, v_id) : ((t_41 = sl_tag(v_self, v_id), equal(t_41, SL_BYTES("scratch"))) ? ((size_t)260) : ((size_t)0))));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
v_bits = sl_merge_effects(v_bits, sl_required_effects(v_self, sl_child(v_self, v_id, v_i)));
}}
return v_bits;
}
static size_t sl_effect_target(const Compiler * v_self, size_t v_name, size_t v_bit) {
Bytes t_25;
size_t t_43;
size_t v_target = sl_number_of(v_self, v_name);
return ((((v_target==((size_t)0)) || (t_25 = sl_tag(v_self, v_target), equal(t_25, SL_BYTES("callback")))) || (sl_parallel_fold(sl_text(v_self, v_name)) && (t_43 = sl_fold_effects(sl_text(v_self, v_name)), sl_has_effect(t_43, v_bit)))) ? ((size_t)0) : v_target);
}
static size_t sl_find_effect(const Compiler * v_self, size_t v_id, size_t v_bit) {
Bytes t_20;
Bytes t_35;
size_t t_44;
Bytes t_63;
size_t t_76;
size_t t_88;
size_t t_106;
size_t t_146;
size_t v_site = (((v_bit==((size_t)4)) && (t_20 = sl_tag(v_self, v_id), equal(t_20, SL_BYTES("scratch")))) ? v_id : ((size_t)0));
if (((t_35 = sl_tag(v_self, v_id), equal(t_35, SL_BYTES("method"))) && (t_44 = sl_method_effects(v_self, v_id), sl_has_effect(t_44, v_bit)))) {
{
v_site = sl_child(v_self, v_id, ((size_t)1));
}
} else {
}
if (((t_63 = sl_tag(v_self, v_id), equal(t_63, SL_BYTES("call"))) && (t_76 = sl_call_effects(v_self, sl_child(v_self, v_id, ((size_t)0))), sl_has_effect(t_76, v_bit)))) {
{
size_t v_target = (t_88 = sl_child(v_self, v_id, ((size_t)0)), sl_effect_target(v_self, t_88, v_bit));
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
size_t v_remaining = sl_arity(v_self, v_program);
while (((v_remaining>((size_t)0)) && (t_33 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)1))), (t_33==((size_t)0))))) {
size_t before = v_remaining;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_program, v_i);
if ((((t_59 = sl_tag(v_self, v_f), equal(t_59, SL_BYTES("function"))) && (t_71 = sl_number_of(v_self, sl_child(v_self, v_f, ((size_t)1))), (t_71==((size_t)0)))) && (t_81 = sl_number_of(v_self, v_f), sl_has_effect(t_81, v_bit)))) {
{
size_t v_params = sl_child(v_self, v_f, ((size_t)1));
bool v_row = ((t_98 = sl_arity(v_self, v_f), (t_98==((size_t)5))) && (t_111 = sl_number_of(v_self, sl_child(v_self, v_f, ((size_t)3))), sl_has_effect(t_111, v_bit)));
bool v_input = (((t_123 = sl_spelling(v_self, v_f, ((size_t)0)), equal(t_123, SL_BYTES("main"))) && (t_131 = sl_arity(v_self, v_params), (t_131>((size_t)0)))) && sl_has_effect(((size_t)5), v_bit));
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
sl_via(v_self, sl_spelling(v_self, v_cursor, ((size_t)0)));
v_remaining = sl_arity(v_self, v_program);
while (((v_remaining>((size_t)0)) && (v_cursor!=((size_t)0)))) {
size_t before = v_remaining;
size_t v_site = sl_number_of(v_self, sl_child(v_self, v_cursor, ((size_t)1)));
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
if (t_18 = sl_arity(v_self, v_d), (t_18==((size_t)5))) {
{
size_t v_declared = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)3)));
size_t v_bit = ((size_t)1);
{
size_t v_i = ((size_t)0);
size_t stop = ((size_t)8);
for (; v_i < stop; ++v_i) {
if ((sl_has_effect(v_actual, v_bit) && (!sl_has_effect(v_declared, v_bit)))) {
{
sl_trace_effect(v_self, v_d, v_bit);
size_t v_site = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)1)));
size_t v_name = (((v_site==((size_t)0)) || (v_site==v_d)) ? sl_child(v_self, v_d, ((size_t)0)) : v_site);
Bytes v_source = ((t_100 = sl_tag(v_self, v_name), equal(t_100, SL_BYTES("scratch"))) ? SL_BYTES("scratch") : sl_text(v_self, v_name));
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
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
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
size_t v_remaining = (t_220 = sl_arity(v_self, v_program), add(t_220, ((size_t)1)));
while ((v_changed && (v_remaining>((size_t)0)))) {
size_t before = v_remaining;
v_changed = false;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
if ((t_257 = sl_tag(v_self, v_d), equal(t_257, SL_BYTES("function")))) {
{
size_t v_prev = sl_number_of(v_self, v_d);
size_t v_bits = sl_merge_effects(v_prev, sl_required_effects(v_self, sl_child(v_self, v_d, (t_279 = sl_arity(v_self, v_d), sub(t_279, ((size_t)1))))));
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
return (equal(v_t, SL_BYTES("usize")) ? SL_BYTES("size_t") : (equal(v_t, SL_BYTES("f64")) ? SL_BYTES("double") : (equal(v_t, SL_BYTES("u8")) ? SL_BYTES("uint8_t") : (equal(v_t, SL_BYTES("Bool")) ? SL_BYTES("bool") : (equal(v_t, SL_BYTES("Unit")) ? SL_BYTES("void") : (sl_vector(v_t) ? SL_BYTES("SlopVec") : (sl_vector_view(v_t) ? SL_BYTES("SlopView") : (equal(v_t, SL_BYTES("mut ByteVec")) ? SL_BYTES("ByteVec *") : (equal(v_t, SL_BYTES("in Parser")) ? SL_BYTES("const Parser *") : (equal(v_t, SL_BYTES("mut Parser")) ? SL_BYTES("Parser *") : (equal(v_t, SL_BYTES("in Compiler")) ? SL_BYTES("const Compiler *") : (equal(v_t, SL_BYTES("mut Compiler")) ? SL_BYTES("Compiler *") : v_t))))))))))));
}
static void sl_decimal(Compiler * v_self, Bytes v_s) {
size_t t_17;
uint8_t t_26;
{
size_t v_i = ((size_t)0);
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
size_t t_30;
{
if (((v_width>((size_t)1)) || (v_n>=v_base))) {
(t_30 = sl_div(v_n, v_base), sl_digits(v_self, t_30, v_base, ((v_width>((size_t)1)) ? sub(v_width, ((size_t)1)) : ((size_t)1))));
} else {
}
Bytes v_alphabet = SL_BYTES("0123456789");
size_t v_i = sl_rem(v_n, v_base);
sl_write(v_self, slice(v_alphabet, v_i, add(v_i, ((size_t)1))));
}
}
static void sl_quoted_text(Compiler * v_self, Bytes v_s) {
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
size_t t_57;
size_t t_170;
Bytes v_k = sl_tag(v_self, v_id);
bool v_left = ((v_i==((size_t)0)) && (((equal(v_k, SL_BYTES("add")) || equal(v_k, SL_BYTES("sub"))) || equal(v_k, SL_BYTES("binary"))) || equal(v_k, SL_BYTES("compare"))));
bool v_arg = ((t_57 = add(v_i, ((size_t)1)), (t_57<sl_arity(v_self, v_id))) && (((v_i>((size_t)0)) && (equal(v_k, SL_BYTES("call")) || equal(v_k, SL_BYTES("slice")))) || ((v_i>((size_t)1)) && equal(v_k, SL_BYTES("method")))));
bool v_bound = (((v_i==((size_t)1)) && equal(v_k, SL_BYTES("range_loop"))) && sl_needs_steps(v_self, sl_child(v_self, v_id, ((size_t)2))));
Bytes v_t = sl_tag(v_self, sl_child(v_self, v_id, v_i));
return ((((((((((v_left || v_arg) || v_bound) && !equal(v_t, SL_BYTES("variable"))) && !equal(v_t, SL_BYTES("borrow_mut"))) && (!equal(v_t, SL_BYTES("length")) || sl_vector(sl_type_of(v_self, (t_170 = sl_child(v_self, v_id, v_i), sl_child(v_self, t_170, ((size_t)0))))))) && !equal(v_t, SL_BYTES("number"))) && !equal(v_t, SL_BYTES("real"))) && !equal(v_t, SL_BYTES("string"))) && !equal(v_t, SL_BYTES("yes"))) && !equal(v_t, SL_BYTES("no")));
}
static void sl_temp(Compiler * v_self, size_t v_id) {
size_t t_17;
{
sl_write(v_self, SL_BYTES("t_"));
(t_17 = sl_relative_id(v_self, v_id), sl_digits(v_self, t_17, ((size_t)10), ((size_t)1)));
}
}
static void sl_lower(Compiler * v_self, size_t v_id, bool v_declare_only) {
{
bool v_saved = false;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_n = sl_child(v_self, v_id, v_i);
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
{
size_t v_n = sl_child(v_self, v_id, v_i);
Bytes v_k = sl_tag(v_self, v_n);
Bytes v_t = sl_type_of(v_self, v_n);
if (((equal(v_k, SL_BYTES("NAME")) || equal(v_k, SL_BYTES("CMP"))) || equal(v_k, SL_BYTES("type_apply")))) {
{
Bytes v_spelling = sl_text(v_self, v_n);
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
Bytes t_138;
Bytes t_150;
size_t t_207;
{
size_t v_start = ((size_t)0);
size_t v_i = ((size_t)0);
while (v_i<v_fmt.len) {
size_t before = sub(v_fmt.len, v_i);
if (sl_starts_with(v_fmt, v_i, SL_BYTES("$"))) {
{
sl_write(v_self, slice(v_fmt, v_start, v_i));
v_i = add(v_i, ((size_t)1));
Bytes v_key = slice(v_fmt, v_i, add(v_i, ((size_t)1)));
if (equal(v_key, SL_BYTES("*"))) {
{
Bytes v_k = sl_tag(v_self, v_id);
size_t v_first = (equal(v_k, SL_BYTES("block")) ? ((size_t)0) : (equal(v_k, SL_BYTES("range_loop")) ? ((size_t)3) : (equal(v_k, SL_BYTES("loop")) ? ((size_t)2) : ((size_t)1))));
sl_sequence(v_self, v_id, v_first, sl_arity(v_self, v_id));
}
} else {
if (equal(v_key, SL_BYTES("\077"))) {
{
size_t v_test = sl_child(v_self, v_id, ((size_t)0));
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
Bytes t_55;
Bytes v_op = sl_text(v_self, sl_child(v_self, v_id, ((size_t)1)));
return (equal(v_k, SL_BYTES("binary")) ? (equal(v_op, SL_BYTES("*")) ? SL_BYTES("sl_mul($0, $2)") : (equal(v_op, SL_BYTES("/")) ? SL_BYTES("sl_div($0, $2)") : SL_BYTES("sl_rem($0, $2)"))) : ((t_55 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), !equal(t_55, SL_BYTES("Bytes"))) ? SL_BYTES("($0$1$2)") : (equal(v_op, SL_BYTES("==")) ? SL_BYTES("equal($0, $2)") : SL_BYTES("!equal($0, $2)"))));
}
static bool sl_real_op(Bytes v_k) {
return (((equal(v_k, SL_BYTES("add")) || equal(v_k, SL_BYTES("sub"))) || equal(v_k, SL_BYTES("binary"))) || equal(v_k, SL_BYTES("minus")));
}
static Bytes sl_real_expr(const Compiler * v_self, size_t v_id, Bytes v_k) {
Bytes t_41;
return (equal(v_k, SL_BYTES("add")) ? SL_BYTES("(($0)+($1))") : (equal(v_k, SL_BYTES("sub")) ? SL_BYTES("(($0)-($1))") : (equal(v_k, SL_BYTES("minus")) ? SL_BYTES("(-($0))") : ((t_41 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_41, SL_BYTES("*"))) ? SL_BYTES("(($0)*($2))") : SL_BYTES("slop_real_div($0, $2)")))));
}
static void sl_write_expr(Compiler * v_self, size_t v_id) {
Bytes t_75;
Bytes t_172;
Bytes t_195;
Bytes t_225;
Bytes t_257;
Bytes t_326;
size_t t_347;
size_t t_413;
size_t t_444;
Bytes t_459;
{
Bytes v_k = sl_tag(v_self, v_id);
if ((equal(v_k, SL_BYTES("number")) || equal(v_k, SL_BYTES("string")))) {
{
Bytes v_literal = sl_text(v_self, sl_child(v_self, v_id, ((size_t)0)));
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
if ((equal(v_k, SL_BYTES("index")) && (sl_vector(sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0)))) || sl_vector_view(sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))))))) {
sl_emit_vector_read(v_self, v_id);
} else {
if ((equal(v_k, SL_BYTES("call")) && (t_172 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_172, SL_BYTES("vector_new"))))) {
sl_write(v_self, SL_BYTES("((SlopVec){0})"));
} else {
if ((equal(v_k, SL_BYTES("call")) && (t_195 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_195, SL_BYTES("result_case"))))) {
sl_emit_constructor(v_self, v_id);
} else {
if (((equal(v_k, SL_BYTES("call")) || equal(v_k, SL_BYTES("variable"))) && (t_225 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_225, SL_BYTES("generic_case"))))) {
sl_emit_generic_case(v_self, v_id);
} else {
if ((equal(v_k, SL_BYTES("call")) && sl_parallel_fold(sl_spelling(v_self, v_id, ((size_t)0))))) {
sl_emit_fold(v_self, v_id);
} else {
if (((t_257 = sl_type_of(v_self, v_id), equal(t_257, SL_BYTES("f64"))) && sl_real_op(v_k))) {
sl_render(v_self, v_id, sl_real_expr(v_self, v_id, v_k));
} else {
{
Bytes v_fmt = ((equal(v_k, SL_BYTES("compare")) || equal(v_k, SL_BYTES("binary"))) ? sl_operation(v_self, v_id, v_k) : (equal(v_k, SL_BYTES("yes")) ? SL_BYTES("true") : (equal(v_k, SL_BYTES("no")) ? SL_BYTES("false") : ((equal(v_k, SL_BYTES("variable")) && (t_326 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_326, SL_BYTES("constructor")))) ? SL_BYTES("sl_$0()") : ((equal(v_k, SL_BYTES("variable")) && (t_347 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), (t_347!=((size_t)0)))) ? SL_BYTES("sl_$0") : ((equal(v_k, SL_BYTES("variable")) || equal(v_k, SL_BYTES("borrow_mut"))) ? SL_BYTES("v_$0") : (((equal(v_k, SL_BYTES("length")) || equal(v_k, SL_BYTES("field"))) || equal(v_k, SL_BYTES("project"))) ? sl_field_format(v_self, v_id, equal(v_k, SL_BYTES("project"))) : (equal(v_k, SL_BYTES("index")) ? ((t_413 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), (t_413==((size_t)1))) ? SL_BYTES("SL_AT_PROVEN(v_$0, $1)") : SL_BYTES("at(v_$0, $1)")) : (equal(v_k, SL_BYTES("slice")) ? SL_BYTES("slice(v_$0, $1, $2)") : (((equal(v_k, SL_BYTES("call")) && (t_444 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), (t_444!=((size_t)0)))) && (t_459 = sl_tag(v_self, sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0)))), equal(t_459, SL_BYTES("callback")))) ? SL_BYTES("v_$0($*)") : (equal(v_k, SL_BYTES("call")) ? SL_BYTES("sl_$0($*)") : (equal(v_k, SL_BYTES("branch")) ? SL_BYTES("($0 \077 $1 : $2)") : (equal(v_k, SL_BYTES("negate")) ? SL_BYTES("(!$0)") : (equal(v_k, SL_BYTES("both")) ? SL_BYTES("($0 && $1)") : (equal(v_k, SL_BYTES("either")) ? SL_BYTES("($0 || $1)") : (equal(v_k, SL_BYTES("add")) ? (sl_proven_next(v_self, v_id) ? SL_BYTES("SL_NEXT_PROVEN($0, $1)") : SL_BYTES("add($0, $1)")) : (equal(v_k, SL_BYTES("sub")) ? SL_BYTES("sub($0, $1)") : SL_BYTES(""))))))))))))))))));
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
static void sl_sequence(Compiler * v_self, size_t v_id, size_t v_first, size_t v_stop) {
Bytes t_15;
Bytes t_25;
Bytes t_33;
{
bool v_call = (t_15 = sl_tag(v_self, v_id), equal(t_15, SL_BYTES("call")));
bool v_loop = ((t_25 = sl_tag(v_self, v_id), equal(t_25, SL_BYTES("loop"))) || (t_33 = sl_tag(v_self, v_id), equal(t_33, SL_BYTES("range_loop"))));
size_t v_base = sl_local_count(v_self);
if (v_loop) {
sl_push_local(v_self, SL_BYTES(""), SL_BYTES(""), false);
} else {
}
bool v_receiver = (v_call && sl_uses_receiver(v_self, v_id));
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
size_t t_173;
size_t t_209;
Bytes t_279;
Bytes t_283;
{
Bytes v_k = sl_tag(v_self, v_id);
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
if ((equal(v_k, SL_BYTES("bind")) || equal(v_k, SL_BYTES("mutable")))) {
{
sl_render(v_self, v_id, SL_BYTES("$T v_$0 = $1;\n"));
if (sl_owner(sl_type_of(v_self, v_id))) {
(t_279 = sl_spelling(v_self, v_id, ((size_t)0)), t_283 = sl_type_of(v_self, v_id), sl_push_local(v_self, t_279, t_283, false));
} else {
}
if ((!sl_compiler_mode(v_self))) {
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
static void sl_function_body(Compiler * v_self, size_t v_body, Bytes v_result) {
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
bool v_block = (t_30 = sl_tag(v_self, v_body), equal(t_30, SL_BYTES("block")));
size_t v_last = (v_block ? (t_42 = sl_arity(v_self, v_body), sub(t_42, ((size_t)1))) : ((size_t)0));
if (v_block) {
sl_sequence(v_self, v_body, ((size_t)0), v_last);
} else {
}
size_t v_tail = (v_block ? sl_child(v_self, v_body, v_last) : v_body);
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
{
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_v = sl_child(v_self, v_id, v_i);
sl_render(v_self, v_v, SL_BYTES("static Token sl_$0(size_t end) { return (Token){\"$0\", end}; }\n"));
}}
}
}
static void sl_emit_function(Compiler * v_self, size_t v_id, bool v_prototype) {
size_t t_46;
Bytes t_147;
bool t_169;
size_t t_183;
{
if ((!v_prototype)) {
sl_section(v_self, v_id);
} else {
}
size_t v_params = sl_child(v_self, v_id, ((size_t)1));
Bytes v_result = sl_text(v_self, sl_child(v_self, v_id, ((size_t)2)));
size_t v_body = sl_child(v_self, v_id, (t_46 = sl_arity(v_self, v_id), sub(t_46, ((size_t)1))));
size_t v_count = sl_arity(v_self, v_params);
Bytes v_cursor = SL_BYTES("");
bool v_compiler = sl_compiler_mode(v_self);
sl_write(v_self, (v_compiler ? SL_BYTES("static ") : SL_BYTES("SL_LOCAL ")));
sl_write_type(v_self, v_result);
sl_render(v_self, v_id, ((v_count==((size_t)0)) ? SL_BYTES(" sl_$0(void") : SL_BYTES(" sl_$0(")));
bool v_uses = ((!v_compiler) && (!v_prototype));
{
size_t v_pass = ((size_t)0);
size_t stop = (v_uses ? ((size_t)2) : ((size_t)1));
for (; v_pass < stop; ++v_pass) {
bool v_discard = (v_pass==((size_t)1));
{
size_t v_i = ((size_t)0);
size_t stop = v_count;
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_params, v_i);
Bytes v_t = sl_param_type(v_self, v_g);
bool v_slot = ((!v_compiler) && (t_147 = sl_tag(v_self, v_g), equal(t_147, SL_BYTES("exclusive"))));
if (v_slot) {
(t_169 = (sl_owner(v_t) || sl_shareable(v_self, v_t, sl_type_id(v_self, v_t))), sl_need(v_self, t_169, v_g, SL_BYTES("mutable slot contains a shared resource")));
} else {
}
{
size_t v_j = ((size_t)0);
size_t stop = (t_183 = sl_arity(v_self, v_g), sub(t_183, ((size_t)1)));
for (; v_j < stop; ++v_j) {
Bytes v_arg = sl_text(v_self, sl_child(v_self, v_g, v_j));
if (equal(v_t, SL_BYTES("mut Parser"))) {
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
sl_write(v_self, SL_BYTES("enter(v_"));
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
sl_write(v_self, SL_BYTES("--v_"));
sl_write(v_self, v_cursor);
sl_write(v_self, SL_BYTES("->depth;\n"));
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
Bytes t_31;
Bytes t_58;
Bytes t_66;
Bytes t_75;
Bytes t_92;
Bytes t_105;
{
size_t v_file = sl_root(v_self);
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
size_t v_id = sl_child(v_self, v_file, v_i);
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
size_t t_18;
Bytes t_44;
Bytes t_92;
size_t t_129;
Bytes t_139;
{
bool v_compiler = sl_compiler_mode(v_self);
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
if (v_compiler) {
{
if ((t_44 = sl_result_type(v_self, SL_BYTES("collect_templates")), !equal(t_44, SL_BYTES("")))) {
sl_write(v_self, SL_BYTES("#define SLOP_TEMPLATE_TABLE 1\n"));
} else {
}
sl_write(v_self, SL_BYTES("static Token sl_next_token(Bytes, size_t);\n#include \"input.h\"\n#include \"parser_runtime.h\"\n#include \"compiler_runtime.h\"\n"));
}
} else {
}
sl_write(v_self, SL_BYTES("#define SL_BYTES(s) ((Bytes){(const uint8_t *)(s), sizeof(s)-1})\n"));
size_t v_file = sl_root(v_self);
sl_emit_layouts(v_self, v_file);
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_file, v_i);
if ((t_92 = sl_tag(v_self, v_d), equal(t_92, SL_BYTES("callback")))) {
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
bool v_input = (t_129 = sl_arg_count(v_self, SL_BYTES("main")), (t_129==((size_t)1)));
bool v_unit = (t_139 = sl_result_type(v_self, SL_BYTES("main")), equal(t_139, SL_BYTES("Unit")));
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
bool t_33;
bool t_45;
size_t t_85;
size_t t_82;
bool t_111;
bool t_133;
size_t t_198;
{
Bytes v_k = sl_tag(v_self, v_id);
if ((equal(v_k, SL_BYTES("break")) || equal(v_k, SL_BYTES("continue")))) {
{
(t_33 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_33, v_id, SL_BYTES("loop jumps are unavailable in compiler mode")));
(t_45 = (v_loop_id!=((size_t)0)), sl_need(v_self, t_45, v_id, SL_BYTES("jump outside loop")));
sl_note_number(v_self, v_id, v_loop_id);
size_t v_flags = sl_number_of(v_self, v_loop_id);
size_t v_bit = (equal(v_k, SL_BYTES("break")) ? ((size_t)1) : ((size_t)2));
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
size_t t_12;
Bytes t_24;
return ((t_12 = sl_arity(v_self, v_d), (t_12>((size_t)1))) && (t_24 = sl_tag(v_self, sl_child(v_self, v_d, ((size_t)1))), equal(t_24, SL_BYTES("generics"))));
}
static size_t sl_formal(const Compiler * v_self, size_t v_d, Bytes v_name) {
Bytes t_51;
size_t t_48;
size_t v_found = ((size_t)0);
if (((v_d!=((size_t)0)) && sl_generic(v_self, v_d))) {
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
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
Bytes t_27;
Bytes t_37;
size_t v_found = ((size_t)0);
{
size_t v_i = ((size_t)0);
size_t stop = sl_generic_count(v_self);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_generic_at(v_self, v_i);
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
Bytes t_19;
Bytes t_40;
size_t t_37;
size_t v_found = ((size_t)0);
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
Bytes t_27;
size_t t_37;
Bytes t_46;
Bytes t_54;
Bytes t_65;
size_t v_found = ((size_t)0);
{
size_t v_i = ((size_t)0);
size_t stop = sl_generic_count(v_self);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_generic_at(v_self, v_i);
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
size_t v_target = sl_template_type(v_self, v_name);
bool v_result = equal(v_name, SL_BYTES("Result"));
bool v_builtin = (v_result || equal(v_name, SL_BYTES("Vec")));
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
Bytes v_k = sl_tag(v_self, v_d);
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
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
Bytes v_key = sl_spelling(v_self, v_p, ((size_t)0));
(t_250 = (t_246 = sl_arity(v_self, v_p), (t_246==((size_t)1))), sl_need(v_self, t_250, v_p, SL_BYTES("generic constraints are unavailable")));
(t_267 = (sl_nominal_name(v_self, v_key) && !equal(v_key, SL_BYTES("Result"))), sl_need(v_self, t_267, v_p, SL_BYTES("reserved type parameter")));
(t_286 = (t_279 = sl_formal(v_self, v_d, v_key), (t_279==SL_NEXT_PROVEN(v_i, ((size_t)1)))), sl_need(v_self, t_286, v_p, SL_BYTES("duplicate type parameter")));
}}
if (equal(v_k, SL_BYTES("function"))) {
{
size_t v_groups = sl_child(v_self, v_d, ((size_t)2));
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
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_groups);
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_groups, v_i);
Bytes v_mode = sl_tag(v_self, v_g);
size_t v_ref = sl_child(v_self, v_g, (t_410 = sl_arity(v_self, v_g), sub(t_410, ((size_t)1))));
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
Bytes v_key = sl_spelling(v_self, v_item, ((size_t)0));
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
size_t t_25;
{
size_t v_count = sl_arity(v_self, v_program);
{
size_t v_step = ((size_t)0);
size_t stop = v_count;
for (; v_step < stop; ++v_step) {
size_t v_i = (t_25 = sub(v_count, ((size_t)1)), sub(t_25, v_step));
if (sl_generic(v_self, sl_child(v_self, v_program, v_i))) {
sl_detach_template(v_self, v_i);
} else {
}
}}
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
bool t_51;
ty_Span t_84;
{
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
sl_unavailable(v_self, v_source);
} else {
}
(t_51 = (sl_value_type(v_self, v_t) && ((!sl_compiler_mode(v_self)) || (!equal(v_t, SL_BYTES("Token")) && !equal(v_t, SL_BYTES("Mark"))))), sl_need(v_self, t_51, v_source, SL_BYTES("expected an ordinary value type")));
Bytes v_prior = sl_type_arg(v_self, v_site, v_i);
if ((!equal(v_prior, SL_BYTES("")) && !equal(v_prior, v_t))) {
(t_84 = sl_source_span(v_self, sl_NodeId(v_source)), sl_report(v_self, t_84, SL_BYTES("type_mismatch"), SL_BYTES("conflicting type arguments"), v_prior, v_t, SL_BYTES(""), ((size_t)0)));
} else {
sl_assign_type(v_self, v_site, v_i, v_t);
}
}
}
static void sl_complete_instance(Compiler * v_self, size_t v_site) {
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
sl_instantiate(v_self, v_site);
if (v_before!=sl_arity(v_self, sl_root(v_self))) {
{
size_t v_copy = sl_instance(v_self, v_site);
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
sl_specialize(v_self, v_n);
if (t_121 = sl_arity(v_self, sl_root(v_self)), (t_121!=v_before)) {
sl_instance_header(v_self, v_n);
} else {
}
}
} else {
{
size_t v_d = sl_template_type(v_self, sl_spelling(v_self, v_n, ((size_t)0)));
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
if (v_frame!=((size_t)0)) {
{
size_t v_key = (t_204 = sl_template_of(v_self, v_frame), sl_formal(v_self, t_204, sl_text(v_self, v_n)));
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
bool t_33;
size_t t_20;
size_t t_29;
size_t t_65;
Bytes t_69;
{
size_t v_d = sl_template_of(v_self, v_site);
(t_33 = (t_20 = sl_arity(v_self, v_list_id), (t_20==(t_29 = sl_arity(v_self, sl_child(v_self, v_d, ((size_t)1))), add(t_29, ((size_t)1))))), sl_need(v_self, t_33, v_list_id, SL_BYTES("wrong number of type arguments")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_list_id);
for (; v_i < stop; ++v_i) {
size_t v_arg = sl_child(v_self, v_list_id, v_i);
sl_concrete_type(v_self, v_arg);
(t_65 = sub(v_i, ((size_t)1)), t_69 = sl_text(v_self, v_arg), sl_bind_type(v_self, v_site, t_65, t_69, v_arg));
}}
}
}
static void sl_prepare_header(Compiler * v_self, size_t v_d) {
size_t t_66;
Bytes t_101;
Bytes t_109;
size_t t_118;
{
Bytes v_k = sl_tag(v_self, v_d);
if ((equal(v_k, SL_BYTES("function")) || equal(v_k, SL_BYTES("callback")))) {
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_params, v_i);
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
Bytes t_15;
size_t t_40;
size_t t_76;
size_t t_69;
bool v_ready = true;
if ((t_15 = sl_tag(v_self, v_n), equal(t_15, SL_BYTES("type_apply")))) {
{
size_t v_d = sl_template_type(v_self, sl_spelling(v_self, v_n, ((size_t)0)));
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
Bytes t_13;
size_t t_55;
size_t t_48;
size_t t_104;
size_t t_98;
{
if ((t_13 = sl_tag(v_self, v_n), equal(t_13, SL_BYTES("type_apply")))) {
{
size_t v_target = sl_template_type(v_self, sl_spelling(v_self, v_n, ((size_t)0)));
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
if (v_key!=((size_t)0)) {
(t_104 = (t_98 = sl_child(v_self, v_d, ((size_t)1)), sl_child(v_self, t_98, sub(v_key, ((size_t)1)))), sl_note_number(v_self, t_104, ((size_t)1)));
} else {
}
}
}
}
}
static void sl_validate_layouts(Compiler * v_self) {
size_t t_40;
Bytes t_51;
Bytes t_59;
size_t t_83;
{
size_t v_left = sl_generic_count(v_self);
while (v_left>((size_t)0)) {
size_t before = v_left;
size_t v_before = v_left;
size_t v_pending = ((size_t)0);
{
size_t v_i = ((size_t)0);
size_t stop = sl_generic_count(v_self);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_generic_at(v_self, v_i);
if (t_40 = sl_number_of(v_self, v_d), (t_40==((size_t)0))) {
{
bool v_ready = true;
if (((t_51 = sl_tag(v_self, v_d), equal(t_51, SL_BYTES("tags"))) || (t_59 = sl_tag(v_self, v_d), equal(t_59, SL_BYTES("record"))))) {
{
{
size_t v_j = ((size_t)2);
size_t stop = sl_arity(v_self, v_d);
for (; v_j < stop; ++v_j) {
size_t v_item = sl_child(v_self, v_d, v_j);
if (t_83 = sl_arity(v_self, v_item), (t_83==((size_t)2))) {
{
size_t v_ref = sl_child(v_self, v_item, ((size_t)1));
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
static void sl_infer_pattern(Compiler * v_self, size_t v_site, size_t v_pattern, Bytes v_actual, size_t v_source) {
{
sl_infer_projected(v_self, v_site, v_pattern, v_actual, v_source, ((size_t)0));
}
}
static void sl_infer_projected(Compiler * v_self, size_t v_site, size_t v_pattern, Bytes v_actual, size_t v_source, size_t v_projection) {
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
if ((t_41 = sl_tag(v_self, v_pattern), equal(t_41, SL_BYTES("type_apply")))) {
{
size_t v_layout = sl_type_id(v_self, v_actual);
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
Bytes t_16;
size_t t_50;
Bytes t_72;
bool v_missing = false;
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
v_missing = ((v_key!=((size_t)0)) && (t_72 = sl_type_arg(v_self, v_site, sub(v_key, ((size_t)1))), equal(t_72, SL_BYTES(""))));
}
}
return v_missing;
}
static Bytes sl_call_name(const Compiler * v_self, size_t v_site) {
Bytes t_12;
return ((t_12 = sl_tag(v_self, v_site), equal(t_12, SL_BYTES("type_apply"))) ? sl_spelling(v_self, v_site, ((size_t)0)) : sl_text(v_self, v_site));
}
static bool sl_mentions(const Compiler * v_self, size_t v_pattern, Bytes v_name) {
Bytes t_16;
Bytes t_24;
size_t t_47;
bool v_found = ((t_16 = sl_tag(v_self, v_pattern), equal(t_16, SL_BYTES("NAME"))) && (t_24 = sl_text(v_self, v_pattern), equal(t_24, v_name)));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_pattern);
for (; v_i < stop; ++v_i) {
v_found = (v_found || (t_47 = sl_child(v_self, v_pattern, v_i), sl_mentions(v_self, t_47, v_name)));
}}
return v_found;
}
static size_t sl_function_priority(const Compiler * v_self, size_t v_id, size_t v_d) {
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
size_t v_groups = sl_child(v_self, v_d, ((size_t)2));
size_t v_count = ((size_t)0);
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_groups);
for (; v_i < stop; ++v_i) {
v_count = (t_48 = add(v_count, sl_arity(v_self, sl_child(v_self, v_groups, v_i))), sub(t_48, ((size_t)1)));
}}
bool v_implicit = ((((t_58 = sl_arity(v_self, v_id), (t_58==v_count)) && (v_count>((size_t)0))) && (t_79 = (t_76 = sl_child(v_self, v_groups, ((size_t)0)), sl_spelling(v_self, t_76, ((size_t)0))), equal(t_79, SL_BYTES("self")))) && (t_88 = sl_local_type(v_self, SL_BYTES("self")), !equal(t_88, SL_BYTES(""))));
size_t v_index = (v_implicit ? ((size_t)0) : ((size_t)1));
size_t v_best = ((size_t)2);
size_t v_worst = ((size_t)0);
bool v_complete = false;
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_groups);
for (; v_i < stop; ++v_i) {
size_t v_group = sl_child(v_self, v_groups, v_i);
size_t v_pattern = sl_child(v_self, v_group, (t_137 = sl_arity(v_self, v_group), sub(t_137, ((size_t)1))));
size_t v_keys = ((size_t)0);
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
size_t v_rank = ((size_t)0);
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
size_t v_target = ((t_74 = sl_module_count(v_self), (t_74==((size_t)0))) ? ((size_t)0) : (t_85 = sl_module_of(v_self, v_id), sl_lookup(v_self, t_85, v_name, false)));
Bytes v_key = ((v_target==((size_t)0)) ? v_name : sl_spelling(v_self, v_target, ((size_t)0)));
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
size_t v_right = sl_priority(v_self, sl_child(v_self, v_id, ((size_t)2)));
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
if (((v_d!=((size_t)0)) && (v_d==sl_callable_template(v_self, sl_spelling(v_self, v_arg, ((size_t)0)))))) {
{
sl_begin_types(v_self, v_arg, v_d);
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_pattern);
for (; v_i < stop; ++v_i) {
size_t v_part = sl_child(v_self, v_pattern, v_i);
if ((t_94 = sl_tag(v_self, v_part), equal(t_94, SL_BYTES("NAME")))) {
{
size_t v_key = (t_104 = sl_template_of(v_self, v_site), sl_formal(v_self, t_104, sl_text(v_self, v_part)));
Bytes v_t = ((v_key==((size_t)0)) ? sl_text(v_self, v_part) : sl_type_arg(v_self, v_site, sub(v_key, ((size_t)1))));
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
Bytes v_local = sl_local_type(v_self, sl_text(v_self, v_leaf));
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
size_t v_args = sl_child(v_self, v_target, ((size_t)2));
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
size_t v_given = (t_25 = sl_arity(v_self, v_site), sub(t_25, ((size_t)1)));
size_t v_count = ((size_t)0);
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
v_count = add(v_count, (t_51 = sl_arity(v_self, sl_child(v_self, v_params, v_i)), sub(t_51, ((size_t)1))));
}}
bool v_skip = (((v_given<v_count) && (v_given==sub(v_count, ((size_t)1)))) && (t_84 = (t_81 = sl_child(v_self, v_params, ((size_t)0)), sl_spelling(v_self, t_81, ((size_t)0))), equal(t_84, SL_BYTES("self"))));
(t_100 = ((v_given==v_count) || v_skip), sl_need(v_self, t_100, v_site, SL_BYTES("wrong number of arguments")));
if (!equal(v_want, SL_BYTES(""))) {
(t_120 = sl_child(v_self, v_d, ((size_t)3)), sl_infer_pattern(v_self, v_site, t_120, v_want, v_site));
} else {
}
if ((v_skip && (t_133 = sl_local_type(v_self, SL_BYTES("self")), !equal(t_133, SL_BYTES(""))))) {
{
size_t v_g = sl_child(v_self, v_params, ((size_t)0));
(t_160 = sl_child(v_self, v_g, (t_156 = sl_arity(v_self, v_g), sub(t_156, ((size_t)1)))), t_166 = sl_read_type(sl_local_type(v_self, SL_BYTES("self"))), sl_infer_pattern(v_self, v_site, t_160, t_166, v_site));
}
} else {
}
{
size_t v_pass = ((size_t)0);
size_t stop = ((size_t)3);
for (; v_pass < stop; ++v_pass) {
size_t v_index = (v_skip ? ((size_t)0) : ((size_t)1));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_group = sl_child(v_self, v_params, v_i);
size_t v_pattern = sl_child(v_self, v_group, (t_209 = sl_arity(v_self, v_group), sub(t_209, ((size_t)1))));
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
Bytes v_name = sl_call_name(v_self, v_callee);
size_t v_d = sl_callable_template(v_self, v_name);
(t_38 = (v_d!=((size_t)0)), sl_need(v_self, t_38, v_callee, SL_BYTES("expected a generic function or constructor")));
size_t v_variant = sl_generic_variant(v_self, v_d, v_name);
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
Bytes v_key = sl_spelling(v_self, v_copy, ((size_t)0));
if (v_variant==((size_t)0)) {
{
sl_rename_node(v_self, v_callee, v_key);
sl_check_call(v_self, sl_call_site(v_self, sl_NodeId(v_site)));
}
} else {
{
size_t v_item = sl_child(v_self, v_copy, v_variant);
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
size_t t_37;
size_t t_46;
{
size_t v_d = sl_type_id(v_self, sl_type_of(v_self, v_id));
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)0));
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
size_t t_16;
return sl_NodeId((t_16 = v_parent.f_raw, sl_child(v_self, t_16, v_index.f_raw)));
}
static ty_Span sl_source_span(const Compiler * v_self, ty_NodeId v_node) {
ty_FileId t_16;
ty_ByteOffset t_23;
return (t_16 = sl_FileId(sl_module_of(v_self, v_node.f_raw)), t_23 = sl_ByteOffset(sl_source_start(v_self, v_node.f_raw)), sl_Span(t_16, t_23, sl_ByteOffset(sl_source_end(v_self, v_node.f_raw))));
}
static void sl_report(Compiler * v_self, ty_Span v_span, Bytes v_code, Bytes v_message, Bytes v_expected, Bytes v_actual, Bytes v_callee, size_t v_argument) {
size_t t_24;
size_t t_29;
size_t t_34;
(t_24 = (v_span.f_file).f_raw, t_29 = (v_span.f_start).f_raw, t_34 = (v_span.f_end).f_raw, sl_problem(v_self, t_24, t_29, t_34, v_code, v_message, v_expected, v_actual, v_callee, v_argument));
}
static ty_0G0 sl_function_id(const Compiler * v_self, Bytes v_name) {
Bytes t_34;
Bytes t_48;
size_t t_45;
size_t t_58;
size_t v_program = sl_root(v_self);
size_t v_i = ((size_t)0);
while (((v_i<sl_arity(v_self, v_program)) && ((t_34 = sl_tag(v_self, sl_child(v_self, v_program, v_i)), !equal(t_34, SL_BYTES("function"))) || (t_48 = (t_45 = sl_child(v_self, v_program, v_i), sl_spelling(v_self, t_45, ((size_t)0))), !equal(t_48, v_name))))) {
size_t before = (t_58 = sl_arity(v_self, v_program), sub(t_58, v_i));
v_i = add(v_i, ((size_t)1));
require((t_58 = sl_arity(v_self, v_program), sub(t_58, v_i)) < before, "loop measure did not decrease");
}
return ((v_i==sl_arity(v_self, v_program)) ? ((ty_0G0){.tag=1}) : ((ty_0G0){.tag=2,.data.p_Some=sl_NodeId(sl_child(v_self, v_program, v_i))}));
}
static void sl_bind_symbol(Compiler * v_self, size_t v_file, size_t v_d, size_t v_site, size_t v_parent) {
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
Bytes v_name = sl_original(v_self, v_node);
Bytes v_k = sl_tag(v_self, v_d);
bool v_local = (t_36 = sl_module_of(v_self, v_d), (t_36==v_file));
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
bool t_79;
size_t t_74;
bool t_93;
Bytes t_89;
bool t_103;
{
size_t v_target = sl_use_target(v_self, v_id);
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_site = sl_child(v_self, v_id, v_i);
Bytes v_name = sl_original(v_self, v_site);
size_t v_t = sl_lookup(v_self, v_target, v_name, true);
size_t v_d = ((v_t!=((size_t)0)) ? v_t : sl_lookup(v_self, v_target, v_name, false));
(t_79 = ((v_d!=((size_t)0)) && (t_74 = sl_module_of(v_self, v_d), (t_74==v_target))), sl_need(v_self, t_79, v_site, SL_BYTES("unknown import")));
(t_93 = (t_89 = sl_tag(v_self, v_d), !equal(t_89, SL_BYTES("variant"))), sl_need(v_self, t_93, v_site, SL_BYTES("import the type instead of a constructor")));
(t_103 = sl_is_public(v_self, v_d), sl_need(v_self, t_103, v_site, SL_BYTES("private declaration")));
sl_bind_symbol(v_self, v_file, v_d, v_site, ((size_t)0));
}}
}
}
static void sl_resolve_type(Compiler * v_self, size_t v_d, size_t v_node, bool v_published) {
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
size_t t_23;
bool t_67;
Bytes t_45;
bool t_99;
Bytes t_89;
Bytes t_130;
{
Bytes v_name = sl_original(v_self, v_node);
size_t v_d = (t_23 = sl_module_of(v_self, v_node), sl_lookup(v_self, t_23, v_name, false));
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
size_t t_10;
size_t t_21;
if (t_10 = sl_module_count(v_self), (t_10>((size_t)0))) {
(t_21 = sl_child(v_self, v_id, ((size_t)0)), sl_resolve_value(v_self, t_21, SL_BYTES("variable")));
} else {
}
}
static void sl_resolve_calls(Compiler * v_self, size_t v_d, size_t v_id, size_t v_params) {
Bytes t_30;
size_t t_55;
size_t t_76;
size_t t_112;
size_t t_134;
{
Bytes v_k = sl_tag(v_self, v_id);
if ((equal(v_k, SL_BYTES("call")) && (t_30 = sl_tag(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_30, SL_BYTES("type_apply"))))) {
{
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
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
if ((t_18 = sl_tag(v_self, v_d), equal(t_18, SL_BYTES("function")))) {
{
size_t v_pos = (sl_generic(v_self, v_d) ? ((size_t)2) : ((size_t)1));
size_t v_params = sl_child(v_self, v_d, v_pos);
if (((t_45 = sl_tag(v_self, v_params), equal(t_45, SL_BYTES("params"))) && ((t_53 = sl_arity(v_self, v_d), (t_53==add(v_pos, ((size_t)3)))) || ((t_64 = sl_arity(v_self, v_d), (t_64==add(v_pos, ((size_t)4)))) && (t_82 = sl_tag(v_self, sl_child(v_self, v_d, add(v_pos, ((size_t)2)))), equal(t_82, SL_BYTES("effects"))))))) {
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_group = sl_child(v_self, v_params, v_i);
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
size_t v_args = sl_child(v_self, v_d, v_pos);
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
size_t t_29;
size_t t_37;
Bytes t_71;
{
size_t v_program = sl_root(v_self);
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_program);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_program, v_i);
(t_29 = sl_module_of(v_self, v_d), t_37 = sl_child(v_self, v_d, ((size_t)0)), sl_bind_symbol(v_self, t_29, v_d, t_37, ((size_t)0)));
}}
{
size_t v_file = ((size_t)0);
size_t stop = sl_module_count(v_self);
for (; v_file < stop; ++v_file) {
size_t v_unit = sl_module_root(v_self, v_file);
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_unit);
for (; v_i < stop; ++v_i) {
size_t v_id = sl_child(v_self, v_unit, v_i);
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
return (((sl_owner(v_t) || sl_view_type(v_t)) || equal(v_t, SL_BYTES("loan ByteVec"))) || sl_vector_loan(v_t));
}
static bool sl_named_call(const Compiler * v_self, size_t v_id, Bytes v_name) {
Bytes t_15;
Bytes t_25;
return ((t_15 = sl_tag(v_self, v_id), equal(t_15, SL_BYTES("call"))) && (t_25 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_25, v_name)));
}
static bool sl_owner_result(const Compiler * v_self, Bytes v_t) {
size_t t_18;
return (sl_result_key(v_t) && sl_owner((t_18 = sl_type_id(v_self, v_t), sl_spelling(v_self, t_18, ((size_t)1)))));
}
static void sl_take_owner(Compiler * v_self, size_t v_value, Bytes v_want) {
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
Bytes v_t = sl_local_type(v_self, sl_spelling(v_self, v_arg, ((size_t)0)));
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
(t_191 = (sl_owner(v_actual) && ((!sl_compiler_mode(v_self)) || sl_vector(v_actual))), sl_need(v_self, t_191, v_value, SL_BYTES("expected an owned vector")));
if ((!equal(v_want, SL_BYTES("")) && !equal(v_actual, v_want))) {
(t_216 = sl_source_span(v_self, sl_NodeId(v_value)), sl_report(v_self, t_216, SL_BYTES("type_mismatch"), SL_BYTES("owner type mismatch"), v_want, v_actual, SL_BYTES(""), ((size_t)0)));
} else {
}
}
}
static bool sl_generic_call(const Compiler * v_self, size_t v_id) {
Bytes t_12;
Bytes t_24;
size_t t_36;
return ((t_12 = sl_tag(v_self, v_id), equal(t_12, SL_BYTES("call"))) && ((t_24 = sl_tag(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_24, SL_BYTES("type_apply"))) || (t_36 = sl_callable_template(v_self, sl_spelling(v_self, v_id, ((size_t)0))), (t_36!=((size_t)0)))));
}
static void sl_check_init(Compiler * v_self, size_t v_value, bool v_changing) {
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
Bytes t_17;
bool t_69;
{
bool v_borrow = ((t_17 = sl_tag(v_self, v_id), equal(t_17, SL_BYTES("variable"))) || (equal(v_actual, SL_BYTES("ByteView")) && sl_named_call(v_self, v_id, SL_BYTES("vec_view"))));
bool v_matches = (equal(v_actual, v_want) || (sl_owner(v_actual) && sl_owner(v_want)));
(t_69 = ((v_matches && v_borrow) && ((!sl_compiler_mode(v_self)) || sl_vector(v_actual))), sl_need(v_self, t_69, v_id, SL_BYTES("scoped storage requires a named loan or move")));
}
}
static void sl_forbid_access(Compiler * v_self, size_t v_id, Bytes v_name, Bytes v_code) {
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
bool v_read = ((((equal(v_k, SL_BYTES("variable")) || equal(v_k, SL_BYTES("index"))) || equal(v_k, SL_BYTES("slice"))) || equal(v_k, SL_BYTES("field"))) || equal(v_k, SL_BYTES("length")));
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
size_t t_61;
Bytes t_51;
Bytes t_88;
Bytes t_96;
Bytes t_114;
size_t t_154;
{
size_t v_declaration = sl_child(v_self, v_scope, v_slot);
bool v_view = sl_view_type(sl_type_of(v_self, v_declaration));
size_t v_init = sl_child(v_self, v_declaration, ((size_t)1));
if ((v_view || sl_named_call(v_self, v_init, SL_BYTES("move")))) {
{
Bytes v_source = (t_61 = sl_child(v_self, v_init, ((t_51 = sl_tag(v_self, v_init), equal(t_51, SL_BYTES("method"))) ? ((size_t)0) : ((size_t)1))), sl_spelling(v_self, t_61, ((size_t)0)));
if ((!v_view)) {
{
bool v_same = false;
{
size_t v_i = ((size_t)0);
size_t stop = v_slot;
for (; v_i < stop; ++v_i) {
size_t v_prior = sl_child(v_self, v_scope, v_i);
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
Bytes t_36;
Bytes v_n = sl_spelling(v_self, v_id, ((size_t)0));
return ((((!equal(v_n, SL_BYTES("move")) && (!sl_parallel_fold(v_n))) && (t_36 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), !equal(t_36, SL_BYTES("result_case")))) && sl_uses_receiver(v_self, v_id)) && sl_owner(sl_arg_type(v_self, v_n, ((size_t)0))));
}
static void sl_check_owners(Compiler * v_self, size_t v_id) {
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
if (equal(v_k, SL_BYTES("call"))) {
{
bool v_implicit = sl_borrowed_receiver(v_self, v_id);
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_arg = sl_child(v_self, v_id, v_i);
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
Bytes t_15;
Bytes t_27;
Bytes t_40;
size_t t_49;
size_t t_82;
size_t t_103;
{
bool v_ok = ((((t_15 = sl_tag(v_self, v_expr), equal(t_15, SL_BYTES("call"))) && (t_27 = sl_type_of(v_self, sl_child(v_self, v_expr, ((size_t)0))), equal(t_27, SL_BYTES("result_case")))) && (t_40 = sl_original(v_self, sl_child(v_self, v_expr, ((size_t)0))), equal(t_40, SL_BYTES("Ok")))) && (t_49 = sl_arity(v_self, v_expr), (t_49==((size_t)2))));
size_t v_value = (v_ok ? sl_child(v_self, v_expr, ((size_t)1)) : v_expr);
if (sl_named_call(v_self, v_value, SL_BYTES("move"))) {
{
Bytes v_source = (t_82 = sl_child(v_self, v_value, ((size_t)1)), sl_spelling(v_self, t_82, ((size_t)0)));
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
return ((((((equal(v_t, SL_BYTES("usize")) || equal(v_t, SL_BYTES("u8"))) || equal(v_t, SL_BYTES("f64"))) || equal(v_t, SL_BYTES("Bool"))) || equal(v_t, SL_BYTES("Unit"))) || equal(v_t, SL_BYTES("ByteVec"))) || (sl_vector(v_t) && sl_independent(sl_element(v_t))));
}
static void sl_check_scratch(Compiler * v_self, size_t v_id) {
bool t_70;
bool t_92;
bool t_124;
{
Bytes v_k = sl_tag(v_self, v_id);
if ((equal(v_k, SL_BYTES("assign")) || equal(v_k, SL_BYTES("borrow_mut")))) {
{
Bytes v_outer = sl_local_type(v_self, sl_spelling(v_self, v_id, ((size_t)0)));
if (!equal(v_outer, SL_BYTES(""))) {
{
Bytes v_place = (equal(v_k, SL_BYTES("assign")) ? v_outer : sl_type_of(v_self, v_id));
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
{
size_t v_i = sl_local_count(v_self);
bool v_done = false;
while (((v_i>v_base) && (!v_done))) {
size_t before = v_i;
v_i = sub(v_i, ((size_t)1));
Bytes v_name = sl_local_name(v_self, v_i);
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
Bytes t_20;
{
size_t v_base = sl_local_count(v_self);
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
size_t t_40;
return (sl_scoped_type(v_t) ? false : (sl_resource(v_t) ? equal(v_t, SL_BYTES("Pattern")) : ((v_d==((size_t)0)) || (t_40 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_40!=((size_t)1))))));
}
static bool sl_parallel_fold(Bytes v_n) {
return ((((((equal(v_n, SL_BYTES("sum_chunks")) || equal(v_n, SL_BYTES("sum_files"))) || equal(v_n, SL_BYTES("sum_files_limited"))) || equal(v_n, SL_BYTES("sum_files_joined"))) || equal(v_n, SL_BYTES("scan_tree_if"))) || equal(v_n, SL_BYTES("walk_files"))) || equal(v_n, SL_BYTES("probe_files")));
}
static size_t sl_fold_effects(Bytes v_n) {
return (equal(v_n, SL_BYTES("sum_chunks")) ? ((size_t)68) : ((size_t)70));
}
static void sl_check_worker(Compiler * v_self, size_t v_visitor, size_t v_site, bool v_filter) {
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
if (t_49 = sl_module_count(v_self), (t_49>((size_t)0))) {
sl_resolve_value(v_self, v_target, SL_BYTES("call"));
} else {
}
Bytes v_name = sl_text(v_self, v_target);
bool v_chunks = ((!v_filter) && (t_75 = sl_text(v_self, v_site), equal(t_75, SL_BYTES("sum_chunks"))));
Bytes v_signature = (v_filter ? SL_BYTES("expected predicate(T,Bytes,usize)->Bool") : (v_chunks ? SL_BYTES("expected visitor(T,Bytes,usize)->usize") : SL_BYTES("expected visitor(T,Bytes,Bytes)->usize")));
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
bool v_chunks = equal(v_fold, SL_BYTES("sum_chunks"));
bool v_probe = equal(v_fold, SL_BYTES("probe_files"));
(t_36 = (!sl_compiler_mode(v_self)), sl_need(v_self, t_36, v_id, (v_chunks ? SL_BYTES("sum_chunks is unavailable in compiler mode") : (v_probe ? SL_BYTES("probe_files is unavailable in compiler mode") : SL_BYTES("sum_files is unavailable in compiler mode")))));
bool v_limited = equal(v_fold, SL_BYTES("sum_files_limited"));
bool v_joined = equal(v_fold, SL_BYTES("sum_files_joined"));
bool v_filter = equal(v_fold, SL_BYTES("scan_tree_if"));
bool v_walk = equal(v_fold, SL_BYTES("walk_files"));
size_t v_slot = (v_walk ? ((size_t)6) : ((v_limited || v_joined) ? ((size_t)5) : ((size_t)4)));
(t_120 = (t_105 = sl_arity(v_self, v_id), (t_105==add(v_slot, ((v_walk || v_probe) ? ((size_t)3) : ((size_t)2))))), sl_need(v_self, t_120, v_id, (v_walk ? SL_BYTES("walk_files expects eight arguments") : (v_probe ? SL_BYTES("probe_files expects six arguments") : (v_chunks ? SL_BYTES("sum_chunks expects five arguments") : (v_filter ? SL_BYTES("scan_tree_if expects five arguments") : (v_joined ? SL_BYTES("sum_files_joined expects six arguments") : (v_limited ? SL_BYTES("sum_files_limited expects six arguments") : SL_BYTES("sum_files expects five arguments")))))))));
size_t v_visitor = sl_child(v_self, v_id, (t_163 = sl_arity(v_self, v_id), sub(t_163, ((size_t)1))));
(t_177 = sl_child(v_self, v_id, ((size_t)0)), sl_check_worker(v_self, v_visitor, t_177, v_filter));
Bytes v_ctx = (t_188 = sl_spelling(v_self, v_visitor, ((size_t)0)), sl_arg_type(v_self, t_188, ((size_t)0)));
if ((v_walk || v_probe)) {
{
size_t v_accept = sl_child(v_self, v_id, add(v_slot, ((size_t)1)));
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
(t_318 = sl_child(v_self, v_id, v_i), sl_check_as(v_self, t_318, v_t, v_fold, v_i));
}}
(t_333 = sl_child(v_self, v_id, v_slot), sl_check_as(v_self, t_333, v_ctx, v_fold, v_slot));
sl_note(v_self, v_id, (v_filter ? SL_BYTES("PathTree") : SL_BYTES("usize")));
}
}
static void sl_emit_visitors(Compiler * v_self, size_t v_program) {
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
if (((t_27 = sl_tag(v_self, v_d), equal(t_27, SL_BYTES("function"))) && (t_39 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_39!=((size_t)0))))) {
{
Bytes v_t = (t_52 = sl_spelling(v_self, v_d, ((size_t)0)), sl_arg_type(v_self, t_52, ((size_t)0)));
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
bool v_extra = ((t_25 = sl_arity(v_self, v_id), (t_25==((size_t)7))) && (!v_probe));
bool v_walk = (t_41 = sl_spelling(v_self, v_id, ((size_t)0)), equal(t_41, SL_BYTES("walk_files")));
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
Bytes t_43;
bool v_found = false;
if (v_d!=((size_t)0)) {
{
size_t v_params = sl_child(v_self, v_d, ((size_t)1));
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
bool v_found = false;
size_t v_first = ((size_t)0);
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_params, v_i);
size_t v_next = add(v_first, (t_58 = sl_arity(v_self, v_g), sub(t_58, ((size_t)1))));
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
Bytes v_t = sl_local_type(v_self, v_name);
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
(t_131 = ((v_d!=((size_t)0)) && (t_126 = sl_tag(v_self, v_d), equal(t_126, SL_BYTES("record")))), t_137 = sl_child(v_self, v_id, v_i), sl_need(v_self, t_131, t_137, SL_BYTES("expected a writable record field")));
Bytes v_field = sl_spelling(v_self, v_id, v_i);
v_t = SL_BYTES("");
{
size_t v_j = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_j < stop; ++v_j) {
size_t v_f = sl_child(v_self, v_d, v_j);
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
Bytes v_k = sl_tag(v_self, v_id);
return (equal(v_k, SL_BYTES("project")) ? sl_projection_parts(sl_path_parts(v_self, sl_child(v_self, v_id, ((size_t)0)))) : (((equal(v_k, SL_BYTES("field")) || equal(v_k, SL_BYTES("length"))) || equal(v_k, SL_BYTES("borrow_mut"))) ? sl_arity(v_self, v_id) : (equal(v_k, SL_BYTES("variable")) ? ((size_t)1) : ((size_t)0))));
}
static size_t sl_projection_parts(size_t v_base) {
return ((v_base==((size_t)0)) ? ((size_t)0) : add(v_base, ((size_t)1)));
}
static Bytes sl_part(const Compiler * v_self, size_t v_id, size_t v_total, size_t v_index) {
Bytes t_14;
size_t t_46;
size_t t_51;
return ((t_14 = sl_tag(v_self, v_id), !equal(t_14, SL_BYTES("project"))) ? sl_spelling(v_self, v_id, v_index) : ((v_index==sub(v_total, ((size_t)1))) ? sl_spelling(v_self, v_id, ((size_t)1)) : (t_46 = sl_child(v_self, v_id, ((size_t)0)), t_51 = sub(v_total, ((size_t)1)), sl_part(v_self, t_46, t_51, v_index))));
}
static void sl_check_disjoint(Compiler * v_self, size_t v_loan, size_t v_id) {
Bytes t_57;
Bytes t_136;
Bytes t_149;
ty_Span t_193;
Bytes t_205;
{
Bytes v_k = sl_tag(v_self, v_id);
size_t v_n = sl_path_parts(v_self, v_id);
bool v_overlap = (v_n>((size_t)0));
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
Bytes t_13;
bool v_found = (t_13 = sl_tag(v_self, v_id), equal(t_13, SL_BYTES("return")));
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
v_found = (v_found || sl_has_return(v_self, sl_child(v_self, v_id, v_i)));
}}
return v_found;
}
static void sl_write_back(Compiler * v_self, size_t v_params) {
Bytes t_27;
size_t t_38;
{
{
size_t v_i = ((size_t)0);
size_t stop = sl_arity(v_self, v_params);
for (; v_i < stop; ++v_i) {
size_t v_g = sl_child(v_self, v_params, v_i);
if ((t_27 = sl_tag(v_self, v_g), equal(t_27, SL_BYTES("exclusive")))) {
{
{
size_t v_j = ((size_t)0);
size_t stop = (t_38 = sl_arity(v_self, v_g), sub(t_38, ((size_t)1)));
for (; v_j < stop; ++v_j) {
Bytes v_name = sl_spelling(v_self, v_g, v_j);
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
Bytes t_12;
size_t t_20;
Bytes t_33;
Bytes t_46;
Bytes t_61;
size_t t_58;
return (((((t_12 = sl_tag(v_self, v_id), equal(t_12, SL_BYTES("call"))) && (t_20 = sl_arity(v_self, v_id), (t_20==((size_t)2)))) && (t_33 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_33, SL_BYTES("result_case")))) && (t_46 = sl_original(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_46, SL_BYTES("Ok")))) && (t_61 = (t_58 = sl_type_id(v_self, sl_type_of(v_self, v_id)), sl_spelling(v_self, t_58, ((size_t)1))), equal(t_61, SL_BYTES("Unit"))));
}
static bool sl_needs_steps(const Compiler * v_self, size_t v_id) {
Bytes t_19;
bool v_found = false;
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
if (sl_needs_steps(v_self, v_id)) {
sl_temp(v_self, v_id);
} else {
sl_lower(v_self, v_id, false);
}
}
static void sl_prepare_operand(Compiler * v_self, size_t v_id, size_t v_i) {
{
size_t v_n = sl_child(v_self, v_id, v_i);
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
{
size_t v_value = sl_child(v_self, v_id, v_index);
sl_prepare(v_self, v_value);
sl_render(v_self, v_id, SL_BYTES("$i = "));
sl_prepared(v_self, v_value);
sl_write(v_self, SL_BYTES(";\n"));
}
}
static void sl_prepare_choice(Compiler * v_self, size_t v_id, Bytes v_k) {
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
Bytes t_55;
{
size_t v_input = sl_child(v_self, v_id, ((size_t)0));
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
Bytes t_86;
{
if (sl_needs_steps(v_self, v_id)) {
{
Bytes v_k = sl_tag(v_self, v_id);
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
bool t_21;
bool t_35;
size_t t_31;
bool t_49;
size_t t_45;
size_t t_61;
bool t_98;
Bytes t_85;
size_t t_93;
bool t_127;
Bytes t_119;
size_t t_116;
bool t_196;
Bytes t_184;
size_t t_202;
{
Bytes v_name = sl_spelling(v_self, v_d, ((size_t)0));
(t_21 = sl_nominal_name(v_self, v_name), sl_need(v_self, t_21, v_d, SL_BYTES("reserved type name")));
(t_35 = (t_31 = sl_type_id(v_self, v_name), (t_31==v_d)), sl_need(v_self, t_35, v_d, SL_BYTES("duplicate type")));
(t_49 = (t_45 = sl_arity(v_self, v_d), (t_45>((size_t)1))), sl_need(v_self, t_49, v_d, SL_BYTES("record needs a field")));
(t_61 = sl_child(v_self, v_d, ((size_t)0)), sl_register(v_self, t_61, v_name, false));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, v_i);
(t_98 = ((t_85 = sl_tag(v_self, v_f), equal(t_85, SL_BYTES("field_decl"))) && (t_93 = sl_arity(v_self, v_f), (t_93==((size_t)2)))), sl_need(v_self, t_98, v_f, SL_BYTES("expected a plain record field")));
{
size_t v_j = ((size_t)1);
size_t stop = v_i;
for (; v_j < stop; ++v_j) {
(t_127 = (t_119 = (t_116 = sl_child(v_self, v_d, v_j), sl_spelling(v_self, t_116, ((size_t)0))), !equal(t_119, sl_spelling(v_self, v_f, ((size_t)0)))), sl_need(v_self, t_127, v_f, SL_BYTES("duplicate field")));
}}
Bytes v_t = sl_spelling(v_self, v_f, ((size_t)1));
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
sl_unavailable(v_self, sl_child(v_self, v_f, ((size_t)1)));
} else {
}
size_t v_dep = sl_type_id(v_self, v_t);
(t_196 = ((sl_scalar(v_self, v_t) || sl_resource(v_t)) || (((v_dep!=((size_t)0)) && (t_184 = sl_tag(v_self, v_dep), !equal(t_184, SL_BYTES("callback")))) && (!sl_owner_result(v_self, v_t)))), t_202 = sl_child(v_self, v_f, ((size_t)1)), sl_need(v_self, t_196, t_202, SL_BYTES("unsupported field type")));
sl_note_number(v_self, v_f, v_dep);
sl_parameter(v_self, v_t);
}}
}
}
static void sl_check_field(Compiler * v_self, size_t v_id, bool v_nested) {
Bytes t_26;
bool t_89;
Bytes t_122;
bool t_155;
Bytes t_150;
Bytes t_181;
bool t_209;
Bytes t_205;
{
size_t v_base = sl_child(v_self, v_id, ((size_t)0));
if (v_nested) {
{
Bytes v_t = ((t_26 = sl_tag(v_self, v_base), equal(t_26, SL_BYTES("variable"))) ? sl_read_type(sl_local_type(v_self, sl_spelling(v_self, v_base, ((size_t)0)))) : SL_BYTES(""));
sl_check(v_self, v_base, ((sl_view_type(v_t) || sl_vector(v_t)) ? v_t : SL_BYTES("")));
}
} else {
sl_note(v_self, v_base, sl_read_type(sl_local_type(v_self, sl_text(v_self, v_base))));
}
Bytes v_t = sl_type_of(v_self, v_base);
(t_89 = !equal(v_t, SL_BYTES("")), sl_need(v_self, t_89, v_base, SL_BYTES("unknown local")));
size_t v_field = sl_child(v_self, v_id, ((size_t)1));
if ((((equal(v_t, SL_BYTES("Bytes")) || sl_view_type(v_t)) || sl_vector(v_t)) && (t_122 = sl_text(v_self, v_field), equal(t_122, SL_BYTES("len"))))) {
sl_note(v_self, v_id, SL_BYTES("usize"));
} else {
{
size_t v_d = sl_type_id(v_self, v_t);
(t_155 = ((v_d!=((size_t)0)) && (t_150 = sl_tag(v_self, v_d), equal(t_150, SL_BYTES("record")))), sl_need(v_self, t_155, v_field, SL_BYTES("expected a record")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, v_i);
if ((t_181 = sl_spelling(v_self, v_f, ((size_t)0)), equal(t_181, sl_text(v_self, v_field)))) {
sl_note(v_self, v_id, sl_spelling(v_self, v_f, ((size_t)1)));
} else {
}
}}
(t_209 = (t_205 = sl_type_of(v_self, v_id), !equal(t_205, SL_BYTES(""))), sl_need(v_self, t_209, v_field, SL_BYTES("unknown field")));
}
}
}
}
static Bytes sl_field_format(const Compiler * v_self, size_t v_id, bool v_nested) {
Bytes t_19;
return ((((t_19 = sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_19, SL_BYTES("Bytes"))) || sl_view_type(sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))))) || sl_vector(sl_type_of(v_self, sl_child(v_self, v_id, ((size_t)0))))) ? (v_nested ? SL_BYTES("($0).len") : SL_BYTES("v_$0.len")) : (v_nested ? SL_BYTES("($0).f_$1") : SL_BYTES("v_$0.f_$1")));
}
static void sl_emit_record(Compiler * v_self, size_t v_d) {
size_t t_122;
{
sl_write(v_self, SL_BYTES("typedef struct {\n"));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, v_i);
sl_write_type(v_self, sl_spelling(v_self, v_f, ((size_t)1)));
sl_render(v_self, v_f, SL_BYTES(" f_$0;\n"));
}}
sl_render(v_self, v_d, SL_BYTES("} ty_$0;\nSL_LOCAL ty_$0 sl_$0("));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_f = sl_child(v_self, v_d, v_i);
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
(t_122 = sl_child(v_self, v_d, v_i), sl_render(v_self, t_122, SL_BYTES("v_$0")));
}}
sl_write(v_self, SL_BYTES("}; }\n"));
}
}
static size_t sl_dependency_of(const Compiler * v_self, size_t v_d, size_t v_i) {
Bytes t_13;
return ((t_13 = sl_tag(v_self, v_d), equal(t_13, SL_BYTES("type_apply"))) ? sl_type_id(v_self, sl_spelling(v_self, v_d, v_i)) : sl_number_of(v_self, sl_child(v_self, v_d, v_i)));
}
static size_t sl_blocked_by(const Compiler * v_self, size_t v_d) {
size_t t_37;
size_t v_blocked = ((size_t)0);
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_dependency = sl_dependency_of(v_self, v_d, v_i);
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
Bytes t_13;
size_t t_82;
bool t_153;
size_t t_149;
size_t t_159;
bool t_195;
bool t_236;
size_t t_250;
{
bool v_record = (t_13 = sl_tag(v_self, v_d), equal(t_13, SL_BYTES("record")));
size_t v_words = ((size_t)0);
bool v_shared = true;
bool v_handles = false;
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_dep = sl_dependency_of(v_self, v_d, v_i);
Bytes v_t = sl_member_type(v_self, v_d, v_i);
if ((!sl_shareable(v_self, v_t, v_dep))) {
{
v_shared = false;
}
} else {
}
if ((sl_resource(v_t) || ((v_dep!=((size_t)0)) && (t_82 = sl_number_of(v_self, sl_child(v_self, v_dep, ((size_t)0))), (t_82!=((size_t)0)))))) {
{
v_handles = true;
}
} else {
}
size_t v_size = ((v_dep!=((size_t)0)) ? sl_number_of(v_self, v_dep) : ((equal(v_t, SL_BYTES("f64")) || equal(v_t, SL_BYTES("FileMapping"))) ? ((size_t)4) : (equal(v_t, SL_BYTES("Bytes")) ? ((size_t)2) : (sl_owner(v_t) ? ((size_t)3) : ((size_t)1)))));
if (v_record) {
{
(t_153 = (v_size<=(t_149 = sl_record_limit(v_self), sub(t_149, v_words))), t_159 = sl_child(v_self, v_d, v_i), sl_need(v_self, t_153, t_159, SL_BYTES("record layout too large")));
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
(t_195 = (v_words<sl_record_limit(v_self)), sl_need(v_self, t_195, v_d, SL_BYTES("union layout too large")));
v_words = add(v_words, ((size_t)1));
}
} else {
}
sl_note_number(v_self, v_d, v_words);
size_t v_usage = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0)));
if (v_usage!=((size_t)0)) {
(t_236 = (!v_handles), sl_need(v_self, t_236, v_usage, SL_BYTES("a vector element cannot contain a resource handle")));
} else {
}
(t_250 = sl_child(v_self, v_d, ((size_t)0)), sl_note_number(v_self, t_250, ((!v_shared) ? ((size_t)1) : (v_handles ? ((size_t)2) : ((size_t)0)))));
}
}
static void sl_emit_layouts(Compiler * v_self, size_t v_file) {
Bytes t_97;
Bytes t_105;
size_t t_114;
size_t t_123;
Bytes t_135;
Bytes t_191;
{
size_t v_start = (sl_compiler_mode(v_self) ? ((size_t)1) : ((size_t)0));
size_t v_left = ((size_t)0);
{
size_t v_i = v_start;
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
Bytes v_k = sl_tag(v_self, sl_child(v_self, v_file, v_i));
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
size_t v_blocked = v_file;
{
size_t v_i = v_start;
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_file, v_i);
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
return sl_starts_with(v_t, ((size_t)0), SL_BYTES("0R"));
}
static bool sl_result_case(Bytes v_name) {
return (equal(v_name, SL_BYTES("Ok")) || equal(v_name, SL_BYTES("Err")));
}
static void sl_instance_header(Compiler * v_self, size_t v_d) {
bool t_62;
size_t t_68;
{
{
size_t v_i = ((size_t)1);
size_t stop = ((size_t)3);
for (; v_i < stop; ++v_i) {
Bytes v_t = sl_spelling(v_self, v_d, v_i);
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
sl_unavailable(v_self, sl_child(v_self, v_d, v_i));
} else {
}
(t_62 = (((equal(v_t, SL_BYTES("Unit")) || sl_owner(v_t)) && (v_i==((size_t)1))) || sl_value_type(v_self, v_t)), t_68 = sl_child(v_self, v_d, v_i), sl_need(v_self, t_62, t_68, SL_BYTES("unsupported Result payload")));
}}
}
}
static bool sl_needs_context(const Compiler * v_self, size_t v_id) {
Bytes t_12;
Bytes t_20;
Bytes t_43;
return ((t_12 = sl_tag(v_self, v_id), equal(t_12, SL_BYTES("number"))) || (((t_20 = sl_tag(v_self, v_id), equal(t_20, SL_BYTES("call"))) && sl_result_case(sl_original(v_self, sl_child(v_self, v_id, ((size_t)0))))) && (t_43 = sl_result_type(v_self, sl_spelling(v_self, v_id, ((size_t)0))), equal(t_43, SL_BYTES("")))));
}
static void sl_check_constructor(Compiler * v_self, size_t v_id, Bytes v_t) {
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
bool v_success = (t_24 = sl_original(v_self, v_site), equal(t_24, SL_BYTES("Ok")));
Bytes v_payload = (t_35 = sl_type_id(v_self, v_t), sl_spelling(v_self, t_35, (v_success ? ((size_t)1) : ((size_t)2))));
(t_69 = ((t_49 = sl_arity(v_self, v_id), (t_49==((size_t)2))) || (equal(v_payload, SL_BYTES("Unit")) && (t_63 = sl_arity(v_self, v_id), (t_63==((size_t)1))))), sl_need(v_self, t_69, v_id, SL_BYTES("wrong number of constructor arguments")));
if (t_78 = sl_arity(v_self, v_id), (t_78==((size_t)2))) {
{
if (sl_owner(v_payload)) {
sl_error_at(v_self, v_id, SL_BYTES("owned Ok must be a direct return"));
} else {
if (equal(v_payload, SL_BYTES("Unit"))) {
{
Bytes v_k = sl_tag(v_self, sl_child(v_self, v_id, ((size_t)1)));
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
size_t t_14;
ty_Span t_50;
ty_Span t_75;
size_t t_100;
ty_Span t_125;
{
Bytes v_result = (t_14 = sl_number_of(v_self, v_id), sl_spelling(v_self, t_14, ((size_t)2)));
size_t v_input = sl_child(v_self, v_id, ((size_t)0));
sl_check(v_self, v_input, SL_BYTES(""));
Bytes v_source = sl_type_of(v_self, v_input);
if ((!sl_result_key(v_result))) {
(t_50 = sl_source_span(v_self, sl_NodeId(v_id)), sl_report(v_self, t_50, SL_BYTES("expected_result"), SL_BYTES("\077 requires a Result return type"), SL_BYTES("Result[T,E]"), v_result, SL_BYTES(""), ((size_t)0)));
} else {
if ((!sl_result_key(v_source))) {
(t_75 = sl_source_span(v_self, sl_NodeId(v_input)), sl_report(v_self, t_75, SL_BYTES("expected_result"), SL_BYTES("\077 requires a Result operand"), SL_BYTES("Result[T,E]"), v_source, SL_BYTES(""), ((size_t)0)));
} else {
{
size_t v_d = sl_type_id(v_self, v_source);
Bytes v_expected = (t_100 = sl_type_id(v_self, v_result), sl_spelling(v_self, t_100, ((size_t)2)));
Bytes v_actual = sl_spelling(v_self, v_d, ((size_t)2));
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
Bytes t_17;
Bytes t_35;
size_t t_32;
{
bool v_ok = (t_17 = sl_original(v_self, sl_child(v_self, v_id, ((size_t)0))), equal(t_17, SL_BYTES("Ok")));
bool v_unit = (v_ok && (t_35 = (t_32 = sl_type_id(v_self, sl_type_of(v_self, v_id)), sl_spelling(v_self, t_32, ((size_t)1))), equal(t_35, SL_BYTES("Unit"))));
sl_render(v_self, v_id, SL_BYTES("(($T){.tag="));
sl_write(v_self, (v_ok ? SL_BYTES("1") : SL_BYTES("2")));
if ((!v_unit)) {
sl_render(v_self, v_id, (v_ok ? SL_BYTES(",.data.p_Ok=$1") : SL_BYTES(",.data.p_Err=$1")));
} else {
}
sl_write(v_self, SL_BYTES("})"));
}
}
static void sl_mark_next_pair(Compiler * v_self, size_t v_cursor, size_t v_one, Bytes v_index) {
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
Bytes t_15;
size_t t_68;
{
if ((t_15 = sl_tag(v_self, v_id), equal(t_15, SL_BYTES("add")))) {
{
size_t v_left = sl_child(v_self, v_id, ((size_t)0));
size_t v_right = sl_child(v_self, v_id, ((size_t)1));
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
size_t t_30;
{
Bytes v_index = sl_spelling(v_self, v_id, ((size_t)0));
{
size_t v_j = ((size_t)3);
size_t stop = sl_arity(v_self, v_id);
for (; v_j < stop; ++v_j) {
(t_30 = sl_child(v_self, v_id, v_j), sl_mark_next_body(v_self, t_30, v_index));
}}
}
}
static bool sl_marked_one(const Compiler * v_self, size_t v_id) {
Bytes t_12;
size_t t_24;
return ((t_12 = sl_tag(v_self, v_id), equal(t_12, SL_BYTES("number"))) && (t_24 = sl_number_of(v_self, sl_child(v_self, v_id, ((size_t)0))), (t_24==((size_t)1))));
}
static bool sl_proven_next(const Compiler * v_self, size_t v_id) {
return (sl_marked_one(v_self, sl_child(v_self, v_id, ((size_t)0))) || sl_marked_one(v_self, sl_child(v_self, v_id, ((size_t)1))));
}
static bool sl_scalar(const Compiler * v_self, Bytes v_t) {
return ((((equal(v_t, SL_BYTES("usize")) || equal(v_t, SL_BYTES("u8"))) || equal(v_t, SL_BYTES("Bool"))) || equal(v_t, SL_BYTES("Bytes"))) || (equal(v_t, SL_BYTES("f64")) && (!sl_compiler_mode(v_self))));
}
static bool sl_host_type(Bytes v_t) {
return ((equal(v_t, SL_BYTES("PathTree")) || equal(v_t, SL_BYTES("FileMapping"))) || equal(v_t, SL_BYTES("Input")));
}
static bool sl_resource(Bytes v_t) {
return (((((equal(v_t, SL_BYTES("Words")) || equal(v_t, SL_BYTES("Strings"))) || equal(v_t, SL_BYTES("Buffer"))) || equal(v_t, SL_BYTES("WordMap"))) || equal(v_t, SL_BYTES("Pattern"))) || sl_host_type(v_t));
}
static bool sl_nominal_name(const Compiler * v_self, Bytes v_t) {
return ((((((((((!equal(v_t, SL_BYTES("")) && (!sl_scalar(v_self, v_t))) && (!sl_resource(v_t))) && !equal(v_t, SL_BYTES("Unit"))) && !equal(v_t, SL_BYTES("Mark"))) && (!equal(v_t, SL_BYTES("Token")) || (!sl_compiler_mode(v_self)))) && !equal(v_t, SL_BYTES("Parser"))) && !equal(v_t, SL_BYTES("Compiler"))) && !equal(v_t, SL_BYTES("f64"))) && !equal(v_t, SL_BYTES("Vec"))) && (!sl_scoped_type(v_t)));
}
static size_t sl_type_id(const Compiler * v_self, Bytes v_t) {
Bytes t_50;
Bytes t_58;
Bytes t_67;
Bytes t_78;
Bytes t_87;
Bytes t_95;
size_t v_found = ((size_t)0);
if (sl_nominal_name(v_self, v_t)) {
{
size_t v_file = sl_root(v_self);
{
size_t v_i = (sl_compiler_mode(v_self) ? ((size_t)1) : ((size_t)0));
size_t stop = sl_arity(v_self, v_file);
for (; v_i < stop; ++v_i) {
size_t v_d = sl_child(v_self, v_file, v_i);
if (((v_found==((size_t)0)) && (((((t_50 = sl_tag(v_self, v_d), equal(t_50, SL_BYTES("tags"))) || (t_58 = sl_tag(v_self, v_d), equal(t_58, SL_BYTES("record")))) || (t_67 = sl_tag(v_self, v_d), equal(t_67, SL_BYTES("callback")))) && (t_78 = sl_spelling(v_self, v_d, ((size_t)0)), equal(t_78, v_t))) || ((t_87 = sl_tag(v_self, v_d), equal(t_87, SL_BYTES("type_apply"))) && (t_95 = sl_text(v_self, v_d), equal(t_95, v_t)))))) {
{
v_found = v_d;
}
} else {
}
}}
}
} else {
}
return v_found;
}
static size_t sl_sum_id(const Compiler * v_self, Bytes v_t) {
Bytes t_24;
Bytes t_32;
size_t v_d = sl_type_id(v_self, v_t);
return (((v_d!=((size_t)0)) && ((t_24 = sl_tag(v_self, v_d), equal(t_24, SL_BYTES("tags"))) || (t_32 = sl_tag(v_self, v_d), equal(t_32, SL_BYTES("type_apply"))))) ? v_d : ((size_t)0));
}
static Bytes sl_variant_name(const Compiler * v_self, size_t v_d, size_t v_i) {
Bytes t_13;
size_t t_35;
return ((t_13 = sl_tag(v_self, v_d), equal(t_13, SL_BYTES("type_apply"))) ? ((v_i==((size_t)1)) ? SL_BYTES("Ok") : SL_BYTES("Err")) : (t_35 = sl_child(v_self, v_d, v_i), sl_spelling(v_self, t_35, ((size_t)0))));
}
static Bytes sl_arm_name(const Compiler * v_self, size_t v_d, size_t v_arm) {
Bytes t_13;
return ((t_13 = sl_tag(v_self, v_d), equal(t_13, SL_BYTES("type_apply"))) ? sl_original(v_self, sl_child(v_self, v_arm, ((size_t)0))) : sl_spelling(v_self, v_arm, ((size_t)0)));
}
static Bytes sl_member_type(const Compiler * v_self, size_t v_d, size_t v_i) {
Bytes t_13;
size_t t_31;
size_t t_44;
return ((t_13 = sl_tag(v_self, v_d), equal(t_13, SL_BYTES("type_apply"))) ? sl_spelling(v_self, v_d, v_i) : ((t_31 = sl_arity(v_self, sl_child(v_self, v_d, v_i)), (t_31==((size_t)1))) ? SL_BYTES("Unit") : (t_44 = sl_child(v_self, v_d, v_i), sl_spelling(v_self, t_44, ((size_t)1)))));
}
static size_t sl_variant_index(const Compiler * v_self, size_t v_d, Bytes v_name) {
Bytes t_28;
size_t v_index = ((size_t)0);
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
bool t_27;
bool t_41;
size_t t_37;
bool t_79;
Bytes t_66;
size_t t_74;
size_t t_88;
size_t t_99;
size_t t_109;
bool t_176;
Bytes t_164;
size_t t_191;
{
Bytes v_t = sl_spelling(v_self, v_d, ((size_t)0));
(t_27 = (sl_nominal_name(v_self, v_t) && (!sl_parallel_fold(v_t))), sl_need(v_self, t_27, v_d, SL_BYTES("reserved type name")));
(t_41 = (t_37 = sl_type_id(v_self, v_t), (t_37==v_d)), sl_need(v_self, t_41, v_d, SL_BYTES("duplicate type")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
size_t v_v = sl_child(v_self, v_d, v_i);
(t_79 = ((t_66 = sl_tag(v_self, v_v), equal(t_66, SL_BYTES("variant"))) && (t_74 = sl_arity(v_self, v_v), (t_74<=((size_t)2)))), sl_need(v_self, t_79, v_v, SL_BYTES("expected a variant with at most one payload")));
if (t_88 = sl_template_of(v_self, v_d), (t_88==((size_t)0))) {
(t_99 = sl_child(v_self, v_v, ((size_t)0)), sl_register(v_self, t_99, v_t, false));
} else {
}
if (t_109 = sl_arity(v_self, v_v), (t_109==((size_t)2))) {
{
Bytes v_payload = sl_spelling(v_self, v_v, ((size_t)1));
if ((sl_wasm_mode(v_self) && sl_host_type(v_payload))) {
sl_unavailable(v_self, sl_child(v_self, v_v, ((size_t)1)));
} else {
}
size_t v_dep = sl_type_id(v_self, v_payload);
(t_176 = ((sl_scalar(v_self, v_payload) || sl_resource(v_payload)) || (((v_dep!=((size_t)0)) && (t_164 = sl_tag(v_self, v_dep), !equal(t_164, SL_BYTES("callback")))) && (!sl_owner_result(v_self, v_payload)))), sl_need(v_self, t_176, v_v, SL_BYTES("unsupported union payload")));
sl_note_number(v_self, v_v, v_dep);
if (t_191 = sl_template_of(v_self, v_d), (t_191==((size_t)0))) {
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
Bytes t_30;
size_t t_39;
size_t t_50;
Bytes v_t = sl_result_type(v_self, v_name);
size_t v_d = sl_sum_id(v_self, v_t);
return ((((v_d!=((size_t)0)) && (t_30 = sl_tag(v_self, v_d), equal(t_30, SL_BYTES("tags")))) && (t_39 = sl_arg_count(v_self, v_name), (t_39==((size_t)0)))) && (t_50 = sl_variant_index(v_self, v_d, v_name), (t_50!=((size_t)0))));
}
static Bytes sl_missing_case(const Compiler * v_self, size_t v_id, size_t v_d) {
Bytes t_51;
Bytes v_missing = SL_BYTES("");
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
Bytes v_name = sl_variant_name(v_self, v_d, v_i);
bool v_seen = false;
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
sl_check(v_self, v_value, SL_BYTES(""));
size_t v_d = sl_sum_id(v_self, sl_type_of(v_self, v_value));
(t_40 = (v_d!=((size_t)0)), sl_need(v_self, t_40, v_value, SL_BYTES("match requires a tagged union")));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_arm = sl_child(v_self, v_id, v_i);
Bytes v_name = sl_arm_name(v_self, v_d, v_arm);
size_t v_index = sl_variant_index(v_self, v_d, v_name);
(t_83 = (v_index!=((size_t)0)), sl_need(v_self, t_83, v_arm, SL_BYTES("variant does not belong to this type")));
{
size_t v_j = ((size_t)1);
size_t stop = v_i;
for (; v_j < stop; ++v_j) {
(t_108 = (t_104 = sl_arm_name(v_self, v_d, sl_child(v_self, v_id, v_j)), !equal(t_104, v_name)), sl_need(v_self, t_108, v_arm, SL_BYTES("duplicate match arm")));
}}
Bytes v_payload = sl_member_type(v_self, v_d, v_index);
(t_140 = (t_127 = sl_arity(v_self, v_arm), (t_127==(equal(v_payload, SL_BYTES("Unit")) ? ((size_t)2) : ((size_t)3)))), sl_need(v_self, t_140, v_arm, SL_BYTES("wrong number of pattern bindings")));
size_t v_base = sl_local_count(v_self);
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
Bytes t_13;
size_t t_103;
size_t t_128;
{
bool v_applied = (t_13 = sl_tag(v_self, v_d), equal(t_13, SL_BYTES("type_apply")));
Bytes v_t = (v_applied ? sl_text(v_self, v_d) : sl_spelling(v_self, v_d, ((size_t)0)));
sl_write(v_self, SL_BYTES("typedef struct { size_t tag; union { bool empty;\n"));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_d);
for (; v_i < stop; ++v_i) {
Bytes v_payload = sl_member_type(v_self, v_d, v_i);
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
bool v_payload = (t_128 = sl_arity(v_self, v_v), (t_128==((size_t)2)));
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
size_t t_100;
Bytes t_127;
size_t t_172;
size_t t_168;
{
size_t v_value = sl_child(v_self, v_id, ((size_t)0));
Bytes v_t = sl_type_of(v_self, v_value);
size_t v_d = sl_sum_id(v_self, v_t);
sl_write(v_self, SL_BYTES("{\n"));
sl_write_type(v_self, v_t);
sl_render(v_self, v_id, SL_BYTES(" $i = $0;\nswitch ($i.tag) {\n"));
{
size_t v_i = ((size_t)1);
size_t stop = sl_arity(v_self, v_id);
for (; v_i < stop; ++v_i) {
size_t v_arm = sl_child(v_self, v_id, v_i);
Bytes v_name = sl_arm_name(v_self, v_d, v_arm);
size_t v_index = sl_variant_index(v_self, v_d, v_name);
sl_write(v_self, SL_BYTES("case "));
sl_digits(v_self, v_index, ((size_t)10), ((size_t)1));
sl_write(v_self, SL_BYTES(": {\n"));
size_t v_base = sl_local_count(v_self);
if (t_100 = sl_arity(v_self, v_arm), (t_100==((size_t)3))) {
{
Bytes v_payload = sl_member_type(v_self, v_d, v_index);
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
size_t t_37;
size_t v_program = sl_root(v_self);
size_t v_count = sl_arity(v_self, v_program);
SlopVec v_ids = ((SlopVec){0});
{
size_t v_step = ((size_t)0);
size_t stop = v_count;
for (; v_step < stop; ++v_step) {
size_t v_d = sl_child(v_self, v_program, (t_37 = sub(v_count, ((size_t)1)), sub(t_37, v_step)));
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
return sl_starts_with(v_t, ((size_t)0), SL_BYTES("0V"));
}
static bool sl_vector_view(Bytes v_t) {
return sl_starts_with(v_t, ((size_t)0), SL_BYTES("0W"));
}
static bool sl_vector_loan(Bytes v_t) {
return sl_starts_with(v_t, ((size_t)0), SL_BYTES("0L"));
}
static bool sl_owner(Bytes v_t) {
return (equal(v_t, SL_BYTES("ByteVec")) || sl_vector(v_t));
}
static bool sl_view_type(Bytes v_t) {
return (equal(v_t, SL_BYTES("ByteView")) || sl_vector_view(v_t));
}
static Bytes sl_element(Bytes v_t) {
return (sl_vector(v_t) ? slice(v_t, ((size_t)4), v_t.len) : slice(v_t, ((size_t)2), v_t.len));
}
static bool sl_vector_application(const Compiler * v_self, size_t v_n) {
Bytes t_12;
Bytes t_22;
return ((t_12 = sl_tag(v_self, v_n), equal(t_12, SL_BYTES("type_apply"))) && (t_22 = sl_spelling(v_self, v_n, ((size_t)0)), equal(t_22, SL_BYTES("Vec"))));
}
static bool sl_vector_new(const Compiler * v_self, size_t v_id) {
Bytes t_12;
return ((t_12 = sl_tag(v_self, v_id), equal(t_12, SL_BYTES("call"))) && sl_vector_application(v_self, sl_child(v_self, v_id, ((size_t)0))));
}
static void sl_resolve_vector(Compiler * v_self, size_t v_n) {
bool t_17;
size_t t_13;
bool t_82;
size_t t_107;
size_t t_119;
size_t t_141;
{
(t_17 = (t_13 = sl_arity(v_self, v_n), (t_13==((size_t)2))), sl_need(v_self, t_17, v_n, SL_BYTES("expected Vec[T]")));
size_t v_item = sl_child(v_self, v_n, ((size_t)1));
sl_concrete_type(v_self, v_item);
Bytes v_t = sl_text(v_self, v_item);
if ((sl_wasm_mode(v_self) && sl_host_type(v_t))) {
sl_unavailable(v_self, v_item);
} else {
}
(t_82 = ((sl_value_type(v_self, v_t) && (!sl_resource(v_t))) && ((!sl_compiler_mode(v_self)) || (!equal(v_t, SL_BYTES("Token")) && !equal(v_t, SL_BYTES("Mark"))))), sl_need(v_self, t_82, v_item, SL_BYTES("expected a copyable vector element")));
size_t v_d = sl_type_id(v_self, v_t);
if (((v_d!=((size_t)0)) && (t_107 = sl_number_of(v_self, sl_child(v_self, v_d, ((size_t)0))), (t_107==((size_t)0))))) {
(t_119 = sl_child(v_self, v_d, ((size_t)0)), sl_note_number(v_self, t_119, v_item));
} else {
}
sl_specialize(v_self, v_n);
Bytes v_loan = sl_text(v_self, v_n);
(t_141 = sl_child(v_self, v_n, ((size_t)0)), sl_note(v_self, t_141, v_loan));
sl_rename_node(v_self, v_n, slice(v_loan, ((size_t)2), v_loan.len));
}
}
static void sl_check_vector_new(Compiler * v_self, size_t v_id) {
bool t_25;
size_t t_21;
{
size_t v_site = sl_child(v_self, v_id, ((size_t)0));
(t_25 = (t_21 = sl_arity(v_self, v_id), (t_21==((size_t)1))), sl_need(v_self, t_25, v_id, SL_BYTES("expected Vec[T]()")));
sl_concrete_type(v_self, v_site);
sl_note(v_self, v_site, SL_BYTES("vector_new"));
sl_set_receiver(v_self, v_id, false);
sl_note(v_self, v_id, sl_text(v_self, v_site));
}
}
static void sl_check_method(Compiler * v_self, size_t v_id) {
bool t_41;
bool t_85;
size_t t_91;
bool t_125;
size_t t_121;
size_t t_161;
size_t t_186;
Bytes t_190;
{
size_t v_receiver = sl_child(v_self, v_id, ((size_t)0));
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)1));
Bytes v_t = sl_read_type(sl_local_type(v_self, sl_spelling(v_self, v_receiver, ((size_t)0))));
(t_41 = sl_vector(v_t), sl_need(v_self, t_41, v_receiver, SL_BYTES("expected a named Vec owner")));
bool v_view = equal(v_name, SL_BYTES("view"));
(t_85 = ((((v_view || equal(v_name, SL_BYTES("push"))) || equal(v_name, SL_BYTES("pop"))) || equal(v_name, SL_BYTES("set"))) || equal(v_name, SL_BYTES("clear"))), t_91 = sl_child(v_self, v_id, ((size_t)1)), sl_need(v_self, t_85, t_91, SL_BYTES("unknown Vec method")));
size_t v_count = (equal(v_name, SL_BYTES("push")) ? ((size_t)3) : (equal(v_name, SL_BYTES("set")) ? ((size_t)4) : ((size_t)2)));
(t_125 = (t_121 = sl_arity(v_self, v_id), (t_121==v_count)), sl_need(v_self, t_125, v_id, SL_BYTES("wrong number of Vec arguments")));
if (v_view) {
sl_check(v_self, v_receiver, v_t);
} else {
{
sl_check_place(v_self, v_receiver, v_t, v_name, ((size_t)0));
if (equal(v_name, SL_BYTES("set"))) {
(t_161 = sl_child(v_self, v_id, ((size_t)2)), sl_check_as(v_self, t_161, SL_BYTES("usize"), v_name, ((size_t)1)));
} else {
}
if (v_count>((size_t)2)) {
(t_186 = sl_child(v_self, v_id, sub(v_count, ((size_t)1))), t_190 = sl_element(v_t), sl_check_as(v_self, t_186, t_190, v_name, sub(v_count, ((size_t)2))));
} else {
}
}
}
sl_note(v_self, v_id, (v_view ? slice(v_t, ((size_t)2), v_t.len) : (equal(v_name, SL_BYTES("pop")) ? sl_element(v_t) : SL_BYTES("Unit"))));
}
}
static size_t sl_method_effects(const Compiler * v_self, size_t v_id) {
Bytes t_14;
Bytes t_26;
return ((t_14 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_14, SL_BYTES("push"))) ? ((size_t)36) : ((t_26 = sl_spelling(v_self, v_id, ((size_t)1)), equal(t_26, SL_BYTES("view"))) ? ((size_t)0) : ((size_t)32)));
}
static void sl_emit_method(Compiler * v_self, size_t v_id) {
{
Bytes v_name = sl_spelling(v_self, v_id, ((size_t)1));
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
sl_render(v_self, v_id, SL_BYTES("SL_VEC_AT($T, v_$0, ($1))"));
}
#include "compile_driver.c"
