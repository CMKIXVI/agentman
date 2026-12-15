package workflow

import (
	"encoding/json"
	"net/http"
)

// writeJSON emits consistent, non-cacheable JSON responses for the workflow API.
// Keeping this helper in the workflow package ensures the HTTP handlers compile
// independently of the capability catalog package.
func writeJSON(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}
