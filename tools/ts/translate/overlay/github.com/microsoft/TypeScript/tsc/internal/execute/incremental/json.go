package incremental

import (
	"errors"

	"github.com/microsoft/TypeScript/tsc/internal/collections"
	"github.com/microsoft/TypeScript/tsc/internal/json"
)

// The original writes and reads a .tsbuildinfo file through reflection. This
// does the same field by field, in the same order, and like the original it
// leaves out zero values.

var errBuildInfo = errors.New("invalid build info")

// writer and reader handle the fields of one object.
type writer struct{ e *json.Encoder }

func (w writer) name(s string) *json.Encoder {
	w.e.WriteToken(json.String(s))
	return w.e
}
func (w writer) text(name, s string) {
	if s != "" {
		json.TextTo(w.name(name), s)
	}
}
func (w writer) flag(name string, b bool) {
	if b {
		json.MarshalEncode(w.name(name), b)
	}
}
func (w writer) number(name string, n int) {
	if n != 0 {
		json.NumberTo(w.name(name), n)
	}
}

func object(e *json.Encoder, fields func(w writer)) error {
	e.WriteToken(json.BeginObject)
	fields(writer{e})
	return e.WriteToken(json.EndObject)
}

type marshaler interface{ MarshalJSONTo(*json.Encoder) error }

func items[T marshaler](w writer, name string, list []T) {
	if list != nil {
		json.ListTo(w.name(name), list, func(x T) error { return x.MarshalJSONTo(w.e) })
	}
}
func texts[T ~string](w writer, name string, list []T) {
	if list != nil {
		json.ListTo(w.name(name), list, func(x T) error { return json.TextTo(w.e, x) })
	}
}
func numbers[T ~int](e *json.Encoder, list ...T) error {
	return json.ListTo(e, list, func(x T) error { return json.NumberTo(e, x) })
}

type unmarshaler[T any] interface {
	*T
	UnmarshalJSONFrom(*json.Decoder) error
}

func readItems[T any, P unmarshaler[T]](d *json.Decoder, out *[]*T) error {
	return json.ListFrom(d, out, func(x **T) error {
		if d.PeekKind() == 'n' {
			return d.SkipValue()
		}
		*x = new(T)
		return P(*x).UnmarshalJSONFrom(d)
	})
}
func readTexts[T ~string](d *json.Decoder, out *[]T) error {
	return json.ListFrom(d, out, func(x *T) error { return json.TextFrom(d, x) })
}
func readNumbers[T ~int](d *json.Decoder, out *[]T) error {
	return json.ListFrom(d, out, func(x *T) error { return json.NumberFrom(d, x) })
}

// pair reads an array of exactly two numbers.
func pair[A, B ~int](d *json.Decoder, a *A, b *B) error {
	var list []int
	if err := readNumbers(d, &list); err != nil {
		return err
	}
	if len(list) != 2 {
		return errBuildInfo
	}
	*a, *b = A(list[0]), B(list[1])
	return nil
}

func (b *BuildInfoRoot) MarshalJSONTo(e *json.Encoder) error {
	if b.Start == 0 {
		return json.TextTo(e, b.NonIncremental)
	}
	if b.End == 0 {
		return json.NumberTo(e, b.Start)
	}
	return numbers(e, b.Start, b.End)
}
func (b *BuildInfoRoot) UnmarshalJSONFrom(d *json.Decoder) error {
	*b = BuildInfoRoot{}
	switch d.PeekKind() {
	case '[':
		return pair(d, &b.Start, &b.End)
	case '0':
		return json.NumberFrom(d, &b.Start)
	}
	return json.TextFrom(d, &b.NonIncremental)
}

func (b *BuildInfoFileInfo) MarshalJSONTo(e *json.Encoder) error {
	if b.signature != "" {
		return json.TextTo(e, b.signature)
	}
	return object(e, func(w writer) {
		if x := b.noSignature; x != nil {
			w.text("version", x.Version)
			w.flag("noSignature", x.NoSignature)
			w.flag("affectsGlobalScope", x.AffectsGlobalScope)
			w.number("impliedNodeFormat", int(x.ImpliedNodeFormat))
			return
		}
		x := b.fileInfo
		w.text("version", x.Version)
		w.text("signature", x.Signature)
		w.flag("affectsGlobalScope", x.AffectsGlobalScope)
		w.number("impliedNodeFormat", int(x.ImpliedNodeFormat))
	})
}
func (b *BuildInfoFileInfo) UnmarshalJSONFrom(d *json.Decoder) error {
	*b = BuildInfoFileInfo{}
	if d.PeekKind() == '"' {
		return json.TextFrom(d, &b.signature)
	}
	x := &buildInfoFileInfoWithSignature{}
	none := false
	err := d.Fields(func(name string) error {
		switch name {
		case "version":
			return json.TextFrom(d, &x.Version)
		case "signature":
			return json.TextFrom(d, &x.Signature)
		case "noSignature":
			return json.UnmarshalDecode(d, &none)
		case "affectsGlobalScope":
			return json.UnmarshalDecode(d, &x.AffectsGlobalScope)
		case "impliedNodeFormat":
			return json.NumberFrom(d, &x.ImpliedNodeFormat)
		}
		return d.SkipValue()
	})
	if none {
		b.noSignature = &buildInfoFileInfoNoSignature{x.Version, true, x.AffectsGlobalScope, x.ImpliedNodeFormat}
	} else {
		b.fileInfo = x
	}
	return err
}

func (b *BuildInfoReferenceMapEntry) MarshalJSONTo(e *json.Encoder) error {
	return numbers(e, int(b.FileId), int(b.FileIdListId))
}
func (b *BuildInfoReferenceMapEntry) UnmarshalJSONFrom(d *json.Decoder) error {
	return pair(d, &b.FileId, &b.FileIdListId)
}

func (b *BuildInfoResolvedRoot) MarshalJSONTo(e *json.Encoder) error {
	return numbers(e, b.Resolved, b.Root)
}
func (b *BuildInfoResolvedRoot) UnmarshalJSONFrom(d *json.Decoder) error {
	return pair(d, &b.Resolved, &b.Root)
}

func (b *BuildInfoDiagnostic) MarshalJSONTo(e *json.Encoder) error {
	return object(e, func(w writer) {
		w.number("file", int(b.File))
		w.flag("noFile", b.NoFile)
		w.number("pos", b.Pos)
		w.number("end", b.End)
		w.number("code", int(b.Code))
		w.number("category", int(b.Category))
		w.text("source", b.Source)
		w.text("messageText", b.MessageText)
		w.text("messageKey", string(b.MessageKey))
		texts(w, "messageArgs", b.MessageArgs)
		items(w, "messageChain", b.MessageChain)
		items(w, "relatedInformation", b.RelatedInformation)
		w.flag("reportsUnnecessary", b.ReportsUnnecessary)
		w.flag("reportsDeprecated", b.ReportsDeprecated)
		w.flag("skippedOnNoEmit", b.SkippedOnNoEmit)
		if x := b.RepopulateInfo; x != nil {
			object(w.name("repopulateInfo"), func(w writer) {
				json.NumberTo(w.name("kind"), x.Kind)
				w.text("moduleReference", x.ModuleReference)
				w.number("mode", int(x.Mode))
				w.text("packageName", x.PackageName)
			})
		}
	})
}
func (b *BuildInfoDiagnostic) UnmarshalJSONFrom(d *json.Decoder) error {
	return d.Fields(func(name string) error {
		switch name {
		case "file":
			return json.NumberFrom(d, &b.File)
		case "noFile":
			return json.UnmarshalDecode(d, &b.NoFile)
		case "pos":
			return json.NumberFrom(d, &b.Pos)
		case "end":
			return json.NumberFrom(d, &b.End)
		case "code":
			return json.NumberFrom(d, &b.Code)
		case "category":
			return json.NumberFrom(d, &b.Category)
		case "source":
			return json.TextFrom(d, &b.Source)
		case "messageText":
			return json.TextFrom(d, &b.MessageText)
		case "messageKey":
			return json.TextFrom(d, &b.MessageKey)
		case "messageArgs":
			return readTexts(d, &b.MessageArgs)
		case "messageChain":
			return readItems(d, &b.MessageChain)
		case "relatedInformation":
			return readItems(d, &b.RelatedInformation)
		case "reportsUnnecessary":
			return json.UnmarshalDecode(d, &b.ReportsUnnecessary)
		case "reportsDeprecated":
			return json.UnmarshalDecode(d, &b.ReportsDeprecated)
		case "skippedOnNoEmit":
			return json.UnmarshalDecode(d, &b.SkippedOnNoEmit)
		case "repopulateInfo":
			x := &BuildInfoRepopulateInfo{}
			b.RepopulateInfo = x
			return d.Fields(func(name string) error {
				switch name {
				case "kind":
					return json.NumberFrom(d, &x.Kind)
				case "moduleReference":
					return json.TextFrom(d, &x.ModuleReference)
				case "mode":
					return json.NumberFrom(d, &x.Mode)
				case "packageName":
					return json.TextFrom(d, &x.PackageName)
				}
				return d.SkipValue()
			})
		}
		return d.SkipValue()
	})
}

func (b *BuildInfoDiagnosticsOfFile) MarshalJSONTo(e *json.Encoder) error {
	e.WriteToken(json.BeginArray)
	json.NumberTo(e, b.FileId)
	json.ListTo(e, b.Diagnostics, func(x *BuildInfoDiagnostic) error { return x.MarshalJSONTo(e) })
	return e.WriteToken(json.EndArray)
}
func (b *BuildInfoDiagnosticsOfFile) UnmarshalJSONFrom(d *json.Decoder) error {
	*b = BuildInfoDiagnosticsOfFile{}
	if d.PeekKind() != '[' {
		return errBuildInfo
	}
	d.ReadToken()
	if err := json.NumberFrom(d, &b.FileId); err != nil {
		return err
	}
	if err := readItems(d, &b.Diagnostics); err != nil {
		return err
	}
	if d.PeekKind() != ']' {
		return errBuildInfo
	}
	_, err := d.ReadToken()
	return err
}

func (b *BuildInfoSemanticDiagnostic) MarshalJSONTo(e *json.Encoder) error {
	if b.FileId != 0 {
		return json.NumberTo(e, b.FileId)
	}
	return b.Diagnostics.MarshalJSONTo(e)
}
func (b *BuildInfoSemanticDiagnostic) UnmarshalJSONFrom(d *json.Decoder) error {
	*b = BuildInfoSemanticDiagnostic{}
	if d.PeekKind() == '0' {
		return json.NumberFrom(d, &b.FileId)
	}
	b.Diagnostics = &BuildInfoDiagnosticsOfFile{}
	return b.Diagnostics.UnmarshalJSONFrom(d)
}

func (b *BuildInfoFilePendingEmit) MarshalJSONTo(e *json.Encoder) error {
	switch b.EmitKind {
	case 0:
		return json.NumberTo(e, b.FileId)
	case FileEmitKindDts:
		return numbers(e, b.FileId)
	}
	return numbers(e, int(b.FileId), int(b.EmitKind))
}
func (b *BuildInfoFilePendingEmit) UnmarshalJSONFrom(d *json.Decoder) error {
	*b = BuildInfoFilePendingEmit{}
	if d.PeekKind() == '0' {
		return json.NumberFrom(d, &b.FileId)
	}
	var list []int
	if err := readNumbers(d, &list); err != nil {
		return err
	}
	switch len(list) {
	case 1:
		b.EmitKind = FileEmitKindDts
	case 2:
		b.EmitKind = FileEmitKind(list[1])
	default:
		return errBuildInfo
	}
	b.FileId = BuildInfoFileId(list[0])
	return nil
}

func (b *BuildInfoEmitSignature) MarshalJSONTo(e *json.Encoder) error {
	if b.noEmitSignature() {
		return json.NumberTo(e, b.FileId)
	}
	e.WriteToken(json.BeginArray)
	json.NumberTo(e, b.FileId)
	switch {
	case b.DiffersOnlyInDtsMap:
		json.MarshalEncode(e, []string{})
	case b.DiffersInOptions:
		json.MarshalEncode(e, []string{b.Signature})
	default:
		json.TextTo(e, b.Signature)
	}
	return e.WriteToken(json.EndArray)
}
func (b *BuildInfoEmitSignature) UnmarshalJSONFrom(d *json.Decoder) error {
	*b = BuildInfoEmitSignature{}
	if d.PeekKind() == '0' {
		return json.NumberFrom(d, &b.FileId)
	}
	if d.PeekKind() != '[' {
		return errBuildInfo
	}
	d.ReadToken()
	if err := json.NumberFrom(d, &b.FileId); err != nil {
		return err
	}
	if d.PeekKind() == '[' {
		var list []string
		if err := readTexts(d, &list); err != nil {
			return err
		}
		switch len(list) {
		case 0:
			b.DiffersOnlyInDtsMap = true
		case 1:
			b.DiffersInOptions, b.Signature = true, list[0]
		default:
			return errBuildInfo
		}
	} else if err := json.TextFrom(d, &b.Signature); err != nil {
		return err
	}
	if d.PeekKind() != ']' {
		return errBuildInfo
	}
	_, err := d.ReadToken()
	return err
}

func (b *BuildInfo) MarshalJSONTo(e *json.Encoder) error {
	return object(e, func(w writer) {
		w.text("version", b.Version)
		w.flag("errors", b.Errors)
		w.flag("checkPending", b.CheckPending)
		items(w, "root", b.Root)
		texts(w, "packageJsons", b.PackageJsons)
		texts(w, "missingPackageJsons", b.MissingPackageJsons)
		texts(w, "contentMapperIdentities", b.ContentMapperIdentities)
		texts(w, "fileNames", b.FileNames)
		items(w, "fileInfos", b.FileInfos)
		if b.FileIdsList != nil {
			json.ListTo(w.name("fileIdsList"), b.FileIdsList, func(x []BuildInfoFileId) error { return numbers(e, x...) })
		}
		if b.Options != nil {
			b.Options.MarshalJSONTo(w.name("options"))
		}
		items(w, "referencedMap", b.ReferencedMap)
		items(w, "semanticDiagnosticsPerFile", b.SemanticDiagnosticsPerFile)
		items(w, "emitDiagnosticsPerFile", b.EmitDiagnosticsPerFile)
		if b.ChangeFileSet != nil {
			numbers(w.name("changeFileSet"), b.ChangeFileSet...)
		}
		items(w, "affectedFilesPendingEmit", b.AffectedFilesPendingEmit)
		w.text("latestChangedDtsFile", string(b.LatestChangedDtsFile))
		items(w, "emitSignatures", b.EmitSignatures)
		items(w, "resolvedRoot", b.ResolvedRoot)
		w.flag("semanticErrors", b.SemanticErrors)
	})
}
func (b *BuildInfo) UnmarshalJSONFrom(d *json.Decoder) error {
	return d.Fields(func(name string) error {
		switch name {
		case "version":
			return json.TextFrom(d, &b.Version)
		case "errors":
			return json.UnmarshalDecode(d, &b.Errors)
		case "checkPending":
			return json.UnmarshalDecode(d, &b.CheckPending)
		case "root":
			return readItems(d, &b.Root)
		case "packageJsons":
			return readTexts(d, &b.PackageJsons)
		case "missingPackageJsons":
			return readTexts(d, &b.MissingPackageJsons)
		case "contentMapperIdentities":
			return readTexts(d, &b.ContentMapperIdentities)
		case "fileNames":
			return readTexts(d, &b.FileNames)
		case "fileInfos":
			return readItems(d, &b.FileInfos)
		case "fileIdsList":
			return json.ListFrom(d, &b.FileIdsList, func(x *[]BuildInfoFileId) error { return readNumbers(d, x) })
		case "options":
			b.Options = &collections.OrderedMap[string, any]{}
			return b.Options.UnmarshalJSONFrom(d)
		case "referencedMap":
			return readItems(d, &b.ReferencedMap)
		case "semanticDiagnosticsPerFile":
			return readItems(d, &b.SemanticDiagnosticsPerFile)
		case "emitDiagnosticsPerFile":
			return readItems(d, &b.EmitDiagnosticsPerFile)
		case "changeFileSet":
			return readNumbers(d, &b.ChangeFileSet)
		case "affectedFilesPendingEmit":
			return readItems(d, &b.AffectedFilesPendingEmit)
		case "latestChangedDtsFile":
			return json.TextFrom(d, &b.LatestChangedDtsFile)
		case "emitSignatures":
			return readItems(d, &b.EmitSignatures)
		case "resolvedRoot":
			return readItems(d, &b.ResolvedRoot)
		case "semanticErrors":
			return json.UnmarshalDecode(d, &b.SemanticErrors)
		}
		return d.SkipValue()
	})
}
