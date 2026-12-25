package packagejson

import "github.com/microsoft/TypeScript/tsc/internal/tspath"

// Merge adds the entries of another cache that this one doesn't have.
func (p *InfoCache) Merge(other *InfoCache) {
	other.Range(func(key tspath.PathKey, value *InfoCacheEntry) bool {
		p.cache.LoadOrStore(key, value)
		return true
	})
}
